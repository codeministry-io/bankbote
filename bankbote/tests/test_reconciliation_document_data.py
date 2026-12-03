"""The data of a document without a bench: the answer of a provider and what is refused of it, the data of a posted
document, the differences from an e-invoice and the order in which the sources count."""

import copy
import dataclasses
import re
from datetime import date
from decimal import Decimal
from pathlib import Path
from unittest import TestCase

from bankbote.reconciliation import document_data as dd
from bankbote.reconciliation import einvoice
from bankbote.tests import einvoice_samples as samples

ANSWER = {
	"source": "Scan reader 2",
	"confidence": "Read from a scan; check the amounts.",
	"type_code": "380",
	"number": "S-77",
	"issue_date": "2027-01-20",
	"currency": "EUR",
	"order_reference": "PO-1",
	"preceding": [{"number": "S-70", "date": "2027-01-02"}],
	"seller": {
		"name": "Scanned Seller GmbH",
		"vat_id": "DE111111111",
		"address": ["Beispielweg 1", "10115 Berlin"],
	},
	"buyer": {"name": "Beispiel Handel AG"},
	"lines": [
		{
			"position": "1",
			"item": "Consulting",
			"quantity": "2.5",
			"unit": "HUR",
			"unit_price": "80",
			"line_net": "200",
			"vat_category": "S",
			"vat_rate": "19",
			"adjustments": [{"charge": True, "amount": "5"}],
		}
	],
	"adjustments": [{"amount": "10", "reason": "Early order"}],
	"vat": [{"category": "S", "rate": "19", "taxable_amount": "190", "tax_amount": "36.10"}],
	"totals": {"net": "190", "vat": "36.10", "gross": "226.10", "due": "226.10"},
	"payment": {
		"means_code": "30",
		"due_date": "2027-02-19",
		"credit_transfers": [{"iban": "de33 1234 5678 0000 0000 04", "bic": "EXAMPLEXXX"}],
		"direct_debit": {"mandate": "M-1", "debited_account": "DE60123456780000000003"},
		"discounts": [{"days": "10", "percent": "2", "until": "2027-01-30"}],
	},
	"notes": ["Handwritten: paid cash"],
}


def fitted(**changes: object) -> dict | None:
	return dd.fit({**copy.deepcopy(ANSWER), **changes})


class FitTest(TestCase):
	def test_an_answer_becomes_the_data_of_a_document(self):
		data = fitted()
		assert data is not None
		self.assertEqual((data["source"], data["label"]), ("provider", "Scan reader 2"))
		self.assertEqual(data["confidence"], "Read from a scan; check the amounts.")
		self.assertEqual(
			(data["number"], data["issue_date"], data["type"]), ("S-77", "2027-01-20", "Invoice")
		)
		self.assertEqual(data["seller"]["name"], "Scanned Seller GmbH")
		self.assertEqual(data["preceding"], [{"number": "S-70", "date": "2027-01-02"}])

	def test_amounts_are_exact_texts_with_two_places_at_least_and_quantities_keep_theirs(self):
		data = fitted()
		assert data is not None
		line = data["lines"][0]
		self.assertEqual((line["unit_price"], line["line_net"], line["quantity"]), ("80.00", "200.00", "2.5"))
		self.assertEqual((line["unit_word"], line["adjustments"][0]["amount"]), ("hour", "5.00"))
		self.assertEqual(data["totals"]["gross"], "226.10")

	def test_an_iban_is_grouped_and_another_account_is_left_alone(self):
		data = fitted()
		assert data is not None
		self.assertEqual(data["payment"]["credit_transfers"][0]["iban"], "DE33 1234 5678 0000 0000 04")
		self.assertEqual(data["payment"]["direct_debit"]["debited_account"], "DE60 1234 5678 0000 0000 03")
		other = fitted(payment={"direct_debit": {"debited_account": " 12345-67 "}})
		assert other is not None
		self.assertEqual(other["payment"]["direct_debit"]["debited_account"], "12345-67")

	def test_the_words_of_the_codes_are_the_page_s_not_the_provider_s(self):
		data = fitted(type="Spoofed", payment={"means_code": "58", "means": "Spoofed"})
		assert data is not None
		self.assertEqual((data["type"], data["payment"]["means"]), ("Invoice", "SEPA credit transfer"))
		self.assertEqual(fitted(type_code="999")["type"], "")

	def test_the_word_of_a_vat_category_is_bankbote_s(self):
		data = fitted(
			lines=[{"vat_category": "AE", "vat_category_word": "Spoofed"}],
			adjustments=[{"vat_category": "Z"}],
		)
		assert data is not None
		self.assertEqual(data["lines"][0]["vat_category_word"], "Reverse charge")
		self.assertEqual(data["adjustments"][0]["vat_category_word"], "Zero rate")

	def test_what_the_provider_cannot_say_is_dropped(self):
		data = fitted(
			source_file="x.pdf",
			file="f-1",
			file_name="x.pdf",
			syntax="cii",
			differences=[{"subject": "gross"}],
			unknown={"deep": 1},
			seller={"name": "Named", "extra": "dropped"},
		)
		assert data is not None
		self.assertEqual(
			(data["file"], data["file_name"], data["syntax"], data["differences"]), ("", "", "", [])
		)
		self.assertNotIn("unknown", data)
		self.assertNotIn("extra", data["seller"])

	def test_an_answer_that_says_there_is_no_data(self):
		self.assertIsNone(dd.fit(None))
		self.assertIsNone(dd.fit({"source": "Scan reader 2", "confidence": "Nothing found."}))

	def test_empty_and_missing_parts_are_left_out(self):
		self.assertIsNone(dd.fit({"source": "S", "number": None, "notes": None, "seller": None, "lines": []}))

	def test_a_null_text_is_empty_and_a_blank_one_too(self):
		data = dd.fit({"source": "S", "number": "  ", "currency": None, "order_reference": "A"})
		assert data is not None
		self.assertEqual((data["number"], data["currency"], data["order_reference"]), ("", "", "A"))

	def test_an_answer_that_does_not_have_the_structure_is_refused(self):
		wrong = {
			"not a mapping": "text",
			"a list": [1],
			"no label": {"number": "S-1"},
			"blank label": {"source": " ", "number": "S-1"},
			"label too long": {"source": "x" * (dd.MAX_LABEL + 1), "number": "S-1"},
			"label of another type": {"source": 3, "number": "S-1"},
			"confidence of another type": {"source": "S", "number": "S-1", "confidence": 3},
			"confidence too long": {
				"source": "S",
				"number": "S-1",
				"confidence": "x" * (dd.MAX_CONFIDENCE + 1),
			},
			"text of another type": {"source": "S", "number": 12},
			"text too long": {"source": "S", "number": "x" * (dd.MAX_TEXT + 1)},
			"amount that is none": {"source": "S", "totals": {"gross": "12,50"}},
			"amount as a number": {"source": "S", "totals": {"gross": 12.5}},
			"quantity that is none": {"source": "S", "lines": [{"quantity": "two"}]},
			"date that is none": {"source": "S", "issue_date": "20270120"},
			"date that does not exist": {"source": "S", "issue_date": "2027-02-30"},
			"flag of another type": {"source": "S", "adjustments": [{"charge": "yes"}]},
			"list of another type": {"source": "S", "notes": "one note"},
			"list of a mapping": {"source": "S", "lines": {"a": 1}},
			"entry of another type": {"source": "S", "lines": ["one line"]},
			"nested of another type": {"source": "S", "seller": "Seller"},
			"too many lines": {"source": "S", "lines": [{}] * (dd.MAX_LINES + 1)},
			"too many notes": {"source": "S", "notes": ["n"] * (dd.MAX_ROWS + 1)},
		}
		for reason, answer in wrong.items():
			with self.subTest(reason=reason), self.assertRaises(dd.Misfit):
				dd.fit(answer)

	def test_the_limits_are_met_exactly(self):
		lines = [{"item": "x" * dd.MAX_TEXT}] * dd.MAX_LINES
		data = dd.fit({"source": "S" * dd.MAX_LABEL, "lines": lines, "notes": ["n"] * dd.MAX_ROWS})
		assert data is not None
		self.assertEqual((len(data["lines"]), len(data["notes"])), (dd.MAX_LINES, dd.MAX_ROWS))


class CountryTest(TestCase):
	def test_a_provider_gives_the_code_and_bankbote_the_name(self):
		data = dd.fit({"source": "S", "seller": {"name": "A", "country": "lu", "country_name": "Spoofed"}})
		assert data is not None
		self.assertEqual((data["seller"]["country"], data["seller"]["country_name"]), ("LU", ""))

	def test_the_codes_of_a_document(self):
		data = dd.fit({"source": "S", "seller": {"country": "DE"}, "buyer": {"country": " lu "}, "payee": {}})
		assert data is not None
		self.assertEqual(dd.country_codes(data), {"DE", "LU"})
		self.assertEqual(dd.country_codes({"seller": None, "buyer": None, "payee": None}), set())

	def test_the_names_are_filled_in_and_a_code_without_a_name_keeps_none(self):
		data = dd.fit({"source": "S", "seller": {"country": "DE"}, "buyer": {"country": "ZZ"}})
		assert data is not None
		named = dd.with_country_names(data, {"DE": "Deutschland"})
		self.assertEqual(
			(named["seller"]["country_name"], named["buyer"]["country_name"]), ("Deutschland", "")
		)
		self.assertEqual(data["seller"]["country_name"], "")
		self.assertEqual(
			dd.with_country_names({"seller": None, "buyer": None, "payee": None}, {}),
			{"seller": None, "buyer": None, "payee": None},
		)

	def test_a_malformed_country_is_refused(self):
		for wrong in ("D", "DEU", "1E", "D E"):
			with self.subTest(code=wrong), self.assertRaises(dd.Misfit):
				dd.fit({"source": "S", "seller": {"country": wrong}})


class DescribedTest(TestCase):
	def test_a_provider_of_interface_1_that_names_its_app(self):
		self.assertTrue(dd.described({"app": "scan_reader", "interface": 1}))
		self.assertTrue(dd.described({"app": " scan_reader ", "interface": 1, "version": "1.0"}))

	def test_anything_else_is_not_used(self):
		for description in (
			None,
			"scan_reader",
			{},
			{"interface": 1},
			{"app": "", "interface": 1},
			{"app": "  ", "interface": 1},
			{"app": 3, "interface": 1},
			{"app": "scan_reader"},
			{"app": "scan_reader", "interface": 2},
			{"app": "scan_reader", "interface": "1"},
			{"app": "scan_reader", "interface": True},
			{"app": "scan_reader", "interface": 1.0},
		):
			with self.subTest(description=description):
				self.assertFalse(dd.described(description))

	def test_the_interface_is_named_in_one_place(self):
		self.assertEqual((dd.INTERFACE, dd.HOOK), (1, "bankbote_document_data_providers"))


class DerivedTest(TestCase):
	def test_every_code_of_the_lists_gets_its_word(self):
		for codes, words in (
			(dd.TYPE_WORDS, "type"),
			(dd.MEANS_WORDS, "means"),
			(dd.CATEGORY_WORDS, "category_word"),
		):
			for code, word in codes.items():
				with self.subTest(list=words, code=code):
					self.assertTrue(word)
		self.assertEqual(sorted(dd.TEXTS), sorted(set(dd.TEXTS)))
		self.assertIn("piece", dd.TEXTS)
		self.assertIn("Credit note", dd.TEXTS)


def invoice(doctype: str = "Sales Invoice", **changes: object) -> dict:
	values = {
		"name": "RE-2027-0042",
		"company": "Example GmbH",
		"customer": "10001",
		"customer_name": "Example Customer",
		"supplier": "70002",
		"supplier_name": "Example Supplier",
		"bill_no": "R-2027-0042",
		"bill_date": date(2027, 1, 15),
		"posting_date": date(2027, 1, 16),
		"due_date": date(2027, 2, 14),
		"po_no": "PO-2027-11",
		"currency": "EUR",
		"net_total": 1000.0,
		"total_taxes_and_charges": 190.0,
		"grand_total": 1190.0,
		"total_advance": 0.0,
		"rounding_adjustment": 0.0,
		"outstanding_amount": 1190.0,
		"discount_amount": 0.0,
		"is_return": 0,
	}
	return {**values, **changes}


ITEMS = [
	{"idx": 1, "item_name": "Consulting", "qty": 10.0, "uom": "Hour", "rate": 100.0, "amount": 1000.0},
	{"idx": 2, "item_name": "", "item_code": "BOOK", "qty": 1, "uom": "", "rate": 0.125, "amount": 0.125},
]
TAXES = [
	{
		"description": "VAT 19 %",
		"account_head": "3806 - VAT - EX",
		"rate": 19.0,
		"tax_amount": 190.0,
		"charge_type": "On Net Total",
	},
	{
		"description": "",
		"account_head": "Freight - EX",
		"rate": 0.0,
		"tax_amount": 5.0,
		"charge_type": "Actual",
	},
]


class PostedTest(TestCase):
	def test_a_sales_invoice(self):
		data = dd.posted("Sales Invoice", invoice(), ITEMS, TAXES)
		assert data is not None
		self.assertEqual(
			(data["source"], data["type_code"], data["type"]), ("posted_document", "380", "Invoice")
		)
		self.assertEqual(
			(data["number"], data["issue_date"], data["posting_date"]),
			("RE-2027-0042", "2027-01-16", "2027-01-16"),
		)
		self.assertEqual(
			(data["seller"]["name"], data["buyer"]["name"]), ("Example GmbH", "Example Customer")
		)
		self.assertEqual(data["buyer"]["identifiers"], ["10001"])
		self.assertEqual((data["order_reference"], data["currency"]), ("PO-2027-11", "EUR"))
		self.assertEqual(data["payment"]["due_date"], "2027-02-14")

	def test_a_purchase_invoice_carries_the_suppliers_number_and_date(self):
		data = dd.posted("Purchase Invoice", invoice(), ITEMS, TAXES)
		assert data is not None
		self.assertEqual(
			(data["number"], data["issue_date"], data["posting_date"]),
			("R-2027-0042", "2027-01-15", "2027-01-16"),
		)
		self.assertEqual(
			(data["seller"]["name"], data["buyer"]["name"]), ("Example Supplier", "Example GmbH")
		)
		self.assertEqual(data["order_reference"], "")

	def test_the_lines_the_taxes_and_the_totals(self):
		data = dd.posted("Sales Invoice", invoice(), ITEMS, TAXES)
		assert data is not None
		first, second = data["lines"]
		self.assertEqual(
			(
				first["position"],
				first["item"],
				first["quantity"],
				first["unit"],
				first["unit_price"],
				first["line_net"],
			),
			("1", "Consulting", "10", "Hour", "100.00", "1000.00"),
		)
		self.assertEqual((second["item"], second["unit_price"], second["quantity"]), ("BOOK", "0.125", "1"))
		self.assertEqual(
			[
				(row["description"], row["rate"], row["taxable_amount"], row["tax_amount"])
				for row in data["vat"]
			],
			[("VAT 19 %", "19.00", "1000.00", "190.00"), ("Freight - EX", "", "", "5.00")],
		)
		self.assertEqual(data["totals"]["gross"], "1190.00")
		self.assertEqual(
			(data["totals"]["net"], data["totals"]["vat"], data["totals"]["due"]),
			("1000.00", "190.00", "1190.00"),
		)
		self.assertEqual((data["totals"]["prepaid"], data["totals"]["rounding"]), ("", ""))

	def test_a_tax_row_shows_the_rate_and_base_erpnext_computed_per_item(self):
		# A chart that keeps its rates in Item Tax Templates: every row of the template carries rate 0, and ERPNext
		# writes the rate and the base of each row and item into its item-wise tax details, in company currency.
		row = {"rate": 0.0, "charge_type": "On Net Total"}
		taxes = [
			row
			| {
				"description": "Input 19",
				"tax_amount": 19.0,
				"computed": [{"rate": 19.0, "taxable_amount": 200.0}],
			},
			row
			| {
				"description": "Input 7",
				"tax_amount": 3.5,
				"computed": [{"rate": 7.0, "taxable_amount": 100.0}],
			},
			row
			| {
				"description": "Owed 19",
				"tax_amount": 19.0,
				"computed": [{"rate": 19.0, "taxable_amount": -200.0}],
			},
			row
			| {
				"description": "Both",
				"tax_amount": 22.5,
				"computed": [{"rate": 19.0, "taxable_amount": 200.0}, {"rate": 7.0, "taxable_amount": 100.0}],
			},
			row | {"description": "Not applied", "tax_amount": 0.0, "computed": []},
		]
		data = dd.posted("Purchase Invoice", invoice(net_total=150.0, conversion_rate=2.0), ITEMS, taxes)
		assert data is not None
		self.assertEqual(
			[(row["rate"], row["taxable_amount"], row["tax_amount"]) for row in data["vat"]],
			[
				("19.00", "100.00", "19.00"),
				("7.00", "50.00", "3.50"),
				("19.00", "100.00", "19.00"),
				("", "150.00", "22.50"),
				("", "150.00", "0.00"),
			],
		)

	def test_an_advance_a_rounding_and_a_discount_show_when_they_are_not_zero(self):
		data = dd.posted(
			"Purchase Invoice",
			invoice(total_advance=100.0, rounding_adjustment=-0.01, discount_amount=25.0),
			[],
			[],
		)
		assert data is not None
		self.assertEqual((data["totals"]["prepaid"], data["totals"]["rounding"]), ("100.00", "-0.01"))
		self.assertEqual(data["adjustments"], [dataclasses.asdict(dd.AdjustmentData(amount="25.00"))])

	def test_a_return_is_a_credit_note(self):
		data = dd.posted("Sales Invoice", invoice(is_return=1), [], [])
		assert data is not None
		self.assertEqual((data["type_code"], data["type"]), ("381", "Credit note"))

	def test_a_document_with_little_in_it(self):
		data = dd.posted(
			"Purchase Invoice",
			{
				"name": "PI-1",
				"company": "Example GmbH",
				"bill_date": None,
				"posting_date": "2027-01-16",
				"due_date": None,
			},
			[],
			[],
		)
		assert data is not None
		self.assertEqual(
			(data["number"], data["issue_date"], data["posting_date"], data["payment"]),
			("", "", "2027-01-16", None),
		)
		self.assertEqual(
			(data["buyer"]["name"], data["seller"]["name"], data["seller"]["identifiers"]),
			("Example GmbH", "", []),
		)
		self.assertEqual(data["totals"]["gross"], "")

	def test_a_document_with_more_items_than_the_limit_has_no_data(self):
		items = [{"idx": index} for index in range(dd.MAX_LINES)]
		self.assertEqual(len(dd.posted("Sales Invoice", invoice(), items, [])["lines"]), dd.MAX_LINES)
		self.assertIsNone(dd.posted("Sales Invoice", invoice(), [*items, {"idx": 0}], []))

	def test_no_data_of_a_payment_or_a_journal_entry(self):
		for doctype in ("Payment Entry", "Journal Entry"):
			with self.subTest(doctype=doctype):
				self.assertIsNone(dd.posted(doctype, invoice(), ITEMS, TAXES))

	def test_amounts_arrive_as_floats_and_decimals(self):
		data = dd.posted("Sales Invoice", invoice(grand_total=Decimal("1190.5")), [], [])
		assert data is not None
		self.assertEqual(data["totals"]["gross"], "1190.50")


class DifferencesTest(TestCase):
	def setUp(self):
		self.einvoice = einvoice.read(samples.cii("R-2027-0042")).data
		assert self.einvoice is not None

	def posted(self, **changes: object) -> dict:
		return dd.comparable("Purchase Invoice", invoice(**{"grand_total": 1178.0, **changes}))

	def test_the_comparable_values_of_a_posted_document(self):
		self.assertEqual(
			dd.comparable("Purchase Invoice", invoice()),
			{"number": "R-2027-0042", "gross": "1190.00", "currency": "EUR"},
		)
		self.assertEqual(dd.comparable("Sales Invoice", invoice())["number"], "RE-2027-0042")
		self.assertEqual(
			dd.comparable("Purchase Invoice", {"bill_no": None}), {"number": "", "gross": "", "currency": ""}
		)

	def test_nothing_differs_when_number_and_gross_agree(self):
		self.assertEqual(dd.differences(self.einvoice, self.posted()), [])

	def test_a_number_that_differs(self):
		found = dd.differences(self.einvoice, self.posted(bill_no="R-2027-0043"))
		self.assertEqual(found, [{"subject": "number", "posted": "R-2027-0043", "document": "R-2027-0042"}])

	def test_a_gross_amount_that_differs(self):
		found = dd.differences(self.einvoice, dd.comparable("Purchase Invoice", invoice(grand_total=1179.0)))
		self.assertEqual(found, [{"subject": "gross", "posted": "1179.00", "document": "1178.00"}])

	def test_both_differ(self):
		found = dd.differences(self.einvoice, self.posted(bill_no="X", grand_total=1.0))
		self.assertEqual([item["subject"] for item in found], ["number", "gross"])

	def test_a_side_that_gives_nothing_is_not_compared(self):
		self.assertEqual(dd.differences(self.einvoice, self.posted(bill_no="")), [])
		silent = dict(self.einvoice, number="", totals={"gross": ""})
		self.assertEqual(
			dd.differences(silent, dd.comparable("Purchase Invoice", invoice(bill_no="Z", grand_total=9.0))),
			[],
		)
		self.assertEqual(dd.differences({}, dd.comparable("Purchase Invoice", invoice())), [])

	def test_amounts_in_two_currencies_are_not_compared(self):
		self.assertEqual(dd.differences(self.einvoice, self.posted(currency="USD")), [])

	def test_a_number_is_compared_without_the_blanks_around_it(self):
		spaced = dict(self.einvoice, number=" R-2027-0042 ")
		self.assertEqual(dd.differences(spaced, self.posted()), [])


class ChooseTest(TestCase):
	def test_the_e_invoice_wins_over_a_provider_and_that_over_the_posted_document(self):
		einvoice_data, provider, posted = (
			{"source": "e_invoice"},
			{"source": "provider"},
			{"source": "posted_document"},
		)
		self.assertIs(dd.choose(einvoice_data, provider, posted), einvoice_data)
		self.assertIs(dd.choose(None, provider, posted), provider)
		self.assertIs(dd.choose(None, None, posted), posted)
		self.assertIsNone(dd.choose(None, None, None))


def sheet(lines: list[dd.LineData], **totals: str) -> dict:
	"""The data of an invented e-invoice with the given lines, as the page receives it."""
	return dd.finish(
		dd.DocumentData(
			source=dd.E_INVOICE,
			currency="EUR",
			lines=lines,
			totals=dd.TotalsData(net="100.00", **totals),
		)
	)


def line(**changes: object) -> dd.LineData:
	values = {"item": "Widget", "quantity": "1", "unit_price": "5.00", "line_net": "0.00"}
	return dd.LineData(**{**values, **changes})


class LineAdjustmentTest(TestCase):
	def test_a_line_allowance_gets_its_percentage_from_price_and_quantity(self):
		data = sheet([line(adjustments=[dd.AdjustmentData(amount="5.00", reason="Rabatt")])])
		(adjustment,) = data["lines"][0]["adjustments"]
		self.assertEqual((adjustment["amount"], adjustment["percent"]), ("5.00", "100"))
		self.assertEqual((adjustment["base_amount"], adjustment["reason"]), ("5.00", "Rabatt"))

	def test_the_base_is_the_price_times_the_quantity_for_the_quantity_the_price_is_for(self):
		priced = line(
			quantity="250",
			unit_price="10.00",
			price_base_quantity="100",
			adjustments=[dd.AdjustmentData(amount="2.50")],
		)
		(adjustment,) = sheet([priced])["lines"][0]["adjustments"]
		self.assertEqual((adjustment["base_amount"], adjustment["percent"]), ("25.00", "10"))

	def test_the_base_the_document_gives_is_used_before_price_and_quantity(self):
		given = dd.AdjustmentData(amount="25.00", base_amount="200.00")
		(adjustment,) = sheet([line(adjustments=[given])])["lines"][0]["adjustments"]
		self.assertEqual((adjustment["base_amount"], adjustment["percent"]), ("200.00", "12.5"))

	def test_a_percentage_the_document_gives_is_kept(self):
		given = dd.AdjustmentData(amount="5.00", percent="7")
		(adjustment,) = sheet([line(adjustments=[given])])["lines"][0]["adjustments"]
		self.assertEqual((adjustment["base_amount"], adjustment["percent"]), ("", "7"))

	def test_a_charge_gets_its_percentage_too(self):
		given = dd.AdjustmentData(charge=True, amount="1.50")
		(adjustment,) = sheet([line(unit_price="30.00", adjustments=[given])])["lines"][0]["adjustments"]
		self.assertEqual((adjustment["charge"], adjustment["percent"]), (True, "5"))

	def test_a_percentage_that_is_not_exact_is_left_out(self):
		given = dd.AdjustmentData(amount="1.00")
		(adjustment,) = sheet([line(unit_price="3.00", adjustments=[given])])["lines"][0]["adjustments"]
		self.assertEqual((adjustment["percent"], adjustment["base_amount"]), ("", ""))

	def test_a_price_for_no_quantity_has_no_percentage(self):
		given = dd.AdjustmentData(amount="1.00")
		priced = line(price_base_quantity="0", adjustments=[given])
		(adjustment,) = sheet([priced])["lines"][0]["adjustments"]
		self.assertEqual(adjustment["percent"], "")

	def test_a_line_without_a_price_has_no_percentage(self):
		given = dd.AdjustmentData(amount="1.00")
		(adjustment,) = sheet([line(unit_price="", adjustments=[given])])["lines"][0]["adjustments"]
		self.assertEqual(adjustment["percent"], "")

	def test_the_totals_say_how_much_of_the_net_amount_is_line_discounts_and_line_charges(self):
		lines = [
			line(
				adjustments=[dd.AdjustmentData(amount="5.00"), dd.AdjustmentData(charge=True, amount="1.25")]
			),
			line(adjustments=[dd.AdjustmentData(amount="0.75")]),
		]
		totals = sheet(lines)["totals"]
		self.assertEqual((totals["line_allowances"], totals["line_charges"]), ("5.75", "1.25"))
		self.assertEqual(totals["net"], "100.00")

	def test_the_allowances_of_the_document_are_not_part_of_the_line_sums(self):
		data = dd.finish(
			dd.DocumentData(
				lines=[line()],
				adjustments=[dd.AdjustmentData(amount="10.00")],
				totals=dd.TotalsData(allowances="10.00"),
			)
		)
		self.assertEqual((data["totals"]["line_allowances"], data["totals"]["line_charges"]), ("", ""))
		self.assertEqual(data["totals"]["allowances"], "10.00")

	def test_a_provider_cannot_set_the_sums(self):
		data = fitted(totals={"net": "190", "line_allowances": "99"})
		assert data is not None
		self.assertEqual(data["totals"]["line_allowances"], "")

	def test_a_document_without_an_adjustment_is_as_before(self):
		data = sheet([line(line_net="5.00")])
		self.assertEqual(data["lines"][0]["adjustments"], [])
		self.assertEqual((data["totals"]["line_allowances"], data["totals"]["line_charges"]), ("", ""))
		plain = dataclasses.asdict(line(line_net="5.00"))
		self.assertEqual(data["lines"][0], plain | {"unit_word": "", "vat_category_word": ""})

	def test_no_totals_no_sums(self):
		data = dd.finish(dd.DocumentData(lines=[line(adjustments=[dd.AdjustmentData(amount="5.00")])]))
		self.assertIsNone(data["totals"])


DISCOUNTED_ITEMS = [
	{
		"idx": 1,
		"item_name": "Widget",
		"qty": 2.0,
		"uom": "Nos",
		"price_list_rate": 10.0,
		"discount_percentage": 10.0,
		"discount_amount": 1.0,
		"rate": 9.0,
		"amount": 18.0,
	},
	{
		"idx": 2,
		"item_name": "Gadget",
		"qty": 1,
		"uom": "Nos",
		"rate": 4.5,
		"amount": 4.5,
		"discount_amount": 0.5,
	},
	{
		"idx": 3,
		"item_name": "Plain",
		"qty": 1,
		"uom": "Nos",
		"rate": 3.0,
		"amount": 3.0,
		"discount_amount": 0.0,
	},
	{
		"idx": 4,
		"item_name": "Listed",
		"qty": 4,
		"uom": "Nos",
		"price_list_rate": 2.5,
		"rate": 2.0,
		"amount": 8.0,
	},
]


class PostedItemDiscountTest(TestCase):
	def lines(self) -> list[dict]:
		data = dd.posted("Sales Invoice", invoice(), DISCOUNTED_ITEMS, [])
		assert data is not None
		return data["lines"]

	def test_the_list_price_is_the_unit_price_and_the_discount_is_the_line_s_own_adjustment(self):
		first = self.lines()[0]
		self.assertEqual((first["unit_price"], first["line_net"]), ("10.00", "18.00"))
		(adjustment,) = first["adjustments"]
		self.assertEqual(
			(adjustment["charge"], adjustment["amount"], adjustment["percent"], adjustment["base_amount"]),
			(False, "2.00", "10", "20.00"),
		)

	def test_without_a_list_price_it_is_the_rate_plus_the_discount(self):
		second = self.lines()[1]
		self.assertEqual((second["unit_price"], second["line_net"]), ("5.00", "4.50"))
		(adjustment,) = second["adjustments"]
		self.assertEqual((adjustment["amount"], adjustment["percent"]), ("0.50", "10"))

	def test_a_list_price_above_the_rate_is_a_discount_even_without_a_discount_amount(self):
		fourth = self.lines()[3]
		(adjustment,) = fourth["adjustments"]
		self.assertEqual(
			(fourth["unit_price"], adjustment["amount"], adjustment["percent"]), ("2.50", "2.00", "20")
		)

	def test_an_item_without_a_discount_is_as_before(self):
		third = self.lines()[2]
		self.assertEqual((third["unit_price"], third["adjustments"]), ("3.00", []))

	def test_the_totals_sum_the_item_discounts(self):
		data = dd.posted("Sales Invoice", invoice(), DISCOUNTED_ITEMS, [])
		assert data is not None
		self.assertEqual(data["totals"]["line_allowances"], "4.50")
		self.assertEqual(data["totals"]["line_charges"], "")

	def test_the_discount_of_the_whole_document_stays_its_own_row(self):
		data = dd.posted("Sales Invoice", invoice(discount_amount=25.0), DISCOUNTED_ITEMS, [])
		assert data is not None
		self.assertEqual([item["amount"] for item in data["adjustments"]], ["25.00"])
		self.assertEqual(data["totals"]["line_allowances"], "4.50")


class ItemFieldsTest(TestCase):
	def test_the_items_of_a_posted_document_are_read_with_their_discounts(self):
		"""document_sources imports Frappe, so its source is read as it is."""
		source = (Path(__file__).resolve().parents[1] / "reconciliation" / "document_sources.py").read_text(
			encoding="utf-8"
		)
		fields = re.search(r"^ITEM_FIELDS = \((.*?)^\)", source, re.MULTILINE | re.DOTALL)
		assert fields
		for name in ("price_list_rate", "discount_percentage", "discount_amount"):
			with self.subTest(field=name):
				self.assertIn(f'"{name}"', fields[1])
