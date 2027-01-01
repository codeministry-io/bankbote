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
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

import frappe
from frappe import _
from frappe.query_builder import Criterion
from frappe.query_builder.functions import Sum
from frappe.utils import getdate, strip_html

from bankbote import bank_transaction_fields
from bankbote.reconciliation import (
	allocation,
	cash_accounting,
	discount,
	document_sources,
	facts,
	icon_reading,
	money,
	ranking,
	tax_regime,
	transfers,
	views,
)
from bankbote.reconciliation import settings as rules
from bankbote.reconciliation.facts import (
	BANK_TRANSACTION,
	BY_TAX_ACCOUNT,
	IN,
	JOURNAL_ENTRY,
	OUT,
	PAYMENT_ENTRY,
	PURCHASE_INVOICE,
	SALES_INVOICE,
	UNKNOWN,
	BankRow,
	DiscountAccount,
	InvoiceDetails,
	InvoiceItem,
	InvoiceTax,
	ItemTax,
	Known,
	OpenInvoice,
	OwnBankAccount,
	PartyBankAccount,
	PaymentTerm,
	PostedVoucher,
	Settings,
	has_value,
	normalise_iban,
)

SETTINGS = "Reconciliation Settings"
DISCOUNT_ACCOUNT = "Reconciliation Discount Account"
VAT_TRANSFER_ACCOUNT = "Reconciliation VAT Transfer Account"
PAGE_SIZE = 50
# The open rows one list reads, counts and ranks; with the index of invoices a row costs little, so this is far
# above any month of a company and stays a bound for a range of years.
MAX_ROWS = 5000
MAX_INVOICES = 2000
MAX_VOUCHERS = 200
VOUCHER_DAYS = 60
# How far back the pairs that teach the IBANs of a payment service are looked for, and how many rows at most.
SERVICE_DAYS = 400
MAX_SERVICE_ROWS = 2000
MAX_LEGS = 500
MAX_PARTY_ACCOUNTS = 5000
# The files read for the attachments of one detail, at most.
MAX_FILES = 1000
# At most this many invoices have their details read for the reason of an early payment discount in one request.
MAX_DISCOUNT_DETAILS = 100
# A field another app may add to Bank Transaction to reserve a row for a voucher; read only where it exists.
RESERVATION_FIELD = "reserved_voucher"
# The tag a person's decision "not a duplicate" leaves on a row (settle_duplicate).
NOT_A_DUPLICATE = "Not a duplicate"

KINDS = ("assign_voucher", "pay_invoices", "bank_entry", "bank_fee", "transfer_leg")
ASSIGNABLE = (PAYMENT_ENTRY, JOURNAL_ENTRY)
# Accounts a bank entry of the workbench never books to: a tax line belongs on an invoice, a party account needs
# a party (a payment), a bank or cash account is a transfer, and stock is not touched by a bank row.
NOT_A_COUNTER_ACCOUNT = frozenset({"Receivable", "Payable", "Bank", "Cash", "Stock"})
TAX = "Tax"
# The tables whose rows name the tax accounts of the tax templates: a tax account in one of them takes the tax of
# invoices, and the workbench books no tax on its own.
TAX_TEMPLATE_ROWS = (
	("Purchase Taxes and Charges", "Purchase Taxes and Charges Template", "account_head"),
	("Sales Taxes and Charges", "Sales Taxes and Charges Template", "account_head"),
	("Item Tax Template Detail", "Item Tax Template", "tax_type"),
)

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
	"The account {0} is a {1} account. The workbench books no party, bank, cash or stock lines: pay an "
	"invoice, book a transfer leg, or enter an expense with input tax as a paid purchase invoice."
)
ACCOUNT_IN_ANOTHER_CURRENCY = "The account {0} is kept in {1}. Choose an account in {2}."
PARTY_LINE_ACCOUNT = (
	"The account {0} of a line with a party is no receivable or payable account. A party is booked only on such an "
	"account, or on a liability account by a line that settles it on the side that settles it."
)
PARTY_NOT_FOUND = "{0} {1} does not exist, or you may not read it."
INVOICE_OF_ANOTHER_PARTY = "{0} {1} is an invoice of another party than {2}."
MORE_THAN_OUTSTANDING = "{0} {1} has {2} outstanding, less than the {3} the voucher gives it."
PARTY_LINE_TYPES = frozenset({"Receivable", "Payable"})
SETTLEMENT_WITH_OTHER_LINES = (
	"The voucher settles a tax account of a tax template together with the account {0}. Such a settlement goes only "
	"with other settlements of balance sheet accounts and with expenses, never with an income."
)
SETTLEMENT_NEVER = frozenset({"Bank", "Cash", "Stock"})
TAX_ACCOUNT_OF_A_TEMPLATE = (
	"The account {0} is a tax account of the tax template {1}. The workbench books no tax of its own: enter the "
	"expense or income with its tax as an invoice. A tax account no tax template uses, such as the account of a "
	"payment to the tax office, can be booked here."
)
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
	capped: bool = False
	_index: ranking.InvoiceIndex | None = None
	_by_amount: dict | None = None
	_service_rows: list = field(default_factory=list)
	names: ranking.NameIndex | None = None
	banked: dict = field(default_factory=dict)

	def index(self) -> ranking.InvoiceIndex:
		if self._index is None:
			self._index = ranking.InvoiceIndex(self.invoices, self.settings)
		return self._index

	def others(self, row: BankRow) -> list[BankRow]:
		"""The rows that can be the other side of a transfer of the row: those of the same amount (a counter leg),
		and those at a payment service (a pair, whose amounts may differ); for a row at a payment service, all."""
		account = self.account(row.bank_account)
		if account is not None and account.is_payment_service:
			return self.rows
		if self._by_amount is None:
			service = {item.name for item in self.accounts if item.is_payment_service}
			self._by_amount = {}
			self._service_rows = [item for item in self.rows if item.bank_account in service]
			for item in self.rows:
				self._by_amount.setdefault(item.amount, []).append(item)
		found = {item.name: item for item in (*self._by_amount.get(row.amount, ()), *self._service_rows)}
		return list(found.values())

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
			"cash_accounting",
		],
		as_dict=True,
	)
	if not values or not values.enabled:
		frappe.throw(_(NOT_SET_UP).format(company))
	values.discount_accounts = frappe.get_all(
		DISCOUNT_ACCOUNT,
		filters={"parenttype": SETTINGS, "parent": company, "parentfield": "discount_accounts"},
		fields=["side", "match_by", "tax_account", "item_account", "discount_account", "use_item_account"],
		order_by="idx asc",
	)
	return values


def transfer_settings(company: str, day: date) -> Settings:
	"""The settings the transfer of output tax on the day needs: how the company is taxed then and, when it is taxed
	on payments received or that is unknown, its VAT transfer accounts; those of a company without Reconciliation
	Settings are none."""
	marked = bool(frappe.db.get_value(SETTINGS, company, "cash_accounting"))
	return _with_pairs(company, Settings(taxation=tax_regime.taxation(company, day, day, marked)), day)


def booking_settings(company: str, day: date) -> Settings:
	"""The settings a voucher booked on the day needs: those of the company, how it is taxed on that day and, when that
	asks for them, its VAT transfer accounts. Raises for a company the workbench is not set up for."""
	values = require_settings(company)
	return _with_pairs(company, _settings(values, tax=_taxation(company, values, day, day)), day)


def _with_pairs(company: str, settings: Settings, day: date) -> Settings:
	"""The settings with the VAT transfer accounts of the company when they decide something for a payment on the
	day; nothing is read for a company on agreed consideration or on a site without ERP-Germany."""
	if not cash_accounting.needs_pairs(settings, day):
		return settings
	return replace(settings, vat_transfer_pairs=_vat_transfer_pairs(company))


ACCOUNT_FIELDS = (
	"name",
	"company",
	"is_group",
	"disabled",
	"account_type",
	"root_type",
	"account_number",
	"account_currency",
	"tax_rate",
)


def _vat_transfer_pairs(company: str) -> tuple[facts.VatTransferPair, ...]:
	"""The VAT transfer accounts of a company taxed on payments received, with the accounts as they stand now, in
	one query. The settings check the rows when they are saved; a row that no longer fits (an account disabled since,
	a rate changed) or whose account is in an earlier row is left out rather than trusted, like a discount account. A
	company left without a pair gets its payments with tax to transfer refused (cash_accounting.NO_PAIRS)."""
	row = frappe.qb.DocType(VAT_TRANSFER_ACCOUNT)
	not_due = frappe.qb.DocType("Account").as_("not_due")
	due = frappe.qb.DocType("Account").as_("due")
	found = (
		frappe.qb.from_(row)
		.left_join(not_due)
		.on(not_due.name == row.not_due_account)
		.left_join(due)
		.on(due.name == row.due_account)
		.select(
			row.idx,
			*(not_due[field].as_(f"not_due_{field}") for field in ACCOUNT_FIELDS),
			*(due[field].as_(f"due_{field}") for field in ACCOUNT_FIELDS),
		)
		.where(
			(row.parenttype == SETTINGS)
			& (row.parent == company)
			& (row.parentfield == "vat_transfer_accounts")
		)
		.orderby(row.idx)
	).run(as_dict=True)
	pairs: list[facts.VatTransferPair] = []
	used: set[str] = set()
	for values in found:
		accounts = [_rule_account(values, side) for side in ("not_due", "due")]
		try:
			(pair,) = rules.vat_transfer_accounts(
				[rules.VatTransferRow(values.idx, *accounts)], company, used=True
			)
		except rules.Refused:
			continue
		if {pair.not_due, pair.due} & used:
			continue
		used |= {pair.not_due, pair.due}
		pairs.append(pair)
	return tuple(pairs)


def _rule_account(values: dict, side: str) -> rules.Account | None:
	if not values.get(f"{side}_name"):
		return None
	return rules.Account(
		name=values[f"{side}_name"],
		company=values[f"{side}_company"] or "",
		is_group=bool(values[f"{side}_is_group"]),
		disabled=bool(values[f"{side}_disabled"]),
		account_type=values[f"{side}_account_type"],
		root_type=values[f"{side}_root_type"],
		account_number=values[f"{side}_account_number"] or "",
		account_currency=values[f"{side}_account_currency"] or "",
		tax_rate=values[f"{side}_tax_rate"],
	)


def _discount_accounts(rows: Iterable[dict]) -> tuple[DiscountAccount, ...]:
	"""The rows of the table as the reconciliation uses them. The settings check them when they are saved; a row
	that no longer fits, or a second one for the same side and account, is left out rather than trusted."""
	found: dict[tuple[str, str], DiscountAccount] = {}
	for row in rows:
		by_tax = row.match_by == BY_TAX_ACCOUNT
		try:
			account = DiscountAccount(
				row.side or "",
				tax_account=(row.tax_account or "") if by_tax else "",
				item_account="" if by_tax else (row.item_account or ""),
				discount_account="" if row.use_item_account else (row.discount_account or ""),
				use_item_account=bool(row.use_item_account),
			)
		except ValueError:
			continue
		found.setdefault((account.side, account.key), account)
	return tuple(found.values())


def _settings(
	values: dict, service_ibans: frozenset[str] = frozenset(), tax: facts.Taxation | None = None
) -> Settings:
	return Settings(
		transfer_window_days=values.transfer_window_days or 0,
		transit_account=values.transit_account or "",
		fee_account=values.fee_account or "",
		sales_invoice_pattern=values.sales_invoice_pattern or "",
		purchase_invoice_pattern=values.purchase_invoice_pattern or "",
		payment_service_ibans=service_ibans,
		discount_accounts=_discount_accounts(values.get("discount_accounts") or ()),
		taxation=tax or facts.Taxation(),
	)


def _taxation(company: str, values: dict, start: date, end: date) -> facts.Taxation:
	return tax_regime.taxation(company, min(start, end), max(start, end), bool(values.get("cash_accounting")))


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


def _count_open(company: str, bank_account: str | None, start: date, end: date) -> int:
	"""How many open rows the range has, beyond what one list reads. The company is the person's (check_access);
	the count names no row."""
	filters = {
		"company": company,
		"docstatus": 1,
		"unallocated_amount": [">", 0],
		"date": ["between", [start, end]],
	}
	if bank_account:
		filters["bank_account"] = bank_account
	return frappe.db.count(BANK_TRANSACTION, filters)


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
	"""Bank accounts of enabled customers and suppliers whose IBAN is exactly a counterparty IBAN of the rows."""
	return _party_accounts(company, rows)[0]


def _party_accounts(company: str, rows: Iterable[BankRow]) -> tuple[list[PartyBankAccount], dict]:
	"""Bank accounts of enabled customers and suppliers whose IBAN is exactly a counterparty IBAN of the rows;
	a bank account that names a company counts only for this one. Besides, from the same query, the IBANs on record
	of each party that has one: a row whose IBAN is none of them speaks against the party."""
	ibans = {normalise_iban(row.counterparty_iban) for row in rows if has_value(row.counterparty_iban)}
	if not ibans:
		return [], {}
	every = frappe.get_list(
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
	banked: dict[tuple[str, str], set[str]] = {}
	for account in every:
		if account.party:
			banked.setdefault((account.party_type, account.party), set()).add(normalise_iban(account.iban))
	banked = {key: frozenset(ibans) for key, ibans in banked.items()}
	accounts = [account for account in every if account.party and normalise_iban(account.iban) in ibans]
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
	], banked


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
		invoice_date=getdate(values.bill_date) if values.get("bill_date") else None,
		opening=values.get("is_opening") == "Yes",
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
			*([bill_no, "bill_date"] if bill_no else []),
			"is_opening",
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


# What an invoice needs for its early payment discount, per doctype: the table of its taxes, the table of its
# lines and the field of a line's account.
DISCOUNT_TABLES = {
	SALES_INVOICE: ("Sales Taxes and Charges", "Sales Invoice Item", "income_account"),
	PURCHASE_INVOICE: ("Purchase Taxes and Charges", "Purchase Invoice Item", "expense_account"),
}


@dataclass(frozen=True)
class Terms:
	"""The grand total and the currency of an invoice and the terms of its payment schedule with a discount."""

	grand_total: Decimal
	currency: str
	terms: tuple[PaymentTerm, ...]


def discount_terms(company: str, doctype: str, names: Collection[str]) -> dict[str, Terms]:
	"""The payment terms with a discount of the named invoices, which the person has read already; one query.
	The payment schedule is a table of the invoice, so it is read with the invoice's rights, not through
	frappe.get_list."""
	if not names:
		return {}
	schedule = frappe.qb.DocType("Payment Schedule")
	invoice = frappe.qb.DocType(doctype)
	found: dict[str, Terms] = {}
	for term in (
		frappe.qb.from_(schedule)
		.join(invoice)
		.on(schedule.parent == invoice.name)
		.select(
			invoice.name,
			invoice.grand_total,
			invoice.currency,
			schedule.outstanding,
			schedule.discount_type,
			schedule.discount,
			schedule.discount_date,
			schedule.discounted_amount,
		)
		.where(
			(schedule.parenttype == doctype)
			& (invoice.company == company)
			& (invoice.name.isin(list(names)))
			& (schedule.discount > 0)
		)
		.orderby(invoice.name)
		.orderby(schedule.idx)
	).run(as_dict=True):
		before = found.get(term.name, Terms(money.to_decimal(term.grand_total), term.currency or "", ()))
		found[term.name] = replace(
			before,
			terms=(
				*before.terms,
				PaymentTerm(
					outstanding=term.outstanding or 0,
					discount_type=term.discount_type or "Percentage",
					discount=term.discount or 0,
					discount_date=getdate(term.discount_date) if term.discount_date else None,
					discounted_amount=term.discounted_amount or 0,
				),
			),
		)
	return found


def _field_if_present(doctype: str, fieldname: str) -> list[str]:
	return [fieldname] if frappe.get_meta(doctype).has_field(fieldname) else []


def discount_details(
	company: str, company_currency: str, doctype: str, terms: dict[str, Terms]
) -> dict[str, InvoiceDetails]:
	"""The details of the invoices whose discount terms are given: totals, taxes with their item-wise amounts,
	lines with their accounts, credit notes and cost centre. Five queries for any number of invoices. Tables of
	invoices the person has read are read with the invoice's rights; the credit notes only count."""
	names = list(terms)
	if not names:
		return {}
	taxes_doctype, items_doctype, account_field = DISCOUNT_TABLES[doctype]
	headers = {
		header.name: header
		for header in frappe.get_all(
			doctype,
			filters={"name": ["in", names], "company": company},
			fields=[
				"name",
				"base_rounding_adjustment",
				"cost_center",
				"discount_amount",
				*_field_if_present(doctype, "is_cash_or_non_trade_discount"),
				*_field_if_present(doctype, "apply_tds"),
			],
		)
	}
	tax_rows: dict[str, list[dict]] = {}
	for tax in frappe.get_all(
		taxes_doctype,
		filters={"parenttype": doctype, "parentfield": "taxes", "parent": ["in", names]},
		fields=[
			"parent",
			"name",
			"account_head",
			"rate",
			"charge_type",
			*_field_if_present(taxes_doctype, "add_deduct_tax"),
			*_field_if_present(taxes_doctype, "category"),
			*_field_if_present(taxes_doctype, "is_tax_withholding_account"),
		],
		order_by="parent asc, idx asc",
	):
		tax_rows.setdefault(tax.parent, []).append(tax)
	item_taxes: dict[str, list[dict]] = {}
	for detail in frappe.get_all(
		"Item Wise Tax Detail",
		filters={"parenttype": doctype, "parent": ["in", names]},
		fields=["parent", "item_row", "tax_row", "rate", "amount"],
	):
		item_taxes.setdefault(detail.parent, []).append(detail)
	line = frappe.qb.DocType(items_doctype)
	account = frappe.qb.DocType("Account")
	lines: dict[str, list[dict]] = {}
	for item in (
		frappe.qb.from_(line)
		.left_join(account)
		.on(account.name == line[account_field])
		.select(
			line.parent,
			line.name,
			line.base_net_amount,
			line[account_field].as_("account"),
			account.account_number,
		)
		.where((line.parenttype == doctype) & (line.parent.isin(names)))
		.orderby(line.parent)
		.orderby(line.idx)
	).run(as_dict=True):
		lines.setdefault(item.parent, []).append(item)
	credited: dict[str, Decimal] = {}
	for note in frappe.get_all(
		doctype,
		filters={"return_against": ["in", names], "docstatus": 1, "is_return": 1},
		fields=["return_against", "grand_total"],
	):
		credited[note.return_against] = credited.get(note.return_against, money.ZERO) + abs(
			money.to_decimal(note.grand_total)
		)
	found = {}
	for name, header in headers.items():
		details = _invoice_details(
			header,
			terms[name],
			company_currency,
			tax_rows.get(name, []),
			item_taxes.get(name, []),
			lines.get(name, []),
			credited.get(name, money.ZERO),
		)
		if details is not None:
			found[name] = details
	return found


def _invoice_details(
	header: dict,
	terms: Terms,
	company_currency: str,
	tax_rows: list[dict],
	item_taxes: list[dict],
	lines: list[dict],
	credited: Decimal,
) -> InvoiceDetails | None:
	"""The details of one invoice; None when its item-wise tax details name a line or a tax row it does not have,
	which then gets no discount rather than a wrong one."""
	position = {tax.name: index for index, tax in enumerate(tax_rows)}
	deducts = {tax.name: (tax.get("add_deduct_tax") == "Deduct") for tax in tax_rows}
	by_line: dict[str, list[ItemTax]] = {item.name: [] for item in lines}
	for detail in item_taxes:
		if detail.tax_row not in position or detail.item_row not in by_line:
			return None
		amount = money.to_decimal(detail.amount or 0)
		by_line[detail.item_row].append(
			ItemTax(
				tax=position[detail.tax_row],
				rate=detail.rate or 0,
				# ERPNext keeps the amount of a row that deducts negative; the facts take it as the row computes it.
				amount=-amount if deducts[detail.tax_row] else amount,
			)
		)
	return InvoiceDetails(
		grand_total=terms.grand_total,
		company_currency=company_currency,
		terms=terms.terms,
		taxes=tuple(
			InvoiceTax(
				account=tax.account_head,
				rate=tax.rate or 0,
				deduct=deducts[tax.name],
				charge_type=tax.charge_type or "",
				category=tax.get("category") or "Total",
			)
			for tax in tax_rows
		),
		items=tuple(
			InvoiceItem(
				account=item.account or "",
				account_number=item.account_number or "",
				net=item.base_net_amount or 0,
				taxes=tuple(by_line[item.name]),
			)
			for item in lines
		),
		credited=credited,
		rounding_adjustment=header.base_rounding_adjustment or 0,
		cash_discount=bool(header.get("is_cash_or_non_trade_discount") and header.discount_amount),
		withholding_tax=bool(header.get("apply_tds"))
		or any(tax.get("is_tax_withholding_account") for tax in tax_rows),
		cost_center=header.cost_center or "",
		invoice_currency=terms.currency,
	)


def with_discount_details(
	company: str,
	company_currency: str,
	found: Sequence[OpenInvoice],
	wanted: Callable[[OpenInvoice, Terms], bool],
) -> tuple[list[OpenInvoice], bool]:
	"""The invoices, those with a discount term that ``wanted`` picks given their details, at most
	MAX_DISCOUNT_DETAILS, and whether more were wanted. Nothing more is read for invoices without a discount
	term, and nothing at all for a doctype without invoices."""
	result = list(found)
	more = False
	for doctype in DISCOUNT_TABLES:
		names = {invoice.name for invoice in found if invoice.doctype == doctype}
		terms = discount_terms(company, doctype, names)
		picked = {
			invoice.name: terms[invoice.name]
			for invoice in found
			if invoice.doctype == doctype and invoice.name in terms and wanted(invoice, terms[invoice.name])
		}
		if len(picked) > MAX_DISCOUNT_DETAILS:
			more = True
			picked = dict(list(picked.items())[:MAX_DISCOUNT_DETAILS])
		details = discount_details(company, company_currency, doctype, picked)
		result = [
			replace(invoice, details=details[invoice.name])
			if invoice.doctype == doctype and invoice.name in details
			else invoice
			for invoice in result
		]
	return result, more


def _discount_matches(rows: Sequence[BankRow]) -> Callable[[OpenInvoice, Terms], bool]:
	"""Whether some row pays exactly the invoice's outstanding amount less the discount of its one discount term:
	the only invoices whose candidate reason needs their details."""
	amounts = {(row.direction, row.currency, row.unallocated) for row in rows}

	def wanted(invoice: OpenInvoice, terms: Terms) -> bool:
		if len(terms.terms) != 1:
			return False
		expected = invoice.outstanding - discount.expected_discount(terms.grand_total, terms.terms[0])
		return (invoice.direction, invoice.currency, expected) in amounts

	return wanted


def _settlements(company: str, names: Sequence[str]) -> dict[str, list[cash_accounting.Settlement]]:
	"""The Payment Ledger Entries of other vouchers against the invoices, with the docstatus of their voucher and
	whether a Payment Entry among them has deductions. A voucher of a type not joined here keeps none and counts as
	submitted, so it is refused, not passed over."""
	entry = frappe.qb.DocType("Payment Ledger Entry")
	payment = frappe.qb.DocType(PAYMENT_ENTRY)
	journal = frappe.qb.DocType(JOURNAL_ENTRY)
	invoice = frappe.qb.DocType(SALES_INVOICE)
	found: dict[str, list[cash_accounting.Settlement]] = {}
	rows = (
		frappe.qb.from_(entry)
		.left_join(payment)
		.on((entry.voucher_type == PAYMENT_ENTRY) & (payment.name == entry.voucher_no))
		.left_join(journal)
		.on((entry.voucher_type == JOURNAL_ENTRY) & (journal.name == entry.voucher_no))
		.left_join(invoice)
		.on((entry.voucher_type == SALES_INVOICE) & (invoice.name == entry.voucher_no))
		.select(
			entry.against_voucher_no,
			entry.voucher_type,
			entry.voucher_no,
			entry.amount,
			entry.delinked,
			payment.docstatus.as_("payment_docstatus"),
			journal.docstatus.as_("journal_docstatus"),
			invoice.docstatus.as_("invoice_docstatus"),
		)
		.where(
			(entry.company == company)
			& (entry.against_voucher_type == SALES_INVOICE)
			& entry.against_voucher_no.isin(list(names))
			& ~((entry.voucher_type == SALES_INVOICE) & (entry.voucher_no == entry.against_voucher_no))
		)
		.orderby(entry.creation)
		.orderby(entry.name)
	).run(as_dict=True)
	deducted = _with_deductions(row.voucher_no for row in rows if row.voucher_type == PAYMENT_ENTRY)
	for row in rows:
		docstatus = next(
			(
				value
				for value in (row.payment_docstatus, row.journal_docstatus, row.invoice_docstatus)
				if value is not None
			),
			cash_accounting.SUBMITTED,
		)
		found.setdefault(row.against_voucher_no, []).append(
			cash_accounting.Settlement(
				voucher_type=row.voucher_type,
				voucher_no=row.voucher_no,
				amount=row.amount or 0,
				docstatus=docstatus,
				delinked=bool(row.delinked),
				deducted=row.voucher_type == PAYMENT_ENTRY and row.voucher_no in deducted,
			)
		)
	return found


def _with_deductions(payment_entries: Iterable[str]) -> set[str]:
	"""The Payment Entries among the names that have a deduction with an amount (Payment Entry Deduction), such as an
	early payment discount or a fee kept back: they settle more or less than they receive. One query."""
	names = list(dict.fromkeys(payment_entries))
	if not names:
		return set()
	return set(
		frappe.get_all(
			"Payment Entry Deduction",
			filters={
				"parenttype": PAYMENT_ENTRY,
				"parentfield": "deductions",
				"parent": ["in", names],
				"amount": ["!=", 0],
			},
			pluck="parent",
		)
	)


def _vat_transfer_rows(
	company: str, names: Sequence[str], pairs: Sequence[facts.VatTransferPair]
) -> tuple[cash_accounting.TransferRow, ...]:
	"""The rows of the taxes of draft and submitted Payment Entries of the company on an account of a pair that
	settle one of the invoices or name it in their description, each with the sales invoices its Payment Entry
	settles; one query for any number of invoices, none without pairs, since then no account carries such a row.
	The match on the description is wider than a name as a word of its own; cash_accounting.named_invoices
	decides."""
	accounts = [account for pair in pairs for account in (pair.not_due, pair.due)]
	if not accounts:
		return ()
	tax = frappe.qb.DocType("Advance Taxes and Charges")
	payment = frappe.qb.DocType(PAYMENT_ENTRY)
	reference = frappe.qb.DocType("Payment Entry Reference")
	settled = frappe.qb.DocType("Payment Entry Reference").as_("settled")
	settling = (
		frappe.qb.from_(reference)
		.select(reference.parent)
		.where(
			(reference.parenttype == PAYMENT_ENTRY)
			& (reference.reference_doctype == SALES_INVOICE)
			& reference.reference_name.isin(list(names))
		)
	)
	found: dict[str, dict] = {}
	for row in (
		frappe.qb.from_(tax)
		.join(payment)
		.on(payment.name == tax.parent)
		.left_join(settled)
		.on(
			(settled.parenttype == PAYMENT_ENTRY)
			& (settled.parent == tax.parent)
			& (settled.reference_doctype == SALES_INVOICE)
		)
		.select(
			tax.name,
			tax.parent,
			payment.docstatus,
			tax.account_head,
			tax.add_deduct_tax,
			tax.base_tax_amount,
			tax.description,
			settled.reference_name,
			settled.allocated_amount,
		)
		.where(
			(tax.parenttype == PAYMENT_ENTRY)
			& (tax.parentfield == "taxes")
			& (payment.company == company)
			& payment.docstatus.isin([cash_accounting.DRAFT, cash_accounting.SUBMITTED])
			& tax.account_head.isin(accounts)
			& (
				tax.parent.isin(settling)
				| Criterion.any([tax.description.like(f"%{name}%") for name in names])
			)
		)
		.orderby(payment.creation)
		.orderby(tax.parent)
		.orderby(tax.idx)
		.orderby(settled.idx)
	).run(as_dict=True):
		item = found.setdefault(row.name, frappe._dict(row, settles=[]))
		if row.reference_name:
			item["settles"].append((row.reference_name, money.to_decimal(row.allocated_amount or 0)))
	return tuple(
		cash_accounting.TransferRow(
			payment_entry=row.parent,
			docstatus=row.docstatus,
			account=row.account_head,
			add_deduct=row.add_deduct_tax or "",
			amount=row.base_tax_amount or 0,
			description=row.description or "",
			settles=tuple(row["settles"]),
		)
		for row in found.values()
	)


def vat_transfer_details(
	company: str, names: Sequence[str], pairs: Sequence[facts.VatTransferPair] = ()
) -> dict[str, cash_accounting.VatTransferDetails]:
	"""What the transfer of the output tax of the sales invoices depends on, in a fixed number of queries for any
	number of invoices: their totals and what puts them out of the first version, their tax rows with the item-wise
	details, the other vouchers that settle them and the rows of payments on the accounts of the pairs that settle
	or name them. Amounts are those of the company currency, with the currency of each invoice and that of the
	company: an invoice in another currency can stand on a party account in the company currency and pass the
	currency checks of the allocation, so the rule of the transfer refuses it itself."""
	names = list(dict.fromkeys(names))
	if not names:
		return {}
	invoice = frappe.qb.DocType(SALES_INVOICE)
	note = frappe.qb.DocType(SALES_INVOICE).as_("note")
	headers = (
		frappe.qb.from_(invoice)
		.left_join(note)
		.on(
			(note.return_against == invoice.name)
			& (note.is_return == 1)
			& (note.docstatus == cash_accounting.SUBMITTED)
		)
		.select(
			invoice.name,
			invoice.currency,
			invoice.base_grand_total,
			invoice.base_net_total,
			invoice.base_total_taxes_and_charges,
			invoice.is_opening,
			invoice.is_pos,
			invoice.base_write_off_amount,
			invoice.base_rounding_adjustment,
			note.name.as_("credit_note"),
		)
		.where(invoice.name.isin(names) & (invoice.company == company))
		.orderby(invoice.name)
		.orderby(note.name)
	).run(as_dict=True)
	credit_notes: dict[str, list[str]] = {}
	for header in headers:
		credit_notes.setdefault(header.name, []).extend([header.credit_note] if header.credit_note else [])
	headers = list({header.name: header for header in headers}.values())
	tax_rows: dict[str, list[dict]] = {}
	for tax in frappe.get_all(
		"Sales Taxes and Charges",
		filters={"parenttype": SALES_INVOICE, "parentfield": "taxes", "parent": ["in", names]},
		fields=[
			"parent",
			"name",
			"account_head",
			"rate",
			"charge_type",
			"base_tax_amount_after_discount_amount",
		],
		order_by="parent asc, idx asc",
	):
		tax_rows.setdefault(tax.parent, []).append(tax)
	item_taxes: dict[str, list[cash_accounting.ItemTaxDetail]] = {}
	for detail in frappe.get_all(
		"Item Wise Tax Detail",
		filters={"parenttype": SALES_INVOICE, "parent": ["in", names]},
		fields=["tax_row", "rate", "taxable_amount"],
	):
		item_taxes.setdefault(detail.tax_row, []).append(
			cash_accounting.ItemTaxDetail(rate=detail.rate or 0, taxable=detail.taxable_amount or 0)
		)
	settlements = _settlements(company, names)
	transfer_rows = _vat_transfer_rows(company, names, pairs)
	company_currency = frappe.get_cached_value("Company", company, "default_currency") or ""
	return {
		header.name: cash_accounting.VatTransferDetails(
			invoice=header.name,
			grand_total=header.base_grand_total or 0,
			net_total=header.base_net_total or 0,
			total_taxes=header.base_total_taxes_and_charges or 0,
			taxes=tuple(
				cash_accounting.TaxRow(
					account=tax.account_head or "",
					amount=tax.base_tax_amount_after_discount_amount or 0,
					rate=tax.rate or 0,
					charge_type=tax.charge_type or "",
					item_taxes=tuple(item_taxes.get(tax.name, ())),
				)
				for tax in tax_rows.get(header.name, [])
			),
			settlements=tuple(settlements.get(header.name, ())),
			transfer_rows=transfer_rows,
			opening=header.is_opening == "Yes",
			pos=bool(header.is_pos),
			write_off=header.base_write_off_amount or 0,
			rounding_adjustment=header.base_rounding_adjustment or 0,
			credit_notes=tuple(credit_notes[header.name]),
			currency=header.currency or "",
			company_currency=company_currency,
		)
		for header in headers
	}


def read_site(company: str, start: date, end: date, *, with_candidates: bool = True) -> Site:
	"""The settings, accounts and open rows of a company between the dates, widened by the transfer window so that
	every counter leg of a row in the range is among them, and, for candidates, the open invoices, the posted
	vouchers around the range and the bank accounts of the rows' parties."""
	values = require_settings(company)
	accounts = own_accounts(company)
	settings = _settings(values, _service_ibans(company, accounts, end))
	window = timedelta(days=settings.transfer_window_days)
	settings = replace(settings, taxation=_taxation(company, values, start - window, end + window))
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
	site.capped = len(found) > MAX_ROWS
	if not with_candidates:
		return site
	site.parties, site.banked = _party_accounts(company, site.rows)
	too_many = False
	for doctype in (SALES_INVOICE, PURCHASE_INVOICE):
		found_invoices, more = invoices(company, doctype)
		site.invoices += found_invoices
		too_many = too_many or more
	if too_many:
		site.notes.append(views.note(views.TOO_MANY_INVOICES, limit=str(MAX_INVOICES)))
	if settings.discount_accounts:
		site.invoices, more = with_discount_details(
			company, site.company_currency, site.invoices, _discount_matches(site.rows)
		)
		if more:
			site.notes.append(views.note(views.TOO_MANY_DISCOUNTS, limit=str(MAX_DISCOUNT_DETAILS)))
	days = timedelta(days=VOUCHER_DAYS)
	site.vouchers, more = vouchers(
		company,
		[account.gl_account for account in accounts if account.gl_account],
		start - days,
		end + days,
	)
	if more:
		site.notes.append(views.note(views.TOO_MANY_VOUCHERS, limit=str(MAX_VOUCHERS)))
	site.names = ranking.NameIndex(party_names(site))
	return site


NAME_FIELDS = {"Customer": "customer_name", "Supplier": "supplier_name"}


def party_names(site: Site) -> list[facts.PartyNames]:
	"""The names of the parties of the open invoices and posted vouchers: each one's name and its Alias. One query
	per kind of party, as the person may read them; a site without the field Alias gives the names alone."""
	wanted: dict[str, set[str]] = {party_type: set() for party_type in NAME_FIELDS}
	for invoice in site.invoices:
		wanted.setdefault(invoice.party_type, set()).add(invoice.party)
	for found in site.vouchers.values():
		for voucher in found:
			if voucher.party_type in NAME_FIELDS and voucher.party:
				wanted[voucher.party_type].add(voucher.party)
	found = []
	for party_type, field_name in NAME_FIELDS.items():
		names = sorted(wanted[party_type])
		if not names:
			continue
		alias = ["alias"] if frappe.get_meta(party_type).has_field("alias") else []
		for values in frappe.get_list(
			party_type,
			filters={"name": ["in", names]},
			fields=["name", field_name, *alias],
			limit_page_length=0,
		):
			aliases = tuple(text for text in (values.get("alias") or "",) if text.strip())
			found.append(
				facts.PartyNames(party_type, values.name, values[field_name] or values.name, aliases)
			)
	return found


# ---------------------------------------------------------------------------------------------------------------
# States: reservations, holds, duplicates, proposals


@dataclass(frozen=True)
class States:
	reserved: dict[str, tuple[str, str]]
	held: dict[str, str]
	duplicates: frozenset[str]
	proposals: frozenset[str]
	unasked: int = 0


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
	asked = proposals.lookup(names) if proposals.available and names else frozenset()
	return States(
		reserved=reserved,
		held=held,
		duplicates=duplicates,
		proposals=frozenset(asked),
		unasked=getattr(asked, "unasked", 0),
	)


class Proposed(frozenset):
	"""The rows with an open proposal, and how many rows the provider could not answer for (``unasked``)."""

	unasked = 0

	def __new__(cls, names=(), unasked: int = 0):
		found = super().__new__(cls, names)
		found.unasked = unasked
		return found


def settled_as_not_a_duplicate(values: dict) -> bool:
	return NOT_A_DUPLICATE in [tag.strip() for tag in (values.get("_user_tags") or "").split(",")]


def with_state(row: BankRow, found: States) -> BankRow:
	doctype, name = found.reserved.get(row.name, ("", ""))
	return replace(row, reserved_by=name, reserved_doctype=doctype, hold_note=found.held.get(row.name))


# ---------------------------------------------------------------------------------------------------------------
# The list and the detail


def _matches(row: BankRow, search: str) -> bool:
	"""Text, party or amount: an amount matches the row's amount exactly, however it is written (with a sign, the
	currency, a decimal comma or point, thousands separators), a text any of its texts or parties."""
	if row.amount in money.searched_amounts(search):
		return True
	wanted = search.casefold()
	return any(
		has_value(text) and wanted in text.casefold()
		for text in (row.description, row.reference_number, row.counterparty_name, row.party, row.name)
	)


def _assess(
	row: BankRow, site: Site, *, strong_only: bool = False
) -> tuple[tuple[ranking.Ranked, ...], tuple[ranking.Reason, ...]]:
	account = site.account(row.bank_account)
	findings = transfers.find(row, site.accounts, site.others(row), site.settings)
	ranked = ranking.candidates(
		row,
		invoices=site.index(),
		vouchers=site.vouchers.get(account.gl_account, []) if account else [],
		parties=site.parties,
		settings=site.settings,
		others=findings.candidates,
		strong_only=strong_only,
		names=site.names,
		banked=site.banked,
	)
	return ranked, (
		*ranking.notes(row, site.parties, site.names, site.settings),
		*ranking.number_notes(ranked),
		*findings.notes,
	)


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
	selected: str | None = None,
) -> dict:
	"""The list view: every group with its count and one page of the rows of ``group``, by default of the first
	group that has rows; total, counts and rows follow the same filters, the search included. ``selected`` names
	the row the person has open: the answer carries its row view with its current group, or None when it is no
	open row of the filters any more."""
	site = read_site(company, from_date, to_date)
	notes = list(site.notes)
	searching = bool(search and search.strip())
	if site.capped:
		count = _count_open(company, bank_account, from_date, to_date)
		notes.insert(0, views.note(views.TOO_MANY_ROWS, total=str(count), limit=str(MAX_ROWS)))
	shown = [
		row
		for row in site.rows
		if from_date <= row.date <= to_date
		and (not bank_account or row.bank_account == bank_account)
		and (not search or not search.strip() or _matches(row, search.strip()))
	]
	total = count if site.capped and not searching else len(shown)
	found = states(company, [site.raw[row.name] for row in shown], proposals)
	if found.unasked:
		notes.append(views.note(views.PROPOSALS_INCOMPLETE, count=str(found.unasked)))
	placed = []
	strong = {}
	chosen = None
	for row in shown:
		row = with_state(row, found)
		state = views.row_state(row, proposal=row.name in found.proposals)
		strong[row.name] = views.has_strong(_assess(row, site, strong_only=True)[0])
		placed.append((row, views.row_group(state, has_candidates=state == views.OPEN and strong[row.name])))
		if row.name == selected:
			chosen = row
	counts = views.groups((code for _row, code in placed), with_proposals=proposals.available)
	if group is None:
		group = next((item["code"] for item in counts if item["count"]), None)
	page = [row for row, code in placed if code == group][max(start, 0) : max(start, 0) + PAGE_SIZE]

	lookups = icon_reading.lookups(
		company, site.accounts, site.parties, [*page, *([chosen] if chosen is not None else [])]
	)

	def view(row: BankRow) -> dict:
		return views.row_view(
			row,
			account=site.account(row.bank_account),
			proposal=row.name in found.proposals,
			duplicate=row.name in found.duplicates,
			has_candidates=strong[row.name],
			lookups=lookups,
			text_not_searched=ranking.text_not_searched(row, site.settings),
		)

	return views.list_view(
		counts, [view(row) for row in page], notes, total, view(chosen) if chosen is not None else None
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
	if not views.has_strong(ranked) and not notes and row.unallocated > 0:
		notes = ranking.explain(row, site.index(), site.parties, site.names)
	vouchers = reconciled(row.name)
	# The vouchers first: of the documents of one detail only the first ones have their files and providers read.
	documents = [
		(doctype, name)
		for doctype, name, _amount, _here in vouchers
		if frappe.has_permission(doctype, "read", doc=name)
	]
	documents += [
		(item.candidate.doctype, item.candidate.name)
		for item in ranked[: views.SHOWN_CANDIDATES + views.MORE_CANDIDATES]
	]
	found_files = files(documents)
	lookups = icon_reading.lookups(
		values.company,
		site.accounts,
		site.parties,
		[row],
		{
			(item.candidate.party_type, item.candidate.party)
			for item in ranked[: views.SHOWN_CANDIDATES + views.MORE_CANDIDATES]
		},
	)
	detail = views.detail_view(
		row,
		account=site.account(row.bank_account),
		ranked=ranked,
		notes=notes,
		settings=site.settings,
		proposal=row.name in found.proposals,
		duplicate=row.name in found.duplicates,
		row_version=str(values.modified),
		vouchers=vouchers,
		files=found_files,
		documents=printed_documents(documents, found_files),
		data=document_sources.read(documents, found_files),
		lookups=lookups,
		company=values.company,
	)
	return detail | {"notes": [*site.notes, *detail["notes"]]}


def files(
	documents: Sequence[tuple[str, str]],
) -> dict[tuple[str, str], list[tuple[str, str, str, int | None]]]:
	"""The files attached to the documents, newest first: one query for all of them. The documents are the
	candidates the person was given through their permissions and the reconciled vouchers the person may read;
	Frappe serves a private file only to a person who may read the document it is attached to."""
	wanted = {key for key in documents if key[0] in views.DOCUMENTS}
	found: dict[tuple[str, str], list[tuple[str, str, str, int | None]]] = {}
	if not wanted:
		return found
	for file in frappe.get_all(
		"File",
		filters={
			"attached_to_doctype": ["in", sorted({doctype for doctype, _name in wanted})],
			"attached_to_name": ["in", sorted({name for _doctype, name in wanted})],
			"is_folder": 0,
		},
		fields=["name", "file_name", "file_url", "file_size", "attached_to_doctype", "attached_to_name"],
		order_by="creation desc",
		limit_page_length=MAX_FILES,
	):
		key = (file.attached_to_doctype, file.attached_to_name)
		if key in wanted:
			found.setdefault(key, []).append(
				(file.name, file.file_name or file.name, file.file_url or "", file.file_size or None)
			)
	return found


# The field of each document that holds the currency of the amounts among its facts; a Journal Entry books in the
# currency of its company.
FACT_CURRENCY = {
	views.SALES_INVOICE: "currency",
	views.PURCHASE_INVOICE: "currency",
	views.PAYMENT_ENTRY: "paid_from_account_currency",
	views.JOURNAL_ENTRY: "company",
}


def printed_documents(
	documents: Sequence[tuple[str, str]],
	found_files: Mapping[tuple[str, str], Sequence],
) -> dict[tuple[str, str], dict]:
	"""The fields of the documents the page shows as a print, those without a file, for the facts above the print:
	one query per kind of document. The documents are the ones ``files`` was given."""
	wanted: dict[str, set[str]] = {}
	for doctype, name in documents:
		if doctype in views.DOCUMENTS and (doctype, name) not in found_files:
			wanted.setdefault(doctype, set()).add(name)
	found = {}
	for doctype, names in wanted.items():
		fieldnames = [fieldname for fieldname, _label, _kind in views.DOCUMENT_FACTS[doctype]]
		for values in frappe.get_all(
			doctype,
			filters={"name": ["in", sorted(names)]},
			fields=["name", FACT_CURRENCY[doctype], *fieldnames],
		):
			currency = values.pop(FACT_CURRENCY[doctype])
			if doctype == views.JOURNAL_ENTRY:
				currency = frappe.get_cached_value("Company", currency, "default_currency")
			found[(doctype, values.pop("name"))] = {**values, "currency": currency or ""}
	return found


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


def _remark_beginnings(bank_transaction: str, template: str | None = None) -> set[str]:
	"""The remark of the workbench (or ``template``, a remark of the same kind) in English and in every language
	the app translates, the person's and the site's included: a voucher made by another person in another
	language is still recognised."""
	from frappe.translate import get_full_dict

	template = template or views.TEMPLATES[views.REMARK]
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
	vat_transfers: tuple[cash_accounting.VatTransfer, ...] = ()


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
	settings = booking_settings(company, row.date)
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
		settlement, vat_transfers = _settlement(row, company, company_currency, settings, choice)
		result.allocation = settlement.allocation
		result.vat_transfers = vat_transfers
		preview = views.payment_preview(
			row,
			settlement.allocation,
			account,
			discounts=settlement.discounts,
			refusals=settlement.refusals,
			vat_transfers=vat_transfers,
			vat_not_transferred=settlement.allocation.doctype == SALES_INVOICE
			and cash_accounting.not_transferred(settings, row.date),
		)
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
	shown = checks(with_state(row, found), found, company, company_currency, preview)
	if result.voucher is not None:
		vat_transfer = vat_transfer_check(
			company, settings, result.voucher.doctype, result.voucher.name, row.date, row.date
		)
		shown += [vat_transfer] if vat_transfer else []
	result.preview = views.shown(preview, shown)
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


def _settlement(
	row: BankRow, company: str, company_currency: str, settings: Settings, choice: dict
) -> tuple[discount.Settlement, tuple[cash_accounting.VatTransfer, ...]]:
	"""The payment of the chosen invoices, with the early payment discounts they allow on the bank date and, for a
	company taxed on payments received, the transfers of the output tax it contains. The details are read for
	every chosen invoice with a discount term, also to say why one gets none. ``late_discounts`` names the chosen
	invoices whose discount the person accepts after its period."""
	chosen = choice.get("invoices")
	if not isinstance(chosen, list) or not all(isinstance(item, dict) for item in chosen):
		raise refuse("invalid_choice", INVALID_CHOICE)
	wanted = [(_text(item.get("doctype")), _text(item.get("name"))) for item in chosen]
	if any(doctype not in INVOICE_QUERIES or not name for doctype, name in wanted):
		raise refuse("invalid_choice", INVALID_CHOICE)
	late = choice.get("late_discounts", [])
	names = {name for _doctype, name in wanted}
	if (
		not isinstance(late, list)
		or not all(isinstance(name, str) and name in names for name in late)
		or len(set(late)) != len(late)
	):
		raise refuse("invalid_choice", INVALID_CHOICE)
	found = {}
	for doctype in INVOICE_QUERIES:
		names = [name for kind, name in wanted if kind == doctype]
		if names:
			found |= {(doctype, item.name): item for item in invoices(company, doctype, names)[0]}
	missing = next(((doctype, name) for doctype, name in wanted if (doctype, name) not in found), None)
	if missing:
		raise refuse("invoice_not_open", INVOICE_NOT_OPEN, _(missing[0]), missing[1], company)
	chosen, _more = with_discount_details(
		company, company_currency, [found[key] for key in wanted], lambda invoice, terms: True
	)
	try:
		settlement = discount.settle(row, chosen, settings, frozenset(late))
	except allocation.Refused as refused:
		raise refuse_sentence(refused.code, allocation.TEMPLATES[refused.code], refused.params) from None
	return settlement, _vat_transfers(company, settings, settlement.allocation, row.date)


def _vat_transfers(
	company: str, settings: Settings, paid: allocation.Allocation, day: date
) -> tuple[cash_accounting.VatTransfer, ...]:
	"""The transfers of output tax a payment to sales invoices carries for a company taxed on payments received,
	also one without VAT transfer accounts, whose payment with tax to transfer is refused; so is one on a day whose
	taxation is unknown when its tax stands on an account of the pairs. Nothing is read otherwise. A payment with
	transfers is refused while ERPNext does not merge similar account heads. The workbench and the apps that book
	through its interface take the transfers from here."""
	if not cash_accounting.needs_pairs(settings, day) or paid.doctype != SALES_INVOICE:
		return ()
	details = vat_transfer_details(
		company, [share.invoice.name for share in paid.shares], settings.vat_transfer_pairs
	)
	found = cash_accounting.vat_transfers(paid, details, settings, day, tax_regime.vat_share())
	if isinstance(found, cash_accounting.Refusal):
		raise _refused_transfer(found)
	refusal = cash_accounting.bank_line_refusal(found, bool(found) and merged_account_heads())
	if refusal:
		raise _refused_transfer(refusal)
	return found


def merged_account_heads() -> bool:
	"""Whether ERPNext merges similar account heads when it books a Payment Entry, read as it reads it
	(payment_entry.py:1542)."""
	return bool(frappe.get_single_value("Accounts Settings", "merge_similar_account_heads"))


def _counted_over(doctype: str, name: str) -> str | None:
	"""The bank account on which ERPNext's bank reconciliation counts the voucher as more than it moves, None when
	there is none."""
	lines = frappe.get_all(
		"GL Entry",
		filters={"voucher_type": doctype, "voucher_no": name, "is_cancelled": 0},
		fields=["account", "debit_in_account_currency", "credit_in_account_currency"],
		order_by="creation asc, name asc",
	)
	if not lines:
		return None
	banks = set(
		frappe.get_all(
			"Account",
			filters={"name": ["in", list({line.account for line in lines})], "account_type": "Bank"},
			pluck="name",
		)
	)
	return cash_accounting.counted_over(
		(line.account, line.debit_in_account_currency, line.credit_in_account_currency)
		for line in lines
		if line.account in banks
	)


@dataclass(frozen=True)
class _Settled:
	"""The sales invoices a submitted voucher settles, with what it settles of each, in the order of its rows, and what
	it books beside them: ``rest``, what a Payment Entry leaves with the party or allocates to something else, and
	``customer_account``, the receivable account on which a Journal Entry credits a customer without a sales invoice.
	``posting_date`` is None for a Journal Entry, which never carries a transfer."""

	invoices: dict[str, Decimal]
	rest: Decimal = money.ZERO
	payment_type: str = ""
	party_type: str = ""
	customer_account: str = ""
	posting_date: date | None = None


def _settled_sales_invoices(doctype: str, name: str) -> _Settled:
	invoices: dict[str, Decimal] = {}
	if doctype == PAYMENT_ENTRY:
		values = frappe.db.get_value(
			PAYMENT_ENTRY,
			name,
			["payment_type", "party_type", "unallocated_amount", "posting_date"],
			as_dict=True,
		)
		rest = money.to_decimal(values.unallocated_amount or 0)
		for row in frappe.get_all(
			"Payment Entry Reference",
			filters={"parenttype": PAYMENT_ENTRY, "parent": name},
			fields=["reference_doctype", "reference_name", "allocated_amount"],
			order_by="idx asc",
		):
			amount = money.to_decimal(row.allocated_amount or 0)
			if row.reference_doctype == SALES_INVOICE:
				invoices[row.reference_name] = invoices.get(row.reference_name, money.ZERO) + amount
			else:
				rest += max(amount, money.ZERO)
		return _Settled(
			invoices,
			rest,
			values.payment_type or "",
			values.party_type or "",
			posting_date=getdate(values.posting_date),
		)
	credited: dict[str, Decimal] = {}
	for row in frappe.get_all(
		"Journal Entry Account",
		filters={"parenttype": JOURNAL_ENTRY, "parent": name},
		fields=["reference_type", "reference_name", "account", "party_type", "credit", "debit"],
		order_by="idx asc",
	):
		amount = money.to_decimal((row.credit or 0) - (row.debit or 0))
		if row.reference_type == SALES_INVOICE:
			invoices[row.reference_name] = invoices.get(row.reference_name, money.ZERO) + amount
		elif (
			row.party_type == "Customer"
			and frappe.get_cached_value("Account", row.account, "account_type") == "Receivable"
		):
			credited[row.account] = credited.get(row.account, money.ZERO) + amount
	account = next((each for each, amount in credited.items() if amount > 0), "")
	return _Settled(invoices, customer_account=account if money.total(credited.values()) > 0 else "")


def _beside_invoices(settings: Settings, settled: _Settled, name: str, day: date) -> dict | None:
	"""The failed check of a voucher with which a customer pays without a sales invoice, for the reason the interface
	refuses the same voucher (spec_transfers, taxed_lines): a Payment Entry that settles none and a Journal Entry
	with a line that credits a customer beside its invoices. None for every other voucher, a payout among them."""
	refusal = None
	if settled.customer_account:
		refusal = cash_accounting.line_refusal(
			"Customer", "Receivable", settled.customer_account, settings, day
		)
	elif settled.payment_type == "Receive" and not any(settled.invoices.values()):
		refusal = cash_accounting.payment_refusal(settled.payment_type, settled.party_type, 0, settings, day)
	return _refused_check(refusal, name) if refusal else None


def reconciled_bank_date(doctype: str, name: str) -> date | None:
	"""The bank date of the submitted bank transactions a voucher is reconciled with, None when there is none or
	they have different dates."""
	rows = frappe.get_all(
		"Bank Transaction Payments",
		filters={"parenttype": BANK_TRANSACTION, "payment_document": doctype, "payment_entry": name},
		pluck="parent",
	)
	dates = (
		set(frappe.get_all(BANK_TRANSACTION, filters={"name": ["in", rows], "docstatus": 1}, pluck="date"))
		if rows
		else set()
	)
	return getdate(dates.pop()) if len(dates) == 1 else None


def vat_transfer_check(
	company: str, settings: Settings, doctype: str, name: str, bank_date: date | None, day: date
) -> dict | None:
	"""The check `vat_transfer` of a voucher booked beside the workbench that is to be assigned, for a company taxed
	on payments received and only when the voucher settles a sales invoice with tax to transfer or is a customer's
	payment without an invoice (_beside_invoices); None otherwise. The
	voucher passes when it carries what the workbench would have booked: the rule of the transfer applied to the
	invoices with this voucher as their payment, the other vouchers as earlier ones, on ``bank_date``, the date of the
	bank transaction, on which the workbench books the transfer. A Journal Entry never carries it (the contract knows
	the rows in the taxes of a Payment Entry only); without VAT transfer accounts the check fails with
	vat_transfer_no_pairs, and for a case the rule refuses with vat_transfer_refused, since the workbench would book
	no such payment, so the person is not sent back to it; among them a Payment Entry with deductions, which settles
	more or less than it receives, and one of an invoice in another currency than the company. One that settles such an
	invoice with only part of its amount fails with vat_transfer_unallocated. A Payment Entry with
	the right rows dated on another day fails with vat_transfer_date_differs, since the tax is due in the advance
	return period in which the payment is received (section 13 (1) no. 1 (b) UStG), and without a bank date with
	vat_transfer_no_bank_date. One whose counter lines of the rows stand on the bank account apart from its own line,
	booked without similar account heads merged, fails with vat_transfer_unmerged: the bank reconciliation would count
	it as more than it moves and leave it open for another bank transaction. On a ``day`` whose taxation is unknown a
	voucher that settles an invoice with tax on an account of the pairs fails with the reason ERP-Germany does not
	give it, and so does one under received consideration while its functions for the share of tax are missing."""
	if not cash_accounting.needs_pairs(settings, day) or doctype not in (PAYMENT_ENTRY, JOURNAL_ENTRY):
		return None
	voucher = _settled_sales_invoices(doctype, name)
	settled = voucher.invoices
	beside = _beside_invoices(settings, voucher, name, day)
	if not any(settled.values()) and beside:
		return beside
	if not settled:
		return None
	details = vat_transfer_details(company, list(settled), settings.vat_transfer_pairs)
	if not cash_accounting.transfers_on(settings, day):
		unknown = cash_accounting.unknown_refusal(
			[invoice for invoice in settled if invoice in details], details, settings, day
		)
		return _refused_check(unknown, name) if unknown else None
	own = next(iter(details.values())).transfer_rows if details else ()
	others = {
		invoice: replace(
			found,
			settlements=tuple(
				entry
				for entry in found.settlements
				if (entry.voucher_type, entry.voucher_no) != (doctype, name)
			),
			transfer_rows=tuple(row for row in found.transfer_rows if row.payment_entry != name),
			withdrawn=money.to_decimal(settled.get(invoice, 0)),
		)
		for invoice, found in details.items()
	}
	taxed = [
		invoice
		for invoice in settled
		if invoice in others and cash_accounting.has_tax_to_transfer(others[invoice], settings)
	]
	own_rows = tuple(row for row in own if row.payment_entry == name)
	if not taxed and not own_rows:
		return beside
	invoice = (taxed or list(settled))[0]
	if not settings.vat_transfer_pairs:
		return views.check(
			views.VAT_TRANSFER_CHECK, views.VAT_TRANSFER_NO_PAIRS, voucher=name, invoice=invoice
		)
	missing = views.check(views.VAT_TRANSFER_CHECK, views.VAT_TRANSFER_MISSING, voucher=name, invoice=invoice)
	if set(settled) - set(others):
		return missing
	outstanding = {
		row.name: money.to_decimal(row.outstanding_amount or 0)
		for row in frappe.get_all(
			SALES_INVOICE, filters={"name": ["in", list(settled)]}, fields=["name", "outstanding_amount"]
		)
	}
	paid = allocation.Allocation(
		amount=money.total(settled.values()) + voucher.rest,
		shares=tuple(
			allocation.Share(
				invoice=OpenInvoice(
					doctype=SALES_INVOICE,
					name=each,
					party_type="Customer",
					party="",
					party_name="",
					party_account="",
					posting_date=date.min,
					due_date=None,
					currency="",
					outstanding=outstanding[each] + amount,
				),
				allocated=amount,
			)
			for each, amount in settled.items()
		),
	)
	deducted = doctype == PAYMENT_ENTRY and name in _with_deductions([name])
	found = cash_accounting.vat_transfers(
		paid, others, settings, day, tax_regime.vat_share(), deducted=deducted
	)
	if isinstance(found, cash_accounting.Refusal):
		if found.code in (cash_accounting.APP_TOO_OLD, cash_accounting.APP_FAILED):
			return _refused_check(found, name)
		if found.code == cash_accounting.UNALLOCATED:
			return _refused_check(found, name, invoice=invoice)
		return views.check(
			views.VAT_TRANSFER_CHECK, views.VAT_TRANSFER_REFUSED, voucher=name, invoice=invoice
		)
	if doctype != PAYMENT_ENTRY or not cash_accounting.carries(found, own_rows):
		return missing
	if bank_date is None:
		return views.check(views.VAT_TRANSFER_CHECK, views.VAT_TRANSFER_NO_BANK_DATE, voucher=name)
	if voucher.posting_date != bank_date:
		return views.check(
			views.VAT_TRANSFER_CHECK,
			views.VAT_TRANSFER_DATE_DIFFERS,
			voucher=name,
			posting_date=voucher.posting_date.isoformat(),
			bank_date=bank_date.isoformat(),
		)
	account = _counted_over(doctype, name) if own_rows else None
	if account:
		return views.check(
			views.VAT_TRANSFER_CHECK, views.VAT_TRANSFER_UNMERGED, voucher=name, account=account
		)
	return views.check(views.VAT_TRANSFER_CHECK, views.VAT_TRANSFER_CARRIED, voucher=name)


def _refused_check(refusal: cash_accounting.Refusal, voucher: str, **params: str) -> dict:
	"""The failed check of a voucher for a reason the preview of a payment or the interface names alike."""
	return views.check(
		views.VAT_TRANSFER_CHECK, refusal.code, voucher=voucher, **params, **dict(refusal.params)
	)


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
	if values.account_type == TAX:
		template = tax_template_of(company, name)
		if template:
			raise refuse("tax_account_of_a_template", TAX_ACCOUNT_OF_A_TEMPLATE, name, template)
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


def counter_line(
	company: str, currency: str, line, account: OwnBankAccount, direction: str
) -> tuple[str, bool, bool]:
	"""A line of a voucher another app describes (voucher_spec.Line), other than the bank line, checked as the
	workbench checks its own counter account; returns the root type of its account, whether it settles a tax account
	of a tax template, and whether it really settles a liability: declared, on an account of root type Liability, on
	the side that settles it.

	A line that declares it ``settles`` a liability, on the side that settles it (the debit of a withdrawal, the
	credit of a deposit), may book on a tax account of root type Liability that a tax template uses, and may carry a
	party on an account of root type Liability that is no payable, as ERPNext allows. Any other party line is on a
	receivable or payable account; a tax account of a template of any other root type stays refused. A party line
	needs a party the person may read."""
	found = frappe.get_list(
		"Account",
		filters={"name": line.account, "company": company},
		fields=["name", "is_group", "disabled", "account_type", "root_type", "account_currency"],
		limit=1,
	)
	if not found:
		raise refuse("account_not_found", ACCOUNT_NOT_FOUND, line.account, company)
	(values,) = found
	if values.is_group or values.disabled:
		raise refuse("account_not_postable", ACCOUNT_NOT_POSTABLE, line.account)
	if values.account_currency and values.account_currency != currency:
		raise refuse(
			"account_in_another_currency",
			ACCOUNT_IN_ANOTHER_CURRENCY,
			line.account,
			values.account_currency,
			currency,
		)
	settling = (
		line.settles
		and values.root_type == "Liability"
		and (line.debit > 0 if direction == OUT else line.credit > 0)
	)
	if line.party:
		if not frappe.db.exists("Party Type", line.party_type) or not frappe.get_list(
			line.party_type, filters={"name": line.party}, limit=1
		):
			raise refuse("party_not_found", PARTY_NOT_FOUND, _(line.party_type), line.party)
		if values.account_type in PARTY_LINE_TYPES:
			return values.root_type, False, settling
		if not settling or values.account_type in SETTLEMENT_NEVER:
			raise refuse("party_line_account", PARTY_LINE_ACCOUNT, line.account)
		return (
			values.root_type,
			values.account_type == TAX and bool(tax_template_of(company, line.account)),
			True,
		)
	if settling and values.account_type == TAX:
		return values.root_type, bool(tax_template_of(company, line.account)), True
	_counter_account(company, currency, line.account, account)
	return values.root_type, False, settling


def settlement_mix(lines, found: Sequence[tuple[str, bool, bool]], direction: str) -> None:
	"""A tax account of a tax template is settled only in a voucher whose other counter lines really settle a
	liability (counter_line) or, on a withdrawal, debit an expense: never with an income, never with an expense on the
	other side, which would book tax on a payment that no invoice carries. A withdrawal that debits an expense next to
	a tax settlement has the shape of a payment to the tax office with a charge for late payment and is trusted to the
	caller."""
	if not any(template for _root, template, _settles in found):
		return
	for line, (root, template, settles) in zip(lines, found, strict=True):
		if template:
			continue
		if settles or (root == "Expense" and direction == OUT and line.debit > 0):
			continue
		raise refuse("settlement_with_other_lines", SETTLEMENT_WITH_OTHER_LINES, line.account)


def open_references(company: str, spec) -> str:
	"""Each invoice a payment another app describes (voucher_spec.Spec) gives an amount is an open invoice of the
	company and of the payment's party, with at least that amount outstanding, and all are booked on one party
	account, as one payment of the workbench. Returns that party account, or the party's default account of the
	company for a payment without invoices."""
	accounts: set[str] = set()
	for doctype in sorted({item.doctype for item in spec.references}):
		wanted = [item for item in spec.references if item.doctype == doctype]
		found = {item.name: item for item in invoices(company, doctype, [item.name for item in wanted])[0]}
		for item in wanted:
			invoice = found.get(item.name)
			if invoice is None:
				raise refuse("invoice_not_open", INVOICE_NOT_OPEN, _(doctype), item.name, company)
			if (invoice.party_type, invoice.party) != (spec.party_type, spec.party):
				raise refuse(
					"invoice_of_another_party", INVOICE_OF_ANOTHER_PARTY, _(doctype), item.name, spec.party
				)
			if invoice.outstanding < item.amount:
				raise refuse(
					"more_than_outstanding",
					MORE_THAN_OUTSTANDING,
					_(doctype),
					item.name,
					money.text(invoice.outstanding),
					money.text(item.amount),
				)
			accounts.add(invoice.party_account)
			if len(accounts) > 1:
				raise refuse_sentence(
					allocation.SEVERAL_PARTY_ACCOUNTS,
					allocation.TEMPLATES[allocation.SEVERAL_PARTY_ACCOUNTS],
					{"invoice": item.name},
				)
	if accounts:
		return accounts.pop()
	from erpnext.accounts.party import get_party_account

	return get_party_account(spec.party_type, spec.party, company)


def _refused_transfer(refusal: cash_accounting.Refusal) -> Refused:
	return refuse_sentence(refusal.code, refusal.template, dict(refusal.params))


def taxed_lines(settings: Settings, lines, day: date) -> None:
	"""Refuses a line of a Journal Entry another app describes that settles what a customer owes, for a company taxed
	on payments received on the day (cash_accounting.line_refusal)."""
	for line in lines:
		account_type = frappe.get_cached_value("Account", line.account, "account_type") if line.party else ""
		refusal = cash_accounting.line_refusal(
			line.party_type, account_type or "", line.account, settings, day
		)
		if refusal:
			raise _refused_transfer(refusal)


def spec_transfers(
	company: str, settings: Settings, spec, day: date
) -> tuple[cash_accounting.VatTransfer, ...]:
	"""The transfers of output tax of a payment another app describes (voucher_spec.Spec), worked out by the function
	the workbench uses for the same payment, or its refusal. The invoices are read again only where the taxation of
	the day asks for it; open_references has checked them."""
	refusal = cash_accounting.payment_refusal(
		spec.payment_type, spec.party_type, len(spec.references), settings, day
	)
	if refusal:
		raise _refused_transfer(refusal)
	wanted = [item for item in spec.references if item.doctype == SALES_INVOICE]
	if not wanted or not cash_accounting.needs_pairs(settings, day):
		return ()
	found = {item.name: item for item in invoices(company, SALES_INVOICE, [item.name for item in wanted])[0]}
	paid = allocation.Allocation(
		amount=spec.amount,
		shares=tuple(allocation.Share(invoice=found[item.name], allocated=item.amount) for item in wanted),
	)
	return _vat_transfers(company, settings, paid, day)


def tax_template_of(company: str, account: str) -> str | None:
	"""The first tax template of the company that names the account in one of its rows, or None. It reads without
	the person's permissions, like the reservations and holds: a template hidden from the person would otherwise
	let a tax line of invoices be booked from the bank."""
	for child, parent, column in TAX_TEMPLATE_ROWS:
		row = frappe.qb.DocType(child)
		template = frappe.qb.DocType(parent)
		found = (
			frappe.qb.from_(row)
			.join(template)
			.on(template.name == row.parent)
			.select(template.name)
			.where((row.parenttype == parent) & (row[column] == account) & (template.company == company))
			.limit(1)
		).run(pluck=True)
		if found:
			return found[0]
	return None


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
