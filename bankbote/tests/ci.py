"""Steps of the CI job around the Frappe tests: a role made by hand before the app is installed, the rights before
and after a migrate, the workbench and its built bundle, whether ERP-Germany is on the site, and the site after the app
is removed.

bench execute runs only methods of installed apps, so the steps run from the directory sites of the bench as
`../env/bin/python -m bankbote.tests.ci <site> <step> [argument]`. A step fails with an AssertionError."""

import json
import sys
from pathlib import Path

import frappe

ROLE = "Bankbote"
# The rights the documentation of the connector asks an administrator to give the role by hand.
BY_HAND = {"Bank Transaction": ("read", "create", "submit"), "Bank Account": ("read",)}
STOCK = tuple(BY_HAND)


def make_the_role_by_hand():
	"""What an administrator did before the app existed: the role and its rights in the Role Permissions Manager."""
	from frappe.permissions import add_permission, update_permission_property

	assert "bankbote" not in frappe.get_installed_apps()
	if not frappe.db.exists("Role", ROLE):
		frappe.get_doc({"doctype": "Role", "role_name": ROLE, "desk_access": 1}).insert()
	for doctype, rights in BY_HAND.items():
		add_permission(doctype, ROLE, 0, "read")
		for right in rights:
			update_permission_property(doctype, ROLE, 0, right, 1)
	frappe.db.commit()  # nosemgrep: frappe-manual-commit -- a step of its own between two bench commands


def write_rights(path: str):
	"""Every rule of every role on the stock DocTypes, with the time it was last changed."""
	rows = frappe.get_all(
		"Custom DocPerm",
		filters={"parent": ["in", STOCK]},
		fields=["*"],
		order_by="parent, role, permlevel, if_owner, name",
	)
	Path(path).write_text(json.dumps(rows, indent=1, sort_keys=True, default=str), encoding="utf-8")


WORKBENCH_MODULE = "Bankbote Reconciliation"
WORKBENCH_PAGE = "reconciliation-workbench"
WORKBENCH_SETTINGS = "Reconciliation Settings"
WORKBENCH_DISCOUNT_ACCOUNT = "Reconciliation Discount Account"
WORKBENCH_BUNDLE = "reconciliation_workbench.bundle.js"


def check_the_workbench():
	"""After install-app and bench build --app bankbote: the module of the workbench with its page for the
	accounting, its DocType with the rights of its definition, and the bundle of Vue components, built by Frappe."""
	assert frappe.db.get_value("Module Def", WORKBENCH_MODULE, "app_name") == "bankbote"

	page = frappe.get_doc("Page", WORKBENCH_PAGE)
	assert page.module == WORKBENCH_MODULE, page.module
	assert sorted(row.role for row in page.roles) == ["Accounts Manager", "Accounts User"], page.roles

	assert frappe.db.get_value("DocType", WORKBENCH_SETTINGS, "module") == WORKBENCH_MODULE
	assert frappe.db.table_exists(WORKBENCH_SETTINGS)
	child = frappe.db.get_value("DocType", WORKBENCH_DISCOUNT_ACCOUNT, ["module", "istable"], as_dict=True)
	assert (child.module, child.istable) == (WORKBENCH_MODULE, 1), child
	assert frappe.db.table_exists(WORKBENCH_DISCOUNT_ACCOUNT)
	rights = {
		row.role: {flag for flag in ("read", "write", "create", "delete") if row.get(flag)}
		for row in frappe.get_all("DocPerm", filters={"parent": WORKBENCH_SETTINGS}, fields=["*"])
	}
	assert rights == {
		"Accounts Manager": {"read", "write", "create", "delete"},
		"Accounts User": {"read"},
	}, rights

	assets = json.loads(Path("assets/assets.json").read_text(encoding="utf-8"))
	bundle = assets[WORKBENCH_BUNDLE]
	assert bundle.startswith("/assets/bankbote/dist/js/reconciliation_workbench.bundle."), bundle
	built = Path(bundle.removeprefix("/")).read_text(encoding="utf-8")
	# Frappe's build puts the styles of the Vue components in front of the script.
	assert built.startswith("frappe.dom.set_style("), built[:80]
	for text in (
		"bankbote.reconciliation.api.",
		"bankbote.reconciliation.provider_api.",
		'"post_many"',
		"bankbote-panes",
		"frappe.ui.keys.add_shortcut",
	):
		assert text in built, text


def check_the_site_without_the_app():
	"""After bench uninstall-app bankbote: the module and what hangs on it are gone, the rest works."""
	assert "bankbote" not in frappe.get_installed_apps()
	assert not frappe.db.exists("DocType", "Bank Statement")
	assert not frappe.db.table_exists("Bank Statement")
	assert not frappe.db.exists("Module Def", "Bankbote")
	assert not frappe.db.exists("Workspace", "Bankbote")
	assert not frappe.db.exists("Sidebar", "Bankbote")
	assert not frappe.db.exists("Custom HTML Block", "Über Bankbote")
	assert not frappe.db.exists("Dock Item", {"link_type": "Sidebar", "link_to": "Bankbote"})
	assert not frappe.db.exists("Dock", {"app": "bankbote"})
	assert not frappe.db.exists("Scheduled Job Type", {"method": ["like", "bankbote.%"]})
	assert not frappe.db.exists("Module Def", WORKBENCH_MODULE)
	assert not frappe.db.exists("Page", WORKBENCH_PAGE)
	assert not frappe.db.exists("DocType", WORKBENCH_SETTINGS)
	assert not frappe.db.table_exists(WORKBENCH_SETTINGS)
	assert not frappe.db.exists("DocType", WORKBENCH_DISCOUNT_ACCOUNT)
	assert not frappe.db.table_exists(WORKBENCH_DISCOUNT_ACCOUNT)

	# The custom fields of structured bank data are gone from Bank Transaction; their columns stay, as Frappe keeps
	# the column of every custom field it deletes, so a Bank Transaction keeps what was delivered into them.
	from bankbote.bank_transaction_fields import DOCTYPE, NAMES, VALUE_FIELDS

	frappe.clear_cache(doctype=DOCTYPE)
	assert not frappe.get_all("Custom Field", filters={"dt": DOCTYPE, "fieldname": ["in", list(NAMES)]})
	meta = frappe.get_meta(DOCTYPE)
	assert not [name for name in NAMES if meta.get_field(name)]
	assert all(frappe.db.has_column(DOCTYPE, name) for name in VALUE_FIELDS)
	frappe.get_doc(DOCTYPE, frappe.get_all(DOCTYPE, pluck="name", limit=1)[0]).run_method("onload")

	# The role and its rights on the stock DocTypes stay, so a connector that delivers transactions keeps working.
	assert frappe.db.exists("Role", ROLE)
	for doctype, rights in BY_HAND.items():
		row = frappe.db.get_value(
			"Custom DocPerm", {"parent": doctype, "role": ROLE, "permlevel": 0}, list(rights), as_dict=True
		)
		assert row and all(row.values()), doctype

	# The Bank Account and its connections work as ERPNext ships them.
	from frappe.desk.notifications import get_open_count

	frappe.clear_cache()
	data = frappe.get_meta("Bank Account").get_dashboard_data()
	assert all("Bank Statement" not in group["items"] for group in data.transactions)
	for name in frappe.get_all("Bank Account", pluck="name", limit=3):
		frappe.get_doc("Bank Account", name).run_method("onload")
		get_open_count("Bank Account", name)

	# The files of the statements stay, private, readable by the Administrator and by nobody else.
	from frappe.core.doctype.file.file import has_permission

	files = frappe.get_all(
		"File", filters={"attached_to_doctype": "Bank Statement"}, fields=["name", "is_private"]
	)
	assert files, "the tests delivered statements"
	assert all(file.is_private for file in files)
	# The Accounts User of the tests read these files while the app was installed.
	reader = "bankbote-reader@example.com"
	assert frappe.db.exists("User", reader)
	for file in files[:3]:
		assert not has_permission(frappe.get_doc("File", file.name), "read", user=reader), file.name

	from frappe.desk.doctype.dock.dock import resolve_app_dock

	rail = resolve_app_dock("erpnext")
	assert ("Sidebar", "Bankbote") not in [(item.get("link_type"), item.get("link_to")) for item in rail]


def check_erp_germany(expected: str):
	"""Whether ERP-Germany, which records the tax regime of the company, is on the site: "installed" or "absent"."""
	assert expected in ("installed", "absent"), expected
	assert ("erp_germany" in frappe.get_installed_apps()) == (expected == "installed"), expected


def main(site: str, step: str, *arguments: str):
	frappe.init(site)
	frappe.connect()
	try:
		{
			"make_the_role_by_hand": make_the_role_by_hand,
			"write_rights": write_rights,
			"check_the_workbench": check_the_workbench,
			"check_the_site_without_the_app": check_the_site_without_the_app,
			"check_erp_germany": check_erp_germany,
		}[step](*arguments)
	finally:
		frappe.destroy()


if __name__ == "__main__":
	main(*sys.argv[1:])
