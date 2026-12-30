"""Whether the company is taxed on payments received, read at call time from the tax regime ERP-Germany keeps on the
company (Company.tax_regimes), for the bank date of each payment (docs/reconciliation.md, "Early payment discount"). The classes for a
site with ERP-Germany run only where it is installed, the class for a site without it only where it is not; the CI
runs this module on the site without ERP-Germany with every other test and once more after installing ERP-Germany
(.github/workflows/app.yml)."""

import unittest
from unittest import mock

import frappe

from bankbote.patches import report_cash_accounting_mark as patch
from bankbote.reconciliation import discount, facts, reading
from bankbote.tests import reconciliation_data as data
from bankbote.tests import reconciliation_site as s
from bankbote.tests.reconciliation_site import COMPANY
from bankbote.tests.test_reconciliation_discount_site import DiscountCase

OWNER = "erp_germany"


def owner_installed() -> bool:
	return OWNER in frappe.get_installed_apps()


class WithoutErpGermanyTest(DiscountCase):
	@classmethod
	def setUpClass(cls):
		if owner_installed():
			raise unittest.SkipTest("ERP-Germany is installed; this class is for a site without it")
		super().setUpClass()

	def test_every_day_answers_that_no_app_records_the_tax_regime(self):
		taxation = reading.taxation(COMPANY)
		self.assertEqual(taxation, facts.Taxation())
		self.assertEqual(taxation.on(s.day(3)), facts.NO_TAX_REGIME_APP)

	def test_the_discount_is_booked_as_for_a_company_taxed_on_agreed_consideration(self):
		invoice = self.sale()
		row = s.bank_row(self.site.giro, 1166.20, iban=data.CUSTOMER_IBAN)
		preview, _version = self.shown(row, "pay_invoices", self.pay(row, ("Sales Invoice", invoice)))
		self.assertEqual(preview["discounts"][0]["amount"], "23.80")

	def test_the_patch_says_that_the_mark_needs_erp_germany(self):
		message = patch.report(COMPANY, s.day(0))
		self.assertIn(COMPANY, message)
		self.assertIn("ERP-Germany is not installed", message)


class WithErpGermanyCase(DiscountCase):
	@classmethod
	def setUpClass(cls):
		if not owner_installed():
			raise unittest.SkipTest("ERP-Germany is not installed; this class is for a site with it")
		super().setUpClass()

	def setUp(self):
		super().setUp()
		frappe.db.delete("Company Tax Regime", {"parent": COMPANY, "parenttype": "Company"})

	def regime(self, vat_taxation: str, from_days_ago: int, to_days_ago: int | None = None):
		"""A row of the tax regime on the company, after the rows already there, until the rollback. It is written as
		a row of the table, without saving the company, which would run every hook of ERPNext's Company."""
		frappe.get_doc(
			{
				"doctype": "Company Tax Regime",
				"parent": COMPANY,
				"parenttype": "Company",
				"parentfield": "tax_regimes",
				"idx": frappe.db.count("Company Tax Regime", {"parent": COMPANY, "parenttype": "Company"})
				+ 1,
				"vat_taxation": vat_taxation,
				"small_business": 0,
				"permanent_extension": 0,
				"from_date": s.day(from_days_ago),
				"to_date": s.day(to_days_ago) if to_days_ago is not None else None,
			}
		).db_insert()

	def paid_sale(self) -> tuple[dict, str, dict]:
		"""The preview of a payment of 2 % less than a sale of 1,190.00, three days ago, its row and its choice."""
		invoice = self.sale()
		row = s.bank_row(self.site.giro, 1166.20, iban=data.CUSTOMER_IBAN)
		choice = self.pay(row, ("Sales Invoice", invoice))
		preview, _version = self.shown(row, "pay_invoices", choice)
		return preview, row, choice

	def notes(self, preview: dict) -> list[tuple[str, dict]]:
		return [(note["code"], note["params"]) for note in preview["notes"]]


class WithErpGermanyTest(WithErpGermanyCase):
	def test_reads_the_periods_of_the_tax_regime_from_erp_germany(self):
		self.regime("Received Consideration", 30, 6)
		self.regime("Agreed Consideration", 5)
		taxation = reading.taxation(COMPANY)
		self.assertEqual(
			taxation,
			facts.Taxation(
				periods=(
					facts.TaxPeriod(s.day(30), s.day(6), facts.RECEIVED_CONSIDERATION),
					facts.TaxPeriod(s.day(5), None, facts.AGREED_CONSIDERATION),
				),
				recorded=True,
			),
		)
		self.assertEqual(taxation.on(s.day(40)), facts.TAXATION_UNKNOWN)

	def test_taxation_on_payments_received_on_the_bank_date_books_no_discount_and_says_why(self):
		self.regime("Received Consideration", 30)
		preview, _row, choice = self.paid_sale()
		self.assertEqual(preview["discounts"], [])
		self.assertIn(
			(discount.CASH_ACCOUNTING, {"invoice": choice["invoices"][0]["name"], "date": str(s.day(3))}),
			self.notes(preview),
		)

	def test_taxation_on_agreed_consideration_on_the_bank_date_books_the_discount(self):
		self.regime("Received Consideration", 30, 4)
		self.regime("Agreed Consideration", 3)
		preview, row, choice = self.paid_sale()
		self.assertEqual(preview["discounts"][0]["amount"], "23.80")
		self.assert_posted(self.post(row, "pay_invoices", choice))

	def test_a_bank_date_no_period_covers_books_no_discount_and_says_where_to_record_it(self):
		self.regime("Agreed Consideration", 30, 4)
		preview, _row, _choice = self.paid_sale()
		self.assertEqual(preview["discounts"], [])
		self.assertIn(discount.TAXATION_UNKNOWN, [code for code, _params in self.notes(preview)])
		self.assertEqual(
			next(params for code, params in self.notes(preview) if code == discount.TAXATION_UNKNOWN)["date"],
			str(s.day(3)),
		)

	def test_the_list_reads_the_tax_regime_for_the_days_of_its_rows(self):
		self.regime("Agreed Consideration", 5)
		self.regime("Received Consideration", 30, 6)
		s.bank_row(self.site.giro, 1166.20, iban=data.CUSTOMER_IBAN, days_ago=3)
		s.bank_row(self.site.giro, 500.00, iban=data.CUSTOMER_IBAN, days_ago=8)
		taxation = reading.read_site(COMPANY, s.day(10), s.day(0)).settings.taxation
		self.assertEqual(
			(taxation.on(s.day(3)), taxation.on(s.day(8))),
			(facts.AGREED_CONSIDERATION, facts.RECEIVED_CONSIDERATION),
		)

	def test_the_list_reads_the_tax_regime_at_a_fixed_cost_whatever_the_number_of_days(self):
		self.regime("Agreed Consideration", 60)

		def queries() -> int:
			self.rows()
			with mock.patch.object(frappe.db, "sql", wraps=frappe.db.sql) as sql:
				self.rows()
			return sql.call_count

		def row_on(days_ago: int):
			s.bank_row(self.site.giro, 100.0 + days_ago, iban=data.CUSTOMER_IBAN, days_ago=days_ago)

		for days_ago in (2, 3):
			row_on(days_ago)
		few = queries()
		for days_ago in range(4, 14):
			row_on(days_ago)
		self.assertEqual(queries(), few)


class PatchWithErpGermanyTest(WithErpGermanyCase):
	def test_a_mark_that_erp_germany_confirms_needs_nothing(self):
		self.regime("Received Consideration", 30)
		self.assertIn("nothing to do", patch.report(COMPANY, s.day(0)))

	def test_a_mark_that_erp_germany_contradicts_is_reported_and_nothing_is_changed(self):
		self.regime("Agreed Consideration", 30)
		message = patch.report(COMPANY, s.day(0))
		self.assertIn("conflict", message)
		self.assertEqual(
			frappe.get_all("Company Tax Regime", filters={"parent": COMPANY}, pluck="vat_taxation"),
			["Agreed Consideration"],
		)

	def test_a_mark_without_a_period_in_erp_germany_is_reported_and_not_copied(self):
		message = patch.report(COMPANY, s.day(0))
		self.assertIn("records no tax regime", message)
		self.assertEqual(frappe.get_all("Company Tax Regime", filters={"parent": COMPANY}), [])

	def test_a_site_whose_settings_never_had_the_mark_has_nothing_to_report(self):
		self.assertEqual(patch.marked_companies(), [])
