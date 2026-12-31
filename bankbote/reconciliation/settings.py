"""The rules of the Reconciliation Settings of a company, without Frappe: which accounts it may name, the window
for the two legs of a transfer, the optional patterns for invoice numbers, and the table of discount accounts with
the rows proposed from the company's chart of accounts. Each refusal carries an English message that the desk
translates, with the values to put into it, and says what to do instead."""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from decimal import Decimal

from bankbote.reconciliation import facts, money, safe_pattern

WINDOW_DAYS = range(1, 32)
DEFAULT_WINDOW_DAYS = 5
# ERPNext counts every line on an account of these types into the clearance of a voucher, so a transfer leg
# booked against one would look like a bank movement of its own.
BANK_OR_CASH = frozenset({"Bank", "Cash"})
# The kinds of account money in transit cannot be on: bank and cash (above), party, tax and stock accounts, as for
# a counter account of a bank entry, and the accounts of fixed assets, valuation, opening balances and the like.
# Accounts for prepayments or deferred tax carry no kind in ERPNext, so no rule can tell them apart.
NOT_A_TRANSIT_ACCOUNT = BANK_OR_CASH | frozenset(
	{
		"Receivable",
		"Payable",
		"Tax",
		"Stock",
		"Fixed Asset",
		"Accumulated Depreciation",
		"Capital Work in Progress",
		"Depreciation",
		"Asset Received But Not Billed",
		"Service Received But Not Billed",
		"Stock Received But Not Billed",
		"Stock Adjustment",
		"Cost of Goods Sold",
		"Expenses Included In Asset Valuation",
		"Expenses Included In Valuation",
		"Temporary",
		"Equity",
		"Round Off",
		"Chargeable",
	}
)

ACCOUNT_OF_ANOTHER_COMPANY = "The account {0} belongs to another company. Choose an account of {1}."
ACCOUNT_IS_A_GROUP = "The account {0} is a group account. Choose an account below it that takes entries."
ACCOUNT_IS_DISABLED = "The account {0} is disabled. Choose an account in use, or enable this one first."
TRANSIT_IS_BANK_OR_CASH = (
	"The transit account {0} is a bank or cash account. Choose an account of another type, "
	"such as one for money in transit."
)
TRANSIT_OF_ANOTHER_KIND = (
	"The transit account {0} is an account of the kind {1}. Choose an asset account for money in transit."
)
TRANSIT_NOT_AN_ASSET = (
	"The transit account {0} is not an asset account. Choose an asset account for money in transit."
)
FEE_NOT_AN_EXPENSE = "The fee account {0} is not an expense account. Choose an expense account for bank fees."
FEE_IS_A_TAX_ACCOUNT = (
	"The fee account {0} is a tax account. Bank fees carry no tax: choose an expense account of no tax kind."
)
PATTERN_OUTSIDE_SUBSET = (
	"The pattern {0} uses something the matcher of the app family does not read: {1}. Allowed are characters, the "
	"dot, \\d \\w \\s and \\D \\W \\S, classes such as [A-Z0-9], the repetitions * + ? {{n}} {{n,}} {{n,m}} up to 50, ^ at "
	"the start and $ at the end of an alternative, and | between alternatives. Letters match without regard to "
	"case, and a number is found only where it stands on its own."
)
WINDOW_INVALID = "The transfer window must be a whole number of days from 1 to 31."
TAX_REGIME_IN_ERP_GERMANY = (
	"Whether the company is taxed on payments received, for which no early payment discount is booked, is read for "
	"each bank date from the Tax Regime of the company in ERP-Germany (tab Legal and Tax of the company)."
)
MARK_CONFLICT = (
	'These settings carry the earlier mark "Taxed on payments received", but ERP-Germany records taxation on '
	"agreed consideration for today, and the workbench follows ERP-Germany. Check the Tax Regime of the company in "
	"ERP-Germany; when it is right, remove the mark."
)
NOT_RECORDED = (
	"ERP-Germany records no tax regime of the company for today, so no early payment discount is booked for such a "
	"day. Record it in the Tax Regime of the company in ERP-Germany (tab Legal and Tax of the company)."
)
TAX_REGIME_APP_TOO_OLD = (
	"The installed ERP-Germany does not give the tax regime of the company: it is older than the first release that "
	"contains it. No early payment discount is booked until ERP-Germany is updated."
)
TAX_REGIME_APP_FAILED = (
	"ERP-Germany could not give the tax regime of the company for today, so no early payment discount is booked "
	"for such a day. Check the Tax Regime of the company in ERP-Germany and its installation."
)
MARK_NOT_RECORDED = (
	'These settings carry the earlier mark "Taxed on payments received", and ERP-Germany records no tax regime of '
	"the company for today, so no early payment discount is booked for such a day. Record the Tax Regime of the "
	"company in ERP-Germany, then remove the mark."
)
DISCOUNT_ROW_SIDE = (
	"Row {0} of the discount accounts: choose whether the discount is granted to customers or received from "
	"suppliers."
)
DISCOUNT_ROW_MATCH = (
	"Row {0} of the discount accounts: choose whether it is for a tax account or for an account without tax."
)
DISCOUNT_ROW_TAX_ACCOUNT = (
	"Row {0} of the discount accounts: choose the tax account of the invoices it is for."
)
DISCOUNT_ROW_ITEM_ACCOUNT = (
	"Row {0} of the discount accounts: choose the income or expense account of the invoice lines without tax it "
	"is for."
)
DISCOUNT_ROW_ACCOUNT = (
	"Row {0} of the discount accounts: choose the discount account the net part of the discount is booked on."
)
LINE_ACCOUNT_ONLY_RECEIVED = (
	"Row {0} of the discount accounts: booking on the account of the invoice line is only for discounts "
	"received, on purchases whose tax the company owes as recipient. Untick it, or set the row to Received from suppliers."
)
LINE_ACCOUNT_NEEDS_TAX_ACCOUNT = (
	"Row {0} of the discount accounts: booking on the account of the invoice line needs the tax account the "
	"company owes as recipient as its key. Untick it, or key the row by that tax account."
)
DISCOUNT_ROW_TWICE = (
	"Rows {0} and {1} of the discount accounts are both for {2} on the same side. Keep one of them."
)
NOT_A_TAX_ACCOUNT = (
	"The account {0} is no tax account. Choose the account the tax rows of the invoices book on: the output tax "
	"for discounts granted, the input tax or the tax owed as recipient for discounts received."
)
NOT_AN_INCOME_ACCOUNT = (
	"The account {0} is no income account. For discounts granted, choose the income account of the invoice "
	"lines without tax."
)
NOT_AN_EXPENSE_ACCOUNT = (
	"The account {0} is no expense account. For discounts received, choose the expense account of the invoice "
	"lines without tax."
)
NOT_A_DISCOUNT_ACCOUNT = (
	"The discount account {0} is no income or expense account, or it is a tax, bank, cash, receivable or "
	"payable account. Choose an income or expense account for discounts."
)
DISCOUNT_ACCOUNT_WITHOUT_NUMBER = (
	"The discount account {0} has no account number. Give it its number from the chart of accounts: a VAT "
	"return that assigns accounts by their numbers does not see an account without one."
)
DISCOUNT_ACCOUNT_CURRENCY = (
	"The discount account {0} is kept in {1}. Choose an account in the company currency {2}: a payment books "
	"its deductions only in the company currency."
)
DISCOUNT_ACCOUNT_WITHOUT_RATE = (
	"The discount account {0} has the number {1}, which stands for no single tax rate. A VAT return that "
	"assigns accounts by their numbers may hold the return until the amount is on an account for one rate. "
	"Prefer the discount account for the rate of the tax account in this row."
)
VAT_TRANSFER_ROW_ACCOUNTS = (
	"Row {0} of the VAT transfer accounts: choose the account of the output tax not yet due and the account of "
	"the output tax due."
)
VAT_TRANSFER_NOT_A_TAX_ACCOUNT = (
	"Row {0} of the VAT transfer accounts: the account {1} is no account for output tax. Choose a balance sheet "
	"account that is no bank, cash, receivable or payable account."
)
VAT_TRANSFER_WITHOUT_RATE = (
	"Row {0} of the VAT transfer accounts: the account {1} has no tax rate. Set the Account Type of the account to "
	"Tax, which makes ERPNext show the field Tax Rate, and enter its rate there."
)
VAT_TRANSFER_RATES_DIFFER = (
	"Row {0} of the VAT transfer accounts: the accounts {1} and {2} have different tax rates, {3} % and {4} %. "
	"Choose two accounts of the same rate."
)
VAT_TRANSFER_SAME_ACCOUNT = (
	"Row {0} of the VAT transfer accounts names the account {1} twice. Choose the account of the output tax not "
	"yet due and another one for the output tax due."
)
VAT_TRANSFER_ACCOUNT_TWICE = "Rows {0} and {1} of the VAT transfer accounts both name the account {2}. An account belongs to one pair only."
VAT_TRANSFER_PAIRS_REQUIRED = (
	"A company taxed on payments received (cash accounting) transfers the tax of each payment to a sales invoice "
	"from output tax not yet due to output tax due, and needs the VAT transfer accounts for it. Enter at least one "
	"pair in the VAT transfer accounts, or let Propose VAT transfer accounts propose them."
)
MESSAGES = (
	ACCOUNT_OF_ANOTHER_COMPANY,
	ACCOUNT_IS_A_GROUP,
	ACCOUNT_IS_DISABLED,
	TRANSIT_IS_BANK_OR_CASH,
	TRANSIT_OF_ANOTHER_KIND,
	TRANSIT_NOT_AN_ASSET,
	FEE_NOT_AN_EXPENSE,
	FEE_IS_A_TAX_ACCOUNT,
	PATTERN_OUTSIDE_SUBSET,
	WINDOW_INVALID,
	DISCOUNT_ROW_SIDE,
	DISCOUNT_ROW_MATCH,
	DISCOUNT_ROW_TAX_ACCOUNT,
	DISCOUNT_ROW_ITEM_ACCOUNT,
	DISCOUNT_ROW_ACCOUNT,
	LINE_ACCOUNT_ONLY_RECEIVED,
	LINE_ACCOUNT_NEEDS_TAX_ACCOUNT,
	DISCOUNT_ROW_TWICE,
	NOT_A_TAX_ACCOUNT,
	NOT_AN_INCOME_ACCOUNT,
	NOT_AN_EXPENSE_ACCOUNT,
	NOT_A_DISCOUNT_ACCOUNT,
	DISCOUNT_ACCOUNT_WITHOUT_NUMBER,
	DISCOUNT_ACCOUNT_CURRENCY,
	DISCOUNT_ACCOUNT_WITHOUT_RATE,
	TAX_REGIME_IN_ERP_GERMANY,
	MARK_CONFLICT,
	MARK_NOT_RECORDED,
	NOT_RECORDED,
	TAX_REGIME_APP_TOO_OLD,
	TAX_REGIME_APP_FAILED,
	VAT_TRANSFER_ROW_ACCOUNTS,
	VAT_TRANSFER_NOT_A_TAX_ACCOUNT,
	VAT_TRANSFER_WITHOUT_RATE,
	VAT_TRANSFER_RATES_DIFFER,
	VAT_TRANSFER_SAME_ACCOUNT,
	VAT_TRANSFER_ACCOUNT_TWICE,
	VAT_TRANSFER_PAIRS_REQUIRED,
)

# A tax row books on a balance sheet account; ERPNext's German charts give some of them no account type Tax.
TAX_ROOT_TYPES = frozenset({"Asset", "Liability"})
NOT_FOR_TAX = frozenset({"Bank", "Cash", "Receivable", "Payable"})
DISCOUNT_ROOT_TYPES = frozenset({"Income", "Expense"})
NOT_FOR_DISCOUNT = frozenset({"Tax", "Bank", "Cash", "Receivable", "Payable"})
# Discount accounts of SKR03 and SKR04 whose number stands for no single tax rate: a VAT return that assigns
# accounts by number cannot put them in a box of one rate.
WITHOUT_RATE = frozenset({"8730", "4730", "8745", "4745", "3151", "3154", "5951", "5954", "3744", "3745"})


@dataclass(frozen=True)
class Account:
	"""The values of an Account of ERPNext that the rules read."""

	name: str
	company: str
	is_group: bool
	disabled: bool
	account_type: str | None
	root_type: str | None
	account_number: str = ""
	account_currency: str = ""
	tax_rate: Decimal | float | None = None


@dataclass(frozen=True)
class Sentence:
	"""A part of a message that the caller translates on its own: ``template`` in English with named placeholders,
	filled by ``params``; as a string, the English sentence."""

	template: str
	params: tuple[tuple[str, str], ...] = ()

	def __str__(self) -> str:
		return self.template.format(**dict(self.params))


class Refused(ValueError):
	"""A value the settings cannot hold; ``message`` is one of MESSAGES, ``arguments`` fill its placeholders, a
	Sentence among them translated on its own."""

	def __init__(self, message: str, *arguments: str | Sentence):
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


def check_transit_account(
	account: Account, company: str, *, kept: bool = False
) -> tuple[str, tuple[str, ...]] | None:
	"""Refuse an account money in transit cannot be on. An asset account of no special kind is right; settings
	that ``kept`` an account of another kind from before this rule keep it, and the warning (message, values)
	comes back instead of a refusal. A bank or cash account is never kept."""
	_check_account(account, company)
	if account.account_type in BANK_OR_CASH:
		raise Refused(TRANSIT_IS_BANK_OR_CASH, account.name)
	if account.account_type in NOT_A_TRANSIT_ACCOUNT:
		found = (TRANSIT_OF_ANOTHER_KIND, (account.name, account.account_type))
	elif account.root_type != "Asset":
		found = (TRANSIT_NOT_AN_ASSET, (account.name,))
	else:
		return None
	if not kept:
		raise Refused(found[0], *found[1])
	return found


def check_fee_account(account: Account, company: str) -> None:
	_check_account(account, company)
	if account.root_type != "Expense":
		raise Refused(FEE_NOT_AN_EXPENSE, account.name)
	if account.account_type == "Tax":
		raise Refused(FEE_IS_A_TAX_ACCOUNT, account.name)


def transfer_window_days(value: object) -> int:
	if type(value) is not int or value not in WINDOW_DAYS:
		raise Refused(WINDOW_INVALID)
	return value


def invoice_pattern(value: str | None) -> str | None:
	"""A pattern of the family's safe subset (safe_pattern) that an invoice number must match completely, or None
	when none is given. The family's matcher is the only reader of the pattern, in the workbench and in
	Automatisierungsbote's rules, so it alone decides what a pattern may be."""
	pattern = (value or "").strip()
	if not pattern:
		return None
	try:
		safe_pattern.check(pattern)
	except safe_pattern.PatternError as error:
		reason = Sentence(safe_pattern.MESSAGES[error.code], tuple(error.params.items()))
		raise Refused(PATTERN_OUTSIDE_SUBSET, pattern, reason) from None
	return pattern


@dataclass(frozen=True)
class DiscountRow:
	"""A row of the table of discount accounts as the form holds it; ``number`` is its row number on screen. The
	account a row does not use for its ``match_by`` is left out by the caller."""

	number: int
	side: str
	match_by: str
	tax_account: Account | None = None
	item_account: Account | None = None
	discount_account: Account | None = None
	use_item_account: bool = False


def _check_tax_account(account: Account, company: str) -> None:
	_check_account(account, company)
	if account.root_type not in TAX_ROOT_TYPES or account.account_type in NOT_FOR_TAX:
		raise Refused(NOT_A_TAX_ACCOUNT, account.name)


def _check_item_account(account: Account, company: str, side: str) -> None:
	_check_account(account, company)
	if side == facts.GRANTED and account.root_type != "Income":
		raise Refused(NOT_AN_INCOME_ACCOUNT, account.name)
	if side == facts.RECEIVED and account.root_type != "Expense":
		raise Refused(NOT_AN_EXPENSE_ACCOUNT, account.name)


def _check_discount_account(account: Account, company: str, company_currency: str) -> None:
	_check_account(account, company)
	if account.root_type not in DISCOUNT_ROOT_TYPES or account.account_type in NOT_FOR_DISCOUNT:
		raise Refused(NOT_A_DISCOUNT_ACCOUNT, account.name)
	if not account.account_number.strip():
		raise Refused(DISCOUNT_ACCOUNT_WITHOUT_NUMBER, account.name)
	if account.account_currency and account.account_currency != company_currency:
		raise Refused(DISCOUNT_ACCOUNT_CURRENCY, account.name, account.account_currency, company_currency)


def _discount_row(row: DiscountRow, company: str, company_currency: str) -> facts.DiscountAccount:
	number = str(row.number)
	if row.side not in (facts.GRANTED, facts.RECEIVED):
		raise Refused(DISCOUNT_ROW_SIDE, number)
	if row.match_by == facts.BY_TAX_ACCOUNT:
		if row.tax_account is None:
			raise Refused(DISCOUNT_ROW_TAX_ACCOUNT, number)
		key = row.tax_account
	elif row.match_by == facts.BY_ACCOUNT_WITHOUT_TAX:
		if row.item_account is None:
			raise Refused(DISCOUNT_ROW_ITEM_ACCOUNT, number)
		key = row.item_account
	else:
		raise Refused(DISCOUNT_ROW_MATCH, number)
	if row.use_item_account and row.side != facts.RECEIVED:
		raise Refused(LINE_ACCOUNT_ONLY_RECEIVED, number)
	if row.use_item_account and row.match_by != facts.BY_TAX_ACCOUNT:
		raise Refused(LINE_ACCOUNT_NEEDS_TAX_ACCOUNT, number)
	if not row.use_item_account and row.discount_account is None:
		raise Refused(DISCOUNT_ROW_ACCOUNT, number)
	if row.match_by == facts.BY_TAX_ACCOUNT:
		_check_tax_account(key, company)
	else:
		_check_item_account(key, company, row.side)
	if row.use_item_account:
		return facts.DiscountAccount(row.side, tax_account=key.name, use_item_account=True)
	_check_discount_account(row.discount_account, company, company_currency)
	keyed = {"tax_account" if row.match_by == facts.BY_TAX_ACCOUNT else "item_account": key.name}
	return facts.DiscountAccount(row.side, discount_account=row.discount_account.name, **keyed)


def discount_accounts(
	rows: Sequence[DiscountRow], company: str, company_currency: str
) -> tuple[facts.DiscountAccount, ...]:
	"""The rows of the table as the reconciliation uses them, each checked; a side and an account have one row."""
	checked = []
	seen: dict[tuple[str, str], int] = {}
	for row in rows:
		account = _discount_row(row, company, company_currency)
		first = seen.setdefault((account.side, account.key), row.number)
		if first != row.number:
			raise Refused(DISCOUNT_ROW_TWICE, str(first), str(row.number), account.key)
		checked.append(account)
	return tuple(checked)


def discount_warnings(rows: Iterable[DiscountRow]) -> tuple[tuple[str, tuple[str, ...]], ...]:
	"""What the rows may be saved with, but should not: a discount account whose number stands for no single tax
	rate. Each warning is a message of MESSAGES with its values."""
	return tuple(
		(
			DISCOUNT_ACCOUNT_WITHOUT_RATE,
			(row.discount_account.name, row.discount_account.account_number.strip()),
		)
		for row in rows
		if row.discount_account is not None
		and not row.use_item_account
		and row.discount_account.account_number.strip() in WITHOUT_RATE
	)


@dataclass(frozen=True)
class VatTransferRow:
	"""A row of the table of VAT transfer accounts as the form holds it; ``number`` is its row number on screen, an
	account not chosen is None."""

	number: int
	not_due_account: Account | None = None
	due_account: Account | None = None


def _rate(account: Account) -> Decimal:
	return money.ZERO if account.tax_rate is None else money.to_decimal(account.tax_rate)


def _rate_text(rate: Decimal) -> str:
	return f"{rate.normalize():f}"


def _vat_transfer_pair(row: VatTransferRow, company: str) -> facts.VatTransferPair:
	number = str(row.number)
	if row.not_due_account is None or row.due_account is None:
		raise Refused(VAT_TRANSFER_ROW_ACCOUNTS, number)
	for account in (row.not_due_account, row.due_account):
		_check_account(account, company)
		# The output tax of a sales invoice books on a balance sheet account, as any tax row does (TAX_ROOT_TYPES).
		if account.root_type not in TAX_ROOT_TYPES or account.account_type in NOT_FOR_TAX:
			raise Refused(VAT_TRANSFER_NOT_A_TAX_ACCOUNT, number, account.name)
		if _rate(account) <= 0:
			raise Refused(VAT_TRANSFER_WITHOUT_RATE, number, account.name)
	if row.not_due_account.name == row.due_account.name:
		raise Refused(VAT_TRANSFER_SAME_ACCOUNT, number, row.not_due_account.name)
	rate, other = _rate(row.not_due_account), _rate(row.due_account)
	if rate != other:
		raise Refused(
			VAT_TRANSFER_RATES_DIFFER,
			number,
			row.not_due_account.name,
			row.due_account.name,
			_rate_text(rate),
			_rate_text(other),
		)
	return facts.VatTransferPair(row.not_due_account.name, row.due_account.name, rate)


def vat_transfer_accounts(
	rows: Sequence[VatTransferRow], company: str, *, used: bool, required: bool = False
) -> tuple[facts.VatTransferPair, ...]:
	"""The rows of the table as the reconciliation uses them, each checked; an account is in one row at most, in
	either column, so that every tax row of an invoice and every row of a payment belongs to one pair. The table is
	``used`` where ERP-Germany records the tax regime, and ``required`` to hold at least one pair while that is
	received consideration, since a payment booked without its transfer would leave due tax on the account not yet
	due. Where it is not used it is hidden: it is not checked, so that no hidden field blocks saving, and its rows
	stay but give no pairs."""
	if not used:
		return ()
	if required and not rows:
		raise Refused(VAT_TRANSFER_PAIRS_REQUIRED)
	checked = []
	seen: dict[str, int] = {}
	for row in rows:
		pair = _vat_transfer_pair(row, company)
		for account in (pair.not_due, pair.due):
			first = seen.setdefault(account, row.number)
			if first != row.number:
				raise Refused(VAT_TRANSFER_ACCOUNT_TWICE, str(first), str(row.number), account)
		checked.append(pair)
	return tuple(checked)


@dataclass(frozen=True)
class ChartAccount:
	"""An account of the company's chart as the proposal reads it."""

	name: str
	number: str
	parent: str
	is_group: bool = False
	disabled: bool = False


@dataclass(frozen=True)
class Default:
	"""A row of the defaults of a chart: for the ``side``, the account numbered ``key`` (a tax account, or with
	``by_tax`` false an income or expense account without tax) gets the discount account numbered ``discount``
	named ``name``; an empty ``discount`` books on the account of the invoice line."""

	side: str
	key: str
	by_tax: bool
	discount: str = ""
	name: str = ""


# The names of the discount accounts as ERPNext's own SKR04 chart has them, for both charts, so that the number,
# the name and the company's abbreviation fit into the 140 characters of an account's name.
_GRANTED_NAMES = {
	"19": "Gew. Skonti 19 % USt",
	"7": "Gew. Skonti 7 % USt",
	"eu19": "Gew. Skonti aus im Inland steuerpfl. EU-Lieferungen 19% USt",
	"eu7": "Gew. Skonti aus im Inland steuerpfl. EU-Lieferungen 7% USt",
	"supply": "Gew. Skonti aus steuerfreien innergem. Lieferungen § 4 Nr. 1b UStG",
	"service": "Gew. Skonti aus Erlösen aus im anderen EU-Land steuerpfl. Leistungen, f. die der Leistungsempf. "
	"die Ust. schuldet",
	"13b": "Gew. Skonti aus Leistungen, f. die der Leistungsempf. die Umsatzsteuer nach § 13b UStG schuldet",
	"phones": "Gew. Skonti aus Lieferungen von Mobilfunkger./Schaltkr., f. die der Leistungsempf. die Ust. schuldet",
	"0": "Gew. Skonti 0 % USt",
}
_RECEIVED_NAMES = {
	"19": "Erh. Skonti 19 % Vorsteuer",
	"7": "Erh. Skonti 7 % Vorsteuer",
	"acq19": "Erh. Skonti aus steuerpflichtigem innergem. Erwerb 19% Vorst. u. 19% Ust.",
	"acq7": "Erh. Skonti aus steuerpflichtigem innergem. Erwerb 7% Vorst. u. 7% Ust.",
}


def _rows(side: str, by_tax: bool, rows: Sequence[tuple[str, str, str]]) -> tuple[Default, ...]:
	"""Defaults from (key account, discount account, name) by their numbers; the name of a discount account of
	the side is looked up in the names above."""
	names = _GRANTED_NAMES if side == facts.GRANTED else _RECEIVED_NAMES
	return tuple(Default(side, key, by_tax, discount, names.get(name, "")) for key, discount, name in rows)


# The defaults of the treatment of early payment discounts for SKR03 and SKR04: the tax accounts of the rates, of
# taxable supplies within the EU and of intra-community acquisitions, and the revenue accounts without tax of
# intra-community supplies, services in another EU country, supplies whose tax the recipient owes and 0 %. For
# the tax the company owes as recipient (section 13b UStG), the discount is booked on the invoice line's account.
DEFAULTS = {
	"SKR03": (
		*_rows(
			facts.GRANTED,
			True,
			(
				("1776", "8736", "19"),
				("1771", "8731", "7"),
				("1778", "8748", "eu19"),
				("1777", "8746", "eu7"),
			),
		),
		*_rows(
			facts.GRANTED,
			False,
			(
				("8125", "8743", "supply"),
				("8336", "8742", "service"),
				("8337", "8741", "13b"),
				("8335", "8738", "phones"),
				("8290", "8734", "0"),
			),
		),
		*_rows(
			facts.RECEIVED,
			True,
			(
				("1576", "3736", "19"),
				("1571", "3731", "7"),
				("1774", "3748", "acq19"),
				("1772", "3746", "acq7"),
				("1787", "", ""),
			),
		),
	),
	"SKR04": (
		*_rows(
			facts.GRANTED,
			True,
			(
				("3806", "4736", "19"),
				("3801", "4731", "7"),
				("3808", "4748", "eu19"),
				("3807", "4746", "eu7"),
			),
		),
		*_rows(
			facts.GRANTED,
			False,
			(
				("4125", "4743", "supply"),
				("4336", "4742", "service"),
				("4337", "4741", "13b"),
				("4335", "4738", "phones"),
				("4290", "4734", "0"),
			),
		),
		*_rows(
			facts.RECEIVED,
			True,
			(
				("1406", "5736", "19"),
				("1401", "5731", "7"),
				("3804", "5748", "acq19"),
				("3802", "5746", "acq7"),
				("3837", "", ""),
			),
		),
	),
}
# Where a missing discount account belongs: next to the discount accounts of its side the chart already has, by
# their number range, or else in the group of the revenue or purchase accounts.
SIBLINGS = {
	("SKR03", facts.GRANTED): ("8730", "8749"),
	("SKR03", facts.RECEIVED): ("3730", "3749"),
	("SKR04", facts.GRANTED): ("4730", "4749"),
	("SKR04", facts.RECEIVED): ("5730", "5749"),
}
ANCHORS = {
	("SKR03", facts.GRANTED): ("8400", "8300", "8200"),
	("SKR03", facts.RECEIVED): ("3200", "3400", "3100"),
	("SKR04", facts.GRANTED): ("4400", "4300", "4200"),
	("SKR04", facts.RECEIVED): ("5400", "5200", "5100"),
}
# A tax account only one of the two charts has, to tell them apart when the company names no chart.
MARKERS = {"SKR03": "1776", "SKR04": "3806"}


@dataclass(frozen=True)
class ProposedRow:
	side: str
	match_by: str
	tax_account: str = ""
	item_account: str = ""
	discount_account: str = ""
	use_item_account: bool = False


@dataclass(frozen=True)
class MissingAccount:
	"""A discount account the chart lacks: its ``number`` and ``name``, the ``key`` account it would serve, and
	the group it belongs in, "" when none was found. ``disabled`` names an account with that number that exists but
	is disabled: it is to be enabled rather than created."""

	side: str
	number: str
	name: str
	key: str
	parent: str
	disabled: str = ""


@dataclass(frozen=True)
class Proposal:
	"""What "Propose discount accounts" would add: the chart it recognised (None when it recognised none), the
	rows whose accounts all exist, and the discount accounts missing for the others."""

	chart: str | None
	rows: tuple[ProposedRow, ...]
	missing: tuple[MissingAccount, ...]


def _number(account: ChartAccount) -> str:
	return "".join(account.number.split())


def chart_of(chart_of_accounts: str, accounts: Iterable[ChartAccount]) -> str | None:
	"""SKR03 or SKR04, from the chart the company was set up with, or else from its tax accounts."""
	for chart in DEFAULTS:
		if chart in (chart_of_accounts or "").upper():
			return chart
	numbers = {_number(account) for account in accounts}
	found = [chart for chart, marker in MARKERS.items() if marker in numbers]
	return found[0] if len(found) == 1 else None


def _parent(chart: str, side: str, accounts: Sequence[ChartAccount]) -> str:
	low, high = SIBLINGS[(chart, side)]
	for account in accounts:
		if not account.is_group and low <= _number(account) <= high and len(_number(account)) == len(low):
			return account.parent
	by_number = {_number(account): account for account in accounts}
	for number in ANCHORS[(chart, side)]:
		if number in by_number:
			return by_number[number].parent
	return ""


def propose(
	chart_of_accounts: str, accounts: Sequence[ChartAccount], existing: Iterable[tuple[str, str]]
) -> Proposal:
	"""The default rows of the company's chart whose key account the company has and that the table does not have
	yet for that side; a row the person made is never replaced. A row is proposed only when its discount account
	exists too; otherwise the discount account is listed as missing, and nothing is created."""
	chart = chart_of(chart_of_accounts, accounts)
	if chart is None:
		return Proposal(None, (), ())
	leaves = {_number(a): a for a in accounts if _number(a) and not a.is_group}
	usable = {number: a for number, a in leaves.items() if not a.disabled}
	taken = set(existing)
	rows, missing = [], []
	for default in DEFAULTS[chart]:
		key = usable.get(default.key)
		if key is None or (default.side, key.name) in taken:
			continue
		match_by = facts.BY_TAX_ACCOUNT if default.by_tax else facts.BY_ACCOUNT_WITHOUT_TAX
		keyed = {"tax_account" if default.by_tax else "item_account": key.name}
		if not default.discount:
			rows.append(ProposedRow(default.side, match_by, use_item_account=True, **keyed))
		elif default.discount in usable:
			rows.append(
				ProposedRow(default.side, match_by, discount_account=usable[default.discount].name, **keyed)
			)
		else:
			parent = _parent(chart, default.side, accounts)
			disabled = leaves[default.discount].name if default.discount in leaves else ""
			missing.append(
				MissingAccount(default.side, default.discount, default.name, key.name, parent, disabled)
			)
	return Proposal(chart, tuple(rows), tuple(missing))


def regime_note(marked: bool, today: str) -> str | None:
	"""The note of the settings form on a site with ERP-Germany, ``today`` being the taxation ERP-Germany gives for
	today and ``marked`` the box "Taxed on payments received", which is not read there: an ERP-Germany that does not
	give the tax regime, no tax regime recorded for today (with the mark, a request to remove it once recorded), or
	a mark that ERP-Germany contradicts; None when there is nothing to say."""
	if today == facts.TAX_REGIME_APP_TOO_OLD:
		return TAX_REGIME_APP_TOO_OLD
	if today == facts.TAX_REGIME_APP_FAILED:
		return TAX_REGIME_APP_FAILED
	if today == facts.TAXATION_UNKNOWN:
		return MARK_NOT_RECORDED if marked else NOT_RECORDED
	if today == facts.AGREED_CONSIDERATION and marked:
		return MARK_CONFLICT
	return None


# The pairs of accounts between which a company taxed on payments received (section 20 UStG) transfers its output
# tax as payments come in (section 13 (1) no. 1 (b) UStG): the account of the tax not yet due and the account of
# the tax due, at 19 % and 7 %, as the charts of accounts SKR 03 and SKR 04 number and name them. The charts name no
# due account for the other accounts of tax not yet due (1760, 1762, 1764 and 3810, 3812, 3814), so none is proposed.
VAT_TRANSFER_DEFAULTS = {
	"SKR03": (
		("1766", "1776", "Umsatzsteuer nicht fällig 19 %", "Umsatzsteuer 19 %"),
		("1761", "1771", "Umsatzsteuer nicht fällig 7 %", "Umsatzsteuer 7 %"),
	),
	"SKR04": (
		("3816", "3806", "Umsatzsteuer nicht fällig 19 %", "Umsatzsteuer 19 %"),
		("3811", "3801", "Umsatzsteuer nicht fällig 7 %", "Umsatzsteuer 7 %"),
	),
}


@dataclass(frozen=True)
class VatTransferProposedRow:
	not_due_account: str
	due_account: str


@dataclass(frozen=True)
class VatTransferMissing:
	"""An account of a pair the chart lacks: its ``number`` and ``name`` and the group it belongs in, "" when none
	was found. ``disabled`` names an account with that number that exists but is disabled."""

	number: str
	name: str
	parent: str
	disabled: str = ""


@dataclass(frozen=True)
class VatTransferProposal:
	"""What "Propose VAT transfer accounts" would add: the chart it recognised (None when it recognised none), the
	pairs whose accounts both exist, and the accounts missing for the others."""

	chart: str | None
	rows: tuple[VatTransferProposedRow, ...]
	missing: tuple[VatTransferMissing, ...]


def propose_vat_transfer_accounts(
	chart_of_accounts: str, accounts: Sequence[ChartAccount], existing: Iterable[str]
) -> VatTransferProposal:
	"""The pairs of the company's chart that the table does not have yet, recognised as the discount accounts are
	(chart_of). A pair one of whose accounts the table already names is left out, so that no row is replaced and no
	account goes into a second pair. A pair is proposed only when both its accounts exist; otherwise the missing
	ones are listed with their number, name and group, next to the other tax accounts of the pairs, and nothing is
	created."""
	chart = chart_of(chart_of_accounts, accounts)
	if chart is None:
		return VatTransferProposal(None, (), ())
	leaves = {_number(a): a for a in accounts if _number(a) and not a.is_group}
	usable = {number: a for number, a in leaves.items() if not a.disabled}
	defaults = VAT_TRANSFER_DEFAULTS[chart]
	numbers = [number for row in defaults for number in row[:2]]
	near = next((usable[number].parent for number in numbers if number in usable), "")
	taken = set(existing)
	rows, missing = [], []
	for not_due, due, *names in defaults:
		found = [usable.get(number) for number in (not_due, due)]
		if any(account is not None and account.name in taken for account in found):
			continue
		if all(found):
			rows.append(VatTransferProposedRow(found[0].name, found[1].name))
			continue
		for number, name, account, other in zip((not_due, due), names, found, reversed(found), strict=True):
			if account is None:
				parent = other.parent if other is not None else near
				disabled = leaves[number].name if number in leaves else ""
				missing.append(VatTransferMissing(number, name, parent, disabled))
	return VatTransferProposal(chart, tuple(rows), tuple(missing))
