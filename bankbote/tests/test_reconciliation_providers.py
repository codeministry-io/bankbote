"""The provider of rule proposals in a site: found through the hook, used only for interface 1, its answers checked,
its failures turned into manual operation with a notice, and record_manual standing or falling with the booking of
the caller. The provider is the fake of reconciliation_fake_provider, registered under the hook for each test."""

import json

import frappe
from frappe import _
from frappe.tests import IntegrationTestCase

from bankbote.reconciliation import provider_api, providers, reading
from bankbote.reconciliation import provider_contract as contract
from bankbote.tests import helpers
from bankbote.tests import reconciliation_fake_provider as fake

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
