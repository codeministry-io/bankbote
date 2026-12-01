"""Which view of a document the page shows, the data or the image: the rules of data_view.js, run with Node (the
module has no import, so its source runs as it is). GitHub's runners have Node; where it is missing the tests are
skipped, and the page contract tests below them read the files all the same."""

import json
import re
import shutil
import subprocess
from pathlib import Path
from unittest import TestCase, skipUnless

APP = Path(__file__).resolve().parents[1]
BUNDLE = APP / "public" / "js" / "reconciliation_workbench"
SOURCE = BUNDLE / "data_view.js"
NODE = shutil.which("node")


def run(script: str):
	"""The value of a JavaScript expression, as JSON, with the functions of data_view.js in scope."""
	source = SOURCE.read_text(encoding="utf-8")
	assert "import " not in source, "data_view.js is run as it is, so it imports nothing"
	code = re.sub(r"^export ", "", source, flags=re.MULTILINE) + f"\nconsole.log(JSON.stringify({script}));"
	done = subprocess.run([NODE, "-e", code], capture_output=True, text=True, check=True, timeout=30)  # noqa: S603
	return json.loads(done.stdout)


E_INVOICE = '{ data: { source: "e_invoice" } }'
POSTED = '{ data: { source: "posted_document" } }'
PROVIDER = '{ data: { source: "provider" } }'
NONE = "{ data: null }"


@skipUnless(NODE, "Node is not installed")
class DefaultViewTest(TestCase):
	def test_the_data_of_an_e_invoice_shows_first(self):
		self.assertEqual(run(f"default_view({E_INVOICE})"), "data")

	def test_every_other_document_shows_its_image_first(self):
		for owner in (POSTED, PROVIDER, NONE, "null", "{}"):
			with self.subTest(owner=owner):
				self.assertEqual(run(f"default_view({owner})"), "image")


@skipUnless(NODE, "Node is not installed")
class EffectiveViewTest(TestCase):
	def test_without_a_choice_the_default_decides(self):
		self.assertEqual(run(f"effective_view({E_INVOICE}, null)"), "data")
		self.assertEqual(run(f"effective_view({POSTED}, null)"), "image")

	def test_the_choice_of_the_person_wins_where_the_document_has_data(self):
		for owner in (E_INVOICE, POSTED, PROVIDER):
			for choice in ("data", "image"):
				with self.subTest(owner=owner, choice=choice):
					self.assertEqual(run(f'effective_view({owner}, "{choice}")'), choice)

	def test_a_document_without_data_always_shows_its_image(self):
		for owner in (NONE, "null", "{}"):
			with self.subTest(owner=owner):
				self.assertEqual(run(f'effective_view({owner}, "data")'), "image")

	def test_a_choice_that_is_none_is_ignored(self):
		for choice in ("undefined", '"sheet"', "3", "null"):
			with self.subTest(choice=choice):
				self.assertEqual(run(f"effective_view({E_INVOICE}, {choice})"), "data")
				self.assertEqual(run(f"effective_view({POSTED}, {choice})"), "image")

	def test_the_key_switches_to_the_other_view(self):
		self.assertEqual(run('[other_view("data"), other_view("image")]'), ["image", "data"])

	def test_whether_the_views_can_be_switched(self):
		self.assertEqual(
			run(f"[can_switch({E_INVOICE}), can_switch({NONE}), can_switch(null)]"), [True, False, False]
		)


@skipUnless(NODE, "Node is not installed")
class ChoiceTest(TestCase):
	def test_a_remembered_choice_is_read_back_only_when_it_is_a_view(self):
		self.assertEqual(
			run(
				'[valid_choice("data"), valid_choice("image"), valid_choice("x"), valid_choice(null), valid_choice(7)]'
			),
			["data", "image", None, None, None],
		)


@skipUnless(NODE, "Node is not installed")
class WordsTest(TestCase):
	"""What the sheet shows instead of codes."""

	def test_a_scheme_in_front_of_an_identifier_is_split_off(self):
		self.assertEqual(
			run(
				'[split_scheme("0002: HRB 12345"), split_scheme("HRB 12345"), split_scheme("0088: 4012345000009"), split_scheme("")]'
			),
			[
				{"scheme": "0002", "value": "HRB 12345"},
				{"scheme": "", "value": "HRB 12345"},
				{"scheme": "0088", "value": "4012345000009"},
				{"scheme": "", "value": ""},
			],
		)

	def test_a_text_with_a_colon_that_is_no_scheme_stays_whole(self):
		self.assertEqual(run('split_scheme("Tel: 030 5550100")["scheme"]'), "")
		self.assertEqual(run('split_scheme("a b: c")["value"]'), "a b: c")

	def test_only_schemes_with_a_known_name_get_a_word(self):
		self.assertEqual(
			run('["0088", "0060", "0204", "0002", ""].map(scheme_word)'),
			["GLN", "DUNS", "Leitweg-ID", "", ""],
		)

	def test_the_category_shows_only_where_it_is_not_the_standard_rate(self):
		self.assertEqual(
			run('["S", "", null, "AE", "Z"].map(shows_category)'), [False, False, False, True, True]
		)

	def test_the_file_of_the_data_is_found_among_the_files(self):
		files = '[{ name: "f1" }, { name: "f2" }, { name: "f3" }]'
		self.assertEqual(
			run(
				f'[file_index({files}, "f2"), file_index({files}, "x"), file_index({files}, ""), file_index([], "f1")]'
			),
			[1, -1, -1, -1],
		)
