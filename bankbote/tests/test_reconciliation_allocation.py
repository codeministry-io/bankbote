"""One payment to one or several invoices of one party, without a bench."""

from decimal import Decimal
from unittest import TestCase

from bankbote.reconciliation import allocation
from bankbote.reconciliation.allocation import Adjustment, Refused, Share
from bankbote.tests import reconciliation_data as data


def first(**values):
	return data.purchase_invoice(**values)


def second(**values):
	defaults = {"name": "ACC-PINV-2027-00012", "bill_no": "4712", "outstanding": 357.0}
	defaults.update(values)
	return data.purchase_invoice(**defaults)


def withdrawal(amount: float):
	return data.row(deposit=0, withdrawal=amount, unallocated=amount, counterparty_iban=data.SUPPLIER_IBAN)


class AllocateTest(TestCase):
	def test_two_invoices_paid_exactly(self):
		result = allocation.allocate(withdrawal(952.0), [first(), second()])
		self.assertEqual(
			[(share.invoice.name, share.allocated, share.remainder) for share in result.shares],
			[("ACC-PINV-2027-00011", Decimal(595), 0), ("ACC-PINV-2027-00012", Decimal(357), 0)],
		)
		self.assertEqual(
			(result.amount, result.allocated, result.unallocated), (Decimal(952), Decimal(952), 0)
		)
		self.assertTrue(result.matches_amount)
		self.assertEqual(
			(result.doctype, result.party_type, result.party, result.party_name, result.party_account),
			("Purchase Invoice", "Supplier", "70002", "Example Supplier", "1600 - Creditors - EX"),
		)

	def test_caps_each_invoice_at_its_outstanding_amount_and_keeps_the_rest_unallocated(self):
		result = allocation.allocate(withdrawal(1000.0), [first(), second()])
		self.assertEqual([share.allocated for share in result.shares], [Decimal(595), Decimal(357)])
		self.assertEqual(result.unallocated, Decimal(48))
		self.assertFalse(result.matches_amount)

	def test_a_partial_payment_leaves_the_rest_of_the_last_invoice_open(self):
		result = allocation.allocate(withdrawal(700.0), [first(), second()])
		self.assertEqual(
			[(share.allocated, share.remainder) for share in result.shares],
			[(Decimal(595), 0), (Decimal(105), Decimal(252))],
		)
		self.assertEqual(result.unallocated, 0)
		self.assertTrue(result.matches_amount)

	def test_allocates_in_the_order_the_person_chose(self):
		result = allocation.allocate(withdrawal(400.0), [second(), first()])
		self.assertEqual([share.allocated for share in result.shares], [Decimal(357), Decimal(43)])

	def test_allocates_the_unallocated_amount_of_a_partly_reconciled_row(self):
		row = data.row(deposit=0, withdrawal=952.0, unallocated=357.0)
		result = allocation.allocate(row, [second()])
		self.assertEqual((result.amount, result.unallocated), (Decimal(357), 0))

	def test_exact_with_floats(self):
		row = data.row(unallocated=0.3, deposit=0.3)
		invoices = [
			data.sales_invoice(outstanding=0.1),
			data.sales_invoice(name="RE-2027-0004", outstanding=0.2),
		]
		result = allocation.allocate(row, invoices)
		self.assertEqual((result.allocated, result.unallocated), (Decimal("0.3"), 0))


class RefusalTest(TestCase):
	def refused(self, row, invoices) -> dict:
		with self.assertRaises(Refused) as caught:
			allocation.allocate(row, invoices)
		return caught.exception.as_dict()

	def test_needs_an_invoice(self):
		self.assertEqual(
			self.refused(withdrawal(1.0), []),
			{"code": "no_invoice", "template": "Select at least one invoice.", "params": {}},
		)

	def test_refuses_an_invoice_twice(self):
		self.assertEqual(
			self.refused(withdrawal(1000.0), [first(), first()])["params"], {"invoice": "ACC-PINV-2027-00011"}
		)

	def test_refuses_the_other_direction_another_currency_and_nothing_outstanding(self):
		cases = (
			(data.sales_invoice(), "wrong_direction"),
			(second(currency="USD"), "other_currency"),
			(second(outstanding=0.0), "nothing_outstanding"),
		)
		for invoice, code in cases:
			with self.subTest(code=code):
				self.assertEqual(self.refused(withdrawal(1000.0), [first(), invoice])["code"], code)

	def test_one_payment_pays_one_party_through_one_account(self):
		self.assertEqual(
			self.refused(withdrawal(1000.0), [first(), second(party="70003")])["code"], "several_parties"
		)
		self.assertEqual(
			self.refused(withdrawal(1000.0), [first(), second(party_type="Customer")])["code"],
			"several_parties",
		)
		self.assertEqual(
			self.refused(withdrawal(1000.0), [first(), second(party_account="1610 - Other - EX")])["code"],
			"several_party_accounts",
		)

	def test_refuses_an_invoice_the_amount_does_not_reach(self):
		self.assertEqual(
			self.refused(withdrawal(595.0), [first(), second()]),
			{
				"code": "amount_used_up",
				"template": "The amount is used up before invoice {invoice}; deselect it.",
				"params": {"invoice": "ACC-PINV-2027-00012"},
			},
		)

	def test_every_template_is_a_text_to_translate(self):
		self.assertEqual(allocation.TEXTS, tuple(allocation.TEMPLATES.values()))
		self.assertEqual(str(Refused(allocation.NO_INVOICE)), "no_invoice")


class AdjustmentTest(TestCase):
	def test_an_adjustment_settles_part_of_the_outstanding_amount_besides_the_payment(self):
		share = Share(
			invoice=first(),
			allocated=Decimal("583.10"),
			adjustments=(Adjustment(code="example", amount=11.9, account="Example - EX"),),
		)
		self.assertEqual((share.settled, share.remainder), (Decimal("595.00"), 0))
		self.assertEqual(share.adjustments[0].amount, Decimal("11.9"))

	def test_a_share_without_adjustments_settles_what_it_allocates(self):
		share = Share(invoice=first(), allocated=100.0)
		self.assertEqual(
			(share.allocated, share.settled, share.remainder), (Decimal(100), Decimal(100), Decimal(495))
		)


DISCOUNT = (Adjustment(code="example", amount=11.9, account="Example - EX"),)


class AllocateWithAdjustmentsTest(TestCase):
	def test_an_invoice_with_adjustments_receives_its_outstanding_amount_less_them(self):
		result = allocation.allocate(
			withdrawal(940.1), [first(), second()], {("Purchase Invoice", "ACC-PINV-2027-00011"): DISCOUNT}
		)
		self.assertEqual(
			[(share.allocated, share.settled, share.remainder, share.adjustments) for share in result.shares],
			[(Decimal("583.1"), Decimal(595), 0, DISCOUNT), (Decimal(357), Decimal(357), 0, ())],
		)
		self.assertEqual((result.allocated, result.unallocated), (Decimal("940.1"), 0))

	def test_without_adjustments_nothing_changes(self):
		self.assertEqual(
			allocation.allocate(withdrawal(952.0), [first(), second()], {}),
			allocation.allocate(withdrawal(952.0), [first(), second()]),
		)

	def test_adjustments_go_only_with_the_invoice_paid_in_full(self):
		with self.assertRaises(ValueError):
			allocation.allocate(
				withdrawal(500.0), [first()], {("Purchase Invoice", "ACC-PINV-2027-00011"): DISCOUNT}
			)

	def test_adjustments_leave_part_of_the_invoice_to_be_paid(self):
		whole = (Adjustment(code="example", amount=595, account="Example - EX"),)
		with self.assertRaises(ValueError):
			allocation.allocate(
				withdrawal(1.0), [first()], {("Purchase Invoice", "ACC-PINV-2027-00011"): whole}
			)

	def test_adjustments_are_for_the_selected_invoices(self):
		with self.assertRaises(ValueError):
			allocation.allocate(
				withdrawal(583.1), [first()], {("Purchase Invoice", "ACC-PINV-2027-00012"): DISCOUNT}
			)


class TermsTest(TestCase):
	"""What an invoice receives goes to the terms of its payment schedule in due order, as ERPNext's own payment
	allocates by terms: each term at most its outstanding amount, the earliest first."""

	def test_one_term_takes_it_all(self):
		self.assertEqual(allocation.by_terms(1190.0, [("Net 30", 1190.0)]), (("Net 30", Decimal(1190)),))

	def test_several_terms_in_due_order(self):
		self.assertEqual(
			allocation.by_terms(1000.0, [("Half now", 500.0), ("Half later", 500.0)]),
			(("Half now", Decimal(500)), ("Half later", Decimal(500))),
		)

	def test_a_partial_payment_settles_the_earliest_terms_first(self):
		self.assertEqual(
			allocation.by_terms(600.0, [("First", 500.0), ("Second", 300.0), ("Third", 200.0)]),
			(("First", Decimal(500)), ("Second", Decimal(100))),
		)

	def test_a_settled_term_takes_nothing(self):
		self.assertEqual(
			allocation.by_terms(0.1, [("First", 0), ("Second", 0.3)]), (("Second", Decimal("0.1")),)
		)

	def test_what_no_term_takes_stays_without_a_term(self):
		self.assertEqual(
			allocation.by_terms(700.0, [("First", 500.0)]), (("First", Decimal(500)), ("", Decimal(200)))
		)
		self.assertEqual(allocation.by_terms(700.0, []), (("", Decimal(700)),))

	def test_only_a_positive_amount(self):
		with self.assertRaises(ValueError):
			allocation.by_terms(0, [("First", 500.0)])
