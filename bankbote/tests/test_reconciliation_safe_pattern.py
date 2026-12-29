"""The safe subset of patterns the family takes for invoice numbers: what is allowed, what is refused and why."""

import re
from unittest import TestCase

from bankbote.reconciliation.safe_pattern import MAX_LENGTH, PatternError, check

ALLOWED = (
	"a",
	"ab*c",
	"ab+c",
	"ab?c",
	"ab{2}c",
	"ab{2,}c",
	"ab{0,2}c",
	"b*",
	"x*$",
	"^re-|^ar-",
	r"ACC-SINV-\d{4}-\d{5}",
	r"RE \d{2,4}/\d{1,4}",
	r"[\d]",
	"[-a]",
	"[a-]",
	r"[\]]",
	"[^0-9]",
	r"[A-Za-z0-9_\-]",
	r"\D\w\W\s\S.",
	r"\$\.\*\+\?\{\}\[\]\(\)\|\\\^\-\/",
	"a" * MAX_LENGTH,
	"a{50}",
	"a{0,50}b{50}c{50}d{50}e{50}f{50}g{50}h{50}",
)
WRONG = (
	"",
	None,
	1,
	"a" * (MAX_LENGTH + 1),
	"(ab)",
	"a)",
	"*a",
	"a**",
	"a+?",
	"a{2}+",
	"^*",
	"a^",
	"a$b",
	"]",
	"}",
	"a|",
	"|a",
	"^",
	"$",
	"a{0}",
	r"\b",
	r"\1",
	"a\\",
	"[abc",
	"[]",
	"[^]",
	"[a[]",
	"[z-a]",
	r"[a-\d]",
	"a{",
	"a{,3}",
	"a{2",
	"a{2x}",
	"a{51}",
	"a{1,51}",
	"a{3,2}",
	"[a-z]{50}" * 9,
	"a{50}b{50}c{50}d{50}e{50}f{50}g{50}h{50}i{50}",
	"a{50}b{50}c{50}d{50}e{50}|f{50}g{50}h{50}i{50}j{50}",
)


class SafePatternTest(TestCase):
	def test_what_the_subset_allows_is_also_a_regular_expression(self):
		for source in ALLOWED:
			with self.subTest(pattern=source):
				check(source)
				re.compile(source)

	def test_what_is_outside_the_subset_is_refused(self):
		for source in WRONG:
			with self.subTest(pattern=source), self.assertRaises(PatternError):
				check(source)

	def test_a_refusal_says_what_to_do(self):
		with self.assertRaises(PatternError) as raised:
			check("a(b|c)")
		self.assertIn("groups are not supported", str(raised.exception))
		with self.assertRaises(PatternError) as raised:
			check("1$2")
		self.assertIn("\\$", str(raised.exception))
