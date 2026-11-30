"""The header of the Reconciliation Workbench as the page reads it, without a bench."""

from unittest import TestCase

from bankbote.reconciliation import header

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
							},
							{"name": "Tagesgeld - Testbank", "label": "Tagesgeld", "iban": None},
						],
					},
					{
						"name": SOUTH,
						"bank_accounts": [
							{
								"name": "Giro Süd - Testbank",
								"label": "Giro Süd",
								"iban": "DE22 1234 5678 0000 0002 02",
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
