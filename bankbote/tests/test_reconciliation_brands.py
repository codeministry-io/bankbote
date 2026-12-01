"""Recognising a brand in the noisy counterparty text of a bank row: the normaliser and the alias matcher, with
invented brands only, and the alias table the app ships, which is empty."""

import json
from unittest import TestCase

from bankbote.reconciliation import brands

CATEGORIES = frozenset({"retail", "delivery"})
TABLE = {
	"aliases": [
		{
			"brand": "examplemarkt",
			"name": "Examplemarkt",
			"category": "retail",
			"names": ["Examplemarkt", "Example Markt"],
		},
		{
			"brand": "examplemarkt-nord",
			"name": "Examplemarkt Nord",
			"category": "retail",
			"names": ["Examplemarkt Nord"],
		},
		{"brand": "paketfix", "name": "Paketfix", "category": "delivery", "names": ["Paketfix"]},
		{"brand": "kaffeeeck", "name": "Kaffeeeck", "category": None, "names": ["Kaffeeeck", "Cafe Eck"]},
		{"brand": "twinone", "name": "Twin One", "category": None, "names": ["Twin Shop"]},
		{"brand": "twintwo", "name": "Twin Two", "category": None, "names": ["Twin Shop"]},
	]
}


def aliases() -> tuple[brands.Alias, ...]:
	return brands.parse(TABLE, CATEGORIES)


class NormaliseTest(TestCase):
	def test_folds_case_umlauts_and_accents(self):
		self.assertEqual(brands.normalise("Café ÜBER Straße"), ("cafe", "ueber", "strasse"))

	def test_drops_digits_store_numbers_and_punctuation(self):
		self.assertEqual(
			brands.normalise("EXAMPLEMARKT 1234 // FIL. 07, Musterstadt"), ("examplemarkt", "musterstadt")
		)

	def test_drops_the_noise_of_payment_terminals(self):
		self.assertEqual(
			brands.normalise("KARTENZAHLUNG Examplemarkt SAGT DANKE POS TERMINAL 12"), ("examplemarkt",)
		)

	def test_drops_the_prefix_of_a_payment_service(self):
		self.assertEqual(brands.normalise("PayPal *Paketfix"), ("paketfix",))

	def test_text_without_a_word_is_empty(self):
		self.assertEqual(brands.normalise("  12 / 34 *** "), ())
		self.assertEqual(brands.normalise(""), ())

	def test_fold_words_keeps_the_noise(self):
		self.assertEqual(brands.fold_words("Kartenzahlung Café 12"), ("kartenzahlung", "cafe", "12"))


class MatchTest(TestCase):
	def test_a_noisy_text_gives_the_brand(self):
		found = brands.match("KARTENZAHLUNG EXAMPLEMARKT 4711 FIL 03 SAGT DANKE", aliases())
		self.assertEqual(
			(found.brand, found.name, found.category), ("examplemarkt", "Examplemarkt", "retail")
		)

	def test_every_name_of_a_brand_counts(self):
		self.assertEqual(brands.match("Cafe Eck Musterstadt", aliases()).brand, "kaffeeeck")
		self.assertEqual(brands.match("Café ECK", aliases()).brand, "kaffeeeck")

	def test_a_brand_without_category_has_none(self):
		self.assertIsNone(brands.match("Kaffeeeck", aliases()).category)

	def test_the_longest_name_wins(self):
		self.assertEqual(brands.match("Examplemarkt Nord Filiale", aliases()).brand, "examplemarkt-nord")
		self.assertEqual(brands.match("Examplemarkt Sued", aliases()).brand, "examplemarkt")

	def test_words_must_follow_each_other(self):
		self.assertIsNone(brands.match("Example Kaufhaus Markt", aliases()))

	def test_a_part_of_a_word_is_no_match(self):
		self.assertIsNone(brands.match("Examplemarktplatz", aliases()))
		self.assertIsNone(brands.match("Paketfixer GmbH", aliases()))

	def test_two_brands_with_the_same_name_are_ambiguous_and_match_nothing(self):
		self.assertIsNone(brands.match("Twin Shop", aliases()))

	def test_no_text_no_table_no_match(self):
		self.assertIsNone(brands.match("", aliases()))
		self.assertIsNone(brands.match("12 34", aliases()))
		self.assertIsNone(brands.match("Examplemarkt", ()))

	def test_the_first_of_the_same_brand_is_not_ambiguous(self):
		table = brands.parse(
			{
				"aliases": [
					{
						"brand": "paketfix",
						"name": "Paketfix",
						"category": None,
						"names": ["Paketfix", "Paket Fix", "Paketfix"],
					}
				]
			},
			CATEGORIES,
		)
		self.assertEqual(brands.match("Paketfix", table).brand, "paketfix")


class ParseTest(TestCase):
	def entry(self, **values) -> dict:
		return {
			"aliases": [
				{"brand": "paketfix", "name": "Paketfix", "category": None, "names": ["Paketfix"]} | values
			]
		}

	def test_an_empty_table_is_valid(self):
		self.assertEqual(brands.parse({"aliases": []}, CATEGORIES), ())

	def test_refuses_what_is_not_a_table(self):
		for value in ({}, {"aliases": "x"}, {"aliases": ["x"]}, {"aliases": [], "more": 1}, []):
			with self.subTest(value=value), self.assertRaises(ValueError):
				brands.parse(value, CATEGORIES)

	def test_refuses_an_entry_with_other_keys_or_wrong_types(self):
		for values in (
			{"extra": 1},
			{"brand": 3},
			{"name": ""},
			{"names": "Paketfix"},
			{"names": []},
			{"names": [3]},
		):
			with self.subTest(values=values), self.assertRaises(ValueError):
				brands.parse(self.entry(**values), CATEGORIES)
		with self.assertRaises(ValueError):
			brands.parse({"aliases": [{"brand": "paketfix"}]}, CATEGORIES)

	def test_refuses_a_brand_key_that_is_not_a_slug_or_is_twice_in_the_table(self):
		for key in ("Paketfix", "paket fix", "", "-x"):
			with self.subTest(key=key), self.assertRaises(ValueError):
				brands.parse(self.entry(brand=key), CATEGORIES)
		both = self.entry()["aliases"] * 2
		with self.assertRaises(ValueError):
			brands.parse({"aliases": both}, CATEGORIES)

	def test_refuses_an_unknown_category(self):
		with self.assertRaises(ValueError):
			brands.parse(self.entry(category="spaceships"), CATEGORIES)

	def test_refuses_a_name_without_words_or_with_more_than_four(self):
		for name in ("1234", "***", "one two three four five"):
			with self.subTest(name=name), self.assertRaises(ValueError):
				brands.parse(self.entry(names=[name]), CATEGORIES)

	def test_the_names_are_kept_as_words(self):
		(alias,) = brands.parse(self.entry(names=["Paket Fix 24", "PAKETFIX"]), CATEGORIES)
		self.assertEqual(alias.names, (("paket", "fix"), ("paketfix",)))


class ShippedTableTest(TestCase):
	"""The table in the repository ships empty: filling it is a decision of the maintainer."""

	def test_the_data_file_is_valid_and_empty(self):
		data = json.loads(brands.DATA_FILE.read_text(encoding="utf-8"))
		self.assertEqual(data, {"aliases": []})
		self.assertEqual(brands.load(CATEGORIES), ())
