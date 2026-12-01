"""The header of the Reconciliation Workbench as the page reads it, without a bench."""

from unittest import TestCase

from bankbote.reconciliation import header, icons

NORTH = "Bankbote Nord GmbH"
SOUTH = "Bankbote Süd GmbH"
# Invented IBANs with valid check digits and the bank code 12345678.
NORTH_IBAN = "DE33123456780000000101"
SOUTH_IBAN = "DE22123456780000000202"


class HeaderTest(TestCase):
	def test_lists_each_company_with_its_bank_accounts_in_order(self):
		built = header.build(
			[{"company": SOUTH}, {"company": NORTH}],
			[
				{
					"name": "Giro Süd - Testbank",
					"account_name": "Giro Süd",
					"company": SOUTH,
					"iban": SOUTH_IBAN,
				},
				{"name": "Tagesgeld - Testbank", "account_name": "Tagesgeld", "company": NORTH, "iban": None},
				{
					"name": "Giro Nord - Testbank",
					"account_name": "Giro Nord",
					"company": NORTH,
					"iban": NORTH_IBAN,
				},
			],
			can_set_up=False,
		)
		self.assertEqual(
			built,
			{
				"companies": [
					{
						"name": NORTH,
						"bank_accounts": [
							{
								"name": "Giro Nord - Testbank",
								"label": "Giro Nord",
								"iban": "DE33 1234 5678 0000 0001 01",
								"icon": icons.account_icon("Giro Nord", has_bank=False, image_url=""),
							},
							{
								"name": "Tagesgeld - Testbank",
								"label": "Tagesgeld",
								"iban": None,
								"icon": icons.account_icon("Tagesgeld", has_bank=False, image_url=""),
							},
						],
					},
					{
						"name": SOUTH,
						"bank_accounts": [
							{
								"name": "Giro Süd - Testbank",
								"label": "Giro Süd",
								"iban": "DE22 1234 5678 0000 0002 02",
								"icon": icons.account_icon("Giro Süd", has_bank=False, image_url=""),
							},
						],
					},
				],
				"can_set_up": False,
			},
		)

	def test_a_bank_account_without_a_name_of_its_own_is_labelled_by_its_document_name(self):
		built = header.build(
			[{"company": NORTH}],
			[{"name": "Giro Nord - Testbank", "account_name": "", "company": NORTH, "iban": NORTH_IBAN}],
			can_set_up=True,
		)
		self.assertEqual(built["companies"][0]["bank_accounts"][0]["label"], "Giro Nord - Testbank")

	def test_leaves_out_the_bank_accounts_of_companies_that_are_not_offered(self):
		built = header.build(
			[{"company": NORTH}],
			[
				{
					"name": "Giro Süd - Testbank",
					"account_name": "Giro Süd",
					"company": SOUTH,
					"iban": SOUTH_IBAN,
				}
			],
			can_set_up=True,
		)
		self.assertEqual(built, {"companies": [{"name": NORTH, "bank_accounts": []}], "can_set_up": True})

	def test_no_company_set_up_yet(self):
		self.assertEqual(header.build([], [], can_set_up=True), {"companies": [], "can_set_up": True})

	def test_an_iban_is_shown_in_groups_of_four_and_a_blank_one_is_none(self):
		built = header.build(
			[{"company": NORTH}],
			[
				{
					"name": "A",
					"account_name": "Giro",
					"company": NORTH,
					"iban": "de33 1234 5678 0000 0001 01",
				},
				{"name": "B", "account_name": "Kasse", "company": NORTH, "iban": "  "},
			],
			can_set_up=False,
		)
		self.assertEqual(
			[account["iban"] for account in built["companies"][0]["bank_accounts"]],
			["DE33 1234 5678 0000 0001 01", None],
		)

	def test_never_holds_a_full_iban(self):
		built = header.build(
			[{"company": NORTH}],
			[
				{
					"name": "Giro Nord - Testbank",
					"account_name": "Giro Nord",
					"company": NORTH,
					"iban": NORTH_IBAN,
				}
			],
			can_set_up=False,
		)
		self.assertNotIn("0000000101", repr(built))


class IconTest(TestCase):
	def accounts(self) -> list[dict]:
		return [
			{
				"name": "A - Testbank",
				"account_name": "Giro",
				"company": NORTH,
				"iban": NORTH_IBAN,
				"bank": "Testbank",
			},
			{"name": "B - Other", "account_name": "Kasse", "company": NORTH, "iban": None, "bank": "Other"},
			{"name": "C", "account_name": "Konto", "company": NORTH, "iban": None, "bank": None},
		]

	def built(self, images: dict[str, str] | None = None) -> dict[str, dict]:
		found = header.build([{"company": NORTH}], self.accounts(), can_set_up=False, bank_images=images)
		return {account["name"]: account["icon"] for account in found["companies"][0]["bank_accounts"]}

	def test_the_image_of_the_bank_then_the_bank_icon_then_the_initials(self):
		found = self.built({"Testbank": "/files/testbank.png"})
		self.assertEqual(
			(found["A - Testbank"]["kind"], found["A - Testbank"]["url"]), ("image", "/files/testbank.png")
		)
		self.assertEqual((found["B - Other"]["kind"], found["B - Other"]["name"]), ("icon", icons.BANK_ICON))
		self.assertEqual((found["C"]["kind"], found["C"]["text"]), ("initials", "K"))

	def test_the_cached_logo_of_an_account_s_bank_comes_after_the_file_of_the_operator(self):
		found = header.build(
			[{"company": NORTH}],
			self.accounts(),
			can_set_up=False,
			bank_images={"Testbank": "/files/testbank.png"},
			bank_logos={"A - Testbank": "/private/files/a.png", "B - Other": "/private/files/b.png"},
		)
		icons_by_account = {a["name"]: a["icon"] for a in found["companies"][0]["bank_accounts"]}
		self.assertEqual(icons_by_account["A - Testbank"]["url"], "/files/testbank.png")
		self.assertEqual(
			(icons_by_account["B - Other"]["kind"], icons_by_account["B - Other"]["url"]),
			("image", "/private/files/b.png"),
		)
		self.assertEqual(icons_by_account["C"]["kind"], "initials")

	def test_without_images_every_account_still_has_an_icon(self):
		self.assertEqual([icon["kind"] for icon in self.built().values()], ["icon", "icon", "initials"])

	def test_the_bank_is_not_in_the_answer(self):
		found = header.build([{"company": NORTH}], self.accounts(), can_set_up=False)
		for account in found["companies"][0]["bank_accounts"]:
			self.assertEqual(tuple(account), ("name", "label", "iban", "icon"))
