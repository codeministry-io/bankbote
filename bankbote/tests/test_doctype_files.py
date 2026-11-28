"""The DocType Bank Statement as the contract with the connector fixes it, read from its definition without a bench."""

import json
from pathlib import Path
from unittest import TestCase

DOCTYPE = Path(__file__).resolve().parents[1] / "bankbote" / "doctype" / "bank_statement"
FIELDS = {
	"bank_account": ("Link", "Bank Account"),
	"company": ("Link", "Company"),
	"statement_year": ("Int", None),
	"statement_number": ("Int", None),
	"file": ("Attach", None),
	"file_name": ("Data", None),
	"source_path": ("Data", None),
	"content_sha256": ("Data", None),
	"title": ("Data", None),
}
RIGHTS = (
	"read",
	"write",
	"create",
	"delete",
	"submit",
	"cancel",
	"amend",
	"report",
	"export",
	"import",
	"share",
)
PERMISSIONS = {
	"Bankbote": {"read", "create"},
	"Accounts User": {"read"},
	"Accounts Manager": {"read", "delete", "export", "report"},
	"Auditor": {"read", "export", "report"},
	"System Manager": {"read", "delete", "export", "report"},
}


class BankStatementDefinitionTest(TestCase):
	def setUp(self):
		self.definition = json.loads((DOCTYPE / "bank_statement.json").read_text(encoding="utf-8"))
		self.fields = {field["fieldname"]: field for field in self.definition["fields"]}
		self.data = {name: field for name, field in self.fields.items() if name in FIELDS}

	def test_is_a_plain_document_of_the_module_with_its_changes_tracked(self):
		self.assertEqual(
			{
				key: self.definition.get(key, 0)
				for key in ("name", "module", "is_submittable", "istable", "issingle")
			},
			{
				"name": "Bank Statement",
				"module": "Bankbote",
				"is_submittable": 0,
				"istable": 0,
				"issingle": 0,
			},
		)
		self.assertEqual(self.definition["track_changes"], 1)
		self.assertEqual(
			self.definition["field_order"], [field["fieldname"] for field in self.definition["fields"]]
		)

	def test_has_the_fields_of_the_contract_each_read_only(self):
		self.assertEqual(
			{name: (field["fieldtype"], field.get("options")) for name, field in self.data.items()}, FIELDS
		)
		self.assertEqual(sorted(name for name, field in self.data.items() if not field.get("read_only")), [])
		layout = {"Section Break", "Column Break"}
		self.assertEqual(
			sorted(set(self.fields) - set(FIELDS)),
			sorted(n for n, f in self.fields.items() if f["fieldtype"] in layout),
		)

	def test_the_bank_account_is_required_set_once_and_indexed_and_the_company_comes_from_it(self):
		account = self.fields["bank_account"]
		self.assertEqual(
			(account.get("reqd"), account.get("set_only_once"), account.get("search_index")), (1, 1, 1)
		)
		self.assertEqual(self.fields["company"]["fetch_from"], "bank_account.company")
		self.assertEqual(self.fields["content_sha256"].get("search_index"), 1)
		self.assertEqual(self.fields["content_sha256"].get("length"), 64)

	def test_lists_and_filters_as_the_contract_says(self):
		self.assertEqual(
			sorted(name for name, field in self.fields.items() if field.get("in_list_view")),
			["bank_account", "statement_number", "statement_year"],
		)
		self.assertEqual(
			sorted(name for name, field in self.fields.items() if field.get("in_standard_filter")),
			["bank_account", "company", "statement_year"],
		)
		self.assertEqual(
			(self.definition["title_field"], self.definition["show_title_field_in_link"]), ("title", 1)
		)
		self.assertEqual((self.definition["sort_field"], self.definition["sort_order"]), ("creation", "DESC"))
		# A random name needs no counter that two deliveries at the same time would contend for.
		self.assertEqual((self.definition["autoname"], self.definition["naming_rule"]), ("hash", "Random"))

	def test_grants_the_rights_of_the_contract_and_write_to_nobody(self):
		granted = {
			permission["role"]: {right for right in RIGHTS if permission.get(right)}
			for permission in self.definition["permissions"]
			if permission.get("permlevel", 0) == 0 and not permission.get("if_owner")
		}
		self.assertEqual(granted, PERMISSIONS)
		self.assertEqual(len(self.definition["permissions"]), len(PERMISSIONS))

	def test_the_desk_offers_no_new_statement(self):
		"""Statements come from the connector; a person with the right may still create one through the REST API."""
		self.assertEqual(self.definition["in_create"], 1)

	def test_the_controller_adds_the_unique_index(self):
		source = (DOCTYPE / "bank_statement.py").read_text(encoding="utf-8")
		self.assertIn(
			'frappe.db.add_unique(\n\t\t"Bank Statement", ["bank_account", "content_sha256"]', source
		)
