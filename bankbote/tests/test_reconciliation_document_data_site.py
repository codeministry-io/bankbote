"""The data of the documents of a detail in a site: an e-invoice among the files of a document, a provider under
the hook `bankbote_document_data_providers`, and the posted document, in this order of precedence, with a bounded
number of queries and a page that never breaks on a file or a provider that fails."""

import json
from unittest import mock

import frappe
from frappe.core.doctype.file.file import File

from bankbote.reconciliation import document_data as dd
from bankbote.reconciliation import document_sources
from bankbote.tests import document_data_fake_provider as fake
from bankbote.tests import einvoice_samples as samples
from bankbote.tests import reconciliation_data as data
from bankbote.tests import reconciliation_site as s
from bankbote.tests.test_reconciliation_reading import ReadingCase


def attach(doctype: str, name: str, file_name: str, content: bytes) -> str:
	return (
		frappe.get_doc(
			{
				"doctype": "File",
				"file_name": file_name,
				"attached_to_doctype": doctype,
				"attached_to_name": name,
				"is_private": 1,
				"content": content,
			}
		)
		.insert(ignore_permissions=True)
		.name
	)


def candidate(detail: dict, name: str) -> dict:
	return next(item for item in detail["candidates"] if item["name"] == name)


class DocumentDataCase(ReadingCase):
	def setUp(self):
		super().setUp()
		for provider in (fake.PROVIDER, fake.SECOND):
			provider.reset()
		frappe.local.message_log = []
		frappe.local.cache.pop(document_sources.CACHE, None)

	def hook(self, *entries: str):
		return self.patch_hooks({dd.HOOK: list(entries)})

	def purchase(self, amount: float = 1178.0, bill_no: str = "R-2027-0042") -> tuple[str, str]:
		invoice = s.purchase_invoice(amount, bill_no=bill_no)
		row = s.bank_row(self.site.giro, -amount, description=f"RE {bill_no}", iban=data.SUPPLIER_IBAN)
		return row, invoice

	def fresh(self, row: str) -> dict:
		frappe.local.cache.pop(document_sources.CACHE, None)
		return self.detail(row)


class PostedDocumentTest(DocumentDataCase):
	def test_a_purchase_invoice_without_a_file_shows_what_erpnext_holds(self):
		row, invoice = self.purchase()
		found = candidate(self.detail(row), invoice)["data"]
		self.assertEqual(found["source"], "posted_document")
		self.assertEqual((found["number"], found["currency"]), ("R-2027-0042", s.CURRENCY))
		self.assertEqual(found["seller"]["name"], s.SUPPLIER)
		self.assertEqual(found["buyer"]["name"], s.COMPANY)
		self.assertEqual((found["totals"]["gross"], found["totals"]["due"]), ("1178.00", "1178.00"))
		(line,) = found["lines"]
		self.assertEqual(
			(line["quantity"], line["unit_price"], line["line_net"]), ("1", "1178.00", "1178.00")
		)

	def test_a_sales_invoice_carries_its_own_name_as_the_number(self):
		invoice = s.sales_invoice(119.0)
		row = s.bank_row(self.site.giro, 119.0, description="Payment", iban=data.CUSTOMER_IBAN)
		found = candidate(self.detail(row), invoice)["data"]
		self.assertEqual((found["source"], found["number"]), ("posted_document", invoice))
		self.assertEqual((found["seller"]["name"], found["buyer"]["name"]), (s.COMPANY, s.CUSTOMER))

	def test_a_payment_entry_has_no_data_and_keeps_its_facts(self):
		invoice = s.sales_invoice(119.0)
		row = s.bank_row(self.site.giro, 119.0, description=f"RE {invoice}", iban=data.CUSTOMER_IBAN)
		payment = s.payment(self.site, 100.0, reference_no="P")
		self.assign(row, "Payment Entry", payment)
		(voucher,) = self.detail(row)["vouchers"]
		self.assertIsNone(voucher["data"])
		self.assertEqual(voucher["attachments"][0]["kind"], "print")

	def test_the_data_costs_the_same_number_of_queries_for_few_and_for_many_candidates(self):
		def queries(name: str) -> int:
			self.fresh(name)
			with mock.patch.object(frappe.db, "sql", wraps=frappe.db.sql) as sql:
				self.fresh(name)
			return sql.call_count

		row = s.bank_row(self.site.giro, 1190.0, description="Payment")
		s.sales_invoice(1190.0)
		few = queries(row)
		for _ in range(5):
			s.sales_invoice(1190.0)
		self.assertEqual(queries(row), few)


class EInvoiceTest(DocumentDataCase):
	def test_an_xml_attached_to_a_purchase_invoice_is_read(self):
		row, invoice = self.purchase()
		file = attach("Purchase Invoice", invoice, "invoice.xml", samples.cii())
		found = candidate(self.detail(row), invoice)["data"]
		self.assertEqual((found["source"], found["syntax"], found["container"]), ("e_invoice", "cii", "xml"))
		self.assertEqual((found["file"], found["file_name"]), (file, "invoice.xml"))
		self.assertEqual((found["number"], found["totals"]["gross"]), ("R-2027-0042", "1178.00"))
		self.assertEqual(found["differences"], [])

	def test_the_xml_inside_a_pdf_is_read_and_a_plain_pdf_beside_it_is_skipped(self):
		row, invoice = self.purchase()
		attach("Purchase Invoice", invoice, "hybrid.pdf", samples.pdf(("factur-x.xml", samples.ubl())))
		attach("Purchase Invoice", invoice, "receipt.pdf", samples.pdf())
		found = candidate(self.detail(row), invoice)["data"]
		self.assertEqual((found["source"], found["syntax"], found["container"]), ("e_invoice", "ubl", "pdf"))
		self.assertEqual(found["file_name"], "hybrid.pdf")

	def test_a_file_that_is_no_e_invoice_leaves_the_posted_document(self):
		row, invoice = self.purchase()
		attach("Purchase Invoice", invoice, "receipt.pdf", samples.pdf())
		attach("Purchase Invoice", invoice, "notes.xml", b"<notes/>")
		attach("Purchase Invoice", invoice, "broken.xml", b"<a><b></a>")
		self.assertEqual(candidate(self.detail(row), invoice)["data"]["source"], "posted_document")

	def test_where_the_posted_document_differs_the_data_says_so(self):
		row, invoice = self.purchase(amount=1179.0, bill_no="R-2027-0043")
		attach("Purchase Invoice", invoice, "invoice.xml", samples.cii())
		found = candidate(self.detail(row), invoice)["data"]
		self.assertEqual(
			found["differences"],
			[
				{"subject": "number", "posted": "R-2027-0043", "document": "R-2027-0042"},
				{"subject": "gross", "posted": "1179.00", "document": "1178.00"},
			],
		)

	def test_a_file_is_read_once_per_request_and_a_budget_bounds_the_files(self):
		row, invoice = self.purchase()
		attach("Purchase Invoice", invoice, "invoice.xml", samples.cii())
		with mock.patch.object(document_sources, "file_content", wraps=document_sources.file_content) as read:
			self.fresh(row)
		self.assertEqual(read.call_count, 1)
		with mock.patch.object(document_sources, "MAX_FILES", 0):
			self.assertEqual(candidate(self.fresh(row), invoice)["data"]["source"], "posted_document")

	def test_a_file_that_is_gone_from_the_disk_costs_the_document_only_its_data_from_it(self):
		row, invoice = self.purchase()
		attach("Purchase Invoice", invoice, "invoice.xml", samples.cii())
		with mock.patch.object(File, "get_full_path", return_value="/nonexistent/invoice.xml"):
			found = candidate(self.fresh(row), invoice)["data"]
		self.assertEqual(found["source"], "posted_document")
		self.assertEqual(frappe.local.message_log, [])

	def test_an_xml_that_declares_entities_is_not_expanded(self):
		row, invoice = self.purchase()
		attach("Purchase Invoice", invoice, "bomb.xml", b'<!DOCTYPE d [<!ENTITY e "x">]><d>&e;</d>')
		self.assertEqual(candidate(self.detail(row), invoice)["data"]["source"], "posted_document")

	def test_a_voucher_reconciled_with_the_row_has_the_data_of_its_files_first(self):
		invoice = s.sales_invoice(1190.0)
		row = s.bank_row(self.site.giro, 1190.0, description=f"RE {invoice}", iban=data.CUSTOMER_IBAN)
		payment = s.payment(self.site, 100.0, reference_no="P")
		self.assign(row, "Payment Entry", payment)
		attach("Payment Entry", payment, "remittance.xml", samples.cii("PAY-1"))
		(voucher,) = self.detail(row)["vouchers"]
		self.assertEqual((voucher["data"]["source"], voucher["data"]["number"]), ("e_invoice", "PAY-1"))


class ProviderTest(DocumentDataCase):
	def test_a_provider_gives_the_data_of_a_document_without_an_e_invoice(self):
		row, invoice = self.purchase()
		fake.PROVIDER.answers[invoice] = fake.answer()
		with self.hook(fake.ENTRY):
			found = candidate(self.detail(row), invoice)["data"]
		self.assertEqual(
			(found["source"], found["label"], found["number"]), ("provider", fake.LABEL, "SCAN-1")
		)
		self.assertEqual(found["confidence"], "Read from a scan.")
		self.assertIn(("Purchase Invoice", invoice), fake.PROVIDER.calls)

	def test_an_e_invoice_wins_over_a_provider_and_the_provider_is_not_asked(self):
		row, invoice = self.purchase()
		attach("Purchase Invoice", invoice, "invoice.xml", samples.cii())
		fake.PROVIDER.answers[invoice] = fake.answer()
		with self.hook(fake.ENTRY):
			found = candidate(self.detail(row), invoice)["data"]
		self.assertEqual(found["source"], "e_invoice")
		self.assertNotIn(("Purchase Invoice", invoice), fake.PROVIDER.calls)

	def test_a_provider_that_has_nothing_for_a_document_leaves_the_posted_document(self):
		row, invoice = self.purchase()
		with self.hook(fake.ENTRY):
			self.assertEqual(candidate(self.detail(row), invoice)["data"]["source"], "posted_document")

	def test_the_first_provider_that_has_data_wins(self):
		row, invoice = self.purchase()
		fake.SECOND.answers[invoice] = fake.answer(source="Second reader")
		with self.hook(fake.ENTRY, fake.SECOND_ENTRY):
			found = candidate(self.detail(row), invoice)["data"]
		self.assertEqual(found["label"], "Second reader")

	def test_a_provider_that_raises_is_ignored_and_logged_once_for_the_request(self):
		row, invoice = self.purchase()
		other = s.purchase_invoice(1178.0, bill_no="R-2027-0099")
		fake.PROVIDER.raises = RuntimeError("the provider failed")
		with self.hook(fake.ENTRY), mock.patch.object(frappe, "log_error") as log:
			detail = self.fresh(row)
		self.assertEqual(log.call_count, 1)
		self.assertEqual(log.call_args.kwargs["title"], document_sources.LOG_TITLE)
		self.assertEqual(
			{candidate(detail, name)["data"]["source"] for name in (invoice, other)}, {"posted_document"}
		)
		self.assertEqual(frappe.local.message_log, [])

	def test_an_answer_that_does_not_fit_is_ignored_and_logged_once(self):
		row, invoice = self.purchase()
		for wrong in ("text", {"number": "no label"}, fake.answer(totals={"gross": "12,50"}), 17):
			with self.subTest(answer=wrong):
				fake.PROVIDER.default = wrong
				with self.hook(fake.ENTRY), mock.patch.object(frappe, "log_error") as log:
					found = candidate(self.fresh(row), invoice)["data"]
				self.assertEqual((found["source"], log.call_count), ("posted_document", 1))

	def test_a_provider_that_does_not_describe_itself_is_not_asked(self):
		row, invoice = self.purchase()
		fake.PROVIDER.answers[invoice] = fake.answer()
		for description in (None, {"app": "x", "interface": 2}, RuntimeError("no describe")):
			with self.subTest(description=description):
				fake.PROVIDER.description = description
				with self.hook(fake.ENTRY), mock.patch.object(frappe, "log_error") as log:
					found = candidate(self.fresh(row), invoice)["data"]
				self.assertEqual((found["source"], log.call_count), ("posted_document", 1))
				self.assertEqual(fake.PROVIDER.calls, [])

	def test_a_hook_entry_that_cannot_be_resolved_is_ignored(self):
		row, invoice = self.purchase()
		with (
			self.hook("bankbote.tests.document_data_fake_provider.MISSING"),
			mock.patch.object(frappe, "log_error") as log,
		):
			found = candidate(self.fresh(row), invoice)["data"]
		self.assertEqual((found["source"], log.call_count), ("posted_document", 1))

	def test_a_failing_error_log_does_not_break_the_page(self):
		row, invoice = self.purchase()
		fake.PROVIDER.raises = RuntimeError("the provider failed")
		with self.hook(fake.ENTRY), mock.patch.object(frappe, "log_error", side_effect=OSError("log")):
			self.assertEqual(candidate(self.fresh(row), invoice)["data"]["source"], "posted_document")

	def test_only_the_first_documents_of_a_detail_are_asked(self):
		row, invoice = self.purchase()
		fake.PROVIDER.default = fake.answer()
		with self.hook(fake.ENTRY), mock.patch.object(document_sources, "MAX_DOCUMENTS", 0):
			found = candidate(self.fresh(row), invoice)["data"]
		self.assertEqual(found["source"], "posted_document")
		self.assertEqual(fake.PROVIDER.calls, [])

	def test_the_answer_goes_over_json(self):
		row, invoice = self.purchase()
		fake.PROVIDER.answers[invoice] = fake.answer()
		with self.hook(fake.ENTRY):
			json.dumps(self.detail(row))


class CountryNamesTest(DocumentDataCase):
	def test_a_country_code_becomes_the_name_in_the_language_of_the_person_once(self):
		row, invoice = self.purchase()
		attach("Purchase Invoice", invoice, "invoice.xml", samples.cii())
		with mock.patch.object(frappe, "get_all", wraps=frappe.get_all) as get_all:
			found = candidate(self.fresh(row), invoice)["data"]
		countries = [call for call in get_all.call_args_list if call.args and call.args[0] == "Country"]
		self.assertEqual(len(countries), 1)
		self.assertEqual(found["seller"]["country"], "DE")
		self.assertEqual(found["seller"]["country_name"], frappe._("Germany"))

	def test_a_code_the_site_does_not_know_has_no_name(self):
		self.assertEqual(document_sources.country_names({"ZZ"}), {})
		self.assertEqual(document_sources.country_names(set()), {})


# The tests of the data of a document, which the inventory of spec 001 keeps unchanged, again for a company with cash
# accounting and its VAT transfer accounts (ISC-33).


class PostedDocumentWithCashAccountingTest(s.WithCashAccounting, PostedDocumentTest):
	pass


class EInvoiceWithCashAccountingTest(s.WithCashAccounting, EInvoiceTest):
	pass


class ProviderWithCashAccountingTest(s.WithCashAccounting, ProviderTest):
	pass


class CountryNamesWithCashAccountingTest(s.WithCashAccounting, CountryNamesTest):
	pass
