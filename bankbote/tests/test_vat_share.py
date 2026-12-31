"""The tests' own version of ERP-Germany's functions for the tax a payment contains gives what ERP-Germany's file of
cases says, without a bench. The file is a verbatim copy of tests/vat_share_cases.json of ERP-Germany (module
erp_germany.vat_share, commit 6fae13f): change it there first and copy it."""

import ast
import json
from decimal import Decimal
from pathlib import Path
from unittest import TestCase

from bankbote.tests import vat_share

APP = Path(__file__).resolve().parents[1]
CASES = json.loads(Path(__file__).with_name("vat_share_cases.json").read_text(encoding="utf-8"))


def check_cases(test: TestCase, tax_share, tax_of_payment) -> None:
	"""The two functions give the shares of the file and, payment by payment, the transfers of its invoices."""
	test.assertTrue(CASES["shares"] and CASES["invoices"])
	for case in CASES["shares"]:
		with test.subTest(case=case):
			found = tax_share(Decimal(case["amount"]), Decimal(case["rate"]))
			test.assertEqual((type(found), found), (Decimal, Decimal(case["share"])))
	for case in CASES["invoices"]:
		with test.subTest(invoice=case["name"]):
			tax, open_amount, transferred = Decimal(case["tax"]), Decimal(case["gross"]), Decimal(0)
			moves = []
			for amount in map(Decimal, case["payments"]):
				open_amount -= amount
				moves.append(
					tax_of_payment(
						amount,
						Decimal(case["rate"]),
						tax=tax,
						transferred=transferred,
						settles=open_amount == 0,
					)
				)
				transferred += moves[-1]
			test.assertEqual(moves, [Decimal(move) for move in case["moves"]])
			test.assertEqual((open_amount, transferred), (0, tax))


class VatShareDoubleTest(TestCase):
	def test_it_gives_what_the_cases_of_erp_germany_say(self):
		check_cases(self, vat_share.tax_share, vat_share.tax_of_payment)

	def test_a_payment_that_would_carry_more_than_is_left_or_less_than_nothing_raises(self):
		for amount, transferred, settles, carried, rest in (
			("0.04", "0.19", False, "0.01", "0.00"),
			("1.00", "0.20", True, "-0.01", "-0.01"),
		):
			with self.subTest(settles=settles), self.assertRaises(vat_share.BeyondTax) as raised:
				vat_share.tax_of_payment(
					Decimal(amount),
					Decimal(19),
					tax=Decimal("0.19"),
					transferred=Decimal(transferred),
					settles=settles,
				)
			self.assertEqual(
				(raised.exception.amount, raised.exception.rest), (Decimal(carried), Decimal(rest))
			)

	def test_the_app_itself_neither_computes_a_share_nor_imports_erp_germany_or_the_double(self):
		"""The share is computed once, in ERP-Germany; an import of it would also keep Bankbote from running without."""
		for path in APP.rglob("*.py"):
			if "tests" in path.relative_to(APP).parts:
				continue
			tree = ast.parse(path.read_text(encoding="utf-8"))
			imported = {
				name
				for node in ast.walk(tree)
				for name in (
					[alias.name for alias in node.names]
					if isinstance(node, ast.Import)
					else [node.module or ""]
					if isinstance(node, ast.ImportFrom)
					else []
				)
			}
			defined = {node.name for node in ast.walk(tree) if isinstance(node, ast.FunctionDef)}
			with self.subTest(module=str(path.relative_to(APP))):
				self.assertFalse({name for name in imported if name.startswith("erp_germany")})
				self.assertNotIn("bankbote.tests.vat_share", imported)
				self.assertFalse(defined & {"_share", "tax_share", "tax_of_payment", "rounded_cents"})
