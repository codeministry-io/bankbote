"""Amounts of the reconciliation, without a bench: exact decimals from what Frappe delivers."""

from decimal import Decimal
from unittest import TestCase

from bankbote.reconciliation import money
from bankbote.reconciliation.money import AmountError


class ToDecimalTest(TestCase):
	def test_a_float_becomes_its_shortest_decimal_representation(self):
		self.assertEqual(money.to_decimal(0.1), Decimal("0.1"))
		self.assertEqual(money.to_decimal(1190.0), Decimal("1190.0"))
		self.assertEqual(money.to_decimal(0.1 + 0.2), Decimal("0.30000000000000004"))

	def test_an_int_a_string_and_a_decimal_stay_exact(self):
		self.assertEqual(money.to_decimal(7), Decimal(7))
		self.assertEqual(money.to_decimal(" 952.00 "), Decimal("952.00"))
		self.assertEqual(money.to_decimal(Decimal("3.79")), Decimal("3.79"))

	def test_negative_zero_is_zero(self):
		self.assertEqual(str(money.to_decimal(-0.0)), "0.0")
		self.assertEqual(str(money.to_decimal(Decimal("-0.00"))), "0.00")

	def test_refuses_what_is_not_an_amount(self):
		for value in (None, True, False, "", "abc", "1,5", float("nan"), float("inf"), "NaN", [1]):
			with self.subTest(value=value), self.assertRaises(AmountError):
				money.to_decimal(value)


class CompareAndSumTest(TestCase):
	def test_compares_exactly(self):
		self.assertTrue(money.equal(1190.0, Decimal("1190.00")))
		self.assertTrue(money.equal("0.1", 0.1))
		self.assertFalse(money.equal(0.1 + 0.2, 0.3))
		self.assertFalse(money.equal(595.0, 595.01))

	def test_sums_without_rounding(self):
		self.assertEqual(money.total([0.1, 0.2, "0.3"]), Decimal("0.6"))
		self.assertEqual(money.total([]), Decimal(0))


class TextTest(TestCase):
	def test_has_at_least_two_decimal_places_and_never_rounds(self):
		self.assertEqual(money.text(1190.0), "1190.00")
		self.assertEqual(money.text(7), "7.00")
		self.assertEqual(money.text("3.7"), "3.70")
		self.assertEqual(money.text("0.125"), "0.125")
		self.assertEqual(money.text(-0.0), "0.00")
		self.assertEqual(money.text(1e-7), "0.0000001")

	def test_writes_large_amounts_without_an_exponent(self):
		self.assertEqual(money.text(1e30), "1000000000000000000000000000000.00")
