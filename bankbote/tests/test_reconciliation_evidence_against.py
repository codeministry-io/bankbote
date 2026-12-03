"""Evidence against a candidate and the ties of recurring bills, without a bench.

The shapes found on a site with recurring suppliers, rebuilt on invented data: the text names an invoice that is not
in the books while an older open invoice of the same supplier has the same amount; an invoice of an unrelated
party has the row's amount while the IBAN and the name point elsewhere; several open invoices of one party share
the amount."""

from datetime import date
from unittest import TestCase

from bankbote.reconciliation import facts, ranking
from bankbote.reconciliation.facts import UNKNOWN, PartyBankAccount, Settings
from bankbote.tests import reconciliation_data as data

OWN_PAYEE_IBAN = "DE76123456780000000006"
SHOP_IBAN = "DE49123456780000000007"


def codes(item: ranking.Ranked) -> list[str]:
	return [entry.code for entry in item.candidate.reasons]


def params(item: ranking.Ranked, code: str) -> dict:
	return next(dict(entry.params) for entry in item.candidate.reasons if entry.code == code)


def names(*entries) -> ranking.NameIndex:
	return ranking.NameIndex([facts.PartyNames(*entry[:3], tuple(entry[3:])) for entry in entries])


def ranked(row, invoices, *, parties=(), index=None, settings=None):
	return ranking.candidates(
		row,
		invoices=invoices,
		vouchers=[],
		parties=parties,
		settings=settings or Settings(),
		names=index,
	)


HOSTER = PartyBankAccount("Supplier", "70011", "Example Hosting", data.SUPPLIER_IBAN)


def hosting(name, bill_no, posted, due, amount=24.50):
	return data.purchase_invoice(
		name=name,
		party="70011",
		party_name="Example Hosting",
		bill_no=bill_no,
		posting_date=posted,
		due_date=due,
		outstanding=amount,
	)


def hosting_row(description, **values):
	defaults = {
		"deposit": 0.0,
		"withdrawal": 24.50,
		"unallocated": 24.50,
		"date": date(2027, 11, 30),
		"description": description,
		"counterparty_name": "Example Hosting",
		"counterparty_iban": data.SUPPLIER_IBAN,
	}
	defaults.update(values)
	return data.row(**defaults)


SEPTEMBER = hosting("ACC-PINV-2027-00220", "240117", date(2027, 9, 28), date(2027, 10, 12))
AUGUST = hosting("ACC-PINV-2027-00184", "240093", date(2027, 8, 29), date(2027, 9, 12))


class NumberShapeTest(TestCase):
	def test_a_number_has_the_form_of_its_runs_of_digits_and_letters(self):
		self.assertEqual(ranking.number_shape("PF41001"), ((("letters", "pf"), ("digits", 5)),))
		self.assertEqual(ranking.number_shape("PF41001"), ranking.number_shape("pf41207"))
		self.assertEqual(ranking.number_shape("330519-42"), ((("digits", 6),), (("digits", 2),)))
		self.assertNotEqual(ranking.number_shape("240117"), ranking.number_shape("2401170"))

	def test_a_number_with_few_digits_has_no_form(self):
		for number in ("47", "RE-12", "", "ABCDEF"):
			with self.subTest(number=number):
				self.assertIsNone(ranking.number_shape(number))

	def test_the_numbers_of_a_text_in_a_form_as_written_once_each(self):
		shape = ranking.number_shape("330412-17")
		self.assertEqual(
			ranking.numbers_of_shape(
				("Rechnung-Nr. 330519-42 vom 05.11.2027 EREF: 330519-42", "MREF 20270105-XY12345"), shape
			),
			["330519-42"],
		)
		self.assertEqual(
			ranking.numbers_of_shape(("PF-QRS110330440 thanks",), ranking.number_shape("QRS110220330")),
			["QRS110330440"],
		)
		self.assertEqual(ranking.numbers_of_shape(("short",), shape), [])

	def test_a_number_whose_later_tokens_differ_in_their_count_of_digits_comes_after_the_exact_ones(self):
		shape = ranking.number_shape("1612015922/08")
		self.assertEqual(
			ranking.numbers_of_shape(
				("Kd-Nr.: 6066311422, Rg-Nr.: 1691031714/8, invoice 1600000001/09",), shape
			),
			["1600000001/09", "1691031714/8"],
		)
		self.assertEqual(ranking.numbers_of_shape(("1691031714/ab",), shape), [])

	def test_dates_and_years_are_no_numbers(self):
		self.assertEqual(
			ranking.numbers_of_shape(
				("Rechnung 1272 vom 15.10.2027, 2027-10-15, period 2027, client 3533",),
				ranking.number_shape("1150"),
			),
			["1272", "3533"],
		)
		self.assertEqual(ranking.numbers_of_shape(("05.11.2027",), ranking.number_shape("051127")), [])

	def test_the_numbers_of_a_text_that_match_a_pattern_on_their_own(self):
		self.assertEqual(
			ranking.numbers_of_pattern(
				("Invoice RE-2027-0042 and XRE-2027-0043 and RE-2027-00441",), r"RE-\d{4}-\d{4}"
			),
			["RE-2027-0042"],
		)
		self.assertEqual(ranking.numbers_of_pattern(("nothing", " - "), r"\d*"), [])
		self.assertEqual(
			ranking.numbers_of_pattern(("RE-2027-0042 RE-2027-0042, RE-2027-0050",), r"RE-\d{4}-\d{4}"),
			["RE-2027-0042", "RE-2027-0050"],
		)


class PeriodsTest(TestCase):
	def test_the_months_a_text_names(self):
		self.assertEqual(
			ranking.periods(
				(
					"Lohnsteuer Okt. 27 and Sept.27, service 10.2027",
					"invoice of 31.10.2027, period 2027-12, 11/27, Februar 2028",
				)
			),
			{(2027, 10), (2027, 9), (2027, 12), (2027, 11), (2028, 2)},
		)

	def test_no_month_in_numbers_or_impossible_months(self):
		self.assertEqual(ranking.periods(("KD 1234500001/ZB 1234500002", "13.2027 2027-14 Okt 7", "")), set())


class NumberNamedButNotInTheBooksTest(TestCase):
	def test_the_text_names_another_invoice_of_the_supplier_so_its_older_invoices_are_not_strong(self):
		row = hosting_row("ReNr 240141 example hosting EREF: 240141")
		found = ranked(row, [SEPTEMBER, AUGUST], parties=(HOSTER,))
		self.assertTrue(found)
		self.assertTrue(all(item.weak and not item.unique for item in found))
		self.assertIn(ranking.OTHER_NUMBER_NAMED, codes(found[0]))
		self.assertEqual(params(found[0], ranking.OTHER_NUMBER_NAMED), {"number": "240141", "own": "240117"})
		(note,) = ranking.number_notes(found)
		self.assertEqual(
			(note.code, dict(note.params)),
			(ranking.NAMED_NUMBER_NOT_OPEN, {"number": "240141", "party": "Example Hosting (70011)"}),
		)
		self.assertEqual(ranked(row, [SEPTEMBER, AUGUST], parties=(HOSTER,)), found)

	def test_the_invoice_whose_number_is_in_the_text_stays_strong_and_the_others_give_way(self):
		october = hosting("ACC-PINV-2027-00260", "240141", date(2027, 10, 29), date(2027, 11, 12))
		row = hosting_row("ReNr 240141 example hosting")
		found = ranked(row, [SEPTEMBER, october, AUGUST], parties=(HOSTER,))
		self.assertEqual(
			(found[0].candidate.name, found[0].unique, found[0].weak), (october.name, True, False)
		)
		# The other numbers of that form are then a customer or mandate number: nothing speaks against the others.
		self.assertTrue(all(item.rank > 1 and not item.candidate.contradicted for item in found[1:]))
		self.assertEqual(ranking.number_notes(found), ())

	def test_a_number_of_the_settings_pattern_counts_for_an_invoice_without_a_number_of_its_own(self):
		invoice = data.purchase_invoice(bill_no=UNKNOWN, outstanding=24.50)
		row = hosting_row("Invoice ER-2027-0099", counterparty_iban=UNKNOWN, counterparty_name="")
		settings = Settings(purchase_invoice_pattern=r"ER-\d{4}-\d{4}")
		(item,) = ranked(row, [invoice], settings=settings)
		self.assertEqual(params(item, ranking.OTHER_NUMBER_NAMED), {"number": "ER-2027-0099", "own": "—"})
		self.assertTrue(item.weak)

	def test_a_number_of_another_partys_open_invoice_is_no_missing_document(self):
		named = hosting("ACC-PINV-2027-00261", "240141", date(2027, 10, 29), date(2027, 11, 12))
		other = data.purchase_invoice(
			name="ACC-PINV-2027-00262",
			party="70012",
			party_name="Example Cloud",
			bill_no="240555",
			outstanding=24.50,
		)
		found = ranked(hosting_row("Invoice 240141", counterparty_iban=UNKNOWN), [named, other])
		by_name = {item.candidate.name: item for item in found}
		self.assertEqual(
			params(by_name[other.name], ranking.OTHER_NUMBER_NAMED), {"number": "240141", "own": "240555"}
		)
		self.assertEqual(ranking.number_notes(found), ())

	def test_an_invoice_of_the_party_without_a_number_of_that_form_gives_way_too(self):
		without = hosting("ACC-PINV-2027-00199", UNKNOWN, date(2027, 7, 28), date(2027, 8, 11))
		row = hosting_row("Invoice 240141 example hosting")
		found = ranked(row, [SEPTEMBER, without], parties=(HOSTER,))
		self.assertTrue(all(item.weak for item in found))
		self.assertEqual(
			params(
				next(item for item in found if item.candidate.name == without.name),
				ranking.OTHER_NUMBER_NAMED,
			),
			{"number": "240141", "own": "—"},
		)

	def test_a_short_number_or_a_number_of_another_form_is_no_evidence_against(self):
		row = hosting_row("Customer 4711 contract 20001/1 ID ab1234567")
		found = ranked(row, [SEPTEMBER], parties=(HOSTER,))
		self.assertNotIn(ranking.OTHER_NUMBER_NAMED, codes(found[0]))
		self.assertFalse(found[0].weak)


class AnotherPartyTest(TestCase):
	TELECOM = data.purchase_invoice(
		name="ACC-PINV-2027-00034",
		party="70021",
		party_name="Example Telecom",
		bill_no=UNKNOWN,
		outstanding=27.40,
	)

	def row(self, **values):
		defaults = {
			"deposit": 0.0,
			"withdrawal": 27.40,
			"unallocated": 27.40,
			"description": "order 900-1234567-7654321",
			"counterparty_name": "EXAMPLE SHOP EU",
			"counterparty_iban": SHOP_IBAN,
		}
		defaults.update(values)
		return data.row(**defaults)

	def test_the_iban_of_another_party_makes_an_amount_match_weak_and_last(self):
		shop = PartyBankAccount("Supplier", "70031", "Example Shop", SHOP_IBAN)
		(item,) = ranked(self.row(), [self.TELECOM], parties=(shop,))
		self.assertTrue(item.weak)
		self.assertFalse(item.unique)
		self.assertEqual(
			params(item, ranking.IBAN_OF_OTHER_PARTY),
			{
				"iban": facts.group_iban(SHOP_IBAN),
				"parties": "Example Shop (70031)",
				"party": "Example Telecom (70021)",
			},
		)

	def test_an_iban_of_several_parties_contradicts_only_a_party_without_it(self):
		first = PartyBankAccount("Supplier", "70031", "Example Shop", SHOP_IBAN)
		second = PartyBankAccount("Supplier", "70032", "Example Shop Marketplace", SHOP_IBAN)
		own = data.purchase_invoice(
			name="ACC-PINV-2027-00148",
			party="70032",
			party_name="Example Shop Marketplace",
			outstanding=27.40,
		)
		found = ranked(self.row(), [self.TELECOM, own], parties=(first, second))
		self.assertEqual([item.candidate.party for item in found], ["70032", "70021"])
		self.assertFalse(found[0].weak)
		self.assertFalse(found[0].unique)  # the amount alone: possible, not unique
		self.assertTrue(found[1].weak)
		self.assertIn(ranking.IBAN_OF_OTHER_PARTY, codes(found[1]))

	def test_an_iban_of_no_party_speaks_against_a_party_with_bank_accounts_on_record(self):
		banked = {("Supplier", "70021"): frozenset({OWN_PAYEE_IBAN})}
		row = self.row(counterparty_name="Example Person")
		(item,) = ranking.candidates(
			row, invoices=[self.TELECOM], vouchers=[], parties=(), settings=Settings(), banked=banked
		)
		self.assertEqual(
			params(item, ranking.IBAN_NOT_OF_PARTY),
			{"iban": facts.group_iban(SHOP_IBAN), "party": "Example Telecom (70021)"},
		)
		self.assertTrue(item.weak)
		# Not when the party has no bank account on record, and not for the IBAN of a payment service.
		(plain,) = ranking.candidates(
			row, invoices=[self.TELECOM], vouchers=[], parties=(), settings=Settings()
		)
		self.assertFalse(plain.weak)
		self.assertFalse(plain.unique)
		service = Settings(payment_service_ibans=frozenset({SHOP_IBAN}))
		(paid,) = ranking.candidates(
			row, invoices=[self.TELECOM], vouchers=[], parties=(), settings=service, banked=banked
		)
		self.assertNotIn(ranking.IBAN_NOT_OF_PARTY, codes(paid))
		# Nor when the row's IBAN is one of the party's own, though the party is not offered as its owner.
		own = {("Supplier", "70021"): frozenset({OWN_PAYEE_IBAN, SHOP_IBAN})}
		(kept,) = ranking.candidates(
			row, invoices=[self.TELECOM], vouchers=[], parties=(), settings=Settings(), banked=own
		)
		self.assertNotIn(ranking.IBAN_NOT_OF_PARTY, codes(kept))

	def test_the_name_of_another_party_contradicts_when_no_iban_speaks(self):
		index = names(("Supplier", "70033", "Example Shop EU"), ("Supplier", "70021", "Example Telecom"))
		(item,) = ranked(self.row(counterparty_iban=UNKNOWN), [self.TELECOM], index=index)
		self.assertEqual(
			params(item, ranking.NAME_OF_OTHER_PARTY),
			{
				"name": "EXAMPLE SHOP EU",
				"other": "Example Shop EU (70033)",
				"party": "Example Telecom (70021)",
			},
		)
		self.assertTrue(item.weak)

	def test_the_partys_own_iban_outweighs_a_name_that_fits_another_party(self):
		telecom = PartyBankAccount("Supplier", "70021", "Example Telecom", SHOP_IBAN)
		index = names(("Supplier", "70033", "Example Shop EU"))
		(item,) = ranked(self.row(), [self.TELECOM], parties=(telecom,), index=index)
		self.assertNotIn(ranking.NAME_OF_OTHER_PARTY, codes(item))
		self.assertFalse(item.weak)
		self.assertTrue(item.unique)

	def test_a_number_in_the_text_outweighs_evidence_against_the_party(self):
		shop = PartyBankAccount("Supplier", "70031", "Example Shop", SHOP_IBAN)
		invoice = data.purchase_invoice(
			bill_no="TEL-2027-55501", party="70021", party_name="Example Telecom", outstanding=27.40
		)
		(item,) = ranked(self.row(description="TEL-2027-55501"), [invoice], parties=(shop,))
		self.assertFalse(item.weak)
		self.assertFalse(item.unique)
		self.assertIn(ranking.IBAN_OF_OTHER_PARTY, codes(item))

	def test_a_candidate_without_evidence_against_ranks_before_one_with_more_evidence_and_some_against(self):
		shop = PartyBankAccount("Supplier", "70031", "Example Shop", SHOP_IBAN)
		against = data.purchase_invoice(
			name="ACC-PINV-2027-00001",
			party="70021",
			party_name="Example Telecom",
			bill_no=UNKNOWN,
			outstanding=27.40,
			due_date=date(2027, 1, 31),
		)
		plain = data.purchase_invoice(
			name="ACC-PINV-2027-00002",
			party="70031",
			party_name="Example Shop",
			bill_no=UNKNOWN,
			outstanding=27.40,
		)
		found = ranked(self.row(), [against, plain], parties=(shop,))
		self.assertEqual([item.candidate.name for item in found], [plain.name, against.name])


class RecurringBillTest(TestCase):
	TENANT = PartyBankAccount("Customer", "10021", "Example Tenant", data.CUSTOMER_IBAN)

	def rent(self, month, amount=61.20):
		return data.sales_invoice(
			name=f"RE27{month:05d}",
			party="10021",
			party_name="Example Tenant",
			posting_date=date(2027, month, 1),
			due_date=date(2027, month, 15),
			outstanding=amount,
		)

	def row(self, description="Desk rent for the current month"):
		return data.row(
			date=date(2027, 11, 2),
			deposit=61.20,
			unallocated=61.20,
			description=description,
			counterparty_name="Example Tenant",
		)

	def test_the_invoice_due_last_before_the_bank_date_breaks_the_tie_and_is_unique(self):
		found = ranked(self.row(), [self.rent(month) for month in (6, 7, 8, 9)], parties=(self.TENANT,))
		self.assertEqual((found[0].candidate.name, found[0].rank, found[0].unique), ("RE2700009", 1, True))
		self.assertEqual(
			params(found[0], ranking.DUE_CLOSEST),
			{"party": "Example Tenant (10021)", "invoice": "RE2700009", "due_date": "2027-09-15"},
		)
		self.assertEqual({(item.rank, item.unique) for item in found[1:]}, {(2, False)})

	def test_the_month_the_text_names_comes_before_the_due_date(self):
		found = ranked(
			self.row("Desk rent 08.2027"), [self.rent(month) for month in (7, 8, 9)], parties=(self.TENANT,)
		)
		self.assertEqual((found[0].candidate.name, found[0].unique), ("RE2700008", True))
		self.assertEqual(
			params(found[0], ranking.PERIOD_IN_TEXT), {"period": "08/2027", "invoice": "RE2700008"}
		)

	def test_two_invoices_due_on_the_same_day_stay_a_tie(self):
		twin = data.sales_invoice(
			name="RE2799999",
			party="10021",
			party_name="Example Tenant",
			posting_date=date(2027, 9, 1),
			due_date=date(2027, 9, 15),
			outstanding=61.20,
		)
		found = ranked(self.row(), [self.rent(9), twin], parties=(self.TENANT,))
		self.assertEqual([(item.rank, item.unique) for item in found], [(1, False), (1, False)])
		self.assertTrue(all(ranking.DUE_CLOSEST not in codes(item) for item in found))

	def test_invoices_of_several_parties_are_never_told_apart_by_their_due_dates(self):
		other = data.sales_invoice(
			name="RE2788888",
			party="10022",
			party_name="Example Neighbour",
			posting_date=date(2027, 8, 1),
			due_date=date(2027, 8, 15),
			outstanding=61.20,
		)
		found = ranked(self.row(), [self.rent(9), other], index=None)
		self.assertTrue(all(ranking.DUE_CLOSEST not in codes(item) for item in found))
		self.assertTrue(all(not item.unique for item in found))
