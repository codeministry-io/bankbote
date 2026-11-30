"""What the desk shows of the app on a site: the workspace Bankbote with its block Über Bankbote, the sidebar, the
entry on the rail of ERPNext and the connections of a Bank Account."""

import json

import frappe
from frappe import _
from frappe.desk.desktop import get_desktop_page
from frappe.desk.doctype.dock.dock import resolve_app_dock
from frappe.desk.doctype.sidebar.sidebar import resolve_sidebar
from frappe.desk.notifications import get_open_count
from frappe.tests import IntegrationTestCase
from frappe.utils.change_log import get_versions

from bankbote import about, about_block
from bankbote.tests import helpers

MODULE = "Bankbote"
SIDEBAR_LINKS = [
	("Workspace", "Bankbote", "Bankbote"),
	("DocType", "Bank Statement", "Bank Statements"),
	("DocType", "Bank Transaction", "Bank Transactions"),
	("DocType", "Bank Account", "Bank Accounts"),
	("Page", "reconciliation-workbench", "Reconciliation Workbench"),
	("DocType", "Reconciliation Settings", "Reconciliation Setup"),
]
# The groups ERPNext 16 shows in the connections of a Bank Account (the links of its DocType).
ERPNEXT_GROUPS = ["Transactions", "Accounting", "Party"]


class WorkspaceTest(IntegrationTestCase):
	def test_the_workspace_is_installed_with_its_shortcuts_and_the_block(self):
		workspace = frappe.get_doc("Workspace", "Bankbote")
		self.assertEqual((workspace.module, workspace.public), (MODULE, 1))
		self.assertEqual(
			sorted((shortcut.type, shortcut.link_to) for shortcut in workspace.shortcuts),
			[
				("DocType", "Bank Account"),
				("DocType", "Bank Statement"),
				("DocType", "Bank Transaction"),
				("DocType", "Reconciliation Settings"),
				("Page", "reconciliation-workbench"),
			],
		)
		page = get_desktop_page(json.dumps({"name": "Bankbote", "title": "Bankbote", "public": 1}))
		self.assertIn(about.BLOCK, [block.label for block in page["custom_blocks"]["items"]])

	def test_the_sidebar_of_the_module_is_installed_and_shown(self):
		sidebar = frappe.get_doc("Sidebar", MODULE)
		self.assertEqual((sidebar.module, sidebar.app, sidebar.standard), (MODULE, "bankbote", 1))
		resolved = resolve_sidebar(MODULE, frappe.session.user)
		self.assertFalse(resolved.computed)
		self.assertEqual(resolved.header_icon, "bankbote-soft")
		self.assertEqual(
			[(item["link_type"], item["link_to"], item["label"]) for item in resolved.items],
			[(link_type, link_to, _(label)) for link_type, link_to, label in SIDEBAR_LINKS],
		)

	def test_the_rail_of_erpnext_leads_to_the_sidebar(self):
		rail = resolve_app_dock("erpnext")
		self.assertIn(("Sidebar", MODULE), [(item.get("link_type"), item.get("link_to")) for item in rail])


class AboutBlockTest(IntegrationTestCase):
	def test_the_endpoint_shows_the_installed_version_and_the_links(self):
		markup = about_block.render()
		self.assertIn(f"Bankbote {get_versions()['bankbote']['version']}", markup)
		for _label, url in about.LINKS:
			with self.subTest(url=url):
				self.assertIn(f'href="{url}"', markup)
		self.assertIn('href="https://encircle360.com/?ref=bankbote"', markup)

	def test_the_endpoint_speaks_the_language_of_the_user(self):
		frappe.local.lang = "de"
		try:
			self.assertIn("Bankbote ist freie Software (AGPL-3.0) der encircle360 GmbH", about_block.render())
		finally:
			frappe.local.lang = "en"

	def test_the_block_is_installed_and_open_to_every_user_of_the_desk(self):
		block = frappe.get_doc("Custom HTML Block", about.BLOCK)
		self.assertEqual((block.private, block.roles), (0, []))
		self.assertIn("bankbote.about_block.render", block.script)
		helpers.make_user(helpers.READER, ["Accounts User"])
		self.assertTrue(frappe.has_permission("Custom HTML Block", "read", about.BLOCK, user=helpers.READER))


class BankAccountConnectionsTest(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.accounts = helpers.make_data()

	def test_the_connections_keep_what_erpnext_shows_and_add_the_statements(self):
		data = frappe.get_meta("Bank Account").get_dashboard_data()
		labels = [group["label"] for group in data.transactions]
		self.assertEqual(labels[: len(ERPNEXT_GROUPS)], ERPNEXT_GROUPS)
		self.assertIn("Bank Transaction", data.transactions[0]["items"])
		(statements,) = [group for group in data.transactions if "Bank Statement" in group["items"]]
		self.assertEqual(statements["label"], "Statements")
		self.assertEqual(data.non_standard_fieldnames["Bank Statement"], "bank_account")

	def test_the_connections_count_the_statements_of_the_account(self):
		token = helpers.api_token(helpers.SERVICE)
		for _number in range(2):
			self.assertEqual(helpers.deliver(token, self.accounts.south, helpers.make_pdf()).status, 200)
		counts = get_open_count("Bank Account", self.accounts.south)["count"]
		(found,) = [link for link in counts["external_links_found"] if link["doctype"] == "Bank Statement"]
		self.assertEqual(
			found["count"], frappe.db.count("Bank Statement", {"bank_account": self.accounts.south})
		)
		self.assertGreaterEqual(found["count"], 2)


class WorkbenchTest(IntegrationTestCase):
	def test_the_page_is_installed_for_the_accounting_in_the_module_of_the_reconciliation(self):
		page = frappe.get_doc("Page", "reconciliation-workbench")
		self.assertEqual(
			(page.module, page.title, page.standard),
			("Bankbote Reconciliation", "Reconciliation Workbench", "Yes"),
		)
		self.assertEqual(sorted(row.role for row in page.roles), ["Accounts Manager", "Accounts User"])
		self.assertTrue(
			frappe.db.exists("Module Def", {"name": "Bankbote Reconciliation", "app_name": "bankbote"})
		)
		self.assertEqual(frappe.get_meta("Reconciliation Settings").module, "Bankbote Reconciliation")

	def test_the_page_opens_for_an_accounts_user(self):
		helpers.make_user(helpers.READER, ["Accounts User"])
		page = frappe.get_doc("Page", "reconciliation-workbench")
		frappe.set_user(helpers.READER)
		try:
			self.assertTrue(page.is_permitted())
		finally:
			frappe.set_user("Administrator")
		page.load_assets()
		self.assertIn('frappe.require("reconciliation_workbench.bundle.js")', page.script)
