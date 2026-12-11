"""Über Bankbote, read from the files without a bench: the block at the bottom of the workspace Bankbote that says
who makes Bankbote, which version is installed and where its source, documentation, issues and community chat are."""

import csv
import json
import re
from html.parser import HTMLParser
from pathlib import Path
from unittest import TestCase

from bankbote import __version__, hooks
from bankbote.about import BLOCK, DISCLAIMER, LICENCE, LINKS, TEXTS, TITLE, render

APP = Path(__file__).resolve().parents[1]
REPOSITORY_ROOT = APP.parent
WORKSPACE = APP / "bankbote" / "workspace" / "bankbote" / "bankbote.json"
ENDPOINT = APP / "about_block.py"
FIXTURE = APP / "fixtures" / "custom_html_block.json"
TRANSLATIONS = APP / "translations" / "de.csv"
METHOD = "bankbote.about_block.render"
REPOSITORY = "https://github.com/encircle360-oss/bankbote"
# What the block shows in German, word for word, and where its links lead.
GERMAN = {
	"title": f"Bankbote {__version__}",
	"licence": "Bankbote ist freie Software (AGPL-3.0) der encircle360 GmbH und aller Mitwirkenden.",
	"disclaimer": "Ohne Gewähr. Was Bankbote liefert, mit den Auszügen der Bank abgleichen.",
	"services": "Einführung, Betrieb und Unterstützung: encircle360.com",
}
GERMAN_LINKS = [
	("Quelltext", REPOSITORY),
	("Dokumentation", f"{REPOSITORY}/blob/main/docs/app.md"),
	("Fehler melden", f"{REPOSITORY}/issues"),
	("Community (Matrix)", "https://matrix.to/#/#oss:encircle360.com"),
	("Haftungsausschluss", f"{REPOSITORY}#disclaimer"),
	("encircle360.com", "https://encircle360.com/?ref=bankbote"),
]


def translations() -> dict[str, str]:
	with TRANSLATIONS.open(encoding="utf-8", newline="") as file:
		return dict(csv.reader(file))


def german(text: str) -> str:
	return translations().get(text, text)


class Markup(HTMLParser):
	"""The elements of a piece of HTML with their attributes, the links with their text, and the text."""

	def __init__(self, markup: str):
		super().__init__()
		self.elements: list[tuple[str, dict[str, str | None]]] = []
		self.links: list[tuple[str, dict[str, str | None]]] = []
		self.text: list[str] = []
		self._link: dict[str, str | None] | None = None
		self._link_text: list[str] = []
		self.feed(markup)

	def handle_starttag(self, tag, attrs):
		self.elements.append((tag, dict(attrs)))
		if tag == "a":
			self._link, self._link_text = dict(attrs), []

	def handle_endtag(self, tag):
		if tag == "a" and self._link is not None:
			self.links.append(("".join(self._link_text).strip(), self._link))
			self._link = None

	def handle_data(self, data):
		self.text.append(data)
		if self._link is not None:
			self._link_text.append(data)

	def lines(self) -> str:
		return " ".join(line for line in (re.sub(r"\s+", " ", part).strip() for part in self.text) if line)


def remote(markup: str) -> list[str]:
	"""Whatever in a piece of HTML would make the browser load something by itself rather than on a click."""
	found = re.findall(r"<\s*(?:script|link|iframe|object|embed|video|audio|source)\b", markup, re.IGNORECASE)
	found += re.findall(r"url\(|@import|srcset", markup, re.IGNORECASE)
	parsed = Markup(markup)
	found += [
		value or ""
		for _tag, attributes in parsed.elements
		for name, value in attributes.items()
		if name in {"src", "poster", "data"} and not (value or "").startswith("/assets/bankbote/")
	]
	found += [
		attributes.get("href") or ""
		for tag, attributes in parsed.elements
		if tag != "a" and "href" in attributes
	]
	return found


class AboutBlockTest(TestCase):
	def setUp(self):
		self.markup = render(german)
		self.parsed = Markup(self.markup)

	def test_shows_the_logo_the_version_the_licence_and_the_links_in_german(self):
		self.assertIn(
			("img", "/assets/bankbote/images/bankbote-logo.svg"),
			[(tag, attributes.get("src")) for tag, attributes in self.parsed.elements],
		)
		self.assertTrue((APP / "public" / "images" / "bankbote-logo.svg").is_file())
		lines = self.parsed.lines()
		for part, text in GERMAN.items():
			with self.subTest(part=part):
				self.assertIn(text, lines)
		self.assertEqual([(text, attributes["href"]) for text, attributes in self.parsed.links], GERMAN_LINKS)

	def test_shows_the_version_it_is_given_and_by_default_the_installed_one(self):
		self.assertIn(f"Bankbote {__version__}", Markup(render(str)).lines())
		self.assertIn("Bankbote 99.1.0", Markup(render(str, "99.1.0")).lines())
		self.assertIn("Bankbote 1&lt;2", render(str, "1<2"))

	def test_names_the_publisher(self):
		self.assertIn("encircle360 GmbH", LICENCE)
		self.assertIn("No warranty", DISCLAIMER)

	def test_the_pages_it_links_in_the_repository_exist(self):
		for text, url in LINKS:
			path = url.removeprefix(f"{REPOSITORY}/").split("/", 2)
			if path[0] in {"blob", "tree"}:
				with self.subTest(link=text):
					self.assertTrue((REPOSITORY_ROOT / path[2]).exists())
		self.assertIn("## Disclaimer", (REPOSITORY_ROOT / "README.md").read_text(encoding="utf-8"))

	def test_every_link_opens_in_a_new_tab_without_telling_where_it_came_from(self):
		for text, attributes in self.parsed.links:
			with self.subTest(link=text):
				self.assertEqual(attributes.get("target"), "_blank")
				self.assertEqual(set((attributes.get("rel") or "").split()), {"noopener", "noreferrer"})

	def test_loads_nothing_from_another_site(self):
		self.assertEqual(remote(self.markup), [])

	def test_follows_the_colours_of_the_desk_in_light_and_dark(self):
		self.assertEqual(re.findall(r"#[0-9a-fA-F]{3,8}\b|rgba?\(|\b(?:white|black)\b", self.markup), [])
		for variable in ("--border-color", "--card-bg", "--text-color"):
			with self.subTest(variable=variable):
				self.assertIn(f"var({variable}", self.markup)

	def test_wraps_on_a_narrow_screen(self):
		(section,) = [attributes for tag, attributes in self.parsed.elements if tag == "section"]
		self.assertIn("flex-wrap: wrap", section["style"] or "")
		self.assertIn("min-width: 0", self.markup)

	def test_escapes_what_a_translation_brings(self):
		self.assertNotIn("<b>", render(lambda text: f"<b>{text}</b>"))

	def test_every_text_reads_in_german(self):
		self.assertEqual(sorted(set(TEXTS) - translations().keys()), [])
		self.assertEqual(german(TITLE), BLOCK)


class AboutBlockPlacesTest(TestCase):
	def test_the_workspace_ends_with_the_block(self):
		workspace = json.loads(WORKSPACE.read_text(encoding="utf-8"))
		blocks = json.loads(workspace["content"])
		self.assertEqual(
			[(block["type"], block["data"]) for block in blocks[-2:]],
			[("spacer", {"col": 12}), ("custom_block", {"custom_block_name": BLOCK, "col": 12})],
		)
		self.assertEqual(workspace["custom_blocks"], [{"custom_block_name": BLOCK, "label": BLOCK}])

	def test_the_block_is_a_fixture_open_to_every_user_of_the_desk(self):
		self.assertIn({"dt": "Custom HTML Block", "filters": [["name", "=", BLOCK]]}, hooks.fixtures)
		self.assertEqual(sorted(path.name for path in FIXTURE.parent.iterdir()), [FIXTURE.name])
		(block,) = json.loads(FIXTURE.read_text(encoding="utf-8"))
		self.assertEqual(
			{key: block[key] for key in ("doctype", "name", "private", "roles")},
			{"doctype": "Custom HTML Block", "name": BLOCK, "private": 0, "roles": []},
		)
		self.assertEqual(remote(block["html"]), [])
		self.assertIn(f'method: "{METHOD}"', block["script"])
		self.assertIn("root_element.querySelector", block["script"])
		self.assertNotIn("http", block["script"] + (block["style"] or ""))

	def test_the_desk_gets_the_block_from_the_endpoint_in_the_language_of_the_user(self):
		source = ENDPOINT.read_text(encoding="utf-8")
		self.assertRegex(source, r"@frappe\.whitelist\(\)\ndef render\(\) -> str:")
		self.assertIn("return about.render(_)", source)

	def test_removing_the_app_removes_the_block(self):
		self.assertEqual(hooks.after_uninstall, ["bankbote.install.after_uninstall"])
