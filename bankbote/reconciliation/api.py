"""The methods the page Reconciliation Workbench calls. They run as the person who reconciles, never as the
service user of the connector, and each one starts with check_access."""

import frappe
from frappe import _
from frappe.utils import getdate

from bankbote.reconciliation import capture_posting, header, icon_reading, posting, providers, reading
from bankbote.reconciliation import capture_reading as capturing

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
	accounts in use with the IBAN in groups of four, and whether the user may set up a company."""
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
			fields=["name", "account_name", "company", "iban", "bank"],
		)
		if companies
		else []
	)
	return header.build(
		[{"company": company} for company in companies],
		bank_accounts,
		can_set_up=bool(frappe.has_permission(SETTINGS, "create")),
		bank_images=icon_reading.bank_images(
			{account["bank"] for account in bank_accounts if account["bank"]}
		),
		bank_logos=icon_reading.bank_logos(bank_accounts),
	)


def proposals() -> reading.Proposals:
	"""The provider of rule proposals as the reading takes it, looked up once per request: reading.NO_PROPOSALS
	when no usable provider is installed."""
	return providers.proposal_lookup()


@frappe.whitelist(methods=["GET"])
def rows(
	company: str,
	from_date: str,
	to_date: str,
	bank_account: str | None = None,
	search: str | None = None,
	group: str | None = None,
	start: int = 0,
	selected: str | None = None,
) -> dict:
	"""The groups with their counts and one page of 50 rows of a group (docs/reconciliation.md)."""
	check_access("read", company)
	return reading.list_rows(
		company,
		bank_account=bank_account or None,
		from_date=getdate(from_date),
		to_date=getdate(to_date),
		search=search,
		group=group or None,
		start=int(start or 0),
		proposals=proposals(),
		selected=selected or None,
	)


def _row(bank_transaction: str, right: str) -> dict:
	"""The values of a row after the checks: the role first, then the row as the person may read it, then its
	company."""
	check_access(right)
	values = reading.find_row(bank_transaction)
	check_access(right, values.company)
	return values


@frappe.whitelist(methods=["GET"])
def row(bank_transaction: str) -> dict:
	"""One row with its candidates, the kinds of voucher without a candidate, its notes and row_version."""
	return reading.detail_of(_row(bank_transaction, "read"), proposals())


@frappe.whitelist(methods=["GET"])
def preview(bank_transaction: str, kind: str, choice: str | dict | None = None) -> dict:
	"""The voucher the workbench would post, with its checks and preview_digest; writes nothing."""
	return reading.preview(_row(bank_transaction, "read"), kind, choice, proposals())


@frappe.whitelist(methods=["GET"])
def transit(company: str) -> dict:
	"""The balance of the transit account per currency and its open legs."""
	check_access("read", company)
	return reading.transit(company)


@frappe.whitelist(methods=["POST"])
def post(bank_transaction: str, kind: str, choice: str | dict, preview_digest: str, row_version: str) -> dict:
	"""Post exactly the preview that was shown and reconcile it with the row (docs/reconciliation.md)."""
	values = _row(bank_transaction, "write")
	return posting.post(values.name, kind, choice, preview_digest, row_version, proposals())


@frappe.whitelist(methods=["POST"])
def post_many(items: str | list) -> dict:
	"""Up to 100 postings, each checked and posted on its own."""
	check_access("write")
	return posting.post_many(items, lambda name: _row(name, "write"), proposals())


@frappe.whitelist(methods=["GET"])
def undo_options(bank_transaction: str, voucher_doctype: str, voucher_name: str) -> dict:
	"""How a voucher of the row can be undone, and the date of the reversal a cancellation books."""
	values = _row(bank_transaction, "read")
	return posting.undo_options(values, voucher_doctype, voucher_name)


@frappe.whitelist(methods=["POST"])
def undo(
	bank_transaction: str,
	voucher_doctype: str,
	voucher_name: str,
	mode: str,
	reason: str,
	cancel_invoices: int = 0,
) -> dict:
	"""Cancel a voucher or unlink it from the row, with the reason as a comment on the voucher; with
	``cancel_invoices`` also the invoices the workbench captured for the payment."""
	values = _row(bank_transaction, "write")
	return posting.undo(
		values.name, voucher_doctype, voucher_name, mode, reason, proposals(), bool(int(cancel_invoices or 0))
	)


@frappe.whitelist(methods=["POST"])
def draft(bank_transaction: str, kind: str, choice: str | dict | None = None) -> dict:
	"""A draft voucher with the row as its reference, which the page opens in the full form."""
	values = _row(bank_transaction, "write")
	return posting.draft(values.name, kind, choice, proposals())


@frappe.whitelist(methods=["POST"])
def hold(bank_transaction: str, note: str) -> dict:
	"""Put the row on hold with a note."""
	values = _row(bank_transaction, "write")
	return posting.hold(values.name, note, proposals())


@frappe.whitelist(methods=["POST"])
def release(bank_transaction: str) -> dict:
	"""Take the row off hold."""
	values = _row(bank_transaction, "write")
	return posting.release(values.name, proposals())


@frappe.whitelist(methods=["POST"])
def settle_duplicate(bank_transaction: str, decision: str, reason: str | None = None) -> dict:
	"""Settle a possible duplicate: "is_duplicate", with a reason, or "not_a_duplicate"."""
	values = _row(bank_transaction, "write")
	return posting.settle_duplicate(values.name, decision, proposals(), reason)


@frappe.whitelist(methods=["GET"])
def duplicate_options(bank_transaction: str) -> dict:
	"""What settling a possible duplicate will do, in words, before the page asks the person."""
	return posting.duplicate_options(_row(bank_transaction, "read"))


@frappe.whitelist(methods=["GET"])
def capture_options(bank_transaction: str) -> dict:
	"""The documents waiting at the row with their files, their e-invoices and, for money out, the invoice form
	pre-filled with what is known without a model (docs/reconciliation.md)."""
	return capture_posting.state(_row(bank_transaction, "read"))


@frappe.whitelist(methods=["GET"])
def supplier_label(supplier: str) -> str:
	"""The supplier the person chose in the capture form, named by its name with its id behind it, for the line
	under the supplier field; the id alone where the person may not read the supplier."""
	check_access("read")
	return capturing.supplier_label(supplier)


@frappe.whitelist(methods=["POST"])
def prepare_drop(bank_transaction: str) -> dict:
	"""The folder the page uploads the dropped files into: private files that hang on no document."""
	return capture_posting.prepare(_row(bank_transaction, "write"))


@frappe.whitelist(methods=["POST"])
def drop_file(bank_transaction: str, files: str | list) -> dict:
	"""Take the files the page uploaded to the row as documents to capture; a file that cannot be captured is
	deleted again with the sentence that says why."""
	return capture_posting.drop(_row(bank_transaction, "write"), files)


@frappe.whitelist(methods=["POST"])
def remove_file(bank_transaction: str, files: str | list) -> dict:
	"""Remove files that wait at the row; nothing was created for them."""
	return capture_posting.remove(_row(bank_transaction, "write"), files)


@frappe.whitelist(methods=["POST"])
def capture_preview(bank_transaction: str, documents: str | list) -> dict:
	"""The invoices as ERPNext computes them and the payment against them, with the difference to the row. A
	POST because it creates the documents to read them, and rolls them back."""
	return capture_posting.preview(_row(bank_transaction, "write"), documents, proposals())


@frappe.whitelist(methods=["POST"])
def capture_post(
	bank_transaction: str,
	documents: str | list,
	capture_digest: str,
	row_version: str,
	accept_difference: str | None = None,
) -> dict:
	"""Create the invoices with their documents, book the payment and reconcile the row, in one step."""
	values = _row(bank_transaction, "write")
	return capture_posting.post(
		values.name, documents, capture_digest, row_version, accept_difference, proposals()
	)


@frappe.whitelist(methods=["POST"])
def attach_document(bank_transaction: str, files: str | list, doctype: str, name: str) -> dict:
	"""Attach the waiting files to an invoice or voucher of the row's company."""
	values = _row(bank_transaction, "write")
	return capture_posting.attach(values.name, files, doctype, name, proposals())
