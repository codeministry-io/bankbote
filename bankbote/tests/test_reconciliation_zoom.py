"""The zoom of the document in the workbench: the rules of zoom.js, the store's zoom actions and the keys of
keyboard.js, run with Node (their sources run as they are, with the few globals of the desk stubbed; where Node
is missing those tests are skipped), and the contract of the component, which is read without Node.

A browser's own PDF viewer reads its open parameters (zoom, view) from the address fragment when it loads a
document and ignores a later change of the fragment, so the PDF is zoomed by the size of its frame, with the
viewer kept fitted to the frame's width."""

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


def run_zoom(script: str):
	assert "import " not in source("zoom.js"), "zoom.js is run as it is, so it imports nothing"
	return node(plain("zoom.js") + f"\nconsole.log(JSON.stringify({script}));")


STORE_GLOBALS = """
const reactive = (value) => value;
const frappe = { session: { user: "test@example.com" }, datetime: { get_today: () => "2026-01-01" } };
const window = { localStorage: { getItem: () => null, setItem: () => undefined } };
const __ = (text) => text;
const moment = () => ({ subtract: () => ({ startOf: () => ({ format: () => "2025-12-01" }) }) });
"""

OPEN_PDF = """
store.detail = { vouchers: [{ name: "V-1", attachments: [{ url: "/files/a.pdf" }, { url: "/files/b.pdf" }], data: null }] };
store.focused_candidate = "V-1";
"""


def run_store(script: str):
	code = (
		STORE_GLOBALS
		+ plain("data_view.js")
		+ plain("form_rules.js")
		+ plain("layout.js")
		+ plain("zoom.js")
		+ plain("store.js")
		+ OPEN_PDF
	)
	return node(code + f"\nconsole.log(JSON.stringify(({script})));")


@skipUnless(NODE, "Node is not installed")
class ZoomRulesTest(TestCase):
	def test_the_zoom_runs_from_50_to_300_percent_in_steps_of_25(self):
		self.assertEqual(run_zoom("[ZOOM_MIN, ZOOM_MAX, ZOOM_STEP, ZOOM_RESET]"), [50, 300, 25, 100])

	def test_a_step_stays_within_the_limits(self):
		self.assertEqual(run_zoom("stepped_zoom(100, 25)"), 125)
		self.assertEqual(run_zoom("stepped_zoom(100, -25)"), 75)
		self.assertEqual(run_zoom("stepped_zoom(300, 25)"), 300)
		self.assertEqual(run_zoom("stepped_zoom(50, -25)"), 50)

	def test_the_frame_is_the_zoom_percent_of_the_box_wide(self):
		for zoom in (50, 75, 100, 125, 300):
			with self.subTest(zoom=zoom):
				self.assertEqual(run_zoom(f"frame_style({zoom}).width"), f"{zoom}%")

	def test_a_frame_narrower_than_the_box_is_centred_and_a_wider_one_starts_at_the_left_edge(self):
		self.assertEqual(run_zoom("frame_style(75).margin"), "0 auto")
		self.assertEqual(run_zoom("frame_style(100).margin"), "0")
		self.assertEqual(run_zoom("frame_style(200).margin"), "0")

	def test_the_viewer_stays_fitted_to_the_width_of_its_frame_at_every_zoom(self):
		url = run_zoom('viewer_url("/files/a.pdf")')
		self.assertEqual(url.split("#")[0], "/files/a.pdf")
		for parameter in ("toolbar=0", "navpanes=0", "view=FitH", "zoom=page-width"):
			with self.subTest(parameter=parameter):
				self.assertIn(parameter, url.split("#")[1].split("&"))
		self.assertNotRegex(url, r"zoom=\d")

	def test_the_address_of_the_viewer_does_not_depend_on_the_zoom(self):
		self.assertEqual(run_zoom('viewer_url("/f.pdf")'), run_zoom('viewer_url("/f.pdf")'))
		self.assertNotIn("zoom", re.search(r"export function viewer_url\(([^)]*)\)", source("zoom.js"))[1])


@skipUnless(NODE, "Node is not installed")
class StoreZoomTest(TestCase):
	def test_the_zoom_starts_at_100(self):
		self.assertEqual(run_store("store.document_zoom"), 100)

	def test_zooming_steps_by_25_within_50_and_300(self):
		self.assertEqual(run_store("(store.zoom_document(25), store.document_zoom)"), 125)
		self.assertEqual(
			run_store("(store.zoom_document(-25), store.zoom_document(-25), store.document_zoom)"), 50
		)
		self.assertEqual(
			run_store(
				"(store.zoom_document(-25), store.zoom_document(-25), store.zoom_document(-25), store.document_zoom)"
			),
			50,
		)
		many = "(" + ", ".join(["store.zoom_document(25)"] * 12) + ", store.document_zoom)"
		self.assertEqual(run_store(many), 300)

	def test_the_zoom_works_in_the_normal_pane_too(self):
		self.assertFalse(run_store("store.document_focus"))
		self.assertEqual(run_store("(store.zoom_document(25), store.document_zoom)"), 125)

	def test_reset_returns_to_100(self):
		self.assertEqual(run_store("(store.zoom_document(75), store.reset_zoom(), store.document_zoom)"), 100)

	def test_opening_and_closing_the_large_view_resets_the_zoom(self):
		self.assertEqual(
			run_store("(store.zoom_document(75), store.toggle_document_focus(), store.document_zoom)"), 100
		)
		script = "(store.toggle_document_focus(), store.zoom_document(75), store.toggle_document_focus(), store.document_zoom)"
		self.assertEqual(run_store(script), 100)

	def test_there_is_nothing_to_zoom_without_a_file_or_in_the_data_view(self):
		self.assertFalse(run_store("store.detail = null, store.can_zoom_document"))
		self.assertFalse(
			run_store(
				'store.document_view_choice = "data", store.detail.vouchers[0].data = { source: "posted_document" }, store.can_zoom_document'
			)
		)
		self.assertTrue(run_store("store.can_zoom_document"))
		self.assertFalse(run_store("store.detail = null, store.zoom_document(25)"))
		self.assertEqual(
			run_store("(store.detail = null, store.zoom_document(25), store.document_zoom)"), 100
		)


KEYBOARD_GLOBALS = """
const calls = [];
let handler = null;
const target = { tag: "body" };
const $ = (element) => ({
	is: () => element && element.tag === "input",
	on: (name, callback) => { handler = callback; },
});
$.fn = {};
const document = { activeElement: null };
const __ = (text) => text;
const frappe = { ui: { keys: { add_shortcut: () => undefined, get_key: (event) => `key-${event.key}`, show_keyboard_shortcut_dialog: () => calls.push("table") } } };
const window = { cur_dialog: null };
const page = { wrapper: { is: () => true } };
let zooming = true;
const actions = {
	zooming: () => zooming,
	zoom: (step) => calls.push(["zoom", step]),
	zoom_reset: () => calls.push(["reset"]),
	search: () => calls.push("search"),
};
bind_keys(page, actions);
function press(key, extra = {}) {
	calls.length = 0;
	const event = { key, target, ctrlKey: false, metaKey: false, altKey: false, preventDefault: () => calls.push("prevented"), ...extra };
	handler(event);
	return [...calls];
}
"""


def run_keys(script: str):
	code = plain("keyboard.js") + KEYBOARD_GLOBALS
	return node(code + f"\nconsole.log(JSON.stringify({script}));")


@skipUnless(NODE, "Node is not installed")
class KeyboardZoomTest(TestCase):
	def test_plus_zooms_in_and_minus_zooms_out_by_a_step_of_25(self):
		self.assertEqual(run_keys('press("+")'), ["prevented", ["zoom", 25]])
		self.assertEqual(run_keys('press("-")'), ["prevented", ["zoom", -25]])

	def test_zero_resets_the_zoom(self):
		self.assertEqual(run_keys('press("0")'), ["prevented", ["reset"]])

	def test_the_keys_do_nothing_while_nothing_can_be_zoomed(self):
		for key in ("+", "-", "0"):
			with self.subTest(key=key):
				self.assertEqual(run_keys(f'(zooming = false, press("{key}"))'), [])

	def test_the_keys_leave_a_field_alone(self):
		for key in ("+", "-", "0"):
			with self.subTest(key=key):
				self.assertEqual(run_keys(f'press("{key}", {{ target: {{ tag: "input" }} }})'), [])

	def test_a_key_with_ctrl_or_alt_or_meta_is_the_browsers_own_zoom(self):
		for modifier in ("ctrlKey", "metaKey", "altKey"):
			with self.subTest(modifier=modifier):
				self.assertEqual(run_keys(f'press("+", {{ {modifier}: true }})'), [])

	def test_the_other_keys_of_the_handler_still_work(self):
		self.assertEqual(run_keys('press("/")'), ["prevented", "search"])

	def test_no_other_shortcut_takes_zero(self):
		keys = source("keyboard.js")
		self.assertNotRegex(keys, r'shortcuts: \[[^\]]*"0"')


class DocumentViewContractTest(TestCase):
	def view(self) -> str:
		return source("components/DocumentView.vue")

	def test_the_frame_is_sized_by_the_zoom_and_not_replaced(self):
		frame = re.search(r"<iframe.*?></iframe>", self.view(), re.DOTALL)[0]
		self.assertIn("frame_style(store.document_zoom)", frame)
		self.assertIn("viewer_url(current.url)", frame)
		self.assertIn(':key="current.url"', frame)
		self.assertNotRegex(frame, r'key="[^"]*zoom')

	def test_the_viewer_address_is_built_without_the_zoom(self):
		self.assertNotRegex(self.view(), r"zoom=\$\{")
		self.assertNotIn("#toolbar=0&navpanes=0&zoom=", self.view())

	def test_the_box_scrolls_in_both_directions_and_the_frame_is_not_clamped(self):
		box = re.search(r"\.bankbote-viewer-box \{[^}]*\}", self.view())[0]
		self.assertIn("overflow: auto", box)
		frame = re.search(r"\.bankbote-viewer \{[^}]*\}", self.view())[0]
		self.assertNotIn("max-width", frame)
		self.assertNotIn("flex", frame)

	def test_the_buttons_are_in_the_normal_pane_and_in_the_large_view(self):
		view = self.view()
		keys = view[
			view.index('<span class="bankbote-document-keys">') : view.index('<p v-if="document_data"')
		]
		group = keys.index('v-if="store.can_zoom_document"')
		self.assertLess(group, keys.index('<template v-if="!large">'))
		for call in ("store.zoom_document(-25)", "store.zoom_document(25)", "store.reset_zoom()"):
			with self.subTest(call=call):
				self.assertGreater(keys.index(call), group)
				self.assertLess(keys.index(call), keys.index('<template v-if="!large">'))

	def test_the_frame_does_not_keep_the_focus_in_the_large_view(self):
		self.assertRegex(self.view(), r"<iframe[^>]*@load=\"keep_focus\"")
