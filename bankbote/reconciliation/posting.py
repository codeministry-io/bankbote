"""Posting as the person who reconciles: vouchers built, submitted and reconciled with ERPNext's own documents and
functions, undone by cancelling or unlinking, drafts, holds and duplicates (docs/reconciliation.md, "What the
workbench books and how").

Exactly what was shown is booked. Each write locks the row with SELECT … FOR UPDATE, reads it again and refuses
when its version differs from the one the page showed; a posting then builds the preview anew under the lock and
refuses when its digest differs, books, reads the voucher and the row back and compares them with the preview, and
rolls everything back to a savepoint when anything differs. Every refusal is a normal answer with a stable code
and a translated sentence; a permission ERPNext or Frappe refuses stays an exception."""

import dataclasses
import json
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from datetime import date
from decimal import Decimal

import frappe
from erpnext.accounts.doctype.bank_reconciliation_tool.bank_reconciliation_tool import reconcile_vouchers
from erpnext.accounts.doctype.bank_transaction.bank_transaction import get_related_bank_gl_entries
from frappe import _
from frappe.desk.doctype.tag.tag import DocTags
from frappe.desk.form import assign_to
from frappe.utils import getdate, strip_html

from bankbote.reconciliation import (
	capture_reading,
	cash_accounting,
	discount,
	facts,
	money,
	providers,
	reading,
	views,
)
from bankbote.reconciliation import provider_contract as contract
from bankbote.reconciliation import voucher_spec as vs
from bankbote.reconciliation.allocation import Allocation, by_terms
from bankbote.reconciliation.facts import BANK_TRANSACTION, JOURNAL_ENTRY, OUT, PAYMENT_ENTRY, BankRow
from bankbote.reconciliation.reading import Plan, Proposals, Refused, refuse

MAX_ITEMS = 100
MODES = ("cancel", "unlink")
DECISIONS = ("is_duplicate", "not_a_duplicate")
REFERENCE_FIELD = reading.REFERENCE_FIELD
REMARK_FIELD = reading.REMARK_FIELD

ROW_CHANGED = (
	"The bank transaction has changed since it was shown, perhaps by another person. Reload it and check the "
	"preview again."
)
PREVIEW_CHANGED = (
	"The voucher would now differ from the preview you saw. Look at the new preview and post again."
)
READBACK_MISMATCH = (
	"ERPNext would have posted something other than the preview showed, so nothing was posted. Reload the bank "
	"transaction; if this happens again, open it as a draft and check the voucher."
)
ERPNEXT_REFUSED = "ERPNext refused the voucher, so nothing was posted: {0}"
AFTER_POST_FAILED = "Recording the posting failed, so nothing was posted: {0}"
TOO_MANY = "At most {0} bank transactions can be posted at once. Select fewer."
NOT_PERMITTED = "You may not post this bank transaction: {0}"
NOT_LINKED = "{0} {1} is not reconciled with this bank transaction. Reload it."
MODE_NOT_POSSIBLE = "This voucher cannot be undone this way. Choose one of the ways offered."
REASON_MISSING = "Give a reason. It is kept as a comment on the voucher."
NOTE_MISSING = "Give a note, so that others know why the bank transaction waits."
ALREADY_HELD = "The bank transaction is already on hold."
NOT_HELD = "The bank transaction is not on hold."
NOT_A_POSSIBLE_DUPLICATE = "The bank transaction is not a possible duplicate. Reload it."
DUPLICATE_RECONCILED = "The bank transaction is reconciled, at least in part. Undo its vouchers before you settle it as a duplicate."
CANCEL_NOT_ALLOWED = "Only a person who may cancel bank transactions, such as an Accounts Manager, can settle one as a duplicate."
INVALID_DECISION = "Decide whether the bank transaction is a duplicate or not."
NO_DRAFT_OF_AN_ASSIGNMENT = "An existing voucher is assigned, not drafted. Choose another kind."
UNDONE_CANCELLED = "Cancelled in the Reconciliation Workbench for bank transaction {0}. Reason: {1}"
UNDONE_UNLINKED = "Unlinked from bank transaction {0} in the Reconciliation Workbench. Reason: {1}"
CANCELLED_AS_DUPLICATE = "Cancelled in the Reconciliation Workbench as a duplicate of {0}. Reason: {1}"
DUPLICATE_REASON_MISSING = (
	"Give a reason why the bank transaction is a duplicate. It is kept as a comment on the cancelled bank "
	"transaction."
)
WILL_CANCEL = (
	"Bank transaction {0} will be cancelled as a duplicate of {1}. It disappears from every list and cannot be "
	"restored from the workbench; {1} stays."
)
WILL_KEEP = (
	"Bank transaction {0} will be marked as not a duplicate of {1}. Both stay, and neither is flagged again "
	"because of the other."
)
SETTLED_AS_NOT_A_DUPLICATE = "Settled in the Reconciliation Workbench as not a duplicate of {0}."
SPEC_REFUSED = "Bankbote does not book this voucher: the part {0} of its description is not valid ({1})."


class Mismatch(Exception):
	"""What ERPNext booked differs from the preview."""


def after_post(bank_transaction: str, result: dict, shown: dict) -> None:
	"""Called after every posting, inside its savepoint, with the row, the voucher ({"doctype", "name"}) and what
	the person was shown ({"candidates", "chosen", "preview_digest"}): records the booking by hand with the
	provider of rule proposals, if one is used. If it raises, the posting is rolled back and refused."""
	providers.after_post(bank_transaction, result, shown)


def after_undo(bank_transaction: str, result: dict, reason: str) -> None:
	"""Called after every undo, inside its savepoint: tells the provider of rule proposals, if one is used and
	offers it. If it raises, the undo is rolled back and refused."""
	providers.after_undo(bank_transaction, result, reason)


def _not_recorded(error: providers.NotRecorded) -> Refused:
	return Refused(error.reason, _message(error))


# ---------------------------------------------------------------------------------------------------------------
# Locks, savepoints and refusals


def lock(name: str) -> dict:
	"""The row under SELECT … FOR UPDATE, then read again as the person may read it."""
	row = frappe.qb.DocType(BANK_TRANSACTION)
	frappe.qb.from_(row).select(row.name).where(row.name == str(name or "")).for_update().run()
	return reading.find_row(name)


@contextmanager
def savepoint(name: str) -> Iterator[None]:
	"""Everything inside is undone when it raises: the database to the savepoint, and the callbacks and messages
	ERPNext queued meanwhile, which would otherwise run at the commit or reach the page for a voucher that no
	longer exists."""
	callbacks = {
		manager: len(manager._functions)
		for manager in (frappe.db.before_commit, frappe.db.after_commit, frappe.db.after_rollback)
	}
	messages = len(frappe.local.message_log)
	frappe.db.savepoint(name)
	try:
		yield
	except BaseException:
		frappe.db.rollback(save_point=name)
		for manager, size in callbacks.items():
			while len(manager._functions) > size:
				manager._functions.pop()
		del frappe.local.message_log[messages:]
		raise
	frappe.db.release_savepoint(name)


def _message(error: Exception) -> str:
	return strip_html(str(error)).strip() or type(error).__name__


def _guarded(name: str, step) -> dict:
	"""A write inside its savepoint: a Refused becomes the refusal, a validation error of ERPNext or Frappe the
	refusal erpnext_refused; a permission error stays an exception."""
	try:
		with savepoint(name):
			return step()
	except Refused as refused:
		return refused.answer()
	except frappe.PermissionError:
		raise
	except frappe.ValidationError as error:
		return refuse("erpnext_refused", ERPNEXT_REFUSED, _message(error)).answer()


def _check_version(values: dict, row_version: str | None) -> None:
	if str(values.modified) != str(row_version or ""):
		raise refuse("row_changed", ROW_CHANGED)


# ---------------------------------------------------------------------------------------------------------------
# Building the vouchers


def remark(bank_transaction: str, user_remark: str = "") -> str:
	"""The remark of every voucher of the workbench: the translated template, then what the person added."""
	text = _(views.TEMPLATES[views.REMARK]).format(bank_transaction=bank_transaction)
	return f"{text}: {user_remark}" if user_remark else text


def _float(value: object) -> float:
	return float(money.to_decimal(value))


def deduction_cost_center(allocation: Allocation, company: str) -> str:
	"""The cost centre of the deductions: that of the invoices with a discount when they share one, otherwise the
	company's."""
	centers = {
		share.invoice.details.cost_center if share.invoice.details else ""
		for share in allocation.shares
		if share.adjustments
	}
	if len(centers) == 1 and "" not in centers:
		return centers.pop()
	return frappe.get_cached_value("Company", company, "cost_center")


def deductions(allocation: Allocation, direction: str, company: str) -> list[dict]:
	"""The deduction rows of the payment: the early payment discounts of its invoices, one row per account with
	the adjustments of all invoices added (discount.deduction_lines), positive for a payment received."""
	lines = discount.deduction_lines(allocation, direction=direction, cost_center="")
	if not lines:
		return []
	cost_center = deduction_cost_center(allocation, company)
	return [
		{
			"account": line.account,
			"amount": _float(line.amount),
			"cost_center": cost_center,
			"description": _(discount.DESCRIPTION).format(invoices=", ".join(line.invoices)),
		}
		for line in lines
	]


def schedules(invoices) -> dict[tuple[str, str], list[dict]]:
	"""The rows of the payment schedules of the invoices (each with ``doctype`` and ``name``) in due order, by
	invoice. The invoices were read with the person's rights; their schedule is a table of theirs."""
	wanted = {(invoice.doctype, invoice.name) for invoice in invoices}
	found: dict[tuple[str, str], list[dict]] = {key: [] for key in wanted}
	if not wanted:
		return found
	for row in frappe.get_all(
		"Payment Schedule",
		filters={
			"parenttype": ["in", sorted({doctype for doctype, _name in wanted})],
			"parent": ["in", sorted({name for _doctype, name in wanted})],
		},
		fields=["parenttype", "parent", "payment_term", "outstanding", "paid_amount", "discounted_amount"],
		order_by="due_date asc, idx asc",
	):
		if (row.parenttype, row.parent) in found:
			found[(row.parenttype, row.parent)].append(row)
	return found


def _nameable(terms: list[dict]) -> bool:
	"""ERPNext updates a term by its name, so only a schedule whose rows each name a term of their own."""
	names = [term.payment_term for term in terms]
	return bool(names) and all(names) and len(set(names)) == len(names)


def term_parts(spec: vs.Spec, schedule: dict) -> list[tuple[str, str, str, Decimal]]:
	"""(doctype, invoice, payment term, amount) of the references of the payment: what each invoice receives,
	its discount included, to the terms of its schedule in due order, as ERPNext's own payment by terms; one
	reference without a term for an invoice whose schedule names no terms."""
	parts = []
	for reference in spec.references:
		key = (reference.doctype, reference.name)
		terms = schedule.get(key, [])
		if _nameable(terms):
			split = by_terms(reference.amount, [(term.payment_term, term.outstanding) for term in terms])
		else:
			split = (("", reference.amount),)
		parts += [(*key, term, amount) for term, amount in split]
	return parts


def voucher_spec(plan: Plan) -> vs.Spec:
	"""The voucher of a plan as the builder takes it: the lines the person was shown and, for a payment, the
	invoices with their discounts and the deductions that cover them."""
	row, preview = plan.row, plan.preview
	lines = tuple(
		vs.Line(
			line["account"],
			money.to_decimal(line["debit"]),
			money.to_decimal(line["credit"]),
			line.get("party_type") or "",
			line.get("party") or "",
		)
		for line in preview["lines"]
	)
	if plan.kind != "pay_invoices":
		return vs.Spec(
			doctype=JOURNAL_ENTRY,
			bank_transaction=row.name,
			bank_ledger=plan.account.gl_account,
			remark=remark(row.name, plan.user_remark),
			lines=lines,
		)
	allocation = plan.allocation
	return vs.Spec(
		doctype=PAYMENT_ENTRY,
		bank_transaction=row.name,
		bank_ledger=plan.account.gl_account,
		remark=remark(row.name),
		lines=lines,
		payment_type="Pay" if row.direction == OUT else "Receive",
		party_type=allocation.party_type,
		party=allocation.party,
		party_account=allocation.party_account,
		amount=allocation.amount,
		references=tuple(
			vs.Reference(share.invoice.doctype, share.invoice.name, share.settled)
			for share in allocation.shares
		),
		deductions=tuple(
			vs.Deduction(
				item["account"], money.to_decimal(item["amount"]), item["cost_center"], item["description"]
			)
			for item in deductions(allocation, row.direction, plan.company)
		),
		unallocated=money.to_decimal(preview["unallocated"]),
		vat_transfers=plan.vat_transfers,
	)


def vat_transfer_rows(transfers: Iterable[cash_accounting.VatTransfer], company: str) -> list[dict]:
	"""The rows of the taxes of the payment that transfer the output tax it contains from not yet due to due, per
	invoice and pair (cash_accounting.py): one that deducts the share from the account not yet due and one that adds
	it to the due account. Actual amounts outside the amount paid, so that both cancel out in the payment and
	ERPNext books each one against the bank account; the description names the invoice as a word of its own."""
	if not transfers:
		return []
	cost_center = frappe.get_cached_value("Company", company, "cost_center")
	return [
		{
			"charge_type": "Actual",
			"account_head": account,
			"add_deduct_tax": add_deduct,
			"tax_amount": _float(amount),
			"description": _(cash_accounting.DESCRIPTION).format(**transfer.description_params()),
			"cost_center": cost_center,
			"included_in_paid_amount": 0,
		}
		for transfer in transfers
		for account, add_deduct, amount in transfer.rows()
	]


def _party_account(spec: vs.Spec, company: str) -> str:
	from erpnext.accounts.party import get_party_account

	return spec.party_account or get_party_account(spec.party_type, spec.party, company)


INVOICE_DEFAULTS = ("cost_center", "mode_of_payment")
"""The fields of the paid invoices a Payment Entry takes over when all its invoices agree on them, as ERPNext's own
payment of an invoice does."""


def _invoice_defaults(references) -> dict:
	found: dict[str, set] = {field: set() for field in INVOICE_DEFAULTS}
	for doctype in sorted({item.doctype for item in references}):
		meta = frappe.get_meta(doctype)
		fields = [field for field in INVOICE_DEFAULTS if meta.has_field(field)]
		names = [item.name for item in references if item.doctype == doctype]
		for values in frappe.get_all(doctype, filters={"name": ["in", names]}, fields=["name", *fields]):
			for field in INVOICE_DEFAULTS:
				found[field].add(values.get(field) or "")
	return {field: values.pop() for field, values in found.items() if len(values) == 1 and "" not in values}


def _payment_entry(spec: vs.Spec, row: BankRow, company: str, schedule: dict):
	pay = spec.payment_type == "Pay"
	party_account = _party_account(spec, company)
	entry = frappe.new_doc(PAYMENT_ENTRY)
	entry.update(
		{
			"payment_type": spec.payment_type,
			"company": company,
			"posting_date": row.date,
			"party_type": spec.party_type,
			"party": spec.party,
			"paid_from": spec.bank_ledger if pay else party_account,
			"paid_to": party_account if pay else spec.bank_ledger,
			"paid_amount": _float(spec.amount),
			"received_amount": _float(spec.amount),
			"source_exchange_rate": 1,
			"target_exchange_rate": 1,
			"reference_no": row.name,
			"reference_date": row.date,
			"bank_account": row.bank_account,
			"custom_remarks": 1,
			"remarks": spec.remark,
		}
		| _invoice_defaults(spec.references)
	)
	# An invoice is settled by the payment and its discount together; the deductions cover the discount.
	for doctype, invoice, term, amount in term_parts(spec, schedule):
		entry.append(
			"references",
			{
				"reference_doctype": doctype,
				"reference_name": invoice,
				"payment_term": term or None,
				"allocated_amount": _float(amount),
			},
		)
	for deduction in spec.deductions:
		entry.append(
			"deductions",
			{
				"account": deduction.account,
				"amount": _float(deduction.amount),
				"cost_center": deduction.cost_center,
				"description": deduction.description,
			},
		)
	for tax in vat_transfer_rows(spec.vat_transfers, company):
		entry.append("taxes", tax)
	return entry


def _journal_entry(spec: vs.Spec, row: BankRow, company: str):
	entry = frappe.new_doc(JOURNAL_ENTRY)
	entry.update(
		{
			"voucher_type": "Bank Entry",
			"company": company,
			"posting_date": row.date,
			"cheque_no": row.name,
			"cheque_date": row.date,
			"user_remark": spec.remark,
			"custom_remark": 1,
			"remark": spec.remark,
		}
	)
	cost_center = frappe.get_cached_value("Company", company, "cost_center")
	for line in spec.lines:
		values = {
			"account": line.account,
			"debit_in_account_currency": _float(line.debit),
			"credit_in_account_currency": _float(line.credit),
		}
		if line.party:
			values |= {"party_type": line.party_type, "party": line.party}
		if line.account == spec.bank_ledger:
			values["bank_account"] = row.bank_account
		if frappe.get_cached_value("Account", line.account, "report_type") == "Profit and Loss":
			values["cost_center"] = cost_center
		entry.append("accounts", values)
	return entry


def build(spec: vs.Spec, row: BankRow, company: str, schedule: dict | None = None):
	"""The voucher of a spec for the row, not yet saved: a Payment Entry on the bank date with the row as its
	reference, bank against the party's account, each invoice its amount by the terms of its payment schedule and
	the deductions of the spec; or a Journal Entry of the type Bank Entry with the lines of the spec, where a line
	on an income or expense account gets the company's cost center. The workbench and the apps that book through
	its interface build every voucher here."""
	if spec.doctype == PAYMENT_ENTRY:
		return _payment_entry(
			spec, row, company, schedules(spec.references) if schedule is None else schedule
		)
	return _journal_entry(spec, row, company)


def payment_entry(plan: Plan, schedule: dict | None = None):
	"""The Payment Entry of a plan that pays invoices."""
	return build(voucher_spec(plan), plan.row, plan.company, schedule)


def journal_entry(plan: Plan):
	"""The Bank Entry of a plan, with the lines of its preview."""
	return build(voucher_spec(plan), plan.row, plan.company)


def voucher(plan: Plan):
	if plan.kind == "pay_invoices":
		return payment_entry(plan)
	return journal_entry(plan)


# ---------------------------------------------------------------------------------------------------------------
# Reading back


def _lines(lines) -> dict[tuple[str, str, str], tuple[Decimal, Decimal]]:
	found: dict[tuple[str, str, str], tuple[Decimal, Decimal]] = {}
	for account, debit, credit, party_type, party in lines:
		key = (account, party_type or "", party or "")
		before = found.get(key, (money.ZERO, money.ZERO))
		found[key] = (before[0] + money.to_decimal(debit), before[1] + money.to_decimal(credit))
	return found


def _check_schedules(spec: vs.Spec, before: dict) -> None:
	"""Each named term of a paid invoice has its part less outstanding and as much more paid and discounted
	together; every other term is as it was. How ERPNext splits a part between paid and discounted is its own:
	it counts as discounted only deductions on the invoice's tax accounts, its round-off account and the
	company's default discount account."""
	parts = {(doctype, invoice, term): amount for doctype, invoice, term, amount in term_parts(spec, before)}
	after = schedules(spec.references)
	for key, terms in before.items():
		now = {term.payment_term: term for term in after[key]}
		if len(now) != len(terms):
			raise Mismatch("payment schedule")
		for term in terms:
			part = parts.get((*key, term.payment_term), money.ZERO) if term.payment_term else money.ZERO
			changed = now.get(term.payment_term)
			if changed is None:
				raise Mismatch("payment schedule")
			settled = money.to_decimal(term.paid_amount) + money.to_decimal(term.discounted_amount)
			if (
				money.to_decimal(changed.outstanding) != money.to_decimal(term.outstanding) - part
				or money.to_decimal(changed.paid_amount) + money.to_decimal(changed.discounted_amount)
				!= settled + part
			):
				raise Mismatch("payment schedule")


def _expected_lines(spec: vs.Spec, doc) -> tuple:
	"""The General Ledger lines the voucher must make: those of the spec, or for a payment without them, the bank
	against the party's account of the voucher, which must be the party account the spec names, and the lines of its
	transfers of output tax with their counter lines on the bank, as the preview of the workbench shows them."""
	if spec.lines:
		return tuple(
			(line.account, line.debit, line.credit, line.party_type, line.party) for line in spec.lines
		)
	pay = spec.payment_type == "Pay"
	party_account = doc.paid_to if pay else doc.paid_from
	if spec.party_account and party_account != spec.party_account:
		raise Mismatch("party account")
	bank = (spec.bank_ledger, money.ZERO, spec.amount) if pay else (spec.bank_ledger, spec.amount, money.ZERO)
	party = (party_account, spec.amount, money.ZERO) if pay else (party_account, money.ZERO, spec.amount)
	return (
		(*bank, "", ""),
		(*party, spec.party_type, spec.party),
		*views.vat_transfer_lines(spec.vat_transfers, spec.bank_ledger),
	)


VAT_TRANSFER_FIELDS = (
	"charge_type",
	"account_head",
	"add_deduct_tax",
	"tax_amount",
	"description",
	"cost_center",
	"included_in_paid_amount",
)


def _check_vat_transfer_rows(spec: vs.Spec, doc) -> None:
	"""The taxes of the Payment Entry are exactly the rows of the transfer of output tax, in their order, and add up
	to nothing; without a transfer it has none, as every other payment."""
	booked = [
		tuple(
			money.to_decimal(row.get(field) or 0) if field == "tax_amount" else row.get(field)
			for field in VAT_TRANSFER_FIELDS
		)
		for row in doc.get("taxes") or []
	]
	shown = [
		tuple(
			money.to_decimal(row[field]) if field == "tax_amount" else row[field]
			for field in VAT_TRANSFER_FIELDS
		)
		for row in vat_transfer_rows(spec.vat_transfers, doc.company)
	]
	if booked != shown or money.to_decimal(doc.get("total_taxes_and_charges") or 0) != 0:
		raise Mismatch("taxes")


def read_back_spec(spec: vs.Spec, row: BankRow, doctype: str, name: str, schedule: dict | None) -> None:
	"""Compare what ERPNext booked with the spec, exactly; raise Mismatch on any difference."""
	doc = frappe.get_doc(doctype, name)
	expected = {
		"docstatus": 1,
		"posting_date": row.date,
		REFERENCE_FIELD[doctype]: row.name,
		"reference_date" if doctype == PAYMENT_ENTRY else "cheque_date": row.date,
	}
	for field, value in expected.items():
		found = getdate(doc.get(field)) if isinstance(value, date) else doc.get(field)
		if found != value:
			raise Mismatch(field)
	if (doc.get(REMARK_FIELD[doctype]) or "") != spec.remark:
		raise Mismatch("remark")
	if doc.get("created_from_bank_transaction"):
		raise Mismatch("created_from_bank_transaction")
	entries = frappe.get_all(
		"GL Entry",
		filters={"voucher_type": doctype, "voucher_no": name, "is_cancelled": 0},
		fields=["account", "debit_in_account_currency", "credit_in_account_currency", "party_type", "party"],
	)
	booked = _lines(
		(
			entry.account,
			entry.debit_in_account_currency,
			entry.credit_in_account_currency,
			entry.party_type,
			entry.party,
		)
		for entry in entries
	)
	if booked != _lines(_expected_lines(spec, doc)):
		raise Mismatch("lines")
	if doctype != PAYMENT_ENTRY:
		return
	if (doc.party_type, doc.party) != (spec.party_type, spec.party) or money.to_decimal(
		doc.paid_amount
	) != spec.amount:
		raise Mismatch("party")
	references: dict[tuple[str, str], Decimal] = {}
	for reference in doc.references:
		key = (reference.reference_doctype, reference.reference_name)
		references[key] = references.get(key, money.ZERO) + money.to_decimal(reference.allocated_amount)
	wanted = {(item.doctype, item.name): item.amount for item in spec.references}
	unallocated = (
		spec.unallocated
		if spec.unallocated is not None
		else spec.amount - money.total(item.amount for item in spec.references)
	)
	if references != wanted or money.to_decimal(doc.unallocated_amount or 0) != unallocated:
		raise Mismatch("references")
	booked_deductions = sorted(
		(item.account, money.to_decimal(item.amount)) for item in doc.get("deductions") or []
	)
	shown_deductions = sorted((item.account, item.amount) for item in spec.deductions)
	if booked_deductions != shown_deductions:
		raise Mismatch("deductions")
	_check_vat_transfer_rows(spec, doc)
	_check_schedules(spec, schedule if schedule is not None else {})


def _check_row(
	row: BankRow, doctype: str, name: str, unallocated_before: Decimal, allocated: Decimal
) -> None:
	after = frappe.get_doc(BANK_TRANSACTION, row.name)
	linked = sum(
		(
			money.to_decimal(entry.allocated_amount)
			for entry in after.payment_entries
			if (entry.payment_document, entry.payment_entry) == (doctype, name)
		),
		money.ZERO,
	)
	if linked != allocated or money.to_decimal(after.unallocated_amount) != unallocated_before - allocated:
		raise Mismatch("bank transaction")


def _check_cleared(row: BankRow, bank_ledger: str, doctype: str, name: str, allocated: Decimal) -> None:
	"""ERPNext's bank reconciliation counts a voucher booked for the row as exactly what the row holds of it, so
	the voucher is cleared on the bank date and left open for no other bank transaction: it adds up each General
	Ledger line on the bank account on its own and clears a voucher only when the row holds all it counts
	(bank_transaction.py:202-224, :481-515)."""
	key = (doctype, name)
	counted = get_related_bank_gl_entries([key]).get(key, {}).get(bank_ledger)
	if counted is None or money.to_decimal(counted) != allocated:
		raise Mismatch("clearance")
	cleared = frappe.db.get_value(doctype, name, "clearance_date")
	if not cleared or getdate(cleared) != row.date:
		raise Mismatch("clearance")


def read_back(
	plan: Plan, doctype: str, name: str, unallocated_before: Decimal, schedule: dict | None = None
) -> None:
	"""Compare what ERPNext booked with the preview, exactly; raise Mismatch on any difference."""
	if plan.kind == "assign_voucher":
		allocated = money.to_decimal(plan.preview["allocations"][0]["allocated"])
	else:
		read_back_spec(voucher_spec(plan), plan.row, doctype, name, schedule)
		allocated = unallocated_before
	_check_row(plan.row, doctype, name, unallocated_before, allocated)
	if plan.kind != "assign_voucher":
		_check_cleared(plan.row, plan.account.gl_account, doctype, name, allocated)


# ---------------------------------------------------------------------------------------------------------------
# Posting


def _post(
	name: str, kind: str, choice: object, preview_digest: str, row_version: str, proposals: Proposals
) -> dict:
	values = lock(name)
	_check_version(values, row_version)
	plan = reading.plan(values, kind, choice, proposals)
	if plan.preview["preview_digest"] != preview_digest:
		raise refuse("preview_changed", PREVIEW_CHANGED)
	return book(values, plan, kind, choice, proposals)


def book(values: dict, plan: Plan, kind: str, choice: object, proposals: Proposals) -> dict:
	"""Book a plan whose preview the person has confirmed: the voucher built and submitted, reconciled with the
	row, read back and recorded with the provider of rule proposals. Raises Refused; the caller holds the
	savepoint."""
	failed = views.failed(plan.preview)
	if failed:
		sentence = failed[0]["sentence"]
		raise reading.refuse_sentence(sentence["code"], sentence["template"], sentence["params"])
	unallocated = plan.row.unallocated
	schedule = schedules(voucher_spec(plan).references) if kind == "pay_invoices" else None
	shown = {
		"candidates": reading.detail_of(values)["candidates"] if proposals.available else [],
		"chosen": contract.chosen_references(kind, reading._choice(choice)),
		"preview_digest": plan.preview["preview_digest"],
	}
	if kind == "assign_voucher":
		doctype, voucher_name = plan.voucher.doctype, plan.voucher.name
	else:
		doc = payment_entry(plan, schedule) if kind == "pay_invoices" else voucher(plan)
		doc.insert()
		doc.submit()
		doctype, voucher_name = doc.doctype, doc.name
	reconcile_vouchers(
		plan.row.name,
		json.dumps([{"payment_doctype": doctype, "payment_name": voucher_name}]),
		is_new_voucher=kind != "assign_voucher",
	)
	try:
		read_back(plan, doctype, voucher_name, unallocated, schedule)
	except Mismatch:
		raise refuse("readback_mismatch", READBACK_MISMATCH) from None
	result = {"doctype": doctype, "name": voucher_name}
	try:
		after_post(plan.row.name, result, shown)
	except providers.NotRecorded as error:
		raise _not_recorded(error) from None
	except Exception as error:
		raise refuse("after_post_failed", AFTER_POST_FAILED, _message(error)) from None
	return {"doctype": doctype, "name": voucher_name}


def _prepare(spec: object, values: dict) -> tuple[BankRow, str, vs.Spec, list[dict]]:
	"""The checks of a voucher another app describes, against its row as read: the spec checked against the row,
	each line of a Journal Entry and each invoice of a Payment Entry checked as the workbench checks its own, the
	party account taken from the invoices, the transfers of output tax a payment carries on the bank date worked out
	or refused as in the workbench, and the checks of a preview repeated. Returns the row, the company, the spec with
	what the workbench adds and the notices for the caller. Raises Refused; writes nothing."""
	row = reading.bank_row(values)
	company = values.company
	try:
		settings = reading.booking_settings(company, row.date)
	except frappe.ValidationError:
		raise refuse("not_set_up", reading.NOT_SET_UP, company) from None
	account = next((item for item in reading.own_accounts(company) if item.name == row.bank_account), None)
	if account is None or not account.gl_account:
		frappe.throw(_(reading.NOT_FOUND).format(row.name), frappe.DoesNotExistError)
	if row.unallocated <= 0:
		raise refuse("row_reconciled", views.TEMPLATES[views.ROW_RECONCILED])
	try:
		checked = vs.read(spec, row, account.gl_account)
	except vs.Refused as refused:
		raise refuse(refused.code, SPEC_REFUSED, refused.field, refused.code) from None
	currency = frappe.get_cached_value("Company", company, "default_currency") or ""
	found = [
		reading.counter_line(company, currency, line, account, row.direction)
		for line in checked.counter_lines
	]
	reading.settlement_mix(checked.counter_lines, found, row.direction)
	reading.taxed_lines(settings, checked.counter_lines, row.date)
	if checked.doctype == PAYMENT_ENTRY:
		checked = dataclasses.replace(checked, party_account=reading.open_references(company, checked))
		checked = dataclasses.replace(
			checked, vat_transfers=reading.spec_transfers(company, settings, checked, row.date)
		)
	found = reading.states(company, [values], reading.NO_PROPOSALS)
	shown = {"kind": "book_voucher", "doctype": checked.doctype}
	failed = [
		check
		for check in reading.checks(reading.with_state(row, found), found, company, currency, shown)
		if not check["passed"]
	]
	if failed:
		sentence = failed[0]["sentence"]
		raise reading.refuse_sentence(sentence["code"], sentence["template"], sentence["params"])
	return row, company, checked, _notices(settings, checked, row.date)


def _notices(settings: facts.Settings, spec: vs.Spec, day: date) -> list[dict]:
	"""What the caller should know about a voucher that is booked: that the output tax a customer's payment contains
	is not transferred, for a company marked as taxed on payments received on a site without ERP-Germany."""
	told = (
		spec.doctype == PAYMENT_ENTRY
		and (spec.payment_type, spec.party_type) == ("Receive", "Customer")
		and cash_accounting.not_transferred(settings, day)
	)
	code = views.VAT_NOT_TRANSFERRED
	return [{"code": code, "message": _(views.TEMPLATES[code])}] if told else []


def _answer(answer: dict, notices: list[dict]) -> dict:
	"""The answer of the interface; ``notices`` is there only when there is one, so every other answer keeps its keys."""
	return answer | {"notices": notices} if notices else answer


def _row_of(spec: object) -> str:
	name = spec.get("bank_transaction") if isinstance(spec, dict) else None
	return str(name or "")


def _book_spec(spec: object) -> dict:
	"""A voucher another app describes, booked for its row with the workbench's own builder and read-back, the row
	locked and read again as the person may read it."""
	row, company, checked, notices = _prepare(spec, lock(_row_of(spec)))
	schedule = schedules(checked.references) if checked.doctype == PAYMENT_ENTRY else None
	doc = build(checked, row, company, schedule)
	doc.insert()
	doc.submit()
	reconcile_vouchers(
		row.name,
		json.dumps([{"payment_doctype": doc.doctype, "payment_name": doc.name}]),
		is_new_voucher=True,
	)
	try:
		read_back_spec(checked, row, doc.doctype, doc.name, schedule)
		_check_row(row, doc.doctype, doc.name, row.unallocated, row.unallocated)
		_check_cleared(row, checked.bank_ledger, doc.doctype, doc.name, row.unallocated)
	except Mismatch:
		raise refuse("readback_mismatch", READBACK_MISMATCH) from None
	return _answer({"ok": True, "voucher": {"doctype": doc.doctype, "name": doc.name}}, notices)


def book_voucher(spec: object, *, savepoint_name: str = "bankbote_book_voucher") -> dict:
	"""Book the voucher a spec describes for its row (voucher_spec.read) and reconcile it with the row, or refuse
	with a stable code; nothing is recorded with a provider of rule proposals, since the caller records its own
	decision. ``notices`` in the answer says what the caller should know about the voucher. Everything is rolled back
	to the savepoint when it refuses."""
	return _guarded(savepoint_name, lambda: _book_spec(spec))


def check_voucher(spec: object, *, savepoint_name: str = "bankbote_check_voucher") -> dict:
	"""The checks book_voucher makes before it books, without booking or locking anything: {"ok": True} when the
	voucher would be booked as far as the site shows now, otherwise the refusal book_voucher would give."""

	def step() -> dict:
		*_checked, notices = _prepare(spec, reading.find_row(_row_of(spec)))
		return _answer({"ok": True}, notices)

	return _guarded(savepoint_name, step)


def _touches_transit(company: str, doctype: str, name: str) -> bool:
	"""Whether the voucher has a General Ledger line on the transit account of the company: then the transit
	view of the page's header changed."""
	transit = frappe.db.get_value(reading.SETTINGS, company, "transit_account")
	return bool(transit) and bool(
		frappe.db.exists("GL Entry", {"voucher_type": doctype, "voucher_no": name, "account": transit})
	)


def post(
	name: str,
	kind: str,
	choice: object,
	preview_digest: str,
	row_version: str,
	proposals: Proposals = reading.NO_PROPOSALS,
	*,
	savepoint_name: str = "bankbote_post",
) -> dict:
	"""Book exactly the preview that was shown and reconcile it with the row."""
	answer = _guarded(
		savepoint_name, lambda: {"voucher": _post(name, kind, choice, preview_digest, row_version, proposals)}
	)
	if "voucher" not in answer:
		return answer
	values = reading.find_row(name)
	voucher = answer["voucher"]
	return {
		"ok": True,
		"voucher": voucher,
		"row": reading.detail_of(values, proposals),
		"transit_changed": _touches_transit(values.company, voucher["doctype"], voucher["name"]),
	}


def post_many(items: object, check, proposals: Proposals = reading.NO_PROPOSALS) -> dict:
	"""Each item checked and posted on its own, each in its own savepoint; ``check`` is the access check of the
	page for a row and raises when the person may not post it."""
	items = frappe.parse_json(items) if isinstance(items, str) else items
	if not isinstance(items, list) or not all(isinstance(item, dict) for item in items):
		return refuse("invalid_choice", reading.INVALID_CHOICE).answer()
	if len(items) > MAX_ITEMS:
		return refuse("too_many", TOO_MANY, MAX_ITEMS).answer()
	results = []
	transit_changed = False
	for index, item in enumerate(items):
		name = str(item.get("bank_transaction") or "")
		try:
			check(name)
			answer = post(
				name,
				item.get("kind"),
				item.get("choice"),
				item.get("preview_digest"),
				item.get("row_version"),
				proposals,
				savepoint_name=f"bankbote_post_{index}",
			)
		except (frappe.PermissionError, frappe.DoesNotExistError) as error:
			answer = refuse("not_permitted", NOT_PERMITTED, _message(error)).answer()
		if answer["ok"]:
			transit_changed = transit_changed or answer["transit_changed"]
			results.append({"bank_transaction": name, "ok": True, "voucher": answer["voucher"]})
		else:
			results.append(
				{
					"bank_transaction": name,
					"ok": False,
					"reason": answer["reason"],
					"message": answer["message"],
				}
			)
	return {"ok": True, "results": results, "transit_changed": transit_changed}


# ---------------------------------------------------------------------------------------------------------------
# Undo


def _link(values: dict, doctype: str, name: str):
	row = frappe.get_doc(BANK_TRANSACTION, values.name)
	entry = next(
		(
			entry
			for entry in row.payment_entries
			if (entry.payment_document, entry.payment_entry) == (doctype, str(name or ""))
		),
		None,
	)
	if entry is None:
		raise refuse("not_linked", NOT_LINKED, _(doctype or ""), name)
	return row, entry


def reversal_date(doctype: str, name: str) -> date:
	"""The date of the reversal a cancellation books: today with ERPNext's immutable ledger, otherwise the
	posting date of the voucher."""
	from erpnext.accounts.utils import is_immutable_ledger_enabled

	if is_immutable_ledger_enabled():
		return getdate()
	return getdate(frappe.db.get_value(doctype, name, "posting_date"))


def undo_options(values: dict, doctype: str, name: str) -> dict:
	"""How a voucher of the row can be undone: a voucher created here only by cancelling it; one reconciled
	outside the workbench by cancelling or by unlinking, which the person chooses. Cancelling needs the right to
	cancel the voucher."""
	try:
		_row, entry = _link(values, doctype, name)
	except Refused as refused:
		return refused.answer()
	here = reading.created_here(values.name, entry.payment_document, entry.payment_entry)
	modes = []
	if frappe.db.get_value(doctype, name, "docstatus") == 1 and frappe.has_permission(
		doctype, "cancel", doc=name
	):
		modes.append("cancel")
	if not here:
		modes.append("unlink")
	return {
		"ok": True,
		"modes": modes,
		"reversal_date": reversal_date(doctype, name).isoformat(),
		"created_here": here,
		"invoices": capture_reading.captured_invoices(values.name, name) if doctype == PAYMENT_ENTRY else [],
	}


def _undo(
	name: str, doctype: str, voucher_name: str, mode: str, reason: str, cancel_invoices: bool = False
) -> dict:
	values = lock(name)
	reason = (reason or "").strip() if isinstance(reason, str) else ""
	if not reason:
		raise refuse("reason_missing", REASON_MISSING)
	options = undo_options(values, doctype, voucher_name)
	if not options["ok"]:
		raise Refused(options["reason"], options["message"])
	if mode not in options["modes"]:
		raise refuse("mode_not_possible", MODE_NOT_POSSIBLE)
	if mode == "cancel":
		check = reading.period_check(values.company, doctype, getdate(options["reversal_date"]))
		if not check["passed"]:
			sentence = check["sentence"]
			raise reading.refuse_sentence(sentence["code"], sentence["template"], sentence["params"])
		doc = frappe.get_doc(doctype, voucher_name)
		doc.cancel()
		doc.add_comment("Comment", _(UNDONE_CANCELLED).format(name, reason))
		for invoice in options["invoices"] if cancel_invoices else []:
			captured = frappe.get_doc(invoice["doctype"], invoice["name"])
			captured.cancel()
			captured.add_comment("Comment", _(UNDONE_CANCELLED).format(name, reason))
	else:
		row, entry = _link(values, doctype, voucher_name)
		row.remove_payment_entry(entry)
		row.save()
		frappe.get_doc(doctype, voucher_name).add_comment("Comment", _(UNDONE_UNLINKED).format(name, reason))
	if frappe.db.exists(
		"Bank Transaction Payments",
		{"parent": name, "payment_document": doctype, "payment_entry": voucher_name},
	):
		raise refuse("readback_mismatch", READBACK_MISMATCH)
	try:
		after_undo(name, {"doctype": doctype, "name": voucher_name}, reason)
	except providers.NotRecorded as error:
		raise _not_recorded(error) from None
	return {"reversal_date": options["reversal_date"]}


def undo(
	name: str,
	doctype: str,
	voucher_name: str,
	mode: str,
	reason: str,
	proposals: Proposals = reading.NO_PROPOSALS,
	cancel_invoices: bool = False,
) -> dict:
	answer = _guarded(
		"bankbote_undo",
		lambda: {"undone": _undo(name, doctype, voucher_name, mode, reason, cancel_invoices)},
	)
	if "undone" not in answer:
		return answer
	values = reading.find_row(name)
	return {
		"ok": True,
		"row": reading.detail_of(values, proposals),
		"reversal_date": answer["undone"]["reversal_date"],
		"transit_changed": mode == "cancel" and _touches_transit(values.company, doctype, voucher_name),
	}


# ---------------------------------------------------------------------------------------------------------------
# Drafts, holds and duplicates


def _bank_line_only(values: dict) -> dict:
	"""A draft Bank Entry with only the line on the bank's ledger account, for the person to complete in the
	form; ERPNext checks the balance of a Journal Entry only when it is submitted."""
	row = reading.with_state(reading.bank_row(values), _states(values))
	if row.unallocated <= 0:
		raise refuse("row_reconciled", views.TEMPLATES[views.ROW_RECONCILED])
	account = next(item for item in reading.own_accounts(values.company) if item.name == row.bank_account)
	currency = frappe.get_cached_value("Company", values.company, "default_currency") or ""
	shown = {"kind": views.COUNTER_ACCOUNT, "doctype": JOURNAL_ENTRY}
	failed = [
		check
		for check in reading.checks(row, _states(values), values.company, currency, shown)
		if not check["passed"] and check["code"] != views.PERIOD
	]
	if failed:
		sentence = failed[0]["sentence"]
		raise reading.refuse_sentence(sentence["code"], sentence["template"], sentence["params"])
	amount = money.text(row.unallocated)
	line = {
		"account": account.gl_account,
		"debit": amount if row.direction != OUT else "0",
		"credit": amount if row.direction == OUT else "0",
	}
	plan = Plan(
		row=row, company=values.company, account=account, preview={"lines": [line]}, kind="bank_entry"
	)
	doc = journal_entry(plan)
	doc.insert()
	return {"ok": True, "doctype": doc.doctype, "name": doc.name}


def _draft(name: str, kind: str, choice: object, proposals: Proposals) -> dict:
	if kind == "assign_voucher":
		raise refuse("no_draft_of_an_assignment", NO_DRAFT_OF_AN_ASSIGNMENT)
	values = lock(name)
	if kind == "bank_entry" and not reading._text(reading._choice(choice).get("account")):
		return _bank_line_only(values)
	plan = reading.plan(values, kind, choice, proposals)
	failed = [check for check in views.failed(plan.preview) if check["code"] != views.PERIOD]
	if failed:
		sentence = failed[0]["sentence"]
		raise reading.refuse_sentence(sentence["code"], sentence["template"], sentence["params"])
	doc = voucher(plan)
	doc.insert()
	return {"ok": True, "doctype": doc.doctype, "name": doc.name}


def draft(name: str, kind: str, choice: object, proposals: Proposals = reading.NO_PROPOSALS) -> dict:
	"""A draft voucher with the row as its reference, which reserves the row until it is submitted or deleted. A
	draft is made also in a closed period: the person may change its date in the form. A bank entry without a
	counter account is drafted with the bank line only."""
	return _guarded("bankbote_draft", lambda: _draft(name, kind, choice, proposals))


def _states(values: dict) -> reading.States:
	return reading.states(values.company, [values], reading.NO_PROPOSALS)


def _hold(name: str, note: object) -> dict:
	values = lock(name)
	note = note.strip() if isinstance(note, str) else ""
	if not note:
		raise refuse("note_missing", NOTE_MISSING)
	if name in _states(values).held:
		raise refuse("already_held", ALREADY_HELD)
	if money.to_decimal(values.unallocated_amount or 0) <= 0:
		raise refuse("row_reconciled", views.TEMPLATES[views.ROW_RECONCILED])
	assign_to.add(
		{
			"assign_to": [frappe.session.user],
			"doctype": BANK_TRANSACTION,
			"name": name,
			"description": frappe.utils.escape_html(note),
		}
	)
	return {}


def hold(name: str, note: object, proposals: Proposals = reading.NO_PROPOSALS) -> dict:
	"""Put the row on hold with a note: an open assignment (ToDo) on the row, to the person, as the desk makes it."""
	answer = _guarded("bankbote_hold", lambda: _hold(name, note))
	return (
		answer
		if "ok" in answer
		else {"ok": True, "row": reading.detail_of(reading.find_row(name), proposals)}
	)


def _release(name: str) -> dict:
	values = lock(name)
	if name not in _states(values).held:
		raise refuse("not_held", NOT_HELD)
	assign_to.close_all_assignments(BANK_TRANSACTION, name)
	return {}


def release(name: str, proposals: Proposals = reading.NO_PROPOSALS) -> dict:
	"""Take the row off hold: every open assignment on it is closed."""
	answer = _guarded("bankbote_release", lambda: _release(name))
	return (
		answer
		if "ok" in answer
		else {"ok": True, "row": reading.detail_of(reading.find_row(name), proposals)}
	)


def _twins(values: dict) -> list[str]:
	return frappe.get_all(
		BANK_TRANSACTION,
		filters={
			"company": values.company,
			"docstatus": 1,
			"bank_account": values.bank_account,
			"transaction_id": (values.get("transaction_id") or "").strip(),
			"name": ["!=", values.name],
		},
		pluck="name",
		order_by="name asc",
	)


def _settle(name: str, decision: str, reason: object) -> dict:
	if decision not in DECISIONS:
		raise refuse("invalid_decision", INVALID_DECISION)
	reason = reason.strip() if isinstance(reason, str) else ""
	if decision == "is_duplicate" and not reason:
		raise refuse("reason_missing", DUPLICATE_REASON_MISSING)
	values = lock(name)
	if name not in _states(values).duplicates:
		raise refuse("not_a_possible_duplicate", NOT_A_POSSIBLE_DUPLICATE)
	twins = ", ".join(_twins(values))
	row = frappe.get_doc(BANK_TRANSACTION, name)
	if decision == "not_a_duplicate":
		DocTags(BANK_TRANSACTION).add(name, reading.NOT_A_DUPLICATE)
		row.add_comment("Comment", _(SETTLED_AS_NOT_A_DUPLICATE).format(twins))
		return {"row": name}
	if money.to_decimal(row.allocated_amount or 0) > 0 or row.payment_entries:
		raise refuse("duplicate_reconciled", DUPLICATE_RECONCILED)
	if not frappe.has_permission(BANK_TRANSACTION, "cancel", doc=name):
		frappe.throw(_(CANCEL_NOT_ALLOWED), frappe.PermissionError)
	row.cancel()
	row.add_comment("Comment", _(CANCELLED_AS_DUPLICATE).format(twins, reason))
	return {"row": None}


def duplicate_options(values: dict) -> dict:
	"""What settling the row will do, in words, for the page to ask before it settles: the other rows with its
	transaction id, the sentence for each decision, and that "is_duplicate" needs a reason."""
	if values.name not in _states(values).duplicates:
		return refuse("not_a_possible_duplicate", NOT_A_POSSIBLE_DUPLICATE).answer()
	twins = _twins(values)
	return {
		"ok": True,
		"twins": twins,
		"reason_required": True,
		"is_duplicate": _(WILL_CANCEL).format(values.name, ", ".join(twins)),
		"not_a_duplicate": _(WILL_KEEP).format(values.name, ", ".join(twins)),
	}


def settle_duplicate(
	name: str, decision: str, proposals: Proposals = reading.NO_PROPOSALS, reason: object = None
) -> dict:
	"""Settle a possible duplicate. "is_duplicate" cancels the row, which ERPNext offers for a Bank Transaction
	and which takes it out of every list, with a comment that names its twins; "not_a_duplicate" tags it, a
	durable mark of Frappe's own that anyone can see and remove in the desk, with a comment as well."""
	answer = _guarded("bankbote_settle", lambda: _settle(name, decision, reason))
	if "row" not in answer:
		return answer
	row = reading.detail_of(reading.find_row(answer["row"]), proposals) if answer["row"] else None
	return {"ok": True, "row": row}
