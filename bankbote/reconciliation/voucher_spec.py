"""The voucher another app asks the workbench to book for a bank row, without Frappe (docs/interfaces.md, "Booking
a voucher for a bank row").

A spec is a plain dict: a Journal Entry with its lines, the bank line among them, or a Payment Entry to a customer or
supplier with the invoices it pays. `read` checks it against the row before anything is built and answers a `Spec`
or raises `Refused` with a stable code and the field at fault. The workbench builds its own vouchers from a `Spec`
too, so that a voucher is built the same way whoever asked for it (posting.build)."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

from bankbote.reconciliation import money
from bankbote.reconciliation.cash_accounting import VatTransfer
from bankbote.reconciliation.facts import (
	IN,
	JOURNAL_ENTRY,
	PAYMENT_ENTRY,
	PURCHASE_INVOICE,
	SALES_INVOICE,
	BankRow,
)

MAX_REMARK = 1000
COMMON_KEYS = frozenset({"doctype", "bank_transaction", "remark"})
KEYS = {
	JOURNAL_ENTRY: COMMON_KEYS | {"lines"},
	PAYMENT_ENTRY: COMMON_KEYS
	| {"payment_type", "party_type", "party", "amount", "references", "unallocated"},
}
LINE_KEYS = frozenset({"account", "debit", "credit", "party_type", "party", "settles"})
REFERENCE_KEYS = frozenset({"doctype", "name", "amount"})
PAYMENT_TYPES = {IN: "Receive"}
INVOICES_OF = {"Customer": SALES_INVOICE, "Supplier": PURCHASE_INVOICE}


class Refused(ValueError):
	"""A spec the workbench does not book: ``code`` says what is wrong, ``field`` where."""

	def __init__(self, code: str, field: str):
		super().__init__(f"{code}: {field}")
		self.code = code
		self.field = field


@dataclass(frozen=True)
class Line:
	account: str
	debit: Decimal
	credit: Decimal
	party_type: str = ""
	party: str = ""
	settles: bool = False
	"""The line settles a tax or liability account: the caller declares a payment to or from the authority or payee
	of that account, which lets it book on a tax account of a tax template and with a party on an account that is
	no receivable or payable (reading.counter_line)."""


@dataclass(frozen=True)
class Reference:
	doctype: str
	name: str
	amount: Decimal


@dataclass(frozen=True)
class Deduction:
	account: str
	amount: Decimal
	cost_center: str
	description: str


@dataclass(frozen=True)
class Spec:
	"""A voucher for one bank row, whose bank account books on ``bank_ledger``. A Journal Entry has ``lines``; a Payment Entry has the party, the ``amount`` of the
	row, the ``references`` it allocates to invoices, its ``deductions`` and, where known, the ``unallocated`` rest
	and the General Ledger ``lines`` it must make. ``party_account`` is the party's ledger account when the caller
	knows it. ``vat_transfers`` is what the workbench adds itself: the transfers of the output tax a payment to sales
	invoices contains (cash_accounting.py), whose lines are among ``lines`` where those are given."""

	doctype: str
	bank_transaction: str
	bank_ledger: str
	remark: str
	lines: tuple[Line, ...] = ()
	payment_type: str = ""
	party_type: str = ""
	party: str = ""
	party_account: str = ""
	amount: Decimal = money.ZERO
	references: tuple[Reference, ...] = ()
	deductions: tuple[Deduction, ...] = ()
	unallocated: Decimal | None = None
	vat_transfers: tuple[VatTransfer, ...] = ()

	@property
	def counter_lines(self) -> tuple[Line, ...]:
		"""The lines of a Journal Entry other than the one on the bank, which the workbench checks one by one."""
		if self.doctype != JOURNAL_ENTRY:
			return ()
		return tuple(line for line in self.lines if line.account != self.bank_ledger)


def _text(value: object) -> str:
	return value.strip() if isinstance(value, str) else ""


def _amount(value: object, field: str) -> Decimal:
	if isinstance(value, bool) or not isinstance(value, Decimal | int | str):
		raise Refused("amount_invalid", field)
	try:
		amount = money.to_decimal(value)
	except money.AmountError, InvalidOperation:
		raise Refused("amount_invalid", field) from None
	return amount


def _line(value: object) -> Line:
	if not isinstance(value, Mapping) or not {"account", "debit", "credit"} <= set(value) <= LINE_KEYS:
		raise Refused("line_invalid", "lines")
	account = _text(value["account"])
	party_type, party = value.get("party_type"), value.get("party")
	if not account or ("party_type" in value) != ("party" in value):
		raise Refused("line_invalid", "lines")
	if "party" in value and not (_text(party_type) and _text(party)):
		raise Refused("line_invalid", "lines")
	settles = value.get("settles", False)
	if not isinstance(settles, bool):
		raise Refused("line_invalid", "lines")
	debit, credit = _amount(value["debit"], "lines"), _amount(value["credit"], "lines")
	if debit < 0 or credit < 0 or (debit > 0) == (credit > 0):
		raise Refused("line_invalid", "lines")
	return Line(account, debit, credit, _text(party_type), _text(party), settles)


def _journal(values: Mapping, row: BankRow, bank_ledger: str) -> dict:
	found = values.get("lines")
	if not isinstance(found, Sequence) or isinstance(found, str) or len(found) < 2:
		raise Refused("line_invalid", "lines")
	lines = tuple(_line(item) for item in found)
	bank = [line for line in lines if line.account == bank_ledger]
	side = (row.unallocated, money.ZERO) if row.direction == IN else (money.ZERO, row.unallocated)
	if len(bank) != 1 or bank[0].party or bank[0].settles or (bank[0].debit, bank[0].credit) != side:
		raise Refused("bank_line_invalid", "lines")
	if money.total(line.debit for line in lines) != money.total(line.credit for line in lines):
		raise Refused("lines_unbalanced", "lines")
	return {"lines": lines}


def _reference(value: object, doctype: str, amount: Decimal) -> Reference:
	if not isinstance(value, Mapping) or set(value) != REFERENCE_KEYS:
		raise Refused("references_invalid", "references")
	name = _text(value["name"])
	allocated = _amount(value["amount"], "references")
	if value["doctype"] != doctype or not name or not 0 < allocated <= amount:
		raise Refused("references_invalid", "references")
	return Reference(doctype, name, allocated)


def _payment(values: Mapping, row: BankRow) -> dict:
	if values.get("payment_type") != PAYMENT_TYPES.get(row.direction, "Pay"):
		raise Refused("spec_invalid", "payment_type")
	party_type, party = values.get("party_type"), _text(values.get("party"))
	if party_type not in INVOICES_OF:
		raise Refused("spec_invalid", "party_type")
	if not party:
		raise Refused("spec_invalid", "party")
	amount = _amount(values.get("amount"), "amount")
	if amount != row.unallocated:
		raise Refused("amount_invalid", "amount")
	found = values.get("references")
	if not isinstance(found, Sequence) or isinstance(found, str):
		raise Refused("references_invalid", "references")
	references = tuple(_reference(item, INVOICES_OF[party_type], amount) for item in found)
	keys = [(item.doctype, item.name) for item in references]
	allocated = money.total(item.amount for item in references)
	if len(set(keys)) != len(keys) or allocated > amount:
		raise Refused("references_invalid", "references")
	unallocated = values.get("unallocated")
	if unallocated is not None:
		unallocated = _amount(unallocated, "unallocated")
		if unallocated != amount - allocated:
			raise Refused("references_invalid", "unallocated")
	return {
		"payment_type": values["payment_type"],
		"party_type": party_type,
		"party": party,
		"amount": amount,
		"references": references,
		"unallocated": unallocated,
	}


def read(spec: object, row: BankRow, bank_ledger: str) -> Spec:
	"""The spec as the workbench books it for the row, whose bank account books on ``bank_ledger``; raises Refused.

	A Journal Entry has at least two lines, each on an account with either a debit or a credit and, for a party
	line, both the party type and the party; a line may declare that it ``settles`` a tax or liability account; exactly one line is on the bank, without a party, with the unallocated
	amount of the row on the side of its direction, and the lines balance. A Payment Entry receives a deposit and
	pays a withdrawal of the whole unallocated amount, to a customer against its Sales Invoices or to a supplier
	against its Purchase Invoices, each once and together at most the amount; ``unallocated``, when given, is the
	rest."""
	if not isinstance(spec, Mapping):
		raise Refused("spec_invalid", "spec")
	doctype = spec.get("doctype")
	if doctype not in KEYS:
		raise Refused("spec_invalid", "doctype")
	unknown = sorted(set(spec) - KEYS[doctype])
	if unknown:
		raise Refused("spec_invalid", str(unknown[0]))
	if spec.get("bank_transaction") != row.name:
		raise Refused("spec_invalid", "bank_transaction")
	remark = _text(spec.get("remark"))
	if not remark or len(remark) > MAX_REMARK:
		raise Refused("spec_invalid", "remark")
	parts = _journal(spec, row, bank_ledger) if doctype == JOURNAL_ENTRY else _payment(spec, row)
	return Spec(doctype=doctype, bank_transaction=row.name, bank_ledger=bank_ledger, remark=remark, **parts)
