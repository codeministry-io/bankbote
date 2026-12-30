"""A second company of the site without Reconciliation Settings, with a bank account and a bank transaction (docs/reconciliation.md, "A company without
settings"): the page does not offer it, every method of the workbench refuses it with the sentence that it is not set
up, the interface gives no settings, the scheduled job leaves it alone, and the company with settings works as
before."""

from unittest import mock

import frappe

from bankbote import interface
from bankbote.reconciliation import api, logo_job, reading
from bankbote.tests import helpers
from bankbote.tests import reconciliation_site as s
from bankbote.tests.reconciliation_site import COMPANY
from bankbote.tests.test_reconciliation_reading import ReadingCase

WITHOUT = "Bankbote Ohne Abgleich GmbH"
WITHOUT_IBAN = "DE02123456780000000077"


class CompanyWithoutSettingsTest(ReadingCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		helpers.make_company(WITHOUT, "BOA")
		cls.account = helpers.make_bank_account("Giro Ohne Abgleich", WITHOUT, WITHOUT_IBAN)
		frappe.db.delete("Reconciliation Settings", {"company": WITHOUT})
		frappe.db.commit()  # nosemgrep: frappe-manual-commit -- the company outlives the rollback of each test

	def admin(self, method, *args, **kwargs):
		return self.as_user("Administrator", method, *args, **kwargs)

	def test_the_page_offers_only_the_company_with_settings(self):
		companies = [company["name"] for company in self.admin(api.context)["companies"]]
		self.assertIn(COMPANY, companies)
		self.assertNotIn(WITHOUT, companies)

	def test_each_method_for_the_company_says_it_is_not_set_up(self):
		for method, args in (
			(api.rows, {"company": WITHOUT, "from_date": str(s.day(40)), "to_date": str(s.day(0))}),
			(api.transit, {"company": WITHOUT}),
		):
			with self.subTest(method=method.__name__), self.assertRaises(frappe.ValidationError) as refused:
				self.admin(method, **args)
			self.assertIn(reading.NOT_SET_UP.format(WITHOUT), str(refused.exception))

	def test_the_detail_and_the_preview_of_its_bank_transaction_say_it_is_not_set_up(self):
		row = s.bank_row(self.account, -12.50, company=WITHOUT, description="Kontoführung")
		for method, args in (
			(api.row, {"bank_transaction": row}),
			(api.preview, {"bank_transaction": row, "kind": "bank_fee", "choice": "{}"}),
		):
			with self.subTest(method=method.__name__), self.assertRaises(frappe.ValidationError) as refused:
				self.admin(method, **args)
			self.assertIn(reading.NOT_SET_UP.format(WITHOUT), str(refused.exception))

	def test_the_interface_gives_no_settings(self):
		self.assertIsNone(interface.bank_settings(WITHOUT))

	def test_the_scheduled_job_leaves_the_company_alone(self):
		with mock.patch.object(logo_job, "run_company") as run_company:
			logo_job.run()
		self.assertNotIn(WITHOUT, [call.args[0] for call in run_company.call_args_list])

	def test_the_company_with_settings_works_as_before(self):
		self.assertIn("groups", self.rows())
