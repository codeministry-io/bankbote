"""Every text of the app a user reads has its German row in translations/de.csv: the labels and descriptions of the
DocTypes, the titles of the pages, the texts of the scripts and Vue components, the labels of the menu and of the
connections, and every message of the APIs and the controllers."""

import ast
import csv
import json
import re
import string
from pathlib import Path
from unittest import TestCase

from bankbote import about, bank_transaction_fields, rules
from bankbote.reconciliation import (
	allocation,
	capture_names,
	cash_accounting,
	discount,
	document_data,
	provider_contract,
	ranking,
	safe_pattern,
	settings,
	views,
)

APP = Path(__file__).resolve().parents[1]
TRANSLATIONS = APP / "translations" / "de.csv"
DOCTYPES = APP / "bankbote" / "doctype"
RECONCILIATION = APP / "bankbote_reconciliation"
SOURCES_WITH_MESSAGES = (
	APP / "api.py",
	DOCTYPES / "bank_statement" / "bank_statement.py",
	APP / "dashboard.py",
	APP / "reconciliation" / "api.py",
	APP / "reconciliation" / "reading.py",
	APP / "reconciliation" / "posting.py",
	APP / "reconciliation" / "capture_posting.py",
	APP / "reconciliation" / "provider_api.py",
)
SCRIPTS = (APP / "public" / "js", RECONCILIATION)
# A text the desk translates in a script: __("…") or __('…'), the way Frappe's own extraction finds it.
SCRIPT_TEXT = re.compile(r"""\b__\(\s*(["'])(.+?)\1\s*[,)]""")


def translations() -> dict[str, str]:
	with TRANSLATIONS.open(encoding="utf-8", newline="") as file:
		return dict(csv.reader(file))


def messages(path: Path) -> set[str]:
	"""The string constants of a module that the code passes to _(), each named in upper case."""
	tree = ast.parse(path.read_text(encoding="utf-8"))
	found = set()
	for node in tree.body:
		if (
			isinstance(node, ast.Assign)
			and isinstance(node.value, ast.Constant)
			and isinstance(node.value.value, str)
		):
			(target,) = node.targets
			if isinstance(target, ast.Name) and target.id.isupper() and " " in node.value.value:
				found.add(node.value.value)
	return found


def placeholders(text: str) -> list[str]:
	"""The named placeholders of a sentence template, which the desk fills after translating it."""
	return sorted(name for _, name, _, _ in string.Formatter().parse(text) if name)


def script_texts() -> set[str]:
	return {
		match[1]
		for folder in SCRIPTS
		for path in folder.rglob("*")
		if path.suffix in {".js", ".vue"}
		for match in SCRIPT_TEXT.findall(path.read_text(encoding="utf-8"))
	}


def page_titles() -> set[str]:
	return {
		json.loads(path.read_text(encoding="utf-8"))["title"] for path in RECONCILIATION.glob("page/*/*.json")
	}


def doctype_texts() -> set[str]:
	texts = set()
	for path in (*DOCTYPES.glob("*/*.json"), *RECONCILIATION.glob("doctype/*/*.json")):
		definition = json.loads(path.read_text(encoding="utf-8"))
		texts |= {definition["name"], definition.get("description") or ""}
		for field in definition["fields"]:
			texts |= {field.get("label") or "", field.get("description") or ""}
	return texts - {""}


class TranslationsTest(TestCase):
	def setUp(self):
		self.german = translations()

	def test_every_label_and_description_of_the_doctype(self):
		self.assertEqual(sorted(doctype_texts() - self.german.keys()), [])

	def test_every_label_and_description_of_the_custom_fields_on_bank_transaction(self):
		self.assertEqual(sorted(set(bank_transaction_fields.TEXTS) - self.german.keys()), [])

	def test_every_title_of_a_page_and_every_text_of_a_script(self):
		self.assertGreater(len(script_texts()), 10)
		self.assertEqual(sorted((page_titles() | script_texts()) - self.german.keys()), [])

	def test_the_names_of_the_reconciliation_as_the_glossary_has_them(self):
		self.assertEqual(
			[
				self.german[name]
				for name in ("Bankbote Reconciliation", "Reconciliation Workbench", "Reconciliation Settings")
			],
			["Abgleich", "Bankabgleich", "Abgleich-Einstellungen"],
		)

	def test_every_message(self):
		texts = (
			set(rules.MESSAGES) | set(about.TEXTS) | set(settings.MESSAGES) | set(provider_contract.MESSAGES)
		)
		for path in SOURCES_WITH_MESSAGES:
			texts |= messages(path)
		self.assertEqual(sorted(texts - self.german.keys()), [])

	def test_every_label_and_sentence_template_of_the_reconciliation(self):
		texts = (
			set(ranking.TEXTS)
			| set(allocation.TEXTS)
			| set(discount.TEXTS)
			| set(views.TEXTS)
			| set(capture_names.TEXTS)
			| set(safe_pattern.TEXTS)
			| set(cash_accounting.TEMPLATES.values())
			| {cash_accounting.DESCRIPTION}
		)
		self.assertEqual(sorted(texts - self.german.keys()), [])

	def test_every_word_the_server_names_by_code_in_the_data_of_a_document(self):
		"""The words for document types, units, payment means and VAT categories reach the page as English
		words, which it translates like any text."""
		self.assertGreater(len(document_data.TEXTS), 40)
		self.assertEqual(sorted(set(document_data.TEXTS) - self.german.keys()), [])

	def test_every_label_of_the_facts_above_a_print(self):
		labels = {label for facts in views.DOCUMENT_FACTS.values() for _fieldname, label, _kind in facts}
		self.assertEqual(sorted(labels - set(views.TEXTS)), [])
		self.assertEqual(sorted(labels - self.german.keys()), [])

	def test_the_connections_group_of_the_bank_account(self):
		self.assertIn("Statements", self.german)

	def test_the_name_of_the_doctype_and_its_plural(self):
		self.assertEqual(
			(self.german["Bank Statement"], self.german["Bank Statements"]), ("Kontoauszug", "Kontoauszüge")
		)

	def test_no_row_is_empty_or_twice(self):
		with TRANSLATIONS.open(encoding="utf-8", newline="") as file:
			rows = list(csv.reader(file))
		self.assertEqual([row for row in rows if len(row) != 2 or not all(part.strip() for part in row)], [])
		self.assertEqual(len(rows), len({row[0] for row in rows}))

	def test_a_placeholder_survives_the_translation(self):
		for english, german in self.german.items():
			with self.subTest(text=english):
				self.assertEqual(english.count("{0}"), german.count("{0}"))
				self.assertEqual(placeholders(english), placeholders(german))

	def test_a_german_row_says_it_in_german(self):
		"""A label left in English reads as untranslated; only words German uses as they are and names stay."""
		same = {english for english, german in self.german.items() if english == german}
		self.assertLessEqual(
			same, {"IBAN", "BIC", "Name", "Original", "{0} KB", "{0} MB", "Community (Matrix)"}
		)


class WordsOfBookkeepingTest(TestCase):
	"""German words a bookkeeper uses, not literal translations."""

	def test_a_transfer_between_own_accounts_is_an_umbuchung(self):
		german = translations()
		self.assertEqual(german["Transfer leg"], "Umbuchung")
		self.assertEqual(german["Open legs"], "Offene Umbuchungen")
		self.assertEqual(
			[english for english, text in german.items() if "Umbuchungsbein" in text or "Beine" in text], []
		)

	def test_the_print_of_an_own_sales_invoice(self):
		self.assertEqual(translations()["Print of the sales invoice"], "Druck der Ausgangsrechnung")
