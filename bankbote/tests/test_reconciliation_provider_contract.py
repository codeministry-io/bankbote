"""The workbench's side of interface 1 of a provider of rule proposals, without a bench: which provider is used,
which answers fit the interface, and what a person was shown before posting by hand."""

import copy
from unittest import TestCase

from bankbote.reconciliation import provider_contract as contract
from bankbote.reconciliation.provider_contract import Notice, Status

DIGEST = "a" * 64


def proposal(name: str = "ACC-BTN-2026-00001", **changes: object) -> dict:
	"""A proposal with every key of interface 1, as its contract page describes it."""
	value = {
		"decision": "DEC-0001",
		"bank_transaction": name,
		"generation": 1,
		"rule": {"name": "RULE-0001", "key": "bank.rent", "version": 2, "title": ""},
		"preview_digest": DIGEST,
		"headline": ["A payment of 950.00 EUR to Example Lettings.", "Book it as rent."],
		"voucher": {
			"title": "Bank Entry",
			"rows": [{"label": "Posting Date", "value": "02.11.2026"}],
			"lines": [
				{"account": "Rent - BN", "debit": "950,00", "credit": "", "party": ""},
				{"account": "Bank - BN", "debit": "", "credit": "950,00", "party": ""},
			],
			"totals": {"debit": "950,00", "credit": "950,00"},
			"remark": "",
		},
		"no_voucher": "",
		"reasons": ["The IBAN is that of the landlord."],
		"notes": ["The rule runs in the mode Proposal, so a person confirms."],
		"checks": {
			"failed": [],
			"not_evaluated": [],
			"passed": [{"name": "amount", "title": "Amount", "text": "The amount fits."}],
		},
		"actions": {
			"confirm": {"allowed": True, "reason": None, "message": None},
			"reject": {"allowed": False, "reason": "role_missing", "message": "Ask for the role."},
		},
	}
	value.update(changes)
	return value


def candidate(
	rank: int = 1, kind: str = "invoice", doctype: str = "Sales Invoice", name: str = "SINV-1", **changes
):
	value = {
		"rank": rank,
		"unique": True,
		"kind": kind,
		"doctype": doctype,
		"name": name,
		"date": "2026-11-02",
		"amount": "950.00",
		"party_type": "Customer",
		"party": "10001",
		"party_name": "Example Lettings",
		"reasons": [
			{
				"code": "invoice_number_in_text",
				"template": "Invoice number {number} is in the text.",
				"params": {"number": name},
			}
		],
	}
	value.update(changes)
	return value


def german(template: str) -> str:
	return {"Invoice number {number} is in the text.": "Rechnungsnummer {number} steht im Text."}.get(
		template, template
	)


class ProviderChoiceTest(TestCase):
	def test_without_an_entry_the_workbench_works_by_hand_without_a_notice(self):
		for entries in ([], (), None, "not a list"):
			with self.subTest(entries=entries):
				self.assertEqual(contract.entry(entries), (None, Status(False)))

	def test_one_entry_is_resolved_also_when_an_app_names_it_twice(self):
		self.assertEqual(contract.entry(["app.provider.PROVIDER"]), ("app.provider.PROVIDER", None))
		self.assertEqual(contract.entry(("app.provider.PROVIDER",) * 2), ("app.provider.PROVIDER", None))

	def test_two_providers_are_refused_with_a_notice(self):
		self.assertEqual(
			contract.entry(["one.PROVIDER", "two.PROVIDER"]),
			(None, Status(False, notice=Notice(contract.SEVERAL_PROVIDERS))),
		)

	def test_a_provider_of_interface_1_is_used(self):
		self.assertEqual(
			contract.described({"app": "example_rules", "version": "0.3.1", "interface": 1}), Status(True, 1)
		)

	def test_the_functions_a_provider_names_are_kept_and_other_additive_keys_ignored(self):
		self.assertEqual(
			contract.described(
				{
					"app": "example_rules",
					"interface": 1,
					"functions": ["proposals", "record_undo"],
					"later": 1,
				}
			),
			Status(True, 1, functions=frozenset({"proposals", "record_undo"})),
		)

	def test_functions_without_their_shape_are_ignored(self):
		for functions in ("record_undo", ["record_undo", 1], None):
			with self.subTest(functions=functions):
				self.assertEqual(
					contract.described({"app": "example_rules", "interface": 1, "functions": functions}),
					Status(True, 1),
				)

	def test_a_function_is_offered_as_the_provider_names_it_or_else_as_the_object_has_it(self):
		named = Status(True, 1, functions=frozenset({"record_undo"}))
		self.assertTrue(contract.offers(named, "record_undo", has_method=False))
		self.assertFalse(
			contract.offers(Status(True, 1, functions=frozenset()), "record_undo", has_method=True)
		)
		self.assertTrue(contract.offers(Status(True, 1), "record_undo", has_method=True))
		self.assertFalse(contract.offers(Status(True, 1), "record_undo", has_method=False))
		self.assertFalse(contract.offers(Status(False), "record_undo", has_method=True))

	def test_an_older_or_newer_provider_leaves_manual_operation_with_the_notice_of_both_interfaces(self):
		for interface in (0, 2):
			with self.subTest(interface=interface):
				status = contract.described({"app": " example_rules ", "interface": interface})
				self.assertEqual(
					status,
					Status(
						False, interface, Notice(contract.UNSUPPORTED, ("example_rules", str(interface), "1"))
					),
				)
				self.assertEqual(
					contract.UNSUPPORTED.format(*status.notice.values),
					f"The app example_rules speaks interface {interface} for rule proposals, this Bankbote knows 1: "
					"update one of the two apps. Until then, reconcile by hand.",
				)

	def test_a_description_without_its_shape_leaves_manual_operation_with_a_notice(self):
		for description in (
			None,
			"interface 1",
			{"app": "example_rules"},
			{"app": "example_rules", "interface": "1"},
			{"app": "example_rules", "interface": True},
			{"app": "", "interface": 1},
			{"app": 1, "interface": 1},
		):
			with self.subTest(description=description):
				self.assertEqual(
					contract.described(description), Status(False, notice=Notice(contract.NOT_DESCRIBED))
				)


class RowNamesTest(TestCase):
	def test_names_once_each_in_their_order(self):
		self.assertEqual(contract.row_names(["B", " A ", "B"]), ["B", "A"])
		self.assertEqual(contract.row_names(()), [])

	def test_anything_but_a_list_of_names_is_refused(self):
		for value in (None, "A", ["A", ""], ["A", 1], {"A": 1}):
			with self.subTest(value=value):
				self.assertIsNone(contract.row_names(value))

	def test_calls_of_at_most_200_names(self):
		names = [f"BT-{number}" for number in range(401)]
		self.assertEqual([len(chunk) for chunk in contract.chunks(names)], [200, 200, 1])
		self.assertEqual([name for chunk in contract.chunks(names) for name in chunk], names)
		self.assertEqual(contract.chunks([]), [])


class ProposalsAnswerTest(TestCase):
	def test_a_row_with_a_proposal_and_a_row_without_one(self):
		answer = {"ok": True, "rows": {"ACC-BTN-2026-00001": proposal(), "ACC-BTN-2026-00002": None}}
		self.assertEqual(
			contract.fit("proposals", answer, ["ACC-BTN-2026-00001", "ACC-BTN-2026-00002"]), answer
		)

	def test_a_proposal_without_a_voucher(self):
		value = proposal(voucher=None, no_voucher="The rule proposes no voucher.")
		answer = {"ok": True, "rows": {"ACC-BTN-2026-00001": value}}
		self.assertEqual(contract.fit("proposals", answer, ["ACC-BTN-2026-00001"]), answer)

	def test_a_voucher_without_totals(self):
		value = proposal()
		value["voucher"]["totals"] = None
		answer = {"ok": True, "rows": {"ACC-BTN-2026-00001": value}}
		self.assertEqual(contract.fit("proposals", answer, ["ACC-BTN-2026-00001"]), answer)

	def test_keys_the_interface_does_not_name_are_dropped(self):
		value = proposal(extra="more")
		value["rule"]["extra"] = 1
		value["voucher"]["lines"][0]["extra"] = 1
		answer = {"ok": True, "rows": {"ACC-BTN-2026-00001": value}, "extra": 1}
		self.assertEqual(
			contract.fit("proposals", answer, ["ACC-BTN-2026-00001"]),
			{"ok": True, "rows": {"ACC-BTN-2026-00001": proposal()}},
		)

	def test_tuples_are_read_as_lists(self):
		value = proposal(headline=("One.", "Two."))
		fitted = contract.fit(
			"proposals", {"ok": True, "rows": {"ACC-BTN-2026-00001": value}}, ["ACC-BTN-2026-00001"]
		)
		self.assertEqual(fitted["rows"]["ACC-BTN-2026-00001"]["headline"], ["One.", "Two."])

	def test_an_answer_that_does_not_have_the_shape_of_interface_1_does_not_fit(self):
		name = "ACC-BTN-2026-00001"

		def broken(change):
			value = proposal()
			change(value)
			return {"ok": True, "rows": {name: value}}

		cases = {
			"not a dict": "rows",
			"no ok": {"rows": {}},
			"ok is 1": {"ok": 1, "rows": {}},
			"rows is a list": {"ok": True, "rows": [name]},
			"a row not asked for": {"ok": True, "rows": {"ACC-BTN-2026-00009": None}},
			"another row's proposal": {"ok": True, "rows": {name: proposal("ACC-BTN-2026-00002")}},
			"proposal is a list": {"ok": True, "rows": {name: [1]}},
			"no decision": broken(lambda value: value.pop("decision")),
			"empty decision": broken(lambda value: value.update(decision=" ")),
			"generation 0": broken(lambda value: value.update(generation=0)),
			"generation true": broken(lambda value: value.update(generation=True)),
			"generation text": broken(lambda value: value.update(generation="1")),
			"rule version text": broken(lambda value: value["rule"].update(version="2")),
			"short digest": broken(lambda value: value.update(preview_digest="abc")),
			"upper-case digest": broken(lambda value: value.update(preview_digest="A" * 64)),
			"digest a number": broken(lambda value: value.update(preview_digest=1)),
			"headline a text": broken(lambda value: value.update(headline="One.")),
			"a reason a number": broken(lambda value: value.update(reasons=[1])),
			"voucher a text": broken(lambda value: value.update(voucher="Bank Entry")),
			"line without party": broken(lambda value: value["voucher"]["lines"][0].pop("party")),
			"totals a list": broken(lambda value: value["voucher"].update(totals=[])),
			"check group missing": broken(lambda value: value["checks"].pop("passed")),
			"check without text": broken(lambda value: value["checks"]["passed"][0].pop("text")),
			"allowed a text": broken(lambda value: value["actions"]["confirm"].update(allowed="yes")),
			"closed without a sentence": broken(
				lambda value: value["actions"]["reject"].update(message=None)
			),
			"closed without a reason": broken(lambda value: value["actions"]["reject"].update(reason=None)),
			"no reject action": broken(lambda value: value["actions"].pop("reject")),
		}
		for case, answer in cases.items():
			with self.subTest(case=case):
				self.assertIsNone(contract.fit("proposals", answer, [name]))

	def test_a_refusal_is_passed_on_with_its_code_and_sentence_also_an_unknown_code(self):
		for reason in ("too_many_rows", "a_code_of_a_later_version"):
			with self.subTest(reason=reason):
				answer = {"ok": False, "reason": reason, "message": "At most 200 rows.", "extra": 1}
				self.assertEqual(
					contract.fit("proposals", answer, []),
					{"ok": False, "reason": reason, "message": "At most 200 rows."},
				)

	def test_a_refusal_without_a_code_or_sentence_does_not_fit(self):
		for answer in (
			{"ok": False},
			{"ok": False, "reason": "", "message": "A sentence."},
			{"ok": False, "reason": "role_missing", "message": None},
		):
			with self.subTest(answer=answer):
				self.assertIsNone(contract.fit("confirm", answer))


class OtherAnswersTest(TestCase):
	def test_the_answers_of_confirm_reject_rule_draft_record_manual_and_record_undo(self):
		answers = {
			"confirm": {
				"ok": True,
				"decision": "DEC-1",
				"voucher": {"doctype": "Journal Entry", "name": "JV-1"},
			},
			"reject": {"ok": True, "decision": "DEC-1"},
			"rule_draft": {"ok": True, "rule": "bank.example-1", "notes": ["The IBAN is no condition."]},
			"record_manual": {"ok": True, "decision": "DEC-2", "created": False},
			"record_undo": {"ok": True, "decision": "DEC-3"},
		}
		for method, answer in answers.items():
			with self.subTest(method=method):
				self.assertEqual(contract.fit(method, {**copy.deepcopy(answer), "extra": 1}), answer)

	def test_answers_without_their_shape_do_not_fit(self):
		cases = (
			("confirm", {"ok": True, "decision": "DEC-1"}),
			(
				"confirm",
				{"ok": True, "decision": "DEC-1", "voucher": {"doctype": "Journal Entry", "name": ""}},
			),
			("reject", {"ok": True}),
			("reject", None),
			("rule_draft", {"ok": True, "rule": "bank.example-1", "notes": "none"}),
			("record_manual", {"ok": True, "decision": "DEC-2", "created": 1}),
			("record_manual", {"ok": True, "decision": "DEC-2"}),
			("record_undo", {"ok": True}),
			("record_undo", {"ok": True, "decision": ""}),
		)
		for method, answer in cases:
			with self.subTest(method=method, answer=answer):
				self.assertIsNone(contract.fit(method, answer))

	def test_record_manual_and_record_undo_never_answer_with_a_refusal(self):
		for method in ("record_manual", "record_undo"):
			with self.subTest(method=method):
				self.assertIsNone(
					contract.fit(method, {"ok": False, "reason": "row_not_found", "message": "Not found."})
				)

	def test_a_refusal_of_the_workbench_itself(self):
		self.assertEqual(
			contract.refusal(contract.PROVIDER_FAILED, "A sentence."),
			{"ok": False, "reason": "provider_failed", "message": "A sentence."},
		)


class ChosenReferencesTest(TestCase):
	def test_the_voucher_assigned_or_every_invoice_paid(self):
		self.assertEqual(
			contract.chosen_references("assign_voucher", {"doctype": "Payment Entry", "name": "PE-1"}),
			[{"doctype": "Payment Entry", "name": "PE-1"}],
		)
		self.assertEqual(
			contract.chosen_references(
				"pay_invoices",
				{
					"invoices": [
						{"doctype": "Sales Invoice", "name": "SINV-3"},
						{"doctype": "Sales Invoice", "name": "SINV-2"},
						{"doctype": "Sales Invoice", "name": "SINV-3"},
					]
				},
			),
			[{"doctype": "Sales Invoice", "name": "SINV-3"}, {"doctype": "Sales Invoice", "name": "SINV-2"}],
		)

	def test_no_candidate_for_a_posting_to_an_account_or_a_choice_without_its_shape(self):
		cases = (
			("bank_entry", {"account": "Rent - BN"}),
			("bank_fee", {}),
			("assign_voucher", None),
			("assign_voucher", {"doctype": "Payment Entry"}),
			("assign_voucher", {"doctype": " ", "name": "PE-1"}),
			("assign_voucher", {"doctype": "Payment Entry", "name": 1}),
			("pay_invoices", {"invoices": []}),
			("pay_invoices", {"invoices": "SINV-2"}),
			("pay_invoices", {"invoices": ["SINV-2"]}),
		)
		for kind, choice in cases:
			with self.subTest(kind=kind, choice=choice):
				self.assertEqual(contract.chosen_references(kind, choice), [])

	def test_an_invoice_without_its_shape_is_left_out(self):
		self.assertEqual(
			contract.chosen_references(
				"pay_invoices",
				{"invoices": [{"doctype": "Sales Invoice"}, {"doctype": "Sales Invoice", "name": "SINV-2"}]},
			),
			[{"doctype": "Sales Invoice", "name": "SINV-2"}],
		)


class ShownTest(TestCase):
	def test_the_candidates_with_rank_kind_reference_and_reasons_as_the_person_read_them(self):
		candidates = [
			candidate(1, name="SINV-1"),
			candidate(2, kind="voucher", doctype="Payment Entry", name="PE-1"),
			candidate(2, kind="transfer_leg", doctype="", name="", reasons=[]),
		]
		self.assertEqual(
			contract.shown(candidates, [{"doctype": "Payment Entry", "name": "PE-1"}], f" {DIGEST} ", german),
			{
				"candidates": [
					{
						"rank": 1,
						"kind": "invoice",
						"reference": {"doctype": "Sales Invoice", "name": "SINV-1"},
						"reasons": ["Rechnungsnummer SINV-1 steht im Text."],
					},
					{
						"rank": 2,
						"kind": "voucher",
						"reference": {"doctype": "Payment Entry", "name": "PE-1"},
						"reasons": ["Rechnungsnummer PE-1 steht im Text."],
					},
					{"rank": 2, "kind": "transfer_leg", "reference": None, "reasons": []},
				],
				"chosen": 1,
				"preview_digest": DIGEST,
			},
		)

	def test_no_chosen_candidate_for_a_posting_to_an_account_or_one_not_among_them(self):
		for chosen in (None, [], [{"doctype": "Sales Invoice", "name": "SINV-9"}]):
			with self.subTest(chosen=chosen):
				self.assertIsNone(contract.shown([candidate()], chosen, DIGEST, german)["chosen"])

	def test_a_single_reference_is_taken_as_a_list_of_one(self):
		self.assertEqual(
			contract.shown([candidate()], {"doctype": "Sales Invoice", "name": "SINV-1"}, DIGEST, german)[
				"chosen"
			],
			0,
		)

	def test_several_chosen_candidates_are_their_indexes_in_the_order_of_the_page(self):
		candidates = [candidate(number + 1, name=f"SINV-{number}") for number in range(4)]
		chosen = [
			{"doctype": "Sales Invoice", "name": "SINV-3"},
			{"doctype": "Sales Invoice", "name": "SINV-1"},
		]
		self.assertEqual(contract.shown(candidates, chosen, DIGEST, german)["chosen"], [1, 3])
		missing = [
			{"doctype": "Sales Invoice", "name": "SINV-1"},
			{"doctype": "Sales Invoice", "name": "SINV-9"},
		]
		self.assertEqual(contract.shown(candidates, missing, DIGEST, german)["chosen"], 1)

	def test_no_candidates(self):
		self.assertEqual(
			contract.shown([], None, DIGEST, german),
			{"candidates": [], "chosen": None, "preview_digest": DIGEST},
		)

	def test_at_most_50_candidates_keeping_the_chosen_one_at_the_last_place(self):
		candidates = [candidate(number + 1, name=f"SINV-{number}") for number in range(60)]
		first = contract.shown(candidates, [{"doctype": "Sales Invoice", "name": "SINV-3"}], DIGEST, german)
		self.assertEqual(len(first["candidates"]), 50)
		self.assertEqual(first["chosen"], 3)
		self.assertEqual(first["candidates"][-1]["reference"]["name"], "SINV-49")
		late = contract.shown(candidates, [{"doctype": "Sales Invoice", "name": "SINV-57"}], DIGEST, german)
		self.assertEqual(len(late["candidates"]), 50)
		self.assertEqual(late["chosen"], 49)
		self.assertEqual(late["candidates"][48]["reference"]["name"], "SINV-48")
		self.assertEqual(late["candidates"][49]["reference"]["name"], "SINV-57")

	def test_several_chosen_candidates_further_down_keep_their_places_in_the_order_of_the_page(self):
		candidates = [candidate(number + 1, name=f"SINV-{number}") for number in range(60)]
		chosen = [{"doctype": "Sales Invoice", "name": name} for name in ("SINV-58", "SINV-2", "SINV-55")]
		shown = contract.shown(candidates, chosen, DIGEST, german)
		names = [item["reference"]["name"] for item in shown["candidates"]]
		self.assertEqual(len(names), 50)
		self.assertEqual(names[-2:], ["SINV-55", "SINV-58"])
		self.assertEqual(names[47], "SINV-47")
		self.assertEqual(shown["chosen"], [2, 48, 49])

	def test_more_than_50_chosen_candidates_keep_the_first_50(self):
		candidates = [candidate(number + 1, name=f"SINV-{number}") for number in range(60)]
		chosen = [{"doctype": "Sales Invoice", "name": f"SINV-{number}"} for number in range(60)]
		shown = contract.shown(candidates, chosen, DIGEST, german)
		self.assertEqual(shown["chosen"], list(range(50)))
		self.assertEqual(shown["candidates"][-1]["reference"]["name"], "SINV-49")

	def test_at_most_20_reasons_each_at_most_500_characters_and_none_empty(self):
		reason = {"code": "x", "template": "{text}", "params": {"text": "x" * 600}}
		empty = {"code": "x", "template": "{text}", "params": {"text": "  "}}
		exact = {"code": "x", "template": "{text}", "params": {"text": "y" * 500}}
		(shown,) = contract.shown([candidate(reasons=[empty, exact] + [reason] * 25)], None, DIGEST, german)[
			"candidates"
		]
		self.assertEqual(len(shown["reasons"]), 20)
		self.assertEqual(shown["reasons"][0], "y" * 500)
		self.assertEqual(shown["reasons"][1], "x" * 499 + "…")
		self.assertTrue(all(0 < len(text) <= 500 for text in shown["reasons"]))

	def test_a_digest_the_workbench_got_wrong_is_raised(self):
		for digest in ("", "  ", "a" * 129, None):
			with self.subTest(digest=digest), self.assertRaisesRegex(ValueError, "preview_digest"):
				contract.shown([candidate()], None, digest, german)

	def test_a_candidate_the_workbench_got_wrong_is_raised(self):
		for wrong in (
			candidate(0),
			candidate(True),
			candidate("1"),
			candidate(kind="Invoice"),
			candidate(kind=1),
		):
			with self.subTest(candidate=wrong), self.assertRaisesRegex(ValueError, "candidates"):
				contract.shown([wrong], None, DIGEST, german)

	def test_every_kind_of_candidate_of_the_ranking_is_a_plain_name(self):
		from bankbote.reconciliation import ranking

		for kind in (ranking.INVOICE, ranking.VOUCHER, ranking.TRANSFER_LEG, ranking.SERVICE_PAIR):
			with self.subTest(kind=kind):
				self.assertEqual(
					contract.shown([candidate(kind=kind)], None, DIGEST, german)["candidates"][0]["kind"],
					kind,
				)
