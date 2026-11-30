"""The methods the page Reconciliation Workbench calls. They run as the person who reconciles, never as the
service user of the connector, and each one starts with check_access."""

import frappe
from frappe import _

from bankbote.reconciliation import header

SETTINGS = "Reconciliation Settings"
# The roles the page is open to. The role Bankbote of the connector holds rights on Bank Transaction too, so the
# right on the DocType alone would let the service user in.
WORKBENCH_ROLES = ("Accounts User", "Accounts Manager")
RIGHTS = ("read", "write")

NOT_A_WORKBENCH_USER = (
	"The Reconciliation Workbench is open to the roles Accounts User and Accounts Manager. "
	"Ask your administrator for one of them."
)
READ_NOT_ALLOWED = (
	"You may not read bank transactions, so the Reconciliation Workbench has nothing to show you."
)
WRITE_NOT_ALLOWED = "You may not change bank transactions, so you cannot reconcile them."
COMPANY_NOT_ALLOWED = "You may not work with the bank transactions of this company."
MESSAGES = (NOT_A_WORKBENCH_USER, READ_NOT_ALLOWED, WRITE_NOT_ALLOWED, COMPANY_NOT_ALLOWED)


def check_access(right: str, company: str | None = None) -> None:
	"""Refuse the current user unless they hold a role of the page, the right on Bank Transaction ("read" to look,
	"write" to reconcile) and, when a company is named, the right to that company under its User Permissions."""
	if right not in RIGHTS:
		raise ValueError(f"not a right of the workbench: {right}")
	if not set(WORKBENCH_ROLES) & set(frappe.get_roles()):
		frappe.throw(_(NOT_A_WORKBENCH_USER), frappe.PermissionError)
	if not frappe.has_permission("Bank Transaction", right):
		frappe.throw(_(READ_NOT_ALLOWED if right == "read" else WRITE_NOT_ALLOWED), frappe.PermissionError)
	if company and not frappe.has_permission("Company", "read", doc=company):
		frappe.throw(_(COMPANY_NOT_ALLOWED), frappe.PermissionError)


@frappe.whitelist(methods=["GET"])
def context() -> dict:
	"""The header of the page: each company with enabled settings that the user may work with, its company bank
	accounts in use with the IBAN masked, and whether the user may set up a company."""
	check_access("read")
	companies = [
		company
		for company in frappe.get_list(SETTINGS, filters={"enabled": 1}, pluck="company", order_by="company")
		if frappe.has_permission("Company", "read", doc=company)
	]
	bank_accounts = (
		frappe.get_list(
			"Bank Account",
			filters={"company": ["in", companies], "is_company_account": 1, "disabled": 0},
			fields=["name", "account_name", "company", "iban"],
		)
		if companies
		else []
	)
	return header.build(
		[{"company": company} for company in companies],
		bank_accounts,
		can_set_up=bool(frappe.has_permission(SETTINGS, "create")),
	)
