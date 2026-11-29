"""The API of the app over HTTP, as the connector calls it: every answer and every error of the contract, with the
status code Frappe sends."""

import os
from unittest import mock

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils.file_manager import get_file_path

from bankbote import __version__, rules
from bankbote.bank_transaction_fields import VALUE_FIELDS
from bankbote.tests import helpers
from bankbote.tests.helpers import DELIVER, deliver, delivery, make_pdf, parallel, raw_delivery, request

PING = "/api/method/bankbote.api.ping"
PDF_HEADER = b"%PDF-1.4"


class ApiTest(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.accounts = helpers.make_data()
		cls.service = helpers.api_token(helpers.SERVICE)
		cls.service_north = helpers.api_token(helpers.SERVICE_NORTH_ONLY)
		cls.reader = helpers.api_token(helpers.READER)

	def assert_refused(self, response, status: int, message: str | None = None):
		self.assertEqual(response.status, status, response.text)
		if message:
			self.assertIn(message, response.text)
		for secret in (
			helpers.NORTH_IBAN,
			helpers.SOUTH_IBAN,
			helpers.SUPPLIER_IBAN,
			"0000000101",
			"0000000202",
		):
			self.assertNotIn(secret, response.text)
		self.assertEqual(response.json.get("message"), None)

	def statements(self, content: bytes) -> list[dict]:
		return frappe.get_all(
			"Bank Statement",
			filters={"content_sha256": rules.sha256(content)},
			fields=["name", "bank_account", "company", "file", "file_name", "source_path", "title"],
		)

	def files(self, content: bytes) -> list[dict]:
		return frappe.get_all(
			"File",
			filters={"content_hash": frappe.utils.file_manager.get_content_hash(content)},
			fields=[
				"name",
				"file_url",
				"is_private",
				"attached_to_doctype",
				"attached_to_name",
				"attached_to_field",
			],
		)

	def assert_types(self, answer: dict):
		"""The JSON types the connector checks strictly."""
		self.assertIsInstance(answer["name"], str)
		self.assertTrue(answer["name"])
		self.assertIs(type(answer["created"]), bool)
		self.assertIsInstance(answer["bank_account"], str)
		self.assertRegex(answer["content_sha256"], r"\A[0-9a-f]{64}\Z")
		self.assertTrue(answer["file_url"].startswith("/private/files/"))
		self.assertIs(type(answer["is_private"]), int)
		self.assertEqual(answer["is_private"], 1)

	# ping

	def test_ping_names_the_app_its_version_and_the_api(self):
		response = request("GET", PING, self.service)
		self.assertEqual(response.status, 200, response.text)
		self.assertEqual(
			response.message,
			{
				"app": "bankbote",
				"version": __version__,
				"api": 1,
				"bank_transaction_fields": list(VALUE_FIELDS),
			},
		)
		self.assertIs(type(response.message["api"]), int)

	def test_ping_answers_any_user_but_no_guest_and_only_get(self):
		self.assertEqual(request("GET", PING, self.reader).status, 200)
		self.assertEqual(request("GET", PING).status, 403)
		self.assertEqual(request("POST", PING, self.service).status, 403)

	# delivering

	def test_delivers_a_statement_as_a_private_file_attached_to_its_field(self):
		content = make_pdf()
		response = deliver(
			self.service,
			self.accounts.north,
			content,
			source_path="2026/2026-010.pdf",
			statement_year="2026",
			statement_number="010",
		)
		self.assertEqual(response.status, 200, response.text)
		answer = response.message
		(statement,) = self.statements(content)
		self.assertEqual(
			answer,
			{
				"name": statement.name,
				"created": True,
				"bank_account": self.accounts.north,
				"content_sha256": rules.sha256(content),
				"file_url": statement.file,
				"is_private": 1,
			},
		)
		self.assertTrue(statement.file.startswith("/private/files/"))
		self.assert_types(answer)
		self.assertEqual(statement.company, helpers.NORTH)
		self.assertEqual((statement.file_name, statement.source_path), ("2026-010.pdf", "2026/2026-010.pdf"))
		self.assertEqual(statement.title, f"{self.accounts.north} 2026/10")
		(file,) = self.files(content)
		self.assertEqual(
			(file.is_private, file.attached_to_doctype, file.attached_to_name, file.attached_to_field),
			(1, "Bank Statement", statement.name, "file"),
		)
		with open(get_file_path(file.file_url), "rb") as stored:
			self.assertEqual(stored.read(), content)

	def test_year_number_and_source_path_are_optional(self):
		content = make_pdf()
		response = deliver(self.service, self.accounts.north, content, file_name="Auszug.pdf")
		self.assertEqual(response.status, 200, response.text)
		(statement,) = frappe.get_all(
			"Bank Statement",
			filters={"name": response.message["name"]},
			fields=["statement_year", "statement_number", "source_path", "title"],
		)
		self.assertEqual(
			(statement.statement_year, statement.statement_number, statement.source_path or ""), (0, 0, "")
		)
		self.assertEqual(statement.title, f"{self.accounts.north} Auszug.pdf")

	def test_a_second_delivery_of_the_same_content_writes_nothing_and_returns_the_first(self):
		content = make_pdf()
		first = deliver(self.service, self.accounts.north, content).message
		again = deliver(self.service, self.accounts.north, content, file_name="renamed.pdf")
		self.assertEqual(again.status, 200, again.text)
		self.assertEqual(again.message, {**first, "created": False})
		self.assert_types(again.message)
		self.assertIs(again.message["created"], False)
		self.assertEqual(len(self.statements(content)), 1)
		self.assertEqual(len(self.files(content)), 1)

	def test_year_and_number_may_repeat_for_other_contents(self):
		"""Year and number are information only: two statements of one account may carry the same."""
		first = deliver(
			self.service, self.accounts.north, make_pdf(), statement_year="2026", statement_number="5"
		)
		second = deliver(
			self.service, self.accounts.north, make_pdf(), statement_year="2026", statement_number="5"
		)
		self.assertEqual((first.status, second.status), (200, 200), first.text + second.text)
		self.assertNotEqual(first.message["name"], second.message["name"])
		self.assertTrue(first.message["created"] and second.message["created"])

	def test_takes_a_name_that_is_not_plain_ascii_from_filename_star(self):
		"""The connector sends such a name in filename* (RFC 5987) and an ASCII fallback in filename."""
		content = make_pdf()
		disposition = (
			'form-data; name="file"; filename="Kontoauszug Marz.pdf"; '
			"filename*=UTF-8''Kontoauszug%20M%C3%A4rz.pdf"
		)
		response = request(
			"POST", DELIVER, self.service, **raw_delivery(self.accounts.north, content, disposition)
		)
		self.assertEqual(response.status, 200, response.text)
		self.assert_types(response.message)
		self.assertEqual(
			frappe.db.get_value("Bank Statement", response.message["name"], "file_name"),
			"Kontoauszug März.pdf",
		)

	def test_takes_a_plain_utf8_name_from_filename(self):
		content = make_pdf()
		disposition = 'form-data; name="file"; filename="Kontoauszug März.pdf"'
		response = request(
			"POST", DELIVER, self.service, **raw_delivery(self.accounts.north, content, disposition)
		)
		self.assertEqual(response.status, 200, response.text)
		self.assertEqual(
			frappe.db.get_value("Bank Statement", response.message["name"], "file_name"),
			"Kontoauszug März.pdf",
		)

	def test_the_same_content_for_another_account_is_a_statement_of_its_own(self):
		content = make_pdf()
		north = deliver(self.service, self.accounts.north, content).message
		south = deliver(self.service, self.accounts.south, content).message
		self.assertTrue(north["created"] and south["created"])
		self.assertNotEqual(north["name"], south["name"])
		self.assertEqual(
			sorted(row.bank_account for row in self.statements(content)),
			sorted([self.accounts.north, self.accounts.south]),
		)

	def test_two_requests_at_the_same_time_store_one_statement_and_both_get_it(self):
		content = make_pdf()
		first, second = parallel(
			("POST", DELIVER, self.service, delivery(self.accounts.north, content)),
			("POST", DELIVER, self.service, delivery(self.accounts.north, content)),
		)
		self.assertEqual((first.status, second.status), (200, 200), first.text + second.text)
		self.assertEqual(sorted([first.message["created"], second.message["created"]]), [False, True])
		self.assertEqual(first.message["name"], second.message["name"])
		self.assertEqual(len(self.statements(content)), 1)
		(file,) = self.files(content)
		self.assertTrue(os.path.exists(get_file_path(file.file_url)))

	def test_the_unique_index_decides_when_both_requests_passed_the_checks(self):
		"""The second request does not see the first before it inserts; the index refuses it and it answers with
		the first, and its own file is gone with its transaction."""
		content = make_pdf()
		first = deliver(self.service, self.accounts.north, content).message
		with (
			mock.patch("bankbote.api._existing", side_effect=[None, first["name"]]),
			mock.patch(
				"bankbote.bankbote.doctype.bank_statement.bank_statement.BankStatement.check_unique",
				autospec=True,
			),
		):
			again = deliver(self.service, self.accounts.north, content, file_name="race.pdf")
		self.assertEqual(again.status, 200, again.text)
		self.assertEqual(again.message, {**first, "created": False})
		self.assertEqual(len(self.statements(content)), 1)
		self.assertEqual(len(self.files(content)), 1)
		self.assertNotIn("must be unique", again.text)

	def test_a_failure_after_the_file_was_written_leaves_neither_document_nor_file(self):
		content = make_pdf()
		name = f"rollback-{rules.sha256(content)[:12]}.pdf"
		with mock.patch(
			"bankbote.bankbote.doctype.bank_statement.bank_statement.BankStatement.on_update",
			autospec=True,
			side_effect=frappe.ValidationError("failing after the file was written"),
		):
			response = deliver(self.service, self.accounts.north, content, file_name=name)
		self.assertEqual(response.status, 417, response.text)
		self.assertEqual(self.statements(content), [])
		self.assertEqual(self.files(content), [])
		self.assertFalse(os.path.exists(get_file_path(f"/private/files/{name}")))

	# errors

	def test_a_guest_may_not_deliver(self):
		self.assert_refused(deliver(None, self.accounts.north, make_pdf()), 403)

	def test_only_post_delivers(self):
		self.assertEqual(request("GET", DELIVER, self.service).status, 403)

	def test_a_user_who_may_read_the_account_but_lacks_the_role_may_not_deliver(self):
		content = make_pdf()
		self.assert_refused(deliver(self.reader, self.accounts.north, content), 403, "You may not deliver")
		self.assertEqual(self.files(content), [])

	def test_an_unknown_bank_account_is_404(self):
		self.assert_refused(
			deliver(self.service, "Giro Unbekannt - Bankbote Testbank", make_pdf()), 404, "does not exist"
		)

	def test_a_missing_bank_account_is_417(self):
		self.assert_refused(deliver(self.service, None, make_pdf()), 417, "part bank_account")

	def test_a_bank_account_the_user_may_not_read_is_403(self):
		content = make_pdf()
		self.assert_refused(deliver(self.service_north, self.accounts.south, content), 403, "may not read")
		self.assertEqual(self.files(content), [])
		self.assertEqual(deliver(self.service_north, self.accounts.north, content).status, 200)

	def test_a_bank_account_that_is_no_company_account_is_417(self):
		content = make_pdf()
		self.assert_refused(
			deliver(self.service, self.accounts.supplier, content), 417, "not a company account"
		)
		self.assertEqual(self.files(content), [])

	def test_a_missing_and_an_empty_file_are_417(self):
		self.assert_refused(deliver(self.service, self.accounts.north, None), 417, "No file was sent")
		self.assert_refused(deliver(self.service, self.accounts.north, b""), 417, "The file is empty")

	def test_an_invalid_year_or_number_is_417(self):
		for parts in (
			{"statement_year": "26"},
			{"statement_year": "abc"},
			{"statement_year": "0"},
			{"statement_number": "-1"},
			{"statement_number": "0"},
			{"statement_number": "1000000000"},
		):
			with self.subTest(parts=parts):
				self.assert_refused(deliver(self.service, self.accounts.north, make_pdf(), **parts), 417)

	def test_a_file_name_with_a_path_is_417(self):
		for name in ("2026/2026-010.pdf", "../2026-010.pdf"):
			with self.subTest(name=name):
				content = make_pdf()
				self.assert_refused(
					deliver(self.service, self.accounts.north, content, file_name=name), 417, "plain name"
				)
				self.assertEqual(self.files(content), [])

	def test_a_file_name_with_backslashes_is_417(self):
		"""In a quoted filename the parser reads a backslash as an escape; in filename* it arrives as it is."""
		content = make_pdf()
		disposition = 'form-data; name="file"; filename="x.pdf"; filename*=UTF-8\'\'..%5C..%5C2026-010.pdf'
		self.assert_refused(
			request("POST", DELIVER, self.service, **raw_delivery(self.accounts.north, content, disposition)),
			417,
			"plain name",
		)
		self.assertEqual(self.files(content), [])

	def test_a_source_path_outside_the_folder_is_417(self):
		self.assert_refused(
			deliver(self.service, self.accounts.north, make_pdf(), source_path="../2026/a.pdf"),
			417,
			"source_path",
		)

	def test_a_file_that_is_no_pdf_is_417_without_its_content(self):
		content = b"not a pdf but secret text " + os.urandom(8).hex().encode()
		response = deliver(self.service, self.accounts.north, content, file_name="2026-010.pdf")
		self.assert_refused(response, 417, "not a readable PDF")
		self.assertNotIn("secret text", response.text)
		self.assertEqual(self.files(content), [])

	def test_a_pdf_with_javascript_is_417(self):
		content = make_pdf().replace(
			b"<< /Type /Catalog /Pages 2 0 R >>",
			b"<< /Type /Catalog /Pages 2 0 R /OpenAction << /S /JavaScript /JS (app.alert(1)) >> >>",
		)
		self.assert_refused(deliver(self.service, self.accounts.north, content), 417, "unsafe content")

	def test_a_file_above_the_size_limit_of_the_site_is_417(self):
		content = make_pdf("x" * (1024 * 1024 + 1))
		with helpers.system_settings(max_file_size=1):
			response = deliver(self.service, self.accounts.north, content)
		self.assert_refused(response, 417, "maximum allowed size")
		self.assertEqual(self.files(content), [])

	def test_a_request_above_the_limit_of_every_request_is_413(self):
		"""Frappe reads no request body above max_file_size of the site config, by default 25 MB, whatever the
		System Settings say (frappe/app.py, init_request)."""
		content = PDF_HEADER + b"0" * (25 * 1024 * 1024)
		self.assertEqual(deliver(self.service, self.accounts.north, content).status, 413)

	def test_a_file_type_the_site_does_not_allow_is_417(self):
		with helpers.system_settings(allowed_file_extensions="PNG"):
			response = deliver(self.service, self.accounts.north, make_pdf())
		self.assert_refused(response, 417, "not allowed")

	def test_no_error_is_logged_with_a_value_of_the_request(self):
		before = frappe.db.count("Error Log")
		deliver(self.service, self.accounts.supplier, make_pdf())
		deliver(self.service, self.accounts.north, b"not a pdf at all")
		deliver(self.service, self.accounts.north, make_pdf(), file_name="a/b.pdf")
		self.assertEqual(frappe.db.count("Error Log"), before)
