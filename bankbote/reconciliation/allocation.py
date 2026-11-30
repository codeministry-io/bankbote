"""One payment to one or several invoices of one party, without Frappe (docs/reconciliation-matching.md).

The person chooses the invoices and their order. Each invoice receives at most its outstanding amount, in that
order; what is left stays with the party as unallocated credit, and an invoice that receives less than its
outstanding amount keeps the rest open. A selection the amount cannot serve is refused rather than silently
shortened.

A Share holds what settles an invoice besides the payment in ``adjustments``, such as an early payment discount
(discount.py). The caller passes them per invoice; an invoice with adjustments receives its outstanding amount less
them, and only in full: adjustments never go with a partial payment."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal

from bankbote.reconciliation import money
from bankbote.reconciliation.facts import BankRow, OpenInvoice

NO_INVOICE = "no_invoice"
INVOICE_TWICE = "invoice_twice"
WRONG_DIRECTION = "wrong_direction"
OTHER_CURRENCY = "other_currency"
NOTHING_OUTSTANDING = "nothing_outstanding"
SEVERAL_PARTIES = "several_parties"
SEVERAL_PARTY_ACCOUNTS = "several_party_accounts"
AMOUNT_USED_UP = "amount_used_up"

TEMPLATES = {
	NO_INVOICE: "Select at least one invoice.",
	INVOICE_TWICE: "Invoice {invoice} is selected twice.",
	WRONG_DIRECTION: "Invoice {invoice} does not fit the direction of the bank transaction.",
	OTHER_CURRENCY: "Invoice {invoice} is in another currency than the bank transaction.",
	NOTHING_OUTSTANDING: "Invoice {invoice} has no outstanding amount.",
	SEVERAL_PARTIES: "One payment pays the invoices of one party; invoice {invoice} belongs to another party.",
	SEVERAL_PARTY_ACCOUNTS: "Invoice {invoice} is booked on another party account; pay it separately.",
	AMOUNT_USED_UP: "The amount is used up before invoice {invoice}; deselect it.",
}
TEXTS = tuple(TEMPLATES.values())


class Refused(ValueError):
	"""A selection of invoices one payment cannot settle; the desk translates the template and fills it."""

	def __init__(self, code: str, **params: str):
		super().__init__(code)
		self.code = code
		self.params = params

	def as_dict(self) -> dict:
		return {"code": self.code, "template": TEMPLATES[self.code], "params": dict(self.params)}


@dataclass(frozen=True)
class Adjustment:
	"""An amount that settles part of an invoice without being paid, booked on its own account."""

	code: str
	amount: Decimal
	account: str

	def __post_init__(self):
		object.__setattr__(self, "amount", money.to_decimal(self.amount))


@dataclass(frozen=True)
class Share:
	"""What the payment gives one invoice, and what stays outstanding on it."""

	invoice: OpenInvoice
	allocated: Decimal
	adjustments: tuple[Adjustment, ...] = ()

	def __post_init__(self):
		object.__setattr__(self, "allocated", money.to_decimal(self.allocated))

	@property
	def settled(self) -> Decimal:
		return self.allocated + money.total(adjustment.amount for adjustment in self.adjustments)

	@property
	def remainder(self) -> Decimal:
		return self.invoice.outstanding - self.settled


@dataclass(frozen=True)
class Allocation:
	"""A payment of ``amount`` to the invoices of one party; the shares are in the order chosen."""

	amount: Decimal
	shares: tuple[Share, ...]

	@property
	def _invoice(self) -> OpenInvoice:
		return self.shares[0].invoice

	@property
	def doctype(self) -> str:
		return self._invoice.doctype

	@property
	def party_type(self) -> str:
		return self._invoice.party_type

	@property
	def party(self) -> str:
		return self._invoice.party

	@property
	def party_name(self) -> str:
		return self._invoice.party_name

	@property
	def party_account(self) -> str:
		return self._invoice.party_account

	@property
	def allocated(self) -> Decimal:
		return money.total(share.allocated for share in self.shares)

	@property
	def unallocated(self) -> Decimal:
		"""What stays with the party as credit."""
		return self.amount - self.allocated

	@property
	def matches_amount(self) -> bool:
		return self.unallocated == 0


def _check(row: BankRow, invoices: Sequence[OpenInvoice]) -> None:
	if not invoices:
		raise Refused(NO_INVOICE)
	head = invoices[0]
	seen = set()
	for invoice in invoices:
		key = (invoice.doctype, invoice.name)
		if key in seen:
			raise Refused(INVOICE_TWICE, invoice=invoice.name)
		seen.add(key)
		if invoice.direction != row.direction:
			raise Refused(WRONG_DIRECTION, invoice=invoice.name)
		if invoice.currency != row.currency:
			raise Refused(OTHER_CURRENCY, invoice=invoice.name)
		if invoice.outstanding <= 0:
			raise Refused(NOTHING_OUTSTANDING, invoice=invoice.name)
		if (invoice.party_type, invoice.party) != (head.party_type, head.party):
			raise Refused(SEVERAL_PARTIES, invoice=invoice.name)
		if invoice.party_account != head.party_account:
			raise Refused(SEVERAL_PARTY_ACCOUNTS, invoice=invoice.name)


def allocate(
	row: BankRow,
	invoices: Sequence[OpenInvoice],
	adjustments: Mapping[tuple[str, str], Sequence[Adjustment]] | None = None,
) -> Allocation:
	"""The unallocated amount of the row, given to the invoices in their order, each at most its outstanding
	amount less its adjustments, keyed by (doctype, name)."""
	_check(row, invoices)
	adjustments = adjustments or {}
	if set(adjustments) - {(invoice.doctype, invoice.name) for invoice in invoices}:
		raise ValueError("adjustments are for the selected invoices")
	left = row.unallocated
	shares = []
	for invoice in invoices:
		if left <= 0:
			raise Refused(AMOUNT_USED_UP, invoice=invoice.name)
		own = tuple(adjustments.get((invoice.doctype, invoice.name), ()))
		due = invoice.outstanding - money.total(adjustment.amount for adjustment in own)
		if due <= 0:
			raise ValueError("adjustments leave part of an invoice to be paid")
		allocated = min(left, due)
		if own and allocated < due:
			raise ValueError("an invoice with adjustments is paid in full")
		shares.append(Share(invoice=invoice, allocated=allocated, adjustments=own))
		left -= allocated
	return Allocation(amount=row.unallocated, shares=tuple(shares))


def by_terms(amount: object, terms: Sequence[tuple[str, object]]) -> tuple[tuple[str, Decimal], ...]:
	"""What an invoice receives, given to the terms of its payment schedule as ERPNext's own payment allocates by
	terms: ``terms`` are (payment term, outstanding amount) in due order, each term gets at most its outstanding
	amount, the earliest first, and what no term takes is given back with the term "". Terms that take nothing are
	left out."""
	left = money.to_decimal(amount)
	if left <= 0:
		raise ValueError("only a positive amount goes to the terms of an invoice")
	parts = []
	for term, outstanding in terms:
		part = min(left, max(money.to_decimal(outstanding), money.ZERO))
		if part > 0:
			parts.append((term, part))
			left -= part
	if left > 0:
		parts.append(("", left))
	return tuple(parts)
