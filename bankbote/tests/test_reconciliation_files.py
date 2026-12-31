"""The module Bankbote Reconciliation as bench installs it, read from the files without a bench: the DocType
Reconciliation Settings, the page Reconciliation Workbench and its bundle of Vue components. What the modules of
the reconciliation may import is in test_reconciliation_boundary.py."""

import json
import re
from pathlib import Path
from unittest import TestCase

from bankbote.reconciliation import logos, settings

APP = Path(__file__).resolve().parents[1]
ROOT = APP.parent
MODULE = APP / "bankbote_reconciliation"
SETTINGS = MODULE / "doctype" / "reconciliation_settings"
DISCOUNT_ACCOUNT = MODULE / "doctype" / "reconciliation_discount_account"
VAT_TRANSFER_ACCOUNT = MODULE / "doctype" / "reconciliation_vat_transfer_account"
PAGE = MODULE / "page" / "reconciliation_workbench"
BUNDLE = APP / "public" / "js" / "reconciliation_workbench"

FIELDS = {
	"company": ("Link", "Company"),
	"enabled": ("Check", None),
	"transit_account": ("Link", "Account"),
	"transfer_window_days": ("Int", None),
	"fee_account": ("Link", "Account"),
	"sales_invoice_pattern": ("Data", None),
	"purchase_invoice_pattern": ("Data", None),
	"propose_discount_accounts": ("Button", None),
	"discount_accounts": ("Table", "Reconciliation Discount Account"),
	"cash_accounting": ("Check", None),
	"propose_vat_transfer_accounts": ("Button", None),
	"vat_transfer_accounts": ("Table", "Reconciliation VAT Transfer Account"),
	"logo_provider": ("Select", "\nLogo.dev"),
	"logo_provider_key": ("Password", None),
}
DISCOUNT_FIELDS = {
	"side": ("Select", "Granted to customers\nReceived from suppliers"),
	"match_by": ("Select", "Tax Account\nAccount Without Tax"),
	"tax_account": ("Link", "Account"),
	"rate": ("Percent", None),
	"item_account": ("Link", "Account"),
	"use_item_account": ("Check", None),
	"discount_account": ("Link", "Account"),
	"note": ("Data", None),
}
VAT_TRANSFER_FIELDS = {
	"not_due_account": ("Link", "Account"),
	"not_due_rate": ("Percent", None),
	"due_account": ("Link", "Account"),
	"due_rate": ("Percent", None),
	"note": ("Data", None),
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
# Frappe's global shortcuts (frappe/public/js/frappe/ui/keyboard.js, v16.61.0), which the page leaves free.
DESK_SHORTCUTS = {"ctrl+s", "ctrl+k", "ctrl+g", "shift+/", "shift+t", "shift+ctrl+r"}
# The keys of the page as docs/reconciliation.md lists them.
PAGE_KEYS = {
	"down",
	"j",
	"up",
	"k",
	"right",
	"enter",
	*"123456789",
	"space",
	"a",
	"x",
	"g",
	"t",
	"c",
	"d",
	"z",
	"u",
	"/",
	"escape",
	"v",
	"f",
	"i",
	"m",
	"y",
}


def read_json(path: Path) -> dict:
	return json.loads(path.read_text(encoding="utf-8"))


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
			[
				"reconciliation_discount_account",
				"reconciliation_settings",
				"reconciliation_vat_transfer_account",
			],
		)
		self.assertEqual(
			sorted(
				path.name
				for path in (MODULE / "page").iterdir()
				if path.is_dir() and path.name != "__pycache__"
			),
			["reconciliation_workbench"],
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
		listed = re.search(r"const NOT_A_TRANSIT = \[(.*?)\];", script, re.DOTALL)
		self.assertIsNotNone(listed)
		self.assertEqual(set(re.findall(r'"([^"]+)"', listed[1])), set(settings.NOT_A_TRANSIT_ACCOUNT))
		self.assertIn('account_type:["notin",NOT_A_TRANSIT],root_type:"Asset"', compact)
		self.assertIn('root_type:"Expense"', compact)
		# Two account fields of the settings, three of the table of discount accounts and two of the table of VAT
		# transfer accounts.
		self.assertEqual(compact.count("company:frm.doc.company"), 7)
		self.assertEqual(compact.count("is_group:0"), 7)
		self.assertEqual(compact.count("disabled:0"), 7)

	def test_the_controller_checks_every_rule_on_the_server(self):
		source = (SETTINGS / "reconciliation_settings.py").read_text(encoding="utf-8")
		for rule in (
			"settings.check_transit_account",
			"settings.check_fee_account",
			"settings.transfer_window_days",
			"settings.invoice_pattern",
			"settings.vat_transfer_accounts",
		):
			with self.subTest(rule=rule):
				self.assertIn(rule, source)


class DiscountAccountDefinitionTest(TestCase):
	def setUp(self):
		self.definition = read_json(DISCOUNT_ACCOUNT / "reconciliation_discount_account.json")
		self.fields = {field["fieldname"]: field for field in self.definition["fields"]}
		self.data = {name: field for name, field in self.fields.items() if name in DISCOUNT_FIELDS}

	def test_is_a_child_table_of_the_module_with_an_editable_grid(self):
		self.assertEqual(
			{key: self.definition.get(key, 0) for key in ("name", "module", "istable", "editable_grid")},
			{
				"name": "Reconciliation Discount Account",
				"module": "Bankbote Reconciliation",
				"istable": 1,
				"editable_grid": 1,
			},
		)
		self.assertEqual(self.definition["permissions"], [])
		self.assertEqual(
			self.definition["field_order"], [field["fieldname"] for field in self.definition["fields"]]
		)

	def test_has_the_fields_of_the_treatment_and_only_layout_besides(self):
		self.assertEqual(
			{name: (field["fieldtype"], field.get("options")) for name, field in self.data.items()},
			DISCOUNT_FIELDS,
		)
		self.assertEqual(
			sorted(set(self.fields) - set(DISCOUNT_FIELDS)),
			sorted(name for name, field in self.fields.items() if field["fieldtype"] == "Column Break"),
		)

	def test_every_field_says_in_plain_words_what_it_is_for(self):
		for name, field in self.data.items():
			with self.subTest(field=name):
				self.assertTrue(field.get("label"))
				self.assertGreater(len(field.get("description") or ""), 30)

	def test_shows_only_the_fields_a_row_uses_and_requires_them(self):
		tax = "eval:doc.match_by=='Tax Account'"
		without = "eval:doc.match_by=='Account Without Tax'"
		self.assertEqual(
			{
				name: (field.get("depends_on"), field.get("mandatory_depends_on"), field.get("reqd", 0))
				for name, field in self.data.items()
			},
			{
				"side": (None, None, 1),
				"match_by": (None, None, 1),
				"tax_account": (tax, tax, 0),
				"rate": (tax, None, 0),
				"item_account": (without, without, 0),
				"use_item_account": (
					"eval:doc.side=='Received from suppliers' && doc.match_by=='Tax Account'",
					None,
					0,
				),
				"discount_account": ("eval:!doc.use_item_account", "eval:!doc.use_item_account", 0),
				"note": (None, None, 0),
			},
		)
		self.assertEqual(
			(self.fields["rate"].get("read_only"), self.fields["rate"].get("fetch_from")),
			(1, "tax_account.tax_rate"),
		)

	def test_the_grid_shows_side_key_and_discount_account(self):
		shown = [name for name, field in self.fields.items() if field.get("in_list_view")]
		self.assertEqual(shown, ["side", "match_by", "tax_account", "item_account", "discount_account"])
		self.assertLessEqual(sum(self.fields[name].get("columns", 0) for name in shown), 10)

	def test_the_side_values_are_those_of_the_reconciliation(self):
		from bankbote.reconciliation import facts

		self.assertEqual(self.fields["side"]["options"].split("\n"), [facts.GRANTED, facts.RECEIVED])
		self.assertEqual(
			self.fields["match_by"]["options"].split("\n"),
			[facts.BY_TAX_ACCOUNT, facts.BY_ACCOUNT_WITHOUT_TAX],
		)


class LogoFieldsTest(TestCase):
	"""The two fields of the logo provider: opt-in, and plain about what is sent."""

	def setUp(self):
		definition = json.loads((SETTINGS / "reconciliation_settings.json").read_text(encoding="utf-8"))
		self.fields = {field["fieldname"]: field for field in definition["fields"]}

	def test_names_and_labels_are_the_approved_ones(self):
		self.assertEqual(self.fields["logo_provider"]["label"], "Logo Provider")
		self.assertEqual(self.fields["logo_provider_key"]["label"], "Logo Provider Key")

	def test_no_provider_is_the_default(self):
		self.assertNotIn("default", self.fields["logo_provider"])
		self.assertTrue(self.fields["logo_provider"]["options"].startswith("\n"))
		self.assertEqual(self.fields["logo_provider"]["options"].split("\n")[1:], list(logos.PROVIDERS))

	def test_the_key_is_asked_for_only_with_a_provider_and_is_a_password(self):
		key = self.fields["logo_provider_key"]
		self.assertEqual(key["fieldtype"], "Password")
		self.assertEqual(key["depends_on"], "eval:doc.logo_provider")
		self.assertEqual(key["mandatory_depends_on"], "eval:doc.logo_provider")

	def test_the_description_says_what_is_sent_to_whom_where_it_is_stored_and_whose_duty_the_terms_are(self):
		text = self.fields["logo_provider"]["description"]
		for words in (
			"no request to any outside service",
			"Logo.dev",
			"Only a domain",
			"never a name, account number, amount or description",
			"background job",
			"private files of this site",
			"terms of Logo.dev",
			"visible link",
			"your responsibility",
		):
			with self.subTest(words=words):
				self.assertIn(words, text)

	def test_the_key_description_says_it_stays_on_the_server(self):
		text = self.fields["logo_provider_key"]["description"]
		for words in ("sk_", "encrypted", "background job", "never sent to a browser", "log"):
			with self.subTest(words=words):
				self.assertIn(words, text)

	def test_the_two_fields_sit_under_a_heading_of_their_own_that_stores_nothing(self):
		order = list(self.fields)
		self.assertEqual(self.fields["section_logos"]["fieldtype"], "Section Break")
		self.assertEqual(self.fields["section_logos"]["label"], "Logos from an outside service")
		self.assertEqual(order.index("logo_provider"), order.index("section_logos") + 1)
		self.assertEqual(order.index("logo_provider_key"), order.index("logo_provider") + 1)

	def test_the_form_shows_the_status_of_the_cache(self):
		script = (SETTINGS / "reconciliation_settings.js").read_text(encoding="utf-8")
		self.assertIn("logo_status", script)
		self.assertIn("escape_html", script)


class DiscountSectionTest(TestCase):
	def setUp(self):
		self.definition = read_json(SETTINGS / "reconciliation_settings.json")
		self.order = self.definition["field_order"]
		self.script = re.sub(
			r"\s+", "", (SETTINGS / "reconciliation_settings.js").read_text(encoding="utf-8")
		)
		self.source = (SETTINGS / "reconciliation_settings.py").read_text(encoding="utf-8")

	def test_the_section_holds_the_button_the_table_and_cash_accounting_before_the_advanced_one(self):
		start = self.order.index("section_discount")
		self.assertEqual(
			self.order[start : start + 5],
			[
				"section_discount",
				"propose_discount_accounts",
				"discount_accounts",
				"cash_accounting",
				"section_advanced",
			],
		)

	def test_the_box_is_hidden_where_erp_germany_records_the_tax_regime_and_a_note_stays_until_resolved(self):
		self.assertIn('frm.toggle_display("cash_accounting",!recorded);', self.script)
		self.assertIn('frm.set_intro(frappe.utils.escape_html(regime.note),"orange");', self.script)
		self.assertIn('frm.set_value("cash_accounting",0);', self.script)
		self.assertIn('self.set_onload("tax_regime",', self.source)

	def test_the_account_fields_of_the_table_offer_only_what_the_rules_accept(self):
		for field in ("tax_account", "item_account", "discount_account"):
			with self.subTest(field=field):
				self.assertIn(f'set_query("{field}","discount_accounts"', self.script)
		self.assertIn('root_type:["in",["Asset","Liability"]]', self.script)
		self.assertIn('account_type:["notin",["Bank","Cash","Receivable","Payable"]]', self.script)
		self.assertIn('constRECEIVED="Receivedfromsuppliers";', self.script)
		self.assertIn('root_type:row.side===RECEIVED?"Expense":"Income"', self.script)
		self.assertIn('root_type:["in",["Income","Expense"]]', self.script)
		self.assertIn('account_type:["notin",["Tax","Bank","Cash","Receivable","Payable"]]', self.script)
		self.assertEqual(self.script.count("company:frm.doc.company"), 7)

	def test_the_button_and_the_account_filters_speak_the_language_of_the_person(self):
		"""The desk puts the untranslated label of a button into its title and lists filters with their values."""
		script = (SETTINGS / "reconciliation_settings.js").read_text(encoding="utf-8")
		self.assertRegex(script, r'attr\("title", __\("Propose discount accounts"\)\)')
		self.assertRegex(script, r'attr\("aria-label", __\("Propose discount accounts"\)\)')
		self.assertGreaterEqual(script.count("filter_description"), 7)

	def test_the_button_asks_the_server_and_creates_no_account_itself(self):
		self.assertIn("propose_discount_accounts(frm)", self.script)
		self.assertIn(
			"bankbote.bankbote_reconciliation.doctype.reconciliation_settings.reconciliation_settings"
			".propose_discount_accounts",
			self.script,
		)
		self.assertIn('frappe.new_doc("Account"', self.script)
		self.assertNotIn("frappe.db.insert", self.script)
		self.assertNotIn("frappe.client.insert", self.script)

	def test_the_controller_checks_the_rows_warns_and_proposes_through_the_pure_rules(self):
		for rule in ("settings.discount_accounts", "settings.discount_warnings", "settings.propose"):
			with self.subTest(rule=rule):
				self.assertIn(rule, self.source)
		self.assertIn('@frappe.whitelist(methods=["POST"])', self.source)


class VatTransferSectionTest(TestCase):
	"""The tax regime ERP-Germany records is the one switch of the transfer of output tax: the button and the table of
	the VAT transfer accounts appear only with it, and no field of the settings switches the transfer."""

	def setUp(self):
		self.definition = read_json(SETTINGS / "reconciliation_settings.json")
		self.order = self.definition["field_order"]
		self.fields = {field["fieldname"]: field for field in self.definition["fields"]}
		self.script = (SETTINGS / "reconciliation_settings.js").read_text(encoding="utf-8")
		self.compact = re.sub(r"\s+", "", self.script)

	def test_a_section_hidden_until_the_tax_regime_asks_for_it_holds_the_button_and_the_table(self):
		start = self.order.index("section_vat_transfer")
		self.assertEqual(
			self.order[start : start + 4],
			[
				"section_vat_transfer",
				"propose_vat_transfer_accounts",
				"vat_transfer_accounts",
				"section_discount",
			],
		)
		section = self.fields["section_vat_transfer"]
		self.assertEqual(section["fieldtype"], "Section Break")
		self.assertEqual((section.get("hidden"), section.get("depends_on")), (1, None))
		self.assertIn('frm.toggle_display("section_vat_transfer",Boolean(shown));', self.compact)
		self.assertNotIn("frm.doc.cash_accounting", self.script)
		self.assertTrue(section.get("label"))
		self.assertGreater(len(section.get("description") or ""), 30)

	def test_cash_accounting_is_the_only_check_besides_enabled(self):
		checks = sorted(name for name, field in self.fields.items() if field["fieldtype"] == "Check")
		self.assertEqual(checks, ["cash_accounting", "enabled"])

	def test_the_description_of_cash_accounting_says_where_the_box_counts_and_keeps_its_label(self):
		field = self.fields["cash_accounting"]
		self.assertEqual(field["label"], "Taxed on payments received (cash accounting)")
		for words in (
			"Only on a site without ERP-Germany",
			"no early payment discount",
			"transfers no output tax",
			"With ERP-Germany, the Tax Regime of the company there decides for each bank date",
		):
			with self.subTest(words=words):
				self.assertIn(words, field["description"])

	def test_the_account_fields_of_the_pairs_offer_only_what_the_rules_accept(self):
		for field in ("not_due_account", "due_account"):
			with self.subTest(field=field):
				found = re.search(
					rf'set_query\("{field}","vat_transfer_accounts",\(\)=>\(\{{filters:\{{(.*?)\}},?\}}\)\)',
					self.compact,
				)
				self.assertIsNotNone(found)
				self.assertEqual(
					found[1].rstrip(","),
					"company:frm.doc.company,is_group:0,disabled:0,"
					'root_type:["in",["Asset","Liability"]],'
					'account_type:["notin",["Bank","Cash","Receivable","Payable"]],'
					'tax_rate:[">",0]',
				)

	def test_unticking_cash_accounting_resets_nothing_and_a_new_company_clears_the_pairs(self):
		self.assertNotRegex(self.script, r"\bcash_accounting\s*\(frm")
		company = re.search(r"\tcompany\(frm\) \{(.*?)\n\t\},", self.script, re.DOTALL)
		self.assertIsNotNone(company)
		self.assertIn('frm.clear_table("vat_transfer_accounts");', company[1])
		self.assertIn('frm.refresh_field("vat_transfer_accounts");', company[1])
		self.assertIn("show_vat_transfer(frm);", company[1])

	def test_the_form_asks_for_a_new_company_whether_the_table_is_shown_with_a_read(self):
		"""A document not yet saved has no onload, and one that needs a pair cannot be saved without the table."""
		self.assertIn(
			"bankbote.bankbote_reconciliation.doctype.reconciliation_settings.reconciliation_settings"
			".vat_transfer_shown",
			self.script,
		)
		source = (SETTINGS / "reconciliation_settings.py").read_text(encoding="utf-8")
		self.assertIn('@frappe.whitelist(methods=["GET"])\ndef vat_transfer_shown(company: str)', source)
		self.assertIn('self.set_onload("vat_transfer_shown",', source)

	def test_the_button_asks_the_server_with_the_accounts_the_table_names_and_creates_no_account_itself(self):
		self.assertIn("propose_vat_transfer_accounts(frm){propose_vat_transfer_accounts(frm);}", self.compact)
		self.assertIn(
			"bankbote.bankbote_reconciliation.doctype.reconciliation_settings.reconciliation_settings"
			".propose_vat_transfer_accounts",
			self.script,
		)
		function = re.search(
			r"\nfunction propose_vat_transfer_accounts\(frm\) \{(.*?)\n\}", self.script, re.DOTALL
		)
		self.assertIsNotNone(function)
		self.assertIn("row.not_due_account", function[1])
		self.assertIn("row.due_account", function[1])
		self.assertIn("method: PROPOSE_PAIRS", function[1])

	def test_the_dialog_shows_the_pairs_before_it_adds_them_and_lists_the_missing_accounts(self):
		dialog = re.search(r"\nfunction show_vat_transfer_proposal\(.*?\n\}\n", self.script, re.DOTALL)
		self.assertIsNotNone(dialog)
		for words in (
			'__("Propose VAT transfer accounts")',
			'__("Add {0} pairs", [proposal.rows.length])',
			'frm.add_child("vat_transfer_accounts", row)',
			'frm.refresh_field("vat_transfer_accounts")',
			"frm.dirty()",
			'frappe.new_doc("Account"',
			"account_number: missing.number",
			"account_name: missing.name",
			'frappe.set_route("Form", "Account", missing.disabled)',
		):
			with self.subTest(words=words):
				self.assertIn(words, dialog[0])
		html = re.search(r"\nfunction vat_transfer_proposal_html\(.*?\n\}\n", self.script, re.DOTALL)
		self.assertIsNotNone(html)
		for words in (
			'__("These pairs would be added")',
			'__("Accounts of the pairs the chart lacks")',
			'__("Tax Rate")',
			"frappe.utils.escape_html",
		):
			with self.subTest(words=words):
				self.assertIn(words, html[0])

	def test_the_dialog_creates_an_account_of_type_tax_and_says_how_to_reach_the_tax_rate(self):
		"""ERPNext's Account form shows Tax Rate on an account it has saved only when its Account Type is Tax, and
		ERPNext's SKR04 chart gives its accounts of output tax not yet due no account type (docs/app.md)."""
		dialog = re.search(r"\nfunction show_vat_transfer_proposal\(.*?\n\}\n", self.script, re.DOTALL)
		self.assertIn('account_type: "Tax"', dialog[0])
		html = re.search(r"\nfunction vat_transfer_proposal_html\(.*?\n\}\n", self.script, re.DOTALL)
		for words in (
			"An account without a tax rate cannot be saved in a pair. Set the Account Type of the account to Tax, "
			"which makes ERPNext show the field Tax Rate, and enter its rate there before you save the settings.",
			"Create them with the number shown and, in the field Tax Rate, the rate in their name; the form opens "
			"with the Account Type Tax. Then propose again. Nothing is created without you.",
		):
			with self.subTest(words=words):
				self.assertIn(words, html[0])
		self.assertNotIn("Set its rate in the field Tax Rate of the account", self.script)


class VatTransferAccountDefinitionTest(TestCase):
	def setUp(self):
		self.definition = read_json(VAT_TRANSFER_ACCOUNT / "reconciliation_vat_transfer_account.json")
		self.fields = {field["fieldname"]: field for field in self.definition["fields"]}
		self.data = {name: field for name, field in self.fields.items() if name in VAT_TRANSFER_FIELDS}

	def test_is_a_child_table_of_the_module_with_an_editable_grid(self):
		self.assertEqual(
			{key: self.definition.get(key, 0) for key in ("name", "module", "istable", "editable_grid")},
			{
				"name": "Reconciliation VAT Transfer Account",
				"module": "Bankbote Reconciliation",
				"istable": 1,
				"editable_grid": 1,
			},
		)
		self.assertEqual(self.definition["permissions"], [])
		self.assertEqual(
			self.definition["field_order"], [field["fieldname"] for field in self.definition["fields"]]
		)
		self.assertGreater(len(self.definition.get("description") or ""), 30)

	def test_has_the_fields_of_a_pair_and_only_layout_besides(self):
		self.assertEqual(
			{name: (field["fieldtype"], field.get("options")) for name, field in self.data.items()},
			VAT_TRANSFER_FIELDS,
		)
		self.assertEqual(
			sorted(set(self.fields) - set(VAT_TRANSFER_FIELDS)),
			sorted(name for name, field in self.fields.items() if field["fieldtype"] == "Column Break"),
		)

	def test_every_field_says_in_plain_words_what_it_is_for(self):
		for name, field in self.data.items():
			with self.subTest(field=name):
				self.assertTrue(field.get("label"))
				self.assertGreater(len(field.get("description") or ""), 30)

	def test_the_rates_are_the_tax_rates_of_the_accounts_shown_to_check_the_row(self):
		for rate, account in (("not_due_rate", "not_due_account"), ("due_rate", "due_account")):
			with self.subTest(field=rate):
				field = self.fields[rate]
				self.assertEqual(
					(field.get("read_only"), field.get("fetch_from")), (1, f"{account}.tax_rate")
				)
		# The rules of the settings name a row without both accounts; no field is required on its own.
		self.assertEqual([name for name, field in self.data.items() if field.get("reqd")], [])

	def test_the_grid_shows_both_accounts_and_their_rates(self):
		shown = [name for name, field in self.fields.items() if field.get("in_list_view")]
		self.assertEqual(shown, ["not_due_account", "not_due_rate", "due_account", "due_rate"])
		self.assertLessEqual(sum(self.fields[name].get("columns", 0) for name in shown), 10)

	def test_has_a_controller_of_its_own(self):
		source = (VAT_TRANSFER_ACCOUNT / "reconciliation_vat_transfer_account.py").read_text(encoding="utf-8")
		self.assertIn("class ReconciliationVATTransferAccount(Document):", source)
		self.assertTrue((VAT_TRANSFER_ACCOUNT / "__init__.py").exists())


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

	def keys(self) -> set[str]:
		source = self.sources()["keyboard.js"]
		return {
			key
			for keys in re.findall(r"shortcuts: \[([^\]]*)\]", source)
			for key in re.findall(r'"([^"]+)"', keys)
		}

	def test_the_page_binds_the_keys_of_the_documentation_as_page_shortcuts(self):
		self.assertEqual(self.keys(), PAGE_KEYS)
		self.assertIn("frappe.ui.keys.add_shortcut", self.sources()["keyboard.js"])

	def test_the_keys_of_the_page_leave_the_shortcuts_of_the_desk_free(self):
		self.assertEqual(sorted(self.keys() & DESK_SHORTCUTS), [])
		self.assertEqual(sorted(key for key in self.keys() if "+" in key), [])

	def test_the_list_no_longer_says_that_it_lists_nothing_yet(self):
		for name, source in self.sources().items():
			with self.subTest(file=name):
				self.assertNotIn("does not list bank transactions", source)

	def test_every_accessible_name_title_and_placeholder_is_translated(self):
		"""A name a screen reader or a tooltip reads is translated like every visible text."""
		for name, source in self.sources().items():
			for attribute, value in re.findall(r'\s(:?(?:aria-label|title|placeholder))="([^"]*)"', source):
				with self.subTest(file=name, attribute=attribute, value=value):
					self.assertTrue(attribute.startswith(":"), "a fixed text cannot be translated")
					self.assertRegex(value, r"__\(|\.label\b")

	def test_every_link_of_the_page_describes_its_filters_in_a_translated_sentence(self):
		"""Without its own description, the desk lists a link's filters with their English values."""
		for name, source in self.sources().items():
			if re.search(r"""options: ["']Account["']""", source):
				with self.subTest(file=name):
					self.assertIn("filter_description: __(", source)

	def test_a_click_on_a_button_of_the_page_gives_the_keys_back_to_the_list_or_the_row(self):
		"""Enter and Space then act on the page's state, not on the button clicked last."""
		workbench = self.sources()["Workbench.vue"]
		self.assertRegex(workbench, r'<div class="bankbote-workbench"[^>]*@click="return_focus"')
		self.assertIn("focus_pane", self.sources()["store.js"])

	def test_the_filters_are_remembered_in_the_browser_and_the_page_works_without(self):
		store = self.sources()["store.js"]
		self.assertIn("localStorage", store)
		for use in re.findall(r"localStorage\.\w+\(", store):
			with self.subTest(use=use):
				self.assertRegex(store, r"try \{\s*(return )?(JSON\.parse\()?window\.localStorage\.")

	def test_the_bar_of_bulk_confirm_moves_nothing_when_rows_are_marked(self):
		"""It floats over the foot of the panes while rows are marked, so the panes keep their place."""
		workbench = self.sources()["Workbench.vue"]
		self.assertRegex(workbench, r'<div\s+v-if="store\.marked\.length"\s+class="bankbote-bulkbar"')
		self.assertIn("position: fixed", re.search(r"\.bankbote-bulkbar \{[^}]*\}", workbench)[0])

	def test_the_dropdown_of_a_link_overlays_the_scrolling_panes(self):
		self.assertIn("awesomplete-open", self.sources()["components/DeskControl.vue"])
		self.assertIn("position", self.sources()["components/DeskControl.vue"])

	def test_settling_a_duplicate_asks_first_with_a_reason(self):
		store = self.sources()["store.js"]
		self.assertRegex(store, r'settle_duplicate", \{[^}]*reason')
		self.assertIn('"duplicate"', self.sources()["components/RowActions.vue"])

	def test_the_document_shows_beside_the_booking_in_the_page_itself(self):
		"""A PDF in the browser's own viewer in a frame of the same site, an image as an image, loaded only when
		shown; no dialog, so the list and the candidates stay usable."""
		view = self.sources()["components/DocumentView.vue"]
		self.assertRegex(view, r"<iframe[^>]*loading=\"lazy\"")
		self.assertIn("<img", view)
		self.assertNotIn("frappe.ui.Dialog", view)
		self.assertIn("DocumentView", self.sources()["Workbench.vue"])

	def test_the_page_masks_no_iban(self):
		for name, source in self.sources().items():
			with self.subTest(file=name):
				self.assertNotRegex(source, r"mask|slice\(-4\)")

	def test_an_amount_of_the_bank_data_is_formatted_as_an_amount(self):
		self.assertIn('field.kind === "amount"', self.sources()["components/RowFacts.vue"])

	def test_the_document_and_the_preview_follow_one_candidate_in_view(self):
		store = self.sources()["store.js"]
		self.assertIn("get candidate_in_view()", store)
		for name in ("components/DocumentView.vue", "components/VoucherPreview.vue"):
			with self.subTest(file=name):
				self.assertIn("candidate_in_view", self.sources()[name] + store)
		self.assertRegex(store, r"get document_owner\(\) \{[^}]*candidate_in_view")

	def test_the_embedded_viewer_fits_the_width_without_its_toolbar(self):
		"""Chrome reads toolbar, navpanes and view, Firefox's viewer zoom; each ignores what it does not know."""
		zoom = self.sources()["zoom.js"]
		for parameter in ("toolbar=0", "navpanes=0", "view=FitH", "zoom=page-width"):
			with self.subTest(parameter=parameter):
				self.assertIn(parameter, zoom)

	def test_the_document_has_a_focus_mode_with_zoom_and_the_facts_of_the_row(self):
		focus = self.sources()["components/DocumentFocus.vue"]
		for fact in ("row.amount", "row.date", "row.counterparty", "row.iban", "row.reference"):
			with self.subTest(fact=fact):
				self.assertIn(fact, focus)
		keyboard = self.sources()["keyboard.js"]
		self.assertIn('event.key === "+"', keyboard)
		self.assertIn('event.key === "-"', keyboard)
		self.assertIn("document_focus", self.sources()["store.js"])

	def test_the_width_of_the_document_is_remembered_in_the_browser(self):
		"""Under the name it always had, among the widths of the panes (test_reconciliation_layout.py)."""
		store = self.sources()["store.js"]
		self.assertIn('key: "document_width"', self.sources()["layout.js"])
		self.assertIn("remember_layout({ [SEPARATORS[name].key]: share })", store)
		self.assertRegex(store, r"try \{\s*window\.localStorage\.setItem\(layout_key\(\)")

	def test_a_proposal_has_one_primary_action_that_says_whether_it_posts(self):
		view = self.sources()["components/ProposalView.vue"]
		self.assertIn('__("Confirm and post")', view)
		self.assertIn('__("Record the decision; nothing is posted")', view)
		self.assertIn("checks_open", view)
		self.assertIn("unique_sentences", view)
		self.assertIn('__("Post by hand instead")', self.sources()["components/VoucherPreview.vue"])

	def test_the_print_of_an_own_sales_invoice_is_named_as_such(self):
		self.assertIn('__("Print of the sales invoice")', self.sources()["components/DocumentView.vue"])
