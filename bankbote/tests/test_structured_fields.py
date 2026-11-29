"""The custom fields of structured bank data on Bank Transaction in a site: what installing and migrating create,
that a second migrate changes nothing, that a field of that name made by hand stays as it is, and that the service
user stores them on a Bank Transaction through the REST API, as the connector does."""

import uuid

import frappe
from frappe.tests import IntegrationTestCase

from bankbote import install
from bankbote.bank_transaction_fields import DOCTYPE, FIELDS, NAMES, VALUE_FIELDS
from bankbote.tests import helpers
from bankbote.tests.helpers import request

PING = "/api/method/bankbote.api.ping"
PROPERTIES = (
	"fieldtype",
	"options",
	"label",
	"description",
	"insert_after",
	"read_only",
	"no_copy",
	"permlevel",
	"collapsible",
	"search_index",
	"module",
)


def custom_fields() -> dict[str, dict]:
	return {
		row.fieldname: row
		for row in frappe.get_all(
			"Custom Field",
			filters={"dt": DOCTYPE, "fieldname": ["in", list(NAMES)]},
			fields=["name", "fieldname", "modified", "is_system_generated", "reqd", *PROPERTIES],
		)
	}


class StructuredFieldsTest(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.accounts = helpers.make_data()
		cls.service = helpers.api_token(helpers.SERVICE)

	def tearDown(self):
		frappe.db.rollback()
		frappe.clear_cache(doctype=DOCTYPE)
		super().tearDown()

	def test_the_installed_app_holds_every_field_with_the_properties_of_its_definition(self):
		held = custom_fields()
		self.assertEqual(sorted(held), sorted(NAMES))
		for field in FIELDS:
			with self.subTest(field=field["fieldname"]):
				row = held[field["fieldname"]]
				for key in PROPERTIES:
					self.assertEqual(row.get(key) or None, field.get(key) or None, key)
				self.assertEqual((row.is_system_generated, row.reqd), (1, 0))
		meta = frappe.get_meta(DOCTYPE)
		for name in VALUE_FIELDS:
			with self.subTest(field=name):
				self.assertTrue(frappe.db.has_column(DOCTYPE, name))
				self.assertEqual(meta.get_field(name).permlevel, 0)

	def test_the_fields_stand_in_their_own_section_after_the_fields_of_erpnext(self):
		order = [field.fieldname for field in frappe.get_meta(DOCTYPE).fields]
		start = order.index("bankbote_structured_data_section")
		self.assertEqual(order[start : start + len(NAMES)], list(NAMES))
		self.assertLess(order.index("excluded_fee"), start)

	def test_a_second_migrate_changes_no_field(self):
		before = custom_fields()
		install.after_migrate()
		self.assertEqual(custom_fields(), before)

	def test_a_field_of_that_name_made_by_hand_stays_as_it_is_and_is_not_named_in_the_ping(self):
		name = custom_fields()["bankbote_mandate_reference"].name
		frappe.db.set_value("Custom Field", name, {"module": None, "label": "Mandat von Hand"})
		install.ensure_fields()
		self.assertEqual(
			frappe.db.get_value("Custom Field", name, ["module", "label"]), (None, "Mandat von Hand")
		)
		self.assertNotIn("bankbote_mandate_reference", install.provided_fields())
		self.assertEqual(len(install.provided_fields()), len(VALUE_FIELDS) - 1)

	def test_the_ping_names_the_fields_the_site_holds(self):
		response = request("GET", PING, self.service)
		self.assertEqual(response.status, 200, response.text)
		self.assertEqual(response.message["bank_transaction_fields"], list(VALUE_FIELDS))
		self.assertEqual(install.provided_fields(), list(VALUE_FIELDS))

	def test_the_service_user_stores_the_fields_on_a_bank_transaction_through_the_rest_api(self):
		transaction_id = f"b1-c-{uuid.uuid4().hex}-1"
		values = {
			"bankbote_end_to_end_id": "E2E-2026-0042",
			"bankbote_mandate_reference": "MANDATE-0001",
			"bankbote_creditor_id": "DE98ZZZ09999999999",
			"bankbote_transaction_code": "105",
			"bankbote_transaction_code_addition": "997",
			"bankbote_purpose_code": "GDDS",
			"bankbote_paypal_bank_reference_id": "BANKREF123",
			"bankbote_paypal_reference_id": "1AB34567CD890123E",
			"bankbote_original_currency": "USD",
			"bankbote_original_amount": 12.5,
		}
		response = request(
			"POST",
			"/api/resource/Bank Transaction",
			self.service,
			json={
				"docstatus": 1,
				"date": "2026-11-20",
				"bank_account": self.accounts.north,
				"currency": "EUR",
				"withdrawal": 119,
				"description": "Rechnung 2026-0042",
				"transaction_id": transaction_id,
				**values,
			},
		)
		self.assertEqual(response.status, 200, response.text)
		data = response.json["data"]
		self.assertEqual(data["docstatus"], 1)
		for name, value in values.items():
			with self.subTest(field=name):
				self.assertEqual(data[name], value)
		stored = frappe.db.get_value(DOCTYPE, data["name"], list(values), as_dict=True)
		self.assertEqual(stored, values)

	def test_nothing_of_erpnext_depends_on_the_fields(self):
		"""No standard field fetches from them, depends on them or filters by them."""
		meta = frappe.get_meta(DOCTYPE)
		for field in meta.fields:
			if field.fieldname in NAMES:
				continue
			with self.subTest(field=field.fieldname):
				for key in (
					"fetch_from",
					"depends_on",
					"mandatory_depends_on",
					"read_only_depends_on",
					"options",
				):
					self.assertNotIn("bankbote_", field.get(key) or "")
