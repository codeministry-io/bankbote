"""How the sheet of a document shows line discounts and line charges, read from the component without a bench: a
line that has one shows it in a row of its own under the line, the totals say how much of the net amount they
are, and a line without one is drawn as before."""

import re
from pathlib import Path
from unittest import TestCase

APP = Path(__file__).resolve().parents[1]
SHEET = (APP / "public" / "js" / "reconciliation_workbench" / "components" / "DocumentSheet.vue").read_text(
	encoding="utf-8"
)


def template() -> str:
	return SHEET[: SHEET.index("<script")]


class LinesTest(TestCase):
	def test_a_line_with_adjustments_has_a_row_of_its_own_under_it(self):
		self.assertRegex(
			template(),
			r'<tr\s+v-if="data_line\.adjustments\.length"\s+class="bankbote-sheet-adjustment"',
		)

	def test_the_row_names_the_kind_the_reason_the_amount_and_the_percentage(self):
		row = re.search(r'<tr\s+v-if="data_line\.adjustments\.length".*?</tr>', template(), re.DOTALL)
		assert row
		self.assertIn("adjustment_text(data_adjustment)", row[0])
		self.assertIn("signed(data_adjustment)", row[0])
		self.assertIn("document_data.currency", SHEET)

	def test_the_row_spans_the_table_so_that_no_column_is_added_for_every_line(self):
		row = re.search(r'<tr\s+v-if="data_line\.adjustments\.length".*?</tr>', template(), re.DOTALL)
		assert row
		self.assertRegex(row[0], r'colspan="\d"')

	def test_the_item_cell_no_longer_carries_the_adjustments_as_a_small_line(self):
		cell = re.search(r'<td class="bankbote-sheet-item">.*?</td>', template(), re.DOTALL)
		assert cell
		self.assertNotIn("data_line.adjustments", cell[0])

	def test_the_line_keeps_one_row_when_it_has_no_adjustment(self):
		self.assertIn('v-for="(data_line, index) in document_data.lines"', template())
		self.assertRegex(template(), r"<template\s+v-for=\"\(data_line, index\) in document_data\.lines\"")


class TotalsTest(TestCase):
	def test_the_totals_name_the_line_discounts_and_charges_as_included(self):
		self.assertIn('__("Included line discounts")', SHEET)
		self.assertIn('__("Included line charges")', SHEET)
		self.assertIn("data_totals.line_allowances", SHEET)
		self.assertIn("data_totals.line_charges", SHEET)

	def test_they_come_after_the_net_amount_is_not_subtracted_again(self):
		totals = SHEET[SHEET.index("const totals = computed") :]
		order = [
			totals.index(label) for label in ("Total of the lines", "Net amount", "Included line discounts")
		]
		self.assertEqual(order[:2], sorted(order[:2]))
		self.assertLess(order[1], order[2])
		self.assertLess(order[2], totals.index('"VAT"'))

	def test_the_included_rows_are_marked_as_informational(self):
		self.assertIn("included: true", SHEET)
		self.assertIn("bankbote-sheet-included", template())
