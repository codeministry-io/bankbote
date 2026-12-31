"""The rules of the Reconciliation Settings of a company, without a bench."""

from decimal import Decimal
from unittest import TestCase

from bankbote.reconciliation import facts, safe_pattern, settings
from bankbote.reconciliation.settings import Account, ChartAccount, DiscountRow, Refused, VatTransferRow

COMPANY = "Bankbote Nord GmbH"


def account(**values) -> Account:
	defaults = {
		"name": "1360 Geldtransit - BBN",
		"company": COMPANY,
		"is_group": False,
		"disabled": False,
		"account_type": "",
		"root_type": "Asset",
	}
	return Account(**(defaults | values))


class AccountTest(TestCase):
	def assert_refused(self, check, chosen: Account, message: str, *arguments: str):
		with self.assertRaises(Refused) as refused:
			check(chosen, COMPANY)
		self.assertEqual((refused.exception.message, refused.exception.arguments), (message, arguments))

	def test_a_transit_account_of_the_company_that_is_an_asset_of_no_special_kind_is_taken(self):
		for account_type in ("", None):
			with self.subTest(account_type=account_type):
				self.assertIsNone(settings.check_transit_account(account(account_type=account_type), COMPANY))

	def test_a_transit_account_of_a_kind_money_in_transit_cannot_be_is_refused_when_chosen(self):
		for account_type in sorted(settings.NOT_A_TRANSIT_ACCOUNT - settings.BANK_OR_CASH):
			with self.subTest(account_type=account_type):
				chosen = account(account_type=account_type)
				self.assert_refused(
					settings.check_transit_account,
					chosen,
					settings.TRANSIT_OF_ANOTHER_KIND,
					chosen.name,
					account_type,
				)
		chosen = account(root_type="Liability")
		self.assert_refused(
			settings.check_transit_account, chosen, settings.TRANSIT_NOT_AN_ASSET, chosen.name
		)

	def test_a_transit_account_saved_before_the_rule_is_kept_with_a_warning(self):
		self.assertEqual(
			settings.check_transit_account(account(account_type="Payable"), COMPANY, kept=True),
			(settings.TRANSIT_OF_ANOTHER_KIND, ("1360 Geldtransit - BBN", "Payable")),
		)
		self.assertEqual(
			settings.check_transit_account(account(root_type="Liability"), COMPANY, kept=True),
			(settings.TRANSIT_NOT_AN_ASSET, ("1360 Geldtransit - BBN",)),
		)
		self.assertIsNone(settings.check_transit_account(account(), COMPANY, kept=True))
		chosen = account(account_type="Bank")
		with self.assertRaises(Refused):
			settings.check_transit_account(chosen, COMPANY, kept=True)

	def test_the_kinds_include_those_of_a_counter_account(self):
		self.assertLessEqual(
			{"Tax", "Receivable", "Payable", "Bank", "Cash", "Stock"}, settings.NOT_A_TRANSIT_ACCOUNT
		)
		self.assertIn("Fixed Asset", settings.NOT_A_TRANSIT_ACCOUNT)

	def test_a_transit_account_of_type_bank_or_cash_is_refused(self):
		for account_type in ("Bank", "Cash"):
			with self.subTest(account_type=account_type):
				chosen = account(account_type=account_type)
				self.assert_refused(
					settings.check_transit_account, chosen, settings.TRANSIT_IS_BANK_OR_CASH, chosen.name
				)

	def test_an_expense_account_of_the_company_is_taken_as_fee_account(self):
		settings.check_fee_account(account(name="4970 Bankgebühren - BBN", root_type="Expense"), COMPANY)

	def test_a_tax_account_is_no_fee_account(self):
		chosen = account(root_type="Expense", account_type="Tax")
		self.assert_refused(settings.check_fee_account, chosen, settings.FEE_IS_A_TAX_ACCOUNT, chosen.name)

	def test_a_fee_account_that_is_no_expense_account_is_refused(self):
		for root_type in ("Asset", "Liability", "Income", "Equity", None):
			with self.subTest(root_type=root_type):
				chosen = account(root_type=root_type)
				self.assert_refused(
					settings.check_fee_account, chosen, settings.FEE_NOT_AN_EXPENSE, chosen.name
				)

	def test_either_account_of_another_company_is_refused(self):
		for check, root_type in (
			(settings.check_transit_account, "Asset"),
			(settings.check_fee_account, "Expense"),
		):
			with self.subTest(check=check.__name__):
				chosen = account(company="Bankbote Süd GmbH", root_type=root_type)
				self.assert_refused(check, chosen, settings.ACCOUNT_OF_ANOTHER_COMPANY, chosen.name, COMPANY)

	def test_either_group_account_is_refused(self):
		for check, root_type in (
			(settings.check_transit_account, "Asset"),
			(settings.check_fee_account, "Expense"),
		):
			with self.subTest(check=check.__name__):
				chosen = account(is_group=True, root_type=root_type)
				self.assert_refused(check, chosen, settings.ACCOUNT_IS_A_GROUP, chosen.name)

	def test_either_disabled_account_is_refused(self):
		for check, root_type in (
			(settings.check_transit_account, "Asset"),
			(settings.check_fee_account, "Expense"),
		):
			with self.subTest(check=check.__name__):
				chosen = account(disabled=True, root_type=root_type)
				self.assert_refused(check, chosen, settings.ACCOUNT_IS_DISABLED, chosen.name)

	def test_the_company_is_checked_before_the_kind_of_account(self):
		chosen = account(company="Bankbote Süd GmbH", is_group=True, account_type="Bank")
		self.assert_refused(
			settings.check_transit_account, chosen, settings.ACCOUNT_OF_ANOTHER_COMPANY, chosen.name, COMPANY
		)


class TransferWindowTest(TestCase):
	def test_one_to_thirty_one_days_are_taken(self):
		for days in (1, 5, 31):
			with self.subTest(days=days):
				self.assertEqual(settings.transfer_window_days(days), days)

	def test_anything_else_is_refused(self):
		for days in (0, -1, 32, 365, None, True, 5.0, "5"):
			with self.subTest(days=days), self.assertRaises(Refused) as refused:
				settings.transfer_window_days(days)
			self.assertEqual(refused.exception.message, settings.WINDOW_INVALID)
			self.assertEqual(refused.exception.arguments, ())

	def test_the_default_lies_in_the_window(self):
		self.assertEqual(settings.transfer_window_days(settings.DEFAULT_WINDOW_DAYS), 5)


class PatternTest(TestCase):
	def test_no_pattern_is_none(self):
		for value in (None, "", "   "):
			with self.subTest(value=value):
				self.assertIsNone(settings.invoice_pattern(value))

	def test_a_valid_pattern_is_kept_without_surrounding_blanks(self):
		self.assertEqual(settings.invoice_pattern(r" RE-\d{4}-\d{4} "), r"RE-\d{4}-\d{4}")
		self.assertEqual(
			settings.invoice_pattern(r"ER\s?\d+|RE-[0-9]{2,6}"),
			r"ER\s?\d+|RE-[0-9]{2,6}",
		)

	def test_a_pattern_outside_the_safe_subset_of_the_family_is_refused_with_what_is_allowed(self):
		for pattern, reason in (
			(r"(?i)ER\s?\d+", "the match ignores case"),
			(r"RE-(\d{4})", r"RE-\d+|AR-\d+"),
			(r"\bRE\d+", "stands on its own"),
			("RE\\d{60}", "a repetition is at most 50"),
		):
			with self.subTest(pattern=pattern), self.assertRaises(Refused) as refused:
				settings.invoice_pattern(pattern)
			self.assertEqual(refused.exception.message, settings.PATTERN_OUTSIDE_SUBSET)
			self.assertEqual(refused.exception.arguments[0], pattern)
			self.assertIn(reason, str(refused.exception.arguments[1]))

	def test_the_reason_outside_the_subset_is_a_sentence_the_app_translates_on_its_own(self):
		with self.assertRaises(Refused) as refused:
			settings.invoice_pattern("RE\\d{60}")
		reason = refused.exception.arguments[1]
		self.assertEqual(
			reason,
			settings.Sentence(safe_pattern.MESSAGES[safe_pattern.REPETITION_TOO_LARGE], (("limit", "50"),)),
		)
		self.assertEqual(str(reason), "a repetition is at most 50")

	def test_the_matcher_alone_decides_what_a_pattern_may_be(self):
		self.assertEqual(settings.invoice_pattern(r"[\d-z]"), r"[\d-z]")
		with self.assertRaises(Refused) as refused:
			settings.invoice_pattern(r"RE-(\d")
		self.assertEqual(refused.exception.message, settings.PATTERN_OUTSIDE_SUBSET)
		self.assertEqual(
			refused.exception.arguments,
			(r"RE-(\d", settings.Sentence(safe_pattern.MESSAGES[safe_pattern.GROUP])),
		)

	def test_a_pattern_that_also_matches_an_empty_text_is_taken(self):
		"""An invoice number must match the pattern completely before it is looked for in a text (facts.Settings),
		and no invoice number is empty, so such a pattern does no harm."""
		for pattern in (r"\d*", r"RE-?\d*"):
			with self.subTest(pattern=pattern):
				self.assertEqual(settings.invoice_pattern(pattern), pattern)

	def test_the_settings_of_the_rules_are_those_of_the_candidate_search(self):
		"""What the rules accept, the frozen settings of the candidate search accept too."""
		self.assertEqual(
			facts.Settings(
				transfer_window_days=settings.transfer_window_days(31),
				sales_invoice_pattern=settings.invoice_pattern(r"RE-\d{4}-\d{4}"),
				purchase_invoice_pattern=settings.invoice_pattern(r"\d*"),
			).transfer_window_days,
			31,
		)


class MessagesTest(TestCase):
	def test_every_message_is_listed_once(self):
		named = {value for name, value in vars(settings).items() if name.isupper() and isinstance(value, str)}
		self.assertEqual(sorted(named), sorted(settings.MESSAGES))
		self.assertEqual(len(settings.MESSAGES), len(set(settings.MESSAGES)))

	def test_a_refusal_reads_as_its_message(self):
		refused = Refused(settings.ACCOUNT_IS_A_GROUP, "1360 Geldtransit - BBN")
		self.assertEqual(str(refused), settings.ACCOUNT_IS_A_GROUP)


def tax(number: str = "1776", **values) -> Account:
	return account(
		**{"name": f"{number} - Umsatzsteuer - BBN", "account_type": "Tax", "root_type": "Liability"} | values
	)


def income(number: str = "8125", **values) -> Account:
	return account(**{"name": f"{number} - Erlöse - BBN", "account_type": "", "root_type": "Income"} | values)


def expense(number: str = "3120", **values) -> Account:
	return account(
		**{"name": f"{number} - Aufwand - BBN", "account_type": "", "root_type": "Expense"} | values
	)


def skonto(number: str = "8736", **values) -> Account:
	return account(
		**{
			"name": f"{number} - Gewährte Skonti - BBN",
			"account_type": "",
			"root_type": "Income",
			"account_number": number,
			"account_currency": "EUR",
		}
		| values
	)


def row(number: int = 1, **values) -> DiscountRow:
	defaults = {
		"side": facts.GRANTED,
		"match_by": facts.BY_TAX_ACCOUNT,
		"tax_account": tax(),
		"discount_account": skonto(),
	}
	return DiscountRow(number=number, **(defaults | values))


class DiscountAccountsTest(TestCase):
	def checked(self, *rows: DiscountRow):
		return settings.discount_accounts(rows, COMPANY, "EUR")

	def assert_refused(self, rows, message: str, *arguments: str):
		with self.assertRaises(Refused) as refused:
			self.checked(*rows)
		self.assertEqual((refused.exception.message, refused.exception.arguments), (message, arguments))

	def test_rows_keyed_by_a_tax_account_or_an_account_without_tax(self):
		found = self.checked(
			row(),
			row(
				2,
				match_by=facts.BY_ACCOUNT_WITHOUT_TAX,
				tax_account=None,
				item_account=income(),
				discount_account=skonto("8743"),
			),
			row(
				3,
				side=facts.RECEIVED,
				tax_account=tax("1576", root_type="Asset"),
				discount_account=skonto("3736", root_type="Expense"),
			),
			row(
				4, side=facts.RECEIVED, tax_account=tax("1787"), discount_account=None, use_item_account=True
			),
			row(
				5,
				side=facts.RECEIVED,
				match_by=facts.BY_ACCOUNT_WITHOUT_TAX,
				tax_account=None,
				item_account=expense("3400"),
				discount_account=skonto("3736", root_type="Expense"),
			),
		)
		self.assertEqual(
			found,
			(
				facts.DiscountAccount(
					facts.GRANTED,
					tax_account="1776 - Umsatzsteuer - BBN",
					discount_account="8736 - Gewährte Skonti - BBN",
				),
				facts.DiscountAccount(
					facts.GRANTED,
					item_account="8125 - Erlöse - BBN",
					discount_account="8743 - Gewährte Skonti - BBN",
				),
				facts.DiscountAccount(
					facts.RECEIVED,
					tax_account="1576 - Umsatzsteuer - BBN",
					discount_account="3736 - Gewährte Skonti - BBN",
				),
				facts.DiscountAccount(
					facts.RECEIVED, tax_account="1787 - Umsatzsteuer - BBN", use_item_account=True
				),
				facts.DiscountAccount(
					facts.RECEIVED,
					item_account="3400 - Aufwand - BBN",
					discount_account="3736 - Gewährte Skonti - BBN",
				),
			),
		)
		self.assertEqual(self.checked(), ())

	def test_a_tax_account_without_the_account_type_tax_is_taken(self):
		"""ERPNext's SKR04 chart gives 3837 and 3808 no account type."""
		self.assertEqual(len(self.checked(row(tax_account=tax("3837", account_type="")))), 1)

	def test_a_row_needs_its_side_its_kind_its_key_and_its_discount_account(self):
		for values, message in (
			({"side": ""}, settings.DISCOUNT_ROW_SIDE),
			({"side": "Sideways"}, settings.DISCOUNT_ROW_SIDE),
			({"match_by": ""}, settings.DISCOUNT_ROW_MATCH),
			({"tax_account": None}, settings.DISCOUNT_ROW_TAX_ACCOUNT),
			({"match_by": facts.BY_ACCOUNT_WITHOUT_TAX}, settings.DISCOUNT_ROW_ITEM_ACCOUNT),
			({"discount_account": None}, settings.DISCOUNT_ROW_ACCOUNT),
		):
			with self.subTest(message=message, values=values):
				self.assert_refused([row(7, **values)], message, "7")

	def test_booking_on_the_line_is_only_for_discounts_received_keyed_by_a_tax_account(self):
		self.assert_refused(
			[row(2, discount_account=None, use_item_account=True)], settings.LINE_ACCOUNT_ONLY_RECEIVED, "2"
		)
		self.assert_refused(
			[
				row(
					3,
					side=facts.RECEIVED,
					match_by=facts.BY_ACCOUNT_WITHOUT_TAX,
					item_account=expense(),
					use_item_account=True,
				)
			],
			settings.LINE_ACCOUNT_NEEDS_TAX_ACCOUNT,
			"3",
		)

	def test_a_side_and_an_account_have_one_row(self):
		self.assert_refused(
			[row(1), row(2, side=facts.RECEIVED), row(3)],
			settings.DISCOUNT_ROW_TWICE,
			"1",
			"3",
			"1776 - Umsatzsteuer - BBN",
		)

	def test_every_account_belongs_to_the_company_is_no_group_and_is_in_use(self):
		for field in ("tax_account", "discount_account"):
			for values, message, extra in (
				({"company": "Bankbote Süd GmbH"}, settings.ACCOUNT_OF_ANOTHER_COMPANY, (COMPANY,)),
				({"is_group": True}, settings.ACCOUNT_IS_A_GROUP, ()),
				({"disabled": True}, settings.ACCOUNT_IS_DISABLED, ()),
			):
				with self.subTest(field=field, message=message):
					chosen = (tax if field == "tax_account" else skonto)(**values)
					self.assert_refused([row(**{field: chosen})], message, chosen.name, *extra)
		chosen = income(is_group=True)
		self.assert_refused(
			[row(match_by=facts.BY_ACCOUNT_WITHOUT_TAX, item_account=chosen)],
			settings.ACCOUNT_IS_A_GROUP,
			chosen.name,
		)

	def test_the_tax_account_is_a_balance_sheet_account_but_no_bank_cash_receivable_or_payable(self):
		for values in (
			{"root_type": "Income"},
			{"root_type": "Expense"},
			{"root_type": None},
			{"account_type": "Bank", "root_type": "Asset"},
			{"account_type": "Cash", "root_type": "Asset"},
			{"account_type": "Receivable", "root_type": "Asset"},
			{"account_type": "Payable", "root_type": "Liability"},
		):
			with self.subTest(values=values):
				chosen = tax(**values)
				self.assert_refused([row(tax_account=chosen)], settings.NOT_A_TAX_ACCOUNT, chosen.name)

	def test_the_account_without_tax_is_income_for_granted_and_expense_for_received(self):
		chosen = expense()
		self.assert_refused(
			[row(match_by=facts.BY_ACCOUNT_WITHOUT_TAX, item_account=chosen)],
			settings.NOT_AN_INCOME_ACCOUNT,
			chosen.name,
		)
		chosen = income()
		self.assert_refused(
			[row(side=facts.RECEIVED, match_by=facts.BY_ACCOUNT_WITHOUT_TAX, item_account=chosen)],
			settings.NOT_AN_EXPENSE_ACCOUNT,
			chosen.name,
		)

	def test_the_discount_account_is_income_or_expense_of_no_type_for_money_or_tax(self):
		for values in (
			{"root_type": "Asset"},
			{"root_type": "Liability"},
			{"account_type": "Tax"},
			{"account_type": "Bank"},
			{"account_type": "Cash"},
			{"account_type": "Receivable"},
			{"account_type": "Payable"},
		):
			with self.subTest(values=values):
				chosen = skonto(**values)
				self.assert_refused(
					[row(discount_account=chosen)], settings.NOT_A_DISCOUNT_ACCOUNT, chosen.name
				)
		self.assertEqual(
			len(
				self.checked(
					row(discount_account=skonto(account_type="Expense Account", root_type="Expense"))
				)
			),
			1,
		)

	def test_the_discount_account_carries_its_number(self):
		for number in ("", "  "):
			with self.subTest(number=number):
				chosen = skonto(account_number=number)
				self.assert_refused(
					[row(discount_account=chosen)], settings.DISCOUNT_ACCOUNT_WITHOUT_NUMBER, chosen.name
				)

	def test_the_discount_account_is_kept_in_the_company_currency(self):
		chosen = skonto(account_currency="USD")
		self.assert_refused(
			[row(discount_account=chosen)], settings.DISCOUNT_ACCOUNT_CURRENCY, chosen.name, "USD", "EUR"
		)
		self.assertEqual(len(self.checked(row(discount_account=skonto(account_currency="")))), 1)

	def test_warns_of_a_discount_account_whose_number_stands_for_no_single_rate(self):
		rows = [
			row(1, discount_account=skonto("8730")),
			row(2, discount_account=skonto(" 3151 ")),
			row(3),
			row(
				4, side=facts.RECEIVED, tax_account=tax("1787"), discount_account=None, use_item_account=True
			),
		]
		self.assertEqual(
			settings.discount_warnings(rows),
			(
				(settings.DISCOUNT_ACCOUNT_WITHOUT_RATE, ("8730 - Gewährte Skonti - BBN", "8730")),
				(settings.DISCOUNT_ACCOUNT_WITHOUT_RATE, (" 3151  - Gewährte Skonti - BBN", "3151")),
			),
		)


def chart_account(number: str, parent: str = "", **values) -> ChartAccount:
	return ChartAccount(name=f"{number} - Konto - BBN", number=number, parent=parent, **values)


# ERPNext's SKR03 chart with numbers has the tax accounts and revenue accounts, and no discount account.
SKR03_ACCOUNTS = (
	chart_account("1776", "Umsatzsteuer - BBN"),
	chart_account("1771", "Umsatzsteuer - BBN"),
	chart_account("1576", "Abziehbare Vorsteuer - BBN"),
	chart_account("1571", "Abziehbare Vorsteuer - BBN"),
	chart_account("1577", "Abziehbare Vorsteuer - BBN"),
	chart_account("1787", "Umsatzsteuer - BBN"),
	chart_account("8400", "Erlöskonten 8 - BBN"),
	chart_account("3200", "Aufwendungen 2/4 - BBN"),
)


class ProposalTest(TestCase):
	def test_t30_a_skr03_company_without_discount_accounts_gets_the_list_of_the_missing_ones(self):
		proposal = settings.propose("SKR03 mit Kontonummern", SKR03_ACCOUNTS, ())
		self.assertEqual(proposal.chart, "SKR03")
		self.assertEqual(
			proposal.rows,
			(
				settings.ProposedRow(
					facts.RECEIVED,
					facts.BY_TAX_ACCOUNT,
					tax_account="1787 - Konto - BBN",
					use_item_account=True,
				),
			),
		)
		self.assertEqual(
			[(m.side, m.number, m.name, m.key, m.parent) for m in proposal.missing],
			[
				(facts.GRANTED, "8736", "Gew. Skonti 19 % USt", "1776 - Konto - BBN", "Erlöskonten 8 - BBN"),
				(facts.GRANTED, "8731", "Gew. Skonti 7 % USt", "1771 - Konto - BBN", "Erlöskonten 8 - BBN"),
				(
					facts.RECEIVED,
					"3736",
					"Erh. Skonti 19 % Vorsteuer",
					"1576 - Konto - BBN",
					"Aufwendungen 2/4 - BBN",
				),
				(
					facts.RECEIVED,
					"3731",
					"Erh. Skonti 7 % Vorsteuer",
					"1571 - Konto - BBN",
					"Aufwendungen 2/4 - BBN",
				),
			],
		)

	def test_proposes_a_row_whose_accounts_both_exist_and_puts_a_missing_one_next_to_its_siblings(self):
		accounts = (
			chart_account("3806", "Umsatzsteuer (Gruppe) - BBN"),
			chart_account("3801", "Umsatzsteuer (Gruppe) - BBN"),
			chart_account("4125", "Steuerfreie Umsätze - BBN"),
			chart_account("4290", "Umsatzerlöse - BBN"),
			chart_account("4736", "Gewährte Skonti (Gruppe) - BBN"),
			chart_account("4743", "Gewährte Skonti (Gruppe) - BBN"),
			chart_account("1406", "Abziehbare Vorsteuer (Gruppe) - BBN"),
			chart_account("3837", "Umsatzsteuer (Gruppe) - BBN"),
			chart_account("5400", "Wareneingang (Gruppe) - BBN"),
			chart_account("5731", "Erhaltene Skonti (Gruppe) - BBN", disabled=True),
			chart_account("1401", "Abziehbare Vorsteuer (Gruppe) - BBN"),
		)
		proposal = settings.propose("", accounts, ())
		self.assertEqual(proposal.chart, "SKR04")
		self.assertEqual(
			[
				(r.side, r.match_by, r.tax_account or r.item_account, r.discount_account, r.use_item_account)
				for r in proposal.rows
			],
			[
				(facts.GRANTED, facts.BY_TAX_ACCOUNT, "3806 - Konto - BBN", "4736 - Konto - BBN", False),
				(
					facts.GRANTED,
					facts.BY_ACCOUNT_WITHOUT_TAX,
					"4125 - Konto - BBN",
					"4743 - Konto - BBN",
					False,
				),
				(facts.RECEIVED, facts.BY_TAX_ACCOUNT, "3837 - Konto - BBN", "", True),
			],
		)
		self.assertEqual(
			[(m.number, m.parent, m.disabled) for m in proposal.missing],
			[
				("4731", "Gewährte Skonti (Gruppe) - BBN", ""),
				("4734", "Gewährte Skonti (Gruppe) - BBN", ""),
				("5736", "Erhaltene Skonti (Gruppe) - BBN", ""),
				("5731", "Erhaltene Skonti (Gruppe) - BBN", "5731 - Konto - BBN"),
			],
		)

	def test_never_replaces_a_row_the_person_made(self):
		existing = ((facts.GRANTED, "1776 - Konto - BBN"), (facts.RECEIVED, "1787 - Konto - BBN"))
		proposal = settings.propose("SKR03 mit Kontonummern", SKR03_ACCOUNTS, existing)
		self.assertEqual(proposal.rows, ())
		self.assertEqual([m.number for m in proposal.missing], ["8731", "3736", "3731"])

	def test_a_group_or_a_disabled_account_is_no_key_and_a_missing_group_leaves_the_parent_open(self):
		accounts = (
			chart_account("1776", "Umsatzsteuer - BBN", is_group=True),
			chart_account("1771", "Umsatzsteuer - BBN", disabled=True),
			chart_account("1576", "Vorsteuer - BBN"),
			chart_account("3731", "Erhaltene Skonti - BBN", is_group=True),
		)
		proposal = settings.propose("SKR03", accounts, ())
		self.assertEqual([(m.number, m.parent) for m in proposal.missing], [("3736", "")])
		accounts = (chart_account("1576", "Vorsteuer - BBN"), chart_account("3200", "Aufwendungen - BBN"))
		self.assertEqual(
			[m.parent for m in settings.propose("SKR03", accounts, ()).missing], ["Aufwendungen - BBN"]
		)

	def test_the_chart_is_the_one_the_company_was_set_up_with_or_else_the_one_of_its_tax_accounts(self):
		self.assertEqual(settings.chart_of("SKR04 mit Kontonummern", SKR03_ACCOUNTS), "SKR04")
		self.assertEqual(settings.chart_of("skr03", ()), "SKR03")
		self.assertEqual(settings.chart_of(None, (chart_account(" 17 76"),)), "SKR03")
		self.assertEqual(settings.chart_of("Standard", (chart_account("3806"),)), "SKR04")
		self.assertIsNone(settings.chart_of("Standard", (chart_account("1776"), chart_account("3806"))))
		self.assertIsNone(settings.chart_of("Standard", ()))
		self.assertEqual(settings.propose("Standard", (), ()), settings.Proposal(None, (), ()))

	def test_the_defaults_of_both_charts(self):
		self.assertEqual(
			{
				chart: [(r.side, r.key, r.by_tax, r.discount) for r in rows]
				for chart, rows in settings.DEFAULTS.items()
			},
			{
				"SKR03": [
					(facts.GRANTED, "1776", True, "8736"),
					(facts.GRANTED, "1771", True, "8731"),
					(facts.GRANTED, "1778", True, "8748"),
					(facts.GRANTED, "1777", True, "8746"),
					(facts.GRANTED, "8125", False, "8743"),
					(facts.GRANTED, "8336", False, "8742"),
					(facts.GRANTED, "8337", False, "8741"),
					(facts.GRANTED, "8335", False, "8738"),
					(facts.GRANTED, "8290", False, "8734"),
					(facts.RECEIVED, "1576", True, "3736"),
					(facts.RECEIVED, "1571", True, "3731"),
					(facts.RECEIVED, "1774", True, "3748"),
					(facts.RECEIVED, "1772", True, "3746"),
					(facts.RECEIVED, "1787", True, ""),
				],
				"SKR04": [
					(facts.GRANTED, "3806", True, "4736"),
					(facts.GRANTED, "3801", True, "4731"),
					(facts.GRANTED, "3808", True, "4748"),
					(facts.GRANTED, "3807", True, "4746"),
					(facts.GRANTED, "4125", False, "4743"),
					(facts.GRANTED, "4336", False, "4742"),
					(facts.GRANTED, "4337", False, "4741"),
					(facts.GRANTED, "4335", False, "4738"),
					(facts.GRANTED, "4290", False, "4734"),
					(facts.RECEIVED, "1406", True, "5736"),
					(facts.RECEIVED, "1401", True, "5731"),
					(facts.RECEIVED, "3804", True, "5748"),
					(facts.RECEIVED, "3802", True, "5746"),
					(facts.RECEIVED, "3837", True, ""),
				],
			},
		)

	def test_every_name_fits_into_an_account_name_with_its_number_and_an_abbreviation(self):
		"""ERPNext names an account "number - name - abbreviation", at most 140 characters."""
		for rows in settings.DEFAULTS.values():
			for default in rows:
				with self.subTest(number=default.discount):
					self.assertEqual(bool(default.name), bool(default.discount))
					self.assertLessEqual(len(f"{default.discount} - {default.name} - ABCDEFGHIJ"), 140)


class RegimeNoteTest(TestCase):
	"""The note of the settings form on a site where ERP-Germany records the tax regime, for today."""

	def test_says_what_keeps_a_discount_from_being_booked_today_ticked_or_not(self):
		cases = (
			(False, facts.TAXATION_UNKNOWN, settings.NOT_RECORDED),
			(True, facts.TAXATION_UNKNOWN, settings.MARK_NOT_RECORDED),
			(True, facts.AGREED_CONSIDERATION, settings.MARK_CONFLICT),
			(False, facts.AGREED_CONSIDERATION, None),
			(True, facts.RECEIVED_CONSIDERATION, None),
			(False, facts.RECEIVED_CONSIDERATION, None),
			(False, facts.TAX_REGIME_APP_TOO_OLD, settings.TAX_REGIME_APP_TOO_OLD),
			(True, facts.TAX_REGIME_APP_TOO_OLD, settings.TAX_REGIME_APP_TOO_OLD),
			(False, facts.TAX_REGIME_APP_FAILED, settings.TAX_REGIME_APP_FAILED),
		)
		for marked, today, expected in cases:
			with self.subTest(marked=marked, today=today):
				self.assertEqual(settings.regime_note(marked, today), expected)


def not_due(number: str = "1766", rate=19.0, **values) -> Account:
	return tax(number, **{"name": f"{number} - Umsatzsteuer nicht fällig - BBN", "tax_rate": rate} | values)


def due(number: str = "1776", rate=19.0, **values) -> Account:
	return tax(number, **{"tax_rate": rate} | values)


def pair_row(number: int = 1, **values) -> VatTransferRow:
	return VatTransferRow(number=number, **({"not_due_account": not_due(), "due_account": due()} | values))


class VatTransferAccountsTest(TestCase):
	"""The rules of the pairs of accounts whose tax a payment transfers from not yet due to due (section 20
	UStG); they are used where ERP-Germany records the tax regime, and required while it is received consideration."""

	def checked(self, *rows: VatTransferRow):
		return settings.vat_transfer_accounts(rows, COMPANY, used=True, required=True)

	def assert_refused(self, rows, message: str, *arguments: str):
		with self.assertRaises(Refused) as refused:
			self.checked(*rows)
		self.assertEqual((refused.exception.message, refused.exception.arguments), (message, arguments))

	def test_the_pairs_of_skr03_and_skr04_are_taken_with_their_rate(self):
		rows = (
			pair_row(1),
			pair_row(2, not_due_account=not_due("1761", 7.0), due_account=due("1771", 7.0)),
		)
		self.assertEqual(
			self.checked(*rows),
			(
				facts.VatTransferPair(
					"1766 - Umsatzsteuer nicht fällig - BBN", "1776 - Umsatzsteuer - BBN", Decimal("19.0")
				),
				facts.VatTransferPair(
					"1761 - Umsatzsteuer nicht fällig - BBN", "1771 - Umsatzsteuer - BBN", Decimal("7.0")
				),
			),
		)

	def test_received_consideration_without_a_pair_is_refused_and_names_the_table_and_the_proposal(self):
		self.assert_refused((), settings.VAT_TRANSFER_PAIRS_REQUIRED)
		for words in ("VAT transfer accounts", "Propose VAT transfer accounts"):
			with self.subTest(words=words):
				self.assertIn(words, settings.VAT_TRANSFER_PAIRS_REQUIRED)
		self.assertIn(settings.VAT_TRANSFER_PAIRS_REQUIRED, settings.MESSAGES)

	def test_a_table_that_is_used_but_not_required_may_be_empty_and_its_rows_are_checked(self):
		self.assertEqual(settings.vat_transfer_accounts((), COMPANY, used=True, required=False), ())
		(pair,) = settings.vat_transfer_accounts((pair_row(1),), COMPANY, used=True, required=False)
		self.assertEqual(pair.rate, Decimal(19))
		with self.assertRaises(Refused) as refused:
			settings.vat_transfer_accounts(
				(pair_row(1, due_account=None),), COMPANY, used=True, required=False
			)
		self.assertEqual(refused.exception.message, settings.VAT_TRANSFER_ROW_ACCOUNTS)

	def test_where_it_is_not_used_the_hidden_table_is_not_checked_and_gives_no_pairs(self):
		broken = (pair_row(1, due_account=None), pair_row(2, not_due_account=not_due(rate=None)))
		for rows in ((), (pair_row(1),), broken):
			with self.subTest(rows=rows):
				self.assertEqual(
					settings.vat_transfer_accounts(rows, COMPANY, used=False, required=False), ()
				)

	def test_a_row_without_both_accounts_is_refused(self):
		for values in ({"not_due_account": None}, {"due_account": None}):
			with self.subTest(values=values):
				self.assert_refused((pair_row(3, **values),), settings.VAT_TRANSFER_ROW_ACCOUNTS, "3")

	def test_an_account_of_another_company_a_group_or_a_disabled_one_is_refused(self):
		for column in ("not_due_account", "due_account"):
			make = not_due if column == "not_due_account" else due
			for values, message, extra in (
				({"company": "Bankbote Süd GmbH"}, settings.ACCOUNT_OF_ANOTHER_COMPANY, (COMPANY,)),
				({"is_group": True}, settings.ACCOUNT_IS_A_GROUP, ()),
				({"disabled": True}, settings.ACCOUNT_IS_DISABLED, ()),
			):
				with self.subTest(column=column, values=values):
					chosen = make(**values)
					self.assert_refused((pair_row(**{column: chosen}),), message, chosen.name, *extra)

	def test_an_account_that_is_no_balance_sheet_account_or_of_a_kind_tax_cannot_be_on_is_refused(self):
		for column in ("not_due_account", "due_account"):
			make = not_due if column == "not_due_account" else due
			for values in (
				{"root_type": "Income"},
				{"root_type": "Expense"},
				*({"root_type": "Asset", "account_type": kind} for kind in ("Bank", "Cash", "Receivable")),
				{"root_type": "Liability", "account_type": "Payable"},
			):
				with self.subTest(column=column, values=values):
					chosen = make(**values)
					self.assert_refused(
						(pair_row(2, **{column: chosen}),),
						settings.VAT_TRANSFER_NOT_A_TAX_ACCOUNT,
						"2",
						chosen.name,
					)

	def test_an_account_without_a_tax_rate_is_refused(self):
		for column in ("not_due_account", "due_account"):
			make = not_due if column == "not_due_account" else due
			for rate in (None, 0, 0.0):
				with self.subTest(column=column, rate=rate):
					chosen = make(rate=rate)
					self.assert_refused(
						(pair_row(**{column: chosen}),), settings.VAT_TRANSFER_WITHOUT_RATE, "1", chosen.name
					)

	def test_the_refusal_of_an_account_without_a_rate_says_to_make_it_a_tax_account_first(self):
		"""ERPNext's Account form shows Tax Rate on an account it has saved only when its Account Type is Tax, and
		ERPNext's SKR04 chart gives its accounts of output tax not yet due no account type (docs/app.md)."""
		self.assertEqual(
			settings.VAT_TRANSFER_WITHOUT_RATE,
			"Row {0} of the VAT transfer accounts: the account {1} has no tax rate. Set the Account Type of the "
			"account to Tax, which makes ERPNext show the field Tax Rate, and enter its rate there.",
		)

	def test_two_accounts_with_different_rates_are_refused(self):
		self.assert_refused(
			(pair_row(due_account=due("1771", 7.0)),),
			settings.VAT_TRANSFER_RATES_DIFFER,
			"1",
			"1766 - Umsatzsteuer nicht fällig - BBN",
			"1771 - Umsatzsteuer - BBN",
			"19",
			"7",
		)

	def test_the_same_account_on_both_sides_is_refused(self):
		self.assert_refused(
			(pair_row(due_account=not_due()),), settings.VAT_TRANSFER_SAME_ACCOUNT, "1", not_due().name
		)

	def test_an_account_in_two_rows_or_in_both_columns_is_refused(self):
		seven = {"not_due_account": not_due("1761", 7.0), "due_account": due("1771", 7.0)}
		for second, account in (
			(pair_row(2, due_account=due("1771", 19.0)), not_due().name),
			(pair_row(2, not_due_account=not_due("1761", 19.0)), due().name),
			(pair_row(2, not_due_account=due(), due_account=due("1777", 19.0)), due().name),
			(pair_row(2, not_due_account=not_due("1761", 19.0), due_account=not_due()), not_due().name),
		):
			with self.subTest(second=second):
				self.assert_refused(
					(pair_row(1), second), settings.VAT_TRANSFER_ACCOUNT_TWICE, "1", "2", account
				)
		self.assertEqual(len(self.checked(pair_row(1), pair_row(2, **seven))), 2)


class VatTransferProposalTest(TestCase):
	"""The pairs of the charts SKR 03 and SKR 04 for output tax at 19 % and 7 %; nothing for the accounts of the
	not yet due tax whose due account the charts do not name (1760, 1762, 1764 and 3810, 3812, 3814)."""

	def test_skr03_without_the_accounts_of_tax_not_yet_due_gets_them_listed_as_missing(self):
		proposal = settings.propose_vat_transfer_accounts("SKR03 mit Kontonummern", SKR03_ACCOUNTS, ())
		self.assertEqual((proposal.chart, proposal.rows), ("SKR03", ()))
		self.assertEqual(
			proposal.missing,
			(
				settings.VatTransferMissing("1766", "Umsatzsteuer nicht fällig 19 %", "Umsatzsteuer - BBN"),
				settings.VatTransferMissing("1761", "Umsatzsteuer nicht fällig 7 %", "Umsatzsteuer - BBN"),
			),
		)

	def test_skr03_and_skr04_with_all_accounts_get_their_two_pairs(self):
		for chart, numbers in (
			("SKR03", (("1766", "1776"), ("1761", "1771"))),
			("SKR04", (("3816", "3806"), ("3811", "3801"))),
		):
			with self.subTest(chart=chart):
				accounts = tuple(
					chart_account(number, "Umsatzsteuer - BBN") for pair in numbers for number in pair
				)
				proposal = settings.propose_vat_transfer_accounts("", accounts, ())
				self.assertEqual(proposal.chart, chart)
				self.assertEqual(
					proposal.rows,
					tuple(
						settings.VatTransferProposedRow(f"{low} - Konto - BBN", f"{high} - Konto - BBN")
						for low, high in numbers
					),
				)
				self.assertEqual(proposal.missing, ())

	def test_nothing_is_proposed_for_the_accounts_without_a_named_due_account(self):
		accounts = tuple(
			chart_account(number, "Umsatzsteuer - BBN")
			for number in ("1760", "1762", "1764", "1776", "1771", "3810", "3812", "3814")
		)
		proposal = settings.propose_vat_transfer_accounts("SKR03", accounts, ())
		self.assertEqual(proposal.rows, ())
		self.assertEqual([m.number for m in proposal.missing], ["1766", "1761"])
		for number in ("1760", "1762", "1764", "3810", "3812", "3814"):
			self.assertNotIn(
				number, {n for pair in settings.VAT_TRANSFER_DEFAULTS.values() for p in pair for n in p[:2]}
			)

	def test_a_row_the_table_has_is_never_replaced_and_no_account_goes_into_a_second_pair(self):
		accounts = tuple(
			chart_account(number, "Umsatzsteuer - BBN") for number in ("3816", "3806", "3811", "3801")
		)
		for existing in (("3816 - Konto - BBN",), ("3806 - Konto - BBN",)):
			with self.subTest(existing=existing):
				proposal = settings.propose_vat_transfer_accounts("SKR04", accounts, existing)
				self.assertEqual(
					proposal.rows,
					(settings.VatTransferProposedRow("3811 - Konto - BBN", "3801 - Konto - BBN"),),
				)

	def test_a_disabled_account_is_named_to_be_enabled_and_a_missing_one_without_a_group_has_none(self):
		accounts = (
			chart_account("3816", "Umsatzsteuer - BBN", disabled=True),
			chart_account("3806", "Umsatzsteuer - BBN"),
		)
		proposal = settings.propose_vat_transfer_accounts("SKR04", accounts, ())
		self.assertEqual(proposal.rows, ())
		self.assertEqual(
			proposal.missing,
			(
				settings.VatTransferMissing(
					"3816", "Umsatzsteuer nicht fällig 19 %", "Umsatzsteuer - BBN", "3816 - Konto - BBN"
				),
				settings.VatTransferMissing("3811", "Umsatzsteuer nicht fällig 7 %", "Umsatzsteuer - BBN"),
				settings.VatTransferMissing("3801", "Umsatzsteuer 7 %", "Umsatzsteuer - BBN"),
			),
		)
		bare = settings.propose_vat_transfer_accounts("SKR04", (), ())
		self.assertEqual(
			[(m.number, m.parent) for m in bare.missing],
			[("3816", ""), ("3806", ""), ("3811", ""), ("3801", "")],
		)

	def test_a_group_account_is_not_proposed_and_an_unknown_chart_gets_nothing(self):
		accounts = (
			chart_account("1766", "Umsatzsteuer - BBN", is_group=True),
			chart_account("1776", "Umsatzsteuer - BBN"),
		)
		proposal = settings.propose_vat_transfer_accounts("SKR03", accounts, ())
		self.assertEqual(proposal.rows, ())
		self.assertEqual(proposal.missing[0].number, "1766")
		self.assertEqual(
			settings.propose_vat_transfer_accounts("IKR", (chart_account("2800"),), ()),
			settings.VatTransferProposal(None, (), ()),
		)
