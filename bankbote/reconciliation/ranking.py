"""Candidates for a bank row, their reasons and their fixed ranking, without Frappe (docs/reconciliation-matching.md).

A candidate appears only with a reason, and every reason is a fact that can be checked: a number or reference in
the text as whole tokens, an exact amount, the exact IBAN of a party, a date. There is no score and no fuzzy
comparison of names. The ranking compares the reasons tier by tier; candidates with the same reasons share their
rank and are "not unique"."""

import re
import string
import unicodedata
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date
from decimal import Decimal
from itertools import pairwise

from bankbote.reconciliation import discount, money, party_names, safe_pattern
from bankbote.reconciliation.facts import (
	IN,
	OUT,
	SALES_INVOICE,
	BankRow,
	OpenInvoice,
	PartyBankAccount,
	PartyNames,
	PostedVoucher,
	Settings,
	Taxation,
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
AMOUNT_EQUALS_DISCOUNTED_AFTER_PERIOD = "amount_equals_discounted_after_period"
DISCOUNT_NOT_BOOKED_CASH_ACCOUNTING = "discount_not_booked_cash_accounting"
DISCOUNT_NOT_BOOKED_TAXATION_UNKNOWN = "discount_not_booked_taxation_unknown"
DISCOUNT_NOT_BOOKED_TAX_REGIME_APP = "discount_not_booked_tax_regime_app"
PARTY_IBAN = "party_iban"
WITHIN_PAYMENT_TERMS = "within_payment_terms"
WITHIN_TRANSFER_WINDOW = "within_transfer_window"
COUNTERPART_MISSING = "counterpart_missing"
IBAN_OF_SEVERAL_PARTIES = "iban_of_several_parties"
TEXT_NOT_SEARCHED = "text_not_searched"
NAME_MATCHES = "name_matches"
PARTY_NAME_IN_COUNTERPARTY = "party_name_in_counterparty"
COUNTERPARTY_NAME_IN_PARTY = "counterparty_name_in_party"
NAME_WITH_INITIAL = "name_with_initial"
NAME_OF_SEVERAL_PARTIES = "name_of_several_parties"
DATED_AFTER_PAYMENT = "dated_after_payment"
NO_PARTY = "no_party"
PARTY_WITHOUT_OPEN_ITEMS = "party_without_open_items"
PARTY_ONLY_OTHER_DIRECTION = "party_only_other_direction"
NO_OPEN_ITEM_OF_THIS_AMOUNT = "no_open_item_of_this_amount"
AMOUNT_OF_OTHER_PARTIES = "amount_of_other_parties"
INVOICES_DATED_AFTER_WINDOW = "invoices_dated_after_window"
PERIOD_IN_TEXT = "period_in_text"
DUE_CLOSEST = "due_closest"
OTHER_NUMBER_NAMED = "other_number_named"
IBAN_OF_OTHER_PARTY = "iban_of_other_party"
IBAN_NOT_OF_PARTY = "iban_not_of_party"
NAME_OF_OTHER_PARTY = "name_of_other_party"
NAMED_NUMBER_NOT_OPEN = "named_number_not_open"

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
	AMOUNT_EQUALS_DISCOUNTED_AFTER_PERIOD: "The amount equals the outstanding amount less the early payment discount that ran until {date}; whether it is still granted is for you to decide.",
	DISCOUNT_NOT_BOOKED_CASH_ACCOUNTING: "The amount equals the outstanding amount less the early payment discount until {date}, but no discount is booked: the company is taxed on payments received on the bank date.",
	DISCOUNT_NOT_BOOKED_TAXATION_UNKNOWN: "The amount equals the outstanding amount less the early payment discount until {date}, but no discount is booked: ERP-Germany records no tax regime of the company for the bank date.",
	DISCOUNT_NOT_BOOKED_TAX_REGIME_APP: "The amount equals the outstanding amount less the early payment discount until {date}, but no discount is booked: the installed ERP-Germany does not give the tax regime of the company.",
	PARTY_IBAN: "The IBAN is a bank account of {party}.",
	WITHIN_PAYMENT_TERMS: "The bank date is on or before the due date {due_date}.",
	WITHIN_TRANSFER_WINDOW: "The two dates are {days} days apart, within the window of {window} days.",
	COUNTERPART_MISSING: "The counterpart of this transfer is missing: no transaction with a matching bank reference was found.",
	IBAN_OF_SEVERAL_PARTIES: "The IBAN {iban} is recorded for several parties ({parties}), so it points to none of them.",
	TEXT_NOT_SEARCHED: "The text of this bank transaction is too long to search for numbers in the form of the pattern of the settings (more than {limit} characters, or too much work for the matcher), so a number of another invoice in it is not noticed. Read the text yourself before you choose.",
	NAME_MATCHES: "The counterparty's name {name} has the same words as the name of {party}: {words}.",
	PARTY_NAME_IN_COUNTERPARTY: "The counterparty's name {name} contains every word of the name of {party}: {words}.",
	COUNTERPARTY_NAME_IN_PARTY: "Every word of the counterparty's name {name} is in the name of {party}: {words}.",
	NAME_WITH_INITIAL: "The counterparty's name {name} matches the name of {party} but for an initial: {words}.",
	NAME_OF_SEVERAL_PARTIES: "The name {name} fits several parties ({parties}), so it points to none of them.",
	DATED_AFTER_PAYMENT: "Invoice {invoice} is dated {date}, after the bank date: it did not exist when the money moved.",
	NO_PARTY: "No customer or supplier has the IBAN {iban} or the name {name}.",
	PARTY_WITHOUT_OPEN_ITEMS: "{party} has no open {kind}.",
	PARTY_ONLY_OTHER_DIRECTION: "{party} has open invoices, but no open {kind}, which this bank transaction would pay.",
	NO_OPEN_ITEM_OF_THIS_AMOUNT: "{party} has {count} open invoices, none of {amount}; the nearest are {nearest}.",
	AMOUNT_OF_OTHER_PARTIES: "Open invoices of other parties are of {amount}: {invoices}.",
	INVOICES_DATED_AFTER_WINDOW: "Invoices of {party} dated more than {days} days after the bank date are not offered: {invoices}.",
	PERIOD_IN_TEXT: "The text names {period}, the month of {invoice}.",
	DUE_CLOSEST: "Of the open invoices of {party} with the same evidence, {invoice} fell due last before the bank date, on {due_date}.",
	OTHER_NUMBER_NAMED: "The text names {number}, not {own}, the number of this invoice.",
	IBAN_OF_OTHER_PARTY: "The IBAN {iban} is a bank account of {parties}, not of {party}.",
	NAME_OF_OTHER_PARTY: "The counterparty's name {name} fits {other}, not {party}.",
	IBAN_NOT_OF_PARTY: "The IBAN {iban} is no bank account of {party}, which has other bank accounts on record.",
	NAMED_NUMBER_NOT_OPEN: "The text names {number}, which no open invoice of {party} carries: the document is not in the books, or it is paid.",
}
TEXTS = tuple(TEMPLATES.values())

# The tier of each reason of a candidate, in the order of the ranking: (1) a voucher names the row, (2) a number
# or reference in the text, or the own account by its IBAN, (3) the exact amount, also less an early payment
# discount the invoice allows on the bank date or allowed until before it, (4) the IBAN of the party, (5) the name of the party by all its
# words, (6) by all its words but an initial, (7) the month the text names, (8) the date. A reason of tier 7 or 8
# only supports: alone, it does not make a candidate.
TIERS = {
	VOUCHER_NAMES_ROW: 1,
	INVOICE_NUMBER_IN_TEXT: 2,
	REFERENCE_MATCHES: 2,
	SERVICE_REFERENCE_IN_TEXT: 2,
	OWN_ACCOUNT_IBAN: 2,
	AMOUNT_EQUALS_OUTSTANDING: 3,
	AMOUNT_EQUALS_DOCUMENT: 3,
	AMOUNT_EQUALS_DISCOUNTED: 3,
	AMOUNT_EQUALS_DISCOUNTED_AFTER_PERIOD: 3,
	PARTY_IBAN: 4,
	NAME_MATCHES: 5,
	PARTY_NAME_IN_COUNTERPARTY: 5,
	COUNTERPARTY_NAME_IN_PARTY: 5,
	NAME_WITH_INITIAL: 6,
	PERIOD_IN_TEXT: 7,
	WITHIN_PAYMENT_TERMS: 8,
	WITHIN_TRANSFER_WINDOW: 8,
	DUE_CLOSEST: 8,
}
_SUPPORTING = 7
_LAST_TIER = 8
# Reasons against a candidate: evidence that points to another document or another party. A candidate with one
# is never strong on the amount alone, never unique, and ranks after every candidate without one.
AGAINST = frozenset({OTHER_NUMBER_NAMED, IBAN_OF_OTHER_PARTY, IBAN_NOT_OF_PARTY, NAME_OF_OTHER_PARTY})
# The tiers of evidence of the party or of the document beyond its amount: a candidate with none of them and no
# number is "possible" at best, never unique.
_BEYOND_AMOUNT = frozenset({1, 2, 4, 5, 6})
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
	name_words: tuple[str, ...] = ()
	invoice_date: date | None = None
	due_date: date | None = None
	opening: bool = False

	@property
	def key(self) -> tuple[bool, ...]:
		"""For each tier, whether the candidate has a reason of it."""
		tiers = {item.tier for item in self.reasons}
		return tuple(tier in tiers for tier in range(1, _LAST_TIER + 1))

	@property
	def contradicted(self) -> bool:
		"""Whether a reason points to another document or another party."""
		return any(item.code in AGAINST for item in self.reasons)

	@property
	def strong(self) -> bool:
		"""Whether a reason is evidence of the document itself, not only of its party and its date: the row or its
		text names it, or its amount is the row's and nothing points elsewhere."""
		tiers = {item.tier for item in self.reasons}
		if tiers & {1, 2}:
			return True
		return _STRONG in tiers and not self.contradicted

	@property
	def amount_only(self) -> bool:
		"""Whether nothing but the amount (and dates) speaks for the candidate."""
		return not {item.tier for item in self.reasons} & _BEYOND_AMOUNT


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
	"""The number a payer writes: the name of a Sales Invoice, the supplier's bill_no of a Purchase Invoice, with its
	runs of whitespace read as one blank, as the search of a text and Derive from My Invoices read them
	(safe_pattern.collapsed). With a pattern in the settings, only a number that matches it completely."""
	if invoice.doctype == SALES_INVOICE:
		number, pattern = safe_pattern.collapsed(invoice.name), settings.sales_invoice_pattern
	else:
		if not has_value(invoice.bill_no):
			return None
		number, pattern = safe_pattern.collapsed(invoice.bill_no), settings.purchase_invoice_pattern
	if pattern and not safe_pattern.compile_pattern(pattern).fullmatch(number):
		return None
	return number


# ---------------------------------------------------------------------------------------------------------------
# Numbers and months the text names

# A number counts as the form of a party's invoice numbers only with at least this many digits, so a short
# number of a text (a day, a count) never reads as an invoice number. Dates and years are left out of the search.
MIN_NUMBER_DIGITS = 3
_FULL_DATE = re.compile(r"(?<!\d)\d{1,2}\.\d{1,2}\.(?:\d{4}|\d{2})(?!\d)|(?<!\d)\d{4}-\d{2}-\d{2}(?!\d)")
_YEAR = re.compile(r"(?:19|20)\d{2}")
_RUN = re.compile(r"\d+|[^\W\d_]+")


def number_shape(number: str) -> tuple[tuple[tuple[str, int | str], ...], ...] | None:
	"""The form of a number token by token: a run of digits by its length, a run of letters as it is written (in
	lower case). "PF41001" and "PF41207" have one form, "240117" and "240141" another. None for a number with
	fewer than MIN_NUMBER_DIGITS digits."""
	shape = tuple(number_shape_token(token) for token in tokens(number))
	digits = sum(size for token in shape for kind, size in token if kind == "digits")
	return shape if shape and digits >= MIN_NUMBER_DIGITS else None


def _spans(text: str) -> list[tuple[str, int, int]]:
	return [(match.group().casefold(), match.start(), match.end()) for match in _TOKEN.finditer(text)]


def _kinds(token: tuple[tuple[str, int | str], ...]) -> tuple[int | str, ...]:
	"""A token's runs with their letters as written and their digits as digits, whatever their count."""
	return tuple("digits" if kind == "digits" else value for kind, value in token)


def numbers_of_shape(texts: Iterable[str], shape: tuple) -> list[str]:
	"""The numbers of the texts that have the form, as written, each once: first those of exactly the form, then
	those of several tokens whose first token has the form and whose others differ only in their count of digits
	(`1612015922/08` and `1691031714/8`). Dates and, for a form of one four-digit token, years are no numbers."""
	exact: dict[str, None] = {}
	near: dict[str, None] = {}
	size = len(shape)
	for text in texts:
		text = _FULL_DATE.sub(lambda match: " " * len(match.group()), text)
		spans = _spans(text)
		for start in range(len(spans) - size + 1):
			window = spans[start : start + size]
			if size == 1 and shape == ((("digits", 4),),) and _YEAR.fullmatch(window[0][0]):
				continue
			parts = [number_shape_token(token) for token, _a, _b in window]
			written = text[window[0][1] : window[-1][2]]
			if parts == list(shape):
				exact.setdefault(written, None)
			elif (
				size > 1
				and parts[0] == shape[0]
				and all(_kinds(part) == _kinds(want) for part, want in zip(parts[1:], shape[1:], strict=True))
			):
				near.setdefault(written, None)
	return [*exact, *(number for number in near if number not in exact)]


def number_shape_token(token: str) -> tuple[tuple[str, int | str], ...]:
	return tuple(("digits", len(run)) if run.isdigit() else ("letters", run) for run in _RUN.findall(token))


def numbers_of_pattern(texts: Iterable[str], pattern: str) -> list[str]:
	"""The numbers of the texts that match a pattern of the settings completely, found as Automatisierungsbote's
	rules find them (safe_pattern.find_numbers): ignoring case, standing on their own, never inside an amount. A text
	too long to search names no number."""
	compiled = safe_pattern.compile_pattern(pattern)
	found: dict[str, None] = {}
	for text in texts:
		for number in compiled.numbers(text) or ():
			found.setdefault(number, None)
	return list(found)


MONTHS = {
	1: ("januar", "jan", "january", "jaenner"),
	2: ("februar", "feb", "february"),
	3: ("maerz", "mrz", "mar", "march"),
	4: ("april", "apr"),
	5: ("mai", "may"),
	6: ("juni", "jun", "june"),
	7: ("juli", "jul", "july"),
	8: ("august", "aug"),
	9: ("september", "sep", "sept"),
	10: ("oktober", "okt", "oct", "october"),
	11: ("november", "nov"),
	12: ("dezember", "dez", "dec", "december"),
}
_MONTH_WORDS = {word: month for month, words in MONTHS.items() for word in words}
_DATE = re.compile(r"(?<!\d)(?:\d{1,2}\.)?(\d{1,2})[./](\d{4}|\d{2})(?![\d.]\d)")
_ISO = re.compile(r"(?<!\d)(\d{4})-(\d{2})(?:-\d{2})?(?!\d)")


def _year(text: str) -> int:
	return int(text) if len(text) == 4 else 2000 + int(text)


def periods(texts: Iterable[str]) -> set[tuple[int, int]]:
	"""The months (year, month) the texts name: as a date (31.10.2026), a month (10.2026, 10/26), an ISO date
	(2026-10) or a month name with its year (Okt. 26, Sept.26, October 2026)."""
	found = set()
	for text in texts:
		for month, year in _DATE.findall(text):
			if 1 <= int(month) <= 12:
				found.add((_year(year), int(month)))
		for year, month in _ISO.findall(text):
			if 1 <= int(month) <= 12:
				found.add((int(year), int(month)))
		split = [_plain(token) for token in _TOKEN.findall(text)]
		for word, following in pairwise(split):
			month = _MONTH_WORDS.get(word)
			if month and following.isdigit() and len(following) in (2, 4):
				found.add((_year(following), month))
	return found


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


def notes(
	row: BankRow,
	parties: Iterable[PartyBankAccount],
	names: NameIndex | None = None,
	settings: Settings | None = None,
) -> tuple[Reason, ...]:
	"""A note when the counterparty IBAN of the row is recorded for several parties, one when its name fits several
	parties equally well, and one when a pattern of the settings could not search its text."""
	found = []
	if settings is not None and text_not_searched(row, settings):
		found.append(reason(TEXT_NOT_SEARCHED, limit=str(safe_pattern.MAX_SEARCHED)))
	accounts = _accounts_of_iban(row, parties)
	if _several(accounts):
		named = dict.fromkeys(party_names.label(account.party, account.party_name) for account in accounts)
		found.append(
			reason(
				IBAN_OF_SEVERAL_PARTIES,
				iban=group_iban(normalise_iban(row.counterparty_iban)),
				parties=", ".join(named),
			)
		)
	note = names.note(row) if names is not None else None
	if note is not None:
		found.append(note)
	return tuple(found)


def text_not_searched(row: BankRow, settings: Settings) -> bool:
	"""Whether a pattern of the settings could not search a text of the row (safe_pattern.find_numbers gives None):
	the numbers of that form in it are unknown, so a number of another invoice there is not noticed."""
	patterns = [
		pattern for pattern in (settings.sales_invoice_pattern, settings.purchase_invoice_pattern) if pattern
	]
	return any(
		safe_pattern.compile_pattern(pattern).numbers(text) is None
		for pattern in patterns
		for text in row.texts
	)


def _party_reasons(party_type: str, party: str, accounts: Sequence[PartyBankAccount]) -> list[Reason]:
	return [
		reason(PARTY_IBAN, party=party_names.label(account.party, account.party_name))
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


def _named_numbers(row: BankRow, invoice: OpenInvoice, number: str | None, settings: Settings) -> list[str]:
	"""The numbers of the text in the form of the invoice's own number, or matching the pattern of the settings
	for its kind: what reads as a number of a document of this kind and party."""
	found = []
	shape = number_shape(number) if number is not None else None
	if shape is not None:
		found += numbers_of_shape(row.texts, shape)
	pattern = (
		settings.sales_invoice_pattern
		if invoice.doctype == SALES_INVOICE
		else settings.purchase_invoice_pattern
	)
	if pattern:
		found += numbers_of_pattern(row.texts, pattern)
	return found


def _other_numbers(
	row: BankRow, invoices: Sequence[OpenInvoice], settings: Settings
) -> dict[tuple[str, str], str]:
	"""For each party, the first number of the text in the form of one of its invoices' numbers that none of its
	invoices carries; none for a party one of whose invoices the text names, whose other numbers of that form are
	then a customer or mandate number. The form is the party's, so an invoice without a number of its own, or with
	one of another form, gives way too."""
	numbers: dict[tuple[str, str], list[str]] = {}
	named: dict[tuple[str, str], list[str]] = {}
	for invoice in invoices:
		key = (invoice.party_type, invoice.party)
		number = invoice_number(invoice, settings)
		numbers.setdefault(key, [])
		if number is not None:
			numbers[key].append(number)
		named.setdefault(key, []).extend(_named_numbers(row, invoice, number, settings))
	found = {}
	for key, own in numbers.items():
		if any(contains(row.texts, number) for number in own):
			continue
		carried = {tokens(number) for number in own}
		other = next((item for item in named[key] if tokens(item) not in carried), None)
		if other is not None:
			found[key] = other
	return found


def _against(
	row: BankRow,
	party_type: str,
	party: str,
	party_name: str,
	reasons: Sequence[Reason],
	accounts: Sequence[PartyBankAccount],
	fits: dict,
	fit_names: dict,
	banked: Mapping[tuple[str, str], frozenset[str]] | None = None,
	service_ibans: frozenset = frozenset(),
) -> list[Reason]:
	"""What points to another party: the row's IBAN is recorded only for other parties, or for no party while the
	party has bank accounts on record and none of them is the row's (``banked``, the IBANs of each party; not the IBAN
	of a payment service, which pays for others), or,
	without the party's own IBAN, the counterparty's name fits another party."""
	label = party_names.label(party, party_name)
	found = []
	owners = {(account.party_type, account.party): account.party_name for account in accounts}
	iban = normalise_iban(row.counterparty_iban) if has_value(row.counterparty_iban) else ""
	if owners and (party_type, party) not in owners:
		found.append(
			reason(
				IBAN_OF_OTHER_PARTY,
				iban=group_iban(iban),
				parties=", ".join(party_names.label(key[1], name) for key, name in sorted(owners.items())),
				party=label,
			)
		)
	elif (
		not owners
		and iban
		and iban not in service_ibans
		and iban not in (banked or {}).get((party_type, party), {iban})
	):
		found.append(reason(IBAN_NOT_OF_PARTY, iban=group_iban(iban), party=label))
	elif fits and (party_type, party) not in fits and not any(item.code == PARTY_IBAN for item in reasons):
		((key, _match),) = fits.items()
		found.append(
			reason(
				NAME_OF_OTHER_PARTY,
				name=row.counterparty_name.strip(),
				other=party_names.label(key[1], fit_names.get(key, key[1])),
				party=label,
			)
		)
	return found


# A discount refused for how the company is taxed on the bank date: the amount still matches it, which the list says
# without counting it as evidence (these reasons have no tier).
_NOT_BOOKED = {
	discount.CASH_ACCOUNTING: DISCOUNT_NOT_BOOKED_CASH_ACCOUNTING,
	discount.RECEIVED_CONSIDERATION: DISCOUNT_NOT_BOOKED_CASH_ACCOUNTING,
	discount.TAXATION_UNKNOWN: DISCOUNT_NOT_BOOKED_TAXATION_UNKNOWN,
	discount.TAX_REGIME_APP_TOO_OLD: DISCOUNT_NOT_BOOKED_TAX_REGIME_APP,
	discount.TAX_REGIME_APP_FAILED: DISCOUNT_NOT_BOOKED_TAX_REGIME_APP,
}


def _discount_reasons(row: BankRow, invoice: OpenInvoice, settings: Settings) -> list[Reason]:
	"""Whether the amount is the outstanding amount less the discount of the invoice: within its period, or after
	it, which leaves to the person whether it is still granted; or within its period while the taxation of the bank
	date allows no discount, which the reason then says."""
	offer = discount.offer(invoice, row.date, settings)
	if isinstance(offer, discount.Refusal) and offer.code in _NOT_BOOKED:
		allowed = discount.offer(invoice, row.date, replace(settings, taxation=Taxation()))
		if isinstance(allowed, discount.Offer) and invoice.outstanding - allowed.amount == row.unallocated:
			return [reason(_NOT_BOOKED[offer.code], date=allowed.until.isoformat())]
		return []
	code = AMOUNT_EQUALS_DISCOUNTED
	if isinstance(offer, discount.Refusal) and offer.code == discount.PERIOD_ENDED:
		offer = discount.offer(invoice, row.date, settings, late=True)
		code = AMOUNT_EQUALS_DISCOUNTED_AFTER_PERIOD
	if isinstance(offer, discount.Offer) and invoice.outstanding - offer.amount == row.unallocated:
		return [reason(code, date=offer.until.isoformat())]
	return []


def invoice_candidates(
	row: BankRow,
	invoices: Iterable[OpenInvoice],
	parties: Iterable[PartyBankAccount],
	settings: Settings,
	fits: dict | None = None,
	fit_names: dict | None = None,
	banked: Mapping[tuple[str, str], frozenset[str]] | None = None,
) -> tuple[Candidate, ...]:
	"""Open invoices of the row's direction and currency, each with the reasons it has and those against it;
	``banked`` are the IBANs on record of each party that has one."""
	parties = tuple(parties)
	accounts = parties_of_iban(row, parties)
	owners = _accounts_of_iban(row, parties)
	named = periods(row.texts)
	eligible = [
		invoice
		for invoice in invoices
		if invoice.direction == row.direction
		and invoice.currency == row.currency
		and invoice.outstanding > 0
		and (invoice.issued - row.date).days <= LATER_INVOICE_DAYS
	]
	others = _other_numbers(row, eligible, settings)
	found = []
	for invoice in eligible:
		later = invoice.issued > row.date
		reasons = []
		number = invoice_number(invoice, settings)
		in_text = number is not None and contains(row.texts, number)
		if in_text:
			reasons.append(reason(INVOICE_NUMBER_IN_TEXT, number=number))
		if invoice.outstanding == row.unallocated:
			reasons.append(reason(AMOUNT_EQUALS_OUTSTANDING, amount=money.text(invoice.outstanding)))
		reasons += _discount_reasons(row, invoice, settings)
		reasons += _party_reasons(invoice.party_type, invoice.party, accounts)
		reasons += _name_reason(row, invoice.party_type, invoice.party, invoice.party_name, fits or {})
		if (invoice.issued.year, invoice.issued.month) in named:
			reasons.append(
				reason(
					PERIOD_IN_TEXT,
					period=f"{invoice.issued.month:02d}/{invoice.issued.year}",
					invoice=invoice.name,
				)
			)
		if later:
			reasons.append(reason(DATED_AFTER_PAYMENT, invoice=invoice.name, date=invoice.issued.isoformat()))
		elif invoice.due_date is not None and row.date <= invoice.due_date:
			reasons.append(reason(WITHIN_PAYMENT_TERMS, due_date=invoice.due_date.isoformat()))
		other = others.get((invoice.party_type, invoice.party))
		if not in_text and other is not None:
			reasons.append(reason(OTHER_NUMBER_NAMED, number=other, own=number or "—"))
		reasons += _against(
			row,
			invoice.party_type,
			invoice.party,
			invoice.party_name,
			reasons,
			owners,
			fits or {},
			fit_names or {},
			banked,
			settings.payment_service_ibans,
		)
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
				later=later,
				invoice_date=invoice.invoice_date,
				due_date=invoice.due_date,
				opening=invoice.opening,
				gap=abs(invoice.outstanding - row.unallocated),
				name_words=_matched(fits, invoice.party_type, invoice.party),
			)
		)
	return tuple(candidate for candidate in found if _qualifies(candidate))


def voucher_candidates(
	row: BankRow,
	vouchers: Iterable[PostedVoucher],
	parties: Iterable[PartyBankAccount],
	fits: dict | None = None,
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
			reasons += _name_reason(row, voucher.party_type, voucher.party, voucher.party_name, fits or {})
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
				name_words=_matched(fits, voucher.party_type, voucher.party),
			)
		)
	return tuple(candidate for candidate in found if _qualifies(candidate))


# ---------------------------------------------------------------------------------------------------------------
# Names

# Words a name carries that say nothing about who it is: legal forms, forms of address, titles and fillers, as
# tokens of name_words (so "e.K." is the two tokens e and k, "& Co. KG" the tokens co and kg).
DROPPED_WORDS = frozenset(
	{
		"gmbh",
		"mbh",
		"ug",
		"haftungsbeschraenkt",
		"ag",
		"kg",
		"kgaa",
		"ohg",
		"gbr",
		"eg",
		"ev",
		"se",
		"co",
		"ltd",
		"limited",
		"inc",
		"llc",
		"llp",
		"plc",
		"corp",
		"sarl",
		"sas",
		"bv",
		"nv",
		"srl",
		"spa",
		"herr",
		"herrn",
		"frau",
		"hr",
		"fr",
		"dr",
		"prof",
		"dipl",
		"ing",
		"mr",
		"mrs",
		"ms",
		"firma",
		"fa",
		"und",
		"and",
	}
)
# Legal forms written with dots, which split into single letters.
DROPPED_SEQUENCES = (("e", "k"), ("e", "kfm"), ("e", "kfr"), ("e", "v"), ("e", "g"))
# A name matches only with at least one of its words this long, so "AB" alone never points to a party.
MIN_WORD = 3
_SPELLED = str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss"})


def _plain(word: str) -> str:
	"""A word in lower case with the umlauts spelled out and any other accent dropped."""
	spelled = word.casefold().translate(_SPELLED)
	return "".join(char for char in unicodedata.normalize("NFKD", spelled) if not unicodedata.combining(char))


def _words(text: str) -> list[tuple[str, str]]:
	"""(plain word, word as written) of a name, without the dropped words."""
	found = [(_plain(raw), raw) for raw in _TOKEN.findall(text)]
	kept = []
	index = 0
	while index < len(found):
		sequence = next(
			(
				seq
				for seq in DROPPED_SEQUENCES
				if tuple(word for word, _ in found[index : index + len(seq)]) == seq
			),
			None,
		)
		if sequence:
			index += len(sequence)
			continue
		if found[index][0] not in DROPPED_WORDS:
			kept.append(found[index])
		index += 1
	return kept


def name_words(text: str) -> frozenset[str]:
	"""The words of a name that identify it, in any order: case, umlaut spellings, accents and punctuation do not
	count, legal forms, titles and filler words are dropped (DROPPED_WORDS, DROPPED_SEQUENCES)."""
	return frozenset(word for word, _ in _words(text))


def written_words(text: str, wanted: frozenset[str] | set[str]) -> list[str]:
	"""The words of the text, as written, whose plain form is wanted: what the page marks in the row."""
	return [raw for word, raw in _words(text) if word in wanted]


@dataclass(frozen=True)
class NameMatch:
	"""How a counterparty's name fits a party's name: the reason code, its level (0 all words, 1 all but an
	initial) and the counterparty's words that matched, as written."""

	code: str
	level: int
	words: tuple[str, ...]


def _initialled(initials: frozenset[str], words: frozenset[str]) -> bool:
	"""Whether the initials stand for the words one to one: the same first letters, as many of them."""
	return (
		bool(initials)
		and all(len(word) == 1 for word in initials)
		and sorted(initials) == sorted(word[0] for word in words)
		and len(words) == len(initials)
	)


def _fit(row: frozenset[str], party: frozenset[str]) -> tuple[str, int, frozenset[str]] | None:
	if not row or not party:
		return None
	if row == party:
		return NAME_MATCHES, 0, row
	if party < row:
		return PARTY_NAME_IN_COUNTERPARTY, 0, party
	if row < party:
		return COUNTERPARTY_NAME_IN_PARTY, 0, row
	only_row, only_party = row - party, party - row
	if row & party and (_initialled(only_row, only_party) or _initialled(only_party, only_row)):
		return NAME_WITH_INITIAL, 1, row
	return None


def match_name(counterparty: str, names: Iterable[str]) -> NameMatch | None:
	"""The best fit of a counterparty's name to one of a party's names: every word the same in any order, every
	word of the party in the counterparty's name, every word of the counterparty's name in the party's, or the
	same but for an initial. Whole words only, no similarity; at least one matching word of MIN_WORD letters."""
	row = name_words(counterparty)
	best = None
	for name in names:
		found = _fit(row, name_words(name))
		if found is None or not any(len(word) >= MIN_WORD for word in found[2]):
			continue
		if best is None or found[1] < best[1] or (found[1] == best[1] and found[0] == NAME_MATCHES):
			best = found
	if best is None:
		return None
	return NameMatch(best[0], best[1], tuple(written_words(counterparty, best[2])))


class NameIndex:
	"""The names of the parties of a request, looked up by their words, so a row's counterparty name is compared
	only with the parties that share a word with it."""

	def __init__(self, parties: Iterable[PartyNames]):
		self.parties = {(item.party_type, item.party): item for item in parties}
		self.words: dict[str, set[tuple[str, str]]] = {}
		for key, item in self.parties.items():
			for name in (item.party_name, *item.aliases):
				for word in name_words(name):
					self.words.setdefault(word, set()).add(key)

	def _matches(self, row: BankRow) -> dict[tuple[str, str], NameMatch]:
		if not has_value(row.counterparty_name):
			return {}
		keys = set()
		for word in name_words(row.counterparty_name):
			keys |= self.words.get(word, set())
		found = {}
		for key in sorted(keys):
			item = self.parties[key]
			match = match_name(row.counterparty_name, (item.party_name, *item.aliases))
			if match is not None:
				found[key] = match
		return found

	def _best(self, row: BankRow) -> dict[tuple[str, str], NameMatch]:
		found = self._matches(row)
		if not found:
			return {}
		level = min((match.level, match.code != NAME_MATCHES) for match in found.values())
		return {
			key: match for key, match in found.items() if (match.level, match.code != NAME_MATCHES) == level
		}

	def fits(self, row: BankRow) -> dict[tuple[str, str], NameMatch]:
		"""The one party the counterparty's name fits best, with how; none when several fit equally well,
		because then the name is evidence for none of them."""
		best = self._best(row)
		return best if len(best) == 1 else {}

	def note(self, row: BankRow) -> Reason | None:
		best = self._best(row)
		if len(best) < 2:
			return None
		named = ", ".join(party_names.label(key[1], self.parties[key].party_name) for key in sorted(best))
		return reason(NAME_OF_SEVERAL_PARTIES, name=row.counterparty_name.strip(), parties=named)


def _matched(fits: dict | None, party_type: str, party: str) -> tuple[str, ...]:
	match = (fits or {}).get((party_type, party))
	return match.words if match is not None else ()


def _name_reason(
	row: BankRow, party_type: str, party: str, party_name: str, fits: dict
) -> tuple[Reason, ...]:
	match = fits.get((party_type, party))
	if match is None:
		return ()
	return (
		reason(
			match.code,
			name=row.counterparty_name.strip(),
			party=party_names.label(party, party_name),
			words=", ".join(match.words),
		),
	)


def _qualifies(candidate: Candidate) -> bool:
	return any(item.tier is not None and item.tier < _SUPPORTING for item in candidate.reasons)


def _single_out_due(candidates: Sequence[Candidate]) -> list[Candidate]:
	"""Among invoices of one party with the same evidence, the one that fell due last before the bank date, when
	exactly one did: it gets a reason of its own, so the tie of a recurring bill is broken by its due date and
	never silently by its age."""
	groups: dict[tuple, list[int]] = {}
	for position, candidate in enumerate(candidates):
		groups.setdefault((candidate.later, candidate.contradicted, candidate.key), []).append(position)
	found = list(candidates)
	for positions in groups.values():
		members = [candidates[at] for at in positions]
		if len(members) < 2 or any(item.kind != INVOICE for item in members):
			continue
		if len({(item.party_type, item.party) for item in members}) != 1:
			continue
		due = [item.closeness for item in members if item.due_date is not None and item.closeness > 0]
		if not due or due.count(min(due)) != 1:
			continue
		at = next(
			at
			for at in positions
			if candidates[at].due_date is not None and candidates[at].closeness == min(due)
		)
		item = candidates[at]
		found[at] = replace(
			item,
			reasons=(
				*item.reasons,
				reason(
					DUE_CLOSEST,
					party=party_names.label(item.party, item.party_name),
					invoice=item.name,
					due_date=item.due_date.isoformat(),
				),
			),
		)
	return found


def rank(candidates: Iterable[Candidate]) -> tuple[Ranked, ...]:
	"""The candidates with a reason in the fixed order: an invoice dated after the bank row after every document
	that existed at the payment; then a candidate something points away from after every other; then tier by
	tier; then the closest in time, the closest amount, and the document type and name. Candidates with the same
	reasons share a rank and are not unique; nor is a candidate with a reason against it or with nothing but its
	amount for it."""
	qualified = sorted(
		_single_out_due([candidate for candidate in candidates if _qualifies(candidate)]),
		key=lambda candidate: (
			candidate.later,
			candidate.contradicted,
			tuple(not has for has in candidate.key),
			candidate.closeness,
			candidate.gap,
			candidate.doctype,
			candidate.name,
		),
	)
	keys = [(candidate.later, candidate.contradicted, candidate.key) for candidate in qualified]
	shared = Counter(keys)
	ranks = {key: position for position, key in enumerate(dict.fromkeys(keys), start=1)}
	return tuple(
		Ranked(
			candidate,
			ranks[key],
			shared[key] == 1 and not candidate.amount_only and not candidate.contradicted,
		)
		for candidate, key in zip(qualified, keys, strict=True)
	)


def number_notes(ranked: Iterable[Ranked]) -> tuple[Reason, ...]:
	"""A note for each number the text names that no open invoice carries, with the party whose form of
	numbers it has: the document is missing in the books, and capturing it is the next step."""
	ranked = tuple(ranked)
	carried = {
		tokens(dict(item.params)["number"])
		for entry in ranked
		for item in entry.candidate.reasons
		if item.code == INVOICE_NUMBER_IN_TEXT
	}
	found: dict[str, str] = {}
	for entry in ranked:
		for item in entry.candidate.reasons:
			if item.code == OTHER_NUMBER_NAMED:
				number = dict(item.params)["number"]
				if tokens(number) not in carried:
					found.setdefault(
						number, party_names.label(entry.candidate.party, entry.candidate.party_name)
					)
	return tuple(reason(NAMED_NUMBER_NOT_OPEN, number=number, party=party) for number, party in found.items())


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

	def pool(
		self, row: BankRow, accounts: Sequence[PartyBankAccount], named: Iterable[tuple[str, str]] = ()
	) -> list[OpenInvoice]:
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
		for key in named:
			found |= set(self.parties.get(key, ()))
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
	names: NameIndex | None = None,
	banked: Mapping[tuple[str, str], frozenset[str]] | None = None,
) -> tuple[Ranked, ...]:
	"""All candidates of a row ranked together: invoices, vouchers and the transfer candidates of transfers.py.
	``names`` gives the name reasons; ``invoices`` may be an InvoiceIndex of them; with ``strong_only`` only the strong candidates come back, and
	the index is not asked for the invoices only the party's IBAN would bring."""
	parties = tuple(parties)
	fits = names.fits(row) if names is not None else {}
	fit_names = {key: names.parties[key].party_name for key in fits} if names is not None else {}
	if isinstance(invoices, InvoiceIndex):
		invoices = (
			invoices.pool(row, ()) if strong_only else invoices.pool(row, parties_of_iban(row, parties), fits)
		)
	if strong_only:
		return tuple(
			item
			for item in candidates(
				row,
				invoices=invoices,
				vouchers=vouchers,
				parties=parties,
				settings=settings,
				others=others,
				names=names,
				banked=banked,
			)
			if not item.weak
		)
	return rank(
		(
			*invoice_candidates(row, invoices, parties, settings, fits, fit_names, banked),
			*(_placed(candidate, row) for candidate in voucher_candidates(row, vouchers, parties, fits)),
			*(_placed(candidate, row) for candidate in others),
		)
	)


# ---------------------------------------------------------------------------------------------------------------
# What nothing found looked for

KINDS_OF_INVOICE = {IN: "sales invoice", OUT: "purchase invoice"}
MAX_EXPLAINED = 3
NEAREST = 3


def explain(
	row: BankRow, index: InvoiceIndex, parties: Iterable[PartyBankAccount], names: NameIndex | None = None
) -> tuple[Reason, ...]:
	"""For a row without a strong candidate, what was looked for and not found, the most specific first, at most
	MAX_EXPLAINED: no party by IBAN or name; the party's open items of the other direction only, none at all, or
	none of this amount with the nearest amounts; the amount on invoices of other parties; the party's invoices
	left out because they are dated too long after the bank date. Only facts the search computed anyway."""
	party = _party_of(row, parties, names)
	kind = KINDS_OF_INVOICE[row.direction]
	found: list[Reason] = []
	if party is None:
		found.append(
			reason(
				NO_PARTY,
				iban=group_iban(row.counterparty_iban) if has_value(row.counterparty_iban) else "—",
				name=row.counterparty_name.strip() if has_value(row.counterparty_name) else "—",
			)
		)
	else:
		party_type, party_id, party_name = party
		label = party_names.label(party_id, party_name)
		own = [index.invoices[at] for at in index.parties.get((party_type, party_id), ())]
		usable = [
			invoice
			for invoice in own
			if invoice.direction == row.direction
			and invoice.currency == row.currency
			and (invoice.issued - row.date).days <= LATER_INVOICE_DAYS
		]
		if not own:
			found.append(reason(PARTY_WITHOUT_OPEN_ITEMS, party=label, kind=kind))
		elif not any(invoice.direction == row.direction for invoice in own):
			found.append(reason(PARTY_ONLY_OTHER_DIRECTION, party=label, kind=kind))
		elif not usable:
			found.append(reason(PARTY_WITHOUT_OPEN_ITEMS, party=label, kind=kind))
		elif not any(invoice.outstanding == row.unallocated for invoice in usable):
			nearest = sorted(
				usable, key=lambda invoice: (abs(invoice.outstanding - row.unallocated), invoice.name)
			)
			found.append(
				reason(
					NO_OPEN_ITEM_OF_THIS_AMOUNT,
					party=label,
					count=str(len(usable)),
					amount=money.text(row.unallocated),
					nearest=", ".join(money.text(invoice.outstanding) for invoice in nearest[:NEAREST]),
				)
			)
	others = [
		index.invoices[at]
		for at in index.amounts.get(row.unallocated, ())
		if index.invoices[at].direction == row.direction
		and (party is None or (index.invoices[at].party_type, index.invoices[at].party) != party[:2])
	]
	if others:
		found.append(
			reason(
				AMOUNT_OF_OTHER_PARTIES,
				amount=money.text(row.unallocated),
				invoices=", ".join(f"{invoice.name} ({invoice.party_name})" for invoice in others[:NEAREST]),
			)
		)
	if party is not None:
		late = [
			invoice
			for invoice in own
			if invoice.direction == row.direction and (invoice.issued - row.date).days > LATER_INVOICE_DAYS
		]
		if late:
			found.append(
				reason(
					INVOICES_DATED_AFTER_WINDOW,
					party=label,
					days=str(LATER_INVOICE_DAYS),
					invoices=", ".join(invoice.name for invoice in late[:NEAREST]),
				)
			)
	return tuple(found[:MAX_EXPLAINED])


def _party_of(
	row: BankRow, parties: Iterable[PartyBankAccount], names: NameIndex | None
) -> tuple[str, str, str] | None:
	"""The one party the row's IBAN, or else its name, points to."""
	accounts = parties_of_iban(row, parties)
	if accounts:
		return accounts[0].party_type, accounts[0].party, accounts[0].party_name
	fits = names.fits(row) if names is not None else {}
	if fits:
		((party_type, party),) = fits
		return party_type, party, names.parties[(party_type, party)].party_name
	return None
