"""Posting in a site as the person who reconciles: every kind of voucher, every refusal, undoing, drafts, holds
and duplicates, two people on one row, and the pitfalls of ERPNext's posting functions found on a real site."""

import json
import typing
from datetime import timedelta
from unittest import mock

import frappe
from erpnext.accounts.doctype.bank_transaction.bank_transaction import get_related_bank_gl_entries
from erpnext.accounts.doctype.payment_entry.payment_entry import get_payment_entry
from frappe.desk.form import assign_to
from frappe.permissions import update_permission_property
from frappe.utils import getdate

from bankbote.reconciliation import api, money, posting, providers, reading
from bankbote.tests import helpers
from bankbote.tests import reconciliation_data as data
from bankbote.tests import reconciliation_site as s
from bankbote.tests import tax_regime_rows as regime
from bankbote.tests.reconciliation_site import COMPANY
from bankbote.tests.test_reconciliation_reading import ReadingCase

REMARK = "Bank reconciliation, bank transaction {0}"


class PostingCase(ReadingCase):
	def tearDown(self):
		super().tearDown()
		for doctype in ("Journal Entry", "Payment Entry", "Bank Transaction"):
			frappe.clear_cache(doctype=doctype)

	def shown(self, name: str, kind: str, choice: dict | None = None, user: str = s.ACCOUNTANT) -> tuple:
		preview = self.preview(name, kind, choice, user)
		self.assertNotIn("ok", preview, preview)
		return preview, self.detail(name, user)["row_version"]

	def post(
		self, name: str, kind: str, choice: dict | None = None, user: str = s.ACCOUNTANT, **changes
	) -> dict:
		preview, version = self.shown(name, kind, choice, user)
		values = {
			"bank_transaction": name,
			"kind": kind,
			"choice": json.dumps(choice or {}),
			"preview_digest": preview["preview_digest"],
			"row_version": version,
		} | changes
		return self.as_user(user, api.post, **values)

	def assert_posted(self, answer: dict) -> dict:
		self.assertTrue(answer["ok"], answer)
		return answer["voucher"]

	def assert_refused(self, answer: dict, reason: str, message: str = ""):
		self.assertEqual((answer["ok"], answer["reason"]), (False, reason), answer)
		self.assertIn(message, answer["message"])

	def gl(self, doctype: str, name: str) -> list[tuple]:
		return sorted(
			(entry.account, entry.debit, entry.credit, entry.party or "", str(entry.posting_date))
			for entry in frappe.get_all(
				"GL Entry",
				filters={"voucher_type": doctype, "voucher_no": name, "is_cancelled": 0},
				fields=["account", "debit", "credit", "party", "posting_date"],
			)
		)

	def unallocated(self, name: str) -> float:
		return frappe.db.get_value("Bank Transaction", name, "unallocated_amount")

	def take(self, doctype: str, right: str):
		"""The right of Accounts User on the DocType taken away until the rollback."""
		update_permission_property(doctype, "Accounts User", 0, right, 0)
		frappe.clear_cache(doctype=doctype)


class KindsTest(PostingCase):
	def test_an_existing_voucher_is_assigned_and_cleared(self):
		payment = s.payment(self.site, 300.0, reference_no="ABC-1")
		name = s.bank_row(self.site.giro, 300.0, reference="ABC-1")
		answer = self.post(name, "assign_voucher", {"doctype": "Payment Entry", "name": payment})
		self.assertEqual(self.assert_posted(answer), {"doctype": "Payment Entry", "name": payment})
		self.assertEqual(
			(answer["row"]["row"]["state"], answer["row"]["row"]["unallocated"]), ("reconciled", "0.00")
		)
		self.assertEqual(frappe.db.get_value("Payment Entry", payment, "clearance_date"), s.day(3))

	def test_a_payment_of_one_invoice_on_the_bank_date_with_the_row_as_its_reference(self):
		invoice = s.sales_invoice(1190.0)
		name = s.bank_row(
			self.site.giro, 1190.0, description=f"RE {invoice}", iban=data.CUSTOMER_IBAN, days_ago=5
		)
		voucher = self.assert_posted(
			self.post(name, "pay_invoices", {"invoices": [{"doctype": "Sales Invoice", "name": invoice}]})
		)
		entry = frappe.get_doc("Payment Entry", voucher["name"])
		self.assertEqual(
			(
				entry.docstatus,
				entry.payment_type,
				entry.posting_date,
				entry.reference_no,
				entry.reference_date,
			),
			(1, "Receive", s.day(5), name, s.day(5)),
		)
		self.assertEqual(entry.remarks, REMARK.format(name))
		self.assertEqual(entry.bank_account, self.site.giro)
		self.assertFalse(entry.get("created_from_bank_transaction"))
		self.assertEqual(
			self.gl("Payment Entry", entry.name),
			[
				(self.site.receivable, 0.0, 1190.0, s.CUSTOMER, str(s.day(5))),
				(self.site.giro_ledger, 1190.0, 0.0, "", str(s.day(5))),
			],
		)
		self.assertEqual(frappe.db.get_value("Sales Invoice", invoice, "outstanding_amount"), 0)
		self.assertEqual(self.unallocated(name), 0)

	def test_several_invoices_are_capped_each_and_the_rest_stays_with_the_party(self):
		first = s.purchase_invoice(595.0, bill_no="4711")
		second = s.purchase_invoice(357.0, bill_no="4712")
		name = s.bank_row(self.site.giro, -1000.0, description="4711 4712", iban=data.SUPPLIER_IBAN)
		choice = {
			"invoices": [
				{"doctype": "Purchase Invoice", "name": first},
				{"doctype": "Purchase Invoice", "name": second},
			]
		}
		voucher = self.assert_posted(self.post(name, "pay_invoices", choice))
		entry = frappe.get_doc("Payment Entry", voucher["name"])
		self.assertEqual(entry.payment_type, "Pay")
		self.assertEqual(
			[(item.reference_name, item.allocated_amount) for item in entry.references],
			[(first, 595.0), (second, 357.0)],
		)
		self.assertEqual(entry.unallocated_amount, 48.0)
		self.assertEqual(
			[
				frappe.db.get_value("Purchase Invoice", invoice, "outstanding_amount")
				for invoice in (first, second)
			],
			[0, 0],
		)
		self.assertEqual(self.unallocated(name), 0)

	def test_a_partial_payment_leaves_the_rest_of_the_invoice_open(self):
		invoice = s.sales_invoice(1190.0)
		name = s.bank_row(self.site.giro, 1000.0, iban=data.CUSTOMER_IBAN)
		self.assert_posted(
			self.post(name, "pay_invoices", {"invoices": [{"doctype": "Sales Invoice", "name": invoice}]})
		)
		self.assertEqual(frappe.db.get_value("Sales Invoice", invoice, "outstanding_amount"), 190.0)

	def test_an_invoice_with_an_early_payment_discount_is_paid_without_one(self):
		"""The cash discount is built elsewhere; ERPNext's get_payment_entry would deduct it on its own when the
		reference date falls in the discount period."""
		if not frappe.db.exists("Payment Term", "Bankbote 2 % 10 days"):
			frappe.get_doc(
				{
					"doctype": "Payment Term",
					"payment_term_name": "Bankbote 2 % 10 days",
					"invoice_portion": 100,
					"due_date_based_on": "Day(s) after invoice date",
					"credit_days": 30,
					"discount_type": "Percentage",
					"discount": 2,
					"discount_validity_based_on": "Day(s) after invoice date",
					"discount_validity": 10,
				}
			).insert()
			frappe.get_doc(
				{
					"doctype": "Payment Terms Template",
					"template_name": "Bankbote 2 % 10 days",
					"terms": [{"payment_term": "Bankbote 2 % 10 days", "invoice_portion": 100}],
				}
			).insert()
		invoice = s.sales_invoice(1000.0, days_ago=4, payment_terms_template="Bankbote 2 % 10 days")
		name = s.bank_row(self.site.giro, 980.0, iban=data.CUSTOMER_IBAN, days_ago=2)
		voucher = self.assert_posted(
			self.post(name, "pay_invoices", {"invoices": [{"doctype": "Sales Invoice", "name": invoice}]})
		)
		entry = frappe.get_doc("Payment Entry", voucher["name"])
		self.assertEqual((entry.deductions, entry.paid_amount), ([], 980.0))
		self.assertEqual(frappe.db.get_value("Sales Invoice", invoice, "outstanding_amount"), 20.0)

	def test_a_bank_fee_and_a_booking_on_a_counter_account(self):
		fee = s.bank_row(self.site.giro, -7.5, days_ago=4)
		voucher = self.assert_posted(self.post(fee, "bank_fee"))
		entry = frappe.get_doc("Journal Entry", voucher["name"])
		self.assertEqual(
			(
				entry.voucher_type,
				entry.posting_date,
				entry.cheque_no,
				entry.cheque_date,
				entry.user_remark,
				entry.remark,
			),
			("Bank Entry", s.day(4), fee, s.day(4), REMARK.format(fee), REMARK.format(fee)),
		)
		self.assertEqual(
			sorted((line.account, line.debit, line.credit) for line in entry.accounts),
			sorted([(self.site.fee, 7.5, 0.0), (self.site.giro_ledger, 0.0, 7.5)]),
		)
		self.assertEqual(entry.accounts[0].cost_center, self.site.cost_center)
		rent = s.bank_row(self.site.giro, -800.0)
		voucher = self.assert_posted(
			self.post(rent, "bank_entry", {"account": self.site.rent, "remark": "March"})
		)
		self.assertEqual(
			frappe.db.get_value("Journal Entry", voucher["name"], "user_remark"),
			f"{REMARK.format(rent)}: March",
		)

	def test_the_two_legs_of_a_transfer_each_on_its_own_bank_date(self):
		out = s.bank_row(self.site.giro, -500.0, iban=data.SAVINGS_IBAN, days_ago=4)
		into = s.bank_row(self.site.savings, 500.0, iban=data.GIRO_IBAN, days_ago=2)
		first = self.assert_posted(self.post(out, "transfer_leg", {"counter_row": into}))
		self.assertEqual(
			self.as_user(s.ACCOUNTANT, api.transit, COMPANY)["balances"],
			[{"currency": "EUR", "balance": "500.00"}],
		)
		second = self.assert_posted(self.post(into, "transfer_leg", {"counter_row": out}))
		self.assertEqual(
			[frappe.db.get_value("Journal Entry", item["name"], "posting_date") for item in (first, second)],
			[s.day(4), s.day(2)],
		)
		transit = self.as_user(s.ACCOUNTANT, api.transit, COMPANY)
		self.assertEqual(
			(transit["balances"], transit["open_legs"]), ([{"currency": "EUR", "balance": "0.00"}], [])
		)

	def test_a_partly_reconciled_row_books_only_what_is_still_open(self):
		name = s.bank_row(self.site.giro, -300.0)
		self.assign(name, "Payment Entry", s.payment(self.site, 100.0, payment_type="Pay"))
		voucher = self.assert_posted(self.post(name, "bank_entry", {"account": self.site.rent}))
		self.assertEqual(frappe.db.get_value("Journal Entry", voucher["name"], "total_debit"), 200.0)
		self.assertEqual(self.unallocated(name), 0)

	def test_the_remark_is_in_the_language_of_the_person_and_recognised_in_any(self):
		name = s.bank_row(self.site.giro, -7.5)
		with mock.patch.object(frappe.local, "lang", "de"):
			voucher = self.assert_posted(self.post(name, "bank_fee"))
		self.assertEqual(
			frappe.db.get_value("Journal Entry", voucher["name"], "user_remark"),
			f"Bankabgleich, Banktransaktion {name}",
		)
		with mock.patch.object(frappe.local, "lang", "en"):
			options = self.as_user(helpers.MANAGER, api.undo_options, name, "Journal Entry", voucher["name"])
		self.assertTrue(options["created_here"])


class RefusalTest(PostingCase):
	def test_a_row_changed_since_it_was_shown_is_refused_and_nothing_is_posted(self):
		name = s.bank_row(self.site.giro, -7.5)
		preview, version = self.shown(name, "bank_fee")
		frappe.db.set_value("Bank Transaction", name, "description", "changed")
		before = self.counts()
		answer = self.as_user(
			s.ACCOUNTANT, api.post, name, "bank_fee", "{}", preview["preview_digest"], version
		)
		self.assert_refused(answer, "row_changed", "has changed since it was shown")
		self.assertEqual(self.counts(), before)

	def test_a_preview_other_than_the_one_shown_is_refused(self):
		name = s.bank_row(self.site.giro, -7.5)
		self.assert_refused(
			self.post(name, "bank_fee", preview_digest="0" * 64), "preview_changed", "would now differ"
		)
		shown, version = self.shown(name, "bank_fee")
		frappe.db.set_value("Reconciliation Settings", COMPANY, "fee_account", self.site.rent)
		answer = self.as_user(
			s.ACCOUNTANT, api.post, name, "bank_fee", "{}", shown["preview_digest"], version
		)
		self.assert_refused(answer, "preview_changed")

	def test_a_failed_check_refuses_with_its_reason(self):
		held = s.bank_row(self.site.giro, -7.5, days_ago=10)
		assign_to.add(
			{"assign_to": [s.ACCOUNTANT], "doctype": "Bank Transaction", "name": held, "description": "Wait"}
		)
		self.assert_refused(self.post(held, "bank_fee"), "row_held", "on hold")
		frozen = s.bank_row(self.site.giro, -7.5, days_ago=10)
		frappe.db.set_value("Company", COMPANY, "accounts_frozen_till_date", s.day(5))
		self.assert_refused(self.post(frozen, "bank_fee"), "accounts_frozen", "are frozen up to")
		frappe.db.set_value("Company", COMPANY, "accounts_frozen_till_date", None)
		frappe.get_doc(
			{
				"doctype": "Accounting Period",
				"period_name": "Bankbote closed",
				"company": COMPANY,
				"start_date": s.day(15),
				"end_date": s.day(5),
				"closed_documents": [{"document_type": "Journal Entry", "closed": 1}],
			}
		).insert()
		self.assert_refused(self.post(frozen, "bank_fee"), "accounting_period_closed", "is closed for")

	def test_two_people_on_one_row_book_it_once(self):
		name = s.bank_row(self.site.giro, -7.5)
		preview, version = self.shown(name, "bank_fee")
		first = self.as_user(
			s.ACCOUNTANT, api.post, name, "bank_fee", "{}", preview["preview_digest"], version
		)
		second = self.as_user(
			helpers.MANAGER, api.post, name, "bank_fee", "{}", preview["preview_digest"], version
		)
		self.assert_posted(first)
		self.assert_refused(second, "row_changed")
		self.assertEqual(frappe.db.count("Journal Entry", {"cheque_no": name}), 1)

	def test_erpnexts_own_guard_against_a_row_already_reconciled_rolls_everything_back(self):
		name = s.bank_row(self.site.giro, -7.5)
		frappe.set_user(s.ACCOUNTANT)
		stale = reading.plan(reading.find_row(name), "bank_fee", "{}")
		frappe.set_user("Administrator")
		self.assign(name, "Payment Entry", s.payment(self.site, 7.5, payment_type="Pay"))
		version = str(frappe.db.get_value("Bank Transaction", name, "modified"))
		before = self.counts()
		with mock.patch.object(reading, "plan", return_value=stale):
			answer = self.as_user(
				s.ACCOUNTANT, api.post, name, "bank_fee", "{}", stale.preview["preview_digest"], version
			)
		self.assert_refused(answer, "erpnext_refused", "already fully reconciled")
		self.assertEqual(self.counts(), before)
		self.assertEqual(frappe.db.count("Journal Entry", {"cheque_no": name}), 0)
		self.assertFalse(
			[message for message in frappe.local.message_log if "already fully reconciled" in str(message)]
		)

	def test_a_voucher_other_than_the_preview_is_rolled_back(self):
		name = s.bank_row(self.site.giro, -7.5)
		real = posting.journal_entry
		before = self.counts()

		def other_remark(plan):
			entry = real(plan)
			entry.user_remark = "Something else"
			return entry

		def other_lines(plan):
			entry = real(plan)
			entry.append(
				"accounts",
				{
					"account": self.site.rent,
					"debit_in_account_currency": 1,
					"cost_center": self.site.cost_center,
				},
			)
			entry.append(
				"accounts",
				{
					"account": self.site.fee,
					"credit_in_account_currency": 1,
					"cost_center": self.site.cost_center,
				},
			)
			return entry

		for change in (other_remark, other_lines):
			with self.subTest(change=change.__name__), mock.patch.object(posting, "journal_entry", change):
				self.assert_refused(self.post(name, "bank_fee"), "readback_mismatch", "nothing was posted")
		self.assertEqual(self.counts(), before)
		self.assertEqual(self.unallocated(name), 7.5)

	def test_the_hook_after_posting_gets_what_was_shown_and_rolls_back_when_it_fails(self):
		name = s.bank_row(self.site.giro, -7.5)
		with mock.patch.object(posting, "after_post") as hook:
			voucher = self.assert_posted(self.post(name, "bank_fee"))
		((row, result, shown), _kwargs) = hook.call_args
		self.assertEqual((row, result), (name, voucher))
		self.assertEqual(set(shown), {"candidates", "chosen", "preview_digest"})
		other = s.bank_row(self.site.giro, -7.5)
		before = self.counts()
		with mock.patch.object(posting, "after_post", side_effect=RuntimeError("provider down")):
			self.assert_refused(self.post(other, "bank_fee"), "after_post_failed", "provider down")
		self.assertEqual(self.counts(), before)
		self.assertIsNone(posting.after_post(name, voucher, shown))


class PermissionTest(PostingCase):
	def test_the_service_user_and_another_company_are_refused_for_every_write(self):
		name = s.bank_row(self.site.giro, -7.5)
		south = s.bank_row(f"Giro Süd - {helpers.BANK}", 10.0, company=helpers.SOUTH)
		calls = (
			(api.post, {"kind": "bank_fee", "choice": "{}", "preview_digest": "", "row_version": ""}),
			(
				api.undo,
				{"voucher_doctype": "Journal Entry", "voucher_name": "x", "mode": "cancel", "reason": "x"},
			),
			(api.undo_options, {"voucher_doctype": "Journal Entry", "voucher_name": "x"}),
			(api.draft, {"kind": "bank_fee", "choice": "{}"}),
			(api.hold, {"note": "x"}),
			(api.release, {}),
			(api.settle_duplicate, {"decision": "is_duplicate"}),
		)
		for method, values in calls:
			with self.subTest(method=method.__name__):
				with self.assertRaises(frappe.PermissionError):
					self.as_user(helpers.SERVICE, method, bank_transaction=name, **values)
				with self.assertRaises((frappe.PermissionError, frappe.DoesNotExistError)):
					self.as_user(s.ACCOUNTANT_HERE_ONLY, method, bank_transaction=south, **values)
		with self.assertRaises(frappe.PermissionError):
			self.as_user(helpers.SERVICE, api.post_many, items="[]")

	def test_the_rights_of_the_vouchers_doctype_apply_to_the_person(self):
		name = s.bank_row(self.site.giro, -7.5)
		preview, version = self.shown(name, "bank_fee")
		self.take("Journal Entry", "submit")
		before = self.counts()
		with self.assertRaises(frappe.PermissionError):
			self.as_user(s.ACCOUNTANT, api.post, name, "bank_fee", "{}", preview["preview_digest"], version)
		self.assertEqual(self.counts(), before)

	def test_without_the_right_to_cancel_the_voucher_cannot_be_cancelled(self):
		name = s.bank_row(self.site.giro, -7.5)
		voucher = self.assert_posted(self.post(name, "bank_fee"))
		self.take("Journal Entry", "cancel")
		options = self.as_user(s.ACCOUNTANT, api.undo_options, name, "Journal Entry", voucher["name"])
		self.assertEqual(options["modes"], [])
		answer = self.as_user(
			s.ACCOUNTANT, api.undo, name, "Journal Entry", voucher["name"], "cancel", "wrong"
		)
		self.assert_refused(answer, "mode_not_possible")


class ManyTest(PostingCase):
	def test_each_item_is_posted_on_its_own(self):
		good = s.bank_row(self.site.giro, -7.5)
		stale = s.bank_row(self.site.giro, -2.9)
		south = s.bank_row(f"Giro Süd - {helpers.BANK}", -10.0, company=helpers.SOUTH)
		items = []
		for name in (good, stale):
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
		items[1]["row_version"] = "old"
		items.append(
			{
				"bank_transaction": south,
				"kind": "bank_fee",
				"choice": {},
				"preview_digest": "",
				"row_version": "",
			}
		)
		answer = self.as_user(s.ACCOUNTANT_HERE_ONLY, api.post_many, json.dumps(items))
		self.assertTrue(answer["ok"])
		results = answer["results"]
		self.assertEqual(
			[(item["bank_transaction"], item["ok"]) for item in results],
			[(good, True), (stale, False), (south, False)],
		)
		self.assertEqual(results[0]["voucher"]["doctype"], "Journal Entry")
		self.assertEqual((results[1]["reason"], results[2]["reason"]), ("row_changed", "not_permitted"))
		self.assertEqual(self.unallocated(stale), 2.9)

	def test_at_most_a_hundred_and_only_a_list_of_items(self):
		self.assert_refused(
			self.as_user(s.ACCOUNTANT, api.post_many, json.dumps([{}] * 101)), "too_many", "At most 100"
		)
		self.assert_refused(self.as_user(s.ACCOUNTANT, api.post_many, json.dumps({"a": 1})), "invalid_choice")
		self.assertEqual(
			self.as_user(s.ACCOUNTANT, api.post_many, []),
			{"ok": True, "results": [], "transit_changed": False},
		)


class UndoTest(PostingCase):
	def test_a_voucher_created_here_is_cancelled_with_the_reason_as_a_comment(self):
		name = s.bank_row(self.site.giro, -7.5, days_ago=4)
		voucher = self.assert_posted(self.post(name, "bank_fee"))["name"]
		options = self.as_user(s.ACCOUNTANT, api.undo_options, name, "Journal Entry", voucher)
		self.assertEqual(
			options,
			{
				"ok": True,
				"modes": ["cancel"],
				"reversal_date": str(s.day(4)),
				"created_here": True,
				"invoices": [],
			},
		)
		self.assert_refused(
			self.as_user(s.ACCOUNTANT, api.undo, name, "Journal Entry", voucher, "unlink", "x"),
			"mode_not_possible",
		)
		self.assert_refused(
			self.as_user(s.ACCOUNTANT, api.undo, name, "Journal Entry", voucher, "cancel", "  "),
			"reason_missing",
		)
		answer = self.as_user(
			s.ACCOUNTANT, api.undo, name, "Journal Entry", voucher, "cancel", "Wrong account"
		)
		self.assertEqual(
			(answer["ok"], answer["reversal_date"], answer["row"]["row"]["state"]),
			(True, str(s.day(4)), "open"),
		)
		self.assertEqual(frappe.db.get_value("Journal Entry", voucher, "docstatus"), 2)
		self.assertIn(
			"Wrong account",
			frappe.db.get_value(
				"Comment",
				{"reference_doctype": "Journal Entry", "reference_name": voucher, "comment_type": "Comment"},
				"content",
			),
		)
		self.assertEqual(self.unallocated(name), 7.5)

	def test_with_an_immutable_ledger_the_reversal_is_booked_today(self):
		name = s.bank_row(self.site.giro, -7.5, days_ago=4)
		voucher = self.assert_posted(self.post(name, "bank_fee"))["name"]
		frappe.db.set_single_value("Accounts Settings", "enable_immutable_ledger", 1)
		frappe.clear_document_cache("Accounts Settings", "Accounts Settings")
		self.assertEqual(
			self.as_user(s.ACCOUNTANT, api.undo_options, name, "Journal Entry", voucher)["reversal_date"],
			str(getdate()),
		)
		answer = self.as_user(s.ACCOUNTANT, api.undo, name, "Journal Entry", voucher, "cancel", "Wrong")
		self.assertEqual(answer["reversal_date"], str(getdate()))
		dates = {
			str(entry.posting_date)
			for entry in frappe.get_all("GL Entry", filters={"voucher_no": voucher}, fields=["posting_date"])
		}
		self.assertEqual(dates, {str(s.day(4)), str(getdate())})

	def test_a_cancellation_in_a_closed_period_is_refused(self):
		name = s.bank_row(self.site.giro, -7.5, days_ago=10)
		voucher = self.assert_posted(self.post(name, "bank_fee"))["name"]
		frappe.db.set_value("Company", COMPANY, "accounts_frozen_till_date", s.day(5))
		answer = self.as_user(s.ACCOUNTANT, api.undo, name, "Journal Entry", voucher, "cancel", "Wrong")
		self.assert_refused(answer, "accounts_frozen")
		self.assertEqual(frappe.db.get_value("Journal Entry", voucher, "docstatus"), 1)

	def test_a_voucher_reconciled_elsewhere_can_be_cancelled_or_only_unlinked(self):
		payment = s.payment(self.site, 300.0, reference_no="ABC")
		name = s.bank_row(self.site.giro, 300.0)
		self.assign(name, "Payment Entry", payment)
		options = self.as_user(s.ACCOUNTANT, api.undo_options, name, "Payment Entry", payment)
		self.assertEqual((options["modes"], options["created_here"]), (["cancel", "unlink"], False))
		answer = self.as_user(s.ACCOUNTANT, api.undo, name, "Payment Entry", payment, "unlink", "Other row")
		self.assertTrue(answer["ok"])
		self.assertEqual(
			frappe.db.get_value("Payment Entry", payment, ["docstatus", "clearance_date"]), (1, None)
		)
		self.assertEqual(self.unallocated(name), 300.0)
		self.assertIn(
			"Other row",
			frappe.db.get_value("Comment", {"reference_name": payment, "comment_type": "Comment"}, "content"),
		)

	def test_never_rely_on_the_reconciliation_type_another_app_may_leave_as_matched(self):
		name = s.bank_row(self.site.giro, -7.5)
		voucher = self.assert_posted(self.post(name, "bank_fee"))["name"]
		frappe.db.set_value("Bank Transaction Payments", {"parent": name}, "reconciliation_type", "Matched")
		options = self.as_user(s.ACCOUNTANT, api.undo_options, name, "Journal Entry", voucher)
		self.assertEqual((options["modes"], options["created_here"]), (["cancel"], True))
		self.assertTrue(
			self.as_user(s.ACCOUNTANT, api.undo, name, "Journal Entry", voucher, "cancel", "x")["ok"]
		)
		self.assertEqual(frappe.db.get_value("Journal Entry", voucher, "docstatus"), 2)

	def test_a_voucher_not_linked_with_the_row(self):
		name = s.bank_row(self.site.giro, -7.5)
		self.assert_refused(
			self.as_user(s.ACCOUNTANT, api.undo_options, name, "Journal Entry", "x"), "not_linked"
		)
		self.assert_refused(
			self.as_user(s.ACCOUNTANT, api.undo, name, "Journal Entry", "x", "cancel", "x"), "not_linked"
		)
		self.assertFalse(reading.created_here(name, "Sales Invoice", "x"))


class VouchersOfTheRowTest(PostingCase):
	def test_the_detail_lists_every_voucher_of_the_row_and_whether_it_was_created_here(self):
		name = s.bank_row(self.site.giro, -300.0)
		payment = s.payment(self.site, 100.0, payment_type="Pay", reference_no="OUT")
		self.assign(name, "Payment Entry", payment)
		voucher = self.assert_posted(self.post(name, "bank_entry", {"account": self.site.rent}))["name"]
		self.assertEqual(
			[
				{key: item[key] for key in ("doctype", "name", "amount", "created_here")}
				for item in self.detail(name)["vouchers"]
			],
			[
				{"doctype": "Payment Entry", "name": payment, "amount": "100.00", "created_here": False},
				{"doctype": "Journal Entry", "name": voucher, "amount": "200.00", "created_here": True},
			],
		)
		self.assertEqual(self.detail(s.bank_row(self.site.giro, -1.0))["vouchers"], [])


class DraftHoldDuplicateTest(PostingCase):
	def test_a_draft_names_the_row_and_reserves_it(self):
		name = s.bank_row(self.site.giro, -7.5)
		answer = self.as_user(s.ACCOUNTANT, api.draft, name, "bank_fee", "{}")
		self.assertEqual((answer["ok"], answer["doctype"]), (True, "Journal Entry"))
		self.assertEqual(
			frappe.db.get_value("Journal Entry", answer["name"], ["docstatus", "cheque_no"]), (0, name)
		)
		row = self.detail(name)["row"]
		self.assertEqual(
			(row["state"], row["reserved_by"], row["reserved_doctype"]),
			("reserved", answer["name"], "Journal Entry"),
		)
		self.assert_refused(self.as_user(s.ACCOUNTANT, api.draft, name, "bank_fee", "{}"), "row_reserved")
		invoice = s.purchase_invoice(10.0, bill_no="1")
		other = s.bank_row(self.site.giro, -10.0)
		answer = self.as_user(
			s.ACCOUNTANT,
			api.draft,
			other,
			"pay_invoices",
			json.dumps({"invoices": [{"doctype": "Purchase Invoice", "name": invoice}]}),
		)
		self.assertEqual(
			frappe.db.get_value("Payment Entry", answer["name"], ["docstatus", "reference_no"]), (0, other)
		)
		self.assert_refused(
			self.as_user(s.ACCOUNTANT, api.draft, other, "assign_voucher", "{}"), "no_draft_of_an_assignment"
		)

	def test_a_bank_entry_without_a_counter_account_is_drafted_with_the_bank_line_only(self):
		name = s.bank_row(self.site.giro, -7.5, days_ago=4)
		answer = self.as_user(s.ACCOUNTANT, api.draft, name, "bank_entry", "{}")
		entry = frappe.get_doc("Journal Entry", answer["name"])
		self.assertEqual(
			(
				entry.docstatus,
				entry.voucher_type,
				entry.posting_date,
				entry.cheque_no,
				entry.cheque_date,
				entry.user_remark,
			),
			(0, "Bank Entry", s.day(4), name, s.day(4), REMARK.format(name)),
		)
		self.assertEqual(
			[(line.account, line.debit, line.credit) for line in entry.accounts],
			[(self.site.giro_ledger, 0.0, 7.5)],
		)
		self.assertEqual(self.detail(name)["row"]["state"], "reserved")
		held = s.bank_row(self.site.giro, -7.5)
		assign_to.add(
			{"assign_to": [s.ACCOUNTANT], "doctype": "Bank Transaction", "name": held, "description": "Wait"}
		)
		self.assert_refused(self.as_user(s.ACCOUNTANT, api.draft, held, "bank_entry", "{}"), "row_held")
		self.assert_refused(self.preview(name, "bank_entry", {}), "invalid_choice")

	def test_a_draft_is_made_also_in_a_closed_period(self):
		name = s.bank_row(self.site.giro, -7.5, days_ago=10)
		frappe.db.set_value("Company", COMPANY, "accounts_frozen_till_date", s.day(5))
		self.assertTrue(self.as_user(s.ACCOUNTANT, api.draft, name, "bank_fee", "{}")["ok"])

	def test_hold_and_release_with_frappes_own_assignment(self):
		name = s.bank_row(self.site.giro, -7.5)
		self.assert_refused(self.as_user(s.ACCOUNTANT, api.hold, name, " "), "note_missing")
		self.assert_refused(self.as_user(s.ACCOUNTANT, api.release, name), "not_held")
		answer = self.as_user(s.ACCOUNTANT, api.hold, name, "Ask <b>the</b> boss")
		self.assertEqual(
			(answer["ok"], answer["row"]["row"]["state"], answer["row"]["row"]["hold_note"]),
			(True, "held", "Ask <b>the</b> boss"),
		)
		self.assertEqual(
			frappe.db.get_value("ToDo", {"reference_name": name, "status": "Open"}, "allocated_to"),
			s.ACCOUNTANT,
		)
		self.assert_refused(self.as_user(s.ACCOUNTANT, api.hold, name, "again"), "already_held")
		answer = self.as_user(helpers.MANAGER, api.release, name)
		self.assertEqual(answer["row"]["row"]["state"], "open")
		self.assertFalse(frappe.db.exists("ToDo", {"reference_name": name, "status": "Open"}))
		reconciled = s.bank_row(self.site.giro, -7.5)
		self.assign(reconciled, "Payment Entry", s.payment(self.site, 7.5, payment_type="Pay"))
		self.assert_refused(self.as_user(s.ACCOUNTANT, api.hold, reconciled, "x"), "row_reconciled")

	def test_not_a_duplicate_leaves_a_tag_and_a_comment(self):
		first = s.bank_row(self.site.giro, -7.5, transaction_id="dup-1")
		second = s.bank_row(self.site.giro, -7.5, transaction_id="dup-1")
		self.assert_refused(
			self.as_user(s.ACCOUNTANT, api.settle_duplicate, first, "maybe"), "invalid_decision"
		)
		answer = self.as_user(s.ACCOUNTANT, api.settle_duplicate, first, "not_a_duplicate")
		self.assertFalse(answer["row"]["row"]["possible_duplicate"])
		self.assertFalse(self.detail(second)["row"]["possible_duplicate"])
		self.assertIn(reading.NOT_A_DUPLICATE, frappe.db.get_value("Bank Transaction", first, "_user_tags"))
		self.assertIn(
			second,
			frappe.db.get_value("Comment", {"reference_name": first, "comment_type": "Comment"}, "content"),
		)
		self.assert_refused(
			self.as_user(s.ACCOUNTANT, api.settle_duplicate, first, "not_a_duplicate"),
			"not_a_possible_duplicate",
		)

	def test_a_duplicate_is_cancelled_by_a_person_who_may_cancel_bank_transactions(self):
		first = s.bank_row(self.site.giro, -7.5, transaction_id="dup-2")
		second = s.bank_row(self.site.giro, -7.5, transaction_id="dup-2")
		with self.assertRaises(frappe.PermissionError):
			self.as_user(s.ACCOUNTANT, api.settle_duplicate, second, "is_duplicate", "Delivered twice")
		self.assert_refused(
			self.as_user(helpers.MANAGER, api.settle_duplicate, second, "is_duplicate", "  "),
			"reason_missing",
		)
		answer = self.as_user(
			helpers.MANAGER, api.settle_duplicate, second, "is_duplicate", "Delivered twice"
		)
		self.assertEqual(answer, {"ok": True, "row": None})
		self.assertIn(
			"Delivered twice",
			frappe.db.get_value("Comment", {"reference_name": second, "comment_type": "Comment"}, "content"),
		)
		self.assertEqual(
			frappe.db.get_value("Bank Transaction", second, ["docstatus", "status"]), (2, "Cancelled")
		)
		self.assertIn(
			first,
			frappe.db.get_value("Comment", {"reference_name": second, "comment_type": "Comment"}, "content"),
		)
		self.assertFalse(self.detail(first)["row"]["possible_duplicate"])

	def test_a_reconciled_duplicate_is_not_cancelled(self):
		first = s.bank_row(self.site.giro, -7.5, transaction_id="dup-3")
		s.bank_row(self.site.giro, -7.5, transaction_id="dup-3")
		self.assign(first, "Payment Entry", s.payment(self.site, 7.5, payment_type="Pay"))
		self.assert_refused(
			self.as_user(helpers.MANAGER, api.settle_duplicate, first, "is_duplicate", "Twice"),
			"duplicate_reconciled",
		)


class DuplicateOptionsTest(PostingCase):
	def test_the_page_can_say_what_settling_will_do_before_it_does(self):
		first = s.bank_row(self.site.giro, -7.5, transaction_id="dup-9")
		second = s.bank_row(self.site.giro, -7.5, transaction_id="dup-9")
		options = self.as_user(s.ACCOUNTANT, api.duplicate_options, second)
		self.assertEqual((options["ok"], options["twins"], options["reason_required"]), (True, [first], True))
		self.assertIn(second, options["is_duplicate"])
		self.assertIn("cannot be restored", options["is_duplicate"])
		self.assertIn(first, options["is_duplicate"])
		self.assertIn(first, options["not_a_duplicate"])
		alone = s.bank_row(self.site.giro, -7.5, transaction_id="dup-10")
		self.assert_refused(
			self.as_user(s.ACCOUNTANT, api.duplicate_options, alone), "not_a_possible_duplicate"
		)


class AfterAWriteTest(PostingCase):
	def test_a_reconciled_row_is_in_no_group_and_the_transit_flag_says_whether_to_reload_the_header(self):
		fee = s.bank_row(self.site.giro, -7.5)
		answer = self.post(fee, "bank_fee")
		self.assertEqual((answer["row"]["group"], answer["transit_changed"]), (None, False))
		self.assertNotIn(
			fee,
			[
				row["name"]
				for group in ("candidate_found", "nothing_found")
				for row in self.rows(group=group)["rows"]
			],
		)
		out = s.bank_row(self.site.giro, -500.0)
		answer = self.post(out, "transfer_leg")
		self.assertTrue(answer["transit_changed"])
		voucher = answer["voucher"]["name"]
		undone = self.as_user(s.ACCOUNTANT, api.undo, out, "Journal Entry", voucher, "cancel", "Wrong")
		self.assertEqual((undone["transit_changed"], undone["row"]["group"]), (True, "nothing_found"))
		other = s.bank_row(self.site.giro, -7.5)
		voucher = self.post(other, "bank_fee")["voucher"]["name"]
		undone = self.as_user(s.ACCOUNTANT, api.undo, other, "Journal Entry", voucher, "cancel", "Wrong")
		self.assertFalse(undone["transit_changed"])
		rows = [s.bank_row(self.site.giro, -500.0), s.bank_row(self.site.giro, -2.0)]
		items = []
		for name, kind in zip(rows, ("transfer_leg", "bank_fee"), strict=True):
			preview, version = self.shown(name, kind)
			items.append(
				{
					"bank_transaction": name,
					"kind": kind,
					"choice": {},
					"preview_digest": preview["preview_digest"],
					"row_version": version,
				}
			)
		self.assertTrue(self.as_user(s.ACCOUNTANT, api.post_many, json.dumps(items))["transit_changed"])
		self.assertFalse(self.as_user(s.ACCOUNTANT, api.post_many, json.dumps([]))["transit_changed"])


class GoldenPreviewTest(PostingCase):
	"""The previews of a company as upstream shows them before a change, kept in reconciliation_golden_previews.json
	with their digests and compared character for character after it. Fixed names and a frozen day keep every
	value of a preview the same from run to run; nothing is normalised. With BANKBOTE_RECORD_GOLDEN=1 the test
	writes the previews instead of comparing them (docs/development.md)."""

	shown_previews: typing.ClassVar[dict] = {}

	@classmethod
	def setUpClass(cls):
		s.require_golden_versions()
		super().setUpClass()
		from bankbote.tests import test_reconciliation_discount_site as discounts

		cls.accounts = discounts.Accounts()
		discounts._ensure_terms()
		discounts._ensure_items(cls.accounts)
		cls.vat_transfer_accounts = s.make_vat_transfer_accounts()
		s.golden_fiscal_year()
		frappe.db.commit()  # nosemgrep: frappe-manual-commit -- the requests of the tests run in their own connection

	@classmethod
	def tearDownClass(cls):
		if s.recording_golden() and cls.shown_previews:
			s.record_golden("previews", cls.shown_previews)
		super().tearDownClass()

	def setUp(self):
		super().setUp()
		from bankbote.tests import test_reconciliation_discount_site as discounts

		discounts.DiscountCase.set_table(self)

	def assert_golden(self, case: str, row: str, kind: str, choice: dict | None = None):
		with self.freeze_time(s.GOLDEN_TIME):
			preview = self.preview(row, kind, choice)
		if s.recording_golden():
			type(self).shown_previews[case] = preview
			return
		recorded = s.golden("previews")
		self.assertIn(case, recorded)
		self.assertEqual(
			json.dumps(preview, ensure_ascii=False, indent=1),
			json.dumps(recorded[case], ensure_ascii=False, indent=1),
		)

	def sale(self, docname: str, net: float, *, taxes: list | None = None, **values) -> str:
		return s.sales_invoice(
			net,
			docname=docname,
			items=[{"item_code": s.ITEM, "qty": 1, "rate": net, "income_account": self.accounts.revenue}],
			taxes=taxes
			if taxes is not None
			else [
				{
					"charge_type": "On Net Total",
					"account_head": self.accounts.output_19,
					"rate": 19,
					"description": "Umsatzsteuer 19 %",
				}
			],
			**values,
		)

	def deposit(self, docname: str, amount: float, description: str = "") -> str:
		return s.bank_row(
			self.site.giro, amount, docname=docname, description=description, iban=data.CUSTOMER_IBAN
		)

	def pay(self, *invoices: tuple[str, str]) -> dict:
		return {"invoices": [{"doctype": doctype, "name": name} for doctype, name in invoices]}

	def test_a_sale_paid_in_full(self):
		with self.freeze_time(s.GOLDEN_TIME):
			invoice = self.sale("BKB-GOLD-SI-1", 1000.0)
			row = self.deposit("BKB-GOLD-BT-1", 1190.0, f"RE {invoice}")
		self.assert_golden("sale_paid", row, "pay_invoices", self.pay(("Sales Invoice", invoice)))

	def test_a_sale_paid_in_part(self):
		with self.freeze_time(s.GOLDEN_TIME):
			invoice = self.sale("BKB-GOLD-SI-2", 1000.0)
			row = self.deposit("BKB-GOLD-BT-2", 595.0, f"RE {invoice}")
		self.assert_golden("sale_partial", row, "pay_invoices", self.pay(("Sales Invoice", invoice)))

	def test_two_sales_in_one_payment(self):
		with self.freeze_time(s.GOLDEN_TIME):
			first = self.sale("BKB-GOLD-SI-3", 1000.0)
			second = self.sale("BKB-GOLD-SI-4", 500.0)
			row = self.deposit("BKB-GOLD-BT-3", 1785.0, f"RE {first} {second}")
		choice = self.pay(("Sales Invoice", first), ("Sales Invoice", second))
		self.assert_golden("two_sales", row, "pay_invoices", choice)

	def test_a_purchase(self):
		with self.freeze_time(s.GOLDEN_TIME):
			invoice = s.purchase_invoice(595.0, bill_no="4711", docname="BKB-GOLD-PI-1")
			row = s.bank_row(
				self.site.giro, -595.0, docname="BKB-GOLD-BT-4", description="4711", iban=data.SUPPLIER_IBAN
			)
		self.assert_golden("purchase", row, "pay_invoices", self.pay(("Purchase Invoice", invoice)))

	def test_a_sale_without_tax_as_a_tax_free_export(self):
		with self.freeze_time(s.GOLDEN_TIME):
			invoice = s.sales_invoice(
				1000.0,
				docname="BKB-GOLD-SI-5",
				items=[
					{"item_code": s.ITEM, "qty": 1, "rate": 1000.0, "income_account": self.accounts.supply}
				],
			)
			row = self.deposit("BKB-GOLD-BT-5", 1000.0, f"RE {invoice}")
		self.assert_golden("sale_without_tax", row, "pay_invoices", self.pay(("Sales Invoice", invoice)))

	def test_a_sale_with_a_tax_row_of_0_percent_as_under_the_reverse_charge(self):
		zero = [
			{
				"charge_type": "On Net Total",
				"account_head": self.site.tax,
				"rate": 0,
				"description": "Steuerschuldnerschaft des Leistungsempfängers",
			}
		]
		with self.freeze_time(s.GOLDEN_TIME):
			invoice = self.sale("BKB-GOLD-SI-6", 1000.0, taxes=zero)
			row = self.deposit("BKB-GOLD-BT-6", 1000.0, f"RE {invoice}")
		self.assert_golden("sale_zero_rate", row, "pay_invoices", self.pay(("Sales Invoice", invoice)))

	def assert_golden_with_cash_accounting(self, case: str, row: str, invoice: str):
		"""With cash accounting and its pairs, a sale with nothing to transfer is shown with the very preview and
		digest recorded without cash accounting, and booked with its lines and no row in its taxes."""
		if s.recording_golden():
			return
		s.set_cash_accounting(self.vat_transfer_accounts.pairs())
		choice = self.pay(("Sales Invoice", invoice))
		self.assert_golden(case, row, "pay_invoices", choice)
		voucher = self.assert_posted(self.post(row, "pay_invoices", choice))["name"]
		self.assertEqual(
			sorted(
				(account, debit, credit)
				for account, debit, credit, _party, _day in self.gl("Payment Entry", voucher)
			),
			sorted(
				(line["account"], float(line["debit"]), float(line["credit"]))
				for line in s.golden("previews")[case]["lines"]
			),
		)
		self.assertEqual(frappe.get_doc("Payment Entry", voucher).taxes, [])

	def test_a_tax_free_export_with_cash_accounting_is_shown_and_booked_as_without(self):
		with self.freeze_time(s.GOLDEN_TIME):
			invoice = s.sales_invoice(
				1000.0,
				docname="BKB-GOLD-SI-5",
				items=[
					{"item_code": s.ITEM, "qty": 1, "rate": 1000.0, "income_account": self.accounts.supply}
				],
			)
			row = self.deposit("BKB-GOLD-BT-5", 1000.0, f"RE {invoice}")
		self.assert_golden_with_cash_accounting("sale_without_tax", row, invoice)

	def test_a_sale_under_the_reverse_charge_with_cash_accounting_is_shown_and_booked_as_without(self):
		zero = [
			{
				"charge_type": "On Net Total",
				"account_head": self.site.tax,
				"rate": 0,
				"description": "Steuerschuldnerschaft des Leistungsempfängers",
			}
		]
		with self.freeze_time(s.GOLDEN_TIME):
			invoice = self.sale("BKB-GOLD-SI-6", 1000.0, taxes=zero)
			row = self.deposit("BKB-GOLD-BT-6", 1000.0, f"RE {invoice}")
		self.assert_golden_with_cash_accounting("sale_zero_rate", row, invoice)

	def test_a_sale_paid_less_its_early_payment_discount(self):
		with self.freeze_time(s.GOLDEN_TIME):
			invoice = self.sale("BKB-GOLD-SI-7", 1000.0, payment_terms_template="Bankbote 2 % 30 days")
			row = self.deposit("BKB-GOLD-BT-7", 1166.2, f"RE {invoice}")
		self.assert_golden("sale_discount", row, "pay_invoices", self.pay(("Sales Invoice", invoice)))

	def test_a_sale_paid_less_its_discount_with_the_box_of_cash_accounting_is_the_recording_plus_a_notice(
		self,
	):
		"""Recorded on upstream for a company that ticks the box, which only a site without ERP-Germany reads: the
		preview is the recording, character for character, plus the sentence that the tax is not transferred, and has
		another digest for it. The recorded preview stays in the fixture as it was."""
		if regime.owner_installed():
			self.skipTest("the box is not read where ERP-Germany is installed")
		frappe.db.set_value("Reconciliation Settings", COMPANY, "cash_accounting", 1)
		with self.freeze_time(s.GOLDEN_TIME):
			invoice = self.sale("BKB-GOLD-SI-8", 1000.0, payment_terms_template="Bankbote 2 % 30 days")
			row = self.deposit("BKB-GOLD-BT-8", 1166.2, f"RE {invoice}")
			preview = self.preview(row, "pay_invoices", self.pay(("Sales Invoice", invoice)))
		if s.recording_golden():
			return
		recorded = s.golden("previews")["sale_cash_accounting"]
		*others, notice = preview["notes"]
		self.assertEqual(notice["code"], "vat_not_transferred")
		self.assertNotEqual(preview["preview_digest"], recorded["preview_digest"])
		same = {"preview_digest": ""}
		self.assertEqual(
			json.dumps(preview | {"notes": others} | same, ensure_ascii=False, indent=1),
			json.dumps(recorded | same, ensure_ascii=False, indent=1),
		)

	def test_a_sale_paid_less_its_discount_on_received_consideration_without_pairs_is_refused(self):
		"""A company ERP-Germany records as taxed on payments received that has no VAT transfer accounts yet gets the
		payment refused instead of booked without the transfer of its tax."""
		s.set_cash_accounting_without_pairs()
		with self.freeze_time(s.GOLDEN_TIME):
			invoice = self.sale("BKB-GOLD-SI-8", 1000.0, payment_terms_template="Bankbote 2 % 30 days")
			row = self.deposit("BKB-GOLD-BT-8", 1166.2, f"RE {invoice}")
		if s.recording_golden():
			return
		with mock.patch.object(frappe.local, "lang", "de"), self.freeze_time(s.GOLDEN_TIME):
			preview = self.preview(row, "pay_invoices", self.pay(("Sales Invoice", invoice)))
		self.assertEqual(
			preview,
			{
				"ok": False,
				"reason": "vat_transfer_no_pairs",
				"message": "Das Unternehmen ist ist-versteuert (Steuer nach vereinnahmten Entgelten), "
				"aber seine Abgleich-Einstellungen haben keine Umbuchungskonten, darum kann die Steuer dieser "
				"Zahlung nicht von nicht fällig auf fällig umgebucht werden. Die Umbuchungskonten in den "
				"Abgleich-Einstellungen eintragen oder mit „Umbuchungskonten vorschlagen“ vorschlagen lassen.",
			},
		)

	def test_a_sale_paid_less_its_discount_with_cash_accounting_and_a_pair_is_the_recording_plus_the_transfer(
		self,
	):
		"""The recorded case with a pair whose account not yet due is the output tax of the invoice: the preview is the
		recording, character for character, plus the lines and sentences of the transfer of 186.20 and with another
		digest; the discount is still not booked, and the note says why, now by the tax regime of the bank date."""
		s.set_cash_accounting_on(self.accounts.output_19, self.vat_transfer_accounts)
		due = self.vat_transfer_accounts.due_for(self.accounts.output_19)
		with self.freeze_time(s.GOLDEN_TIME):
			invoice = self.sale("BKB-GOLD-SI-8", 1000.0, payment_terms_template="Bankbote 2 % 30 days")
			row = self.deposit("BKB-GOLD-BT-8", 1166.2, f"RE {invoice}")
			preview = self.preview(row, "pay_invoices", self.pay(("Sales Invoice", invoice)))
		if s.recording_golden():
			return
		recorded = s.golden("previews")["sale_cash_accounting"]
		transfer = [
			line
			for line in preview["lines"]
			if line["account"] in (self.accounts.output_19, due)
			or (line["account"] == self.site.giro_ledger and "186.20" in (line["debit"], line["credit"]))
		]
		self.assertEqual(
			[(line["account"], line["debit"], line["credit"]) for line in transfer],
			[
				(self.accounts.output_19, "186.20", "0.00"),
				(self.site.giro_ledger, "186.20", "0.00"),
				(due, "0.00", "186.20"),
				(self.site.giro_ledger, "0.00", "186.20"),
			],
		)
		codes = [note["code"] for note in preview["notes"]]
		self.assertIn("discount_received_consideration", codes)
		self.assertNotIn("vat_not_transferred", codes)
		self.assertNotEqual(preview["preview_digest"], recorded["preview_digest"])
		shown = dict(preview)
		shown["lines"] = [line for line in preview["lines"] if line not in transfer]
		by_box = next(note for note in recorded["notes"] if note["code"] == "discount_cash_accounting")
		shown["notes"] = [
			by_box if note["code"] == "discount_received_consideration" else note
			for note in preview["notes"]
			if note["code"] not in ("vat_transfer", "vat_transfer_bank_pair")
		]
		for side in ("debit", "credit"):
			shown[f"total_{side}"] = money.text(money.total(line[side] for line in shown["lines"]))
		del shown["preview_digest"]
		expected = {key: value for key, value in recorded.items() if key != "preview_digest"}
		self.assertEqual(
			json.dumps(shown, ensure_ascii=False, indent=1),
			json.dumps(expected, ensure_ascii=False, indent=1),
		)

	def test_a_bank_fee(self):
		with self.freeze_time(s.GOLDEN_TIME):
			row = s.bank_row(self.site.giro, -7.5, docname="BKB-GOLD-BT-9", description="Fee")
		self.assert_golden("bank_fee", row, "bank_fee")

	def test_a_counter_account(self):
		with self.freeze_time(s.GOLDEN_TIME):
			row = s.bank_row(self.site.giro, -20.0, docname="BKB-GOLD-BT-10", description="Rent")
		self.assert_golden("bank_entry", row, "bank_entry", {"account": self.site.rent, "remark": "March"})

	def test_a_transfer_leg(self):
		with self.freeze_time(s.GOLDEN_TIME):
			out = s.bank_row(self.site.giro, -500.0, docname="BKB-GOLD-BT-11", iban=data.SAVINGS_IBAN)
			into = s.bank_row(self.site.savings, 500.0, docname="BKB-GOLD-BT-12", iban=data.GIRO_IBAN)
		self.assert_golden("transfer_leg", out, "transfer_leg", {"counter_row": into})

	def test_an_assignment(self):
		with self.freeze_time(s.GOLDEN_TIME):
			payment = s.payment(self.site, 300.0, reference_no="ABC-1", docname="BKB-GOLD-PE-1")
			row = s.bank_row(self.site.giro, 300.0, docname="BKB-GOLD-BT-13", reference="ABC-1")
		choice = {"doctype": "Payment Entry", "name": payment}
		self.assert_golden("assign_voucher", row, "assign_voucher", choice)

	def test_a_refusal_of_invoices_of_two_parties(self):
		with self.freeze_time(s.GOLDEN_TIME):
			first = self.sale("BKB-GOLD-SI-9", 100.0)
			second = self.sale("BKB-GOLD-SI-10", 100.0, customer=s.OTHER_CUSTOMER)
			row = self.deposit("BKB-GOLD-BT-14", 238.0, f"RE {first} {second}")
		choice = self.pay(("Sales Invoice", first), ("Sales Invoice", second))
		self.assert_golden("refusal_several_parties", row, "pay_invoices", choice)


class CashAccountingCase(PostingCase):
	"""A company taxed on payments received (cash accounting) with its VAT transfer accounts: its sales invoices book
	their tax on accounts of output tax not yet due, and each payment the workbench books transfers the tax it
	contains to the due account of the pair, in the Payment Entry itself (docs/reconciliation.md)."""

	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.accounts = s.make_vat_transfer_accounts()

	def setUp(self):
		super().setUp()
		s.set_cash_accounting(self.accounts.pairs())

	def sale(self, net: float, template: str = "", **values) -> str:
		return s.sales_invoice(net, **s.taxes_of(template or self.accounts.template_19), **values)

	def mixed_sale(self, **values) -> str:
		"""An invoice of 1,000.00 at 19 % and 500.00 at 7 %."""
		return s.sales_invoice(
			1500.0,
			items=[
				{"item_code": s.ITEM_NOT_DUE_19, "qty": 1, "rate": 1000.0},
				{"item_code": s.ITEM_NOT_DUE_7, "qty": 1, "rate": 500.0},
			],
			**s.taxes_of(self.accounts.template_19_and_7),
			**values,
		)

	def pay(self, amount: float, *invoices: str, days_ago: int = 5) -> dict:
		"""The voucher the workbench books for a deposit of the customer paying the invoices."""
		name = s.bank_row(
			self.site.giro,
			amount,
			description="RE " + " ".join(invoices),
			iban=data.CUSTOMER_IBAN,
			days_ago=days_ago,
		)
		choice = {"invoices": [{"doctype": "Sales Invoice", "name": invoice} for invoice in invoices]}
		return self.assert_posted(self.post(name, "pay_invoices", choice))

	def manual_payment(
		self,
		invoice: str,
		amount: float,
		description: str = "",
		submit: bool = True,
		share: float | None = None,
		days_ago: int = 5,
		deduction: float = 0.0,
	) -> str:
		"""A Payment Entry booked by hand, by default on the bank day of a row five days ago, that pays ``amount`` of
		the invoice; with a description it carries the two rows of a transfer of ``share``, by default the share of
		tax at 19 % the amount contains. With a ``deduction``, such as an early payment discount, it settles
		``amount`` of the invoice and receives that much less, the rest on the deduction account."""
		entry = get_payment_entry(
			"Sales Invoice", invoice, party_amount=amount, bank_account=self.site.giro_ledger
		)
		entry.update(
			{
				"reference_no": f"BKB-HAND-{invoice}",
				"reference_date": s.day(days_ago),
				"posting_date": s.day(days_ago),
			}
		)
		if deduction:
			entry.paid_amount = entry.received_amount = round(amount - deduction, 2)
			entry.base_paid_amount = entry.base_received_amount = entry.paid_amount
			entry.append(
				"deductions",
				{"account": self.site.fee, "cost_center": self.site.cost_center, "amount": deduction},
			)
		share = round(amount * 19 / 119, 2) if share is None else share
		for account, add_deduct in ((self.accounts.not_due_19, "Deduct"), (self.accounts.due_19, "Add")):
			if not description:
				break
			entry.append(
				"taxes",
				{
					"charge_type": "Actual",
					"account_head": account,
					"add_deduct_tax": add_deduct,
					"tax_amount": share,
					"description": description,
					"cost_center": self.site.cost_center,
					"included_in_paid_amount": 0,
				},
			)
		entry.insert(ignore_permissions=True)
		if submit:
			entry.submit()
		return entry.name

	def foreign_sale(self) -> str:
		"""A sales invoice of net 1,000.00 USD at 19 % and the rate 0.9 on the receivable account in euro, which ERPNext
		books when the Accounts Settings allow invoices in several currencies against one party account
		(allow_multi_currency_invoices_against_single_party_account); its total in euro is 1,071.00 with 171.00
		tax."""
		frappe.db.set_single_value(
			"Accounts Settings", "allow_multi_currency_invoices_against_single_party_account", 1
		)
		frappe.clear_document_cache("Accounts Settings", "Accounts Settings")
		invoice = self.sale(1000.0, currency="USD", conversion_rate=0.9, debit_to=self.site.receivable)
		self.assertEqual(
			frappe.db.get_value(
				"Sales Invoice",
				invoice,
				["party_account_currency", "base_grand_total", "base_total_taxes_and_charges"],
			),
			("EUR", 1071.0, 171.0),
		)
		return invoice

	def assert_shown_and_booked_as_without(self, mark):
		"""A sale with nothing to transfer, a purchase with and without input tax, a fee, a booking against a counter
		account and a transfer leg are shown with the same preview and digest with cash accounting marked by ``mark``
		as without it, and booked with the lines shown and no row in the taxes of a Payment Entry."""
		export = s.sales_invoice(500.0)
		zero = s.sales_invoice(
			400.0,
			taxes=[
				{
					"charge_type": "On Net Total",
					"account_head": self.site.tax,
					"rate": 0,
					"description": "Steuerschuldnerschaft des Leistungsempfängers",
				}
			],
		)
		purchase = s.purchase_invoice(595.0, bill_no="4711")
		taxed_purchase = s.purchase_invoice(
			500.0,
			bill_no="4712",
			taxes=[
				{
					"charge_type": "On Net Total",
					"account_head": self.site.tax,
					"rate": 19,
					"category": "Total",
					"add_deduct_tax": "Add",
					"description": "Vorsteuer 19 %",
				}
			],
		)
		self.assertEqual(frappe.db.get_value("Purchase Invoice", taxed_purchase, "grand_total"), 595.0)

		def deposit(amount: float, invoice: str) -> str:
			return s.bank_row(
				self.site.giro, amount, description=f"RE {invoice}", iban=data.CUSTOMER_IBAN, days_ago=5
			)

		def paid(bill_no: str, invoice: str) -> tuple:
			row = s.bank_row(self.site.giro, -595.0, description=bill_no, iban=data.SUPPLIER_IBAN, days_ago=5)
			return row, "pay_invoices", {"invoices": [{"doctype": "Purchase Invoice", "name": invoice}]}

		cases = [
			(
				deposit(500.0, export),
				"pay_invoices",
				{"invoices": [{"doctype": "Sales Invoice", "name": export}]},
			),
			(
				deposit(400.0, zero),
				"pay_invoices",
				{"invoices": [{"doctype": "Sales Invoice", "name": zero}]},
			),
			paid("4711", purchase),
			paid("4712", taxed_purchase),
			(s.bank_row(self.site.giro, -7.5, days_ago=5), "bank_fee", None),
			(
				s.bank_row(self.site.giro, -20.0, days_ago=5),
				"bank_entry",
				{"account": self.site.rent, "remark": "March"},
			),
		]
		out = s.bank_row(self.site.giro, -500.0, iban=data.SAVINGS_IBAN, days_ago=5)
		into = s.bank_row(self.site.savings, 500.0, iban=data.GIRO_IBAN, days_ago=5)
		cases.append((out, "transfer_leg", {"counter_row": into}))
		mark()
		marked = [self.preview(row, kind, choice) for row, kind, choice in cases]
		s.set_agreed_consideration()
		self.assertEqual(marked, [self.preview(row, kind, choice) for row, kind, choice in cases])
		mark()
		for (row, kind, choice), shown in zip(cases, marked, strict=True):
			voucher = self.assert_posted(self.post(row, kind, choice))
			self.assertEqual(
				sorted((line[0], line[1], line[2]) for line in self.gl(voucher["doctype"], voucher["name"])),
				sorted(
					(line["account"], float(line["debit"] or 0), float(line["credit"] or 0))
					for line in shown["lines"]
				),
			)
			if voucher["doctype"] == "Payment Entry":
				self.assertEqual(frappe.get_doc("Payment Entry", voucher["name"]).taxes, [])

	def ledger(self, voucher: str) -> dict[str, tuple[float, float, set[str]]]:
		"""The lines of the Payment Entry per account: debit and credit added separately, and their dates."""
		found: dict[str, tuple[float, float, set[str]]] = {}
		for account, debit, credit, _party, posted in self.gl("Payment Entry", voucher):
			before = found.get(account, (0.0, 0.0, set()))
			found[account] = (before[0] + debit, before[1] + credit, before[2] | {posted})
		return found

	def balance(self, account: str, *vouchers: str) -> float:
		"""What the vouchers leave on the account, credit less debit."""
		entries = frappe.get_all(
			"GL Entry",
			filters={"account": account, "voucher_no": ["in", list(vouchers)], "is_cancelled": 0},
			fields=["debit", "credit"],
		)
		return round(sum(entry.credit - entry.debit for entry in entries), 2)

	def assert_cleared(self, voucher: str, amount: float, day, doctype: str = "Payment Entry"):
		"""ERPNext's bank reconciliation counts the voucher as what it moves on the bank account, so the rows that
		hold it leave nothing of it for another row, and it is cleared on the bank date."""
		key = (doctype, voucher)
		counted = get_related_bank_gl_entries([key]).get(key, {})
		self.assertEqual(
			{account: float(value) for account, value in counted.items()}, {self.site.giro_ledger: amount}
		)
		self.assertEqual(getdate(frappe.db.get_value(doctype, voucher, "clearance_date")), day)


class CashAccountingFullPaymentTest(CashAccountingCase):
	def test_a_full_payment_transfers_the_tax_of_the_invoice_on_the_bank_date(self):
		invoice = self.sale(1000.0)
		voucher = self.pay(1190.0, invoice)["name"]
		bank_date = {str(s.day(5))}
		self.assertEqual(
			self.ledger(voucher),
			{
				self.site.receivable: (0.0, 1190.0, bank_date),
				self.site.giro_ledger: (1380.0, 190.0, bank_date),
				self.accounts.not_due_19: (190.0, 0.0, bank_date),
				self.accounts.due_19: (0.0, 190.0, bank_date),
			},
		)
		self.assertEqual(self.balance(self.accounts.not_due_19, invoice, voucher), 0.0)
		self.assertEqual(self.balance(self.accounts.due_19, invoice, voucher), 190.0)
		self.assertEqual(frappe.db.get_value("Sales Invoice", invoice, "outstanding_amount"), 0)

	def test_an_invoice_at_19_and_7_percent_transfers_the_tax_of_each_rate(self):
		invoice = s.sales_invoice(
			1500.0,
			items=[
				{"item_code": s.ITEM_NOT_DUE_19, "qty": 1, "rate": 1000.0},
				{"item_code": s.ITEM_NOT_DUE_7, "qty": 1, "rate": 500.0},
			],
			**s.taxes_of(self.accounts.template_19_and_7),
		)
		voucher = self.pay(1725.0, invoice)["name"]
		bank_date = {str(s.day(5))}
		self.assertEqual(
			self.ledger(voucher),
			{
				self.site.receivable: (0.0, 1725.0, bank_date),
				self.site.giro_ledger: (1950.0, 225.0, bank_date),
				self.accounts.not_due_19: (190.0, 0.0, bank_date),
				self.accounts.due_19: (0.0, 190.0, bank_date),
				self.accounts.not_due_7: (35.0, 0.0, bank_date),
				self.accounts.due_7: (0.0, 35.0, bank_date),
			},
		)
		for account, due in ((self.accounts.not_due_19, 0.0), (self.accounts.not_due_7, 0.0)):
			self.assertEqual(self.balance(account, invoice, voucher), due)
		self.assertEqual(self.balance(self.accounts.due_19, invoice, voucher), 190.0)
		self.assertEqual(self.balance(self.accounts.due_7, invoice, voucher), 35.0)

	def test_two_invoices_paid_in_one_payment_transfer_the_tax_of_each(self):
		first = self.sale(1000.0)
		second = self.sale(500.0)
		voucher = self.pay(1785.0, first, second)["name"]
		bank_date = {str(s.day(5))}
		self.assertEqual(
			self.ledger(voucher),
			{
				self.site.receivable: (0.0, 1785.0, bank_date),
				self.site.giro_ledger: (2070.0, 285.0, bank_date),
				self.accounts.not_due_19: (285.0, 0.0, bank_date),
				self.accounts.due_19: (0.0, 285.0, bank_date),
			},
		)
		entry = frappe.get_doc("Payment Entry", voucher)
		self.assertEqual(
			[(row.account_head, row.add_deduct_tax, row.tax_amount, row.description) for row in entry.taxes],
			[
				(self.accounts.not_due_19, "Deduct", 190.0, f"VAT transfer {first} 19 %"),
				(self.accounts.due_19, "Add", 190.0, f"VAT transfer {first} 19 %"),
				(self.accounts.not_due_19, "Deduct", 95.0, f"VAT transfer {second} 19 %"),
				(self.accounts.due_19, "Add", 95.0, f"VAT transfer {second} 19 %"),
			],
		)
		self.assertEqual(self.balance(self.accounts.not_due_19, first, second, voucher), 0.0)
		self.assertEqual(self.balance(self.accounts.due_19, first, second, voucher), 285.0)

	def test_a_sale_with_nothing_to_transfer_paid_with_a_taxed_one_gets_no_rows_of_its_own(self):
		export = s.sales_invoice(500.0)
		taxed = self.sale(1000.0)
		voucher = self.pay(1690.0, export, taxed)["name"]
		entry = frappe.get_doc("Payment Entry", voucher)
		self.assertEqual(
			[(row.account_head, row.add_deduct_tax, row.tax_amount, row.description) for row in entry.taxes],
			[
				(self.accounts.not_due_19, "Deduct", 190.0, f"VAT transfer {taxed} 19 %"),
				(self.accounts.due_19, "Add", 190.0, f"VAT transfer {taxed} 19 %"),
			],
		)
		bank_date = {str(s.day(5))}
		self.assertEqual(
			self.ledger(voucher),
			{
				self.site.receivable: (0.0, 1690.0, bank_date),
				self.site.giro_ledger: (1880.0, 190.0, bank_date),
				self.accounts.not_due_19: (190.0, 0.0, bank_date),
				self.accounts.due_19: (0.0, 190.0, bank_date),
			},
		)

	def test_the_pairs_of_skr_04_transfer_as_those_of_skr_03(self):
		s.set_cash_accounting(self.accounts.pairs("SKR04"))
		invoice = self.sale(1000.0, self.accounts.skr04_template_19)
		voucher = self.pay(1190.0, invoice)["name"]
		bank_date = {str(s.day(5))}
		self.assertEqual(
			self.ledger(voucher),
			{
				self.site.receivable: (0.0, 1190.0, bank_date),
				self.site.giro_ledger: (1380.0, 190.0, bank_date),
				self.accounts.skr04_not_due_19: (190.0, 0.0, bank_date),
				self.accounts.skr04_due_19: (0.0, 190.0, bank_date),
			},
		)
		self.assertEqual(self.balance(self.accounts.skr04_not_due_19, invoice, voucher), 0.0)
		self.assertEqual(self.balance(self.accounts.skr04_due_19, invoice, voucher), 190.0)


class CashAccountingWithoutPairsTest(CashAccountingCase):
	"""A company that ticked cash accounting before the update and has no VAT transfer accounts after bench
	migrate: a payment to a sales invoice with tax to transfer is refused with the reason to enter them, never booked
	without its transfer; everything else stays as it was."""

	NO_PAIRS = "vat_transfer_no_pairs"

	def setUp(self):
		super().setUp()
		s.set_cash_accounting_without_pairs()

	def deposit(self, amount: float, *invoices: str) -> str:
		return s.bank_row(
			self.site.giro,
			amount,
			description="RE " + " ".join(invoices),
			iban=data.CUSTOMER_IBAN,
			days_ago=5,
		)

	def choice(self, *invoices: str) -> dict:
		return {"invoices": [{"doctype": "Sales Invoice", "name": invoice} for invoice in invoices]}

	def assert_refused_everywhere(self, row: str, choice: dict):
		"""Preview, post, post_many and draft refuse the payment with the reason, and no Payment Entry stands."""
		self.assert_refused(self.preview(row, "pay_invoices", choice), self.NO_PAIRS, "VAT transfer accounts")
		values = {
			"bank_transaction": row,
			"kind": "pay_invoices",
			"choice": json.dumps(choice),
			"preview_digest": "shown before the update",
			"row_version": self.detail(row)["row_version"],
		}
		self.assert_refused(self.as_user(s.ACCOUNTANT, api.post, **values), self.NO_PAIRS)
		many = self.as_user(s.ACCOUNTANT, api.post_many, json.dumps([values]))
		self.assertEqual([item["reason"] for item in many["results"]], [self.NO_PAIRS])
		self.assert_refused(
			self.as_user(s.ACCOUNTANT, api.draft, row, "pay_invoices", json.dumps(choice)), self.NO_PAIRS
		)
		self.assertEqual(frappe.db.count("Payment Entry", {"company": COMPANY}), 0)
		self.assertEqual(self.unallocated(row), frappe.db.get_value("Bank Transaction", row, "deposit"))

	def test_a_payment_with_tax_to_transfer_is_refused_and_nothing_is_booked(self):
		invoice = self.sale(1000.0)
		self.assert_refused_everywhere(self.deposit(1190.0, invoice), self.choice(invoice))
		self.assertEqual(frappe.db.get_value("Sales Invoice", invoice, "outstanding_amount"), 1190.0)
		self.assertEqual(self.balance(self.accounts.not_due_19, invoice), 190.0)

	def test_a_payment_of_an_invoice_with_tax_and_one_without_is_refused(self):
		taxed = self.sale(1000.0)
		export = s.sales_invoice(500.0)
		self.assert_refused_everywhere(self.deposit(1690.0, taxed, export), self.choice(taxed, export))

	def test_a_pair_whose_account_was_disabled_since_counts_as_none(self):
		s.set_cash_accounting(self.accounts.pairs()[:1])
		frappe.db.set_value("Account", self.accounts.due_19, "disabled", 1)
		invoice = self.sale(1000.0)
		self.assert_refused(
			self.preview(self.deposit(1190.0, invoice), "pay_invoices", self.choice(invoice)), self.NO_PAIRS
		)

	def test_list_and_detail_show_the_candidates_and_reasons_as_without_cash_accounting(self):
		invoice = self.sale(1000.0)
		row = self.deposit(1190.0, invoice)
		marked = (self.rows(), self.detail(row))
		s.set_agreed_consideration()
		self.assertEqual(marked, (self.rows(), self.detail(row)))
		self.assertIn(invoice, [item["name"] for item in marked[1]["candidates"]])

	def test_what_has_no_tax_to_transfer_is_shown_and_booked_as_without_cash_accounting(self):
		self.assert_shown_and_booked_as_without(s.set_cash_accounting_without_pairs)

	def test_a_payment_booked_before_the_update_is_undone_as_before(self):
		s.set_agreed_consideration()
		invoice = s.sales_invoice(1190.0)
		row = self.deposit(1190.0, invoice)
		voucher = self.assert_posted(self.post(row, "pay_invoices", self.choice(invoice)))["name"]
		s.set_cash_accounting_without_pairs()
		answer = self.as_user(
			s.ACCOUNTANT, api.undo, row, "Payment Entry", voucher, "cancel", "Wrong invoice"
		)
		self.assertTrue(answer["ok"], answer)
		self.assertEqual(frappe.db.get_value("Payment Entry", voucher, "docstatus"), 2)
		self.assertEqual(frappe.db.get_value("Sales Invoice", invoice, "outstanding_amount"), 1190.0)
		self.assertEqual(self.unallocated(row), 1190.0)


class CashAccountingPreviewTest(CashAccountingCase):
	"""The preview shows the transfer of output tax as lines of the voucher, its digest covers them, posting books
	exactly them and reads them back, and any difference rolls everything back."""

	def shown_payment(self, net: float = 1000.0) -> tuple[str, str, dict]:
		invoice = self.sale(net)
		row = s.bank_row(self.site.giro, net * 1.19, description=f"RE {invoice}", iban=data.CUSTOMER_IBAN)
		return invoice, row, {"invoices": [{"doctype": "Sales Invoice", "name": invoice}]}

	def lines(self, voucher: str) -> list[tuple[str, float, float]]:
		return sorted(
			(account, debit, credit)
			for account, debit, credit, _party, _day in self.gl("Payment Entry", voucher)
		)

	def test_the_preview_shows_the_transfer_and_posting_books_exactly_it(self):
		invoice, row, choice = self.shown_payment()
		before = self.counts()
		preview = self.preview(row, "pay_invoices", choice)
		self.assertEqual(self.counts(), before)
		self.assertEqual(
			[(line["account"], line["debit"], line["credit"]) for line in preview["lines"]],
			[
				(self.site.giro_ledger, "1190.00", "0.00"),
				(self.accounts.not_due_19, "190.00", "0.00"),
				(self.site.giro_ledger, "190.00", "0.00"),
				(self.site.receivable, "0.00", "1190.00"),
				(self.accounts.due_19, "0.00", "190.00"),
				(self.site.giro_ledger, "0.00", "190.00"),
			],
		)
		self.assertEqual(
			[(note["code"], note["params"]) for note in preview["notes"]][-2:],
			[
				(
					"vat_transfer",
					{
						"amount": "190.00",
						"rate": "19",
						"invoice": invoice,
						"not_due": self.accounts.not_due_19,
						"due": self.accounts.due_19,
					},
				),
				("vat_transfer_bank_pair", {"account": self.site.giro_ledger}),
			],
		)
		voucher = self.assert_posted(self.post(row, "pay_invoices", choice))["name"]
		shown: dict[str, list[float]] = {}
		for line in preview["lines"]:
			shown.setdefault(line["account"], [0.0, 0.0])
			shown[line["account"]][0] += float(line["debit"])
			shown[line["account"]][1] += float(line["credit"])
		self.assertEqual(
			{account: tuple(sums) for account, sums in shown.items()},
			{account: (debit, credit) for account, (debit, credit, _days) in self.ledger(voucher).items()},
		)
		entry = frappe.get_doc("Payment Entry", voucher)
		self.assertEqual(
			[
				(
					row.charge_type,
					row.account_head,
					row.add_deduct_tax,
					row.tax_amount,
					row.included_in_paid_amount,
					row.cost_center,
				)
				for row in entry.taxes
			],
			[
				("Actual", self.accounts.not_due_19, "Deduct", 190.0, 0, self.site.cost_center),
				("Actual", self.accounts.due_19, "Add", 190.0, 0, self.site.cost_center),
			],
		)
		self.assertEqual(
			(entry.total_taxes_and_charges, entry.paid_amount, entry.unallocated_amount), (0, 1190, 0)
		)

	def test_a_tax_changed_after_the_preview_is_refused_as_another_preview(self):
		invoice, row, choice = self.shown_payment()
		preview, version = self.shown(row, "pay_invoices", choice)
		tax = frappe.db.get_value("Sales Taxes and Charges", {"parent": invoice}, "name")
		frappe.db.set_value(
			"Sales Taxes and Charges",
			tax,
			{"tax_amount_after_discount_amount": 180, "base_tax_amount_after_discount_amount": 180},
		)
		before = self.counts()
		answer = self.as_user(
			s.ACCOUNTANT,
			api.post,
			bank_transaction=row,
			kind="pay_invoices",
			choice=json.dumps(choice),
			preview_digest=preview["preview_digest"],
			row_version=version,
		)
		self.assert_refused(answer, "preview_changed")
		self.assertEqual(self.counts(), before)

	def test_a_voucher_with_other_rows_of_transfer_is_rolled_back(self):
		_invoice, row, choice = self.shown_payment()
		real = posting.payment_entry
		before = self.counts()

		def other_description(plan, schedule=None):
			entry = real(plan, schedule)
			entry.taxes[0].description = "Something else"
			return entry

		def other_amount(plan, schedule=None):
			entry = real(plan, schedule)
			for tax in entry.taxes:
				tax.tax_amount = 100
			return entry

		def one_row(plan, schedule=None):
			entry = real(plan, schedule)
			entry.taxes = entry.taxes[:1]
			return entry

		for change in (other_description, other_amount, one_row):
			with self.subTest(change=change.__name__), mock.patch.object(posting, "payment_entry", change):
				self.assert_refused(
					self.post(row, "pay_invoices", choice), "readback_mismatch", "nothing was posted"
				)
		self.assertEqual(self.counts(), before)
		self.assertEqual(self.unallocated(row), 1190.0)

	def test_the_payment_has_one_bank_line_and_is_cleared_with_nothing_left_for_another_row(self):
		_invoice, row, choice = self.shown_payment()
		voucher = self.assert_posted(self.post(row, "pay_invoices", choice))["name"]
		self.assertEqual(
			[line[1:] for line in self.lines(voucher) if line[0] == self.site.giro_ledger], [(1380.0, 190.0)]
		)
		self.assert_cleared(voucher, 1190.0, s.day(3))
		other = s.bank_row(self.site.giro, 380.0, iban=data.CUSTOMER_IBAN)
		answer = self.preview(other, "assign_voucher", {"doctype": "Payment Entry", "name": voucher})
		self.assertFalse(answer["ok"], answer)
		self.assertEqual(self.unallocated(other), 380.0)

	def test_without_merged_account_heads_a_payment_with_its_transfer_is_refused(self):
		frappe.db.set_single_value("Accounts Settings", "merge_similar_account_heads", 0)
		invoice, row, choice = self.shown_payment()
		self.assert_refused(
			self.preview(row, "pay_invoices", choice), "vat_transfer_unmerged", "Merge similar Account Heads"
		)
		values = {
			"bank_transaction": row,
			"kind": "pay_invoices",
			"choice": json.dumps(choice),
			"preview_digest": "shown with merged account heads",
			"row_version": self.detail(row)["row_version"],
		}
		self.assert_refused(self.as_user(s.ACCOUNTANT, api.post, **values), "vat_transfer_unmerged")
		many = self.as_user(s.ACCOUNTANT, api.post_many, json.dumps([values]))
		self.assertEqual([item["reason"] for item in many["results"]], ["vat_transfer_unmerged"])
		self.assert_refused(
			self.as_user(s.ACCOUNTANT, api.draft, row, "pay_invoices", json.dumps(choice)),
			"vat_transfer_unmerged",
		)
		self.assertEqual(frappe.db.count("Payment Entry", {"company": COMPANY}), 0)
		self.assertEqual(self.unallocated(row), 1190.0)
		self.assertEqual(self.balance(self.accounts.not_due_19, invoice), 190.0)

	def test_without_merged_account_heads_an_invoice_with_nothing_to_transfer_is_paid(self):
		frappe.db.set_single_value("Accounts Settings", "merge_similar_account_heads", 0)
		export = s.sales_invoice(500.0)
		row = s.bank_row(self.site.giro, 500.0, description=f"RE {export}", iban=data.CUSTOMER_IBAN)
		choice = {"invoices": [{"doctype": "Sales Invoice", "name": export}]}
		voucher = self.assert_posted(self.post(row, "pay_invoices", choice))["name"]
		self.assert_cleared(voucher, 500.0, s.day(3))

	def test_a_payment_the_bank_reconciliation_would_not_clear_is_rolled_back(self):
		frappe.db.set_single_value("Accounts Settings", "merge_similar_account_heads", 0)
		_invoice, row, choice = self.shown_payment()
		before = self.counts()
		with mock.patch.object(reading, "merged_account_heads", return_value=True):
			self.assert_refused(
				self.post(row, "pay_invoices", choice), "readback_mismatch", "nothing was posted"
			)
		self.assertEqual(self.counts(), before)
		self.assertEqual(self.unallocated(row), 1190.0)


class CashAccountingDimensionTest(CashAccountingCase):
	"""A Payment Entry with an accounting dimension and a project, as a company's defaults or a person may set them:
	the counter lines of the rows of transfer take the cost centre, project and dimension of the Payment Entry like
	its bank line, so with similar account heads merged they stay one line with it."""

	BRANCH = "Bankbote Filiale Nord"
	PROJECT = "Bankbote Umbuchungsprojekt"

	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		if not frappe.db.exists("Branch", cls.BRANCH):
			frappe.get_doc({"doctype": "Branch", "branch": cls.BRANCH}).insert(ignore_permissions=True)
		if not frappe.db.exists("Accounting Dimension", {"document_type": "Branch"}):
			frappe.get_doc({"doctype": "Accounting Dimension", "document_type": "Branch"}).insert(
				ignore_permissions=True
			)
		if not frappe.db.exists("Project", {"project_name": cls.PROJECT}):
			frappe.get_doc({"doctype": "Project", "project_name": cls.PROJECT, "company": COMPANY}).insert(
				ignore_permissions=True
			)
		cls.project = frappe.db.get_value("Project", {"project_name": cls.PROJECT})
		frappe.db.commit()  # nosemgrep: frappe-manual-commit -- the dimension adds fields, which commits anyway

	@classmethod
	def tearDownClass(cls):
		for name in frappe.get_all("Accounting Dimension", filters={"document_type": "Branch"}, pluck="name"):
			frappe.delete_doc("Accounting Dimension", name, ignore_permissions=True)
		frappe.db.commit()  # nosemgrep: frappe-manual-commit -- removing the dimension's fields commits anyway
		super().tearDownClass()

	def test_the_transfer_is_read_back_with_a_dimension_and_a_project_and_merged_heads(self):
		frappe.db.set_single_value("Accounts Settings", "merge_similar_account_heads", 1)
		invoice = self.sale(1000.0)
		row = s.bank_row(self.site.giro, 1190.0, description=f"RE {invoice}", iban=data.CUSTOMER_IBAN)
		real = posting.payment_entry

		def with_dimension(plan, schedule=None):
			entry = real(plan, schedule)
			entry.branch = self.BRANCH
			entry.project = self.project
			return entry

		with mock.patch.object(posting, "payment_entry", with_dimension):
			voucher = self.assert_posted(
				self.post(row, "pay_invoices", {"invoices": [{"doctype": "Sales Invoice", "name": invoice}]})
			)["name"]
		bank = frappe.get_all(
			"GL Entry",
			filters={
				"voucher_no": voucher,
				"account": self.site.giro_ledger,
				"is_cancelled": 0,
			},
			fields=["debit", "credit", "cost_center", "project", "branch"],
		)
		self.assertEqual(
			[(line.debit, line.credit, line.cost_center, line.project, line.branch) for line in bank],
			[
				(
					1380.0,
					190.0,
					frappe.db.get_value("Payment Entry", voucher, "cost_center"),
					self.project,
					self.BRANCH,
				)
			],
		)


class CashAccountingPartPaymentsTest(CashAccountingCase):
	def test_three_payments_transfer_the_tax_of_the_invoice_to_the_cent(self):
		invoice = self.sale(1000.0)
		vouchers = []
		for amount, not_due, due, open_amount in (
			(357.0, 133.0, 57.0, 833.0),
			(476.0, 57.0, 133.0, 357.0),
			(357.0, 0.0, 190.0, 0.0),
		):
			vouchers.append(self.pay(amount, invoice, days_ago=5 - len(vouchers))["name"])
			with self.subTest(payment=len(vouchers)):
				self.assertEqual(self.balance(self.accounts.not_due_19, invoice, *vouchers), not_due)
				self.assertEqual(self.balance(self.accounts.due_19, invoice, *vouchers), due)
				self.assertEqual(
					frappe.db.get_value("Sales Invoice", invoice, "outstanding_amount"), open_amount
				)
		self.assertEqual(
			[
				frappe.db.get_value(
					"Advance Taxes and Charges",
					{"parent": voucher, "add_deduct_tax": "Add"},
					"tax_amount",
				)
				for voucher in vouchers
			],
			[57.0, 76.0, 57.0],
		)


class CashAccountingManyTest(CashAccountingCase):
	def item(self, amount: float, invoice: str) -> dict:
		row = s.bank_row(
			self.site.giro, amount, description=f"RE {invoice}", iban=data.CUSTOMER_IBAN, days_ago=5
		)
		choice = {"invoices": [{"doctype": "Sales Invoice", "name": invoice}]}
		preview, version = self.shown(row, "pay_invoices", choice)
		return {
			"bank_transaction": row,
			"kind": "pay_invoices",
			"choice": json.dumps(choice),
			"preview_digest": preview["preview_digest"],
			"row_version": version,
		}

	def test_each_payment_of_many_carries_the_transfer_post_books_and_a_refused_one_leaves_nothing(self):
		posted = self.ledger(self.pay(1190.0, self.sale(1000.0))["name"])
		first, second = self.sale(1000.0), self.sale(1000.0)
		items = [self.item(1190.0, first), self.item(1190.0, second)]
		refused_invoice = self.sale(1000.0)
		refused_row = s.bank_row(
			self.site.giro, 1290.0, description=f"RE {refused_invoice}", iban=data.CUSTOMER_IBAN, days_ago=5
		)
		items.insert(
			1,
			{
				"bank_transaction": refused_row,
				"kind": "pay_invoices",
				"choice": json.dumps({"invoices": [{"doctype": "Sales Invoice", "name": refused_invoice}]}),
				"preview_digest": "shown",
				"row_version": self.detail(refused_row)["row_version"],
			},
		)
		answer = self.as_user(s.ACCOUNTANT, api.post_many, json.dumps(items))
		results = answer["results"]
		self.assertEqual(
			[(item["ok"], item.get("reason")) for item in results],
			[(True, None), (False, "vat_transfer_unallocated"), (True, None)],
		)
		for result in (results[0], results[2]):
			self.assertEqual(self.ledger(result["voucher"]["name"]), posted)
		self.assertEqual(frappe.db.count("Payment Entry", {"reference_no": refused_row}), 0)
		self.assertEqual(self.balance(self.accounts.not_due_19, refused_invoice), 190.0)


class CashAccountingUndoTest(CashAccountingCase):
	def undo(self, voucher: str) -> dict:
		row = frappe.db.get_value("Payment Entry", voucher, "reference_no")
		return self.as_user(s.ACCOUNTANT, api.undo, row, "Payment Entry", voucher, "cancel", "Wrong invoice")

	def immutable(self, on: int):
		frappe.db.set_single_value("Accounts Settings", "enable_immutable_ledger", on)
		frappe.clear_document_cache("Accounts Settings", "Accounts Settings")

	def test_undo_returns_the_payment_and_its_transfer_with_and_without_an_immutable_ledger(self):
		for on in (0, 1):
			for amount in (1190.0, 595.0):
				with self.subTest(immutable=on, amount=amount):
					self.immutable(on)
					invoice = self.sale(1000.0)
					voucher = self.pay(amount, invoice)["name"]
					share = round(amount * 19 / 119, 2)
					self.assertEqual(self.balance(self.accounts.due_19, invoice, voucher), share)
					answer = self.undo(voucher)
					self.assertTrue(answer["ok"], answer)
					self.assertEqual(frappe.db.get_value("Payment Entry", voucher, "docstatus"), 2)
					self.assertEqual(self.balance(self.accounts.not_due_19, invoice, voucher), 190.0)
					self.assertEqual(self.balance(self.accounts.due_19, invoice, voucher), 0.0)
					self.assertEqual(
						frappe.db.get_value("Sales Invoice", invoice, "outstanding_amount"), 1190.0
					)

	def test_a_failure_in_the_reversal_leaves_payment_and_transfer_standing(self):
		invoice = self.sale(1000.0)
		voucher = self.pay(1190.0, invoice)["name"]
		error = providers.NotRecorded("The provider could not record the undo.")
		with mock.patch.object(posting, "after_undo", side_effect=error):
			answer = self.undo(voucher)
		self.assertFalse(answer["ok"], answer)
		self.assertEqual(frappe.db.get_value("Payment Entry", voucher, "docstatus"), 1)
		self.assertEqual(self.balance(self.accounts.not_due_19, invoice, voucher), 0.0)
		self.assertEqual(self.balance(self.accounts.due_19, invoice, voucher), 190.0)

	def test_after_undo_the_invoice_is_paid_again_with_its_transfer(self):
		for on in (0, 1):
			for amount in (1190.0, 595.0):
				with self.subTest(immutable=on, amount=amount):
					self.immutable(on)
					invoice = self.sale(1000.0)
					undone = self.pay(amount, invoice)["name"]
					self.assertTrue(self.undo(undone)["ok"])
					first = self.pay(595.0, invoice, days_ago=2)["name"]
					self.assertEqual(self.balance(self.accounts.not_due_19, invoice, undone, first), 95.0)
					self.assertEqual(self.balance(self.accounts.due_19, invoice, undone, first), 95.0)
					last = self.pay(595.0, invoice, days_ago=1)["name"]
					vouchers = (invoice, undone, first, last)
					self.assertEqual(self.balance(self.accounts.not_due_19, *vouchers), 0.0)
					self.assertEqual(self.balance(self.accounts.due_19, *vouchers), 190.0)
					self.assertEqual(frappe.db.get_value("Sales Invoice", invoice, "outstanding_amount"), 0)


class CashAccountingDraftTest(CashAccountingCase):
	def test_a_draft_of_a_full_and_a_part_payment_carries_the_transfer_of_the_preview(self):
		for amount, share in ((1190.0, 190.0), (595.0, 95.0)):
			with self.subTest(amount=amount):
				invoice = self.sale(1000.0)
				row = s.bank_row(
					self.site.giro, amount, description=f"RE {invoice}", iban=data.CUSTOMER_IBAN, days_ago=5
				)
				choice = {"invoices": [{"doctype": "Sales Invoice", "name": invoice}]}
				preview = self.preview(row, "pay_invoices", choice)
				answer = self.as_user(s.ACCOUNTANT, api.draft, row, "pay_invoices", json.dumps(choice))
				self.assertTrue(answer["ok"], answer)
				entry = frappe.get_doc("Payment Entry", answer["name"])
				self.assertEqual(entry.docstatus, 0)
				self.assertEqual(
					[
						(tax.account_head, tax.add_deduct_tax, tax.tax_amount, tax.description)
						for tax in entry.taxes
					],
					[
						(self.accounts.not_due_19, "Deduct", share, f"VAT transfer {invoice} 19 %"),
						(self.accounts.due_19, "Add", share, f"VAT transfer {invoice} 19 %"),
					],
				)
				self.assertIn(
					(self.accounts.not_due_19, f"{share:.2f}", "0.00"),
					[(line["account"], line["debit"], line["credit"]) for line in preview["lines"]],
				)


class CashAccountingLocksTest(CashAccountingCase):
	"""The three locks of a period hold for the transfer as for the payment: on the bank date when posting, on the
	date of the reversal when undoing."""

	def lock(self, kind: str):
		if kind == "accounts_frozen":
			frappe.db.set_value("Company", COMPANY, "accounts_frozen_till_date", s.day(5))
		elif kind == "books_closed":
			closing = frappe.new_doc("Period Closing Voucher")
			closing.update(
				{
					"company": COMPANY,
					"period_start_date": s.day(400),
					"period_end_date": s.day(8),
					"transaction_date": s.day(8),
					"docstatus": 1,
				}
			)
			closing.db_insert()
		else:
			frappe.get_doc(
				{
					"doctype": "Accounting Period",
					"period_name": "Bankbote closed",
					"company": COMPANY,
					"start_date": s.day(15),
					"end_date": s.day(5),
					"closed_documents": [{"document_type": "Payment Entry", "closed": 1}],
				}
			).insert()

	def test_each_lock_refuses_posting_and_undoing_the_payment_with_its_transfer(self):
		for kind in ("accounts_frozen", "books_closed", "accounting_period_closed"):
			with self.subTest(lock=kind):
				invoice = self.sale(1000.0, days_ago=20)
				row = s.bank_row(
					self.site.giro, 1190.0, description=f"RE {invoice}", iban=data.CUSTOMER_IBAN, days_ago=10
				)
				choice = {"invoices": [{"doctype": "Sales Invoice", "name": invoice}]}
				earlier = self.pay(1190.0, self.sale(1000.0, days_ago=20), days_ago=10)["name"]
				self.assertEqual(self.balance(self.accounts.due_19, earlier), 190.0)
				self.lock(kind)
				preview = self.preview(row, "pay_invoices", choice)
				period = next(check for check in preview["checks"] if check["code"] == "period")
				self.assertEqual((period["passed"], period["sentence"]["code"]), (False, kind))
				before = self.counts()
				self.assert_refused(self.post(row, "pay_invoices", choice), kind)
				self.assertEqual(self.counts(), before)
				reference = frappe.db.get_value("Payment Entry", earlier, "reference_no")
				answer = self.as_user(
					s.ACCOUNTANT, api.undo, reference, "Payment Entry", earlier, "cancel", "x"
				)
				self.assert_refused(answer, kind)
				self.assertEqual(frappe.db.get_value("Payment Entry", earlier, "docstatus"), 1)
				self.unlock(kind)

	def unlock(self, kind: str):
		if kind == "accounts_frozen":
			frappe.db.set_value("Company", COMPANY, "accounts_frozen_till_date", None)
		elif kind == "books_closed":
			frappe.db.delete("Period Closing Voucher", {"company": COMPANY})
		else:
			frappe.db.delete("Accounting Period", {"company": COMPANY})
		frappe.clear_cache()


class CashAccountingRefusalTest(CashAccountingCase):
	"""What the first version does not transfer is refused in the preview with its code and a sentence that says what
	to do, and post, post_many and draft book nothing: never a payment to a sales invoice without its transfer."""

	def row(self, amount: float, *invoices: str) -> tuple[str, dict]:
		row = s.bank_row(
			self.site.giro,
			amount,
			description="RE " + " ".join(invoices),
			iban=data.CUSTOMER_IBAN,
			days_ago=5,
		)
		return row, {"invoices": [{"doctype": "Sales Invoice", "name": invoice} for invoice in invoices]}

	def refused_everywhere(self, reason: str, amount: float, *invoices: str):
		row, choice = self.row(amount, *invoices)
		balances = [self.balance(self.accounts.not_due_19, invoice) for invoice in invoices]
		preview = self.preview(row, "pay_invoices", choice)
		self.assert_refused(preview, reason)
		self.assertTrue(preview["message"])
		values = {
			"bank_transaction": row,
			"kind": "pay_invoices",
			"choice": json.dumps(choice),
			"preview_digest": "shown",
			"row_version": self.detail(row)["row_version"],
		}
		self.assert_refused(self.as_user(s.ACCOUNTANT, api.post, **values), reason)
		many = self.as_user(s.ACCOUNTANT, api.post_many, json.dumps([values]))
		self.assertEqual([item["reason"] for item in many["results"]], [reason])
		self.assert_refused(
			self.as_user(s.ACCOUNTANT, api.draft, row, "pay_invoices", json.dumps(choice)), reason
		)
		self.assertEqual(frappe.db.count("Payment Entry", {"reference_no": row}), 0)
		self.assertEqual(self.unallocated(row), amount)
		self.assertEqual([self.balance(self.accounts.not_due_19, invoice) for invoice in invoices], balances)

	def taxed(self, account: str, rate: float, charge_type: str = "On Net Total", **row) -> str:
		return s.sales_invoice(
			1000.0,
			taxes=[
				{
					"charge_type": charge_type,
					"account_head": account,
					"rate": rate,
					"description": f"Umsatzsteuer {rate:g} %",
					**row,
				}
			],
		)

	def test_an_amount_left_with_the_customer(self):
		self.refused_everywhere("vat_transfer_unallocated", 1290.0, self.sale(1000.0))

	def test_tax_on_an_account_of_no_pair_or_on_a_due_account(self):
		self.refused_everywhere("vat_transfer_account_without_pair", 1190.0, self.taxed(self.site.tax, 19))
		self.refused_everywhere("vat_transfer_due_account", 1190.0, self.taxed(self.accounts.due_19, 19))

	def test_a_tax_row_not_on_the_net_total_or_at_another_rate(self):
		self.refused_everywhere(
			"vat_transfer_row_kind",
			1190.0,
			self.taxed(self.accounts.not_due_19, 0, "Actual", tax_amount=190),
		)
		self.refused_everywhere("vat_transfer_rate_differs", 1070.0, self.taxed(self.accounts.not_due_19, 7))

	def test_an_invoice_with_a_credit_note_against_it(self):
		"""Whether the credit note lowers the outstanding amount of the invoice or keeps its own."""
		for own, amount in ((0, 1071.0), (1, 1190.0)):
			with self.subTest(update_outstanding_for_self=own):
				invoice = self.sale(1000.0)
				s.sales_invoice(
					-100.0,
					return_against=invoice,
					update_outstanding_for_self=own,
					**s.taxes_of(self.accounts.template_19),
				)
				self.assertEqual(frappe.db.get_value("Sales Invoice", invoice, "outstanding_amount"), amount)
				self.refused_everywhere("vat_transfer_credit_note", amount, invoice)

	def test_a_part_payment_of_an_invoice_with_two_rates_or_with_a_part_not_taxed(self):
		mixed = self.mixed_sale()
		self.refused_everywhere("vat_transfer_several_rates_partial", 1000.0, mixed)
		frappe.get_doc(
			{
				"doctype": "Item Tax Template",
				"title": "Nicht fällig frei",
				"company": COMPANY,
				"taxes": [{"tax_type": self.accounts.not_due_19, "tax_rate": 0}],
			}
		).insert(ignore_permissions=True)
		frappe.get_doc(
			{
				"doctype": "Item",
				"item_code": "BANKBOTE-SERVICE-FREE",
				"item_name": "BANKBOTE-SERVICE-FREE",
				"item_group": "Bankbote Items",
				"stock_uom": "Nos",
				"is_stock_item": 0,
				"taxes": [{"item_tax_template": f"Nicht fällig frei - {s.ABBR}"}],
			}
		).insert(ignore_permissions=True)
		partly = s.sales_invoice(
			1500.0,
			items=[
				{"item_code": s.ITEM, "qty": 1, "rate": 1000.0},
				{"item_code": "BANKBOTE-SERVICE-FREE", "qty": 1, "rate": 500.0},
			],
			**s.taxes_of(self.accounts.template_19),
		)
		self.assertEqual(frappe.db.get_value("Sales Invoice", partly, "grand_total"), 1690.0)
		self.refused_everywhere("vat_transfer_partly_taxed", 595.0, partly)

	def test_an_earlier_payment_without_its_transfer(self):
		invoice = self.sale(1000.0)
		s.set_agreed_consideration()
		self.pay(595.0, invoice, days_ago=6)
		s.set_received_consideration()
		self.refused_everywhere("vat_transfer_earlier_without_transfer", 595.0, invoice)

	def test_a_part_payment_whose_tax_is_not_a_whole_number_of_cents_is_booked_with_its_share_rounded(self):
		"""100.00 of an invoice at 19 % contains 15.966... of tax: the payment is booked with 15.97, and the payments
		that follow take the share rounded and, the last one, the rest of the tax."""
		invoice = self.sale(1000.0)
		vouchers = []
		for amount, not_due, due in ((100.0, 174.03, 15.97), (500.0, 94.2, 95.8), (590.0, 0.0, 190.0)):
			vouchers.append(self.pay(amount, invoice, days_ago=5 - len(vouchers))["name"])
			with self.subTest(payment=len(vouchers)):
				self.assertEqual(self.balance(self.accounts.not_due_19, invoice, *vouchers), not_due)
				self.assertEqual(self.balance(self.accounts.due_19, invoice, *vouchers), due)
		self.assertEqual(frappe.db.get_value("Sales Invoice", invoice, "outstanding_amount"), 0.0)


class CashAccountingFurtherRefusalTest(CashAccountingCase):
	"""The further cases out of the first version: what ERPNext lets happen to an invoice and its payments beside the
	workbench is refused before a payment, never booked a second time or without its transfer."""

	row = CashAccountingRefusalTest.row
	refused_everywhere = CashAccountingRefusalTest.refused_everywhere

	def unreconcile(self, voucher: str, invoice: str):
		unreconcile = frappe.get_doc(
			{
				"doctype": "Unreconcile Payment",
				"company": COMPANY,
				"voucher_type": "Payment Entry",
				"voucher_no": voucher,
			}
		)
		unreconcile.add_references()
		unreconcile.allocations = [row for row in unreconcile.allocations if row.reference_name == invoice]
		unreconcile.save().submit()

	def advance_account(self) -> str:
		parent = frappe.db.get_value(
			"Account",
			{"company": COMPANY, "root_type": "Liability", "is_group": 1},
			"name",
			order_by="lft desc",
		)
		name = (
			frappe.get_doc(
				{
					"doctype": "Account",
					"account_name": "Bankbote Erhaltene Anzahlungen",
					"company": COMPANY,
					"parent_account": parent,
					"account_type": "Receivable",
				}
			)
			.insert(ignore_permissions=True)
			.name
		)
		frappe.db.set_value(
			"Company",
			COMPANY,
			{"book_advance_payments_in_separate_party_account": 1, "default_advance_received_account": name},
		)
		return name

	def test_a_payment_after_unreconcile_payment_of_a_payment_with_its_transfer(self):
		for separate in (False, True):
			with self.subTest(separate_advance_account=separate):
				if separate:
					self.advance_account()
				invoice = self.sale(1000.0)
				voucher = self.pay(595.0, invoice)["name"]
				self.unreconcile(voucher, invoice)
				self.assertEqual(frappe.db.get_value("Sales Invoice", invoice, "outstanding_amount"), 1190.0)
				self.refused_everywhere("vat_transfer_orphan_row", 1190.0, invoice)
				self.refused_everywhere("vat_transfer_orphan_row", 595.0, invoice)

	def test_a_row_of_transfer_that_names_another_invoice(self):
		invoice, other = self.sale(1000.0), self.sale(1000.0)
		self.manual_payment(invoice, 595.0, f"VAT transfer {other} 19 %")
		self.refused_everywhere("vat_transfer_unclear", 595.0, invoice)

	def test_an_open_draft_with_a_row_of_transfer_that_names_the_invoice(self):
		invoice = self.sale(1000.0)
		self.manual_payment(invoice, 595.0, f"VAT transfer {invoice} 19 %", submit=False)
		self.refused_everywhere("vat_transfer_open_draft", 1190.0, invoice)

	def test_a_submitted_row_of_transfer_that_names_the_invoice_without_settling_it(self):
		invoice, other = self.sale(1000.0), self.sale(1000.0)
		self.manual_payment(other, 595.0, f"VAT transfer {invoice} 19 %")
		self.refused_everywhere("vat_transfer_orphan_row", 1190.0, invoice)

	def test_an_opening_invoice(self):
		temporary = frappe.db.get_value("Account", {"company": COMPANY, "account_type": "Temporary"})
		invoice = s.sales_invoice(
			1000.0,
			is_opening="Yes",
			items=[{"item_code": s.ITEM_NOT_DUE_19, "qty": 1, "rate": 1000.0, "income_account": temporary}],
			**s.taxes_of(self.accounts.template_19),
		)
		self.refused_everywhere("vat_transfer_opening", 1190.0, invoice)

	def test_an_invoice_with_a_rounding_adjustment_or_a_write_off(self):
		frappe.db.set_value("Currency", "EUR", "smallest_currency_fraction_value", 1)
		frappe.clear_cache(doctype="Currency")
		try:
			rounded = self.sale(1000.4, disable_rounded_total=0)
		finally:
			frappe.db.set_value("Currency", "EUR", "smallest_currency_fraction_value", 0.01)
			frappe.clear_cache(doctype="Currency")
		self.assertNotEqual(frappe.db.get_value("Sales Invoice", rounded, "rounding_adjustment"), 0)
		self.refused_everywhere(
			"vat_transfer_rounding_adjustment",
			frappe.db.get_value("Sales Invoice", rounded, "outstanding_amount"),
			rounded,
		)
		written_off = self.sale(
			1000.0,
			write_off_amount=10.0,
			write_off_account=self.site.fee,
			write_off_cost_center=self.site.cost_center,
		)
		self.refused_everywhere("vat_transfer_write_off", 1180.0, written_off)

	def test_an_earlier_payment_with_a_deduction(self):
		"""An earlier Payment Entry booked by hand that settles part of the invoice with a deduction received less than
		it settled; the share of tax it transferred cannot be told from what it settled, so the rest is not paid in
		the workbench."""
		for share in (95.0, 93.1):
			with self.subTest(share=share):
				invoice = self.sale(1000.0)
				self.manual_payment(
					invoice, 595.0, f"VAT transfer {invoice} 19 %", share=share, deduction=11.9
				)
				self.refused_everywhere("vat_transfer_earlier_deductions", 595.0, invoice)

	def test_an_earlier_payment_booked_by_hand_with_its_share_a_cent_off(self):
		"""The person books a part payment of 500.00 by hand with 79.82 of tax, not its share rounded to the cent,
		79.83; a further payment of the invoice is refused with a sentence that names that transfer and sends this
		payment to the Bank Reconciliation Tool as well."""
		invoice = self.sale(1000.0)
		voucher = self.manual_payment(invoice, 500.0, f"VAT transfer {invoice} 19 %", share=79.82)
		self.refused_everywhere("vat_transfer_earlier_not_exact", 690.0, invoice)
		row, choice = self.row(690.0, invoice)
		message = self.preview(row, "pay_invoices", choice)["message"]
		for word in (voucher, invoice, "79.82", "500.00", "Bank Reconciliation Tool"):
			self.assertIn(word, message)
		self.assertNotIn("does not carry", message)

	def test_an_earlier_payment_booked_by_hand_with_its_share_rounded_counts(self):
		"""A part payment of 500.00 booked by hand with its share rounded to the cent, 79.83, is an earlier payment
		like one of the workbench: the payment of the rest is booked with the rest of the tax, 110.17."""
		invoice = self.sale(1000.0)
		voucher = self.manual_payment(invoice, 500.0, f"VAT transfer {invoice} 19 %")
		booked = self.pay(690.0, invoice, days_ago=4)["name"]
		self.assertEqual(self.balance(self.accounts.not_due_19, invoice, voucher, booked), 0.0)
		self.assertEqual(self.balance(self.accounts.due_19, invoice, voucher, booked), 190.0)
		self.assertEqual(
			frappe.db.get_value(
				"Advance Taxes and Charges", {"parent": booked, "add_deduct_tax": "Add"}, "tax_amount"
			),
			110.17,
		)

	def test_an_invoice_in_another_currency_on_a_party_account_in_the_company_currency(self):
		"""ERPNext books such an invoice when the Accounts Settings allow invoices in several currencies against one
		party account; its outstanding amount is in euro, so the payment passes the currency checks, but which
		exchange rate fixes the tax due on receipt is not settled."""
		invoice = self.foreign_sale()
		self.assertEqual(frappe.db.get_value("Sales Invoice", invoice, "outstanding_amount"), 1071.0)
		self.refused_everywhere("vat_transfer_foreign_currency", 1071.0, invoice)
		row, choice = self.row(1071.0, invoice)
		message = self.preview(row, "pay_invoices", choice)["message"]
		for word in (invoice, "USD", "EUR", "Bank Reconciliation Tool"):
			self.assertIn(word, message)

	def test_an_invoice_settled_by_a_journal_entry(self):
		invoice = self.sale(1000.0)
		entry = frappe.get_doc(
			{
				"doctype": "Journal Entry",
				"company": COMPANY,
				"posting_date": s.day(6),
				"accounts": [
					{"account": self.site.giro_ledger, "debit_in_account_currency": 100.0},
					{
						"account": self.site.receivable,
						"party_type": "Customer",
						"party": s.CUSTOMER,
						"credit_in_account_currency": 100.0,
						"reference_type": "Sales Invoice",
						"reference_name": invoice,
					},
				],
			}
		)
		entry.insert(ignore_permissions=True)
		entry.submit()
		self.refused_everywhere("vat_transfer_earlier_settlement", 1090.0, invoice)


class CashAccountingAssignCase(CashAccountingCase):
	"""A voucher booked beside the workbench that settles a sales invoice with tax not yet due is assigned only when it
	carries the transfer of its share of tax, as the workbench would book it."""

	def vat_check(self, row: str, doctype: str, voucher: str) -> dict | None:
		preview = self.preview(row, "assign_voucher", {"doctype": doctype, "name": voucher})
		return next((check for check in preview["checks"] if check["code"] == "vat_transfer"), None)

	def deposit(self, amount: float) -> str:
		return s.bank_row(self.site.giro, amount, iban=data.CUSTOMER_IBAN, days_ago=5)

	def assert_assigned(self, row: str, doctype: str, voucher: str, assigned: bool):
		answer = self.post(row, "assign_voucher", {"doctype": doctype, "name": voucher})
		self.assertEqual(answer["ok"], assigned, answer)
		self.assertEqual(
			bool(
				frappe.db.exists(
					"Bank Transaction Payments",
					{"parent": row, "payment_document": doctype, "payment_entry": voucher},
				)
			),
			assigned,
		)
		return answer

	def test_a_voucher_on_an_invoice_with_nothing_to_transfer_is_assigned_without_the_check(self):
		invoice = s.sales_invoice(1000.0)
		voucher = self.manual_payment(invoice, 1000.0)
		row = self.deposit(1000.0)
		self.assertIsNone(self.vat_check(row, "Payment Entry", voucher))
		self.assert_assigned(row, "Payment Entry", voucher, True)


class CashAccountingAssignTest(CashAccountingAssignCase):
	def test_a_payment_entry_with_its_transfer_is_assigned(self):
		"""Among them a part payment of 100.00 whose share of tax, 15.966..., is booked rounded to the cent, 15.97."""
		for amount in (595.0, 1190.0, 100.0):
			with self.subTest(amount=amount):
				invoice = self.sale(1000.0)
				voucher = self.manual_payment(invoice, amount, f"VAT transfer {invoice} 19 %")
				row = self.deposit(amount)
				check = self.vat_check(row, "Payment Entry", voucher)
				self.assertEqual((check["passed"], check["sentence"]["code"]), (True, "vat_transfer_carried"))
				self.assert_assigned(row, "Payment Entry", voucher, True)
				self.assert_cleared(voucher, amount, s.day(5))

	def test_a_part_payment_booked_by_hand_is_assigned_after_the_workbench_settled_the_invoice(self):
		"""Two part payments of 100.00 booked by hand with 15.97 each, then the workbench books the rest of 990.00 with
		the rest of the tax, 158.06; the share of the 200.00 together rounded would be 31.93. A part payment booked by
		hand is then assigned to its bank row: the payment of the workbench counts with the rest it took."""
		invoice = self.sale(1000.0)
		first = self.manual_payment(invoice, 100.0, f"VAT transfer {invoice} 19 %")
		self.manual_payment(invoice, 100.0, f"VAT transfer {invoice} 19 %")
		settled = self.pay(990.0, invoice, days_ago=4)["name"]
		self.assertEqual(
			frappe.db.get_value(
				"Advance Taxes and Charges", {"parent": settled, "add_deduct_tax": "Add"}, "tax_amount"
			),
			158.06,
		)
		row = self.deposit(100.0)
		check = self.vat_check(row, "Payment Entry", first)
		self.assertEqual((check["passed"], check["sentence"]["code"]), (True, "vat_transfer_carried"))
		self.assert_assigned(row, "Payment Entry", first, True)

	def test_a_payment_entry_with_its_transfer_dated_off_the_bank_date_is_not_assigned(self):
		"""The tax becomes due in the period in which the payment is received (§ 13 (1) no. 1 (b) UStG), and the
		workbench books the transfer on the bank date: a voucher with the right amounts on another day, such as a draft
		of the workbench whose Posting Date was changed before it was submitted, moves the tax into another period."""
		for days_ago in (4, 6):
			with self.subTest(days_ago=days_ago):
				invoice = self.sale(1000.0)
				voucher = self.manual_payment(
					invoice, 1190.0, f"VAT transfer {invoice} 19 %", days_ago=days_ago
				)
				row = self.deposit(1190.0)
				check = self.vat_check(row, "Payment Entry", voucher)
				self.assertEqual(
					(check["passed"], check["sentence"]["code"]), (False, "vat_transfer_date_differs")
				)
				self.assertEqual(
					check["sentence"]["params"],
					{
						"voucher": voucher,
						"posting_date": s.day(days_ago).isoformat(),
						"bank_date": s.day(5).isoformat(),
					},
				)
				answer = self.assert_assigned(row, "Payment Entry", voucher, False)
				self.assertEqual(answer["reason"], "vat_transfer_date_differs")
				self.assertEqual(self.unallocated(row), 1190.0)

	def test_a_payment_entry_whose_counter_lines_stand_apart_is_not_assigned_to_any_row(self):
		frappe.db.set_single_value("Accounts Settings", "merge_similar_account_heads", 0)
		invoice = self.sale(1000.0)
		voucher = self.manual_payment(invoice, 1190.0, f"VAT transfer {invoice} 19 %")
		frappe.db.set_single_value("Accounts Settings", "merge_similar_account_heads", 1)
		for amount in (1190.0, 380.0):
			with self.subTest(amount=amount):
				row = self.deposit(amount)
				check = self.vat_check(row, "Payment Entry", voucher)
				self.assertEqual(
					(check["passed"], check["sentence"]["code"]), (False, "vat_transfer_unmerged")
				)
				self.assertEqual(
					check["sentence"]["params"], {"voucher": voucher, "account": self.site.giro_ledger}
				)
				answer = self.assert_assigned(row, "Payment Entry", voucher, False)
				self.assertEqual(answer["reason"], "vat_transfer_unmerged")
				self.assertEqual(self.unallocated(row), amount)

	def test_a_payment_entry_without_its_transfer_or_with_another_share_is_not_assigned(self):
		"""Among them a part payment of 100.00 with 15.96 of tax, a cent off its share rounded, 15.97."""
		for description, share, amount in (
			("", None, 595.0),
			("VAT transfer {invoice} 19 %", 90.0, 595.0),
			("VAT transfer {invoice} 19 %", 15.96, 100.0),
		):
			with self.subTest(share=share):
				invoice = self.sale(1000.0)
				voucher = self.manual_payment(
					invoice, amount, description.format(invoice=invoice), share=share
				)
				row = self.deposit(amount)
				check = self.vat_check(row, "Payment Entry", voucher)
				self.assertEqual(
					(check["passed"], check["sentence"]["code"]), (False, "vat_transfer_missing")
				)
				self.assertEqual(check["sentence"]["params"], {"voucher": voucher, "invoice": invoice})
				answer = self.assert_assigned(row, "Payment Entry", voucher, False)
				self.assertEqual(answer["reason"], "vat_transfer_missing")

	def test_a_draft_of_the_workbench_changed_and_submitted_by_hand_is_not_assigned(self):
		invoice = self.sale(1000.0)
		first = s.bank_row(
			self.site.giro, 595.0, description=f"RE {invoice}", iban=data.CUSTOMER_IBAN, days_ago=5
		)
		choice = {"invoices": [{"doctype": "Sales Invoice", "name": invoice}]}
		drafted = self.as_user(s.ACCOUNTANT, api.draft, first, "pay_invoices", json.dumps(choice))
		entry = frappe.get_doc("Payment Entry", drafted["name"])
		entry.paid_amount = entry.received_amount = 1190.0
		entry.references[0].allocated_amount = 1190.0
		entry.save()
		entry.submit()
		row = self.deposit(1190.0)
		check = self.vat_check(row, "Payment Entry", entry.name)
		self.assertEqual((check["passed"], check["sentence"]["code"]), (False, "vat_transfer_missing"))
		self.assert_assigned(row, "Payment Entry", entry.name, False)

	def test_a_voucher_for_a_case_the_workbench_books_no_transfer_for_is_not_assigned_and_says_so(self):
		"""A part payment of an invoice at 19 % and 7 % is a case the rule refuses (how it splits over the rates is not
		settled): a voucher booked by hand for it, a Payment Entry with rows of its share at 19 % or a Journal Entry,
		is not assigned, and the sentence does not send the person back to the workbench."""
		for doctype in ("Payment Entry", "Journal Entry"):
			with self.subTest(doctype=doctype):
				invoice = self.mixed_sale()
				if doctype == "Payment Entry":
					voucher = self.manual_payment(invoice, 100.0, f"VAT transfer {invoice} 19 %", share=15.97)
				else:
					voucher = self.manual_journal_entry(invoice, 100.0)
				row = self.deposit(100.0)
				check = self.vat_check(row, doctype, voucher)
				self.assertEqual(
					(check["passed"], check["sentence"]["code"]), (False, "vat_transfer_refused")
				)
				self.assertEqual(check["sentence"]["params"], {"voucher": voucher, "invoice": invoice})
				answer = self.assert_assigned(row, doctype, voucher, False)
				self.assertEqual(answer["reason"], "vat_transfer_refused")
				self.assertIn("Bank Reconciliation Tool", answer["message"])

	def test_a_payment_entry_with_a_deduction_is_not_assigned_and_says_so(self):
		"""A Payment Entry booked by hand that settles the invoice in full with an early payment discount as its
		deduction receives less than it settles. The workbench books no such payment for a company taxed on payments
		received (the discount is refused, the amount less it is a part payment), so the voucher is not assigned even
		with the transfer of the whole tax, nor with the share of what it receives."""
		for share in (190.0, 186.2):
			with self.subTest(share=share):
				invoice = self.sale(1000.0)
				voucher = self.manual_payment(
					invoice, 1190.0, f"VAT transfer {invoice} 19 %", share=share, deduction=23.8
				)
				self.assertEqual(frappe.db.get_value("Payment Entry", voucher, "paid_amount"), 1166.2)
				self.assertEqual(frappe.db.get_value("Sales Invoice", invoice, "outstanding_amount"), 0.0)
				row = self.deposit(1166.2)
				check = self.vat_check(row, "Payment Entry", voucher)
				self.assertEqual(
					(check["passed"], check["sentence"]["code"]), (False, "vat_transfer_refused")
				)
				self.assertEqual(check["sentence"]["params"], {"voucher": voucher, "invoice": invoice})
				answer = self.assert_assigned(row, "Payment Entry", voucher, False)
				self.assertEqual(answer["reason"], "vat_transfer_refused")
				self.assertEqual(self.unallocated(row), 1166.2)

	def test_a_payment_entry_of_an_invoice_in_another_currency_is_not_assigned_and_says_so(self):
		"""A Payment Entry booked by hand that pays an invoice in another currency on a receivable account in euro,
		with the transfer of its tax in euro on the bank date, is not assigned: the workbench books no such payment
		for a company taxed on payments received, since which exchange rate fixes the tax due is not settled."""
		invoice = self.foreign_sale()
		voucher = self.manual_payment(invoice, 1071.0, f"VAT transfer {invoice} 19 %", share=171.0)
		self.assertEqual(frappe.db.get_value("Sales Invoice", invoice, "outstanding_amount"), 0.0)
		row = self.deposit(1071.0)
		check = self.vat_check(row, "Payment Entry", voucher)
		self.assertEqual((check["passed"], check["sentence"]["code"]), (False, "vat_transfer_refused"))
		self.assertEqual(check["sentence"]["params"], {"voucher": voucher, "invoice": invoice})
		answer = self.assert_assigned(row, "Payment Entry", voucher, False)
		self.assertEqual(answer["reason"], "vat_transfer_refused")
		self.assertEqual(self.unallocated(row), 1071.0)

	def manual_journal_entry(self, invoice: str, amount: float) -> str:
		"""A Journal Entry booked by hand on the bank day of a row five days ago that pays ``amount`` of the
		invoice."""
		entry = frappe.get_doc(
			{
				"doctype": "Journal Entry",
				"company": COMPANY,
				"posting_date": s.day(5),
				"cheque_no": f"BKB-HAND-JE-{invoice}",
				"cheque_date": s.day(5),
				"accounts": [
					{"account": self.site.giro_ledger, "debit_in_account_currency": amount},
					{
						"account": self.site.receivable,
						"party_type": "Customer",
						"party": s.CUSTOMER,
						"credit_in_account_currency": amount,
						"reference_type": "Sales Invoice",
						"reference_name": invoice,
					},
				],
			}
		).insert(ignore_permissions=True)
		entry.submit()
		return entry.name

	def test_a_journal_entry_on_the_invoice_is_not_assigned(self):
		invoice = self.sale(1000.0)
		entry = frappe.get_doc(
			{
				"doctype": "Journal Entry",
				"company": COMPANY,
				"posting_date": s.day(5),
				"cheque_no": "BKB-HAND-JE",
				"cheque_date": s.day(5),
				"accounts": [
					{"account": self.site.giro_ledger, "debit_in_account_currency": 1190.0},
					{
						"account": self.site.receivable,
						"party_type": "Customer",
						"party": s.CUSTOMER,
						"credit_in_account_currency": 1190.0,
						"reference_type": "Sales Invoice",
						"reference_name": invoice,
					},
				],
			}
		).insert(ignore_permissions=True)
		entry.submit()
		row = self.deposit(1190.0)
		check = self.vat_check(row, "Journal Entry", entry.name)
		self.assertEqual((check["passed"], check["sentence"]["code"]), (False, "vat_transfer_missing"))
		self.assert_assigned(row, "Journal Entry", entry.name, False)

	def advance(self, amount: float, *references: tuple[str, str, float], **values) -> str:
		"""A Payment Entry booked by hand on the bank day of a row five days ago, of the customer unless ``values`` say
		otherwise, that allocates to the references what they name and leaves the rest with the party."""
		entry = frappe.get_doc(
			"Payment Entry", s.payment(self.site, amount, days_ago=5, submit=False, **values)
		)
		for doctype, name, allocated in references:
			entry.append(
				"references",
				{"reference_doctype": doctype, "reference_name": name, "allocated_amount": allocated},
			)
		entry.save(ignore_permissions=True)
		entry.submit()
		return entry.name

	def sales_order(self, amount: float) -> str:
		order = frappe.get_doc(
			{
				"doctype": "Sales Order",
				"company": COMPANY,
				"customer": s.CUSTOMER,
				"transaction_date": s.day(20),
				"delivery_date": s.day(0),
				"currency": s.CURRENCY,
				"selling_price_list": "Bankbote Selling",
				"items": [{"item_code": s.ITEM_NOT_DUE_19, "qty": 1, "rate": amount}],
			}
		).insert(ignore_permissions=True)
		order.submit()
		return order.name

	def journal_entry(self, amount: float, *lines: dict) -> str:
		"""A Journal Entry booked by hand on the bank day of a row five days ago that moves ``amount`` on the bank,
		received when positive, against the lines."""
		side = "debit_in_account_currency" if amount > 0 else "credit_in_account_currency"
		entry = frappe.get_doc(
			{
				"doctype": "Journal Entry",
				"company": COMPANY,
				"posting_date": s.day(5),
				"cheque_no": "BKB-HAND-JE",
				"cheque_date": s.day(5),
				"accounts": [{"account": self.site.giro_ledger, side: abs(amount)}, *lines],
			}
		).insert(ignore_permissions=True)
		entry.submit()
		return entry.name

	def customer_line(self, **values) -> dict:
		return {"account": self.site.receivable, "party_type": "Customer", "party": s.CUSTOMER} | values

	def assert_not_assigned(self, row: str, doctype: str, voucher: str, code: str, **params):
		"""The check fails with the code, posting refuses the voucher with it and says where it is reconciled."""
		check = self.vat_check(row, doctype, voucher)
		self.assertIsNotNone(check, "the voucher passes without the check")
		self.assertEqual((check["passed"], check["sentence"]["code"]), (False, code))
		self.assertEqual(check["sentence"]["params"], {"voucher": voucher} | params)
		answer = self.assert_assigned(row, doctype, voucher, False)
		self.assertEqual(answer["reason"], code)
		self.assertIn("Bank Reconciliation Tool", answer["message"])

	def test_a_payment_of_a_customer_without_an_invoice_is_not_assigned_and_says_so(self):
		"""An advance, allocated to nothing or to a sales order, contains tax nobody can compute yet: refused as the
		interface refuses it, also for a company without VAT transfer accounts."""
		for case, references in (
			("unallocated", ()),
			("sales order", (("Sales Order", self.sales_order(1000.0), 595.0),)),
		):
			with self.subTest(case=case):
				voucher = self.advance(595.0, *references)
				self.assert_not_assigned(
					self.deposit(595.0), "Payment Entry", voucher, "vat_transfer_no_invoice"
				)
		s.set_cash_accounting_without_pairs()
		voucher = self.advance(595.0)
		self.assert_not_assigned(self.deposit(595.0), "Payment Entry", voucher, "vat_transfer_no_invoice")

	def test_a_payment_that_settles_an_invoice_with_only_part_of_its_amount_is_not_assigned_and_says_so(self):
		for case, more in (("unallocated", False), ("sales order", True)):
			with self.subTest(case=case):
				invoice = self.sale(1000.0)
				references = [("Sales Invoice", invoice, 1190.0)]
				references += [("Sales Order", self.sales_order(1000.0), 110.0)] if more else []
				voucher = self.advance(1300.0, *references)
				self.assert_not_assigned(
					self.deposit(1300.0),
					"Payment Entry",
					voucher,
					"vat_transfer_unallocated",
					invoice=invoice,
				)

	def test_a_journal_entry_with_a_customer_and_no_invoice_is_not_assigned_and_says_so(self):
		"""Also one that settles an invoice without tax with a part of its amount and leaves the rest with the
		customer."""
		export = s.sales_invoice(500.0)
		of_export = self.customer_line(
			credit_in_account_currency=500.0, reference_type="Sales Invoice", reference_name=export
		)
		for case, amount, lines in (
			("nothing settled", 595.0, [self.customer_line(credit_in_account_currency=595.0)]),
			(
				"a rest beside an export",
				600.0,
				[of_export, self.customer_line(credit_in_account_currency=100.0)],
			),
		):
			with self.subTest(case=case):
				voucher = self.journal_entry(amount, *lines)
				self.assert_not_assigned(
					self.deposit(amount),
					"Journal Entry",
					voucher,
					"vat_transfer_journal_customer",
					account=self.site.receivable,
				)

	def test_a_voucher_without_an_invoice_that_is_no_payment_of_a_customer_is_assigned_without_the_check(
		self,
	):
		"""A payment to a supplier, a payout to a customer and a Journal Entry without a customer pass as before, and so
		does a payment of an invoice without tax that leaves a rest, which the workbench books as well."""
		export = s.sales_invoice(500.0)
		payout = self.customer_line(debit_in_account_currency=80.0)
		income = {
			"account": self.site.rent,
			"credit_in_account_currency": 70.0,
			"cost_center": self.site.cost_center,
		}
		for case, amount, doctype, voucher in (
			("supplier", -90.0, "Payment Entry", self.advance(90.0, payment_type="Pay")),
			("payout", -80.0, "Journal Entry", self.journal_entry(-80.0, payout)),
			("no party", 70.0, "Journal Entry", self.journal_entry(70.0, income)),
			("export", 600.0, "Payment Entry", self.advance(600.0, ("Sales Invoice", export, 500.0))),
		):
			with self.subTest(case=case):
				row = s.bank_row(self.site.giro, amount, days_ago=5)
				self.assertIsNone(self.vat_check(row, doctype, voucher))
				self.assert_assigned(row, doctype, voucher, True)

	def test_a_payment_of_a_customer_without_an_invoice_is_assigned_as_before_on_another_taxation(self):
		"""On agreed consideration, and on a day whose taxation is not known, where only tax on an account of the pairs
		refuses a voucher."""
		for case, record in (
			("agreed", s.set_agreed_consideration),
			("unknown", lambda: regime.record_regime(COMPANY, (regime.RECEIVED, s.day(4), None))),
		):
			with self.subTest(case=case):
				record()
				line = self.customer_line(credit_in_account_currency=595.0)
				for doctype, voucher in (
					("Payment Entry", self.advance(595.0)),
					("Journal Entry", self.journal_entry(595.0, line)),
				):
					row = self.deposit(595.0)
					self.assertIsNone(self.vat_check(row, doctype, voucher))
					self.assert_assigned(row, doctype, voucher, True)


class CashAccountingAssignWithoutPairsTest(CashAccountingAssignCase):
	"""A company marked as taxed on payments received without VAT transfer accounts: a voucher on an invoice with tax
	to transfer fails the check with the reason, one on a tax-free invoice is assigned as before."""

	def setUp(self):
		super().setUp()
		s.set_cash_accounting_without_pairs()

	def test_a_payment_entry_on_an_invoice_with_tax_to_transfer_is_not_assigned(self):
		invoice = self.sale(1000.0)
		voucher = self.manual_payment(invoice, 595.0)
		row = self.deposit(595.0)
		check = self.vat_check(row, "Payment Entry", voucher)
		self.assertEqual((check["passed"], check["sentence"]["code"]), (False, "vat_transfer_no_pairs"))
		self.assertEqual(check["sentence"]["params"], {"voucher": voucher, "invoice": invoice})
		self.assertEqual(
			self.assert_assigned(row, "Payment Entry", voucher, False)["reason"], "vat_transfer_no_pairs"
		)


class CashAccountingOtherKindsTest(CashAccountingCase):
	"""With cash accounting and its VAT transfer accounts, what is not a payment of output tax books as before: § 20
	UStG changes only how the tax on the company's own sales is computed, and input tax follows its own rules (UStAE
	15.2 Abs. 2 Satz 2 und 3)."""

	def test_purchases_fees_counter_accounts_and_transfer_legs_are_shown_and_booked_as_without(self):
		self.assert_shown_and_booked_as_without(lambda: s.set_cash_accounting(self.accounts.pairs()))


class CashAccountingMonthTest(CashAccountingCase):
	"""A synthetic month and the days before it: sales invoices at 19 % and 7 % paid in full, in part and across two
	periods through the workbench, one payment undone. Afterwards each account not yet due holds to the cent the tax
	the open invoices contain, and the credits of each due account in a period are the transfers with a bank date
	in it: the check Steuerbote reads from these bookings."""

	def credits(self, account: str, first: int, last: int) -> float:
		"""The credits on the account of the vouchers that stand, from ``first`` to ``last`` days ago."""
		entries = frappe.get_all(
			"GL Entry",
			filters={
				"account": account,
				"is_cancelled": 0,
				"posting_date": ["between", [s.day(first), s.day(last)]],
			},
			fields=["credit"],
		)
		return round(sum(entry.credit for entry in entries), 2)

	def transferred(self, account: str, first: int, last: int) -> float:
		"""What the submitted Payment Entries with a bank date in the period add to the due account."""
		rows = frappe.get_all(
			"Advance Taxes and Charges",
			filters={"account_head": account, "add_deduct_tax": "Add", "parenttype": "Payment Entry"},
			fields=["parent", "tax_amount"],
		)
		total = 0.0
		for row in rows:
			docstatus, posted = frappe.db.get_value(
				"Payment Entry", row.parent, ["docstatus", "posting_date"]
			)
			if docstatus == 1 and s.day(first) <= posted <= s.day(last):
				total += row.tax_amount
		return round(total, 2)

	def test_the_accounts_not_yet_due_hold_the_tax_of_the_open_invoices_and_the_due_ones_the_transfers(self):
		# The previous month and the current one are the two periods: the last days of the one, today in the other.
		today = s.day(0)
		last_of_previous = today.replace(day=1) - timedelta(days=1)
		first = (today - last_of_previous.replace(day=1)).days
		split = (today - last_of_previous).days
		sold = {"days_ago": split + 20}
		full = self.sale(1000.0, **sold)
		in_two = self.sale(500.0, self.accounts.template_7, **sold)
		half = self.sale(2000.0, **sold)
		unpaid = self.sale(100.0, self.accounts.template_7, **sold)
		undone = self.sale(300.0, **sold)
		mixed = self.mixed_sale(days_ago=0)
		self.pay(1190.0, full, days_ago=split + 2)
		self.pay(214.0, in_two, days_ago=split + 1)
		voucher = self.pay(357.0, undone, days_ago=split)["name"]
		self.pay(321.0, in_two, days_ago=0)
		self.pay(1190.0, half, days_ago=0)
		self.pay(1725.0, mixed, days_ago=0)
		row = frappe.db.get_value("Payment Entry", voucher, "reference_no")
		answer = self.as_user(
			s.ACCOUNTANT, api.undo, row, "Payment Entry", voucher, "cancel", "Wrong invoice"
		)
		self.assertTrue(answer["ok"], answer)
		open_tax = {self.accounts.not_due_19: 0.0, self.accounts.not_due_7: 0.0}
		for invoice, account, rate in (
			(full, self.accounts.not_due_19, 19),
			(in_two, self.accounts.not_due_7, 7),
			(half, self.accounts.not_due_19, 19),
			(unpaid, self.accounts.not_due_7, 7),
			(undone, self.accounts.not_due_19, 19),
		):
			outstanding = frappe.db.get_value("Sales Invoice", invoice, "outstanding_amount")
			open_tax[account] += round(outstanding * rate / (100 + rate), 2)
		self.assertEqual(frappe.db.get_value("Sales Invoice", mixed, "outstanding_amount"), 0)
		self.assertEqual(open_tax, {self.accounts.not_due_19: 247.0, self.accounts.not_due_7: 7.0})
		for account, tax in open_tax.items():
			with self.subTest(account=account):
				entries = frappe.get_all(
					"GL Entry", filters={"account": account, "is_cancelled": 0}, fields=["debit", "credit"]
				)
				self.assertEqual(round(sum(entry.credit - entry.debit for entry in entries), 2), tax)
		for due, periods in (
			(self.accounts.due_19, ((first, split, 190.0), (split - 1, 0, 380.0))),
			(self.accounts.due_7, ((first, split, 14.0), (split - 1, 0, 56.0))),
		):
			for since, until, credited in periods:
				with self.subTest(account=due, since=str(s.day(since))):
					self.assertEqual(self.credits(due, since, until), credited)
					self.assertEqual(self.transferred(due, since, until), credited)


# The tests of the functions cash accounting leaves unchanged, again for a company with cash accounting and its VAT
# transfer accounts, so that no change for such a company passes unnoticed.


class KindsWithCashAccountingTest(s.WithCashAccounting, KindsTest):
	def test_an_existing_voucher_is_assigned_and_cleared(self):
		"""The voucher of the test is an advance of a customer, which is not assigned for this company; one that carries
		its transfer is (CashAccountingAssignTest)."""
		payment = s.payment(self.site, 300.0, reference_no="ABC-1")
		name = s.bank_row(self.site.giro, 300.0, reference="ABC-1")
		answer = self.post(name, "assign_voucher", {"doctype": "Payment Entry", "name": payment})
		self.assert_refused(answer, "vat_transfer_no_invoice")
		self.assertIsNone(frappe.db.get_value("Payment Entry", payment, "clearance_date"))


class RefusalWithCashAccountingTest(s.WithCashAccounting, RefusalTest):
	pass


class PermissionWithCashAccountingTest(s.WithCashAccounting, PermissionTest):
	pass


class ManyWithCashAccountingTest(s.WithCashAccounting, ManyTest):
	pass


class UndoWithCashAccountingTest(s.WithCashAccounting, UndoTest):
	pass


class VouchersOfTheRowWithCashAccountingTest(s.WithCashAccounting, VouchersOfTheRowTest):
	pass


class DraftHoldDuplicateWithCashAccountingTest(s.WithCashAccounting, DraftHoldDuplicateTest):
	pass


class DuplicateOptionsWithCashAccountingTest(s.WithCashAccounting, DuplicateOptionsTest):
	pass


class AfterAWriteWithCashAccountingTest(s.WithCashAccounting, AfterAWriteTest):
	pass
