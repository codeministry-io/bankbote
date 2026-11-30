"""Transfers between the company's own accounts, without Frappe (docs/reconciliation-matching.md).

A transfer has two legs, one on each account, each booked on its own bank date through the transit account. The
counter leg of a row is a row of another own bank account whose IBAN is the counterparty IBAN of the row, in the
opposite direction, with the same amount, within the window of the settings. Between a bank account and the
balance at a payment service, the pair is found by the service's bank reference instead: the service row whose
bank reference appears as whole tokens in the text of the bank row."""

from collections.abc import Iterable
from dataclasses import dataclass

from bankbote.reconciliation.facts import (
	BANK_TRANSACTION,
	BankRow,
	OwnBankAccount,
	Settings,
	has_value,
	mask_iban,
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
				reason(OWN_ACCOUNT_IBAN, iban=mask_iban(iban), bank_account=other.bank_account),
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
