"""Recognising a brand in the noisy counterparty text of a bank row: the normaliser and the alias matcher, with
invented brands only, and the alias table the app ships."""

import json
import re
from unittest import TestCase

from bankbote.reconciliation import brands, icons

CATEGORIES = frozenset({"retail", "delivery", "payment_service", "fuel", "bank", "software"})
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
		{
			"brand": "datenpunkt",
			"name": "Datenpunkt",
			"category": None,
			"names": ["DP24", "Datenpunkt 24 Bank"],
		},
		{"brand": "einsundeins", "name": "Eins & Eins", "category": None, "names": ["1&1", "1&1 Telekom"]},
		{"brand": "zahlfix", "name": "Zahlfix", "category": "payment_service", "names": ["Zahlfix"]},
		{"brand": "zahlpay", "name": "Zahlpay", "category": "payment_service", "names": ["Zahlpay"]},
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

	def test_keeps_the_name_of_a_payment_service_so_that_it_can_be_a_brand(self):
		self.assertEqual(brands.normalise("PayPal *Paketfix"), ("paypal", "paketfix"))

	def test_drops_the_abbreviation_of_a_marketplace(self):
		self.assertEqual(brands.normalise("EXAMPLE MKTP DE*AB12"), ("example", "de"))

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

	def test_the_merchant_behind_a_payment_service_wins_over_the_service(self):
		self.assertEqual(brands.match("ZAHLFIX *PAKETFIX 4711", aliases()).brand, "paketfix")
		self.assertEqual(brands.match("Paketfix via Zahlfix", aliases()).brand, "paketfix")

	def test_the_service_is_the_brand_when_no_merchant_is_named(self):
		self.assertEqual(brands.match("ZAHLFIX EUROPE SARL", aliases()).brand, "zahlfix")

	def test_a_service_wins_nothing_over_a_longer_merchant_name_either_way(self):
		self.assertEqual(brands.match("Zahlfix Examplemarkt Nord", aliases()).brand, "examplemarkt-nord")

	def test_two_services_without_a_merchant_are_ambiguous(self):
		self.assertIsNone(brands.match("Zahlfix Zahlpay", aliases()))

	def test_two_merchants_behind_a_service_are_still_ambiguous(self):
		self.assertIsNone(brands.match("Zahlfix Paketfix Twin Shop", aliases()))
		self.assertIsNone(brands.match("Zahlfix Paketfix Kaffeeeck", aliases()))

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


class DeclaredTokenTest(TestCase):
	"""A name that an entry declares with digits or an ampersand matches exactly as declared; the digit words of a
	text stay dropped for every other name."""

	def found(self, text: str) -> str | None:
		return getattr(brands.match(text, aliases()), "brand", None)

	def test_the_brand_is_found_in_typical_row_texts(self):
		for text in (
			"DP24",
			"dp24 gmbh",
			"KARTENZAHLUNG DP24 SAGT DANKE 4711",
			"Datenpunkt 24 Bank AG",
			"SEPA-Lastschrift DP24 Musterstadt",
			"1&1 Telekom GmbH",
			"1&1",
			"Mandat 1&1 Internet SE, Montabaur",
		):
			with self.subTest(text=text):
				self.assertIn(self.found(text), {"datenpunkt", "einsundeins"})
		self.assertEqual(self.found("Kartenzahlung DP24 4711"), "datenpunkt")
		self.assertEqual(self.found("1&1 Telekom GmbH"), "einsundeins")

	def test_the_brand_is_not_found_inside_a_longer_word_or_number(self):
		for text in (
			"RE2026DP24001",
			"DP2400",
			"XDP24",
			"DP245",
			"Referenz 0DP24",
			"11&1",
			"1&11",
			"A1&1B",
			"1&1x",
		):
			with self.subTest(text=text):
				self.assertIsNone(self.found(text))

	def test_the_brand_is_not_found_inside_an_iban_a_card_number_or_an_amount(self):
		for text in (
			"DE02 1203 0000 0000 2020 51",
			"DE89370400440532013000",
			"DE02DP2400000000202051",
			"NL91ABNA0417164300",
			"IBAN DE12 5001 0517 0648 4898 90",
			"Betrag 1.126,50 EUR",
			"Rechnung 11 und 1",
			"1 1",
			"11",
			"Nr. 24 DP",
			"Zahlung 24,00",
			"4111 1111 1111 1111",
		):
			with self.subTest(text=text):
				self.assertIsNone(self.found(text))

	def test_the_words_of_a_text_with_digits_are_still_dropped_for_every_other_name(self):
		self.assertEqual(brands.match("Examplemarkt 4711 Filiale 03", aliases()).brand, "examplemarkt")
		self.assertEqual(brands.normalise("DP24 Examplemarkt 4711"), ("examplemarkt",))

	def test_a_declared_name_and_an_ordinary_one_compete_by_length(self):
		self.assertEqual(self.found("1&1 Telekom"), "einsundeins")
		self.assertEqual(self.found("1&1 Examplemarkt Nord"), "examplemarkt-nord")

	def test_the_literal_words_of_a_text(self):
		self.assertEqual(
			brands.literal_words("KARTENZAHLUNG N26 Bank // 1&1 Telekom, Café-24"),
			("kartenzahlung", "n26", "bank", "1&1", "telekom", "cafe", "24"),
		)
		self.assertEqual(brands.literal_words("***"), ())

	def test_the_entry_keeps_both_kinds_of_names_apart(self):
		(alias,) = brands.parse(
			{
				"aliases": [
					{
						"brand": "datenpunkt",
						"name": "Datenpunkt",
						"category": None,
						"names": ["Datenpunkt", "DP24", "Datenpunkt 24 Bank", "dp24"],
					}
				]
			},
			CATEGORIES,
		)
		self.assertEqual(alias.names, (("datenpunkt",), ("datenpunkt", "bank")))
		self.assertEqual(alias.literals, (("dp24",),))
		self.assertEqual(alias.all_names, alias.names + alias.literals)

	def test_a_declared_name_has_at_most_four_words_like_any_other(self):
		with self.assertRaises(ValueError):
			brands.parse(
				{"aliases": [{"brand": "a", "name": "A", "category": None, "names": ["a b c d dp24"]}]},
				CATEGORIES,
			)

	def test_a_pure_number_is_still_no_name(self):
		for name in ("24", "1 1", "2026"):
			with self.subTest(name=name), self.assertRaises(ValueError):
				brands.parse(
					{"aliases": [{"brand": "a", "name": "A", "category": None, "names": [name]}]}, CATEGORIES
				)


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

	def test_the_domain_is_kept_and_may_be_missing(self):
		(alias,) = brands.parse(self.entry(domain="Paketfix.example"), CATEGORIES)
		self.assertEqual(alias.domain, "paketfix.example")
		(alias,) = brands.parse(self.entry(), CATEGORIES)
		self.assertIsNone(alias.domain)
		(alias,) = brands.parse(self.entry(domain=None), CATEGORIES)
		self.assertIsNone(alias.domain)

	def test_refuses_a_domain_that_is_no_host_name(self):
		for domain in (
			"",
			3,
			"https://paketfix.example",
			"paketfix.example/path",
			"paketfix",
			"-a.example",
			"a..example",
			"a b.example",
			"paketfix.example:8080",
			"user@paketfix.example",
			"127.0.0.1",
			"a.1",
			("x" * 64) + ".example",
			"x." * 130 + "example",
		):
			with self.subTest(domain=domain), self.assertRaises(ValueError):
				brands.parse(self.entry(domain=domain), CATEGORIES)

	def test_valid_domains(self):
		for domain in ("a.de", "xn--mller-kva.de", "aws.amazon.com", "scalable.capital", "a-b.co.uk"):
			with self.subTest(domain=domain):
				self.assertEqual(brands.parse(self.entry(domain=domain), CATEGORIES)[0].domain, domain)

	def test_overlaps_name_other_brands_of_the_table(self):
		table = {
			"aliases": [
				{"brand": "paketfix", "name": "Paketfix", "category": None, "names": ["Paketfix"]},
				{
					"brand": "paketfix-cloud",
					"name": "Paketfix Cloud",
					"category": None,
					"names": ["Paketfix Cloud"],
					"overlaps": ["paketfix"],
				},
			]
		}
		self.assertEqual(brands.parse(table, CATEGORIES)[1].overlaps, ("paketfix",))
		self.assertEqual(brands.parse(table, CATEGORIES)[0].overlaps, ())

	def test_refuses_overlaps_that_are_not_brands_of_the_table_or_not_a_list(self):
		for overlaps in (["unknown"], "paketfix", [3], ["paketfix"]):
			with self.subTest(overlaps=overlaps), self.assertRaises(ValueError):
				brands.parse(self.entry(overlaps=overlaps), CATEGORIES)

	def test_the_names_are_kept_as_words(self):
		(alias,) = brands.parse(self.entry(names=["Paket Fix 24", "PAKETFIX"]), CATEGORIES)
		self.assertEqual(alias.names, (("paket", "fix"), ("paketfix",)))


DOMAIN = re.compile(r"^(?=.{1,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,24}$")
# Words that name a kind of business or a legal form and no brand; a name made of one of them alone would match
# every text that contains it.
COMMON_WORDS = frozenset(
	{
		"bank",
		"markt",
		"shop",
		"online",
		"direkt",
		"service",
		"gmbh",
		"deutschland",
		"versicherung",
		"energie",
		"strom",
		"group",
		"media",
		"store",
		"express",
		"paket",
		"post",
		"web",
		"cloud",
		"payments",
		"kasse",
		"tankstelle",
		"drogerie",
		"handels",
	}
)


def shipped() -> tuple[brands.Alias, ...]:
	return icons.brand_table()


class ShippedTableTest(TestCase):
	"""The table in the repository: real brand names as data, a domain each, and no artwork."""

	def test_the_data_file_is_valid(self):
		data = json.loads(brands.DATA_FILE.read_text(encoding="utf-8"))
		self.assertEqual(set(data), {"aliases"})
		self.assertEqual(len(shipped()), len(data["aliases"]))

	def test_the_table_has_a_solid_starting_set(self):
		self.assertGreaterEqual(len(shipped()), 150)
		self.assertLessEqual(len(shipped()), 250)

	def test_every_brand_has_a_domain_with_a_valid_syntax_and_every_domain_is_its_own(self):
		domains = [alias.domain for alias in shipped()]
		for alias in shipped():
			with self.subTest(brand=alias.brand):
				self.assertRegex(alias.domain or "", DOMAIN)
		self.assertEqual(len(domains), len(set(domains)))

	def test_every_brand_has_a_category_the_icons_know(self):
		for alias in shipped():
			with self.subTest(brand=alias.brand):
				self.assertIsNotNone(alias.category)

	def test_no_name_is_a_common_word_or_too_short_to_be_specific(self):
		for alias in shipped():
			for name in alias.all_names:
				with self.subTest(brand=alias.brand, name=name):
					if len(name) == 1:
						self.assertGreaterEqual(len(name[0]), 2 if name in alias.literals else 3)
						self.assertNotIn(name[0], COMMON_WORDS)
					self.assertTrue(any(len(word) > 1 for word in name))

	def test_no_name_loses_a_word_when_it_is_normalised(self):
		"""A name such as "X1 Bank" would turn into "bank"."""
		data = json.loads(brands.DATA_FILE.read_text(encoding="utf-8"))
		terminal = {"sagt", "danke"}
		table = {alias.brand: alias for alias in shipped()}
		for entry in data["aliases"]:
			kept = {word for name in table[entry["brand"]].all_names for word in name}
			for name in entry["names"]:
				with self.subTest(brand=entry["brand"], name=name):
					words = set(brands.literal_words(name)) - terminal
					lost = {word for word in words - kept if not word.isdigit()}
					self.assertEqual(lost, set())

	def test_no_name_of_a_brand_lies_inside_the_name_of_another_unless_declared(self):
		table = shipped()
		for one in table:
			for other in table:
				if one.brand == other.brand or other.brand in one.overlaps or one.brand in other.overlaps:
					continue
				for name in one.all_names:
					for longer in other.all_names:
						with self.subTest(brand=one.brand, other=other.brand, name=name):
							self.assertNotIn(" ".join(name), " ".join(longer))

	def test_a_declared_overlap_names_a_real_pair(self):
		table = {alias.brand: alias for alias in shipped()}
		for alias in table.values():
			for other in alias.overlaps:
				with self.subTest(brand=alias.brand, other=other):
					self.assertTrue(
						any(
							" ".join(name) in " ".join(longer)
							for name in table[other].all_names
							for longer in alias.all_names
						)
						or any(
							" ".join(name) in " ".join(longer)
							for name in alias.all_names
							for longer in table[other].all_names
						)
					)

	def test_the_texts_of_the_terminals_find_their_brands(self):
		table = shipped()
		cases = {
			"KARTENZAHLUNG LIDL SAGT DANKE 1234 FIL 12": "lidl",
			"REWE Markt GmbH//Musterstadt/DE": "rewe",
			"AMZN Mktp DE*AB1CD2EF3": "amazon",
			"AMAZON PAYMENTS EUROPE S.C.A.": "amazon",
			"PayPal Europe S.a.r.l. et Cie S.C.A": "paypal",
			"PAYPAL *LIEFERANDO": "lieferando",
			"Deutsche Bahn Vertrieb GmbH": "bahn",
			"Deutsche Bank AG": "deutschebank",
			"Stadtsparkasse Musterstadt": "sparkasse",
			"Volksbank Musterstadt eG": "volksbank",
			"DM DROGERIE MARKT SAGT DANKE": "dm",
			"Amazon Web Services EMEA SARL": "aws",
			"KARTENZAHLUNG N26 BANK 4711": "n26",
			"N26 Bank GmbH": "n26",
			"CHECK24 Vergleichsportal GmbH": "check24",
			"CHECK24.de 4711": "check24",
			"1&1 Telecom GmbH": "1und1",
			"1&1 Internet SE": "1und1",
			"o2 Germany GmbH & Co. OHG": "telefonica",
			"Telefónica Germany GmbH & Co. OHG": "telefonica",
			"1Password AgileBits": "1password",
			"DIGISTORE24 Inc.": "digistore24",
			"H&M Hennes & Mauritz": "hm",
			"OPENAI *CHATGPT SUBSCR": "openai",
			"ANTHROPIC, PBC": "anthropic",
			"GOOGLE *GSUITE_example": "google",
			"GOOGLE *CLOUD_0123AB": "google",
			"GOOGLE *ADS1234567890": "google",
			"PROTONMAIL": "proton",
			"DROPBOX*ABC123XYZ": "dropbox",
			"SHOPIFY * 123456789": "shopify",
			"GODADDY.COM DNH *4711": "godaddy",
		}
		for text, brand in cases.items():
			with self.subTest(text=text):
				self.assertEqual(getattr(brands.match(text, table), "brand", None), brand)

	def test_ordinary_texts_find_no_brand(self):
		table = shipped()
		for text in (
			"Miete Büro Januar",
			"Rechnung 2027-0003 Beratung",
			"Max Mustermann",
			"Gehalt Dezember",
			"Finanzamt Musterstadt Umsatzsteuer",
			"Stadtwerke Musterstadt",
			"RE2026N26001 Beratung",
			"DE02 1203 0000 0000 2020 51",
			"DE89370400440532013000 Miete",
			"Rechnung 11 und 1 Check 24 Stunden",
			"Zahlung 1.226,50 EUR",
		):
			with self.subTest(text=text):
				self.assertIsNone(brands.match(text, table))

	def test_a_public_authority_is_no_brand(self):
		words = {word for alias in shipped() for name in alias.names for word in name}
		for word in ("finanzamt", "zollamt", "hauptzollamt", "amtsgericht", "stadtkasse"):
			self.assertNotIn(word, words)
