"""The view models of the reconciliation page, without Frappe (docs/reconciliation-matching.md, "View models").

The page renders them and decides nothing: which group a row is in, its state and the actions it allows, the
ranked candidates with their reasons, the kinds of voucher that need no candidate, a possible duplicate, and the
preview of a voucher as debit and credit lines. Every view model is a dataclass turned into a plain dict that
json.dumps accepts; KEYS lists the keys of each, for a contract test against the page. Dates are ISO texts and
amounts plain decimal texts (money.text); a fact the site does not have is {"known": false, "value": null}."""

import dataclasses
import hashlib
import json
import mimetypes
import string
import types
import typing
import urllib.parse
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal

from bankbote import bank_transaction_fields
from bankbote.reconciliation import cash_accounting, discount, icons, money, party_names
from bankbote.reconciliation import document_data as dd
from bankbote.reconciliation.allocation import Allocation
from bankbote.reconciliation.facts import (
	IN,
	JOURNAL_ENTRY,
	OUT,
	PAYMENT_ENTRY,
	PURCHASE_INVOICE,
	SALES_INVOICE,
	BankRow,
	Known,
	OwnBankAccount,
	PostedVoucher,
	Settings,
	group_iban,
	has_value,
	is_known,
)
from bankbote.reconciliation.ranking import KINDS_OF_INVOICE, TEXT_NOT_SEARCHED, Ranked, Reason
from bankbote.reconciliation.transfers import Leg

OPEN = "open"
PROPOSAL = "proposal"
PARTLY = "partly"
RESERVED = "reserved"
HELD = "held"
RECONCILED = "reconciled"

CANDIDATE_FOUND = "candidate_found"
NOTHING_FOUND = "nothing_found"

STATE_LABELS = {
	OPEN: "Not reconciled",
	PROPOSAL: "Proposal of a rule",
	PARTLY: "Partly reconciled",
	RESERVED: "Reserved by draft",
	HELD: "Put on hold",
	RECONCILED: "Fully reconciled",
}
# The groups of the list in their order; the group of proposals exists only with a provider of proposals.
GROUP_LABELS = {
	PROPOSAL: STATE_LABELS[PROPOSAL],
	CANDIDATE_FOUND: "Candidate found",
	NOTHING_FOUND: "Nothing found",
	PARTLY: STATE_LABELS[PARTLY],
	RESERVED: STATE_LABELS[RESERVED],
	HELD: STATE_LABELS[HELD],
}

# What the page offers for a row in each state; a possible duplicate offers only to settle it as one.
ACTIONS = {
	OPEN: ("post", "hold", "draft"),
	PROPOSAL: ("confirm", "reject", "post"),
	PARTLY: ("post", "undo"),
	RESERVED: ("open_draft",),
	HELD: ("release",),
	RECONCILED: ("undo",),
}
DUPLICATE_ACTIONS = ("settle_duplicate",)

BANK_FEE = "bank_fee"
TRANSFER_LEG = "transfer_leg"
COUNTER_ACCOUNT = "counter_account"
DRAFT = "draft"
PAYMENT = "payment"
ASSIGN_VOUCHER = "assign_voucher"
KIND_LABELS = {
	BANK_FEE: "Bank fee",
	TRANSFER_LEG: "Transfer leg",
	COUNTER_ACCOUNT: "Counter account",
	DRAFT: "Open as draft",
}
BANK_ENTRY_KINDS = (BANK_FEE, TRANSFER_LEG, COUNTER_ACCOUNT)

NOT_KNOWN = "Not known"
NOT_UNIQUE = "Not unique"
POSSIBLE_DUPLICATE = "Possible duplicate"
OUTSTANDING_AMOUNT = "Outstanding amount"

NO_FEE_ACCOUNT = "no_fee_account"
NO_TRANSIT_ACCOUNT = "no_transit_account"
SELECTION_EQUALS_AMOUNT = "selection_equals_amount"
UNALLOCATED_CREDIT = "unallocated_credit"
INVOICE_STAYS_OPEN = "invoice_stays_open"
REMARK = "remark"
ROW_STAYS_OPEN = "row_stays_open"
VOUCHER_STAYS_OPEN = "voucher_stays_open"
COUNTER_LEG = "counter_leg"
TOO_MANY_ROWS = "too_many_rows"
TOO_MANY_INVOICES = "too_many_invoices"
TOO_MANY_DISCOUNTS = "too_many_discounts"
TOO_MANY_VOUCHERS = "too_many_vouchers"
TOO_MANY_LEGS = "too_many_legs"
PROPOSALS_INCOMPLETE = "proposals_incomplete"

# The checks of a preview and the outcomes of each; the first outcome of a check is the one that lets it pass.
PERIOD = "period"
ROW = "row"
CURRENCY = "currency"
PERIOD_OPEN = "period_open"
ACCOUNTS_FROZEN = "accounts_frozen"
BOOKS_CLOSED = "books_closed"
ACCOUNTING_PERIOD_CLOSED = "accounting_period_closed"
ROW_FREE = "row_free"
ROW_RECONCILED = "row_reconciled"
ROW_RESERVED = "row_reserved"
ROW_HELD = "row_held"
ROW_DUPLICATE = "row_duplicate"
CURRENCY_MATCHES = "currency_matches"
FOREIGN_CURRENCY = "foreign_currency"
# Only for a company taxed on payments received, when the voucher settles a sales invoice whose tax is not yet due or
# is a customer's payment without an invoice.
VAT_TRANSFER_CHECK = "vat_transfer"
VAT_TRANSFER_CARRIED = "vat_transfer_carried"
VAT_TRANSFER_MISSING = "vat_transfer_missing"
VAT_TRANSFER_NO_PAIRS = "vat_transfer_no_pairs"
VAT_TRANSFER_UNMERGED = "vat_transfer_unmerged"
VAT_TRANSFER_DATE_DIFFERS = "vat_transfer_date_differs"
VAT_TRANSFER_NO_BANK_DATE = "vat_transfer_no_bank_date"
VAT_TRANSFER_REFUSED = "vat_transfer_refused"
VAT_TRANSFER_NO_INVOICE = cash_accounting.NO_INVOICE
VAT_TRANSFER_UNALLOCATED = cash_accounting.UNALLOCATED
VAT_TRANSFER_JOURNAL_CUSTOMER = cash_accounting.JOURNAL_CUSTOMER
VAT_TRANSFER_TAXATION_UNKNOWN = cash_accounting.TAXATION_UNKNOWN
VAT_TRANSFER_APP_TOO_OLD = cash_accounting.APP_TOO_OLD
VAT_TRANSFER_APP_FAILED = cash_accounting.APP_FAILED
CHECKS = {
	PERIOD: (PERIOD_OPEN, ACCOUNTS_FROZEN, BOOKS_CLOSED, ACCOUNTING_PERIOD_CLOSED),
	ROW: (ROW_FREE, ROW_RECONCILED, ROW_RESERVED, ROW_HELD, ROW_DUPLICATE),
	CURRENCY: (CURRENCY_MATCHES, FOREIGN_CURRENCY),
	VAT_TRANSFER_CHECK: (
		VAT_TRANSFER_CARRIED,
		VAT_TRANSFER_MISSING,
		VAT_TRANSFER_NO_PAIRS,
		VAT_TRANSFER_UNMERGED,
		VAT_TRANSFER_DATE_DIFFERS,
		VAT_TRANSFER_NO_BANK_DATE,
		VAT_TRANSFER_REFUSED,
		VAT_TRANSFER_NO_INVOICE,
		VAT_TRANSFER_UNALLOCATED,
		VAT_TRANSFER_JOURNAL_CUSTOMER,
		VAT_TRANSFER_TAXATION_UNKNOWN,
		VAT_TRANSFER_APP_TOO_OLD,
		VAT_TRANSFER_APP_FAILED,
	),
}
DISCOUNT_SETTLES = "discount_settles"
DISCOUNT_TAX_MONTH = "discount_tax_month"
DISCOUNT_AFTER_PERIOD = "discount_after_period"
VAT_TRANSFER = "vat_transfer"
VAT_TRANSFER_BANK_PAIR = "vat_transfer_bank_pair"
VAT_NOT_TRANSFERRED = "vat_not_transferred"
TEMPLATES = {
	NO_FEE_ACCOUNT: "No fee account is set in the Reconciliation Settings.",
	NO_TRANSIT_ACCOUNT: "No transit account is set in the Reconciliation Settings.",
	SELECTION_EQUALS_AMOUNT: "The selected invoices add up to the amount.",
	UNALLOCATED_CREDIT: "{amount} stays with {party} as unallocated credit.",
	INVOICE_STAYS_OPEN: "{amount} of invoice {invoice} stays outstanding.",
	REMARK: "Bank reconciliation, bank transaction {bank_transaction}",
	ROW_STAYS_OPEN: "{amount} of the bank transaction stays open.",
	VOUCHER_STAYS_OPEN: "{amount} of {voucher} stays open for other bank transactions.",
	COUNTER_LEG: "The other leg of this transfer is bank transaction {bank_transaction}.",
	TOO_MANY_ROWS: (
		"{total} bank transactions are open in this date range; the list counts and shows the first {limit} by "
		"bank date. Narrow the date range to reach the others."
	),
	TOO_MANY_DISCOUNTS: (
		"More than {limit} open invoices match an amount less an early payment discount; the reason is given only "
		"for the first {limit}. Narrow the date range."
	),
	TOO_MANY_INVOICES: (
		"There are more than {limit} open invoices, so invoices may be missing among the candidates. "
		"Set an invoice pattern in the Reconciliation Settings or settle old invoices first."
	),
	TOO_MANY_VOUCHERS: (
		"There are more than {limit} uncleared payments and journal entries around this date, so some may be "
		"missing among the candidates. Reconcile the older ones first."
	),
	PROPOSALS_INCOMPLETE: (
		"The app that provides rule proposals could not answer for {count} bank transactions; they are shown "
		"without a proposal."
	),
	TOO_MANY_LEGS: "Only the latest {limit} entries on the transit account are checked for open legs.",
	PERIOD_OPEN: "The bank date {date} is in an open period.",
	ACCOUNTS_FROZEN: (
		"The accounts of {company} are frozen up to {date}. Ask a person who may post in frozen periods, "
		"or ask for the date to be moved."
	),
	BOOKS_CLOSED: (
		"The books of {company} are closed up to {date} by a period closing voucher. "
		"Nothing can be posted on {posting_date}."
	),
	ACCOUNTING_PERIOD_CLOSED: (
		"The accounting period {period} is closed for {doctype}. Nothing can be posted on {posting_date}; "
		"ask an Accounts Manager."
	),
	ROW_FREE: "The bank transaction is open for posting.",
	ROW_RECONCILED: "The bank transaction is already fully reconciled. Reload the list.",
	ROW_RESERVED: "Draft {voucher} reserves this bank transaction. Open the draft and submit or delete it.",
	ROW_HELD: "The bank transaction is on hold. Release it before posting.",
	ROW_DUPLICATE: (
		"The bank transaction may be a duplicate. Settle it as a duplicate or as not a duplicate first."
	),
	CURRENCY_MATCHES: "The bank transaction is in the currency of the company, {currency}.",
	FOREIGN_CURRENCY: (
		"The bank transaction is in {currency}, the company books in {company_currency}. "
		"The workbench posts only in the currency of the company."
	),
	DISCOUNT_SETTLES: "The amount settles the selected invoices with the early payment discount.",
	DISCOUNT_TAX_MONTH: "The tax on the early payment discount is corrected in {month} (§ 17 (1) sentence 8 UStG).",
	DISCOUNT_AFTER_PERIOD: "The early payment discount of invoice {invoice} ran until {date}; it is taken because you said the other party accepts it.",
	VAT_TRANSFER_CARRIED: "{voucher} carries the transfer of the output tax of the sales invoices it settles.",
	VAT_TRANSFER_MISSING: (
		"{voucher} settles invoice {invoice} but does not carry the transfer of its output tax from not yet due to "
		"due, which a company taxed on payments received books with each payment. Book the payment with the "
		"workbench, or correct the voucher, before you assign it."
	),
	VAT_TRANSFER_NO_PAIRS: (
		"{voucher} settles invoice {invoice}, whose output tax a company taxed on payments received transfers from "
		"not yet due to due with each payment, but the Reconciliation Settings have no VAT transfer accounts. Enter "
		"the VAT transfer accounts in the Reconciliation Settings, or let Propose VAT transfer accounts propose them, "
		"before you assign it."
	),
	VAT_TRANSFER_UNMERGED: (
		"{voucher} carries the transfer of the output tax, but ERPNext booked the counter lines of its rows on "
		"{account} as lines of their own, which the bank reconciliation adds to the payment, so the voucher would "
		"stay open for more than it moves. Tick Merge similar Account Heads in the Accounts Settings, then cancel the "
		"voucher and book it again before you assign it."
	),
	VAT_TRANSFER_DATE_DIFFERS: (
		"{voucher} carries the transfer of the output tax, but is dated {posting_date} and the bank transaction "
		"{bank_date}. The tax is due in the period in which the payment is received, and the workbench books the "
		"transfer on the bank date (§ 13 (1) no. 1 (b) UStG). Cancel the voucher and book it again on the bank date, "
		"or book the payment with the workbench, before you assign it."
	),
	VAT_TRANSFER_NO_BANK_DATE: (
		"{voucher} carries the transfer of the output tax, but is not reconciled with a bank transaction, or with bank "
		"transactions of different dates, so the day the payment was received, on which the transfer is booked, is "
		"not known. Book the payment with the workbench."
	),
	VAT_TRANSFER_REFUSED: (
		"{voucher} settles invoice {invoice} in a case for which the workbench books no transfer of output tax, so it "
		"takes no such voucher either. The preview of a payment of the invoice says why and what to do; a payment the "
		"workbench does not book is reconciled in ERPNext's Bank Reconciliation Tool."
	),
	VAT_TRANSFER_NO_INVOICE: (
		"{voucher} is a payment from a customer that settles no sales invoice. A company taxed on payments "
		"received owes the tax it contains, and without an invoice that tax is not settled, so the "
		"workbench does not assign it. Cancel it and pay the invoices with the workbench, or, if there is "
		"no invoice yet, settle its tax with your tax advisor and reconcile it in ERPNext's Bank "
		"Reconciliation Tool."
	),
	VAT_TRANSFER_UNALLOCATED: (
		"{voucher} settles invoice {invoice}, but its amount is more than the sales invoices it settles. "
		"The tax on an amount a customer pays beside its invoices is not settled for a company taxed on "
		"payments received, so the workbench does not assign it. Cancel it and pay all the invoices the "
		"amount is for with the workbench, or settle the tax of the rest with your tax advisor and "
		"reconcile it in ERPNext's Bank Reconciliation Tool."
	),
	VAT_TRANSFER_JOURNAL_CUSTOMER: (
		"{voucher} credits a customer on {account} without a sales invoice. A company taxed on payments "
		"received transfers the tax a customer's payment contains, which only a payment of sales invoices "
		"does, so the workbench does not assign it. Cancel it and pay the invoices with the workbench, or "
		"settle its tax with your tax advisor and reconcile it in ERPNext's Bank Reconciliation Tool."
	),
	VAT_TRANSFER_TAXATION_UNKNOWN: (
		"{voucher} settles invoice {invoice}, whose tax stands on an account of the VAT transfer accounts, but "
		"ERP-Germany records no tax regime of the company for {date}, so whether the voucher must transfer that tax is "
		"not known. Add the period to the Tax Regime of the company (tab Legal and Tax) before you assign it."
	),
	VAT_TRANSFER_APP_TOO_OLD: (
		"{voucher} settles invoice {invoice}, whose tax stands on an account of the VAT transfer accounts, but the "
		"installed ERP-Germany is older than the first release that gives the tax regime of the company and the tax a "
		"payment contains. Update ERP-Germany before you assign it."
	),
	VAT_TRANSFER_APP_FAILED: (
		"{voucher} settles invoice {invoice}, whose tax stands on an account of the VAT transfer accounts, but "
		"ERP-Germany could not give the tax regime of the company or the tax a payment contains. Try again, and check "
		"ERP-Germany if it happens again."
	),
	VAT_TRANSFER: (
		"{amount} of the tax of invoice {invoice} at {rate} % is due with this payment and is transferred from "
		"{not_due} to {due} (§ 13 (1) no. 1 (b) UStG)."
	),
	VAT_TRANSFER_BANK_PAIR: (
		"Each transfer of tax adds a debit and a credit of the same amount on {account}, which cancel out: "
		"ERPNext books the counter line of every tax row of a payment on its bank account."
	),
	VAT_NOT_TRANSFERRED: (
		"The settings mark the company as taxed on payments received, but the output tax this payment contains is not "
		"transferred from not yet due to due: Bankbote transfers it only with ERP-Germany, which records the tax "
		"regime of the company and computes the tax. If the invoices book their tax as not yet due, book the transfer "
		"yourself."
	),
}

TEXTS = tuple(
	dict.fromkeys(
		(
			*STATE_LABELS.values(),
			*GROUP_LABELS.values(),
			*KIND_LABELS.values(),
			NOT_KNOWN,
			NOT_UNIQUE,
			POSSIBLE_DUPLICATE,
			OUTSTANDING_AMOUNT,
			*TEMPLATES.values(),
			# The values of the parameter kind of the notes of ranking.explain, which the page translates too.
			*KINDS_OF_INVOICE.values(),
		)
	)
)

_FIELD_LABELS = {
	field["fieldname"]: field["label"]
	for field in bank_transaction_fields.FIELDS
	if field["fieldname"] in bank_transaction_fields.VALUE_FIELDS
}


@dataclass(frozen=True)
class FactView:
	"""A fact of the site: ``known`` false is "Not known", never an empty value."""

	known: bool
	value: str | None


@dataclass(frozen=True)
class SentenceView:
	"""A reason or note: a stable code, the English template the page translates, and the values to fill in."""

	code: str
	template: str
	params: dict[str, str]


@dataclass(frozen=True)
class FieldView:
	"""``kind`` is "amount" for a plain decimal the page formats, "date" for an ISO date, "text" otherwise."""

	fieldname: str
	label: str
	kind: str
	value: FactView


@dataclass(frozen=True)
class GroupView:
	code: str
	label: str
	count: int


@dataclass(frozen=True)
class RowView:
	name: str
	bank_account: str
	date: str
	direction: str
	amount: str
	unallocated: str
	allocated: str
	currency: str
	counterparty: FactView
	iban: FactView
	description: FactView
	reference: FactView
	transaction_id: FactView
	transaction_type: FactView
	suggested_party_type: FactView
	suggested_party: FactView
	suggested_party_label: FactView
	fields: list[FieldView]
	state: str
	state_label: str
	possible_duplicate: bool
	held: bool
	hold_note: str
	reserved_by: str
	reserved_doctype: str
	payment_service: bool
	service_fee: bool
	actions: list[str]
	group: str | None
	has_proposal: bool
	text_not_searched: bool
	icon: icons.IconView


@dataclass(frozen=True)
class ListView:
	"""``selected`` is the row view of the row the person has open, wherever it is, or None; a plain object so
	that a page that does not show it yet keeps its contract."""

	groups: list[GroupView]
	rows: list[RowView]
	notes: list[SentenceView]
	total: int
	selected: dict | None


@dataclass(frozen=True)
class CandidateView:
	rank: int
	unique: bool
	kind: str
	doctype: str
	name: str
	date: str
	posting_date: str
	invoice_date: str
	due_date: str
	opening: bool
	amount: str
	party_type: str
	party: str
	party_name: str
	party_label: str
	reasons: list[SentenceView]
	weak: bool
	closeness: int
	name_words: list[str]
	icon: icons.IconView
	attachments: list[dict]
	data: dict | None


@dataclass(frozen=True)
class KindView:
	code: str
	label: str
	available: bool
	suggested: bool
	reason: SentenceView | None


@dataclass(frozen=True)
class AttachmentView:
	"""A file of a document the page shows next to the row: ``kind`` "original" for a file attached to the
	document, "print" for its print as PDF, offered when it has none (``print_query``); ``size`` in bytes, None for
	a print. A print carries the key facts of its document (``document_facts``), amounts in ``currency``; an
	original carries none, because it shows them itself."""

	name: str
	file_name: str
	url: str
	mime_type: str
	size: int | None
	kind: str
	facts: list[FieldView]
	currency: str


@dataclass(frozen=True)
class VoucherView:
	"""A voucher reconciled with the row: what it gives the row, and whether the workbench created it.
	``attachments`` are attachment view models and ``data`` the data of the document (document_data), plain dicts
	so that a page that does not show them yet keeps working."""

	doctype: str
	name: str
	amount: str
	created_here: bool
	attachments: list[dict]
	data: dict | None


@dataclass(frozen=True)
class DetailView:
	row: RowView
	candidates: list[CandidateView]
	shown_count: int
	more_count: int
	not_unique: bool
	kinds: list[KindView]
	notes: list[SentenceView]
	vouchers: list[VoucherView]
	row_version: str
	group: str | None
	company: str


@dataclass(frozen=True)
class LineView:
	account: str
	debit: str
	credit: str
	party_type: str
	party: str
	party_label: str


@dataclass(frozen=True)
class AllocationView:
	doctype: str
	invoice: str
	outstanding: str
	allocated: str
	remainder: str


@dataclass(frozen=True)
class CheckView:
	"""A check of a preview: its name, whether it passed and the sentence of its outcome."""

	code: str
	passed: bool
	sentence: SentenceView


@dataclass(frozen=True)
class DiscountPartView:
	"""One group of lines of an invoice with the same taxes: the account of the net part, the tax accounts
	corrected, the rate, the part of the discount, its net part and its tax."""

	account: str
	tax_accounts: list[str]
	rate: str
	amount: str
	net: str
	tax: str


@dataclass(frozen=True)
class DiscountView:
	invoice: str
	amount: str
	until: str
	after_period: bool
	parts: list[DiscountPartView]


@dataclass(frozen=True)
class PreviewView:
	kind: str
	doctype: str
	voucher_name: str
	posting_date: str
	reference_no: str
	reference_date: str
	remark: SentenceView
	party_type: str
	party: str
	party_label: str
	lines: list[LineView]
	total_debit: str
	total_credit: str
	balanced: bool
	allocations: list[AllocationView]
	unallocated: str
	discounts: list[DiscountView]
	notes: list[SentenceView]
	user_remark: str
	checks: list[CheckView]
	preview_digest: str


@dataclass(frozen=True)
class BalanceView:
	currency: str
	balance: str


@dataclass(frozen=True)
class LegView:
	voucher: str
	bank_transaction: str
	bank_account: str
	date: str
	direction: str
	amount: str
	currency: str


@dataclass(frozen=True)
class TransitView:
	account: str
	balances: list[BalanceView]
	open_legs: list[LegView]
	notes: list[SentenceView]


MODELS = {
	"list": ListView,
	"group": GroupView,
	"row": RowView,
	"fact": FactView,
	"field": FieldView,
	"sentence": SentenceView,
	"candidate": CandidateView,
	"kind": KindView,
	"detail": DetailView,
	"preview": PreviewView,
	"line": LineView,
	"allocation": AllocationView,
	"check": CheckView,
	"transit": TransitView,
	"balance": BalanceView,
	"leg": LegView,
	"voucher": VoucherView,
	"discount": DiscountView,
	"discount_part": DiscountPartView,
	"attachment": AttachmentView,
	"icon": icons.IconView,
	"document_data": dd.DocumentData,
	"data_party": dd.PartyData,
	"data_adjustment": dd.AdjustmentData,
	"data_line": dd.LineData,
	"data_vat": dd.VatData,
	"data_totals": dd.TotalsData,
	"data_account": dd.AccountData,
	"data_debit": dd.DirectDebitData,
	"data_discount": dd.DiscountTermData,
	"data_payment": dd.PaymentData,
	"data_preceding": dd.PrecedingData,
	"data_difference": dd.DifferenceData,
}
# The keys of each view model, in order: the contract between this module and the page.
KEYS = {name: tuple(field.name for field in dataclasses.fields(model)) for name, model in MODELS.items()}


def _nested(model: type) -> dict[str, str]:
	names = {model: name for name, model in MODELS.items()}
	found = {}
	for field, hint in typing.get_type_hints(model).items():
		inner = typing.get_args(hint) if typing.get_origin(hint) in (list, types.UnionType) else (hint,)
		for candidate in inner:
			if candidate in names:
				found[field] = names[candidate]
	return found


# For each view model, its keys that hold another view model or a list of them, and which.
NESTED = {name: _nested(model) for name, model in MODELS.items()}


def _plain(view: object) -> dict:
	return dataclasses.asdict(view)


def fact(value: Known[str]) -> dict:
	return _plain(_fact(value))


def _fact(value: Known[str]) -> FactView:
	return FactView(True, value) if is_known(value) else FactView(False, None)


def placeholders(template: str) -> set[str]:
	return {name for _, name, _, _ in string.Formatter().parse(template) if name}


def _sentence(code: str, **params: str) -> SentenceView:
	if set(params) != placeholders(TEMPLATES[code]):
		raise ValueError(f"the parameters of {code} are those of its template")
	return SentenceView(code, TEMPLATES[code], params)


def note(code: str, **params: str) -> dict:
	"""A note of the list, the detail, a preview or the transit view."""
	return _plain(_sentence(code, **params))


def _reason(item: Reason) -> SentenceView:
	return SentenceView(item.code, item.template, dict(item.params))


def possible_duplicates(rows: Iterable[BankRow]) -> frozenset[str]:
	"""The rows that share a transaction_id with another row of the same bank account; ERPNext does not keep the
	field unique."""
	return duplicate_names((row.name, row.bank_account, row.transaction_id) for row in rows)


def duplicate_names(entries: Iterable[tuple[str, str, Known[str]]]) -> frozenset[str]:
	"""The same for (name, bank account, transaction_id) of rows, as a query of the site returns them."""
	entries = [(name, account, tid.strip()) for name, account, tid in entries if has_value(tid)]
	keys = Counter((account, tid) for _, account, tid in entries)
	return frozenset(name for name, account, tid in entries if keys[(account, tid)] > 1)


def row_state(row: BankRow, *, proposal: bool) -> str:
	"""The state of a row; where several apply, the first of: reconciled, held, reserved, proposal, partly, open."""
	if row.unallocated == 0:
		return RECONCILED
	if row.hold_note is not None:
		return HELD
	if row.reserved_by:
		return RESERVED
	if proposal:
		return PROPOSAL
	if row.allocated > 0:
		return PARTLY
	return OPEN


def row_group(state: str, *, has_candidates: bool) -> str | None:
	"""The group of the list a row in this state belongs to; a reconciled row is not listed."""
	if state == RECONCILED:
		return None
	if state == OPEN:
		return CANDIDATE_FOUND if has_candidates else NOTHING_FOUND
	return state


def actions(state: str, *, duplicate: bool) -> list[str]:
	if duplicate and state != RECONCILED:
		return list(DUPLICATE_ACTIONS)
	return list(ACTIONS[state])


def groups(codes: Iterable[str | None], *, with_proposals: bool) -> list[dict]:
	"""Every group with the number of rows in it, in the fixed order, also when it is empty."""
	shown = [code for code in GROUP_LABELS if with_proposals or code != PROPOSAL]
	counts = Counter(code for code in codes if code is not None)
	if not set(counts) <= set(shown):
		raise ValueError("a row is in a group the list does not show")
	return [_plain(GroupView(code, GROUP_LABELS[code], counts[code])) for code in shown]


def is_service_fee(row: BankRow, account: OwnBankAccount | None) -> bool:
	"""A fee row of a payment service: the connector gives its T-code the ending -fee."""
	return (
		account is not None
		and account.is_payment_service
		and has_value(row.transaction_type)
		and row.transaction_type.strip().lower().endswith("-fee")
	)


ORIGINAL_AMOUNT = "bankbote_original_amount"
ORIGINAL_CURRENCY = "bankbote_original_currency"
_AMOUNTS = frozenset(
	field["fieldname"] for field in bank_transaction_fields.FIELDS if field["fieldtype"] == "Currency"
)


def _fields(row: BankRow) -> list[FieldView]:
	"""Every field of the app's bank data; an amount without its original currency was not given, because its
	column holds 0 where nothing was delivered."""
	found = []
	for name, label in _FIELD_LABELS.items():
		value = row.field(name)
		if name == ORIGINAL_AMOUNT and is_known(value) and not has_value(row.field(ORIGINAL_CURRENCY)):
			value = ""
		found.append(FieldView(name, label, "amount" if name in _AMOUNTS else "text", _fact(value)))
	return found


def _row(
	row: BankRow,
	account: OwnBankAccount | None,
	*,
	proposal: bool,
	duplicate: bool,
	has_candidates: bool = False,
	lookups: icons.Lookups = icons.NO_LOOKUPS,
	text_not_searched: bool = False,
) -> RowView:
	state = row_state(row, proposal=proposal)
	iban = row.counterparty_iban
	if has_value(iban):
		iban = group_iban(iban)
	elif is_known(iban):
		iban = ""
	return RowView(
		name=row.name,
		bank_account=row.bank_account,
		date=row.date.isoformat(),
		direction=row.direction,
		amount=money.text(row.amount),
		unallocated=money.text(row.unallocated),
		allocated=money.text(row.allocated),
		currency=row.currency,
		counterparty=_fact(row.counterparty_name),
		iban=_fact(iban),
		description=_fact(row.description),
		reference=_fact(row.reference_number),
		transaction_id=_fact(row.transaction_id),
		transaction_type=_fact(row.transaction_type),
		suggested_party_type=_fact(row.party_type),
		suggested_party=_fact(row.party),
		suggested_party_label=_fact(
			party_names.of(lookups.party_names, row.party_type, row.party)
			if is_known(row.party)
			else row.party
		),
		fields=_fields(row),
		state=state,
		state_label=STATE_LABELS[state],
		possible_duplicate=duplicate,
		held=row.hold_note is not None,
		hold_note=row.hold_note or "",
		reserved_by=row.reserved_by,
		reserved_doctype=row.reserved_doctype,
		payment_service=account is not None and account.is_payment_service,
		service_fee=is_service_fee(row, account),
		actions=actions(state, duplicate=duplicate),
		group=row_group(state, has_candidates=has_candidates),
		has_proposal=proposal,
		text_not_searched=text_not_searched,
		icon=icons.row_icon(row, account, lookups, service_fee=is_service_fee(row, account)),
	)


def row_view(
	row: BankRow,
	*,
	account: OwnBankAccount | None,
	proposal: bool,
	duplicate: bool,
	has_candidates: bool = False,
	lookups: icons.Lookups = icons.NO_LOOKUPS,
	text_not_searched: bool = False,
) -> dict:
	"""A row as the list and the detail show it. ``suggested_party`` is the party ERPNext's own matching set; it is
	shown, never a reason. ``group`` is the group of the list the row is in (by its state and whether it has a
	strong candidate), ``has_proposal`` whether the provider has an open proposal for it, also when it is held or
	reserved and so in another group. ``text_not_searched`` says that a pattern of the settings could not search its
	text (ranking.text_not_searched), which the list marks. ``icon`` is the reference to what the page draws beside the counterparty
	(icons.py); ``lookups`` holds what its chain needs, read once for the whole page."""
	return _plain(
		_row(
			row,
			account,
			proposal=proposal,
			duplicate=duplicate,
			has_candidates=has_candidates,
			lookups=lookups,
			text_not_searched=text_not_searched,
		)
	)


def list_view(
	groups: list[dict],
	rows: list[dict],
	notes: Sequence[dict] = (),
	total: int = 0,
	selected: dict | None = None,
) -> dict:
	"""``total`` is the number of open rows that pass the filters, search included, also beyond what the list
	counted; ``selected`` the row view of the open row the person has selected, or None."""
	return {"groups": groups, "rows": rows, "notes": list(notes), "total": total, "selected": selected}


# The documents whose files the page shows, and how many of the files of one.
DOCUMENTS = frozenset({SALES_INVOICE, PURCHASE_INVOICE, PAYMENT_ENTRY, JOURNAL_ENTRY})
MAX_ATTACHMENTS = 5
PRINT_URL = "/api/method/frappe.utils.print_format.download_pdf"
# Frappe's generic format of every printable field, without letterhead, for the documents a site does not send
# out: a format a site sets as their default may be one for sending that refuses an ordinary document.
INTERNAL_PRINT = {"format": "Standard", "no_letterhead": 1}


def print_query(doctype: str, name: str) -> dict:
	"""The parameters of Frappe's ``download_pdf`` for the print of a document without a file: a Sales Invoice in
	the site's default format, as the customer received it; any other document in Frappe's generic format."""
	query = {"doctype": doctype, "name": name}
	return query if doctype == SALES_INVOICE else query | INTERNAL_PRINT


FIELD_KINDS = frozenset({"amount", "date", "text"})
# What a person compares with the bank row when no original is attached, field by field as ERPNext names it, with
# its label and kind. Frappe's generic print leaves out what ERPNext marks print_hide, on Purchase Invoice the
# supplier's invoice number and date and the posting date.
DOCUMENT_FACTS = {
	SALES_INVOICE: (
		("customer_name", "Customer", "text"),
		("posting_date", "Invoice date", "date"),
		("due_date", "Due date", "date"),
		("po_no", "Customer's purchase order", "text"),
		("grand_total", "Gross amount", "amount"),
		("outstanding_amount", "Outstanding amount", "amount"),
	),
	PURCHASE_INVOICE: (
		("supplier_name", "Supplier", "text"),
		("bill_no", "Supplier invoice number", "text"),
		("bill_date", "Invoice date", "date"),
		("posting_date", "Posting date", "date"),
		("due_date", "Due date", "date"),
		("grand_total", "Gross amount", "amount"),
		("outstanding_amount", "Outstanding amount", "amount"),
	),
	PAYMENT_ENTRY: (
		("party_name", "Party", "text"),
		("posting_date", "Posting date", "date"),
		("reference_no", "Reference", "text"),
		("reference_date", "Reference date", "date"),
		("paid_amount", "Amount", "amount"),
	),
	JOURNAL_ENTRY: (
		("posting_date", "Posting date", "date"),
		("cheque_no", "Reference", "text"),
		("cheque_date", "Reference date", "date"),
		("total_debit", "Total", "amount"),
		("user_remark", "Remark", "text"),
	),
}

TEXTS = tuple(
	dict.fromkeys(
		(*TEXTS, *(label for facts in DOCUMENT_FACTS.values() for _fieldname, label, _kind in facts))
	)
)


def _document_value(kind: str, value: object) -> str:
	if value is None or value == "":
		return ""
	if kind == "amount":
		return money.text(value)
	if kind == "date":
		return value.isoformat() if hasattr(value, "isoformat") else str(value)
	return str(value)


def document_facts(doctype: str, values: Mapping[str, object]) -> list[FieldView]:
	"""The key facts of a document from its fields as read: a field without a value is "not given", one that was
	not read "not known". Values are given whole."""
	return [
		FieldView(
			fieldname,
			label,
			kind,
			FactView(True, _document_value(kind, values[fieldname]))
			if fieldname in values
			else FactView(False, None),
		)
		for fieldname, label, kind in DOCUMENT_FACTS.get(doctype, ())
	]


def attachments(
	doctype: str,
	name: str,
	files: Sequence[tuple[str, str, str, int | None]],
	document: Mapping[str, object] | None = None,
) -> list[dict]:
	"""The attachments of a document from its files (name, file name, URL, size), newest first as given, at most
	MAX_ATTACHMENTS; without a file, the document's print as PDF through Frappe's download (``print_query``),
	which is not the original, with the key facts of ``document``, its fields as read, when given. None for a
	document of another type."""
	if doctype not in DOCUMENTS:
		return []
	if not files:
		query = urllib.parse.urlencode(print_query(doctype, name), quote_via=urllib.parse.quote)
		facts = document_facts(doctype, document) if document is not None else []
		currency = str((document or {}).get("currency") or "")
		return [
			_plain(
				AttachmentView(
					"",
					f"{name}.pdf",
					f"{PRINT_URL}?{query}",
					"application/pdf",
					None,
					"print",
					facts,
					currency,
				)
			)
		]
	return [
		_plain(
			AttachmentView(
				file,
				file_name,
				url,
				mimetypes.guess_type(file_name.lower())[0] or "application/octet-stream",
				size,
				"original",
				[],
				"",
			)
		)
		for file, file_name, url, size in files[:MAX_ATTACHMENTS]
	]


def _candidate(
	item: Ranked,
	files: Mapping | None = None,
	documents: Mapping | None = None,
	data: Mapping | None = None,
	lookups: icons.Lookups = icons.NO_LOOKUPS,
) -> CandidateView:
	candidate = item.candidate
	return CandidateView(
		rank=item.rank,
		unique=item.unique,
		kind=candidate.kind,
		doctype=candidate.doctype,
		name=candidate.name,
		date=candidate.date.isoformat(),
		posting_date=candidate.date.isoformat(),
		invoice_date=candidate.invoice_date.isoformat() if candidate.invoice_date else "",
		due_date=candidate.due_date.isoformat() if candidate.due_date else "",
		opening=candidate.opening,
		amount=money.text(candidate.amount),
		party_type=candidate.party_type,
		party=candidate.party,
		party_name=candidate.party_name,
		party_label=party_names.label(candidate.party, candidate.party_name),
		reasons=[_reason(reason) for reason in candidate.reasons],
		weak=item.weak,
		closeness=candidate.closeness,
		name_words=list(candidate.name_words),
		icon=icons.party_icon(candidate.party_type, candidate.party, candidate.party_name, lookups),
		attachments=attachments(
			candidate.doctype,
			candidate.name,
			(files or {}).get((candidate.doctype, candidate.name), []),
			(documents or {}).get((candidate.doctype, candidate.name)),
		),
		data=(data or {}).get((candidate.doctype, candidate.name)),
	)


def _kinds(
	row: BankRow, account: OwnBankAccount | None, settings: Settings, allowed: list[str]
) -> list[KindView]:
	if "post" not in allowed:
		return []
	kinds = []
	if row.direction == OUT:
		kinds.append(
			KindView(
				BANK_FEE,
				KIND_LABELS[BANK_FEE],
				bool(settings.fee_account),
				is_service_fee(row, account),
				None if settings.fee_account else _sentence(NO_FEE_ACCOUNT),
			)
		)
	kinds.append(
		KindView(
			TRANSFER_LEG,
			KIND_LABELS[TRANSFER_LEG],
			bool(settings.transit_account),
			False,
			None if settings.transit_account else _sentence(NO_TRANSIT_ACCOUNT),
		)
	)
	kinds.append(KindView(COUNTER_ACCOUNT, KIND_LABELS[COUNTER_ACCOUNT], True, False, None))
	kinds.append(KindView(DRAFT, KIND_LABELS[DRAFT], True, False, None))
	return kinds


# The detail shows its first SHOWN_CANDIDATES strong candidates at once (shown_count); the weak ones, which rank
# after every strong one, and the strong beyond these wait behind more_count, at most MORE_CANDIDATES of them in
# the answer.
SHOWN_CANDIDATES = 10
MORE_CANDIDATES = 50


def has_strong(ranked: Iterable[Ranked]) -> bool:
	"""Whether a row has a candidate with evidence of the document itself: what puts it in "Candidate found"."""
	return any(not item.weak for item in ranked)


def detail_view(
	row: BankRow,
	*,
	account: OwnBankAccount | None,
	ranked: Sequence[Ranked],
	notes: Iterable[Reason],
	settings: Settings,
	proposal: bool,
	duplicate: bool,
	row_version: str = "",
	vouchers: Iterable[tuple[str, str, object, bool]] = (),
	files: Mapping[tuple[str, str], Sequence[tuple[str, str, str, int | None]]] | None = None,
	documents: Mapping[tuple[str, str], Mapping[str, object]] | None = None,
	data: Mapping[tuple[str, str], dict] | None = None,
	lookups: icons.Lookups = icons.NO_LOOKUPS,
	company: str = "",
) -> dict:
	"""A row with its ranked candidates, the kinds of voucher that need no candidate, and its notes; ``company``
	is the company of the row, so a page opened on it by a link can switch to it.
	``row_version`` is the version of the row it was built from, which a posting must present again;
	``vouchers`` are (doctype, name, allocated amount, created here) of the vouchers reconciled with the row;
	``files`` the files of the documents by (doctype, name), newest first; ``documents`` the fields read of those
	without a file, for the facts of their print; ``data`` the data of the documents (document_data) by the same
	key; ``lookups`` what the icons of the row and of the parties of the candidates need."""
	strong = [item for item in ranked if not item.weak]
	notes = tuple(notes)
	view = _row(
		row,
		account,
		proposal=proposal,
		duplicate=duplicate,
		has_candidates=bool(strong),
		lookups=lookups,
		text_not_searched=any(note.code == TEXT_NOT_SEARCHED for note in notes),
	)
	ranked = [*strong, *(item for item in ranked if item.weak)]
	shown = min(len(strong), SHOWN_CANDIDATES)
	return _plain(
		DetailView(
			row=view,
			candidates=[
				_candidate(item, files, documents, data, lookups)
				for item in ranked[: shown + MORE_CANDIDATES]
			],
			shown_count=shown,
			more_count=len(ranked) - shown,
			not_unique=bool(strong) and not strong[0].unique,
			kinds=_kinds(row, account, settings, view.actions),
			notes=[_reason(item) for item in notes],
			vouchers=[
				VoucherView(
					doctype,
					name,
					money.text(amount),
					created_here,
					attachments(
						doctype,
						name,
						(files or {}).get((doctype, name), []),
						(documents or {}).get((doctype, name)),
					),
					(data or {}).get((doctype, name)),
				)
				for doctype, name, amount, created_here in vouchers
			],
			row_version=row_version,
			group=view.group,
			company=company,
		)
	)


def _line(
	names: Mapping[tuple[str, str], str],
	account: str,
	debit: Decimal,
	credit: Decimal,
	party_type: str = "",
	party: str = "",
) -> LineView:
	return LineView(
		account,
		money.text(debit),
		money.text(credit),
		party_type,
		party,
		party_names.of(names, party_type, party),
	)


def _preview(
	row: BankRow,
	*,
	kind: str,
	doctype: str,
	lines: list[tuple[str, Decimal, Decimal, str, str]],
	party_type: str = "",
	party: str = "",
	party_name: str = "",
	allocations: Sequence[AllocationView] = (),
	unallocated: Decimal = money.ZERO,
	discounts: Sequence[DiscountView] = (),
	notes: Sequence[SentenceView] = (),
	voucher: PostedVoucher | None = None,
	user_remark: str = "",
) -> dict:
	debit = money.total(line[1] for line in lines)
	credit = money.total(line[2] for line in lines)
	names = {(party_type, party): party_name} if party else {}
	return _plain(
		PreviewView(
			kind=kind,
			doctype=doctype,
			voucher_name=voucher.name if voucher else "",
			posting_date=(voucher.posting_date if voucher else row.date).isoformat(),
			reference_no=voucher.reference_no if voucher else row.name,
			reference_date=row.date.isoformat(),
			remark=_sentence(REMARK, bank_transaction=row.name),
			party_type=party_type,
			party=party,
			party_label=party_names.label(party, party_name),
			lines=[_line(names, *line) for line in lines],
			total_debit=money.text(debit),
			total_credit=money.text(credit),
			balanced=debit == credit,
			allocations=list(allocations),
			unallocated=money.text(unallocated),
			discounts=list(discounts),
			notes=list(notes),
			user_remark=user_remark.strip(),
			checks=[],
			preview_digest="",
		)
	)


def _discount(item: discount.Discount) -> DiscountView:
	return DiscountView(
		invoice=item.invoice.name,
		amount=money.text(item.amount),
		until=item.until.isoformat(),
		after_period=item.after_period,
		parts=[
			DiscountPartView(
				account=part.group.net_account,
				tax_accounts=[account for account, _ in part.group.taxes],
				rate=money.text(part.group.rate),
				amount=money.text(part.amount),
				net=money.text(part.net),
				tax=money.text(part.tax),
			)
			for part in item.parts
		],
	)


def payment_preview(
	row: BankRow,
	allocation: Allocation,
	bank_account: OwnBankAccount,
	*,
	discounts: Sequence[discount.Discount] = (),
	refusals: Sequence[discount.Refusal] = (),
	vat_transfers: Sequence[cash_accounting.VatTransfer] = (),
	vat_not_transferred: bool = False,
) -> dict:
	"""The Payment Entry of an allocation: bank against the party's account, the shares and what stays open. It
	is posted on the bank date with the row as its reference. With the discounts of a settlement (discount.py),
	the party's account is credited or debited with what the invoices are settled by, and the deduction lines
	book the discounts; the refusals say why an invoice that stays partly open gets none. With the transfers of
	output tax of a company taxed on payments received (cash_accounting.py), each pair is debited on its account
	not yet due and credited on its due account, and the bank account carries the counter line ERPNext books for
	each of these tax rows, not netted, since that is how the posted voucher is read back.
	``vat_not_transferred`` adds the sentence for a company marked as taxed on payments received without ERP-Germany
	(cash_accounting.not_transferred)."""
	if vat_transfers and row.direction != IN:
		raise ValueError("output tax is transferred with a payment received")
	amount = allocation.amount
	settled = amount + money.total(
		adjustment.amount for share in allocation.shares for adjustment in share.adjustments
	)
	bank = (bank_account.gl_account, amount, money.ZERO, "", "")
	party = (allocation.party_account, money.ZERO, settled, allocation.party_type, allocation.party)
	if row.direction == OUT:
		bank = (bank_account.gl_account, money.ZERO, amount, "", "")
		party = (allocation.party_account, settled, money.ZERO, allocation.party_type, allocation.party)
	lines = [bank, party] if row.direction == IN else [party, bank]
	lines += [
		(line.account, max(line.amount, money.ZERO), max(-line.amount, money.ZERO), "", "")
		for line in discount.deduction_lines(allocation, direction=row.direction, cost_center="")
	]
	lines += vat_transfer_lines(vat_transfers, bank_account.gl_account)
	lines.sort(key=lambda line: line[1] == 0)
	notes = []
	if allocation.unallocated > 0:
		notes.append(
			_sentence(
				UNALLOCATED_CREDIT,
				amount=money.text(allocation.unallocated),
				party=party_names.label(allocation.party, allocation.party_name),
			)
		)
	notes += [
		_sentence(INVOICE_STAYS_OPEN, amount=money.text(share.remainder), invoice=share.invoice.name)
		for share in allocation.shares
		if share.remainder > 0
	]
	if not notes:
		notes.append(_sentence(DISCOUNT_SETTLES if discounts else SELECTION_EQUALS_AMOUNT))
	notes += [SentenceView(refusal.code, refusal.template, dict(refusal.params)) for refusal in refusals]
	notes += [
		_sentence(DISCOUNT_AFTER_PERIOD, invoice=item.invoice.name, date=item.until.isoformat())
		for item in discounts
		if item.after_period
	]
	if discounts:
		notes.append(_sentence(DISCOUNT_TAX_MONTH, month=row.date.strftime("%m/%Y")))
	notes += [
		_sentence(
			VAT_TRANSFER,
			amount=money.text(transfer.amount),
			rate=transfer.description_params()["rate"],
			invoice=transfer.invoice,
			not_due=transfer.pair.not_due,
			due=transfer.pair.due,
		)
		for transfer in vat_transfers
	]
	if vat_transfers:
		notes.append(_sentence(VAT_TRANSFER_BANK_PAIR, account=bank_account.gl_account))
	if vat_not_transferred:
		notes.append(_sentence(VAT_NOT_TRANSFERRED))
	return _preview(
		row,
		kind=PAYMENT,
		doctype=PAYMENT_ENTRY,
		lines=lines,
		party_type=allocation.party_type,
		party=allocation.party,
		party_name=allocation.party_name,
		allocations=[
			AllocationView(
				share.invoice.doctype,
				share.invoice.name,
				money.text(share.invoice.outstanding),
				money.text(share.allocated),
				money.text(share.remainder),
			)
			for share in allocation.shares
		],
		unallocated=allocation.unallocated,
		discounts=[_discount(item) for item in discounts],
		notes=notes,
	)


def vat_transfer_lines(
	transfers: Sequence[cash_accounting.VatTransfer], bank: str
) -> list[tuple[str, Decimal, Decimal, str, str]]:
	"""The lines of the transfers of a payment received: per account of a pair one line, the transfers of all
	invoices added, in the order the accounts first appear, debit on the account not yet due and credit on the due
	account (a row that deducts debits its account, one that adds credits it); then on the bank account, per row,
	the counter line of the opposite side."""
	totals: dict[tuple[str, str], Decimal] = {}
	for transfer in transfers:
		for account, add_deduct, amount in transfer.rows():
			totals[account, add_deduct] = totals.get((account, add_deduct), money.ZERO) + amount
	lines = [_tax_row_line(account, add_deduct, amount) for (account, add_deduct), amount in totals.items()]
	counter = {cash_accounting.DEDUCT: cash_accounting.ADD, cash_accounting.ADD: cash_accounting.DEDUCT}
	lines += [
		_tax_row_line(bank, counter[add_deduct], amount)
		for transfer in transfers
		for _account, add_deduct, amount in transfer.rows()
	]
	return lines


def _tax_row_line(account: str, add_deduct: str, amount: Decimal) -> tuple[str, Decimal, Decimal, str, str]:
	if add_deduct == cash_accounting.DEDUCT:
		return (account, amount, money.ZERO, "", "")
	return (account, money.ZERO, amount, "", "")


def bank_entry_preview(
	row: BankRow,
	bank_account: OwnBankAccount,
	*,
	kind: str,
	counter_account: str,
	user_remark: str = "",
	counter_row: str = "",
) -> dict:
	"""A Journal Entry of the type Bank Entry over the unallocated amount: the bank against a counter account,
	which is the fee account for a bank fee and the transit account for a transfer leg. ``user_remark`` is what
	the person adds to the remark; ``counter_row`` names the other leg of a transfer when it is known."""
	if kind not in BANK_ENTRY_KINDS:
		raise ValueError("a bank entry is a bank fee, a transfer leg or a booking on a counter account")
	if not counter_account:
		raise ValueError("a bank entry needs a counter account")
	amount = row.unallocated
	bank = (bank_account.gl_account, amount, money.ZERO, "", "")
	counter = (counter_account, money.ZERO, amount, "", "")
	if row.direction == OUT:
		bank = (bank_account.gl_account, money.ZERO, amount, "", "")
		counter = (counter_account, amount, money.ZERO, "", "")
	return _preview(
		row,
		kind=kind,
		doctype=JOURNAL_ENTRY,
		lines=[bank, counter] if row.direction == IN else [counter, bank],
		notes=[_sentence(COUNTER_LEG, bank_transaction=counter_row)] if counter_row else [],
		user_remark=user_remark,
	)


def assignment_preview(row: BankRow, voucher: PostedVoucher, allocable: object) -> dict:
	"""Assigning a posted voucher to the row: nothing is posted, the voucher's amount still unallocated on the
	bank's ledger account (``allocable``) goes to the row, at most the row's unallocated amount, as ERPNext
	allocates it."""
	allocable = money.to_decimal(allocable)
	if allocable <= 0:
		raise ValueError("a voucher without an unallocated amount cannot be assigned")
	allocated = min(allocable, row.unallocated)
	notes = []
	if allocable > allocated:
		notes.append(
			_sentence(VOUCHER_STAYS_OPEN, amount=money.text(allocable - allocated), voucher=voucher.name)
		)
	if row.unallocated > allocated:
		notes.append(_sentence(ROW_STAYS_OPEN, amount=money.text(row.unallocated - allocated)))
	return _preview(
		row,
		kind=ASSIGN_VOUCHER,
		doctype=voucher.doctype,
		lines=[],
		party_type=voucher.party_type,
		party=voucher.party,
		party_name=voucher.party_name,
		allocations=[
			AllocationView(
				voucher.doctype,
				voucher.name,
				money.text(allocable),
				money.text(allocated),
				money.text(allocable - allocated),
			)
		],
		unallocated=row.unallocated - allocated,
		notes=notes,
		voucher=voucher,
	)


def check(name: str, code: str, **params: str) -> dict:
	"""A check of a preview with the outcome ``code``; it passed when the outcome is the first of its check."""
	if code not in CHECKS[name]:
		raise ValueError(f"{code} is not an outcome of the check {name}")
	return _plain(CheckView(name, code == CHECKS[name][0], _sentence(code, **params)))


_UNSIGNED = ("checks", "preview_digest")


def digest(preview: dict) -> str:
	"""The SHA-256 of the voucher a preview shows, without its checks: the same voucher, the same digest."""
	shown = {key: value for key, value in preview.items() if key not in _UNSIGNED}
	return hashlib.sha256(json.dumps(shown, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def shown(preview: dict, checks: Sequence[dict]) -> dict:
	"""The preview as the page shows it: with its checks and the digest a posting must present again."""
	return {**preview, "checks": list(checks), "preview_digest": digest(preview)}


def failed(preview: dict) -> list[dict]:
	return [item for item in preview["checks"] if not item["passed"]]


def transit_view(
	account: str, balances: Mapping[str, object], legs: Sequence[Leg], notes: Sequence[dict] = ()
) -> dict:
	"""The balance of the transit account per currency and the legs that are still open on it."""
	return {
		**_plain(
			TransitView(
				account=account,
				balances=[
					BalanceView(currency, money.text(balances[currency])) for currency in sorted(balances)
				],
				open_legs=[
					LegView(
						leg.voucher,
						leg.bank_transaction,
						leg.bank_account,
						leg.date.isoformat(),
						leg.direction,
						money.text(leg.amount),
						leg.currency,
					)
					for leg in legs
				],
				notes=[],
			)
		),
		"notes": list(notes),
	}
