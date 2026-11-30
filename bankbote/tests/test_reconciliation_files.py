"""The module Bankbote Reconciliation as bench installs it, read from the files without a bench: the DocType
Reconciliation Settings, the page Reconciliation Workbench and its bundle of Vue components, and the line between
the workbench and the transport of the connector."""

import ast
import json
import re
from pathlib import Path
from unittest import TestCase

APP = Path(__file__).resolve().parents[1]
ROOT = APP.parent
MODULE = APP / "bankbote_reconciliation"
SETTINGS = MODULE / "doctype" / "reconciliation_settings"
PAGE = MODULE / "page" / "reconciliation_workbench"
BUNDLE = APP / "public" / "js" / "reconciliation_workbench"
PACKAGE = APP / "reconciliation"

FIELDS = {
	"company": ("Link", "Company"),
	"enabled": ("Check", None),
	"transit_account": ("Link", "Account"),
	"transfer_window_days": ("Int", None),
	"fee_account": ("Link", "Account"),
	"sales_invoice_pattern": ("Data", None),
	"purchase_invoice_pattern": ("Data", None),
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
	"print",
	"email",
)
PERMISSIONS = {
	"Accounts Manager": {"read", "write", "create", "delete", "report", "export", "share", "print", "email"},
	"Accounts User": {"read"},
}
PAGE_ROLES = {"Accounts User", "Accounts Manager"}
PANES = ("RowList.vue", "RowDetail.vue", "VoucherPreview.vue")
# The modules of the transport that the connector calls; the workbench is not part of what they need.
TRANSPORT = ("api.py", "install.py", "bank_transaction_fields.py", "rules.py")


def read_json(path: Path) -> dict:
	return json.loads(path.read_text(encoding="utf-8"))


def imported_modules(path: Path) -> set[str]:
	tree = ast.parse(path.read_text(encoding="utf-8"))
	found = set()
	for node in ast.walk(tree):
		if isinstance(node, ast.Import):
			found |= {alias.name for alias in node.names}
		elif isinstance(node, ast.ImportFrom) and node.module:
			found |= {node.module} | {f"{node.module}.{alias.name}" for alias in node.names}
	return found


class ModuleTest(TestCase):
	def test_the_app_names_both_modules(self):
		self.assertEqual(
			(APP / "modules.txt").read_text(encoding="utf-8"), "Bankbote\nBankbote Reconciliation\n"
		)

	def test_the_module_holds_only_its_doctype_and_its_page(self):
		self.assertEqual(
			sorted(path.name for path in MODULE.iterdir() if path.name != "__pycache__"),
			["__init__.py", "doctype", "page"],
		)
		self.assertEqual(
			sorted(
				path.name
				for path in (MODULE / "doctype").iterdir()
				if path.is_dir() and path.name != "__pycache__"
			),
			["reconciliation_settings"],
		)
		self.assertEqual(
			sorted(
				path.name
				for path in (MODULE / "page").iterdir()
				if path.is_dir() and path.name != "__pycache__"
			),
			["reconciliation_workbench"],
		)

	def test_the_transport_imports_nothing_of_the_workbench(self):
		for name in TRANSPORT:
			with self.subTest(module=name):
				self.assertEqual(
					sorted(
						module
						for module in imported_modules(APP / name)
						if module.startswith(("bankbote.reconciliation", "bankbote.bankbote_reconciliation"))
					),
					[],
				)

	def test_the_pure_modules_of_the_workbench_import_no_frappe(self):
		for path in (PACKAGE / "settings.py", PACKAGE / "header.py"):
			with self.subTest(module=path.name):
				self.assertEqual(
					sorted(module for module in imported_modules(path) if module.split(".")[0] == "frappe"),
					[],
				)


class SettingsDefinitionTest(TestCase):
	def setUp(self):
		self.definition = read_json(SETTINGS / "reconciliation_settings.json")
		self.fields = {field["fieldname"]: field for field in self.definition["fields"]}
		self.data = {name: field for name, field in self.fields.items() if name in FIELDS}

	def test_is_one_document_per_company_named_by_it_with_its_changes_tracked(self):
		self.assertEqual(
			{
				key: self.definition.get(key, 0)
				for key in ("name", "module", "is_submittable", "istable", "issingle", "track_changes")
			},
			{
				"name": "Reconciliation Settings",
				"module": "Bankbote Reconciliation",
				"is_submittable": 0,
				"istable": 0,
				"issingle": 0,
				"track_changes": 1,
			},
		)
		self.assertEqual(
			(self.definition["autoname"], self.definition["naming_rule"]), ("field:company", "By fieldname")
		)
		company = self.fields["company"]
		self.assertEqual(
			(company.get("reqd"), company.get("unique"), company.get("set_only_once")), (1, 1, 1)
		)
		self.assertEqual(
			self.definition["field_order"], [field["fieldname"] for field in self.definition["fields"]]
		)

	def test_has_the_fields_of_the_design_and_only_layout_besides(self):
		self.assertEqual(
			{name: (field["fieldtype"], field.get("options")) for name, field in self.data.items()}, FIELDS
		)
		layout = {"Section Break", "Column Break"}
		self.assertEqual(
			sorted(set(self.fields) - set(FIELDS)),
			sorted(name for name, field in self.fields.items() if field["fieldtype"] in layout),
		)

	def test_the_window_starts_at_five_days_and_new_settings_are_enabled(self):
		self.assertEqual(self.fields["transfer_window_days"].get("default"), "5")
		self.assertEqual(self.fields["enabled"].get("default"), "1")
		self.assertEqual(
			sorted(name for name, field in self.data.items() if field.get("reqd")),
			["company", "transfer_window_days"],
		)

	def test_every_field_says_in_plain_words_what_it_is_for(self):
		for name, field in self.data.items():
			with self.subTest(field=name):
				self.assertTrue(field.get("label"))
				self.assertGreater(len(field.get("description") or ""), 30)

	def test_the_patterns_sit_in_a_collapsed_advanced_section_with_an_example(self):
		order = [field["fieldname"] for field in self.definition["fields"]]
		sections = [name for name in order if self.fields[name]["fieldtype"] == "Section Break"]
		last = self.fields[sections[-1]]
		self.assertTrue(last["label"].startswith("Advanced"))
		self.assertEqual(last.get("collapsible"), 1)
		self.assertEqual(
			[name for name in order[order.index(sections[-1]) + 1 :] if name in FIELDS],
			["sales_invoice_pattern", "purchase_invoice_pattern"],
		)
		for name in ("sales_invoice_pattern", "purchase_invoice_pattern"):
			with self.subTest(field=name):
				self.assertIn("Example", self.fields[name]["description"])
				self.assertIn("empty", self.fields[name]["description"])
		self.assertIn("own number", last["description"])

	def test_grants_full_rights_to_the_accounts_manager_and_reading_to_the_accounts_user(self):
		granted = {
			permission["role"]: {right for right in RIGHTS if permission.get(right)}
			for permission in self.definition["permissions"]
		}
		self.assertEqual(granted, PERMISSIONS)
		self.assertEqual(len(self.definition["permissions"]), len(PERMISSIONS))
		self.assertEqual(
			{permission.get("permlevel", 0) for permission in self.definition["permissions"]}, {0}
		)

	def test_the_form_offers_only_accounts_that_the_settings_accept(self):
		script = (SETTINGS / "reconciliation_settings.js").read_text(encoding="utf-8")
		compact = re.sub(r"\s+", "", script)
		self.assertIn('set_query("transit_account"', compact)
		self.assertIn('set_query("fee_account"', compact)
		self.assertIn('account_type:["notin",["Bank","Cash"]]', compact)
		self.assertIn('root_type:"Expense"', compact)
		self.assertEqual(compact.count("company:frm.doc.company"), 2)
		self.assertEqual(compact.count("is_group:0"), 2)
		self.assertEqual(compact.count("disabled:0"), 2)

	def test_the_controller_checks_every_rule_on_the_server(self):
		source = (SETTINGS / "reconciliation_settings.py").read_text(encoding="utf-8")
		for rule in (
			"settings.check_transit_account",
			"settings.check_fee_account",
			"settings.transfer_window_days",
			"settings.invoice_pattern",
		):
			with self.subTest(rule=rule):
				self.assertIn(rule, source)


class PageDefinitionTest(TestCase):
	def setUp(self):
		self.definition = read_json(PAGE / "reconciliation_workbench.json")

	def test_is_a_standard_page_of_the_module_for_the_accounting(self):
		self.assertEqual(
			{key: self.definition[key] for key in ("name", "page_name", "title", "module", "standard")},
			{
				"name": "reconciliation-workbench",
				"page_name": "reconciliation-workbench",
				"title": "Reconciliation Workbench",
				"module": "Bankbote Reconciliation",
				"standard": "Yes",
			},
		)
		self.assertEqual({row["role"] for row in self.definition["roles"]}, PAGE_ROLES)

	def test_the_page_loads_the_bundle_of_the_app(self):
		script = (PAGE / "reconciliation_workbench.js").read_text(encoding="utf-8")
		self.assertIn('frappe.pages["reconciliation-workbench"]', script)
		self.assertIn('frappe.require("reconciliation_workbench.bundle.js")', script)


class BundleTest(TestCase):
	def sources(self) -> dict[str, str]:
		return {
			path.relative_to(BUNDLE).as_posix(): path.read_text(encoding="utf-8")
			for path in sorted(BUNDLE.rglob("*"))
			if path.suffix in {".js", ".vue"}
		}

	def test_the_bundle_is_built_by_frappe_from_the_public_folder(self):
		self.assertTrue((BUNDLE / "reconciliation_workbench.bundle.js").is_file())
		self.assertIn(
			'from "./Workbench.vue"',
			(BUNDLE / "reconciliation_workbench.bundle.js").read_text(encoding="utf-8"),
		)

	def test_list_detail_and_preview_are_components_of_their_own_fed_by_one_store(self):
		sources = self.sources()
		for pane in PANES:
			with self.subTest(pane=pane):
				source = sources[f"components/{pane}"]
				self.assertRegex(source, r'import \{ useStore \} from "\.\./store(\.js)?";')
		self.assertEqual(
			sorted(name for name, source in sources.items() if "reactive(" in source and "export" in source),
			["store.js"],
		)

	def test_imports_only_vue_and_its_own_files(self):
		"""Frappe brings Vue and builds .vue files; the app adds no package of its own."""
		for name, source in self.sources().items():
			with self.subTest(file=name):
				imported = set(re.findall(r'^\s*import\s[^"]*"([^"]+)";', source, re.MULTILINE))
				self.assertEqual(sorted(i for i in imported if i != "vue" and not i.startswith(".")), [])
		self.assertFalse((ROOT / "package.json").exists())
		self.assertFalse((APP / "package.json").exists())

	def test_the_panes_stack_below_1280_pixels(self):
		self.assertIn("@media (min-width: 1280px)", self.sources()["Workbench.vue"])
