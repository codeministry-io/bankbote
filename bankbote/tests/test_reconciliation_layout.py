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


DEFAULTS = {"list": 23, "document": 37, "narrow_list": 32}
SHARES = json.dumps(DEFAULTS)


@skipUnless(NODE, "Node is not installed")
class SeparatorRulesTest(TestCase):
	def test_the_page_has_two_separators_with_the_document_beside_the_booking_and_one_without(self):
		self.assertEqual(run("layout.js", "[WIDE, NARROW]"), [
			{"left": "list", "right": "document"},
			{"left": "narrow_list", "right": None},
		])  # fmt: skip
		self.assertEqual(run("layout.js", "Object.keys(SEPARATORS).sort()"), sorted(DEFAULTS))

	def test_the_defaults_give_the_list_and_the_booking_the_room_their_lines_need(self):
		"""On a site the desk takes 295 pixels beside the panes. In windows of 1280 and 1440 pixels the list and
		the booking share the page; from 1600 the document stands beside them. The list gets about 300 pixels
		or more, the booking enough for a candidate on two lines, the document enough for its data."""
		self.assertEqual(run("layout.js", "saved_shares({})"), DEFAULTS)
		expected = {
			1280: ("NARROW", {"left": 315, "middle": 656, "right": 0}),
			1440: ("NARROW", {"left": 366, "middle": 765, "right": 0}),
			1600: ("WIDE", {"left": 300, "middle": 494, "right": 483}),
			1920: ("WIDE", {"left": 374, "middle": 622, "right": 601}),
		}
		for window, (names, columns) in expected.items():
			with self.subTest(window=window):
				self.assertEqual(
					run("layout.js", f"pane_columns({window - 295}, {SHARES}, {names})"), columns
				)

	def test_a_remembered_share_is_taken_and_anything_else_is_the_default(self):
		saved = '{ list_width: 31.5, document_width: 52, narrow_list_width: "wide", preview_width: 40 }'
		self.assertEqual(
			run("layout.js", f"saved_shares({saved})"), {"list": 31.5, "document": 52, "narrow_list": 32}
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
		self.assertEqual(run("layout.js", 'clamped_share("list", NaN)'), 23)

	def test_no_pane_gets_narrower_than_it_can_be_read(self):
		narrowest = run("layout.js", "NARROWEST")
		separator = run("layout.js", "SEPARATOR_WIDTH")
		for width in (985, 1145, 1305, 1505, 2200):
			# The document stands beside the booking from a window of 1600 pixels, panes of 1305.
			for names in ("WIDE", "NARROW") if width >= 1305 else ("NARROW",):
				for shares in (SHARES, "{ list: 40, document: 62, narrow_list: 50 }"):
					with self.subTest(width=width, names=names, shares=shares):
						columns = run("layout.js", f"pane_columns({width}, {shares}, {names})")
						left, right = run("layout.js", f"[{names}.left, {names}.right]")
						self.assertGreaterEqual(columns["left"], narrowest[left])
						self.assertGreaterEqual(columns["middle"], narrowest["middle"])
						if right:
							self.assertGreaterEqual(columns["right"], narrowest[right])
						else:
							self.assertEqual(columns["right"], 0)
						used = columns["left"] + columns["middle"] + columns["right"]
						self.assertEqual(used + (2 if right else 1) * separator, width)

	def test_the_middle_is_served_first_and_the_list_gives_way_last(self):
		columns = run("layout.js", "pane_columns(800, { narrow_list: 50 }, NARROW)")
		self.assertEqual(columns["middle"], run("layout.js", "NARROWEST.middle"))
		self.assertEqual(columns["right"], 0)
		self.assertGreater(columns["left"], run("layout.js", "NARROWEST.narrow_list"))
		columns = run("layout.js", "pane_columns(1100, { list: 40, document: 62 }, WIDE)")
		self.assertEqual(columns["middle"], run("layout.js", "NARROWEST.middle"))
		self.assertEqual(columns["right"], run("layout.js", "NARROWEST.document"))
		self.assertGreater(columns["left"], run("layout.js", "NARROWEST.list"))

	def test_without_the_document_the_list_and_the_booking_share_the_page(self):
		columns = run("layout.js", f"pane_columns(985, {SHARES}, NARROW)")
		self.assertEqual(columns["left"] + columns["middle"] + run("layout.js", "SEPARATOR_WIDTH"), 985)
		page = f"{{ width: 800, shares: {SHARES}, names: NARROW }}"
		share = run("layout.js", f'limited_share("narrow_list", 50, {page})')
		self.assertLess(share, 50)
		limited = run("layout.js", f"pane_columns(800, {{ narrow_list: {share} }}, NARROW)")
		self.assertGreaterEqual(limited["middle"], run("layout.js", "NARROWEST.middle"))

	def test_a_dragged_share_stops_where_the_middle_would_get_too_narrow(self):
		page = f"{{ width: 1505, shares: {SHARES}, names: WIDE }}"
		share = run("layout.js", f'limited_share("document", 62, {page})')
		self.assertLess(share, 62)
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
		self.assertEqual(run("layout.js", 'share_at("list", 400, { left: 0, right: 0 })'), 23)

	def test_an_arrow_moves_the_separator_its_way(self):
		step = run("layout.js", "KEY_STEP")
		self.assertEqual(run("layout.js", 'keyed_share("list", 23, "ArrowRight")'), 23 + step)
		self.assertEqual(run("layout.js", 'keyed_share("list", 23, "ArrowLeft")'), 23 - step)
		self.assertEqual(run("layout.js", 'keyed_share("document", 37, "ArrowLeft")'), 37 + step)
		self.assertEqual(run("layout.js", 'keyed_share("document", 37, "ArrowRight")'), 37 - step)
		self.assertEqual(run("layout.js", 'keyed_share("list", 40, "ArrowRight")'), 40)

	def test_home_and_end_go_to_the_limits_and_enter_returns_to_the_default(self):
		self.assertEqual(run("layout.js", 'keyed_share("narrow_list", 33, "Home")'), 20)
		self.assertEqual(run("layout.js", 'keyed_share("narrow_list", 33, "End")'), 50)
		self.assertEqual(run("layout.js", 'keyed_share("narrow_list", 33, "Enter")'), 32)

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
			[store.pane_widths, remembered_layout()]
		)"""
		widths, kept = run_store(script)
		self.assertEqual(widths, {"list": 24, "document": 50, "narrow_list": 30})
		self.assertEqual(kept, {"list_width": 24, "document_width": 50, "narrow_list_width": 30})

	def test_a_width_is_remembered_without_losing_the_view_of_the_document(self):
		kept = run_store(
			'(store.set_pane_width("list", 24), remembered_layout())', '{ document_view: "data" }'
		)
		self.assertEqual(kept, {"document_view": "data", "list_width": 24})

	def test_a_share_is_limited_by_the_page_as_it_stands(self):
		page = "{ width: 1505, names: WIDE }"
		share = run_store(f'(store.set_pane_width("document", 62, {page}), store.pane_widths.document)')
		self.assertLess(share, 62)
		self.assertGreater(share, 37)
		self.assertEqual(run_store('(store.set_pane_width("document", 99), store.pane_widths.document)'), 62)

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

	def test_the_separators_stand_between_the_list_the_booking_and_the_document(self):
		order = [
			self.template.index("<RowList />"),
			self.template.index(':name="separators.left"'),
			self.template.index('<div class="bankbote-middle">'),
			self.template.index(':name="separators.right"'),
			self.template.index('<DocumentView v-if="wide" />'),
		]
		self.assertEqual(order, sorted(order))
		self.assertIn('<PaneSeparator v-if="beside" :name="separators.left"', self.template)
		self.assertIn('<PaneSeparator v-if="beside && wide" :name="separators.right"', self.template)

	def test_the_preview_and_the_capture_stand_below_the_booking_at_every_width(self):
		"""A narrow column of its own for the preview cut what it showed; below the booking it has its width."""
		middle = self.template[self.template.index('<div class="bankbote-middle">') :]
		middle = middle[: middle.index("<PaneSeparator")]
		order = [
			middle.index('<RowDetail ref="detail_pane" />'),
			middle.index('v-if="!wide && store.documents.length"'),
			middle.index('<CaptureForm v-if="store.capture_open" />'),
			middle.index("<VoucherPreview v-else />"),
		]
		self.assertEqual(order, sorted(order))
		self.assertEqual(self.template.count("<VoucherPreview"), 1)
		self.assertNotIn("bankbote-right", self.workbench)

	def test_the_panes_end_at_the_foot_of_the_window_wherever_the_header_ends(self):
		self.assertIn("box.top + window.scrollY", self.workbench)
		self.assertIn('"--bankbote-pane-height"', self.workbench)
		self.assertIn("max-height: var(--bankbote-pane-height", self.workbench)
		self.assertIn("height: var(--bankbote-pane-height", source("components/DocumentView.vue"))
		self.assertNotIn("14rem", self.workbench + source("components/DocumentView.vue"))

	def test_marking_rows_moves_nothing(self):
		"""The bar of bulk confirm floats over the foot of the panes only while rows are marked; how to mark is
		the tooltip of the checkbox, not a line above the panes."""
		self.assertIn('<div v-if="store.marked.length" class="bankbote-bulkbar"', self.template)
		self.assertIn("position: fixed", rule(self.workbench, ".bankbote-bulkbar"))
		hint = "__('Mark bank transactions with their checkbox or the space bar to confirm several at once.')"
		self.assertIn(f':title="{hint}"', source("components/RowList.vue"))
		self.assertNotIn("Mark bank transactions with their checkbox", self.template)

	def test_the_document_stands_beside_the_booking_from_1600_pixels_and_the_panes_stack_below_1280(self):
		self.assertIn('window.matchMedia("(min-width: 1600px)")', self.workbench)
		self.assertIn('window.matchMedia("(min-width: 1280px)")', self.workbench)
		self.assertIn("wide.value ? WIDE_SEPARATORS : NARROW", self.workbench)
		self.assertIn("grid-template-columns: 32% 14px minmax(0, 1fr);", self.workbench)
		self.assertIn("if (!beside.value) return height;", self.workbench)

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

	def test_the_icon_is_a_tile_of_32_pixels(self):
		self.assertIn('<BrandIcon class="bankbote-row-icon" :icon="row.icon" size="xl" />', self.row)
		self.assertIn(
			"grid-template-columns: auto 32px minmax(0, 1fr) max-content;", rule(self.view, ".bankbote-row")
		)
		icon = source("components/BrandIcon.vue")
		self.assertRegex(icon, r"\.bankbote-icon\.size-xl \{[^}]*width: 32px;[^}]*height: 32px;")
		self.assertRegex(icon, r"\.bankbote-icon\.size-xxl \{[^}]*width: 36px;[^}]*height: 36px;")
		self.assertRegex(icon, r"SIZES = \{[^}]*xl: 32, xxl: 36 \}")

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

	def test_with_a_candidate_chosen_show_all_takes_the_place_of_more(self):
		buttons = self.template[
			self.template.index("</ol>") : self.template.index('<div v-if="store.invoices.length"')
		]
		self.assertIn('v-if="detail.more_count && !store.show_more && !store.showing_chosen"', buttons)
		show_all = buttons[buttons.index('v-else-if="store.showing_chosen"') :]
		show_all = show_all[: show_all.index("</button>")]
		self.assertIn('@click="store.show_more = true"', show_all)
		self.assertIn('{{ __("Show all candidates ({0})", [detail.candidates.length]) }}', show_all)

	def test_the_candidates_are_numbered_by_their_place_in_the_whole_list(self):
		self.assertIn('v-for="{ candidate, index } in store.numbered_candidates"', self.template)
		self.assertNotIn("(candidate, index) in store.visible_candidates", self.template)
		self.assertIn("const candidate = store.keyed_candidate(index);", source("Workbench.vue"))
		self.assertIn("store.key_of(in_view.value)", source("components/VoucherPreview.vue"))

	def test_the_heading_of_the_candidates_stays_where_it_is_when_the_list_is_cut_to_the_chosen(self):
		heading = self.template[
			self.template.index('<h5 class="bankbote-heading bankbote-candidates-heading">') :
		]
		heading = heading[: heading.index("</h5>")]
		for name in ("visible_candidates", "show_more", "showing_chosen", "numbered_candidates"):
			with self.subTest(name=name):
				self.assertNotIn(name, heading)
		self.assertLess(
			self.template.index("bankbote-candidates-heading"),
			self.template.index("store.numbered_candidates"),
		)

	def test_a_candidate_is_two_lines_of_one_structure(self):
		areas = re.findall(r'"([a-z ]+)"', rule(self.view, ".bankbote-candidate-line"))
		self.assertEqual(areas, ["pick main amount", "pick evidence evidence"])
		line = self.template[self.template.index('<label class="bankbote-candidate-line">') :]
		line = line[: line.index("</label>")]
		order = [
			line.index('<kbd v-if="index < 9" class="bankbote-key">'),
			line.index(':doctype="candidate.doctype" :name="candidate.name" :text="candidate.name"'),
			line.index('@click.prevent.stop="show_document(candidate)"'),
			line.index(':icon="candidate.icon"'),
			line.index("{{ party_name(candidate) }}"),
			line.index("money(candidate.amount, detail.row.currency)"),
			line.index('class="bankbote-candidate-evidence"'),
			line.index('v-for="mark in marks(candidate)"'),
			line.index("{{ short_dates(candidate) }}"),
			line.index("dated_after_payment(candidate.reasons)"),
			line.index('v-if="tied(candidate)"'),
			line.index('class="bankbote-candidate-extra"'),
			line.index("days_text(candidate.closeness)"),
			line.index("candidate.data.source === 'e_invoice'"),
			line.index("{{ __(candidate.doctype) }}"),
		]
		self.assertEqual(order, sorted(order))
		self.assertNotIn("bankbote-candidate-dates", self.view)

	def test_no_line_of_a_candidate_wraps(self):
		main = rule(self.view, ".bankbote-candidate-main")
		self.assertIn("white-space: nowrap", main)
		self.assertNotIn("flex-wrap", main)
		evidence = rule(self.view, ".bankbote-candidate-evidence")
		for declaration in ("white-space: nowrap", "overflow: hidden", "height: 1.25rem"):
			self.assertIn(declaration, evidence)
		self.assertNotIn("flex-wrap", evidence)

	def test_the_party_is_cut_with_an_ellipsis_and_named_whole_in_its_tooltip(self):
		party = rule(self.view, ".bankbote-party")
		for declaration in ("white-space: nowrap", "overflow: hidden", "text-overflow: ellipsis"):
			self.assertIn(declaration, party)
		self.assertNotIn("white-space: normal", self.view)
		self.assertIn(""":title="__('Party: {0}', [party_of(candidate)])\"""", self.template)
		self.assertIn("return candidate.party_name || candidate.party", self.view)

	def test_the_evidence_and_the_dates_of_a_candidate_are_never_cut(self):
		self.assertIn("flex: none", rule(self.view, ".bankbote-candidate-evidence > *"))
		self.assertIn(
			'<span class="bankbote-date" :title="__(\'Dates: {0}\', [dates_text(candidate)])">', self.template
		)

	def test_a_warning_is_cut_to_its_sign_and_the_rest_shows_whole_or_not_at_all(self):
		warning = rule(self.view, ".bankbote-candidate-evidence > .bankbote-candidate-warning")
		for declaration in ("flex: 0 1 auto", "min-width: 1.6rem", "text-overflow: ellipsis"):
			self.assertIn(declaration, warning)
		extra = rule(self.view, ".bankbote-candidate-evidence > .bankbote-candidate-extra")
		for declaration in ("flex-wrap: wrap", "overflow: hidden", "height: 1.25rem"):
			self.assertIn(declaration, extra)
		self.assertIn("width: 0", rule(self.view, ".bankbote-candidate-extra::before"))
		self.assertIn("flex: none", rule(self.view, ".bankbote-candidate-extra > *"))

	def test_not_unique_is_said_once_for_the_first_rank_and_on_a_card_for_a_tie_further_down(self):
		self.assertIn('<span v-if="detail.not_unique" class="bankbote-chip warning">', self.template)
		self.assertIn(
			"return !candidate.unique && !(store.detail.not_unique && candidate.rank === 1);", self.view
		)
		self.assertNotIn('v-if="!candidate.unique"', self.template)

	def test_the_capture_takes_the_place_of_the_candidates(self):
		hidden = self.template[self.template.index('<template v-if="!store.capture_open">') :]
		for part in (
			"<ProposalView",
			"bankbote-candidates-heading",
			'class="bankbote-kinds"',
			"bankbote-meeting",
		):
			with self.subTest(part=part):
				self.assertIn(part, hidden)
		self.assertLess(
			self.template.index("<RowFacts"), self.template.index('<template v-if="!store.capture_open">')
		)

	def test_a_button_of_the_toolbar_is_never_cut_and_its_hint_shows_whole_or_not_at_all(self):
		self.assertIn("flex: none", rule(self.view, ".bankbote-toolbar .btn"))
		documents = rule(self.view, ".bankbote-documents")
		for declaration in ("flex-wrap: wrap", "overflow: hidden", "height: 1.75rem"):
			self.assertIn(declaration, documents)
		self.assertNotIn("text-overflow", rule(self.view, ".bankbote-documents > .bankbote-drop-note"))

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


@skipUnless(NODE, "Node is not installed")
class CandidateDatesTest(TestCase):
	def dates(self, candidate: str) -> str:
		globals_ = 'const __ = (text, args) => text.replace(/\\{(\\d)\\}/g, (_, i) => args[i]); const frappe = { datetime: { str_to_user: (iso) => iso.split("-").reverse().join(".") } };'
		return node(
			globals_
			+ plain("format.js")
			+ f"\nconsole.log(JSON.stringify(candidate_dates_short({candidate})));"
		)

	def test_the_line_of_a_candidate_gives_its_first_date_without_its_label_and_when_it_is_due(self):
		invoice = '{ invoice_date: "2027-01-03", posting_date: "2027-01-04", due_date: "2027-01-19" }'
		self.assertEqual(self.dates(invoice), "03.01.2027 · due 19.01.2027")
		self.assertEqual(self.dates('{ posting_date: "2027-01-04" }'), "04.01.2027")
		self.assertEqual(
			self.dates('{ opening: true, posting_date: "2026-12-31" }'), "Opening item · 31.12.2026"
		)

	def test_the_tooltip_keeps_the_dates_with_their_labels(self):
		row_detail = source("components/RowDetail.vue")
		self.assertIn("candidate_dates(candidate)", row_detail)
		self.assertIn("candidate_dates_short(candidate)", row_detail)


CANDIDATES = """
const candidates = ["C1", "C2", "C3", "C4", "C5", "C6"].map((name, index) => ({
	name, doctype: "Purchase Invoice", kind: index === 1 ? "payment" : "invoice", amount: "10.00", weak: false,
}));
store.detail = { row: { actions: ["post"] }, candidates, shown_count: 3, more_count: 3 };
store.ask_preview = (kind, choice, key) => { store.choice = { kind, choice, key }; };
const names = (list) => list.map((candidate) => candidate.name);
"""


@skipUnless(NODE, "Node is not installed")
class ChosenCandidatesTest(TestCase):
	"""With a candidate chosen, the list shows only the chosen ones, so the preview and its button stand right
	below them; the numbers stay those of the whole list."""

	def store(self, script: str):
		return run_store(f"(() => {{ {CANDIDATES} return {script}; }})()")

	def test_nothing_chosen_shows_as_many_as_the_server_shows_at_once(self):
		self.assertEqual(self.store("names(store.visible_candidates)"), ["C1", "C2", "C3"])
		self.assertFalse(self.store("store.showing_chosen"))

	def test_a_chosen_candidate_is_shown_alone_with_its_number_in_the_whole_list(self):
		shown = self.store(
			"(store.choose_candidate(candidates[1]), [names(store.visible_candidates), store.numbered_candidates"
			".map(({ candidate, index }) => [candidate.name, index]), store.showing_chosen])"
		)
		self.assertEqual(shown, [["C2"], [["C2", 1]], True])

	def test_chosen_invoices_are_shown_in_the_order_of_the_list_whatever_the_order_they_were_chosen_in(self):
		shown = self.store(
			"(store.show_more = true, store.choose_candidate(candidates[4]), store.choose_candidate(candidates[0]),"
			" store.show_more = false, names(store.visible_candidates))"
		)
		self.assertEqual(shown, ["C1", "C5"])

	def test_show_all_brings_every_candidate_back_with_the_choice_kept(self):
		shown = self.store(
			"(store.choose_candidate(candidates[0]), store.show_more = true,"
			" [names(store.visible_candidates), store.showing_chosen, store.invoices.length])"
		)
		self.assertEqual(shown, [["C1", "C2", "C3", "C4", "C5", "C6"], False, 1])

	def test_taking_the_last_choice_out_shows_the_first_candidates_again(self):
		shown = self.store(
			"(store.choose_candidate(candidates[0]), store.choose_candidate(candidates[0]), names(store.visible_candidates))"
		)
		self.assertEqual(shown, ["C1", "C2", "C3"])

	def test_a_number_key_keeps_choosing_by_the_place_in_the_whole_list(self):
		keyed = self.store(
			"(store.choose_candidate(candidates[2]),"
			" [0, 1, 2, 3, 6].map((index) => store.keyed_candidate(index)?.name || null))"
		)
		self.assertEqual(keyed, ["C1", "C2", "C3", None, None])
		self.assertEqual(
			self.store("(store.show_more = true, store.keyed_candidate(5).name)"),
			"C6",
		)

	def test_the_key_of_a_candidate_is_its_place_in_the_whole_list(self):
		keys = self.store(
			"(store.choose_candidate(candidates[2]), [store.key_of(candidates[2]), store.key_of(candidates[4]),"
			" store.key_of(null)])"
		)
		self.assertEqual(keys, ["3", "", ""])


class HeaderTest(TestCase):
	def setUp(self):
		self.view = source("components/WorkbenchHeader.vue")
		self.template = self.view[: self.view.index("<script setup>")]

	def test_the_filters_name_themselves_as_in_the_desks_lists(self):
		"""Without labels above them the filters and the transit account fit one row in a window of 1280."""
		self.assertNotIn("label: __(", self.template)
		for placeholder in (
			"Company",
			"Bank Account",
			"First bank date",
			"Last bank date",
			"Search text, party or amount",
		):
			with self.subTest(placeholder=placeholder):
				self.assertRegex(self.template, rf"placeholder: __\(['\"]{re.escape(placeholder)}['\"]\)")
		control = source("components/DeskControl.vue")
		self.assertIn(
			'control.$input?.attr({ "aria-label": props.df.placeholder, title: props.df.placeholder });',
			control,
		)

	def test_the_dates_say_what_they_limit_in_the_same_row(self):
		"""A filled date shows no placeholder, so the pair carries a short label beside it, not above it."""
		dates = self.template[self.template.index('<span class="bankbote-dates"') :]
		dates = dates[: dates.index("</span>\n\t\t\t<DeskControl")]
		self.assertIn('<span class="bankbote-label bankbote-dates-label">{{ __("Bank date") }}</span>', dates)
		self.assertLess(dates.index("bankbote-dates-label"), dates.index("from_date"))
		label = rule(self.view, ".bankbote-dates-label")
		self.assertIn("white-space: nowrap", label)
		self.assertIn("line-height: 28px", label)

	def test_the_transit_account_stands_at_the_end_of_the_row_of_filters(self):
		filters = self.template[self.template.index('<div class="bankbote-filters">') :]
		filters = filters[: filters.index('<div v-if="notices.length"')]
		self.assertIn('class="bankbote-transit"', filters)
		self.assertIn("margin-left: auto", rule(self.view, ".bankbote-transit"))
		self.assertIn("white-space: nowrap", rule(self.view, ".bankbote-transit"))

	def test_a_notice_takes_a_row_only_when_there_is_one(self):
		self.assertIn('<div v-if="notices.length" class="bankbote-status"', self.template)


class DocumentPaneTest(TestCase):
	def setUp(self):
		self.view = source("components/DocumentView.vue")
		self.sheet = source("components/DocumentSheet.vue")

	def test_the_head_of_the_document_is_one_line_whose_name_gives_way_from_its_start(self):
		head = rule(self.view, ".bankbote-document-head")
		self.assertIn("white-space: nowrap", head)
		self.assertNotIn("flex-wrap", head)
		self.assertIn("direction: rtl", rule(self.view, ".bankbote-document-owner .bankbote-open-text"))

	def test_where_the_data_comes_from_is_one_line(self):
		self.assertIn(
			"text-overflow: ellipsis", rule(self.view, ".bankbote-data-source > .bankbote-data-source-text")
		)
		self.assertIn(
			'class="bankbote-muted bankbote-data-source-text" :title="source_line(document_data).label"',
			self.view,
		)

	def test_the_vat_breakdown_and_the_totals_stack_before_an_amount_is_cut(self):
		summary = rule(self.sheet, ".bankbote-sheet-summary")
		self.assertIn("flex-wrap: wrap", summary)
		self.assertNotIn("grid", summary)
		self.assertIn("flex: 1 1 26rem", rule(self.sheet, ".bankbote-sheet-summary > .bankbote-sheet-scroll"))
		self.assertIn("flex: 1 0 15rem", rule(self.sheet, ".bankbote-sheet-summary > .bankbote-sheet-totals"))
		self.assertIn(
			"white-space: nowrap",
			rule(
				self.sheet,
				".bankbote-sheet-table .bankbote-sheet-num,\n.bankbote-sheet-totals .bankbote-sheet-num",
			),
		)

	def test_in_a_narrow_pane_the_tables_of_the_sheet_leave_room_for_the_description(self):
		self.assertIn("container-type: inline-size", rule(self.sheet, ".bankbote-sheet"))
		self.assertIn("@container (max-width: 30rem)", self.sheet)


class DocumentFocusTest(TestCase):
	def test_the_iban_beside_the_large_document_is_one_line(self):
		view = source("components/DocumentFocus.vue")
		self.assertIn('<dd class="bankbote-iban">', view)
		self.assertIn("white-space: nowrap", rule(view, ".bankbote-focus-facts .bankbote-iban"))
		self.assertIn(
			"grid-template-columns: minmax(14rem, 22rem) minmax(0, 1fr)", rule(view, ".bankbote-focus")
		)


class CaptureLayoutTest(TestCase):
	def setUp(self):
		self.view = source("components/CaptureForm.vue")
		self.template = self.view[: self.view.index("<script setup>")]

	def test_the_head_is_one_line_whose_counterparty_gives_way(self):
		head = rule(self.view, ".bankbote-capture-head")
		self.assertIn("white-space: nowrap", head)
		self.assertNotIn("flex-wrap", head)
		self.assertIn("flex: 0 1 auto", rule(self.view, ".bankbote-capture-head > .bankbote-capture-party"))

	def test_the_fields_have_short_labels_and_their_full_names_as_tooltips(self):
		for short in ('__("Invoice no.")', '__("Invoice date")', '__("Due date")'):
			with self.subTest(short=short):
				self.assertIn(short, self.view)
		self.assertIn(':title="LONG_LABELS[name].label"', self.template)
		self.assertIn("white-space: nowrap", rule(self.view, ".bankbote-capture-fields .control-label"))

	def test_a_line_is_a_block_that_cuts_nothing(self):
		self.assertNotIn(
			"<table",
			self.template[: self.template.index("bankbote-capture-sum")]
			.split("bankbote-capture-lines")[1]
			.split("</ol>")[0],
		)
		narrow = re.findall(r'"([a-z. ]+)"', rule(self.view, ".bankbote-capture-line.with-rate"))
		self.assertEqual(narrow, ["description amount remove", "account account .", "template rate ."])
		self.assertIn("container-type: inline-size", rule(self.view, ".bankbote-capture-lines"))
		self.assertIn("@container (min-width: 34rem)", self.view)

	def test_the_rate_takes_the_room_of_its_rate_and_the_account_more_than_the_template(self):
		wide = self.view[self.view.index("@container (min-width: 34rem)") :]
		columns = wide[wide.index(".bankbote-capture-line {") : wide.index("}")]
		self.assertIn(
			"grid-template-columns: minmax(0, 1.4fr) minmax(0, 1fr) minmax(6.5rem, 0.5fr) 1.5rem", columns
		)

	def test_where_a_value_came_from_is_one_muted_line(self):
		origin = rule(self.view, ".bankbote-origin")
		for declaration in ("white-space: nowrap", "text-overflow: ellipsis"):
			self.assertIn(declaration, origin)
		self.assertIn("function line_note(capture_form, capture_line)", self.view)
		self.assertIn(".bankbote-capture .prefilled input", self.view)

	def test_the_supplier_is_named_in_a_muted_line_directly_under_its_field(self):
		"""Where the site shows a Link to Supplier by its id, the line under the field says who it is; a long
		name wraps, so its id at the end is never cut off."""
		field = self.template[
			self.template.index('v-for="name in FIELDS"') : self.template.index("bankbote-capture-included")
		]
		line = field.index('class="bankbote-capture-supplier-name"')
		self.assertLess(field.index("<DeskControl"), line)
		self.assertLess(line, field.index('class="bankbote-origin"'))
		self.assertIn("v-if=\"name === 'supplier' && supplier_name(capture_form)\"", field)
		name = rule(self.view, ".bankbote-capture-supplier-name")
		self.assertIn("color: var(--text-muted)", name)
		self.assertIn("overflow-wrap: anywhere", name)
		self.assertNotIn("text-overflow", name)

	def test_the_name_of_a_supplier_the_person_chooses_is_read_from_the_server(self):
		self.assertIn("store.name_capture_supplier(", self.view)
		self.assertIn('read("supplier_label", { supplier })', source("store.js"))

	def test_the_rate_is_asked_for_as_an_instruction(self):
		self.assertIn('__("Choose the tax rate of each line.")', self.template)
		self.assertNotIn("Item Tax Templates: choose", self.view)
		self.assertIn('<p v-if="rate_wanted(capture_form)"', self.template)

	def test_what_would_be_booked_stands_right_above_the_button_that_books_it(self):
		total = self.template.index('class="bankbote-capture-sum"')
		self.assertLess(total, self.template.index('<div class="bankbote-form-buttons">'))
		self.assertGreater(total, self.template.index("store.capture_preview.difference.sentence"))
		for part in ('__("Net")', '__("Tax")', '__("Gross amount")', '__("Bank transaction")'):
			with self.subTest(part=part):
				self.assertIn(part, self.template[total:])

	def test_the_form_opens_in_view_with_the_keys_in_the_first_missing_field(self):
		self.assertIn("onMounted(bring_into_view);", self.view)
		self.assertIn("missing(current_form.value)[0]", self.view)
		self.assertIn('element.scrollIntoView({ block: "start" })', self.view)
