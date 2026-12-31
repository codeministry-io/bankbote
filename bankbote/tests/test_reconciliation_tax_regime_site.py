"""Whether the company is taxed on payments received, from exactly one source per site (docs/reconciliation.md,
"Taxed on payments received"): with ERP-Germany, its tax regime of the company (Company.tax_regimes), read at call
time for the bank date of each payment, and the box of the settings is not read; without it, the box. The classes
for a site with ERP-Germany run only where it is installed, the class for a site without it only where it is not;
the CI runs this module on the site without ERP-Germany with every other test and once more after installing
ERP-Germany (.github/workflows/app.yml)."""

import unittest
from unittest import mock

import frappe

from bankbote.bankbote_reconciliation.doctype.reconciliation_settings import reconciliation_settings as form
from bankbote.patches import report_cash_accounting_mark as patch
from bankbote.reconciliation import discount, facts, ranking, reading, settings, tax_regime
from bankbote.tests import reconciliation_data as data
from bankbote.tests import reconciliation_site as s
from bankbote.tests.reconciliation_site import COMPANY
from bankbote.tests.tax_regime_rows import clear_regime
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

	def paid_sale(self) -> dict:
		invoice = self.sale()
		row = s.bank_row(self.site.giro, 1166.20, iban=data.CUSTOMER_IBAN)
		preview, _version = self.shown(row, "pay_invoices", self.pay(row, ("Sales Invoice", invoice)))
		return preview

	def test_the_box_of_the_settings_answers_every_day(self):
		self.assertEqual(tax_regime.taxation(COMPANY, s.day(10), s.day(0)), facts.Taxation())
		self.assertEqual(
			tax_regime.taxation(COMPANY, s.day(10), s.day(0), True).on(s.day(3)), facts.MARKED_CASH_ACCOUNTING
		)

	def test_without_the_box_the_discount_is_booked(self):
		self.assertEqual(self.paid_sale()["discounts"][0]["amount"], "23.80")

	def test_with_the_box_the_discount_is_refused_as_on_main(self):
		frappe.db.set_value("Reconciliation Settings", COMPANY, "cash_accounting", 1)
		preview = self.paid_sale()
		self.assertEqual(preview["discounts"], [])
		self.assertIn(discount.CASH_ACCOUNTING, [note["code"] for note in preview["notes"]])

	def test_the_form_shows_the_box_and_no_note(self):
		self.assertEqual(
			form.tax_regime_note(COMPANY, True, s.day(0)),
			{"recorded": False, "where": None, "note": None, "removable": False},
		)

	def test_the_patch_reports_nothing(self):
		frappe.db.set_value("Reconciliation Settings", COMPANY, "cash_accounting", 1)
		with mock.patch.object(frappe, "log_error") as log_error:
			patch.execute()
		log_error.assert_not_called()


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
	def test_reads_the_rows_of_a_range_from_erp_germany_and_answers_each_day_by_its_rule(self):
		self.regime("Received Consideration", 30, 6)
		self.regime("Agreed Consideration", 5)
		self.regime("Agreed Consideration", 60, 50)
		taxation = tax_regime.taxation(COMPANY, s.day(40), s.day(0))
		self.assertEqual(
			[(row["from_date"], row["vat_taxation"]) for row in taxation.rows],
			[(s.day(30), "Received Consideration"), (s.day(5), "Agreed Consideration")],
		)
		self.assertEqual(
			[taxation.on(s.day(days)) for days in (40, 10, 6, 5, 0)],
			[
				facts.TAXATION_UNKNOWN,
				facts.RECEIVED_CONSIDERATION,
				facts.RECEIVED_CONSIDERATION,
				facts.AGREED_CONSIDERATION,
				facts.AGREED_CONSIDERATION,
			],
		)

	def test_taxation_on_payments_received_on_the_bank_date_books_no_discount_and_says_why(self):
		"""The company has the VAT transfer accounts a payment under received consideration needs."""
		s.set_cash_accounting_on(self.accounts.output_19, s.make_vat_transfer_accounts())
		clear_regime(COMPANY)
		self.regime("Received Consideration", 30)
		preview, _row, choice = self.paid_sale()
		self.assertEqual(preview["discounts"], [])
		self.assertIn(
			(
				discount.RECEIVED_CONSIDERATION,
				{"invoice": choice["invoices"][0]["name"], "date": str(s.day(3))},
			),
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


class BoxWithErpGermanyTest(WithErpGermanyCase):
	def setUp(self):
		super().setUp()
		frappe.db.set_value("Reconciliation Settings", COMPANY, "cash_accounting", 1)

	def test_the_box_is_not_read_where_erp_germany_records_the_tax_regime(self):
		self.regime("Agreed Consideration", 30)
		self.assertEqual(
			tax_regime.taxation(COMPANY, s.day(3), s.day(3), True).on(s.day(3)), facts.AGREED_CONSIDERATION
		)
		preview, _row, _choice = self.paid_sale()
		self.assertEqual(preview["discounts"][0]["amount"], "23.80")

	def test_the_form_hides_the_box_says_where_the_regime_is_and_notes_a_conflict_or_a_missing_record(self):
		where = settings.TAX_REGIME_IN_ERP_GERMANY
		self.assertEqual(
			form.tax_regime_note(COMPANY, True, s.day(0)),
			{"recorded": True, "where": where, "note": settings.MARK_NOT_RECORDED, "removable": True},
		)
		self.regime("Agreed Consideration", 30)
		self.assertEqual(form.tax_regime_note(COMPANY, True, s.day(0))["note"], settings.MARK_CONFLICT)
		self.assertIsNone(form.tax_regime_note(COMPANY, False, s.day(0))["note"])
		self.assertFalse(form.tax_regime_note(COMPANY, False, s.day(0))["removable"])

	def test_the_note_goes_once_erp_germany_confirms_the_box(self):
		self.regime("Received Consideration", 30)
		self.assertEqual(
			form.tax_regime_note(COMPANY, True, s.day(0)),
			{"recorded": True, "where": settings.TAX_REGIME_IN_ERP_GERMANY, "note": None, "removable": False},
		)

	def test_the_settings_document_carries_the_note_for_the_form(self):
		doc = frappe.get_doc("Reconciliation Settings", COMPANY)
		doc.run_method("onload")
		self.assertEqual(doc.get_onload().tax_regime["note"], settings.MARK_NOT_RECORDED)

	def test_the_patch_reports_each_ticked_box_in_the_error_log(self):
		with mock.patch.object(frappe, "log_error") as log_error:
			patch.execute()
		messages = [call.kwargs["message"] for call in log_error.call_args_list]
		self.assertTrue(
			any(COMPANY in message and "records no tax regime" in message for message in messages)
		)


class PatchWithErpGermanyTest(WithErpGermanyCase):
	def test_a_mark_that_erp_germany_confirms_needs_nothing(self):
		self.regime("Received Consideration", 30)
		self.assertIn("confirmed, nothing to do", patch.report(COMPANY, s.day(0))[0])

	def test_a_mark_that_erp_germany_contradicts_is_reported_and_nothing_is_changed(self):
		self.regime("Agreed Consideration", 30)
		message = patch.report(COMPANY, s.day(0))[0]
		self.assertIn("conflict", message)
		self.assertEqual(
			frappe.get_all("Company Tax Regime", filters={"parent": COMPANY}, pluck="vat_taxation"),
			["Agreed Consideration"],
		)

	def test_a_mark_without_a_period_in_erp_germany_is_reported_and_not_copied(self):
		message = patch.report(COMPANY, s.day(0))[0]
		self.assertIn("records no tax regime", message)
		self.assertEqual(frappe.get_all("Company Tax Regime", filters={"parent": COMPANY}), [])

	def test_only_a_ticked_box_is_reported(self):
		frappe.db.set_value("Reconciliation Settings", COMPANY, "cash_accounting", 0)
		self.assertNotIn(COMPANY, patch.marked_companies())
		frappe.db.set_value("Reconciliation Settings", COMPANY, "cash_accounting", 1)
		self.assertIn(COMPANY, patch.marked_companies())


class FormWithErpGermanyTest(WithErpGermanyCase):
	def test_a_day_without_a_recorded_regime_is_noted_also_with_the_box_clear(self):
		self.assertEqual(
			form.tax_regime_note(COMPANY, False, s.day(0)),
			{
				"recorded": True,
				"where": settings.TAX_REGIME_IN_ERP_GERMANY,
				"note": settings.NOT_RECORDED,
				"removable": False,
			},
		)

	def test_the_list_says_why_a_payment_less_the_discount_gets_no_discount(self):
		self.regime("Received Consideration", 60)
		invoice = self.sale()
		row = s.bank_row(self.site.giro, 1166.20, iban=data.CUSTOMER_IBAN, description=invoice)
		(candidate,) = [item for item in self.detail(row)["candidates"] if item["name"] == invoice]
		codes = [found["code"] for found in candidate["reasons"]]
		self.assertIn(ranking.DISCOUNT_NOT_BOOKED_CASH_ACCOUNTING, codes)
		self.assertNotIn(ranking.AMOUNT_EQUALS_DISCOUNTED, codes)

	def test_a_box_that_erp_germany_confirms_is_printed_by_the_patch_but_logged_as_no_error(self):
		frappe.db.set_value("Reconciliation Settings", COMPANY, "cash_accounting", 1)
		self.regime("Received Consideration", 30)
		with mock.patch.object(frappe, "log_error") as log_error:
			patch.execute()
		log_error.assert_not_called()


MODULE_MISSING, FUNCTION_MISSING, OWNER_RAISES = "module missing", "function missing", "owner raises"


OLDER = {
	MODULE_MISSING: (
		facts.TAX_REGIME_APP_TOO_OLD,
		discount.TAX_REGIME_APP_TOO_OLD,
		settings.TAX_REGIME_APP_TOO_OLD,
	),
	FUNCTION_MISSING: (
		facts.TAX_REGIME_APP_TOO_OLD,
		discount.TAX_REGIME_APP_TOO_OLD,
		settings.TAX_REGIME_APP_TOO_OLD,
	),
	OWNER_RAISES: (
		facts.TAX_REGIME_APP_FAILED,
		discount.TAX_REGIME_APP_FAILED,
		settings.TAX_REGIME_APP_FAILED,
	),
}


class OlderErpGermanyTest(WithErpGermanyCase):
	"""An installed ERP-Germany that does not give the tax regime: a release before the first one with it (no module
	erp_germany.identity, or no function tax_regimes), or one whose function raises. Nothing raises in Bankbote; the
	day is unknown and every place says why."""

	def older(self, failure: str):
		real = frappe.get_attr

		def get_attr(name, *args, **kwargs):
			if name in (tax_regime.TAX_REGIMES, tax_regime.REGIME_ON):
				if failure == MODULE_MISSING:
					raise ModuleNotFoundError("No module named 'erp_germany.identity'")
				if failure == FUNCTION_MISSING and name == tax_regime.TAX_REGIMES:
					raise AttributeError("module 'erp_germany.identity' has no attribute 'tax_regimes'")
				if failure == OWNER_RAISES and name == tax_regime.TAX_REGIMES:

					def broken(*arguments):
						frappe.throw("The tax regime cannot be read.")

					return broken
			return real(name, *args, **kwargs)

		return mock.patch.object(frappe, "get_attr", side_effect=get_attr)

	def test_the_day_is_unknown_and_said_as_such(self):
		for failure, (answer, _code, _note) in OLDER.items():
			with self.subTest(failure=failure), self.older(failure):
				self.assertEqual(tax_regime.taxation(COMPANY, s.day(3), s.day(3)).on(s.day(3)), answer)

	def test_the_preview_refuses_the_discount_with_its_own_reason(self):
		self.regime("Agreed Consideration", 60)
		for failure, (_answer, code, _note) in OLDER.items():
			with self.subTest(failure=failure), self.older(failure):
				preview, _row, _choice = self.paid_sale()
				self.assertEqual(preview["discounts"], [])
				self.assertIn(code, [found for found, _params in self.notes(preview)])

	def test_the_list_opens(self):
		s.bank_row(self.site.giro, 1166.20, iban=data.CUSTOMER_IBAN)
		for failure in OLDER:
			with self.subTest(failure=failure), self.older(failure):
				self.assertTrue(self.rows()["groups"])

	def test_the_form_opens_and_shows_the_message(self):
		for failure, (_answer, _code, note) in OLDER.items():
			with self.subTest(failure=failure), self.older(failure):
				doc = frappe.get_doc("Reconciliation Settings", COMPANY)
				doc.run_method("onload")
				self.assertEqual(doc.get_onload().tax_regime["note"], note)

	def test_the_patch_reports_it_and_migrate_goes_on(self):
		frappe.db.set_value("Reconciliation Settings", COMPANY, "cash_accounting", 1)
		for failure in OLDER:
			with (
				self.subTest(failure=failure),
				self.older(failure),
				mock.patch.object(frappe, "log_error") as log,
			):
				patch.execute()
				(call,) = [item for item in log.call_args_list if COMPANY in item.kwargs["message"]]
				expected = "older than the first release" if failure != OWNER_RAISES else "could not give"
				self.assertIn(expected, call.kwargs["message"])
