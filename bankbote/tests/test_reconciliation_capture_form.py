"""The rules of the capture form that need no desk, run with Node (the modules have no import, so their source
runs as it is): what an edit does to a value and its origin, what the form must hold, what is sent to the server,
when the person may confirm, and what a drag of files carries. GitHub's runners have Node; where it is missing the
tests are skipped, and the contract tests below read the files all the same."""

import json
import re
import shutil
import subprocess
from pathlib import Path
from unittest import TestCase, skipUnless

from bankbote.reconciliation import capture_names, views

APP = Path(__file__).resolve().parents[1]
BUNDLE = APP / "public" / "js" / "reconciliation_workbench"
NODE = shutil.which("node")


def run(module: str, script: str):
	"""The value of a JavaScript expression, as JSON, with the functions of the module in scope."""
	source = (BUNDLE / module).read_text(encoding="utf-8")
	assert "import " not in source, f"{module} is run as it is, so it imports nothing"
	code = re.sub(r"^export ", "", source, flags=re.MULTILINE) + f"\nconsole.log(JSON.stringify({script}));"
	done = subprocess.run([NODE, "-e", code], capture_output=True, text=True, check=True, timeout=30)  # noqa: S603
	return json.loads(done.stdout)


def value(text: str = "", origin: str = ""):
	return {"value": text, "origin": origin}


def form(**changes):
	complete = {
		"id": "f1",
		"title": "invoice.pdf",
		"files": [{"name": "f1", "file_name": "invoice.pdf", "part": "document"}],
		"fields": {
			"supplier": value("Muster Supplier", "row"),
			"bill_no": value("R-1", "e_invoice"),
			"bill_date": value("2027-01-15", "e_invoice"),
			"due_date": value("", ""),
			"cost_center": value("", ""),
		},
		"tax_included": False,
		"lines": [
			{
				"description": value("Work", "e_invoice"),
				"account": value("6300 - EX", "last_invoice"),
				"amount": value("100.00", "e_invoice"),
				"tax_template": value("VAT 19", "last_invoice"),
				"item_tax_template": value("", ""),
				"rate": "19",
			}
		],
		"expected_gross": "119.00",
		"expected_taxes": ["19.00"],
		"item_mode": [],
		"item_templates": [],
		"notes": [],
		"stop": None,
	}
	return complete | changes


def js(value) -> str:
	return json.dumps(value)


@skipUnless(NODE, "Node is not installed")
class EditTest(TestCase):
	def test_an_edited_field_is_typed_and_an_unchanged_one_keeps_its_origin(self):
		result = run(
			"form_rules.js",
			f"(() => {{ const f = {js(form())}; edit_field(f, 'bill_no', 'R-2'); edit_field(f, 'supplier', 'Muster Supplier'); "
			"return [f.fields.bill_no, f.fields.supplier]; })()",
		)
		self.assertEqual(result, [value("R-2", "typed"), value("Muster Supplier", "row")])

	def test_a_field_the_person_empties_has_no_origin(self):
		result = run(
			"form_rules.js",
			f"(() => {{ const f = {js(form())}; edit_field(f, 'bill_no', ''); return f.fields.bill_no; }})()",
		)
		self.assertEqual(result, value("", ""))

	def test_the_copy_of_a_form_is_independent_of_the_original(self):
		result = run(
			"form_rules.js",
			f"(() => {{ const f = {js(form())}; const c = copy_form(f); edit_field(c, 'bill_no', 'X'); return [f.fields.bill_no.value, c.fields.bill_no.value]; }})()",
		)
		self.assertEqual(result, ["R-1", "X"])

	def test_the_account_of_a_line_fills_the_lines_that_have_none(self):
		two = form(
			lines=[
				{**form()["lines"][0], "account": value("", "")},
				{**form()["lines"][0], "account": value("", "")},
				{**form()["lines"][0], "account": value("OWN", "typed")},
			]
		)
		result = run(
			"form_rules.js",
			f"(() => {{ const f = {js(two)}; edit_line(f, 0, 'account', '6300 - EX'); return f.lines.map((l) => l.account); }})()",
		)
		self.assertEqual(result, [value("6300 - EX", "typed")] * 2 + [value("OWN", "typed")])

	def test_another_key_of_a_line_changes_only_that_line_and_nothing_for_the_same_text(self):
		result = run(
			"form_rules.js",
			f"(() => {{ const f = {js(form())}; edit_line(f, 0, 'amount', '120.00'); edit_line(f, 0, 'description', 'Work'); "
			"edit_line(f, 5, 'amount', '1'); return [f.lines[0].amount, f.lines[0].description]; })()",
		)
		self.assertEqual(result, [value("120.00", "typed"), value("Work", "e_invoice")])

	def test_an_account_emptied_fills_no_other_line(self):
		result = run(
			"form_rules.js",
			f"(() => {{ const f = {js(form())}; edit_line(f, 0, 'account', ''); return f.lines[0].account; }})()",
		)
		self.assertEqual(result, value("", ""))

	def test_a_new_line_starts_with_the_account_and_template_of_the_last_one(self):
		result = run(
			"form_rules.js",
			f"(() => {{ const f = {js(form())}; add_line(f); return f.lines[1]; }})()",
		)
		self.assertEqual(result["account"], value("6300 - EX", "last_invoice"))
		self.assertEqual(result["tax_template"], value("VAT 19", "last_invoice"))
		self.assertEqual(result["amount"], value("", ""))

	def test_the_first_line_of_an_empty_form_has_no_account(self):
		result = run(
			"form_rules.js",
			f"(() => {{ const f = {js(form(lines=[]))}; add_line(f); return f.lines[0].account; }})()",
		)
		self.assertEqual(result, value("", ""))

	def test_the_last_line_cannot_be_removed(self):
		result = run(
			"form_rules.js",
			f"(() => {{ const f = {js(form())}; remove_line(f, 0); const one = f.lines.length; add_line(f); remove_line(f, 0); return [one, f.lines.length]; }})()",
		)
		self.assertEqual(result, [1, 1])

	def test_tax_included_is_a_flag(self):
		result = run(
			"form_rules.js",
			f"(() => {{ const f = {js(form())}; set_tax_included(f, 1); return f.tax_included; }})()",
		)
		self.assertIs(result, True)


@skipUnless(NODE, "Node is not installed")
class SupplierNameTest(TestCase):
	"""Under the supplier field the form names the supplier: by the label the server sent with the form, or, for a
	supplier the person chose, by the label the server reads for them; nothing where the label is the id alone."""

	def named(self, **changes) -> dict:
		return form(supplier_label="Muster Supplier GmbH (70006)", **changes) | {
			"fields": {**form()["fields"], "supplier": value("70006", "bank_account")}
		}

	def test_the_label_the_server_sent_is_shown_while_the_supplier_is_the_one_it_names(self):
		result = run(
			"form_rules.js",
			"[supplier_name_text('70006', 'Muster Supplier GmbH (70006)'), supplier_name_text('70006', '70006'), "
			"supplier_name_text('70006', ''), supplier_name_text('', ''), supplier_name_text('70006', undefined)]",
		)
		self.assertEqual(result, ["Muster Supplier GmbH (70006)", "", "", "", ""])

	def test_another_supplier_drops_the_label_and_the_same_one_or_another_field_keeps_it(self):
		result = run(
			"form_rules.js",
			f"(() => {{ const f = {js(self.named())}; edit_field(f, 'supplier', '70006'); edit_field(f, 'bill_no', 'R-2'); "
			"const kept = f.supplier_label; edit_field(f, 'supplier', '70007'); const other = f.supplier_label; "
			"edit_field(f, 'supplier', ''); return [kept, other, f.supplier_label]; })()",
		)
		self.assertEqual(result, ["Muster Supplier GmbH (70006)", "", ""])

	def test_the_name_is_read_only_for_a_supplier_without_a_label(self):
		result = run(
			"form_rules.js",
			f"(() => {{ const f = {js(self.named())}; const known = wants_supplier_name(f); "
			"edit_field(f, 'supplier', '70007'); const chosen = wants_supplier_name(f); "
			"edit_field(f, 'supplier', ''); return [known, chosen, wants_supplier_name(f)]; })()",
		)
		self.assertEqual(result, [False, True, False])

	def test_a_label_read_is_taken_only_while_its_supplier_is_still_in_the_field(self):
		result = run(
			"form_rules.js",
			f"(() => {{ const f = {js(self.named())}; edit_field(f, 'supplier', '70007'); "
			"take_supplier_name(f, '70008', 'Other (70008)'); const late = f.supplier_label; "
			"take_supplier_name(f, '70007', 'Muster Paper (70007)'); return [late, f.supplier_label, wants_supplier_name(f)]; })()",
		)
		self.assertEqual(result, ["", "Muster Paper (70007)", False])

	def test_the_label_is_not_sent_to_the_server(self):
		result = run("form_rules.js", f"payload({js(self.named())})")
		self.assertNotIn("supplier_label", result)


@skipUnless(NODE, "Node is not installed")
class CompletenessTest(TestCase):
	def missing(self, changed) -> list:
		return run("form_rules.js", f"(() => {{ const f = {js(changed)}; return missing(f); }})()")

	def test_a_complete_form_misses_nothing(self):
		self.assertEqual(self.missing(form()), [])
		self.assertIs(run("form_rules.js", f"is_complete({js(form())})"), True)

	def test_what_is_missing_is_named_in_the_order_of_the_form(self):
		empty = form()
		empty["fields"] = {
			**empty["fields"],
			"supplier": value(),
			"bill_no": value(),
			"bill_date": value("15.01.2027"),
		}
		empty["fields"]["due_date"] = value("soon")
		empty["lines"] = [
			{**form()["lines"][0], "account": value(), "amount": value("ten")},
			{**form()["lines"][0], "amount": value("0")},
			{**form()["lines"][0], "amount": value("1,50")},
		]
		self.assertEqual(
			self.missing(empty),
			[
				{"code": "supplier"},
				{"code": "bill_no"},
				{"code": "bill_date"},
				{"code": "due_date"},
				{"code": "account", "position": 1},
				{"code": "amount", "position": 1},
				{"code": "amount", "position": 2},
			],
		)

	def test_a_form_without_lines_misses_them(self):
		self.assertEqual(self.missing(form(lines=[])), [{"code": "lines"}])

	def test_all_forms_must_be_complete_and_there_must_be_one(self):
		bad = form(lines=[])
		self.assertIs(run("form_rules.js", f"all_complete([{js(form())}, {js(form())}])"), True)
		self.assertIs(run("form_rules.js", f"all_complete([{js(form())}, {js(bad)}])"), False)
		self.assertIs(run("form_rules.js", "all_complete([])"), False)


@skipUnless(NODE, "Node is not installed")
class ItemRateTest(TestCase):
	def item_form(self, chosen: str = ""):
		changed = form(item_mode=["VAT 19"])
		changed["lines"][0]["item_tax_template"] = value(chosen, "typed" if chosen else "")
		return changed

	def test_a_line_whose_template_takes_item_rates_needs_the_item_template(self):
		self.assertEqual(
			run("form_rules.js", f"missing({js(self.item_form())})"),
			[{"code": "item_tax_template", "position": 1}],
		)
		self.assertEqual(run("form_rules.js", f"missing({js(self.item_form('19 %'))})"), [])

	def test_a_line_of_another_template_needs_none(self):
		self.assertEqual(run("form_rules.js", f"missing({js(form())})"), [])

	def test_the_item_template_is_sent_only_where_the_template_takes_item_rates(self):
		self.assertEqual(
			run("form_rules.js", f"payload({js(self.item_form('19 %'))}).lines[0].item_tax_template"), "19 %"
		)
		stale = form()
		stale["lines"][0]["item_tax_template"] = value("19 %", "typed")
		self.assertEqual(run("form_rules.js", f"payload({js(stale)}).lines[0].item_tax_template"), "")

	def test_a_new_line_starts_with_the_item_template_of_the_last_one(self):
		result = run(
			"form_rules.js",
			f"(() => {{ const f = {js(self.item_form('7 %'))}; add_line(f); return f.lines[1].item_tax_template; }})()",
		)
		self.assertEqual(result, value("7 %", "typed"))


@skipUnless(NODE, "Node is not installed")
class PayloadTest(TestCase):
	def test_the_payload_is_the_values_without_their_origins(self):
		result = run("form_rules.js", f"payload({js(form())})")
		self.assertEqual(
			result,
			{
				"id": "f1",
				"supplier": "Muster Supplier",
				"bill_no": "R-1",
				"bill_date": "2027-01-15",
				"posting_date": "",
				"due_date": "",
				"cost_center": "",
				"tax_included": False,
				"expected_gross": "119.00",
				"files": ["f1"],
				"lines": [
					{
						"description": "Work",
						"account": "6300 - EX",
						"amount": "100.00",
						"tax_template": "VAT 19",
						"item_tax_template": "",
					}
				],
				"expected_taxes": ["19.00"],
			},
		)

	def test_an_amount_typed_with_a_comma_is_sent_with_a_point(self):
		changed = form()
		changed["lines"][0]["amount"] = value(" 1,50 ", "typed")
		self.assertEqual(run("form_rules.js", f"payload({js(changed)}).lines[0].amount"), "1.50")

	def test_the_signature_changes_with_the_values_and_not_with_the_origins(self):
		other = form()
		other["fields"]["bill_no"] = value("R-1", "typed")
		changed = form()
		changed["fields"]["bill_no"] = value("R-2", "typed")
		first, same, different = run(
			"form_rules.js",
			f"[signature([{js(form())}]), signature([{js(other)}]), signature([{js(changed)}])]",
		)
		self.assertEqual(first, same)
		self.assertNotEqual(first, different)


PREVIEW = {
	"ok": True,
	"invoices": [],
	"problems": [],
	"difference": None,
	"payment": {"balanced": True, "checks": [{"passed": True}]},
}


@skipUnless(NODE, "Node is not installed")
class ConfirmTest(TestCase):
	def can(self, forms, preview, accepted=False):
		return run("form_rules.js", f"can_confirm({js(forms)}, {js(preview)}, {js(accepted)})")

	def test_a_complete_form_with_a_clean_preview_can_be_confirmed(self):
		self.assertIs(self.can([form()], PREVIEW), True)

	def test_without_a_preview_or_with_a_refused_one_it_cannot(self):
		self.assertIs(self.can([form()], None), False)
		self.assertIs(self.can([form()], {"ok": False, "reason": "x"}), False)

	def test_an_incomplete_or_a_stopped_form_cannot(self):
		self.assertIs(self.can([form(lines=[])], PREVIEW), False)
		self.assertIs(self.can([form(stop={"code": "credit_note"})], PREVIEW), False)

	def test_a_problem_a_failed_check_or_an_unbalanced_payment_cannot(self):
		self.assertIs(self.can([form()], {**PREVIEW, "problems": [{"index": 0}]}), False)
		failed = {**PREVIEW, "payment": {"balanced": True, "checks": [{"passed": False}]}}
		self.assertIs(self.can([form()], failed), False)
		unbalanced = {**PREVIEW, "payment": {"balanced": False, "checks": []}}
		self.assertIs(self.can([form()], unbalanced), False)

	def test_a_difference_needs_the_explicit_decision(self):
		with_gap = {**PREVIEW, "difference": {"signed": "-12.00", "sentence": {}}}
		self.assertIs(self.can([form()], with_gap, False), False)
		self.assertIs(self.can([form()], with_gap, True), True)

	def test_the_accepted_difference_is_the_signed_amount_that_was_shown(self):
		with_gap = {**PREVIEW, "difference": {"signed": "-12.00", "sentence": {}}}
		self.assertEqual(run("form_rules.js", f"accepted_difference({js(with_gap)}, true)"), "-12.00")
		self.assertIsNone(run("form_rules.js", f"accepted_difference({js(with_gap)}, false)"))
		self.assertIsNone(run("form_rules.js", f"accepted_difference({js(PREVIEW)}, true)"))
		self.assertIsNone(run("form_rules.js", "accepted_difference(null, true)"))


@skipUnless(NODE, "Node is not installed")
class FullFormTest(TestCase):
	def test_the_route_carries_what_the_form_knows(self):
		route = run("form_rules.js", f"full_form_route({js(form())}, 'Example GmbH')")
		self.assertEqual(
			route,
			"/app/purchase-invoice/new?company=Example%20GmbH&supplier=Muster%20Supplier&bill_no=R-1&bill_date=2027-01-15",
		)

	def test_without_anything_known_it_is_the_new_form(self):
		empty = form()
		empty["fields"] = {name: value() for name in empty["fields"]}
		self.assertEqual(
			run("form_rules.js", f"full_form_route({js(empty)}, '')"), "/app/purchase-invoice/new"
		)


@skipUnless(NODE, "Node is not installed")
class DropTest(TestCase):
	def test_only_a_drag_of_files_lights_a_target(self):
		self.assertIs(run("capture_drop.js", "carries_files({ types: ['Files', 'text/plain'] })"), True)
		self.assertIs(run("capture_drop.js", "carries_files({ types: ['text/plain'] })"), False)
		self.assertIs(run("capture_drop.js", "carries_files({})"), False)
		self.assertIs(run("capture_drop.js", "carries_files(null)"), False)

	def test_an_empty_file_is_no_document(self):
		files = run(
			"capture_drop.js",
			"dropped_files({ files: [{ name: 'a.pdf', size: 10 }, { name: 'b.pdf', size: 0 }] })",
		)
		self.assertEqual(files, [{"name": "a.pdf", "size": 10}])
		self.assertEqual(run("capture_drop.js", "dropped_files(null)"), [])
		self.assertEqual(run("capture_drop.js", "dropped_files({})"), [])


# The desk's number helpers for a person whose number format is German, as Frappe defines them for "#.###,##".
GERMAN_DESK = r"""
const __ = (text) => text;
const get_number_format = () => "#.###,##";
const strip_number_groups = (text) => text.replace(/\./g, "").replace(/,/g, ".");
const format_number = (number, format, decimals) => {
	const [whole, fraction] = Math.abs(number).toFixed(decimals).split(".");
	const grouped = whole.replace(/\B(?=(\d{3})+(?!\d))/g, ".");
	return `${number < 0 ? "-" : ""}${grouped}${fraction ? `,${fraction}` : ""}`;
};
"""


def german(script: str):
	"""A JavaScript expression of format.js, run with the desk's number helpers of a German desk."""
	source = re.sub(r"^export ", "", (BUNDLE / "format.js").read_text(encoding="utf-8"), flags=re.MULTILINE)
	code = GERMAN_DESK + source + f"\nconsole.log(JSON.stringify({script}));"
	done = subprocess.run([NODE, "-e", code], capture_output=True, text=True, check=True, timeout=30)  # noqa: S603
	return json.loads(done.stdout)


@skipUnless(NODE, "Node is not installed")
class SentenceAmountTest(TestCase):
	"""The amounts a sentence of the server names show in the person's format, the discount of an invoice too."""

	def test_the_amount_and_the_discount_of_a_sentence_are_money(self):
		script = (
			'sentence_text({template: "{amount} and {discount} on {invoice}", '
			'params: {amount: "2.38", discount: "1234.50", invoice: "4711"}}, "EUR")'
		)
		self.assertEqual(
			german(
				"(() => { globalThis.format_currency = (n) => `${n.toFixed(2)} EUR`; return "
				+ script
				+ "; })()"
			),
			"2.38 EUR and 1234.50 EUR on 4711",
		)


@skipUnless(NODE, "Node is not installed")
class AmountInputTest(TestCase):
	"""An amount of the form is shown and typed in the person's number format and kept as the exact decimal text
	the server reads."""

	def test_an_amount_is_shown_in_the_persons_number_format_with_its_decimal_places(self):
		self.assertEqual(
			german(
				'["9.46", "1234.5", "1234567.89", "0.005", "12", ""].map((text) => amount_input_text(text, "EUR"))'
			),
			["9,46", "1.234,5", "1.234.567,89", "0,005", "12", ""],
		)

	def test_a_text_that_is_no_amount_is_shown_as_it_was_typed(self):
		self.assertEqual(german('amount_input_text("12,3x", "EUR")'), "12,3x")

	def test_a_typed_amount_becomes_the_exact_decimal_text_the_server_reads(self):
		self.assertEqual(
			german(
				'["9,46", "1.234,56", " 12 ", "0,005", "-3,5", ""].map((text) => canonical_amount(text, "EUR"))'
			),
			["9.46", "1234.56", "12", "0.005", "-3.5", ""],
		)

	def test_a_typed_text_that_is_no_amount_stays_as_it_is_so_the_form_names_it_missing(self):
		self.assertEqual(
			german('["12,3x", "abc", "1,2,3"].map((text) => canonical_amount(text, "EUR"))'),
			["12,3x", "abc", "1,2,3"],
		)

	def test_what_is_shown_reads_back_as_the_same_amount(self):
		self.assertEqual(
			german(
				'["9.46", "1234.50", "0.005", "100"].map((text) => canonical_amount(amount_input_text(text, "EUR"), "EUR"))'
			),
			["9.46", "1234.50", "0.005", "100"],
		)

	def test_the_line_amount_of_the_form_goes_through_both(self):
		view = (BUNDLE / "components" / "CaptureForm.vue").read_text(encoding="utf-8")
		self.assertIn(':model-value="amount_input_text(capture_line.amount.value, currency)"', view)
		self.assertIn("edit_line(index, 'amount', canonical_amount(text, currency))", view)


@skipUnless(NODE, "Node is not installed")
class RateOptionsTest(TestCase):
	"""The select of a line's tax rate names the rate whole; the template's name is added only where two templates
	have the same rate."""

	def options(self, templates) -> list:
		return run("form_rules.js", f"rate_options({js(templates)}, (rate) => `${{rate}} %`)")

	def test_each_rate_is_named_by_its_rate_alone(self):
		self.assertEqual(
			self.options([{"name": "19 % - EX", "rate": "19"}, {"name": "7 % - EX", "rate": "7"}]),
			[{"label": "19 %", "value": "19 % - EX"}, {"label": "7 %", "value": "7 % - EX"}],
		)

	def test_two_templates_of_one_rate_are_told_apart_by_their_names(self):
		self.assertEqual(
			self.options(
				[
					{"name": "19 % - EX", "rate": "19"},
					{"name": "EU 19 % - EX", "rate": "19.00"},
					{"name": "0 % - EX", "rate": "0"},
				]
			),
			[
				{"label": "19 % · 19 % - EX", "value": "19 % - EX"},
				{"label": "19.00 % · EU 19 % - EX", "value": "EU 19 % - EX"},
				{"label": "0 %", "value": "0 % - EX"},
			],
		)

	def test_the_form_offers_these_options(self):
		view = (BUNDLE / "components" / "CaptureForm.vue").read_text(encoding="utf-8")
		self.assertIn("rate_options(capture_form.item_templates, percent)", view)


class NamesTest(TestCase):
	"""The names of the page and the server are in one place each and say the same."""

	def names(self) -> str:
		return (BUNDLE / "capture_names.js").read_text(encoding="utf-8")

	def test_the_labels_of_the_origins_are_the_servers(self):
		source = self.names()
		for label in capture_names.ORIGIN_LABELS.values():
			with self.subTest(label=label):
				self.assertIn(f'__("{label}")', source)

	def test_the_origins_of_the_page_are_the_origins_of_the_server(self):
		source = self.names()
		found = re.findall(r"^\t\t\t(\w+): __\(", source, flags=re.MULTILINE)
		self.assertEqual(sorted(found), sorted(capture_names.ORIGIN_LABELS))

	def test_every_label_of_the_page_is_in_the_one_place(self):
		for component in ("CaptureForm.vue", "DropTarget.vue"):
			source = (BUNDLE / "components" / component).read_text(encoding="utf-8")
			for label in (
				"Add Document…",
				"Drop a document here",
				"Post Invoice and Reconcile",
				"Remove Document",
			):
				self.assertNotIn(f'__("{label}")', source, f"{label} belongs in capture_names.js")

	def test_the_booking_kinds_are_the_servers(self):
		self.assertEqual(
			(capture_names.CAPTURE_INVOICE, capture_names.ATTACH_DOCUMENT),
			("capture_invoice", "attach_document"),
		)
		self.assertNotIn("capture_invoice", views.KEYS)
