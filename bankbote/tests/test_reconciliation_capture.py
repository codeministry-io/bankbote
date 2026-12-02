"""What the capture form is pre-filled with and where each value comes from, what a form must hold before it is
booked, the tax rows of an invoice with several tax templates, the difference to the bank transaction and the
digest of what was shown: capture.py, without Frappe, with an invented e-invoice."""

from datetime import date
from decimal import Decimal
from typing import ClassVar
from unittest import TestCase

from bankbote.reconciliation import capture, einvoice
from bankbote.reconciliation import capture_names as names
from bankbote.reconciliation.capture import Invoice, Line
from bankbote.tests import einvoice_samples as samples

ROW = {"amount": Decimal("1100.00")}
NOTHING = {}
LAST = {"expense_account": "6300 - Software - EX", "cost_center": "Main - EX", "taxes_and_charges": "VAT 19"}
TEMPLATES = [
	{"name": "VAT 19", "rate": Decimal("19")},
	{"name": "VAT 7", "rate": Decimal("7")},
	{"name": "VAT 0", "rate": Decimal("0")},
]


def data(content: bytes | None = None) -> dict:
	return einvoice.read(content or samples.cii()).data


def document(**changes) -> dict:
	return {
		"id": "f1",
		"title": "invoice.pdf",
		"files": [{"name": "f1"}],
		"data": None,
		"notes": [],
	} | changes


def form(**changes) -> dict:
	values = {
		"document": document(),
		"row": ROW,
		"company_currency": "EUR",
		"suppliers": NOTHING,
		"last_invoice": None,
		"templates": TEMPLATES,
	}
	return capture.prefill(**(values | changes))


def origins(fields: dict) -> dict:
	return {name: field["origin"] for name, field in fields.items()}


class ValueTest(TestCase):
	def test_a_value_nobody_gave_has_no_origin(self):
		self.assertEqual(capture.value("", names.FROM_ROW), {"value": "", "origin": ""})
		self.assertEqual(capture.value(None, names.FROM_ROW), {"value": "", "origin": ""})
		self.assertEqual(capture.value("x", names.FROM_ROW), {"value": "x", "origin": "row"})


class PrefillFromTheRowTest(TestCase):
	def test_without_an_e_invoice_the_row_gives_the_amount_as_the_one_line_with_tax_in_it(self):
		result = form()
		self.assertEqual(result["tax_included"], True)
		self.assertEqual(len(result["lines"]), 1)
		line = result["lines"][0]
		self.assertEqual(line["amount"], {"value": "1100.00", "origin": "row"})
		self.assertEqual(
			(line["description"], line["account"]), (capture.value("", ""), capture.value("", ""))
		)
		self.assertEqual(result["expected_gross"], None)
		self.assertEqual(result["stop"], None)
		self.assertEqual(origins(result["fields"]), dict.fromkeys(result["fields"], ""))

	def test_the_one_supplier_named_like_the_counterparty_comes_from_the_row(self):
		result = form(suppliers={"named": "Muster Supplier"})
		self.assertEqual(result["fields"]["supplier"], {"value": "Muster Supplier", "origin": "row"})
		self.assertEqual(result["notes"], [])

	def test_the_last_invoice_of_the_supplier_gives_account_cost_center_and_tax_template(self):
		result = form(last_invoice=LAST)
		line = result["lines"][0]
		self.assertEqual(line["account"], {"value": "6300 - Software - EX", "origin": "last_invoice"})
		self.assertEqual(line["tax_template"], {"value": "VAT 19", "origin": "last_invoice"})
		self.assertEqual(result["fields"]["cost_center"], {"value": "Main - EX", "origin": "last_invoice"})

	def test_a_template_of_the_last_invoice_the_company_no_longer_offers_is_not_used(self):
		result = form(last_invoice=LAST | {"taxes_and_charges": "VAT 16"})
		self.assertEqual(result["lines"][0]["tax_template"], capture.value("", ""))

	def test_the_document_carries_its_files_and_title(self):
		result = form(document=document(files=[{"name": "f1"}, {"name": "f2"}]))
		self.assertEqual((result["id"], result["title"], len(result["files"])), ("f1", "invoice.pdf", 2))
		self.assertEqual(form(document={"id": "f9", "data": None})["title"], "f9")


class PrefillFromTheEInvoiceTest(TestCase):
	def setUp(self):
		self.result = form(
			document=document(data=data()),
			suppliers={"e_invoice": "Muster Software"},
			last_invoice=LAST,
		)

	def test_number_dates_and_supplier_come_from_the_e_invoice(self):
		fields = self.result["fields"]
		self.assertEqual(fields["bill_no"], {"value": "R-2027-0042", "origin": "e_invoice"})
		self.assertEqual(fields["bill_date"], {"value": "2027-01-15", "origin": "e_invoice"})
		self.assertEqual(fields["due_date"], {"value": "2027-02-14", "origin": "e_invoice"})
		self.assertEqual(fields["supplier"], {"value": "Muster Software", "origin": "e_invoice"})

	def test_a_line_per_rate_of_the_vat_breakdown_with_its_net_amount_and_what_it_names(self):
		lines = self.result["lines"]
		self.assertEqual(
			[(line["amount"]["value"], line["rate"], line["description"]["value"]) for line in lines],
			[("900.00", "19.00", "Consulting"), ("100.00", "7", "Handbook")],
		)
		self.assertEqual([line["amount"]["origin"] for line in lines], ["e_invoice", "e_invoice"])
		self.assertEqual(self.result["tax_included"], False)
		self.assertEqual(self.result["expected_gross"], "1178.00")

	def test_the_template_is_the_last_invoices_where_it_fits_the_rate_and_the_one_of_that_rate_otherwise(
		self,
	):
		self.assertEqual(
			[line["tax_template"] for line in self.result["lines"]],
			[
				{"value": "VAT 19", "origin": "last_invoice"},
				{"value": "VAT 7", "origin": "e_invoice"},
			],
		)

	def test_the_account_is_the_last_invoices_on_every_line(self):
		self.assertEqual(
			[line["account"] for line in self.result["lines"]],
			[{"value": "6300 - Software - EX", "origin": "last_invoice"}] * 2,
		)

	def test_a_new_supplier_has_no_account_yet(self):
		result = form(document=document(data=data()), last_invoice=None)
		self.assertEqual(result["lines"][0]["account"], capture.value("", ""))
		self.assertEqual(result["fields"]["cost_center"], capture.value("", ""))

	def test_the_seller_of_the_e_invoice_wins_over_the_party_erpnext_suggested_and_the_difference_is_said(
		self,
	):
		result = form(
			document=document(data=data()),
			suppliers={"party": "Paid Supplier", "e_invoice": "Muster Software"},
		)
		self.assertEqual(result["fields"]["supplier"], {"value": "Muster Software", "origin": "e_invoice"})
		self.assertEqual([note["code"] for note in result["notes"]], [names.PARTY_OVERRULED])
		self.assertEqual(
			result["notes"][0]["params"], {"party": "Paid Supplier", "supplier": "Muster Software"}
		)

	def test_the_same_supplier_from_the_party_and_the_e_invoice_is_no_difference(self):
		result = form(
			document=document(data=data()),
			suppliers={"party": "Muster Software", "e_invoice": "Muster Software"},
		)
		self.assertEqual(result["notes"], [])
		self.assertEqual(result["fields"]["supplier"]["origin"], "e_invoice")

	def test_the_notes_of_the_bundle_stay(self):
		note = {"code": "x", "template": "t", "params": {}}
		self.assertEqual(form(document=document(data=data(), notes=[note]))["notes"][0], note)

	def test_an_invoice_without_a_vat_breakdown_is_one_line_with_its_net_total(self):
		bare = {"number": "N-1", "totals": {"net": "80.00", "gross": "95.20"}, "lines": [], "vat": []}
		result = form(document=document(data=bare))
		self.assertEqual(
			[
				(line["amount"]["value"], line["description"]["value"], line["rate"])
				for line in result["lines"]
			],
			[("80.00", "N-1", "")],
		)
		self.assertEqual(result["expected_gross"], "95.20")

	def test_the_net_of_the_lines_is_the_net_when_the_totals_name_no_net(self):
		bare = {"number": "N-1", "totals": {"lines_net": "70.00"}, "lines": [], "vat": []}
		self.assertEqual(form(document=document(data=bare))["lines"][0]["amount"]["value"], "70.00")

	def test_an_invoice_that_names_no_amount_has_no_line_and_no_expected_total(self):
		bare = {"number": "N-1", "totals": None, "lines": [], "vat": []}
		result = form(document=document(data=bare))
		self.assertEqual((result["lines"], result["expected_gross"]), ([], None))

	def test_the_expected_total_is_the_sum_of_the_breakdown_when_the_totals_give_none(self):
		bare = {
			"number": "N-1",
			"totals": {},
			"vat": [
				{"rate": "19", "taxable_amount": "100.00", "tax_amount": "19.00"},
				{"rate": "7", "taxable_amount": "10.00", "tax_amount": "0.70"},
			],
			"lines": [],
		}
		self.assertEqual(form(document=document(data=bare))["expected_gross"], "129.70")
		bare["vat"][1]["tax_amount"] = ""
		self.assertEqual(form(document=document(data=bare))["expected_gross"], None)

	def test_a_line_that_names_nothing_is_described_by_the_number_and_a_long_list_is_cut(self):
		many = {
			"number": "N-1",
			"vat": [{"rate": "19", "taxable_amount": "10.00", "tax_amount": "1.90"}],
			"totals": {},
			"lines": [{"item": f"Item {number}", "vat_rate": "19"} for number in range(5)]
			+ [{"item": "", "description": "", "vat_rate": "19"}],
		}
		self.assertEqual(
			form(document=document(data=many))["lines"][0]["description"]["value"], "Item 0; Item 1; Item 2 …"
		)
		many["lines"] = [{"item": "", "vat_rate": "19"}]
		self.assertEqual(form(document=document(data=many))["lines"][0]["description"]["value"], "N-1")

	def test_a_rate_the_document_leaves_open_matches_no_template_by_rate(self):
		bare = {"number": "N-1", "vat": [], "totals": {"net": "10.00"}, "lines": []}
		result = form(document=document(data=bare), last_invoice=None)
		self.assertEqual(result["lines"][0]["tax_template"], capture.value("", ""))


class SupplierByEvidenceTest(TestCase):
	"""The supplier is chosen by evidence: the seller of the e-invoice, the one supplier whose bank account carries
	the row's IBAN, the party ERPNext's own matching suggested only where nothing speaks against it, the one
	supplier named like the counterparty. The last invoice follows the supplier chosen."""

	def chosen(self, **suppliers) -> tuple[dict, list[str]]:
		supplier, notes = capture.choose_supplier(suppliers)
		return supplier, [note["code"] for note in notes]

	def test_a_party_that_differs_from_the_owner_of_the_iban_gives_way_to_the_owner(self):
		result = form(suppliers={"party": "Guessed Supplier", "iban_owners": ["Owner Supplier"]})
		self.assertEqual(result["fields"]["supplier"], {"value": "Owner Supplier", "origin": "bank_account"})
		self.assertEqual([note["code"] for note in result["notes"]], [names.PARTY_OVERRULED])
		self.assertEqual(
			result["notes"][0]["params"], {"party": "Guessed Supplier", "supplier": "Owner Supplier"}
		)

	def test_a_party_that_differs_from_the_seller_of_the_e_invoice_gives_way_to_the_seller(self):
		self.assertEqual(
			self.chosen(party="Guessed Supplier", e_invoice="Muster Software"),
			({"value": "Muster Software", "origin": "e_invoice"}, [names.PARTY_OVERRULED]),
		)

	def test_a_party_without_other_evidence_is_pre_filled_as_erpnexts_suggestion(self):
		result = form(suppliers={"party": "Guessed Supplier"})
		self.assertEqual(
			result["fields"]["supplier"], {"value": "Guessed Supplier", "origin": "party_suggested"}
		)
		self.assertEqual([note["code"] for note in result["notes"]], [names.PARTY_SUGGESTED])
		self.assertEqual(result["notes"][0]["params"], {"party": "Guessed Supplier"})

	def test_a_party_the_name_of_the_counterparty_does_not_contradict_stays_the_suggestion(self):
		self.assertEqual(
			self.chosen(party="Guessed Supplier", named="Named Supplier"),
			({"value": "Guessed Supplier", "origin": "party_suggested"}, [names.PARTY_SUGGESTED]),
		)

	def test_a_row_without_a_party_takes_the_owner_of_the_iban_else_the_name_else_nothing(self):
		self.assertEqual(
			self.chosen(iban_owners=["Owner Supplier"], named="Named Supplier"),
			({"value": "Owner Supplier", "origin": "bank_account"}, []),
		)
		self.assertEqual(
			self.chosen(named="Named Supplier"), ({"value": "Named Supplier", "origin": "row"}, [])
		)
		self.assertEqual(self.chosen(), ({"value": "", "origin": ""}, []))

	def test_a_party_among_several_owners_of_the_iban_is_contradicted_and_nothing_is_pre_filled(self):
		supplier, notes = capture.choose_supplier(
			{"party": "Owner A", "iban_owners": ["Owner B", "Owner A"], "named": "Owner A"}
		)
		self.assertEqual(supplier, {"value": "", "origin": ""})
		self.assertEqual(
			[(note["code"], note["params"]) for note in notes],
			[
				(names.IBAN_OWNERS_SEVERAL, {"owners": "Owner A, Owner B"}),
				(names.PARTY_CONTRADICTED, {"party": "Owner A"}),
			],
		)

	def test_the_e_invoice_wins_over_the_owner_of_the_iban_and_the_difference_is_said(self):
		supplier, notes = capture.choose_supplier(
			{"e_invoice": "Muster Software", "iban_owners": ["Owner Supplier"]}
		)
		self.assertEqual(supplier, {"value": "Muster Software", "origin": "e_invoice"})
		self.assertEqual(
			[(note["code"], note["params"]) for note in notes],
			[(names.IBAN_OWNER_DIFFERS, {"owner": "Owner Supplier", "supplier": "Muster Software"})],
		)

	def test_sources_that_agree_say_nothing(self):
		self.assertEqual(
			self.chosen(
				e_invoice="Muster Software", iban_owners=["Muster Software"], party="Muster Software"
			),
			({"value": "Muster Software", "origin": "e_invoice"}, []),
		)
		self.assertEqual(
			self.chosen(iban_owners=["Owner Supplier"], party="Owner Supplier"),
			({"value": "Owner Supplier", "origin": "bank_account"}, []),
		)

	def test_the_sentences_name_each_supplier_by_its_name_with_its_id_behind_it(self):
		_supplier, notes = capture.choose_supplier(
			{
				"e_invoice": "70001",
				"iban_owners": ["70002"],
				"party": "70003",
				"titles": {"70001": "Muster Software", "70002": "Owner Supplier", "70003": "70003"},
			}
		)
		self.assertEqual(
			[note["params"] for note in notes],
			[
				{"owner": "Owner Supplier (70002)", "supplier": "Muster Software (70001)"},
				{"party": "70003", "supplier": "Muster Software (70001)"},
			],
		)


class SupplierLabelTest(TestCase):
	"""The form carries the label of the supplier it is pre-filled with, so the page can name the supplier under
	its field wherever the site shows link fields by their id."""

	def test_the_supplier_chosen_is_labelled_by_its_name_with_its_id_behind_it(self):
		titles = {"70006": "Muster Office Supply", "70002": "Muster Stationer"}
		self.assertEqual(
			form(suppliers={"iban_owners": ["70006"], "party": "70002", "titles": titles})["supplier_label"],
			"Muster Office Supply (70006)",
		)
		self.assertEqual(
			form(suppliers={"party": "70002", "titles": titles})["supplier_label"], "Muster Stationer (70002)"
		)
		self.assertEqual(
			form(suppliers={"e_invoice": "70006", "titles": titles})["supplier_label"],
			"Muster Office Supply (70006)",
		)

	def test_a_supplier_without_a_known_name_is_labelled_by_its_id_and_no_supplier_by_nothing(self):
		self.assertEqual(form(suppliers={"named": "Muster Supplier"})["supplier_label"], "Muster Supplier")
		self.assertEqual(
			form(suppliers={"named": "70009", "titles": {"70009": "70009"}})["supplier_label"], "70009"
		)
		self.assertEqual(form()["supplier_label"], "")


class PickTemplateTest(TestCase):
	def test_the_last_template_for_a_row_without_a_rate(self):
		self.assertEqual(capture.pick_template(None, LAST, TEMPLATES), ("VAT 19", "last_invoice"))

	def test_no_template_for_a_row_without_a_rate_and_without_a_last_invoice(self):
		self.assertEqual(capture.pick_template(None, None, TEMPLATES), ("", ""))

	def test_two_templates_of_one_rate_decide_nothing(self):
		templates = [*TEMPLATES, {"name": "VAT 19 b", "rate": Decimal("19")}]
		self.assertEqual(capture.pick_template(Decimal("19"), None, templates), ("", ""))

	def test_a_rate_without_a_template_decides_nothing(self):
		self.assertEqual(capture.pick_template(Decimal("16"), None, TEMPLATES), ("", ""))

	def test_zero_rate_finds_its_template(self):
		self.assertEqual(capture.pick_template(Decimal("0"), LAST, TEMPLATES), ("VAT 0", "e_invoice"))


class StopTest(TestCase):
	def test_a_document_in_another_currency_is_for_the_full_form(self):
		result = form(document=document(data=data() | {"currency": "USD"}))
		self.assertEqual(result["stop"]["code"], names.FOREIGN_CURRENCY)
		self.assertEqual(result["stop"]["params"], {"currency": "USD", "company_currency": "EUR"})

	def test_a_credit_note_is_for_the_full_form(self):
		for changes in ({"type_code": "381"}, {"type_code": "261"}, {"totals": {"gross": "-5.00"}}):
			with self.subTest(changes=changes):
				result = form(document=document(data=data() | changes))
				self.assertEqual(result["stop"]["code"], names.CREDIT_NOTE)

	def test_an_invoice_in_the_currency_of_the_company_is_none(self):
		self.assertEqual(form(document=document(data=data()))["stop"], None)

	def test_a_document_without_a_currency_or_a_total_is_none(self):
		self.assertEqual(form(document=document(data={"number": "N", "totals": None}))["stop"], None)


def values(**changes) -> dict:
	return {
		"supplier": "Muster Software",
		"bill_no": "R-1",
		"bill_date": "2027-01-15",
		"due_date": "2027-02-14",
		"tax_included": False,
		"cost_center": "Main - EX",
		"expected_gross": "119.00",
		"files": ["f1"],
		"lines": [
			{"description": "Work", "account": "6300 - EX", "amount": "100.00", "tax_template": "VAT 19"}
		],
	} | changes


class ParseTest(TestCase):
	def test_a_complete_form_is_an_invoice_with_exact_amounts(self):
		invoice, problems = capture.parse(values())
		self.assertEqual(problems, [])
		self.assertEqual(
			invoice,
			Invoice(
				supplier="Muster Software",
				bill_no="R-1",
				bill_date=date(2027, 1, 15),
				due_date=date(2027, 2, 14),
				tax_included=False,
				cost_center="Main - EX",
				lines=(Line("Work", "6300 - EX", Decimal("100.00"), "VAT 19"),),
				expected_gross=Decimal("119.00"),
				files=("f1",),
			),
		)

	def test_the_due_date_the_cost_center_and_the_expected_total_may_be_left_out(self):
		invoice, problems = capture.parse(
			values(due_date="", cost_center=None, expected_gross=None, files="x", tax_included=1)
		)
		self.assertEqual(problems, [])
		self.assertEqual(
			(
				invoice.due_date,
				invoice.cost_center,
				invoice.expected_gross,
				invoice.files,
				invoice.tax_included,
			),
			(None, "", None, (), True),
		)

	def test_an_empty_form_says_everything_that_is_missing_in_the_order_of_the_form(self):
		invoice, problems = capture.parse({})
		self.assertEqual(invoice, None)
		self.assertEqual(
			[problem["code"] for problem in problems],
			[names.SUPPLIER_MISSING, names.BILL_NO_MISSING, names.BILL_DATE_MISSING, names.LINES_MISSING],
		)

	def test_a_date_that_is_none_is_refused(self):
		_, problems = capture.parse(values(bill_date="15.01.2027", due_date="soon"))
		self.assertEqual(
			[problem["code"] for problem in problems], [names.BILL_DATE_INVALID, names.DUE_DATE_INVALID]
		)
		_, problems = capture.parse(values(bill_date=20270115))
		self.assertEqual([problem["code"] for problem in problems], [names.BILL_DATE_MISSING])

	def test_a_line_needs_an_account_and_a_positive_amount_and_says_which_line(self):
		lines = [
			{"description": "a", "account": "", "amount": "10.00"},
			{"description": "b", "account": "X", "amount": "ten"},
			{"description": "c", "account": "X", "amount": "0"},
			{"description": "d", "account": "X", "amount": "-5.00"},
			{"description": "e", "account": "X", "amount": ""},
			"not a line",
		]
		_, problems = capture.parse(values(lines=lines))
		self.assertEqual(
			[(problem["code"], problem["params"]["position"]) for problem in problems],
			[
				(names.LINE_ACCOUNT_MISSING, "1"),
				(names.LINE_AMOUNT_INVALID, "2"),
				(names.LINE_AMOUNT_NOT_POSITIVE, "3"),
				(names.LINE_AMOUNT_NOT_POSITIVE, "4"),
				(names.LINE_AMOUNT_INVALID, "5"),
				(names.LINE_ACCOUNT_MISSING, "6"),
				(names.LINE_AMOUNT_INVALID, "6"),
			],
		)

	def test_too_many_lines_are_refused(self):
		lines = [{"account": "X", "amount": "1.00"}] * (capture.MAX_LINES + 1)
		_, problems = capture.parse(values(lines=lines))
		self.assertEqual([problem["code"] for problem in problems], [names.TOO_MANY_LINES])

	def test_lines_that_are_no_list_are_no_lines(self):
		_, problems = capture.parse(values(lines="x"))
		self.assertEqual([problem["code"] for problem in problems], [names.LINES_MISSING])

	def test_the_description_is_cut_where_the_field_ends(self):
		invoice, _ = capture.parse(values(lines=[{"description": "x" * 300, "account": "X", "amount": "1"}]))
		self.assertEqual(len(invoice.lines[0].description), capture.MAX_DESCRIPTION)


ACCOUNT_19 = {"account_head": "Input 19", "charge_type": "On Net Total", "rate": 19, "add_deduct_tax": "Add"}
ACCOUNT_7 = {"account_head": "Input 7", "charge_type": "On Net Total", "rate": 7, "add_deduct_tax": "Add"}
ROWS = {"VAT 19": [ACCOUNT_19], "VAT 7": [ACCOUNT_7]}


def line(template: str = "", amount: str = "10.00") -> Line:
	return Line("", "X", Decimal(amount), template)


class TemplateRateTest(TestCase):
	def test_the_rate_is_the_sum_of_the_rows_on_the_net_total(self):
		self.assertEqual(capture.template_rate([ACCOUNT_19]), Decimal("19"))
		self.assertEqual(capture.template_rate([ACCOUNT_19, ACCOUNT_7]), Decimal("26"))

	def test_a_row_of_another_kind_a_deduction_a_missing_rate_or_no_row_is_no_rate(self):
		self.assertEqual(capture.template_rate([]), None)
		self.assertEqual(capture.template_rate([ACCOUNT_19 | {"charge_type": "On Previous Row Total"}]), None)
		self.assertEqual(capture.template_rate([ACCOUNT_19 | {"add_deduct_tax": "Deduct"}]), None)
		self.assertEqual(capture.template_rate([ACCOUNT_19 | {"rate": None}]), None)
		self.assertEqual(capture.template_rate([{"charge_type": "On Net Total", "rate": 5}]), Decimal("5"))


class TaxPlanTest(TestCase):
	def test_no_template_no_tax_rows(self):
		plan = capture.tax_plan([line(), line()], ROWS)
		self.assertEqual((plan.templates, plan.rows, plan.actual, plan.problem), ((), (), False, None))

	def test_one_template_for_every_line_the_invoice_takes_its_rows_as_they_are(self):
		plan = capture.tax_plan([line("VAT 19"), line("VAT 19")], ROWS, tax_included=True)
		self.assertEqual((plan.templates, plan.rows, plan.actual), (("VAT 19",), (ACCOUNT_19,), False))

	def test_a_line_without_a_template_next_to_one_with_gets_fixed_amounts_for_the_lines_with(self):
		plan = capture.tax_plan([line("VAT 19", "100.00"), line("", "50.00")], ROWS)
		self.assertEqual(plan.actual, True)
		self.assertEqual(plan.rows, ({**ACCOUNT_19, "tax_amount": Decimal("19.00")},))

	def test_several_templates_are_fixed_amounts_per_account_of_the_lines_that_use_them(self):
		plan = capture.tax_plan(
			[line("VAT 19", "900.00"), line("VAT 7", "100.00"), line("VAT 19", "0.50")], ROWS
		)
		self.assertEqual((plan.templates, plan.actual, plan.problem), (("VAT 19", "VAT 7"), True, None))
		self.assertEqual(
			plan.rows,
			(
				{**ACCOUNT_19, "tax_amount": Decimal("171.10")},
				{**ACCOUNT_7, "tax_amount": Decimal("7.00")},
			),
		)

	def test_the_tax_of_an_account_is_rounded_to_the_cent_once_for_all_its_lines(self):
		plan = capture.tax_plan([line("VAT 19", "0.03"), line("VAT 19", "0.03"), line("VAT 7", "1")], ROWS)
		self.assertEqual([row["tax_amount"] for row in plan.rows], [Decimal("0.01"), Decimal("0.07")])

	def test_two_templates_on_one_account_add_up_on_its_row(self):
		rows = {"A": [ACCOUNT_19], "B": [ACCOUNT_19 | {"rate": 7}]}
		plan = capture.tax_plan([line("A", "100.00"), line("B", "100.00")], rows)
		self.assertEqual(len(plan.rows), 1)
		self.assertEqual(plan.rows[0]["tax_amount"], Decimal("26.00"))

	def test_a_row_without_a_rate_adds_nothing(self):
		rows = {"A": [ACCOUNT_19 | {"rate": None}], "B": [ACCOUNT_7]}
		plan = capture.tax_plan([line("A"), line("B")], rows)
		self.assertEqual([row["tax_amount"] for row in plan.rows], [Decimal("0.00"), Decimal("0.70")])

	def test_amounts_with_tax_in_them_need_one_template(self):
		plan = capture.tax_plan([line("VAT 19"), line("VAT 7")], ROWS, tax_included=True)
		self.assertEqual(plan.problem["code"], names.TAX_INCLUDED_ONE_TEMPLATE)
		plan = capture.tax_plan([line("VAT 19"), line()], ROWS, tax_included=True)
		self.assertEqual(plan.problem["code"], names.TAX_INCLUDED_ONE_TEMPLATE)

	def test_templates_with_a_row_that_is_not_on_the_net_total_cannot_be_combined(self):
		for odd in ({"charge_type": "On Previous Row Total"}, {"add_deduct_tax": "Deduct"}):
			with self.subTest(odd=odd):
				rows = {"VAT 19": [ACCOUNT_19], "VAT 7": [ACCOUNT_7 | odd]}
				plan = capture.tax_plan([line("VAT 19"), line("VAT 7")], rows)
				self.assertEqual(plan.problem["code"], names.TEMPLATES_NOT_COMBINABLE)

	def test_a_template_row_without_the_deduct_flag_adds(self):
		rows = {"A": [{"account_head": "H", "charge_type": "On Net Total", "rate": 1}], "B": [ACCOUNT_7]}
		self.assertEqual(capture.tax_plan([line("A"), line("B")], rows).problem, None)

	def test_one_template_of_any_kind_is_taken_as_it_is(self):
		rows = {"X": [ACCOUNT_19 | {"charge_type": "Actual"}]}
		self.assertEqual(capture.tax_plan([line("X")], rows).problem, None)


class DifferenceTest(TestCase):
	def test_agreeing_amounts_need_no_decision(self):
		self.assertEqual(capture.difference("1190.00", Decimal("1190")), None)
		self.assertTrue(capture.accepts(None, None))

	def test_invoices_below_the_row_leave_the_rest_unallocated(self):
		gap = capture.difference("1100.00", "1190.00")
		self.assertEqual(gap["signed"], "-90.00")
		self.assertEqual(gap["sentence"]["code"], names.TOTAL_BELOW_ROW)
		self.assertEqual(gap["sentence"]["params"], {"amount": "90.00"})

	def test_invoices_above_the_row_are_a_partial_payment(self):
		gap = capture.difference("1250.50", "1190.00")
		self.assertEqual((gap["signed"], gap["sentence"]["code"]), ("60.50", names.TOTAL_ABOVE_ROW))

	def test_a_difference_is_accepted_only_as_the_signed_amount_that_was_shown(self):
		gap = capture.difference("1100.00", "1190.00")
		self.assertTrue(capture.accepts(gap, "-90.00"))
		self.assertTrue(capture.accepts(gap, "-90"))
		for wrong in ("90.00", "-89.99", "", None, "much", True):
			with self.subTest(accepted=wrong):
				self.assertFalse(capture.accepts(gap, wrong))


class ModeTest(TestCase):
	def test_money_out_that_is_open_is_an_invoice_of_the_supplier(self):
		self.assertEqual(capture.mode("out", "10.00"), capture.INVOICE)

	def test_money_in_that_is_open_is_attached_to_a_sales_invoice(self):
		self.assertEqual(capture.mode("in", "10.00"), capture.ATTACH_INVOICE)

	def test_a_row_with_nothing_open_is_evidence_for_its_voucher(self):
		self.assertEqual(capture.mode("out", "0.00"), capture.VOUCHER)
		self.assertEqual(capture.mode("in", 0), capture.VOUCHER)

	def test_an_unknown_direction_is_evidence_for_the_voucher(self):
		self.assertEqual(capture.mode("sideways", "5.00"), capture.VOUCHER)


class PendingTest(TestCase):
	def test_the_sentence_for_the_waiting_documents(self):
		self.assertEqual(capture.pending(0), None)
		self.assertEqual(capture.pending(1)["template"], "1 document to capture")
		self.assertEqual(capture.pending(3)["params"], {"count": "3"})


class DigestTest(TestCase):
	invoice = Invoice(
		"S", "R-1", date(2027, 1, 15), None, False, "", (Line("", "X", Decimal("10.00"), ""),), None, ()
	)
	payment: ClassVar[dict] = {
		"lines": [{"account": "Bank", "debit": "0.00", "credit": "10.00"}],
		"allocations": [{"invoice": "ACC-PINV-1", "outstanding": "10.00"}],
		"checks": [1],
		"preview_digest": "x",
		"voucher_name": "",
		"balanced": True,
	}

	def test_the_same_document_and_payment_have_the_same_digest_whatever_the_invoices_are_called(self):
		other = {**self.payment, "allocations": [{"invoice": "ACC-PINV-9", "outstanding": "10.00"}]}
		self.assertEqual(
			capture.digest([self.invoice], self.payment, ["ACC-PINV-1"]),
			capture.digest([self.invoice], other, ["ACC-PINV-9"]),
		)

	def test_the_checks_and_the_digest_of_the_payment_are_not_part_of_it(self):
		other = {**self.payment, "checks": [2], "preview_digest": "y"}
		self.assertEqual(
			capture.digest([self.invoice], self.payment, ["ACC-PINV-1"]),
			capture.digest([self.invoice], other, ["ACC-PINV-1"]),
		)

	def test_another_amount_or_another_form_is_another_digest(self):
		changed = {**self.payment, "lines": [{"account": "Bank", "debit": "0.00", "credit": "11.00"}]}
		first = capture.digest([self.invoice], self.payment, ["ACC-PINV-1"])
		self.assertNotEqual(first, capture.digest([self.invoice], changed, ["ACC-PINV-1"]))
		bigger = Invoice(
			"S", "R-1", date(2027, 1, 15), None, False, "", (Line("", "X", Decimal("11.00"), ""),), None, ()
		)
		self.assertNotEqual(first, capture.digest([bigger], self.payment, ["ACC-PINV-1"]))

	def test_the_digest_is_a_sha256(self):
		self.assertRegex(capture.digest([self.invoice], self.payment, []), r"^[0-9a-f]{64}$")


class NamesTest(TestCase):
	def test_every_sentence_names_exactly_the_values_of_its_template(self):
		with self.assertRaises(ValueError):
			names.sentence(names.FOREIGN_CURRENCY, currency="USD")

	def test_every_origin_the_form_gives_has_a_label(self):
		self.assertEqual(
			set(names.ORIGIN_LABELS),
			{
				names.FROM_ROW,
				names.FROM_E_INVOICE,
				names.FROM_LAST_INVOICE,
				names.FROM_BANK_ACCOUNT,
				names.FROM_PARTY,
				names.TYPED,
			},
		)

	def test_the_texts_hold_each_label_and_template_once(self):
		self.assertEqual(len(names.TEXTS), len(set(names.TEXTS)))
		self.assertIn("From the e-invoice", names.TEXTS)


ITEM_TEMPLATES = [
	{"name": "19 %", "rate": Decimal("19")},
	{"name": "7 %", "rate": Decimal("7")},
	{"name": "0 %", "rate": Decimal("0")},
]
ITEM_MODE_TEMPLATES = [{"name": "Domestic", "rate": Decimal("0"), "item_mode": True}, *TEMPLATES]
ITEM_LAST = {
	"expense_account": "6300 - Software - EX",
	"taxes_and_charges": "Domestic",
	"item_tax_template": "7 %",
}


def item_form(**changes) -> dict:
	return form(**({"templates": ITEM_MODE_TEMPLATES, "item_templates": ITEM_TEMPLATES} | changes))


class ItemTaxTemplateFormTest(TestCase):
	def test_the_form_says_which_templates_take_their_rates_from_item_tax_templates(self):
		result = item_form()
		self.assertEqual(result["item_mode"], ["Domestic"])
		self.assertEqual(
			result["item_templates"],
			[
				{"name": "19 %", "rate": "19.00"},
				{"name": "7 %", "rate": "7.00"},
				{"name": "0 %", "rate": "0.00"},
			],
		)

	def test_a_row_without_a_last_invoice_chooses_no_rate(self):
		line = item_form()["lines"][0]
		self.assertEqual(line["item_tax_template"], capture.value("", ""))

	def test_the_last_invoice_gives_the_template_and_its_item_template(self):
		line = item_form(last_invoice=ITEM_LAST)["lines"][0]
		self.assertEqual(line["tax_template"], {"value": "Domestic", "origin": "last_invoice"})
		self.assertEqual(line["item_tax_template"], {"value": "7 %", "origin": "last_invoice"})

	def test_a_last_item_template_the_company_no_longer_offers_is_not_used(self):
		line = item_form(last_invoice=ITEM_LAST | {"item_tax_template": "16 %"})["lines"][0]
		self.assertEqual(line["item_tax_template"], capture.value("", ""))

	def test_each_rate_of_an_e_invoice_takes_the_item_template_with_that_rate(self):
		result = item_form(
			document=document(data=data()),
			templates=[ITEM_MODE_TEMPLATES[0]],
			last_invoice=ITEM_LAST | {"item_tax_template": ""},
		)
		self.assertEqual(
			[(line["tax_template"]["value"], line["item_tax_template"]) for line in result["lines"]],
			[
				("Domestic", {"value": "19 %", "origin": "e_invoice"}),
				("Domestic", {"value": "7 %", "origin": "e_invoice"}),
			],
		)
		self.assertIsNone(result["stop"])
		self.assertEqual(result["expected_taxes"], ["171.00", "7.00"])

	def test_the_only_template_with_item_rates_is_chosen_for_an_e_invoice_when_no_template_has_the_rate(self):
		result = item_form(document=document(data=data()), templates=[ITEM_MODE_TEMPLATES[0]])
		self.assertEqual(result["lines"][0]["tax_template"], {"value": "Domestic", "origin": "e_invoice"})

	def test_a_rate_the_company_has_no_item_template_for_stops_the_form(self):
		result = item_form(
			document=document(data=data()),
			templates=[ITEM_MODE_TEMPLATES[0]],
			item_templates=[{"name": "19 %", "rate": Decimal("19")}],
		)
		self.assertEqual(result["stop"]["code"], names.ITEM_TEMPLATE_FOR_RATE_MISSING)
		self.assertEqual(result["stop"]["params"], {"rate": "7"})
		self.assertEqual(result["lines"][1]["item_tax_template"], capture.value("", ""))

	def test_two_templates_that_take_item_rates_choose_none_for_a_new_supplier(self):
		two = [ITEM_MODE_TEMPLATES[0], {"name": "EU", "rate": Decimal("0"), "item_mode": True}]
		result = form(document=document(data=data()), templates=two, item_templates=ITEM_TEMPLATES)
		self.assertEqual(result["lines"][0]["tax_template"], capture.value("", ""))

	def test_a_document_in_the_ordinary_mode_has_no_item_template(self):
		result = form(document=document(data=data()), last_invoice=LAST, item_templates=ITEM_TEMPLATES)
		self.assertEqual(result["item_mode"], [])
		self.assertEqual(result["lines"][0]["item_tax_template"], capture.value("", ""))

	def test_the_breakdown_of_a_document_without_tax_rows_is_empty(self):
		self.assertEqual(form()["expected_taxes"], [])


class ItemRatesTest(TestCase):
	def test_a_line_of_such_a_template_needs_its_item_template_and_one_the_company_offers(self):
		lines = [
			Line("a", "X", Decimal("1"), "Domestic", ""),
			Line("b", "X", Decimal("1"), "Domestic", "16 %"),
			Line("c", "X", Decimal("1"), "Domestic", "19 %"),
			Line("d", "X", Decimal("1"), "VAT 19", ""),
		]
		found = capture.missing_rates(lines, {"Domestic"}, {"19 %", "7 %"})
		self.assertEqual(
			[(item["code"], item["params"]["position"]) for item in found],
			[(names.ITEM_TAX_TEMPLATE_MISSING, "1"), (names.ITEM_TAX_TEMPLATE_NOT_OFFERED, "2")],
		)

	def test_the_item_template_and_expected_taxes_are_read_from_the_form(self):
		invoice, problems = capture.parse(
			values(
				expected_taxes=["19.00", "", "0", "x", 7],
				lines=[{"account": "X", "amount": "5", "tax_template": "D", "item_tax_template": "19 %"}],
			)
		)
		self.assertEqual(problems, [])
		self.assertEqual(invoice.lines[0].item_tax_template, "19 %")
		self.assertEqual(invoice.expected_taxes, (Decimal("19.00"),))
		self.assertEqual(capture.parse(values(expected_taxes="x"))[0].expected_taxes, ())


def an_invoice(*items: str, taxes=(), gross="119.00") -> capture.Invoice:
	return Invoice(
		"S",
		"R-1",
		date(2027, 1, 15),
		None,
		False,
		"",
		tuple(Line("", "X", Decimal("100.00"), "Domestic", item) for item in items),
		Decimal(gross) if gross else None,
		(),
		tuple(Decimal(tax) for tax in taxes),
	)


RATES = {"19 %": Decimal("19"), "7 %": Decimal("7"), "0 %": Decimal("0")}


class TaxProblemsTest(TestCase):
	def problems(self, invoice, amounts, gross="119.00"):
		return [item["code"] for item in capture.tax_problems(invoice, amounts, gross, RATES, {"Domestic"})]

	def test_tax_that_is_computed_is_no_problem(self):
		self.assertEqual(self.problems(an_invoice("19 %", gross=None), ["19.00", "0.00"]), [])

	def test_no_tax_at_all_where_tax_rows_exist_stops_the_invoice(self):
		self.assertEqual(self.problems(an_invoice("", gross=None), ["0.00", "0.00"]), [names.TAX_IS_ZERO])

	def test_a_zero_rate_chosen_on_purpose_is_no_problem(self):
		self.assertEqual(self.problems(an_invoice("0 %", gross=None), ["0.00"]), [])
		self.assertEqual(self.problems(an_invoice("0 %", "", gross=None), ["0.00"]), [names.TAX_IS_ZERO])

	def test_a_template_without_tax_rows_is_no_problem(self):
		self.assertEqual(self.problems(an_invoice("", gross=None), []), [])

	def test_the_breakdown_must_be_the_documents_own_where_the_totals_agree(self):
		invoice = an_invoice("19 %", taxes=["19.00", "7.00"], gross="126.00")
		self.assertEqual(self.problems(invoice, ["7.00", "19.00"], "126.00"), [])
		self.assertEqual(self.problems(invoice, ["26.00", "0.00"], "126.00"), [names.TAX_BREAKDOWN_DIFFERS])
		self.assertEqual(self.problems(invoice, ["26.00"], "125.00"), [])

	def test_the_sentence_names_both_breakdowns(self):
		invoice = an_invoice("19 %", taxes=["19.00"], gross="119.00")
		(found,) = capture.tax_problems(invoice, ["0", "7.00"], "119.00", RATES, {"Domestic"})
		self.assertEqual(found["params"], {"computed": "7.00", "expected": "19.00"})


class ItemModePlanTest(TestCase):
	def test_one_template_for_every_line_takes_its_rows_as_they_are(self):
		rows = {"Domestic": [ACCOUNT_19 | {"rate": 0}, ACCOUNT_7 | {"rate": 0}]}
		plan = capture.tax_plan(
			[Line("", "X", Decimal("1"), "Domestic", "19 %"), Line("", "X", Decimal("1"), "Domestic", "7 %")],
			rows,
			True,
			{"Domestic"},
		)
		self.assertEqual((plan.actual, plan.problem, len(plan.rows)), (False, None, 2))

	def test_another_template_or_a_line_without_one_cannot_be_combined_with_it(self):
		rows = {"Domestic": [ACCOUNT_19 | {"rate": 0}], "VAT 7": [ACCOUNT_7]}
		for other in ("VAT 7", ""):
			with self.subTest(other=other):
				plan = capture.tax_plan(
					[Line("", "X", Decimal("1"), "Domestic", "19 %"), Line("", "X", Decimal("1"), other)],
					rows,
					False,
					{"Domestic"},
				)
				self.assertEqual(plan.problem["code"], names.ITEM_MODE_ONE_TEMPLATE)


class CarriesNoRateTest(TestCase):
	def test_rows_on_the_net_total_without_a_rate_carry_none_adding_or_deducting(self):
		zero = ACCOUNT_19 | {"rate": 0}
		self.assertTrue(capture.carries_no_rate([zero, ACCOUNT_7 | {"rate": 0.0}]))
		self.assertTrue(capture.carries_no_rate([zero, zero | {"add_deduct_tax": "Deduct"}]))

	def test_a_rate_a_row_of_another_kind_or_no_row_is_not_that(self):
		self.assertFalse(capture.carries_no_rate([]))
		self.assertFalse(capture.carries_no_rate([ACCOUNT_19]))
		self.assertFalse(capture.carries_no_rate([ACCOUNT_19 | {"rate": 0, "charge_type": "Actual"}]))
		self.assertFalse(capture.carries_no_rate([ACCOUNT_19 | {"rate": None}]))

	def test_whether_a_template_deducts(self):
		self.assertTrue(capture.has_deduction([ACCOUNT_19, ACCOUNT_7 | {"add_deduct_tax": "Deduct"}]))
		self.assertFalse(capture.has_deduction([ACCOUNT_19]))


# A template as ERPNext's German set-up has it for an intra-community acquisition: it adds the input tax and deducts
# the tax owed, both at rate 0 on the rows, and takes the rate from the Item Tax Template of each line.
REVERSE = {"name": "EU goods", "rate": None, "item_mode": True, "deducts": True}
GOODS = "3400 - Goods - EX"
REVERSE_LAST = {
	"name": "PI-1",
	"expense_account": GOODS,
	"cost_center": "",
	"taxes_and_charges": "EU goods",
	"item_tax_template": "19 %",
	"item_tax_templates": {GOODS: "19 %", "6300 - Software - EX": "7 %"},
}
# The e-invoice of an intra-community supply prints no tax: the buyer owes it.
REVERSE_DATA = {
	"number": "AT-2027-7",
	"issue_date": "2027-01-15",
	"currency": "EUR",
	"lines": [{"item": "Tools", "vat_rate": "0"}],
	"vat": [{"rate": "0", "taxable_amount": "200.00", "tax_amount": "0.00"}],
	"totals": {"net": "200.00", "vat": "0.00", "gross": "200.00"},
}


def reverse_form(**changes) -> dict:
	values = {"document": document(data=REVERSE_DATA), "templates": [ITEM_MODE_TEMPLATES[0], REVERSE]}
	return item_form(**(values | changes))


class ReverseChargePrefillTest(TestCase):
	"""Under a template that adds and deducts, the rate of a line is the German rate of the supply, never the 0 the
	document prints: the form proposes what the supplier's last invoice posted under that template, or nothing."""

	def test_a_repeat_supplier_gets_the_item_template_its_last_invoice_posted_not_the_printed_zero(self):
		result = reverse_form(last_invoice=REVERSE_LAST)
		line = result["lines"][0]
		self.assertEqual(line["tax_template"], {"value": "EU goods", "origin": "last_invoice"})
		self.assertEqual(line["item_tax_template"], {"value": "19 %", "origin": "last_invoice"})
		self.assertIsNone(result["stop"])

	def test_the_item_template_is_the_one_the_last_invoice_posted_on_the_account_of_the_line(self):
		result = reverse_form(last_invoice=REVERSE_LAST | {"expense_account": "6300 - Software - EX"})
		self.assertEqual(result["lines"][0]["item_tax_template"], {"value": "7 %", "origin": "last_invoice"})

	def test_a_last_invoice_with_no_line_on_the_account_proposes_nothing(self):
		result = reverse_form(
			last_invoice=REVERSE_LAST | {"item_tax_templates": {"4900 - Other - EX": "19 %"}}
		)
		self.assertEqual(result["lines"][0]["item_tax_template"], capture.value("", ""))

	def test_a_zero_rate_the_last_invoice_posted_is_not_carried_over(self):
		for last in (
			REVERSE_LAST | {"item_tax_templates": {GOODS: "0 %"}},
			REVERSE_LAST | {"item_tax_templates": {GOODS: "16 %"}},
		):
			with self.subTest(last=last["item_tax_templates"]):
				result = reverse_form(last_invoice=last)
				self.assertEqual(result["lines"][0]["item_tax_template"], capture.value("", ""))
				self.assertIsNone(result["stop"])

	def test_a_last_invoice_without_the_table_of_its_lines_counts_with_its_first_line(self):
		last = {key: item for key, item in REVERSE_LAST.items() if key != "item_tax_templates"}
		result = reverse_form(last_invoice=last)
		self.assertEqual(result["lines"][0]["item_tax_template"]["value"], "19 %")

	def test_the_first_reverse_charge_of_a_supplier_chooses_no_rate_and_does_not_stop_the_form(self):
		result = reverse_form(templates=[REVERSE], last_invoice=ITEM_LAST | {"item_tax_template": "19 %"})
		line = result["lines"][0]
		self.assertEqual(line["tax_template"], {"value": "EU goods", "origin": "e_invoice"})
		self.assertEqual(line["item_tax_template"], capture.value("", ""))
		self.assertIsNone(result["stop"])

	def test_a_paper_document_of_a_repeat_supplier_takes_what_the_last_invoice_posted_but_never_a_zero(self):
		paper = {"document": document(), "templates": [ITEM_MODE_TEMPLATES[0], REVERSE]}
		line = item_form(**paper, last_invoice=REVERSE_LAST)["lines"][0]
		self.assertEqual(line["item_tax_template"], {"value": "19 %", "origin": "last_invoice"})
		zero = REVERSE_LAST | {"item_tax_template": "0 %", "item_tax_templates": {GOODS: "0 %"}}
		line = item_form(**paper, last_invoice=zero)["lines"][0]
		self.assertEqual(line["item_tax_template"], capture.value("", ""))


def reverse_invoice(item: str, gross: str = "200.00", taxes=()) -> capture.Invoice:
	return Invoice(
		"S",
		"AT-2027-7",
		date(2027, 1, 15),
		None,
		False,
		"",
		(Line("Tools", GOODS, Decimal("200.00"), "EU goods", item),),
		Decimal(gross) if gross else None,
		(),
		tuple(Decimal(tax) for tax in taxes),
	)


ITEM_MODE = {"Domestic", "EU goods"}
PAIRS = {"EU goods"}


class ReverseChargeProblemsTest(TestCase):
	"""A template that adds and deducts owes the tax at the German rate and deducts it again: a pair of 0.00 is never
	what ERPNext's German set-up books, whatever was chosen."""

	def problems(self, invoice, amounts, gross="200.00"):
		found = capture.tax_problems(invoice, amounts, gross, RATES, ITEM_MODE, PAIRS)
		return [item["code"] for item in found]

	def test_the_german_rate_adds_and_deducts_the_same_tax_and_equals_the_documents_breakdown_of_nothing(
		self,
	):
		self.assertEqual(self.problems(reverse_invoice("19 %"), ["38.00", "0.00", "-38.00", "0.00"]), [])
		self.assertEqual(self.problems(reverse_invoice("7 %"), ["0.00", "14.00", "0.00", "-14.00"]), [])

	def test_a_zero_rate_on_a_line_stops_the_invoice_and_says_what_to_choose(self):
		(found,) = capture.tax_problems(
			reverse_invoice("0 %"), ["0.00", "0.00", "0.00", "0.00"], "200.00", RATES, ITEM_MODE, PAIRS
		)
		self.assertEqual(found["code"], names.REVERSE_CHARGE_ZERO_RATE)
		self.assertEqual(found["params"], {"position": "1", "template": "EU goods"})

	def test_a_pair_of_nothing_stops_the_invoice_whatever_item_template_was_chosen(self):
		(found,) = capture.tax_problems(
			reverse_invoice("19 %"), ["0.00", "0.00"], "200.00", RATES, ITEM_MODE, PAIRS
		)
		self.assertEqual(found["code"], names.REVERSE_CHARGE_WITHOUT_TAX)
		self.assertEqual(found["params"], {"template": "EU goods"})

	def test_the_net_tax_of_the_pair_is_compared_with_the_tax_the_document_prints(self):
		self.assertEqual(
			self.problems(reverse_invoice("19 %", taxes=["5.00"]), ["38.00", "-38.00"]),
			[names.TAX_BREAKDOWN_DIFFERS],
		)
		(found,) = capture.tax_problems(
			reverse_invoice("19 %", taxes=["5.00"]), ["38.00", "-38.00"], "200.00", RATES, ITEM_MODE, PAIRS
		)
		self.assertEqual(found["params"], {"computed": "0.00", "expected": "5.00"})
		self.assertEqual(self.problems(reverse_invoice("19 %", gross=""), ["38.00", "-38.00"]), [])

	def test_a_document_without_a_breakdown_is_compared_by_its_total_only(self):
		self.assertEqual(self.problems(an_invoice("19 %"), ["19.00", "0.00"], "119.00"), [])

	def test_a_template_that_only_adds_keeps_a_zero_rate_chosen_on_purpose(self):
		self.assertEqual(self.problems(an_invoice("0 %", gross=None), ["0.00"]), [])


BANK_DAY = date(2027, 1, 20)
YEAR_2027 = (date(2027, 1, 1), date(2027, 12, 31))


def reasons(closed_through: date | None = None):
	"""Why a posting date needs a choice, for a payment on BANK_DAY in fiscal year 2027."""
	return lambda day: capture.posting_reason(
		day, BANK_DAY, YEAR_2027, closed_through is not None and day <= closed_through
	)


class PostingDateTest(TestCase):
	"""The supplier's date is the bill date; the posting date is the bookkeeper's and is proposed only where nothing
	speaks against it."""

	def test_the_documents_date_is_proposed_when_it_is_open_and_not_after_the_payment(self):
		result = form(document=document(data=data()), posting=reasons())
		fields = result["fields"]
		self.assertEqual(fields["bill_date"], {"value": "2027-01-15", "origin": "e_invoice"})
		self.assertEqual(fields["posting_date"], {"value": "2027-01-15", "origin": "e_invoice"})
		self.assertEqual(result["notes"], [])

	def test_a_document_dated_after_the_payment_leaves_the_choice_with_the_reason(self):
		later = data() | {"issue_date": "2027-02-03"}
		result = form(document=document(data=later), posting=reasons())
		self.assertEqual(result["fields"]["bill_date"]["value"], "2027-02-03")
		self.assertEqual(result["fields"]["posting_date"], capture.value("", ""))
		(note,) = result["notes"]
		self.assertEqual(note["code"], names.POSTING_AFTER_PAYMENT)
		self.assertEqual(note["params"], {"date": "2027-02-03", "bank_date": "2027-01-20"})

	def test_each_reason_for_a_choice(self):
		self.assertEqual(reasons()(date(2027, 1, 20)), None)
		self.assertEqual(reasons()(date(2027, 1, 21))["code"], names.POSTING_AFTER_PAYMENT)
		self.assertEqual(reasons()(date(2026, 12, 30))["code"], names.POSTING_OTHER_FISCAL_YEAR)
		self.assertEqual(
			reasons()(date(2026, 12, 30))["params"], {"date": "2026-12-30", "bank_date": "2027-01-20"}
		)
		closed = reasons(date(2027, 1, 16))(date(2027, 1, 15))
		self.assertEqual(
			(closed["code"], closed["params"]), (names.POSTING_PERIOD_CLOSED, {"date": "2027-01-15"})
		)
		self.assertIsNone(capture.posting_reason(date(2026, 12, 30), BANK_DAY, None, False))

	def test_a_paper_document_or_a_form_without_the_site_proposes_the_bill_date_only_when_it_is_known(self):
		self.assertEqual(form(posting=reasons())["fields"]["posting_date"], capture.value("", ""))
		result = form(document=document(data=data()))
		self.assertEqual(result["fields"]["posting_date"], {"value": "2027-01-15", "origin": "e_invoice"})

	def test_the_posting_date_is_read_from_the_form_and_is_none_when_left_empty(self):
		invoice, problems = capture.parse(values(posting_date="2027-01-20"))
		self.assertEqual((problems, invoice.posting_date), ([], date(2027, 1, 20)))
		self.assertIsNone(capture.parse(values(posting_date=""))[0].posting_date)
		self.assertIsNone(capture.parse(values())[0].posting_date)
		self.assertEqual(capture.parse(values())[0].posted_on, date(2027, 1, 15))
		self.assertEqual(invoice.posted_on, date(2027, 1, 20))
		_invoice, problems = capture.parse(values(posting_date="20.01.2027"))
		self.assertEqual([problem["code"] for problem in problems], [names.POSTING_DATE_INVALID])
