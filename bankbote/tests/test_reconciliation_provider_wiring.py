"""The provider of rule proposals wired into the methods of the page: proposals in the list and the detail,
bookings and undos by hand recorded with the provider, a failed record rolling back only its own row, and
everything as before without a provider."""

import json
from unittest import mock

import frappe

from bankbote.reconciliation import api, providers
from bankbote.tests import reconciliation_data as data
from bankbote.tests import reconciliation_fake_provider as fake
from bankbote.tests import reconciliation_site as s
from bankbote.tests.test_reconciliation_posting import PostingCase


class WiringCase(PostingCase):
	def setUp(self):
		super().setUp()
		for provider in (fake.PROVIDER, fake.UNDOING):
			provider.reset()
		frappe.local.message_log = []

	def provider(self, entry: str = fake.UNDOING_ENTRY):
		return self.patch_hooks({providers.HOOK: [entry]})

	def recorded(self, method: str) -> list[tuple]:
		return [call for call in fake.UNDOING.calls if call[0] == method]


class WithoutAProviderTest(WiringCase):
	def test_everything_is_as_before(self):
		name = s.bank_row(self.site.giro, -7.5)
		value = self.rows()
		self.assertNotIn("proposal", [group["code"] for group in value["groups"]])
		self.assert_posted(self.post(name, "bank_fee"))
		self.assertEqual((fake.PROVIDER.calls, fake.UNDOING.calls), ([], []))


class ProposalsTest(WiringCase):
	def test_the_list_and_the_detail_show_the_proposals_of_the_provider(self):
		proposed = s.bank_row(self.site.giro, -950.0, description="Rent")
		s.bank_row(self.site.giro, -12.0, description="Other")
		fake.UNDOING.with_proposal = {proposed}
		with self.provider():
			value = self.rows()
			self.assertEqual(
				value["groups"][0], {"code": "proposal", "label": "Proposal of a rule", "count": 1}
			)
			self.assertEqual([(row["name"], row["state"]) for row in value["rows"]], [(proposed, "proposal")])
			self.assertEqual(self.detail(proposed)["row"]["state"], "proposal")
		self.assertEqual(len(self.recorded("proposals")), 2)


class RecordManualTest(WiringCase):
	def test_a_booking_by_hand_is_recorded_with_what_the_person_saw(self):
		invoice = s.sales_invoice(1190.0)
		name = s.bank_row(self.site.giro, 1190.0, description=f"RE {invoice}", iban=data.CUSTOMER_IBAN)
		with self.provider():
			preview, _version = self.shown(
				name, "pay_invoices", {"invoices": [{"doctype": "Sales Invoice", "name": invoice}]}
			)
			voucher = self.assert_posted(
				self.post(name, "pay_invoices", {"invoices": [{"doctype": "Sales Invoice", "name": invoice}]})
			)
		((_method, row, result, shown),) = self.recorded("record_manual")
		self.assertEqual((row, result), (name, voucher))
		self.assertEqual(shown["chosen"], 0)
		self.assertEqual(shown["candidates"][0]["reference"], {"doctype": "Sales Invoice", "name": invoice})
		self.assertEqual(shown["preview_digest"], preview["preview_digest"])

	def test_a_record_that_fails_rolls_the_booking_back_and_refuses(self):
		fake.UNDOING.writes = True
		fake.UNDOING.raises = {
			"record_manual": fake.Refused("row_not_writable", "You may not change the row.")
		}
		name = s.bank_row(self.site.giro, -7.5)
		with self.provider():
			before = self.counts()
			answer = self.post(name, "bank_fee")
		self.assert_refused(answer, providers.NotRecorded.reason, "You may not change the row.")
		self.assertEqual(self.counts(), before)
		self.assertEqual(self.unallocated(name), 7.5)
		self.assertEqual(frappe.local.message_log, [])

	def test_post_many_skips_only_the_row_whose_record_fails(self):
		good = s.bank_row(self.site.giro, -7.5)
		bad = s.bank_row(self.site.giro, -2.9)
		real = fake.UNDOING.record_manual

		def record(bank_transaction, result, shown):
			if bank_transaction == bad:
				raise fake.Refused("row_not_writable", "You may not change the row.")
			return real(bank_transaction, result, shown)

		with self.provider(), mock.patch.object(fake.UNDOING, "record_manual", record):
			items = []
			for name in (good, bad):
				preview, version = self.shown(name, "bank_fee")
				items.append(
					{
						"bank_transaction": name,
						"kind": "bank_fee",
						"choice": {},
						"preview_digest": preview["preview_digest"],
						"row_version": version,
					}
				)
			answer = self.as_user(s.ACCOUNTANT, api.post_many, json.dumps(items))
		self.assertEqual(
			[(item["bank_transaction"], item["ok"]) for item in answer["results"]],
			[(good, True), (bad, False)],
		)
		self.assertEqual(answer["results"][1]["reason"], providers.NotRecorded.reason)
		self.assertEqual((self.unallocated(good), self.unallocated(bad)), (0, 2.9))


class RecordUndoTest(WiringCase):
	def posted(self, name: str) -> str:
		with self.provider():
			return self.assert_posted(self.post(name, "bank_fee"))["name"]

	def undo(self, name: str, voucher: str) -> dict:
		with self.provider():
			return self.as_user(
				s.ACCOUNTANT, api.undo, name, "Journal Entry", voucher, "cancel", "Wrong account"
			)

	def test_an_undo_is_recorded_with_the_reason(self):
		name = s.bank_row(self.site.giro, -7.5)
		voucher = self.posted(name)
		self.assertTrue(self.undo(name, voucher)["ok"])
		self.assertEqual(
			self.recorded("record_undo"),
			[("record_undo", name, {"doctype": "Journal Entry", "name": voucher}, "Wrong account")],
		)

	def test_an_undo_of_a_voucher_nothing_recorded_by_hand_goes_through(self):
		name = s.bank_row(self.site.giro, -7.5)
		voucher = self.posted(name)
		fake.UNDOING.raises = {
			"record_undo": fake.Refused(
				providers.NOTHING_RECORDED_BY_HAND, "No decision records the voucher."
			)
		}
		self.assertTrue(self.undo(name, voucher)["ok"])
		self.assertEqual(frappe.db.get_value("Journal Entry", voucher, "docstatus"), 2)

	def test_an_undo_the_provider_cannot_record_is_rolled_back(self):
		name = s.bank_row(self.site.giro, -7.5)
		voucher = self.posted(name)
		fake.UNDOING.raises = {"record_undo": fake.Refused("row_not_writable", "You may not change the row.")}
		self.assert_refused(
			self.undo(name, voucher), providers.NotRecorded.reason, "You may not change the row."
		)
		self.assertEqual(frappe.db.get_value("Journal Entry", voucher, "docstatus"), 1)
		self.assertEqual(self.unallocated(name), 0)
