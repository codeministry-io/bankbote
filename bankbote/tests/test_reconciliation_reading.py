"""Reading the reconciliation in a site: the list with its groups, the detail with its candidates, the preview of
every kind of voucher with its checks and refusals, and the transit account, for the person who reads, with
their permissions and a bounded number of queries."""

import json
import os
import typing
import unittest
import urllib.parse
from unittest import mock

import frappe
from erpnext.accounts.doctype.payment_entry.payment_entry import get_payment_entry
from frappe.desk.doctype.tag.tag import DocTags
from frappe.desk.form import assign_to
from frappe.tests import IntegrationTestCase

from bankbote.reconciliation import api, icons, reading, views
from bankbote.tests import helpers
from bankbote.tests import reconciliation_data as data
from bankbote.tests import reconciliation_site as s
from bankbote.tests import tax_regime_rows as regime
from bankbote.tests.reconciliation_site import COMPANY

ROWS = "/api/method/bankbote.reconciliation.api.rows"
COUNTED = (
	"Payment Entry",
	"Journal Entry",
	"GL Entry",
	"Bank Transaction Payments",
	"Payment Ledger Entry",
	"ToDo",
	"Comment",
)


def codes(items: list[dict]) -> list[str]:
	return [item["code"] for item in items]


def candidates(detail: dict) -> list[tuple[str, list[str]]]:
	return [(item["name"], codes(item["reasons"])) for item in detail["candidates"]]


class ReadingCase(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.site = s.make_site()

	def setUp(self):
		frappe.set_user("Administrator")
		# Rows another test class committed would join the counts; every test starts without them.
		frappe.db.delete("Bank Transaction", {"company": ["in", [COMPANY, helpers.SOUTH]]})

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()
		super().tearDown()

	def as_user(self, user: str, method, *args, **kwargs):
		frappe.set_user(user)
		try:
			return method(*args, **kwargs)
		finally:
			frappe.set_user("Administrator")

	def rows(self, user: str = s.ACCOUNTANT, **kwargs) -> dict:
		values = {"company": COMPANY, "from_date": str(s.day(40)), "to_date": str(s.day(0))} | kwargs
		return self.as_user(user, api.rows, **values)

	def detail(self, name: str, user: str = s.ACCOUNTANT) -> dict:
		return self.as_user(user, api.row, name)

	def preview(self, name: str, kind: str, choice: dict | None = None, user: str = s.ACCOUNTANT) -> dict:
		return self.as_user(user, api.preview, name, kind, json.dumps(choice or {}))

	def assign(self, row: str, doctype: str, voucher: str):
		from erpnext.accounts.doctype.bank_reconciliation_tool.bank_reconciliation_tool import (
			reconcile_vouchers,
		)

		reconcile_vouchers(row, json.dumps([{"payment_doctype": doctype, "payment_name": voucher}]))

	def counts(self) -> dict:
		return {doctype: frappe.db.count(doctype) for doctype in COUNTED}


class ListTest(ReadingCase):
	LIST_QUERIES = 20

	def test_the_groups_with_their_counts_and_the_rows_of_the_first_group_with_rows(self):
		invoice = s.sales_invoice(1190.0)
		found = s.bank_row(self.site.giro, 1190.0, description=f"Invoice {invoice}", days_ago=5)
		nothing = s.bank_row(self.site.giro, -49.0, description="Example SaaS", days_ago=4)
		partly = s.bank_row(self.site.giro, 300.0, description="Advance", days_ago=3)
		self.assign(partly, "Payment Entry", s.payment(self.site, 100.0, reference_no="ADV"))
		reserved = s.bank_row(self.site.giro, -20.0, description="Rent", days_ago=3)
		s.journal(
			self.site,
			[(self.site.rent, 20, 0), (self.site.giro_ledger, 0, 20)],
			cheque_no=reserved,
			submit=False,
		)
		held = s.bank_row(self.site.giro, -30.0, description="Ask the boss", days_ago=2)
		assign_to.add(
			{
				"assign_to": [s.ACCOUNTANT],
				"doctype": "Bank Transaction",
				"name": held,
				"description": "<p>Ask</p>",
			}
		)
		done = s.bank_row(self.site.giro, 50.0, description="Done", days_ago=2)
		self.assign(done, "Payment Entry", s.payment(self.site, 50.0, reference_no="DONE"))

		value = self.rows()
		self.assertEqual(
			[(group["code"], group["count"]) for group in value["groups"]],
			[("candidate_found", 1), ("nothing_found", 1), ("partly", 1), ("reserved", 1), ("held", 1)],
		)
		self.assertEqual([row["name"] for row in value["rows"]], [found])
		self.assertEqual(value["notes"], [])
		self.assertEqual(tuple(value), views.KEYS["list"])
		for group, name, state in (
			("nothing_found", nothing, "open"),
			("partly", partly, "partly"),
			("reserved", reserved, "reserved"),
			("held", held, "held"),
		):
			with self.subTest(group=group):
				(row,) = self.rows(group=group)["rows"]
				self.assertEqual((row["name"], row["state"]), (name, state))
		(row,) = self.rows(group="held")["rows"]
		self.assertEqual((row["held"], row["hold_note"]), (True, "Ask"))
		(row,) = self.rows(group="reserved")["rows"]
		self.assertTrue(row["reserved_by"].startswith("ACC-JV-"))
		self.assertEqual(row["actions"], ["open_draft"])

	def test_without_any_open_row_every_group_is_empty(self):
		value = self.rows()
		self.assertEqual([group["count"] for group in value["groups"]], [0, 0, 0, 0, 0])
		self.assertEqual(value["rows"], [])

	def test_a_provider_of_proposals_adds_its_group_and_its_rows(self):
		proposed = s.bank_row(self.site.giro, -12.0, description="Proposed")
		s.bank_row(self.site.giro, -13.0, description="Not proposed")
		provider = reading.Proposals(True, lambda names: {name for name in names if name == proposed})
		frappe.set_user(s.ACCOUNTANT)
		value = reading.list_rows(
			COMPANY, bank_account=None, from_date=s.day(40), to_date=s.day(0), proposals=provider
		)
		self.assertEqual(value["groups"][0], {"code": "proposal", "label": "Proposal of a rule", "count": 1})
		self.assertEqual([(row["name"], row["state"]) for row in value["rows"]], [(proposed, "proposal")])

	def test_a_page_holds_fifty_rows_in_the_order_of_date_and_name_and_start_moves_it(self):
		names = [
			s.bank_row(self.site.giro, -1.0 - index, description=f"Row {index}", days_ago=10)
			for index in range(51)
		]
		first = self.rows(group="nothing_found")
		self.assertEqual(first["groups"][1]["count"], 51)
		self.assertEqual([row["name"] for row in first["rows"]], sorted(names)[:50])
		self.assertEqual(
			[row["name"] for row in self.rows(group="nothing_found", start=50)["rows"]], sorted(names)[50:]
		)

	def test_search_by_text_party_or_amount_with_a_bank_account_and_a_date_range(self):
		giro = s.bank_row(
			self.site.giro, -49.0, description="Example SaaS monthly", name="Example SaaS", days_ago=5
		)
		savings = s.bank_row(self.site.savings, -1234.5, description="Something", days_ago=5)
		old = s.bank_row(self.site.giro, -49.0, description="Example SaaS monthly", days_ago=60)

		def names(**kwargs):
			return [row["name"] for row in self.rows(group="nothing_found", **kwargs)["rows"]]

		self.assertEqual(names(search="saas"), [giro])
		self.assertEqual(names(search="example saas"), [giro])
		self.assertEqual(names(search="1234,50"), [savings])
		self.assertEqual(names(search="1234.5"), [savings])
		self.assertEqual(names(search="1.234,50"), [savings])
		self.assertEqual(names(search="\u2212 1.234,50 €"), [savings])
		self.assertEqual(names(search="49"), [giro])
		self.assertEqual(names(search="  "), sorted([giro, savings]))
		self.assertEqual(names(bank_account=self.site.savings), [savings])
		self.assertEqual(names(from_date=str(s.day(70)), to_date=str(s.day(50))), [old])

	def test_too_many_rows_or_invoices_are_cut_off_with_a_note(self):
		for index in range(3):
			s.bank_row(self.site.giro, -1.0 - index, description=f"Row {index}")
			s.sales_invoice(10.0 + index)
		with mock.patch.object(reading, "MAX_ROWS", 2), mock.patch.object(reading, "MAX_INVOICES", 1):
			value = self.rows(group="nothing_found")
		self.assertEqual(codes(value["notes"]), ["too_many_rows", "too_many_invoices"])
		self.assertEqual(value["notes"][0]["params"], {"total": "3", "limit": "2"})
		self.assertEqual((len(value["rows"]), value["total"]), (2, 3))

	def test_the_counts_and_the_total_cover_the_whole_range(self):
		for index in range(7):
			s.bank_row(self.site.giro, -1.0 - index, description=f"Row {index}", days_ago=index * 30)
		value = self.rows(from_date=str(s.day(400)))
		self.assertEqual((value["total"], value["groups"][1]["count"]), (7, 7))
		self.assertEqual(value["notes"], [])

	def test_a_list_costs_the_same_number_of_queries_for_few_and_for_many_rows(self):
		def queries() -> int:
			self.rows()
			with mock.patch.object(frappe.db, "sql", wraps=frappe.db.sql) as sql:
				self.rows()
			return sql.call_count

		for index in range(3):
			s.bank_row(
				self.site.giro,
				-1.0 - index,
				description=f"Row {index}",
				iban=(data.SUPPLIER_IBAN, data.CUSTOMER_IBAN)[index % 2],
				transaction_id=f"few-{index}",
			)
			s.sales_invoice(10.0 + index)
		few = queries()
		for index in range(30):
			s.bank_row(
				self.site.giro,
				100.0 + index,
				description=f"Many {index}",
				iban=data.CUSTOMER_IBAN,
				transaction_id=f"many-{index}",
			)
			s.sales_invoice(100.0 + index)
		self.assertEqual(queries(), few)
		self.assertLessEqual(few, self.LIST_QUERIES)


class IconTest(ReadingCase):
	LOGO = "/files/bankbote-example-customer.png"

	def test_every_row_has_an_icon_and_its_keys_are_the_documented_ones(self):
		s.bank_row(self.site.giro, -49.0, description="Example SaaS", name="Example SaaS GmbH")
		(row,) = self.rows()["rows"]
		self.assertEqual(tuple(row["icon"]), icons.KEYS)
		self.assertEqual((row["icon"]["kind"], row["icon"]["text"]), ("initials", "ES"))

	def test_a_row_shows_the_image_of_its_party_and_the_image_of_the_party_of_its_iban(self):
		frappe.db.set_value("Customer", s.CUSTOMER, "image", self.LOGO)
		s.bank_row(
			self.site.giro,
			50.0,
			name="Other Name",
			party_type="Customer",
			party=s.CUSTOMER,
			transaction_id="i-1",
		)
		s.bank_row(self.site.giro, 60.0, name="Other Name", iban=data.CUSTOMER_IBAN, transaction_id="i-2")
		s.bank_row(self.site.giro, 70.0, name="Other Name", transaction_id="i-3")
		found = {row["amount"]: row["icon"] for row in self.rows(group="nothing_found")["rows"]}
		self.assertEqual((found["50.00"]["kind"], found["50.00"]["url"]), ("image", self.LOGO))
		self.assertEqual((found["60.00"]["kind"], found["60.00"]["url"]), ("image", self.LOGO))
		self.assertEqual(found["70.00"]["kind"], "initials")

	def test_an_image_that_is_not_a_file_of_the_site_is_never_sent(self):
		frappe.db.set_value("Customer", s.CUSTOMER, "image", "https://example.com/logo.png")
		s.bank_row(self.site.giro, 50.0, name="Other Name", party_type="Customer", party=s.CUSTOMER)
		(row,) = self.rows()["rows"]
		self.assertEqual(row["icon"]["kind"], "initials")
		self.assertNotIn("example.com", json.dumps(self.rows()))

	def test_a_transfer_between_own_accounts_has_its_icon(self):
		s.bank_row(self.site.giro, -100.0, name="Own account", iban=data.SAVINGS_IBAN)
		(row,) = self.rows()["rows"]
		self.assertEqual((row["icon"]["kind"], row["icon"]["name"]), ("icon", "arrow-left-right"))

	def test_the_detail_names_the_company_of_the_row(self):
		name = s.bank_row(self.site.giro, 50.0, name="Example Payer")
		self.assertEqual(
			self.detail(name)["company"], frappe.db.get_value("Bank Transaction", name, "company")
		)

	def test_the_detail_shows_the_images_of_the_row_and_of_its_candidates(self):
		frappe.db.set_value("Customer", s.CUSTOMER, "image", self.LOGO)
		invoice = s.sales_invoice(1190.0)
		name = s.bank_row(
			self.site.giro, 1190.0, description=f"Invoice {invoice}", party_type="Customer", party=s.CUSTOMER
		)
		detail = self.detail(name)
		self.assertEqual(detail["row"]["icon"]["url"], self.LOGO)
		self.assertEqual(detail["candidates"][0]["icon"]["url"], self.LOGO)

	def test_the_party_images_of_a_list_cost_the_same_queries_for_few_and_for_many_rows(self):
		frappe.db.set_value("Customer", s.CUSTOMER, "image", self.LOGO)

		def queries() -> int:
			self.rows(group="nothing_found")
			with mock.patch.object(frappe.db, "sql", wraps=frappe.db.sql) as sql:
				self.rows(group="nothing_found")
			return sql.call_count

		for index in range(2):
			s.bank_row(
				self.site.giro,
				10.0 + index,
				party_type="Customer",
				party=s.CUSTOMER,
				transaction_id=f"q-{index}",
			)
		few = queries()
		for index in range(30):
			s.bank_row(
				self.site.giro,
				100.0 + index,
				party_type="Customer",
				party=s.CUSTOMER,
				transaction_id=f"r-{index}",
			)
		self.assertEqual(queries(), few)


class PartyNameTest(ReadingCase):
	"""The party ERPNext suggests for a row is named with its id behind its name, read with the images of the
	parties of the page in the same queries."""

	NAME = "Bankbote Beispielkunde GmbH"

	def test_the_suggested_party_of_a_row_is_named_in_the_list_and_in_the_detail(self):
		frappe.db.set_value("Customer", s.CUSTOMER, "customer_name", self.NAME)
		name = s.bank_row(self.site.giro, 50.0, name="Other Name", party_type="Customer", party=s.CUSTOMER)
		label = {"known": True, "value": f"{self.NAME} ({s.CUSTOMER})"}
		(row,) = self.rows()["rows"]
		self.assertEqual((row["suggested_party"]["value"], row["suggested_party_label"]), (s.CUSTOMER, label))
		self.assertEqual(self.detail(name)["row"]["suggested_party_label"], label)

	def test_a_party_whose_name_is_its_id_or_that_is_gone_is_named_by_its_id(self):
		same = s.bank_row(self.site.giro, 50.0, party_type="Customer", party=s.CUSTOMER, transaction_id="n-1")
		gone = s.bank_row(self.site.giro, 60.0, transaction_id="n-2")
		frappe.db.set_value(
			"Bank Transaction", gone, {"party_type": "Supplier", "party": "Bankbote Gibt Es Nicht"}
		)
		self.assertEqual(self.detail(same)["row"]["suggested_party_label"]["value"], s.CUSTOMER)
		self.assertEqual(self.detail(gone)["row"]["suggested_party_label"]["value"], "Bankbote Gibt Es Nicht")

	def test_an_employee_is_named_too(self):
		employee = (
			frappe.get_doc(
				{
					"doctype": "Employee",
					"first_name": "Erika",
					"last_name": "Beispiel",
					"company": s.COMPANY,
					"status": "Active",
					"gender": "Female",
					"date_of_birth": "1990-01-01",
					"date_of_joining": "2020-01-01",
				}
			)
			.insert(ignore_permissions=True, ignore_links=True, ignore_mandatory=True)
			.name
		)
		name = s.bank_row(self.site.giro, -50.0, party_type="Employee", party=employee)
		self.assertEqual(
			self.detail(name)["row"]["suggested_party_label"]["value"], f"Erika Beispiel ({employee})"
		)

	def test_the_names_of_a_list_cost_the_same_queries_for_few_and_for_many_rows(self):
		frappe.db.set_value("Customer", s.CUSTOMER, "customer_name", self.NAME)

		def queries() -> int:
			self.rows(group="nothing_found")
			with mock.patch.object(frappe.db, "sql", wraps=frappe.db.sql) as sql:
				self.rows(group="nothing_found")
			return sql.call_count

		s.bank_row(self.site.giro, 10.0, party_type="Customer", party=s.CUSTOMER, transaction_id="p-0")
		few = queries()
		for index in range(30):
			s.bank_row(
				self.site.giro,
				100.0 + index,
				party_type="Customer",
				party=s.CUSTOMER,
				transaction_id=f"p-{index + 1}",
			)
		self.assertEqual(queries(), few)
		labels = {row["suggested_party_label"]["value"] for row in self.rows(group="nothing_found")["rows"]}
		self.assertEqual(labels, {f"{self.NAME} ({s.CUSTOMER})"})


class StateTest(ReadingCase):
	def test_rows_with_the_same_transaction_id_on_one_account_are_possible_duplicates(self):
		first = s.bank_row(self.site.giro, 50.0, transaction_id="b1-r-0001", days_ago=5)
		self.assign(first, "Payment Entry", s.payment(self.site, 50.0, reference_no="P"))
		second = s.bank_row(self.site.giro, 50.0, transaction_id="b1-r-0001")
		elsewhere = s.bank_row(self.site.savings, 50.0, transaction_id="b1-r-0001")
		row = self.detail(second)["row"]
		self.assertEqual((row["possible_duplicate"], row["actions"]), (True, ["settle_duplicate"]))
		self.assertFalse(self.detail(elsewhere)["row"]["possible_duplicate"])
		DocTags("Bank Transaction").add(second, reading.NOT_A_DUPLICATE)
		self.assertFalse(self.detail(second)["row"]["possible_duplicate"])

	def test_a_field_another_app_may_add_reserves_a_row_where_the_site_has_it(self):
		name = s.bank_row(self.site.giro, -20.0)
		found = reading.states(
			COMPANY, [frappe._dict(name=name, reserved_voucher="ACC-JV-OTHER")], reading.NO_PROPOSALS
		)
		self.assertEqual(found.reserved, {name: ("", "ACC-JV-OTHER")})
		self.assertEqual(
			reading.states(COMPANY, [], reading.NO_PROPOSALS),
			reading.States({}, {}, frozenset(), frozenset()),
		)

	def test_a_submitted_voucher_that_names_the_row_is_its_first_candidate(self):
		name = s.bank_row(self.site.giro, 300.0, description="Payment", iban=data.CUSTOMER_IBAN)
		voucher = s.payment(self.site, 300.0, reference_no=name)
		self.assertEqual(
			candidates(self.detail(name))[0],
			(voucher, ["voucher_names_row", "amount_equals_document", "party_iban"]),
		)


class FactsTest(ReadingCase):
	def test_an_empty_field_is_known_and_empty(self):
		name = s.bank_row(self.site.giro, -7.5)
		row = self.detail(name)["row"]
		for key in ("description", "reference", "counterparty", "iban", "transaction_id"):
			with self.subTest(key=key):
				self.assertEqual(row[key], {"known": True, "value": ""})
		self.assertTrue(all(item["value"]["known"] for item in row["fields"]))

	def test_a_field_the_site_does_not_have_is_unknown(self):
		name = s.bank_row(self.site.giro, -7.5, description="Fee", bankbote_end_to_end_id="E2E-1")
		missing = {"transaction_type", "bankbote_end_to_end_id"}
		meta = frappe.get_meta("Bank Transaction")

		class Narrower:
			def __getattr__(self, attribute):
				return getattr(meta, attribute)

			def has_field(self, fieldname):
				return fieldname not in missing and meta.has_field(fieldname)

		real = frappe.get_meta
		with mock.patch.object(
			reading.frappe,
			"get_meta",
			lambda doctype, *args, **kwargs: (
				Narrower() if doctype == "Bank Transaction" else real(doctype, *args, **kwargs)
			),
		):
			row = self.detail(name)["row"]
		self.assertEqual(row["transaction_type"], {"known": False, "value": None})
		fields = {item["fieldname"]: item["value"] for item in row["fields"]}
		self.assertEqual(fields["bankbote_end_to_end_id"], {"known": False, "value": None})
		self.assertEqual(row["description"], {"known": True, "value": "Fee"})


class CandidatesTest(ReadingCase):
	def test_open_invoices_by_number_amount_and_the_exact_iban_of_an_enabled_party(self):
		invoice = s.sales_invoice(1190.0)
		other = s.sales_invoice(595.0)
		s.sales_invoice(-1190.0, return_against=invoice)
		bill = s.purchase_invoice(952.0, bill_no="4711")
		deposit = s.bank_row(
			self.site.giro, 1190.0, description=f"RE {invoice} thank you", iban=data.CUSTOMER_IBAN
		)
		self.assertEqual(
			candidates(self.detail(deposit)),
			[
				(
					invoice,
					[
						"invoice_number_in_text",
						"amount_equals_outstanding",
						"party_iban",
						"within_payment_terms",
					],
				),
				(other, ["party_iban", "within_payment_terms"]),
			],
		)
		withdrawal = s.bank_row(self.site.giro, -952.0, description="Bill 4711", iban=data.SUPPLIER_IBAN)
		self.assertEqual(
			candidates(self.detail(withdrawal)),
			[
				(
					bill,
					[
						"invoice_number_in_text",
						"amount_equals_outstanding",
						"party_iban",
						"within_payment_terms",
					],
				)
			],
		)
		frappe.db.set_value("Supplier", s.SUPPLIER, "disabled", 1)
		self.assertEqual(
			candidates(self.detail(withdrawal)),
			[(bill, ["invoice_number_in_text", "amount_equals_outstanding", "within_payment_terms"])],
		)

	def test_vouchers_on_the_ledger_account_of_the_row_by_reference_and_amount(self):
		payment = s.payment(self.site, 300.0, reference_no="ABC-1")
		s.payment(self.site, 300.0, reference_no="ABC-1", ledger=self.site.savings_ledger)
		journal = s.journal(
			self.site, [(self.site.giro_ledger, 0, 80), (self.site.rent, 80, 0)], cheque_no="RENT-11"
		)
		s.journal(
			self.site, [(self.site.giro_ledger, 0, 80), (self.site.rent, 80, 0)], cheque_no="OLD", days_ago=90
		)
		deposit = s.bank_row(self.site.giro, 300.0, reference="ABC-1")
		self.assertEqual(
			candidates(self.detail(deposit)), [(payment, ["reference_matches", "amount_equals_document"])]
		)
		withdrawal = s.bank_row(self.site.giro, -80.0, reference="RENT-11")
		self.assertEqual(
			candidates(self.detail(withdrawal)), [(journal, ["reference_matches", "amount_equals_document"])]
		)

	def test_the_counter_leg_of_a_transfer_between_own_accounts(self):
		out = s.bank_row(self.site.giro, -500.0, iban=data.SAVINGS_IBAN, days_ago=4)
		into = s.bank_row(self.site.savings, 500.0, iban=data.GIRO_IBAN, days_ago=2)
		self.assertEqual(
			candidates(self.detail(out)),
			[(into, ["own_account_iban", "amount_equals_document", "within_transfer_window"])],
		)
		self.assertEqual(candidates(self.detail(into))[0][0], out)

	def test_the_ibans_of_the_payment_service_are_learnt_from_paired_rows(self):
		field = "bankbote_paypal_bank_reference_id"
		service = s.bank_row(
			self.site.service, 100.0, transaction_type="T0300", days_ago=30, **{field: "1AB23456CD"}
		)
		paired = s.bank_row(
			self.site.giro, -100.0, description="PP 1AB23456CD", iban=data.SERVICE_IBAN, days_ago=30
		)
		self.assertEqual(
			candidates(self.detail(paired)),
			[(service, ["service_reference_in_text", "amount_equals_document"])],
		)
		lonely = s.bank_row(self.site.giro, -60.0, description="PP 9ZZ", iban=data.SERVICE_IBAN)
		detail = self.detail(lonely)
		self.assertEqual(codes(detail["notes"]), ["counterpart_missing"])
		self.assertEqual(detail["candidates"], [])


class PermissionTest(ReadingCase):
	def test_a_person_restricted_to_one_company_never_sees_the_rows_of_another(self):
		south = s.bank_row(f"Giro Süd - {helpers.BANK}", 10.0, company=helpers.SOUTH, description="South")
		here = s.bank_row(self.site.giro, -10.0, description="Here")
		user = s.ACCOUNTANT_HERE_ONLY
		values = {"from_date": str(s.day(40)), "to_date": str(s.day(0))}
		self.assertEqual([row["name"] for row in self.rows(user, group="nothing_found")["rows"]], [here])
		for method, args in (
			(api.rows, {"company": helpers.SOUTH, **values}),
			(api.transit, {"company": helpers.SOUTH}),
			(api.row, {"bank_transaction": south}),
			(api.preview, {"bank_transaction": south, "kind": "bank_fee", "choice": "{}"}),
		):
			with (
				self.subTest(method=method.__name__),
				self.assertRaises((frappe.PermissionError, frappe.DoesNotExistError)),
			):
				self.as_user(user, method, **args)
		self.assertEqual(
			[
				row["name"]
				for row in self.rows(s.ACCOUNTANT, company=helpers.SOUTH, group="candidate_found")["rows"]
			]
			+ [
				row["name"]
				for row in self.rows(s.ACCOUNTANT, company=helpers.SOUTH, group="nothing_found")["rows"]
			],
			[south],
		)

	def test_the_service_user_of_the_connector_is_refused_everywhere(self):
		name = s.bank_row(self.site.giro, -10.0)
		for method, args in (
			(api.rows, {"company": COMPANY, "from_date": str(s.day(9)), "to_date": str(s.day(0))}),
			(api.transit, {"company": COMPANY}),
			(api.row, {"bank_transaction": name}),
			(api.preview, {"bank_transaction": name, "kind": "bank_fee", "choice": "{}"}),
		):
			with self.subTest(method=method.__name__), self.assertRaises(frappe.PermissionError) as refused:
				self.as_user(helpers.SERVICE, method, **args)
			self.assertIn(api.NOT_A_WORKBENCH_USER, str(refused.exception))

	def test_a_company_without_enabled_settings_is_not_read(self):
		frappe.db.set_value("Reconciliation Settings", COMPANY, "enabled", 0)
		with self.assertRaises(frappe.ValidationError) as refused:
			self.rows()
		self.assertIn(reading.NOT_SET_UP.format(COMPANY), str(refused.exception))

	def test_a_row_that_does_not_exist_or_is_not_submitted(self):
		with self.assertRaises(frappe.DoesNotExistError):
			self.detail("ACC-BTN-0000-00000")
		draft = frappe.get_doc(
			{
				"doctype": "Bank Transaction",
				"date": s.day(1),
				"bank_account": self.site.giro,
				"company": COMPANY,
				"deposit": 5,
				"currency": "EUR",
			}
		).insert()
		with self.assertRaises(frappe.ValidationError) as refused:
			self.detail(draft.name)
		self.assertIn(reading.NOT_SUBMITTED.format(draft.name), str(refused.exception))

	def test_the_list_over_http_only_with_get_and_only_for_the_accounting(self):
		path = f"{ROWS}?company={COMPANY}&from_date={s.day(9)}&to_date={s.day(0)}"
		response = helpers.request("GET", path, helpers.api_token(s.ACCOUNTANT))
		self.assertEqual(response.status, 200, response.text)
		self.assertEqual(tuple(response.message), views.KEYS["list"])
		self.assertEqual(helpers.request("POST", path, helpers.api_token(s.ACCOUNTANT)).status, 403)
		self.assertEqual(helpers.request("GET", path, helpers.api_token(helpers.SERVICE)).status, 403)


class PreviewTest(ReadingCase):
	# The checks of the assignment of a customer's payment without an invoice.
	checks_of_an_advance = ("row", "currency")

	def assert_refused(self, value: dict, reason: str, message: str):
		self.assertEqual((value["ok"], value["reason"]), (False, reason), value)
		self.assertIn(message, value["message"])

	def test_a_payment_of_two_invoices_with_credit_left_writes_nothing(self):
		first = s.purchase_invoice(595.0, bill_no="4711")
		second = s.purchase_invoice(357.0, bill_no="4712")
		name = s.bank_row(self.site.giro, -1000.0, description="4711 4712", iban=data.SUPPLIER_IBAN)
		before = self.counts()
		modified = frappe.db.get_value("Bank Transaction", name, "modified")
		choice = {
			"invoices": [
				{"doctype": "Purchase Invoice", "name": first},
				{"doctype": "Purchase Invoice", "name": second},
			]
		}
		value = self.preview(name, "pay_invoices", choice)
		self.assertEqual(tuple(value), views.KEYS["preview"])
		self.assertEqual(
			(value["kind"], value["doctype"], value["posting_date"], value["reference_no"]),
			("payment", "Payment Entry", str(s.day(3)), name),
		)
		self.assertEqual(
			[(line["account"], line["debit"], line["credit"], line["party"]) for line in value["lines"]],
			[
				(self.site.payable, "1000.00", "0.00", s.SUPPLIER),
				(self.site.giro_ledger, "0.00", "1000.00", ""),
			],
		)
		self.assertEqual(
			[(item["invoice"], item["allocated"]) for item in value["allocations"]],
			[(first, "595.00"), (second, "357.00")],
		)
		self.assertEqual(value["unallocated"], "48.00")
		self.assertEqual(
			[check["sentence"]["code"] for check in value["checks"]],
			["period_open", "row_free", "currency_matches"],
		)
		self.assertEqual(
			value["preview_digest"], self.preview(name, "pay_invoices", choice)["preview_digest"]
		)
		reverse = {"invoices": list(reversed(choice["invoices"]))}
		self.assertNotEqual(
			value["preview_digest"], self.preview(name, "pay_invoices", reverse)["preview_digest"]
		)
		self.assertEqual(self.counts(), before)
		self.assertEqual(frappe.db.get_value("Bank Transaction", name, "modified"), modified)

	def test_a_bank_fee_a_transfer_leg_a_counter_account_and_an_assignment(self):
		fee = s.bank_row(self.site.giro, -7.5, description="Fee")
		value = self.preview(fee, "bank_fee")
		self.assertEqual((value["kind"], value["doctype"]), ("bank_fee", "Journal Entry"))
		self.assertEqual(
			[(line["account"], line["debit"]) for line in value["lines"]],
			[(self.site.fee, "7.50"), (self.site.giro_ledger, "0.00")],
		)
		value = self.preview(fee, "bank_entry", {"account": self.site.rent, "remark": "March"})
		self.assertEqual(
			(value["kind"], value["user_remark"], value["lines"][0]["account"]),
			("counter_account", "March", self.site.rent),
		)
		out = s.bank_row(self.site.giro, -500.0, iban=data.SAVINGS_IBAN)
		into = s.bank_row(self.site.savings, 500.0, iban=data.GIRO_IBAN)
		value = self.preview(out, "transfer_leg", {"counter_row": into})
		self.assertEqual(
			[line["account"] for line in value["lines"]], [self.site.transit, self.site.giro_ledger]
		)
		self.assertEqual(codes(value["notes"]), ["counter_leg"])
		payment = s.payment(self.site, 400.0, reference_no="ADV")
		deposit = s.bank_row(self.site.giro, 300.0)
		value = self.preview(deposit, "assign_voucher", {"doctype": "Payment Entry", "name": payment})
		self.assertEqual((value["kind"], value["voucher_name"]), ("assign_voucher", payment))
		self.assertEqual(
			value["allocations"][0] | {},
			{
				"doctype": "Payment Entry",
				"invoice": payment,
				"outstanding": "400.00",
				"allocated": "300.00",
				"remainder": "100.00",
			},
		)
		self.assertEqual(tuple(check["code"] for check in value["checks"]), self.checks_of_an_advance)

	def test_an_assignment_offers_only_what_is_still_unallocated_of_the_voucher(self):
		payment = s.payment(self.site, 400.0, reference_no="ADV")
		self.assign(s.bank_row(self.site.giro, 300.0, days_ago=4), "Payment Entry", payment)
		deposit = s.bank_row(self.site.giro, 300.0)
		value = self.preview(deposit, "assign_voucher", {"doctype": "Payment Entry", "name": payment})
		self.assertEqual((value["allocations"][0]["outstanding"], value["unallocated"]), ("100.00", "200.00"))
		self.assign(s.bank_row(self.site.giro, 100.0, days_ago=4), "Payment Entry", payment)
		self.assert_refused(
			self.preview(deposit, "assign_voucher", {"doctype": "Payment Entry", "name": payment}),
			"voucher_used_up",
			"fully reconciled with other bank transactions",
		)

	def test_choices_that_cannot_be_shown_are_refused_with_a_reason(self):
		invoice = s.sales_invoice(100.0)
		paid = s.sales_invoice(50.0)
		deposit = s.bank_row(self.site.giro, 100.0)
		withdrawal = s.bank_row(self.site.giro, -100.0)
		other_party = frappe.get_doc(
			{
				"doctype": "Sales Invoice",
				"company": COMPANY,
				"customer": s.OTHER_CUSTOMER,
				"currency": "EUR",
				"posting_date": s.day(5),
				"set_posting_time": 1,
				"due_date": s.day(0),
				"selling_price_list": "Bankbote Selling",
				"items": [{"item_code": s.ITEM, "qty": 1, "rate": 10}],
			}
		).insert()
		other_party.submit()
		settled = get_payment_entry(
			"Sales Invoice", paid, bank_account=self.site.giro_ledger, reference_date=s.day(6)
		)
		settled.update({"reference_no": "PAID", "posting_date": s.day(6)})
		settled.insert()
		settled.submit()
		on_savings = s.payment(self.site, 100.0, ledger=self.site.savings_ledger)
		outgoing = s.payment(self.site, 100.0, payment_type="Pay")
		cases = (
			(deposit, "sideways", {}, "unknown_kind", reading.UNKNOWN_KIND),
			(deposit, "pay_invoices", {"invoices": "x"}, "invalid_choice", reading.INVALID_CHOICE),
			(
				deposit,
				"pay_invoices",
				{"invoices": [{"doctype": "Quotation", "name": "x"}]},
				"invalid_choice",
				reading.INVALID_CHOICE,
			),
			(deposit, "pay_invoices", {"invoices": []}, "no_invoice", "Select at least one invoice."),
			(
				deposit,
				"pay_invoices",
				{"invoices": [{"doctype": "Sales Invoice", "name": paid}]},
				"invoice_not_open",
				"is not an open invoice",
			),
			(
				deposit,
				"pay_invoices",
				{
					"invoices": [
						{"doctype": "Sales Invoice", "name": invoice},
						{"doctype": "Sales Invoice", "name": other_party.name},
					]
				},
				"several_parties",
				"belongs to another party",
			),
			(
				withdrawal,
				"pay_invoices",
				{"invoices": [{"doctype": "Sales Invoice", "name": invoice}]},
				"wrong_direction",
				"does not fit the direction",
			),
			(
				deposit,
				"assign_voucher",
				{"doctype": "Sales Invoice", "name": invoice},
				"invalid_choice",
				reading.INVALID_CHOICE,
			),
			(
				deposit,
				"assign_voucher",
				{"doctype": "Payment Entry", "name": "ACC-PAY-0000-00000"},
				"voucher_not_found",
				"is not a submitted voucher",
			),
			(
				deposit,
				"assign_voucher",
				{"doctype": "Payment Entry", "name": on_savings},
				"voucher_not_on_account",
				"does not book on the bank account",
			),
			(
				deposit,
				"assign_voucher",
				{"doctype": "Payment Entry", "name": outgoing},
				"voucher_wrong_direction",
				"books in the other direction",
			),
			(withdrawal, "bank_entry", {}, "invalid_choice", reading.INVALID_CHOICE),
			(
				withdrawal,
				"bank_entry",
				{"account": "Nowhere - BBA"},
				"account_not_found",
				"is not an account of",
			),
			(
				withdrawal,
				"bank_entry",
				{"account": f"Indirect Expenses - {s.ABBR}"},
				"account_not_postable",
				"group or disabled",
			),
			(
				withdrawal,
				"bank_entry",
				{"account": s.tax_template_account(self.site)},
				"tax_account_of_a_template",
				"is a tax account of the tax template",
			),
			(
				withdrawal,
				"bank_entry",
				{"account": self.site.payable},
				"account_not_a_counter_account",
				"books no party",
			),
			(
				withdrawal,
				"bank_entry",
				{"account": self.site.savings_ledger},
				"account_not_a_counter_account",
				"books no party",
			),
			(
				withdrawal,
				"bank_entry",
				{"account": helpers.make_account(helpers.SOUTH, "Miete Süd", "Expense")},
				"account_not_found",
				"is not an account of",
			),
			(
				withdrawal,
				"transfer_leg",
				{"counter_row": withdrawal},
				"counter_row_not_found",
				"is not a bank transaction of",
			),
			(
				withdrawal,
				"transfer_leg",
				{"counter_row": "ACC-BTN-0000-00000"},
				"counter_row_not_found",
				"is not a bank transaction of",
			),
		)
		for row, kind, choice, reason, message in cases:
			with self.subTest(kind=kind, reason=reason, choice=choice):
				self.assert_refused(self.preview(row, kind, choice), reason, message)
		self.assert_refused(
			self.as_user(s.ACCOUNTANT, api.preview, deposit, "bank_fee", "[1]"),
			"invalid_choice",
			reading.INVALID_CHOICE,
		)

	def test_a_tax_account_no_tax_template_uses_is_a_counter_account(self):
		row = s.bank_row(self.site.giro, -1234.56, name="Finanzamt Beispielstadt")
		preview = self.preview(row, "bank_entry", {"account": self.site.tax_payments})
		self.assertTrue(preview.get("ok", True), preview)
		self.assertEqual(
			[(line["account"], line["debit"], line["credit"]) for line in preview["lines"]],
			[(self.site.tax_payments, "1234.56", "0.00"), (self.site.giro_ledger, "0.00", "1234.56")],
		)

	def test_a_voucher_already_assigned_to_the_row_and_a_row_already_reconciled(self):
		payment = s.payment(self.site, 50.0, reference_no="P")
		deposit = s.bank_row(self.site.giro, 100.0)
		self.assign(deposit, "Payment Entry", payment)
		self.assert_refused(
			self.preview(deposit, "assign_voucher", {"doctype": "Payment Entry", "name": payment}),
			"voucher_already_assigned",
			"already assigned to this bank transaction",
		)
		self.assign(deposit, "Payment Entry", s.payment(self.site, 50.0, reference_no="Q"))
		self.assert_refused(self.preview(deposit, "bank_fee"), "row_reconciled", "already fully reconciled")

	def test_a_kind_without_its_account_in_the_settings(self):
		frappe.db.set_value(
			"Reconciliation Settings", COMPANY, {"fee_account": None, "transit_account": None}
		)
		withdrawal = s.bank_row(self.site.giro, -7.5)
		self.assert_refused(self.preview(withdrawal, "bank_fee"), "no_fee_account", "No fee account")
		self.assert_refused(
			self.preview(withdrawal, "transfer_leg"), "no_transit_account", "No transit account"
		)

	def test_the_checks_of_the_row(self):
		held = s.bank_row(self.site.giro, -7.5)
		assign_to.add(
			{"assign_to": [s.ACCOUNTANT], "doctype": "Bank Transaction", "name": held, "description": "Wait"}
		)
		reserved = s.bank_row(self.site.giro, -7.5)
		draft = s.payment(self.site, 7.5, payment_type="Pay", reference_no=reserved, submit=False)
		duplicate = s.bank_row(self.site.giro, -7.5, transaction_id="dup")
		s.bank_row(self.site.giro, -7.5, transaction_id="dup")
		for name, outcome in ((held, "row_held"), (reserved, "row_reserved"), (duplicate, "row_duplicate")):
			with self.subTest(outcome=outcome):
				check = self.preview(name, "bank_fee")["checks"][1]
				self.assertEqual(
					(check["code"], check["passed"], check["sentence"]["code"]), ("row", False, outcome)
				)
		self.assertEqual(
			self.preview(reserved, "bank_fee")["checks"][1]["sentence"]["params"], {"voucher": draft}
		)

	def test_the_three_locks_of_a_period_and_the_roles_that_open_them(self):
		name = s.bank_row(self.site.giro, -7.5, days_ago=10)

		def period() -> dict:
			return self.preview(name, "bank_fee")["checks"][0]

		self.assertEqual((period()["passed"], period()["sentence"]["code"]), (True, "period_open"))
		frappe.db.set_value("Company", COMPANY, "accounts_frozen_till_date", s.day(5))
		self.assertEqual((period()["passed"], period()["sentence"]["code"]), (False, "accounts_frozen"))
		frappe.db.set_value("Company", COMPANY, "role_allowed_for_frozen_entries", "Accounts User")
		self.assertEqual(period()["sentence"]["code"], "period_open")
		frappe.db.set_value("Company", COMPANY, "accounts_frozen_till_date", None)
		closing = frappe.new_doc("Period Closing Voucher")
		closing.update(
			{
				"company": COMPANY,
				"period_start_date": s.day(400),
				"period_end_date": s.day(8),
				"transaction_date": s.day(8),
				"docstatus": 1,
			}
		)
		closing.db_insert()
		self.assertEqual(period()["sentence"]["code"], "books_closed")
		closing.db_set("period_end_date", s.day(20))
		self.assertEqual(period()["sentence"]["code"], "period_open")
		accounting = frappe.get_doc(
			{
				"doctype": "Accounting Period",
				"period_name": "Bankbote closed",
				"company": COMPANY,
				"start_date": s.day(15),
				"end_date": s.day(5),
				"closed_documents": [{"document_type": "Journal Entry", "closed": 1}],
			}
		).insert()
		self.assertEqual(period()["sentence"]["code"], "accounting_period_closed")
		self.assertEqual(
			self.preview(name, "bank_entry", {"account": self.site.rent})["checks"][0]["sentence"]["code"],
			"accounting_period_closed",
		)
		accounting.db_set("exempted_role", "Accounts User")
		self.assertEqual(period()["sentence"]["code"], "period_open")

	def test_a_row_in_another_currency_than_the_company(self):
		ledger = frappe.get_doc(
			{
				"doctype": "Account",
				"company": COMPANY,
				"account_name": "Giro USD",
				"parent_account": f"Bank Accounts - {s.ABBR}",
				"account_type": "Bank",
				"root_type": "Asset",
				"account_currency": "USD",
			}
		).insert()
		account = frappe.get_doc(
			{
				"doctype": "Bank Account",
				"account_name": "Abgleich USD",
				"bank": helpers.BANK,
				"is_company_account": 1,
				"company": COMPANY,
				"account": ledger.name,
			}
		).insert()
		row = frappe.get_doc(
			{
				"doctype": "Bank Transaction",
				"date": s.day(1),
				"bank_account": account.name,
				"company": COMPANY,
				"withdrawal": 7.5,
				"currency": "USD",
			}
		).insert()
		row.submit()
		frappe.db.set_value("Reconciliation Settings", COMPANY, "fee_account", self.site.fee)
		check = self.preview(row.name, "bank_fee")["checks"][2]
		self.assertEqual(
			(check["passed"], check["sentence"]["params"]),
			(False, {"currency": "USD", "company_currency": "EUR"}),
		)


class TransitTest(ReadingCase):
	def test_the_balance_per_currency_and_the_legs_still_open(self):
		self.assertEqual(
			self.as_user(s.ACCOUNTANT, api.transit, COMPANY),
			{"account": self.site.transit, "balances": [], "open_legs": [], "notes": []},
		)
		out = s.bank_row(self.site.giro, -500.0, days_ago=4)
		into = s.bank_row(self.site.savings, 500.0, days_ago=2)
		lonely = s.bank_row(self.site.giro, -70.0, days_ago=1)
		s.journal(
			self.site,
			[(self.site.transit, 500, 0), (self.site.giro_ledger, 0, 500)],
			cheque_no=out,
			days_ago=4,
		)
		s.journal(
			self.site,
			[(self.site.savings_ledger, 500, 0), (self.site.transit, 0, 500)],
			cheque_no=into,
			days_ago=2,
		)
		leg = s.journal(
			self.site,
			[(self.site.transit, 70, 0), (self.site.giro_ledger, 0, 70)],
			cheque_no=lonely,
			days_ago=1,
		)
		value = self.as_user(s.ACCOUNTANT, api.transit, COMPANY)
		self.assertEqual(tuple(value), views.KEYS["transit"])
		self.assertEqual(value["balances"], [{"currency": "EUR", "balance": "70.00"}])
		self.assertEqual(
			value["open_legs"],
			[
				{
					"voucher": leg,
					"bank_transaction": lonely,
					"bank_account": self.site.giro,
					"date": str(s.day(1)),
					"direction": "in",
					"amount": "70.00",
					"currency": "EUR",
				}
			],
		)
		with mock.patch.object(reading, "MAX_LEGS", 2):
			self.assertEqual(
				codes(self.as_user(s.ACCOUNTANT, api.transit, COMPANY)["notes"]), ["too_many_legs"]
			)

	def test_without_a_transit_account(self):
		frappe.db.set_value("Reconciliation Settings", COMPANY, "transit_account", None)
		value = self.as_user(s.ACCOUNTANT, api.transit, COMPANY)
		self.assertEqual((value["account"], codes(value["notes"])), ("", ["no_transit_account"]))


class WeakCandidatesInASiteTest(ReadingCase):
	"""The shapes found with real data, on invented data: a card debit with many invoices of its party, an IBAN
	recorded for two parties, a recurring bill."""

	def test_a_debit_with_only_invoices_of_its_party_is_in_nothing_found_with_its_weak_candidates(self):
		for amount in (12.0, 1200.0, 0.5):
			s.purchase_invoice(amount, bill_no=f"C-{amount}")
		name = s.bank_row(
			self.site.giro, -49.99, description="CARD 4711 MARKETPLACE", iban=data.SUPPLIER_IBAN
		)
		detail = self.detail(name)
		self.assertEqual((detail["shown_count"], detail["more_count"], detail["not_unique"]), (0, 3, False))
		self.assertTrue(all(item["weak"] for item in detail["candidates"]))
		(row,) = self.rows(group="nothing_found")["rows"]
		self.assertEqual(row["name"], name)

	def test_an_iban_of_two_parties_gives_a_note_and_no_candidate_by_party(self):
		s.sales_invoice(77.0)
		frappe.get_doc(
			{
				"doctype": "Bank Account",
				"account_name": "Zweitkunde shared",
				"bank": helpers.BANK,
				"iban": data.CUSTOMER_IBAN,
				"party_type": "Customer",
				"party": s.OTHER_CUSTOMER,
			}
		).insert()
		name = s.bank_row(self.site.giro, 12.0, description="Payment", iban=data.CUSTOMER_IBAN)
		detail = self.detail(name)
		self.assertEqual(detail["candidates"], [])
		self.assertEqual(codes(detail["notes"]), ["iban_of_several_parties"])

	def test_the_next_invoice_of_a_recurring_bill_is_no_candidate_for_last_years_row(self):
		s.sales_invoice(119.0, days_ago=5)
		name = s.bank_row(self.site.giro, 119.0, description="Monthly fee", days_ago=370)
		self.assertEqual(self.detail(name)["candidates"], [])

	def test_the_iban_is_shown_in_full_in_groups_of_four(self):
		name = s.bank_row(
			self.site.giro, -7.5, description=f"SEPA {data.CUSTOMER_IBAN} fee", iban=data.CUSTOMER_IBAN
		)
		row = self.detail(name)["row"]
		self.assertEqual(row["description"]["value"], f"SEPA {data.CUSTOMER_IBAN} fee")
		self.assertEqual(row["iban"]["value"], "DE60 1234 5678 0000 0000 03")

	def test_an_original_amount_not_given_is_empty(self):
		name = s.bank_row(self.site.giro, -7.5)
		fields = {field["fieldname"]: field for field in self.detail(name)["row"]["fields"]}
		self.assertEqual(fields["bankbote_original_amount"]["value"], {"known": True, "value": ""})
		self.assertEqual(fields["bankbote_original_amount"]["kind"], "amount")


class AttachmentsInASiteTest(ReadingCase):
	def test_the_file_of_a_candidate_and_the_print_of_a_reconciled_voucher(self):
		invoice = s.sales_invoice(1190.0)
		frappe.get_doc(
			{
				"doctype": "File",
				"file_name": "invoice-original.pdf",
				"attached_to_doctype": "Sales Invoice",
				"attached_to_name": invoice,
				"is_private": 1,
				"content": helpers.make_pdf(),
			}
		).insert(ignore_permissions=True)
		name = s.bank_row(self.site.giro, 1190.0, description=f"RE {invoice}", iban=data.CUSTOMER_IBAN)
		payment = s.payment(self.site, 100.0, reference_no="P")
		self.assign(name, "Payment Entry", payment)
		detail = self.detail(name)
		(original,) = detail["candidates"][0]["attachments"]
		self.assertEqual(
			(original["file_name"], original["kind"], original["mime_type"]),
			("invoice-original.pdf", "original", "application/pdf"),
		)
		self.assertTrue(original["url"].startswith("/private/files/"))
		self.assertGreater(original["size"], 0)
		(printed,) = detail["vouchers"][0]["attachments"]
		self.assertEqual((printed["kind"], printed["file_name"]), ("print", f"{payment}.pdf"))
		query = urllib.parse.parse_qs(urllib.parse.urlsplit(printed["url"]).query)
		self.assertEqual((query["format"], query["no_letterhead"]), (["Standard"], ["1"]))
		facts = {fact["fieldname"]: fact["value"]["value"] for fact in printed["facts"]}
		self.assertEqual(facts["reference_no"], "P")
		self.assertEqual(facts["paid_amount"], "100.00")
		self.assertEqual(original["facts"], [])

	def test_the_print_of_a_purchase_invoice_names_the_supplier_s_number_and_dates(self):
		invoice = s.purchase_invoice(238.0, bill_no="LF-2027-0815", bill_date=s.day(25))
		documents = reading.printed_documents([("Purchase Invoice", invoice)], {})
		(printed,) = views.attachments(
			"Purchase Invoice", invoice, [], documents[("Purchase Invoice", invoice)]
		)
		facts = {fact["fieldname"]: fact["value"]["value"] for fact in printed["facts"]}
		self.assertEqual(facts["supplier_name"], s.SUPPLIER)
		self.assertEqual(facts["bill_no"], "LF-2027-0815")
		self.assertEqual(facts["bill_date"], str(s.day(25)))
		self.assertEqual(facts["posting_date"], str(s.day(20)))
		self.assertEqual(facts["grand_total"], "238.00")
		self.assertEqual(printed["currency"], s.CURRENCY)

	def test_a_document_with_a_file_or_of_another_type_is_not_read(self):
		invoice = s.sales_invoice(119.0)
		self.assertEqual(
			reading.printed_documents(
				[("Sales Invoice", invoice), ("Bank Transaction", "x")],
				{("Sales Invoice", invoice): [("f", "a.pdf", "/files/a.pdf", 1)]},
			),
			{},
		)

	def test_the_print_of_a_purchase_invoice_ignores_the_default_print_format(self):
		"""A site may make a format for sending the default of Purchase Invoice, one that refuses an ordinary
		purchase invoice; the workbench's print shows the invoice in Frappe's generic format all the same."""
		invoice = s.purchase_invoice(238.0)
		sending = frappe.get_doc(
			{
				"doctype": "Print Format",
				"name": "Bankbote Test Sending Format",
				"doc_type": "Purchase Invoice",
				"standard": "No",
				"custom_format": 1,
				"print_format_type": "Jinja",
				"html": "<p>ONLY FOR SENDING</p>",
			}
		).insert(ignore_permissions=True)
		frappe.make_property_setter(
			{
				"doctype": "Purchase Invoice",
				"doctype_or_field": "DocType",
				"property": "default_print_format",
				"value": sending.name,
				"property_type": "Data",
			}
		)
		self.addCleanup(frappe.clear_cache, doctype="Purchase Invoice")
		self.assertIn("ONLY FOR SENDING", frappe.get_print("Purchase Invoice", invoice))

		(printed,) = views.attachments("Purchase Invoice", invoice, [])
		query = {
			key: value
			for key, (value,) in urllib.parse.parse_qs(urllib.parse.urlsplit(printed["url"]).query).items()
		}
		html = frappe.get_print(
			query["doctype"],
			query["name"],
			print_format=query["format"],
			no_letterhead=query["no_letterhead"],
		)
		self.assertNotIn("ONLY FOR SENDING", html)
		self.assertIn(invoice, html)
		self.assertIn(s.SUPPLIER, html)

	def test_the_files_of_every_candidate_cost_one_query(self):
		def queries(name: str) -> int:
			self.detail(name)
			with mock.patch.object(frappe.db, "sql", wraps=frappe.db.sql) as sql:
				self.detail(name)
			return sql.call_count

		one = s.bank_row(self.site.giro, 1190.0, description="Payment")
		s.sales_invoice(1190.0)
		few = queries(one)
		for _ in range(5):
			s.sales_invoice(1190.0)
		self.assertEqual(queries(one), few)


class NamesInASiteTest(ReadingCase):
	def test_the_name_and_the_alias_of_a_party_are_evidence(self):
		invoice = s.sales_invoice(300.0)
		name = s.bank_row(self.site.giro, 120.0, description="Payment", name="TESTKUNDE, BANKBOTE")
		detail = self.detail(name)
		self.assertEqual(candidates(detail), [(invoice, ["name_matches", "within_payment_terms"])])
		self.assertEqual(detail["candidates"][0]["name_words"], ["TESTKUNDE", "BANKBOTE"])
		self.assertTrue(detail["candidates"][0]["weak"])
		frappe.db.set_value("Customer", s.CUSTOMER, "alias", "Beispiel Online")
		other = s.bank_row(self.site.giro, 120.0, description="Payment", name="BEISPIEL ONLINE GMBH")
		self.assertEqual(candidates(self.detail(other))[0][1][0], "name_matches")

	def test_a_name_with_the_amount_puts_the_row_into_candidate_found(self):
		invoice = s.sales_invoice(300.0)
		s.sales_invoice(300.0, customer=s.OTHER_CUSTOMER)
		name = s.bank_row(self.site.giro, 300.0, description="Payment", name="Bankbote Testkunde")
		first = self.detail(name)["candidates"][0]
		self.assertEqual((first["name"], first["unique"]), (invoice, True))
		(row,) = self.rows(group="candidate_found")["rows"]
		self.assertEqual(row["name"], name)


class WalkThroughTest(ReadingCase):
	def test_the_total_follows_the_search(self):
		for n in range(4):
			s.bank_row(self.site.giro, -10.0 - n, description=f"Rent {n}")
		s.bank_row(self.site.giro, -99.0, description="Insurance")
		value = self.rows(search="insurance")
		self.assertEqual((value["total"], sum(group["count"] for group in value["groups"])), (1, 1))
		self.assertEqual(self.rows()["total"], 5)

	def test_the_selected_row_comes_with_the_list_wherever_it_is(self):
		held = s.bank_row(self.site.giro, -10.0, description="Wait")
		assign_to.add(
			{"assign_to": [s.ACCOUNTANT], "doctype": "Bank Transaction", "name": held, "description": "x"}
		)
		s.bank_row(self.site.giro, -11.0, description="Other")
		value = self.rows(group="nothing_found", selected=held)
		self.assertEqual((value["selected"]["name"], value["selected"]["group"]), (held, "held"))
		self.assertNotIn(held, [row["name"] for row in value["rows"]])
		self.assertIsNone(self.rows(selected="ACC-BTN-0000-00000")["selected"])
		self.assertIsNone(self.rows(selected=held, search="Other")["selected"])
		done = s.bank_row(self.site.giro, 50.0)
		self.assign(done, "Payment Entry", s.payment(self.site, 50.0, reference_no="P"))
		self.assertIsNone(self.rows(selected=done)["selected"])

	def test_a_candidate_labels_its_dates_and_an_opening_item(self):
		bill = s.purchase_invoice(595.0, bill_no="4711", bill_date=s.day(400), days_ago=20)
		# Marked as ERPNext's opening tool marks one; posting an opening item here would need opening accounts.
		frappe.db.set_value("Purchase Invoice", bill, "is_opening", "Yes")
		name = s.bank_row(self.site.giro, -595.0, description="4711", iban=data.SUPPLIER_IBAN)
		(candidate,) = [item for item in self.detail(name)["candidates"] if item["name"] == bill]
		self.assertEqual(
			(candidate["posting_date"], candidate["invoice_date"], candidate["opening"]),
			(str(s.day(20)), str(s.day(400)), True),
		)

	def test_nothing_found_says_what_was_looked_for(self):
		s.sales_invoice(77.0)
		name = s.bank_row(self.site.giro, 12.0, description="Payment", iban=data.CUSTOMER_IBAN)
		detail = self.detail(name)
		self.assertIn("no_open_item_of_this_amount", codes(detail["notes"]))
		unknown = s.bank_row(
			self.site.giro, 12.0, description="Payment", iban=data.OTHER_IBAN, name="Nobody Known"
		)
		self.assertIn("no_party", codes(self.detail(unknown)["notes"]))


class TextNotSearchedSiteTest(ReadingCase):
	def test_the_detail_says_that_a_text_too_long_was_not_searched_with_the_pattern(self):
		frappe.db.set_value("Reconciliation Settings", COMPANY, "sales_invoice_pattern", r"RE-\d{4}-\d{4}")
		long_text = s.bank_row(self.site.giro, 120.0, description="RE-2027-0001 " + "x" * 2_000)
		short_text = s.bank_row(self.site.giro, 121.0, description="RE-2027-0001")
		self.assertIn("text_not_searched", [note["code"] for note in self.detail(long_text)["notes"]])
		self.assertNotIn("text_not_searched", [note["code"] for note in self.detail(short_text)["notes"]])
		listed = {
			row["name"]: row["text_not_searched"]
			for group in self.rows()["groups"]
			if group["count"]
			for row in self.rows(group=group["code"])["rows"]
		}
		self.assertEqual((listed[long_text], listed[short_text]), (True, False))


class GoldenQueriesTest(ReadingCase):
	"""The absolute number of queries of each reading method of the page as upstream needs it before a change,
	kept in reconciliation_golden_previews.json and compared after it: a change may not cost a company that does
	not use it a single query. Each count is taken on the second call, after the first filled the caches. With
	BANKBOTE_RECORD_GOLDEN=1 the test writes the counts instead of comparing them (docs/development.md)."""

	counted: typing.ClassVar[dict] = {}

	@classmethod
	def setUpClass(cls):
		s.require_golden_versions()
		super().setUpClass()
		# Another class of this run may have recorded a tax regime; its stand-in asks the database for its rows.
		regime.stop_stand_in()

	@classmethod
	def tearDownClass(cls):
		if s.recording_golden() and cls.counted:
			s.record_golden("queries", cls.counted)
		super().tearDownClass()

	def assert_golden(self, case: str, method, *args, **kwargs):
		self.assertFalse(frappe.db.get_value("Reconciliation Settings", COMPANY, "cash_accounting"))
		method(*args, **kwargs)
		with mock.patch.object(frappe.db, "sql", wraps=frappe.db.sql) as sql:
			method(*args, **kwargs)
		if s.recording_golden():
			type(self).counted[case] = sql.call_count
			return
		self.assertEqual(sql.call_count, s.golden("queries")[case], case)

	def rows_with_invoices(self, count: int, prefix: str):
		for index in range(count):
			s.bank_row(
				self.site.giro,
				10.0 + index,
				description=f"{prefix} {index}",
				iban=data.CUSTOMER_IBAN,
				transaction_id=f"{prefix}-{index}",
			)
			s.sales_invoice(10.0 + index)

	def test_a_list_of_3_and_of_33_rows(self):
		self.rows_with_invoices(3, "few")
		self.assert_golden("rows_3", self.rows)
		self.rows_with_invoices(30, "many")
		self.assert_golden("rows_33", self.rows)

	def test_the_detail_of_a_row(self):
		invoice = s.sales_invoice(1190.0)
		name = s.bank_row(self.site.giro, 1190.0, description=f"RE {invoice}", iban=data.CUSTOMER_IBAN)
		self.assert_golden("row", self.detail, name)

	def test_a_preview_of_1_and_of_10_invoices(self):
		invoices = [s.sales_invoice(100.0 + index) for index in range(10)]
		one = s.bank_row(self.site.giro, 100.0, description="One", iban=data.CUSTOMER_IBAN)
		ten = s.bank_row(self.site.giro, 1045.0, description="Ten", iban=data.CUSTOMER_IBAN)
		choice = {"invoices": [{"doctype": "Sales Invoice", "name": name} for name in invoices]}
		self.assert_golden(
			"preview_1", self.preview, one, "pay_invoices", {"invoices": choice["invoices"][:1]}
		)
		self.assert_golden("preview_10", self.preview, ten, "pay_invoices", choice)


class CashAccountingQueriesTest(ReadingCase):
	"""With cash accounting and its VAT transfer accounts each reading method of the page costs a fixed number of
	queries, whatever the number of rows, invoices, earlier payments and rows of transfer."""

	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.accounts = s.make_vat_transfer_accounts()

	def setUp(self):
		super().setUp()
		s.set_cash_accounting(self.accounts.pairs())

	def queries(self, method, *args, **kwargs) -> int:
		method(*args, **kwargs)
		with mock.patch.object(frappe.db, "sql", wraps=frappe.db.sql) as sql:
			method(*args, **kwargs)
		return sql.call_count

	def sale(self, net: float) -> str:
		return s.sales_invoice(net, **s.taxes_of(self.accounts.template_19))

	def rows_with_invoices(self, count: int, prefix: str):
		for index in range(count):
			s.bank_row(
				self.site.giro,
				11.9 + index,
				description=f"{prefix} {index}",
				iban=data.CUSTOMER_IBAN,
				transaction_id=f"{prefix}-{index}",
			)
			self.sale(10.0 + index)

	def paid_in_part(self, invoice: str, index: int):
		"""A payment of 59.50 the workbench books with the transfer of its 9.50 of tax."""
		row = s.bank_row(
			self.site.giro, 59.5, description=f"RE {invoice}", iban=data.CUSTOMER_IBAN, days_ago=8 + index
		)
		choice = json.dumps({"invoices": [{"doctype": "Sales Invoice", "name": invoice}]})
		shown = self.preview(row, "pay_invoices", json.loads(choice))
		values = {
			"bank_transaction": row,
			"kind": "pay_invoices",
			"choice": choice,
			"preview_digest": shown["preview_digest"],
			"row_version": self.detail(row)["row_version"],
		}
		frappe.set_user(s.ACCOUNTANT)
		try:
			answer = api.post(**values)
		finally:
			frappe.set_user("Administrator")
		self.assertTrue(answer["ok"], answer)

	def test_the_list_of_3_and_of_33_rows(self):
		self.rows_with_invoices(3, "few")
		few = self.queries(self.rows)
		self.rows_with_invoices(30, "many")
		self.assertEqual(self.queries(self.rows), few)

	def test_the_detail_of_a_row_with_few_and_with_many_invoices(self):
		invoice = self.sale(1000.0)
		name = s.bank_row(self.site.giro, 1190.0, description=f"RE {invoice}", iban=data.CUSTOMER_IBAN)
		# One voucher among the candidates first: the detail reads the vouchers it shows once there is one.
		self.paid_in_part(self.sale(1000.0), 0)
		few = self.queries(self.detail, name)
		for _ in range(10):
			self.paid_in_part(self.sale(1000.0), 0)
		self.assertEqual(self.queries(self.detail, name), few)

	def test_a_preview_of_1_and_of_10_invoices_with_earlier_payments_and_their_transfers(self):
		invoices = [self.sale(100.0 + index) for index in range(10)]
		for index, invoice in enumerate(invoices):
			self.paid_in_part(invoice, index)
		one = s.bank_row(self.site.giro, 59.5, description="One", iban=data.CUSTOMER_IBAN)
		ten = s.bank_row(self.site.giro, 648.55, description="Ten", iban=data.CUSTOMER_IBAN)
		choice = [{"doctype": "Sales Invoice", "name": name} for name in invoices]
		preview = self.preview(ten, "pay_invoices", {"invoices": choice})
		self.assertEqual([note["code"] for note in preview["notes"]].count("vat_transfer"), 10)
		self.assertEqual(
			self.queries(self.preview, one, "pay_invoices", {"invoices": choice[:1]}),
			self.queries(self.preview, ten, "pay_invoices", {"invoices": choice}),
		)


class GoldenVersionsTest(IntegrationTestCase):
	"""The golden comparison only on the versions of Frappe and ERPNext the fixture was recorded on. On other
	versions, such as the moving head of version-16 the CI job frappe builds, a preview may differ for reasons of
	that version, so both golden classes are skipped with that reason before they build anything; where the
	comparison has to run, BANKBOTE_GOLDEN_REQUIRED=1 turns a difference of versions into a failure, so it cannot
	pass by being skipped there."""

	OTHER: typing.ClassVar[dict] = {"frappe": "16.99.0", "erpnext": "16.98.0"}

	def recorded(self) -> dict:
		return json.loads(s.GOLDEN.read_text(encoding="utf-8"))

	def environment(self, **values: str):
		variables = {name: os.environ[name] for name in os.environ if not name.startswith("BANKBOTE_")}
		return mock.patch.dict(os.environ, variables | values, clear=True)

	def on_versions(self, versions: dict):
		return mock.patch.object(s, "site_versions", return_value=versions)

	def test_other_versions_skip_the_comparison_with_the_reason(self):
		with (
			self.environment(),
			self.on_versions(self.OTHER),
			self.assertRaises(unittest.SkipTest) as raised,
		):
			s.golden("queries")
		reason = str(raised.exception)
		self.assertIn(str(self.recorded()["versions"]), reason)
		self.assertIn(str(self.OTHER), reason)
		self.assertIn("docs/development.md", reason)

	def test_other_versions_fail_where_the_comparison_is_required(self):
		with (
			self.environment(BANKBOTE_GOLDEN_REQUIRED="1"),
			self.on_versions(self.OTHER),
			self.assertRaises(AssertionError) as raised,
		):
			s.golden("queries")
		self.assertNotIsInstance(raised.exception, unittest.SkipTest)
		self.assertIn(str(self.OTHER), str(raised.exception))

	def test_the_recorded_versions_compare_where_the_comparison_is_required(self):
		fixture = self.recorded()
		with self.environment(BANKBOTE_GOLDEN_REQUIRED="1"), self.on_versions(fixture["versions"]):
			self.assertEqual(s.golden("queries"), fixture["queries"])
			self.assertEqual(s.golden("previews"), fixture["previews"])

	def golden_classes(self):
		from bankbote.tests import test_reconciliation_posting as posting

		return ((GoldenQueriesTest, ReadingCase), (posting.GoldenPreviewTest, posting.PostingCase))

	def test_both_golden_classes_are_skipped_before_they_build_their_site(self):
		for golden_class, base in self.golden_classes():
			with self.subTest(golden_class.__name__):
				with (
					self.environment(),
					self.on_versions(self.OTHER),
					mock.patch.object(base, "setUpClass") as built,
					self.assertRaises(unittest.SkipTest),
				):
					golden_class.setUpClass()
				built.assert_not_called()

	def test_both_golden_classes_fail_on_other_versions_where_the_comparison_is_required(self):
		for golden_class, base in self.golden_classes():
			with self.subTest(golden_class.__name__):
				with (
					self.environment(BANKBOTE_GOLDEN_REQUIRED="1"),
					self.on_versions(self.OTHER),
					mock.patch.object(base, "setUpClass") as built,
					self.assertRaises(AssertionError) as raised,
				):
					golden_class.setUpClass()
				self.assertNotIsInstance(raised.exception, unittest.SkipTest)
				built.assert_not_called()

	def test_recording_on_other_versions_is_not_skipped(self):
		with (
			self.environment(BANKBOTE_RECORD_GOLDEN="1"),
			self.on_versions(self.OTHER),
			mock.patch.object(ReadingCase, "setUpClass") as built,
		):
			GoldenQueriesTest.setUpClass()
		built.assert_called_once_with()


# The tests of the functions cash accounting leaves unchanged, again for a company with cash accounting and its VAT
# transfer accounts, so that no change for such a company passes unnoticed.


class ListWithCashAccountingTest(s.WithCashAccounting, ListTest):
	# The VAT transfer accounts are read with the settings: one query more, never one per row.
	LIST_QUERIES = ListTest.LIST_QUERIES + 1


class IconWithCashAccountingTest(s.WithCashAccounting, IconTest):
	pass


class PartyNameWithCashAccountingTest(s.WithCashAccounting, PartyNameTest):
	pass


class StateWithCashAccountingTest(s.WithCashAccounting, StateTest):
	pass


class FactsWithCashAccountingTest(s.WithCashAccounting, FactsTest):
	pass


class CandidatesWithCashAccountingTest(s.WithCashAccounting, CandidatesTest):
	pass


class PermissionWithCashAccountingTest(s.WithCashAccounting, PermissionTest):
	pass


class PreviewWithCashAccountingTest(s.WithCashAccounting, PreviewTest):
	checks_of_an_advance = ("row", "currency", "vat_transfer")


class TransitWithCashAccountingTest(s.WithCashAccounting, TransitTest):
	pass


class WeakCandidatesWithCashAccountingTest(s.WithCashAccounting, WeakCandidatesInASiteTest):
	pass


class AttachmentsWithCashAccountingTest(s.WithCashAccounting, AttachmentsInASiteTest):
	pass


class NamesWithCashAccountingTest(s.WithCashAccounting, NamesInASiteTest):
	pass


class WalkThroughWithCashAccountingTest(s.WithCashAccounting, WalkThroughTest):
	pass
