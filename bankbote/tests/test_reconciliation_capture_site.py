"""Capturing a document at a bank transaction in a site: the files waiting at a row with the form pre-filled, the
preview that creates nothing, the invoice with its original and its payment booked in one step, the refusals, the
removal of a document dropped by mistake, attaching to an existing document and undoing with the invoice."""

import json
import uuid
from datetime import date

import frappe
from frappe.permissions import update_permission_property

from bankbote.reconciliation import api, document_sources
from bankbote.reconciliation import capture_names as names
from bankbote.reconciliation import capture_reading as capturing
from bankbote.tests import einvoice_samples as samples
from bankbote.tests import helpers
from bankbote.tests import reconciliation_data as data
from bankbote.tests import reconciliation_site as s
from bankbote.tests.reconciliation_site import COMPANY
from bankbote.tests.test_reconciliation_capture_bundle import text_pdf
from bankbote.tests.test_reconciliation_reading import ReadingCase

SELLER_VAT = "DE123456789"
OTHER_SUPPLIER = "Bankbote Zweitlieferant"
OTHER_SUPPLIER_IBAN = "DE92123456780000000009"
COUNTED = ("Purchase Invoice", "Payment Entry", "GL Entry", "Bank Transaction Payments", "File")


def _template(site: s.Site, title: str, account: str, rate: float) -> str:
	name = f"{title} - {s.ABBR}"
	if not frappe.db.exists("Purchase Taxes and Charges Template", name):
		frappe.get_doc(
			{
				"doctype": "Purchase Taxes and Charges Template",
				"title": title,
				"company": COMPANY,
				"taxes": [
					{
						"category": "Total",
						"add_deduct_tax": "Add",
						"charge_type": "On Net Total",
						"account_head": account,
						"description": title,
						"rate": rate,
					}
				],
			}
		).insert(ignore_permissions=True)
	return name


def xml_on(issue_days_ago: int = 20, due_in: int = 10, number: str = "R-2027-0042") -> bytes:
	"""The invented CII invoice with dates that fall in the fiscal years of the test site."""
	issue = s.day(issue_days_ago).strftime("%Y%m%d").encode()
	due = s.day(-due_in).strftime("%Y%m%d").encode()
	return samples.cii(number).replace(b"20270115", issue).replace(b"20270214", due)


class CaptureCase(ReadingCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		seven = s._account("Umsatzsteuer 7 Test", "Duties and Taxes", "Liability", "Tax")
		cls.vat19 = _template(cls.site, "Bankbote VAT 19", cls.site.tax, 19)
		cls.vat7 = _template(cls.site, "Bankbote VAT 7", seven, 7)
		frappe.db.commit()  # nosemgrep: frappe-manual-commit -- the master data the tests share

	protected = False

	def add_file(self, row: str, file_name: str, content: bytes) -> str:
		"""A file as the page uploads it: private, in the folder of the bank transaction, attached to no document,
		owned by the person who drops it."""
		folder = capturing.ensure_folder(row)
		frappe.set_user(s.ACCOUNTANT)
		try:
			file = frappe.get_doc(
				{
					"doctype": "File",
					"file_name": file_name,
					"folder": folder,
					"is_private": 1,
					"content": content,
				}
			)
			file.insert(ignore_permissions=True)
		finally:
			frappe.set_user("Administrator")
		return file.name

	def add_legacy_file(self, row: str, file_name: str, content: bytes) -> str:
		"""A file as an earlier version stored it: attached to the submitted bank transaction itself."""
		file = frappe.get_doc(
			{
				"doctype": "File",
				"file_name": file_name,
				"attached_to_doctype": "Bank Transaction",
				"attached_to_name": row,
				"is_private": 1,
				"content": content,
			}
		)
		file.insert(ignore_permissions=True)
		return file.name

	def hangs_on(self, file: str) -> tuple:
		return tuple(frappe.db.get_value("File", file, ["attached_to_doctype", "attached_to_name"]))

	def supplier_row(self, amount: float = -1178.0, **fields) -> str:
		return s.bank_row(
			self.site.giro,
			amount,
			description="R-2027-0042 Muster",
			iban=data.SUPPLIER_IBAN,
			name=s.SUPPLIER,
			days_ago=3,
			**fields,
		)

	def options(self, row: str, user: str = s.ACCOUNTANT) -> dict:
		return self.as_user(user, api.capture_options, row)

	def form_values(self, document: dict, **changes) -> dict:
		"""What the page sends back for a document: the values of its form."""
		form = document["form"]
		values = {
			"id": form["id"],
			"supplier": form["fields"]["supplier"]["value"],
			"bill_no": form["fields"]["bill_no"]["value"],
			"bill_date": form["fields"]["bill_date"]["value"],
			"due_date": form["fields"]["due_date"]["value"],
			"cost_center": form["fields"]["cost_center"]["value"],
			"tax_included": form["tax_included"],
			"expected_gross": form["expected_gross"],
			"expected_taxes": form["expected_taxes"],
			"files": [file["name"] for file in form["files"]],
			"lines": [
				{
					key: line[key]["value"]
					for key in ("description", "account", "amount", "tax_template", "item_tax_template")
				}
				for line in form["lines"]
			],
		}
		return values | changes

	def complete(self, document: dict) -> dict:
		"""The form of a document with the account chosen on every line, as the person does once."""
		values = self.form_values(document)
		for line in values["lines"]:
			line["account"] = line["account"] or self.site.rent
		return values

	def preview(self, row: str, documents: list[dict], user: str = s.ACCOUNTANT) -> dict:
		return self.as_user(user, api.capture_preview, row, json.dumps(documents))

	def capture(self, row: str, documents: list[dict], preview: dict, user: str = s.ACCOUNTANT, **changes):
		version = self.detail(row, user)["row_version"]
		values = {
			"bank_transaction": row,
			"documents": json.dumps(documents),
			"capture_digest": preview["capture_digest"],
			"row_version": version,
		} | changes
		return self.as_user(user, api.capture_post, **values)

	def counts(self) -> dict:
		return {doctype: frappe.db.count(doctype) for doctype in COUNTED}

	def take(self, doctype: str, right: str):
		update_permission_property(doctype, "Accounts User", 0, right, 0)
		frappe.clear_cache(doctype=doctype)


class OptionsTest(CaptureCase):
	def test_a_row_without_files_has_nothing_waiting(self):
		row = self.supplier_row()
		answer = self.options(row)
		self.assertEqual(
			(answer["ok"], answer["mode"], answer["kind"], answer["pending"], answer["documents"]),
			(True, "invoice", names.CAPTURE_INVOICE, None, []),
		)
		self.assertTrue(answer["can_create"])

	def test_an_e_invoice_fills_the_form_and_says_where_every_value_comes_from(self):
		frappe.db.set_value("Supplier", s.SUPPLIER, "tax_id", SELLER_VAT)
		row = self.supplier_row()
		self.add_file(row, "invoice.xml", xml_on())
		answer = self.options(row)
		self.assertEqual(answer["pending"]["template"], "1 document to capture")
		(document,) = answer["documents"]
		form = document["form"]
		self.assertEqual(
			{name: (field["value"], field["origin"]) for name, field in form["fields"].items()},
			{
				"supplier": (s.SUPPLIER, "e_invoice"),
				"bill_no": ("R-2027-0042", "e_invoice"),
				"bill_date": (str(s.day(20)), "e_invoice"),
				"posting_date": (str(s.day(20)), "e_invoice"),
				"due_date": (str(s.day(-10)), "e_invoice"),
				"cost_center": ("", ""),
			},
		)
		self.assertEqual(
			[(line["amount"]["value"], line["tax_template"]["value"]) for line in form["lines"]],
			[("900.00", self.vat19), ("100.00", self.vat7)],
		)
		self.assertEqual(
			(form["tax_included"], form["expected_gross"], form["stop"]), (False, "1178.00", None)
		)
		self.assertEqual(document["data"]["number"], "R-2027-0042")
		self.assertEqual(document["attachments"][0]["file_name"], "invoice.xml")

	def test_the_supplier_of_the_e_invoice_is_found_by_its_vat_id_when_the_row_names_none(self):
		frappe.db.set_value("Supplier", s.SUPPLIER, "tax_id", SELLER_VAT)
		row = s.bank_row(self.site.giro, -1178.0, description="Muster", days_ago=3)
		self.add_file(row, "invoice.xml", xml_on())
		(document,) = self.options(row)["documents"]
		self.assertEqual(document["form"]["fields"]["supplier"], {"value": s.SUPPLIER, "origin": "e_invoice"})

	def guessed(self, row: str) -> str:
		"""The party ERPNext's own matching wrote on the submitted row: another supplier than the evidence names."""
		other = s._party("Supplier", OTHER_SUPPLIER, OTHER_SUPPLIER_IBAN)
		frappe.db.set_value("Bank Transaction", row, {"party_type": "Supplier", "party": other})
		return other

	def test_a_party_erpnext_guessed_gives_way_to_the_owner_of_the_iban_and_the_last_invoice_follows_the_owner(
		self,
	):
		last = s.purchase_invoice(100.0, bill_no="L-2", days_ago=60)
		frappe.db.set_value("Purchase Invoice", last, "taxes_and_charges", self.vat19)
		row = self.supplier_row(-300.0)
		other = self.guessed(row)
		self.add_file(row, "scan.pdf", helpers.make_pdf())
		(document,) = self.options(row)["documents"]
		form = document["form"]
		self.assertEqual(form["fields"]["supplier"], {"value": s.SUPPLIER, "origin": "bank_account"})
		self.assertEqual(form["lines"][0]["tax_template"], {"value": self.vat19, "origin": "last_invoice"})
		self.assertEqual(
			[(note["code"], note["params"]) for note in form["notes"]],
			[(names.PARTY_OVERRULED, {"party": other, "supplier": s.SUPPLIER})],
		)

	def test_a_party_erpnext_guessed_gives_way_to_the_seller_of_the_e_invoice(self):
		frappe.db.set_value("Supplier", s.SUPPLIER, "tax_id", SELLER_VAT)
		row = s.bank_row(self.site.giro, -1178.0, description="Muster", days_ago=3)
		self.guessed(row)
		self.add_file(row, "invoice.xml", xml_on())
		(document,) = self.options(row)["documents"]
		form = document["form"]
		self.assertEqual(form["fields"]["supplier"], {"value": s.SUPPLIER, "origin": "e_invoice"})
		self.assertIn(names.PARTY_OVERRULED, [note["code"] for note in form["notes"]])

	def test_a_party_erpnext_guessed_without_other_evidence_is_pre_filled_as_its_suggestion(self):
		row = s.bank_row(self.site.giro, -300.0, description="Muster", days_ago=3)
		other = self.guessed(row)
		self.add_file(row, "scan.pdf", helpers.make_pdf())
		(document,) = self.options(row)["documents"]
		form = document["form"]
		self.assertEqual(form["fields"]["supplier"], {"value": other, "origin": "party_suggested"})
		self.assertEqual(
			[(note["code"], note["params"]) for note in form["notes"]],
			[(names.PARTY_SUGGESTED, {"party": other})],
		)

	def test_a_row_without_a_party_takes_the_supplier_named_like_the_counterparty_or_none(self):
		named = s.bank_row(self.site.giro, -300.0, description="Muster", name=s.SUPPLIER, days_ago=3)
		self.add_file(named, "scan.pdf", helpers.make_pdf())
		(document,) = self.options(named)["documents"]
		self.assertEqual(document["form"]["fields"]["supplier"], {"value": s.SUPPLIER, "origin": "row"})
		self.assertEqual(document["form"]["notes"], [])
		unknown = s.bank_row(self.site.giro, -300.0, description="Muster", days_ago=3)
		self.add_file(unknown, "scan.pdf", helpers.make_pdf())
		(document,) = self.options(unknown)["documents"]
		self.assertEqual(document["form"]["fields"]["supplier"], {"value": "", "origin": ""})

	def test_a_pdf_without_data_is_one_line_of_the_amount_of_the_row_with_the_last_invoice_filled_in(self):
		last = s.purchase_invoice(100.0, bill_no="L-1", days_ago=60)
		frappe.db.set_value("Purchase Invoice", last, "taxes_and_charges", self.vat19)
		account = frappe.db.get_value("Purchase Invoice Item", {"parent": last}, "expense_account")
		row = self.supplier_row(-300.0)
		self.add_file(row, "scan.pdf", helpers.make_pdf())
		(document,) = self.options(row)["documents"]
		form = document["form"]
		self.assertEqual(form["tax_included"], True)
		(line,) = form["lines"]
		self.assertEqual(line["amount"], {"value": "300.00", "origin": "row"})
		self.assertEqual(line["account"], {"value": account, "origin": "last_invoice"})
		self.assertEqual(line["tax_template"], {"value": self.vat19, "origin": "last_invoice"})
		self.assertEqual(form["fields"]["bill_no"], {"value": "", "origin": ""})
		self.assertIsNone(document["data"])

	def test_a_pdf_with_its_xml_beside_it_is_one_document(self):
		row = self.supplier_row()
		self.add_file(row, "invoice.pdf", text_pdf("Invoice R-2027-0042"))
		self.add_file(row, "invoice.xml", xml_on())
		answer = self.options(row)
		self.assertEqual(answer["pending"]["params"], {"count": "2"})
		(document,) = answer["documents"]
		self.assertEqual([file["part"] for file in document["files"]], ["data", "view"])

	def test_an_unreadable_xml_is_named_with_its_reason_and_attached_to_the_pdf(self):
		row = self.supplier_row()
		self.add_file(row, "invoice.pdf", helpers.make_pdf())
		self.add_file(row, "invoice.xml", b"<nothing/>")
		(document,) = self.options(row)["documents"]
		self.assertEqual([note["code"] for note in document["notes"]], [names.XML_UNREADABLE])
		self.assertEqual([file["part"] for file in document["files"]], ["document", "unreadable_xml"])

	def test_money_in_has_no_form_and_offers_to_attach(self):
		row = s.bank_row(self.site.giro, 500.0, description="Invoice", days_ago=3)
		self.add_file(row, "copy.pdf", helpers.make_pdf())
		answer = self.options(row)
		self.assertEqual((answer["mode"], answer["kind"]), ("attach_invoice", names.ATTACH_DOCUMENT))
		self.assertIsNone(answer["documents"][0]["form"])

	def test_a_document_in_another_currency_is_marked_for_the_full_form(self):
		row = self.supplier_row()
		self.add_file(row, "invoice.xml", xml_on().replace(b">EUR<", b">USD<"))
		(document,) = self.options(row)["documents"]
		self.assertEqual(document["form"]["stop"]["code"], names.FOREIGN_CURRENCY)

	def test_reading_the_options_writes_nothing(self):
		row = self.supplier_row()
		self.add_file(row, "invoice.xml", xml_on())
		before = self.counts()
		self.options(row)
		self.assertEqual(self.counts(), before)

	def test_a_person_who_may_not_read_the_row_is_refused(self):
		row = self.supplier_row()
		with self.assertRaises(frappe.PermissionError):
			self.options(row, user="Guest")

	def test_the_form_names_its_supplier_with_its_id_behind_its_name(self):
		frappe.db.set_value("Supplier", s.SUPPLIER, "supplier_name", "Bankbote Lieferant GmbH")
		row = self.supplier_row()
		self.add_file(row, "scan.pdf", helpers.make_pdf())
		(document,) = self.options(row)["documents"]
		self.assertEqual(document["form"]["fields"]["supplier"]["value"], s.SUPPLIER)
		self.assertEqual(document["form"]["supplier_label"], f"Bankbote Lieferant GmbH ({s.SUPPLIER})")


class SupplierLabelTest(CaptureCase):
	"""The name of a supplier the person puts into the form, read as the person may read the supplier."""

	def label(self, supplier: str, user: str = s.ACCOUNTANT) -> str:
		return self.as_user(user, api.supplier_label, supplier)

	def test_a_supplier_the_person_chooses_is_named_with_its_id_behind_its_name(self):
		frappe.db.set_value("Supplier", s.SUPPLIER, "supplier_name", "Bankbote Lieferant GmbH")
		self.assertEqual(self.label(s.SUPPLIER), f"Bankbote Lieferant GmbH ({s.SUPPLIER})")

	def test_a_supplier_whose_name_is_its_id_or_that_does_not_exist_is_named_by_its_id_alone(self):
		self.assertEqual(self.label(s.SUPPLIER), s.SUPPLIER)
		self.assertEqual(self.label("Bankbote Unbekannt"), "Bankbote Unbekannt")
		self.assertEqual(self.label(""), "")

	def test_a_person_who_may_not_read_suppliers_gets_the_id_alone(self):
		frappe.db.set_value("Supplier", s.SUPPLIER, "supplier_name", "Bankbote Lieferant GmbH")
		self.take("Supplier", "read")
		self.assertEqual(self.label(s.SUPPLIER), s.SUPPLIER)

	def test_a_person_without_the_workbench_is_refused(self):
		with self.assertRaises(frappe.PermissionError):
			self.label(s.SUPPLIER, user=helpers.SERVICE)


class PreviewTest(CaptureCase):
	def prepared(self, amount: float = -1178.0):
		frappe.db.set_value("Supplier", s.SUPPLIER, "tax_id", SELLER_VAT)
		row = self.supplier_row(amount)
		self.add_file(row, "invoice.xml", xml_on())
		(document,) = self.options(row)["documents"]
		return row, [self.complete(document)]

	def test_the_preview_shows_the_invoice_as_erpnext_computes_it_and_the_payment_against_it(self):
		row, documents = self.prepared()
		before = self.counts()
		answer = self.preview(row, documents)
		self.assertTrue(answer["ok"], answer)
		(invoice,) = answer["invoices"]
		self.assertEqual(
			(
				invoice["supplier"],
				invoice["bill_no"],
				invoice["net_total"],
				invoice["tax_total"],
				invoice["total"],
			),
			(s.SUPPLIER, "R-2027-0042", "1000.00", "178.00", "1178.00"),
		)
		self.assertEqual(sorted(tax["amount"] for tax in invoice["taxes"]), ["171.00", "7.00"])
		payment = answer["payment"]
		self.assertEqual(
			(payment["doctype"], payment["unallocated"], payment["balanced"]), ("Payment Entry", "0.00", True)
		)
		self.assertEqual(payment["allocations"][0]["allocated"], "1178.00")
		self.assertEqual((answer["difference"], answer["problems"]), (None, []))
		self.assertEqual(len(answer["capture_digest"]), 64)
		self.assertEqual(self.counts(), before)

	def test_the_preview_names_the_supplier_with_its_id_behind_its_name(self):
		frappe.db.set_value("Supplier", s.SUPPLIER, "supplier_name", "Bankbote Lieferant GmbH")
		row, documents = self.prepared()
		answer = self.preview(row, documents)
		self.assertTrue(answer["ok"], answer)
		label = f"Bankbote Lieferant GmbH ({s.SUPPLIER})"
		self.assertEqual(answer["invoices"][0]["supplier_label"], label)
		self.assertEqual(answer["payment"]["party_label"], label)
		self.assertIn(label, [line["party_label"] for line in answer["payment"]["lines"]])

	def test_the_same_form_gives_the_same_digest_every_time(self):
		row, documents = self.prepared()
		self.assertEqual(
			self.preview(row, documents)["capture_digest"], self.preview(row, documents)["capture_digest"]
		)

	def test_an_incomplete_form_is_refused_with_what_is_missing(self):
		row, documents = self.prepared()
		documents[0]["lines"][0]["account"] = ""
		answer = self.preview(row, documents)
		self.assertEqual((answer["ok"], answer["reason"]), (False, "form_incomplete"))
		self.assertIn("expense account", answer["message"])

	def test_the_difference_to_the_row_is_shown_with_its_sentence(self):
		row, documents = self.prepared(-1190.0)
		answer = self.preview(row, documents)
		self.assertEqual(answer["difference"]["signed"], "-12.00")
		self.assertEqual(answer["difference"]["sentence"]["code"], names.TOTAL_BELOW_ROW)
		self.assertEqual(answer["payment"]["unallocated"], "12.00")

	def test_a_total_other_than_the_documents_own_is_a_problem(self):
		row, documents = self.prepared()
		documents[0]["lines"][0]["tax_template"] = ""
		answer = self.preview(row, documents)
		self.assertTrue(answer["ok"], answer)
		self.assertEqual(
			[problem["sentence"]["code"] for problem in answer["problems"]], [names.INVOICE_TOTAL_DIFFERS]
		)

	def test_a_template_the_company_does_not_offer_is_refused(self):
		row, documents = self.prepared()
		documents[0]["lines"][0]["tax_template"] = "No such template"
		self.assertEqual(self.preview(row, documents)["reason"], "template_not_offered")

	def test_a_file_that_does_not_wait_at_the_row_is_refused(self):
		row, documents = self.prepared()
		documents[0]["files"] = ["nonexistent"]
		self.assertEqual(self.preview(row, documents)["reason"], "not_waiting")

	def test_an_invoice_number_the_supplier_already_has_is_refused_with_the_invoice(self):
		booked = s.purchase_invoice(50.0, bill_no="R-2027-0042", days_ago=30)
		row, documents = self.prepared()
		answer = self.preview(row, documents)
		self.assertEqual(answer["reason"], "supplier_invoice_exists")
		self.assertIn(booked, answer["message"])

	def test_the_refusal_of_a_booked_invoice_number_names_the_supplier_with_its_id_behind_its_name(self):
		s.purchase_invoice(50.0, bill_no="R-2027-0042", days_ago=30)
		frappe.db.set_value("Supplier", s.SUPPLIER, "supplier_name", "Bankbote Lieferant GmbH")
		row, documents = self.prepared()
		answer = self.preview(row, documents)
		self.assertEqual(answer["reason"], "supplier_invoice_exists")
		self.assertIn(f"Bankbote Lieferant GmbH ({s.SUPPLIER})", answer["message"])

	def test_a_person_without_the_right_to_write_bank_transactions_is_refused(self):
		row, documents = self.prepared()
		with self.assertRaises(frappe.PermissionError):
			self.preview(row, documents, user="Guest")


class PostTest(CaptureCase):
	def prepared(self, amount: float = -1178.0):
		frappe.db.set_value("Supplier", s.SUPPLIER, "tax_id", SELLER_VAT)
		row = self.supplier_row(amount)
		file = self.add_file(row, "invoice.xml", xml_on())
		(document,) = self.options(row)["documents"]
		documents = [self.complete(document)]
		preview = self.preview(row, documents)
		self.assertTrue(preview["ok"], preview)
		return row, file, documents, preview

	def test_one_step_makes_the_invoice_with_its_original_and_the_payment_and_reconciles_the_row(self):
		row, file, documents, preview = self.prepared()
		answer = self.capture(row, documents, preview)
		self.assertTrue(answer["ok"], answer)
		(invoice_name,) = answer["invoices"]
		invoice = frappe.get_doc("Purchase Invoice", invoice_name)
		self.assertEqual(
			(invoice.docstatus, invoice.supplier, invoice.bill_no, invoice.posting_date, invoice.bill_date),
			(1, s.SUPPLIER, "R-2027-0042", s.day(20), s.day(20)),
		)
		self.assertEqual((invoice.grand_total, invoice.outstanding_amount), (1178.0, 0.0))
		self.assertEqual(
			frappe.db.get_value("File", file, ["attached_to_doctype", "attached_to_name"]),
			("Purchase Invoice", invoice_name),
		)
		entry = frappe.get_doc("Payment Entry", answer["voucher"]["name"])
		self.assertEqual(
			[(item.reference_name, item.allocated_amount) for item in entry.references],
			[(invoice_name, 1178.0)],
		)
		self.assertEqual((entry.posting_date, entry.reference_no), (s.day(3), row))
		self.assertEqual(self.unallocated(row), 0)
		self.assertEqual(answer["row"]["row"]["state"], "reconciled")

	def unallocated(self, name: str) -> float:
		return frappe.db.get_value("Bank Transaction", name, "unallocated_amount")

	def test_a_refusal_after_the_invoice_was_made_leaves_nothing_behind(self):
		row, file, documents, preview = self.prepared()
		before = self.counts()
		answer = self.capture(row, documents, preview, capture_digest="0" * 64)
		self.assertEqual((answer["ok"], answer["reason"]), (False, "preview_changed"))
		self.assertEqual(self.counts(), before)
		self.assertEqual(self.hangs_on(file), (None, None))

	def test_a_row_that_changed_since_it_was_shown_is_refused(self):
		row, _file, documents, preview = self.prepared()
		answer = self.capture(row, documents, preview, row_version="2000-01-01 00:00:00")
		self.assertEqual(answer["reason"], "row_changed")

	def test_an_amount_that_differs_from_the_row_needs_the_explicit_decision(self):
		row, _file, documents, preview = self.prepared(-1190.0)
		before = self.counts()
		refused = self.capture(row, documents, preview)
		self.assertEqual((refused["ok"], refused["reason"]), (False, "difference_not_accepted"))
		wrong = self.capture(row, documents, preview, accept_difference="12.00")
		self.assertEqual(wrong["reason"], "difference_not_accepted")
		self.assertEqual(self.counts(), before)
		answer = self.capture(row, documents, preview, accept_difference="-12.00")
		self.assertTrue(answer["ok"], answer)
		entry = frappe.get_doc("Payment Entry", answer["voucher"]["name"])
		self.assertEqual(entry.unallocated_amount, 12.0)

	def test_a_partial_payment_leaves_the_rest_of_the_invoice_outstanding_for_the_next_row(self):
		row, _file, documents, preview = self.prepared(-500.0)
		self.assertEqual(preview["difference"]["sentence"]["code"], names.TOTAL_ABOVE_ROW)
		answer = self.capture(row, documents, preview, accept_difference=preview["difference"]["signed"])
		self.assertTrue(answer["ok"], answer)
		(invoice,) = answer["invoices"]
		self.assertEqual(frappe.db.get_value("Purchase Invoice", invoice, "outstanding_amount"), 678.0)

	def test_two_documents_on_one_row_are_two_invoices_and_one_payment(self):
		frappe.db.set_value("Supplier", s.SUPPLIER, "tax_id", SELLER_VAT)
		row = self.supplier_row(-2356.0)
		self.add_file(row, "one.xml", xml_on(number="R-2027-0042"))
		self.add_file(row, "two.xml", xml_on(number="R-2027-0043"))
		documents = [self.complete(document) for document in self.options(row)["documents"]]
		self.assertEqual(len(documents), 2)
		preview = self.preview(row, documents)
		self.assertTrue(preview["ok"], preview)
		self.assertEqual(len(preview["invoices"]), 2)
		answer = self.capture(row, documents, preview)
		self.assertTrue(answer["ok"], answer)
		self.assertEqual(len(answer["invoices"]), 2)
		entry = frappe.get_doc("Payment Entry", answer["voucher"]["name"])
		self.assertEqual(sorted(item.reference_name for item in entry.references), sorted(answer["invoices"]))

	def test_an_invoice_typed_by_hand_with_tax_in_the_amount_totals_the_amount_of_the_row(self):
		row = self.supplier_row(-119.0)
		self.add_file(row, "scan.pdf", helpers.make_pdf())
		(document,) = self.options(row)["documents"]
		values = self.complete(document) | {"bill_no": "H-1", "bill_date": str(s.day(10))}
		values["lines"][0]["tax_template"] = self.vat19
		preview = self.preview(row, [values])
		self.assertTrue(preview["ok"], preview)
		self.assertEqual(
			(preview["invoices"][0]["total"], preview["invoices"][0]["tax_total"]), ("119.00", "19.00")
		)
		answer = self.capture(row, [values], preview)
		self.assertTrue(answer["ok"], answer)

	def test_a_person_without_the_right_to_submit_purchase_invoices_creates_nothing(self):
		row, _file, documents, preview = self.prepared()
		self.take("Purchase Invoice", "submit")
		before = self.counts()
		with self.assertRaises(frappe.PermissionError):
			self.capture(row, documents, preview)
		self.assertEqual(self.counts(), before)


class UndoTest(CaptureCase):
	def booked(self):
		frappe.db.set_value("Supplier", s.SUPPLIER, "tax_id", SELLER_VAT)
		row = self.supplier_row()
		file = self.add_file(row, "invoice.xml", xml_on())
		(document,) = self.options(row)["documents"]
		documents = [self.complete(document)]
		preview = self.preview(row, documents)
		self.assertTrue(preview["ok"], preview)
		answer = self.capture(row, documents, preview)
		self.assertTrue(answer["ok"], answer)
		return row, file, answer

	def test_undo_offers_the_invoice_the_capture_made_and_cancels_both_on_request(self):
		row, file, answer = self.booked()
		entry = answer["voucher"]["name"]
		options = self.as_user(s.ACCOUNTANT, api.undo_options, row, "Payment Entry", entry)
		self.assertEqual(
			options["invoices"], [{"doctype": "Purchase Invoice", "name": answer["invoices"][0]}]
		)
		done = self.as_user(
			s.ACCOUNTANT, api.undo, row, "Payment Entry", entry, "cancel", "Wrong document", cancel_invoices=1
		)
		self.assertTrue(done["ok"], done)
		self.assertEqual(frappe.db.get_value("Payment Entry", entry, "docstatus"), 2)
		self.assertEqual(frappe.db.get_value("Purchase Invoice", answer["invoices"][0], "docstatus"), 2)
		self.assertEqual(frappe.db.get_value("File", file, "attached_to_name"), answer["invoices"][0])

	def test_after_an_undo_that_cancels_the_invoice_the_same_document_is_dropped_and_captured_again(self):
		row, file, answer = self.booked()
		cancelled = answer["invoices"][0]
		done = self.as_user(
			s.ACCOUNTANT,
			api.undo,
			row,
			"Payment Entry",
			answer["voucher"]["name"],
			"cancel",
			"Wrong account",
			cancel_invoices=1,
		)
		self.assertTrue(done["ok"], done)
		again = self.add_file(row, "invoice.xml", xml_on())
		dropped = self.as_user(s.ACCOUNTANT, api.drop_file, row, json.dumps([again]))
		self.assertEqual((dropped["refused"], len(dropped["documents"])), ([], 1))
		documents = [self.complete(dropped["documents"][0])]
		preview = self.preview(row, documents)
		self.assertTrue(preview["ok"], preview)
		booked = self.capture(row, documents, preview)
		self.assertTrue(booked["ok"], booked)
		self.assertEqual(frappe.db.get_value("File", again, "attached_to_name"), booked["invoices"][0])
		self.assertEqual(frappe.db.get_value("File", file, "attached_to_name"), cancelled)

	def test_without_the_request_the_invoice_stays(self):
		row, _file, answer = self.booked()
		entry = answer["voucher"]["name"]
		done = self.as_user(s.ACCOUNTANT, api.undo, row, "Payment Entry", entry, "cancel", "Wrong amount")
		self.assertTrue(done["ok"], done)
		self.assertEqual(frappe.db.get_value("Purchase Invoice", answer["invoices"][0], "docstatus"), 1)

	def test_a_payment_the_workbench_made_for_an_invoice_it_did_not_capture_offers_none(self):
		invoice = s.purchase_invoice(300.0, bill_no="4711")
		row = s.bank_row(self.site.giro, -300.0, description="4711", iban=data.SUPPLIER_IBAN)
		choice = {"invoices": [{"doctype": "Purchase Invoice", "name": invoice}]}
		preview = self.as_user(s.ACCOUNTANT, api.preview, row, "pay_invoices", json.dumps(choice))
		posted = self.as_user(
			s.ACCOUNTANT,
			api.post,
			row,
			"pay_invoices",
			json.dumps(choice),
			preview["preview_digest"],
			self.detail(row)["row_version"],
		)
		options = self.as_user(
			s.ACCOUNTANT, api.undo_options, row, "Payment Entry", posted["voucher"]["name"]
		)
		self.assertEqual(options["invoices"], [])


class FilesTest(CaptureCase):
	def test_a_file_dropped_by_mistake_is_removed_and_nothing_was_made(self):
		row = self.supplier_row()
		file = self.add_file(row, "wrong.pdf", helpers.make_pdf())
		before = self.counts()
		answer = self.as_user(s.ACCOUNTANT, api.remove_file, row, json.dumps([file]))
		self.assertEqual(answer["documents"], [])
		self.assertFalse(frappe.db.exists("File", file))
		self.assertEqual(self.counts()["Purchase Invoice"], before["Purchase Invoice"])

	def test_a_file_that_does_not_wait_at_the_row_is_not_removed(self):
		row = self.supplier_row()
		other = s.bank_row(self.site.giro, -5.0, description="Other", days_ago=3)
		file = self.add_file(other, "other.pdf", helpers.make_pdf())
		answer = self.as_user(s.ACCOUNTANT, api.remove_file, row, json.dumps([file]))
		self.assertEqual((answer["ok"], answer["reason"]), (False, "not_waiting"))
		self.assertTrue(frappe.db.exists("File", file))

	def test_dropping_registers_the_files_of_the_row(self):
		row = self.supplier_row()
		file = self.add_file(row, "invoice.pdf", helpers.make_pdf())
		answer = self.as_user(s.ACCOUNTANT, api.drop_file, row, json.dumps([file]))
		self.assertEqual((answer["refused"], len(answer["documents"])), ([], 1))

	def test_a_file_already_attached_to_an_invoice_is_refused_with_that_invoice_and_deleted_again(self):
		invoice = s.purchase_invoice(50.0, bill_no="OLD-1", days_ago=30)
		content = helpers.make_pdf()
		frappe.get_doc(
			{
				"doctype": "File",
				"file_name": "old.pdf",
				"attached_to_doctype": "Purchase Invoice",
				"attached_to_name": invoice,
				"is_private": 1,
				"content": content,
			}
		).insert(ignore_permissions=True)
		row = self.supplier_row()
		file = self.add_file(row, "again.pdf", content)
		answer = self.as_user(s.ACCOUNTANT, api.drop_file, row, json.dumps([file]))
		self.assertEqual(
			[(item["reason"], item["invoice"]) for item in answer["refused"]],
			[("already_attached", {"doctype": "Purchase Invoice", "name": invoice})],
		)
		self.assertEqual(answer["documents"], [])
		self.assertFalse(frappe.db.exists("File", file))

	def test_a_person_who_may_not_create_purchase_invoices_is_told_so_and_the_file_goes(self):
		self.take("Purchase Invoice", "create")
		row = self.supplier_row()
		file = self.add_file(row, "invoice.pdf", helpers.make_pdf())
		answer = self.as_user(s.ACCOUNTANT, api.drop_file, row, json.dumps([file]))
		self.assertEqual([item["reason"] for item in answer["refused"]], ["no_right_to_create"])
		self.assertFalse(frappe.db.exists("File", file))

	def test_a_file_attached_to_a_sales_invoice_that_money_in_pays(self):
		invoice = s.sales_invoice(500.0)
		row = s.bank_row(self.site.giro, 500.0, description=invoice, days_ago=3)
		file = self.add_file(row, "copy.pdf", helpers.make_pdf())
		answer = self.as_user(
			s.ACCOUNTANT, api.attach_document, row, json.dumps([file]), "Sales Invoice", invoice
		)
		self.assertTrue(answer["ok"], answer)
		self.assertEqual(
			frappe.db.get_value("File", file, ["attached_to_doctype", "attached_to_name"]),
			("Sales Invoice", invoice),
		)
		self.assertEqual(answer["capture"]["pending"], None)

	def test_a_file_becomes_the_evidence_of_the_voucher_that_books_the_row(self):
		payment = s.payment(self.site, 300.0, reference_no="ABC-1")
		row = s.bank_row(self.site.giro, 300.0, reference="ABC-1", days_ago=3)
		self.assign(row, "Payment Entry", payment)
		file = self.add_file(row, "evidence.pdf", helpers.make_pdf())
		self.assertEqual(self.options(row)["mode"], "voucher")
		answer = self.as_user(
			s.ACCOUNTANT, api.attach_document, row, json.dumps([file]), "Payment Entry", payment
		)
		self.assertTrue(answer["ok"], answer)
		self.assertEqual(frappe.db.get_value("File", file, "attached_to_name"), payment)

	def test_attaching_to_a_document_of_another_company_or_kind_is_refused(self):
		row = s.bank_row(self.site.giro, 500.0, description="x", days_ago=3)
		file = self.add_file(row, "copy.pdf", helpers.make_pdf())
		kind = self.as_user(s.ACCOUNTANT, api.attach_document, row, json.dumps([file]), "ToDo", "x")
		self.assertEqual(kind["reason"], "not_attachable")
		missing = self.as_user(
			s.ACCOUNTANT, api.attach_document, row, json.dumps([file]), "Sales Invoice", "ACC-SINV-0000"
		)
		self.assertEqual(missing["reason"], "target_not_found")
		self.assertEqual(self.hangs_on(file), (None, None))


class DroppedNamesTest(CaptureCase):
	"""Frappe stores a file under another name when one of its name is on disk already; a PDF and its XML dropped
	together are still one document."""

	def taken(self, file_name: str) -> None:
		"""A file of this name and of other content on disk, so that Frappe stores the next one under another name."""
		frappe.get_doc(
			{"doctype": "File", "file_name": file_name, "is_private": 1, "content": helpers.make_pdf()}
		).insert(ignore_permissions=True)

	def renamed_pair(self) -> tuple[str, str, str, str]:
		row = self.supplier_row()
		number = f"R-{uuid.uuid4().hex[:8].upper()}"
		self.taken(f"{number}.pdf")
		self.taken(f"{number}.xml")
		pdf = self.add_file(row, f"{number}.pdf", helpers.make_pdf())
		xml = self.add_file(row, f"{number}.xml", xml_on(number=number))
		self.assertNotEqual(frappe.db.get_value("File", pdf, "file_name"), f"{number}.pdf")
		self.assertNotEqual(frappe.db.get_value("File", xml, "file_name"), f"{number}.xml")
		return row, number, pdf, xml

	def test_a_scan_and_its_xml_stored_under_other_names_are_one_document_with_the_names_they_were_dropped_with(
		self,
	):
		row, number, pdf, xml = self.renamed_pair()
		frappe.db.set_value("File", pdf, "file_name", f"{number}0f1e2d.pdf")
		dropped = [{"name": pdf, "file_name": f"{number}.pdf"}, {"name": xml, "file_name": f"{number}.xml"}]
		answer = self.as_user(s.ACCOUNTANT, api.drop_file, row, json.dumps(dropped))
		(document,) = answer["documents"]
		self.assertEqual(
			[(file["file_name"], file["part"]) for file in document["files"]],
			[(f"{number}.xml", "data"), (f"{number}.pdf", "view")],
		)
		self.assertEqual([note["code"] for note in document["notes"]], [names.PAIRED_BY_NAME])
		self.assertEqual(frappe.db.get_value("File", pdf, "file_name"), f"{number}.pdf")

	def test_files_that_wait_under_the_names_frappe_gave_them_are_paired_by_the_names_they_were_dropped_with(
		self,
	):
		row, _number, pdf, xml = self.renamed_pair()
		(document,) = self.options(row)["documents"]
		self.assertEqual([file["name"] for file in document["files"]], [xml, pdf])

	def test_a_name_is_taken_only_for_the_file_frappe_stored_under_it(self):
		row = self.supplier_row()
		pdf = self.add_file(row, "scan.pdf", helpers.make_pdf())
		stored = frappe.db.get_value("File", pdf, "file_name")
		answer = self.as_user(
			s.ACCOUNTANT, api.drop_file, row, json.dumps([{"name": pdf, "file_name": "R-2027-0042.pdf"}])
		)
		self.assertEqual(len(answer["documents"]), 1)
		self.assertEqual(frappe.db.get_value("File", pdf, "file_name"), stored)

	def test_the_same_file_dropped_twice_waits_once(self):
		row = self.supplier_row()
		content = helpers.make_pdf()
		first = self.add_file(row, "invoice.pdf", content)
		second = self.add_file(row, "invoice.pdf", content)
		answer = self.as_user(s.ACCOUNTANT, api.drop_file, row, json.dumps([first, second]))
		self.assertEqual([item["reason"] for item in answer["refused"]], ["already_waiting"])
		self.assertEqual([file["name"] for file in answer["documents"][0]["files"]], [first])
		self.assertEqual((frappe.db.exists("File", first), frappe.db.exists("File", second)), (first, None))
		again = self.add_file(row, "copy.pdf", content)
		answer = self.as_user(s.ACCOUNTANT, api.drop_file, row, json.dumps([again]))
		self.assertEqual([item["reason"] for item in answer["refused"]], ["already_waiting"])
		self.assertEqual(len(answer["documents"]), 1)


class PendingFilesTest(CaptureCase):
	def test_a_dropped_file_hangs_on_no_document_and_waits_in_the_folder_of_the_row(self):
		row = self.supplier_row()
		folder = self.as_user(s.ACCOUNTANT, api.prepare_drop, row)["folder"]
		self.assertEqual(folder, f"Home/Bankbote Capture/{row}")
		self.assertEqual(self.as_user(s.ACCOUNTANT, api.prepare_drop, row)["folder"], folder)
		file = self.add_file(row, "invoice.pdf", helpers.make_pdf())
		self.assertEqual(
			(self.hangs_on(file), frappe.db.get_value("File", file, "folder")), ((None, None), folder)
		)
		self.assertEqual(self.options(row)["pending"]["template"], "1 document to capture")

	def test_only_the_person_who_dropped_a_file_sees_it_wait(self):
		row = self.supplier_row()
		self.add_file(row, "invoice.pdf", helpers.make_pdf())
		self.assertEqual(self.options(row, user=s.ACCOUNTANT_HERE_ONLY)["documents"], [])

	def test_a_file_an_earlier_version_attached_to_the_bank_transaction_still_waits_and_is_captured(self):
		frappe.db.set_value("Supplier", s.SUPPLIER, "tax_id", SELLER_VAT)
		row = self.supplier_row()
		self.add_legacy_file(row, "invoice.xml", xml_on())
		(document,) = self.options(row)["documents"]
		documents = [self.complete(document)]
		preview = self.preview(row, documents)
		self.assertTrue(preview["ok"], preview)
		answer = self.capture(row, documents, preview)
		self.assertTrue(answer["ok"], answer)
		(invoice,) = answer["invoices"]
		copies = frappe.get_all(
			"File",
			filters={"attached_to_doctype": "Purchase Invoice", "attached_to_name": invoice},
			pluck="file_name",
		)
		self.assertEqual(copies, ["invoice.xml"])
		self.assertEqual(self.options(row)["documents"], [])

	def test_a_legacy_file_is_removed_where_the_site_allows_it_and_refused_with_a_sentence_where_it_protects(
		self,
	):
		row = self.supplier_row()
		file = self.add_legacy_file(row, "wrong.pdf", helpers.make_pdf())
		answer = self.as_user(s.ACCOUNTANT, api.remove_file, row, json.dumps([file]))
		if self.protected:
			self.assertEqual((answer["ok"], answer["reason"]), (False, "file_protected"))
			self.assertTrue(frappe.db.exists("File", file))
		else:
			self.assertEqual(answer["documents"], [])
			self.assertFalse(frappe.db.exists("File", file))

	def test_the_original_of_a_cancelled_capture_stays_on_the_cancelled_invoice(self):
		frappe.db.set_value("Supplier", s.SUPPLIER, "tax_id", SELLER_VAT)
		row = self.supplier_row()
		file = self.add_file(row, "invoice.xml", xml_on())
		(document,) = self.options(row)["documents"]
		documents = [self.complete(document)]
		answer = self.capture(row, documents, self.preview(row, documents))
		self.assertTrue(answer["ok"], answer)
		entry = answer["voucher"]["name"]
		done = self.as_user(
			s.ACCOUNTANT, api.undo, row, "Payment Entry", entry, "cancel", "Wrong", cancel_invoices=1
		)
		self.assertTrue(done["ok"], done)
		self.assertEqual(self.hangs_on(file), ("Purchase Invoice", answer["invoices"][0]))
		self.assertEqual(self.options(row)["documents"], [])


class ItemRateCase(CaptureCase):
	"""A chart that keeps the rates in Item Tax Templates: the purchase tax template has the tax accounts with
	rate 0, and each line names the Item Tax Template that carries its rate."""

	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.input19 = s._account("Vorsteuer 19 Test", "Duties and Taxes", "Liability", "Tax")
		cls.input7 = s._account("Vorsteuer 7 Test", "Duties and Taxes", "Liability", "Tax")
		cls.domestic = f"Bankbote Inland - {s.ABBR}"
		if not frappe.db.exists("Purchase Taxes and Charges Template", cls.domestic):
			frappe.get_doc(
				{
					"doctype": "Purchase Taxes and Charges Template",
					"title": "Bankbote Inland",
					"company": COMPANY,
					"taxes": [
						{
							"category": "Total",
							"add_deduct_tax": "Add",
							"charge_type": "On Net Total",
							"account_head": account,
							"description": account,
							"rate": 0,
						}
						for account in (cls.input19, cls.input7)
					],
				}
			).insert(ignore_permissions=True)
		cls.item_templates = {}
		# As the standard chart has them: an account the template does not rate is "not applicable", which ERPNext
		# writes as "N/A" into the item tax rate; the template of rate 0 rates both accounts with 0.
		for title, rate19, rate7 in (("19 %", 19, None), ("7 %", None, 7), ("0 %", 0, 0)):
			name = f"Bankbote {title} - {s.ABBR}"
			cls.item_templates[title] = name
			if not frappe.db.exists("Item Tax Template", name):
				frappe.get_doc(
					{
						"doctype": "Item Tax Template",
						"title": f"Bankbote {title}",
						"company": COMPANY,
						"taxes": [
							{
								"tax_type": cls.input19,
								"tax_rate": rate19 or 0,
								"not_applicable": int(rate19 is None),
							},
							{
								"tax_type": cls.input7,
								"tax_rate": rate7 or 0,
								"not_applicable": int(rate7 is None),
							},
						],
					}
				).insert(ignore_permissions=True)
		frappe.db.commit()  # nosemgrep: frappe-manual-commit -- the master data the tests share

	def row_and_form(self, amount: float, content: bytes | None = None):
		frappe.db.set_value("Supplier", s.SUPPLIER, "tax_id", SELLER_VAT)
		row = self.supplier_row(amount)
		self.add_file(row, "scan.pdf" if content is None else "invoice.xml", content or helpers.make_pdf())
		(document,) = self.options(row)["documents"]
		return row, document

	def values_of(self, document: dict, *lines: tuple[str, str, str]) -> dict:
		"""The form of a document with one line each of (amount, document template, item template)."""
		values = self.complete(document) | {"bill_no": "T-1", "bill_date": str(s.day(10))}
		template = {"description": "Work", "account": self.site.rent, "amount": "", "tax_template": ""}
		values["lines"] = [
			template | {"amount": amount, "tax_template": tax, "item_tax_template": item}
			for amount, tax, item in lines
		]
		return values

	def booked(self, row: str, values: dict):
		preview = self.preview(row, [values])
		self.assertTrue(preview["ok"], preview)
		answer = self.capture(row, [values], preview)
		self.assertTrue(answer["ok"], answer)
		return preview, frappe.get_doc("Purchase Invoice", answer["invoices"][0])


class ItemRateTest(ItemRateCase):
	def test_the_mode_is_read_from_the_data_of_the_company(self):
		_row, document = self.row_and_form(-119.0)
		form = document["form"]
		# The chart of the test company may bring templates of its own that work the same way.
		self.assertIn(self.domestic, form["item_mode"])
		self.assertNotIn(self.vat19, form["item_mode"])
		rates = {item["name"]: item["rate"] for item in form["item_templates"]}
		for name, rate in zip(self.item_templates.values(), ("19.00", "7.00", "0.00"), strict=True):
			self.assertEqual(rates[name], rate)
		self.assertEqual(form["lines"][0]["item_tax_template"], {"value": "", "origin": ""})

	def test_one_rate_with_the_tax_in_the_amount(self):
		row, document = self.row_and_form(-119.0)
		values = self.values_of(document, ("119.00", self.domestic, self.item_templates["19 %"]))
		values["tax_included"] = True
		preview, invoice = self.booked(row, values)
		self.assertEqual(
			(invoice.net_total, invoice.total_taxes_and_charges, invoice.grand_total), (100.0, 19.0, 119.0)
		)
		self.assertEqual(invoice.items[0].item_tax_template, self.item_templates["19 %"])
		self.assertEqual(
			{tax["account"]: (tax["rate"], tax["amount"]) for tax in preview["invoices"][0]["taxes"]},
			{self.input19: ("19.00", "19.00"), self.input7: ("0.00", "0.00")},
		)

	def test_the_other_rate_with_the_tax_not_in_the_amount(self):
		row, document = self.row_and_form(-107.0)
		values = self.values_of(document, ("100.00", self.domestic, self.item_templates["7 %"]))
		values["tax_included"] = False
		_preview, invoice = self.booked(row, values)
		self.assertEqual((invoice.net_total, invoice.total_taxes_and_charges), (100.0, 7.0))
		self.assertEqual({tax.account_head: tax.tax_amount for tax in invoice.taxes}[self.input7], 7.0)

	def test_two_rates_in_one_invoice_each_line_with_its_own(self):
		row, document = self.row_and_form(-226.0)
		values = self.values_of(
			document,
			("100.00", self.domestic, self.item_templates["19 %"]),
			("100.00", self.domestic, self.item_templates["7 %"]),
		)
		values["tax_included"] = False
		_preview, invoice = self.booked(row, values)
		self.assertEqual(
			{tax.account_head: tax.tax_amount for tax in invoice.taxes},
			{self.input19: 19.0, self.input7: 7.0},
		)
		self.assertEqual(invoice.grand_total, 226.0)

	def test_an_e_invoice_with_two_rates_takes_the_item_template_of_each_rate(self):
		# Only the template of this test is left, so the form can choose it by itself.
		for template in frappe.get_all(
			"Purchase Taxes and Charges Template",
			filters={"company": COMPANY, "name": ["!=", self.domestic]},
			pluck="name",
		):
			frappe.db.set_value("Purchase Taxes and Charges Template", template, "disabled", 1)
		# And only the rates of this test, since two templates with one rate are no choice for the form.
		for template in frappe.get_all(
			"Item Tax Template",
			filters={"company": COMPANY, "name": ["not in", list(self.item_templates.values())]},
			pluck="name",
		):
			frappe.db.set_value("Item Tax Template", template, "disabled", 1)
		row, document = self.row_and_form(-1178.0, xml_on())
		form = document["form"]
		self.assertEqual(
			[(line["tax_template"]["value"], line["item_tax_template"]["value"]) for line in form["lines"]],
			[(self.domestic, self.item_templates["19 %"]), (self.domestic, self.item_templates["7 %"])],
		)
		self.assertEqual(form["expected_taxes"], ["171.00", "7.00"])
		values = self.complete(document)
		preview, invoice = self.booked(row, values)
		self.assertEqual(preview["problems"], [])
		self.assertEqual(
			{tax.account_head: tax.tax_amount for tax in invoice.taxes},
			{self.input19: 171.0, self.input7: 7.0},
		)
		self.assertEqual((invoice.net_total, invoice.grand_total), (1000.0, 1178.0))

	def test_a_zero_rate_chosen_on_purpose_is_booked_without_tax(self):
		row, document = self.row_and_form(-100.0)
		values = self.values_of(document, ("100.00", self.domestic, self.item_templates["0 %"]))
		values["tax_included"] = False
		preview, invoice = self.booked(row, values)
		self.assertEqual(preview["problems"], [])
		self.assertEqual((invoice.total_taxes_and_charges, invoice.grand_total), (0.0, 100.0))

	def test_without_a_chosen_rate_nothing_is_booked(self):
		row, document = self.row_and_form(-119.0)
		values = self.values_of(document, ("119.00", self.domestic, ""))
		before = self.counts()
		answer = self.preview(row, [values])
		self.assertEqual((answer["ok"], answer["reason"]), (False, "item_tax_template_missing"))
		self.assertIn("Choose the tax rate of line 1", answer["message"])
		refused = self.as_user(
			s.ACCOUNTANT,
			api.capture_post,
			bank_transaction=row,
			documents=json.dumps([values]),
			capture_digest="0" * 64,
			row_version=self.detail(row)["row_version"],
		)
		self.assertEqual(refused["reason"], "item_tax_template_missing")
		self.assertEqual(self.counts(), before)

	def test_an_item_template_the_company_does_not_offer_is_refused(self):
		row, document = self.row_and_form(-119.0)
		values = self.values_of(document, ("119.00", self.domestic, "No such template"))
		self.assertEqual(self.preview(row, [values])["reason"], "item_tax_template_not_offered")

	def test_item_rates_cannot_be_mixed_with_another_tax_template(self):
		row, document = self.row_and_form(-238.0)
		values = self.values_of(
			document,
			("119.00", self.domestic, self.item_templates["19 %"]),
			("119.00", self.vat7, ""),
		)
		self.assertEqual(self.preview(row, [values])["reason"], names.ITEM_MODE_ONE_TEMPLATE)


class PostingDateTest(CaptureCase):
	"""The supplier's date of a document is its bill date; the posting date is proposed only where it is open and not
	after the payment, otherwise the person chooses it with the reason in view."""

	def e_invoice(self, issue: date, number: str = "R-2027-0042"):
		frappe.db.set_value("Supplier", s.SUPPLIER, "tax_id", SELLER_VAT)
		row = self.supplier_row()
		issued = (date.today() - issue).days
		self.add_file(row, "invoice.xml", xml_on(issue_days_ago=issued, due_in=10 - issued, number=number))
		(document,) = self.options(row)["documents"]
		return row, document

	def test_a_document_dated_after_the_payment_in_the_next_fiscal_year_is_never_posted_there_silently(self):
		issue = date(date.today().year + 1, 1, 10)
		row, document = self.e_invoice(issue)
		form = document["form"]
		self.assertEqual(form["fields"]["bill_date"]["value"], issue.isoformat())
		self.assertEqual(form["fields"]["posting_date"], {"value": "", "origin": ""})
		self.assertIn(names.POSTING_AFTER_PAYMENT, [note["code"] for note in form["notes"]])
		values = self.complete(document)
		before = self.counts()
		refused = self.preview(row, [values])
		self.assertEqual((refused["ok"], refused["reason"]), (False, names.POSTING_AFTER_PAYMENT))
		self.assertEqual(self.counts(), before)
		values["posting_date"] = str(s.day(3))
		preview = self.preview(row, [values])
		self.assertTrue(preview["ok"], preview)
		answer = self.capture(row, [values], preview)
		self.assertTrue(answer["ok"], answer)
		invoice = frappe.get_doc("Purchase Invoice", answer["invoices"][0])
		self.assertEqual((invoice.posting_date, invoice.bill_date), (s.day(3), issue))

	def test_the_documents_date_after_the_payment_chosen_on_purpose_shows_the_payment_as_a_prepayment_first(
		self,
	):
		row, document = self.e_invoice(s.day(1))
		self.assertEqual(document["form"]["fields"]["posting_date"]["value"], "")
		values = self.complete(document) | {"posting_date": str(s.day(1))}
		preview = self.preview(row, [values])
		self.assertTrue(preview["ok"], preview)
		self.assertIn(names.PAID_BEFORE_POSTING, [note["code"] for note in preview["payment"]["notes"]])
		answer = self.capture(row, [values], preview)
		self.assertTrue(answer["ok"], answer)
		invoice = frappe.get_doc("Purchase Invoice", answer["invoices"][0])
		self.assertEqual((invoice.posting_date, invoice.outstanding_amount), (s.day(1), 0))

	def test_a_document_in_a_closed_period_needs_an_open_posting_date(self):
		frappe.db.set_value("Company", COMPANY, "accounts_frozen_till_date", s.day(10))
		row, document = self.e_invoice(s.day(20))
		form = document["form"]
		self.assertEqual(form["fields"]["posting_date"], {"value": "", "origin": ""})
		self.assertIn(names.POSTING_PERIOD_CLOSED, [note["code"] for note in form["notes"]])
		values = self.complete(document) | {"posting_date": str(s.day(15))}
		self.assertEqual(self.preview(row, [values])["reason"], names.POSTING_PERIOD_CLOSED)
		values["posting_date"] = str(s.day(3))
		self.assertTrue(self.preview(row, [values])["ok"])


class ReverseChargeTest(ItemRateCase):
	"""An intra-community acquisition on such a chart: the template adds the input tax and deducts the tax owed, both
	with rate 0 on its rows, and the Item Tax Template of the line carries the German rate of the supply. The
	e-invoice prints rate 0, because the buyer owes the tax."""

	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.acquired = s._account("Vorsteuer EU-Erwerb Test", "Duties and Taxes", "Liability", "Tax")
		cls.owed = s._account("Umsatzsteuer EU-Erwerb Test", "Duties and Taxes", "Liability", "Tax")
		cls.reverse = f"Bankbote EU-Erwerb - {s.ABBR}"
		if not frappe.db.exists("Purchase Taxes and Charges Template", cls.reverse):
			frappe.get_doc(
				{
					"doctype": "Purchase Taxes and Charges Template",
					"title": "Bankbote EU-Erwerb",
					"company": COMPANY,
					"taxes": [
						{
							"category": "Total",
							"add_deduct_tax": add_deduct,
							"charge_type": "On Net Total",
							"account_head": account,
							"description": account,
							"rate": 0,
						}
						for account, add_deduct in ((cls.acquired, "Add"), (cls.owed, "Deduct"))
					],
				}
			).insert(ignore_permissions=True)
		# As the standard chart has them, the Item Tax Templates rate the accounts of every template.
		for title, rate in (("19 %", 19), ("7 %", 7), ("0 %", 0)):
			template = frappe.get_doc("Item Tax Template", cls.item_templates[title])
			for account in (cls.acquired, cls.owed):
				if account not in {row.tax_type for row in template.taxes}:
					template.append("taxes", {"tax_type": account, "tax_rate": rate})
			template.save(ignore_permissions=True)
		frappe.db.commit()  # nosemgrep: frappe-manual-commit -- the master data the tests share

	def setUp(self):
		super().setUp()
		frappe.db.set_value("Purchase Taxes and Charges Template", self.reverse, "disabled", 0)
		for name in self.item_templates.values():
			frappe.db.set_value("Item Tax Template", name, "disabled", 0)

	def last_reverse_charge(self, item_template: str) -> str:
		"""The supplier's previous invoice, an acquisition booked the way ERPNext's form books it."""
		invoice = frappe.get_doc(
			{
				"doctype": "Purchase Invoice",
				"company": COMPANY,
				"supplier": s.SUPPLIER,
				"posting_date": s.day(1),
				"set_posting_time": 1,
				"bill_no": "AT-2026-0099",
				"bill_date": s.day(1),
				"taxes_and_charges": self.reverse,
				"items": [
					{
						"item_name": "Tools",
						"qty": 1,
						"rate": 200,
						"uom": "Nos",
						"conversion_factor": 1,
						"expense_account": self.site.rent,
						"item_tax_template": self.item_templates[item_template],
					}
				],
			}
		)
		invoice.set_missing_values()
		invoice.insert(ignore_permissions=True)
		invoice.submit()
		return invoice.name

	def e_invoice(self) -> tuple[str, dict]:
		frappe.db.set_value("Supplier", s.SUPPLIER, "tax_id", samples.REVERSE_CHARGE_SELLER_VAT)
		row = self.supplier_row(-200.0)
		issue, due = (s.day(days).strftime("%Y%m%d") for days in (10, -10))
		self.add_file(row, "invoice.xml", samples.cii_reverse_charge(issue=issue, due=due))
		(document,) = self.options(row)["documents"]
		return row, document

	def test_a_repeat_supplier_is_proposed_the_rate_its_last_invoice_posted_and_books_the_tax_pair(self):
		self.last_reverse_charge("19 %")
		row, document = self.e_invoice()
		(line,) = document["form"]["lines"]
		self.assertEqual(line["tax_template"], {"value": self.reverse, "origin": "last_invoice"})
		self.assertEqual(
			line["item_tax_template"], {"value": self.item_templates["19 %"], "origin": "last_invoice"}
		)
		self.assertIsNone(document["form"]["stop"])
		preview, invoice = self.booked(row, self.complete(document))
		self.assertEqual(preview["problems"], [])
		self.assertEqual(
			{tax["account"]: (tax["rate"], tax["amount"]) for tax in preview["invoices"][0]["taxes"]},
			{self.acquired: ("19.00", "38.00"), self.owed: ("19.00", "38.00")},
		)
		self.assertEqual(
			{tax.account_head: (tax.add_deduct_tax, tax.tax_amount) for tax in invoice.taxes},
			{self.acquired: ("Add", 38.0), self.owed: ("Deduct", 38.0)},
		)
		self.assertEqual((invoice.total_taxes_and_charges, invoice.grand_total), (0.0, 200.0))
		# What the workbench shows of the posted invoice is the rate and base ERPNext computed for each row.
		data = document_sources.read([("Purchase Invoice", invoice.name)], {})[
			("Purchase Invoice", invoice.name)
		]
		self.assertEqual(
			[(row["rate"], row["taxable_amount"], row["tax_amount"]) for row in data["vat"]],
			[("19.00", "200.00", "38.00"), ("19.00", "200.00", "38.00")],
		)

	def test_a_zero_rate_carried_over_from_a_wrong_last_invoice_is_not_proposed(self):
		self.last_reverse_charge("0 %")
		_row, document = self.e_invoice()
		(line,) = document["form"]["lines"]
		self.assertEqual(line["tax_template"]["value"], self.reverse)
		self.assertEqual(line["item_tax_template"], {"value": "", "origin": ""})

	def test_a_zero_rate_under_a_template_that_adds_and_deducts_stops_the_preview_and_the_booking(self):
		row, document = self.row_and_form(-200.0)
		values = self.values_of(document, ("200.00", self.reverse, self.item_templates["0 %"]))
		values["tax_included"] = False
		before = self.counts()
		preview = self.preview(row, [values])
		self.assertEqual(
			[problem["sentence"]["code"] for problem in preview["problems"]], [names.REVERSE_CHARGE_ZERO_RATE]
		)
		self.assertEqual(
			preview["problems"][0]["sentence"]["params"], {"position": "1", "template": self.reverse}
		)
		refused = self.capture(row, [values], preview)
		self.assertEqual((refused["ok"], refused["reason"]), (False, names.REVERSE_CHARGE_ZERO_RATE))
		self.assertEqual(self.counts(), before)


PROTECTED = ("Bank Transaction", "Purchase Invoice", "Sales Invoice", "Payment Entry", "Journal Entry")


class ProtectedFiles:
	"""The site as a site that keeps its accounting evidence unchangeable runs: Protect Attached Files on the
	DocTypes the capture touches, set as a Property Setter and rolled back with the test."""

	protected = True

	def setUp(self):
		super().setUp()
		for doctype in PROTECTED:
			frappe.make_property_setter(
				{
					"doctype": doctype,
					"doctype_or_field": "DocType",
					"property": "protect_attached_files",
					"value": 1,
					"property_type": "Check",
				}
			)
			frappe.clear_cache(doctype=doctype)

	def tearDown(self):
		super().tearDown()
		for doctype in PROTECTED:
			frappe.clear_cache(doctype=doctype)

	def test_the_site_protects_what_it_says(self):
		for doctype in PROTECTED:
			self.assertTrue(frappe.get_meta(doctype).protect_attached_files, doctype)

	def test_a_file_on_a_submitted_bank_transaction_is_really_refused_by_erpnext(self):
		row = self.supplier_row()
		file = self.add_legacy_file(row, "stuck.pdf", helpers.make_pdf())
		with self.assertRaises(frappe.ValidationError):
			frappe.delete_doc("File", file)


# Every test of the capture runs again on a site that protects attached files.
for _case in (OptionsTest, PreviewTest, PostTest, UndoTest, FilesTest, PendingFilesTest, ItemRateTest):
	globals()[f"Protected{_case.__name__}"] = type(f"Protected{_case.__name__}", (ProtectedFiles, _case), {})


class CaptureWithCashAccountingTest(CaptureCase):
	"""Capturing a supplier's invoice with its payment is the same with cash accounting and its VAT transfer accounts
	as without: input tax follows its own rules (UStAE 15.2 Abs. 2 Satz 2 und 3)."""

	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.vat_transfer_accounts = s.make_vat_transfer_accounts()

	def prepared(self, number: str) -> tuple[str, list[dict]]:
		frappe.db.set_value("Supplier", s.SUPPLIER, "tax_id", SELLER_VAT)
		row = self.supplier_row()
		self.add_file(row, f"{number}.xml", xml_on(number=number))
		(document,) = self.options(row)["documents"]
		return row, [self.complete(document)]

	def booked(self, answer: dict) -> list[tuple]:
		self.assertTrue(answer["ok"], answer)
		(invoice,) = answer["invoices"]
		voucher = answer["voucher"]["name"]
		self.assertEqual(frappe.get_doc("Payment Entry", voucher).taxes, [])
		return [
			sorted(
				(entry.account, entry.debit, entry.credit)
				for entry in frappe.get_all(
					"GL Entry",
					filters={"voucher_no": name, "is_cancelled": 0},
					fields=["account", "debit", "credit"],
				)
			)
			for name in (invoice, voucher)
		]

	def test_the_preview_and_the_booking_are_those_without_cash_accounting(self):
		s.set_cash_accounting(self.vat_transfer_accounts.pairs())
		row, documents = self.prepared("R-2027-0051")
		marked = self.preview(row, documents)
		self.assertTrue(marked["ok"], marked)
		frappe.db.set_value("Reconciliation Settings", COMPANY, "cash_accounting", 0)
		self.assertEqual(self.preview(row, documents), marked)
		other_row, other_documents = self.prepared("R-2027-0052")
		without = self.booked(
			self.capture(other_row, other_documents, self.preview(other_row, other_documents))
		)
		s.set_cash_accounting(self.vat_transfer_accounts.pairs())
		self.assertEqual(self.booked(self.capture(row, documents, marked)), without)


# The tests of capturing a document, which the inventory of spec 001 keeps unchanged, again for a company with cash
# accounting and its VAT transfer accounts (ISC-33).


class OptionsWithCashAccountingTest(s.WithCashAccounting, OptionsTest):
	pass


class SupplierLabelWithCashAccountingTest(s.WithCashAccounting, SupplierLabelTest):
	pass


class PreviewWithCashAccountingTest(s.WithCashAccounting, PreviewTest):
	pass


class PostWithCashAccountingTest(s.WithCashAccounting, PostTest):
	pass


class UndoWithCashAccountingTest(s.WithCashAccounting, UndoTest):
	pass


class FilesWithCashAccountingTest(s.WithCashAccounting, FilesTest):
	pass


class DroppedNamesWithCashAccountingTest(s.WithCashAccounting, DroppedNamesTest):
	pass


class PendingFilesWithCashAccountingTest(s.WithCashAccounting, PendingFilesTest):
	pass


class ItemRateWithCashAccountingTest(s.WithCashAccounting, ItemRateTest):
	pass


class PostingDateWithCashAccountingTest(s.WithCashAccounting, PostingDateTest):
	pass


class ReverseChargeWithCashAccountingTest(s.WithCashAccounting, ReverseChargeTest):
	pass
