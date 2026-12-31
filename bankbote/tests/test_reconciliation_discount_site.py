"""The early payment discount in a site, end to end: the worked examples of docs/reconciliation.md read, shown,
booked with their ledger lines, read back and undone; the cases ERPNext's own split of a discount gets wrong; the
reason of a candidate; and the cost of reading the details. Accounts carry the standard chart's account numbers."""

from decimal import Decimal
from unittest import mock

import frappe
from frappe.utils import add_days

from bankbote.reconciliation import api, discount, views
from bankbote.tests import reconciliation_data as data
from bankbote.tests import reconciliation_site as s
from bankbote.tests.reconciliation_site import ABBR, COMPANY
from bankbote.tests.test_reconciliation_posting import PostingCase

TERMS = {
	"Bankbote 2 % 30 days": ("Percentage", 2),
	"Bankbote 3 % 30 days": ("Percentage", 3),
	"Bankbote 10.00 30 days": ("Amount", 10),
}
ITEM_19 = "BANKBOTE-SERVICE-19"
ITEM_7 = "BANKBOTE-SERVICE-7"


def account(
	number: str, name: str, parent: str, root_type: str, account_type: str = "", rate: float = 0
) -> str:
	docname = f"{number} - {name} - {ABBR}"
	if not frappe.db.exists("Account", docname):
		frappe.get_doc(
			{
				"doctype": "Account",
				"company": COMPANY,
				"account_number": number,
				"account_name": name,
				"parent_account": f"{parent} - {ABBR}",
				"root_type": root_type,
				"account_type": account_type,
				"tax_rate": rate,
				"account_currency": "EUR",
			}
		).insert(ignore_permissions=True)
	return docname


class Accounts:
	def __init__(self):
		self.output_19 = account("1776", "Umsatzsteuer 19 %", "Duties and Taxes", "Liability", "Tax", 19)
		self.output_7 = account("1771", "Umsatzsteuer 7 %", "Duties and Taxes", "Liability", "Tax", 7)
		self.input_19 = account("1576", "Abziehbare Vorsteuer 19 %", "Tax Assets", "Asset", "Tax", 19)
		self.input_13b = account(
			"1577", "Abziehbare Vorsteuer nach § 13b UStG 19 %", "Tax Assets", "Asset", "Tax", 19
		)
		self.output_13b = account(
			"1787", "Umsatzsteuer nach § 13b UStG 19 %", "Duties and Taxes", "Liability", "Tax", 19
		)
		self.revenue = account("8400", "Erlöse 19 % USt", "Direct Income", "Income")
		self.revenue_7 = account("8300", "Erlöse 7 % USt", "Direct Income", "Income")
		self.supply = account(
			"8125", "Steuerfreie innergemeinschaftliche Lieferungen", "Direct Income", "Income"
		)
		self.goods = account("3400", "Wareneingang 19 % Vorsteuer", "Direct Expenses", "Expense")
		self.construction = account(
			"3120", "Bauleistungen 19 % Vorsteuer und 19 % Umsatzsteuer", "Direct Expenses", "Expense"
		)
		self.granted_19 = account("8736", "Gewährte Skonti 19 % USt", "Direct Income", "Income")
		self.granted_7 = account("8731", "Gewährte Skonti 7 % USt", "Direct Income", "Income")
		self.granted_supply = account("8743", "Gewährte Skonti ig. Lieferungen", "Direct Income", "Income")
		self.received_19 = account("3736", "Erhaltene Skonti 19 % Vorsteuer", "Direct Expenses", "Expense")
		self.other_granted = account("8730", "Gewährte Skonti", "Direct Income", "Income")


def _ensure_terms():
	for name, (kind, value) in TERMS.items():
		if frappe.db.exists("Payment Terms Template", name):
			continue
		frappe.db.delete("Payment Term", name)
		frappe.get_doc(
			{
				"doctype": "Payment Term",
				"payment_term_name": name,
				"invoice_portion": 100,
				"due_date_based_on": "Day(s) after invoice date",
				"credit_days": 30,
				"discount_type": kind,
				"discount": value,
				"discount_validity_based_on": "Day(s) after invoice date",
				"discount_validity": 30,
			}
		).insert(ignore_permissions=True)
		frappe.get_doc(
			{
				"doctype": "Payment Terms Template",
				"template_name": name,
				# The row of a template takes "Percentage" by default whatever its term says, so it is named here.
				"terms": [
					{
						"payment_term": name,
						"invoice_portion": 100,
						"due_date_based_on": "Day(s) after invoice date",
						"credit_days": 30,
						"discount_type": kind,
						"discount": value,
						"discount_validity_based_on": "Day(s) after invoice date",
						"discount_validity": 30,
					}
				],
			}
		).insert(ignore_permissions=True)


def _ensure_items(accounts: Accounts):
	for item, title, taxes in (
		(ITEM_19, "Bankbote 19", ((accounts.output_19, 19), (accounts.output_7, 0))),
		(ITEM_7, "Bankbote 7", ((accounts.output_19, 0), (accounts.output_7, 7))),
	):
		template = f"{title} - {ABBR}"
		if not frappe.db.exists("Item Tax Template", template):
			frappe.get_doc(
				{
					"doctype": "Item Tax Template",
					"title": title,
					"company": COMPANY,
					"taxes": [{"tax_type": tax, "tax_rate": rate} for tax, rate in taxes],
				}
			).insert(ignore_permissions=True)
		if not frappe.db.exists("Item", item):
			frappe.get_doc(
				{
					"doctype": "Item",
					"item_code": item,
					"item_name": item,
					"item_group": "Bankbote Items",
					"stock_uom": "Nos",
					"is_stock_item": 0,
					"taxes": [{"item_tax_template": template}],
				}
			).insert(ignore_permissions=True)


class DiscountCase(PostingCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.accounts = Accounts()
		_ensure_terms()
		_ensure_items(cls.accounts)
		frappe.db.commit()  # nosemgrep: frappe-manual-commit -- the requests of the tests run in their own connection

	def setUp(self):
		super().setUp()
		self.set_table()

	def set_table(self, **changes):
		"""The discount accounts of the company until the rollback: SKR03 numbers as the proposal fills them."""
		a = self.accounts
		rows = {
			"granted_19": {
				"side": "Granted to customers",
				"match_by": "Tax Account",
				"tax_account": a.output_19,
				"discount_account": a.granted_19,
			},
			"granted_7": {
				"side": "Granted to customers",
				"match_by": "Tax Account",
				"tax_account": a.output_7,
				"discount_account": a.granted_7,
			},
			"supply": {
				"side": "Granted to customers",
				"match_by": "Account Without Tax",
				"item_account": a.supply,
				"discount_account": a.granted_supply,
			},
			"received_19": {
				"side": "Received from suppliers",
				"match_by": "Tax Account",
				"tax_account": a.input_19,
				"discount_account": a.received_19,
			},
			"reverse_charge": {
				"side": "Received from suppliers",
				"match_by": "Tax Account",
				"tax_account": a.output_13b,
				"use_item_account": 1,
			},
		}
		for key, value in changes.items():
			rows[key] = rows[key] | value
		settings = frappe.get_doc("Reconciliation Settings", COMPANY)
		settings.discount_accounts = []
		for row in rows.values():
			settings.append("discount_accounts", row)
		settings.save(ignore_permissions=True)

	def sale(
		self, net: float = 1000.0, tax: float = 190.0, *, terms: str = "Bankbote 2 % 30 days", **values
	) -> str:
		return s.sales_invoice(
			net + tax,
			payment_terms_template=terms,
			disable_rounded_total=1,
			items=[{"item_code": s.ITEM, "qty": 1, "rate": net, "income_account": self.accounts.revenue}],
			taxes=[
				{
					"charge_type": "On Net Total",
					"account_head": self.accounts.output_19,
					"rate": 19,
					"description": "Umsatzsteuer 19 %",
				}
			],
			**values,
		)

	def two_rates(self, net_19: float, net_7: float, terms: str = "Bankbote 2 % 30 days") -> str:
		a = self.accounts
		return s.sales_invoice(
			net_19 + net_7,
			payment_terms_template=terms,
			disable_rounded_total=1,
			items=[
				{"item_code": ITEM_19, "qty": 1, "rate": net_19, "income_account": a.revenue},
				{"item_code": ITEM_7, "qty": 1, "rate": net_7, "income_account": a.revenue_7},
			],
			taxes=[
				{
					"charge_type": "On Net Total",
					"account_head": a.output_19,
					"rate": 19,
					"description": "USt 19 %",
				},
				{
					"charge_type": "On Net Total",
					"account_head": a.output_7,
					"rate": 7,
					"description": "USt 7 %",
				},
			],
		)

	def pay(self, row: str, *invoices: tuple[str, str]) -> dict:
		return {"invoices": [{"doctype": doctype, "name": name} for doctype, name in invoices]}

	def ledger(self, voucher: str) -> list[tuple[str, float, float]]:
		return [(entry[0], entry[1], entry[2]) for entry in self.gl("Payment Entry", voucher)]

	def outstanding(self, doctype: str, name: str) -> float:
		return frappe.db.get_value(doctype, name, "outstanding_amount")

	def assert_term_settled(self, doctype: str, name: str, amount: float, *, discounted: float):
		"""The one term of the invoice is settled: nothing outstanding, paid and discounted adding up to it."""
		((term, paid, taken, outstanding),) = [
			(row.payment_term, row.paid_amount, row.discounted_amount, row.outstanding)
			for row in frappe.get_all(
				"Payment Schedule",
				filters={"parent": name, "parenttype": doctype},
				fields=["payment_term", "paid_amount", "discounted_amount", "outstanding"],
			)
		]
		self.assertTrue(term)
		self.assertEqual((taken, outstanding), (discounted, 0.0))
		self.assertAlmostEqual(paid + taken, amount, places=9)


class WorkedExamplesTest(DiscountCase):
	def test_example_1_a_sale_is_paid_less_2_percent_and_the_ledger_shows_discount_and_tax_correction(self):
		invoice = self.sale()
		row = s.bank_row(self.site.giro, 1166.20, iban=data.CUSTOMER_IBAN, description=invoice)
		choice = self.pay(row, ("Sales Invoice", invoice))
		preview, _version = self.shown(row, "pay_invoices", choice)
		self.assertEqual(
			[(line["account"], line["debit"], line["credit"]) for line in preview["lines"]],
			[
				(self.site.giro_ledger, "1166.20", "0.00"),
				(self.accounts.granted_19, "20.00", "0.00"),
				(self.accounts.output_19, "3.80", "0.00"),
				(self.site.receivable, "0.00", "1190.00"),
			],
		)
		self.assertEqual(preview["discounts"][0]["amount"], "23.80")
		self.assertEqual(preview["notes"][-1]["code"], views.DISCOUNT_TAX_MONTH)
		voucher = self.assert_posted(self.post(row, "pay_invoices", choice))["name"]
		self.assertEqual(
			self.ledger(voucher),
			sorted(
				[
					(self.accounts.granted_19, 20.0, 0.0),
					(self.accounts.output_19, 3.8, 0.0),
					(self.site.giro_ledger, 1166.2, 0.0),
					(self.site.receivable, 0.0, 1190.0),
				]
			),
		)
		entry = frappe.get_doc("Payment Entry", voucher)
		self.assertEqual(
			[(item.account, item.amount, item.cost_center) for item in entry.deductions],
			[
				(self.accounts.granted_19, 20.0, self.site.cost_center),
				(self.accounts.output_19, 3.8, self.site.cost_center),
			],
		)
		self.assertEqual(entry.deductions[0].description, discount.DESCRIPTION.format(invoices=invoice))
		self.assertEqual(
			[(item.reference_name, item.allocated_amount) for item in entry.references], [(invoice, 1190.0)]
		)
		self.assertEqual((entry.posting_date, entry.reference_date), (s.day(3), s.day(3)))
		self.assertEqual(self.outstanding("Sales Invoice", invoice), 0)
		self.assertEqual(frappe.db.get_value("Sales Invoice", invoice, "status"), "Paid")
		self.assertEqual(self.unallocated(row), 0)

	def test_example_1_settles_the_term_of_erpnexts_payment_schedule(self):
		"""The reference names the term, so ERPNext settles it: outstanding 0, paid and discounted adding up to the
		term. ERPNext counts as discounted only the deduction lines on the invoice's tax accounts, its round-off
		account and the company's default discount account, so the net part of the discount on the discount
		account of the rate shows as paid (docs/reconciliation.md, "What ERPNext shows afterwards")."""
		invoice = self.sale()
		row = s.bank_row(self.site.giro, 1166.20, iban=data.CUSTOMER_IBAN)
		self.assert_posted(self.post(row, "pay_invoices", self.pay(row, ("Sales Invoice", invoice))))
		self.assert_term_settled("Sales Invoice", invoice, 1190.0, discounted=3.8)
		self.assertEqual(self.outstanding("Sales Invoice", invoice), 0)

	def test_example_2_a_purchase_is_paid_less_3_percent(self):
		invoice = s.purchase_invoice(
			1190.0,
			bill_no="E-4711",
			payment_terms_template="Bankbote 3 % 30 days",
			disable_rounded_total=1,
			items=[{"item_code": s.ITEM, "qty": 1, "rate": 1000.0, "expense_account": self.accounts.goods}],
			taxes=[
				{
					"category": "Total",
					"add_deduct_tax": "Add",
					"charge_type": "On Net Total",
					"account_head": self.accounts.input_19,
					"rate": 19,
					"description": "Vorsteuer 19 %",
				}
			],
		)
		row = s.bank_row(self.site.giro, -1154.30, iban=data.SUPPLIER_IBAN)
		voucher = self.assert_posted(
			self.post(row, "pay_invoices", self.pay(row, ("Purchase Invoice", invoice)))
		)
		self.assertEqual(
			self.ledger(voucher["name"]),
			sorted(
				[
					(self.site.payable, 1190.0, 0.0),
					(self.site.giro_ledger, 0.0, 1154.3),
					(self.accounts.received_19, 0.0, 30.0),
					(self.accounts.input_19, 0.0, 5.7),
				]
			),
		)
		self.assertEqual(self.outstanding("Purchase Invoice", invoice), 0)
		self.assert_term_settled("Purchase Invoice", invoice, 1190.0, discounted=5.7)

	def test_example_3_a_sale_with_19_and_7_percent_is_split_by_rate(self):
		invoice = self.two_rates(500.0, 300.0)
		self.assertEqual(frappe.db.get_value("Sales Invoice", invoice, "grand_total"), 916.0)
		row = s.bank_row(self.site.giro, 897.68, iban=data.CUSTOMER_IBAN)
		voucher = self.assert_posted(
			self.post(row, "pay_invoices", self.pay(row, ("Sales Invoice", invoice)))
		)
		self.assertEqual(
			self.ledger(voucher["name"]),
			sorted(
				[
					(self.site.giro_ledger, 897.68, 0.0),
					(self.accounts.granted_19, 10.0, 0.0),
					(self.accounts.output_19, 1.9, 0.0),
					(self.accounts.granted_7, 6.0, 0.0),
					(self.accounts.output_7, 0.42, 0.0),
					(self.site.receivable, 0.0, 916.0),
				]
			),
		)
		self.assert_term_settled("Sales Invoice", invoice, 916.0, discounted=2.32)

	def test_example_4_reverse_charge_corrects_both_tax_rows_and_books_the_net_part_on_the_line(self):
		"""ERPNext's own split ignores that the row of the tax owed as recipient deducts and books both tax
		corrections the same way; the workbench corrects that row the other way."""
		invoice = self.reverse_charge(self.accounts.construction)
		row = s.bank_row(self.site.giro, -980.0, iban=data.SUPPLIER_IBAN)
		voucher = self.assert_posted(
			self.post(row, "pay_invoices", self.pay(row, ("Purchase Invoice", invoice)))
		)
		self.assertEqual(
			self.ledger(voucher["name"]),
			sorted(
				[
					(self.site.payable, 1000.0, 0.0),
					(self.site.giro_ledger, 0.0, 980.0),
					(self.accounts.construction, 0.0, 20.0),
					(self.accounts.input_13b, 0.0, 3.8),
					(self.accounts.output_13b, 3.8, 0.0),
				]
			),
		)
		self.assertEqual(self.outstanding("Purchase Invoice", invoice), 0)
		self.assert_term_settled("Purchase Invoice", invoice, 1000.0, discounted=3.8)

	def reverse_charge(self, expense_account: str) -> str:
		a = self.accounts
		return s.purchase_invoice(
			1000.0,
			bill_no="B-13",
			payment_terms_template="Bankbote 2 % 30 days",
			disable_rounded_total=1,
			items=[{"item_code": s.ITEM, "qty": 1, "rate": 1000.0, "expense_account": expense_account}],
			taxes=[
				{
					"category": "Total",
					"add_deduct_tax": "Add",
					"charge_type": "On Net Total",
					"account_head": a.input_13b,
					"rate": 19,
					"description": "Vorsteuer § 13b",
				},
				{
					"category": "Total",
					"add_deduct_tax": "Deduct",
					"charge_type": "On Net Total",
					"account_head": a.output_13b,
					"rate": 19,
					"description": "Umsatzsteuer § 13b",
				},
			],
		)

	def test_example_4_on_an_ordinary_expense_account_gets_no_discount(self):
		invoice = self.reverse_charge(self.accounts.goods)
		row = s.bank_row(self.site.giro, -980.0, iban=data.SUPPLIER_IBAN)
		preview, _version = self.shown(row, "pay_invoices", self.pay(row, ("Purchase Invoice", invoice)))
		self.assertEqual(preview["discounts"], [])
		self.assertIn(discount.NOT_REVERSE_CHARGE, [note["code"] for note in preview["notes"]])

	def test_example_5_two_invoices_in_one_payment_one_with_a_discount(self):
		first = self.sale()
		second = self.sale(500.0, 95.0, terms="")
		row = s.bank_row(self.site.giro, 1761.20, iban=data.CUSTOMER_IBAN)
		choice = self.pay(row, ("Sales Invoice", first), ("Sales Invoice", second))
		voucher = self.assert_posted(self.post(row, "pay_invoices", choice))["name"]
		self.assertEqual(
			self.ledger(voucher),
			sorted(
				[
					(self.site.giro_ledger, 1761.2, 0.0),
					(self.accounts.granted_19, 20.0, 0.0),
					(self.accounts.output_19, 3.8, 0.0),
					(self.site.receivable, 0.0, 1190.0),
					(self.site.receivable, 0.0, 595.0),
				]
			),
		)
		self.assertEqual([self.outstanding("Sales Invoice", name) for name in (first, second)], [0, 0])
		self.assert_term_settled("Sales Invoice", first, 1190.0, discounted=3.8)

	def test_example_6_the_cent_left_over_goes_to_the_larger_remainder(self):
		invoice = self.two_rates(8.60, 9.57)
		self.assertEqual(frappe.db.get_value("Sales Invoice", invoice, "grand_total"), 20.47)
		row = s.bank_row(self.site.giro, 20.06, iban=data.CUSTOMER_IBAN)
		voucher = self.assert_posted(
			self.post(row, "pay_invoices", self.pay(row, ("Sales Invoice", invoice)))
		)
		self.assertEqual(
			self.ledger(voucher["name"]),
			sorted(
				[
					(self.site.giro_ledger, 20.06, 0.0),
					(self.accounts.granted_19, 0.17, 0.0),
					(self.accounts.output_19, 0.03, 0.0),
					(self.accounts.granted_7, 0.2, 0.0),
					(self.accounts.output_7, 0.01, 0.0),
					(self.site.receivable, 0.0, 20.47),
				]
			),
		)
		self.assert_term_settled("Sales Invoice", invoice, 20.47, discounted=0.04)


class TestCasesInASiteTest(DiscountCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.vat_transfer_accounts = s.make_vat_transfer_accounts()

	def test_t13_after_the_period_the_amount_less_the_discount_is_a_partial_payment(self):
		invoice = self.sale(days_ago=40, due_in=30)
		row = s.bank_row(self.site.giro, 1166.20, iban=data.CUSTOMER_IBAN)
		preview, _version = self.shown(row, "pay_invoices", self.pay(row, ("Sales Invoice", invoice)))
		self.assertEqual(
			[(note["code"], note["params"]) for note in preview["notes"]],
			[
				("invoice_stays_open", {"amount": "23.80", "invoice": invoice}),
				(
					discount.PERIOD_ENDED_OFFERED,
					{"invoice": invoice, "date": str(s.day(10)), "discount": "23.80"},
				),
			],
		)
		self.assert_posted(self.post(row, "pay_invoices", self.pay(row, ("Sales Invoice", invoice))))
		self.assertEqual(self.outstanding("Sales Invoice", invoice), 23.8)

	def test_t17_after_a_credit_note_no_discount_is_booked(self):
		"""ERPNext's own split would take the discount of the original grand total also after a credit note."""
		invoice = self.sale()
		s.sales_invoice(
			-119.0,
			return_against=invoice,
			update_outstanding_for_self=0,
			disable_rounded_total=1,
			items=[{"item_code": s.ITEM, "qty": -1, "rate": 100.0, "income_account": self.accounts.revenue}],
			taxes=[
				{
					"charge_type": "On Net Total",
					"account_head": self.accounts.output_19,
					"rate": 19,
					"description": "USt",
				}
			],
		)
		self.assertEqual(self.outstanding("Sales Invoice", invoice), 1071.0)
		row = s.bank_row(self.site.giro, 1047.20, iban=data.CUSTOMER_IBAN)
		preview, _version = self.shown(row, "pay_invoices", self.pay(row, ("Sales Invoice", invoice)))
		self.assertEqual(preview["discounts"], [])
		self.assertIn(discount.CREDIT_NOTE, [note["code"] for note in preview["notes"]])
		voucher = self.assert_posted(
			self.post(row, "pay_invoices", self.pay(row, ("Sales Invoice", invoice)))
		)
		self.assertEqual(frappe.get_doc("Payment Entry", voucher["name"]).deductions, [])
		self.assertEqual(self.outstanding("Sales Invoice", invoice), 23.8)

	def test_t20_a_discount_on_the_whole_invoice_splits_the_net_amount_after_it(self):
		"""ERPNext's own split takes the net amount before the discount on the whole invoice (base_total), so its
		lines would not add up to the discount; the workbench takes the net amount after it."""
		invoice = self.sale(apply_discount_on="Net Total", additional_discount_percentage=10)
		self.assertEqual(frappe.db.get_value("Sales Invoice", invoice, "grand_total"), 1071.0)
		row = s.bank_row(self.site.giro, 1049.58, iban=data.CUSTOMER_IBAN)
		voucher = self.assert_posted(
			self.post(row, "pay_invoices", self.pay(row, ("Sales Invoice", invoice)))
		)
		self.assertEqual(
			self.ledger(voucher["name"]),
			sorted(
				[
					(self.site.giro_ledger, 1049.58, 0.0),
					(self.accounts.granted_19, 18.0, 0.0),
					(self.accounts.output_19, 3.42, 0.0),
					(self.site.receivable, 0.0, 1071.0),
				]
			),
		)
		self.assertEqual(self.outstanding("Sales Invoice", invoice), 0)

	def test_t24_the_same_voucher_whether_erpnext_books_the_tax_of_a_discount_or_not(self):
		ledgers = []
		for setting in (0, 1):
			frappe.db.set_single_value("Accounts Settings", "book_tax_discount_loss", setting)
			invoice = self.sale()
			row = s.bank_row(
				self.site.giro, 1166.20, iban=data.CUSTOMER_IBAN, transaction_id=f"t24-{setting}"
			)
			voucher = self.assert_posted(
				self.post(row, "pay_invoices", self.pay(row, ("Sales Invoice", invoice)))
			)
			ledgers.append(self.ledger(voucher["name"]))
		self.assertEqual(ledgers[0], ledgers[1])

	def test_t26_a_discount_account_changed_after_the_preview_refuses_the_posting(self):
		invoice = self.sale()
		row = s.bank_row(self.site.giro, 1166.20, iban=data.CUSTOMER_IBAN)
		choice = self.pay(row, ("Sales Invoice", invoice))
		preview, version = self.shown(row, "pay_invoices", choice)
		self.set_table(granted_19={"discount_account": self.accounts.other_granted})
		answer = self.as_user(
			s.ACCOUNTANT,
			api.post,
			bank_transaction=row,
			kind="pay_invoices",
			choice=frappe.as_json(choice),
			preview_digest=preview["preview_digest"],
			row_version=version,
		)
		self.assert_refused(answer, "preview_changed")
		self.assertEqual(self.outstanding("Sales Invoice", invoice), 1190.0)

	def test_t27_undo_restores_the_invoice_and_its_payment_schedule(self):
		invoice = self.sale()
		row = s.bank_row(self.site.giro, 1166.20, iban=data.CUSTOMER_IBAN)
		voucher = self.assert_posted(
			self.post(row, "pay_invoices", self.pay(row, ("Sales Invoice", invoice)))
		)
		answer = self.as_user(
			s.ACCOUNTANT, api.undo, row, "Payment Entry", voucher["name"], "cancel", "Wrong invoice"
		)
		self.assertTrue(answer["ok"], answer)
		self.assertEqual(self.outstanding("Sales Invoice", invoice), 1190.0)
		self.assertEqual(
			frappe.db.get_value(
				"Payment Schedule", {"parent": invoice, "parenttype": "Sales Invoice"}, "discounted_amount"
			),
			0,
		)
		self.assertEqual(self.unallocated(row), 1166.2)
		self.assertEqual(
			frappe.db.get_value(
				"Payment Schedule",
				{"parent": invoice, "parenttype": "Sales Invoice"},
				["paid_amount", "discounted_amount", "outstanding"],
			),
			(0.0, 0.0, 1190.0),
		)

	def test_a_discount_as_an_amount_and_an_invoice_line_without_tax(self):
		invoice = s.sales_invoice(
			1000.0,
			payment_terms_template="Bankbote 10.00 30 days",
			disable_rounded_total=1,
			items=[{"item_code": s.ITEM, "qty": 1, "rate": 1000.0, "income_account": self.accounts.supply}],
		)
		self.assertEqual(frappe.db.get_value("Sales Invoice", invoice, "grand_total"), 1000.0)
		row = s.bank_row(self.site.giro, 990.0, iban=data.CUSTOMER_IBAN)
		preview, _version = self.shown(row, "pay_invoices", self.pay(row, ("Sales Invoice", invoice)))
		self.assertEqual(len(preview["discounts"]), 1, preview["notes"])
		voucher = self.assert_posted(
			self.post(row, "pay_invoices", self.pay(row, ("Sales Invoice", invoice)))
		)
		self.assertEqual(
			self.ledger(voucher["name"]),
			sorted(
				[
					(self.site.giro_ledger, 990.0, 0.0),
					(self.accounts.granted_supply, 10.0, 0.0),
					(self.site.receivable, 0.0, 1000.0),
				]
			),
		)

	def test_cash_accounting_books_no_discount_and_says_why(self):
		# Cash accounting needs its VAT transfer accounts: without them the payment is refused before any discount.
		s.set_cash_accounting_on(self.accounts.output_19, self.vat_transfer_accounts)
		invoice = self.sale()
		row = s.bank_row(self.site.giro, 1166.20, iban=data.CUSTOMER_IBAN)
		preview, _version = self.shown(row, "pay_invoices", self.pay(row, ("Sales Invoice", invoice)))
		self.assertEqual(preview["discounts"], [])
		self.assertIn(discount.RECEIVED_CONSIDERATION, [note["code"] for note in preview["notes"]])


class AfterThePeriodSiteTest(DiscountCase):
	"""After its period the discount is offered and taken only when the person accepts it in the choice."""

	def late_sale(self) -> tuple[str, str]:
		invoice = self.sale(days_ago=40, due_in=30)
		return invoice, s.bank_row(self.site.giro, 1166.20, iban=data.CUSTOMER_IBAN)

	def test_the_preview_offers_the_discount_and_books_none_until_it_is_accepted(self):
		invoice, row = self.late_sale()
		preview, _version = self.shown(row, "pay_invoices", self.pay(row, ("Sales Invoice", invoice)))
		self.assertEqual(preview["discounts"], [])
		self.assertEqual(
			[(note["code"], note["params"]) for note in preview["notes"]][-1],
			(
				discount.PERIOD_ENDED_OFFERED,
				{"invoice": invoice, "date": str(s.day(10)), "discount": "23.80"},
			),
		)

	def test_accepted_it_settles_the_invoice_in_full_with_the_tax_corrected(self):
		invoice, row = self.late_sale()
		choice = self.pay(row, ("Sales Invoice", invoice)) | {"late_discounts": [invoice]}
		preview, _version = self.shown(row, "pay_invoices", choice)
		self.assertEqual(
			[(item["invoice"], item["after_period"]) for item in preview["discounts"]], [(invoice, True)]
		)
		voucher = self.assert_posted(self.post(row, "pay_invoices", choice))["name"]
		self.assertEqual(
			self.ledger(voucher),
			sorted(
				[
					(self.accounts.granted_19, 20.0, 0.0),
					(self.accounts.output_19, 3.8, 0.0),
					(self.site.giro_ledger, 1166.2, 0.0),
					(self.site.receivable, 0.0, 1190.0),
				]
			),
		)
		self.assertEqual(self.outstanding("Sales Invoice", invoice), 0)

	def test_an_acceptance_must_name_a_chosen_invoice(self):
		invoice, row = self.late_sale()
		for late in (["RE-OTHER"], [invoice, invoice], "everything", [{"name": invoice}]):
			with self.subTest(late=late):
				choice = self.pay(row, ("Sales Invoice", invoice)) | {"late_discounts": late}
				self.assert_refused(self.preview(row, "pay_invoices", choice), "invalid_choice")

	def test_a_shortfall_that_is_no_agreed_discount_stays_open_also_when_accepted(self):
		invoice = self.sale(days_ago=40, due_in=30)
		row = s.bank_row(self.site.giro, 1150.00, iban=data.CUSTOMER_IBAN)
		choice = self.pay(row, ("Sales Invoice", invoice)) | {"late_discounts": [invoice]}
		voucher = self.assert_posted(self.post(row, "pay_invoices", choice))["name"]
		self.assertEqual(
			self.ledger(voucher),
			sorted([(self.site.giro_ledger, 1150.0, 0.0), (self.site.receivable, 0.0, 1150.0)]),
		)
		self.assertEqual(self.outstanding("Sales Invoice", invoice), 40.0)


class ItemTaxTemplateSiteTest(DiscountCase):
	"""A German chart with item tax templates: the tax rows of the invoice carry the rate 0 and ERPNext takes the
	rate of each line from its item tax template."""

	def test_a_sale_at_19_and_7_percent_with_tax_rows_at_0_is_split_by_the_rates_of_its_lines(self):
		a = self.accounts
		invoice = s.sales_invoice(
			800.0,
			payment_terms_template="Bankbote 2 % 30 days",
			disable_rounded_total=1,
			items=[
				{"item_code": ITEM_19, "qty": 1, "rate": 500.0, "income_account": a.revenue},
				{"item_code": ITEM_7, "qty": 1, "rate": 300.0, "income_account": a.revenue_7},
			],
			taxes=[
				{
					"charge_type": "On Net Total",
					"account_head": a.output_19,
					"rate": 0,
					"description": "USt 19 %",
				},
				{
					"charge_type": "On Net Total",
					"account_head": a.output_7,
					"rate": 0,
					"description": "USt 7 %",
				},
			],
		)
		document = frappe.get_doc("Sales Invoice", invoice)
		self.assertEqual([(tax.rate, tax.tax_amount) for tax in document.taxes], [(0.0, 95.0), (0.0, 21.0)])
		row = s.bank_row(self.site.giro, 897.68, iban=data.CUSTOMER_IBAN)
		voucher = self.assert_posted(
			self.post(row, "pay_invoices", self.pay(row, ("Sales Invoice", invoice)))
		)["name"]
		self.assertEqual(
			self.ledger(voucher),
			sorted(
				[
					(self.site.giro_ledger, 897.68, 0.0),
					(a.granted_19, 10.0, 0.0),
					(a.output_19, 1.9, 0.0),
					(a.granted_7, 6.0, 0.0),
					(a.output_7, 0.42, 0.0),
					(self.site.receivable, 0.0, 916.0),
				]
			),
		)


class CandidatesTest(DiscountCase):
	def test_the_candidate_gives_the_reason_of_the_amount_less_the_discount(self):
		invoice = self.sale()
		row = s.bank_row(self.site.giro, 1166.20, iban=data.CUSTOMER_IBAN, description=f"RE {invoice}")
		(candidate,) = [item for item in self.detail(row)["candidates"] if item["name"] == invoice]
		reasons = {reason["code"]: reason["params"] for reason in candidate["reasons"]}
		self.assertEqual(reasons["amount_equals_discounted"], {"date": str(add_days(s.day(20), 30))})

	def test_the_list_reads_the_details_of_matching_invoices_at_a_fixed_cost(self):
		def queries() -> int:
			self.rows()
			with mock.patch.object(frappe.db, "sql", wraps=frappe.db.sql) as sql:
				self.rows()
			return sql.call_count

		def paid_less_discount(index: int):
			invoice = self.sale(100.0 + index, 0.0)
			total = Decimal(str(frappe.db.get_value("Sales Invoice", invoice, "grand_total")))
			amount = total - discount.round_cents(total * Decimal("0.02"))
			s.bank_row(self.site.giro, float(amount), iban=data.CUSTOMER_IBAN, transaction_id=f"cost-{index}")

		for index in range(2):
			paid_less_discount(index)
		few = queries()
		for index in range(2, 12):
			paid_less_discount(index)
		self.assertEqual(queries(), few)


class CashAccountingDiscountTest(DiscountCase):
	"""A company taxed on payments received books no early payment discount: the preview says why for each invoice
	with a discount term, the list gives the same reason at the candidate, and the amount less the discount is a part
	payment with the transfer of the tax it contains (the tax treatment of the discount is a question for the tax
	advisor)."""

	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.vat_transfer_accounts = s.make_vat_transfer_accounts()

	def setUp(self):
		super().setUp()
		s.set_cash_accounting_on(self.accounts.output_19, self.vat_transfer_accounts)

	def test_the_amount_less_the_discount_is_a_part_payment_with_its_transfer(self):
		invoice = self.sale()
		row = s.bank_row(self.site.giro, 1166.20, iban=data.CUSTOMER_IBAN, description=f"RE {invoice}")
		choice = self.pay(row, ("Sales Invoice", invoice))
		preview, _version = self.shown(row, "pay_invoices", choice)
		self.assertEqual(preview["discounts"], [])
		self.assertIn(
			(discount.RECEIVED_CONSIDERATION, invoice),
			[(note["code"], note["params"].get("invoice")) for note in preview["notes"]],
		)
		voucher = self.assert_posted(self.post(row, "pay_invoices", choice))["name"]
		due = self.vat_transfer_accounts.due_for(self.accounts.output_19)
		self.assertEqual(
			[
				(tax.account_head, tax.add_deduct_tax, tax.tax_amount)
				for tax in frappe.get_doc("Payment Entry", voucher).taxes
			],
			[(self.accounts.output_19, "Deduct", 186.2), (due, "Add", 186.2)],
		)
		self.assertEqual(frappe.db.get_value("Sales Invoice", invoice, "outstanding_amount"), 23.8)
		self.assertEqual(frappe.db.count("Journal Entry", {"cheque_no": row}), 0)

	def test_the_candidate_says_that_the_discount_is_not_booked(self):
		invoice = self.sale()
		row = s.bank_row(self.site.giro, 1166.20, iban=data.CUSTOMER_IBAN, description=f"RE {invoice}")

		def codes() -> set[str]:
			(candidate,) = [item for item in self.detail(row)["candidates"] if item["name"] == invoice]
			return {reason["code"] for reason in candidate["reasons"]}

		refused, booked = "discount_not_booked_cash_accounting", "amount_equals_discounted"
		self.assertEqual(codes() & {refused, booked}, {refused})
		s.set_agreed_consideration()
		self.assertEqual(codes() & {refused, booked}, {booked})
