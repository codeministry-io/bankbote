"""Candidates, their reasons and their fixed ranking, without a bench."""

import re
import string
import time
from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal
from unittest import TestCase

from bankbote.reconciliation import facts, ranking, safe_pattern
from bankbote.reconciliation.facts import UNKNOWN, Settings
from bankbote.reconciliation.number_patterns import derive_pattern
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

	def test_a_number_is_read_with_runs_of_whitespace_as_one_blank_as_a_text_is_searched(self):
		invoice = data.purchase_invoice(bill_no="RE  12")
		derived = derive_pattern([invoice.bill_no])
		self.assertEqual((derived.pattern, derived.matched), (r"RE \d{2}", 1))
		settings = Settings(purchase_invoice_pattern=derived.pattern)
		self.assertEqual(ranking.invoice_number(invoice, settings), "RE 12")
		self.assertEqual(ranking.invoice_number(invoice, Settings()), "RE 12")
		self.assertEqual(
			ranking.invoice_number(
				data.sales_invoice(name="RE\t\t2027"), Settings(sales_invoice_pattern=r"RE \d{4}")
			),
			"RE 2027",
		)

	def test_an_invoice_whose_number_has_two_blanks_is_found_by_its_number_in_the_text(self):
		invoice = data.purchase_invoice(bill_no="RE  12", outstanding=50.0)
		row = data.row(description="Zahlung RE 12", deposit=0.0, withdrawal=77.0, unallocated=77.0)
		(found,) = ranking.invoice_candidates(
			row, [invoice], (), Settings(purchase_invoice_pattern=r"RE \d{2}")
		)
		self.assertIn("invoice_number_in_text", [item.code for item in found.reasons])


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
		self.assertEqual(set(ranking.TIERS.values()), {1, 2, 3, 4, 5, 6, 7, 8})
		self.assertEqual(ranking.TEXTS, tuple(ranking.TEMPLATES.values()))


class InvoiceCandidatesTest(TestCase):
	def find(self, row, invoices, settings=None):
		return ranking.invoice_candidates(row, invoices, data.PARTIES, settings or Settings())

	def test_the_iban_of_a_party_whose_name_is_its_id_names_the_id_alone(self):
		parties = (replace(data.CUSTOMER_ACCOUNT, party_name="10001"),)
		(candidate,) = ranking.invoice_candidates(
			data.row(), [data.sales_invoice(party_name="10001")], parties, Settings()
		)
		self.assertIn({"party": "10001"}, [item.as_dict()["params"] for item in candidate.reasons])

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
		self.assertEqual(candidate.key, (False, True, True, True, False, False, False, True))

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
		# The amount alone is a possible candidate, never a unique one.
		self.assertEqual([item.unique for item in ranked], [True, True, True, False, True, True])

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

	def test_a_discount_the_taxation_of_the_bank_date_refuses_is_said_without_counting_as_evidence(self):
		def regime(answer):
			return lambda rows, day: {"vat_taxation": answer}

		cases = (
			(facts.Taxation(cash_accounting=True), "discount_not_booked_cash_accounting"),
			(
				facts.Taxation(regime_on=regime("Received Consideration"), recorded=True),
				"discount_not_booked_cash_accounting",
			),
			(facts.Taxation(regime_on=regime(""), recorded=True), "discount_not_booked_taxation_unknown"),
			(
				facts.Taxation(recorded=True, unavailable=facts.TAX_REGIME_APP_TOO_OLD),
				"discount_not_booked_tax_regime_app",
			),
			(
				facts.Taxation(recorded=True, unavailable=facts.TAX_REGIME_APP_FAILED),
				"discount_not_booked_tax_regime_app",
			),
		)
		for taxation, expected in cases:
			with self.subTest(expected=expected, taxation=taxation):
				settings = replace(d.SKR03, taxation=taxation)
				(candidate,) = self.find(d.deposit(1166.20), settings=settings)
				self.assertNotIn("amount_equals_discounted", codes(candidate))
				found = next(item for item in candidate.reasons if item.code == expected)
				self.assertEqual((found.tier, found.as_dict()["params"]), (None, {"date": "2027-01-12"}))

	def test_no_such_reason_for_another_amount_or_after_the_period(self):
		settings = replace(d.SKR03, taxation=facts.Taxation(cash_accounting=True))
		for row in (d.deposit(1166.21), d.deposit(1166.20, date=d.UNTIL + timedelta(days=5))):
			with self.subTest(amount=row.unallocated, date=row.date):
				(candidate,) = self.find(row, settings=settings)
				self.assertNotIn("discount_not_booked_cash_accounting", codes(candidate))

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
		self.assertEqual(candidate.key, (False, True, True, True, False, False, False, True))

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

	def test_the_amount_less_a_discount_whose_period_ended_is_a_reason_that_leaves_the_decision_open(self):
		(candidate,) = self.find(d.deposit(1166.20, date=d.UNTIL + timedelta(days=5)))
		self.assertNotIn("amount_equals_discounted", codes(candidate))
		found = next(
			item for item in candidate.reasons if item.code == "amount_equals_discounted_after_period"
		)
		self.assertEqual(
			(found.tier, found.as_dict()["params"], found.template),
			(
				3,
				{"date": "2027-01-12"},
				"The amount equals the outstanding amount less the early payment discount that ran until "
				"{date}; whether it is still granted is for you to decide.",
			),
		)

	def test_a_purchase_paid_late_less_its_discount_is_found_by_the_amount_alone(self):
		row = replace(d.withdrawal(1154.30, description="Payment"), date=d.UNTIL + timedelta(days=5))
		(candidate,) = ranking.invoice_candidates(row, [d.purchase_19()], (), d.SKR03)
		self.assertEqual(codes(candidate)[0], "amount_equals_discounted_after_period")

	def test_no_reason_after_the_period_for_another_amount_or_a_discount_that_cannot_be_booked(self):
		late = d.UNTIL + timedelta(days=5)
		for row, settings in (
			(d.deposit(1166.21, date=late), d.SKR03),
			(d.deposit(1166.20, date=late), Settings()),
			(d.deposit(1166.20), d.SKR03),
		):
			with self.subTest(amount=row.unallocated, date=row.date):
				(candidate,) = self.find(row, settings=settings)
				self.assertNotIn("amount_equals_discounted_after_period", codes(candidate))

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
		self.assertEqual([item.rank for item in ranked], [1, 1, 1, 2])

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


def names(*entries) -> ranking.NameIndex:
	"""Parties as (party_type, party, party_name, aliases...)."""
	return ranking.NameIndex(
		[facts.PartyNames(entry[0], entry[1], entry[2], tuple(entry[3:])) for entry in entries]
	)


CUSTOMER = ("Customer", "10001", "Example Customer")
PERSON = ("Customer", "10005", "Jana Beispielfrau")


class NameWordsTest(TestCase):
	def test_case_umlauts_diacritics_punctuation_and_order_do_not_count(self):
		self.assertEqual(
			ranking.name_words("Müller-Lüdenscheidt, Jürgen"),
			ranking.name_words("JUERGEN MUELLER LUEDENSCHEIDT"),
		)
		self.assertEqual(ranking.name_words("Strauß"), ranking.name_words("STRAUSS"))
		self.assertEqual(ranking.name_words("Café Élan"), ranking.name_words("cafe elan"))

	def test_legal_forms_titles_and_filler_words_are_dropped(self):
		for text in (
			"Beispiel Bau GmbH & Co. KG",
			"Beispiel Bau UG (haftungsbeschränkt)",
			"Beispiel Bau e.K.",
			"Firma Beispiel und Bau Ltd.",
			"Herr Dr. Beispiel Bau",
		):
			with self.subTest(text=text):
				self.assertEqual(ranking.name_words(text), frozenset({"beispiel", "bau"}))
		self.assertEqual(ranking.name_words("GmbH"), frozenset())

	def test_the_words_as_written_for_the_page_to_mark(self):
		self.assertEqual(
			ranking.written_words("Beispielfrau, Jana", {"jana", "beispielfrau"}), ["Beispielfrau", "Jana"]
		)


class NameMatchTest(TestCase):
	def match(self, counterparty, *party_names):
		return ranking.match_name(counterparty, party_names)

	def test_the_same_words_in_any_order(self):
		found = self.match("BEISPIELFRAU, JANA", "Jana Beispielfrau")
		self.assertEqual((found.code, found.words), ("name_matches", ("BEISPIELFRAU", "JANA")))

	def test_every_word_of_the_party_in_the_counterparty(self):
		self.assertEqual(
			self.match("Jana Beispielfrau Lohn 11/2027", "Jana Beispielfrau").code,
			"party_name_in_counterparty",
		)

	def test_every_word_of_the_counterparty_in_the_party(self):
		self.assertEqual(
			self.match("Beispiel Bau", "Beispiel Bau und Sanierung GmbH").code, "counterparty_name_in_party"
		)

	def test_a_company_with_and_without_its_legal_form(self):
		self.assertEqual(self.match("BEISPIEL BAU GMBH", "Beispiel Bau").code, "name_matches")

	def test_an_umlaut_spelled_out(self):
		self.assertEqual(self.match("MUELLER JUERGEN", "Jürgen Müller").code, "name_matches")

	def test_an_initial_is_weaker(self):
		found = self.match("J. Beispielfrau", "Jana Beispielfrau")
		self.assertEqual((found.code, found.words), ("name_with_initial", ("J", "Beispielfrau")))
		self.assertIsNone(self.match("K. Beispielfrau", "Jana Beispielfrau"))

	def test_the_best_of_several_names_counts(self):
		self.assertEqual(
			self.match("Jana Beispielfrau", "Jana Beispielfrau", "J. Beispielfrau").code, "name_matches"
		)
		self.assertEqual(
			self.match("Jana Beispielfrau", "J. Beispielfrau", "Jana Beispielfrau").code, "name_matches"
		)

	def test_an_alias_counts_like_the_name(self):
		self.assertEqual(
			self.match("BEISPIEL ONLINE", "Example Customer", "Beispiel Online").code, "name_matches"
		)

	def test_no_partial_words_no_similarity_and_no_short_word_alone(self):
		for counterparty, party in (
			("Beispielfrauen", "Jana Beispielfrau"),
			("Beispielfra Jana", "Jana Beispielfrau"),
			("AB", "AB Handel"),
			("", "Jana Beispielfrau"),
			("GmbH", "Beispiel GmbH"),
		):
			with self.subTest(counterparty=counterparty):
				self.assertIsNone(self.match(counterparty, party))


class NameReasonTest(TestCase):
	def ranked(self, row, invoices, index):
		return ranking.candidates(
			row, invoices=invoices, vouchers=[], parties=(), settings=Settings(), names=index
		)

	def test_a_name_alone_is_a_weak_candidate_below_the_iban_and_above_the_date(self):
		self.assertLess(ranking.TIERS["party_iban"], ranking.TIERS["name_matches"])
		self.assertLess(ranking.TIERS["name_matches"], ranking.TIERS["name_with_initial"])
		self.assertLess(ranking.TIERS["name_with_initial"], ranking.TIERS["within_payment_terms"])
		row = data.row(
			description="Payment",
			counterparty_name="Customer, Example",
			counterparty_iban=UNKNOWN,
			unallocated=7.0,
		)
		(item,) = self.ranked(row, [data.sales_invoice()], names(CUSTOMER))
		self.assertEqual(codes(item.candidate), ["name_matches", "within_payment_terms"])
		self.assertTrue(item.weak)
		self.assertEqual(item.candidate.name_words, ("Customer", "Example"))

	def test_a_name_and_the_amount_lead_over_the_amount_alone(self):
		row = data.row(description="Payment", counterparty_name="EXAMPLE CUSTOMER", counterparty_iban=UNKNOWN)
		other = data.sales_invoice(name="RE-2027-0009", party="10009", party_name="Other Party")
		ranked = self.ranked(
			row, [other, data.sales_invoice()], names(CUSTOMER, ("Customer", "10009", "Other Party"))
		)
		self.assertEqual(
			[(item.candidate.name, item.rank, item.unique) for item in ranked],
			[("RE-2027-0003", 1, True), ("RE-2027-0009", 2, False)],
		)
		self.assertEqual(codes(ranked[0].candidate)[:2], ["amount_equals_outstanding", "name_matches"])
		# The name fits another party: the amount alone of this one is no longer evidence of it.
		self.assertEqual(
			codes(ranked[1].candidate),
			["amount_equals_outstanding", "within_payment_terms", "name_of_other_party"],
		)
		self.assertTrue(ranked[1].weak)

	def test_a_name_of_several_parties_is_no_evidence_but_a_note(self):
		index = names(CUSTOMER, ("Supplier", "70009", "Example Customer"))
		row = data.row(
			description="Payment",
			counterparty_name="Example Customer",
			counterparty_iban=UNKNOWN,
			unallocated=7.0,
		)
		self.assertEqual(self.ranked(row, [data.sales_invoice()], index), ())
		(note,) = ranking.notes(row, (), index)
		self.assertEqual(note.code, "name_of_several_parties")
		self.assertEqual(
			dict(note.params),
			{"name": "Example Customer", "parties": "Example Customer (10001), Example Customer (70009)"},
		)
		self.assertEqual(ranking.notes(row, (), names(CUSTOMER)), ())

	def test_the_party_that_fits_best_wins_over_one_that_fits_less(self):
		index = names(("Customer", "1", "Example"), ("Customer", "2", "Example Services"))
		row = data.row(counterparty_name="Example Services GmbH", counterparty_iban=UNKNOWN)
		self.assertEqual(set(index.fits(row)), {("Customer", "2")})
		self.assertEqual(ranking.notes(row, (), index), ())

	def test_a_party_that_shares_a_word_but_does_not_fit_is_left_out(self):
		index = names(("Customer", "3", "Example Trading"))
		self.assertEqual(index.fits(data.row(counterparty_name="Example Services")), {})

	def test_without_a_name_on_the_row_nothing(self):
		for name in (UNKNOWN, ""):
			with self.subTest(name=name):
				self.assertEqual(names(CUSTOMER).fits(data.row(counterparty_name=name)), {})

	def test_vouchers_get_the_name_reason_too(self):
		row = data.row(description="x", counterparty_name="Example Customer", counterparty_iban=UNKNOWN)
		ranked = ranking.candidates(
			row,
			invoices=[],
			vouchers=[data.payment(amount=5.0)],
			parties=(),
			settings=Settings(),
			names=names(CUSTOMER),
		)
		self.assertEqual(codes(ranked[0].candidate), ["name_matches"])

	def test_the_index_pool_brings_the_invoices_of_the_party_the_name_fits(self):
		row = data.row(
			description="x", counterparty_name="Example Customer", counterparty_iban=UNKNOWN, unallocated=7.0
		)
		invoices = [
			data.sales_invoice(),
			data.sales_invoice(name="RE-2027-0100", party="10100", party_name="Nobody"),
		]
		index = ranking.InvoiceIndex(invoices, Settings())
		ranked = ranking.candidates(
			row, invoices=index, vouchers=[], parties=(), settings=Settings(), names=names(CUSTOMER)
		)
		self.assertEqual([item.candidate.name for item in ranked], ["RE-2027-0003"])
		strong = ranking.candidates(
			row,
			invoices=index,
			vouchers=[],
			parties=(),
			settings=Settings(),
			names=names(CUSTOMER),
			strong_only=True,
		)
		self.assertEqual(strong, ())


class DatedAfterThePaymentTest(TestCase):
	"""An invoice dated after the bank date did not exist when the money moved: its due date is no evidence, its
	sentence says so, and it ranks below every candidate that existed at the payment."""

	def test_no_term_for_an_invoice_written_after_the_payment(self):
		row = data.row(description="RE-2027-0003")
		later = data.sales_invoice(
			posting_date=row.date + timedelta(days=20), due_date=row.date + timedelta(days=50)
		)
		(item,) = ranking.candidates(
			row, invoices=[later], vouchers=[], parties=data.PARTIES, settings=Settings()
		)
		self.assertNotIn("within_payment_terms", codes(item.candidate))
		self.assertIn("dated_after_payment", codes(item.candidate))

	def test_the_invoice_date_of_a_purchase_counts(self):
		row = data.row(
			deposit=0, withdrawal=595.0, unallocated=595.0, description="4711", counterparty_iban=UNKNOWN
		)
		booked_later = data.purchase_invoice(
			posting_date=row.date + timedelta(days=5), invoice_date=row.date - timedelta(days=3)
		)
		(item,) = ranking.candidates(
			row, invoices=[booked_later], vouchers=[], parties=(), settings=Settings()
		)
		self.assertIn("within_payment_terms", codes(item.candidate))
		self.assertNotIn("dated_after_payment", codes(item.candidate))

	def test_it_ranks_below_the_invoices_that_existed(self):
		row = data.row(description="RE-2027-0003 RE-2027-0001", unallocated=999.0)
		later = data.sales_invoice(posting_date=row.date + timedelta(days=3))
		earlier = data.sales_invoice(
			name="RE-2027-0001", posting_date=row.date - timedelta(days=40), due_date=None
		)
		ranked = ranking.candidates(
			row, invoices=[later, earlier], vouchers=[], parties=data.PARTIES, settings=Settings()
		)
		self.assertEqual([item.candidate.name for item in ranked], ["RE-2027-0001", "RE-2027-0003"])
		self.assertEqual([item.rank for item in ranked], [1, 2])


class DatesOfACandidateTest(TestCase):
	def test_the_invoice_date_the_due_date_and_whether_it_is_an_opening_item(self):
		row = data.row(deposit=0, withdrawal=595.0, unallocated=595.0, description="4711")
		invoice = data.purchase_invoice(invoice_date=date(2026, 11, 3), opening=True)
		(item,) = ranking.candidates(row, invoices=[invoice], vouchers=[], parties=(), settings=Settings())
		candidate = item.candidate
		self.assertEqual(
			(candidate.date, candidate.invoice_date, candidate.due_date, candidate.opening),
			(date(2027, 1, 5), date(2026, 11, 3), date(2027, 1, 19), True),
		)


class NothingFoundTest(TestCase):
	"""What was looked for and not found, for a row without a strong candidate: the most specific first."""

	def explain(self, row, invoices, parties=data.PARTIES, names=None):
		return [
			(note.code, dict(note.params))
			for note in ranking.explain(row, ranking.InvoiceIndex(invoices, Settings()), parties, names)
		]

	def test_no_party_by_iban_or_by_name(self):
		row = data.row(counterparty_iban=data.OTHER_IBAN, counterparty_name="Somebody Else")
		self.assertEqual(
			self.explain(row, [data.sales_invoice(outstanding=5.0)], names=names(CUSTOMER)),
			[("no_party", {"iban": "DE76 1234 5678 0000 0000 06", "name": "Somebody Else"})],
		)

	def test_the_party_has_no_open_invoice(self):
		self.assertEqual(
			self.explain(data.row(), []),
			[("party_without_open_items", {"party": "Example Customer (10001)", "kind": "sales invoice"})],
		)

	def test_a_party_whose_name_is_its_id_is_named_by_its_id_alone(self):
		parties = (replace(data.CUSTOMER_ACCOUNT, party_name="10001"),)
		invoice = data.purchase_invoice(party="10001", party_type="Customer", party_name="10001")
		self.assertEqual(
			self.explain(data.row(), [invoice], parties=parties),
			[("party_only_other_direction", {"party": "10001", "kind": "sales invoice"})],
		)

	def test_the_party_has_only_invoices_of_the_other_direction(self):
		invoice = data.purchase_invoice(party="10001", party_type="Customer", party_name="Example Customer")
		self.assertEqual(
			self.explain(data.row(), [invoice]),
			[("party_only_other_direction", {"party": "Example Customer (10001)", "kind": "sales invoice"})],
		)

	def test_open_items_of_the_party_but_none_with_this_amount_with_the_nearest(self):
		invoices = [
			data.sales_invoice(name=f"RE-{n}", outstanding=amount)
			for n, amount in enumerate((10.0, 1180.0, 1300.0, 5000.0))
		]
		self.assertEqual(
			self.explain(data.row(), invoices),
			[
				(
					"no_open_item_of_this_amount",
					{
						"party": "Example Customer (10001)",
						"count": "4",
						"amount": "1190.00",
						"nearest": "1180.00, 1300.00, 10.00",
					},
				)
			],
		)

	def test_the_amount_matches_invoices_of_other_parties_only(self):
		invoices = [
			data.sales_invoice(outstanding=5.0),
			data.sales_invoice(name="RE-9", party="10009", party_name="Other Party"),
		]
		notes = self.explain(data.row(), invoices)
		self.assertEqual(
			notes[1], ("amount_of_other_parties", {"amount": "1190.00", "invoices": "RE-9 (Other Party)"})
		)
		self.assertEqual(len(notes), 2)

	def test_invoices_of_the_party_left_out_because_they_are_dated_after_the_window(self):
		row = data.row()
		late = data.sales_invoice(posting_date=row.date + timedelta(days=60))
		self.assertEqual(
			self.explain(row, [late])[-1],
			(
				"invoices_dated_after_window",
				{"party": "Example Customer (10001)", "invoices": "RE-2027-0003", "days": "31"},
			),
		)

	def test_the_name_finds_the_party_when_the_iban_does_not(self):
		row = data.row(counterparty_iban=UNKNOWN, counterparty_name="Example Customer")
		self.assertEqual(
			[code for code, _ in self.explain(row, [], parties=(), names=names(CUSTOMER))],
			["party_without_open_items"],
		)

	def test_at_most_three_notes(self):
		invoices = [
			data.sales_invoice(outstanding=5.0),
			data.sales_invoice(name="RE-9", party="10009", party_name="Other Party"),
		]
		invoices.append(data.sales_invoice(name="RE-10", posting_date=date(2027, 6, 1)))
		self.assertLessEqual(len(self.explain(data.row(), invoices)), 3)

	def test_nothing_to_say_about_the_party_when_an_invoice_has_the_amount(self):
		self.assertEqual(self.explain(data.row(), [data.sales_invoice()]), [])


class PatternMatcherTest(TestCase):
	"""The workbench reads a pattern of the settings with the family's linear matcher, ignoring case, as the rules
	of Automatisierungsbote read it."""

	def test_a_number_is_found_whatever_its_case_and_never_by_backtracking(self):
		self.assertEqual(
			ranking.numbers_of_pattern(["Zahlung re-2027-0001 und RE-2027-0002"], r"RE-\d{4}-\d{4}"),
			["re-2027-0001", "RE-2027-0002"],
		)
		started = time.monotonic()
		self.assertEqual(ranking.numbers_of_pattern(["1" * 140], r"\d*\d*\d*\d*\d*\d*x"), [])
		self.assertLess(time.monotonic() - started, 2.0)


ORDINARY_PATTERNS = (
	r"RE-\d{4}-\d{4}",
	r"ACC-SINV-\d{4}-\d{5}",
	r"\d{5,}",
	r"\d{6}",
	r"RE\d+",
	r"RE ?\d+",
	r"INV/\d{4}/\d{2}",
	r"[A-Z]{2}-\d{4}",
	r"\d{4}-\d{3}",
	r"R\d{3,6}",
	r"AR-\d+|RE-\d+",
	r"K\d{4}[A-Z]",
	r"\d{3}/\d{3}",
)
ORDINARY_TEXTS = (
	"Zahlung RE-2027-0042 vielen Dank",
	"SVWZ+ACC-SINV-2027-00017 EREF+NOTPROVIDED",
	"Kundennr 123456 Rechnung 654321",
	"RE4711 und RE 4712",
	"Ref INV/2027/01 Zahlung",
	"Beleg AB-1234, AB-5678",
	"Auftrag 2027-001 Teil 2",
	"Rechnung R12345 Mahnung R99",
	"AR-17 und RE-18",
	"Kunde K1234X Vertrag 77",
	"Akte 123/456 Abschlag",
	"Gutschrift zu RE-2027-0042 und RE-2027-0043",
	"Mueller GmbH Rechnung 2027-104",
	"Miete Januar 2027 Objekt 12",
	"Lastschrift Mandat M-0042 Rechnung 00042",
	"Abschlag 3 von 12 Vertrag 556677",
	"Re-Nr. RE-2026-1001 Kd-Nr. 4711",
	"Bestellung 445566 Lieferung 2",
	"Vielen Dank fuer Ihren Einkauf",
	"Beitrag Q1 2027 Mitglied 1200345",
)


class OrdinaryNumbersTest(TestCase):
	"""For ordinary patterns and texts the workbench finds the numbers it found with Python's regular expressions
	before, ignoring case: the change of the matcher changes no ordinary result."""

	def test_the_numbers_of_ordinary_texts_are_those_found_before(self):
		for pattern in ORDINARY_PATTERNS:
			for text in ORDINARY_TEXTS:
				with self.subTest(pattern=pattern, text=text):
					before = [
						match.group()
						for match in re.finditer(rf"(?<![^\W_])(?:{pattern})(?![^\W_])", text, re.IGNORECASE)
						if match.group()
					]
					self.assertEqual(ranking.numbers_of_pattern([text], pattern), list(dict.fromkeys(before)))


class TextNotSearchedTest(TestCase):
	"""A text a pattern of the settings cannot search: the numbers of that form in it are unknown, which a note says."""

	def test_a_text_too_long_for_the_pattern_gets_a_note(self):
		row = data.row(description="RE-2027-0001 " + "x" * safe_pattern.MAX_SEARCHED)
		for settings in (
			Settings(sales_invoice_pattern=r"RE-\d{4}-\d{4}"),
			Settings(purchase_invoice_pattern=r"\d{5,}"),
		):
			with self.subTest(settings=settings):
				(note,) = ranking.notes(row, (), None, settings)
				self.assertEqual(
					(note.code, dict(note.params), note.tier),
					("text_not_searched", {"limit": str(safe_pattern.MAX_SEARCHED)}, None),
				)

	def test_no_note_for_a_short_text_or_without_a_pattern(self):
		long_row = data.row(description="x" * (safe_pattern.MAX_SEARCHED + 1))
		self.assertEqual(ranking.notes(long_row, (), None, Settings()), ())
		self.assertEqual(ranking.notes(long_row, ()), ())
		self.assertEqual(
			ranking.notes(data.row(), (), None, Settings(sales_invoice_pattern=r"RE-\d{4}-\d{4}")), ()
		)
