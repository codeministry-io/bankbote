"""The menu of the app, read from the files without a bench: the sidebar Bankbote links the workspace, every
list and page of the app's modules and the stock lists a statement belongs with, each with an icon the desk has;
the workspace leads to the same lists and pages; the rail of ERPNext gets one entry for the sidebar.

ERPNext shapes the sidebar of a module (erpnext/accounts/sidebar/accounts/accounts.json) as links with an icon of
their own, the workspace first. The desk draws the icon of a link; a link without one gets the icon of a list. An
icon is a symbol of the sprites the desk loads: those of Frappe and ERPNext, pinned in desk_symbols.txt, and the
app's own (app_include_icons in hooks.py).
"""

import csv
import json
from collections import Counter
from pathlib import Path
from unittest import TestCase
from xml.etree import ElementTree

from bankbote import hooks

APP = Path(__file__).resolve().parents[1]
MODULE = APP / "bankbote"
SIDEBAR = MODULE / "sidebar" / "bankbote" / "bankbote.json"
WORKSPACE = MODULE / "workspace" / "bankbote" / "bankbote.json"
DOCK = APP / "dock" / "bankbote" / "bankbote.json"
TRANSLATIONS = APP / "translations" / "de.csv"
DESK_SYMBOLS = Path(__file__).with_name("desk_symbols.txt")
# Frappe serves the public folder of an app under this path.
ASSETS = "/assets/bankbote/"
SVG = "{http://www.w3.org/2000/svg}"
# The lists of ERPNext a statement belongs with, and nothing else.
STOCK_LISTS = {"Bank Transaction", "Bank Account"}
# The desk cuts a label after about 22 characters, in the sidebar as on a shortcut card.
LONGEST_LABEL = 20


def read_json(path: Path) -> dict:
	return json.loads(path.read_text(encoding="utf-8"))


def translations() -> dict[str, str]:
	with TRANSLATIONS.open(encoding="utf-8", newline="") as file:
		return dict(csv.reader(file))


def module_folders() -> list[Path]:
	"""The folder of each module of the app, as Frappe derives it from modules.txt."""
	names = (APP / "modules.txt").read_text(encoding="utf-8").split("\n")
	return [APP / name.lower().replace(" ", "_") for name in names if name]


def lists() -> set[str]:
	"""The DocTypes of the app's modules that are not child tables."""
	definitions = (read_json(path) for folder in module_folders() for path in folder.glob("doctype/*/*.json"))
	return {definition["name"] for definition in definitions if not definition.get("istable")}


def pages() -> set[str]:
	"""The desk pages of the app's modules."""
	return {read_json(path)["name"] for folder in module_folders() for path in folder.glob("page/*/*.json")}


def desk_symbols() -> set[str]:
	pinned = {
		line
		for line in DESK_SYMBOLS.read_text(encoding="utf-8").splitlines()
		if line and not line.startswith("#")
	}
	own = {
		symbol.get("id")
		for url in hooks.app_include_icons
		for symbol in ElementTree.parse(APP / "public" / url.removeprefix(ASSETS))
		.getroot()
		.iter(f"{SVG}symbol")
	}
	return pinned | own


def symbol(icon: str) -> str:
	"""The symbol the desk draws for an icon (frappe.utils.icon in frappe/public/js/frappe/utils/utils.js)."""
	return icon if icon.startswith("es-") else f"icon-{icon}"


class SidebarMenuTest(TestCase):
	def setUp(self):
		self.sidebar = read_json(SIDEBAR)
		self.items = self.sidebar["items"]

	def test_links_the_workspace_every_list_and_page_of_the_app_and_the_stock_lists(self):
		offered = (
			{("Workspace", read_json(WORKSPACE)["name"])}
			| {("DocType", name) for name in lists()}
			| {("Page", name) for name in pages()}
			| {("DocType", name) for name in STOCK_LISTS}
		)
		linked = {(item["link_type"], item["link_to"]) for item in self.items}
		self.assertEqual(sorted(offered - linked), [], "missing from the sidebar")
		self.assertEqual(sorted(linked - offered), [], "not of the app")

	def test_starts_with_the_workspace_and_holds_links_only(self):
		self.assertEqual(
			(self.items[0]["link_type"], self.items[0]["link_to"]),
			("Workspace", read_json(WORKSPACE)["name"]),
		)
		self.assertEqual({(item["type"], item.get("child")) for item in self.items}, {("Link", 0)})

	def test_names_each_entry_once_with_its_own_icon_the_desk_has(self):
		targets = Counter((item["link_type"], item["link_to"]) for item in self.items)
		self.assertEqual([target for target, count in targets.items() if count > 1], [])
		icons = Counter(item.get("icon") for item in self.items)
		self.assertEqual([icon for icon, count in icons.items() if count > 1], [])
		symbols = desk_symbols()
		self.assertEqual(
			[item["label"] for item in self.items if symbol(item.get("icon") or "") not in symbols],
			[],
			"no icon, or one that no sprite of the desk has",
		)

	def test_belongs_to_the_module_of_the_app(self):
		self.assertEqual(
			{key: self.sidebar[key] for key in ("name", "module", "app", "standard")},
			{"name": "Bankbote", "module": "Bankbote", "app": "bankbote", "standard": 1},
		)

	def test_every_label_reads_short_in_german(self):
		german = translations() | {read_json(WORKSPACE)["name"]: read_json(WORKSPACE)["name"]}
		labels = [item["label"] for item in self.items]
		self.assertEqual(
			sorted(label for label in labels if label not in german), [], "no German row in de.csv"
		)
		self.assertEqual([german[label] for label in labels if len(german[label]) > LONGEST_LABEL], [])


class DockTest(TestCase):
	def test_the_rail_of_erpnext_gets_one_entry_for_the_sidebar(self):
		dock = read_json(DOCK)
		self.assertEqual(
			{key: dock[key] for key in ("name", "app", "mount_on", "standard", "user")},
			{"name": "bankbote", "app": "bankbote", "mount_on": "erpnext", "standard": 1, "user": ""},
		)
		(entry,) = dock["items"]
		self.assertEqual((entry["link_type"], entry["link_to"]), ("Sidebar", read_json(SIDEBAR)["name"]))

	def test_the_header_of_the_sidebar_shows_the_icon_of_the_entry_on_the_rail(self):
		"""The desk draws the icon of the dock's entry in the header of the sidebar (frappe.get_module_icon)."""
		(entry,) = read_json(DOCK)["items"]
		self.assertEqual(read_json(SIDEBAR)["header_icon"], entry["icon"])
		self.assertIn(symbol(entry["icon"]), desk_symbols())


class WorkspaceMenuTest(TestCase):
	def setUp(self):
		self.workspace = read_json(WORKSPACE)

	def test_leads_to_the_list_of_each_doctype_of_the_app_and_the_stock_lists(self):
		shortcuts = {
			shortcut["link_to"]
			for shortcut in self.workspace["shortcuts"]
			if shortcut["type"] == "DocType" and shortcut.get("doc_view") == "List"
		}
		self.assertEqual(shortcuts, lists() | STOCK_LISTS)

	def test_leads_to_each_page_of_the_app(self):
		shortcuts = {
			shortcut["link_to"] for shortcut in self.workspace["shortcuts"] if shortcut["type"] == "Page"
		}
		self.assertEqual(shortcuts, pages())
		self.assertEqual({shortcut["type"] for shortcut in self.workspace["shortcuts"]}, {"DocType", "Page"})

	def test_shows_every_shortcut_it_defines(self):
		blocks = json.loads(self.workspace["content"])
		shown = [block["data"]["shortcut_name"] for block in blocks if block["type"] == "shortcut"]
		self.assertEqual(sorted(shown), sorted(shortcut["label"] for shortcut in self.workspace["shortcuts"]))

	def test_is_a_public_workspace_of_the_module_for_the_roles_that_read_statements(self):
		self.assertEqual(
			{key: self.workspace[key] for key in ("name", "module", "public", "standard")},
			{"name": "Bankbote", "module": "Bankbote", "public": 1, "standard": 1},
		)
		statement = read_json(MODULE / "doctype" / "bank_statement" / "bank_statement.json")
		readers = {perm["role"] for perm in statement["permissions"] if perm.get("read")} - {"Bankbote"}
		self.assertEqual({row["role"] for row in self.workspace["roles"]}, readers)

	def test_every_label_reads_in_german(self):
		labels = [shortcut["label"] for shortcut in self.workspace["shortcuts"]]
		self.assertEqual(sorted(set(labels) - translations().keys()), [])
