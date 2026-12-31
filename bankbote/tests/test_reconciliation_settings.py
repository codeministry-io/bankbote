"""The DocType Reconciliation Settings in a site: one per company, the rules its controller enforces with their
messages, the history of its changes, and who may read and change it."""

import csv
import json
from datetime import timedelta
from pathlib import Path

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import getdate

from bankbote.bankbote_reconciliation.doctype.reconciliation_settings import reconciliation_settings as form
from bankbote.reconciliation import safe_pattern, settings
from bankbote.tests import helpers
from bankbote.tests import tax_regime_rows as regime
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
		cls.pairs = helpers.make_vat_transfer_accounts()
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
			vat_transfer_accounts=[
				{"not_due_account": self.pairs.not_due_19, "due_account": self.pairs.due_19}
			],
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


VAT_TRANSFER_ROWS = "Reconciliation VAT Transfer Account"
RESOURCE = f"/api/resource/{DOCTYPE}"
MANAGER = "bankbote-manager-de@example.com"
# A client of the REST API asks for German in the header Accept-Language; Frappe reads it before it knows the user
# of a token (frappe/auth.py, HTTPRequest.set_lang; frappe/translate.py, get_language).
GERMAN = {"Accept-Language": "de"}


def german_texts() -> dict[str, str]:
	path = Path(__file__).resolve().parents[1] / "translations" / "de.csv"
	with path.open(encoding="utf-8", newline="") as file:
		return {row[0]: row[1] for row in csv.reader(file) if len(row) > 1}


def server_messages(response) -> list[str]:
	"""The messages Frappe sends with a refused request, in the language of the user."""
	return [json.loads(item)["message"] for item in json.loads(response.json.get("_server_messages") or "[]")]


class ReconciliationVatTransferAccountsTest(IntegrationTestCase):
	"""The tax regime ERP-Germany records is the one switch of the transfer of output tax: while it is received
	consideration the settings need the VAT transfer accounts. Settings saved before the regime was recorded have no
	pairs; saving them then is refused until the pairs are entered, and nothing stored changes on the way. The box
	cash accounting, which a site without ERP-Germany reads, asks for no pairs."""

	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.accounts = helpers.make_vat_transfer_accounts()
		helpers.make_user(MANAGER, ["Accounts Manager"])
		cls.token = helpers.api_token(MANAGER)
		cls.german = german_texts()

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()
		for company in (NORTH, SOUTH):
			frappe.delete_doc_if_exists(DOCTYPE, company, force=True)
			regime.clear_regime(company)
		frappe.db.commit()  # nosemgrep: frappe-manual-commit -- the requests of these tests commit their settings
		super().tearDown()

	def pair(self, not_due: str | None = None, due: str | None = None) -> dict:
		return {
			"not_due_account": not_due or self.accounts.not_due_19,
			"due_account": due or self.accounts.due_19,
		}

	def new(self, *pairs: dict, company: str = NORTH, **values):
		frappe.db.delete(DOCTYPE, {"company": company})
		return frappe.get_doc(
			{"doctype": DOCTYPE, "company": company, "vat_transfer_accounts": list(pairs), **values}
		)

	def saved_before_the_regime(self, company: str = NORTH) -> dict:
		"""Settings without pairs, saved before the company's tax regime became received consideration."""
		self.new(company=company).insert()
		regime.record_always(company, regime.RECEIVED)
		frappe.db.commit()  # nosemgrep: frappe-manual-commit -- the requests of the tests run in their own connection
		return self.stored(company)

	def stored(self, company: str = NORTH) -> dict:
		values = frappe.db.get_value(
			DOCTYPE, company, ["cash_accounting", "transfer_window_days"], as_dict=True
		)
		rows = frappe.get_all(
			VAT_TRANSFER_ROWS,
			filters={"parent": company},
			fields=["not_due_account", "due_account"],
			order_by="idx asc",
		)
		return {**values, "rows": rows}

	def in_german(self, message: str, *arguments: str) -> str:
		return self.german[message].format(*arguments)

	def assert_refused_in_german(self, response, message: str, *arguments: str):
		self.assertEqual(response.status, 417, response.text)
		self.assertIn(self.in_german(message, *arguments), server_messages(response))

	def test_new_settings_have_cash_accounting_off_and_no_pairs(self):
		doc = self.new().insert()
		self.assertEqual((doc.cash_accounting, doc.vat_transfer_accounts), (0, []))
		meta = frappe.get_meta(DOCTYPE)
		self.assertFalse(meta.get_field("cash_accounting").default)
		self.assertEqual(meta.get_field("section_vat_transfer").hidden, 1)

	def test_a_company_marked_before_the_update_keeps_its_mark_without_pairs_and_without_new_accounts(self):
		accounts = frappe.db.count("Account", {"company": NORTH})
		self.new().insert()
		frappe.db.set_value(DOCTYPE, NORTH, "cash_accounting", 1)
		self.assertEqual(self.stored(), {"cash_accounting": 1, "transfer_window_days": 5, "rows": []})
		doc = frappe.get_doc(DOCTYPE, NORTH)
		self.assertEqual((doc.cash_accounting, doc.vat_transfer_accounts), (1, []))
		self.assertEqual(frappe.db.count("Account", {"company": NORTH}), accounts)
		patches = (Path(__file__).resolve().parents[1] / "patches.txt").read_text(encoding="utf-8")
		# The one patch about it reports the mark and changes nothing.
		self.assertEqual(
			[line for line in patches.splitlines() if "cash_accounting" in line],
			["bankbote.patches.report_cash_accounting_mark"],
		)
		self.assertNotIn("vat_transfer", patches)

	def test_saving_without_a_pair_is_refused_over_rest_in_german_and_changes_nothing(self):
		before = self.saved_before_the_regime()
		response = helpers.request(
			"PUT", f"{RESOURCE}/{NORTH}", self.token, headers=GERMAN, json={"transfer_window_days": 7}
		)
		self.assert_refused_in_german(response, settings.VAT_TRANSFER_PAIRS_REQUIRED)
		self.assertIn("Umbuchungskonten vorschlagen", self.in_german(settings.VAT_TRANSFER_PAIRS_REQUIRED))
		self.assertEqual(self.stored(), before)
		regime.record_always(SOUTH, regime.RECEIVED)
		created = helpers.request("POST", RESOURCE, self.token, headers=GERMAN, json={"company": SOUTH})
		self.assert_refused_in_german(created, settings.VAT_TRANSFER_PAIRS_REQUIRED)
		self.assertFalse(frappe.db.exists(DOCTYPE, SOUTH))

	def test_received_consideration_with_its_pairs_is_saved_over_rest(self):
		self.saved_before_the_regime()
		seven = self.pair(self.accounts.not_due_7, self.accounts.due_7)
		response = helpers.request(
			"PUT",
			f"{RESOURCE}/{NORTH}",
			self.token,
			headers=GERMAN,
			json={"vat_transfer_accounts": [self.pair(), seven]},
		)
		self.assertEqual(response.status, 200, response.text)
		self.assertEqual(
			[
				(row["not_due_rate"], row["due_rate"])
				for row in response.json["data"]["vat_transfer_accounts"]
			],
			[(19, 19), (7, 7)],
		)
		self.assertEqual(
			self.stored()["rows"],
			[
				{"not_due_account": self.accounts.not_due_19, "due_account": self.accounts.due_19},
				{"not_due_account": self.accounts.not_due_7, "due_account": self.accounts.due_7},
			],
		)

	def test_each_rule_of_the_pairs_reaches_the_user_in_german_over_rest(self):
		accounts = self.accounts
		cases = (
			([{"not_due_account": accounts.not_due_19}], settings.VAT_TRANSFER_ROW_ACCOUNTS, ("1",)),
			(
				[self.pair(accounts.not_due_19_south)],
				settings.ACCOUNT_OF_ANOTHER_COMPANY,
				(accounts.not_due_19_south, NORTH),
			),
			([self.pair(due=accounts.group)], settings.ACCOUNT_IS_A_GROUP, (accounts.group,)),
			([self.pair(accounts.disabled)], settings.ACCOUNT_IS_DISABLED, (accounts.disabled,)),
			([self.pair(accounts.income)], settings.VAT_TRANSFER_NOT_A_TAX_ACCOUNT, ("1", accounts.income)),
			(
				[self.pair(due=accounts.receivable)],
				settings.VAT_TRANSFER_NOT_A_TAX_ACCOUNT,
				("1", accounts.receivable),
			),
			(
				[self.pair(due=accounts.without_rate)],
				settings.VAT_TRANSFER_WITHOUT_RATE,
				("1", accounts.without_rate),
			),
			(
				[self.pair(due=accounts.due_7)],
				settings.VAT_TRANSFER_RATES_DIFFER,
				("1", accounts.not_due_19, accounts.due_7, "19", "7"),
			),
			(
				[self.pair(due=accounts.not_due_19)],
				settings.VAT_TRANSFER_SAME_ACCOUNT,
				("1", accounts.not_due_19),
			),
			(
				[self.pair(), self.pair(accounts.due_19, accounts.not_due_19)],
				settings.VAT_TRANSFER_ACCOUNT_TWICE,
				("1", "2", accounts.due_19),
			),
		)
		self.saved_before_the_regime()
		before = self.stored()
		for rows, message, arguments in cases:
			with self.subTest(message=message, rows=rows):
				response = helpers.request(
					"PUT",
					f"{RESOURCE}/{NORTH}",
					self.token,
					headers=GERMAN,
					json={"vat_transfer_accounts": rows},
				)
				self.assert_refused_in_german(response, message, *arguments)
				self.assertEqual(self.stored(), before)

	def test_agreed_consideration_needs_no_pair_but_checks_the_rows_it_has(self):
		regime.record_always(NORTH, regime.AGREED)
		self.new().insert()
		with self.assertRaises(frappe.ValidationError):
			self.new(self.pair(due=self.accounts.due_7)).insert()
		self.assertEqual(len(self.new(self.pair()).insert().vat_transfer_accounts), 1)

	def test_the_box_without_erp_germany_needs_no_pair_and_the_section_stays_hidden(self):
		if regime.owner_installed():
			self.skipTest("the box is not read where ERP-Germany is installed")
		doc = self.new(cash_accounting=1).insert()
		self.assertEqual((doc.cash_accounting, doc.vat_transfer_accounts), (1, []))
		doc.run_method("onload")
		self.assertFalse(doc.get_onload().vat_transfer_shown)

	def test_the_section_is_shown_for_received_consideration_now_or_within_a_year_or_with_rows(self):
		today = getdate()
		later = today + timedelta(days=30)
		regime.record_always(NORTH, regime.AGREED)
		self.assertFalse(form.vat_transfer_shown(NORTH))
		regime.record_regime(
			NORTH,
			(regime.AGREED, today - timedelta(days=30), later - timedelta(days=1)),
			(regime.RECEIVED, later, None),
		)
		self.assertTrue(form.vat_transfer_shown(NORTH))
		regime.record_always(NORTH, regime.RECEIVED)
		self.assertTrue(form.vat_transfer_shown(NORTH))
		regime.record_always(NORTH, regime.AGREED)
		self.new(self.pair()).insert()
		self.assertTrue(form.vat_transfer_shown(NORTH))

	def test_without_received_consideration_rows_that_break_a_rule_are_saved_and_stay(self):
		"""On a site without ERP-Germany the table is hidden, so nothing in it blocks saving and nothing is lost."""
		if regime.owner_installed():
			self.skipTest("the table is checked where ERP-Germany is installed")
		broken = [{"not_due_account": self.accounts.not_due_19}, self.pair(due=self.accounts.due_7)]
		doc = self.new(*broken).insert()
		self.assertEqual(doc.cash_accounting, 0)
		self.assertEqual(
			[(row.not_due_account, row.due_account) for row in doc.vat_transfer_accounts],
			[(self.accounts.not_due_19, None), (self.accounts.not_due_19, self.accounts.due_7)],
		)
		doc.transfer_window_days = 7
		doc.save()
		self.assertEqual(len(frappe.get_doc(DOCTYPE, NORTH).vat_transfer_accounts), 2)


PROPOSE_PAIRS = (
	"bankbote.bankbote_reconciliation.doctype.reconciliation_settings.reconciliation_settings"
	".propose_vat_transfer_accounts"
)


class VatTransferProposalSiteTest(IntegrationTestCase):
	"""The proposal of the VAT transfer accounts at ERPNext's own charts: SKR03 has no accounts of output tax not
	yet due, SKR04 has them without an account type and a tax rate. Nothing is created either way."""

	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.skr03 = helpers.make_company_with_chart(helpers.SKR03_COMPANY, "BK3", "SKR03 mit Kontonummern")
		cls.skr04 = helpers.make_company_with_chart(helpers.SKR04_COMPANY, "BK4", "SKR04 mit Kontonummern")
		helpers.make_user(helpers.READER, ["Accounts User"])

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()
		super().tearDown()

	def account(self, company: str, number: str) -> dict:
		return frappe.db.get_value(
			"Account",
			{"company": company, "account_number": number},
			["name", "parent_account", "account_type", "tax_rate"],
			as_dict=True,
		)

	def propose(self, company: str, existing: list[str] | None = None) -> dict:
		accounts = frappe.db.count("Account", {"company": company})
		answer = frappe.call(PROPOSE_PAIRS, company=company, existing=frappe.as_json(existing or []))
		self.assertEqual(frappe.db.count("Account", {"company": company}), accounts)
		return answer

	def test_at_skr03_both_pairs_lack_the_account_not_yet_due_and_nothing_is_created(self):
		due_19, due_7 = self.account(self.skr03, "1776"), self.account(self.skr03, "1771")
		answer = self.propose(self.skr03)
		self.assertEqual((answer["chart"], answer["rows"]), ("SKR03", []))
		self.assertEqual(
			answer["missing"],
			[
				{
					"number": "1766",
					"name": "Umsatzsteuer nicht fällig 19 %",
					"parent": due_19.parent_account,
					"disabled": "",
				},
				{
					"number": "1761",
					"name": "Umsatzsteuer nicht fällig 7 %",
					"parent": due_7.parent_account,
					"disabled": "",
				},
			],
		)
		self.assertIsNone(self.account(self.skr03, "1766"))

	def test_at_skr04_both_pairs_are_proposed_and_saving_asks_for_the_tax_rate(self):
		not_due_19, due_19 = self.account(self.skr04, "3816"), self.account(self.skr04, "3806")
		not_due_7, due_7 = self.account(self.skr04, "3811"), self.account(self.skr04, "3801")
		self.assertEqual((not_due_19.account_type, not_due_19.tax_rate), ("", 0))
		answer = self.propose(self.skr04)
		self.assertEqual(answer["chart"], "SKR04")
		self.assertEqual(
			answer["rows"],
			[
				{"not_due_account": not_due_19.name, "due_account": due_19.name},
				{"not_due_account": not_due_7.name, "due_account": due_7.name},
			],
		)
		self.assertEqual(answer["missing"], [])
		self.assertEqual(self.propose(self.skr04, [not_due_19.name])["rows"], [answer["rows"][1]])
		frappe.db.delete(DOCTYPE, {"company": self.skr04})
		regime.record_always(self.skr04, regime.RECEIVED)
		doc = frappe.get_doc(
			{
				"doctype": DOCTYPE,
				"company": self.skr04,
				"vat_transfer_accounts": answer["rows"],
			}
		)
		with self.assertRaises(frappe.ValidationError) as refused:
			doc.insert()
		self.assertIn(settings.VAT_TRANSFER_WITHOUT_RATE.format("1", not_due_19.name), str(refused.exception))

	def test_only_who_may_change_the_settings_may_ask_for_a_proposal_and_only_with_a_post(self):
		frappe.set_user(helpers.READER)
		with self.assertRaises(frappe.PermissionError):
			frappe.call(PROPOSE_PAIRS, company=self.skr03, existing="[]")
		frappe.set_user("Administrator")
		source = (Path(__file__).resolve().parents[1] / "bankbote_reconciliation" / "doctype").joinpath(
			"reconciliation_settings", "reconciliation_settings.py"
		)
		self.assertIn(
			'@frappe.whitelist(methods=["POST"])\ndef propose_vat_transfer_accounts(',
			source.read_text(encoding="utf-8"),
		)
