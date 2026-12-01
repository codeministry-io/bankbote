"""The contract of a provider of document data, pinned to its page in docs/reconciliation.md: the tables of the
page list exactly the keys and types of the structure, what a provider may give, the limits and the hook it
names, and the example answer on the page fits."""

import dataclasses
import json
import re
import types
import typing
from pathlib import Path
from unittest import TestCase

from bankbote.reconciliation import document_data as dd
from bankbote.reconciliation import einvoice

DOCS = Path(__file__).resolve().parents[2] / "docs" / "reconciliation.md"
MODELS = (
	dd.DocumentData,
	dd.PartyData,
	dd.AdjustmentData,
	dd.LineData,
	dd.VatData,
	dd.TotalsData,
	dd.AccountData,
	dd.DirectDebitData,
	dd.DiscountTermData,
	dd.PaymentData,
	dd.PrecedingData,
	dd.DifferenceData,
)


def page() -> str:
	return DOCS.read_text(encoding="utf-8")


def section() -> str:
	text = page()
	return text[text.index("## The data of a document") : text.index("## What the workbench books and how")]


def type_text(hint: object, meta: typing.Mapping) -> str:
	origin = typing.get_origin(hint)
	if origin is list:
		(inner,) = typing.get_args(hint)
		return "list of " + ("text" if inner is str else inner.__name__)
	if origin is types.UnionType:
		return next(arg for arg in typing.get_args(hint) if arg is not type(None)).__name__ + " or null"
	if hint is bool:
		return "flag"
	kind = meta.get("kind", "text")
	return "text" if kind == "derived" else kind


def documented() -> dict[str, list[tuple[str, str, str]]]:
	"""The tables of the page: for each model, its rows as (key, type, from a provider)."""
	found = {}
	for name, table in re.findall(r"\*\*`(\w+)`\*\*\n\n(\|.*?)\n\n", section(), re.DOTALL):
		rows = [[cell.strip() for cell in line.strip("|").split("|")] for line in table.split("\n")[2:]]
		found[name] = [(row[0].strip("`"), row[1], row[2]) for row in rows]
	return found


class StructureTest(TestCase):
	def test_the_page_has_a_table_for_every_model_and_for_nothing_else(self):
		self.assertEqual(list(documented()), [model.__name__ for model in MODELS])

	def test_each_table_lists_the_keys_the_types_and_what_a_provider_may_give(self):
		for model in MODELS:
			hints = typing.get_type_hints(model)
			expected = [
				(
					field.name,
					type_text(hints[field.name], field.metadata),
					"no, Bankbote sets it" if field.metadata.get("kind") == "derived" else "yes",
				)
				for field in dataclasses.fields(model)
			]
			rows = documented()[model.__name__]
			# The label and the confidence of an answer are its `source` and `confidence`.
			rows = [
				(key, kind, "no, Bankbote sets it" if provider.startswith("yes, as") else provider)
				for key, kind, provider in rows
			]
			with self.subTest(model=model.__name__):
				self.assertEqual(rows, expected)

	def test_the_provider_cannot_set_what_bankbote_sets(self):
		given = {
			field.name
			for field in dataclasses.fields(dd.DocumentData)
			if field.metadata.get("kind") != "derived"
		}
		answer = {
			"source": "S",
			**dict.fromkeys(("file", "file_name", "syntax", "container", "type"), "x"),
		}
		self.assertTrue(
			{"file", "file_name", "syntax", "container", "type", "label", "confidence"}.isdisjoint(given)
		)
		self.assertIsNone(dd.fit(answer))


class LimitsTest(TestCase):
	def test_the_limits_of_the_page_are_those_of_the_code(self):
		text = section()
		for limit, words in (
			(dd.MAX_TEXT, "2,000"),
			(dd.MAX_LINES, "1,000"),
			(dd.MAX_ROWS, "100"),
			(dd.MAX_LABEL, "80"),
			(dd.MAX_CONFIDENCE, "300"),
			(einvoice.MAX_BYTES, "10 MiB"),
			(einvoice.MAX_EMBEDDED, "20 embedded"),
		):
			with self.subTest(limit=limit):
				self.assertIn(words, text)
		self.assertEqual((dd.MAX_TEXT, dd.MAX_LINES, dd.MAX_ROWS), (2000, 1000, 100))
		self.assertEqual(einvoice.MAX_BYTES, 10 * 1024 * 1024)

	def test_the_hook_the_interface_and_the_refusal_codes_are_named(self):
		text = section()
		self.assertIn(f"`{dd.HOOK}`", text)
		self.assertIn(f'"interface": {dd.INTERFACE}', text)
		for reason in (
			einvoice.TOO_LARGE,
			einvoice.NOT_XML,
			einvoice.DOCTYPE,
			einvoice.NOT_AN_EINVOICE,
			einvoice.INCOMPLETE,
			einvoice.UNREADABLE_AMOUNT,
			einvoice.TOO_MANY_LINES,
			einvoice.UNREADABLE_PDF,
			einvoice.ENCRYPTED_PDF,
			einvoice.NO_EMBEDDED_XML,
		):
			with self.subTest(reason=reason):
				self.assertIn(f"`{reason}`", text)

	def test_every_unit_code_and_document_type_with_a_word_is_on_the_page(self):
		text = section()
		for code in dd.UNIT_WORDS:
			with self.subTest(unit=code):
				self.assertIn(f"`{code}`", text)
		for code in dd.TYPE_WORDS:
			with self.subTest(type=code):
				self.assertIn(code, text)


class ExampleTest(TestCase):
	def example(self) -> dict:
		(block,) = re.findall(r"```json\n(.*?)\n```", section(), re.DOTALL)
		return json.loads(block)

	def test_the_example_answer_of_the_page_fits(self):
		data = dd.fit(self.example())
		assert data is not None
		self.assertEqual(
			(data["source"], data["label"], data["confidence"]),
			("provider", "Scan reader, page 1", "Read from a scan; check the amounts."),
		)
		self.assertEqual(
			(data["type"], data["number"], data["seller"]["vat_id"]), ("Invoice", "S-77", "DE123456789")
		)
		self.assertEqual(data["lines"][0]["unit_word"], "hour")
		self.assertEqual(data["payment"]["credit_transfers"][0]["iban"], "DE33 1234 5678 0000 0000 04")
		self.assertEqual(data["totals"]["gross"], "238.00")

	def test_every_key_of_the_example_is_a_key_a_provider_may_give(self):
		allowed = {field.name for field in dataclasses.fields(dd.DocumentData)} | {"source", "confidence"}
		self.assertEqual(sorted(set(self.example()) - allowed), [])
