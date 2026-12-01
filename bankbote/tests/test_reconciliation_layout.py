"""The layout of the Reconciliation Workbench: panes whose widths a person sets with separators, rows of the list
of one height, a head and facts of the open bank transaction that are as tall for one row as for the next, and
candidates of one structure. The rules of layout.js, description_clamp.js and detail_in_view.js and the store's
widths run with Node (their sources run as they are, with the few globals of the desk stubbed; where Node is
missing those tests are skipped); the components are read without Node. How the page looks is seen in the
harness under tests/workbench_harness."""

import json
import re
import shutil
import subprocess
from pathlib import Path
from unittest import TestCase, skipUnless

APP = Path(__file__).resolve().parents[1]
BUNDLE = APP / "public" / "js" / "reconciliation_workbench"
NODE = shutil.which("node")


def source(name: str) -> str:
	return (BUNDLE / name).read_text(encoding="utf-8")


def plain(name: str) -> str:
	"""A module's source without its imports and exports, so that several run in one scope."""
	text = re.sub(r"^import [^;]*;$", "", source(name), flags=re.MULTILINE)
	return re.sub(r"^export ", "", text, flags=re.MULTILINE)


def node(code: str):
	done = subprocess.run([NODE, "-e", code], capture_output=True, text=True, check=True, timeout=30)  # noqa: S603
	return json.loads(done.stdout)


def run(module: str, script: str):
	assert "import " not in source(module), f"{module} is run as it is, so it imports nothing"
	return node(plain(module) + f"\nconsole.log(JSON.stringify({script}));")


def rule(sheet: str, selector: str) -> str:
	"""The declarations of the first rule of a style sheet with exactly this selector."""
	found = re.search(rf"(?:^|\}}|\*/)\s*{re.escape(selector)} \{{([^}}]*)\}}", sheet)
	assert found, selector
	return found[1]


DEFAULTS = {"list": 20, "document": 46, "narrow_list": 27, "preview": 30}
SHARES = json.dumps(DEFAULTS)


@skipUnless(NODE, "Node is not installed")
class SeparatorRulesTest(TestCase):
	def test_the_page_has_two_separators_with_the_document_beside_the_booking_and_two_without(self):
		self.assertEqual(run("layout.js", "[WIDE, NARROW]"), [
			{"left": "list", "right": "document"},
			{"left": "narrow_list", "right": "preview"},
		])  # fmt: skip
		self.assertEqual(run("layout.js", "Object.keys(SEPARATORS).sort()"), sorted(DEFAULTS))

	def test_the_defaults_keep_the_document_and_the_booking_as_wide_as_they_were(self):
		"""On a site in a window of 1800 pixels the panes are 1505 pixels wide: the document keeps its 46 %."""
		self.assertEqual(run("layout.js", "saved_shares({})"), DEFAULTS)
		self.assertEqual(
			run("layout.js", f"pane_columns(1505, {SHARES}, WIDE)"),
			{"left": 301, "middle": 484, "right": 692},
		)

	def test_a_remembered_share_is_taken_and_anything_else_is_the_default(self):
		saved = '{ list_width: 31.5, document_width: 52, narrow_list_width: "wide", preview_width: null }'
		self.assertEqual(
			run("layout.js", f"saved_shares({saved})"),
			{"list": 31.5, "document": 52, "narrow_list": 27, "preview": 30},
		)
		for nothing in ("null", "undefined", "[]", '"x"'):
			with self.subTest(saved=nothing):
				self.assertEqual(run("layout.js", f"saved_shares({nothing})"), DEFAULTS)

	def test_the_share_the_browser_remembered_for_the_document_is_still_read(self):
		"""Before there were several separators the browser kept the document's share as document_width."""
		self.assertEqual(run("layout.js", "SEPARATORS.document.key"), "document_width")
		self.assertEqual(run("layout.js", "saved_shares({ document_width: 58 }).document"), 58)

	def test_a_share_stays_within_the_limits_of_its_separator(self):
		for name in DEFAULTS:
			with self.subTest(separator=name):
				low, high = run("layout.js", f'[SEPARATORS["{name}"].min, SEPARATORS["{name}"].max]')
				self.assertEqual(run("layout.js", f'clamped_share("{name}", 1)'), low)
				self.assertEqual(run("layout.js", f'clamped_share("{name}", 99)'), high)
				self.assertLess(low, DEFAULTS[name])
				self.assertGreater(high, DEFAULTS[name])
		self.assertEqual(run("layout.js", 'clamped_share("list", 23.4567)'), 23.5)
		self.assertEqual(run("layout.js", 'clamped_share("list", NaN)'), 20)

	def test_no_pane_gets_narrower_than_it_can_be_read(self):
		narrowest = run("layout.js", "NARROWEST")
		for width in (975, 1140, 1305, 1505, 2200):
			for names in ("WIDE", "NARROW"):
				for shares in (SHARES, "{ list: 40, document: 65, narrow_list: 45, preview: 45 }"):
					with self.subTest(width=width, names=names, shares=shares):
						columns = run("layout.js", f"pane_columns({width}, {shares}, {names})")
						left, right = run("layout.js", f"[{names}.left, {names}.right]")
						self.assertGreaterEqual(columns["left"], narrowest[left])
						self.assertGreaterEqual(columns["right"], narrowest[right])
						self.assertGreaterEqual(columns["middle"], narrowest["middle"])
						used = columns["left"] + columns["middle"] + columns["right"]
						self.assertEqual(used + 2 * run("layout.js", "SEPARATOR_WIDTH"), width)

	def test_the_middle_is_served_first_and_the_list_gives_way_last(self):
		columns = run("layout.js", "pane_columns(1000, { narrow_list: 45, preview: 45 }, NARROW)")
		self.assertEqual(columns["middle"], run("layout.js", "NARROWEST.middle"))
		self.assertEqual(columns["right"], run("layout.js", "NARROWEST.preview"))
		self.assertGreater(columns["left"], run("layout.js", "NARROWEST.narrow_list"))

	def test_a_dragged_share_stops_where_the_middle_would_get_too_narrow(self):
		page = f"{{ width: 1505, shares: {SHARES}, names: WIDE }}"
		share = run("layout.js", f'limited_share("document", 65, {page})')
		self.assertLess(share, 65)
		columns = run("layout.js", f"pane_columns(1505, {{ ...{SHARES}, document: {share} }}, WIDE)")
		self.assertGreaterEqual(columns["middle"], run("layout.js", "NARROWEST.middle"))
		self.assertAlmostEqual(columns["right"], 1505 * share / 100, delta=1)
		self.assertEqual(run("layout.js", f'limited_share("document", 40, {page})'), 40)

	def test_a_dragged_share_stops_at_the_least_width_of_its_own_pane(self):
		page = f"{{ width: 1505, shares: {SHARES}, names: WIDE }}"
		share = run("layout.js", f'limited_share("list", 1, {page})')
		self.assertAlmostEqual(1505 * share / 100, run("layout.js", "NARROWEST.list"), delta=1)

	def test_the_pointer_gives_the_share_of_the_pane_on_the_separators_outer_side(self):
		box = "{ left: 100, right: 1100 }"
		self.assertEqual(run("layout.js", f'share_at("list", 400, {box})'), 30)
		self.assertEqual(run("layout.js", f'share_at("narrow_list", 400, {box})'), 30)
		self.assertEqual(run("layout.js", f'share_at("document", 400, {box})'), 70)
		self.assertEqual(run("layout.js", f'share_at("preview", 900, {box})'), 20)
		self.assertEqual(run("layout.js", 'share_at("list", 400, { left: 0, right: 0 })'), 20)

	def test_an_arrow_moves_the_separator_its_way(self):
		step = run("layout.js", "KEY_STEP")
		self.assertEqual(run("layout.js", 'keyed_share("list", 20, "ArrowRight")'), 20 + step)
		self.assertEqual(run("layout.js", 'keyed_share("list", 20, "ArrowLeft")'), 20 - step)
		self.assertEqual(run("layout.js", 'keyed_share("document", 46, "ArrowLeft")'), 46 + step)
		self.assertEqual(run("layout.js", 'keyed_share("document", 46, "ArrowRight")'), 46 - step)
		self.assertEqual(run("layout.js", 'keyed_share("list", 40, "ArrowRight")'), 40)

	def test_home_and_end_go_to_the_limits_and_enter_returns_to_the_default(self):
		self.assertEqual(run("layout.js", 'keyed_share("preview", 33, "Home")'), 20)
		self.assertEqual(run("layout.js", 'keyed_share("preview", 33, "End")'), 45)
		self.assertEqual(run("layout.js", 'keyed_share("preview", 33, "Enter")'), 30)

	def test_any_other_key_is_not_the_separators(self):
		for key in ("ArrowDown", "ArrowUp", "j", "1", " ", "Escape", "Tab"):
			with self.subTest(key=key):
				self.assertIsNone(run("layout.js", f'keyed_share("list", 20, {json.dumps(key)})'))


STORE_GLOBALS = """
const reactive = (value) => value;
const frappe = { session: { user: "test@example.com" }, datetime: { get_today: () => "2026-01-01" } };
const kept = { "bankbote.reconciliation_workbench.layout.test@example.com": JSON.stringify(SAVED) };
const window = { localStorage: { getItem: (key) => kept[key] || null, setItem: (key, value) => { kept[key] = value; } } };
const __ = (text) => text;
const moment = () => ({ subtract: () => ({ startOf: () => ({ format: () => "2025-12-01" }) }) });
const remembered_layout = () => JSON.parse(kept["bankbote.reconciliation_workbench.layout.test@example.com"]);
"""


def run_store(script: str, saved: str = "{}"):
	code = (
		STORE_GLOBALS.replace("SAVED", saved)
		+ plain("data_view.js")
		+ plain("form_rules.js")
		+ plain("layout.js")
		+ plain("zoom.js")
		+ plain("store.js")
	)
	return node(code + f"\nconsole.log(JSON.stringify(({script})));")


@skipUnless(NODE, "Node is not installed")
class StoreWidthsTest(TestCase):
	def test_the_store_starts_with_the_defaults(self):
		self.assertEqual(run_store("store.pane_widths"), DEFAULTS)
		self.assertFalse(run_store("store.resizing"))

	def test_the_store_starts_with_what_the_browser_remembered(self):
		saved = '{ document_width: 52, list_width: 25, document_view: "data" }'
		self.assertEqual(run_store("store.pane_widths", saved), {**DEFAULTS, "document": 52, "list": 25})

	def test_every_separator_is_remembered_by_the_same_mechanism_under_its_own_name(self):
		script = """(
			store.set_pane_width("list", 24),
			store.set_pane_width("document", 50),
			store.set_pane_width("narrow_list", 30),
			store.set_pane_width("preview", 35),
			[store.pane_widths, remembered_layout()]
		)"""
		widths, kept = run_store(script)
		self.assertEqual(widths, {"list": 24, "document": 50, "narrow_list": 30, "preview": 35})
		self.assertEqual(
			kept, {"list_width": 24, "document_width": 50, "narrow_list_width": 30, "preview_width": 35}
		)

	def test_a_width_is_remembered_without_losing_the_view_of_the_document(self):
		kept = run_store(
			'(store.set_pane_width("list", 24), remembered_layout())', '{ document_view: "data" }'
		)
		self.assertEqual(kept, {"document_view": "data", "list_width": 24})

	def test_a_share_is_limited_by_the_page_as_it_stands(self):
		page = "{ width: 1505, names: WIDE }"
		share = run_store(f'(store.set_pane_width("document", 65, {page}), store.pane_widths.document)')
		self.assertLess(share, 65)
		self.assertGreater(share, 46)
		self.assertEqual(run_store('(store.set_pane_width("document", 99), store.pane_widths.document)'), 65)

	def test_the_page_works_when_the_browser_keeps_nothing(self):
		script = """(
			window.localStorage.setItem = () => { throw new Error("full"); },
			store.set_pane_width("list", 24),
			store.pane_widths.list
		)"""
		self.assertEqual(run_store(script), 24)

	def test_the_store_has_one_way_to_set_a_width(self):
		store = source("store.js")
		self.assertEqual(len(re.findall(r"^\tset_\w*width\(", store, re.MULTILINE)), 1)
		self.assertNotIn(
			"set_document_width", "".join(source(name) for name in ("store.js", "Workbench.vue"))
		)
		self.assertIn("remember_layout({ [SEPARATORS[name].key]: share })", store)


@skipUnless(NODE, "Node is not installed")
class DescriptionClampTest(TestCase):
	def state(self, full: float, shown: float, marks: list) -> dict:
		measured = f"{{ full_height: {full}, shown_height: {shown}, mark_tops: {json.dumps(marks)} }}"
		return run("description_clamp.js", f"clamp_state({measured})")

	def test_the_description_shows_two_lines(self):
		self.assertEqual(run("description_clamp.js", "DESCRIPTION_LINES"), 2)

	def test_a_text_that_shows_whole_needs_no_control(self):
		self.assertEqual(self.state(39, 39, [0, 19.5]), {"long": False, "hidden_match": False})
		self.assertEqual(self.state(19.5, 39, []), {"long": False, "hidden_match": False})
		# The browser rounds the two heights differently by up to a pixel.
		self.assertFalse(self.state(39.6, 39, [])["long"])

	def test_a_longer_text_offers_the_rest(self):
		self.assertEqual(self.state(175.5, 39, []), {"long": True, "hidden_match": False})

	def test_a_match_in_the_lines_in_view_is_not_hidden(self):
		self.assertEqual(self.state(175.5, 39, [0, 19.5]), {"long": True, "hidden_match": False})

	def test_a_match_below_the_lines_in_view_is_said_to_be_hidden(self):
		self.assertEqual(self.state(175.5, 39, [19.5, 39]), {"long": True, "hidden_match": True})
		self.assertTrue(self.state(175.5, 39, [156])["hidden_match"])


ROWS = '[{ name: "BT-1", date: "2027-01-14" }, { name: "BT-2", date: "2027-01-15" }]'
DETAIL = '{ row: { name: "BT-1" }, candidates: [{ name: "RE-1" }], vouchers: [], notes: [], kinds: [] }'


@skipUnless(NODE, "Node is not installed")
class DetailInViewTest(TestCase):
	def view(self, detail: str, state: str, selected: str, rows: str = ROWS) -> dict:
		return run("detail_in_view.js", f"detail_in_view({detail}, {json.dumps(state)}, {selected}, {rows})")

	def test_the_loaded_detail_of_the_selected_row_is_shown_as_it_is(self):
		view = self.view(DETAIL, "ready", '"BT-1"')
		self.assertFalse(view["pending"])
		self.assertEqual(view["detail"]["candidates"], [{"name": "RE-1"}])

	def test_while_the_next_row_loads_the_row_of_the_list_stands_in_its_place(self):
		"""The store still holds the detail of the row before; nothing of it is shown for the new row."""
		view = self.view(DETAIL, "loading", '"BT-2"')
		self.assertTrue(view["pending"])
		self.assertEqual(view["detail"]["row"], {"name": "BT-2", "date": "2027-01-15"})
		for key in ("candidates", "vouchers", "notes", "kinds"):
			with self.subTest(key=key):
				self.assertEqual(view["detail"][key], [])
		self.assertFalse(view["detail"]["not_unique"])

	def test_a_row_loaded_again_is_pending_too(self):
		self.assertTrue(self.view(DETAIL, "loading", '"BT-1"')["pending"])

	def test_a_detail_of_another_row_is_never_shown_for_the_selected_one(self):
		view = self.view(DETAIL, "ready", '"BT-2"')
		self.assertTrue(view["pending"])
		self.assertEqual(view["detail"]["row"]["name"], "BT-2")

	def test_a_row_the_list_does_not_have_shows_nothing_until_it_is_loaded(self):
		self.assertEqual(self.view("null", "loading", '"BT-9"'), {"detail": None, "pending": True})

	def test_nothing_selected_and_a_failed_load_show_no_detail(self):
		self.assertEqual(self.view(DETAIL, "ready", "null"), {"detail": None, "pending": False})
		self.assertEqual(self.view(DETAIL, "failed", '"BT-1"'), {"detail": None, "pending": False})


class SeparatorComponentTest(TestCase):
	def setUp(self):
		self.separator = source("components/PaneSeparator.vue")
		self.workbench = source("Workbench.vue")
		self.template = self.workbench[: self.workbench.index("<script setup>")]

	def test_it_is_a_focusable_separator_that_says_where_it_stands(self):
		tag = re.search(r"<div\s[^>]*role=\"separator\"[^>]*>", self.separator, re.DOTALL)[0]
		for attribute in (
			'tabindex="0"',
			'aria-orientation="vertical"',
			":aria-label=",
			':aria-valuenow="Math.round(store.pane_widths[name])"',
			':aria-valuemin="limits.min"',
			':aria-valuemax="limits.max"',
		):
			with self.subTest(attribute=attribute):
				self.assertIn(attribute, tag)

	def test_it_is_dragged_with_the_pointer_captured(self):
		"""Over the frame of a document the pointer would be lost to the frame otherwise."""
		for handler in (
			'@pointerdown="start"',
			'@pointermove="move"',
			'@pointerup="stop"',
			'@pointercancel="stop"',
		):
			with self.subTest(handler=handler):
				self.assertIn(handler, self.separator)
		self.assertIn("setPointerCapture(event.pointerId)", self.separator)
		self.assertIn("share_at(props.name, event.clientX, box)", self.separator)
		self.assertNotIn("window.addEventListener", self.separator)

	def test_a_double_click_returns_to_the_default(self):
		self.assertIn('@dblclick="store.set_pane_width(name, limits.fallback)"', self.separator)

	def test_its_keys_come_from_the_rules_and_are_not_also_keys_of_the_page(self):
		"""Enter on the separator would post the preview, the right arrow open the bank transaction."""
		self.assertIn('@keydown="key"', self.separator)
		handler = self.separator[self.separator.index("function key(event)") :]
		handler = handler[: handler.index("\n}\n")]
		self.assertIn("keyed_share(props.name, store.pane_widths[props.name], event.key)", handler)
		self.assertIn("if (share === null) return;", handler)
		self.assertIn("event.preventDefault();", handler)
		self.assertIn("event.stopPropagation();", handler)
		self.assertLess(handler.index("share === null"), handler.index("event.stopPropagation()"))

	def test_the_page_has_one_separator_component_for_both_separators(self):
		self.assertEqual(self.template.count("<PaneSeparator"), 2)
		self.assertIn(':name="separators.left"', self.template)
		self.assertIn(':name="separators.right"', self.template)
		self.assertEqual(self.template.count('role="separator"'), 0)
		for old in ("start_resize", "bankbote-divider", "--bankbote-document-width"):
			with self.subTest(old=old):
				self.assertNotIn(old, self.workbench)

	def test_the_separators_stand_between_the_list_the_booking_and_the_pane_on_the_right(self):
		order = [
			self.template.index("<RowList />"),
			self.template.index(':name="separators.left"'),
			self.template.index('<div v-if="wide" class="bankbote-middle">'),
			self.template.index(':name="separators.right"'),
			self.template.index('<DocumentView v-if="wide" />'),
		]
		self.assertEqual(order, sorted(order))
		self.assertEqual(
			self.template.count('<PaneSeparator v-if="beside"') + self.template.count('v-if="beside"\n'), 2
		)

	def test_the_document_stands_beside_the_booking_from_1600_pixels_and_the_panes_stack_below_1280(self):
		self.assertIn('window.matchMedia("(min-width: 1600px)")', self.workbench)
		self.assertIn('window.matchMedia("(min-width: 1280px)")', self.workbench)
		self.assertIn("wide.value ? WIDE_SEPARATORS : NARROW", self.workbench)
		self.assertIn("if (!beside.value) return null;", self.workbench)

	def test_the_columns_are_computed_from_the_measured_width(self):
		self.assertIn("pane_columns(width.value, shares, separators.value)", self.workbench)
		self.assertIn("new ResizeObserver(", self.workbench)
		self.assertIn(':style="columns"', self.template)

	def test_while_a_separator_is_dragged_nothing_is_selected_and_a_frame_takes_no_pointer(self):
		self.assertIn("resizing: store.resizing", self.template)
		self.assertIn("user-select: none", rule(self.workbench, ".bankbote-panes.resizing"))
		self.assertIn("pointer-events: none", rule(self.workbench, ".bankbote-panes.resizing iframe"))


class ListRowTest(TestCase):
	def setUp(self):
		self.view = source("components/RowList.vue")
		self.row = self.view[self.view.index("<DropTarget") : self.view.index("</DropTarget>")]

	def test_a_row_is_two_lines_beside_the_tile_of_its_icon(self):
		areas = re.findall(r'"([a-z ]+)"', rule(self.view, ".bankbote-row"))
		self.assertEqual(areas, ["mark icon name amount", "mark icon second second"])

	def test_the_icon_is_a_tile_of_28_pixels(self):
		self.assertIn('<BrandIcon class="bankbote-row-icon" :icon="row.icon" size="xl" />', self.row)
		icon = source("components/BrandIcon.vue")
		self.assertRegex(icon, r"\.bankbote-icon\.size-xl \{[^}]*width: 28px;[^}]*height: 28px;")
		self.assertRegex(icon, r"\.bankbote-icon\.size-xxl \{[^}]*width: 36px;[^}]*height: 36px;")
		self.assertRegex(icon, r"SIZES = \{[^}]*xl: 28, xxl: 36 \}")

	def test_the_counterparty_and_the_text_are_one_line_each_and_cut_with_an_ellipsis(self):
		for selector in (".bankbote-counterparty", ".bankbote-text"):
			with self.subTest(selector=selector):
				declarations = rule(self.view, selector)
				for declaration in ("white-space: nowrap", "overflow: hidden", "text-overflow: ellipsis"):
					self.assertIn(declaration, declarations)
		self.assertNotIn("-webkit-line-clamp", self.view)

	def test_the_whole_counterparty_is_in_its_tooltip(self):
		self.assertIn(""":title="__('Counterparty: {0}', [fact_text(row.counterparty)])\"""", self.row)

	def test_the_second_line_is_the_date_and_the_text(self):
		second = self.row[self.row.index('class="bankbote-row-second"') :]
		self.assertLess(second.index("date_text(row.date)"), second.index("text_of(row)"))
		self.assertNotIn("shortened(", self.view)

	def test_the_amount_keeps_its_sign_and_its_colour(self):
		self.assertIn('<span class="bankbote-amount" :class="row.direction">', self.row)
		self.assertIn("signed_money(row.unallocated, row.currency, row.direction)", self.row)

	def test_the_checkbox_the_chips_the_symbol_and_the_keyboard_selection_stay(self):
		for kept in (
			'class="bankbote-mark"',
			"store.toggle_mark(row.name)",
			"moved(row).label",
			"row.has_proposal && row.state !== 'proposal'",
			"symbol(row).sign",
			'role="option"',
			":aria-selected=",
			'@files="(files) => store.drop_files(files, row.name)"',
		):
			with self.subTest(kept=kept):
				self.assertIn(kept, self.row)
		self.assertIn('class="bankbote-group-head"', self.view)
		self.assertIn("element.scrollIntoView", self.view)

	def test_a_chip_is_cut_before_it_adds_a_line(self):
		chip = rule(self.view, ".bankbote-row-second .bankbote-chip")
		self.assertIn("text-overflow: ellipsis", chip)
		self.assertIn("min-width: 0", chip)
		self.assertNotIn("flex-wrap", rule(self.view, ".bankbote-row-second"))


class HeadTest(TestCase):
	def setUp(self):
		self.view = source("components/RowFacts.vue")
		self.head = self.view[
			self.view.index('<header class="bankbote-head">') : self.view.index("</header>")
		]

	def test_the_icon_stands_beside_the_name_it_belongs_to(self):
		icon = self.head.index('<BrandIcon class="bankbote-head-icon" :icon="row.icon" size="xxl" />')
		name = self.head.index('<strong v-if="is_known(row.counterparty)">')
		amount = self.head.index("signed_money(row.amount, row.currency, row.direction)")
		self.assertLess(icon, name)
		self.assertLess(name, amount)
		areas = re.findall(r'"([a-z ]+)"', rule(self.view, ".bankbote-head"))
		self.assertEqual(areas, ["icon title amount", "meta meta meta"])

	def test_the_name_is_one_line_with_the_whole_name_in_its_tooltip(self):
		declarations = rule(self.view, ".bankbote-head-name")
		for declaration in ("white-space: nowrap", "overflow: hidden", "text-overflow: ellipsis"):
			self.assertIn(declaration, declarations)
		self.assertIn(
			"""class="bankbote-head-name" :title="__('Counterparty: {0}', [fact_text(row.counterparty)])\"""",
			self.head,
		)

	def test_one_line_holds_the_direction_the_date_the_state_the_bank_transaction_and_copy_row(self):
		meta = self.head[self.head.index('<div class="bankbote-head-meta">') :]
		order = [
			meta.index('class="bankbote-direction"'),
			meta.index("date_text(row.date)"),
			meta.index("__(row.state_label)"),
			meta.index("row.possible_duplicate"),
			meta.index("row.payment_service"),
			meta.index(
				'<OpenLink class="bankbote-open" doctype="Bank Transaction" :name="row.name" :text="row.name" />'
			),
			meta.index('<CopyRowButton :row="row" />'),
		]
		self.assertEqual(order, sorted(order))

	def test_the_line_never_wraps(self):
		declarations = rule(self.view, ".bankbote-head-meta")
		self.assertIn("white-space: nowrap", declarations)
		self.assertNotIn("flex-wrap", declarations)
		self.assertIn("height:", declarations)

	def test_what_gives_way_is_ordered_and_the_direction_and_the_date_never_do(self):
		"""The words of copy row first, then the name of the bank transaction from its start, the state, and
		last a possible duplicate or the payment service."""
		for selector in (".bankbote-direction", ".bankbote-head-date"):
			with self.subTest(selector=selector):
				self.assertIn("flex: none", rule(self.view, selector))

		def shrink(sheet: str, selector: str) -> int:
			declarations = rule(sheet, selector)
			found = re.search(r"flex-shrink: (\d+)|flex: 0 (\d+) auto", declarations)
			return int(found[1] or found[2])

		flag = shrink(self.view, ".bankbote-head-meta > .bankbote-chip")
		state = shrink(self.view, ".bankbote-head-meta > .bankbote-chip.bankbote-head-state")
		name = shrink(self.view, ".bankbote-head-meta .bankbote-open")
		words = shrink(source("components/CopyRowButton.vue"), ".bankbote-copy-row.bankbote-copy")
		self.assertGreaterEqual(state, 1000 * flag)
		self.assertGreaterEqual(name, 1000 * state)
		self.assertGreaterEqual(words, 1000 * name)

	def test_the_name_of_the_bank_transaction_is_cut_at_its_start(self):
		"""Its end is what tells one bank transaction from the next."""
		text = rule(self.view, ".bankbote-head-meta .bankbote-open-text")
		self.assertIn("direction: rtl", text)
		self.assertIn("text-overflow: ellipsis", text)

	def test_copy_row_keeps_its_symbol_and_its_key_and_shows_its_words_whole_or_not(self):
		button = source("components/CopyRowButton.vue")
		order = [
			button.index("bankbote-copy-row-icon"),
			button.index(">y</kbd>"),
			button.index('__("Copy row")'),
		]
		self.assertEqual(order, sorted(order))
		declarations = rule(button, ".bankbote-copy-row.bankbote-copy")
		for declaration in ("flex-wrap: wrap", "overflow: hidden", "height:"):
			self.assertIn(declaration, declarations)
		self.assertIn(""":aria-label="__('Copy the bank transaction')\"""", button)


class FactsTest(TestCase):
	def setUp(self):
		self.view = source("components/RowFacts.vue")
		self.template = self.view[: self.view.index("<script setup>")]

	def test_the_labels_stand_in_a_narrow_column_of_one_width(self):
		columns = re.search(
			r"grid-template-columns: ([^;]+);", rule(self.view, ".bankbote-facts > .bankbote-fact-list")
		)[1]
		self.assertRegex(columns, r"^\d+(\.\d+)?rem minmax\(0, 1fr\)$")
		label = rule(self.view, ".bankbote-facts > .bankbote-fact-list > dt")
		self.assertIn("white-space: nowrap", label)
		self.assertIn("height:", label)

	def test_the_long_label_is_short_and_says_the_rest_in_its_tooltip(self):
		self.assertIn('{{ __("Suggested party") }}', self.template)
		self.assertNotIn('{{ __("Party suggested by ERPNext") }}', self.template)
		self.assertEqual(
			self.template.count(
				""":title="__('Party suggested by ERPNext') + ' ' + __('(shown only, never a reason)')\""""
			),
			2,
		)
		self.assertIn('{{ __("ERPNext, shown only") }}', self.template)

	def test_the_iban_and_the_reference_never_wrap_and_stand_in_figures_of_one_width(self):
		declarations = rule(self.view, ".bankbote-facts .bankbote-iban,\n.bankbote-facts .bankbote-reference")
		self.assertIn("white-space: nowrap", declarations)
		self.assertIn("font-variant-numeric: tabular-nums", declarations)
		self.assertIn('<dd class="bankbote-one-line bankbote-iban"', self.template)
		self.assertIn('<dd class="bankbote-one-line bankbote-reference"', self.template)

	def test_the_bank_account_is_one_line_and_its_link_stays(self):
		account = self.template[self.template.index('__("Bank Account") }}') :]
		account = account[: account.index("</dd>")]
		self.assertIn('<span class="bankbote-one-line">{{ row.bank_account }}</span>', account)
		self.assertIn(
			'<OpenLink v-if="row.bank_account" doctype="Bank Account" :name="row.bank_account" />', account
		)
		one_line = rule(self.view, ".bankbote-one-line")
		for declaration in ("white-space: nowrap", "overflow: hidden", "text-overflow: ellipsis"):
			self.assertIn(declaration, one_line)
		self.assertIn("flex: none", rule(self.view, ".bankbote-with-link .bankbote-open-link"))

	def test_the_description_shows_two_lines_and_takes_the_room_of_two(self):
		closed = rule(self.view, ".bankbote-description")
		self.assertIn("-webkit-line-clamp: 2", closed)
		self.assertIn("height: 3em", closed)
		self.assertIn("overflow: hidden", closed)
		opened = rule(self.view, ".bankbote-description.open")
		self.assertIn("-webkit-line-clamp: unset", opened)
		self.assertIn("height: auto", opened)

	def test_a_button_shows_the_rest_and_says_whether_it_is_open(self):
		button = re.search(r"<button\s[^>]*bankbote-more[^>]*>.*?</button>", self.template, re.DOTALL)[0]
		self.assertIn('type="button"', button)
		self.assertIn('v-if="clamp.long"', button)
		self.assertIn(""":aria-expanded="open ? 'true' : 'false'\"""", button)
		self.assertIn('@click="open = !open"', button)
		self.assertNotIn("tabindex", button)
		for text in ('__("more")', '__("less")'):
			with self.subTest(text=text):
				self.assertIn(text, button)

	def test_a_closed_description_says_that_a_marked_fragment_is_in_the_part_not_shown(self):
		button = re.search(r"<button\s[^>]*bankbote-more[^>]*>.*?</button>", self.template, re.DOTALL)[0]
		self.assertIn("'with-match': clamp.hidden_match && !open", button)
		self.assertIn('__("more (match)")', button)
		self.assertIn("__('A marked fragment is in the part that is not shown')", button)
		marked = rule(self.view, ".bankbote-more.with-match")
		self.assertIn("background: var(--alert-bg-warning)", marked)
		self.assertIn("color: var(--alert-text-warning)", marked)

	def test_what_the_button_says_is_measured_on_the_text_as_it_is_drawn(self):
		self.assertIn('import { clamp_state } from "../description_clamp.js";', self.view)
		self.assertIn('element.querySelectorAll("mark")', self.view)
		self.assertIn("new ResizeObserver(", self.view)

	def test_every_row_starts_with_the_description_closed(self):
		self.assertRegex(
			self.view, r"watch\(\s*\(\) => props\.detail\.row\.name,\s*\(\) => \(open\.value = false\)"
		)

	def test_the_bank_data_stays_closed_until_a_person_opens_it(self):
		self.assertIn('<details class="bankbote-bank-data">', self.template)
		self.assertNotRegex(self.template, r"<details[^>]*\sopen")

	def test_nothing_is_marked_from_the_candidates_of_the_row_before(self):
		self.assertIn("pending: { type: Boolean, default: false }", self.view)
		self.assertIn("props.pending ? [] : store.visible_candidates", self.view)


class DetailTest(TestCase):
	def setUp(self):
		self.view = source("components/RowDetail.vue")
		self.template = self.view[: self.view.index("<script setup>")]

	def test_adding_a_document_and_setting_aside_share_one_row(self):
		toolbar = self.template[self.template.index('<div class="bankbote-toolbar">') :]
		toolbar = toolbar[: toolbar.index("<RowActions") + 40]
		self.assertIn("{{ NAMES.add_document }}", toolbar)
		self.assertIn("{{ NAMES.drop_hint }}", toolbar)
		self.assertLess(toolbar.index("NAMES.add_document"), toolbar.index("<RowActions"))
		self.assertNotIn("border:", rule(self.view, ".bankbote-documents"))

	def test_a_file_is_still_taken_anywhere_on_the_open_bank_transaction(self):
		drop = self.template.index(
			'<DropTarget v-else class="bankbote-detail-drop" @files="(files) => store.drop_files(files)">'
		)
		self.assertLess(drop, self.template.index("<RowFacts"))
		self.assertGreater(
			self.template.index("</DropTarget>"), self.template.index('class="bankbote-kinds"')
		)
		self.assertIn('@change="picked"', self.template)

	def test_the_heading_of_the_candidates_carries_the_legend(self):
		heading = self.template[
			self.template.index('<h5 class="bankbote-heading bankbote-candidates-heading">') :
		]
		heading = heading[: heading.index("</h5>")]
		self.assertIn('{{ __("Candidates") }}', heading)
		self.assertIn("detail.not_unique", heading)
		self.assertIn('@click="legend_open = !legend_open"', heading)
		self.assertNotIn("bankbote-candidate-legend", self.view)

	def test_a_candidate_is_three_lines_of_one_structure(self):
		areas = re.findall(r'"([a-z ]+)"', rule(self.view, ".bankbote-candidate-line"))
		self.assertEqual(areas, ["pick main amount", "pick evidence evidence", "pick dates dates"])
		line = self.template[self.template.index('<label class="bankbote-candidate-line">') :]
		line = line[: line.index("</label>")]
		order = [
			line.index('<kbd v-if="index < 9" class="bankbote-key">'),
			line.index(':doctype="candidate.doctype" :name="candidate.name" :text="candidate.name"'),
			line.index(':icon="candidate.icon"'),
			line.index("{{ party_of(candidate) }}"),
			line.index("money(candidate.amount, detail.row.currency)"),
			line.index('class="bankbote-candidate-evidence"'),
			line.index('v-for="mark in marks(candidate)"'),
			line.index("{{ __(candidate.doctype) }}"),
			line.index('class="bankbote-candidate-dates"'),
			line.index("{{ dates_text(candidate) }}"),
			line.index("!candidate.unique"),
			line.index("days_text(candidate.closeness)"),
		]
		self.assertEqual(order, sorted(order))

	def test_no_line_of_a_candidate_wraps(self):
		main = rule(self.view, ".bankbote-candidate-main")
		self.assertIn("white-space: nowrap", main)
		self.assertNotIn("flex-wrap", main)
		lines = rule(self.view, ".bankbote-candidate-evidence,\n.bankbote-candidate-dates")
		self.assertIn("white-space: nowrap", lines)
		self.assertIn("overflow: hidden", lines)
		self.assertNotIn("flex-wrap", lines)

	def test_the_party_is_cut_with_an_ellipsis_and_named_whole_in_its_tooltip(self):
		party = rule(self.view, ".bankbote-party")
		for declaration in ("white-space: nowrap", "overflow: hidden", "text-overflow: ellipsis"):
			self.assertIn(declaration, party)
		self.assertNotIn("white-space: normal", self.view)
		self.assertIn(""":title="__('Party: {0}', [party_of(candidate)])\"""", self.template)

	def test_a_date_of_a_candidate_is_never_cut(self):
		self.assertIn(
			"flex: none", rule(self.view, ".bankbote-candidate-evidence > *,\n.bankbote-candidate-dates > *")
		)
		self.assertNotIn("text-overflow", rule(self.view, ".bankbote-candidate-state"))

	def test_only_the_candidate_in_view_adds_its_reasons(self):
		self.assertIn(
			'<ul v-if="is_chosen(candidate) || store.focused_candidate === candidate.name" class="bankbote-reasons">',
			self.template,
		)

	def test_the_head_and_the_facts_stay_while_the_next_row_loads(self):
		self.assertIn('import { detail_in_view } from "../detail_in_view.js";', self.view)
		self.assertIn(
			"detail_in_view(store.detail, store.detail_state, store.selected, store.rows)", self.view
		)
		self.assertIn('<RowFacts :detail="detail" :pending="pending" />', self.template)
		self.assertNotIn("store.detail_state === 'loading'", self.template)

	def test_nothing_of_the_row_before_can_be_acted_on_while_the_next_loads(self):
		for guarded in (
			'<RowActions v-if="!pending" />',
			"<ProposalView v-if=\"!pending && detail.row.state === 'proposal' && store.provider.available\" />",
			":disabled=\"pending || store.capture_state === 'uploading'\"",
		):
			with self.subTest(guarded=guarded):
				self.assertIn(guarded, self.template)
		pending = self.template.index(
			'<p v-if="pending" class="bankbote-muted bankbote-pending" role="status">'
		)
		self.assertLess(pending, self.template.index('<ol class="bankbote-candidates">'))
		self.assertLess(self.template.index("bankbote-candidates-heading"), pending)

	def test_the_sentence_about_a_duplicate_takes_a_row_of_its_own(self):
		actions = source("components/RowActions.vue")
		self.assertIn(':class="{ duplicate }"', actions)
		self.assertIn("flex-basis: 100%", rule(actions, ".bankbote-actions.duplicate"))
