"""The contract between the server and the page of the Reconciliation Workbench, read from the files without a
bench. The page names every key it reads from a view model in view_keys.js; each must be a key of that view
model in views.KEYS, each read in the components must be declared there, and each declared key must be read,
so a key renamed or dropped on either side fails here instead of showing an empty field. The methods the page
calls must be whitelisted methods of the server's modules."""

import ast
import re
from pathlib import Path
from unittest import TestCase

from bankbote.reconciliation import ranking, views

APP = Path(__file__).resolve().parents[1]
BUNDLE = APP / "public" / "js" / "reconciliation_workbench"
DECLARATIONS = BUNDLE / "view_keys.js"
API = APP / "reconciliation" / "api.py"
PROVIDER_API = APP / "reconciliation" / "provider_api.py"


def declared(section: str) -> dict[str, tuple[str, ...]]:
	"""One of the maps of view_keys.js: the name a component gives a value, and the keys it reads from it."""
	source = DECLARATIONS.read_text(encoding="utf-8")
	body = re.search(rf"export const {section} = \{{(.*?)\n\}};", source, re.DOTALL)
	assert body, f"{section} is not in view_keys.js"
	return {
		name: tuple(re.findall(r'"(\w+)"', keys))
		for name, keys in re.findall(r"^\t(\w+): \[(.*?)\],?$", body[1], re.MULTILINE | re.DOTALL)
	}


def everything_declared() -> dict[str, tuple[str, ...]]:
	return {**declared("VIEW_KEYS"), **declared("RESULT_KEYS"), **declared("PROVIDER_KEYS")}


# The keys of the answers that hold another declared value, besides views.NESTED.
NESTED = {
	("transit", "balances"): "balance",
	("preview", "checks"): "check",
	("check", "sentence"): "sentence",
	("result", "voucher"): "voucher",
	("candidate", "attachments"): "attachment",
	("voucher", "attachments"): "attachment",
	("candidate", "data"): "document_data",
	("voucher", "data"): "document_data",
	("result", "row"): "detail",
	("item", "voucher"): "voucher",
	("context", "companies"): "company",
	("company", "bank_accounts"): "account",
	("account", "icon"): "icon",
	("proposal", "rule"): "rule",
	("proposal", "voucher"): "proposal_voucher",
	("proposal", "checks"): "proposal_checks",
	("proposal_voucher", "totals"): "totals",
	("proposal_voucher", "rows"): "proposal_field",
	("proposal_voucher", "lines"): "proposal_line",
	("proposal_checks", "passed"): "proposal_check",
	("capture", "documents"): "capture_document",
	("capture_document", "form"): "capture_form",
	("capture_document", "files"): "capture_file",
	("capture_form", "lines"): "capture_line",
	("capture_preview", "payment"): "preview",
	("capture_preview", "invoices"): "capture_invoice",
	("capture_preview", "difference"): "capture_difference",
	("capture_preview", "problems"): "capture_problem",
	("capture_invoice", "lines"): "capture_invoice_line",
	("capture_invoice", "taxes"): "capture_invoice_tax",
	("capture_difference", "sentence"): "sentence",
	("capture_problem", "sentence"): "sentence",
}
ARRAY = {
	"length",
	"find",
	"findIndex",
	"some",
	"every",
	"map",
	"filter",
	"includes",
	"indexOf",
	"forEach",
	"slice",
}
CHAIN = re.compile(r"(?<![\w.$-])(?:(?:store|this|props)\.)?([A-Za-z_]\w*)((?:\??\.[A-Za-z_]\w*)+)")


def nested(model: str, key: str) -> str | None:
	return views.NESTED.get(model, {}).get(key) or NESTED.get((model, key))


def sources() -> dict[str, str]:
	return {
		path.relative_to(BUNDLE).as_posix(): path.read_text(encoding="utf-8")
		for path in sorted(BUNDLE.rglob("*"))
		if path.suffix in {".js", ".vue"} and path != DECLARATIONS
	}


def reads(source: str, names: set[str]) -> set[tuple[str, str]]:
	"""The keys read from values of these names, along a chain of keys: ``row.date``, ``store.detail.row.actions``
	(the detail's row, then that row's actions), ``props.detail.row``; never the property of another object
	(``event.key``), the method of a list (``detail.kinds.find``) or a class in a style sheet
	(``.bankbote-row.selected``)."""
	found = set()
	for name, chain in CHAIN.findall(source):
		model = name
		for key in re.findall(r"[A-Za-z_]\w*", chain):
			if model not in names or key in ARRAY:
				break
			found.add((model, key))
			model = nested(model, key)
	return found


def whitelisted(path: Path) -> set[str]:
	tree = ast.parse(path.read_text(encoding="utf-8"))
	return {
		node.name
		for node in tree.body
		if isinstance(node, ast.FunctionDef)
		and any("whitelist" in ast.unparse(decorator) for decorator in node.decorator_list)
	}


class DeclarationTest(TestCase):
	def test_every_declared_key_of_a_view_model_is_one_of_views_keys(self):
		for name, keys in declared("VIEW_KEYS").items():
			with self.subTest(view=name):
				self.assertIn(name, views.KEYS)
				self.assertEqual(sorted(set(keys) - set(views.KEYS[name])), [])

	def test_the_page_reads_every_key_of_a_view_model_that_holds_another_view_model(self):
		"""Nested content the server adds, such as the discounts of a preview, is not left out unseen."""
		for name, keys in declared("VIEW_KEYS").items():
			with self.subTest(view=name):
				self.assertEqual(sorted(set(views.NESTED.get(name, {})) - set(keys)), [])

	def test_a_value_has_one_name_in_one_map(self):
		names = [*declared("VIEW_KEYS"), *declared("RESULT_KEYS"), *declared("PROVIDER_KEYS")]
		self.assertEqual(len(names), len(set(names)))
		self.assertEqual(sorted(set(declared("RESULT_KEYS")) & set(views.KEYS)), [])


class ProviderTest(TestCase):
	def test_a_reason_or_check_of_a_proposal_shows_the_state_the_provider_gives_it(self):
		"""Interface 1 sends reasons as plain sentences; a reason that carries its own state is shown with it, and
		one without a state neutrally, never with a tick of the page's own."""
		self.assertEqual(declared("PROVIDER_KEYS")["proposal_reason"], ("text", "passed"))
		view = (BUNDLE / "components" / "ProposalView.vue").read_text(encoding="utf-8")
		self.assertNotRegex(view, r"✓ \{\{ reason \}\}")


class ComponentTest(TestCase):
	def test_every_key_a_component_reads_is_declared(self):
		maps = everything_declared()
		for file, source in sources().items():
			with self.subTest(file=file):
				self.assertEqual(
					sorted((model, key) for model, key in reads(source, set(maps)) if key not in maps[model]),
					[],
				)

	def test_every_declared_key_is_read_somewhere(self):
		maps = everything_declared()
		used = set().union(*(reads(source, set(maps)) for source in sources().values()))
		declared_keys = {(model, key) for model, keys in maps.items() for key in keys}
		self.assertEqual(sorted(declared_keys - used), [])

	def test_the_reads_are_found(self):
		"""The pattern finds what it should and nothing else."""
		source = (
			"row.date store.detail.row.actions.includes this.list.rows event.key .bankbote-row.selected "
			"row?.name props.detail.kinds.find(x) row.counterparty.value"
		)
		self.assertEqual(
			reads(source, {"row", "detail", "list", "fact"}),
			{
				("row", "date"),
				("detail", "row"),
				("row", "actions"),
				("list", "rows"),
				("row", "name"),
				("detail", "kinds"),
				("row", "counterparty"),
				("fact", "value"),
			},
		)


class MethodTest(TestCase):
	def called(self, pattern: str) -> set[str]:
		return set(re.findall(pattern, (BUNDLE / "store.js").read_text(encoding="utf-8")))

	def test_the_page_calls_only_whitelisted_methods_of_the_api(self):
		called = self.called(r'\b(?:read|write|call_write)\("(\w+)"')
		self.assertGreater(len(called), 10)
		self.assertEqual(sorted(called - whitelisted(API)), [])

	def test_the_page_calls_only_whitelisted_methods_of_the_provider_api(self):
		called = self.called(r'(?:PROVIDER \+ |call_provider\()"(\w+)"')
		self.assertEqual(sorted(called), ["confirm", "proposals", "reject", "status"])
		self.assertEqual(sorted(called - whitelisted(PROVIDER_API)), [])


def evidence_marks() -> dict[str, dict[str, set[str]]]:
	"""The table of evidence marks in evidence.js: for each mark, its reason codes and the weaker ones."""
	source = (BUNDLE / "evidence.js").read_text(encoding="utf-8")
	table = source[source.index("const MARKS = [") : source.index("];", source.index("const MARKS = ["))]
	marks = {}
	for block in re.split(r"\n\t\{", table)[1:]:
		code = re.search(r'code: "(\w+)"', block)[1]
		lists = {
			key: set(re.findall(r'"(\w+)"', value))
			for key, value in re.findall(r"(\w+): \[([^\]]*)\]", block)
		}
		marks[code] = {"reasons": lists.get("reasons", set()), "weaker": lists.get("weaker", set())}
	return marks


class EvidenceTest(TestCase):
	def test_every_reason_of_a_candidate_lights_exactly_one_mark(self):
		marks = evidence_marks()
		for code in ranking.TIERS:
			with self.subTest(reason=code):
				self.assertEqual(
					[mark for mark, value in marks.items() if code in value["reasons"]].__len__(), 1
				)
		self.assertEqual(set().union(*(value["reasons"] for value in marks.values())), set(ranking.TIERS))

	def test_the_name_lights_on_every_name_reason_and_an_initial_only_weaker(self):
		name = evidence_marks()["name"]
		self.assertEqual(
			name["reasons"],
			{
				ranking.NAME_MATCHES,
				ranking.PARTY_NAME_IN_COUNTERPARTY,
				ranking.COUNTERPARTY_NAME_IN_PARTY,
				ranking.NAME_WITH_INITIAL,
			},
		)
		self.assertEqual(name["weaker"], {ranking.NAME_WITH_INITIAL})

	def test_the_print_of_a_document_shows_its_facts_in_its_currency(self):
		self.assertEqual(views.NESTED["attachment"], {"facts": "field"})
		self.assertTrue({"facts", "currency"} <= set(declared("VIEW_KEYS")["attachment"]))

	def test_the_marked_words_of_the_name_are_the_servers_name_words(self):
		"""The page marks exactly the words the server says matched, never words it finds itself."""
		facts = (BUNDLE / "components" / "RowFacts.vue").read_text(encoding="utf-8")
		self.assertIn("candidate.name_words", facts)
		self.assertIn("name_words", declared("VIEW_KEYS")["candidate"])


class SelectionAndDatesTest(TestCase):
	def test_the_list_is_asked_with_the_open_row_and_keeps_it_while_it_is_open(self):
		store = (BUNDLE / "store.js").read_text(encoding="utf-8")
		self.assertRegex(store, r"selected: this\.selected")
		self.assertIn("list.selected", store)
		self.assertIn("selected", declared("VIEW_KEYS")["list"])

	def test_a_row_opened_by_a_link_brings_the_page_to_its_company(self):
		store = (BUNDLE / "store.js").read_text(encoding="utf-8")
		self.assertIn("this.follow_company(name, detail.company)", store)
		follow = store[store.index("follow_company(name, company) {") :]
		follow = follow[: follow.index("\n\t},")]
		for line in (
			"this.company = company;",
			'this.bank_account = "";',
			"this.requested = name;",
			"this.reload();",
		):
			with self.subTest(line=line):
				self.assertIn(line, follow)
		self.assertIn("frappe.msgprint(", follow)
		self.assertIn("company", declared("VIEW_KEYS")["detail"])

	def test_the_proposal_chip_and_the_group_come_from_the_row(self):
		for key in ("group", "has_proposal"):
			with self.subTest(key=key):
				self.assertIn(key, declared("VIEW_KEYS")["row"])
		self.assertIn("row.has_proposal", (BUNDLE / "components" / "RowList.vue").read_text(encoding="utf-8"))

	def test_the_list_marks_a_row_whose_text_was_not_searched(self):
		self.assertIn("text_not_searched", declared("VIEW_KEYS")["row"])
		self.assertIn(
			'v-if="row.text_not_searched"',
			(BUNDLE / "components" / "RowList.vue").read_text(encoding="utf-8"),
		)

	def test_every_date_of_a_candidate_is_labelled(self):
		self.assertEqual(
			{"posting_date", "invoice_date", "due_date", "opening"} - set(declared("VIEW_KEYS")["candidate"]),
			set(),
		)
		dates = (BUNDLE / "format.js").read_text(encoding="utf-8")
		for text in ('__("invoice of {0}"', '__("due {0}"', '__("posted {0}"', '__("Opening item")'):
			with self.subTest(text=text):
				self.assertIn(text, dates)
		self.assertIn(
			"candidate_dates(candidate)",
			(BUNDLE / "components" / "RowDetail.vue").read_text(encoding="utf-8"),
		)

	def test_a_date_after_the_payment_lights_no_mark(self):
		marks = evidence_marks()
		self.assertEqual(
			[mark for mark, value in marks.items() if ranking.DATED_AFTER_PAYMENT in value["reasons"]], []
		)

	def test_the_kind_of_invoice_in_a_sentence_is_translated(self):
		self.assertRegex(
			(BUNDLE / "format.js").read_text(encoding="utf-8"), r"TRANSLATED_PARAMETERS = \[\s*\"kind\""
		)


class DataViewTest(TestCase):
	"""The two views of a document: a toggle that is a real control, one key, a remembered choice, a sheet whose
	tables have headings, and a line that says where the data comes from."""

	def component(self, name: str) -> str:
		return (BUNDLE / "components" / name).read_text(encoding="utf-8")

	def test_the_toggle_is_a_pair_of_buttons_that_say_which_is_pressed(self):
		view = self.component("DocumentView.vue")
		toggle = view[
			view.index('class="bankbote-view-toggle"') : view.index(
				"</span>", view.index("bankbote-view-toggle")
			)
		]
		self.assertEqual(len(re.findall(r'<button\s+type="button"', toggle)), 2)
		self.assertEqual(len(re.findall(r":aria-pressed=", toggle)), 2)
		self.assertIn('role="group"', toggle)
		self.assertIn("aria-label", toggle)
		self.assertIn('{{ __("Data") }}', toggle)
		self.assertIn('{{ __("Image") }}', toggle)

	def test_one_key_switches_and_it_is_shown_beside_the_toggle_and_in_the_overview(self):
		keys = (BUNDLE / "keyboard.js").read_text(encoding="utf-8")
		taken = re.findall(r'shortcuts: \[("[^\]]+)\]', keys)
		letters = [item.strip('"') for entry in taken for item in entry.split(", ")]
		self.assertEqual(len(letters), len(set(letters)), "a key is bound twice")
		self.assertIn('shortcuts: ["m"]', keys)
		self.assertIn("page.view()", keys)
		self.assertIn('<kbd class="bankbote-key"', self.component("DocumentView.vue"))
		self.assertRegex(self.component("DocumentView.vue"), r">m</kbd>")
		self.assertIn("view() {", (BUNDLE / "Workbench.vue").read_text(encoding="utf-8"))

	def test_the_large_view_has_the_same_toggle(self):
		self.assertIn("<DocumentView large", self.component("DocumentFocus.vue"))

	def test_the_choice_is_remembered_per_person_in_the_browser_and_survives_a_failing_storage(self):
		store = (BUNDLE / "store.js").read_text(encoding="utf-8")
		self.assertIn("document_view: view", store)
		self.assertIn("saved_layout().document_view", store)
		function = store[
			store.index("function remember_layout") : store.index("// The one state of the page")
		]
		self.assertIn("try {", function)
		self.assertIn("catch (error)", function)
		self.assertIn("...saved_layout()", function)
		self.assertIn("frappe.session.user", store[store.index("function layout_key") :][:120])

	def test_the_data_is_the_default_only_for_an_e_invoice(self):
		module = (BUNDLE / "data_view.js").read_text(encoding="utf-8")
		self.assertIn('owner.data.source === "e_invoice"', module)

	def test_every_table_of_the_sheet_has_a_caption_and_column_headings(self):
		sheet = self.component("DocumentSheet.vue")
		tables = sheet.count("<table")
		self.assertEqual(tables, 3)
		self.assertEqual(sheet.count("<caption"), tables)
		self.assertEqual(sheet.count("<thead>"), tables)
		self.assertEqual(len(re.findall(r'<th scope="col"', sheet)), len(re.findall(r"<th\b", sheet)))

	def test_numbers_are_right_aligned_in_tabular_figures_and_never_cut(self):
		sheet = self.component("DocumentSheet.vue")
		css = sheet[sheet.index("<style>") :]
		rule = css[css.index(".bankbote-sheet-table .bankbote-sheet-num") :][:300]
		for declaration in ("text-align: right", "white-space: nowrap", "font-variant-numeric: tabular-nums"):
			self.assertIn(declaration, rule)
		self.assertNotIn("text-overflow", css)
		self.assertNotRegex(css, r"overflow:\s*hidden")
		self.assertIn("overflow-wrap: anywhere", css)

	def test_the_sheet_uses_the_colours_of_the_page_and_none_of_its_own(self):
		sheet = self.component("DocumentSheet.vue")
		css = sheet[sheet.index("<style>") :]
		self.assertNotRegex(css, r"#[0-9a-fA-F]{3,8}\b")
		self.assertNotRegex(css, r"\brgba?\(")
		self.assertIn("var(--border-color)", css)

	def test_empty_parts_are_left_out_not_shown_as_not_available(self):
		sheet = self.component("DocumentSheet.vue")
		self.assertNotRegex(sheet, r"n/a|N/A|not available", "no placeholder for what is missing")
		self.assertIn("pairs.filter((pair) => pair.value)", sheet)

	def test_the_pane_says_where_the_data_comes_from_and_where_the_posted_document_differs(self):
		view = self.component("DocumentView.vue")
		self.assertIn("bankbote-data-source", view)
		self.assertIn("Data of the posted document", view)
		self.assertIn("bankbote-data-differs", view)
		self.assertIn('role="status"', view)
		self.assertEqual(views.NESTED["document_data"]["differences"], "data_difference")

	def test_a_candidate_with_an_e_invoice_says_so(self):
		self.assertIn("candidate.data", self.component("RowDetail.vue"))
		self.assertIn("voucher.data", self.component("RowFacts.vue"))

	def test_the_data_models_are_named_apart_from_every_other_map(self):
		declared_names = [*declared("VIEW_KEYS"), *declared("RESULT_KEYS"), *declared("PROVIDER_KEYS")]
		for name in views.KEYS:
			if name.startswith("data_") or name == "document_data":
				self.assertEqual(declared_names.count(name), 1, name)
				self.assertEqual(sorted(set(views.KEYS[name]) - set(declared("VIEW_KEYS")[name])), [], name)
				self.assertEqual(sorted(set(declared("VIEW_KEYS")[name]) - set(views.KEYS[name])), [], name)


class SheetWordsTest(TestCase):
	"""The sheet speaks in words, keeps long texts readable and never clamps a number."""

	def sheet(self) -> str:
		return (BUNDLE / "components" / "DocumentSheet.vue").read_text(encoding="utf-8")

	def test_a_country_shows_by_its_name_with_the_code_as_a_tooltip(self):
		sheet = self.sheet()
		self.assertIn("data_party.country_name", sheet)
		self.assertIn("Country code {0}", sheet)
		self.assertEqual({"country", "country_name"} - set(declared("VIEW_KEYS")["data_party"]), set())

	def test_the_standard_category_is_not_shown_and_the_others_by_their_word(self):
		sheet = self.sheet()
		self.assertIn("shows_category(data_line.vat_category)", sheet)
		self.assertIn("data_line.vat_category_word", sheet)
		self.assertIn("data_adjustment.vat_category_word", sheet)

	def test_a_scheme_is_never_shown_as_a_bare_code(self):
		sheet = self.sheet()
		self.assertIn("split_scheme(", sheet)
		self.assertIn("scheme_word(", sheet)

	def test_notes_terms_and_descriptions_are_clamped_with_show_all_and_numbers_never(self):
		sheet = self.sheet()
		self.assertEqual(sheet.count("<ClampedText"), 3)
		clamped = (BUNDLE / "components" / "ClampedText.vue").read_text(encoding="utf-8")
		self.assertIn("-webkit-line-clamp", clamped)
		self.assertIn(":aria-expanded", clamped)
		self.assertNotRegex(sheet, r"<ClampedText[^>]*(money|quantity_text|percent)\(")

	def test_the_head_names_the_number_and_the_date_and_a_posted_document_its_outstanding_amount(self):
		sheet = self.sheet()
		self.assertIn("bankbote-sheet-date", sheet)
		self.assertIn('__("Outstanding amount")', sheet)
		self.assertIn('document_data.source === "posted_document"', sheet)

	def test_the_image_opens_on_the_file_the_data_was_read_from(self):
		store = (BUNDLE / "store.js").read_text(encoding="utf-8")
		self.assertIn("file_index(this.documents, this.document_data.file)", store)
