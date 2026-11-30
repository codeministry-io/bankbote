"""Reading the reconciliation from the site: bank rows, the company's own and its parties' bank accounts, open
invoices, posted vouchers, reservations, holds and duplicates, turned into the facts of facts.py and from there
into the view models of views.py (docs/reconciliation.md, "What the workbench reads").

Every query is limited to one company and runs through frappe.get_list where it returns data the page shows, so
the person's permissions apply, User Permissions on Company included. Three queries deliberately do not: the
draft vouchers that reserve a row, the open assignments that hold it and the rows that share its transaction id.
They only decide whether a row may be posted, and hiding one of them from a person would let that person book a
row twice. Each list or detail costs a fixed number of queries, whatever the number of rows; the limits below keep
each query bounded and say so in a note when they cut something off."""

import html
from collections.abc import Callable, Collection, Iterable, Sequence
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

import frappe
from frappe import _
from frappe.query_builder.functions import Sum
from frappe.utils import getdate, strip_html

from bankbote import bank_transaction_fields
from bankbote.reconciliation import allocation, money, ranking, transfers, views
from bankbote.reconciliation.facts import (
	BANK_TRANSACTION,
	IN,
	JOURNAL_ENTRY,
	OUT,
	PAYMENT_ENTRY,
	PURCHASE_INVOICE,
	SALES_INVOICE,
	UNKNOWN,
	BankRow,
	Known,
	OpenInvoice,
	OwnBankAccount,
	PartyBankAccount,
	PostedVoucher,
	Settings,
	has_value,
	normalise_iban,
)

SETTINGS = "Reconciliation Settings"
PAGE_SIZE = 50
MAX_ROWS = 500
MAX_INVOICES = 2000
MAX_VOUCHERS = 200
VOUCHER_DAYS = 60
# How far back the pairs that teach the IBANs of a payment service are looked for, and how many rows at most.
SERVICE_DAYS = 400
MAX_SERVICE_ROWS = 2000
MAX_LEGS = 500
MAX_PARTY_ACCOUNTS = 5000
# A field another app may add to Bank Transaction to reserve a row for a voucher; read only where it exists.
RESERVATION_FIELD = "reserved_voucher"
# The tag a person's decision "not a duplicate" leaves on a row (settle_duplicate).
NOT_A_DUPLICATE = "Not a duplicate"

KINDS = ("assign_voucher", "pay_invoices", "bank_entry", "bank_fee", "transfer_leg")
ASSIGNABLE = (PAYMENT_ENTRY, JOURNAL_ENTRY)
# Accounts a bank entry of the workbench never books to: a tax line belongs on an invoice, a party account needs
# a party (a payment), a bank or cash account is a transfer, and stock is not touched by a bank row.
NOT_A_COUNTER_ACCOUNT = frozenset({"Tax", "Receivable", "Payable", "Bank", "Cash", "Stock"})

NOT_SET_UP = (
	"The Reconciliation Workbench is not set up for {0}. Ask an Accounts Manager to enable its Reconciliation "
	"Settings."
)
NOT_FOUND = "Bank transaction {0} was not found, or you may not read it."
NOT_SUBMITTED = "Bank transaction {0} is not submitted. Only submitted bank transactions are reconciled."
UNKNOWN_KIND = "This kind of voucher is not offered. Choose one the page offers and try again."
INVALID_CHOICE = "The choice for this voucher is incomplete. Choose again on the page."
INVOICE_NOT_OPEN = (
	"{0} {1} is not an open invoice of {2} any more. Reload the bank transaction and choose again."
)
VOUCHER_NOT_FOUND = "{0} {1} is not a submitted voucher of {2}. Reload the bank transaction and choose again."
VOUCHER_NOT_ON_ACCOUNT = (
	"{0} {1} does not book on the bank account of this bank transaction, so it cannot settle it."
)
VOUCHER_WRONG_DIRECTION = (
	"{0} {1} books in the other direction than this bank transaction, so it cannot settle it."
)
VOUCHER_USED_UP = "{0} {1} is fully reconciled with other bank transactions already."
VOUCHER_ALREADY_ASSIGNED = "{0} {1} is already assigned to this bank transaction."
NO_FEE_ACCOUNT = "No fee account is set in the Reconciliation Settings. Ask an Accounts Manager to set one."
NO_TRANSIT_ACCOUNT = (
	"No transit account is set in the Reconciliation Settings. Ask an Accounts Manager to set one."
)
COUNTER_ROW_NOT_FOUND = "Bank transaction {0} is not a bank transaction of {1} you may read."
ACCOUNT_NOT_FOUND = "The account {0} is not an account of {1} you may read. Choose another one."
ACCOUNT_NOT_POSTABLE = "The account {0} is a group or disabled account. Choose an account that takes entries."
ACCOUNT_NOT_A_COUNTER_ACCOUNT = (
	"The account {0} is a {1} account. The workbench books no tax, party, bank, cash or stock lines: pay an "
	"invoice, book a transfer leg, or enter an expense with input tax as a paid purchase invoice."
)
ACCOUNT_IN_ANOTHER_CURRENCY = "The account {0} is kept in {1}. Choose an account in {2}."
NOTHING_TO_POST = "This bank transaction has nothing left to reconcile."


class Refused(Exception):
	"""A choice the workbench cannot preview or post: a stable code and the translated sentence for the page."""

	def __init__(self, code: str, message: str):
		super().__init__(message)
		self.code = code
		self.message = message

	def answer(self) -> dict:
		return {"ok": False, "reason": self.code, "message": self.message}


def refuse(code: str, template: str, *arguments: object) -> Refused:
	return Refused(code, _(template).format(*arguments))


def refuse_sentence(code: str, template: str, params: dict) -> Refused:
	return Refused(code, _(template).format(**params))


@dataclass(frozen=True)
class Proposals:
	"""The optional provider of rule proposals as the reading sees it: whether it is there, and which of the
	named rows have an open proposal. Another module wires the real provider in."""

	available: bool
	lookup: Callable[[Sequence[str]], Collection[str]]


NO_PROPOSALS = Proposals(False, lambda names: frozenset())


# ---------------------------------------------------------------------------------------------------------------
# Facts of the site


@dataclass
class Site:
	"""What one request has read about a company: settings, accounts, parties, invoices and vouchers."""

	company: str
	company_currency: str
	settings: Settings
	accounts: list[OwnBankAccount]
	parties: list[PartyBankAccount] = field(default_factory=list)
	invoices: list[OpenInvoice] = field(default_factory=list)
	vouchers: dict[str, list[PostedVoucher]] = field(default_factory=dict)
	rows: list[BankRow] = field(default_factory=list)
	raw: dict[str, dict] = field(default_factory=dict)
	notes: list[dict] = field(default_factory=list)

	def account(self, name: str) -> OwnBankAccount | None:
		return next((account for account in self.accounts if account.name == name), None)


def require_settings(company: str) -> dict:
	values = frappe.db.get_value(
		SETTINGS,
		company,
		[
			"enabled",
			"transit_account",
			"fee_account",
			"transfer_window_days",
			"sales_invoice_pattern",
			"purchase_invoice_pattern",
		],
		as_dict=True,
	)
	if not values or not values.enabled:
		frappe.throw(_(NOT_SET_UP).format(company))
	return values


def _settings(values: dict, service_ibans: frozenset[str] = frozenset()) -> Settings:
	return Settings(
		transfer_window_days=values.transfer_window_days or 0,
		transit_account=values.transit_account or "",
		fee_account=values.fee_account or "",
		sales_invoice_pattern=values.sales_invoice_pattern or "",
		purchase_invoice_pattern=values.purchase_invoice_pattern or "",
		payment_service_ibans=service_ibans,
	)


def own_accounts(company: str) -> list[OwnBankAccount]:
	"""The company's own bank accounts the person may read, disabled ones included: their rows may still be
	open, and a transfer may name them."""
	meta = frappe.get_meta("Bank Account")
	return [
		OwnBankAccount(
			name=account.name,
			gl_account=account.account or "",
			iban=_known(meta, account, "iban"),
			account_number=_known(meta, account, "bank_account_no"),
		)
		for account in frappe.get_list(
			"Bank Account",
			filters={"company": company, "is_company_account": 1},
			fields=["name", "account", "iban", "bank_account_no"],
			order_by="name asc",
			limit_page_length=0,
		)
	]


def _known(meta, values: dict, fieldname: str) -> Known[str]:
	"""A field the site does not have is unknown; a database NULL of a field it has is known and empty."""
	if not meta.has_field(fieldname):
		return UNKNOWN
	value = values.get(fieldname)
	if value is None:
		return ""
	if isinstance(value, float | int):
		return money.text(value)
	return str(value)


def _row_fields() -> list[str]:
	meta = frappe.get_meta(BANK_TRANSACTION)
	standard = [
		"name",
		"bank_account",
		"company",
		"date",
		"deposit",
		"withdrawal",
		"unallocated_amount",
		"currency",
		"modified",
		"docstatus",
		"_user_tags",
	]
	optional = [
		"description",
		"reference_number",
		"bank_party_name",
		"bank_party_iban",
		"transaction_id",
		"transaction_type",
		"party_type",
		"party",
		RESERVATION_FIELD,
		*bank_transaction_fields.VALUE_FIELDS,
	]
	return standard + [name for name in optional if meta.has_field(name)]


def _bank_row(values: dict, meta) -> BankRow | None:
	"""A row as facts; None for one the facts cannot hold, such as a row without an amount."""
	try:
		return BankRow(
			name=values.name,
			bank_account=values.bank_account or "",
			date=getdate(values.date),
			deposit=values.deposit or 0,
			withdrawal=values.withdrawal or 0,
			unallocated=values.unallocated_amount or 0,
			currency=values.currency or "",
			description=_known(meta, values, "description"),
			reference_number=_known(meta, values, "reference_number"),
			counterparty_name=_known(meta, values, "bank_party_name"),
			counterparty_iban=_known(meta, values, "bank_party_iban"),
			transaction_id=_known(meta, values, "transaction_id"),
			transaction_type=_known(meta, values, "transaction_type"),
			party_type=_known(meta, values, "party_type"),
			party=_known(meta, values, "party"),
			fields=tuple(
				(name, _known(meta, values, name))
				for name in bank_transaction_fields.VALUE_FIELDS
				if meta.has_field(name)
			),
		)
	except ValueError:
		return None


def _rows(filters: list, limit: int, or_filters: list | None = None) -> list[dict]:
	return frappe.get_list(
		BANK_TRANSACTION,
		filters=filters,
		or_filters=or_filters,
		fields=_row_fields(),
		order_by="date asc, name asc",
		limit_page_length=limit,
	)


def find_row(name: str) -> dict:
	"""A submitted bank transaction the person may read; refused as not found otherwise."""
	found = _rows([["name", "=", str(name or "")]], 1)
	if not found:
		frappe.throw(_(NOT_FOUND).format(name), frappe.DoesNotExistError)
	if found[0].docstatus != 1:
		frappe.throw(_(NOT_SUBMITTED).format(name))
	return found[0]


def bank_row(values: dict) -> BankRow:
	row = _bank_row(values, frappe.get_meta(BANK_TRANSACTION))
	if row is None:
		frappe.throw(_(NOTHING_TO_POST))
	return row


def _open_rows(company: str, accounts: Sequence[str], start: date, end: date) -> list[dict]:
	return _rows(
		[
			["company", "=", company],
			["docstatus", "=", 1],
			["unallocated_amount", ">", 0],
			["date", ">=", start],
			["date", "<=", end],
			["bank_account", "in", list(accounts) or [""]],
		],
		MAX_ROWS + 1,
	)


def _service_ibans(company: str, accounts: Sequence[OwnBankAccount], end: date) -> frozenset[str]:
	"""The IBANs of the payment service, learnt from the pairs of the last SERVICE_DAYS; no query at all when the
	company has no account at a payment service or the site lacks the field of its bank reference."""
	meta = frappe.get_meta(BANK_TRANSACTION)
	if not any(account.is_payment_service for account in accounts) or not meta.has_field(
		transfers.SERVICE_REFERENCE_FIELD
	):
		return frozenset()
	found = _rows(
		[
			["company", "=", company],
			["docstatus", "=", 1],
			["date", ">=", end - timedelta(days=SERVICE_DAYS)],
			["date", "<=", end],
			["bank_account", "in", [account.name for account in accounts]],
		],
		MAX_SERVICE_ROWS,
		or_filters=[
			["bank_party_iban", "is", "set"],
			["transaction_type", "in", sorted(transfers.SERVICE_TRANSFER_CODES)],
		],
	)
	rows = [row for row in (_bank_row(values, meta) for values in found) if row is not None]
	return transfers.service_ibans(accounts, rows)


def _parties(company: str, rows: Iterable[BankRow]) -> list[PartyBankAccount]:
	"""Bank accounts of enabled customers and suppliers whose IBAN is exactly a counterparty IBAN of the rows;
	a bank account that names a company counts only for this one."""
	ibans = {normalise_iban(row.counterparty_iban) for row in rows if has_value(row.counterparty_iban)}
	if not ibans:
		return []
	accounts = [
		account
		for account in frappe.get_list(
			"Bank Account",
			filters=[
				["is_company_account", "=", 0],
				["party_type", "in", ["Customer", "Supplier"]],
				["iban", "is", "set"],
				["disabled", "=", 0],
			],
			or_filters=[["company", "=", company], ["company", "is", "not set"]],
			fields=["party_type", "party", "iban"],
			limit_page_length=MAX_PARTY_ACCOUNTS,
		)
		if account.party and normalise_iban(account.iban) in ibans
	]
	names = {}
	for party_type, title in (("Customer", "customer_name"), ("Supplier", "supplier_name")):
		wanted = sorted({account.party for account in accounts if account.party_type == party_type})
		if wanted:
			names[party_type] = {
				party.name: party[title]
				for party in frappe.get_list(
					party_type,
					filters={"name": ["in", wanted], "disabled": 0},
					fields=["name", title],
					limit_page_length=0,
				)
			}
	return [
		PartyBankAccount(
			party_type=account.party_type,
			party=account.party,
			party_name=names[account.party_type][account.party] or account.party,
			iban=account.iban,
		)
		for account in accounts
		if account.party in names.get(account.party_type, {})
	]


INVOICE_QUERIES = {
	SALES_INVOICE: ("customer", "customer_name", "debit_to", "Customer", None),
	PURCHASE_INVOICE: ("supplier", "supplier_name", "credit_to", "Supplier", "bill_no"),
}


def _invoice(doctype: str, values: dict) -> OpenInvoice:
	party, party_name, account, party_type, bill_no = INVOICE_QUERIES[doctype]
	return OpenInvoice(
		doctype=doctype,
		name=values.name,
		party_type=party_type,
		party=values[party],
		party_name=values[party_name] or values[party],
		party_account=values[account],
		posting_date=getdate(values.posting_date),
		due_date=getdate(values.due_date) if values.due_date else None,
		currency=values.party_account_currency or "",
		outstanding=values.outstanding_amount,
		bill_no=(values[bill_no] or "") if bill_no else UNKNOWN,
	)


def invoices(
	company: str, doctype: str, names: Sequence[str] | None = None
) -> tuple[list[OpenInvoice], bool]:
	"""Submitted invoices of the company with an outstanding amount, no credit notes; oldest first, at most
	MAX_INVOICES, and whether there were more. With ``names``, only those."""
	party, party_name, account, _party_type, bill_no = INVOICE_QUERIES[doctype]
	filters = [
		["company", "=", company],
		["docstatus", "=", 1],
		["outstanding_amount", ">", 0],
		["is_return", "=", 0],
	]
	if names is not None:
		filters.append(["name", "in", list(names) or [""]])
	found = frappe.get_list(
		doctype,
		filters=filters,
		fields=[
			"name",
			party,
			party_name,
			account,
			"posting_date",
			"due_date",
			"party_account_currency",
			"outstanding_amount",
			*([bill_no] if bill_no else []),
		],
		order_by="posting_date asc, name asc",
		limit_page_length=MAX_INVOICES + 1,
	)
	return [_invoice(doctype, values) for values in found[:MAX_INVOICES]], len(found) > MAX_INVOICES


def vouchers(
	company: str, gl_accounts: Sequence[str], start: date, end: date, names: dict | None = None
) -> tuple[dict[str, list[PostedVoucher]], bool]:
	"""Submitted Payment Entries and Journal Entries without a clearance date that book on the ledger accounts,
	posted between the dates, by ledger account; at most MAX_VOUCHERS of each kind, and whether there were more.
	With ``names`` ({doctype: [name]}), only those, whatever their date or clearance."""
	found: dict[str, list[PostedVoucher]] = {account: [] for account in gl_accounts}
	if not gl_accounts:
		return found, False
	common = [["company", "=", company], ["docstatus", "=", 1]]
	if names is None:
		common += [
			["clearance_date", "is", "not set"],
			["posting_date", ">=", start],
			["posting_date", "<=", end],
		]
	more = False
	if names is None or names.get(PAYMENT_ENTRY):
		payments = frappe.get_list(
			PAYMENT_ENTRY,
			filters=common + ([["name", "in", names[PAYMENT_ENTRY]]] if names else []),
			or_filters=[["paid_from", "in", list(gl_accounts)], ["paid_to", "in", list(gl_accounts)]],
			fields=[
				"name",
				"posting_date",
				"paid_from",
				"paid_to",
				"paid_amount",
				"received_amount",
				"paid_from_account_currency",
				"paid_to_account_currency",
				"reference_no",
				"party_type",
				"party",
				"party_name",
			],
			order_by="posting_date asc, name asc",
			limit_page_length=MAX_VOUCHERS + 1,
		)
		more = len(payments) > MAX_VOUCHERS
		for payment in payments[:MAX_VOUCHERS]:
			for account, direction, amount, currency in (
				(payment.paid_to, IN, payment.received_amount, payment.paid_to_account_currency),
				(payment.paid_from, OUT, payment.paid_amount, payment.paid_from_account_currency),
			):
				if account in found:
					found[account].append(
						PostedVoucher(
							doctype=PAYMENT_ENTRY,
							name=payment.name,
							posting_date=getdate(payment.posting_date),
							direction=direction,
							amount=amount,
							currency=currency or "",
							reference_no=payment.reference_no or "",
							party_type=payment.party_type or "",
							party=payment.party or "",
							party_name=payment.party_name or "",
						)
					)
	if names is None or names.get(JOURNAL_ENTRY):
		journals = frappe.get_list(
			JOURNAL_ENTRY,
			filters=common
			+ [["Journal Entry Account", "account", "in", list(gl_accounts)]]
			+ ([["name", "in", names[JOURNAL_ENTRY]]] if names else []),
			fields=["name", "posting_date", "cheque_no"],
			order_by="posting_date asc, name asc",
			limit_page_length=MAX_VOUCHERS + 1,
			distinct=True,
		)
		more = more or len(journals) > MAX_VOUCHERS
		journals = {journal.name: journal for journal in journals[:MAX_VOUCHERS]}
		totals: dict[tuple[str, str], list] = {}
		for line in (
			frappe.get_all(
				"Journal Entry Account",
				filters={"parent": ["in", list(journals)], "account": ["in", list(gl_accounts)]},
				fields=[
					"parent",
					"account",
					"account_currency",
					"debit_in_account_currency",
					"credit_in_account_currency",
					"party_type",
					"party",
				],
				order_by="idx asc",
			)
			if journals
			else []
		):
			total = totals.setdefault(
				(line.parent, line.account), [money.ZERO, line.account_currency, "", ""]
			)
			total[0] += money.to_decimal(line.debit_in_account_currency or 0) - money.to_decimal(
				line.credit_in_account_currency or 0
			)
			if line.party and not total[3]:
				total[2], total[3] = line.party_type or "", line.party
		for (parent, account), (amount, currency, party_type, party) in totals.items():
			if amount == 0:
				continue
			journal = journals[parent]
			found[account].append(
				PostedVoucher(
					doctype=JOURNAL_ENTRY,
					name=journal.name,
					posting_date=getdate(journal.posting_date),
					direction=IN if amount > 0 else OUT,
					amount=abs(amount),
					currency=currency or "",
					reference_no=journal.cheque_no or "",
					party_type=party_type,
					party=party,
				)
			)
	return found, more


def read_site(company: str, start: date, end: date, *, with_candidates: bool = True) -> Site:
	"""The settings, accounts and open rows of a company between the dates, widened by the transfer window so that
	every counter leg of a row in the range is among them, and, for candidates, the open invoices, the posted
	vouchers around the range and the bank accounts of the rows' parties."""
	values = require_settings(company)
	accounts = own_accounts(company)
	settings = _settings(values, _service_ibans(company, accounts, end))
	window = timedelta(days=settings.transfer_window_days)
	meta = frappe.get_meta(BANK_TRANSACTION)
	found = _open_rows(company, [account.name for account in accounts], start - window, end + window)
	site = Site(
		company=company,
		company_currency=frappe.get_cached_value("Company", company, "default_currency") or "",
		settings=settings,
		accounts=accounts,
		rows=[row for row in (_bank_row(values, meta) for values in found[:MAX_ROWS]) if row is not None],
		raw={values.name: values for values in found[:MAX_ROWS]},
	)
	if len(found) > MAX_ROWS:
		site.notes.append(views.note(views.TOO_MANY_ROWS, limit=str(MAX_ROWS)))
	if not with_candidates:
		return site
	site.parties = _parties(company, site.rows)
	too_many = False
	for doctype in (SALES_INVOICE, PURCHASE_INVOICE):
		found_invoices, more = invoices(company, doctype)
		site.invoices += found_invoices
		too_many = too_many or more
	if too_many:
		site.notes.append(views.note(views.TOO_MANY_INVOICES, limit=str(MAX_INVOICES)))
	days = timedelta(days=VOUCHER_DAYS)
	site.vouchers, more = vouchers(
		company,
		[account.gl_account for account in accounts if account.gl_account],
		start - days,
		end + days,
	)
	if more:
		site.notes.append(views.note(views.TOO_MANY_VOUCHERS, limit=str(MAX_VOUCHERS)))
	return site


# ---------------------------------------------------------------------------------------------------------------
# States: reservations, holds, duplicates, proposals


@dataclass(frozen=True)
class States:
	reserved: dict[str, tuple[str, str]]
	held: dict[str, str]
	duplicates: frozenset[str]
	proposals: frozenset[str]


def states(company: str, rows: Sequence[dict], proposals: Proposals) -> States:
	"""For the named rows: the draft voucher that reserves each, the note of an open assignment, the possible
	duplicates and the rows with an open proposal. Four queries for any number of rows, three without the
	provider."""
	names = [values.name for values in rows]
	# The field another app may add names a voucher without its DocType.
	reserved = {
		values.name: ("", values[RESERVATION_FIELD]) for values in rows if values.get(RESERVATION_FIELD)
	}
	if names:
		for doctype, reference in ((JOURNAL_ENTRY, "cheque_no"), (PAYMENT_ENTRY, "reference_no")):
			for draft in frappe.get_all(
				doctype,
				filters={"company": company, "docstatus": 0, reference: ["in", names]},
				fields=["name", reference],
				order_by="creation asc",
			):
				reserved.setdefault(draft[reference], (doctype, draft.name))
	held = {}
	if names:
		for todo in frappe.get_all(
			"ToDo",
			filters={"reference_type": BANK_TRANSACTION, "reference_name": ["in", names], "status": "Open"},
			fields=["reference_name", "description"],
			order_by="creation asc",
		):
			note = html.unescape(strip_html(todo.description or "")).strip()
			held[todo.reference_name] = "\n".join(
				text for text in (held.get(todo.reference_name), note) if text
			)
	ids = sorted({(values.get("transaction_id") or "").strip() for values in rows} - {""})
	duplicates = frozenset()
	if ids:
		others = frappe.get_all(
			BANK_TRANSACTION,
			filters={
				"company": company,
				"docstatus": 1,
				"transaction_id": ["in", ids],
			},
			fields=["name", "bank_account", "transaction_id", "_user_tags"],
		)
		duplicates = views.duplicate_names(
			(other.name, other.bank_account, other.transaction_id)
			for other in others
			if not settled_as_not_a_duplicate(other)
		)
	return States(
		reserved=reserved,
		held=held,
		duplicates=duplicates,
		proposals=frozenset(proposals.lookup(names)) if proposals.available and names else frozenset(),
	)


def settled_as_not_a_duplicate(values: dict) -> bool:
	return NOT_A_DUPLICATE in [tag.strip() for tag in (values.get("_user_tags") or "").split(",")]


def with_state(row: BankRow, found: States) -> BankRow:
	doctype, name = found.reserved.get(row.name, ("", ""))
	return replace(row, reserved_by=name, reserved_doctype=doctype, hold_note=found.held.get(row.name))


# ---------------------------------------------------------------------------------------------------------------
# The list and the detail


def _matches(row: BankRow, search: str) -> bool:
	"""Text, party or amount: an amount matches the row's amount exactly, a text any of its texts or parties."""
	try:
		if money.to_decimal(search.replace(",", ".")) == row.amount:
			return True
	except money.AmountError:
		pass
	wanted = search.casefold()
	return any(
		has_value(text) and wanted in text.casefold()
		for text in (row.description, row.reference_number, row.counterparty_name, row.party, row.name)
	)


def _assess(row: BankRow, site: Site) -> tuple[tuple[ranking.Ranked, ...], tuple[ranking.Reason, ...]]:
	account = site.account(row.bank_account)
	findings = transfers.find(row, site.accounts, site.rows, site.settings)
	ranked = ranking.candidates(
		row,
		invoices=site.invoices,
		vouchers=site.vouchers.get(account.gl_account, []) if account else [],
		parties=site.parties,
		settings=site.settings,
		others=findings.candidates,
	)
	return ranked, findings.notes


def list_rows(
	company: str,
	*,
	bank_account: str | None,
	from_date: date,
	to_date: date,
	search: str | None = None,
	group: str | None = None,
	start: int = 0,
	proposals: Proposals = NO_PROPOSALS,
) -> dict:
	"""The list view: every group with its count and one page of the rows of ``group``, by default of the first
	group that has rows."""
	site = read_site(company, from_date, to_date)
	shown = [
		row
		for row in site.rows
		if from_date <= row.date <= to_date
		and (not bank_account or row.bank_account == bank_account)
		and (not search or not search.strip() or _matches(row, search.strip()))
	]
	found = states(company, [site.raw[row.name] for row in shown], proposals)
	placed = []
	for row in shown:
		row = with_state(row, found)
		state = views.row_state(row, proposal=row.name in found.proposals)
		has_candidates = state == views.OPEN and bool(_assess(row, site)[0])
		placed.append((row, views.row_group(state, has_candidates=has_candidates)))
	counts = views.groups((code for _row, code in placed), with_proposals=proposals.available)
	if group is None:
		group = next((item["code"] for item in counts if item["count"]), None)
	page = [row for row, code in placed if code == group][max(start, 0) : max(start, 0) + PAGE_SIZE]
	return views.list_view(
		counts,
		[
			views.row_view(
				row,
				account=site.account(row.bank_account),
				proposal=row.name in found.proposals,
				duplicate=row.name in found.duplicates,
			)
			for row in page
		],
		site.notes,
	)


def row_detail(name: str, *, proposals: Proposals = NO_PROPOSALS) -> dict:
	"""The detail view of one row with its candidates and its version."""
	values = find_row(name)
	return detail_of(values, proposals)


def detail_of(values: dict, proposals: Proposals = NO_PROPOSALS) -> dict:
	row = bank_row(values)
	site = read_site(values.company, row.date, row.date)
	found = states(values.company, [values], proposals)
	row = with_state(row, found)
	ranked, notes = _assess(row, site)
	detail = views.detail_view(
		row,
		account=site.account(row.bank_account),
		ranked=ranked,
		notes=notes,
		settings=site.settings,
		proposal=row.name in found.proposals,
		duplicate=row.name in found.duplicates,
		row_version=str(values.modified),
		vouchers=reconciled(row.name),
	)
	return detail | {"notes": [*site.notes, *detail["notes"]]}


def reconciled(name: str) -> list[tuple[str, str, object, bool]]:
	"""The vouchers reconciled with the row in the order ERPNext keeps them, each with what it gives the row and
	whether the workbench created it."""
	return [
		(
			entry.payment_document,
			entry.payment_entry,
			entry.allocated_amount or 0,
			created_here(name, entry.payment_document, entry.payment_entry),
		)
		for entry in frappe.get_all(
			"Bank Transaction Payments",
			filters={"parent": name, "parenttype": BANK_TRANSACTION},
			fields=["payment_document", "payment_entry", "allocated_amount"],
			order_by="idx asc",
		)
	]


REFERENCE_FIELD = {PAYMENT_ENTRY: "reference_no", JOURNAL_ENTRY: "cheque_no"}
REMARK_FIELD = {PAYMENT_ENTRY: "remarks", JOURNAL_ENTRY: "user_remark"}


def _remark_beginnings(bank_transaction: str) -> set[str]:
	"""The remark of the workbench in English and in every language the app translates, the person's and the
	site's included: a voucher made by another person in another language is still recognised."""
	from frappe.translate import get_full_dict

	template = views.TEMPLATES[views.REMARK]
	languages = {"en", frappe.local.lang, frappe.db.get_default("lang") or "en"}
	languages |= {
		path.stem for path in (Path(frappe.get_app_path("bankbote")) / "translations").glob("*.csv")
	}
	found = {template}
	for language in languages:
		found.add(get_full_dict(language).get(template) or template)
	return {text.format(bank_transaction=bank_transaction) for text in found}


def created_here(bank_transaction: str, doctype: str, name: str) -> bool:
	"""A voucher the workbench created: it names the row as its reference and its remark begins with the
	workbench's remark. ERPNext's reconciliation type of the link is never relied on: another app may leave every
	link as "Matched"."""
	if doctype not in REFERENCE_FIELD:
		return False
	values = frappe.db.get_value(
		doctype, name, [REFERENCE_FIELD[doctype], REMARK_FIELD[doctype]], as_dict=True
	)
	if not values or (values[REFERENCE_FIELD[doctype]] or "").strip() != bank_transaction:
		return False
	text = values[REMARK_FIELD[doctype]] or ""
	return any(text.startswith(beginning) for beginning in _remark_beginnings(bank_transaction))


# ---------------------------------------------------------------------------------------------------------------
# The preview


@dataclass
class Plan:
	"""What a preview shows and what posting needs to book it: the row, the company, its bank account, the shown
	preview, and per kind the allocation, the voucher to assign or the counter account."""

	row: BankRow
	company: str
	account: OwnBankAccount
	preview: dict
	kind: str
	allocation: allocation.Allocation | None = None
	voucher: PostedVoucher | None = None
	counter_account: str = ""
	user_remark: str = ""


def _choice(choice: object) -> dict:
	parsed = frappe.parse_json(choice) if choice not in (None, "") else {}
	if not isinstance(parsed, dict):
		raise refuse("invalid_choice", INVALID_CHOICE)
	return parsed


def _text(value: object) -> str:
	return value.strip() if isinstance(value, str) else ""


def plan(values: dict, kind: str, choice: object, proposals: Proposals = NO_PROPOSALS) -> Plan:
	"""The preview of a voucher for a row, with its checks; raises Refused for a choice that cannot be shown."""
	if kind not in KINDS:
		raise refuse("unknown_kind", UNKNOWN_KIND)
	choice = _choice(choice)
	row = bank_row(values)
	company = values.company
	settings_values = require_settings(company)
	settings = _settings(settings_values)
	account = next(
		(item for item in own_accounts(company) if item.name == row.bank_account),
		None,
	)
	if account is None or not account.gl_account:
		frappe.throw(_(NOT_FOUND).format(row.name), frappe.DoesNotExistError)
	company_currency = frappe.get_cached_value("Company", company, "default_currency") or ""
	result = Plan(row=row, company=company, account=account, preview={}, kind=kind)
	if row.unallocated <= 0:
		raise refuse("row_reconciled", views.TEMPLATES[views.ROW_RECONCILED])
	if kind == "assign_voucher":
		voucher, allocable = _assignable(row, account, company, choice)
		result.voucher = voucher
		preview = views.assignment_preview(row, voucher, allocable)
	elif kind == "pay_invoices":
		result.allocation = _allocation(row, company, choice)
		preview = views.payment_preview(row, result.allocation, account)
	else:
		counter_row = ""
		if kind == "bank_fee":
			if not settings.fee_account:
				raise refuse("no_fee_account", NO_FEE_ACCOUNT)
			counter = settings.fee_account
		elif kind == "transfer_leg":
			if not settings.transit_account:
				raise refuse("no_transit_account", NO_TRANSIT_ACCOUNT)
			counter = settings.transit_account
			counter_row = _counter_row(company, _text(choice.get("counter_row")), row)
		else:
			counter = _counter_account(company, company_currency, _text(choice.get("account")), account)
		result.counter_account = counter
		result.user_remark = _text(choice.get("remark"))[:500]
		preview = views.bank_entry_preview(
			row,
			account,
			kind=views.COUNTER_ACCOUNT if kind == "bank_entry" else kind,
			counter_account=counter,
			user_remark=result.user_remark,
			counter_row=counter_row,
		)
	found = states(company, [values], proposals)
	result.preview = views.shown(
		preview, checks(with_state(row, found), found, company, company_currency, preview)
	)
	return result


def checks(row: BankRow, found: States, company: str, company_currency: str, preview: dict) -> list[dict]:
	"""The checks a preview shows and a posting repeats: the period (not for an assignment, which posts
	nothing), the row and the currency."""
	result = []
	if preview["kind"] != views.ASSIGN_VOUCHER:
		result.append(period_check(company, preview["doctype"], row.date))
	if row.name in found.duplicates:
		result.append(views.check(views.ROW, views.ROW_DUPLICATE))
	elif row.hold_note is not None:
		result.append(views.check(views.ROW, views.ROW_HELD))
	elif row.reserved_by:
		result.append(views.check(views.ROW, views.ROW_RESERVED, voucher=row.reserved_by))
	else:
		result.append(views.check(views.ROW, views.ROW_FREE))
	if row.currency == company_currency:
		result.append(views.check(views.CURRENCY, views.CURRENCY_MATCHES, currency=row.currency))
	else:
		result.append(
			views.check(
				views.CURRENCY,
				views.FOREIGN_CURRENCY,
				currency=row.currency,
				company_currency=company_currency,
			)
		)
	return result


def period_check(company: str, doctype: str, posting_date: date) -> dict:
	"""Whether a voucher of this type may be posted on the date, by the three locks of ERPNext 16: the freezing
	date of the company (with the role allowed to post before it, never for Administrator), the last submitted
	Period Closing Voucher, and a closed Accounting Period for the type (with its exempted role)."""
	day = posting_date.isoformat()
	roles = set(frappe.get_roles())
	frozen, allowed = frappe.db.get_value(
		"Company", company, ["accounts_frozen_till_date", "role_allowed_for_frozen_entries"]
	)
	if (
		frozen
		and posting_date <= getdate(frozen)
		and (allowed not in roles or frappe.session.user == "Administrator")
	):
		return views.check(
			views.PERIOD, views.ACCOUNTS_FROZEN, company=company, date=getdate(frozen).isoformat()
		)
	closed = frappe.db.get_value(
		"Period Closing Voucher", {"docstatus": 1, "company": company}, [{"MAX": "period_end_date"}]
	)
	if closed and posting_date <= getdate(closed):
		return views.check(
			views.PERIOD,
			views.BOOKS_CLOSED,
			company=company,
			date=getdate(closed).isoformat(),
			posting_date=day,
		)
	period = frappe.qb.DocType("Accounting Period")
	document = frappe.qb.DocType("Closed Document")
	periods = (
		frappe.qb.from_(period)
		.join(document)
		.on(document.parent == period.name)
		.select(period.name, period.exempted_role)
		.where(
			(period.company == company)
			& (period.disabled == 0)
			& (document.closed == 1)
			& (document.document_type == doctype)
			& (period.start_date <= posting_date)
			& (period.end_date >= posting_date)
		)
	).run(as_dict=True)
	for found in periods:
		if not (found.exempted_role and found.exempted_role in roles):
			return views.check(
				views.PERIOD,
				views.ACCOUNTING_PERIOD_CLOSED,
				period=found.name,
				doctype=_(doctype),
				posting_date=day,
			)
	return views.check(views.PERIOD, views.PERIOD_OPEN, date=day)


def _allocation(row: BankRow, company: str, choice: dict) -> allocation.Allocation:
	chosen = choice.get("invoices")
	if not isinstance(chosen, list) or not all(isinstance(item, dict) for item in chosen):
		raise refuse("invalid_choice", INVALID_CHOICE)
	wanted = [(_text(item.get("doctype")), _text(item.get("name"))) for item in chosen]
	if any(doctype not in INVOICE_QUERIES or not name for doctype, name in wanted):
		raise refuse("invalid_choice", INVALID_CHOICE)
	found = {}
	for doctype in INVOICE_QUERIES:
		names = [name for kind, name in wanted if kind == doctype]
		if names:
			found |= {(doctype, item.name): item for item in invoices(company, doctype, names)[0]}
	missing = next(((doctype, name) for doctype, name in wanted if (doctype, name) not in found), None)
	if missing:
		raise refuse("invoice_not_open", INVOICE_NOT_OPEN, _(missing[0]), missing[1], company)
	try:
		return allocation.allocate(row, [found[key] for key in wanted])
	except allocation.Refused as refused:
		raise refuse_sentence(refused.code, allocation.TEMPLATES[refused.code], refused.params) from None


def _assignable(
	row: BankRow, account: OwnBankAccount, company: str, choice: dict
) -> tuple[PostedVoucher, Decimal]:
	from erpnext.accounts.doctype.bank_transaction.bank_transaction import (
		get_related_bank_gl_entries,
		get_total_allocated_amount,
	)

	doctype, name = _text(choice.get("doctype")), _text(choice.get("name"))
	if doctype not in ASSIGNABLE or not name:
		raise refuse("invalid_choice", INVALID_CHOICE)
	found, _more = vouchers(company, [account.gl_account], row.date, row.date, names={doctype: [name]})
	voucher = next(iter(found[account.gl_account]), None)
	if voucher is None:
		if frappe.get_list(doctype, filters={"name": name, "company": company, "docstatus": 1}, limit=1):
			raise refuse("voucher_not_on_account", VOUCHER_NOT_ON_ACCOUNT, _(doctype), name)
		raise refuse("voucher_not_found", VOUCHER_NOT_FOUND, _(doctype), name, company)
	if voucher.direction != row.direction:
		raise refuse("voucher_wrong_direction", VOUCHER_WRONG_DIRECTION, _(doctype), name)
	if frappe.db.exists(
		"Bank Transaction Payments",
		{"parent": row.name, "payment_document": doctype, "payment_entry": name},
	):
		raise refuse("voucher_already_assigned", VOUCHER_ALREADY_ASSIGNED, _(doctype), name)
	key = (doctype, name)
	booked = get_related_bank_gl_entries([key]).get(key, {}).get(account.gl_account)
	if booked is None:
		raise refuse("voucher_not_on_account", VOUCHER_NOT_ON_ACCOUNT, _(doctype), name)
	allocated = get_total_allocated_amount([key]).get(key, {}).get(account.gl_account, {}).get("total") or 0
	allocable = money.to_decimal(booked) - money.to_decimal(allocated)
	if allocable <= 0:
		raise refuse("voucher_used_up", VOUCHER_USED_UP, _(doctype), name)
	return voucher, allocable


def _counter_row(company: str, name: str, row: BankRow) -> str:
	if not name:
		return ""
	if name == row.name or not frappe.get_list(
		BANK_TRANSACTION, filters={"name": name, "company": company, "docstatus": 1}, limit=1
	):
		raise refuse("counter_row_not_found", COUNTER_ROW_NOT_FOUND, name, company)
	return name


def _counter_account(company: str, currency: str, name: str, account: OwnBankAccount) -> str:
	if not name:
		raise refuse("invalid_choice", INVALID_CHOICE)
	found = frappe.get_list(
		"Account",
		filters={"name": name, "company": company},
		fields=["name", "is_group", "disabled", "account_type", "account_currency"],
		limit=1,
	)
	if not found:
		raise refuse("account_not_found", ACCOUNT_NOT_FOUND, name, company)
	(values,) = found
	if values.is_group or values.disabled:
		raise refuse("account_not_postable", ACCOUNT_NOT_POSTABLE, name)
	if values.account_type in NOT_A_COUNTER_ACCOUNT or name == account.gl_account:
		raise refuse(
			"account_not_a_counter_account",
			ACCOUNT_NOT_A_COUNTER_ACCOUNT,
			name,
			_(values.account_type or "Bank"),
		)
	if values.account_currency and values.account_currency != currency:
		raise refuse(
			"account_in_another_currency",
			ACCOUNT_IN_ANOTHER_CURRENCY,
			name,
			values.account_currency,
			currency,
		)
	return name


def preview(values: dict, kind: str, choice: object, proposals: Proposals = NO_PROPOSALS) -> dict:
	try:
		return plan(values, kind, choice, proposals).preview
	except Refused as refused:
		return refused.answer()


# ---------------------------------------------------------------------------------------------------------------
# The transit account


def transit(company: str) -> dict:
	"""The balance of the transit account per currency and the legs still open on it, from the latest MAX_LEGS
	lines of the General Ledger on it. Two queries and the settings."""
	values = require_settings(company)
	account = values.transit_account or ""
	if not account:
		return views.transit_view("", {}, (), [views.note(views.NO_TRANSIT_ACCOUNT)])
	frappe.has_permission("GL Entry", "read", throw=True)
	entry = frappe.qb.DocType("GL Entry")
	totals = (
		frappe.qb.from_(entry)
		.select(
			entry.account_currency,
			(Sum(entry.debit_in_account_currency) - Sum(entry.credit_in_account_currency)).as_("balance"),
		)
		.where((entry.company == company) & (entry.account == account) & (entry.is_cancelled == 0))
		.groupby(entry.account_currency)
	).run(as_dict=True)
	journal = frappe.qb.DocType("Journal Entry")
	row = frappe.qb.DocType(BANK_TRANSACTION)
	lines = (
		frappe.qb.from_(entry)
		.left_join(journal)
		.on((entry.voucher_type == JOURNAL_ENTRY) & (journal.name == entry.voucher_no))
		.left_join(row)
		.on(row.name == journal.cheque_no)
		.select(
			entry.voucher_no,
			entry.posting_date,
			entry.debit_in_account_currency,
			entry.credit_in_account_currency,
			entry.account_currency,
			row.name.as_("bank_transaction"),
			row.bank_account,
		)
		.where((entry.company == company) & (entry.account == account) & (entry.is_cancelled == 0))
		.orderby(entry.posting_date, order=frappe.qb.desc)
		.orderby(entry.creation, order=frappe.qb.desc)
		.limit(MAX_LEGS + 1)
	).run(as_dict=True)
	legs = []
	for line in lines[:MAX_LEGS]:
		amount = money.to_decimal(line.debit_in_account_currency or 0) - money.to_decimal(
			line.credit_in_account_currency or 0
		)
		if amount:
			legs.append(
				transfers.Leg(
					voucher=line.voucher_no,
					bank_transaction=line.bank_transaction or "",
					bank_account=line.bank_account or "",
					date=getdate(line.posting_date),
					direction=IN if amount > 0 else OUT,
					amount=abs(amount),
					currency=line.account_currency or "",
				)
			)
	notes = [views.note(views.TOO_MANY_LEGS, limit=str(MAX_LEGS))] if len(lines) > MAX_LEGS else []
	return views.transit_view(
		account,
		{total.account_currency or "": total.balance or 0 for total in totals},
		transfers.open_legs(legs, values.transfer_window_days or 0),
		notes,
	)
