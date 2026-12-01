"""The icon of a bank row, of a candidate's party and of an own bank account: the shape of the reference, the
order of the chain (first hit wins), the categories and the lookups, without a bench and with invented data."""

import dataclasses
import re
from pathlib import Path
from unittest import TestCase

from bankbote.reconciliation import brands, icons
from bankbote.reconciliation.facts import UNKNOWN
from bankbote.tests import reconciliation_data as data

DESK_SYMBOLS = Path(__file__).with_name("desk_symbols.txt")
EXPECTED_COLOURS = ["red", "orange", "pink"]
LOGO = "/files/logo-example-customer.png"
CACHED = "/private/files/bankbote-logo-examplemarkt.example.png"
SUPPLIER_CACHED = "/private/files/bankbote-logo-lieferant.example.png"
OWN_LOGO = "/files/own-company.png"
ALIASES = brands.parse(
	{
		"aliases": [
			{
				"brand": "examplemarkt",
				"name": "Examplemarkt",
				"category": "retail",
				"names": ["Examplemarkt"],
				"domain": "examplemarkt.example",
			},
			{"brand": "kaffeeeck", "name": "Kaffeeeck", "category": None, "names": ["Kaffeeeck"]},
		]
	},
	frozenset(icons.CATEGORIES) | frozenset(icons.BRAND_CATEGORIES),
)


def lookups(**values) -> icons.Lookups:
	defaults = {
		"party_images": {("Customer", "10001"): LOGO},
		"own_ibans": frozenset({data.GIRO_IBAN, data.SAVINGS_IBAN}),
		"aliases": ALIASES,
		"company_logo": OWN_LOGO,
	}
	return icons.Lookups(**(defaults | values))


def resolve(row, *, account=data.GIRO, service_fee=False, **values) -> dict:
	return icons.row_icon(row, account, lookups(**values), service_fee=service_fee)


class ShapeTest(TestCase):
	def test_the_keys_of_a_reference(self):
		self.assertEqual(
			tuple(f.name for f in dataclasses.fields(icons.IconView)),
			("kind", "url", "name", "text", "color"),
		)

	def test_every_kind_has_all_keys(self):
		for value in (
			icons.image_icon("/files/a.png", "Example"),
			icons.glyph_icon("landmark", "Example"),
			icons.initials_icon("Example"),
		):
			with self.subTest(kind=value["kind"]):
				self.assertEqual(tuple(value), icons.KEYS)

	def test_an_image_keeps_the_initials_for_a_broken_file(self):
		self.assertEqual(
			icons.image_icon("/files/a.png", "Example Customer"),
			{
				"kind": "image",
				"url": "/files/a.png",
				"name": "",
				"text": "EC",
				"color": icons.colour_key("Example Customer"),
			},
		)

	def test_an_icon_names_the_symbol_of_the_desk(self):
		value = icons.glyph_icon("landmark", "")
		self.assertEqual(
			(value["kind"], value["name"], value["url"], value["text"]), ("icon", "landmark", "", "")
		)

	def test_initials_have_no_url_and_no_icon_name(self):
		value = icons.initials_icon("Example Customer")
		self.assertEqual(
			(value["kind"], value["url"], value["name"], value["text"]), ("initials", "", "", "EC")
		)


class ColourAndInitialsTest(TestCase):
	def test_a_colour_key_is_one_of_the_palette_and_stable(self):
		for text in ("Example Customer", "Example Supplier", "x", "ÄÖÜ"):
			with self.subTest(text=text):
				self.assertIn(icons.colour_key(text), icons.PALETTE)
				self.assertEqual(icons.colour_key(text), icons.colour_key(text))

	def test_the_colour_ignores_case_and_surrounding_space(self):
		self.assertEqual(icons.colour_key(" EXAMPLE customer "), icons.colour_key("example Customer"))

	def test_the_colour_is_no_secret_so_no_cryptographic_hash_is_involved(self):
		source = Path(icons.__file__).read_text(encoding="utf-8")
		self.assertNotIn("hashlib", source)
		self.assertNotIn("md5", source.lower())

	def test_the_colours_of_known_names_never_change(self):
		"""A name keeps its colour from one release to the next."""
		self.assertEqual(
			[icons.colour_key(name) for name in ("Example Customer", "Example Supplier", "landmark")],
			EXPECTED_COLOURS,
		)

	def test_the_palette_is_used_widely(self):
		used = {icons.colour_key(f"Name {number}") for number in range(200)}
		self.assertEqual(used, set(icons.PALETTE))

	def test_initials_are_the_first_letters_of_the_first_two_words(self):
		cases = {
			"Example Customer": "EC",
			"example": "E",
			"Example Customer GmbH Nord": "EC",
			"  über-uns  Süd ": "ÜU",
			"A & B": "AB",
			"1234": "1",
			"": "",
			"***": "",
		}
		for text, expected in cases.items():
			with self.subTest(text=text):
				self.assertEqual(icons.initials(text), expected)


class SafeUrlTest(TestCase):
	def test_only_files_of_the_site_are_images(self):
		self.assertEqual(icons.site_file("/files/a.png"), "/files/a.png")
		self.assertEqual(icons.site_file("/private/files/a b.png"), "/private/files/a b.png")

	def test_nothing_else_is_an_image(self):
		for value in (
			"https://example.com/a.png",
			"//example.com/a.png",
			"javascript:alert(1)",
			"/assets/a.png",
			"/files/../private/files/a.png",
			"",
			None,
		):
			with self.subTest(value=value):
				self.assertEqual(icons.site_file(value), "")


class CategoryTest(TestCase):
	def test_every_category_icon_exists_in_the_desk(self):
		symbols = {
			line
			for line in DESK_SYMBOLS.read_text(encoding="utf-8").splitlines()
			if line and not line.startswith("#")
		}
		for category, name in {**icons.CATEGORIES, **icons.BRAND_CATEGORIES}.items():
			with self.subTest(category=category):
				self.assertIn(f"icon-{name}", symbols)
		self.assertIn(f"icon-{icons.BANK_ICON}", symbols)
		self.assertIn(f"icon-{icons.UNKNOWN_ICON}", symbols)

	def test_the_categories_of_the_first_layer(self):
		self.assertEqual(
			set(icons.CATEGORIES),
			{
				"transfer",
				"fee",
				"interest",
				"payroll",
				"tax",
				"card",
				"debit_return",
				"payment_service",
				"authority",
			},
		)

	def test_a_transfer_to_an_own_account_is_by_its_iban_in_any_spelling(self):
		for iban in (data.SAVINGS_IBAN, "de87 1234 5678 0000 0000 02"):
			with self.subTest(iban=iban):
				self.assertEqual(
					icons.category_of(
						data.row(counterparty_iban=iban), data.GIRO, lookups(), service_fee=False
					),
					"transfer",
				)

	def test_the_fee_of_a_payment_service(self):
		row = data.row(transaction_type="T0006-fee", counterparty_iban=UNKNOWN)
		self.assertEqual(icons.category_of(row, data.SERVICE, lookups(), service_fee=True), "fee")

	def test_the_purpose_code_names_payroll_tax_and_interest(self):
		for code, category in (
			("SALA", "payroll"),
			("TAXS", "tax"),
			("INTE", "interest"),
			(" sala ", "payroll"),
		):
			with self.subTest(code=code):
				row = data.row(fields=(("bankbote_purpose_code", code),))
				self.assertEqual(icons.category_of(row, data.GIRO, lookups(), service_fee=False), category)

	def test_the_words_of_the_kind_of_a_transaction(self):
		cases = {
			"Kartenzahlung": "card",
			"girocard payment": "card",
			"Rücklastschrift": "debit_return",
			"Return debit": "debit_return",
			"Entgelt": "fee",
			"Gebühren": "fee",
			"Account fees": "fee",
			"Zinsen": "interest",
			"Interest": "interest",
		}
		for kind, category in cases.items():
			with self.subTest(kind=kind):
				row = data.row(transaction_type=kind)
				self.assertEqual(icons.category_of(row, data.GIRO, lookups(), service_fee=False), category)

	def test_a_return_debit_is_not_a_card_payment(self):
		row = data.row(transaction_type="Rücklastschrift Kartenzahlung")
		self.assertEqual(icons.category_of(row, data.GIRO, lookups(), service_fee=False), "debit_return")

	def test_a_row_at_a_payment_service_without_a_kind_is_a_payment_service(self):
		self.assertEqual(
			icons.category_of(
				data.row(bank_account=data.SERVICE.name, counterparty_iban=UNKNOWN),
				data.SERVICE,
				lookups(),
				service_fee=False,
			),
			"payment_service",
		)

	def test_an_ordinary_row_has_no_category(self):
		self.assertIsNone(icons.category_of(data.row(), data.GIRO, lookups(), service_fee=False))
		self.assertIsNone(icons.category_of(data.unknown_row(), None, lookups(), service_fee=False))

	def test_the_first_signal_wins(self):
		row = data.row(
			counterparty_iban=data.SAVINGS_IBAN,
			transaction_type="Entgelt",
			fields=(("bankbote_purpose_code", "SALA"),),
		)
		self.assertEqual(icons.category_of(row, data.GIRO, lookups(), service_fee=False), "transfer")
		row = data.row(transaction_type="Entgelt", fields=(("bankbote_purpose_code", "SALA"),))
		self.assertEqual(icons.category_of(row, data.GIRO, lookups(), service_fee=False), "payroll")


class GermanTransactionCodeTest(TestCase):
	"""The business transaction codes (GVC) of the banking industry's list, Anhang 1 to Anlage 3 of the DFÜ-Abkommen."""

	def category(self, code, **values):
		row = data.row(fields=(("bankbote_transaction_code", code),), **values)
		return icons.category_of(row, data.GIRO, lookups(), service_fee=False)

	def test_the_codes_of_the_kinds_the_icons_know(self):
		cases = {
			"153": "payroll",
			"157": "payroll",
			"819": "payroll",
			"806": "fee",
			"807": "fee",
			"808": "fee",
			"809": "fee",
			"810": "fee",
			"811": "fee",
			"812": "interest",
			"814": "interest",
			"815": "interest",
			"817": "interest",
			"108": "debit_return",
			"109": "debit_return",
			"006": "card",
			"106": "card",
			"107": "card",
			"182": "card",
			"156": "tax",
			"837": "tax",
		}
		for code, category in cases.items():
			with self.subTest(code=code):
				self.assertEqual(self.category(code), category)

	def test_every_code_names_a_category_of_the_icons(self):
		self.assertLessEqual(set(icons.TRANSACTION_CODES.values()), set(icons.CATEGORIES))
		for code in icons.TRANSACTION_CODES:
			self.assertRegex(code, r"^\d{3}$")

	def test_surrounding_space_does_not_matter(self):
		self.assertEqual(self.category(" 153 "), "payroll")

	def test_the_ordinary_codes_say_nothing(self):
		for code in ("116", "166", "105", "177", "117", "152", "805", "999"):
			with self.subTest(code=code):
				self.assertIsNone(self.category(code))

	def test_what_is_no_three_digit_code_says_nothing(self):
		for code in ("", "53", "1530", "T0006", "15a", "NTRF+153", UNKNOWN):
			with self.subTest(code=code):
				self.assertIsNone(self.category(code))

	def test_the_purpose_code_beats_the_transaction_code(self):
		row = data.row(fields=(("bankbote_purpose_code", "TAXS"), ("bankbote_transaction_code", "153")))
		self.assertEqual(icons.category_of(row, data.GIRO, lookups(), service_fee=False), "tax")

	def test_the_transaction_code_beats_the_words_of_the_bank(self):
		row = data.row(transaction_type="Zinsen", fields=(("bankbote_transaction_code", "153"),))
		self.assertEqual(icons.category_of(row, data.GIRO, lookups(), service_fee=False), "payroll")

	def test_a_transfer_between_own_accounts_stays_a_transfer(self):
		row = data.row(counterparty_iban=data.SAVINGS_IBAN, fields=(("bankbote_transaction_code", "153"),))
		self.assertEqual(icons.category_of(row, data.GIRO, lookups(), service_fee=False), "transfer")


class AuthorityTest(TestCase):
	def category(self, name, **values):
		return icons.category_of(
			data.row(counterparty_name=name, **values), data.GIRO, lookups(), service_fee=False
		)

	def test_a_public_authority_by_its_name_gets_a_category_and_never_a_brand(self):
		for name in (
			"Finanzamt Musterstadt",
			"HAUPTZOLLAMT MUSTERSTADT",
			"Stadtkasse Musterstadt",
			"Amtsgericht",
		):
			with self.subTest(name=name):
				self.assertEqual(self.category(name), "authority")
				value = resolve(data.row(counterparty_name=name))
				self.assertEqual((value["kind"], value["name"]), ("icon", "landmark"))

	def test_the_name_of_a_company_is_no_authority(self):
		self.assertIsNone(self.category("Finanzamtfreund GmbH"))
		self.assertIsNone(self.category("Examplemarkt"))

	def test_a_code_decides_before_the_name(self):
		self.assertEqual(
			self.category("Finanzamt Musterstadt", fields=(("bankbote_purpose_code", "SALA"),)), "payroll"
		)


class LogoChainTest(TestCase):
	"""The logo the provider job cached sits after the images of the operator and before the category icon."""

	MARKT = "Examplemarkt Filiale 3"

	def test_a_brand_with_a_cached_logo_shows_the_logo(self):
		value = resolve(data.row(counterparty_name=self.MARKT), domain_logos={"examplemarkt.example": CACHED})
		self.assertEqual((value["kind"], value["url"], value["text"]), ("image", CACHED, "EF"))

	def test_a_brand_whose_logo_is_not_cached_keeps_its_category_icon(self):
		value = resolve(data.row(counterparty_name=self.MARKT), domain_logos={"other.example": CACHED})
		self.assertEqual((value["kind"], value["name"]), ("icon", icons.BRAND_CATEGORIES["retail"]))

	def test_the_logo_beats_the_category_of_the_row(self):
		row = data.row(counterparty_name=self.MARKT, transaction_type="Kartenzahlung")
		value = resolve(row, domain_logos={"examplemarkt.example": CACHED})
		self.assertEqual(value["url"], CACHED)

	def test_the_image_of_the_party_beats_the_cached_logo(self):
		row = data.row(party_type="Customer", party="10001", counterparty_name=self.MARKT)
		value = resolve(row, domain_logos={"examplemarkt.example": CACHED})
		self.assertEqual(value["url"], LOGO)

	def test_the_logo_of_the_company_beats_the_cached_logo_of_a_transfer(self):
		row = data.row(counterparty_iban=data.SAVINGS_IBAN, counterparty_name=self.MARKT)
		value = resolve(row, domain_logos={"examplemarkt.example": CACHED})
		self.assertEqual(value["url"], OWN_LOGO)

	def test_a_person_never_gets_a_logo_by_its_name(self):
		row = data.row(party_type="Customer", party="10009", counterparty_name=self.MARKT)
		value = resolve(
			row,
			individuals=frozenset({("Customer", "10009")}),
			domain_logos={"examplemarkt.example": CACHED},
			party_domains={("Customer", "10009"): "examplemarkt.example"},
		)
		self.assertEqual(value["kind"], "initials")

	def test_the_website_of_a_matched_company_gives_its_logo(self):
		row = data.row(party_type="Supplier", party="70002", counterparty_name="Lieferant Nord")
		value = resolve(
			row,
			party_images={},
			party_domains={("Supplier", "70002"): "lieferant.example"},
			domain_logos={"lieferant.example": SUPPLIER_CACHED},
		)
		self.assertEqual((value["kind"], value["url"]), ("image", SUPPLIER_CACHED))

	def test_the_website_logo_of_the_party_beats_a_brand_and_comes_after_its_image(self):
		row = data.row(party_type="Supplier", party="70002", counterparty_name=self.MARKT)
		logos = {"lieferant.example": SUPPLIER_CACHED, "examplemarkt.example": CACHED}
		domains = {("Supplier", "70002"): "lieferant.example"}
		self.assertEqual(
			resolve(row, party_images={}, party_domains=domains, domain_logos=logos)["url"], SUPPLIER_CACHED
		)
		self.assertEqual(
			resolve(
				row, party_images={("Supplier", "70002"): LOGO}, party_domains=domains, domain_logos=logos
			)["url"],
			LOGO,
		)

	def test_the_party_found_by_iban_has_its_website_logo_too(self):
		row = data.row(counterparty_iban="DE60 1234 5678 0000 0000 03")
		value = resolve(
			row,
			party_images={},
			party_by_iban={data.CUSTOMER_IBAN: ("Customer", "10001")},
			party_domains={("Customer", "10001"): "lieferant.example"},
			domain_logos={"lieferant.example": SUPPLIER_CACHED},
		)
		self.assertEqual(value["url"], SUPPLIER_CACHED)

	def test_no_logos_no_change(self):
		row = data.row(counterparty_name=self.MARKT)
		self.assertEqual(resolve(row), resolve(row, domain_logos={}, party_domains={}))


class ChainTest(TestCase):
	"""First hit wins: party image, own logo of a transfer, brand, category, initials."""

	def test_the_image_of_the_matched_party_comes_first(self):
		row = data.row(
			party_type="Customer",
			party="10001",
			counterparty_iban=data.SAVINGS_IBAN,
			transaction_type="Entgelt",
		)
		value = resolve(row, party_images={("Customer", "10001"): LOGO})
		self.assertEqual((value["kind"], value["url"]), ("image", LOGO))

	def test_the_party_found_by_the_counterparty_iban_counts_as_matched(self):
		row = data.row(counterparty_iban="DE60 1234 5678 0000 0000 03")
		value = resolve(row, party_by_iban={data.CUSTOMER_IBAN: ("Customer", "10001")})
		self.assertEqual((value["kind"], value["url"]), ("image", LOGO))

	def test_the_party_of_the_row_beats_the_party_of_the_iban(self):
		row = data.row(party_type="Supplier", party="70002")
		value = resolve(
			row,
			party_images={("Customer", "10001"): LOGO, ("Supplier", "70002"): "/files/supplier.png"},
			party_by_iban={data.CUSTOMER_IBAN: ("Customer", "10001")},
		)
		self.assertEqual(value["url"], "/files/supplier.png")

	def test_a_party_without_an_image_goes_on_down_the_chain(self):
		row = data.row(party_type="Customer", party="10009", counterparty_name="Examplemarkt Filiale 3")
		self.assertEqual(resolve(row)["kind"], "icon")

	def test_a_transfer_between_own_accounts_shows_the_logo_of_the_company(self):
		value = resolve(data.row(counterparty_iban=data.SAVINGS_IBAN))
		self.assertEqual((value["kind"], value["url"]), ("image", OWN_LOGO))

	def test_a_transfer_without_a_logo_shows_the_category_icon(self):
		value = resolve(data.row(counterparty_iban=data.SAVINGS_IBAN), company_logo="")
		self.assertEqual((value["kind"], value["name"]), ("icon", "arrow-left-right"))

	def test_the_brand_comes_before_the_category(self):
		row = data.row(
			counterparty_name="KARTENZAHLUNG EXAMPLEMARKT 12 SAGT DANKE", transaction_type="Kartenzahlung"
		)
		value = resolve(row)
		self.assertEqual((value["kind"], value["name"]), ("icon", icons.BRAND_CATEGORIES["retail"]))

	def test_a_brand_without_category_gives_the_initials_and_colour_of_the_brand(self):
		value = resolve(
			data.row(counterparty_name="Kaffeeeck Musterstadt 12", transaction_type="Kartenzahlung")
		)
		self.assertEqual(
			(value["kind"], value["text"], value["color"]), ("initials", "K", icons.colour_key("kaffeeeck"))
		)

	def test_no_brand_is_looked_for_in_a_person(self):
		row = data.row(party_type="Customer", party="10009", counterparty_name="Examplemarkt")
		value = resolve(row, individuals=frozenset({("Customer", "10009")}))
		self.assertEqual((value["kind"], value["text"]), ("initials", "E"))

	def test_no_brand_without_a_name(self):
		row = data.row(counterparty_name=UNKNOWN, counterparty_iban=UNKNOWN)
		self.assertEqual(resolve(row)["name"], icons.UNKNOWN_ICON)

	def test_the_category_icon_for_a_row_without_a_brand(self):
		row = data.row(counterparty_name="Finanzamt Musterstadt", fields=(("bankbote_purpose_code", "TAXS"),))
		value = resolve(row)
		self.assertEqual((value["kind"], value["name"], value["text"]), ("icon", "landmark", "FM"))

	def test_the_initials_of_the_counterparty_name_are_the_last_step(self):
		value = resolve(data.row(counterparty_name="Example Customer"))
		self.assertEqual(
			(value["kind"], value["text"], value["color"]),
			("initials", "EC", icons.colour_key("Example Customer")),
		)

	def test_the_initials_of_the_party_when_the_bank_gave_no_name(self):
		row = data.row(counterparty_name="", party_type="Customer", party="Muster Kunde")
		self.assertEqual(resolve(row)["text"], "MK")

	def test_a_row_without_any_name_gets_the_neutral_icon(self):
		row = data.unknown_row()
		value = resolve(row, account=None)
		self.assertEqual((value["kind"], value["name"], value["text"]), ("icon", icons.UNKNOWN_ICON, ""))

	def test_a_row_always_has_an_icon_with_empty_lookups(self):
		value = icons.row_icon(data.row(), data.GIRO, icons.NO_LOOKUPS, service_fee=False)
		self.assertEqual(tuple(value), icons.KEYS)


class PartyIconTest(TestCase):
	def test_the_image_of_the_party(self):
		value = icons.party_icon("Customer", "10001", "Example Customer", lookups())
		self.assertEqual((value["kind"], value["url"]), ("image", LOGO))

	def test_the_initials_of_the_name_else_of_the_party(self):
		self.assertEqual(icons.party_icon("Supplier", "70002", "Example Supplier", lookups())["text"], "ES")
		self.assertEqual(icons.party_icon("Supplier", "Lieferant-Nord", "", lookups())["text"], "LN")

	def test_no_party_no_icon_text(self):
		value = icons.party_icon("", "", "", lookups())
		self.assertEqual((value["kind"], value["name"]), ("icon", icons.UNKNOWN_ICON))


class AccountIconTest(TestCase):
	def test_the_image_of_the_bank_comes_first(self):
		value = icons.account_icon("Giro Nord", has_bank=True, image_url="/files/bank.png")
		self.assertEqual((value["kind"], value["url"]), ("image", "/files/bank.png"))

	def test_then_the_generic_bank_icon(self):
		value = icons.account_icon("Giro Nord", has_bank=True, image_url="")
		self.assertEqual((value["kind"], value["name"], value["text"]), ("icon", icons.BANK_ICON, "GN"))

	def test_then_the_initials_of_the_account(self):
		value = icons.account_icon("Giro Nord", has_bank=False, image_url="")
		self.assertEqual((value["kind"], value["text"]), ("initials", "GN"))

	def test_an_image_that_is_no_site_file_is_ignored(self):
		value = icons.account_icon("Giro Nord", has_bank=True, image_url="https://example.com/a.png")
		self.assertEqual(value["kind"], "icon")


class AccountLogoTest(TestCase):
	def test_the_file_of_the_operator_comes_before_the_cached_logo(self):
		value = icons.account_icon("Giro Nord", has_bank=True, image_url="/files/bank.png", logo_url=CACHED)
		self.assertEqual(value["url"], "/files/bank.png")

	def test_the_cached_logo_of_the_bank_comes_before_the_generic_icon(self):
		value = icons.account_icon("Giro Nord", has_bank=True, image_url="", logo_url=CACHED)
		self.assertEqual((value["kind"], value["url"], value["text"]), ("image", CACHED, "GN"))

	def test_a_logo_that_is_no_site_file_is_ignored(self):
		value = icons.account_icon(
			"Giro Nord", has_bank=True, image_url="", logo_url="https://example.com/a.png"
		)
		self.assertEqual(value["name"], icons.BANK_ICON)


class LookupsTest(TestCase):
	def test_the_iban_lookup_keeps_only_unambiguous_parties(self):
		built = icons.party_by_iban(
			[
				("DE60 1234 5678 0000 0000 03", "Customer", "10001"),
				("DE33123456780000000004", "Supplier", "70002"),
				("DE33123456780000000004", "Supplier", "70003"),
				("DE33123456780000000004", "Supplier", "70002"),
				("", "Customer", "10009"),
			]
		)
		self.assertEqual(built, {data.CUSTOMER_IBAN: ("Customer", "10001")})

	def test_the_images_are_checked_when_a_lookup_is_made(self):
		built = icons.safe_images(
			{
				("Customer", "1"): "/files/a.png",
				("Customer", "2"): "https://example.com/x.png",
				("Customer", "3"): None,
			}
		)
		self.assertEqual(built, {("Customer", "1"): "/files/a.png"})

	def test_the_shipped_table_is_valid_and_not_empty(self):
		self.assertGreater(len(icons.brand_table()), 100)

	def test_the_logos_are_checked_when_a_lookup_is_made(self):
		built = icons.safe_logos(
			{
				"a.example": "/private/files/a.png",
				"b.example": "https://example.com/b.png",
				"c.example": None,
				"d.example": "/files/../x.png",
			}
		)
		self.assertEqual(built, {"a.example": "/private/files/a.png"})

	def test_the_palette_names_are_css_class_safe(self):
		for name in icons.PALETTE:
			self.assertRegex(name, re.compile(r"^[a-z]+$"))
