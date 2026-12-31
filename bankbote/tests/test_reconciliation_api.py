"""The methods of the Reconciliation Workbench in a site: what the header gets, for whom, and who is refused."""

import base64

import frappe
from frappe.tests import IntegrationTestCase

from bankbote.reconciliation import api, icons
from bankbote.tests import helpers
from bankbote.tests import tax_regime_rows as regime
from bankbote.tests.helpers import NORTH, SOUTH, request

# A PNG of one pixel.
PNG = base64.b64decode(
	"iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
)
CONTEXT = "/api/method/bankbote.reconciliation.api.context"
NORTH_ACCOUNT = {
	"name": f"Giro Nord - {helpers.BANK}",
	"label": "Giro Nord",
	"iban": "DE33 1234 5678 0000 0001 01",
	"icon": icons.account_icon("Giro Nord", has_bank=True, image_url=""),
}
SOUTH_ACCOUNT = {
	"name": f"Giro Süd - {helpers.BANK}",
	"label": "Giro Süd",
	"iban": "DE22 1234 5678 0000 0002 02",
	"icon": icons.account_icon("Giro Süd", has_bank=True, image_url=""),
}


class ContextTest(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		helpers.make_reconciliation_accounts()
		helpers.make_settings(NORTH)
		helpers.make_settings(SOUTH)
		# Settings other test classes committed for their own companies stay out of the header until the end.
		cls.others = frappe.get_all(
			"Reconciliation Settings",
			filters={"company": ["not in", [NORTH, SOUTH]], "enabled": 1},
			pluck="name",
		)
		for name in cls.others:
			frappe.db.set_value("Reconciliation Settings", name, "enabled", 0)
		cls.reader = helpers.api_token(helpers.READER)
		cls.reader_north = helpers.api_token(helpers.READER_NORTH_ONLY)
		cls.manager = helpers.api_token(helpers.MANAGER)
		cls.service = helpers.api_token(helpers.SERVICE)

	@classmethod
	def tearDownClass(cls):
		for name in cls.others:
			frappe.db.set_value("Reconciliation Settings", name, "enabled", 1)
		frappe.db.commit()  # nosemgrep: frappe-manual-commit -- undoes what setUpClass committed for the requests
		super().tearDownClass()

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()
		super().tearDown()

	def context_as(self, user: str) -> dict:
		frappe.set_user(user)
		try:
			return api.context()
		finally:
			frappe.set_user("Administrator")

	def test_an_accounts_user_gets_the_companies_with_their_bank_accounts_and_full_ibans(self):
		response = request("GET", CONTEXT, self.reader)
		self.assertEqual(response.status, 200, response.text)
		self.assertEqual(
			response.message,
			{
				"companies": [
					{"name": NORTH, "bank_accounts": [NORTH_ACCOUNT]},
					{"name": SOUTH, "bank_accounts": [SOUTH_ACCOUNT]},
				],
				"can_set_up": False,
			},
		)
		self.assertNotIn(helpers.SUPPLIER_IBAN, response.text)

	def test_a_bank_account_shows_the_first_image_attached_to_its_bank(self):
		first = frappe.get_doc(
			{
				"doctype": "File",
				"file_name": "bankbote-test-bank-a.png",
				"attached_to_doctype": "Bank",
				"attached_to_name": helpers.BANK,
				"content": PNG,
			}
		).insert(ignore_permissions=True)
		second = frappe.get_doc(
			{
				"doctype": "File",
				"file_name": "bankbote-test-bank-b.png",
				"attached_to_doctype": "Bank",
				"attached_to_name": helpers.BANK,
				"content": PNG,
			}
		).insert(ignore_permissions=True)
		try:
			(north, _south) = self.context_as(helpers.READER)["companies"]
			icon = north["bank_accounts"][0]["icon"]
			self.assertEqual((icon["kind"], icon["url"]), ("image", first.file_url))
			self.assertEqual(icon["text"], "GN")
		finally:
			first.delete(ignore_permissions=True)
			second.delete(ignore_permissions=True)

	def test_a_user_permission_on_a_company_leaves_only_that_company(self):
		response = request("GET", CONTEXT, self.reader_north)
		self.assertEqual(response.status, 200, response.text)
		self.assertEqual([company["name"] for company in response.message["companies"]], [NORTH])

	def test_the_accounts_manager_may_set_up_a_company(self):
		response = request("GET", CONTEXT, self.manager)
		self.assertEqual(response.status, 200, response.text)
		self.assertTrue(response.message["can_set_up"])

	def test_a_company_with_disabled_settings_or_none_is_not_offered(self):
		frappe.db.set_value("Reconciliation Settings", SOUTH, "enabled", 0)
		self.assertEqual(
			[company["name"] for company in self.context_as(helpers.READER)["companies"]], [NORTH]
		)
		frappe.db.delete("Reconciliation Settings")
		self.assertEqual(self.context_as(helpers.MANAGER), {"companies": [], "can_set_up": True})

	def test_a_disabled_bank_account_is_not_offered(self):
		frappe.db.set_value("Bank Account", NORTH_ACCOUNT["name"], "disabled", 1)
		(north, _south) = self.context_as(helpers.READER)["companies"]
		self.assertEqual(north["bank_accounts"], [])

	def test_the_service_user_is_refused(self):
		response = request("GET", CONTEXT, self.service)
		self.assertEqual(response.status, 403, response.text)
		self.assertIn(api.NOT_A_WORKBENCH_USER, response.text)
		self.assertIsNone(response.message)

	def test_a_request_without_a_login_is_refused(self):
		self.assertEqual(request("GET", CONTEXT).status, 403)


class AccessTest(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		helpers.make_data()

	def tearDown(self):
		frappe.set_user("Administrator")
		super().tearDown()

	def test_an_accounts_user_may_read_and_change_bank_transactions_of_any_company(self):
		frappe.set_user(helpers.READER)
		for right in ("read", "write"):
			for company in (None, NORTH, SOUTH):
				with self.subTest(right=right, company=company):
					api.check_access(right, company)

	def test_a_user_permission_on_a_company_refuses_the_other_companies(self):
		frappe.set_user(helpers.READER_NORTH_ONLY)
		api.check_access("read", NORTH)
		with self.assertRaises(frappe.PermissionError) as refused:
			api.check_access("read", SOUTH)
		self.assertIn(api.COMPANY_NOT_ALLOWED, str(refused.exception))

	def test_a_user_without_an_accounting_role_is_refused_even_with_rights_on_bank_transactions(self):
		frappe.set_user(helpers.SERVICE)
		for right in ("read", "write"):
			with self.subTest(right=right), self.assertRaises(frappe.PermissionError) as refused:
				api.check_access(right)
			self.assertIn(api.NOT_A_WORKBENCH_USER, str(refused.exception))

	def test_only_read_and_write_are_checked(self):
		with self.assertRaises(ValueError):
			api.check_access("submit")


class WithCashAccountingInTheNorth:
	"""Mixed in before a test class of the header or of the rights, which cash accounting leaves unchanged: the
	company North is taxed on payments received with its VAT transfer accounts, committed for the requests of the
	tests, and as before after the class."""

	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		accounts = helpers.make_vat_transfer_accounts()
		helpers.make_settings(NORTH)
		regime.record_always(NORTH, regime.RECEIVED)
		settings = frappe.get_doc("Reconciliation Settings", NORTH)
		settings.set(
			"vat_transfer_accounts",
			[
				{"not_due_account": accounts.not_due_19, "due_account": accounts.due_19},
				{"not_due_account": accounts.not_due_7, "due_account": accounts.due_7},
			],
		)
		settings.save(ignore_permissions=True)
		frappe.db.commit()  # nosemgrep: frappe-manual-commit -- the requests of the tests run in their own connection

	@classmethod
	def tearDownClass(cls):
		frappe.db.delete(
			"Reconciliation VAT Transfer Account", {"parenttype": "Reconciliation Settings", "parent": NORTH}
		)
		regime.clear_regime(NORTH)
		frappe.db.commit()  # nosemgrep: frappe-manual-commit -- undoes what setUpClass committed for the requests
		super().tearDownClass()


class ContextWithCashAccountingTest(WithCashAccountingInTheNorth, ContextTest):
	pass


class AccessWithCashAccountingTest(WithCashAccountingInTheNorth, AccessTest):
	pass
