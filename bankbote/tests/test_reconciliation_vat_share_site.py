"""The transfer of output tax on a site with ERP-Germany: its own functions give what the shared file of cases says, and
the payments, refusals, settings and vouchers of other apps that the other modules test with a stand-in behave alike
with the tax regime of the company and the share of tax read from the app itself. The CI runs this module after it has
installed ERP-Germany (.github/workflows/app.yml); without it every class is skipped."""

import unittest

import frappe

from bankbote.reconciliation import facts, tax_regime
from bankbote.tests import reconciliation_site as s
from bankbote.tests import tax_regime_rows as regime
from bankbote.tests import test_interface_vat_transfer as interface_cases
from bankbote.tests import test_reconciliation_posting as posting_cases
from bankbote.tests import test_reconciliation_providers as provider_cases
from bankbote.tests import test_reconciliation_settings as settings_cases
from bankbote.tests.reconciliation_site import COMPANY
from bankbote.tests.test_vat_share import check_cases


class WithErpGermany:
	"""Mixed in before a test class: it runs only where ERP-Germany is installed, and nothing stands in for it."""

	@classmethod
	def setUpClass(cls):
		if not regime.owner_installed():
			raise unittest.SkipTest("ERP-Germany is not installed; this class is for a site with it")
		regime.stop_stand_in()
		super().setUpClass()


class VatShareOfErpGermanyTest(WithErpGermany, posting_cases.CashAccountingCase):
	def test_the_functions_are_those_of_the_app_and_give_what_the_shared_cases_say(self):
		share = tax_regime.vat_share()
		self.assertEqual(share.unavailable, "")
		self.assertEqual(
			{share.tax_share.__module__, share.tax_of_payment.__module__, share.beyond_tax.__module__},
			{"erp_germany.vat_share"},
		)
		check_cases(self, share.tax_share, share.tax_of_payment)

	def test_the_regime_is_that_of_the_company(self):
		self.assertEqual(
			tax_regime.taxation(COMPANY, s.day(3), s.day(3)).on(s.day(3)), facts.RECEIVED_CONSIDERATION
		)
		self.assertEqual(
			frappe.get_all("Company Tax Regime", filters={"parent": COMPANY}, pluck="vat_taxation"),
			["Received Consideration"],
		)


class FullPaymentTest(WithErpGermany, posting_cases.CashAccountingFullPaymentTest):
	pass


class PartPaymentsTest(WithErpGermany, posting_cases.CashAccountingPartPaymentsTest):
	pass


class WithoutPairsTest(WithErpGermany, posting_cases.CashAccountingWithoutPairsTest):
	pass


class PreviewTest(WithErpGermany, posting_cases.CashAccountingPreviewTest):
	pass


class UndoTest(WithErpGermany, posting_cases.CashAccountingUndoTest):
	pass


class RefusalTest(WithErpGermany, posting_cases.CashAccountingRefusalTest):
	pass


class FurtherRefusalTest(WithErpGermany, posting_cases.CashAccountingFurtherRefusalTest):
	pass


class AssignTest(WithErpGermany, posting_cases.CashAccountingAssignTest):
	pass


class OtherKindsTest(WithErpGermany, posting_cases.CashAccountingOtherKindsTest):
	pass


class MonthTest(WithErpGermany, posting_cases.CashAccountingMonthTest):
	pass


class ConfirmTest(WithErpGermany, provider_cases.ConfirmWithCashAccountingTest):
	pass


class SettingsTest(WithErpGermany, settings_cases.ReconciliationVatTransferAccountsTest):
	pass


class SameTransferTest(WithErpGermany, interface_cases.SameTransferTest):
	pass


class RefusedAsByHandTest(WithErpGermany, interface_cases.RefusedAsByHandTest):
	pass


class OnlyThroughTheInterfaceTest(WithErpGermany, interface_cases.OnlyThroughTheInterfaceTest):
	pass


class OtherTaxationTest(WithErpGermany, interface_cases.OtherTaxationTest):
	pass
