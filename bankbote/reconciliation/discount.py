"""The early payment discount of a payment to invoices, without Frappe (docs/reconciliation.md, "Early payment
discount").

A discount is offered only in the plain case: one discount term, the bank date within its period, nothing of the
invoice paid, credited or discounted before, and a payment of exactly the outstanding amounts less the discounts.
Everything else is refused with a stable code and a sentence that points to a manual voucher. After its period a
discount is the person's decision: when the amount is exactly the outstanding amounts less it, the refusal offers it,
and it is taken only for the invoices the person names as accepted.

The discount D of an invoice is spread over the groups of its lines that carry the same tax rows, in proportion to
their gross amounts, to the cent and with the cents left over going to the largest remainders. The parts of all
invoices of one payment are added per group before each sum is split into its net part and its tax, so that the
tax of a voucher stays within one cent of its net part times the rate. The net part is booked on the discount
account of the group's key, the tax on the tax accounts of the invoice: a row that deducts, as with reverse charge
or an intra-community acquisition, is corrected the other way."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_FLOOR, ROUND_HALF_UP, Context, Decimal

from bankbote.reconciliation import allocation, facts, money
from bankbote.reconciliation.allocation import Adjustment, Allocation
from bankbote.reconciliation.facts import (
	AMOUNT,
	IN,
	ON_NET_TOTAL,
	TOTAL,
	BankRow,
	InvoiceDetails,
	InvoiceItem,
	InvoiceTax,
	OpenInvoice,
	PaymentTerm,
	Settings,
)

NET = "early_payment_discount"
TAX = "early_payment_discount_tax"

CASH_ACCOUNTING = "discount_cash_accounting"
RECEIVED_CONSIDERATION = "discount_received_consideration"
TAXATION_UNKNOWN = "discount_taxation_unknown"
TAX_REGIME_APP_TOO_OLD = "discount_tax_regime_app_too_old"
TAX_REGIME_APP_FAILED = "discount_tax_regime_app_failed"
FOREIGN_CURRENCY = "discount_foreign_currency"
SEVERAL_TERMS = "discount_several_terms"
ALREADY_DISCOUNTED = "discount_already_taken"
NO_DISCOUNT_DATE = "discount_without_date"
PERIOD_ENDED = "discount_period_ended"
PERIOD_ENDED_OFFERED = "discount_period_ended_offered"
CREDIT_NOTE = "discount_after_credit_note"
EARLIER_PAYMENT = "discount_after_payment"
INSTALMENTS = "discount_instalments"
ROUNDED_TOTAL = "discount_rounded_total"
INVOICE_DISCOUNT = "discount_on_cash_discount"
WITHHOLDING_TAX = "discount_withholding_tax"
TAX_ROW_KIND = "discount_tax_row_kind"
MIXED_TAXES = "discount_mixed_taxes"
LINES_DO_NOT_ADD_UP = "discount_lines_do_not_add_up"
DISCOUNT_TOO_HIGH = "discount_too_high"
NO_ACCOUNT = "discount_no_account"
NOT_REVERSE_CHARGE = "discount_not_reverse_charge"
PARTIAL_PAYMENT = "discount_partial_payment"
AMOUNT_MISMATCH = "discount_amount_mismatch"

_MANUAL = "If a discount applies, book it with a manual voucher."
TEMPLATES = {
	CASH_ACCOUNTING: "No early payment discount is booked for a company taxed on payments received (cash "
	"accounting). " + _MANUAL,
	RECEIVED_CONSIDERATION: "On {date} the company is taxed on payments received (cash accounting), as its tax "
	"regime in ERP-Germany says; no early payment discount is booked. " + _MANUAL,
	TAXATION_UNKNOWN: "ERP-Germany records no tax regime of the company for {date}, so no early payment discount is "
	"booked. Add the period to the Tax Regime of the company (tab Legal and Tax), or book the discount with a "
	"manual voucher.",
	TAX_REGIME_APP_TOO_OLD: "The installed ERP-Germany does not give the tax regime of the company: it is older than "
	"the first release that contains it, so no early payment discount is booked. Update ERP-Germany, or book the "
	"discount with a manual voucher.",
	TAX_REGIME_APP_FAILED: "ERP-Germany could not give the tax regime of the company for {date}, so no early "
	"payment discount is booked. " + _MANUAL,
	FOREIGN_CURRENCY: "Invoice {invoice} is in another currency than the company; an early payment discount is "
	"booked only in the company currency. " + _MANUAL,
	SEVERAL_TERMS: "Invoice {invoice} has more than one early payment discount in its payment schedule. "
	+ _MANUAL,
	ALREADY_DISCOUNTED: "An early payment discount is already booked on invoice {invoice}.",
	NO_DISCOUNT_DATE: "The early payment discount of invoice {invoice} has no last day. " + _MANUAL,
	PERIOD_ENDED: "The early payment discount of invoice {invoice} ran until {date}; the bank date is later, so "
	"no discount is booked. " + _MANUAL,
	PERIOD_ENDED_OFFERED: "The early payment discount of {discount} on invoice {invoice} ran until {date}; the bank "
	"date is later, and the amount is the outstanding amount less this discount. Take the discount only if the other "
	"party accepts it; otherwise the rest stays open, or book it with a manual voucher.",
	CREDIT_NOTE: "Invoice {invoice} has a credit note; no early payment discount is booked after a credit note. "
	+ _MANUAL,
	EARLIER_PAYMENT: "Part of invoice {invoice} is already paid or settled; no early payment discount is booked "
	"after a partial payment. " + _MANUAL,
	INSTALMENTS: "Invoice {invoice} is payable in instalments; no early payment discount is booked on an "
	"instalment. " + _MANUAL,
	ROUNDED_TOTAL: "The total of invoice {invoice} is rounded; no early payment discount is booked on a rounded "
	"total. " + _MANUAL,
	INVOICE_DISCOUNT: "Invoice {invoice} carries a cash or non-trade discount already. " + _MANUAL,
	WITHHOLDING_TAX: "Tax is withheld on invoice {invoice}. " + _MANUAL,
	TAX_ROW_KIND: "The tax row on {account} of invoice {invoice} is not calculated on the net total, or counts "
	"towards the valuation. " + _MANUAL,
	MIXED_TAXES: "Invoice {invoice} combines taxes on {account} in a way the early payment discount cannot be "
	"split by. " + _MANUAL,
	LINES_DO_NOT_ADD_UP: "The lines and taxes of invoice {invoice} do not add up to its total. " + _MANUAL,
	DISCOUNT_TOO_HIGH: "The early payment discount of invoice {invoice} is not less than its outstanding amount. "
	+ _MANUAL,
	NO_ACCOUNT: "No discount account is set for {account} (invoice {invoice}). Add one under Early payment "
	"discount in the Reconciliation Settings, or book the discount with a manual voucher.",
	NOT_REVERSE_CHARGE: "The discount on invoice {invoice} is to be booked on the account of the invoice line, but "
	"{account} is no account for services whose tax the company owes as recipient. " + _MANUAL,
	PARTIAL_PAYMENT: "The amount is less than the outstanding amount of invoice {invoice} less its early payment "
	"discount of {discount}; no discount is booked on a partial payment. " + _MANUAL,
	AMOUNT_MISMATCH: "The amount is not the outstanding amount less the early payment discount of {discount} on "
	"invoice {invoice}, so no discount is booked. " + _MANUAL,
}
# The deductions of a payment carry this description, translated and filled in by the module that posts them.
DESCRIPTION = "Early payment discount on {invoices}"
TEXTS = (*TEMPLATES.values(), DESCRIPTION)

# The expense accounts of services whose tax the recipient owes (section 13b UStG), by their numbers in SKR03 and
# SKR04, with input tax and without: only on these may a discount received be booked on the line's own account.
REVERSE_CHARGE_ACCOUNTS = frozenset(
	{
		*("3110", "3113", "3115", "3120", "3121", "3123", "3125", "3126"),
		*("3130", "3133", "3135", "3140", "3141", "3143", "3145", "3146"),
		*("5910", "5913", "5915", "5920", "5921", "5923", "5925", "5926"),
		*("5930", "5933", "5935", "5940", "5941", "5943", "5945", "5946"),
	}
)

_CENT = Decimal("0.01")
_HUNDRED = Decimal(100)
_WIDE = Context(prec=60)


def round_cents(value: Decimal) -> Decimal:
	"""To the cent, half away from zero, as a person computing the discount by hand rounds."""
	return value.quantize(_CENT, rounding=ROUND_HALF_UP, context=_WIDE)


def spread(total: Decimal, weights: Sequence[Decimal]) -> tuple[Decimal, ...]:
	"""``total`` in cents over the weights, in proportion: each part rounded down, then one cent each to the parts
	with the largest remainders; on equal remainders to the earlier part. The parts add up to the total exactly."""
	whole = sum(weights, money.ZERO)
	if whole == 0:
		return tuple(money.ZERO for _ in weights)
	exact = [_WIDE.divide(_WIDE.multiply(total, weight), whole) for weight in weights]
	parts = [value.quantize(_CENT, rounding=ROUND_FLOOR, context=_WIDE) for value in exact]
	left = int((total - sum(parts, money.ZERO)) / _CENT)
	order = sorted(range(len(parts)), key=lambda index: (-(exact[index] - parts[index]), index))
	for index in order[:left]:
		parts[index] += _CENT
	return tuple(parts)


def expected_discount(grand_total: Decimal, term: PaymentTerm) -> Decimal:
	"""The discount of a term: its amount, or its percentage of the grand total rounded half up to the cent."""
	if term.discount_type == AMOUNT:
		return term.discount
	return round_cents(_WIDE.divide(_WIDE.multiply(money.to_decimal(grand_total), term.discount), _HUNDRED))


@dataclass(frozen=True)
class Group:
	"""The lines of an invoice that carry the same tax rows. ``key`` is what the discount accounts are looked up by:
	the tax account of the only row, the account of the row that deducts when two rows cancel out (reverse charge,
	intra-community acquisition), or the line's own account without tax. ``taxes`` are the tax accounts with +1 for
	a row that adds and -1 for one that deducts; ``rate`` is the rate in percent, 0 without tax."""

	key: str
	rate: Decimal
	net_account: str
	taxes: tuple[tuple[str, int], ...]

	@property
	def cancels_out(self) -> bool:
		return len(self.taxes) == 2


@dataclass(frozen=True)
class Offer:
	"""The early payment discount one invoice allows on the bank date: ``amount`` until ``until``, spread over the
	groups of its lines; ``after_period`` when the bank date is later and the person accepted it."""

	invoice: OpenInvoice
	amount: Decimal
	until: date
	portions: tuple[tuple[Group, Decimal], ...]
	after_period: bool = False


@dataclass(frozen=True)
class Refusal:
	"""Why an invoice gets no discount; the desk translates the template and fills it."""

	invoice: str
	code: str
	params: tuple[tuple[str, str], ...]

	@property
	def template(self) -> str:
		return TEMPLATES[self.code]

	def as_dict(self) -> dict:
		return {"code": self.code, "template": self.template, "params": dict(self.params)}


def _refusal(invoice: OpenInvoice, code: str, **params: str) -> Refusal:
	return Refusal(invoice.name, code, tuple({"invoice": invoice.name, **params}.items()))


@dataclass(frozen=True)
class Part:
	"""One group of one invoice in a payment: ``amount`` of the discount, its net part and its tax (for a group
	whose rows cancel out, the tax of each of the two rows)."""

	group: Group
	amount: Decimal
	net: Decimal
	tax: Decimal

	def adjustments(self) -> tuple[Adjustment, ...]:
		found = [Adjustment(NET, self.net, self.group.net_account)]
		found += [Adjustment(TAX, sign * self.tax, account) for account, sign in self.group.taxes]
		return tuple(adjustment for adjustment in found if adjustment.amount != 0)


@dataclass(frozen=True)
class Discount:
	"""The early payment discount of one invoice in a payment; ``after_period`` when taken after its last day."""

	invoice: OpenInvoice
	amount: Decimal
	until: date
	parts: tuple[Part, ...]
	after_period: bool = False

	def adjustments(self) -> tuple[Adjustment, ...]:
		return tuple(adjustment for part in self.parts for adjustment in part.adjustments())


@dataclass(frozen=True)
class Settlement:
	"""A payment to invoices with the discounts it takes, and why the other invoices that stay partly open get
	none."""

	allocation: Allocation
	discounts: tuple[Discount, ...]
	refusals: tuple[Refusal, ...]


@dataclass(frozen=True)
class DeductionLine:
	"""A line of the deductions of a Payment Entry: ``amount`` is booked as debit when positive and as credit when
	negative; ``invoices`` fill DESCRIPTION."""

	account: str
	amount: Decimal
	cost_center: str
	invoices: tuple[str, ...]


def _discount_terms(details: InvoiceDetails) -> list[PaymentTerm]:
	return [term for term in details.terms if term.discount > 0]


def _check_invoice(
	invoice: OpenInvoice, details: InvoiceDetails, term: PaymentTerm, bank_date: date, late: bool
) -> Refusal | None:
	if term.discounted_amount > 0:
		return _refusal(invoice, ALREADY_DISCOUNTED)
	if term.discount_date is None:
		return _refusal(invoice, NO_DISCOUNT_DATE)
	if bank_date > term.discount_date and not late:
		return _refusal(invoice, PERIOD_ENDED, date=term.discount_date.isoformat())
	if details.credited > 0:
		return _refusal(invoice, CREDIT_NOTE)
	if invoice.outstanding != details.grand_total:
		return _refusal(invoice, EARLIER_PAYMENT)
	if term.outstanding != invoice.outstanding:
		return _refusal(invoice, INSTALMENTS)
	if details.rounding_adjustment != 0:
		return _refusal(invoice, ROUNDED_TOTAL)
	if details.cash_discount:
		return _refusal(invoice, INVOICE_DISCOUNT)
	if details.withholding_tax:
		return _refusal(invoice, WITHHOLDING_TAX)
	for tax in details.taxes:
		if tax.charge_type != ON_NET_TOTAL or tax.category != TOTAL:
			return _refusal(invoice, TAX_ROW_KIND, account=tax.account)
	return None


def _signed(row: InvoiceTax, amount: Decimal) -> Decimal:
	return -amount if row.deduct else amount


def _lowers(row: InvoiceTax, rate: Decimal) -> bool:
	return row.deduct or rate < 0


def _shape(
	details: InvoiceDetails, item: InvoiceItem
) -> tuple[str, Decimal, tuple[tuple[str, int], ...]] | str:
	"""The key, rate and signed tax accounts of a line, or the tax account that makes it impossible to split."""
	charged = [(details.taxes[tax.tax], tax.rate) for tax in item.taxes if tax.amount != 0]
	if not charged:
		return item.account, money.ZERO, ()
	if len(charged) == 1:
		((row, rate),) = charged
		if _lowers(row, rate):
			return row.account
		return row.account, rate, ((row.account, 1),)
	if len(charged) == 2:
		adding = [(row, rate) for row, rate in charged if not _lowers(row, rate)]
		lowering = [(row, rate) for row, rate in charged if _lowers(row, rate)]
		if len(adding) == 1 and len(lowering) == 1 and adding[0][1] == abs(lowering[0][1]):
			(add, rate), (lower, _) = adding[0], lowering[0]
			return lower.account, rate, ((add.account, 1), (lower.account, -1))
	return charged[-1][0].account


def _groups(
	invoice: OpenInvoice, details: InvoiceDetails, settings: Settings
) -> list[tuple[Group, Decimal]] | Refusal:
	gross: dict[Group, Decimal] = {}
	rates: dict[str, Decimal] = {}
	for item in details.items:
		shape = _shape(details, item)
		if isinstance(shape, str):
			return _refusal(invoice, MIXED_TAXES, account=shape)
		key, rate, taxes = shape
		if rates.setdefault(key, rate) != rate:
			return _refusal(invoice, MIXED_TAXES, account=key)
		row = settings.discount_account(invoice.discount_side, key)
		if row is None:
			return _refusal(invoice, NO_ACCOUNT, account=key)
		net_account = row.discount_account
		if row.use_item_account:
			if item.account_number.strip() not in REVERSE_CHARGE_ACCOUNTS:
				return _refusal(invoice, NOT_REVERSE_CHARGE, account=item.account)
			net_account = item.account
		group = Group(key, rate, net_account, taxes)
		taxed = money.total(_signed(details.taxes[tax.tax], tax.amount) for tax in item.taxes)
		gross[group] = gross.get(group, money.ZERO) + item.net + taxed
	if sum(gross.values(), money.ZERO) != details.grand_total or any(value < 0 for value in gross.values()):
		return _refusal(invoice, LINES_DO_NOT_ADD_UP)
	# The order breaks ties of the remainders: the higher rate first, then the smaller account.
	return sorted(gross.items(), key=lambda item: (-item[0].rate, item[0].key, item[0].net_account))


def offer(
	invoice: OpenInvoice, bank_date: date, settings: Settings, *, late: bool = False
) -> Offer | Refusal | None:
	"""The early payment discount the invoice allows when paid in full on the bank date, a refusal saying why it
	allows none, or None when it has no discount term at all. With ``late`` the person accepted the discount also
	after its period."""
	details = invoice.details
	if details is None or invoice.outstanding <= 0:
		return None
	terms = _discount_terms(details)
	if not terms:
		return None
	taxation = settings.taxation.on(bank_date)
	if taxation == facts.MARKED_CASH_ACCOUNTING:
		return _refusal(invoice, CASH_ACCOUNTING)
	if taxation == facts.RECEIVED_CONSIDERATION:
		return _refusal(invoice, RECEIVED_CONSIDERATION, date=bank_date.isoformat())
	if taxation == facts.TAXATION_UNKNOWN:
		return _refusal(invoice, TAXATION_UNKNOWN, date=bank_date.isoformat())
	if taxation == facts.TAX_REGIME_APP_TOO_OLD:
		return _refusal(invoice, TAX_REGIME_APP_TOO_OLD)
	if taxation == facts.TAX_REGIME_APP_FAILED:
		return _refusal(invoice, TAX_REGIME_APP_FAILED, date=bank_date.isoformat())
	if invoice.currency != details.company_currency or details.invoice_currency not in (
		"",
		details.company_currency,
	):
		return _refusal(invoice, FOREIGN_CURRENCY)
	if len(terms) > 1:
		return _refusal(invoice, SEVERAL_TERMS)
	(term,) = terms
	refused = _check_invoice(invoice, details, term, bank_date, late)
	if refused is not None:
		return refused
	amount = expected_discount(details.grand_total, term)
	if amount >= invoice.outstanding:
		return _refusal(invoice, DISCOUNT_TOO_HIGH)
	if amount == 0:
		return None
	groups = _groups(invoice, details, settings)
	if isinstance(groups, Refusal):
		return groups
	portions = spread(amount, [gross for _, gross in groups])
	return Offer(
		invoice,
		amount,
		term.discount_date,
		tuple(zip((g for g, _ in groups), portions, strict=True)),
		after_period=bank_date > term.discount_date,
	)


def _split(group: Group, amount: Decimal) -> tuple[Decimal, Decimal]:
	"""The net part and the tax of a discount on a group."""
	rate = _WIDE.divide(group.rate, _HUNDRED)
	if not group.taxes:
		return amount, money.ZERO
	if group.cancels_out:
		return amount, round_cents(_WIDE.multiply(amount, rate))
	net = round_cents(_WIDE.divide(amount, 1 + rate))
	return net, amount - net


def discounts(offers: Sequence[Offer]) -> tuple[Discount, ...]:
	"""The discounts of the invoices of one payment: the parts of each group added over all invoices, split into
	net part and tax once, and the two spread back over the invoices in proportion to their parts."""
	order: list[Group] = []
	for item in offers:
		order += [group for group, _ in item.portions if group not in order]
	parts: dict[tuple[int, Group], Part] = {}
	for group in order:
		shares = [
			(index, amount)
			for index, item in enumerate(offers)
			for portion, amount in item.portions
			if portion == group
		]
		net, tax = _split(group, money.total(amount for _, amount in shares))
		weights = [amount for _, amount in shares]
		if group.cancels_out:
			nets, taxes = weights, list(spread(tax, weights))
		else:
			nets = list(spread(net, weights))
			taxes = [amount - part for amount, part in zip(weights, nets, strict=True)]
		for (index, amount), part_net, part_tax in zip(shares, nets, taxes, strict=True):
			parts[(index, group)] = Part(group, amount, part_net, part_tax)
	return tuple(
		Discount(
			item.invoice,
			item.amount,
			item.until,
			tuple(parts[(index, group)] for group, _ in item.portions),
			after_period=item.after_period,
		)
		for index, item in enumerate(offers)
	)


def _offered_after_period(
	row: BankRow,
	invoices: Sequence[OpenInvoice],
	outcomes: Sequence[Offer | Refusal | None],
	settings: Settings,
) -> dict[str, Refusal]:
	"""The refusals that offer the discount after its period, by invoice: only when taking every such discount
	would make the amount exactly the outstanding amounts less all the discounts."""
	late = [
		offer(invoice, row.date, settings, late=True)
		for invoice, outcome in zip(invoices, outcomes, strict=True)
		if isinstance(outcome, Refusal) and outcome.code == PERIOD_ENDED
	]
	possible = [item for item in late if isinstance(item, Offer)]
	taken = [item for item in outcomes if isinstance(item, Offer)]
	needed = money.total(invoice.outstanding for invoice in invoices) - money.total(
		item.amount for item in (*taken, *possible)
	)
	if not possible or row.unallocated != needed:
		return {}
	return {
		item.invoice.name: _refusal(
			item.invoice, PERIOD_ENDED_OFFERED, date=item.until.isoformat(), discount=money.text(item.amount)
		)
		for item in possible
	}


def settle(
	row: BankRow, invoices: Sequence[OpenInvoice], settings: Settings, late: frozenset[str] = frozenset()
) -> Settlement:
	"""The payment of the row to the invoices in their order. When the amount is exactly the outstanding amounts
	less the discounts the invoices allow, each invoice is settled in full with its discount; otherwise the
	payment is allocated without any discount. ``late`` names the invoices whose discount the person accepts after
	its period. Refusals are kept for the invoices that stay partly open."""
	plain = allocation.allocate(row, invoices)
	outcomes = [offer(invoice, row.date, settings, late=invoice.name in late) for invoice in invoices]
	offers = [item for item in outcomes if isinstance(item, Offer)]
	refusals = [item for item in outcomes if isinstance(item, Refusal)]
	result, taken = plain, ()
	if offers:
		needed = money.total(invoice.outstanding for invoice in invoices) - money.total(
			o.amount for o in offers
		)
		if row.unallocated == needed:
			taken = discounts(offers)
			result = allocation.allocate(
				row,
				invoices,
				{(item.invoice.doctype, item.invoice.name): item.adjustments() for item in taken},
			)
		else:
			code = PARTIAL_PAYMENT if row.unallocated < needed else AMOUNT_MISMATCH
			refusals += [_refusal(item.invoice, code, discount=money.text(item.amount)) for item in offers]
	if not taken:
		offered = _offered_after_period(row, invoices, outcomes, settings)
		refusals = [offered.get(refusal.invoice, refusal) for refusal in refusals]
	still_open = {share.invoice.name for share in result.shares if share.remainder > 0}
	return Settlement(result, taken, tuple(refusal for refusal in refusals if refusal.invoice in still_open))


def deduction_lines(result: Allocation, *, direction: str, cost_center: str) -> tuple[DeductionLine, ...]:
	"""The deductions a Payment Entry of the allocation needs for its adjustments: one line per account, the
	adjustments of all invoices added, positive (debit) for a payment received and negative (credit) for a payment
	made, in the order the accounts first appear. Lines that add up to 0 are left out."""
	sign = 1 if direction == IN else -1
	totals: dict[str, Decimal] = {}
	invoices: dict[str, list[str]] = {}
	for share in result.shares:
		for adjustment in share.adjustments:
			totals[adjustment.account] = totals.get(adjustment.account, money.ZERO) + adjustment.amount
			names = invoices.setdefault(adjustment.account, [])
			if share.invoice.name not in names:
				names.append(share.invoice.name)
	return tuple(
		DeductionLine(account, sign * amount, cost_center, tuple(invoices[account]))
		for account, amount in totals.items()
		if amount != 0
	)
