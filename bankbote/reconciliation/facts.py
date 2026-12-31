"""The facts the reconciliation works on, without Frappe: a bank row, an open invoice with the details its early
payment discount needs, a posted voucher, an own bank account, a bank account of a party and the settings with
their discount accounts. A module with Frappe fills them from the site; everything
after that is pure.

A fact the site does not have, because the field does not exist or the value was never delivered, is UNKNOWN; a
fact the site has without a value is the empty text "". The two are never the same: a view shows the first as
"Not known", and no reason is ever built on either. Amounts may be given as the floats Frappe delivers; they are
kept as exact decimals (money.py)."""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from enum import Enum

from bankbote.reconciliation import money, safe_pattern


class Unknown(Enum):
	UNKNOWN = "unknown"

	def __repr__(self) -> str:
		return "UNKNOWN"


UNKNOWN = Unknown.UNKNOWN

type Known[T] = T | Unknown

IN = "in"
OUT = "out"
DIRECTIONS = (IN, OUT)

SALES_INVOICE = "Sales Invoice"
PURCHASE_INVOICE = "Purchase Invoice"
PAYMENT_ENTRY = "Payment Entry"
JOURNAL_ENTRY = "Journal Entry"
BANK_TRANSACTION = "Bank Transaction"
INVOICE_DIRECTIONS = {SALES_INVOICE: IN, PURCHASE_INVOICE: OUT}

# The side of an early payment discount: granted to a customer on a Sales Invoice, received from a supplier on a
# Purchase Invoice. The values are those of the Select field of a Reconciliation Discount Account.
GRANTED = "Granted to customers"
RECEIVED = "Received from suppliers"
DISCOUNT_SIDES = {SALES_INVOICE: GRANTED, PURCHASE_INVOICE: RECEIVED}
# What a row of the discount accounts is looked up by: the tax account of a tax row of the invoice, or, for an
# invoice line without tax, the line's own income or expense account.
BY_TAX_ACCOUNT = "Tax Account"
BY_ACCOUNT_WITHOUT_TAX = "Account Without Tax"

# The values ERPNext gives the fields of a payment term and a tax row (payment_schedule.json,
# purchase_taxes_and_charges.json at v16.61.0).
PERCENTAGE = "Percentage"
AMOUNT = "Amount"
DISCOUNT_TYPES = (PERCENTAGE, AMOUNT)
ON_NET_TOTAL = "On Net Total"
TOTAL = "Total"

# The connector gives an account of a payment service this account number (docs/architecture.md, PayPal source).
PAYMENT_SERVICE_PREFIX = "PAYPAL:"


def is_known(value: object) -> bool:
	return value is not UNKNOWN


def has_value(value: Known[str]) -> bool:
	"""A known text with content; neither unknown nor empty can carry a reason."""
	return is_known(value) and bool(value.strip())


def normalise_iban(iban: str) -> str:
	return "".join(iban.split()).upper()


def group_iban(iban: str) -> str:
	"""The IBAN in full, in upper case and in groups of four characters, as it is read and checked."""
	normalised = normalise_iban(iban)
	return " ".join(normalised[start : start + 4] for start in range(0, len(normalised), 4))


def _exact(instance: object, *names: str) -> None:
	for name in names:
		object.__setattr__(instance, name, money.to_decimal(getattr(instance, name)))


@dataclass(frozen=True)
class BankRow:
	"""A submitted Bank Transaction. ``unallocated`` is ERPNext's unallocated amount; ``fields`` holds the app's
	structured bank data (bank_transaction_fields.py) the site has, by field name. ``reserved_by`` names a draft
	voucher that carries the row as its reference and ``reserved_doctype`` its DocType ("" when it is not known); ``hold_note`` is the note of an open assignment, None if the
	row is not on hold."""

	name: str
	bank_account: str
	date: date
	deposit: Decimal
	withdrawal: Decimal
	unallocated: Decimal
	currency: str
	description: Known[str] = UNKNOWN
	reference_number: Known[str] = UNKNOWN
	counterparty_name: Known[str] = UNKNOWN
	counterparty_iban: Known[str] = UNKNOWN
	transaction_id: Known[str] = UNKNOWN
	transaction_type: Known[str] = UNKNOWN
	party_type: Known[str] = UNKNOWN
	party: Known[str] = UNKNOWN
	fields: tuple[tuple[str, str], ...] = ()
	reserved_by: str = ""
	reserved_doctype: str = ""
	hold_note: str | None = None

	def __post_init__(self):
		_exact(self, "deposit", "withdrawal", "unallocated")
		if self.deposit < 0 or self.withdrawal < 0 or (self.deposit > 0) == (self.withdrawal > 0):
			raise ValueError("a bank row is either a deposit or a withdrawal")
		if not 0 <= self.unallocated <= self.amount:
			raise ValueError("the unallocated amount of a bank row lies between 0 and its amount")

	@property
	def direction(self) -> str:
		return IN if self.deposit > 0 else OUT

	@property
	def amount(self) -> Decimal:
		return self.deposit if self.deposit > 0 else self.withdrawal

	@property
	def allocated(self) -> Decimal:
		return self.amount - self.unallocated

	def field(self, fieldname: str) -> Known[str]:
		return dict(self.fields).get(fieldname, UNKNOWN)

	@property
	def texts(self) -> tuple[str, ...]:
		"""The texts searched for numbers and references, each on its own so that nothing spans two of them."""
		return tuple(text for text in (self.description, self.reference_number) if is_known(text))


@dataclass(frozen=True)
class PaymentTerm:
	"""A row of the payment schedule of an invoice, in the invoice's currency. ``discount`` is a percentage or an
	amount according to ``discount_type``, 0 without an early payment discount; ``discount_date`` is its last day;
	``discounted_amount`` the discount ERPNext already counts as taken on the term."""

	outstanding: Decimal
	discount_type: str = PERCENTAGE
	discount: Decimal = Decimal(0)
	discount_date: date | None = None
	discounted_amount: Decimal = Decimal(0)

	def __post_init__(self):
		_exact(self, "outstanding", "discount", "discounted_amount")
		if self.discount_type not in DISCOUNT_TYPES:
			raise ValueError("the discount of a payment term is a percentage or an amount")
		if self.discount < 0:
			raise ValueError("the discount of a payment term is not negative")


@dataclass(frozen=True)
class InvoiceTax:
	"""A row of the tax table of an invoice. ``deduct`` is a row of a Purchase Invoice whose add_deduct_tax is
	"Deduct"; ``category`` is that of a Purchase Invoice, "Total" for a Sales Invoice, which has none."""

	account: str
	rate: Decimal
	deduct: bool = False
	charge_type: str = ON_NET_TOTAL
	category: str = TOTAL

	def __post_init__(self):
		_exact(self, "rate")


@dataclass(frozen=True)
class ItemTax:
	"""What one tax row charges on one invoice line, from the invoice's item-wise tax details: ``tax`` is the
	position of the row in the invoice's taxes, ``amount`` the tax as the row computes it, positive also on a row
	that deducts."""

	tax: int
	rate: Decimal
	amount: Decimal

	def __post_init__(self):
		_exact(self, "rate", "amount")


@dataclass(frozen=True)
class InvoiceItem:
	"""An invoice line: its income or expense account and that account's number ("" without one), its net amount
	in the company currency after any discount on the whole invoice (base_net_amount), and the taxes on it."""

	account: str
	account_number: str
	net: Decimal
	taxes: tuple[ItemTax, ...] = ()

	def __post_init__(self):
		_exact(self, "net")


@dataclass(frozen=True)
class InvoiceDetails:
	"""What an early payment discount on an invoice depends on. ``credited`` is the total of the credit notes
	against the invoice; ``cash_discount`` is a discount on the whole invoice marked as cash or non-trade discount;
	``withholding_tax`` a tax withheld on the invoice; ``cost_center`` the invoice's own; ``invoice_currency`` the
	currency the invoice is written in, which may differ from that of its party account ("" when not read)."""

	grand_total: Decimal
	company_currency: str
	terms: tuple[PaymentTerm, ...]
	taxes: tuple[InvoiceTax, ...] = ()
	items: tuple[InvoiceItem, ...] = ()
	credited: Decimal = Decimal(0)
	rounding_adjustment: Decimal = Decimal(0)
	cash_discount: bool = False
	withholding_tax: bool = False
	cost_center: str = ""
	invoice_currency: str = ""

	def __post_init__(self):
		_exact(self, "grand_total", "credited", "rounding_adjustment")
		for item in self.items:
			if any(not 0 <= tax.tax < len(self.taxes) for tax in item.taxes):
				raise ValueError("the taxes of an invoice line are rows of the invoice's taxes")


@dataclass(frozen=True)
class OpenInvoice:
	"""A submitted Sales or Purchase Invoice with an outstanding amount. ``bill_no`` is the supplier's invoice
	number of a Purchase Invoice and UNKNOWN for a Sales Invoice; ``due_date`` is None when there is none.
	``details`` holds what an early payment discount needs; None when the site did not read them, and then no
	discount is offered. ``invoice_date`` is the date printed on the document where it differs from the posting
	date (the supplier's bill date of a Purchase Invoice), None without one; ``opening`` marks an opening item.
	``issued`` is the day the invoice existed from: its invoice date, else its posting date."""

	doctype: str
	name: str
	party_type: str
	party: str
	party_name: str
	party_account: str
	posting_date: date
	due_date: date | None
	currency: str
	outstanding: Decimal
	bill_no: Known[str] = UNKNOWN
	details: InvoiceDetails | None = None
	invoice_date: date | None = None
	opening: bool = False

	def __post_init__(self):
		if self.doctype not in INVOICE_DIRECTIONS:
			raise ValueError("an open invoice is a Sales Invoice or a Purchase Invoice")
		_exact(self, "outstanding")

	@property
	def direction(self) -> str:
		return INVOICE_DIRECTIONS[self.doctype]

	@property
	def issued(self) -> date:
		return self.invoice_date or self.posting_date

	@property
	def discount_side(self) -> str:
		return DISCOUNT_SIDES[self.doctype]


@dataclass(frozen=True)
class PostedVoucher:
	"""A submitted Payment Entry or Journal Entry on the ledger account of the bank account, not yet cleared.
	``direction`` is that of its line on the bank's ledger account; ``reference_no`` is the reference number of a
	Payment Entry or the ``cheque_no`` of a Journal Entry."""

	doctype: str
	name: str
	posting_date: date
	direction: str
	amount: Decimal
	currency: str
	reference_no: str = ""
	party_type: str = ""
	party: str = ""
	party_name: str = ""

	def __post_init__(self):
		if self.direction not in DIRECTIONS:
			raise ValueError("the direction of a voucher is in or out")
		_exact(self, "amount")


@dataclass(frozen=True)
class OwnBankAccount:
	"""A Bank Account of the company; ``account_number`` is its Bank Account No."""

	name: str
	gl_account: str
	iban: Known[str] = UNKNOWN
	account_number: Known[str] = UNKNOWN

	@property
	def is_payment_service(self) -> bool:
		return is_known(self.account_number) and "".join(self.account_number.split()).upper().startswith(
			PAYMENT_SERVICE_PREFIX
		)


@dataclass(frozen=True)
class PartyBankAccount:
	"""A Bank Account of an enabled customer or supplier of the company."""

	party_type: str
	party: str
	party_name: str
	iban: str


@dataclass(frozen=True)
class PartyNames:
	"""The names a customer or supplier goes by: its name and the aliases ERPNext keeps for it (the field Alias
	of Customer and Supplier)."""

	party_type: str
	party: str
	party_name: str
	aliases: tuple[str, ...] = ()


@dataclass(frozen=True)
class DiscountAccount:
	"""A row of the discount accounts of the Reconciliation Settings: for the ``side``, invoices whose tax row
	books on ``tax_account``, or invoice lines without tax on ``item_account``, have the net part of their early
	payment discount booked on ``discount_account``. With ``use_item_account``, which is only for discounts received
	and keyed by a tax account, the net part goes to the account of the invoice line instead."""

	side: str
	tax_account: str = ""
	item_account: str = ""
	discount_account: str = ""
	use_item_account: bool = False

	def __post_init__(self):
		if self.side not in (GRANTED, RECEIVED):
			raise ValueError("a discount account is for discounts granted or received")
		if bool(self.tax_account) == bool(self.item_account):
			raise ValueError("a discount account is keyed by a tax account or by an account without tax")
		if bool(self.discount_account) == self.use_item_account:
			raise ValueError("a discount account books on its own account or on the account of the line")
		if self.use_item_account and (self.side != RECEIVED or not self.tax_account):
			raise ValueError(
				"only a discount received, keyed by a tax account, books on the account of the line"
			)

	@property
	def key(self) -> str:
		return self.tax_account or self.item_account


# How the company is taxed for VAT on a day. With ERP-Germany, as its tax regime of the company records it: on agreed
# consideration, on payments received (cash accounting, section 20 UStG), or not recorded for that day. Without it,
# as the box of the Reconciliation Settings says: marked as taxed on payments received, or not marked.
AGREED_CONSIDERATION = "agreed_consideration"
RECEIVED_CONSIDERATION = "received_consideration"
TAXATION_UNKNOWN = "taxation_unknown"
MARKED_CASH_ACCOUNTING = "marked_cash_accounting"
NO_TAX_REGIME_APP = "no_tax_regime_app"
# ERP-Germany is installed but does not give the tax regime: a release older than the first one that contains it, or
# it failed. Either way the day is unknown.
TAX_REGIME_APP_TOO_OLD = "tax_regime_app_too_old"
TAX_REGIME_APP_FAILED = "tax_regime_app_failed"
_VAT_TAXATION = {
	"Agreed Consideration": AGREED_CONSIDERATION,
	"Received Consideration": RECEIVED_CONSIDERATION,
}


def taxation_of(row: Mapping | None) -> str:
	"""The taxation of a row of ERP-Germany's tax regime; no row, or one without its kind of VAT taxation, is
	unknown."""
	return _VAT_TAXATION.get((row or {}).get("vat_taxation") or "", TAXATION_UNKNOWN)


@dataclass(frozen=True)
class Taxation:
	"""How the company is taxed for VAT on a day, from exactly one source. ``recorded`` says that an app on the site
	records the tax regime (ERP-Germany); ``rows`` are the rows it gives for the range a request looks at, and
	``regime_on``, its own rule for a day (erp_germany.identity_rules.regime_on), picks the row of a day or None for
	unknown. ``unavailable`` says that the installed app does not give it (TAX_REGIME_APP_TOO_OLD or
	TAX_REGIME_APP_FAILED); every day is then that answer, as is a day whose rule raises. Without the app,
	``cash_accounting``, the box of the settings, answers every day."""

	rows: tuple[Mapping, ...] = ()
	regime_on: Callable[[Sequence[Mapping], date], Mapping | None] | None = None
	recorded: bool = False
	cash_accounting: bool = False
	unavailable: str = ""

	def __post_init__(self):
		if self.unavailable not in ("", TAX_REGIME_APP_TOO_OLD, TAX_REGIME_APP_FAILED):
			raise ValueError("the app is too old or failed")
		if self.recorded and self.regime_on is None and not self.unavailable:
			raise ValueError("the tax regime of an app is read with the app's rule for a day")

	def on(self, day: date) -> str:
		if not self.recorded:
			return MARKED_CASH_ACCOUNTING if self.cash_accounting else NO_TAX_REGIME_APP
		if self.unavailable:
			return self.unavailable
		try:
			row = self.regime_on(self.rows, day)
		except Exception:
			return TAX_REGIME_APP_FAILED
		return taxation_of(row)


@dataclass(frozen=True)
class VatShare:
	"""ERP-Germany's functions for the tax a payment contains (erp_germany.vat_share), looked up when they are needed
	and passed in, so that the books and the VAT return take the share from one place: ``tax_share`` of an amount at a
	rate, ``tax_of_payment``, what a payment carries of an invoice's tax, and ``beyond_tax``, the exception it raises
	when that does not fit what is left. Or ``unavailable`` says why they are not there (TAX_REGIME_APP_TOO_OLD or
	TAX_REGIME_APP_FAILED)."""

	tax_share: Callable[[Decimal, Decimal], Decimal] | None = None
	tax_of_payment: Callable[..., Decimal] | None = None
	beyond_tax: type[Exception] | None = None
	unavailable: str = ""

	def __post_init__(self):
		if self.unavailable not in ("", TAX_REGIME_APP_TOO_OLD, TAX_REGIME_APP_FAILED):
			raise ValueError("the app is too old or failed")
		if not self.unavailable and None in (self.tax_share, self.tax_of_payment, self.beyond_tax):
			raise ValueError("the share of tax is computed by the functions of the app")


@dataclass(frozen=True)
class VatTransferPair:
	"""A row of the VAT transfer accounts of the Reconciliation Settings: the output tax a company taxed on payments
	received books on ``not_due`` with its invoices is transferred to ``due`` as the payments come in. ``rate`` is the
	tax rate of both accounts in percent."""

	not_due: str
	due: str
	rate: Decimal

	def __post_init__(self):
		_exact(self, "rate")
		if self.rate <= 0:
			raise ValueError("the rate of a VAT transfer pair is above zero")
		if self.not_due == self.due:
			raise ValueError("a VAT transfer pair has two accounts")


@dataclass(frozen=True)
class Settings:
	"""The Reconciliation Settings of a company. A pattern, when set, is a pattern of the family's safe subset
	(safe_pattern) an invoice number must match completely, ignoring case, before it is looked for in a text. ``payment_service_ibans`` are the IBANs a payment
	service uses on the bank statement for transfers to and from its balance. ``discount_accounts`` are the rows of
	the table of discount accounts; ``taxation`` says how the company is taxed for VAT on each bank day, which decides
	whether an early payment discount is booked and whether a payment to a sales invoice transfers its tax from not
	yet due to due. ``vat_transfer_pairs`` are the rows of the VAT transfer accounts that transfer needs; an account
	is in one of them at most. A company taxed on payments received may have no pairs: its payments with tax to
	transfer are refused, not booked without it."""

	transfer_window_days: int = 5
	transit_account: str = ""
	fee_account: str = ""
	sales_invoice_pattern: str = ""
	purchase_invoice_pattern: str = ""
	payment_service_ibans: frozenset[str] = field(default_factory=frozenset)
	discount_accounts: tuple[DiscountAccount, ...] = ()
	taxation: Taxation = field(default_factory=Taxation)
	vat_transfer_pairs: tuple[VatTransferPair, ...] = ()

	def __post_init__(self):
		if self.transfer_window_days < 0:
			raise ValueError("the transfer window is zero days or more")
		for pattern in (self.sales_invoice_pattern, self.purchase_invoice_pattern):
			if pattern:
				try:
					safe_pattern.check(pattern)
				except safe_pattern.PatternError:
					raise ValueError("an invoice pattern is in the family's safe subset") from None
		object.__setattr__(
			self,
			"payment_service_ibans",
			frozenset(normalise_iban(iban) for iban in self.payment_service_ibans),
		)
		keys = [(row.side, row.key) for row in self.discount_accounts]
		if len(keys) != len(set(keys)):
			raise ValueError("a side and an account have one discount account")
		accounts = [account for pair in self.vat_transfer_pairs for account in (pair.not_due, pair.due)]
		if len(accounts) != len(set(accounts)):
			raise ValueError("an account is in one VAT transfer pair at most")

	def vat_transfer_pair(self, not_due: str) -> VatTransferPair | None:
		return next((pair for pair in self.vat_transfer_pairs if pair.not_due == not_due), None)

	def vat_transfer_due_pair(self, due: str) -> VatTransferPair | None:
		return next((pair for pair in self.vat_transfer_pairs if pair.due == due), None)

	def discount_account(self, side: str, key: str) -> DiscountAccount | None:
		return next((row for row in self.discount_accounts if (row.side, row.key) == (side, key)), None)
