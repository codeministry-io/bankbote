"""The role Bankbote and its rights on Bank Transaction and Bank Account: what installing gives it, what every other
role keeps, a role made by hand before the app, and a migrate that changes nothing."""

import frappe
from frappe.permissions import add_permission, reset_perms, update_permission_property
from frappe.tests import IntegrationTestCase

from bankbote import install
from bankbote.install import RIGHTS, ROLE

FLAGS = (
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
	"select",
)


def rows(table: str, doctype: str) -> dict[tuple, dict]:
	return {
		(row.role, row.permlevel, row.if_owner): {flag: row.get(flag) or 0 for flag in FLAGS}
		for row in frappe.get_all(
			table, filters={"parent": doctype}, fields=["role", "permlevel", "if_owner", *FLAGS]
		)
	}


def effective(doctype: str) -> dict[tuple, dict]:
	"""The rights Frappe applies: the Custom DocPerm of the DocType once it has any, its DocPerm before."""
	return rows("Custom DocPerm", doctype) or rows("DocPerm", doctype)


def snapshot() -> list[dict]:
	return frappe.get_all(
		"Custom DocPerm",
		filters={"parent": ["in", list(RIGHTS)]},
		fields=["*"],
		order_by="parent, role, name",
	)


class RoleTest(IntegrationTestCase):
	def tearDown(self):
		frappe.db.rollback()
		for doctype in RIGHTS:
			frappe.clear_cache(doctype=doctype)
		super().tearDown()

	def make_by_hand(self, doctype: str, rights: tuple[str, ...]):
		"""What an administrator does in the Role Permissions Manager: add a rule, then tick its rights."""
		add_permission(doctype, ROLE, 0, "read")
		for right in rights:
			update_permission_property(doctype, ROLE, 0, right, 1)

	def test_the_role_is_installed_for_the_desk(self):
		self.assertEqual(frappe.db.get_value("Role", ROLE, ["desk_access", "disabled"]), (1, 0))

	def test_the_role_holds_the_rights_of_the_contract_on_the_stock_doctypes_and_may_change_nothing(self):
		"""The site of the CI made the role by hand before the app came, as the Role Permissions Manager does, and
		that gives a new rule Export as well; the app leaves what an administrator gave."""
		for doctype, rights in RIGHTS.items():
			with self.subTest(doctype=doctype):
				granted = {flag for flag, value in effective(doctype)[(ROLE, 0, 0)].items() if value}
				self.assertLessEqual(set(rights), granted)
				self.assertEqual(granted & {"write", "delete", "cancel", "amend", "share", "import"}, set())

	def test_every_other_role_keeps_its_standard_rights(self):
		for doctype in RIGHTS:
			with self.subTest(doctype=doctype):
				others = {key: value for key, value in effective(doctype).items() if key[0] != ROLE}
				self.assertEqual(others, rows("DocPerm", doctype))

	def test_granting_on_a_site_without_custom_rights_copies_the_standard_rights_first(self):
		for doctype in RIGHTS:
			reset_perms(doctype)
			self.assertEqual(rows("Custom DocPerm", doctype), {})
		install.grant_rights()
		for doctype, rights in RIGHTS.items():
			with self.subTest(doctype=doctype):
				granted = effective(doctype)
				self.assertEqual(
					{flag for flag, value in granted.pop((ROLE, 0, 0)).items() if value}, set(rights)
				)
				self.assertEqual(granted, rows("DocPerm", doctype))

	def test_a_role_made_by_hand_with_these_rights_stays_as_it_is(self):
		for doctype, rights in RIGHTS.items():
			reset_perms(doctype)
			self.make_by_hand(doctype, rights)
		before = snapshot()
		install.grant_rights()
		self.assertEqual(snapshot(), before)

	def test_a_role_made_by_hand_with_less_gets_what_it_lacks_and_keeps_what_it_has_beyond(self):
		reset_perms("Bank Transaction")
		reset_perms("Bank Account")
		self.make_by_hand("Bank Transaction", ())
		self.make_by_hand("Bank Account", ("write",))
		install.grant_rights()
		transaction = effective("Bank Transaction")[(ROLE, 0, 0)]
		# make_by_hand gives Export, as the Role Permissions Manager does with a new rule.
		self.assertEqual(
			{flag for flag, value in transaction.items() if value}, {"read", "create", "submit", "export"}
		)
		account = effective("Bank Account")[(ROLE, 0, 0)]
		self.assertEqual({flag for flag, value in account.items() if value}, {"read", "write", "export"})
		self.assertEqual(
			len([row for row in snapshot() if row.role == ROLE]), 2, "one rule of the role per DocType"
		)

	def test_a_second_migrate_changes_nothing(self):
		install.after_migrate()
		before = snapshot()
		install.after_migrate()
		self.assertEqual(snapshot(), before)

	def test_the_role_is_made_when_a_site_lacks_it(self):
		frappe.db.delete("Has Role", {"role": ROLE})
		frappe.db.delete("Role", ROLE)
		install.ensure_role()
		self.assertEqual(frappe.db.get_value("Role", ROLE, "desk_access"), 1)

	def test_the_service_user_reads_bank_accounts_and_submits_bank_transactions_and_no_more(self):
		meta = frappe.get_meta("Bank Transaction")
		self.assertTrue(meta.is_submittable)
		for doctype, rights in RIGHTS.items():
			with self.subTest(doctype=doctype):
				for right in rights:
					self.assertTrue(frappe.permissions.has_permission(doctype, right, user=_service()))
				for right in {"write", "delete", "cancel"}:
					self.assertFalse(frappe.permissions.has_permission(doctype, right, user=_service()))


class WorkbenchRefusesTheRoleTest(IntegrationTestCase):
	"""The Reconciliation Workbench runs as the person who reconciles; the service user of the connector has the role
	Bankbote only, may not open the page, may not call its methods and gets no right to book."""

	def tearDown(self):
		frappe.set_user("Administrator")
		super().tearDown()

	def test_the_role_keeps_exactly_the_rights_of_the_connector(self):
		self.assertEqual(
			RIGHTS, {"Bank Transaction": ("read", "create", "submit"), "Bank Account": ("read",)}
		)

	def test_the_service_user_may_not_open_the_page(self):
		page = frappe.get_doc("Page", "reconciliation-workbench")
		frappe.set_user(_service())
		self.assertFalse(page.is_permitted())

	def test_the_service_user_may_not_call_the_methods_of_the_workbench(self):
		from bankbote.reconciliation import api

		frappe.set_user(_service())
		with self.assertRaises(frappe.PermissionError):
			api.context()
		for right in ("read", "write"):
			with self.subTest(right=right), self.assertRaises(frappe.PermissionError):
				api.check_access(right)

	def test_the_service_user_does_not_see_the_reconciliation_settings(self):
		self.assertFalse(frappe.has_permission("Reconciliation Settings", "read", user=_service()))


def _service() -> str:
	from bankbote.tests import helpers

	return helpers.make_user(helpers.SERVICE, [ROLE])
