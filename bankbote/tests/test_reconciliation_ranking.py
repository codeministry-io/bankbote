"""Candidates, their reasons and their fixed ranking, without a bench."""

import string
from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal
from unittest import TestCase

from bankbote.reconciliation import ranking
from bankbote.reconciliation.facts import UNKNOWN, Settings
from bankbote.reconciliation.ranking import Candidate, reason
from bankbote.tests import discount_data as d
from bankbote.tests import reconciliation_data as data


def codes(candidate: Candidate) -> list[str]:
	return [item.code for item in candidate.reasons]


class TokensTest(TestCase):
	def test_splits_at_everything_that_is_not_a_letter_or_digit_and_ignores_case(self):
		self.assertEqual(
			ranking.tokens("RE-2027/0003, Müller_GmbH"), ("re", "2027", "0003", "müller", "gmbh")
		)
		self.assertEqual(ranking.tokens(" -- "), ())

	def test_finds_only_whole_tokens_in_their_order(self):
		self.assertTrue(ranking.contains(("Invoice RE-2027-0003 thanks",), "re 2027 0003"))
		self.assertTrue(ranking.contains(("first", "RE 4711 RE 4712"), "4712"))
		self.assertFalse(ranking.contains(("RE-2027-00031",), "RE-2027-0003"))
		self.assertFalse(ranking.contains(("47110",), "4711"))
		self.assertFalse(ranking.contains(("0003 2027 RE",), "RE-2027-0003"))

	def test_nothing_spans_two_texts(self):
		self.assertFalse(ranking.contains(("payment RE", "4711"), "RE 4711"))

	def test_a_needle_without_tokens_is_never_found(self):
		self.assertFalse(ranking.contains(("- / -",), "-/-"))


class InvoiceNumberTest(TestCase):
	def test_a_sales_invoice_is_known_by_its_name_a_purchase_invoice_by_the_suppliers_number(self):
		settings = Settings()
		self.assertEqual(ranking.invoice_number(data.sales_invoice(), settings), "RE-2027-0003")
		self.assertEqual(ranking.invoice_number(data.purchase_invoice(), settings), "4711")

	def test_a_purchase_invoice_without_the_suppliers_number_has_none(self):
		for bill_no in (UNKNOWN, "", "  "):
			with self.subTest(bill_no=bill_no):
				self.assertIsNone(ranking.invoice_number(data.purchase_invoice(bill_no=bill_no), Settings()))

	def test_a_pattern_admits_only_numbers_it_matches_completely(self):
		settings = Settings(sales_invoice_pattern=r"RE-\d{4}-\d{4}", purchase_invoice_pattern=r"\d{4,}")
		self.assertEqual(ranking.invoice_number(data.sales_invoice(), settings), "RE-2027-0003")
		self.assertIsNone(ranking.invoice_number(data.sales_invoice(name="RE-2027-0003-1"), settings))
		self.assertEqual(ranking.invoice_number(data.purchase_invoice(), settings), "4711")
		self.assertIsNone(ranking.invoice_number(data.purchase_invoice(bill_no="12"), settings))


class ReasonTest(TestCase):
	def test_carries_a_stable_code_its_template_and_its_parameters(self):
		item = reason(ranking.INVOICE_NUMBER_IN_TEXT, number="RE-2027-0003")
		self.assertEqual(
			item.as_dict(),
			{
				"code": "invoice_number_in_text",
				"template": "Invoice number {number} is in the description or reference.",
				"params": {"number": "RE-2027-0003"},
			},
		)
		self.assertEqual(item.tier, 2)

	def test_refuses_parameters_that_do_not_fit_the_template(self):
		with self.assertRaises(ValueError):
			reason(ranking.INVOICE_NUMBER_IN_TEXT)
		with self.assertRaises(ValueError):
			reason(ranking.INVOICE_NUMBER_IN_TEXT, number="1", other="2")

	def test_every_template_names_exactly_its_parameters_and_every_ranking_reason_has_a_tier(self):
		for code, template in ranking.TEMPLATES.items():
			with self.subTest(code=code):
				names = {name for _, name, _, _ in string.Formatter().parse(template) if name}
				self.assertTrue(all(name.isidentifier() for name in names))
		self.assertLessEqual(set(ranking.TIERS), set(ranking.TEMPLATES))
		self.assertEqual(set(ranking.TIERS.values()), {1, 2, 3, 4, 5})
		self.assertEqual(ranking.TEXTS, tuple(ranking.TEMPLATES.values()))


class InvoiceCandidatesTest(TestCase):
	def find(self, row, invoices, settings=None):
		return ranking.invoice_candidates(row, invoices, data.PARTIES, settings or Settings())

	def test_number_amount_iban_and_due_date(self):
		(candidate,) = self.find(data.row(), [data.sales_invoice()])
		self.assertEqual(
			codes(candidate),
			["invoice_number_in_text", "amount_equals_outstanding", "party_iban", "within_payment_terms"],
		)
		self.assertEqual(
			[item.as_dict()["params"] for item in candidate.reasons],
			[
				{"number": "RE-2027-0003"},
				{"amount": "1190.00"},
				{"party": "Example Customer (10001)"},
				{"due_date": "2027-01-16"},
			],
		)
		self.assertEqual(
			(candidate.kind, candidate.doctype, candidate.name, candidate.amount, candidate.party),
			("invoice", "Sales Invoice", "RE-2027-0003", Decimal(1190), "10001"),
		)
		self.assertEqual(candidate.key, (False, True, True, True, True))

	def test_compares_the_unallocated_amount_of_a_partly_reconciled_row(self):
		row = data.row(unallocated=595.0, description="")
		(candidate,) = self.find(row, [data.sales_invoice(outstanding=595.0)])
		self.assertIn("amount_equals_outstanding", codes(candidate))

	def test_the_suppliers_number_in_the_text_of_a_withdrawal(self):
		row = data.row(
			deposit=0,
			withdrawal=952.0,
			unallocated=952.0,
			description="RE 4711 RE 4712",
			counterparty_iban=data.OTHER_IBAN,
		)
		found = self.find(row, [data.purchase_invoice(), data.sales_invoice(name="4711")])
		self.assertEqual(
			[(item.name, codes(item)) for item in found],
			[("ACC-PINV-2027-00011", ["invoice_number_in_text", "within_payment_terms"])],
		)

	def test_the_party_is_identified_only_by_the_exact_iban(self):
		row = data.row(
			description="",
			counterparty_name="Example Customer",
			counterparty_iban=data.OTHER_IBAN,
			party_type="Customer",
			party="10001",
		)
		self.assertEqual(self.find(row, [data.sales_invoice(outstanding=10.0)]), ())
		spaced = data.row(description="", counterparty_iban="de60 1234 5678 0000 0000 03")
		(candidate,) = self.find(spaced, [data.sales_invoice(outstanding=10.0)])
		self.assertEqual(codes(candidate), ["party_iban", "within_payment_terms"])

	def test_a_due_date_alone_is_no_reason_and_the_date_after_the_due_date_is_none(self):
		row = data.row(description="", counterparty_iban=UNKNOWN)
		self.assertEqual(self.find(row, [data.sales_invoice(outstanding=10.0)]), ())
		late = data.row(date=date(2027, 1, 17))
		(candidate,) = self.find(late, [data.sales_invoice()])
		self.assertNotIn("within_payment_terms", codes(candidate))
		(candidate,) = self.find(data.row(), [data.sales_invoice(due_date=None)])
		self.assertNotIn("within_payment_terms", codes(candidate))

	def test_skips_invoices_of_the_other_direction_another_currency_or_nothing_outstanding(self):
		invoices = [
			data.purchase_invoice(bill_no="RE-2027-0003"),
			data.sales_invoice(currency="USD"),
			data.sales_invoice(outstanding=0.0),
		]
		self.assertEqual(self.find(data.row(), invoices), ())

	def test_unknown_texts_and_iban_give_no_reason(self):
		row = data.unknown_row(deposit=1190.0, withdrawal=0.0, unallocated=1190.0)
		(candidate,) = self.find(row, [data.sales_invoice()])
		self.assertEqual(codes(candidate), ["amount_equals_outstanding", "within_payment_terms"])


class VoucherCandidatesTest(TestCase):
	def find(self, row, vouchers):
		return ranking.voucher_candidates(row, vouchers, data.PARTIES)

	def test_a_voucher_that_names_the_row(self):
		(candidate,) = self.find(data.row(), [data.payment(reference_no="ACC-BTN-2027-00001")])
		self.assertEqual(codes(candidate), ["voucher_names_row", "amount_equals_document", "party_iban"])
		self.assertEqual(candidate.reasons[0].as_dict()["params"], {"voucher": "ACC-PAY-2027-00005"})
		self.assertEqual((candidate.kind, candidate.date), ("voucher", date(2027, 1, 13)))

	def test_the_reference_of_the_row_is_the_reference_of_the_voucher(self):
		row = data.row(reference_number=" R-77 ", counterparty_iban=UNKNOWN)
		(candidate,) = self.find(row, [data.payment(reference_no="R-77", amount=1.0)])
		self.assertEqual(codes(candidate), ["reference_matches"])
		self.assertEqual(
			candidate.reasons[0].as_dict()["params"], {"reference": "R-77", "voucher": "ACC-PAY-2027-00005"}
		)

	def test_an_empty_reference_matches_nothing(self):
		row = data.row(reference_number="", counterparty_iban=UNKNOWN)
		self.assertEqual(self.find(row, [data.payment(amount=1.0)]), ())

	def test_a_journal_entry_without_a_party(self):
		row = data.row(deposit=0, withdrawal=7.5, unallocated=7.5, counterparty_iban=UNKNOWN)
		voucher = data.payment(doctype="Journal Entry", direction="out", amount=7.5, party_type="", party="")
		(candidate,) = self.find(row, [voucher])
		self.assertEqual(codes(candidate), ["amount_equals_document"])

	def test_skips_vouchers_of_the_other_direction_or_currency(self):
		vouchers = [data.payment(direction="out"), data.payment(currency="USD")]
		self.assertEqual(self.find(data.row(), vouchers), ())


class RankTest(TestCase):
	def candidate(self, name, *codes_, posting_date=date(2027, 1, 1)):
		params = {
			ranking.VOUCHER_NAMES_ROW: {"voucher": name},
			ranking.INVOICE_NUMBER_IN_TEXT: {"number": name},
			ranking.AMOUNT_EQUALS_OUTSTANDING: {"amount": "1.00"},
			ranking.PARTY_IBAN: {"party": "P"},
			ranking.WITHIN_PAYMENT_TERMS: {"due_date": "2027-01-31"},
		}
		return Candidate(
			kind="invoice",
			doctype="Sales Invoice",
			name=name,
			date=posting_date,
			amount=Decimal(1),
			reasons=tuple(reason(code, **params[code]) for code in codes_),
		)

	def test_the_order_is_fixed_and_lexicographic(self):
		candidates = [
			self.candidate("E", ranking.WITHIN_PAYMENT_TERMS, ranking.PARTY_IBAN),
			self.candidate("D", ranking.PARTY_IBAN),
			self.candidate("C", ranking.AMOUNT_EQUALS_OUTSTANDING),
			self.candidate("B", ranking.INVOICE_NUMBER_IN_TEXT),
			self.candidate("A", ranking.VOUCHER_NAMES_ROW),
			self.candidate("F", ranking.AMOUNT_EQUALS_OUTSTANDING, ranking.PARTY_IBAN),
		]
		ranked = ranking.rank(candidates)
		self.assertEqual([item.candidate.name for item in ranked], ["A", "B", "F", "C", "E", "D"])
		self.assertEqual([item.rank for item in ranked], [1, 2, 3, 4, 5, 6])
		self.assertTrue(all(item.unique for item in ranked))

	def test_equal_reasons_are_an_equal_rank_and_not_unique_ordered_by_closeness(self):
		candidates = [
			replace(self.candidate("Z", ranking.PARTY_IBAN), closeness=9),
			replace(self.candidate("Y", ranking.PARTY_IBAN), closeness=2),
			replace(self.candidate("X", ranking.PARTY_IBAN), closeness=2),
			self.candidate("A", ranking.INVOICE_NUMBER_IN_TEXT),
		]
		ranked = ranking.rank(candidates)
		self.assertEqual(
			[(item.candidate.name, item.rank, item.unique) for item in ranked],
			[("A", 1, True), ("X", 2, False), ("Y", 2, False), ("Z", 2, False)],
		)

	def test_a_candidate_without_a_reason_or_with_only_a_supporting_reason_does_not_appear(self):
		candidates = [self.candidate("A"), self.candidate("B", ranking.WITHIN_PAYMENT_TERMS)]
		self.assertEqual(ranking.rank(candidates), ())

	def test_the_same_input_gives_the_same_order(self):
		candidates = [self.candidate(name, ranking.PARTY_IBAN) for name in "QWERTY"]
		self.assertEqual(ranking.rank(candidates), ranking.rank(list(reversed(candidates))))

	def test_finds_and_ranks_invoices_and_vouchers_of_a_row(self):
		row = data.row()
		ranked = ranking.candidates(
			row,
			invoices=[data.sales_invoice(), data.sales_invoice(name="RE-2027-0001", outstanding=595.0)],
			vouchers=[data.payment(reference_no=row.name)],
			parties=data.PARTIES,
			settings=Settings(),
		)
		self.assertEqual(
			[(item.candidate.name, item.rank) for item in ranked],
			[("ACC-PAY-2027-00005", 1), ("RE-2027-0003", 2), ("RE-2027-0001", 3)],
		)


class DiscountReasonTest(TestCase):
	"""Worked example 1: 1,190.00 with 2 % until 12 January, paid with 1,166.20."""

	def find(self, row, invoice=None, settings=d.SKR03):
		return ranking.invoice_candidates(row, [invoice or d.sale_19()], data.PARTIES, settings)

	def test_the_amount_less_the_discount_within_its_period_is_a_reason_of_the_amount_tier(self):
		(candidate,) = self.find(d.deposit(1166.20))
		self.assertEqual(
			codes(candidate),
			["invoice_number_in_text", "amount_equals_discounted", "party_iban", "within_payment_terms"],
		)
		found = candidate.reasons[1]
		self.assertEqual(
			(found.tier, found.as_dict()["params"], found.template),
			(
				3,
				{"date": "2027-01-12"},
				"The amount equals the outstanding amount less the early payment discount until {date}.",
			),
		)
		self.assertEqual(candidate.key, (False, True, True, True, True))

	def test_ranks_like_the_exact_amount(self):
		full = data.sales_invoice(name="RE-2027-0009", outstanding=1166.20)
		found = ranking.rank(
			ranking.invoice_candidates(
				d.deposit(1166.20, description="thanks"), [d.sale_19(), full], data.PARTIES, d.SKR03
			)
		)
		self.assertEqual(
			[(item.candidate.name, item.rank) for item in found], [("RE-2027-0009", 1), ("RE-2027-0003", 1)]
		)
		self.assertFalse(found[0].unique)

	def test_no_reason_after_the_period_without_a_discount_account_or_for_another_amount(self):
		cases = (
			(d.deposit(1166.20, date=d.UNTIL + timedelta(days=1)), d.SKR03),
			(d.deposit(1166.20), Settings()),
			(d.deposit(1166.21), d.SKR03),
			(d.deposit(1190.0), d.SKR03),
		)
		for row, settings in cases:
			with self.subTest(amount=row.unallocated, date=row.date):
				(candidate,) = self.find(row, settings=settings)
				self.assertNotIn("amount_equals_discounted", codes(candidate))

	def test_an_invoice_without_a_discount_term_has_none(self):
		(candidate,) = self.find(d.deposit(1166.20), data.sales_invoice())
		self.assertEqual(codes(candidate), ["invoice_number_in_text", "party_iban", "within_payment_terms"])


class WeakCandidatesTest(TestCase):
	"""A candidate whose only evidence is the party's IBAN, with or without a date, is weak: it ranks below every
	candidate with an amount, a number or a reference, and the page shows it behind a count."""

	def test_an_iban_alone_is_weak_an_amount_or_a_number_is_strong(self):
		row = data.row(description="Card payment")
		invoices = [
			data.sales_invoice(name="A", outstanding=11.9),
			data.sales_invoice(name="B", outstanding=1190.0),
		]
		ranked = ranking.candidates(
			row, invoices=invoices, vouchers=[], parties=data.PARTIES, settings=Settings()
		)
		self.assertEqual([(item.candidate.name, item.weak) for item in ranked], [("B", False), ("A", True)])
		self.assertTrue(ranked[0].candidate.strong)

	def test_sixty_invoices_of_the_party_with_other_amounts_are_all_weak(self):
		row = data.row(description="Marketplace", unallocated=1190.0)
		invoices = [
			data.sales_invoice(name=f"M-{n:02}", outstanding=11.9 * (n + 1)) for n in range(60) if n != 99
		]
		ranked = ranking.candidates(
			row, invoices=invoices, vouchers=[], parties=data.PARTIES, settings=Settings()
		)
		self.assertEqual(len(ranked), 60)
		self.assertTrue(all(item.weak for item in ranked))


class SeveralPartiesTest(TestCase):
	SHARED = (
		data.CUSTOMER_ACCOUNT,
		ranking.PartyBankAccount(
			party_type="Customer", party="10002", party_name="Other Customer", iban=data.CUSTOMER_IBAN
		),
	)

	def test_an_iban_of_several_parties_is_no_evidence_for_any_of_them(self):
		row = data.row(description="Payment", unallocated=999.0)
		ranked = ranking.candidates(
			row, invoices=[data.sales_invoice()], vouchers=[], parties=self.SHARED, settings=Settings()
		)
		self.assertEqual(ranked, ())

	def test_it_is_said_as_a_note(self):
		(note,) = ranking.notes(data.row(), self.SHARED)
		self.assertEqual(note.code, "iban_of_several_parties")
		self.assertEqual(
			dict(note.params),
			{
				"iban": "DE60 1234 5678 0000 0000 03",
				"parties": "Example Customer (10001), Other Customer (10002)",
			},
		)
		self.assertEqual(ranking.notes(data.row(), data.PARTIES), ())
		self.assertEqual(ranking.notes(data.row(counterparty_iban=UNKNOWN), self.SHARED), ())

	def test_two_accounts_of_one_party_with_the_same_iban_still_count(self):
		twice = (data.CUSTOMER_ACCOUNT, data.CUSTOMER_ACCOUNT)
		ranked = ranking.candidates(
			data.row(unallocated=999.0),
			invoices=[data.sales_invoice()],
			vouchers=[],
			parties=twice,
			settings=Settings(),
		)
		self.assertIn("party_iban", codes(ranked[0].candidate))
		self.assertEqual(ranking.notes(data.row(), twice), ())


class LaterInvoiceTest(TestCase):
	def test_an_invoice_after_the_bank_date_only_within_the_window(self):
		row = data.row()
		window = ranking.LATER_INVOICE_DAYS
		for days, found in ((0, True), (window, True), (window + 1, False), (365, False), (-400, True)):
			with self.subTest(days=days):
				invoice = data.sales_invoice(posting_date=row.date + timedelta(days=days), due_date=None)
				ranked = ranking.candidates(
					row, invoices=[invoice], vouchers=[], parties=data.PARTIES, settings=Settings()
				)
				self.assertEqual(bool(ranked), found)


class ClosenessTest(TestCase):
	"""Within the same evidence, the candidate closest in time to the bank row comes first: an invoice the row
	pays between its posting date and its due date, then the nearest in days, then the nearest amount; an invoice
	dated after the bank date comes last."""

	def ranked(self, row, invoices):
		return ranking.candidates(
			row, invoices=invoices, vouchers=[], parties=data.PARTIES, settings=Settings()
		)

	def test_an_invoice_of_last_week_before_one_of_january(self):
		row = data.row(date=date(2027, 10, 1), unallocated=999.0, description="Payment")
		invoices = [
			data.sales_invoice(name="JAN", posting_date=date(2027, 1, 5), due_date=None),
			data.sales_invoice(name="SEP", posting_date=date(2027, 9, 24), due_date=None),
			data.sales_invoice(name="AUG", posting_date=date(2027, 8, 1), due_date=None),
			data.sales_invoice(name="OCT", posting_date=date(2027, 10, 3), due_date=None),
		]
		ranked = self.ranked(row, invoices)
		self.assertEqual([item.candidate.name for item in ranked], ["SEP", "AUG", "JAN", "OCT"])
		self.assertEqual([item.candidate.closeness for item in ranked], [7, 61, 269, 2])
		self.assertEqual({item.rank for item in ranked}, {1})

	def test_a_row_between_posting_date_and_due_date_is_as_close_as_can_be(self):
		row = data.row(date=date(2027, 10, 1), unallocated=999.0, description="Payment")
		within = data.sales_invoice(name="IN", posting_date=date(2027, 9, 1), due_date=date(2027, 10, 15))
		late = data.sales_invoice(name="LATE", posting_date=date(2027, 8, 1), due_date=date(2027, 9, 20))
		self.assertEqual(ranking.invoice_closeness(within, row.date), 0)
		self.assertEqual(ranking.invoice_closeness(late, row.date), 11)

	def test_then_the_nearest_amount_then_the_name(self):
		row = data.row(unallocated=100.0, deposit=100.0, description="Payment")
		day = row.date - timedelta(days=3)
		invoices = [
			data.sales_invoice(name="B", outstanding=150.0, posting_date=day, due_date=None),
			data.sales_invoice(name="C", outstanding=99.0, posting_date=day, due_date=None),
			data.sales_invoice(name="A", outstanding=99.0, posting_date=day, due_date=None),
		]
		self.assertEqual([item.candidate.name for item in self.ranked(row, invoices)], ["A", "C", "B"])

	def test_vouchers_and_transfer_legs_by_their_distance_in_days(self):
		row = data.row(description="Payment", reference_number="R-1")
		vouchers = [
			data.payment(name="FAR", reference_no="R-1", posting_date=row.date - timedelta(days=40)),
			data.payment(name="NEAR", reference_no="R-1", posting_date=row.date + timedelta(days=1)),
		]
		ranked = ranking.candidates(row, invoices=[], vouchers=vouchers, parties=(), settings=Settings())
		self.assertEqual(
			[(item.candidate.name, item.candidate.closeness) for item in ranked], [("NEAR", 1), ("FAR", 40)]
		)


class InvoiceIndexTest(TestCase):
	"""The index of open invoices looks up those that can be a candidate by number, amount, party or discount, so a
	list ranks each row against a few invoices instead of all; it finds exactly what the full scan finds."""

	def invoices(self):
		found = [
			data.sales_invoice(name=f"RE-2027-{n:04}", outstanding=10.0 + n, party=f"1{n:04}", due_date=None)
			for n in range(300)
		]
		found += [
			data.sales_invoice(name="RE-2027-9000", outstanding=1190.0),
			data.purchase_invoice(bill_no="4711 A"),
			data.purchase_invoice(name="ACC-PINV-2027-00099", bill_no=""),
			d.sale_19(invoice_values={"name": "RE-2027-9001", "party": "19001"}),
		]
		return found

	def test_the_same_candidates_as_the_full_scan(self):
		invoices = self.invoices()
		index = ranking.InvoiceIndex(invoices, d.SKR03)
		rows = [
			d.deposit(1166.20, description="Payment", counterparty_iban=UNKNOWN),
			data.row(),
			data.row(description="RE-2027-0042 and RE 2027 0007", unallocated=17.0, deposit=17.0),
			data.row(
				deposit=0,
				withdrawal=595.0,
				unallocated=595.0,
				description="bill 4711 a",
				counterparty_iban=data.SUPPLIER_IBAN,
			),
			data.row(description="", reference_number="RE-2027-0100", counterparty_iban=UNKNOWN),
			data.row(unallocated=1190.0, description="nothing"),
		]
		for row in rows:
			with self.subTest(row=row.description):
				self.assertEqual(
					ranking.candidates(
						row, invoices=index, vouchers=[], parties=data.PARTIES, settings=d.SKR03
					),
					ranking.candidates(
						row, invoices=invoices, vouchers=[], parties=data.PARTIES, settings=d.SKR03
					),
				)

	def test_the_pool_holds_only_what_can_qualify(self):
		invoices = self.invoices()
		index = ranking.InvoiceIndex(invoices, Settings())
		pool = index.pool(
			data.row(description="RE-2027-0042", unallocated=11.0, deposit=11.0, counterparty_iban=UNKNOWN),
			(),
		)
		self.assertEqual([invoice.name for invoice in pool], ["RE-2027-0001", "RE-2027-0042", "RE-2027-9001"])


class StrongOnlyTest(TestCase):
	"""A list needs to know only whether a row has a strong candidate; the index then leaves out the invoices that
	only the party's IBAN would bring, which are many for a card or marketplace debit."""

	def test_the_strong_candidates_are_the_same_and_no_weak_one_is_looked_at(self):
		invoices = [data.sales_invoice(name=f"P-{n:03}", outstanding=10.0 + n) for n in range(100)]
		invoices.append(data.sales_invoice(name="EXACT", outstanding=1190.0))
		index = ranking.InvoiceIndex(invoices, Settings())
		row = data.row(description="Card")
		full = ranking.candidates(row, invoices=index, vouchers=[], parties=data.PARTIES, settings=Settings())
		strong = ranking.candidates(
			row, invoices=index, vouchers=[], parties=data.PARTIES, settings=Settings(), strong_only=True
		)
		self.assertEqual(len(full), 101)
		self.assertEqual([item.candidate.name for item in strong], ["EXACT"])
		self.assertEqual(
			[item.candidate for item in strong], [item.candidate for item in full if not item.weak]
		)
