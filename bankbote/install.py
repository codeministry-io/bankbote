"""The role Bankbote of the service user, the custom fields of structured bank data on Bank Transaction, and what
installing, migrating and removing the app do with them.

The rights on the stock DocTypes go through Frappe's own permission API, the one the Role Permissions Manager
uses: the first change to a DocType copies its standard permissions into Custom DocPerm
(frappe.permissions.setup_custom_perms), so every other role keeps the rights it had. A right that is already
set is left as it is, and nothing is written when nothing is missing, so a second migrate changes nothing. Rights
the role holds beyond these are left too: an administrator may have given them on purpose."""

import frappe
from frappe.core.doctype.custom_docperm.custom_docperm import update_custom_docperm
from frappe.core.doctype.doctype.doctype import validate_permissions_for_doctype
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields
from frappe.permissions import add_permission

from bankbote import bank_transaction_fields as fields
from bankbote.about import BLOCK

ROLE = "Bankbote"
SIDEBAR = "Bankbote"
# The rights a rule of Custom DocPerm carries at permission level 0.
FLAGS = (
	"select",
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
RIGHTS = {
	"Bank Transaction": ("read", "create", "submit"),
	"Bank Account": ("read",),
}


def after_install():
	grant_rights()
	ensure_fields()


def after_migrate():
	grant_rights()
	ensure_fields()


def after_uninstall():
	"""Frappe removes the module with its workspace and sidebar, but deletes the sidebar without its on_trash, which
	would drop the rows of the rail that lead to it; the dock and the block have no module at all, and the
	scheduler would otherwise go on calling the job of an app that is gone."""
	from frappe.desk.doctype.dock.dock import remove_sidebar_rows

	remove_sidebar_rows(SIDEBAR)
	for dock in frappe.get_all("Dock", filters={"app": "bankbote"}, pluck="name"):
		frappe.delete_doc("Dock", dock, ignore_permissions=True, force=True)
	if frappe.db.exists("Custom HTML Block", BLOCK):
		frappe.delete_doc("Custom HTML Block", BLOCK, ignore_permissions=True, force=True)
	for job in frappe.get_all("Scheduled Job Type", filters={"method": ["like", "bankbote.%"]}, pluck="name"):
		frappe.delete_doc("Scheduled Job Type", job, ignore_permissions=True, force=True)
	frappe.clear_cache(doctype=fields.DOCTYPE)


def ensure_fields():
	standard = set(frappe.get_all("DocField", filters={"parent": fields.DOCTYPE}, pluck="fieldname"))
	create_custom_fields({fields.DOCTYPE: fields.to_create(_custom_modules(), standard)}, update=True)


def provided_fields() -> list[str]:
	"""The value fields of structured bank data that the site holds as fields of the app."""
	return fields.provided(_custom_modules())


def _custom_modules() -> dict[str, str | None]:
	return {
		row.fieldname: row.module
		for row in frappe.get_all(
			"Custom Field",
			filters={"dt": fields.DOCTYPE, "fieldname": ["in", list(fields.NAMES)]},
			fields=["fieldname", "module"],
		)
	}


def grant_rights():
	ensure_role()
	for doctype, rights in RIGHTS.items():
		_grant(doctype, rights)


def ensure_role():
	"""Syncing Bank Statement creates the role from its permissions; a site may also hold it already."""
	if not frappe.db.exists("Role", ROLE):
		frappe.get_doc({"doctype": "Role", "role_name": ROLE, "desk_access": 1}).insert(
			ignore_permissions=True
		)


def _row(doctype: str) -> str | None:
	return frappe.db.get_value(
		"Custom DocPerm", {"parent": doctype, "role": ROLE, "permlevel": 0, "if_owner": 0}
	)


def _grant(doctype: str, rights: tuple[str, ...]) -> None:
	row = _row(doctype)
	if not row:
		add_permission(doctype, ROLE, permlevel=0, ptype=rights[0])
		row = _row(doctype)
		# A new rule starts with the defaults of Custom DocPerm, which include Export; the app's own rule holds
		# exactly the rights the service needs.
		extra = frappe.db.get_value("Custom DocPerm", row, list(FLAGS), as_dict=True)
		update_custom_docperm(row, {flag: 0 for flag, value in extra.items() if value and flag not in rights})
	held = frappe.db.get_value("Custom DocPerm", row, list(rights), as_dict=True)
	missing = {right: 1 for right in rights if not held[right]}
	if missing:
		update_custom_docperm(row, missing)
		validate_permissions_for_doctype(doctype)
