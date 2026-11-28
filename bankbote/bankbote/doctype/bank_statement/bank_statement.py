import frappe
from frappe import _
from frappe.model.document import Document

from bankbote import rules

ACCOUNT_MISSING = "The Bank Account does not exist."
NOT_A_COMPANY_ACCOUNT = "The Bank Account is not a company account."
FILE_REQUIRED = "A bank statement needs its file."
FILE_NOT_PRIVATE = "The file of a bank statement must be private."
FILE_NOT_READABLE = "The file of the bank statement cannot be read."
DUPLICATE = "This Bank Account already holds a bank statement with the same content."
MESSAGES = (
	ACCOUNT_MISSING,
	NOT_A_COMPANY_ACCOUNT,
	FILE_REQUIRED,
	FILE_NOT_PRIVATE,
	FILE_NOT_READABLE,
	DUPLICATE,
)

PRIVATE_FILES = "/private/files/"


class BankStatement(Document):
	# begin: auto-generated types
	# This code is auto-generated. Do not modify anything in this block.

	from typing import TYPE_CHECKING

	if TYPE_CHECKING:
		from frappe.types import DF

		bank_account: DF.Link
		company: DF.Link | None
		content_sha256: DF.Data | None
		file: DF.Attach
		file_name: DF.Data | None
		source_path: DF.Data | None
		statement_number: DF.Int
		statement_year: DF.Int
		title: DF.Data | None
	# end: auto-generated types

	def validate(self):
		self.check_bank_account()
		try:
			self.statement_year = rules.statement_year(self.statement_year)
			self.statement_number = rules.statement_number(self.statement_number)
			self.source_path = rules.source_path(self.source_path)
		except rules.Refused as refused:
			frappe.throw(_(refused.message))
		self.hash_the_file()
		self.check_unique()
		self.title = rules.title(
			self.bank_account, self.statement_year, self.statement_number, self.file_name
		)

	def check_bank_account(self):
		account = frappe.db.get_value(
			"Bank Account", self.bank_account, ["is_company_account", "company"], as_dict=True
		)
		if not account:
			frappe.throw(_(ACCOUNT_MISSING), frappe.DoesNotExistError)
		if not account.is_company_account:
			frappe.throw(_(NOT_A_COMPANY_ACCOUNT))
		self.company = account.company

	def hash_the_file(self):
		"""The hash comes from the content of the file itself, never from the request."""
		if not self.file:
			frappe.throw(_(FILE_REQUIRED), frappe.MandatoryError)
		if not self.file.startswith(PRIVATE_FILES):
			frappe.throw(_(FILE_NOT_PRIVATE))
		if not (self.is_new() or self.has_value_changed("file")) and self.content_sha256:
			return
		record = self.readable_file()
		try:
			content = record.get_content()
		except OSError:
			frappe.throw(_(FILE_NOT_READABLE))
		if isinstance(content, str):
			content = content.encode()
		self.content_sha256 = rules.sha256(content)
		self.file_name = self.file_name or record.file_name

	def readable_file(self):
		"""The File that holds the url: the one the session user uploaded or one they may read."""
		records = frappe.get_all(
			"File",
			filters={"file_url": self.file, "is_private": 1, "is_folder": 0},
			fields=["name", "owner", "attached_to_doctype"],
			order_by="creation desc",
		)
		user = frappe.session.user
		own = [record for record in records if record.owner == user and not record.attached_to_doctype]
		for record in own or records:
			document = frappe.get_doc("File", record.name)
			if record in own or document.has_permission("read"):
				return document
		frappe.throw(_(FILE_NOT_READABLE), frappe.PermissionError)

	def check_unique(self):
		"""The unique index on (bank_account, content_sha256) decides a race; this names the cause before it."""
		if frappe.db.exists(
			"Bank Statement",
			{
				"bank_account": self.bank_account,
				"content_sha256": self.content_sha256,
				"name": ["!=", self.name or ""],
			},
		):
			frappe.throw(_(DUPLICATE), frappe.UniqueValidationError)

	def on_update(self):
		self.attach_the_file()

	def attach_the_file(self):
		"""The file belongs to this document and its field file, so whoever may read the statement may read the file,
		and deleting the statement deletes it."""
		attached = {
			"attached_to_doctype": self.doctype,
			"attached_to_name": self.name,
			"attached_to_field": "file",
		}
		if frappe.db.exists("File", {"file_url": self.file, **attached}):
			return
		unattached = frappe.db.get_value(
			"File",
			{
				"file_url": self.file,
				"attached_to_doctype": ["is", "not set"],
				"owner": frappe.session.user,
				"is_folder": 0,
			},
		)
		if unattached:
			frappe.db.set_value("File", unattached, {**attached, "is_private": 1})
			return
		self.readable_file().create_attachment_copy(
			self.doctype, self.name, attached_to_field="file", ignore_permissions=True
		)


def on_doctype_update():
	frappe.db.add_unique(
		"Bank Statement", ["bank_account", "content_sha256"], constraint_name="unique_bank_account_content"
	)
