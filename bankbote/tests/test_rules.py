"""The rules of a delivered statement, without a bench."""

from unittest import TestCase

from bankbote import rules
from bankbote.rules import Refused


class YearAndNumberTest(TestCase):
	def test_an_empty_year_or_number_is_unknown(self):
		for value in (None, "", "  ", 0):
			with self.subTest(value=value):
				self.assertEqual(rules.statement_year(value), 0)
				self.assertEqual(rules.statement_number(value), 0)

	def test_reads_whole_numbers_also_with_leading_zeros(self):
		self.assertEqual(rules.statement_year("2026"), 2026)
		self.assertEqual(rules.statement_year(2026), 2026)
		self.assertEqual(rules.statement_number("010"), 10)
		self.assertEqual(rules.statement_number(" 7 "), 7)
		self.assertEqual(rules.statement_number(999999999), 999999999)
		self.assertEqual(rules.statement_number("1"), 1)

	def test_refuses_what_is_no_year(self):
		for value in (
			"999",
			"0",
			"0000",
			"10000",
			"-2026",
			"+2026",
			"2026.0",
			"20 26",
			"zwanzig",
			2026.0,
			True,
			-1,
			["2026"],
		):
			with self.subTest(value=value), self.assertRaises(Refused) as refused:
				rules.statement_year(value)
			self.assertEqual(refused.exception.message, rules.YEAR_INVALID)

	def test_refuses_what_is_no_number(self):
		for value in ("0", "1000000000", "-1", "1e3", "x", 1.5, False, 1_000_000_000):
			with self.subTest(value=value), self.assertRaises(Refused) as refused:
				rules.statement_number(value)
			self.assertEqual(refused.exception.message, rules.NUMBER_INVALID)


class FileNameTest(TestCase):
	def test_keeps_a_plain_name(self):
		self.assertEqual(rules.file_name("2026-010.pdf"), "2026-010.pdf")
		self.assertEqual(rules.file_name("Kontoauszug März.pdf"), "Kontoauszug März.pdf")

	def test_refuses_a_missing_name(self):
		for value in (None, "", "   "):
			with self.subTest(value=value), self.assertRaises(Refused) as refused:
				rules.file_name(value)
			self.assertEqual(refused.exception.message, rules.FILE_NAME_MISSING)

	def test_refuses_a_path_and_control_characters(self):
		for value in (
			"2026/2026-010.pdf",
			"..\\2026-010.pdf",
			"/etc/passwd",
			".",
			"..",
			"a\x00.pdf",
			"a\n.pdf",
		):
			with self.subTest(value=value), self.assertRaises(Refused) as refused:
				rules.file_name(value)
			self.assertEqual(refused.exception.message, rules.FILE_NAME_INVALID)

	def test_refuses_a_name_longer_than_a_data_field(self):
		self.assertEqual(rules.file_name("a" * 136 + ".pdf"), "a" * 136 + ".pdf")
		with self.assertRaises(Refused) as refused:
			rules.file_name("a" * 137 + ".pdf")
		self.assertEqual(refused.exception.message, rules.FILE_NAME_TOO_LONG)


class SourcePathTest(TestCase):
	def test_an_empty_path_is_unknown(self):
		for value in (None, "", "  "):
			with self.subTest(value=value):
				self.assertEqual(rules.source_path(value), "")

	def test_keeps_a_relative_path(self):
		self.assertEqual(rules.source_path("2026/2026-010.pdf"), "2026/2026-010.pdf")
		self.assertEqual(rules.source_path("2026-010.pdf"), "2026-010.pdf")

	def test_refuses_an_absolute_path_a_way_up_and_control_characters(self):
		for value in (
			"/2026/a.pdf",
			"\\2026\\a.pdf",
			"2026/../a.pdf",
			"..\\a.pdf",
			"2026//a.pdf",
			"2026/",
			"a\x1f",
		):
			with self.subTest(value=value), self.assertRaises(Refused) as refused:
				rules.source_path(value)
			self.assertEqual(refused.exception.message, rules.SOURCE_PATH_INVALID)

	def test_refuses_a_path_longer_than_a_data_field(self):
		with self.assertRaises(Refused) as refused:
			rules.source_path("2026/" + "a" * 136)
		self.assertEqual(refused.exception.message, rules.SOURCE_PATH_TOO_LONG)


class ContentTest(TestCase):
	def test_refuses_a_missing_and_an_empty_file(self):
		with self.assertRaises(Refused) as missing:
			rules.content(None)
		self.assertEqual(missing.exception.message, rules.FILE_MISSING)
		with self.assertRaises(Refused) as empty:
			rules.content(b"")
		self.assertEqual(empty.exception.message, rules.FILE_EMPTY)
		self.assertEqual(rules.content(b"%PDF"), b"%PDF")

	def test_hashes_the_content_in_lower_case_hex(self):
		self.assertEqual(
			rules.sha256(b"abc"), "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
		)


class TitleTest(TestCase):
	def test_names_the_account_with_year_and_number(self):
		self.assertEqual(
			rules.title("Girokonto - Testbank", 2026, 10, "2026-010.pdf"), "Girokonto - Testbank 2026/10"
		)

	def test_year_and_number_may_repeat_and_follow_no_sequence(self):
		"""They are what the source says; the identity of a statement is its account and its content."""
		self.assertEqual(rules.statement_number("7"), rules.statement_number("007"))
		self.assertEqual(rules.statement_number("3"), 3)
		self.assertEqual(rules.statement_number("1"), 1)

	def test_names_the_file_when_year_or_number_is_unknown(self):
		self.assertEqual(rules.title("Girokonto - Testbank", 2026, 0, "a.pdf"), "Girokonto - Testbank a.pdf")
		self.assertEqual(rules.title("Girokonto - Testbank", 0, 10, "a.pdf"), "Girokonto - Testbank a.pdf")

	def test_fits_a_data_field(self):
		self.assertEqual(len(rules.title("K" * 139, 2026, 10, "a.pdf")), rules.DATA_LENGTH)


class MessagesTest(TestCase):
	def test_no_message_carries_a_placeholder_for_a_value(self):
		"""A message names the cause; a value from the request could be a path, a name or an IBAN."""
		for message in rules.MESSAGES:
			with self.subTest(message=message):
				self.assertNotIn("{", message)
