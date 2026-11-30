"""Candidates for a bank row, their reasons and their fixed ranking, without Frappe (docs/reconciliation-matching.md).

A candidate appears only with a reason, and every reason is a fact that can be checked: a number or reference in
the text as whole tokens, an exact amount, the exact IBAN of a party, a date. There is no score and no fuzzy
comparison of names. The ranking compares the reasons tier by tier; candidates with the same reasons share their
rank and are "not unique"."""

import re
import string
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace
from datetime import date
from decimal import Decimal

from bankbote.reconciliation import discount, money
from bankbote.reconciliation.facts import (
	SALES_INVOICE,
	BankRow,
	OpenInvoice,
	PartyBankAccount,
	PostedVoucher,
	Settings,
	group_iban,
	has_value,
	normalise_iban,
)

VOUCHER_NAMES_ROW = "voucher_names_row"
INVOICE_NUMBER_IN_TEXT = "invoice_number_in_text"
REFERENCE_MATCHES = "reference_matches"
SERVICE_REFERENCE_IN_TEXT = "service_reference_in_text"
OWN_ACCOUNT_IBAN = "own_account_iban"
AMOUNT_EQUALS_OUTSTANDING = "amount_equals_outstanding"
AMOUNT_EQUALS_DOCUMENT = "amount_equals_document"
AMOUNT_EQUALS_DISCOUNTED = "amount_equals_discounted"
PARTY_IBAN = "party_iban"
WITHIN_PAYMENT_TERMS = "within_payment_terms"
WITHIN_TRANSFER_WINDOW = "within_transfer_window"
COUNTERPART_MISSING = "counterpart_missing"
IBAN_OF_SEVERAL_PARTIES = "iban_of_several_parties"

# English sentence templates; the desk translates the template and then fills in the parameters.
TEMPLATES = {
	VOUCHER_NAMES_ROW: "{voucher} names this bank transaction as its reference.",
	INVOICE_NUMBER_IN_TEXT: "Invoice number {number} is in the description or reference.",
	REFERENCE_MATCHES: "The reference {reference} is the reference of {voucher}.",
	SERVICE_REFERENCE_IN_TEXT: "The bank reference {reference} of {service_transaction} is in the description of {bank_transaction}.",
	OWN_ACCOUNT_IBAN: "The counterparty IBAN {iban} is the own bank account {bank_account}.",
	AMOUNT_EQUALS_OUTSTANDING: "The amount equals the outstanding amount of {amount}.",
	AMOUNT_EQUALS_DOCUMENT: "The amount equals the amount of {document}.",
	AMOUNT_EQUALS_DISCOUNTED: "The amount equals the outstanding amount less the early payment discount until {date}.",
	PARTY_IBAN: "The IBAN is a bank account of {party}.",
	WITHIN_PAYMENT_TERMS: "The bank date is on or before the due date {due_date}.",
	WITHIN_TRANSFER_WINDOW: "The two dates are {days} days apart, within the window of {window} days.",
	COUNTERPART_MISSING: "The counterpart of this transfer is missing: no transaction with a matching bank reference was found.",
	IBAN_OF_SEVERAL_PARTIES: "The IBAN {iban} is recorded for several parties ({parties}), so it points to none of them.",
}
TEXTS = tuple(TEMPLATES.values())

# The tier of each reason of a candidate, in the order of the ranking: (1) a voucher names the row, (2) a number
# or reference in the text, or the own account by its IBAN, (3) the exact amount, also less an early payment
# discount the invoice allows on the bank date, (4) the IBAN of the party, (5)
# the date. A reason of tier 5 only supports: alone, it does not make a candidate.
TIERS = {
	VOUCHER_NAMES_ROW: 1,
	INVOICE_NUMBER_IN_TEXT: 2,
	REFERENCE_MATCHES: 2,
	SERVICE_REFERENCE_IN_TEXT: 2,
	OWN_ACCOUNT_IBAN: 2,
	AMOUNT_EQUALS_OUTSTANDING: 3,
	AMOUNT_EQUALS_DOCUMENT: 3,
	AMOUNT_EQUALS_DISCOUNTED: 3,
	PARTY_IBAN: 4,
	WITHIN_PAYMENT_TERMS: 5,
	WITHIN_TRANSFER_WINDOW: 5,
}
_SUPPORTING = 5
# A reason of a tier up to this one is evidence of the document itself: the row names it, its number or reference
# is in the text, or its amount is the row's. A candidate with only the party's IBAN and a date is weak.
_STRONG = 3
# An invoice dated after the bank row is a candidate only this many days after it: a payment made before the
# invoice was written. A later invoice of the same amount is the next one of a recurring bill.
LATER_INVOICE_DAYS = 31

INVOICE = "invoice"
VOUCHER = "voucher"
TRANSFER_LEG = "transfer_leg"
SERVICE_PAIR = "service_pair"

_TOKEN = re.compile(r"[^\W_]+")


def _placeholders(template: str) -> set[str]:
	return {name for _, name, _, _ in string.Formatter().parse(template) if name}


@dataclass(frozen=True)
class Reason:
	"""A reason as a stable code and its parameters; the sentence is TEMPLATES[code]."""

	code: str
	params: tuple[tuple[str, str], ...]

	@property
	def template(self) -> str:
		return TEMPLATES[self.code]

	@property
	def tier(self) -> int | None:
		return TIERS.get(self.code)

	def as_dict(self) -> dict:
		return {"code": self.code, "template": self.template, "params": dict(self.params)}


def reason(code: str, **params: str) -> Reason:
	if set(params) != _placeholders(TEMPLATES[code]):
		raise ValueError(f"the parameters of {code} are those of its template")
	return Reason(code, tuple(params.items()))


@dataclass(frozen=True)
class Candidate:
	"""``closeness`` is how many days the document lies from the bank row (see closeness), ``later`` that an
	invoice is dated after the bank row, ``gap`` how far its amount is from the row's unallocated amount; they
	order candidates of the same evidence and are no reason.

	A document that may settle the row: an open invoice, a posted voucher, or another bank row (a transfer leg
	or the row of a payment service). ``amount`` is the outstanding amount of an invoice and the amount of
	anything else."""

	kind: str
	doctype: str
	name: str
	date: date
	amount: Decimal
	reasons: tuple[Reason, ...]
	party_type: str = ""
	party: str = ""
	party_name: str = ""
	closeness: int = 0
	later: bool = False
	gap: Decimal = Decimal(0)

	@property
	def key(self) -> tuple[bool, ...]:
		"""For each tier, whether the candidate has a reason of it."""
		tiers = {item.tier for item in self.reasons}
		return tuple(tier in tiers for tier in range(1, _SUPPORTING + 1))

	@property
	def strong(self) -> bool:
		"""Whether a reason is evidence of the document itself, not only of its party and its date."""
		return any(item.tier is not None and item.tier <= _STRONG for item in self.reasons)


@dataclass(frozen=True)
class Ranked:
	candidate: Candidate
	rank: int
	unique: bool

	@property
	def weak(self) -> bool:
		return not self.candidate.strong


def tokens(text: str) -> tuple[str, ...]:
	"""The runs of letters and digits of a text, in lower case."""
	return tuple(token.casefold() for token in _TOKEN.findall(text))


def contains(texts: Iterable[str], needle: str) -> bool:
	"""Whether the tokens of the needle appear, in order and next to each other, as whole tokens of one text."""
	wanted = tokens(needle)
	if not wanted:
		return False
	size = len(wanted)
	for text in texts:
		found = tokens(text)
		if any(found[start : start + size] == wanted for start in range(len(found) - size + 1)):
			return True
	return False


def invoice_number(invoice: OpenInvoice, settings: Settings) -> str | None:
	"""The number a payer writes: the name of a Sales Invoice, the supplier's bill_no of a Purchase Invoice. With a
	pattern in the settings, only a number that matches it completely."""
	if invoice.doctype == SALES_INVOICE:
		number, pattern = invoice.name, settings.sales_invoice_pattern
	else:
		if not has_value(invoice.bill_no):
			return None
		number, pattern = invoice.bill_no.strip(), settings.purchase_invoice_pattern
	if pattern and not re.fullmatch(pattern, number):
		return None
	return number


def _accounts_of_iban(row: BankRow, parties: Iterable[PartyBankAccount]) -> tuple[PartyBankAccount, ...]:
	if not has_value(row.counterparty_iban):
		return ()
	iban = normalise_iban(row.counterparty_iban)
	return tuple(account for account in parties if normalise_iban(account.iban) == iban)


def _several(accounts: Sequence[PartyBankAccount]) -> bool:
	return len({(account.party_type, account.party) for account in accounts}) > 1


def parties_of_iban(row: BankRow, parties: Iterable[PartyBankAccount]) -> tuple[PartyBankAccount, ...]:
	"""The bank accounts of the one party whose IBAN is exactly the counterparty IBAN of the row; none when the IBAN
	is recorded for several parties, because then it is evidence for none of them."""
	accounts = _accounts_of_iban(row, parties)
	return () if _several(accounts) else accounts


def notes(row: BankRow, parties: Iterable[PartyBankAccount]) -> tuple[Reason, ...]:
	"""A note when the counterparty IBAN of the row is recorded for several parties."""
	accounts = _accounts_of_iban(row, parties)
	if not _several(accounts):
		return ()
	named = dict.fromkeys(f"{account.party_name} ({account.party})" for account in accounts)
	return (
		reason(
			IBAN_OF_SEVERAL_PARTIES,
			iban=group_iban(normalise_iban(row.counterparty_iban)),
			parties=", ".join(named),
		),
	)


def _party_reasons(party_type: str, party: str, accounts: Sequence[PartyBankAccount]) -> list[Reason]:
	return [
		reason(PARTY_IBAN, party=f"{account.party_name} ({account.party})")
		for account in accounts
		if (account.party_type, account.party) == (party_type, party)
	][:1]


def invoice_closeness(invoice: OpenInvoice, bank_date: date) -> int:
	"""Days between the bank date and the time an invoice is usually paid: 0 from its posting date to its due date
	(its posting date alone without one), otherwise the days to the nearer of the two. Both together predict
	better than either: a payment falls between the invoice and its due date, an early one near the invoice, a
	late one past the due date."""
	if bank_date < invoice.posting_date:
		return (invoice.posting_date - bank_date).days
	end = max(invoice.due_date or invoice.posting_date, invoice.posting_date)
	return max((bank_date - end).days, 0)


def _placed(candidate: Candidate, row: BankRow) -> Candidate:
	"""A candidate of transfers.py or a voucher with its distance in days and in amount from the row."""
	return replace(
		candidate,
		closeness=abs((candidate.date - row.date).days),
		gap=abs(candidate.amount - row.unallocated),
	)


def invoice_candidates(
	row: BankRow, invoices: Iterable[OpenInvoice], parties: Iterable[PartyBankAccount], settings: Settings
) -> tuple[Candidate, ...]:
	"""Open invoices of the row's direction and currency, each with the reasons it has."""
	accounts = parties_of_iban(row, parties)
	found = []
	for invoice in invoices:
		if invoice.direction != row.direction or invoice.currency != row.currency or invoice.outstanding <= 0:
			continue
		if (invoice.posting_date - row.date).days > LATER_INVOICE_DAYS:
			continue
		reasons = []
		number = invoice_number(invoice, settings)
		if number is not None and contains(row.texts, number):
			reasons.append(reason(INVOICE_NUMBER_IN_TEXT, number=number))
		if invoice.outstanding == row.unallocated:
			reasons.append(reason(AMOUNT_EQUALS_OUTSTANDING, amount=money.text(invoice.outstanding)))
		offer = discount.offer(invoice, row.date, settings)
		if isinstance(offer, discount.Offer) and invoice.outstanding - offer.amount == row.unallocated:
			reasons.append(reason(AMOUNT_EQUALS_DISCOUNTED, date=offer.until.isoformat()))
		reasons += _party_reasons(invoice.party_type, invoice.party, accounts)
		if invoice.due_date is not None and row.date <= invoice.due_date:
			reasons.append(reason(WITHIN_PAYMENT_TERMS, due_date=invoice.due_date.isoformat()))
		found.append(
			Candidate(
				kind=INVOICE,
				doctype=invoice.doctype,
				name=invoice.name,
				date=invoice.posting_date,
				amount=invoice.outstanding,
				reasons=tuple(reasons),
				party_type=invoice.party_type,
				party=invoice.party,
				party_name=invoice.party_name,
				closeness=invoice_closeness(invoice, row.date),
				later=invoice.posting_date > row.date,
				gap=abs(invoice.outstanding - row.unallocated),
			)
		)
	return tuple(candidate for candidate in found if _qualifies(candidate))


def voucher_candidates(
	row: BankRow, vouchers: Iterable[PostedVoucher], parties: Iterable[PartyBankAccount]
) -> tuple[Candidate, ...]:
	"""Posted, uncleared vouchers of the row's direction and currency, each with the reasons it has."""
	accounts = parties_of_iban(row, parties)
	reference = row.reference_number.strip() if has_value(row.reference_number) else None
	found = []
	for voucher in vouchers:
		if voucher.direction != row.direction or voucher.currency != row.currency:
			continue
		reasons = []
		if voucher.reference_no.strip() == row.name:
			reasons.append(reason(VOUCHER_NAMES_ROW, voucher=voucher.name))
		if reference is not None and voucher.reference_no.strip() == reference:
			reasons.append(reason(REFERENCE_MATCHES, reference=reference, voucher=voucher.name))
		if voucher.amount == row.unallocated:
			reasons.append(reason(AMOUNT_EQUALS_DOCUMENT, document=voucher.name))
		if voucher.party:
			reasons += _party_reasons(voucher.party_type, voucher.party, accounts)
		found.append(
			Candidate(
				kind=VOUCHER,
				doctype=voucher.doctype,
				name=voucher.name,
				date=voucher.posting_date,
				amount=voucher.amount,
				reasons=tuple(reasons),
				party_type=voucher.party_type,
				party=voucher.party,
				party_name=voucher.party_name,
			)
		)
	return tuple(candidate for candidate in found if _qualifies(candidate))


def _qualifies(candidate: Candidate) -> bool:
	return any(item.tier is not None and item.tier < _SUPPORTING for item in candidate.reasons)


def rank(candidates: Iterable[Candidate]) -> tuple[Ranked, ...]:
	"""The candidates with a reason in the fixed order: tier by tier; within the same reasons an invoice dated
	after the bank row last, then the closest in time, the closest amount, and the document type and name.
	Candidates with the same reasons share a rank and are not unique."""
	qualified = sorted(
		(candidate for candidate in candidates if _qualifies(candidate)),
		key=lambda candidate: (
			tuple(not has for has in candidate.key),
			candidate.later,
			candidate.closeness,
			candidate.gap,
			candidate.doctype,
			candidate.name,
		),
	)
	shared = Counter(candidate.key for candidate in qualified)
	ranks = {key: position for position, key in enumerate(dict.fromkeys(c.key for c in qualified), start=1)}
	return tuple(
		Ranked(candidate, ranks[candidate.key], shared[candidate.key] == 1) for candidate in qualified
	)


class InvoiceIndex:
	"""The open invoices of a request, looked up by what can make one a candidate: its number by the number's first
	token, its outstanding amount, its party, or an early payment discount it may allow. A list ranks each row
	against the few invoices the index gives instead of all of them; the result is the same."""

	def __init__(self, invoices: Iterable[OpenInvoice], settings: Settings):
		self.invoices = tuple(invoices)
		self.numbers: dict[str, list[tuple[tuple[str, ...], int]]] = {}
		self.amounts: dict[Decimal, list[int]] = {}
		self.parties: dict[tuple[str, str], list[int]] = {}
		self.discounted: list[int] = []
		for position, invoice in enumerate(self.invoices):
			number = invoice_number(invoice, settings)
			wanted = tokens(number) if number is not None else ()
			if wanted:
				self.numbers.setdefault(wanted[0], []).append((wanted, position))
			self.amounts.setdefault(invoice.outstanding, []).append(position)
			self.parties.setdefault((invoice.party_type, invoice.party), []).append(position)
			if invoice.details is not None:
				self.discounted.append(position)

	def pool(self, row: BankRow, accounts: Sequence[PartyBankAccount]) -> list[OpenInvoice]:
		"""The invoices that can be a candidate of the row, in their order."""
		found = set(self.amounts.get(row.unallocated, ())) | set(self.discounted)
		for text in row.texts:
			split = tokens(text)
			for start, token in enumerate(split):
				for wanted, position in self.numbers.get(token, ()):
					if split[start : start + len(wanted)] == wanted:
						found.add(position)
		for account in accounts:
			found |= set(self.parties.get((account.party_type, account.party), ()))
		return [self.invoices[position] for position in sorted(found)]


def candidates(
	row: BankRow,
	*,
	invoices: Iterable[OpenInvoice] | InvoiceIndex,
	vouchers: Iterable[PostedVoucher],
	parties: Iterable[PartyBankAccount],
	settings: Settings,
	others: Iterable[Candidate] = (),
	strong_only: bool = False,
) -> tuple[Ranked, ...]:
	"""All candidates of a row ranked together: invoices, vouchers and the transfer candidates of transfers.py.
	``invoices`` may be an InvoiceIndex of them; with ``strong_only`` only the strong candidates come back, and
	the index is not asked for the invoices only the party's IBAN would bring."""
	parties = tuple(parties)
	if isinstance(invoices, InvoiceIndex):
		invoices = invoices.pool(row, () if strong_only else parties_of_iban(row, parties))
	if strong_only:
		return tuple(
			item
			for item in candidates(
				row, invoices=invoices, vouchers=vouchers, parties=parties, settings=settings, others=others
			)
			if not item.weak
		)
	return rank(
		(
			*invoice_candidates(row, invoices, parties, settings),
			*(_placed(candidate, row) for candidate in voucher_candidates(row, vouchers, parties)),
			*(_placed(candidate, row) for candidate in others),
		)
	)
