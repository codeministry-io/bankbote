"""The rules of the Reconciliation Settings of a company, without a bench."""

from unittest import TestCase

from bankbote.reconciliation import facts, settings
from bankbote.reconciliation.settings import Account, Refused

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

	def test_a_transit_account_of_the_company_that_is_no_bank_or_cash_account_is_taken(self):
		for account_type in ("", None, "Temporary", "Receivable"):
			with self.subTest(account_type=account_type):
				settings.check_transit_account(account(account_type=account_type), COMPANY)

	def test_a_transit_account_of_type_bank_or_cash_is_refused(self):
		for account_type in ("Bank", "Cash"):
			with self.subTest(account_type=account_type):
				chosen = account(account_type=account_type)
				self.assert_refused(
					settings.check_transit_account, chosen, settings.TRANSIT_IS_BANK_OR_CASH, chosen.name
				)

	def test_an_expense_account_of_the_company_is_taken_as_fee_account(self):
		settings.check_fee_account(account(name="4970 Bankgebühren - BBN", root_type="Expense"), COMPANY)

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
				self.assertIsNone(settings.invoice_pattern(value, settings.SALES_PATTERN_INVALID))

	def test_a_valid_pattern_is_kept_without_surrounding_blanks(self):
		self.assertEqual(
			settings.invoice_pattern(r" RE-\d{4}-\d{4} ", settings.SALES_PATTERN_INVALID), r"RE-\d{4}-\d{4}"
		)
		self.assertEqual(
			settings.invoice_pattern(r"(?i)ER\s?\d+", settings.PURCHASE_PATTERN_INVALID), r"(?i)ER\s?\d+"
		)

	def test_an_invalid_pattern_is_refused_with_the_reason(self):
		for message in (settings.SALES_PATTERN_INVALID, settings.PURCHASE_PATTERN_INVALID):
			with self.subTest(message=message), self.assertRaises(Refused) as refused:
				settings.invoice_pattern(r"RE-(\d{4}", message)
			self.assertEqual(refused.exception.message, message)
			(reason,) = refused.exception.arguments
			self.assertIn("missing ), unterminated subpattern", reason)

	def test_a_pattern_that_also_matches_an_empty_text_is_taken(self):
		"""An invoice number must match the pattern completely before it is looked for in a text (facts.Settings),
		and no invoice number is empty, so such a pattern does no harm."""
		for pattern in (r"\d*", r"RE-?\d*"):
			with self.subTest(pattern=pattern):
				self.assertEqual(
					settings.invoice_pattern(pattern, settings.PURCHASE_PATTERN_INVALID), pattern
				)

	def test_the_settings_of_the_rules_are_those_of_the_candidate_search(self):
		"""What the rules accept, the frozen settings of the candidate search accept too."""
		self.assertEqual(
			facts.Settings(
				transfer_window_days=settings.transfer_window_days(31),
				sales_invoice_pattern=settings.invoice_pattern(
					r"RE-\d{4}-\d{4}", settings.SALES_PATTERN_INVALID
				),
				purchase_invoice_pattern=settings.invoice_pattern(r"\d*", settings.PURCHASE_PATTERN_INVALID),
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
