"""The early payment discount, without a bench: the six worked examples and the test cases of the treatment in
docs/reconciliation.md with their exact amounts, every refusal, the rounding and the deduction lines."""

import dataclasses
from datetime import timedelta
from decimal import Decimal
from unittest import TestCase

from bankbote.reconciliation import allocation, discount, facts, money
from bankbote.reconciliation.allocation import Adjustment
from bankbote.reconciliation.facts import (
	AGREED_CONSIDERATION,
	AMOUNT,
	GRANTED,
	NO_TAX_REGIME_APP,
	RECEIVED,
	RECEIVED_CONSIDERATION,
	DiscountAccount,
	InvoiceTax,
	Settings,
	Taxation,
)
from bankbote.tests import discount_data as d
from bankbote.tests import reconciliation_data as data
from bankbote.tests.test_reconciliation_facts import first_covering

COST_CENTER = "Main - EX"


def lines(settlement: discount.Settlement, direction: str = "in") -> list[tuple[str, str]]:
	return [
		(line.account, money.text(line.amount))
		for line in discount.deduction_lines(
			settlement.allocation, direction=direction, cost_center=COST_CENTER
		)
	]


def refusals(settlement: discount.Settlement) -> list[tuple[str, dict]]:
	return [(refusal.code, dict(refusal.params)) for refusal in settlement.refusals]


def named(name: str, invoice):
	return dataclasses.replace(invoice, name=name)


def settled(settlement: discount.Settlement) -> list[tuple[str, Decimal, Decimal]]:
	return [(s.invoice.name, s.allocated, s.remainder) for s in settlement.allocation.shares]


class WorkedExampleTest(TestCase):
	def test_example_1_a_sale_of_1190_at_19_percent_with_2_percent(self):
		settlement = discount.settle(d.deposit(1166.20), [d.sale_19()], d.SKR03)
		self.assertEqual(lines(settlement), [(d.GRANTED_19, "20.00"), (d.OUTPUT_19, "3.80")])
		self.assertEqual(settled(settlement), [("RE-2027-0003", Decimal("1166.20"), 0)])
		self.assertEqual(settlement.allocation.shares[0].settled, Decimal(1190))
		self.assertEqual(settlement.allocation.unallocated, 0)
		(item,) = settlement.discounts
		self.assertEqual((item.amount, item.until), (Decimal("23.80"), d.UNTIL))
		self.assertEqual(settlement.refusals, ())

	def test_example_2_a_purchase_of_1190_at_19_percent_with_3_percent(self):
		settlement = discount.settle(d.withdrawal(1154.30), [d.purchase_19()], d.SKR03)
		self.assertEqual(lines(settlement, "out"), [(d.RECEIVED_19, "-30.00"), (d.INPUT_19, "-5.70")])
		self.assertEqual(settled(settlement), [("ACC-PINV-2027-00011", Decimal("1154.30"), 0)])

	def test_example_3_a_sale_with_19_and_7_percent(self):
		settlement = discount.settle(d.deposit(897.68), [d.sale_19_and_7()], d.SKR03)
		self.assertEqual(
			lines(settlement),
			[(d.GRANTED_19, "10.00"), (d.OUTPUT_19, "1.90"), (d.GRANTED_7, "6.00"), (d.OUTPUT_7, "0.42")],
		)
		(item,) = settlement.discounts
		self.assertEqual(item.amount, Decimal("18.32"))
		self.assertEqual(
			[(part.group.key, part.group.rate, part.amount, part.net, part.tax) for part in item.parts],
			[
				(d.OUTPUT_19, 19, Decimal("11.90"), Decimal("10.00"), Decimal("1.90")),
				(d.OUTPUT_7, 7, Decimal("6.42"), Decimal("6.00"), Decimal("0.42")),
			],
		)

	def test_example_4_reverse_charge_books_the_net_part_on_the_line_and_corrects_both_taxes(self):
		settlement = discount.settle(d.withdrawal(980.0), [d.reverse_charge()], d.SKR03)
		self.assertEqual(
			lines(settlement, "out"),
			[(d.CONSTRUCTION, "-20.00"), (d.INPUT_13B, "-3.80"), (d.OUTPUT_13B, "3.80")],
		)
		(item,) = settlement.discounts
		((part),) = item.parts
		self.assertEqual((part.group.key, part.net, part.tax), (d.OUTPUT_13B, Decimal(20), Decimal("3.80")))
		self.assertTrue(part.group.cancels_out)
		self.assertEqual(settled(settlement), [("ACC-PINV-2027-00011", Decimal(980), 0)])

	def test_example_5_two_invoices_of_one_payment_one_with_a_discount(self):
		other = named(
			"RE-2027-0004",
			d.invoice(
				grand_total=595.0,
				taxes=(InvoiceTax(d.OUTPUT_19, 19),),
				items=(d.line(d.REVENUE_19, 500.0, (0, 19, 95.0)),),
				terms=(d.term(0, 595.0, None),),
			),
		)
		settlement = discount.settle(d.deposit(1761.20), [d.sale_19(), other], d.SKR03)
		self.assertEqual(lines(settlement), [(d.GRANTED_19, "20.00"), (d.OUTPUT_19, "3.80")])
		self.assertEqual(
			settled(settlement),
			[("RE-2027-0003", Decimal("1166.20"), 0), ("RE-2027-0004", Decimal(595), 0)],
		)
		self.assertEqual([item.invoice.name for item in settlement.discounts], ["RE-2027-0003"])

	def test_example_5_with_an_expired_discount_on_the_second_invoice(self):
		expired = named("RE-2027-0004", d.sale_19(net=500.0, tax=95.0, until=d.UNTIL - timedelta(days=1)))
		settlement = discount.settle(d.deposit(1785.0 - 23.80), [d.sale_19(), expired], d.SKR03)
		self.assertEqual(lines(settlement), [(d.GRANTED_19, "20.00"), (d.OUTPUT_19, "3.80")])
		self.assertEqual(settlement.refusals, ())
		self.assertEqual([s.remainder for s in settlement.allocation.shares], [0, 0])

	def test_example_6_and_t10_the_cent_left_over_goes_to_the_larger_remainder(self):
		settlement = discount.settle(d.deposit(20.06), [d.rounding()], d.SKR03)
		self.assertEqual(
			lines(settlement),
			[(d.GRANTED_19, "0.17"), (d.OUTPUT_19, "0.03"), (d.GRANTED_7, "0.20"), (d.OUTPUT_7, "0.01")],
		)
		(item,) = settlement.discounts
		self.assertEqual(item.amount, Decimal("0.41"))
		self.assertEqual([part.amount for part in item.parts], [Decimal("0.20"), Decimal("0.21")])


class TestCaseListTest(TestCase):
	def test_t04_a_purchase_at_7_percent(self):
		invoice = d.invoice(
			grand_total=107.0,
			taxes=(InvoiceTax(d.INPUT_7, 7),),
			items=(d.line(d.GOODS_7, 100.0, (0, 7, 7.0)),),
			purchase=True,
		)
		settlement = discount.settle(d.withdrawal(104.86), [invoice], d.SKR03)
		self.assertEqual(settlement.discounts[0].amount, Decimal("2.14"))
		self.assertEqual(lines(settlement, "out"), [(d.RECEIVED_7, "-2.00"), (d.INPUT_7, "-0.14")])

	def test_t06_an_intra_community_acquisition(self):
		invoice = d.invoice(
			grand_total=1000.0,
			taxes=(
				InvoiceTax(d.INPUT_ACQUISITION, 19),
				InvoiceTax(d.OUTPUT_ACQUISITION, 19, deduct=True),
			),
			items=(d.line(d.ACQUISITION, 1000.0, (0, 19, 190.0), (1, 19, 190.0)),),
			purchase=True,
		)
		settlement = discount.settle(d.withdrawal(980.0), [invoice], d.SKR03)
		self.assertEqual(
			lines(settlement, "out"),
			[
				(d.RECEIVED_ACQUISITION, "-20.00"),
				(d.INPUT_ACQUISITION, "-3.80"),
				(d.OUTPUT_ACQUISITION, "3.80"),
			],
		)

	def test_t06_also_when_the_acquisition_tax_is_a_row_with_a_negative_rate(self):
		invoice = d.invoice(
			grand_total=1000.0,
			taxes=(InvoiceTax(d.INPUT_ACQUISITION, 19), InvoiceTax(d.OUTPUT_ACQUISITION, -19)),
			items=(d.line(d.ACQUISITION, 1000.0, (0, 19, 190.0), (1, -19, -190.0)),),
			purchase=True,
		)
		settlement = discount.settle(d.withdrawal(980.0), [invoice], d.SKR03)
		self.assertEqual(
			lines(settlement, "out"),
			[
				(d.RECEIVED_ACQUISITION, "-20.00"),
				(d.INPUT_ACQUISITION, "-3.80"),
				(d.OUTPUT_ACQUISITION, "3.80"),
			],
		)

	def test_t07_an_intra_community_supply_without_tax(self):
		invoice = d.invoice(grand_total=1000.0, items=(d.line(d.REVENUE_EU_SUPPLY, 1000.0),))
		settlement = discount.settle(d.deposit(980.0), [invoice], d.SKR03)
		self.assertEqual(lines(settlement), [(d.GRANTED_EU_SUPPLY, "20.00")])

	def test_t07_a_tax_row_of_0_percent_counts_as_no_tax(self):
		invoice = d.invoice(
			grand_total=1000.0,
			taxes=(InvoiceTax(d.OUTPUT_19, 19),),
			items=(d.line(d.REVENUE_EU_SUPPLY, 1000.0, (0, 0, 0)),),
		)
		settlement = discount.settle(d.deposit(980.0), [invoice], d.SKR03)
		self.assertEqual(lines(settlement), [(d.GRANTED_EU_SUPPLY, "20.00")])

	def test_t09_two_invoices_with_a_discount_are_added_before_the_split(self):
		first = d.sale_19(net=50.0, tax=9.5)
		second = named("RE-2027-0004", d.sale_19(net=50.0, tax=9.5))
		settlement = discount.settle(d.deposit(116.62), [first, second], d.SKR03)
		self.assertEqual([item.amount for item in settlement.discounts], [Decimal("1.19"), Decimal("1.19")])
		self.assertEqual(lines(settlement), [(d.GRANTED_19, "2.00"), (d.OUTPUT_19, "0.38")])
		self.assertEqual(
			[(part.net, part.tax) for item in settlement.discounts for part in item.parts],
			[(Decimal("1.00"), Decimal("0.19")), (Decimal("1.00"), Decimal("0.19"))],
		)

	def test_t11_on_equal_remainders_the_cent_goes_to_the_higher_rate(self):
		invoice = d.invoice(
			grand_total=119.0,
			taxes=(InvoiceTax(d.OUTPUT_19, 19), InvoiceTax(d.OUTPUT_7, 7)),
			items=(
				d.line(d.REVENUE_7, 55.61, (1, 7, 3.89)),
				d.line(d.REVENUE_19, 50.0, (0, 19, 9.5)),
			),
			discount=3,
		)
		settlement = discount.settle(d.deposit(115.43), [invoice], d.SKR03)
		(item,) = settlement.discounts
		self.assertEqual(item.amount, Decimal("3.57"))
		self.assertEqual(
			[(part.group.rate, part.amount) for part in item.parts],
			[(19, Decimal("1.79")), (7, Decimal("1.78"))],
		)

	def test_t12_a_discount_as_an_amount(self):
		invoice = d.sale_19(net=500.0, tax=95.0, discount=10, discount_type=AMOUNT)
		settlement = discount.settle(d.deposit(585.0), [invoice], d.SKR03)
		self.assertEqual(lines(settlement), [(d.GRANTED_19, "8.40"), (d.OUTPUT_19, "1.60")])

	def test_t13_after_the_period_the_amount_less_the_discount_is_a_partial_payment(self):
		"""Unless the person accepts the discount, which the refusal offers (AfterThePeriodTest)."""
		row = d.deposit(1166.20, date=d.UNTIL + timedelta(days=1))
		settlement = discount.settle(row, [d.sale_19()], d.SKR03)
		self.assertEqual(lines(settlement), [])
		self.assertEqual(settled(settlement), [("RE-2027-0003", Decimal("1166.20"), Decimal("23.80"))])
		self.assertEqual(
			refusals(settlement),
			[
				(
					"discount_period_ended_offered",
					{"invoice": "RE-2027-0003", "date": "2027-01-12", "discount": "23.80"},
				)
			],
		)

	def test_t14_the_last_day_of_the_period_is_in_time(self):
		settlement = discount.settle(d.deposit(1166.20, date=d.UNTIL), [d.sale_19()], d.SKR03)
		self.assertEqual(lines(settlement), [(d.GRANTED_19, "20.00"), (d.OUTPUT_19, "3.80")])

	def test_t15_without_a_discount_account_for_7_percent_the_invoice_gets_none(self):
		settings = Settings(discount_accounts=tuple(r for r in d.SKR03_TABLE if r.tax_account != d.OUTPUT_7))
		settlement = discount.settle(d.deposit(897.68), [d.sale_19_and_7()], settings)
		self.assertEqual(lines(settlement), [])
		self.assertEqual(
			refusals(settlement),
			[("discount_no_account", {"invoice": "RE-2027-0003", "account": d.OUTPUT_7})],
		)

	def test_t16_half_of_the_amount_less_the_discount_is_a_partial_payment(self):
		settlement = discount.settle(d.deposit(583.10), [d.sale_19()], d.SKR03)
		self.assertEqual(lines(settlement), [])
		self.assertEqual(settled(settlement), [("RE-2027-0003", Decimal("583.10"), Decimal("606.90"))])
		self.assertEqual(
			refusals(settlement),
			[("discount_partial_payment", {"invoice": "RE-2027-0003", "discount": "23.80"})],
		)

	def test_t17_an_invoice_with_a_credit_note_gets_no_discount(self):
		invoice = d.sale_19(outstanding=1071.0, credited=119.0)
		settlement = discount.settle(d.deposit(1047.20), [invoice], d.SKR03)
		self.assertEqual(lines(settlement), [])
		self.assertEqual(refusals(settlement), [("discount_after_credit_note", {"invoice": "RE-2027-0003"})])

	def test_t18_a_discount_already_taken_is_not_taken_again(self):
		invoice = d.sale_19(terms=(d.term(2, 1190.0, discounted_amount=3.8),))
		self.assertEqual(refused(invoice), ("discount_already_taken", {"invoice": "RE-2027-0003"}))

	def test_t19_two_discount_terms_get_no_discount(self):
		invoice = d.sale_19(terms=(d.term(3, 595.0), d.term(2, 595.0, d.UNTIL + timedelta(days=7))))
		self.assertEqual(refused(invoice), ("discount_several_terms", {"invoice": "RE-2027-0003"}))

	def test_t20_a_discount_on_the_whole_invoice_takes_the_net_amount_after_it(self):
		invoice = d.sale_19(net=900.0, tax=171.0)
		settlement = discount.settle(d.deposit(1049.58), [invoice], d.SKR03)
		self.assertEqual(lines(settlement), [(d.GRANTED_19, "18.00"), (d.OUTPUT_19, "3.42")])

	def test_t21_an_invoice_in_another_currency_gets_no_discount(self):
		invoice = d.sale_19(invoice_values={"currency": "USD"})
		self.assertEqual(refused(invoice), ("discount_foreign_currency", {"invoice": "RE-2027-0003"}))

	def test_t22_reverse_charge_on_an_ordinary_expense_account_gets_no_discount(self):
		self.assertEqual(
			refused(d.reverse_charge(item_account=d.OTHER_COSTS)),
			("discount_not_reverse_charge", {"invoice": "ACC-PINV-2027-00011", "account": d.OTHER_COSTS}),
		)

	def test_t29_the_first_three_with_skr04(self):
		def skr04_sale(**values):
			return d.invoice(
				grand_total=1190.0,
				taxes=(InvoiceTax(d.SKR04_OUTPUT_19, 19),),
				items=(d.line(d.SKR04_REVENUE_19, 1000.0, (0, 19, 190.0)),),
				**values,
			)

		settlement = discount.settle(d.deposit(1166.20), [skr04_sale()], d.SKR04)
		self.assertEqual(lines(settlement), [(d.SKR04_GRANTED_19, "20.00"), (d.SKR04_OUTPUT_19, "3.80")])
		purchase = d.invoice(
			grand_total=1190.0,
			taxes=(InvoiceTax(d.SKR04_INPUT_19, 19),),
			items=(d.line(d.SKR04_GOODS_19, 1000.0, (0, 19, 190.0)),),
			discount=3,
			purchase=True,
		)
		settlement = discount.settle(d.withdrawal(1154.30), [purchase], d.SKR04)
		self.assertEqual(
			lines(settlement, "out"), [(d.SKR04_RECEIVED_19, "-30.00"), (d.SKR04_INPUT_19, "-5.70")]
		)
		mixed = d.invoice(
			grand_total=916.0,
			taxes=(InvoiceTax(d.SKR04_OUTPUT_19, 19), InvoiceTax(d.SKR04_OUTPUT_7, 7)),
			items=(
				d.line(d.SKR04_REVENUE_19, 500.0, (0, 19, 95.0)),
				d.line(d.SKR04_REVENUE_7, 300.0, (1, 7, 21.0)),
			),
		)
		settlement = discount.settle(d.deposit(897.68), [mixed], d.SKR04)
		self.assertEqual(
			lines(settlement),
			[
				(d.SKR04_GRANTED_19, "10.00"),
				(d.SKR04_OUTPUT_19, "1.90"),
				(d.SKR04_GRANTED_7, "6.00"),
				(d.SKR04_OUTPUT_7, "0.42"),
			],
		)


VAT_TAXATION = {
	AGREED_CONSIDERATION: "Agreed Consideration",
	RECEIVED_CONSIDERATION: "Received Consideration",
}


def row(start, end, answer: str) -> dict:
	"""A row of ERP-Germany's tax regime from ``start`` to ``end`` taxed as ``answer``."""
	return {"from_date": start, "to_date": end, "vat_taxation": VAT_TAXATION[answer]}


def refused(invoice) -> tuple[str, dict]:
	"""Why the invoice allows no discount on the last day of its period."""
	result = discount.offer(invoice, d.UNTIL, d.SKR03)
	assert isinstance(result, discount.Refusal), result
	return result.code, dict(result.params)


class RefusalTest(TestCase):
	def taxed(self, answer: str, day=d.UNTIL) -> Settings:
		return dataclasses.replace(
			d.SKR03, taxation=Taxation(rows=(row(day, day, answer),), regime_on=first_covering, recorded=True)
		)

	def test_a_company_marked_as_taxed_on_payments_received_on_a_site_without_erp_germany_gets_no_discount(
		self,
	):
		settings = dataclasses.replace(d.SKR03, taxation=Taxation(cash_accounting=True))
		result = discount.offer(d.sale_19(), d.UNTIL, settings)
		self.assertEqual(
			(result.code, dict(result.params)), ("discount_cash_accounting", {"invoice": "RE-2027-0003"})
		)

	def test_a_company_taxed_on_payments_received_on_the_bank_date_gets_no_discount(self):
		result = discount.offer(d.sale_19(), d.UNTIL, self.taxed(RECEIVED_CONSIDERATION))
		self.assertEqual(
			(result.code, dict(result.params)),
			("discount_received_consideration", {"invoice": "RE-2027-0003", "date": d.UNTIL.isoformat()}),
		)

	def test_an_erp_germany_too_old_or_failed_gets_no_discount_and_says_which(self):
		cases = (
			(facts.TAX_REGIME_APP_TOO_OLD, ("discount_tax_regime_app_too_old", {"invoice": "RE-2027-0003"})),
			(
				facts.TAX_REGIME_APP_FAILED,
				("discount_tax_regime_app_failed", {"invoice": "RE-2027-0003", "date": d.UNTIL.isoformat()}),
			),
		)
		for answer, expected in cases:
			with self.subTest(answer=answer):
				settings = dataclasses.replace(d.SKR03, taxation=Taxation(recorded=True, unavailable=answer))
				result = discount.offer(d.sale_19(), d.UNTIL, settings)
				self.assertEqual((result.code, dict(result.params)), expected)

	def test_a_bank_date_without_a_known_tax_regime_gets_no_discount(self):
		settings = self.taxed(AGREED_CONSIDERATION, day=d.UNTIL - timedelta(days=1))
		result = discount.offer(d.sale_19(), d.UNTIL, settings)
		self.assertEqual(
			(result.code, dict(result.params)),
			("discount_taxation_unknown", {"invoice": "RE-2027-0003", "date": d.UNTIL.isoformat()}),
		)

	def test_taxation_on_agreed_consideration_on_the_bank_date_allows_the_discount(self):
		self.assertIsInstance(
			discount.offer(d.sale_19(), d.UNTIL, self.taxed(AGREED_CONSIDERATION)), discount.Offer
		)

	def test_received_consideration_on_another_day_does_not_count(self):
		settings = dataclasses.replace(
			d.SKR03,
			taxation=Taxation(
				rows=(
					row(d.UNTIL - timedelta(days=30), d.UNTIL - timedelta(days=1), RECEIVED_CONSIDERATION),
					row(d.UNTIL, None, AGREED_CONSIDERATION),
				),
				regime_on=first_covering,
				recorded=True,
			),
		)
		self.assertIsInstance(discount.offer(d.sale_19(), d.UNTIL, settings), discount.Offer)

	def test_without_the_app_and_without_the_mark_the_discount_is_offered_as_before(self):
		self.assertEqual(d.SKR03.taxation.on(d.UNTIL), NO_TAX_REGIME_APP)
		self.assertIsInstance(discount.offer(d.sale_19(), d.UNTIL, d.SKR03), discount.Offer)

	def test_a_term_without_a_last_day(self):
		invoice = d.sale_19(until=None)
		self.assertEqual(refused(invoice), ("discount_without_date", {"invoice": "RE-2027-0003"}))

	def test_an_invoice_paid_in_part_before(self):
		invoice = d.sale_19(outstanding=1000.0)
		self.assertEqual(refused(invoice), ("discount_after_payment", {"invoice": "RE-2027-0003"}))

	def test_an_invoice_in_instalments(self):
		invoice = d.sale_19(terms=(d.term(2, 595.0), d.term(0, 595.0, None)))
		self.assertEqual(refused(invoice), ("discount_instalments", {"invoice": "RE-2027-0003"}))

	def test_a_rounded_total(self):
		invoice = d.sale_19(rounding_adjustment=0.4)
		self.assertEqual(refused(invoice), ("discount_rounded_total", {"invoice": "RE-2027-0003"}))

	def test_t20_a_cash_or_non_trade_discount_on_the_invoice(self):
		invoice = d.sale_19(cash_discount=True)
		self.assertEqual(refused(invoice), ("discount_on_cash_discount", {"invoice": "RE-2027-0003"}))

	def test_tax_withheld(self):
		invoice = d.sale_19(withholding_tax=True)
		self.assertEqual(refused(invoice), ("discount_withholding_tax", {"invoice": "RE-2027-0003"}))

	def test_a_tax_row_not_on_the_net_total_or_for_the_valuation(self):
		for tax in (
			InvoiceTax(d.OUTPUT_19, 19, charge_type="Actual"),
			InvoiceTax(d.OUTPUT_19, 19, charge_type="On Previous Row Total"),
			InvoiceTax(d.OUTPUT_19, 19, category="Valuation and Total"),
			InvoiceTax(d.OUTPUT_19, 19, category="Valuation"),
		):
			with self.subTest(tax=tax):
				invoice = d.invoice(
					grand_total=1190.0, taxes=(tax,), items=(d.line(d.REVENUE_19, 1000.0, (0, 19, 190.0)),)
				)
				self.assertEqual(
					refused(invoice),
					("discount_tax_row_kind", {"invoice": "RE-2027-0003", "account": d.OUTPUT_19}),
				)

	def test_taxes_on_a_line_that_cannot_be_split(self):
		deduct = InvoiceTax(d.OUTPUT_13B, 19, deduct=True)
		for taxes, charged, total, account in (
			((deduct,), ((0, 19, 190.0),), 810.0, d.OUTPUT_13B),
			((InvoiceTax(d.OUTPUT_19, -19),), ((0, -19, -190.0),), 810.0, d.OUTPUT_19),
			(
				(InvoiceTax(d.OUTPUT_19, 19), InvoiceTax(d.OUTPUT_7, 7)),
				((0, 19, 190.0), (1, 7, 70.0)),
				1260.0,
				d.OUTPUT_7,
			),
			(
				(InvoiceTax(d.INPUT_13B, 19), InvoiceTax(d.OUTPUT_13B, 7, deduct=True)),
				((0, 19, 190.0), (1, 7, 70.0)),
				1120.0,
				d.OUTPUT_13B,
			),
			(
				(InvoiceTax(d.INPUT_13B, 19), deduct, InvoiceTax(d.OUTPUT_7, 7)),
				((0, 19, 190.0), (1, 19, 190.0), (2, 7, 70.0)),
				1070.0,
				d.OUTPUT_7,
			),
		):
			with self.subTest(account=account, rows=len(taxes)):
				invoice = d.invoice(
					grand_total=total,
					taxes=taxes,
					items=(d.line(d.GOODS_19, 1000.0, *charged),),
					purchase=True,
				)
				self.assertEqual(
					refused(invoice),
					("discount_mixed_taxes", {"invoice": "ACC-PINV-2027-00011", "account": account}),
				)

	def test_two_rates_on_one_tax_account(self):
		invoice = d.invoice(
			grand_total=1249.0,
			taxes=(InvoiceTax(d.OUTPUT_19, 19),),
			items=(
				d.line(d.REVENUE_19, 500.0, (0, 19, 95.0)),
				d.line(d.REVENUE_7, 500.0, (0, 7, 35.0)),
				d.line(d.REVENUE_19, 100.0, (0, 19, 19.0)),
			),
		)
		self.assertEqual(
			refused(invoice), ("discount_mixed_taxes", {"invoice": "RE-2027-0003", "account": d.OUTPUT_19})
		)

	def test_lines_that_do_not_add_up_to_the_total(self):
		for items, total in (
			((d.line(d.REVENUE_19, 1000.0, (0, 19, 190.0)),), 1190.01),
			(
				(
					d.line(d.REVENUE_19, 1100.0, (0, 19, 209.0)),
					d.line(d.REVENUE_EU_SUPPLY, -100.0),
				),
				1209.0,
			),
		):
			with self.subTest(total=total):
				invoice = d.invoice(grand_total=total, taxes=(InvoiceTax(d.OUTPUT_19, 19),), items=items)
				self.assertEqual(
					refused(invoice), ("discount_lines_do_not_add_up", {"invoice": "RE-2027-0003"})
				)

	def test_a_discount_amount_not_below_the_outstanding_amount(self):
		for amount in (1190, 1500):
			with self.subTest(amount=amount):
				invoice = d.sale_19(discount=amount, discount_type=AMOUNT)
				self.assertEqual(refused(invoice), ("discount_too_high", {"invoice": "RE-2027-0003"}))

	def test_an_amount_neither_the_outstanding_amount_less_the_discount_nor_the_whole(self):
		for amount in (1166.21, 1166.19 + 20):
			with self.subTest(amount=amount):
				settlement = discount.settle(d.deposit(amount), [d.sale_19()], d.SKR03)
				self.assertEqual(lines(settlement), [])
				self.assertEqual(
					refusals(settlement),
					[("discount_amount_mismatch", {"invoice": "RE-2027-0003", "discount": "23.80"})],
				)

	def test_one_cent_less_is_a_partial_payment(self):
		settlement = discount.settle(d.deposit(1166.19), [d.sale_19()], d.SKR03)
		self.assertEqual([code for code, _ in refusals(settlement)], ["discount_partial_payment"])

	def test_the_full_amount_keeps_no_refusal_since_nothing_stays_open(self):
		for row in (
			d.deposit(1190.0),
			d.deposit(1190.0, date=d.UNTIL + timedelta(days=1)),
			d.deposit(1200.0),
		):
			with self.subTest(row=row.date):
				settlement = discount.settle(row, [d.sale_19()], d.SKR03)
				self.assertEqual((lines(settlement), settlement.refusals, settlement.discounts), ([], (), ()))
				self.assertEqual(settled(settlement)[0][2], 0)

	def test_a_refusal_reads_as_its_template(self):
		result = discount.offer(d.sale_19(invoice_values={"currency": "USD"}), d.UNTIL, d.SKR03)
		self.assertEqual(
			result.as_dict(),
			{
				"code": "discount_foreign_currency",
				"template": discount.TEMPLATES["discount_foreign_currency"],
				"params": {"invoice": "RE-2027-0003"},
			},
		)
		self.assertEqual(result.template, discount.TEMPLATES[result.code])

	def test_every_template_says_what_to_do_and_names_its_parameters(self):
		for code, template in discount.TEMPLATES.items():
			with self.subTest(code=code):
				self.assertTrue(template.endswith("."))
				if code != discount.ALREADY_DISCOUNTED:
					self.assertTrue("manual voucher" in template, template)
		self.assertEqual(discount.TEXTS, (*discount.TEMPLATES.values(), discount.DESCRIPTION))


class OfferTest(TestCase):
	def test_no_details_no_discount_term_nothing_outstanding_or_a_discount_of_0_cents_offer_nothing(self):
		for invoice in (
			data.sales_invoice(),
			d.sale_19(discount=0),
			dataclasses.replace(d.sale_19(), outstanding=0),
			d.invoice(grand_total=0.2, items=(d.line(d.REVENUE_EU_SUPPLY, 0.2),)),
		):
			with self.subTest(invoice=invoice.outstanding):
				self.assertIsNone(discount.offer(invoice, d.UNTIL, d.SKR03))

	def test_an_offer_names_the_discount_its_last_day_and_its_groups(self):
		result = discount.offer(d.sale_19(), d.UNTIL - timedelta(days=3), d.SKR03)
		self.assertEqual((result.amount, result.until), (Decimal("23.80"), d.UNTIL))
		((group, amount),) = result.portions
		self.assertEqual(
			(group.key, group.rate, group.net_account, group.taxes, amount),
			(d.OUTPUT_19, 19, d.GRANTED_19, ((d.OUTPUT_19, 1),), Decimal("23.80")),
		)
		self.assertFalse(group.cancels_out)

	def test_the_discount_of_a_percentage_is_rounded_half_up_to_the_cent(self):
		invoice = d.invoice(grand_total=31.25, items=(d.line(d.REVENUE_EU_SUPPLY, 31.25),))
		self.assertEqual(discount.offer(invoice, d.UNTIL, d.SKR03).amount, Decimal("0.63"))
		self.assertEqual(discount.round_cents(Decimal("0.125")), Decimal("0.13"))
		self.assertEqual(discount.round_cents(Decimal("-0.125")), Decimal("-0.13"))

	def test_a_row_for_received_discounts_does_not_serve_a_sale(self):
		settings = Settings(
			discount_accounts=(
				DiscountAccount(RECEIVED, tax_account=d.OUTPUT_19, discount_account=d.RECEIVED_19),
			)
		)
		result = discount.offer(d.sale_19(), d.UNTIL, settings)
		self.assertEqual(result.code, "discount_no_account")
		settings = Settings(
			discount_accounts=(
				DiscountAccount(GRANTED, tax_account=d.OUTPUT_19, discount_account=d.GRANTED_19),
			)
		)
		self.assertEqual(discount.offer(d.sale_19(), d.UNTIL, settings).amount, Decimal("23.80"))

	def test_lines_of_one_key_on_two_accounts_of_their_own_are_two_groups(self):
		other = d.account("3123", "Sonstige Leistungen eines im anderen EU-Land ansässigen Unternehmers 19 %")
		invoice = d.invoice(
			grand_total=1500.0,
			taxes=(InvoiceTax(d.INPUT_13B, 19), InvoiceTax(d.OUTPUT_13B, 19, deduct=True)),
			items=(
				d.line(d.CONSTRUCTION, 1000.0, (0, 19, 190.0), (1, 19, 190.0)),
				d.line(other, 500.0, (0, 19, 95.0), (1, 19, 95.0)),
			),
			purchase=True,
		)
		settlement = discount.settle(d.withdrawal(1470.0), [invoice], d.SKR03)
		self.assertEqual(
			lines(settlement, "out"),
			[(d.CONSTRUCTION, "-20.00"), (d.INPUT_13B, "-5.70"), (d.OUTPUT_13B, "5.70"), (other, "-10.00")],
		)


class OneCentPerVoucherTest(TestCase):
	def test_the_two_invoices_of_the_treatment_with_5_cents_each(self):
		first = d.sale_19(net=2.1, tax=0.4)
		second = named("RE-2027-0004", d.sale_19(net=2.1, tax=0.4))
		settlement = discount.settle(d.deposit(4.9), [first, second], d.SKR03)
		self.assertEqual([item.amount for item in settlement.discounts], [Decimal("0.05"), Decimal("0.05")])
		self.assertEqual(lines(settlement), [(d.GRANTED_19, "0.08"), (d.OUTPUT_19, "0.02")])

	def test_the_tax_of_a_voucher_stays_within_a_cent_of_its_net_part_times_the_rate(self):
		for count in range(1, 12):
			for net in (2.1, 7.77, 13.0, 99.99):
				tax = float(discount.round_cents(Decimal(repr(net)) * Decimal("0.19")))
				invoices = [
					named(f"RE-2027-{index:04}", d.sale_19(net=net, tax=tax)) for index in range(count)
				]
				offers = [discount.offer(invoice, d.UNTIL, d.SKR03) for invoice in invoices]
				amount = money.total(i.outstanding for i in invoices) - money.total(o.amount for o in offers)
				with self.subTest(count=count, net=net):
					settlement = discount.settle(d.deposit(float(amount)), invoices, d.SKR03)
					found = dict(lines(settlement))
					base, booked = Decimal(found[d.GRANTED_19]), Decimal(found[d.OUTPUT_19])
					self.assertLessEqual(abs(booked - base * Decimal("0.19")), Decimal("0.006"))
					per_invoice = [
						sum((a.amount for a in s.adjustments), Decimal(0))
						for s in settlement.allocation.shares
					]
					self.assertEqual(per_invoice, [o.amount for o in offers])


class SpreadTest(TestCase):
	def test_adds_up_exactly_and_gives_the_cents_to_the_largest_remainders(self):
		self.assertEqual(
			discount.spread(Decimal("0.41"), [Decimal("10.23"), Decimal("10.24")]),
			(Decimal("0.20"), Decimal("0.21")),
		)
		self.assertEqual(
			discount.spread(Decimal("1.00"), [Decimal(1), Decimal(1), Decimal(1)]),
			(Decimal("0.34"), Decimal("0.33"), Decimal("0.33")),
		)

	def test_nothing_to_spread_over(self):
		self.assertEqual(discount.spread(Decimal("0.00"), [Decimal(0), Decimal(0)]), (0, 0))


class DeductionLinesTest(TestCase):
	def test_carry_the_cost_center_and_the_invoices_of_each_account(self):
		first = d.sale_19(net=50.0, tax=9.5)
		second = named("RE-2027-0004", d.sale_19(net=50.0, tax=9.5))
		settlement = discount.settle(d.deposit(116.62), [first, second], d.SKR03)
		found = discount.deduction_lines(settlement.allocation, direction="in", cost_center=COST_CENTER)
		self.assertEqual(
			[(line.account, line.amount, line.cost_center, line.invoices) for line in found],
			[
				(d.GRANTED_19, Decimal("2.00"), COST_CENTER, ("RE-2027-0003", "RE-2027-0004")),
				(d.OUTPUT_19, Decimal("0.38"), COST_CENTER, ("RE-2027-0003", "RE-2027-0004")),
			],
		)
		self.assertEqual(
			discount.DESCRIPTION.format(invoices=", ".join(found[0].invoices)),
			("Early payment discount on RE-2027-0003, RE-2027-0004"),
		)

	def test_leave_out_an_account_whose_adjustments_add_up_to_0_and_a_payment_without_any(self):
		row = d.deposit(1190.0)
		second = named("RE-2027-0004", d.sale_19())
		result = allocation.allocate(
			d.deposit(2380.0 - 1),
			[d.sale_19(), second],
			{
				("Sales Invoice", "RE-2027-0003"): (Adjustment(discount.NET, 1, d.GRANTED_19),),
				("Sales Invoice", "RE-2027-0004"): (
					Adjustment(discount.NET, 1, d.GRANTED_19),
					Adjustment(discount.TAX, -1, d.OUTPUT_19),
					Adjustment(discount.TAX, 1, d.OUTPUT_19),
				),
			},
		)
		found = discount.deduction_lines(result, direction="out", cost_center="")
		self.assertEqual([(line.account, line.amount) for line in found], [(d.GRANTED_19, Decimal(-2))])
		plain = allocation.allocate(row, [d.sale_19()])
		self.assertEqual(discount.deduction_lines(plain, direction="in", cost_center=""), ())


class ExpectedDiscountTest(TestCase):
	"""The discount of a term from the grand total alone, as the reading uses it to pick the invoices whose
	details it loads."""

	def test_a_percentage_of_the_grand_total_rounded_half_up_or_the_amount(self):
		self.assertEqual(discount.expected_discount(Decimal("1190"), d.term(2, 1190.0)), Decimal("23.80"))
		self.assertEqual(discount.expected_discount(Decimal("31.25"), d.term(2, 31.25)), Decimal("0.63"))
		self.assertEqual(
			discount.expected_discount(Decimal("595"), d.term(10, 595.0, discount_type=AMOUNT)), Decimal(10)
		)

	def test_is_the_discount_of_the_offer(self):
		for invoice in (d.sale_19(), d.sale_19_and_7(), d.rounding(), d.purchase_19()):
			with self.subTest(total=invoice.details.grand_total):
				(term,) = invoice.details.terms
				self.assertEqual(
					discount.expected_discount(invoice.details.grand_total, term),
					discount.offer(invoice, d.UNTIL, d.SKR03).amount,
				)


class InvoiceCurrencyTest(TestCase):
	def test_an_invoice_in_another_currency_on_a_party_account_in_the_company_currency_gets_none(self):
		invoice = d.sale_19(invoice_currency="USD")
		self.assertEqual(refused(invoice), ("discount_foreign_currency", {"invoice": "RE-2027-0003"}))

	def test_an_invoice_currency_equal_to_the_company_currency_is_fine(self):
		self.assertEqual(
			discount.offer(d.sale_19(invoice_currency="EUR"), d.UNTIL, d.SKR03).amount, Decimal("23.80")
		)


class AfterThePeriodTest(TestCase):
	"""A discount after its period is the person's decision: offered when the amount is the outstanding amount
	less it, taken only for the invoices the person names, and never for an amount that is no agreed discount."""

	LATE = d.UNTIL + timedelta(days=5)

	def test_the_amount_less_the_discount_after_the_period_offers_the_discount_and_books_none(self):
		settlement = discount.settle(d.deposit(1166.20, date=self.LATE), [d.sale_19()], d.SKR03)
		self.assertEqual(lines(settlement), [])
		self.assertEqual(settled(settlement), [("RE-2027-0003", Decimal("1166.20"), Decimal("23.80"))])
		self.assertEqual(
			refusals(settlement),
			[
				(
					"discount_period_ended_offered",
					{"invoice": "RE-2027-0003", "date": "2027-01-12", "discount": "23.80"},
				)
			],
		)

	def test_taken_after_the_period_when_the_person_accepts_it(self):
		settlement = discount.settle(
			d.deposit(1166.20, date=self.LATE), [d.sale_19()], d.SKR03, late=frozenset({"RE-2027-0003"})
		)
		self.assertEqual(lines(settlement), [(d.GRANTED_19, "20.00"), (d.OUTPUT_19, "3.80")])
		self.assertEqual(settled(settlement), [("RE-2027-0003", Decimal("1166.20"), 0)])
		(item,) = settlement.discounts
		self.assertEqual((item.amount, item.until, item.after_period), (Decimal("23.80"), d.UNTIL, True))
		self.assertEqual(settlement.refusals, ())

	def test_a_purchase_after_the_period_corrects_the_input_tax_when_accepted(self):
		row = dataclasses.replace(d.withdrawal(1154.30), date=self.LATE)
		offered = discount.settle(row, [d.purchase_19()], d.SKR03)
		self.assertEqual([code for code, _ in refusals(offered)], ["discount_period_ended_offered"])
		taken = discount.settle(row, [d.purchase_19()], d.SKR03, late=frozenset({"ACC-PINV-2027-00011"}))
		self.assertEqual(lines(taken, "out"), [(d.RECEIVED_19, "-30.00"), (d.INPUT_19, "-5.70")])

	def test_within_the_period_the_acceptance_changes_nothing(self):
		settlement = discount.settle(
			d.deposit(1166.20), [d.sale_19()], d.SKR03, late=frozenset({"RE-2027-0003"})
		)
		(item,) = settlement.discounts
		self.assertFalse(item.after_period)
		self.assertEqual(lines(settlement), [(d.GRANTED_19, "20.00"), (d.OUTPUT_19, "3.80")])

	def test_a_shortfall_that_is_no_agreed_discount_is_never_booked_as_one(self):
		for late in (frozenset(), frozenset({"RE-2027-0003"})):
			with self.subTest(accepted=bool(late)):
				settlement = discount.settle(
					d.deposit(1150.00, date=self.LATE), [d.sale_19()], d.SKR03, late=late
				)
				self.assertEqual(lines(settlement), [])
				self.assertEqual(settled(settlement), [("RE-2027-0003", Decimal(1150), Decimal(40))])
		plain = discount.settle(d.deposit(1150.00, date=self.LATE), [d.sale_19()], d.SKR03)
		self.assertEqual(
			refusals(plain), [("discount_period_ended", {"invoice": "RE-2027-0003", "date": "2027-01-12"})]
		)

	def test_no_offer_when_the_discount_could_not_be_booked_anyway(self):
		settings = Settings(discount_accounts=tuple(r for r in d.SKR03_TABLE if r.tax_account != d.OUTPUT_19))
		settlement = discount.settle(d.deposit(1166.20, date=self.LATE), [d.sale_19()], settings)
		self.assertEqual(
			refusals(settlement),
			[("discount_period_ended", {"invoice": "RE-2027-0003", "date": "2027-01-12"})],
		)

	def test_two_invoices_one_late_one_within_settle_together_once_the_late_one_is_accepted(self):
		late = named("RE-2027-0004", d.sale_19(net=500.0, tax=95.0, until=d.UNTIL - timedelta(days=1)))
		row = d.deposit(1190.0 - 23.80 + 595.0 - 11.90)
		offered = discount.settle(row, [d.sale_19(), late], d.SKR03)
		self.assertEqual([code for code, _ in refusals(offered)], ["discount_period_ended_offered"])
		taken = discount.settle(row, [d.sale_19(), late], d.SKR03, late=frozenset({"RE-2027-0004"}))
		self.assertEqual(lines(taken), [(d.GRANTED_19, "30.00"), (d.OUTPUT_19, "5.70")])
		self.assertEqual([item.after_period for item in taken.discounts], [False, True])

	def test_the_offer_alone_after_the_period_when_asked_for(self):
		self.assertEqual(discount.offer(d.sale_19(), self.LATE, d.SKR03).code, discount.PERIOD_ENDED)
		result = discount.offer(d.sale_19(), self.LATE, d.SKR03, late=True)
		self.assertEqual(
			(result.amount, result.until, result.after_period), (Decimal("23.80"), d.UNTIL, True)
		)


class ItemTaxTemplateTest(TestCase):
	"""A German chart with item tax templates: the tax rows of the invoice carry the rate 0 and each line takes its
	rate from its item tax template, as the item-wise tax details give it."""

	def test_the_rate_of_the_line_splits_the_discount_and_not_the_rate_0_of_the_tax_row(self):
		invoice = d.invoice(
			grand_total=916.0,
			taxes=(InvoiceTax(d.OUTPUT_19, 0), InvoiceTax(d.OUTPUT_7, 0)),
			items=(
				d.line(d.REVENUE_19, 500.0, (0, 19, 95.0), (1, 0, 0)),
				d.line(d.REVENUE_7, 300.0, (0, 0, 0), (1, 7, 21.0)),
			),
		)
		settlement = discount.settle(d.deposit(897.68), [invoice], d.SKR03)
		self.assertEqual(
			lines(settlement),
			[(d.GRANTED_19, "10.00"), (d.OUTPUT_19, "1.90"), (d.GRANTED_7, "6.00"), (d.OUTPUT_7, "0.42")],
		)

	def test_a_purchase_of_100_at_19_percent_paid_with_116_62(self):
		invoice = d.invoice(
			grand_total=119.0,
			taxes=(InvoiceTax(d.INPUT_19, 0), InvoiceTax(d.INPUT_7, 0)),
			items=(d.line(d.GOODS_19, 100.0, (0, 19, 19.0), (1, 0, 0)),),
			purchase=True,
		)
		settlement = discount.settle(d.withdrawal(116.62), [invoice], d.SKR03)
		self.assertEqual(lines(settlement, "out"), [(d.RECEIVED_19, "-2.00"), (d.INPUT_19, "-0.38")])
