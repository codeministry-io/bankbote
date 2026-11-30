"""The rules of the Reconciliation Settings of a company, without Frappe: which accounts it may name, the window
for the two legs of a transfer and the optional patterns for invoice numbers. Each refusal carries an English
message that the desk translates, with the values to put into it, and says what to do instead."""

import re
from dataclasses import dataclass

WINDOW_DAYS = range(1, 32)
DEFAULT_WINDOW_DAYS = 5
# ERPNext counts every line on an account of these types into the clearance of a voucher, so a transfer leg
# booked against one would look like a bank movement of its own.
BANK_OR_CASH = frozenset({"Bank", "Cash"})

ACCOUNT_OF_ANOTHER_COMPANY = "The account {0} belongs to another company. Choose an account of {1}."
ACCOUNT_IS_A_GROUP = "The account {0} is a group account. Choose an account below it that takes entries."
ACCOUNT_IS_DISABLED = "The account {0} is disabled. Choose an account in use, or enable this one first."
TRANSIT_IS_BANK_OR_CASH = (
	"The transit account {0} is a bank or cash account. Choose an account of another type, "
	"such as one for money in transit."
)
FEE_NOT_AN_EXPENSE = "The fee account {0} is not an expense account. Choose an expense account for bank fees."
WINDOW_INVALID = "The transfer window must be a whole number of days from 1 to 31."
SALES_PATTERN_INVALID = (
	"The pattern for sales invoice numbers is not a valid regular expression ({0}). "
	"Correct it or leave the field empty."
)
PURCHASE_PATTERN_INVALID = (
	"The pattern for purchase invoice numbers is not a valid regular expression ({0}). "
	"Correct it or leave the field empty."
)
PATTERN_MATCHES_NOTHING_IN_PARTICULAR = (
	"The pattern also matches an empty text, so it would find an invoice number in every text. "
	"Make it require at least one character, or leave the field empty."
)
MESSAGES = (
	ACCOUNT_OF_ANOTHER_COMPANY,
	ACCOUNT_IS_A_GROUP,
	ACCOUNT_IS_DISABLED,
	TRANSIT_IS_BANK_OR_CASH,
	FEE_NOT_AN_EXPENSE,
	WINDOW_INVALID,
	SALES_PATTERN_INVALID,
	PURCHASE_PATTERN_INVALID,
	PATTERN_MATCHES_NOTHING_IN_PARTICULAR,
)


@dataclass(frozen=True)
class Account:
	"""The values of an Account of ERPNext that the rules read."""

	name: str
	company: str
	is_group: bool
	disabled: bool
	account_type: str | None
	root_type: str | None


class Refused(ValueError):
	"""A value the settings cannot hold; ``message`` is one of MESSAGES, ``arguments`` fill its placeholders."""

	def __init__(self, message: str, *arguments: str):
		super().__init__(message)
		self.message = message
		self.arguments = arguments


def _check_account(account: Account, company: str) -> None:
	if account.company != company:
		raise Refused(ACCOUNT_OF_ANOTHER_COMPANY, account.name, company)
	if account.is_group:
		raise Refused(ACCOUNT_IS_A_GROUP, account.name)
	if account.disabled:
		raise Refused(ACCOUNT_IS_DISABLED, account.name)


def check_transit_account(account: Account, company: str) -> None:
	_check_account(account, company)
	if account.account_type in BANK_OR_CASH:
		raise Refused(TRANSIT_IS_BANK_OR_CASH, account.name)


def check_fee_account(account: Account, company: str) -> None:
	_check_account(account, company)
	if account.root_type != "Expense":
		raise Refused(FEE_NOT_AN_EXPENSE, account.name)


def transfer_window_days(value: object) -> int:
	if type(value) is not int or value not in WINDOW_DAYS:
		raise Refused(WINDOW_INVALID)
	return value


def invoice_pattern(value: str | None, invalid: str) -> str | None:
	"""A pattern in the syntax of Python's ``re``, or None when none is given; ``invalid`` is the message for the
	field it comes from."""
	pattern = (value or "").strip()
	if not pattern:
		return None
	try:
		compiled = re.compile(pattern)
	except re.error as error:
		raise Refused(invalid, str(error)) from None
	if compiled.fullmatch(""):
		raise Refused(PATTERN_MATCHES_NOTHING_IN_PARTICULAR)
	return pattern
