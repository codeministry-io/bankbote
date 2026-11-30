"""The payment schedule of an invoice the workbench pays: one reference per term of the schedule in due order, so
that ERPNext updates each term as its own payment by terms does, and puts it back when the payment is undone."""

from unittest import mock

import frappe

from bankbote.reconciliation import api, posting
from bankbote.tests import reconciliation_data as data
from bankbote.tests import reconciliation_site as s
from bankbote.tests.test_reconciliation_posting import PostingCase

ONE = "Bankbote Net 30"
HALVES = "Bankbote Halves"
THIRDS = "Bankbote Thirds"


def _term(name: str, days: int) -> str:
	if not frappe.db.exists("Payment Term", name):
		frappe.get_doc(
			{
				"doctype": "Payment Term",
				"payment_term_name": name,
				"invoice_portion": 100,
				"due_date_based_on": "Day(s) after invoice date",
				"credit_days": days,
			}
		).insert()
	return name


def _template(name: str, terms: list[tuple[str, float, int]]):
	if frappe.db.exists("Payment Terms Template", name):
		return
	frappe.get_doc(
		{
			"doctype": "Payment Terms Template",
			"template_name": name,
			"terms": [
				{
					"payment_term": _term(term, days),
					"invoice_portion": portion,
					"due_date_based_on": "Day(s) after invoice date",
					"credit_days": days,
				}
				for term, portion, days in terms
			],
		}
	).insert()


def schedule(doctype: str, name: str) -> list[tuple]:
	return [
		(row.payment_term, row.paid_amount, row.discounted_amount, row.outstanding)
		for row in frappe.get_all(
			"Payment Schedule",
			filters={"parent": name, "parenttype": doctype},
			fields=["payment_term", "paid_amount", "discounted_amount", "outstanding"],
			order_by="idx asc",
		)
	]


class PaymentScheduleTest(PostingCase):
	def setUp(self):
		super().setUp()
		_template(ONE, [("Bankbote 30 days", 100, 30)])
		_template(HALVES, [("Bankbote half in 10 days", 50, 10), ("Bankbote half in 40 days", 50, 40)])
		_template(
			THIRDS,
			[
				("Bankbote third in 10 days", 50, 10),
				("Bankbote third in 20 days", 30, 20),
				("Bankbote third in 30 days", 20, 30),
			],
		)

	def pay(self, row: str, *invoices: tuple[str, str]) -> dict:
		return self.assert_posted(
			self.post(row, "pay_invoices", {"invoices": [{"doctype": d, "name": n} for d, n in invoices]})
		)

	def test_one_term_is_paid(self):
		invoice = s.sales_invoice(1190.0, payment_terms_template=ONE)
		row = s.bank_row(self.site.giro, 1190.0, iban=data.CUSTOMER_IBAN)
		voucher = self.pay(row, ("Sales Invoice", invoice))
		self.assertEqual(schedule("Sales Invoice", invoice), [("Bankbote 30 days", 1190.0, 0.0, 0.0)])
		entry = frappe.get_doc("Payment Entry", voucher["name"])
		self.assertEqual(
			[(ref.reference_name, ref.payment_term, ref.allocated_amount) for ref in entry.references],
			[(invoice, "Bankbote 30 days", 1190.0)],
		)

	def test_several_terms_each_get_their_part(self):
		invoice = s.purchase_invoice(1000.0, bill_no="T-2", payment_terms_template=HALVES)
		row = s.bank_row(self.site.giro, -1000.0, iban=data.SUPPLIER_IBAN)
		self.pay(row, ("Purchase Invoice", invoice))
		self.assertEqual(
			schedule("Purchase Invoice", invoice),
			[("Bankbote half in 10 days", 500.0, 0.0, 0.0), ("Bankbote half in 40 days", 500.0, 0.0, 0.0)],
		)

	def test_a_partial_payment_settles_the_earliest_terms_first(self):
		invoice = s.sales_invoice(1000.0, payment_terms_template=THIRDS)
		row = s.bank_row(self.site.giro, 600.0, iban=data.CUSTOMER_IBAN)
		self.pay(row, ("Sales Invoice", invoice))
		self.assertEqual(
			schedule("Sales Invoice", invoice),
			[
				("Bankbote third in 10 days", 500.0, 0.0, 0.0),
				("Bankbote third in 20 days", 100.0, 0.0, 200.0),
				("Bankbote third in 30 days", 0.0, 0.0, 200.0),
			],
		)
		self.assertEqual(frappe.db.get_value("Sales Invoice", invoice, "outstanding_amount"), 400.0)
		rest = s.bank_row(self.site.giro, 400.0, iban=data.CUSTOMER_IBAN)
		self.pay(rest, ("Sales Invoice", invoice))
		self.assertEqual([term[3] for term in schedule("Sales Invoice", invoice)], [0.0, 0.0, 0.0])

	def test_two_invoices_in_one_payment(self):
		first = s.sales_invoice(1000.0, payment_terms_template=HALVES)
		second = s.sales_invoice(300.0, payment_terms_template=ONE)
		row = s.bank_row(self.site.giro, 1250.0, iban=data.CUSTOMER_IBAN)
		voucher = self.pay(row, ("Sales Invoice", first), ("Sales Invoice", second))
		self.assertEqual([term[3] for term in schedule("Sales Invoice", first)], [0.0, 0.0])
		self.assertEqual(schedule("Sales Invoice", second), [("Bankbote 30 days", 250.0, 0.0, 50.0)])
		entry = frappe.get_doc("Payment Entry", voucher["name"])
		self.assertEqual(
			[(ref.reference_name, ref.payment_term, ref.allocated_amount) for ref in entry.references],
			[
				(first, "Bankbote half in 10 days", 500.0),
				(first, "Bankbote half in 40 days", 500.0),
				(second, "Bankbote 30 days", 250.0),
			],
		)

	def test_an_invoice_without_a_template_is_paid_as_before(self):
		"""Its schedule row names no payment term, so ERPNext's own payment does not update it either."""
		invoice = s.sales_invoice(100.0)
		before = schedule("Sales Invoice", invoice)
		row = s.bank_row(self.site.giro, 100.0, iban=data.CUSTOMER_IBAN)
		voucher = self.pay(row, ("Sales Invoice", invoice))
		self.assertEqual(schedule("Sales Invoice", invoice), before)
		self.assertEqual(
			[ref.payment_term for ref in frappe.get_doc("Payment Entry", voucher["name"]).references], [None]
		)
		self.assertEqual(frappe.db.get_value("Sales Invoice", invoice, "outstanding_amount"), 0)

	def test_undo_puts_the_schedule_back(self):
		invoice = s.sales_invoice(1000.0, payment_terms_template=THIRDS)
		before = schedule("Sales Invoice", invoice)
		row = s.bank_row(self.site.giro, 600.0, iban=data.CUSTOMER_IBAN)
		voucher = self.pay(row, ("Sales Invoice", invoice))
		answer = self.as_user(
			s.ACCOUNTANT, api.undo, row, "Payment Entry", voucher["name"], "cancel", "Wrong"
		)
		self.assertTrue(answer["ok"], answer)
		self.assertEqual(schedule("Sales Invoice", invoice), before)

	def test_a_schedule_other_than_expected_is_rolled_back(self):
		invoice = s.sales_invoice(1000.0, payment_terms_template=HALVES)
		row = s.bank_row(self.site.giro, 1000.0, iban=data.CUSTOMER_IBAN)
		real = posting.schedules
		calls = []

		def stale(allocation):
			found = real(allocation)
			calls.append(found)
			if len(calls) > 1:
				for terms in found.values():
					terms[0].outstanding += 1
			return found

		before = self.counts()
		with mock.patch.object(posting, "schedules", stale):
			answer = self.post(
				row, "pay_invoices", {"invoices": [{"doctype": "Sales Invoice", "name": invoice}]}
			)
		self.assert_refused(answer, "readback_mismatch")
		self.assertEqual(self.counts(), before)
		self.assertEqual([term[3] for term in schedule("Sales Invoice", invoice)], [500.0, 500.0])
