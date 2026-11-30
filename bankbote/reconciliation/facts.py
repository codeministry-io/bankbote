"""The facts the reconciliation works on, without Frappe: a bank row, an open invoice, a posted voucher, an own bank
account, a bank account of a party and the settings. A module with Frappe fills them from the site; everything
after that is pure.

A fact the site does not have, because the field does not exist or the value was never delivered, is UNKNOWN; a
fact the site has without a value is the empty text "". The two are never the same: a view shows the first as
"Not known", and no reason is ever built on either. Amounts may be given as the floats Frappe delivers; they are
kept as exact decimals (money.py)."""

import re
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from enum import Enum

from bankbote.reconciliation import money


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

# The connector gives an account of a payment service this account number (docs/architecture.md, PayPal source).
PAYMENT_SERVICE_PREFIX = "PAYPAL:"


def is_known(value: object) -> bool:
	return value is not UNKNOWN


def has_value(value: Known[str]) -> bool:
	"""A known text with content; neither unknown nor empty can carry a reason."""
	return is_known(value) and bool(value.strip())


def normalise_iban(iban: str) -> str:
	return "".join(iban.split()).upper()


def mask_iban(iban: str) -> str:
	"""The first and the last four characters; a value too short to keep anything hidden is masked completely."""
	normalised = normalise_iban(iban)
	if len(normalised) <= 8:
		return "…"
	return f"{normalised[:4]}…{normalised[-4:]}"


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
class OpenInvoice:
	"""A submitted Sales or Purchase Invoice with an outstanding amount. ``bill_no`` is the supplier's invoice
	number of a Purchase Invoice and UNKNOWN for a Sales Invoice; ``due_date`` is None when there is none."""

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

	def __post_init__(self):
		if self.doctype not in INVOICE_DIRECTIONS:
			raise ValueError("an open invoice is a Sales Invoice or a Purchase Invoice")
		_exact(self, "outstanding")

	@property
	def direction(self) -> str:
		return INVOICE_DIRECTIONS[self.doctype]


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
class Settings:
	"""The Reconciliation Settings of a company. A pattern, when set, is a regular expression an invoice number
	must match completely before it is looked for in a text. ``payment_service_ibans`` are the IBANs a payment
	service uses on the bank statement for transfers to and from its balance."""

	transfer_window_days: int = 5
	transit_account: str = ""
	fee_account: str = ""
	sales_invoice_pattern: str = ""
	purchase_invoice_pattern: str = ""
	payment_service_ibans: frozenset[str] = field(default_factory=frozenset)

	def __post_init__(self):
		if self.transfer_window_days < 0:
			raise ValueError("the transfer window is zero days or more")
		for pattern in (self.sales_invoice_pattern, self.purchase_invoice_pattern):
			try:
				re.compile(pattern)
			except re.error:
				raise ValueError("an invoice pattern must be a regular expression") from None
		object.__setattr__(
			self,
			"payment_service_ibans",
			frozenset(normalise_iban(iban) for iban in self.payment_service_ibans),
		)
