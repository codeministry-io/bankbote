"""Copying the values of a bank transaction and opening what it refers to in a new tab, on the page of the
Reconciliation Workbench: the rules of copy.js, clipboard.js and links.js, run with Node (the modules have no
import, so their source runs as it is; where Node is missing the tests are skipped), the pin of the highlighting
of matched fragments, and the page contract read from the components."""

import json
import re
import shutil
import subprocess
from pathlib import Path
from unittest import TestCase, skipUnless

APP = Path(__file__).resolve().parents[1]
BUNDLE = APP / "public" / "js" / "reconciliation_workbench"
NODE = shutil.which("node")
DOCS = APP.parent / "docs" / "reconciliation.md"


def source(name: str) -> str:
	return (BUNDLE / name).read_text(encoding="utf-8")


def run(script: str, *modules: str):
	"""The value of a JavaScript expression, as JSON, with the given modules in scope; the expression may be a
	promise."""
	code = "const __ = (text, values = []) => text.replace(/\\{(\\d+)\\}/g, (_, at) => values[at]);\n"
	for module in modules:
		text = source(module)
		assert "import " not in text, f"{module} is run as it is, so it imports nothing"
		code += re.sub(r"^export ", "", text, flags=re.MULTILINE) + "\n"
	code += f"Promise.resolve({script}).then((value) => console.log(JSON.stringify(value)));"
	done = subprocess.run([NODE, "-e", code], capture_output=True, text=True, check=True, timeout=30)  # noqa: S603
	return json.loads(done.stdout)


def fact(value: str | None) -> dict:
	return {"known": value is not None, "value": value}


ROW = {
	"name": "ACC-BTN-2027-00007",
	"bank_account": "Example Bank Account - EX",
	"date": "2027-01-16",
	"direction": "out",
	"amount": "1234.50",
	"currency": "EUR",
	"counterparty": fact("Muster Handel GmbH"),
	"iban": fact("DE33 1234 5678 0000 0001 01"),
	"description": fact("Zahlung RE-2027-0042 und 0043 vielen Dank"),
	"reference": fact("RE-2027-0042"),
	"transaction_id": fact("TX-9001"),
	"transaction_type": fact(None),
	"fields": [
		{
			"fieldname": "bankbote_end_to_end_id",
			"label": "End-to-End Reference",
			"kind": "text",
			"value": fact("E2E-1"),
		},
		{
			"fieldname": "bankbote_mandate_reference",
			"label": "Mandate Reference",
			"kind": "text",
			"value": fact(""),
		},
		{
			"fieldname": "bankbote_creditor_id",
			"label": "Creditor Identifier",
			"kind": "text",
			"value": fact("DE98ZZZ09999999999"),
		},
		{
			"fieldname": "bankbote_transaction_code",
			"label": "Business Transaction Code",
			"kind": "text",
			"value": fact("166"),
		},
		{
			"fieldname": "bankbote_original_amount",
			"label": "Original Amount",
			"kind": "amount",
			"value": fact("10.00"),
		},
	],
}
LABEL = "(key, field) => field ? field.label : key"
# The formats of the desk: the decimal separator of the site and the date in the user's format (here dd.mm.yyyy).
FORMATS = '{ separator: SEP, date: (iso) => iso.split("-").reverse().join(".") }'
COMMA = FORMATS.replace("SEP", '","')


@skipUnless(NODE, "Node is not installed")
class CopyEntriesTest(TestCase):
	def entries(self, row: dict = ROW, separator: str = ",") -> dict:
		formats = FORMATS.replace("SEP", json.dumps(separator))
		found = run(f"row_entries({json.dumps(row)}, {LABEL}, {formats})", "copy.js")
		return {entry["key"]: entry for entry in found}

	def test_every_value_is_copied_as_it_is_stored(self):
		entries = self.entries()
		self.assertEqual(entries["counterparty"]["value"], "Muster Handel GmbH")
		self.assertEqual(entries["description"]["value"], "Zahlung RE-2027-0042 und 0043 vielen Dank")
		self.assertEqual(entries["reference"]["value"], "RE-2027-0042")
		self.assertEqual(entries["transaction_id"]["value"], "TX-9001")
		self.assertEqual(entries["bank_account"]["value"], "Example Bank Account - EX")
		self.assertEqual(entries["bank_transaction"]["value"], "ACC-BTN-2027-00007")
		self.assertEqual(entries["date"]["value"], "16.01.2027")

	def test_the_date_is_copied_the_way_the_person_sees_it(self):
		self.assertEqual(self.entries()["date"]["value"], "16.01.2027")
		self.assertEqual(self.entries()["date"]["text"], "16.01.2027")

	def test_the_iban_is_copied_without_the_blanks_of_its_groups(self):
		self.assertEqual(self.entries()["iban"]["value"], "DE33123456780000000101")

	def test_the_amount_is_the_plain_number_with_the_decimal_separator_of_the_site_and_no_currency(self):
		self.assertEqual(self.entries()["amount"]["value"], "1234,50")
		self.assertEqual(self.entries(separator=".")["amount"]["value"], "1234.50")

	def test_the_bank_references_the_row_carries_are_copied_and_the_ones_it_lacks_are_not(self):
		entries = self.entries()
		self.assertEqual(entries["bankbote_end_to_end_id"]["value"], "E2E-1")
		self.assertEqual(entries["bankbote_creditor_id"]["value"], "DE98ZZZ09999999999")
		self.assertNotIn("bankbote_mandate_reference", entries)
		self.assertNotIn("bankbote_transaction_code", entries)
		self.assertNotIn("bankbote_original_amount", entries)

	def test_a_fact_the_site_does_not_have_is_not_offered(self):
		row = {**ROW, "iban": fact(None), "counterparty": fact(""), "description": fact(None)}
		entries = self.entries(row)
		for key in ("iban", "counterparty", "description"):
			self.assertNotIn(key, entries)
		self.assertIn("reference", entries)

	def test_the_row_as_a_few_labelled_lines(self):
		text = run(f"row_text(row_entries({json.dumps(ROW)}, {LABEL}, {COMMA}))", "copy.js")
		lines = text.split("\n")
		self.assertIn("date: 16.01.2027", lines)
		self.assertIn("amount: -1234,50 EUR", lines)
		self.assertIn("counterparty: Muster Handel GmbH", lines)
		self.assertIn("iban: DE33123456780000000101", lines)
		self.assertIn("End-to-End Reference: E2E-1", lines)
		self.assertLessEqual(len(lines), 14)

	def test_money_in_has_no_sign_in_the_lines(self):
		row = {**ROW, "direction": "in"}
		text = run(f"row_text(row_entries({json.dumps(row)}, {LABEL}, {COMMA}))", "copy.js")
		self.assertIn("amount: 1234,50 EUR", text.split("\n"))

	def test_a_highlighted_field_is_copied_as_plain_text_without_markup(self):
		"""The values come from the data of the row, never from the rendered markup of the page."""
		entries = self.entries()
		for entry in entries.values():
			with self.subTest(key=entry["key"]):
				self.assertNotRegex(entry["value"], r"</?(mark|span)")
		text = run(f"row_text(row_entries({json.dumps(ROW)}, {LABEL}, {COMMA}))", "copy.js")
		self.assertNotIn("<mark", text)
		self.assertIn("Zahlung RE-2027-0042 und 0043 vielen Dank", text)

	def test_the_copy_code_never_reads_the_rendered_page(self):
		for name in ("copy.js", "clipboard.js", "copying.js", "components/CopyButton.vue"):
			with self.subTest(file=name):
				self.assertNotRegex(source(name), r"innerHTML|outerHTML|innerText|textContent|getSelection")


@skipUnless(NODE, "Node is not installed")
class ClipboardTest(TestCase):
	ENV = """(calls) => ({
		secure: SECURE,
		clipboard: CLIPBOARD,
		fallback: (text) => { calls.push(["fallback", text]); return FALLBACK; },
	})"""

	def copy(self, *, secure: bool, clipboard: str, fallback: str) -> dict:
		env = (
			self.ENV.replace("SECURE", json.dumps(secure))
			.replace("CLIPBOARD", clipboard)
			.replace("FALLBACK", json.dumps(fallback))
		)
		script = f"""(async () => {{
			const calls = [];
			const env = ({env})(calls);
			const result = await copy_text("exact value", env);
			return {{ result, calls }};
		}})()"""
		return run(script, "clipboard.js")

	WRITES = '{ writeText: async (text) => { calls.push(["write", text]); } }'
	REFUSES = '{ writeText: async () => { throw new Error("denied"); } }'

	def test_the_clipboard_gets_the_exact_value_in_a_secure_context(self):
		done = self.copy(secure=True, clipboard=self.WRITES, fallback="selected")
		self.assertEqual(done, {"result": "copied", "calls": [["write", "exact value"]]})

	def test_without_a_secure_context_the_value_is_selected_for_ctrl_c(self):
		done = self.copy(secure=False, clipboard=self.WRITES, fallback="selected")
		self.assertEqual(done, {"result": "selected", "calls": [["fallback", "exact value"]]})

	def test_without_the_clipboard_api_the_value_is_selected(self):
		done = self.copy(secure=True, clipboard="null", fallback="selected")
		self.assertEqual(done["result"], "selected")

	def test_a_refused_write_falls_back_to_the_selection(self):
		done = self.copy(secure=True, clipboard=self.REFUSES, fallback="selected")
		self.assertEqual(done, {"result": "selected", "calls": [["fallback", "exact value"]]})

	def test_the_fallback_can_copy_by_itself(self):
		done = self.copy(secure=False, clipboard="null", fallback="copied")
		self.assertEqual(done["result"], "copied")


@skipUnless(NODE, "Node is not installed")
class LinksTest(TestCase):
	BUILD = '(doctype, name) => "/app/" + doctype.toLowerCase().replace(/ /g, "-") + "/" + encodeURIComponent(name)'

	def link(self, doctype: object, name: object) -> str | None:
		return run(f"form_link({json.dumps(doctype)}, {json.dumps(name)}, {self.BUILD})", "links.js")

	def test_a_document_is_a_route_made_of_its_doctype_and_its_name(self):
		self.assertEqual(
			self.link("Purchase Invoice", "ACC-PINV-2027-00001"), "/app/purchase-invoice/ACC-PINV-2027-00001"
		)

	def test_the_name_is_encoded_by_the_builder_and_never_put_into_the_route_as_it_is(self):
		self.assertEqual(
			self.link("Sales Invoice", "RE/2027 #1?x=1"), "/app/sales-invoice/RE%2F2027%20%231%3Fx%3D1"
		)

	def test_what_is_not_a_doctype_and_a_name_is_not_linked(self):
		for doctype, name in (
			("", "X"),
			("Sales Invoice", ""),
			("Sales Invoice", "   "),
			(None, "X"),
			("Sales Invoice", None),
			("Sales Invoice", 7),
			("javascript:alert(1)//", "X"),
			("../admin", "X"),
			("Sales/Invoice", "X"),
			("<b>", "X"),
		):
			with self.subTest(doctype=doctype, name=name):
				self.assertIsNone(self.link(doctype, name))

	def test_a_builder_that_answers_anything_but_a_route_of_the_site_is_not_followed(self):
		for answer in ('"https://example.com/x"', '"//example.com/x"', '"javascript:alert(1)"', "null", "7"):
			with self.subTest(answer=answer):
				self.assertIsNone(run(f'form_link("Customer", "10001", () => {answer})', "links.js"))

	def test_a_file_is_opened_by_the_address_of_the_site_the_server_gave(self):
		for url in (
			"/files/RE-1.pdf",
			"/private/files/RE-1.pdf?fid=abc",
			"/api/method/x?doctype=Sales%20Invoice&name=1",
		):
			with self.subTest(url=url):
				self.assertEqual(run(f"file_link({json.dumps(url)})", "links.js"), url)

	def test_any_other_address_is_not_linked(self):
		for url in (
			"",
			None,
			3,
			"files/x.pdf",
			"//example.com/x.pdf",
			"https://example.com/x.pdf",
			"javascript:alert(1)",
			"/a\\b",
			"/a\nb",
		):
			with self.subTest(url=url):
				self.assertIsNone(run(f"file_link({json.dumps(url)})", "links.js"))


# What the page draws around the matched fragments of the bank text, as the template of RowFacts.vue renders its
# pieces: a <mark> for a match, a <span> for the rest.
def markup(pieces: list[dict]) -> str:
	return "".join(f"<mark>{p['text']}</mark>" if p["hit"] else f"<span>{p['text']}</span>" for p in pieces)


REASONS = [
	{"code": "invoice_number_in_text", "params": {"number": "RE-2027-0042"}},
	{"code": "reference_matches", "params": {"reference": "0043"}},
	{"code": "party_iban", "params": {}},
]


@skipUnless(NODE, "Node is not installed")
class HighlightingTest(TestCase):
	"""The markup of the highlighted texts of a row with matches, pinned: it is what it was before copying and
	linking came to the page."""

	def pieces(self, text: str, needles: str) -> list[dict]:
		return run(f"marked_pieces({json.dumps(text)}, {needles})", "evidence.js")

	def test_the_description_marks_the_numbers_the_candidate_was_found_by(self):
		needles = run(f"found_texts({json.dumps(REASONS)})", "evidence.js")
		self.assertEqual(needles, ["RE-2027-0042", "0043"])
		pieces = self.pieces(ROW["description"]["value"], json.dumps(needles))
		self.assertEqual(
			markup(pieces),
			"<span>Zahlung </span><mark>RE-2027-0042</mark><span> und </span><mark>0043</mark>"
			"<span> vielen Dank</span>",
		)

	def test_the_counterparty_marks_the_words_that_matched(self):
		pieces = self.pieces(ROW["counterparty"]["value"], '["Handel", "gmbh"]')
		self.assertEqual(
			markup(pieces), "<span>Muster </span><mark>Handel</mark><span> </span><mark>GmbH</mark>"
		)

	def test_the_iban_is_marked_when_it_is_the_party_s(self):
		self.assertTrue(run(f"names_iban({json.dumps(REASONS)})", "evidence.js"))

	def test_what_is_copied_from_a_highlighted_text_is_its_plain_value(self):
		pieces = self.pieces(ROW["description"]["value"], '["RE-2027-0042", "0043"]')
		self.assertEqual("".join(piece["text"] for piece in pieces), ROW["description"]["value"])


def container(template: str, label: str) -> str:
	"""What stands inside the <dd> that follows the <dt> of this label, whitespace squeezed."""
	found = re.search(
		rf'<dt[^>]*>(?:(?!</dt>).)*__\("{label}"\)(?:(?!</dt>).)*</dt>\s*<dd[^>]*>(.*?)</dd>',
		template,
		re.DOTALL,
	)
	assert found, label
	return " ".join(found[1].split())


PIECES = (
	'<component :is="piece.hit ? \'mark\' : \'span\'" v-for="(piece, index) in CALL(VALUE)" :key="index">'
	"{{ piece.text }}</component>"
)


def pieces_template(call: str, value: str) -> str:
	return PIECES.replace("CALL", call).replace("VALUE", value)


class HighlightingMarkupTest(TestCase):
	"""The text containers of the detail head keep exactly the markup they had; the controls stand beside them."""

	def setUp(self):
		self.template = source("components/RowFacts.vue")

	def test_the_description_and_the_reference_keep_their_markup(self):
		for label, name in (("Description", "description"), ("Reference", "reference")):
			expected = (
				f'<template v-if="is_known(row.{name})"> '
				+ pieces_template("pieces", f"row.{name}.value")
				+ f" </template> <template v-else>{{{{ fact_text(row.{name}) }}}}</template>"
			)
			with self.subTest(label=label):
				self.assertEqual(container(self.template, label), expected)

	def test_the_iban_keeps_its_markup(self):
		self.assertEqual(
			container(self.template, "IBAN"),
			'<mark v-if="iban_found && is_known(row.iban)">{{ row.iban.value }}</mark> '
			"<template v-else>{{ fact_text(row.iban) }}</template>",
		)

	def test_the_counterparty_keeps_its_markup(self):
		found = re.search(
			r'<strong v-if="is_known\(row\.counterparty\)">(.*?)</strong>', self.template, re.DOTALL
		)
		assert found
		self.assertEqual(
			" ".join(found[1].split()),
			pieces_template("name_pieces", "row.counterparty.value"),
		)

	def test_the_mark_keeps_its_style(self):
		self.assertRegex(self.template, r"\.bankbote-facts mark \{[^}]*background: var\(--alert-bg-warning\)")

	def test_no_copy_control_stands_inside_a_text_container(self):
		for found in re.findall(r"<dd[^>]*>(.*?)</dd>", self.template, re.DOTALL):
			if "pieces(" in found or "iban_found" in found:
				self.assertNotIn("CopyButton", found)
				self.assertNotIn("OpenLink", found)
		counterparty = re.search(
			r'<strong v-if="is_known\(row\.counterparty\)">(.*?)</strong>', self.template, re.DOTALL
		)
		assert counterparty
		self.assertNotIn("CopyButton", counterparty[1])


class ControlsTest(TestCase):
	def component(self, name: str) -> str:
		return source(f"components/{name}")

	def test_the_detail_head_copies_its_identifying_values(self):
		facts = self.component("RowFacts.vue")
		for key in ("counterparty", "iban", "amount", "date", "description", "reference", "bank_account"):
			with self.subTest(key=key):
				self.assertRegex(facts, rf"<CopyButton[^>]*entry\(['\"]{key}['\"]\)")
		self.assertIn("transaction_id", facts)
		self.assertIn("REFERENCE_FIELDS", facts + source("copy.js"))
		self.assertIn("<CopyRowButton", facts)

	def test_the_list_stays_calm_it_has_no_copy_controls(self):
		for name in ("RowList.vue",):
			with self.subTest(file=name):
				self.assertNotRegex(self.component(name), r"Copy|copy")

	def test_the_copy_control_is_a_button_with_a_translated_name_that_shows_on_hover_and_focus(self):
		button = self.component("CopyButton.vue")
		self.assertRegex(button, r'<button\s+type="button"\s+class="bankbote-copy"')
		self.assertIn(':aria-label="__(', button)
		self.assertIn(':title="__(', button)
		style = button[button.index("<style") :]
		self.assertRegex(style, r"\.bankbote-copy \{[^}]*opacity: 0")
		for state in (":hover", ":focus-visible", ":focus-within"):
			self.assertIn(state, style)
		# It never leaves the layout, so nothing moves when it appears.
		self.assertNotRegex(style, r"display: none|visibility: hidden")

	def test_a_click_on_a_copy_control_keeps_the_keyboard_focus_where_it_is(self):
		self.assertIn(".bankbote-copy", source("Workbench.vue"))

	def test_the_selected_row_is_copied_with_a_key_that_is_free(self):
		keyboard = source("keyboard.js")
		self.assertIn('shortcuts: ["y"]', keyboard)
		self.assertIn("page.copy_row()", keyboard)
		self.assertRegex(keyboard, r'description: __\("Copy the bank transaction"\)')
		self.assertIn("copy_row()", source("Workbench.vue"))
		self.assertRegex(DOCS.read_text(encoding="utf-8"), r"\| `y` \| copy the bank transaction")

	def test_every_document_is_a_real_link_to_a_new_tab(self):
		link = self.component("OpenLink.vue")
		self.assertRegex(link, r'<a\s[^>]*:href="href"[^>]*target="_blank"[^>]*rel="noopener"')
		self.assertIn(':aria-label="__(', link)
		self.assertIn("form_link(", link)
		facts = self.component("RowFacts.vue")
		for doctype in ('doctype="Bank Transaction"', 'doctype="Bank Account"'):
			self.assertIn(doctype, facts)
		self.assertIn("voucher.doctype", facts)
		detail = self.component("RowDetail.vue")
		self.assertIn(':doctype="candidate.doctype"', detail)
		self.assertIn(':doctype="candidate.party_type"', detail)
		self.assertIn("OpenLink", self.component("WorkbenchHeader.vue"))
		self.assertIn("OpenLink", self.component("VoucherPreview.vue"))
		self.assertIn("OpenLink", self.component("DocumentView.vue"))
		self.assertIn("file_link(", self.component("DocumentView.vue"))

	def test_a_click_on_a_candidate_still_chooses_it_and_its_links_do_not(self):
		detail = self.component("RowDetail.vue")
		for found in re.findall(r"<OpenLink[^>]*>", detail):
			self.assertIn("@click.stop", found)

	def test_no_component_builds_a_route_from_text_or_opens_a_link_of_its_own(self):
		for path in sorted((BUNDLE / "components").glob("*.vue")):
			text = path.read_text(encoding="utf-8")
			with self.subTest(file=path.name):
				self.assertNotIn("get_form_link", text)
				if path.name != "OpenLink.vue":
					for anchor in re.findall(r"<a\s[^>]*target=\"_blank\"[^>]*>", text):
						self.assertIn('rel="noopener"', anchor)
						self.assertNotRegex(anchor, r':href="`|:href="[^"]*\+')

	def test_the_party_of_a_candidate_is_declared_as_read(self):
		declared = source("view_keys.js")
		self.assertRegex(declared, r"candidate: \[[^\]]*\"party_type\"")
