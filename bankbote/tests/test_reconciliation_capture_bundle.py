"""The files of one drop as documents: a PDF with an e-invoice inside, a PDF and a separate XML of the same
invoice, an XML alone, a PDF without data, several invoices at once and an XML that cannot be read
(capture_bundle.py, without Frappe, with invented invoices)."""

from unittest import TestCase

from bankbote.reconciliation import capture_bundle as bundle
from bankbote.reconciliation import capture_names as names
from bankbote.reconciliation import einvoice
from bankbote.tests import einvoice_samples as samples


def text_pdf(text: str) -> bytes:
	"""A one-page PDF that prints the text, as a scanned invoice would not."""
	stream = f"BT /F1 12 Tf 20 100 Td ({text}) Tj ET".encode()
	objects = [
		b"<< /Type /Catalog /Pages 2 0 R >>",
		b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
		b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 300 200] /Contents 4 0 R "
		b"/Resources << /Font << /F1 5 0 R >> >> >>",
		b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream",
		b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
	]
	pdf = bytearray(b"%PDF-1.4\n")
	offsets = []
	for number, body in enumerate(objects, start=1):
		offsets.append(len(pdf))
		pdf += b"%d 0 obj\n" % number + body + b"\nendobj\n"
	xref = len(pdf)
	pdf += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
	pdf += b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
	pdf += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)
	return bytes(pdf)


def item(name: str, file_name: str, content: bytes, dropped: str = "") -> bundle.Item:
	"""A file of the drop as the reading makes it: its kind, its e-invoice, for a PDF its text, for an XML the
	documents it names, and the name it was dropped with when the site stored it under another."""
	kind = bundle.kind_of(file_name)
	result = einvoice.read(content) if kind != bundle.OTHER else einvoice.Result(None, "")
	text = bundle.pdf_text(content) if kind == bundle.PDF and not result.data else ""
	references = einvoice.attached_names(content) if kind == bundle.XML else ()
	return bundle.Item(
		name,
		file_name,
		kind,
		result.data,
		result.reason if kind == bundle.XML else "",
		text,
		dropped_name=dropped,
		references=references,
	)


def shape(groups: list[bundle.Group]) -> list[list[tuple[str, str]]]:
	return [[(member.name, part) for member, part in group.members] for group in groups]


def codes(group: bundle.Group) -> list[str]:
	return [note["code"] for note in group.notes]


XML = samples.cii("R-2027-0042")
OTHER_XML = samples.cii("R-2027-0099")
EMBEDDED = samples.pdf(("factur-x.xml", XML))


class KindTest(TestCase):
	def test_the_kind_of_a_file_is_by_its_extension(self):
		self.assertEqual(
			[bundle.kind_of(name) for name in ("a.XML", "b.Pdf", "c.png", "d")],
			[bundle.XML, bundle.PDF, bundle.OTHER, bundle.OTHER],
		)


class PdfTextTest(TestCase):
	def test_the_text_of_a_pdf_is_read(self):
		self.assertIn("R-2027-0042", bundle.pdf_text(text_pdf("Invoice R-2027-0042")))

	def test_a_page_without_text_a_damaged_file_and_an_encrypted_pdf_have_none(self):
		self.assertEqual(bundle.pdf_text(samples.pdf()).strip(), "")
		self.assertEqual(bundle.pdf_text(b"%PDF-1.4 broken"), "")
		self.assertEqual(bundle.pdf_text(samples.pdf(password="secret")), "")


class OneFileTest(TestCase):
	def test_a_pdf_with_an_embedded_e_invoice_is_one_document_whose_data_and_view_it_is(self):
		groups = bundle.pair([item("f1", "invoice.pdf", EMBEDDED)])
		self.assertEqual(shape(groups), [[("f1", bundle.BOTH)]])
		self.assertEqual(groups[0].data["number"], "R-2027-0042")
		self.assertEqual((groups[0].id, groups[0].number, groups[0].notes), ("f1", "R-2027-0042", []))

	def test_an_xml_alone_is_a_document_whose_data_it_is(self):
		groups = bundle.pair([item("f1", "invoice.xml", XML)])
		self.assertEqual(shape(groups), [[("f1", bundle.DATA)]])

	def test_a_pdf_without_data_is_read_by_hand(self):
		groups = bundle.pair([item("f1", "scan.pdf", samples.pdf())])
		self.assertEqual((shape(groups), groups[0].data), ([[("f1", bundle.DOCUMENT)]], None))
		self.assertEqual(groups[0].number, "")

	def test_an_image_is_read_by_hand_too(self):
		self.assertEqual(shape(bundle.pair([item("f1", "photo.png", b"x")])), [[("f1", bundle.DOCUMENT)]])


class SameInvoiceTest(TestCase):
	def test_a_pdf_with_the_xml_inside_and_the_same_xml_beside_it_are_one_document(self):
		groups = bundle.pair([item("f1", "invoice.pdf", EMBEDDED), item("f2", "invoice.xml", XML)])
		self.assertEqual(shape(groups), [[("f1", bundle.BOTH), ("f2", bundle.DATA)]])
		self.assertEqual(codes(groups[0]), [names.SAME_AS_EMBEDDED])
		self.assertEqual(groups[0].notes[0]["params"], {"file": "invoice.xml", "pdf": "invoice.pdf"})

	def test_the_separate_xml_is_named_as_the_twin_of_the_embedded_one_whichever_comes_first(self):
		groups = bundle.pair([item("f1", "data.xml", XML), item("f2", "scan.pdf", EMBEDDED)])
		self.assertEqual(shape(groups), [[("f1", bundle.DATA), ("f2", bundle.BOTH)]])
		self.assertEqual(groups[0].notes[0]["params"], {"file": "data.xml", "pdf": "scan.pdf"})

	def test_files_of_the_same_number_that_differ_in_the_gross_amount_say_so(self):
		other = samples.cii("R-2027-0042").replace(b"1178.00", b"1179.00")
		groups = bundle.pair(
			[item("f1", "a.xml", XML), item("f2", "b.xml", other), item("f3", "c.xml", other)]
		)
		self.assertEqual(shape(groups), [[("f1", bundle.DATA), ("f2", bundle.DATA), ("f3", bundle.DATA)]])
		self.assertEqual(codes(groups[0]), [names.FILES_DIFFER])

	def test_the_same_number_of_two_sellers_is_two_documents(self):
		other = samples.cii("R-2027-0042").replace(b"DE123456789", b"DE987654321")
		groups = bundle.pair([item("f1", "a.xml", XML), item("f2", "b.xml", other)])
		self.assertEqual(len(groups), 2)

	def test_two_invoices_are_two_documents_in_the_order_of_the_drop(self):
		groups = bundle.pair(
			[item("f1", "a.xml", XML), item("f2", "b.pdf", samples.pdf(("x.xml", OTHER_XML)))]
		)
		self.assertEqual([group.number for group in groups], ["R-2027-0042", "R-2027-0099"])


class PairingTest(TestCase):
	def test_a_pdf_whose_text_names_the_number_belongs_to_the_xml_of_that_invoice(self):
		pdf = text_pdf("Invoice R-2027-0042 total 1178.00")
		groups = bundle.pair([item("f1", "a.pdf", pdf), item("f2", "b.xml", XML)])
		self.assertEqual(shape(groups), [[("f2", bundle.DATA), ("f1", bundle.VIEW)]])
		self.assertEqual(codes(groups[0]), [names.PAIRED_BY_NUMBER])
		self.assertEqual(groups[0].notes[0]["params"], {"file": "a.pdf"})

	def test_with_two_invoices_each_pdf_finds_its_xml(self):
		first, second = text_pdf("Invoice R-2027-0042"), text_pdf("Invoice R-2027-0099")
		groups = bundle.pair(
			[
				item("p2", "two.pdf", second),
				item("x1", "one.xml", XML),
				item("p1", "one.pdf", first),
				item("x2", "two.xml", OTHER_XML),
			]
		)
		self.assertEqual(
			sorted(shape(groups)),
			sorted(
				[
					[("x1", bundle.DATA), ("p1", bundle.VIEW)],
					[("x2", bundle.DATA), ("p2", bundle.VIEW)],
				]
			),
		)

	def test_a_pdf_that_names_two_invoices_is_not_paired_and_both_say_so(self):
		pdf = text_pdf("R-2027-0042 and R-2027-0099")
		groups = bundle.pair(
			[item("f1", "a.pdf", pdf), item("f2", "b.xml", XML), item("f3", "c.xml", OTHER_XML)]
		)
		self.assertEqual(len(groups), 3)
		self.assertEqual(
			[codes(group) for group in groups if group.members[0][0].kind == bundle.XML],
			[[names.PAIRING_UNCLEAR], [names.PAIRING_UNCLEAR]],
		)

	def test_two_pdfs_that_name_one_invoice_are_not_paired(self):
		pdf = text_pdf("R-2027-0042")
		groups = bundle.pair([item("f1", "a.pdf", pdf), item("f2", "b.pdf", pdf), item("f3", "c.xml", XML)])
		self.assertEqual(len(groups), 3)
		self.assertEqual(codes(next(g for g in groups if g.data)), [names.PAIRING_UNCLEAR] * 2)

	def test_a_short_number_pairs_nothing(self):
		short = samples.cii("42")
		groups = bundle.pair([item("f1", "a.pdf", text_pdf("Invoice 42")), item("f2", "b.xml", short)])
		self.assertEqual(len(groups), 2)
		self.assertEqual(codes(groups[1]), [])

	def test_a_scan_with_the_file_name_of_the_xml_belongs_to_it(self):
		groups = bundle.pair(
			[item("f1", "R-2027-0042.pdf", samples.pdf()), item("f2", "R-2027-0042.xml", XML)]
		)
		self.assertEqual(shape(groups), [[("f2", bundle.DATA), ("f1", bundle.VIEW)]])
		self.assertEqual(codes(groups[0]), [names.PAIRED_BY_NAME])

	def test_a_scan_with_another_file_name_stays_apart(self):
		groups = bundle.pair([item("f1", "scan.pdf", samples.pdf()), item("f2", "invoice.xml", XML)])
		self.assertEqual(shape(groups), [[("f1", bundle.DOCUMENT)], [("f2", bundle.DATA)]])

	def test_a_pdf_with_text_that_names_no_invoice_is_not_paired_by_its_name(self):
		groups = bundle.pair(
			[item("f1", "invoice.pdf", text_pdf("Terms and conditions")), item("f2", "invoice.xml", XML)]
		)
		self.assertEqual(len(groups), 2)

	def test_two_scans_and_one_xml_are_not_paired_by_name(self):
		groups = bundle.pair(
			[
				item("f1", "invoice.pdf", samples.pdf()),
				item("f2", "other.pdf", samples.pdf()),
				item("f3", "invoice.xml", XML),
			]
		)
		self.assertEqual(len(groups), 3)

	def test_an_image_is_never_paired(self):
		groups = bundle.pair([item("f1", "invoice.png", b"x"), item("f2", "invoice.xml", XML)])
		self.assertEqual(len(groups), 2)


HASH = "0123456789abcdef0123456789a1b2c3"


class DroppedNameTest(TestCase):
	"""Frappe stores a file under another name when one of that name is already on disk: the name with six
	characters before the extension, the last six of the content hash when it can."""

	def test_the_name_frappe_gave_a_file_is_read_back_to_the_name_it_was_dropped_with(self):
		self.assertEqual(bundle.as_dropped("invoicea1b2c3.pdf", HASH), "invoice.pdf")
		self.assertEqual(bundle.as_dropped("R-2027-0042a1b2c3.XML", HASH), "R-2027-0042.XML")

	def test_a_name_without_the_suffix_of_its_content_stays_as_it_is(self):
		for file_name, content_hash in (
			("invoice.pdf", HASH),
			("invoiceffffff.pdf", HASH),
			("a1b2c3.pdf", HASH),
			("invoicea1b2c3.pdf", ""),
			("invoicea1b2c3", HASH),
		):
			with self.subTest(file_name=file_name):
				self.assertEqual(bundle.as_dropped(file_name, content_hash), file_name)

	def test_a_name_the_page_dropped_is_taken_only_for_the_file_frappe_stored_under_it(self):
		self.assertTrue(bundle.stored_as("invoice.pdf", "invoice.pdf"))
		self.assertTrue(bundle.stored_as("invoice.pdf", "invoice9f8e7d.pdf"))
		for stored in (
			"other.pdf",
			"invoice9f8e7d.xml",
			"invoice9f8e7.pdf",
			"invoiceXYZXYZ.pdf",
			"xinvoice.pdf",
		):
			with self.subTest(stored=stored):
				self.assertFalse(bundle.stored_as("invoice.pdf", stored))
		self.assertFalse(bundle.stored_as("", "invoice.pdf"))
		self.assertFalse(bundle.stored_as("dir/invoice.pdf", "invoice.pdf"))


class RenamedTest(TestCase):
	"""Files dropped together are paired by what they are and by the names they were dropped with, never by the
	names the site stored them under."""

	def test_a_scan_and_its_xml_stored_under_other_names_pair_by_the_names_they_were_dropped_with(self):
		groups = bundle.pair(
			[
				item("f1", "R-2027-0042a1b2c3.pdf", samples.pdf(), dropped="R-2027-0042.pdf"),
				item("f2", "R-2027-0042d4e5f6.xml", XML, dropped="R-2027-0042.xml"),
			]
		)
		self.assertEqual(shape(groups), [[("f2", bundle.DATA), ("f1", bundle.VIEW)]])
		self.assertEqual(codes(groups[0]), [names.PAIRED_BY_NAME])
		self.assertEqual(groups[0].notes[0]["params"], {"file": "R-2027-0042a1b2c3.pdf"})

	def test_two_scans_and_two_xmls_pair_each_by_its_name(self):
		groups = bundle.pair(
			[
				item("p1", "onea1b2c3.pdf", samples.pdf(), dropped="one.pdf"),
				item("p2", "two.pdf", samples.pdf()),
				item("x2", "twod4e5f6.xml", OTHER_XML, dropped="two.xml"),
				item("x1", "one.xml", XML),
			]
		)
		self.assertEqual(
			shape(groups),
			[[("x1", bundle.DATA), ("p1", bundle.VIEW)], [("x2", bundle.DATA), ("p2", bundle.VIEW)]],
		)

	def test_two_scans_and_two_xmls_whose_names_do_not_answer_each_other_stay_apart(self):
		groups = bundle.pair(
			[
				item("p1", "one.pdf", samples.pdf()),
				item("p2", "two.pdf", samples.pdf()),
				item("x1", "one.xml", XML),
				item("x2", "three.xml", OTHER_XML),
			]
		)
		self.assertEqual(len(groups), 4)
		self.assertEqual(codes(next(group for group in groups if group.id == "x1")), [names.PAIRING_UNCLEAR])

	def test_files_of_one_name_with_different_invoice_numbers_are_never_one_document_and_say_why(self):
		groups = bundle.pair(
			[
				item("f1", "invoice.xml", XML),
				item("f2", "invoicea1b2c3.xml", OTHER_XML, dropped="invoice.xml"),
			]
		)
		self.assertEqual(shape(groups), [[("f1", bundle.DATA)], [("f2", bundle.DATA)]])
		self.assertEqual(codes(groups[1]), [names.OTHER_INVOICE])
		self.assertEqual(groups[1].notes[0]["params"], {"file": "invoicea1b2c3.xml", "other": "invoice.xml"})


class ReferenceTest(TestCase):
	"""An e-invoice that names the PDF it is sent with is paired with the PDF dropped under that name."""

	def test_the_pdf_the_xml_names_belongs_to_it_whatever_its_text_says(self):
		xml = samples.cii("R-2027-0042", attachment="Invoice R-2027-0042.pdf")
		groups = bundle.pair(
			[
				item(
					"f1",
					"Invoice R-2027-0042a1b2c3.pdf",
					text_pdf("Terms"),
					dropped="Invoice R-2027-0042.pdf",
				),
				item("f2", "data.xml", xml),
			]
		)
		self.assertEqual(shape(groups), [[("f2", bundle.DATA), ("f1", bundle.VIEW)]])
		self.assertEqual(codes(groups[0]), [names.PAIRED_BY_REFERENCE])
		self.assertEqual(groups[0].notes[0]["params"], {"file": "Invoice R-2027-0042a1b2c3.pdf"})

	def test_the_name_the_xml_gives_is_compared_without_its_case_and_its_folder(self):
		xml = samples.ubl("R-2027-0042", attachment="docs/INVOICE.PDF")
		groups = bundle.pair([item("f1", "invoice.pdf", samples.pdf()), item("f2", "x.xml", xml)])
		self.assertEqual(codes(groups[0]), [names.PAIRED_BY_REFERENCE])

	def test_a_named_pdf_whose_text_names_another_invoice_is_not_paired_with_it(self):
		xml = samples.cii("R-2027-0042", attachment="invoice.pdf")
		groups = bundle.pair(
			[
				item("f1", "invoice.pdf", text_pdf("Invoice R-2027-0099")),
				item("f2", "a.xml", xml),
				item("f3", "b.xml", OTHER_XML),
			]
		)
		self.assertEqual(shape(groups), [[("f3", bundle.DATA), ("f1", bundle.VIEW)], [("f2", bundle.DATA)]])
		self.assertEqual(codes(groups[0]), [names.PAIRED_BY_NUMBER])
		self.assertEqual(codes(groups[1]), [names.REFERENCE_CONTRADICTED])
		self.assertEqual(groups[1].notes[0]["params"], {"file": "invoice.pdf"})

	def test_a_named_pdf_whose_text_names_the_invoice_of_another_pdf_is_not_paired_with_it(self):
		xml = samples.cii("R-2027-0042", attachment="invoice.pdf")
		embedded = samples.pdf(("factur-x.xml", OTHER_XML))
		groups = bundle.pair(
			[
				item("f1", "invoice.pdf", text_pdf("Copy of R-2027-0099")),
				item("f2", "a.xml", xml),
				item("f3", "b.pdf", embedded),
			]
		)
		self.assertEqual(len(groups), 3)
		self.assertEqual(codes(groups[1]), [names.REFERENCE_CONTRADICTED])

	def test_a_name_two_xmls_give_pairs_neither(self):
		first = samples.cii("R-2027-0042", attachment="invoice.pdf")
		second = samples.cii("R-2027-0099", attachment="invoice.pdf")
		groups = bundle.pair(
			[
				item("f1", "invoice.pdf", samples.pdf()),
				item("f2", "a.xml", first),
				item("f3", "b.xml", second),
			]
		)
		self.assertEqual(len(groups), 3)
		self.assertEqual(
			[codes(group) for group in groups if group.data],
			[[names.PAIRING_UNCLEAR], [names.PAIRING_UNCLEAR]],
		)


class GrossTotalTest(TestCase):
	"""Where the invoice number alone leaves the pairing open, the gross total in the text of the PDF decides."""

	def test_a_pdf_that_names_two_invoices_and_the_gross_total_of_one_belongs_to_that_one(self):
		other = samples.cii("R-2027-0099").replace(b"1178.00", b"2380.00")
		for printed in ("1.178,00", "1,178.00", "1178.00", "1 178,00 EUR"):
			with self.subTest(printed=printed):
				pdf = text_pdf(f"Invoice R-2027-0042, see also R-2027-0099. Total {printed}")
				groups = bundle.pair(
					[item("f1", "a.pdf", pdf), item("f2", "b.xml", XML), item("f3", "c.xml", other)]
				)
				self.assertEqual(
					shape(groups), [[("f2", bundle.DATA), ("f1", bundle.VIEW)], [("f3", bundle.DATA)]]
				)
				self.assertEqual(codes(groups[0]), [names.PAIRED_BY_NUMBER_AND_TOTAL])

	def test_a_longer_amount_that_ends_like_the_total_is_not_the_total(self):
		other = samples.cii("R-2027-0099").replace(b"1178.00", b"2380.00")
		pdf = text_pdf("R-2027-0042 R-2027-0099 Total 11178.00 and 1178.005")
		groups = bundle.pair([item("f1", "a.pdf", pdf), item("f2", "b.xml", XML), item("f3", "c.xml", other)])
		self.assertEqual(len(groups), 3)

	def test_of_two_pdfs_that_name_one_invoice_the_one_with_its_total_belongs_to_it(self):
		groups = bundle.pair(
			[
				item("f1", "a.pdf", text_pdf("Delivery note for R-2027-0042")),
				item("f2", "b.pdf", text_pdf("Invoice R-2027-0042 total 1.178,00")),
				item("f3", "c.xml", XML),
			]
		)
		self.assertEqual(
			shape(groups), [[("f1", bundle.DOCUMENT)], [("f3", bundle.DATA), ("f2", bundle.VIEW)]]
		)
		self.assertEqual(codes(groups[1]), [names.PAIRED_BY_NUMBER_AND_TOTAL])

	def test_without_a_gross_total_in_the_e_invoice_the_total_decides_nothing(self):
		xml = XML.replace(b"<ram:GrandTotalAmount>1178.00</ram:GrandTotalAmount>", b"")
		pdf = text_pdf("Invoice R-2027-0042 total 1178.00")
		groups = bundle.pair([item("f1", "a.pdf", pdf), item("f2", "b.pdf", pdf), item("f3", "c.xml", xml)])
		self.assertEqual(len(groups), 3)
		self.assertEqual(codes(next(group for group in groups if group.data)), [names.PAIRING_UNCLEAR] * 2)


class UnreadableXmlTest(TestCase):
	def test_an_unreadable_xml_is_attached_to_the_pdf_it_came_with_and_named_with_its_reason(self):
		groups = bundle.pair(
			[item("f1", "invoice.pdf", samples.pdf()), item("f2", "invoice.xml", b"<nothing/>")]
		)
		self.assertEqual(shape(groups), [[("f1", bundle.DOCUMENT), ("f2", bundle.UNREADABLE_XML)]])
		self.assertEqual(codes(groups[0]), [names.XML_UNREADABLE])
		self.assertEqual(
			groups[0].notes[0]["params"], {"file": "invoice.xml", "reason": einvoice.NOT_AN_EINVOICE}
		)

	def test_an_unreadable_xml_without_a_pdf_is_a_document_of_its_own_with_its_reason(self):
		groups = bundle.pair([item("f1", "invoice.xml", b"not xml")])
		self.assertEqual(shape(groups), [[("f1", bundle.UNREADABLE_XML)]])
		self.assertEqual(groups[0].notes[0]["params"]["reason"], einvoice.NOT_XML)

	def test_with_several_pdfs_the_unreadable_xml_is_not_guessed_onto_one(self):
		groups = bundle.pair(
			[
				item("f1", "a.pdf", samples.pdf()),
				item("f2", "b.pdf", samples.pdf()),
				item("f3", "c.xml", b"<x/>"),
			]
		)
		self.assertEqual(len(groups), 3)
		self.assertEqual(shape(groups)[2], [("f3", bundle.UNREADABLE_XML)])

	def test_an_unreadable_xml_beside_a_good_one_does_not_hide_the_good_one(self):
		groups = bundle.pair([item("f1", "good.xml", XML), item("f2", "bad.xml", b"<x/>")])
		self.assertEqual(shape(groups), [[("f1", bundle.DATA)], [("f2", bundle.UNREADABLE_XML)]])
