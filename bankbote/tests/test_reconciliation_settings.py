"""The DocType Reconciliation Settings in a site: one per company, the rules its controller enforces with their
messages, the history of its changes, and who may read and change it."""

import frappe
from frappe.tests import IntegrationTestCase

from bankbote.reconciliation import safe_pattern, settings
from bankbote.tests import helpers
from bankbote.tests.helpers import NORTH, SOUTH, request

DOCTYPE = "Reconciliation Settings"


class ReconciliationSettingsTest(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.accounts = helpers.make_reconciliation_accounts()

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()
		super().tearDown()

	def new(self, company: str = NORTH, **values):
		"""Settings not yet saved; those another test committed for the company are gone until the rollback."""
		frappe.db.delete(DOCTYPE, {"company": company})
		return frappe.get_doc({"doctype": DOCTYPE, "company": company, **values})

	def assert_refused(self, doc, message: str, *arguments: str):
		with self.assertRaises(frappe.ValidationError) as refused:
			doc.insert()
		self.assertIn(message.format(*arguments), str(refused.exception))

	def test_valid_settings_are_named_by_their_company_and_keep_the_defaults(self):
		doc = self.new(
			transit_account=self.accounts.transit,
			fee_account=self.accounts.fee,
			sales_invoice_pattern=r" RE-\d{4}-\d{4} ",
		).insert()
		self.assertEqual(doc.name, NORTH)
		self.assertEqual((doc.enabled, doc.transfer_window_days), (1, 5))
		self.assertEqual(doc.sales_invoice_pattern, r"RE-\d{4}-\d{4}")
		self.assertIsNone(doc.purchase_invoice_pattern)

	def test_settings_without_accounts_are_valid(self):
		self.assertEqual(self.new().insert().name, NORTH)

	def test_a_company_has_one_settings(self):
		self.new().insert()
		with self.assertRaises(frappe.DuplicateEntryError):
			frappe.get_doc({"doctype": DOCTYPE, "company": NORTH}).insert()

	def test_the_company_cannot_change(self):
		"""The rules check the accounts against the company the settings are named by, never a new one."""
		doc = self.new(transit_account=self.accounts.transit).insert()
		doc.company = SOUTH
		doc.save()
		self.assertEqual((doc.name, doc.company), (NORTH, NORTH))
		self.assertEqual(frappe.db.get_value(DOCTYPE, NORTH, "company"), NORTH)

	def test_a_bank_or_cash_account_is_no_transit_account(self):
		for account in (self.accounts.bank, self.accounts.cash):
			with self.subTest(account=account):
				self.assert_refused(
					self.new(transit_account=account), settings.TRANSIT_IS_BANK_OR_CASH, account
				)

	def test_a_receivable_or_a_liability_account_is_no_transit_account(self):
		receivable = helpers.make_account(NORTH, "Forderungen Test", "Asset", account_type="Receivable")
		self.assert_refused(
			self.new(transit_account=receivable), settings.TRANSIT_OF_ANOTHER_KIND, receivable, "Receivable"
		)
		liability = helpers.make_account(NORTH, "Verbindlichkeit Test", "Liability")
		self.assert_refused(self.new(transit_account=liability), settings.TRANSIT_NOT_AN_ASSET, liability)

	def test_settings_saved_with_such_an_account_before_keep_working_with_a_warning(self):
		payable = helpers.make_account(NORTH, "Kreditoren Test", "Liability", account_type="Payable")
		doc = self.new(transit_account=self.accounts.transit).insert()
		frappe.db.set_value(DOCTYPE, NORTH, "transit_account", payable)
		doc = frappe.get_doc(DOCTYPE, NORTH)
		frappe.local.message_log = []
		doc.transfer_window_days = 7
		doc.save()
		self.assertEqual(
			frappe.db.get_value(DOCTYPE, NORTH, ["transit_account", "transfer_window_days"]), (payable, 7)
		)
		self.assertTrue(
			any(
				settings.TRANSIT_OF_ANOTHER_KIND.format(payable, "Payable") in str(item)
				for item in frappe.local.message_log
			)
		)

	def test_an_account_of_another_company_a_group_or_a_disabled_account_is_refused(self):
		for account, message, arguments in (
			(self.accounts.transit_south, settings.ACCOUNT_OF_ANOTHER_COMPANY, (NORTH,)),
			(self.accounts.group, settings.ACCOUNT_IS_A_GROUP, ()),
			(self.accounts.disabled, settings.ACCOUNT_IS_DISABLED, ()),
		):
			for field in ("transit_account", "fee_account"):
				with self.subTest(account=account, field=field):
					self.assert_refused(self.new(**{field: account}), message, account, *arguments)

	def test_the_fee_account_is_an_expense_account(self):
		self.assert_refused(
			self.new(fee_account=self.accounts.income), settings.FEE_NOT_AN_EXPENSE, self.accounts.income
		)
		self.assert_refused(
			self.new(fee_account=self.accounts.transit), settings.FEE_NOT_AN_EXPENSE, self.accounts.transit
		)

	def test_the_window_is_one_to_thirty_one_days(self):
		for days in (0, -3, 32):
			with self.subTest(days=days):
				self.assert_refused(self.new(transfer_window_days=days), settings.WINDOW_INVALID)
		self.assertEqual(self.new(transfer_window_days="7").insert().transfer_window_days, 7)

	def test_a_pattern_is_what_the_matcher_reads(self):
		self.assert_refused(
			self.new(sales_invoice_pattern="RE-(\\d"),
			settings.PATTERN_OUTSIDE_SUBSET,
			"RE-(\\d",
			safe_pattern.MESSAGES[safe_pattern.GROUP],
		)
		self.assert_refused(
			self.new(purchase_invoice_pattern="[0-9"),
			settings.PATTERN_OUTSIDE_SUBSET,
			"[0-9",
			safe_pattern.MESSAGES[safe_pattern.ENDS_EARLY],
		)
		doc = self.new(sales_invoice_pattern="[\\d-z]", purchase_invoice_pattern="\\d*").insert()
		self.assertEqual((doc.sales_invoice_pattern, doc.purchase_invoice_pattern), ("[\\d-z]", "\\d*"))

	def test_a_message_reaches_the_user_in_german(self):
		frappe.local.lang = "de"
		try:
			self.assert_refused(
				self.new(transit_account=self.accounts.bank),
				"Das Transitkonto {0} ist ein Bank- oder Kassenkonto.",
				self.accounts.bank,
			)
		finally:
			frappe.local.lang = "en"

	def test_a_pattern_outside_the_subset_is_refused_in_one_language(self):
		frappe.local.lang = "de"
		try:
			with self.assertRaises(frappe.ValidationError) as refused:
				self.new(sales_invoice_pattern="(RE|AR)-\\d+").insert()
		finally:
			frappe.local.lang = "en"
		message = str(refused.exception)
		self.assertIn("Gruppen werden nicht unterstützt: ganze Alternativen ohne Gruppe schreiben", message)
		self.assertNotIn("groups are not supported", message)
		with self.assertRaises(frappe.ValidationError) as refused:
			self.new(sales_invoice_pattern="(RE|AR)-\\d+").insert()
		self.assertIn(
			"groups are not supported: write whole alternatives without a group", str(refused.exception)
		)

	def test_changes_are_tracked(self):
		doc = self.new().insert()
		doc.transfer_window_days = 3
		# Frappe writes no versions in tests unless asked to (Document.save, ignore_version).
		doc.save(ignore_version=False)
		self.assertTrue(frappe.db.exists("Version", {"ref_doctype": DOCTYPE, "docname": NORTH}))


class ReconciliationSettingsPermissionTest(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		helpers.make_reconciliation_accounts()
		helpers.make_user(helpers.READER, ["Accounts User"])
		helpers.make_settings(NORTH)
		helpers.make_settings(SOUTH)

	def tearDown(self):
		frappe.db.rollback()
		super().tearDown()

	def allowed(self, user: str, right: str, company: str = NORTH) -> bool:
		return bool(frappe.has_permission(DOCTYPE, right, doc=frappe.get_doc(DOCTYPE, company), user=user))

	def test_the_accounts_manager_keeps_the_settings(self):
		for right in ("read", "write", "create", "delete"):
			with self.subTest(right=right):
				self.assertTrue(self.allowed(helpers.MANAGER, right))

	def test_the_accounts_user_reads_them_and_changes_nothing(self):
		self.assertTrue(self.allowed(helpers.READER, "read"))
		for right in ("write", "create", "delete"):
			with self.subTest(right=right):
				self.assertFalse(self.allowed(helpers.READER, right))

	def test_a_user_permission_on_a_company_hides_the_settings_of_the_others(self):
		self.assertTrue(self.allowed(helpers.READER_NORTH_ONLY, "read", NORTH))
		self.assertFalse(self.allowed(helpers.READER_NORTH_ONLY, "read", SOUTH))
		frappe.set_user(helpers.READER_NORTH_ONLY)
		try:
			self.assertEqual(frappe.get_list(DOCTYPE, pluck="name"), [NORTH])
		finally:
			frappe.set_user("Administrator")

	def test_the_service_user_does_not_see_them(self):
		self.assertFalse(self.allowed(helpers.SERVICE, "read"))


PROPOSE = (
	"bankbote.bankbote_reconciliation.doctype.reconciliation_settings.reconciliation_settings"
	".propose_discount_accounts"
)


class ReconciliationDiscountAccountsTest(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.accounts = helpers.make_discount_accounts()
		helpers.make_user(helpers.READER, ["Accounts User"])

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()
		super().tearDown()

	def new(self, *rows: dict, **values):
		frappe.db.delete(DOCTYPE, {"company": NORTH})
		return frappe.get_doc(
			{"doctype": DOCTYPE, "company": NORTH, "discount_accounts": list(rows), **values}
		)

	def granted(self, **values) -> dict:
		return {
			"side": "Granted to customers",
			"match_by": "Tax Account",
			"tax_account": self.accounts.output_19,
			"discount_account": self.accounts.granted_19,
		} | values

	def assert_refused(self, doc, message: str, *arguments: str):
		with self.assertRaises(frappe.ValidationError) as refused:
			doc.insert()
		self.assertIn(message.format(*arguments), str(refused.exception))

	def test_rows_for_a_tax_account_an_account_without_tax_and_the_line_of_a_reverse_charge_purchase(self):
		doc = self.new(
			self.granted(item_account=self.accounts.supply),
			self.granted(
				match_by="Account Without Tax",
				tax_account=self.accounts.output_19,
				item_account=self.accounts.supply,
			),
			{
				"side": "Received from suppliers",
				"match_by": "Tax Account",
				"tax_account": self.accounts.reverse_charge,
				"discount_account": self.accounts.granted_19,
				"use_item_account": 1,
			},
			cash_accounting=1,
		).insert()
		self.assertEqual(
			[
				(row.side, row.tax_account, row.item_account, row.discount_account, row.use_item_account)
				for row in doc.discount_accounts
			],
			[
				("Granted to customers", self.accounts.output_19, None, self.accounts.granted_19, 0),
				("Granted to customers", None, self.accounts.supply, self.accounts.granted_19, 0),
				("Received from suppliers", self.accounts.reverse_charge, None, None, 1),
			],
		)
		self.assertEqual(doc.cash_accounting, 1)

	def test_the_rules_of_the_table_with_their_messages(self):
		cases = (
			(
				(self.granted(), self.granted()),
				settings.DISCOUNT_ROW_TWICE,
				("1", "2", self.accounts.output_19),
			),
			(
				(self.granted(discount_account=self.accounts.without_number),),
				settings.DISCOUNT_ACCOUNT_WITHOUT_NUMBER,
				(self.accounts.without_number,),
			),
			(
				(self.granted(discount_account=self.accounts.granted_19_south),),
				settings.ACCOUNT_OF_ANOTHER_COMPANY,
				(self.accounts.granted_19_south, NORTH),
			),
			(
				(self.granted(tax_account=self.accounts.supply),),
				settings.NOT_A_TAX_ACCOUNT,
				(self.accounts.supply,),
			),
			(
				(self.granted(discount_account=self.accounts.output_19),),
				settings.NOT_A_DISCOUNT_ACCOUNT,
				(self.accounts.output_19,),
			),
			(
				(self.granted(use_item_account=1),),
				settings.LINE_ACCOUNT_ONLY_RECEIVED,
				("1",),
			),
		)
		for rows, message, arguments in cases:
			with self.subTest(message=message):
				self.assert_refused(self.new(*rows), message, *arguments)

	def test_a_discount_account_without_a_single_rate_is_saved_with_a_warning(self):
		frappe.clear_messages()
		self.new(self.granted(discount_account=self.accounts.without_rate)).insert()
		self.assertIn(
			settings.DISCOUNT_ACCOUNT_WITHOUT_RATE.format(self.accounts.without_rate, "8730"),
			str(frappe.local.message_log),
		)

	def test_propose_fills_from_the_numbers_and_lists_what_is_missing(self):
		existing = frappe.as_json([["Received from suppliers", self.accounts.reverse_charge]])
		answer = frappe.call(PROPOSE, company=NORTH, existing=existing)
		self.assertEqual(answer["chart"], "SKR03")
		self.assertEqual(
			answer["rows"],
			[
				{
					"side": "Granted to customers",
					"match_by": "Tax Account",
					"tax_account": self.accounts.output_19,
					"item_account": "",
					"discount_account": self.accounts.granted_19,
					"use_item_account": False,
				}
			],
		)
		self.assertEqual(
			[(item["number"], item["key"]) for item in answer["missing"]], [("8743", self.accounts.supply)]
		)

	def test_only_who_may_change_the_settings_may_ask_for_a_proposal(self):
		frappe.set_user(helpers.READER)
		with self.assertRaises(frappe.PermissionError):
			frappe.call(PROPOSE, company=NORTH, existing="[]")


LOGO_STATUS = (
	"/api/method/bankbote.bankbote_reconciliation.doctype.reconciliation_settings"
	".reconciliation_settings.logo_status"
)


class LogoSettingsTest(IntegrationTestCase):
	"""The logo fields as a person uses them: the form reads the status note with a GET over HTTP, the key is kept
	with the provider and goes with it."""

	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		helpers.make_reconciliation_accounts()
		helpers.make_settings(NORTH)
		cls.manager = helpers.api_token(helpers.MANAGER)
		cls.reader = helpers.api_token(helpers.READER)

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()
		super().tearDown()

	def settings(self):
		return frappe.get_doc(DOCTYPE, NORTH)

	def test_the_status_is_read_with_a_get_as_the_form_does(self):
		response = request("GET", f"{LOGO_STATUS}?company={NORTH}", self.manager)
		self.assertEqual(response.status, 200, response.text)
		self.assertEqual(sorted(response.message), ["cached", "last_run", "missed"])
		self.assertEqual((response.message["cached"], response.message["missed"]), (0, 0))

	def test_before_the_first_run_there_is_no_date(self):
		response = request("GET", f"{LOGO_STATUS}?company={NORTH}", self.manager)
		self.assertEqual(response.message["last_run"], "")

	def test_a_post_is_refused_by_frappe(self):
		response = request("POST", LOGO_STATUS, self.manager, data={"company": NORTH})
		self.assertIn(response.status, (403, 405), response.text)

	def test_a_reader_may_read_the_status(self):
		response = request("GET", f"{LOGO_STATUS}?company={NORTH}", self.reader)
		self.assertEqual(response.status, 200, response.text)

	def test_the_key_is_kept_with_the_provider_and_goes_when_the_provider_goes(self):
		doc = self.settings()
		doc.logo_provider = "Logo.dev"
		doc.logo_provider_key = "sk_invented_key_for_tests"
		doc.save()
		self.assertEqual(self.settings().get_password("logo_provider_key"), "sk_invented_key_for_tests")
		again = self.settings()
		again.save()
		self.assertEqual(again.get_password("logo_provider_key"), "sk_invented_key_for_tests")
		again.logo_provider = ""
		again.save()
		self.assertIsNone(self.settings().get_password("logo_provider_key", raise_exception=False))


class DeriveInvoicePatternTest(IntegrationTestCase):
	"""Derive from My Invoices: a pattern from the suppliers' numbers of the company's purchase invoices and the names
	of its sales invoices, with the share it matches; nothing is saved, and only for a person who may write the
	settings."""

	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		from bankbote.tests import reconciliation_site

		reconciliation_site.make_site()

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()
		super().tearDown()

	def test_a_pattern_from_the_numbers_of_the_invoices(self):
		from bankbote.bankbote_reconciliation.doctype.reconciliation_settings import reconciliation_settings
		from bankbote.tests import reconciliation_site as s

		for index in range(5):
			s.purchase_invoice(10.0, bill_no=f"EXQ-2026-{index:04d}")
		s.sales_invoice(10.0)
		purchase = reconciliation_settings.derive_invoice_pattern(s.COMPANY, "purchase")
		self.assertEqual(purchase["pattern"], r"EXQ-\d{4}-\d{4}")
		self.assertEqual((purchase["matched"], purchase["total"], purchase["share"]), (5, 5, 100))
		sales = reconciliation_settings.derive_invoice_pattern(s.COMPANY, "sales")
		self.assertTrue(sales["pattern"])
		self.assertTrue(sales["examples"])
		self.assertEqual(
			frappe.db.get_value("Reconciliation Settings", s.COMPANY, "purchase_invoice_pattern"), None
		)
		with self.assertRaises(frappe.ValidationError):
			reconciliation_settings.derive_invoice_pattern(s.COMPANY, "other")
		frappe.set_user(s.ACCOUNTANT)
		with self.assertRaises(frappe.PermissionError):
			reconciliation_settings.derive_invoice_pattern(s.COMPANY, "sales")
