"""The API the Bankbote Connector delivers statements through, version 1 (docs/app.md, "API").

Every message names the cause and never a value of the request: neither the content of the file nor the name of
the Bank Account, its IBAN or its number reaches a response or a log line."""

import frappe
from frappe import _
from pypdf.errors import PyPdfError

from bankbote import __version__, install, rules
from bankbote.bankbote.doctype.bank_statement import bank_statement

# Changes only with an incompatible change of the methods of this module.
API_VERSION = 1
DOCTYPE = "Bank Statement"

NOT_ALLOWED = "You may not deliver bank statements."
ACCOUNT_REQUIRED = "Name the Bank Account in the part bank_account."
ACCOUNT_NOT_READABLE = "You may not read this Bank Account."
NOT_A_PDF = "The file is not a readable PDF."
MESSAGES = (NOT_ALLOWED, ACCOUNT_REQUIRED, ACCOUNT_NOT_READABLE, NOT_A_PDF)


@frappe.whitelist(methods=["GET"])
def ping() -> dict:
	"""The app, its version, the API of this module and the custom fields of Bank Transaction the site holds."""
	return {
		"app": "bankbote",
		"version": __version__,
		"api": API_VERSION,
		"bank_transaction_fields": install.provided_fields(),
	}


@frappe.whitelist(methods=["POST"])
def deliver_statement(
	bank_account: str | None = None,
	source_path: str | None = None,
	statement_year: str | None = None,
	statement_number: str | None = None,
) -> dict:
	"""Store one statement of a company's Bank Account as a private file on a new Bank Statement, or return the
	one that holds the same content already. Everything happens in the transaction of the request."""
	if not frappe.has_permission(DOCTYPE, "create"):
		frappe.throw(_(NOT_ALLOWED), frappe.PermissionError)
	_check_bank_account(bank_account)

	upload = frappe.request.files.get("file") if frappe.request else None
	try:
		year = rules.statement_year(statement_year)
		number = rules.statement_number(statement_number)
		path = rules.source_path(source_path)
		content = rules.content(upload.stream.read() if upload else None)
		name = rules.file_name(upload.filename)
	except rules.Refused as refused:
		frappe.throw(_(refused.message))

	sha256 = rules.sha256(content)
	existing = _existing(bank_account, sha256)
	if existing:
		return _answer(existing, created=False)

	file = _store(name, content)
	statement = frappe.get_doc(
		{
			"doctype": DOCTYPE,
			"bank_account": bank_account,
			"statement_year": year,
			"statement_number": number,
			"source_path": path,
			"file_name": name,
			"file": file.file_url,
		}
	)
	try:
		statement.insert()
	except frappe.UniqueValidationError, frappe.QueryDeadlockError:
		# Another request stored the same content for this account first; its document is the answer.
		frappe.db.rollback()
		frappe.clear_messages()
		existing = _existing(bank_account, sha256)
		if not existing:
			raise
		return _answer(existing, created=False)
	return _answer(statement.name, created=True)


def _check_bank_account(bank_account: str | None) -> None:
	if not bank_account:
		frappe.throw(_(ACCOUNT_REQUIRED))
	if not frappe.db.exists("Bank Account", bank_account):
		frappe.throw(_(bank_statement.ACCOUNT_MISSING), frappe.DoesNotExistError)
	if not frappe.has_permission("Bank Account", "read", doc=bank_account):
		frappe.throw(_(ACCOUNT_NOT_READABLE), frappe.PermissionError)
	if not frappe.db.get_value("Bank Account", bank_account, "is_company_account"):
		frappe.throw(_(bank_statement.NOT_A_COMPANY_ACCOUNT))


def _existing(bank_account: str, sha256: str) -> str | None:
	return frappe.db.get_value(DOCTYPE, {"bank_account": bank_account, "content_sha256": sha256})


def _store(name: str, content: bytes):
	"""A private file, not yet attached; inserting the statement attaches it. Frappe's own checks of a file apply:
	its size limit, the allowed extensions and, for a PDF, that it reads and holds no JavaScript."""
	file = frappe.get_doc(
		{
			"doctype": "File",
			"file_name": name,
			"is_private": 1,
			"folder": frappe.db.get_value("File", {"is_attachments_folder": 1}),
			"content": content,
		}
	)
	try:
		# The right to create the statement was checked; the file follows it.
		return file.insert(ignore_permissions=True)
	except PyPdfError:
		frappe.throw(_(NOT_A_PDF))


def _answer(name: str, created: bool) -> dict:
	statement = frappe.db.get_value(DOCTYPE, name, ["bank_account", "content_sha256", "file"], as_dict=True)
	is_private = frappe.db.get_value(
		"File",
		{
			"file_url": statement.file,
			"attached_to_doctype": DOCTYPE,
			"attached_to_name": name,
			"attached_to_field": "file",
		},
		"is_private",
	)
	return {
		"name": name,
		"created": created,
		"bank_account": statement.bank_account,
		"content_sha256": statement.content_sha256,
		"file_url": statement.file,
		"is_private": is_private or 0,
	}
