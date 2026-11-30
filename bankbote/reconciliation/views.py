"""The view models of the reconciliation page, without Frappe (docs/reconciliation-matching.md, "View models").

The page renders them and decides nothing: which group a row is in, its state and the actions it allows, the
ranked candidates with their reasons, the kinds of voucher that need no candidate, a possible duplicate, and the
preview of a voucher as debit and credit lines. Every view model is a dataclass turned into a plain dict that
json.dumps accepts; KEYS lists the keys of each, for a contract test against the page. Dates are ISO texts and
amounts plain decimal texts (money.text); a fact the site does not have is {"known": false, "value": null}."""

import dataclasses
import types
import typing
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from decimal import Decimal

from bankbote import bank_transaction_fields
from bankbote.reconciliation import money
from bankbote.reconciliation.allocation import Allocation
from bankbote.reconciliation.facts import (
	IN,
	JOURNAL_ENTRY,
	OUT,
	PAYMENT_ENTRY,
	BankRow,
	Known,
	OwnBankAccount,
	Settings,
	has_value,
	is_known,
	mask_iban,
)
from bankbote.reconciliation.ranking import Ranked, Reason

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
TEMPLATES = {
	NO_FEE_ACCOUNT: "No fee account is set in the Reconciliation Settings.",
	NO_TRANSIT_ACCOUNT: "No transit account is set in the Reconciliation Settings.",
	SELECTION_EQUALS_AMOUNT: "The selected invoices add up to the amount.",
	UNALLOCATED_CREDIT: "{amount} stays with {party} as unallocated credit.",
	INVOICE_STAYS_OPEN: "{amount} of invoice {invoice} stays outstanding.",
	REMARK: "Bank reconciliation, bank transaction {bank_transaction}",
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
	fieldname: str
	label: str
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
	fields: list[FieldView]
	state: str
	state_label: str
	possible_duplicate: bool
	held: bool
	hold_note: str
	reserved_by: str
	payment_service: bool
	service_fee: bool
	actions: list[str]


@dataclass(frozen=True)
class ListView:
	groups: list[GroupView]
	rows: list[RowView]


@dataclass(frozen=True)
class CandidateView:
	rank: int
	unique: bool
	kind: str
	doctype: str
	name: str
	date: str
	amount: str
	party_type: str
	party: str
	party_name: str
	reasons: list[SentenceView]


@dataclass(frozen=True)
class KindView:
	code: str
	label: str
	available: bool
	suggested: bool
	reason: SentenceView | None


@dataclass(frozen=True)
class DetailView:
	row: RowView
	candidates: list[CandidateView]
	not_unique: bool
	kinds: list[KindView]
	notes: list[SentenceView]


@dataclass(frozen=True)
class LineView:
	account: str
	debit: str
	credit: str
	party_type: str
	party: str


@dataclass(frozen=True)
class AllocationView:
	doctype: str
	invoice: str
	outstanding: str
	allocated: str
	remainder: str


@dataclass(frozen=True)
class PreviewView:
	kind: str
	doctype: str
	posting_date: str
	reference_no: str
	reference_date: str
	remark: SentenceView
	party_type: str
	party: str
	lines: list[LineView]
	total_debit: str
	total_credit: str
	balanced: bool
	allocations: list[AllocationView]
	unallocated: str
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


def _sentence(code: str, **params: str) -> SentenceView:
	return SentenceView(code, TEMPLATES[code], params)


def _reason(item: Reason) -> SentenceView:
	return SentenceView(item.code, item.template, dict(item.params))


def possible_duplicates(rows: Iterable[BankRow]) -> frozenset[str]:
	"""The rows that share a transaction_id with another row of the same bank account; ERPNext does not keep the
	field unique."""
	rows = tuple(rows)
	keys = Counter(
		(row.bank_account, row.transaction_id.strip()) for row in rows if has_value(row.transaction_id)
	)
	return frozenset(
		row.name
		for row in rows
		if has_value(row.transaction_id) and keys[(row.bank_account, row.transaction_id.strip())] > 1
	)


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


def _row(row: BankRow, account: OwnBankAccount | None, *, proposal: bool, duplicate: bool) -> RowView:
	state = row_state(row, proposal=proposal)
	iban = row.counterparty_iban
	if has_value(iban):
		iban = mask_iban(iban)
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
		fields=[FieldView(name, label, _fact(row.field(name))) for name, label in _FIELD_LABELS.items()],
		state=state,
		state_label=STATE_LABELS[state],
		possible_duplicate=duplicate,
		held=row.hold_note is not None,
		hold_note=row.hold_note or "",
		reserved_by=row.reserved_by,
		payment_service=account is not None and account.is_payment_service,
		service_fee=is_service_fee(row, account),
		actions=actions(state, duplicate=duplicate),
	)


def row_view(row: BankRow, *, account: OwnBankAccount | None, proposal: bool, duplicate: bool) -> dict:
	"""A row as the list and the detail show it. ``suggested_party`` is the party ERPNext's own matching set; it is
	shown, never a reason."""
	return _plain(_row(row, account, proposal=proposal, duplicate=duplicate))


def list_view(groups: list[dict], rows: list[dict]) -> dict:
	return {"groups": groups, "rows": rows}


def _candidate(item: Ranked) -> CandidateView:
	candidate = item.candidate
	return CandidateView(
		rank=item.rank,
		unique=item.unique,
		kind=candidate.kind,
		doctype=candidate.doctype,
		name=candidate.name,
		date=candidate.date.isoformat(),
		amount=money.text(candidate.amount),
		party_type=candidate.party_type,
		party=candidate.party,
		party_name=candidate.party_name,
		reasons=[_reason(reason) for reason in candidate.reasons],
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


def detail_view(
	row: BankRow,
	*,
	account: OwnBankAccount | None,
	ranked: Sequence[Ranked],
	notes: Iterable[Reason],
	settings: Settings,
	proposal: bool,
	duplicate: bool,
) -> dict:
	"""A row with its ranked candidates, the kinds of voucher that need no candidate, and its notes."""
	view = _row(row, account, proposal=proposal, duplicate=duplicate)
	return _plain(
		DetailView(
			row=view,
			candidates=[_candidate(item) for item in ranked],
			not_unique=bool(ranked) and not ranked[0].unique,
			kinds=_kinds(row, account, settings, view.actions),
			notes=[_reason(note) for note in notes],
		)
	)


def _line(account: str, debit: Decimal, credit: Decimal, party_type: str = "", party: str = "") -> LineView:
	return LineView(account, money.text(debit), money.text(credit), party_type, party)


def _preview(
	row: BankRow,
	*,
	kind: str,
	doctype: str,
	lines: list[tuple[str, Decimal, Decimal, str, str]],
	party_type: str = "",
	party: str = "",
	allocations: Sequence[AllocationView] = (),
	unallocated: Decimal = money.ZERO,
	notes: Sequence[SentenceView] = (),
) -> dict:
	debit = money.total(line[1] for line in lines)
	credit = money.total(line[2] for line in lines)
	return _plain(
		PreviewView(
			kind=kind,
			doctype=doctype,
			posting_date=row.date.isoformat(),
			reference_no=row.name,
			reference_date=row.date.isoformat(),
			remark=_sentence(REMARK, bank_transaction=row.name),
			party_type=party_type,
			party=party,
			lines=[_line(*line) for line in lines],
			total_debit=money.text(debit),
			total_credit=money.text(credit),
			balanced=debit == credit,
			allocations=list(allocations),
			unallocated=money.text(unallocated),
			notes=list(notes),
		)
	)


def payment_preview(row: BankRow, allocation: Allocation, bank_account: OwnBankAccount) -> dict:
	"""The Payment Entry of an allocation: bank against the party's account, the shares and what stays open. It
	is posted on the bank date with the row as its reference."""
	amount = allocation.amount
	bank = (bank_account.gl_account, amount, money.ZERO, "", "")
	party = (allocation.party_account, money.ZERO, amount, allocation.party_type, allocation.party)
	if row.direction == OUT:
		bank = (bank_account.gl_account, money.ZERO, amount, "", "")
		party = (allocation.party_account, amount, money.ZERO, allocation.party_type, allocation.party)
	lines = [bank, party] if row.direction == IN else [party, bank]
	notes = []
	if allocation.unallocated > 0:
		notes.append(
			_sentence(
				UNALLOCATED_CREDIT,
				amount=money.text(allocation.unallocated),
				party=f"{allocation.party_name} ({allocation.party})",
			)
		)
	notes += [
		_sentence(INVOICE_STAYS_OPEN, amount=money.text(share.remainder), invoice=share.invoice.name)
		for share in allocation.shares
		if share.remainder > 0
	]
	if not notes:
		notes.append(_sentence(SELECTION_EQUALS_AMOUNT))
	return _preview(
		row,
		kind=PAYMENT,
		doctype=PAYMENT_ENTRY,
		lines=lines,
		party_type=allocation.party_type,
		party=allocation.party,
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
		notes=notes,
	)


def bank_entry_preview(
	row: BankRow, bank_account: OwnBankAccount, *, kind: str, counter_account: str
) -> dict:
	"""A Journal Entry of the type Bank Entry over the unallocated amount: the bank against a counter account,
	which is the fee account for a bank fee and the transit account for a transfer leg."""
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
	)
