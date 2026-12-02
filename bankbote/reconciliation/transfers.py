"""Transfers between the company's own accounts, without Frappe (docs/reconciliation-matching.md).

A transfer has two legs, one on each account, each booked on its own bank date through the transit account. The
counter leg of a row is a row of another own bank account whose IBAN is the counterparty IBAN of the row, in the
opposite direction, with the same amount, within the window of the settings. Between a bank account and the
balance at a payment service, the pair is found by the service's bank reference instead: the service row whose
bank reference appears as whole tokens in the text of the bank row."""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from itertools import combinations

from bankbote.reconciliation import money
from bankbote.reconciliation.facts import (
	BANK_TRANSACTION,
	DIRECTIONS,
	IN,
	BankRow,
	OwnBankAccount,
	Settings,
	group_iban,
	has_value,
	normalise_iban,
)
from bankbote.reconciliation.ranking import (
	AMOUNT_EQUALS_DOCUMENT,
	COUNTERPART_MISSING,
	OWN_ACCOUNT_IBAN,
	SERVICE_PAIR,
	SERVICE_REFERENCE_IN_TEXT,
	TRANSFER_LEG,
	WITHIN_TRANSFER_WINDOW,
	Candidate,
	Reason,
	contains,
	reason,
	tokens,
)

# The structured bank data field that holds the bank's reference of a transfer to or from the service balance.
SERVICE_REFERENCE_FIELD = "bankbote_paypal_bank_reference_id"
# The PayPal T-codes of a transfer between the bank and the PayPal balance: deposit from the bank, withdrawal to
# the bank, and the user-initiated withdrawal.
SERVICE_TRANSFER_CODES = frozenset({"T0300", "T0400", "T0403"})


@dataclass(frozen=True)
class Findings:
	"""Transfer candidates of a row, and notes that are no candidate, such as a missing counterpart."""

	candidates: tuple[Candidate, ...]
	notes: tuple[Reason, ...]


def find(
	row: BankRow, accounts: Iterable[OwnBankAccount], rows: Iterable[BankRow], settings: Settings
) -> Findings:
	"""The counter legs and the payment service pair of a row among the other rows of the company."""
	by_name = {account.name: account for account in accounts}
	own = by_name.get(row.bank_account)
	others = [other for other in rows if other.name != row.name and other.bank_account in by_name]
	if own is None:
		return Findings((), ())
	if own.is_payment_service:
		return _from_service(row, by_name, others)
	legs = _counter_legs(row, by_name, others, settings)
	pairs = _from_bank(row, by_name, others)
	missing = (
		not pairs
		and has_value(row.counterparty_iban)
		and normalise_iban(row.counterparty_iban) in settings.payment_service_ibans
	)
	notes = (reason(COUNTERPART_MISSING),) if missing else ()
	return Findings(legs + pairs, notes)


def _counter_legs(
	row: BankRow, accounts: dict[str, OwnBankAccount], others: list[BankRow], settings: Settings
) -> tuple[Candidate, ...]:
	if not has_value(row.counterparty_iban):
		return ()
	iban = normalise_iban(row.counterparty_iban)
	targets = {
		account.name
		for account in accounts.values()
		if account.name != row.bank_account
		and has_value(account.iban)
		and normalise_iban(account.iban) == iban
	}
	window = settings.transfer_window_days
	return tuple(
		Candidate(
			kind=TRANSFER_LEG,
			doctype=BANK_TRANSACTION,
			name=other.name,
			date=other.date,
			amount=other.amount,
			reasons=(
				reason(OWN_ACCOUNT_IBAN, iban=group_iban(iban), bank_account=other.bank_account),
				reason(AMOUNT_EQUALS_DOCUMENT, document=other.name),
				reason(
					WITHIN_TRANSFER_WINDOW, days=str(abs((other.date - row.date).days)), window=str(window)
				),
			),
		)
		for other in others
		if other.bank_account in targets
		and other.direction != row.direction
		and other.amount == row.amount
		and abs((other.date - row.date).days) <= window
	)


def _service_reference(row: BankRow) -> str | None:
	"""The bank reference of a service row that is a transfer to or from the bank."""
	reference = row.field(SERVICE_REFERENCE_FIELD)
	if (
		not has_value(row.transaction_type)
		or row.transaction_type.strip().upper() not in SERVICE_TRANSFER_CODES
	):
		return None
	return reference.strip() if has_value(reference) else None


def _pair(service: BankRow, bank: BankRow, reference: str, other: BankRow) -> Candidate:
	reasons = [
		reason(
			SERVICE_REFERENCE_IN_TEXT,
			reference=reference,
			service_transaction=service.name,
			bank_transaction=bank.name,
		)
	]
	if service.amount == bank.amount:
		reasons.append(reason(AMOUNT_EQUALS_DOCUMENT, document=other.name))
	return Candidate(
		kind=SERVICE_PAIR,
		doctype=BANK_TRANSACTION,
		name=other.name,
		date=other.date,
		amount=other.amount,
		reasons=tuple(reasons),
	)


def _from_bank(
	row: BankRow, accounts: dict[str, OwnBankAccount], others: list[BankRow]
) -> tuple[Candidate, ...]:
	found = []
	for other in others:
		if not accounts[other.bank_account].is_payment_service or other.direction == row.direction:
			continue
		reference = _service_reference(other)
		if reference is not None and contains(row.texts, reference):
			found.append(_pair(other, row, reference, other))
	return tuple(found)


def _from_service(row: BankRow, accounts: dict[str, OwnBankAccount], others: list[BankRow]) -> Findings:
	reference = _service_reference(row)
	if reference is None:
		return Findings((), ())
	pairs = tuple(
		_pair(row, other, reference, other)
		for other in others
		if not accounts[other.bank_account].is_payment_service
		and other.direction != row.direction
		and contains(other.texts, reference)
	)
	return Findings(pairs, () if pairs else (reason(COUNTERPART_MISSING),))


def service_ibans(accounts: Iterable[OwnBankAccount], rows: Iterable[BankRow]) -> frozenset[str]:
	"""The IBANs a payment service uses on the bank statement, learnt from the data: the counterparty IBANs of
	bank rows that are paired with a service row by its bank reference. Nothing is configured."""
	by_name = {account.name: account for account in accounts}
	rows = [row for row in rows if row.bank_account in by_name]
	references: dict[str, list[tuple[tuple[str, ...], BankRow]]] = {}
	for row in rows:
		reference = _service_reference(row) if by_name[row.bank_account].is_payment_service else None
		wanted = tokens(reference) if reference else ()
		if wanted:
			references.setdefault(wanted[0], []).append((wanted, row))
	found = set()
	for row in rows:
		if by_name[row.bank_account].is_payment_service or not has_value(row.counterparty_iban):
			continue
		if any(service.direction != row.direction for service in _services_in_text(row, references)):
			found.add(normalise_iban(row.counterparty_iban))
	return frozenset(found)


def _services_in_text(
	row: BankRow, references: dict[str, list[tuple[tuple[str, ...], BankRow]]]
) -> Iterable[BankRow]:
	"""The service rows whose bank reference is in a text of the row, looked up by the first token of each
	reference, so that every text is split once."""
	for text in row.texts:
		found = tokens(text)
		for start, token in enumerate(found):
			for wanted, service in references.get(token, ()):
				if found[start : start + len(wanted)] == wanted:
					yield service


@dataclass(frozen=True)
class Leg:
	"""A line on the transit account: ``direction`` is "in" for a debit (money on its way from a bank account)
	and "out" for a credit; ``bank_transaction`` is the row the voucher names, "" when it names none, and
	``bank_account`` that row's bank account."""

	voucher: str
	bank_transaction: str
	bank_account: str
	date: date
	direction: str
	amount: Decimal
	currency: str

	def __post_init__(self):
		if self.direction not in DIRECTIONS:
			raise ValueError("the direction of a leg is in or out")
		object.__setattr__(self, "amount", money.to_decimal(self.amount))


def _closes(first: Leg, second: Leg, window: int) -> bool:
	return (
		first.direction != second.direction
		and first.amount == second.amount
		and first.currency == second.currency
		and not (first.bank_account and first.bank_account == second.bank_account)
		and abs((first.date - second.date).days) <= window
	)


def open_legs(legs: Iterable[Leg], window: int) -> tuple[Leg, ...]:
	"""The legs no other leg takes out of the transit account again. Two legs close each other when they are of
	different bank accounts, in opposite directions, of the same amount and currency and at most ``window`` days
	apart; the pairs nearest in time are taken first, and each leg closes at most one other. The lines of one voucher
	that take each other out are no legs."""
	legs = list(legs)
	net: dict[tuple[str, str], Decimal] = {}
	for leg in legs:
		key = (leg.voucher, leg.currency)
		net[key] = net.get(key, Decimal(0)) + (leg.amount if leg.direction == IN else -leg.amount)
	# A voucher whose lines on the account take each other out is no leg: a cancelled voucher under ERPNext's
	# immutable ledger keeps its line and adds the reversal, both uncancelled.
	legs = sorted(
		(leg for leg in legs if net[(leg.voucher, leg.currency)] != 0),
		key=lambda leg: (leg.date, leg.voucher, leg.bank_transaction),
	)
	pairs = sorted(
		(
			(abs((first.date - second.date).days), index, other)
			for (index, first), (other, second) in combinations(enumerate(legs), 2)
			if _closes(first, second, window)
		),
	)
	closed: set[int] = set()
	for _days, index, other in pairs:
		if index not in closed and other not in closed:
			closed |= {index, other}
	return tuple(leg for index, leg in enumerate(legs) if index not in closed)
