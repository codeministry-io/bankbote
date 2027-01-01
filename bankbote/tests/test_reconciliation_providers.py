"""The provider of rule proposals in a site: found through the hook, used only for interface 1, its answers checked,
its failures turned into manual operation with a notice, and record_manual standing or falling with the booking of
the caller. The provider is the fake of reconciliation_fake_provider, registered under the hook for each test."""

import json

import frappe
from frappe import _
from frappe.tests import IntegrationTestCase

from bankbote.reconciliation import api, provider_api, providers, reading
from bankbote.reconciliation import provider_contract as contract
from bankbote.tests import helpers
from bankbote.tests import reconciliation_data as data
from bankbote.tests import reconciliation_fake_provider as fake
from bankbote.tests import reconciliation_site as s
from bankbote.tests import tax_regime_rows as regime
from bankbote.tests.reconciliation_site import COMPANY
from bankbote.tests.test_reconciliation_posting import CashAccountingCase

ROW = "ACC-BTN-2026-00001"
OTHER = "ACC-BTN-2026-00002"
DIGEST = "b" * 64
STATUS = "/api/method/bankbote.reconciliation.provider_api.status"
CONFIRM = "/api/method/bankbote.reconciliation.provider_api.confirm"


def candidate(rank: int, doctype: str, name: str) -> dict:
	return {
		"rank": rank,
		"unique": True,
		"kind": "invoice",
		"doctype": doctype,
		"name": name,
		"date": "2026-11-02",
		"amount": "950.00",
		"party_type": "Customer",
		"party": "10001",
		"party_name": "Example Lettings",
		"reasons": [
			{
				"code": "amount_equals_outstanding",
				"template": "The amount equals the outstanding amount of {amount}.",
				"params": {"amount": "950.00"},
			}
		],
	}


SHOWN = {
	"candidates": [candidate(1, "Sales Invoice", "SINV-1"), candidate(2, "Sales Invoice", "SINV-2")],
	"chosen": [{"doctype": "Sales Invoice", "name": "SINV-2"}],
	"preview_digest": DIGEST,
}
RESULT = {"doctype": "Payment Entry", "name": "PE-1"}
REASON = "The payment belongs to another invoice."


def notes() -> int:
	return frappe.db.count("ToDo", {"description": ["like", f"{fake.NOTE}%"]})


def bookings() -> int:
	return frappe.db.count("ToDo", {"description": "The booking of the test"})


def book() -> None:
	frappe.get_doc({"doctype": "ToDo", "description": "The booking of the test"}).insert(
		ignore_permissions=True
	)


class ProviderTestCase(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		helpers.make_data()

	def setUp(self):
		super().setUp()
		for provider in (fake.PROVIDER, fake.SECOND, fake.UNDOING):
			provider.reset()
		frappe.set_user(helpers.READER)
		frappe.local.message_log = []

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()
		super().tearDown()

	def hook(self, *entries: str):
		return self.patch_hooks({providers.HOOK: list(entries)})

	def assertNoMessages(self):
		self.assertEqual(frappe.local.message_log, [])


class WithoutAProviderTest(ProviderTestCase):
	def test_no_entry_is_manual_operation_without_a_notice(self):
		with self.hook():
			self.assertEqual(provider_api.status(), {"available": False, "interface": None, "message": None})
			self.assertIs(providers.proposal_lookup(), reading.NO_PROPOSALS)

	def test_the_methods_of_the_page_say_that_there_is_no_provider(self):
		refused = {"ok": False, "reason": "provider_unavailable", "message": _(contract.NO_PROVIDER)}
		with self.hook():
			self.assertEqual(provider_api.proposals(json.dumps([ROW])), refused)
			self.assertEqual(provider_api.confirm("DEC-0001", DIGEST), refused)
			self.assertEqual(provider_api.reject("DEC-0001", "Wrong rule."), refused)
			self.assertEqual(provider_api.rule_draft("DEC-0001"), refused)

	def test_a_booking_by_hand_records_nothing_and_goes_on(self):
		with self.hook():
			self.assertIsNone(providers.after_post(ROW, RESULT, SHOWN))
			self.assertIsNone(providers.after_undo(ROW, RESULT, REASON))

	def test_over_http(self):
		token = helpers.api_token(helpers.READER)
		with self.hook():
			response = helpers.request("GET", STATUS, token)
			self.assertEqual(response.status, 200, response.text)
			self.assertEqual(response.message, {"available": False, "interface": None, "message": None})
			response = helpers.request(
				"POST", CONFIRM, token, data={"decision": "DEC-0001", "preview_digest": DIGEST}
			)
			self.assertEqual(response.status, 200, response.text)
			self.assertEqual(response.message["reason"], "provider_unavailable")


class AProviderOfInterface1Test(ProviderTestCase):
	def test_it_is_available(self):
		with self.hook(fake.ENTRY):
			self.assertEqual(provider_api.status(), {"available": True, "interface": 1, "message": None})

	def test_the_rows_with_an_open_proposal_and_their_readable_form(self):
		fake.PROVIDER.with_proposal = {ROW}
		with self.hook(fake.ENTRY):
			lookup = providers.proposal_lookup()
			self.assertIsInstance(lookup, reading.Proposals)
			self.assertTrue(lookup.available)
			self.assertEqual(lookup.lookup([ROW, OTHER, ROW]), frozenset({ROW}))
		self.assertEqual(fake.PROVIDER.calls[-1], ("proposals", [ROW, OTHER]))

	def test_the_reading_of_the_site_takes_the_look_up(self):
		fake.PROVIDER.with_proposal = {ROW}
		with self.hook(fake.ENTRY):
			rows = [frappe._dict(name=ROW), frappe._dict(name=OTHER)]
			found = reading.states(helpers.NORTH, rows, providers.proposal_lookup())
		self.assertEqual(found.proposals, frozenset({ROW}))
		self.assertEqual(fake.PROVIDER.calls[-1], ("proposals", [ROW, OTHER]))

	def test_the_page_gets_the_answer_of_proposals_as_interface_1_describes_it(self):
		fake.PROVIDER.with_proposal = {ROW}
		with self.hook(fake.ENTRY):
			self.assertEqual(
				provider_api.proposals(json.dumps([ROW, OTHER])),
				{"ok": True, "rows": {ROW: fake.proposal(ROW), OTHER: None}},
			)

	def test_more_than_200_rows_are_asked_for_in_calls_of_200(self):
		names = [f"ACC-BTN-2026-{number:05}" for number in range(1, 451)]
		fake.PROVIDER.with_proposal = {names[0], names[449]}
		with self.hook(fake.ENTRY):
			found = providers.proposal_lookup().lookup(names)
			answer = provider_api.proposals(json.dumps(names))
		self.assertEqual(sorted(found), [names[0], names[449]])
		self.assertEqual(len(answer["rows"]), 450)
		calls = [call[1] for call in fake.PROVIDER.calls if call[0] == "proposals"]
		self.assertEqual([len(call) for call in calls], [200, 200, 50] * 2)

	def test_no_rows_ask_the_provider_nothing(self):
		with self.hook(fake.ENTRY):
			self.assertEqual(providers.proposal_lookup().lookup([]), frozenset())
		self.assertNotIn("proposals", [call[0] for call in fake.PROVIDER.calls])

	def test_confirm_reject_and_rule_draft_pass_the_answer_on(self):
		fake.PROVIDER.writes = True
		with self.hook(fake.ENTRY):
			self.assertEqual(
				provider_api.confirm("DEC-0001", DIGEST),
				{"ok": True, "decision": "DEC-0001", "voucher": {"doctype": "Journal Entry", "name": "JV-1"}},
			)
			self.assertEqual(
				provider_api.reject("DEC-0001", "Wrong rule."), {"ok": True, "decision": "DEC-0001"}
			)
			self.assertEqual(
				provider_api.rule_draft("DEC-0002"), {"ok": True, "rule": "bank.example-1", "notes": []}
			)
		self.assertEqual(
			fake.PROVIDER.calls,
			[
				("describe",),
				("confirm", "DEC-0001", DIGEST),
				("describe",),
				("reject", "DEC-0001", "Wrong rule."),
				("describe",),
				("rule_draft", "DEC-0002"),
			],
		)
		self.assertEqual(notes(), 3)

	def test_a_refusal_is_passed_on_unchanged_also_with_a_code_interface_1_does_not_name(self):
		for reason in ("role_missing", "a_code_of_a_later_version"):
			refusal = {"ok": False, "reason": reason, "message": "You need the role to confirm proposals."}
			fake.PROVIDER.answers = dict.fromkeys(("confirm", "reject", "rule_draft", "proposals"), refusal)
			with self.subTest(reason=reason), self.hook(fake.ENTRY):
				self.assertEqual(provider_api.confirm("DEC-0001", DIGEST), refusal)
				self.assertEqual(provider_api.reject("DEC-0001", "Wrong rule."), refusal)
				self.assertEqual(provider_api.rule_draft("DEC-0001"), refusal)
				self.assertEqual(provider_api.proposals(json.dumps([ROW])), refusal)

	def test_the_page_must_name_the_rows_as_a_list(self):
		refused = {"ok": False, "reason": "invalid_input", "message": _(contract.NAMES_INVALID)}
		with self.hook(fake.ENTRY):
			for value in ("not json", json.dumps(ROW), json.dumps([1]), json.dumps({"rows": [ROW]})):
				with self.subTest(value=value):
					self.assertEqual(provider_api.proposals(value), refused)

	def test_the_service_user_of_the_connector_is_refused(self):
		frappe.set_user(helpers.SERVICE)
		calls = (
			(provider_api.status, ()),
			(provider_api.proposals, (json.dumps([ROW]),)),
			(provider_api.confirm, ("DEC-0001", DIGEST)),
			(provider_api.reject, ("DEC-0001", "Wrong rule.")),
			(provider_api.rule_draft, ("DEC-0001",)),
		)
		with self.hook(fake.ENTRY):
			for method, args in calls:
				with self.subTest(method=method.__name__), self.assertRaises(frappe.PermissionError):
					method(*args)
		self.assertEqual(fake.PROVIDER.calls, [])


class AProviderThatDoesNotFitTest(ProviderTestCase):
	def assertManualOperation(self, message: str, interface: int | None = None):
		self.assertEqual(
			provider_api.status(), {"available": False, "interface": interface, "message": message}
		)
		self.assertIs(providers.proposal_lookup(), reading.NO_PROPOSALS)
		self.assertEqual(
			provider_api.confirm("DEC-0001", DIGEST),
			{"ok": False, "reason": "provider_unavailable", "message": message},
		)
		self.assertIsNone(providers.after_post(ROW, RESULT, SHOWN))
		self.assertEqual({call[0] for call in fake.PROVIDER.calls} - {"describe"}, set())

	def test_an_older_or_a_newer_interface(self):
		for interface in (0, 2):
			fake.PROVIDER.reset()
			fake.PROVIDER.interface = interface
			fake.PROVIDER.with_proposal = {ROW}
			with self.subTest(interface=interface), self.hook(fake.ENTRY):
				self.assertManualOperation(
					_(contract.UNSUPPORTED).format("fake_rules", interface, 1), interface=interface
				)

	def test_describe_fails_or_answers_without_its_shape(self):
		for case, change in (
			("raises", lambda: fake.PROVIDER.raises.update(describe=RuntimeError("broken"))),
			("no interface", lambda: fake.PROVIDER.answers.update(describe={"app": "fake_rules"})),
			("not a dict", lambda: fake.PROVIDER.answers.update(describe="interface 1")),
		):
			fake.PROVIDER.reset()
			change()
			with self.subTest(case=case), self.hook(fake.ENTRY):
				self.assertManualOperation(_(contract.NOT_DESCRIBED))
				self.assertNoMessages()

	def test_an_entry_that_names_nothing(self):
		for entry in (
			"bankbote.tests.reconciliation_fake_provider.MISSING",
			"bankbote.no_such_module.PROVIDER",
		):
			with self.subTest(entry=entry), self.hook(entry):
				self.assertManualOperation(_(contract.NOT_DESCRIBED))

	def test_two_providers(self):
		with self.hook(fake.ENTRY, fake.SECOND_ENTRY):
			self.assertManualOperation(_(contract.SEVERAL_PROVIDERS))
		self.assertEqual(fake.PROVIDER.calls + fake.SECOND.calls, [])

	def test_a_failing_call_is_manual_operation_with_a_notice_for_this_request(self):
		fake.PROVIDER.with_proposal = {ROW}
		failed = {"ok": False, "reason": "provider_failed", "message": _(contract.CALL_FAILED)}
		for case, change in (
			("raises", lambda: fake.PROVIDER.raises.update(proposals=frappe.ValidationError("broken"))),
			("not a dict", lambda: fake.PROVIDER.answers.update(proposals=None)),
			(
				"a row not asked for",
				lambda: fake.PROVIDER.answers.update(proposals={"ok": True, "rows": {OTHER: None}}),
			),
			(
				"a proposal without its digest",
				lambda: fake.PROVIDER.answers.update(
					proposals={"ok": True, "rows": {ROW: {**fake.proposal(ROW), "preview_digest": "x"}}}
				),
			),
		):
			fake.PROVIDER.answers, fake.PROVIDER.raises = {}, {}
			change()
			with self.subTest(case=case), self.hook(fake.ENTRY):
				self.assertEqual(providers.proposal_lookup().lookup([ROW]), frozenset())
				self.assertEqual(provider_api.proposals(json.dumps([ROW])), failed)
				self.assertNoMessages()

	def test_a_refusal_of_proposals_leaves_the_lookup_without_proposals(self):
		fake.PROVIDER.answers = {
			"proposals": {"ok": False, "reason": "too_many_rows", "message": "At most 200 rows."}
		}
		with self.hook(fake.ENTRY):
			self.assertEqual(providers.proposal_lookup().lookup([ROW]), frozenset())

	def test_a_failing_or_misfitting_write_is_rolled_back_to_before_the_call(self):
		fake.PROVIDER.writes = True
		failed = {"ok": False, "reason": "provider_failed", "message": _(contract.CALL_FAILED)}
		for case, change in (
			("raises", lambda: fake.PROVIDER.raises.update(confirm=RuntimeError("broken"))),
			(
				"no voucher",
				lambda: fake.PROVIDER.answers.update(confirm={"ok": True, "decision": "DEC-0001"}),
			),
		):
			fake.PROVIDER.answers, fake.PROVIDER.raises = {}, {}
			change()
			with self.subTest(case=case), self.hook(fake.ENTRY):
				book()
				self.assertEqual(provider_api.confirm("DEC-0001", DIGEST), failed)
				self.assertEqual(notes(), 0)
				self.assertEqual(bookings(), 1)
				self.assertNoMessages()
			frappe.db.rollback()


class RecordManualTest(ProviderTestCase):
	def test_the_booking_by_hand_is_recorded_with_what_the_person_was_shown(self):
		with self.hook(fake.ENTRY):
			self.assertEqual(
				providers.after_post(ROW, RESULT, SHOWN),
				{"ok": True, "decision": "DEC-0002", "created": True},
			)
		((_method, row, result, shown),) = [
			call for call in fake.PROVIDER.calls if call[0] == "record_manual"
		]
		self.assertEqual((row, result), (ROW, RESULT))
		self.assertEqual(
			shown,
			{
				"candidates": [
					{
						"rank": rank,
						"kind": "invoice",
						"reference": {"doctype": "Sales Invoice", "name": name},
						"reasons": [
							_("The amount equals the outstanding amount of {amount}.").format(amount="950.00")
						],
					}
					for rank, name in ((1, "SINV-1"), (2, "SINV-2"))
				],
				"chosen": 1,
				"preview_digest": DIGEST,
			},
		)

	def test_several_invoices_paid_are_recorded_as_the_list_of_their_indexes(self):
		paid = {
			**SHOWN,
			"chosen": [{"doctype": "Sales Invoice", "name": name} for name in ("SINV-2", "SINV-1")],
		}
		with self.hook(fake.ENTRY):
			providers.after_post(ROW, RESULT, paid)
		self.assertEqual(fake.PROVIDER.calls[-1][3]["chosen"], [0, 1])

	def test_what_the_provider_records_stands_or_falls_with_the_booking(self):
		fake.PROVIDER.writes = True
		with self.hook(fake.ENTRY):
			book()
			providers.after_post(ROW, RESULT, SHOWN)
			self.assertEqual((bookings(), notes()), (1, 1))
			frappe.db.rollback()
			self.assertEqual((bookings(), notes()), (0, 0))

	def test_a_refusal_rolls_the_booking_back(self):
		fake.PROVIDER.writes = True
		fake.PROVIDER.raises = {
			"record_manual": fake.Refused("voucher_not_on_row", "The voucher is not reconciled with the row.")
		}
		with self.hook(fake.ENTRY):
			frappe.db.savepoint("test_booking")
			book()
			with self.assertRaises(providers.NotRecorded) as raised:
				providers.after_post(ROW, RESULT, SHOWN)
			frappe.db.rollback(save_point="test_booking")
		self.assertEqual(raised.exception.reason, "not_recorded")
		self.assertEqual(
			str(raised.exception),
			_(contract.NOT_RECORDED).format("The voucher is not reconciled with the row."),
		)
		self.assertEqual((bookings(), notes()), (0, 0))
		self.assertNoMessages()

	def test_any_other_failure_or_a_misfitting_answer_rolls_the_booking_back(self):
		for case, change in (
			("raises", lambda: fake.PROVIDER.raises.update(record_manual=RuntimeError("database gone"))),
			(
				"refusal answered",
				lambda: fake.PROVIDER.answers.update(
					record_manual={"ok": False, "reason": "row_not_found", "message": "Not found."}
				),
			),
			(
				"no decision",
				lambda: fake.PROVIDER.answers.update(record_manual={"ok": True, "created": True}),
			),
		):
			fake.PROVIDER.answers, fake.PROVIDER.raises = {}, {}
			change()
			with self.subTest(case=case), self.hook(fake.ENTRY):
				with self.assertRaises(providers.NotRecorded) as raised:
					providers.after_post(ROW, RESULT, SHOWN)
				self.assertEqual(str(raised.exception), _(contract.NOT_RECORDED_UNKNOWN))
				self.assertNoMessages()

	def test_an_undo_is_recorded_with_the_reason_only_by_a_provider_that_has_the_method(self):
		with self.hook(fake.ENTRY):
			self.assertIsNone(providers.after_undo(ROW, RESULT, REASON))
		self.assertNotIn("record_undo", [call[0] for call in fake.PROVIDER.calls])
		with self.hook(fake.UNDOING_ENTRY):
			self.assertEqual(providers.after_undo(ROW, RESULT, REASON), {"ok": True, "decision": "DEC-0003"})
		self.assertEqual(fake.UNDOING.calls[-1], ("record_undo", ROW, RESULT, REASON))

	def test_the_functions_the_provider_names_are_preferred_over_its_methods(self):
		fake.UNDOING.functions = ["proposals", "confirm", "reject", "record_manual", "rule_draft"]
		with self.hook(fake.UNDOING_ENTRY):
			self.assertIsNone(providers.after_undo(ROW, RESULT, REASON))
		self.assertNotIn("record_undo", [call[0] for call in fake.UNDOING.calls])
		fake.PROVIDER.functions = ["record_undo"]
		with self.hook(fake.ENTRY), self.assertRaises(providers.NotRecorded) as raised:
			providers.after_undo(ROW, RESULT, REASON)
		self.assertEqual(str(raised.exception), _(contract.NOT_RECORDED_UNKNOWN))

	def test_a_refused_undo_record_rolls_the_undo_back(self):
		fake.UNDOING.writes = True
		fake.UNDOING.raises = {"record_undo": fake.Refused("row_not_writable", "You may not change the row.")}
		with self.hook(fake.UNDOING_ENTRY):
			frappe.db.savepoint("test_undo")
			book()
			with self.assertRaises(providers.NotRecorded) as raised:
				providers.after_undo(ROW, RESULT, REASON)
			frappe.db.rollback(save_point="test_undo")
		self.assertEqual(
			str(raised.exception), _(contract.NOT_RECORDED).format("You may not change the row.")
		)
		self.assertEqual((bookings(), notes()), (0, 0))
		self.assertNoMessages()

	def test_an_undo_of_a_voucher_no_booking_by_hand_recorded_is_nothing_to_tell(self):
		fake.UNDOING.raises = {
			"record_undo": fake.Refused(
				providers.NOTHING_RECORDED_BY_HAND, "No decision records the voucher."
			)
		}
		with self.hook(fake.UNDOING_ENTRY):
			self.assertIsNone(providers.after_undo(ROW, RESULT, REASON))
		self.assertEqual(fake.UNDOING.calls[-1], ("record_undo", ROW, RESULT, REASON))
		self.assertNoMessages()

	def test_an_undo_record_without_its_shape_rolls_the_undo_back(self):
		fake.UNDOING.answers = {"record_undo": {"ok": True}}
		with self.hook(fake.UNDOING_ENTRY), self.assertRaises(providers.NotRecorded) as raised:
			providers.after_undo(ROW, RESULT, REASON)
		self.assertEqual(str(raised.exception), _(contract.NOT_RECORDED_UNKNOWN))


class ConfirmWithCashAccountingTest(CashAccountingCase):
	"""A proposal confirmed through the provider that books a payment to a sales invoice with tax not yet due stands
	only with the transfer of its share of tax; otherwise neither the voucher nor the provider's record of it stands."""

	def setUp(self):
		super().setUp()
		fake.PROVIDER.reset()
		fake.PROVIDER.writes = True

	def confirm(
		self,
		invoice: str,
		description: str = "",
		days_ago: int = 5,
		reconciled: bool = True,
		amount: float = 595.0,
		share: float | None = None,
		deduction: float = 0.0,
	) -> tuple[dict, str]:
		"""Confirms a proposal whose voucher pays ``amount`` of the invoice, booked ``days_ago`` and, as interface 1
		says confirm does, reconciled with the bank transaction of the proposal, a deposit five days ago of what the
		voucher receives, ``amount`` less a ``deduction``; with ``reconciled`` False the provider leaves it
		unreconciled."""
		from erpnext.accounts.doctype.bank_reconciliation_tool.bank_reconciliation_tool import (
			reconcile_vouchers,
		)

		row = s.bank_row(self.site.giro, round(amount - deduction, 2), iban=data.CUSTOMER_IBAN, days_ago=5)
		booked = []

		def books() -> dict:
			booked.append(
				self.manual_payment(
					invoice, amount, description, share=share, days_ago=days_ago, deduction=deduction
				)
			)
			if reconciled:
				reconcile_vouchers(
					row, json.dumps([{"payment_doctype": "Payment Entry", "payment_name": booked[0]}])
				)
			return {"doctype": "Payment Entry", "name": booked[0]}

		fake.PROVIDER.books = books
		with self.patch_hooks({providers.HOOK: [fake.ENTRY]}):
			answer = self.as_user(s.ACCOUNTANT, provider_api.confirm, "DEC-0001", DIGEST)
		return answer, booked[0]

	def assert_nothing_stands(self, answer: dict, reason: str, voucher: str):
		self.assertEqual((answer["ok"], answer["reason"]), (False, reason), answer)
		self.assertIn(voucher, answer["message"])
		self.assertFalse(frappe.db.exists("Payment Entry", voucher))
		self.assertEqual(notes(), 0)

	def test_a_payment_without_its_transfer_is_rolled_back_with_the_record_of_the_provider(self):
		invoice = self.sale(1000.0)
		answer, voucher = self.confirm(invoice)
		self.assert_nothing_stands(answer, "vat_transfer_confirmed_without_transfer", voucher)
		self.assertEqual(frappe.db.get_value("Sales Invoice", invoice, "outstanding_amount"), 1190.0)

	def test_a_payment_with_its_transfer_is_confirmed(self):
		invoice = self.sale(1000.0)
		answer, voucher = self.confirm(invoice, f"VAT transfer {invoice} 19 %")
		self.assertEqual(
			answer,
			{"ok": True, "decision": "DEC-0001", "voucher": {"doctype": "Payment Entry", "name": voucher}},
		)
		self.assertEqual(frappe.db.get_value("Payment Entry", voucher, "docstatus"), 1)
		self.assertEqual(notes(), 1)

	def test_a_payment_whose_counter_lines_stand_apart_is_rolled_back_with_the_record_of_the_provider(self):
		frappe.db.set_single_value("Accounts Settings", "merge_similar_account_heads", 0)
		invoice = self.sale(1000.0)
		answer, voucher = self.confirm(invoice, f"VAT transfer {invoice} 19 %")
		self.assert_nothing_stands(answer, "vat_transfer_unmerged", voucher)
		self.assertIn("Merge similar Account Heads", answer["message"])

	def test_a_payment_with_its_transfer_dated_off_the_bank_date_is_rolled_back_with_the_record_of_the_provider(
		self,
	):
		invoice = self.sale(1000.0)
		answer, voucher = self.confirm(invoice, f"VAT transfer {invoice} 19 %", days_ago=6)
		self.assert_nothing_stands(answer, "vat_transfer_date_differs", voucher)
		self.assertIn(s.day(6).isoformat(), answer["message"])
		self.assertIn(s.day(5).isoformat(), answer["message"])

	def test_a_payment_with_its_transfer_not_reconciled_with_a_bank_transaction_is_rolled_back(self):
		invoice = self.sale(1000.0)
		answer, voucher = self.confirm(invoice, f"VAT transfer {invoice} 19 %", reconciled=False)
		self.assert_nothing_stands(answer, "vat_transfer_no_bank_date", voucher)

	def test_a_payment_for_a_case_the_workbench_books_no_transfer_for_is_rolled_back_and_says_so(self):
		"""A part payment of an invoice at 19 % and 7 %: how it splits over the rates is not settled."""
		invoice = self.mixed_sale()
		answer, voucher = self.confirm(invoice, f"VAT transfer {invoice} 19 %", amount=100.0, share=15.97)
		self.assert_nothing_stands(answer, "vat_transfer_refused", voucher)
		self.assertIn("Bank Reconciliation Tool", answer["message"])

	def test_a_payment_with_a_deduction_is_rolled_back_and_says_so(self):
		"""A voucher that settles the invoice in full with an early payment discount as its deduction receives less than
		it settles; the workbench books no such payment for a company taxed on payments received."""
		invoice = self.sale(1000.0)
		answer, voucher = self.confirm(
			invoice, f"VAT transfer {invoice} 19 %", amount=1190.0, share=190.0, deduction=23.8
		)
		self.assert_nothing_stands(answer, "vat_transfer_refused", voucher)
		self.assertIn("Bank Reconciliation Tool", answer["message"])
		self.assertEqual(frappe.db.get_value("Sales Invoice", invoice, "outstanding_amount"), 1190.0)

	def test_a_payment_of_an_invoice_in_another_currency_is_rolled_back_and_says_so(self):
		"""A voucher that pays an invoice in another currency on a receivable account in euro, with the transfer of its
		tax in euro; the workbench books no such payment for a company taxed on payments received."""
		invoice = self.foreign_sale()
		answer, voucher = self.confirm(invoice, f"VAT transfer {invoice} 19 %", amount=1071.0, share=171.0)
		self.assert_nothing_stands(answer, "vat_transfer_refused", voucher)
		self.assertIn("Bank Reconciliation Tool", answer["message"])
		self.assertEqual(frappe.db.get_value("Sales Invoice", invoice, "outstanding_amount"), 1071.0)

	def test_a_payment_on_a_bank_date_without_a_tax_regime_is_rolled_back_and_says_so(self):
		"""Whether the voucher must carry the transfer is not known, so it does not stand, with its rows or without."""
		regime.record_regime(COMPANY, (regime.RECEIVED, s.day(4), None))
		invoice = self.sale(1000.0)
		for description in ("", f"VAT transfer {invoice} 19 %"):
			with self.subTest(description=description):
				answer, voucher = self.confirm(invoice, description)
				self.assert_nothing_stands(answer, "vat_transfer_taxation_unknown", voucher)
				self.assertIn("ERP-Germany", answer["message"])

	def test_a_payment_of_a_customer_without_an_invoice_is_rolled_back_and_says_so(self):
		def books() -> dict:
			booked.append(s.payment(self.site, 595.0, days_ago=5))
			return {"doctype": "Payment Entry", "name": booked[0]}

		booked = []
		fake.PROVIDER.books = books
		with self.patch_hooks({providers.HOOK: [fake.ENTRY]}):
			answer = self.as_user(s.ACCOUNTANT, provider_api.confirm, "DEC-0001", DIGEST)
		self.assert_nothing_stands(answer, "vat_transfer_no_invoice", booked[0])

	def test_without_cash_accounting_the_answer_is_passed_on_unchanged(self):
		invoice = self.sale(1000.0)
		s.set_agreed_consideration()
		answer, voucher = self.confirm(invoice)
		self.assertEqual(
			answer,
			{"ok": True, "decision": "DEC-0001", "voucher": {"doctype": "Payment Entry", "name": voucher}},
		)
		self.assertEqual(notes(), 1)

	def test_a_refusal_or_a_voucher_without_a_sales_invoice_is_passed_on_unchanged(self):
		refusal = {"ok": False, "reason": "not_allowed", "message": "You need the role to confirm proposals."}
		fake.PROVIDER.answers["confirm"] = refusal
		with self.patch_hooks({providers.HOOK: [fake.ENTRY]}):
			self.assertEqual(self.as_user(s.ACCOUNTANT, provider_api.confirm, "DEC-0001", DIGEST), refusal)
		fake.PROVIDER.answers.clear()
		fee = s.bank_row(self.site.giro, -7.5, days_ago=5)
		entry = self.assert_posted(self.post(fee, "bank_fee"))
		fake.PROVIDER.books = lambda: {"doctype": "Journal Entry", "name": entry["name"]}
		with self.patch_hooks({providers.HOOK: [fake.ENTRY]}):
			answer = self.as_user(s.ACCOUNTANT, provider_api.confirm, "DEC-0001", DIGEST)
		self.assertEqual(answer["voucher"], {"doctype": "Journal Entry", "name": entry["name"]})


class ConfirmWithoutPairsTest(ConfirmWithCashAccountingTest):
	"""A company marked as taxed on payments received without VAT transfer accounts."""

	def setUp(self):
		super().setUp()
		s.set_cash_accounting_without_pairs()

	def test_a_payment_without_its_transfer_is_rolled_back_with_the_record_of_the_provider(self):
		invoice = self.sale(1000.0)
		answer, voucher = self.confirm(invoice)
		self.assert_nothing_stands(answer, "vat_transfer_no_pairs", voucher)

	def test_a_payment_with_its_transfer_is_confirmed(self):
		"""Without pairs no payment to a sales invoice with tax not yet due is confirmed, carried rows or not."""
		invoice = self.sale(1000.0)
		answer, voucher = self.confirm(invoice)
		self.assert_nothing_stands(answer, "vat_transfer_no_pairs", voucher)

	def test_a_payment_whose_counter_lines_stand_apart_is_rolled_back_with_the_record_of_the_provider(self):
		"""Without pairs the missing pairs are the reason, before the lines on the bank account."""
		frappe.db.set_single_value("Accounts Settings", "merge_similar_account_heads", 0)
		invoice = self.sale(1000.0)
		answer, voucher = self.confirm(invoice, f"VAT transfer {invoice} 19 %")
		self.assert_nothing_stands(answer, "vat_transfer_no_pairs", voucher)

	def test_a_payment_with_its_transfer_dated_off_the_bank_date_is_rolled_back_with_the_record_of_the_provider(
		self,
	):
		"""Without pairs the missing pairs are the reason, before the date of the voucher."""
		invoice = self.sale(1000.0)
		answer, voucher = self.confirm(invoice, f"VAT transfer {invoice} 19 %", days_ago=6)
		self.assert_nothing_stands(answer, "vat_transfer_no_pairs", voucher)

	def test_a_payment_with_its_transfer_not_reconciled_with_a_bank_transaction_is_rolled_back(self):
		"""Without pairs the missing pairs are the reason, before the bank date."""
		invoice = self.sale(1000.0)
		answer, voucher = self.confirm(invoice, f"VAT transfer {invoice} 19 %", reconciled=False)
		self.assert_nothing_stands(answer, "vat_transfer_no_pairs", voucher)

	def test_a_payment_for_a_case_the_workbench_books_no_transfer_for_is_rolled_back_and_says_so(self):
		"""Without pairs the missing pairs are the reason, before the rule of the transfer."""
		invoice = self.mixed_sale()
		answer, voucher = self.confirm(invoice, f"VAT transfer {invoice} 19 %", amount=100.0, share=15.97)
		self.assert_nothing_stands(answer, "vat_transfer_no_pairs", voucher)

	def test_a_payment_on_a_bank_date_without_a_tax_regime_is_rolled_back_and_says_so(self):
		"""Without pairs no account says that the invoice's tax is not yet due, so an unknown day refuses nothing."""
		regime.record_regime(COMPANY, (regime.RECEIVED, s.day(4), None))
		answer, voucher = self.confirm(self.sale(1000.0))
		self.assertTrue(answer["ok"], answer)
		self.assertEqual(frappe.db.get_value("Payment Entry", voucher, "docstatus"), 1)

	def test_a_payment_with_a_deduction_is_rolled_back_and_says_so(self):
		"""Without pairs the missing pairs are the reason, before the deduction."""
		invoice = self.sale(1000.0)
		answer, voucher = self.confirm(
			invoice, f"VAT transfer {invoice} 19 %", amount=1190.0, share=190.0, deduction=23.8
		)
		self.assert_nothing_stands(answer, "vat_transfer_no_pairs", voucher)

	def test_a_payment_of_an_invoice_in_another_currency_is_rolled_back_and_says_so(self):
		"""Without pairs the missing pairs are the reason, before the currency of the invoice."""
		invoice = self.foreign_sale()
		answer, voucher = self.confirm(invoice, f"VAT transfer {invoice} 19 %", amount=1071.0, share=171.0)
		self.assert_nothing_stands(answer, "vat_transfer_no_pairs", voucher)


class RecordWithCashAccountingTest(CashAccountingCase):
	"""A payment booked by hand with the transfer of its tax is recorded with the provider in the same savepoint, with
	a preview_digest that covers the rows of the transfer; when the provider cannot record it, or its undo, neither the
	payment nor its transfer, or neither the reversal nor its transfer, stands."""

	def setUp(self):
		super().setUp()
		fake.UNDOING.reset()
		fake.UNDOING.writes = True

	def shown_payment(self, invoice: str) -> tuple[str, dict, dict]:
		row = s.bank_row(
			self.site.giro, 1190.0, description=f"RE {invoice}", iban=data.CUSTOMER_IBAN, days_ago=5
		)
		choice = {"invoices": [{"doctype": "Sales Invoice", "name": invoice}]}
		return row, choice, self.preview(row, "pay_invoices", choice)

	def post_recorded(self, invoice: str) -> tuple[str, dict]:
		row, choice, preview = self.shown_payment(invoice)
		with self.patch_hooks({providers.HOOK: [fake.UNDOING_ENTRY]}):
			answer = self.post(row, "pay_invoices", choice)
		return row, answer | {"preview": preview}

	def test_record_manual_gets_the_payment_and_a_digest_that_covers_its_transfer(self):
		invoice = self.sale(1000.0)
		row, answer = self.post_recorded(invoice)
		voucher = self.assert_posted(answer)
		((_method, recorded_row, result, shown),) = [
			call for call in fake.UNDOING.calls if call[0] == "record_manual"
		]
		self.assertEqual((recorded_row, result), (row, {"doctype": "Payment Entry", "name": voucher["name"]}))
		preview = answer["preview"]
		self.assertEqual(shown["preview_digest"], preview["preview_digest"])
		self.assertIn(
			(self.accounts.not_due_19, "190.00", "0.00"),
			[(line["account"], line["debit"], line["credit"]) for line in preview["lines"]],
		)
		self.assertEqual(notes(), 1)
		self.assertEqual(self.balance(self.accounts.due_19, voucher["name"]), 190.0)

	def test_a_failing_or_misfitting_record_leaves_neither_payment_nor_transfer(self):
		for case, change in (
			("raises", lambda: fake.UNDOING.raises.update(record_manual=RuntimeError("database gone"))),
			("no form", lambda: fake.UNDOING.answers.update(record_manual={"ok": True, "created": True})),
		):
			fake.UNDOING.answers, fake.UNDOING.raises = {}, {}
			change()
			with self.subTest(case=case):
				invoice = self.sale(1000.0)
				before = frappe.db.count("Payment Entry")
				_row, answer = self.post_recorded(invoice)
				self.assertEqual((answer["ok"], answer["reason"]), (False, "not_recorded"), answer)
				self.assertEqual(frappe.db.count("Payment Entry"), before)
				self.assertEqual(self.balance(self.accounts.not_due_19, invoice), 190.0)
				self.assertEqual(frappe.db.get_value("Sales Invoice", invoice, "outstanding_amount"), 1190.0)
				self.assertEqual(notes(), 0)

	def test_a_failing_record_of_the_undo_leaves_the_payment_and_its_transfer_standing(self):
		invoice = self.sale(1000.0)
		row, answer = self.post_recorded(invoice)
		voucher = self.assert_posted(answer)["name"]
		fake.UNDOING.raises["record_undo"] = RuntimeError("database gone")
		with self.patch_hooks({providers.HOOK: [fake.UNDOING_ENTRY]}):
			undone = self.as_user(
				s.ACCOUNTANT, api.undo, row, "Payment Entry", voucher, "cancel", "Wrong invoice"
			)
		self.assertEqual((undone["ok"], undone["reason"]), (False, "not_recorded"), undone)
		self.assertEqual(frappe.db.get_value("Payment Entry", voucher, "docstatus"), 1)
		self.assertEqual(self.balance(self.accounts.not_due_19, invoice, voucher), 0.0)
		self.assertEqual(self.balance(self.accounts.due_19, invoice, voucher), 190.0)
		fake.UNDOING.raises.clear()
		with self.patch_hooks({providers.HOOK: [fake.UNDOING_ENTRY]}):
			undone = self.as_user(
				s.ACCOUNTANT, api.undo, row, "Payment Entry", voucher, "cancel", "Wrong invoice"
			)
		self.assertTrue(undone["ok"], undone)
		self.assertEqual([call[0] for call in fake.UNDOING.calls].count("record_undo"), 2)
		self.assertEqual(self.balance(self.accounts.due_19, invoice, voucher), 0.0)
