"""What the page draws for the icon of a row, a party or a bank account: the rules of icon_view.js, run with Node
(the module has no import, so its source runs as it is; where Node is missing those tests are skipped), and the
files of the component, which are read without Node."""

import json
import re
import shutil
import subprocess
from pathlib import Path
from unittest import TestCase, skipUnless

from bankbote.reconciliation import icons

APP = Path(__file__).resolve().parents[1]
BUNDLE = APP / "public" / "js" / "reconciliation_workbench"
COMPONENTS = BUNDLE / "components"
SOURCE = BUNDLE / "icon_view.js"
NODE = shutil.which("node")


def run(script: str):
	source = SOURCE.read_text(encoding="utf-8")
	assert "import " not in source, "icon_view.js is run as it is, so it imports nothing"
	code = re.sub(r"^export ", "", source, flags=re.MULTILINE) + f"\nconsole.log(JSON.stringify({script}));"
	done = subprocess.run([NODE, "-e", code], capture_output=True, text=True, check=True, timeout=30)  # noqa: S603
	return json.loads(done.stdout)


IMAGE = '{ kind: "image", url: "/files/a.png", name: "", text: "EC", color: "blue" }'
IMAGE_WITHOUT_TEXT = '{ kind: "image", url: "/files/a.png", name: "", text: "", color: "blue" }'
GLYPH = '{ kind: "icon", url: "", name: "landmark", text: "FA", color: "red" }'
INITIALS = '{ kind: "initials", url: "", name: "", text: "EC", color: "green" }'
EMPTY = '{ kind: "initials", url: "", name: "", text: "", color: "green" }'


@skipUnless(NODE, "Node is not installed")
class FaceTest(TestCase):
	def test_an_image_is_drawn_while_it_loads(self):
		self.assertEqual(run(f"face({IMAGE}, false)"), {"kind": "image", "name": "", "text": "EC"})

	def test_a_broken_image_falls_back_to_the_initials(self):
		self.assertEqual(run(f"face({IMAGE}, true)"), {"kind": "initials", "name": "", "text": "EC"})

	def test_a_broken_image_without_initials_falls_back_to_the_neutral_icon(self):
		self.assertEqual(
			run(f"face({IMAGE_WITHOUT_TEXT}, true)"),
			{"kind": "icon", "name": icons.UNKNOWN_ICON, "text": ""},
		)

	def test_an_icon_is_drawn_by_its_name(self):
		self.assertEqual(run(f"face({GLYPH}, false)"), {"kind": "icon", "name": "landmark", "text": "FA"})

	def test_initials_are_drawn_and_none_give_the_neutral_icon(self):
		self.assertEqual(run(f"face({INITIALS}, false)")["text"], "EC")
		self.assertEqual(run(f"face({EMPTY}, false)")["name"], icons.UNKNOWN_ICON)

	def test_a_missing_reference_gives_the_neutral_icon(self):
		for value in ("null", "undefined", "{}"):
			with self.subTest(value=value):
				self.assertEqual(run(f"face({value}, false)")["kind"], "icon")

	def test_the_neutral_icon_of_the_page_is_the_one_of_the_server(self):
		self.assertIn(f'"{icons.UNKNOWN_ICON}"', SOURCE.read_text(encoding="utf-8"))


@skipUnless(NODE, "Node is not installed")
class ColourTest(TestCase):
	def test_the_colour_is_one_of_the_palette(self):
		for name in icons.PALETTE:
			with self.subTest(name=name):
				self.assertEqual(run(f'colour_class({{ color: "{name}" }})'), f"color-{name}")

	def test_anything_else_is_the_first_colour(self):
		for value in ('{ color: "x y" }', '{ color: "red\\" onclick=\\"x" }', "{}", "null", '{ color: 3 }'):
			with self.subTest(value=value):
				self.assertEqual(run(f"colour_class({value})"), f"color-{icons.PALETTE[0]}")

	def test_the_palette_of_the_page_is_the_one_of_the_server(self):
		self.assertEqual(run("PALETTE"), list(icons.PALETTE))

	def test_the_styles_know_every_colour(self):
		styles = (COMPONENTS / "BrandIcon.vue").read_text(encoding="utf-8")
		for name in icons.PALETTE:
			with self.subTest(name=name):
				self.assertIn(f".bankbote-icon.color-{name}", styles)


class ComponentTest(TestCase):
	def component(self, name: str) -> str:
		return (COMPONENTS / name).read_text(encoding="utf-8")

	def test_the_image_is_lazy_square_decoration_that_falls_back_when_broken(self):
		view = self.component("BrandIcon.vue")
		image = re.search(r"<img\b.*?/>", view, re.DOTALL)[0]
		self.assertIn('loading="lazy"', image)
		self.assertIn('decoding="async"', image)
		self.assertIn('alt=""', image)
		self.assertIn(":width=", image)
		self.assertIn(":height=", image)
		self.assertIn("@error=", image)
		self.assertIn('aria-hidden="true"', view)

	def test_the_icon_is_no_stop_of_the_keyboard(self):
		view = self.component("BrandIcon.vue")
		self.assertNotIn("tabindex", view)
		self.assertNotIn("@click", view)

	def test_the_component_draws_nothing_from_outside(self):
		view = self.component("BrandIcon.vue")
		self.assertNotRegex(view, r"https?://")

	def test_rows_keep_their_height(self):
		view = self.component("BrandIcon.vue")
		self.assertRegex(view, r"\.bankbote-icon\.size-sm \{[^}]*width: 16px;[^}]*height: 16px;")

	def test_it_is_used_where_a_counterparty_a_party_or_a_bank_account_is_shown(self):
		used = {
			"RowList.vue": 'row.icon',
			"RowFacts.vue": 'row.icon',
			"RowDetail.vue": 'candidate.icon',
			"DocumentFocus.vue": 'candidate.icon',
			"VoucherPreview.vue": 'in_view.icon',
			"WorkbenchHeader.vue": 'account.icon',
		}
		for file, expression in used.items():
			with self.subTest(file=file):
				view = self.component(file)
				self.assertIn("<BrandIcon", view)
				self.assertIn('import BrandIcon from "./BrandIcon.vue"', view)
				self.assertIn(f':icon="{expression}"', view)

	def test_the_declared_keys_of_the_icon(self):
		declared = (BUNDLE / "view_keys.js").read_text(encoding="utf-8")
		self.assertRegex(declared, r'icon: \["kind", "url", "name", "text", "color"\]')
