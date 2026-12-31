"""The transfer of output tax with each payment to a sales invoice of a company taxed on payments received, without
Frappe (docs/reconciliation.md).

A company taxed on the payments it receives (section 20 UStG) owes the tax of a supply when the consideration is
received, at the end of the advance return period in which it comes in (section 13 (1) no. 1 (b) UStG); with a
transfer, the day the amount is credited to the account counts as the day it is received (UStAE 13.6 (1)). Its
sales invoices therefore book their tax on an account of output tax not yet due, and each payment transfers the tax
it contains to the account of output tax due, in the Payment Entry of the payment itself: per invoice and pair of
accounts a row that deducts the share from the account not yet due and one that adds it to the due account.

Whether it is taxed so on the bank date of a payment is what ERP-Germany's tax regime of the company says; where that
is not known, a payment is refused as soon as the tax of its invoice stands on an account of the pairs. Without
ERP-Germany nothing is transferred, and a company that marks itself as taxed on payments received is told so.

A part payment contains tax at the share rate / (100 + rate) of the amount paid when the whole invoice is net amount
plus tax at that rate; it transfers that share rounded to the cent, and the payment that settles the invoice transfers
what is left of its tax, so the transfers of an invoice add up to its tax to the cent. Both are computed by
ERP-Germany's functions (facts.VatShare), passed in: the app that declares the tax takes them from there as well, so
the books and the return cannot differ, and the rounding is settled and changed in one place. Everything the first version does not cover is refused (an amount
left with the customer, a payment that settles more than it receives through deductions, an invoice in another
currency than the company, a tax row on an account of no pair, a credit note, a part payment of an invoice with
several rates or with a part not taxed at its rate, an earlier payment without its transfer, an opening, rounded,
written off or point-of-sale invoice, a settlement that is no Payment Entry, an earlier payment with deductions,
rows that cannot be told to belong to the invoice, a transfer beyond the tax not yet transferred). An invoice with
nothing to transfer is paid as on agreed consideration; a company taxed on payments received without VAT transfer accounts gets
every other payment to a sales invoice refused, never booked without its transfer.

A row of a payment belongs to an invoice only when its description names the invoice as a word of its own, split at
white space; it counts only when it names exactly one invoice, its payment is submitted and that payment settles the
invoice. Vouchers that are cancelled count in no rule."""

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from bankbote.reconciliation import facts, money
from bankbote.reconciliation.allocation import Allocation, Share
from bankbote.reconciliation.facts import (
	MARKED_CASH_ACCOUNTING,
	ON_NET_TOTAL,
	PAYMENT_ENTRY,
	RECEIVED_CONSIDERATION,
	SALES_INVOICE,
	TAX_REGIME_APP_FAILED,
	TAX_REGIME_APP_TOO_OLD,
	Settings,
	VatShare,
	VatTransferPair,
)

DEDUCT = "Deduct"
ADD = "Add"
SUBMITTED = 1
DRAFT = 0
CANCELLED = 2

NO_PAIRS = "vat_transfer_no_pairs"
UNALLOCATED = "vat_transfer_unallocated"
ACCOUNT_WITHOUT_PAIR = "vat_transfer_account_without_pair"
DUE_ACCOUNT = "vat_transfer_due_account"
ROW_KIND = "vat_transfer_row_kind"
RATE_DIFFERS = "vat_transfer_rate_differs"
CREDIT_NOTE = "vat_transfer_credit_note"
SEVERAL_RATES_PARTIAL = "vat_transfer_several_rates_partial"
PARTLY_TAXED = "vat_transfer_partly_taxed"
BEYOND_TAX = "vat_transfer_beyond_tax"
EARLIER_WITHOUT_TRANSFER = "vat_transfer_earlier_without_transfer"
EARLIER_NOT_EXACT = "vat_transfer_earlier_not_exact"
UNRECONCILED = "vat_transfer_unreconciled"
ORPHAN_ROW = "vat_transfer_orphan_row"
UNCLEAR = "vat_transfer_unclear"
OPEN_DRAFT = "vat_transfer_open_draft"
OPENING = "vat_transfer_opening"
ROUNDING_ADJUSTMENT = "vat_transfer_rounding_adjustment"
WRITE_OFF = "vat_transfer_write_off"
POS = "vat_transfer_pos"
EARLIER_SETTLEMENT = "vat_transfer_earlier_settlement"
UNMERGED = "vat_transfer_unmerged"
DEDUCTIONS = "vat_transfer_deductions"
EARLIER_DEDUCTIONS = "vat_transfer_earlier_deductions"
FOREIGN_CURRENCY = "vat_transfer_foreign_currency"
TAXATION_UNKNOWN = "vat_transfer_taxation_unknown"
APP_TOO_OLD = "vat_transfer_app_too_old"
APP_FAILED = "vat_transfer_app_failed"
NO_INVOICE = "vat_transfer_no_invoice"
PAYOUT = "vat_transfer_payout"
JOURNAL_CUSTOMER = "vat_transfer_journal_customer"

# How a bank date is unknown (facts.Taxation.on), as the code a payment is refused with; the app without its functions
# for the share of tax is refused with the same codes.
_UNKNOWN = {
	facts.TAXATION_UNKNOWN: TAXATION_UNKNOWN,
	TAX_REGIME_APP_TOO_OLD: APP_TOO_OLD,
	TAX_REGIME_APP_FAILED: APP_FAILED,
}

# A voucher booked by hand for a case refused here fails the check vat_transfer of an assignment as well, so the
# payment is reconciled in ERPNext's own tool.
_ELSEWHERE = (
	"by hand in ERPNext and reconcile it there in the Bank Reconciliation Tool: the workbench neither books nor "
	"assigns such a payment."
)
_MANUAL = "Book the payment with the transfer of its tax " + _ELSEWHERE
TEMPLATES = {
	NO_PAIRS: "The company is taxed on payments received (cash accounting), but its Reconciliation "
	"Settings have no VAT transfer accounts, so the tax this payment contains cannot be transferred from not yet "
	"due to due. Enter the VAT transfer accounts in the Reconciliation Settings, or let Propose VAT transfer "
	"accounts propose them.",
	UNALLOCATED: "The amount is more than the selected invoices. A payment that leaves credit with the customer "
	"is not booked for a company taxed on payments received, since the tax on such an amount is not settled. "
	"Select the invoices the amount pays, or " + _MANUAL[0].lower() + _MANUAL[1:],
	ACCOUNT_WITHOUT_PAIR: "The tax of invoice {invoice} is booked on {account}, which is in no pair of the VAT "
	"transfer accounts. Add its pair in the Reconciliation Settings, or " + _MANUAL[0].lower() + _MANUAL[1:],
	DUE_ACCOUNT: "The tax of invoice {invoice} is booked on {account}, an account of output tax already due, so "
	"there is no tax to transfer. If the invoice is from a time taxed on agreed amounts, book the payment "
	+ _ELSEWHERE,
	ROW_KIND: "The tax row on {account} of invoice {invoice} is not calculated on the net total. " + _MANUAL,
	RATE_DIFFERS: "The tax on {account} of invoice {invoice} is not charged at {rate} %, the rate of its pair. "
	"Correct the invoice or the pair, or " + _MANUAL[0].lower() + _MANUAL[1:],
	CREDIT_NOTE: "Invoice {invoice} has the credit note {voucher}; no tax is transferred on an invoice with a "
	"credit note. " + _MANUAL,
	SEVERAL_RATES_PARTIAL: "Invoice {invoice} carries tax at more than one rate and this payment does not pay all "
	"of it at once; how a part payment splits over the rates is not settled. " + _MANUAL,
	PARTLY_TAXED: "Part of invoice {invoice} is not taxed at {rate} % and this payment does not pay all of it at "
	"once; how a part payment splits into the amount taxed and the amount not taxed is not settled. "
	+ _MANUAL,
	BEYOND_TAX: "The transfer of {amount} this payment would carry for invoice {invoice} does not fit the {rest} of "
	"its tax not yet transferred, so its tax does not match its amount. Check the tax of the invoice and the "
	"transfers of its earlier payments, or " + _MANUAL[0].lower() + _MANUAL[1:],
	EARLIER_WITHOUT_TRANSFER: "The earlier payment {voucher} of invoice {invoice} does not carry the transfer of "
	"its tax share. Correct that payment first.",
	EARLIER_NOT_EXACT: "The earlier payment {voucher} of invoice {invoice} transfers {amount} of its tax, not its "
	"share at {rate} % of the {settled} it settled rounded to the cent, nor the rest of the tax of the invoice; the "
	"workbench builds the rest of the tax only on such transfers. If that transfer is wrong, correct it first; if it "
	"is right, " + _MANUAL[0].lower() + _MANUAL[1:],
	UNRECONCILED: "The payment {voucher} was unlinked from invoice {invoice}. Settle that payment and its "
	"transfer of tax first.",
	ORPHAN_ROW: "The payment {voucher} carries a transfer of the tax of invoice {invoice} but does not settle it. "
	"Settle that payment and its transfer of tax first.",
	UNCLEAR: "A row of the taxes of payment {voucher}, which settles invoice {invoice}, does not name exactly one "
	"of its invoices. Correct the description of the row first.",
	OPEN_DRAFT: "The draft payment {voucher} carries a transfer of the tax of invoice {invoice}. Submit or delete "
	"the draft first.",
	OPENING: "Invoice {invoice} is an opening invoice; whether and from which account its tax is transferred is "
	"not settled. " + _MANUAL,
	ROUNDING_ADJUSTMENT: "The total of invoice {invoice} is rounded by {amount}; how a rounded total splits into "
	"amount and tax is not settled. Totals are rounded in euro when the currency has a smallest fraction other "
	"than 0.01; tick Disable Rounded Total on such invoices, or " + _MANUAL[0].lower() + _MANUAL[1:],
	WRITE_OFF: "Part of invoice {invoice} is written off; no tax is transferred on such an invoice. "
	+ _MANUAL,
	POS: "Invoice {invoice} is a point-of-sale invoice; no tax is transferred on such an invoice. " + _MANUAL,
	EARLIER_SETTLEMENT: "Invoice {invoice} is settled in part by {voucher}, which is no payment entry; no tax is "
	"transferred on such an invoice. " + _MANUAL,
	UNMERGED: "ERPNext books the counter line of each row of the transfer of tax on the bank account, and with Merge "
	"similar Account Heads off in the Accounts Settings these stay lines of their own, which the bank reconciliation "
	"adds to the payment, so the payment would never be cleared. Tick Merge similar Account Heads in the Accounts "
	"Settings.",
	DEDUCTIONS: "This payment settles more of invoice {invoice} than it receives, through an early payment discount "
	"or another deduction; how the tax of such a payment is transferred is not settled. " + _MANUAL,
	EARLIER_DEDUCTIONS: "The earlier payment {voucher} of invoice {invoice} settled more of it than it received, "
	"through an early payment discount or another deduction; how the tax of such a payment is transferred is not "
	"settled. " + _MANUAL,
	FOREIGN_CURRENCY: "Invoice {invoice} is in {currency}, not in {company_currency}, the currency of the company; "
	"which exchange rate fixes the tax that becomes due with a payment of it is not settled. " + _MANUAL,
	TAXATION_UNKNOWN: "ERP-Germany records no tax regime of the company for {date}, so whether this payment transfers "
	"the tax of invoice {invoice} from not yet due to due is not known, and nothing is booked. Add the period to the "
	"Tax Regime of the company (tab Legal and Tax).",
	APP_TOO_OLD: "The installed ERP-Germany does not give the tax regime of the company or the tax a payment contains: "
	"it is older than the first release that contains them. The payment of invoice {invoice} is therefore not booked, "
	"since its tax may have to be transferred from not yet due to due. Update ERP-Germany.",
	APP_FAILED: "ERP-Germany could not give the tax regime of the company or the tax this payment contains. The "
	"payment of invoice {invoice} is therefore not booked, since its tax may have to be transferred from not yet due "
	"to due. Try again, and check ERP-Germany if it happens again.",
	NO_INVOICE: "This payment from a customer names no invoice. A company taxed on payments received owes the tax it "
	"contains, and without an invoice that tax is not settled. Name the invoices the payment pays.",
	PAYOUT: "This voucher pays an amount out to a customer. How the tax of such a payout is corrected for a company "
	"taxed on payments received is not settled. Book it by hand in ERPNext.",
	JOURNAL_CUSTOMER: "A line of this journal entry books on {account} with a customer. A company taxed on payments "
	"received transfers the tax a customer's payment contains, which only a payment of sales invoices does. Describe "
	"it as a payment with the invoices it pays.",
}
# The rows of a payment carry this description, translated and filled in by the module that posts them; the name of
# the invoice stands as a word of its own, which is how a row is told to belong to it (named_invoices).
DESCRIPTION = "VAT transfer {invoice} {rate} %"
TEXTS = (*TEMPLATES.values(), DESCRIPTION)


@dataclass(frozen=True)
class ItemTaxDetail:
	"""An Item Wise Tax Detail of a tax row: the rate the row charges one line and the line's net amount it charges
	it on (taxable_amount), in the company currency."""

	rate: Decimal
	taxable: Decimal

	def __post_init__(self):
		object.__setattr__(self, "rate", money.to_decimal(self.rate))
		object.__setattr__(self, "taxable", money.to_decimal(self.taxable))


@dataclass(frozen=True)
class TaxRow:
	"""A row of the taxes of a sales invoice: its account, its amount in the company currency, its rate and kind,
	and its item-wise tax details. ERPNext 16.61.0 writes a detail at rate 0 for a line whose Item Tax Template sets
	the row's account to 0 and none for a line whose template marks the account not applicable
	(erpnext/controllers/taxes_and_totals.py, _get_tax_rate and get_current_tax_and_net_amount); neither line is
	taxed at the rate of the row."""

	account: str
	amount: Decimal
	rate: Decimal
	charge_type: str = ON_NET_TOTAL
	item_taxes: tuple[ItemTaxDetail, ...] = ()

	def __post_init__(self):
		object.__setattr__(self, "amount", money.to_decimal(self.amount))
		object.__setattr__(self, "rate", money.to_decimal(self.rate))
		object.__setattr__(self, "item_taxes", tuple(self.item_taxes))

	def taxed(self) -> Decimal:
		"""The net amount of the lines the row taxes at its rate."""
		return money.total(item.taxable for item in self.item_taxes if item.rate == self.rate)


@dataclass(frozen=True)
class Settlement:
	"""A Payment Ledger Entry of another voucher against the invoice: ``amount`` as the entry has it, negative where
	it lowers the outstanding amount; ``docstatus`` that of the voucher; ``deducted`` whether the voucher, a Payment
	Entry, has a deduction with an amount, so that it settles more or less than it receives."""

	voucher_type: str
	voucher_no: str
	amount: Decimal
	docstatus: int
	delinked: bool = False
	deducted: bool = False

	def __post_init__(self):
		object.__setattr__(self, "amount", money.to_decimal(self.amount))


@dataclass(frozen=True)
class TransferRow:
	"""A row of the taxes of a Payment Entry on an account of a pair; ``settles`` are the invoices the Payment Entry
	names in its references with their allocated amounts, ``docstatus`` that of the Payment Entry."""

	payment_entry: str
	docstatus: int
	account: str
	add_deduct: str
	amount: Decimal
	description: str
	settles: tuple[tuple[str, Decimal], ...] = ()

	def __post_init__(self):
		object.__setattr__(self, "amount", money.to_decimal(self.amount))

	@property
	def candidates(self) -> tuple[str, ...]:
		return tuple(name for name, _amount in self.settles)

	def settles_with_amount(self, invoice: str) -> bool:
		return any(name == invoice and money.to_decimal(amount) > 0 for name, amount in self.settles)


@dataclass(frozen=True)
class VatTransferDetails:
	"""What the transfer of the tax of one sales invoice depends on, in the company currency: its grand total, its
	net total (base_net_total), the total of its taxes and its tax rows, the other vouchers that settle it, the rows
	of payments that transfer its tax or name it, and what puts it out of the first version, among it the submitted
	credit notes against it, also those that keep their own outstanding amount and so settle nothing of it,
	``currency``, the invoice's own, which is to be ``company_currency``, and ``withdrawn``, what the voucher an
	assignment checks settles of the invoice, taken out of the settlements so that it is priced like a payment now."""

	invoice: str
	grand_total: Decimal
	net_total: Decimal
	total_taxes: Decimal
	taxes: tuple[TaxRow, ...]
	settlements: tuple[Settlement, ...] = ()
	transfer_rows: tuple[TransferRow, ...] = ()
	opening: bool = False
	pos: bool = False
	write_off: Decimal = money.ZERO
	rounding_adjustment: Decimal = money.ZERO
	credit_notes: tuple[str, ...] = ()
	currency: str = ""
	company_currency: str = ""
	withdrawn: Decimal = money.ZERO

	def __post_init__(self):
		for name in (
			"grand_total",
			"net_total",
			"total_taxes",
			"write_off",
			"rounding_adjustment",
			"withdrawn",
		):
			object.__setattr__(self, name, money.to_decimal(getattr(self, name)))


@dataclass(frozen=True)
class VatTransfer:
	"""What one payment transfers of the tax of one invoice on one pair."""

	invoice: str
	pair: VatTransferPair
	amount: Decimal

	def rows(self) -> tuple[tuple[str, str, Decimal], ...]:
		"""The two rows of the taxes of the Payment Entry: account, Deduct or Add, amount."""
		return ((self.pair.not_due, DEDUCT, self.amount), (self.pair.due, ADD, self.amount))

	def description_params(self) -> dict[str, str]:
		return {"invoice": self.invoice, "rate": _rate_text(self.pair.rate)}


@dataclass(frozen=True)
class Refusal:
	"""Why a payment is not booked with the transfer of its tax; the desk translates the template and fills it."""

	invoice: str
	code: str
	params: tuple[tuple[str, str], ...]

	@property
	def template(self) -> str:
		return TEMPLATES[self.code]

	def as_dict(self) -> dict:
		return {"code": self.code, "template": self.template, "params": dict(self.params)}


class _Refused(Exception):
	def __init__(self, refusal: Refusal):
		super().__init__(refusal.code)
		self.refusal = refusal


def _refuse(invoice: str, code: str, **params: str) -> _Refused:
	return _Refused(
		Refusal(invoice, code, tuple((({"invoice": invoice} if invoice else {}) | params).items()))
	)


def _rate_text(rate: Decimal) -> str:
	return f"{rate.normalize():f}"


def named_invoices(description: str, candidates: Iterable[str]) -> frozenset[str]:
	"""The candidates whose name is, exactly and with its case, one of the words of the description split at white
	space: "RE-1" is named neither in "RE-1-1" nor in "RE-1,"."""
	words = set(description.split())
	return frozenset(name for name in candidates if name in words)


def transfers_on(settings: Settings, day: date) -> bool:
	"""Whether a payment received on the day transfers the tax it contains."""
	return settings.taxation.on(day) == RECEIVED_CONSIDERATION


def needs_pairs(settings: Settings, day: date) -> bool:
	"""Whether the VAT transfer accounts decide something for a payment on the day: what it transfers, or, where the
	taxation of the day is unknown, whether it is refused."""
	return transfers_on(settings, day) or settings.taxation.on(day) in _UNKNOWN


def not_transferred(settings: Settings, day: date) -> bool:
	"""Whether the company marks itself as taxed on payments received on a site without ERP-Germany: its payments are
	booked without a transfer of tax, and it is told so."""
	return settings.taxation.on(day) == MARKED_CASH_ACCOUNTING


def unknown_refusal(
	names: Iterable[str], details: Mapping[str, VatTransferDetails], settings: Settings, day: date
) -> Refusal | None:
	"""Why a payment of the invoices is refused on a day whose taxation is unknown: the first invoice with tax on an
	account of the pairs, not yet due or due. None for invoices whose tax stands elsewhere, as those of a company
	without this split of its tax accounts do."""
	code = _UNKNOWN[settings.taxation.on(day)]
	params = {"date": day.isoformat()} if code == TAXATION_UNKNOWN else {}
	accounts = {account for pair in settings.vat_transfer_pairs for account in (pair.not_due, pair.due)}
	for name in names:
		if any(row.amount != 0 and row.account in accounts for row in details[name].taxes):
			return _refuse(name, code, **params).refusal
	return None


def payment_refusal(
	payment_type: str, party_type: str, invoices: int, settings: Settings, day: date
) -> Refusal | None:
	"""Why a payment another app describes is refused under received consideration before its invoices are looked at:
	an amount from a customer without an invoice, which carries tax nobody can compute yet, and a payout to a
	customer, which would have to correct tax. The workbench itself books neither."""
	if party_type != "Customer" or not transfers_on(settings, day):
		return None
	if payment_type != "Receive":
		return Refusal("", PAYOUT, ())
	return None if invoices else Refusal("", NO_INVOICE, ())


def line_refusal(
	party_type: str, account_type: str, account: str, settings: Settings, day: date
) -> Refusal | None:
	"""Why a line of a Journal Entry another app describes is refused under received consideration: with a customer on
	a receivable account it settles what the customer owes without the transfer, which only a Payment Entry carries."""
	if (party_type, account_type) != ("Customer", "Receivable") or not transfers_on(settings, day):
		return None
	return Refusal("", JOURNAL_CUSTOMER, (("account", account),))


def _computed(
	invoice: str, vat_share: VatShare, function: Callable[..., Decimal], *args, **values
) -> Decimal:
	"""The answer of one of ERP-Germany's functions. That a payment does not fit the tax that is left is refused as
	such; whatever else it raises is a failure of the app, and the payment is refused, not booked without its share."""
	try:
		return function(*args, **values)
	except vat_share.beyond_tax as beyond:
		raise _refuse(
			invoice, BEYOND_TAX, amount=money.text(beyond.amount), rest=money.text(beyond.rest)
		) from None
	except Exception:
		raise _refuse(invoice, APP_FAILED) from None


def _nothing_to_transfer(details: VatTransferDetails, settings: Settings) -> bool:
	"""An invoice without tax: no opening invoice, no tax in total, no tax row with an amount and none on an account
	of tax not yet due, as a tax-free export or an intra-community supply stands in ERPNext."""
	return (
		not details.opening
		and details.total_taxes == 0
		and all(row.amount == 0 and settings.vat_transfer_pair(row.account) is None for row in details.taxes)
	)


def has_tax_to_transfer(details: VatTransferDetails, settings: Settings) -> bool:
	"""Whether a payment of the invoice transfers tax or is refused for it, which a tax-free invoice never is."""
	return not _nothing_to_transfer(details, settings)


def carries(transfers: Sequence[VatTransfer], rows: Sequence[TransferRow]) -> bool:
	"""Whether the rows of a Payment Entry on the accounts of the pairs are exactly the rows of the transfers it
	should carry: per transfer one row that deducts its amount from the account not yet due and one that adds it to
	the due account, each naming exactly its invoice among those the Payment Entry settles, in any order."""
	expected = sorted(
		(account, add_deduct, amount, transfer.invoice)
		for transfer in transfers
		for account, add_deduct, amount in transfer.rows()
	)
	found = []
	for row in rows:
		names = named_invoices(row.description, row.candidates)
		if len(names) != 1:
			return False
		found.append((row.account, row.add_deduct, row.amount, next(iter(names))))
	return sorted(found) == expected


def bank_line_refusal(transfers: Sequence[VatTransfer], merged_heads: bool) -> Refusal | None:
	"""Why a payment with transfers is refused although its transfers are settled: ERPNext books the counter line of
	every row of a transfer on the bank account, and its bank reconciliation expects one General Ledger line of a
	Payment Entry on the bank account and adds up every line there on its own (docs/app.md). Only with similar
	account heads merged are the counter lines one line with the payment's; otherwise the payment counts as more
	than it moves, is never cleared and stays open for another bank transaction."""
	if transfers and not merged_heads:
		return Refusal("", UNMERGED, ())
	return None


def counted_over(lines: Iterable[tuple[str, Decimal, Decimal]]) -> str | None:
	"""The first account, in the order of the lines (account, debit, credit) of a voucher on bank accounts, on which
	ERPNext's bank reconciliation counts the voucher as more than it moves: it adds up |credit - debit| of each line
	on its own, so lines on one account that go both ways count what cancels out; None when every account counts
	exactly what it moves."""
	counted: dict[str, Decimal] = {}
	moved: dict[str, Decimal] = {}
	for account, debit, credit in lines:
		amount = money.to_decimal(debit) - money.to_decimal(credit)
		counted[account] = counted.get(account, money.ZERO) + abs(amount)
		moved[account] = moved.get(account, money.ZERO) + amount
	return next((account for account in counted if counted[account] != abs(moved[account])), None)


@dataclass
class _PairTax:
	"""The tax of an invoice on one pair and the net amount of the lines its rows tax at the pair's rate."""

	tax: Decimal = money.ZERO
	taxed: Decimal = money.ZERO


def _check_invoice(details: VatTransferDetails, settings: Settings) -> dict[VatTransferPair, _PairTax]:
	"""The tax of the invoice per pair, in the order of its rows, or the refusal of what the first version does not
	transfer. Each line is taxed on a row at the rate of its pair or not at all. An invoice in another currency than
	the company is refused first, also on a party account in the company currency, which ERPNext allows with
	allow_multi_currency_invoices_against_single_party_account and whose payment passes the currency checks of the
	allocation: its amounts in the company currency stand at the exchange rate of the invoice, and which rate converts
	a consideration in another currency for the tax due on its receipt (section 16 (6) UStG) is not settled."""
	name = details.invoice
	if details.currency != details.company_currency:
		raise _refuse(
			name, FOREIGN_CURRENCY, currency=details.currency, company_currency=details.company_currency
		)
	if details.opening:
		raise _refuse(name, OPENING)
	if details.rounding_adjustment != 0:
		raise _refuse(name, ROUNDING_ADJUSTMENT, amount=money.text(details.rounding_adjustment))
	if details.write_off != 0:
		raise _refuse(name, WRITE_OFF)
	if details.pos:
		raise _refuse(name, POS)
	if details.credit_notes:
		raise _refuse(name, CREDIT_NOTE, voucher=details.credit_notes[0])
	taxes: dict[VatTransferPair, Decimal] = {}
	for row in details.taxes:
		if row.charge_type != ON_NET_TOTAL:
			raise _refuse(name, ROW_KIND, account=row.account)
		pair = settings.vat_transfer_pair(row.account)
		if pair is None:
			code = DUE_ACCOUNT if settings.vat_transfer_due_pair(row.account) else ACCOUNT_WITHOUT_PAIR
			raise _refuse(name, code, account=row.account)
		if row.rate != pair.rate or any(item.rate not in (pair.rate, 0) for item in row.item_taxes):
			raise _refuse(name, RATE_DIFFERS, account=row.account, rate=_rate_text(pair.rate))
		found = taxes.setdefault(pair, _PairTax())
		found.tax += row.amount
		found.taxed += row.taxed()
	return taxes


def _earlier_payments(details: VatTransferDetails) -> dict[str, Decimal]:
	"""The amount each other voucher settles of the invoice, by voucher, after the rule of settlements: entries of
	cancelled vouchers do not count, with or without the immutable ledger (ERPNext delinks the entry and writes its
	reversal delinked, or keeps both, which cancel out); the others are added per voucher, and a voucher that comes
	to nothing does not count. Only Payment Entries without deductions remain: what such a payment settled is what it
	received, the amount the share of its tax is checked against (see _deductions_refused)."""
	totals: dict[tuple[str, str], Decimal] = {}
	deducted: set[tuple[str, str]] = set()
	for entry in details.settlements:
		if entry.docstatus == CANCELLED:
			continue
		if entry.delinked:
			raise _refuse(details.invoice, UNRECONCILED, voucher=entry.voucher_no)
		key = (entry.voucher_type, entry.voucher_no)
		totals[key] = totals.get(key, money.ZERO) - entry.amount
		if entry.deducted:
			deducted.add(key)
	payments = {}
	for (voucher_type, voucher), amount in totals.items():
		if amount == 0:
			continue
		if voucher_type == SALES_INVOICE:
			raise _refuse(details.invoice, CREDIT_NOTE, voucher=voucher)
		if voucher_type != PAYMENT_ENTRY:
			raise _refuse(details.invoice, EARLIER_SETTLEMENT, voucher=voucher)
		if (voucher_type, voucher) in deducted:
			raise _refuse(details.invoice, EARLIER_DEDUCTIONS, voucher=voucher)
		payments[voucher] = amount
	return payments


def _earlier_rows(
	details: VatTransferDetails, selected: tuple[str, ...], payments: Mapping[str, Decimal]
) -> list[TransferRow]:
	"""The rows of earlier payments that transfer the tax of the invoice, after the rule of attribution; anything
	else that names the invoice or stands in a payment of it without naming exactly one invoice is refused."""
	name = details.invoice
	found = []
	for row in details.transfer_rows:
		if row.docstatus == CANCELLED:
			continue
		names = named_invoices(row.description, (*row.candidates, *selected))
		if name not in names:
			if row.settles_with_amount(name) and len(names) != 1:
				raise _refuse(name, UNCLEAR, voucher=row.payment_entry)
			continue
		if len(names) != 1:
			raise _refuse(name, UNCLEAR, voucher=row.payment_entry)
		if row.docstatus == DRAFT:
			raise _refuse(name, OPEN_DRAFT, voucher=row.payment_entry)
		if not row.settles_with_amount(name) or row.payment_entry not in payments:
			raise _refuse(name, ORPHAN_ROW, voucher=row.payment_entry)
		found.append(row)
	return found


def _transferred(
	details: VatTransferDetails,
	pair: VatTransferPair,
	tax: Decimal,
	payments: Mapping[str, Decimal],
	rows: list[TransferRow],
	allocated: Decimal,
	vat_share: VatShare,
) -> Decimal:
	"""What the earlier payments of an invoice taxed in full on one pair transferred. Each payment carries one row
	that deducts from the account not yet due and one that adds the same amount to the due account; the amount is the
	share of what the payment settled rounded to the cent, or, once, the rest of the tax of the invoice when that
	payment settled it: the tax less the shares of the other payments rounded one by one, this one of ``allocated``
	among them, or the tax less the share of what was left to pay rounded, which is what is left after one part
	payment cancelled since. An earlier payment can have settled the invoice only when what is open now was settled
	when it was booked and reopened since: by a cancelled payment, or by the voucher an assignment checks
	(``withdrawn``). The facts carry no order of the vouchers, so a cancellation counts as reopened even when it came
	before the earlier payments; the transfers of the invoice then still add up to its tax, but a cent can stand with
	another payment than the rule would put it. A payment without these two rows is refused as one without its transfer; one whose rows
	carry another amount, such as a share a cent off, is refused with that amount, so the sentence can send this
	payment to a booking by hand as well."""

	def share_of(amount: Decimal) -> Decimal:
		return _computed(details.invoice, vat_share, vat_share.tax_share, amount, pair.rate)

	gross = details.grand_total
	reopened = details.withdrawn + money.total(
		-entry.amount for entry in details.settlements if entry.docstatus == CANCELLED and entry.amount < 0
	)
	may_close = gross - money.total(payments.values()) <= reopened
	closing_seen = False
	total = money.ZERO
	for voucher, settled in payments.items():
		own = [row for row in rows if row.payment_entry == voucher]
		deducted = money.total(r.amount for r in own if (r.account, r.add_deduct) == (pair.not_due, DEDUCT))
		added = money.total(r.amount for r in own if (r.account, r.add_deduct) == (pair.due, ADD))
		kinds = {(row.account, row.add_deduct) for row in own}
		expected = len(own) == 2 and kinds == {(pair.not_due, DEDUCT), (pair.due, ADD)} and deducted == added
		exact = deducted == share_of(settled)
		others = money.total(
			share_of(amount)
			for amount in (*(each for other, each in payments.items() if other != voucher), allocated)
		)
		closing = may_close and deducted in (
			tax - others,
			tax - share_of(gross - settled),
		)
		if not expected:
			raise _refuse(details.invoice, EARLIER_WITHOUT_TRANSFER, voucher=voucher)
		if not (exact or (closing and not closing_seen)):
			raise _refuse(
				details.invoice,
				EARLIER_NOT_EXACT,
				voucher=voucher,
				amount=money.text(deducted),
				settled=money.text(settled),
				rate=_rate_text(pair.rate),
			)
		closing_seen = closing_seen or not exact
		total += deducted
	return total


def _transfers(
	share: Share,
	details: VatTransferDetails,
	settings: Settings,
	selected: tuple[str, ...],
	vat_share: VatShare,
) -> list[VatTransfer]:
	"""What the payment transfers of the tax of one invoice: first the refusals, then the share. The share rate /
	(100 + rate) of an amount paid is the tax it contains only when the whole invoice is net amount plus tax at that
	rate: a single pair carries tax or taxes a line, and its rows tax lines worth the net total of the invoice at its
	rate. Otherwise only a payment that settles the invoice at once is transferred, with the whole tax of each pair.
	No transfer goes beyond the tax not yet transferred or below nothing."""
	name = details.invoice
	taxes = _check_invoice(details, settings)
	payments = _earlier_payments(details)
	rows = _earlier_rows(details, selected, payments)
	settles = share.remainder == 0
	carried = {pair: found for pair, found in taxes.items() if found.tax != 0 or found.taxed != 0}
	if not carried:
		# Nothing is taxed on a pair, so the share of every payment is nothing, and so is the transfer it carries.
		if rows:
			raise _refuse(name, EARLIER_WITHOUT_TRANSFER, voucher=rows[0].payment_entry)
		return []
	(pair, found), *others = carried.items()
	if others or found.taxed != details.net_total:
		if not settles or payments:
			if others:
				raise _refuse(name, SEVERAL_RATES_PARTIAL)
			raise _refuse(name, PARTLY_TAXED, rate=_rate_text(pair.rate))
		return [VatTransfer(name, each, value.tax) for each, value in carried.items() if value.tax != 0]
	amount = _computed(
		name,
		vat_share,
		vat_share.tax_of_payment,
		share.allocated,
		pair.rate,
		tax=found.tax,
		transferred=_transferred(details, pair, found.tax, payments, rows, share.allocated, vat_share),
		settles=settles,
	)
	return [VatTransfer(name, pair, amount)] if amount != 0 else []


def _deductions_refused(relevant: Sequence[Share], deducted: bool) -> None:
	"""Refuses a payment that settles more or less of its invoices than it receives: a Payment Entry with deductions
	(``deducted``), or a share settled in part by an adjustment. The share of tax is taken from the amount received
	(section 13 (1) no. 1 (b) UStG: the tax is due when the consideration is received), and whether a deduction lowers
	the consideration, as an early payment discount does (section 17 (1) UStG), or is a cost of the company, such as
	a fee a payment service keeps, decides the tax the payment contains and is not settled; the workbench refuses
	the discount for a company taxed on payments received (discount.CASH_ACCOUNTING) and books no other deduction
	on a sales invoice."""
	adjusted = next((share for share in relevant if share.adjustments), None)
	if relevant and (deducted or adjusted):
		raise _refuse((adjusted or relevant[0]).invoice.name, DEDUCTIONS)


def vat_transfers(
	result: Allocation,
	details: Mapping[str, VatTransferDetails],
	settings: Settings,
	day: date,
	vat_share: VatShare,
	deducted: bool = False,
) -> tuple[VatTransfer, ...] | Refusal:
	"""What the payment received on ``day`` transfers, per invoice in the order chosen and per pair in the order of
	the invoice's tax rows, or why it is refused. Nothing for a company not taxed on payments received on that day and
	for a payment to purchase invoices, whose input tax follows its own rules; on a day whose taxation is unknown it is
	refused when the tax of an invoice stands on an account of the pairs (unknown_refusal). ``vat_share`` are
	ERP-Germany's functions, needed only for an invoice with tax to transfer; ``details`` are keyed by the name of each sales invoice of the
	payment, and ``deducted`` says that the payment, a Payment Entry booked beside the workbench, has deductions. A
	company taxed on payments received without VAT transfer accounts gets a payment refused as soon as one of its
	invoices has tax to transfer, before any other refusal, since only the pairs tell what is to be transferred:
	booked without its transfer, the payment would leave due tax on the account not yet due."""
	if not needs_pairs(settings, day) or result.doctype != SALES_INVOICE:
		return ()
	names = [share.invoice.name for share in result.shares]
	if set(names) - set(details):
		raise ValueError("the details of every invoice of the payment are given")
	if not transfers_on(settings, day):
		return unknown_refusal(names, details, settings, day) or ()
	selected = tuple(names)
	relevant = [
		share for share in result.shares if not _nothing_to_transfer(details[share.invoice.name], settings)
	]
	if relevant and not settings.vat_transfer_pairs:
		return Refusal("", NO_PAIRS, ())
	if relevant and vat_share.unavailable:
		return _refuse(relevant[0].invoice.name, _UNKNOWN[vat_share.unavailable]).refusal
	try:
		_deductions_refused(relevant, deducted)
		if relevant and result.unallocated > 0:
			raise _refuse("", UNALLOCATED)
		found = []
		for share in relevant:
			found += _transfers(share, details[share.invoice.name], settings, selected, vat_share)
	except _Refused as refused:
		return refused.refusal
	return tuple(found)
