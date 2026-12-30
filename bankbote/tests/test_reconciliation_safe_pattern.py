"""The safe subset of patterns the family takes for invoice numbers and its matcher: the shared cases of the subset,
what a refusal says to write instead, the numbers found in a text, ignoring case, and that no pattern takes long."""

import json
import time
from pathlib import Path
from unittest import TestCase

from bankbote.reconciliation import safe_pattern
from bankbote.reconciliation.safe_pattern import (
	MAX_SEARCHED,
	MAX_TEXT_LENGTH,
	PatternError,
	check,
	compile_pattern,
)

CASES = json.loads(Path(__file__).with_name("safe_pattern_cases.json").read_text(encoding="utf-8"))


class SharedCasesTest(TestCase):
	"""The cases Automatisierungsbote runs too, so that the two readers of a pattern cannot drift apart."""

	def test_what_the_subset_allows(self):
		for source in CASES["allowed"]:
			with self.subTest(pattern=source):
				check(source)

	def test_what_the_subset_refuses(self):
		for source in CASES["refused"]:
			with self.subTest(pattern=source), self.assertRaises(PatternError):
				check(source)

	def test_the_code_of_each_refusal(self):
		self.assertEqual([source for source, _code in CASES["refusal_codes"]], CASES["refused"])
		for source, code in CASES["refusal_codes"]:
			with self.subTest(pattern=source), self.assertRaises(PatternError) as raised:
				check(source)
			self.assertEqual(raised.exception.code, code)
		self.assertEqual(
			sorted({code for _source, code in CASES["refusal_codes"]}), sorted(safe_pattern.MESSAGES)
		)

	def test_where_a_pattern_is_found_ignoring_case(self):
		for source, text, expected in CASES["search"]:
			with self.subTest(pattern=source, text=text):
				self.assertIs(compile_pattern(source).search(text), expected)

	def test_the_numbers_a_pattern_finds_in_a_text(self):
		for source, text, expected in CASES["numbers"]:
			with self.subTest(pattern=source, text=text):
				self.assertEqual(compile_pattern(source).numbers(text), expected)


class RefusalTest(TestCase):
	def test_a_refusal_says_what_to_write_instead(self):
		for source, said in (
			("(RE|AR)-\\d+", "RE-\\d+|AR-\\d+"),
			("(?i)re-\\d+", "the match ignores case"),
			("RE(?=-)", "look-arounds"),
			("RE(?<!x)", "look-arounds"),
			("\\bRE\\d+", "stands on its own"),
			("1$2", "\\$"),
			("a)", "\\)"),
		):
			with self.subTest(pattern=source), self.assertRaises(PatternError) as raised:
				check(source)
			self.assertIn(said, str(raised.exception))

	def test_a_refusal_carries_its_parameters_for_the_words_of_an_app(self):
		with self.assertRaises(PatternError) as raised:
			check("a{3,2}")
		self.assertEqual(
			(raised.exception.code, raised.exception.params),
			("pattern_repetition_backwards", {"minimum": "3", "maximum": "2"}),
		)
		self.assertEqual(str(raised.exception), "the repetition {3,2} runs backwards")


class NumbersTest(TestCase):
	def test_numbers_standing_on_their_own_ignoring_case(self):
		pattern = compile_pattern(r"RE-\d{4}")
		self.assertEqual(
			pattern.numbers("Zahlung re-2027 und RE-2028, nicht XRE-2029 oder RE-20301"),
			["re-2027", "RE-2028"],
		)
		self.assertEqual(
			compile_pattern(r"RE \d{2,4}/\d{1,4}").numbers("RE 12/7 RE 1234/26"), ["RE 12/7", "RE 1234/26"]
		)

	def test_the_longest_number_at_each_place(self):
		self.assertEqual(compile_pattern(r"\d+").numbers("12 345-6"), ["12", "345", "6"])
		self.assertEqual(compile_pattern(r"AB-\d+|AB").numbers("AB-12 AB"), ["AB-12", "AB"])

	def test_anchors_and_texts_too_long(self):
		self.assertEqual(compile_pattern(r"^RE-\d+").numbers("RE-1 RE-2"), ["RE-1"])
		self.assertEqual(compile_pattern(r"RE-\d+$").numbers("RE-1 RE-2"), ["RE-2"])
		self.assertIsNone(compile_pattern("a").numbers("a " * MAX_SEARCHED))
		self.assertEqual(compile_pattern("a").numbers("a" + " " * MAX_SEARCHED + "a"), ["a", "a"])
		self.assertIsNone(compile_pattern("a").search("a" * (MAX_TEXT_LENGTH + 1)))

	def test_a_number_is_matched_completely(self):
		pattern = compile_pattern(r"ACC-SINV-\d{4}-\d{5}")
		self.assertTrue(pattern.fullmatch("acc-sinv-2027-00001"))
		self.assertFalse(pattern.fullmatch("ACC-SINV-2027-000012"))
		self.assertFalse(pattern.fullmatch("X" * (safe_pattern.MAX_NUMBER + 1)))
		self.assertTrue(compile_pattern("x*").fullmatch(""))
		self.assertEqual(compile_pattern("x*").numbers("y"), [])


class TimeTest(TestCase):
	def test_no_pattern_backtracks(self):
		"""Python's own engine takes longer than twenty seconds for the first of these; the matcher stays linear."""
		for source, text in (
			(r"\d*\d*\d*\d*\d*\d*x", "1" * 140),
			(r"\d*\d*\d*\d*\d*\d*x", "1" * 140 + " " + "1" * 140),
			("a*a*a*a*a*a*b", "a" * 5000),
		):
			with self.subTest(pattern=source):
				pattern = compile_pattern(source)
				started = time.monotonic()
				pattern.numbers(text)
				pattern.fullmatch(text)
				pattern.search(text)
				self.assertLess(time.monotonic() - started, 2.0)
		self.assertEqual(safe_pattern.MAX_NUMBER, 100)

	def test_a_pattern_written_to_the_limits_is_bounded(self):
		"""Each place of the text keeps every way through the pattern alive: the steps run out and the text is not
		searched, instead of the reader taking minutes."""
		pattern = compile_pattern("[a ]{0,50}" * 7 + "[a ]{0,49}x")
		for length in (1_000, MAX_SEARCHED, 10_000):
			with self.subTest(length=length):
				started = time.monotonic()
				self.assertIsNone(pattern.numbers(("a " * length)[:length]))
				self.assertLess(time.monotonic() - started, 10.0)
