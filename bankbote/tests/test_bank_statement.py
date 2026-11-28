"""The DocType Bank Statement on a site: who sees and may do what, the hash and the file of a statement made by hand,
and the unique index."""

import io
import json
import os
from urllib.parse import quote

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils.file_manager import get_file_path

from bankbote import rules
from bankbote.tests import helpers
from bankbote.tests.helpers import deliver, make_pdf, request

RESOURCE = "/api/resource/Bank Statement"


def resource(name: str = "") -> str:
	return f"{RESOURCE}/{quote(name)}" if name else RESOURCE


class BankStatementTest(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.accounts = helpers.make_data()
		cls.service = helpers.api_token(helpers.SERVICE)
		cls.reader = helpers.api_token(helpers.READER)
		cls.reader_north = helpers.api_token(helpers.READER_NORTH_ONLY)
		cls.manager = helpers.api_token(helpers.MANAGER)

	def delivered(self, bank_account: str) -> dict:
		response = deliver(self.service, bank_account, make_pdf())
		self.assertEqual(response.status, 200, response.text)
		return response.message

	def listed(self, token: str, bank_account: str) -> set[str]:
		response = request(
			"GET",
			RESOURCE,
			token,
			query_string={
				"filters": json.dumps([["bank_account", "=", bank_account]]),
				"limit_page_length": 0,
			},
		)
		self.assertEqual(response.status, 200, response.text)
		return {row["name"] for row in response.json["data"]}

	def test_an_accounts_user_reads_the_statement_and_its_file(self):
		statement = self.delivered(self.accounts.north)
		self.assertIn(statement["name"], self.listed(self.reader, self.accounts.north))
		document = request("GET", resource(statement["name"]), self.reader)
		self.assertEqual(document.status, 200, document.text)
		self.assertEqual(document.json["data"]["content_sha256"], statement["content_sha256"])
		download = request("GET", statement["file_url"], self.reader)
		self.assertEqual(download.status, 200)
		self.assertTrue(download.text.startswith("%PDF"))

	def test_an_accounts_user_may_not_create_change_or_delete_one(self):
		statement = self.delivered(self.accounts.north)
		self.assertEqual(
			request("PUT", resource(statement["name"]), self.reader, json={"title": "x"}).status, 403
		)
		self.assertEqual(request("DELETE", resource(statement["name"]), self.reader).status, 403)
		created = request(
			"POST",
			RESOURCE,
			self.reader,
			json={"bank_account": self.accounts.north, "file": statement["file_url"]},
		)
		self.assertEqual(created.status, 403)

	def test_a_user_permission_on_the_company_restricts_the_list_the_document_and_the_file(self):
		north = self.delivered(self.accounts.north)
		south = self.delivered(self.accounts.south)
		self.assertIn(north["name"], self.listed(self.reader_north, self.accounts.north))
		self.assertEqual(self.listed(self.reader_north, self.accounts.south), set())
		self.assertEqual(request("GET", resource(south["name"]), self.reader_north).status, 403)
		self.assertEqual(request("GET", south["file_url"], self.reader_north).status, 403)
		self.assertEqual(request("GET", north["file_url"], self.reader_north).status, 200)

	def test_nobody_may_change_a_statement_not_even_the_service(self):
		statement = self.delivered(self.accounts.north)
		for token in (self.service, self.manager):
			with self.subTest(token=token[:12]):
				self.assertEqual(
					request("PUT", resource(statement["name"]), token, json={"statement_year": 2025}).status,
					403,
				)

	def test_deleting_a_statement_deletes_its_file(self):
		statement = self.delivered(self.accounts.north)
		path = get_file_path(statement["file_url"])
		self.assertTrue(os.path.exists(path))
		self.assertEqual(request("DELETE", resource(statement["name"]), self.service).status, 403)
		self.assertIn(request("DELETE", resource(statement["name"]), self.manager).status, (200, 202))
		self.assertFalse(frappe.db.exists("Bank Statement", statement["name"]))
		self.assertFalse(frappe.db.exists("File", {"file_url": statement["file_url"]}))
		self.assertFalse(os.path.exists(path))

	def test_the_same_content_for_two_accounts_survives_deleting_one_of_them(self):
		"""Frappe keeps equal content once on disk: the second File reuses the file of the first
		(File.save_file, frappe/core/doctype/file/file.py). Deleting a File removes the file on disk only when no
		other File has the same content_hash (File._delete_file_on_disk, frappe/core/doctype/file/file.py line 696
		in Frappe version-16 at 8b19f8c), so the statement of the other account keeps its file."""
		content = make_pdf()
		north = deliver(self.service, self.accounts.north, content).message
		south = deliver(self.service, self.accounts.south, content).message
		self.assertIs(north["created"], True)
		self.assertIs(south["created"], True)
		self.assertNotEqual(north["name"], south["name"])
		files = {
			row.attached_to_name: row
			for row in frappe.get_all(
				"File",
				filters={
					"attached_to_doctype": "Bank Statement",
					"attached_to_name": ["in", [north["name"], south["name"]]],
				},
				fields=["name", "attached_to_name", "file_url"],
			)
		}
		self.assertEqual(sorted(files), sorted([north["name"], south["name"]]))
		self.assertNotEqual(files[north["name"]].name, files[south["name"]].name)
		self.assertEqual(
			get_file_path(files[north["name"]].file_url), get_file_path(files[south["name"]].file_url)
		)

		self.assertIn(request("DELETE", resource(south["name"]), self.manager).status, (200, 202))
		self.assertFalse(frappe.db.exists("Bank Statement", south["name"]))
		self.assertFalse(frappe.db.exists("File", files[south["name"]].name))
		self.assertTrue(frappe.db.exists("File", files[north["name"]].name))
		with open(get_file_path(north["file_url"]), "rb") as stored:
			self.assertEqual(stored.read(), content)
		download = request("GET", north["file_url"], self.reader)
		self.assertEqual(download.status, 200)
		self.assertEqual(download.text.encode(), content)

		again = deliver(self.service, self.accounts.south, content)
		self.assertEqual(again.status, 200, again.text)
		self.assertIs(again.message["created"], True)
		self.assertNotEqual(again.message["name"], south["name"])
		self.assertEqual(again.message["content_sha256"], north["content_sha256"])
		self.assertEqual(request("GET", again.message["file_url"], self.reader).text.encode(), content)

	def test_a_statement_made_by_hand_gets_the_hash_of_its_file_and_the_file_attached(self):
		"""Through the REST API, as a person with the right to create one would: the file first, then the
		document that names it; the hash in the request does not count."""
		content = make_pdf()
		upload = request(
			"POST",
			"/api/method/upload_file",
			self.service,
			data={"is_private": "1", "file": (io.BytesIO(content), "by-hand.pdf")},
		)
		self.assertEqual(upload.status, 200, upload.text)
		file_url = upload.message["file_url"]
		created = request(
			"POST",
			RESOURCE,
			self.service,
			json={"bank_account": self.accounts.north, "file": file_url, "content_sha256": "0" * 64},
		)
		self.assertEqual(created.status, 200, created.text)
		self.assertEqual(created.json["data"]["content_sha256"], rules.sha256(content))
		self.assertEqual(created.json["data"]["file_name"], "by-hand.pdf")
		self.assertEqual(
			frappe.db.get_value(
				"File",
				{"file_url": file_url},
				["attached_to_doctype", "attached_to_name", "attached_to_field", "is_private"],
			),
			("Bank Statement", created.json["data"]["name"], "file", 1),
		)

	def test_a_statement_by_hand_refuses_a_public_file_and_a_file_of_someone_else(self):
		public = request(
			"POST",
			"/api/method/upload_file",
			self.service,
			data={"is_private": "0", "file": (io.BytesIO(make_pdf()), "public.pdf")},
		)
		self.assertEqual(public.status, 200, public.text)
		refused = request(
			"POST",
			RESOURCE,
			self.service,
			json={"bank_account": self.accounts.north, "file": public.message["file_url"]},
		)
		self.assertEqual(refused.status, 417, refused.text)
		self.assertIn("must be private", refused.text)

		foreign = frappe.get_doc(
			{"doctype": "File", "file_name": "foreign.pdf", "is_private": 1, "content": make_pdf()}
		).insert(ignore_permissions=True)
		refused = request(
			"POST",
			RESOURCE,
			self.service,
			json={"bank_account": self.accounts.north, "file": foreign.file_url},
		)
		self.assertEqual(refused.status, 403, refused.text)

	def test_the_controller_refuses_an_account_that_is_no_company_account(self):
		statement = frappe.get_doc(
			{
				"doctype": "Bank Statement",
				"bank_account": self.accounts.supplier,
				"file": "/private/files/x.pdf",
			}
		)
		with self.assertRaises(frappe.ValidationError):
			statement.insert(ignore_permissions=True)

	def test_the_unique_index_refuses_a_second_statement_of_the_same_content_for_the_account(self):
		statement = self.delivered(self.accounts.north)
		copy = frappe.copy_doc(frappe.get_doc("Bank Statement", statement["name"]))
		copy.name = "BST-COPY"
		with self.assertRaises(frappe.UniqueValidationError):
			copy.db_insert()
		frappe.db.rollback()
		index = frappe.db.sql(
			"show index from `tabBank Statement` where Key_name = 'unique_bank_account_content'", as_dict=True
		)
		self.assertEqual(
			[(row.Column_name, row.Non_unique) for row in index], [("bank_account", 0), ("content_sha256", 0)]
		)

	def test_the_company_comes_from_the_bank_account(self):
		statement = self.delivered(self.accounts.south)
		self.assertEqual(frappe.db.get_value("Bank Statement", statement["name"], "company"), helpers.SOUTH)

	def test_the_title_names_account_year_and_number(self):
		response = deliver(
			self.service, self.accounts.south, make_pdf(), statement_year=2026, statement_number=3
		)
		self.assertEqual(
			frappe.db.get_value("Bank Statement", response.message["name"], "title"),
			f"{self.accounts.south} 2026/3",
		)
