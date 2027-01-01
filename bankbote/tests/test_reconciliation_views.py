"""The view models of the reconciliation page, without a bench: plain JSON data with exactly the documented keys."""

import dataclasses
import json
from datetime import date, timedelta
from decimal import Decimal
from typing import ClassVar
from unittest import TestCase

from bankbote import bank_transaction_fields
from bankbote.reconciliation import allocation, discount, facts, icons, ranking, transfers, views
from bankbote.reconciliation.cash_accounting import VatTransfer
from bankbote.reconciliation.facts import UNKNOWN, Settings, VatTransferPair
from bankbote.tests import discount_data as d
from bankbote.tests import reconciliation_data as data

SETTINGS = Settings(transit_account="1360 - Transit - EX", fee_account="4970 - Fees - EX")


def keys_of(view: str, value: dict, test: TestCase) -> None:
	"""The dict has exactly the keys of its view model, and so has every nested view model."""
	test.assertEqual(tuple(value), views.KEYS[view], view)
	for name, nested in views.NESTED[view].items():
		items = value[name] if isinstance(value[name], list) else [value[name]]
		for item in items:
			if item is not None:
				keys_of(nested, item, test)


class KeysTest(TestCase):
	def test_lists_the_keys_of_every_view_model(self):
		self.assertEqual(
			set(views.KEYS),
			{
				"list",
				"group",
				"row",
				"fact",
				"field",
				"sentence",
				"candidate",
				"kind",
				"detail",
				"preview",
				"line",
				"allocation",
				"check",
				"transit",
				"balance",
				"leg",
				"voucher",
				"attachment",
				"icon",
				"discount",
				"discount_part",
				"document_data",
				"data_party",
				"data_adjustment",
				"data_line",
				"data_vat",
				"data_totals",
				"data_account",
				"data_debit",
				"data_discount",
				"data_payment",
				"data_preceding",
				"data_difference",
			},
		)
		self.assertEqual(views.KEYS["fact"], ("known", "value"))
		self.assertEqual(views.KEYS["sentence"], ("code", "template", "params"))

	def test_the_key_list_is_json(self):
		self.assertEqual(json.loads(json.dumps(views.KEYS)), {k: list(v) for k, v in views.KEYS.items()})


class FactTest(TestCase):
	def test_unknown_is_not_known_and_empty_is_known(self):
		self.assertEqual(views.fact(UNKNOWN), {"known": False, "value": None})
		self.assertEqual(views.fact(""), {"known": True, "value": ""})
		self.assertEqual(views.fact("x"), {"known": True, "value": "x"})


class DuplicateTest(TestCase):
	def test_the_same_transaction_id_on_the_same_account(self):
		rows = [
			data.row(name="A", transaction_id="t-1"),
			data.row(name="B", transaction_id=" t-1 "),
			data.row(name="C", transaction_id="t-1", bank_account=data.SAVINGS.name),
			data.row(name="D", transaction_id="t-2"),
			data.row(name="E", transaction_id=""),
			data.row(name="F", transaction_id=""),
			data.row(name="G", transaction_id=UNKNOWN),
			data.row(name="H", transaction_id=UNKNOWN),
		]
		self.assertEqual(views.possible_duplicates(rows), frozenset({"A", "B"}))

	def test_from_the_names_accounts_and_transaction_ids_alone(self):
		entries = [
			("A", "Giro", "t-1"),
			("B", "Giro", "t-1 "),
			("C", "Savings", "t-1"),
			("D", "Giro", ""),
			("E", "Giro", ""),
			("F", "Giro", UNKNOWN),
		]
		self.assertEqual(views.duplicate_names(entries), frozenset({"A", "B"}))


class StateTest(TestCase):
	def test_states_in_their_order_of_precedence(self):
		cases = (
			(data.row(), False, "open"),
			(data.row(), True, "proposal"),
			(data.row(unallocated=100.0), False, "partly"),
			(data.row(unallocated=100.0), True, "proposal"),
			(data.row(reserved_by="ACC-PAY-2027-00009"), True, "reserved"),
			(data.row(reserved_by="ACC-PAY-2027-00009", hold_note=""), True, "held"),
			(data.row(unallocated=0, hold_note="ask"), True, "reconciled"),
		)
		for row, proposal, state in cases:
			with self.subTest(state=state):
				self.assertEqual(views.row_state(row, proposal=proposal), state)

	def test_the_group_of_a_state(self):
		self.assertEqual(views.row_group("open", has_candidates=True), "candidate_found")
		self.assertEqual(views.row_group("open", has_candidates=False), "nothing_found")
		for state in ("proposal", "partly", "reserved", "held"):
			with self.subTest(state=state):
				self.assertEqual(views.row_group(state, has_candidates=True), state)
		self.assertIsNone(views.row_group("reconciled", has_candidates=False))

	def test_the_actions_of_each_state_and_of_a_possible_duplicate(self):
		self.assertEqual(views.actions("open", duplicate=False), ["post", "hold", "draft"])
		self.assertEqual(views.actions("proposal", duplicate=False), ["confirm", "reject", "post"])
		self.assertEqual(views.actions("partly", duplicate=False), ["post", "undo"])
		self.assertEqual(views.actions("reserved", duplicate=False), ["open_draft"])
		self.assertEqual(views.actions("held", duplicate=False), ["release"])
		self.assertEqual(views.actions("reconciled", duplicate=False), ["undo"])
		self.assertEqual(views.actions("open", duplicate=True), ["settle_duplicate"])
		self.assertEqual(views.actions("reconciled", duplicate=True), ["undo"])


class GroupsTest(TestCase):
	def test_counts_every_group_in_a_fixed_order(self):
		found = views.groups(
			["nothing_found", "candidate_found", None, "held", "nothing_found"], with_proposals=False
		)
		self.assertEqual(
			found,
			[
				{"code": "candidate_found", "label": "Candidate found", "count": 1},
				{"code": "nothing_found", "label": "Nothing found", "count": 2},
				{"code": "partly", "label": "Partly reconciled", "count": 0},
				{"code": "reserved", "label": "Reserved by draft", "count": 0},
				{"code": "held", "label": "Put on hold", "count": 1},
			],
		)

	def test_the_group_of_proposals_comes_first_and_only_with_a_provider(self):
		found = views.groups(["proposal"], with_proposals=True)
		self.assertEqual(found[0], {"code": "proposal", "label": "Proposal of a rule", "count": 1})
		with self.assertRaises(ValueError):
			views.groups(["proposal"], with_proposals=False)

	def test_the_list(self):
		row = data.row()
		value = views.list_view(
			views.groups(["candidate_found"], with_proposals=False),
			[views.row_view(row, account=data.GIRO, proposal=False, duplicate=False)],
		)
		keys_of("list", value, self)
		json.dumps(value)
		self.assertEqual(value["notes"], [])

	def test_the_list_with_a_note(self):
		value = views.list_view([], [], [views.note("too_many_rows", total="612", limit="500")])
		keys_of("list", value, self)
		self.assertEqual(
			value["notes"],
			[
				{
					"code": "too_many_rows",
					"template": views.TEMPLATES["too_many_rows"],
					"params": {"total": "612", "limit": "500"},
				}
			],
		)

	def test_a_note_has_the_parameters_of_its_template(self):
		with self.assertRaises(ValueError):
			views.note("too_many_rows")


class RowViewTest(TestCase):
	def test_a_row_with_everything_known(self):
		row = data.row(
			reference_number="R-1",
			party_type="Customer",
			party="10001",
			fields=(("bankbote_end_to_end_id", "E2E-1"),),
		)
		value = views.row_view(row, account=data.GIRO, proposal=False, duplicate=False)
		keys_of("row", value, self)
		json.dumps(value)
		self.assertEqual(
			{key: value[key] for key in ("name", "bank_account", "date", "direction", "amount", "currency")},
			{
				"name": "ACC-BTN-2027-00001",
				"bank_account": "Giro - Example",
				"date": "2027-01-14",
				"direction": "in",
				"amount": "1190.00",
				"currency": "EUR",
			},
		)
		self.assertEqual((value["unallocated"], value["allocated"]), ("1190.00", "0.00"))
		self.assertEqual(value["iban"], {"known": True, "value": "DE60 1234 5678 0000 0000 03"})
		self.assertEqual(value["counterparty"], {"known": True, "value": "Example Customer"})
		self.assertEqual(value["suggested_party"], {"known": True, "value": "10001"})
		self.assertEqual(value["suggested_party_label"], {"known": True, "value": "10001"})
		self.assertEqual(
			(value["state"], value["state_label"], value["possible_duplicate"]),
			("open", "Not reconciled", False),
		)
		self.assertEqual(value["actions"], ["post", "hold", "draft"])
		self.assertEqual((value["held"], value["hold_note"], value["reserved_by"]), (False, "", ""))
		self.assertEqual(value["reserved_doctype"], "")
		self.assertEqual((value["payment_service"], value["service_fee"]), (False, False))
		self.assertEqual(
			[field["fieldname"] for field in value["fields"]], list(bank_transaction_fields.VALUE_FIELDS)
		)
		self.assertEqual(
			value["fields"][0],
			{
				"fieldname": "bankbote_end_to_end_id",
				"label": "End-to-End Reference",
				"kind": "text",
				"value": {"known": True, "value": "E2E-1"},
			},
		)
		self.assertEqual(value["fields"][1]["value"], {"known": False, "value": None})

	def test_the_suggested_party_is_named_with_its_id_behind_the_name_from_the_names_of_the_page(self):
		row = data.row(party_type="Supplier", party="70404")
		lookups = icons.Lookups(party_names={("Supplier", "70404"): "Example Parcel Ltd"})
		value = views.row_view(row, account=data.GIRO, proposal=False, duplicate=False, lookups=lookups)
		self.assertEqual(value["suggested_party"], {"known": True, "value": "70404"})
		self.assertEqual(
			value["suggested_party_label"], {"known": True, "value": "Example Parcel Ltd (70404)"}
		)

	def test_a_suggested_party_whose_name_is_its_id_or_that_is_gone_is_named_by_its_id(self):
		row = data.row(party_type="Supplier", party="70404")
		for names in ({("Supplier", "70404"): "70404"}, {}):
			with self.subTest(names=names):
				value = views.row_view(
					row,
					account=data.GIRO,
					proposal=False,
					duplicate=False,
					lookups=icons.Lookups(party_names=names),
				)
				self.assertEqual(value["suggested_party_label"], {"known": True, "value": "70404"})

	def test_no_suggested_party_has_an_empty_label(self):
		value = views.row_view(
			data.row(party_type="", party=""), account=data.GIRO, proposal=False, duplicate=False
		)
		self.assertEqual(value["suggested_party_label"], {"known": True, "value": ""})

	def test_unknown_is_not_known_never_empty(self):
		value = views.row_view(data.unknown_row(), account=None, proposal=False, duplicate=False)
		for name in (
			"counterparty",
			"iban",
			"description",
			"reference",
			"transaction_id",
			"transaction_type",
			"suggested_party_type",
			"suggested_party",
			"suggested_party_label",
		):
			with self.subTest(name=name):
				self.assertEqual(value[name], {"known": False, "value": None})
		self.assertEqual(value["direction"], "out")

	def test_an_empty_iban_stays_known_and_empty(self):
		value = views.row_view(
			data.row(counterparty_iban=" "), account=data.GIRO, proposal=False, duplicate=False
		)
		self.assertEqual(value["iban"], {"known": True, "value": ""})

	def test_a_held_a_reserved_and_a_duplicate_row(self):
		held = views.row_view(
			data.row(hold_note="ask the customer"), account=data.GIRO, proposal=False, duplicate=False
		)
		self.assertEqual(
			(held["state_label"], held["held"], held["hold_note"]), ("Put on hold", True, "ask the customer")
		)
		reserved = views.row_view(
			data.row(reserved_by="ACC-PAY-2027-00009"), account=data.GIRO, proposal=False, duplicate=False
		)
		self.assertEqual((reserved["state"], reserved["reserved_by"]), ("reserved", "ACC-PAY-2027-00009"))
		typed = views.row_view(
			data.row(reserved_by="ACC-PAY-2027-00009", reserved_doctype="Payment Entry"),
			account=data.GIRO,
			proposal=False,
			duplicate=False,
		)
		self.assertEqual(typed["reserved_doctype"], "Payment Entry")
		duplicate = views.row_view(data.row(), account=data.GIRO, proposal=False, duplicate=True)
		self.assertEqual(
			(duplicate["possible_duplicate"], duplicate["actions"]), (True, ["settle_duplicate"])
		)

	def test_a_fee_row_of_a_payment_service(self):
		row = data.row(
			bank_account=data.SERVICE.name,
			deposit=0,
			withdrawal=3.79,
			unallocated=3.79,
			transaction_type="T0006-fee",
		)
		value = views.row_view(row, account=data.SERVICE, proposal=False, duplicate=False)
		self.assertEqual((value["payment_service"], value["service_fee"]), (True, True))


class DetailTest(TestCase):
	def detail(
		self, row, ranked=(), notes=(), proposal=False, duplicate=False, account=data.GIRO, settings=SETTINGS
	):
		return views.detail_view(
			row,
			account=account,
			ranked=ranked,
			notes=notes,
			settings=settings,
			proposal=proposal,
			duplicate=duplicate,
		)

	def test_the_row_of_the_detail_is_marked_when_a_note_says_its_text_was_not_searched(self):
		note = ranking.reason(ranking.TEXT_NOT_SEARCHED, limit="2000")
		self.assertTrue(self.detail(data.row(), notes=(note,))["row"]["text_not_searched"])
		self.assertEqual(self.detail(data.row(), notes=(note,))["notes"][0]["code"], "text_not_searched")
		self.assertFalse(self.detail(data.row())["row"]["text_not_searched"])

	def test_a_candidate_carries_its_party_with_its_id_behind_its_name(self):
		row = data.row()
		for party_name, label in (("Example Customer", "Example Customer (10001)"), ("10001", "10001")):
			with self.subTest(party_name=party_name):
				ranked = ranking.candidates(
					row,
					invoices=[data.sales_invoice(party_name=party_name)],
					vouchers=[],
					parties=data.PARTIES,
					settings=SETTINGS,
				)
				self.assertEqual(self.detail(row, ranked)["candidates"][0]["party_label"], label)

	def test_candidates_with_rank_and_reasons_and_the_kinds_without_a_candidate(self):
		row = data.row()
		ranked = ranking.candidates(
			row,
			invoices=[data.sales_invoice(), data.sales_invoice(name="RE-2027-0001", outstanding=595.0)],
			vouchers=[],
			parties=data.PARTIES,
			settings=SETTINGS,
		)
		value = self.detail(row, ranked)
		keys_of("detail", value, self)
		json.dumps(value)
		first = value["candidates"][0]
		self.assertEqual(
			{
				key: first[key]
				for key in ("rank", "unique", "kind", "doctype", "name", "date", "amount", "party")
			},
			{
				"rank": 1,
				"unique": True,
				"kind": "invoice",
				"doctype": "Sales Invoice",
				"name": "RE-2027-0003",
				"date": "2027-01-02",
				"amount": "1190.00",
				"party": "10001",
			},
		)
		self.assertEqual(
			first["reasons"][0],
			{
				"code": "invoice_number_in_text",
				"template": "Invoice number {number} is in the description or reference.",
				"params": {"number": "RE-2027-0003"},
			},
		)
		self.assertFalse(value["not_unique"])
		self.assertEqual(
			[kind["code"] for kind in value["kinds"]], ["transfer_leg", "counter_account", "draft"]
		)
		self.assertEqual(value["notes"], [])

	def test_says_not_unique_when_the_first_rank_is_shared(self):
		row = data.row(description="")
		ranked = ranking.candidates(
			row,
			invoices=[
				data.sales_invoice(),
				data.sales_invoice(name="RE-2027-0001"),
			],
			vouchers=[],
			parties=data.PARTIES,
			settings=SETTINGS,
		)
		self.assertTrue(self.detail(row, ranked)["not_unique"])
		self.assertFalse(self.detail(row)["not_unique"])

	def test_a_withdrawal_offers_a_bank_fee_suggested_on_a_fee_row_of_a_payment_service(self):
		row = data.row(
			bank_account=data.SERVICE.name,
			deposit=0,
			withdrawal=3.79,
			unallocated=3.79,
			transaction_type="T0006-fee",
		)
		kinds = self.detail(row, account=data.SERVICE)["kinds"]
		self.assertEqual(
			kinds[0],
			{"code": "bank_fee", "label": "Bank fee", "available": True, "suggested": True, "reason": None},
		)
		self.assertFalse(
			self.detail(data.row(deposit=0, withdrawal=7.5, unallocated=7.5))["kinds"][0]["suggested"]
		)

	def test_a_kind_without_its_account_in_the_settings_says_why(self):
		row = data.row(deposit=0, withdrawal=7.5, unallocated=7.5)
		value = self.detail(row, settings=Settings())
		keys_of("detail", value, self)
		self.assertEqual(
			[
				(kind["code"], kind["available"], kind["reason"] and kind["reason"]["code"])
				for kind in value["kinds"]
			],
			[
				("bank_fee", False, "no_fee_account"),
				("transfer_leg", False, "no_transit_account"),
				("counter_account", True, None),
				("draft", True, None),
			],
		)

	def test_no_kinds_where_nothing_may_be_posted_and_notes_of_the_row(self):
		notes = transfers.find(
			data.row(counterparty_iban=data.SERVICE_IBAN),
			data.ACCOUNTS,
			[],
			Settings(payment_service_ibans=(data.SERVICE_IBAN,)),
		).notes
		value = self.detail(data.row(reserved_by="ACC-PAY-2027-00009"), notes=notes)
		self.assertEqual(value["kinds"], [])
		self.assertEqual([note["code"] for note in value["notes"]], ["counterpart_missing"])


class RowVersionTest(TestCase):
	def test_the_detail_carries_the_version_of_the_row_it_was_built_from(self):
		value = views.detail_view(
			data.row(),
			account=data.GIRO,
			ranked=(),
			notes=(),
			settings=SETTINGS,
			proposal=False,
			duplicate=False,
			row_version="2027-01-14 10:00:00.000001",
		)
		keys_of("detail", value, self)
		self.assertEqual(value["row_version"], "2027-01-14 10:00:00.000001")
		self.assertEqual(value["vouchers"], [])

	def test_the_detail_lists_the_vouchers_reconciled_with_the_row(self):
		value = views.detail_view(
			data.row(unallocated=0),
			account=data.GIRO,
			ranked=(),
			notes=(),
			settings=SETTINGS,
			proposal=False,
			duplicate=False,
			vouchers=[
				("Payment Entry", "ACC-PAY-2027-00005", 1000.0, False),
				("Journal Entry", "ACC-JV-2027-00001", 190.0, True),
			],
		)
		keys_of("detail", value, self)
		json.dumps(value)
		self.assertEqual(
			[
				{key: item[key] for key in ("doctype", "name", "amount", "created_here")}
				for item in value["vouchers"]
			],
			[
				{
					"doctype": "Payment Entry",
					"name": "ACC-PAY-2027-00005",
					"amount": "1000.00",
					"created_here": False,
				},
				{
					"doctype": "Journal Entry",
					"name": "ACC-JV-2027-00001",
					"amount": "190.00",
					"created_here": True,
				},
			],
		)


class PreviewTest(TestCase):
	def test_a_payment_to_two_invoices_with_credit_left(self):
		row = data.row(deposit=0, withdrawal=1000.0, unallocated=1000.0)
		invoices = [
			data.purchase_invoice(),
			data.purchase_invoice(name="ACC-PINV-2027-00012", outstanding=357.0),
		]
		value = views.payment_preview(row, allocation.allocate(row, invoices), data.GIRO)
		keys_of("preview", value, self)
		json.dumps(value)
		self.assertEqual(
			{
				key: value[key]
				for key in ("kind", "doctype", "posting_date", "reference_no", "reference_date")
			},
			{
				"kind": "payment",
				"doctype": "Payment Entry",
				"posting_date": "2027-01-14",
				"reference_no": "ACC-BTN-2027-00001",
				"reference_date": "2027-01-14",
			},
		)
		self.assertEqual(
			value["remark"],
			{
				"code": "remark",
				"template": "Bank reconciliation, bank transaction {bank_transaction}",
				"params": {"bank_transaction": "ACC-BTN-2027-00001"},
			},
		)
		self.assertEqual(
			value["lines"],
			[
				{
					"account": "1600 - Creditors - EX",
					"debit": "1000.00",
					"credit": "0.00",
					"party_type": "Supplier",
					"party": "70002",
					"party_label": "Example Supplier (70002)",
				},
				{
					"account": "1220 - Giro - EX",
					"debit": "0.00",
					"credit": "1000.00",
					"party_type": "",
					"party": "",
					"party_label": "",
				},
			],
		)
		self.assertEqual(
			(value["total_debit"], value["total_credit"], value["balanced"]), ("1000.00", "1000.00", True)
		)
		self.assertEqual(
			value["allocations"],
			[
				{
					"doctype": "Purchase Invoice",
					"invoice": "ACC-PINV-2027-00011",
					"outstanding": "595.00",
					"allocated": "595.00",
					"remainder": "0.00",
				},
				{
					"doctype": "Purchase Invoice",
					"invoice": "ACC-PINV-2027-00012",
					"outstanding": "357.00",
					"allocated": "357.00",
					"remainder": "0.00",
				},
			],
		)
		self.assertEqual(
			(value["party_type"], value["party"], value["unallocated"]), ("Supplier", "70002", "48.00")
		)
		self.assertEqual(value["party_label"], "Example Supplier (70002)")
		self.assertEqual(
			[(line["party"], line["party_label"]) for line in value["lines"]],
			[("70002", "Example Supplier (70002)"), ("", "")],
		)
		self.assertEqual(
			value["notes"],
			[
				{
					"code": "unallocated_credit",
					"template": "{amount} stays with {party} as unallocated credit.",
					"params": {"amount": "48.00", "party": "Example Supplier (70002)"},
				}
			],
		)

	def test_a_party_whose_name_is_its_id_is_named_by_its_id_alone(self):
		row = data.row(deposit=0, withdrawal=1000.0, unallocated=1000.0)
		invoices = [data.purchase_invoice(party_name="70002")]
		value = views.payment_preview(row, allocation.allocate(row, invoices), data.GIRO)
		self.assertEqual(value["party_label"], "70002")
		self.assertEqual(value["notes"][0]["params"]["party"], "70002")

	def test_a_received_partial_payment_says_what_stays_outstanding(self):
		row = data.row(unallocated=1000.0)
		value = views.payment_preview(row, allocation.allocate(row, [data.sales_invoice()]), data.GIRO)
		self.assertEqual(
			[(line["account"], line["debit"], line["credit"]) for line in value["lines"]],
			[("1220 - Giro - EX", "1000.00", "0.00"), ("1400 - Debtors - EX", "0.00", "1000.00")],
		)
		self.assertEqual(
			[(note["code"], note["params"]) for note in value["notes"]],
			[("invoice_stays_open", {"amount": "190.00", "invoice": "RE-2027-0003"})],
		)

	def test_an_exact_payment_says_that_the_invoices_add_up(self):
		row = data.row()
		value = views.payment_preview(row, allocation.allocate(row, [data.sales_invoice()]), data.GIRO)
		self.assertEqual([note["code"] for note in value["notes"]], ["selection_equals_amount"])

	def test_a_bank_entry_against_a_counter_account(self):
		row = data.row(deposit=0, withdrawal=7.5, unallocated=7.5)
		value = views.bank_entry_preview(row, data.GIRO, kind="bank_fee", counter_account="4970 - Fees - EX")
		keys_of("preview", value, self)
		self.assertEqual((value["kind"], value["doctype"]), ("bank_fee", "Journal Entry"))
		self.assertEqual(
			[(line["account"], line["debit"], line["credit"]) for line in value["lines"]],
			[("4970 - Fees - EX", "7.50", "0.00"), ("1220 - Giro - EX", "0.00", "7.50")],
		)
		self.assertEqual((value["allocations"], value["notes"], value["unallocated"]), ([], [], "0.00"))
		self.assertEqual((value["party_type"], value["party"]), ("", ""))

	def test_a_deposit_on_the_transit_account_is_a_transfer_leg(self):
		row = data.row(unallocated=500.0, deposit=500.0)
		value = views.bank_entry_preview(
			row, data.SAVINGS, kind="transfer_leg", counter_account="1360 - Transit - EX"
		)
		self.assertEqual(
			[(line["account"], line["debit"], line["credit"]) for line in value["lines"]],
			[("1230 - Savings - EX", "500.00", "0.00"), ("1360 - Transit - EX", "0.00", "500.00")],
		)

	def test_a_bank_entry_needs_a_counter_account_and_a_kind_of_its_own(self):
		row = data.row()
		with self.assertRaises(ValueError):
			views.bank_entry_preview(row, data.GIRO, kind="bank_fee", counter_account="")
		with self.assertRaises(ValueError):
			views.bank_entry_preview(row, data.GIRO, kind="payment", counter_account="4970 - Fees - EX")

	def test_the_totals_are_exact(self):
		row = data.row(deposit=0.3, unallocated=0.3)
		invoices = [
			data.sales_invoice(outstanding=0.1),
			data.sales_invoice(name="RE-2027-0004", outstanding=0.2),
		]
		value = views.payment_preview(row, allocation.allocate(row, invoices), data.GIRO)
		self.assertEqual(
			(value["total_debit"], value["total_credit"], value["balanced"]), ("0.30", "0.30", True)
		)

	def test_a_bank_entry_with_the_persons_remark(self):
		row = data.row(deposit=0, withdrawal=20.0, unallocated=20.0)
		value = views.bank_entry_preview(
			row, data.GIRO, kind="counter_account", counter_account="4980 - Other - EX", user_remark=" Rent "
		)
		self.assertEqual(value["user_remark"], "Rent")
		self.assertEqual(value["voucher_name"], "")

	def test_a_transfer_leg_names_the_other_leg(self):
		row = data.row(deposit=0, withdrawal=500.0, unallocated=500.0)
		value = views.bank_entry_preview(
			row,
			data.GIRO,
			kind="transfer_leg",
			counter_account="1360 - Transit - EX",
			counter_row="ACC-BTN-2027-00011",
		)
		self.assertEqual(
			[(note["code"], note["params"]) for note in value["notes"]],
			[("counter_leg", {"bank_transaction": "ACC-BTN-2027-00011"})],
		)


class AssignmentPreviewTest(TestCase):
	def test_a_voucher_that_settles_the_row(self):
		value = views.assignment_preview(data.row(), data.payment(), 1190.0)
		keys_of("preview", value, self)
		json.dumps(value)
		self.assertEqual(
			{
				key: value[key]
				for key in ("kind", "doctype", "voucher_name", "posting_date", "party_type", "party")
			},
			{
				"kind": "assign_voucher",
				"doctype": "Payment Entry",
				"voucher_name": "ACC-PAY-2027-00005",
				"posting_date": "2027-01-13",
				"party_type": "Customer",
				"party": "10001",
			},
		)
		self.assertEqual(value["party_label"], "Example Customer (10001)")
		self.assertEqual(value["lines"], [])
		self.assertEqual(
			value["allocations"],
			[
				{
					"doctype": "Payment Entry",
					"invoice": "ACC-PAY-2027-00005",
					"outstanding": "1190.00",
					"allocated": "1190.00",
					"remainder": "0.00",
				}
			],
		)
		self.assertEqual((value["unallocated"], value["notes"]), ("0.00", []))

	def test_a_voucher_larger_than_the_row_keeps_the_rest(self):
		value = views.assignment_preview(data.row(unallocated=1000.0), data.payment(), 1190.0)
		self.assertEqual(value["allocations"][0]["allocated"], "1000.00")
		self.assertEqual(
			[(note["code"], note["params"]) for note in value["notes"]],
			[("voucher_stays_open", {"amount": "190.00", "voucher": "ACC-PAY-2027-00005"})],
		)

	def test_a_voucher_smaller_than_the_row_leaves_the_row_open(self):
		value = views.assignment_preview(data.row(), data.payment(), 1000.0)
		self.assertEqual(value["unallocated"], "190.00")
		self.assertEqual(
			[(note["code"], note["params"]) for note in value["notes"]],
			[("row_stays_open", {"amount": "190.00"})],
		)

	def test_a_voucher_without_anything_left_to_allocate_is_refused(self):
		with self.assertRaises(ValueError):
			views.assignment_preview(data.row(), data.payment(), 0)


class ChecksTest(TestCase):
	def test_a_passed_and_a_failed_check(self):
		passed = views.check("period", "period_open", date="2027-01-14")
		failed = views.check("row", "row_held")
		keys_of("check", passed, self)
		self.assertEqual(
			passed,
			{
				"code": "period",
				"passed": True,
				"sentence": {
					"code": "period_open",
					"template": "The bank date {date} is in an open period.",
					"params": {"date": "2027-01-14"},
				},
			},
		)
		self.assertFalse(failed["passed"])

	def test_every_outcome_belongs_to_its_check(self):
		for name, codes in views.CHECKS.items():
			for code in codes:
				with self.subTest(code=code):
					params = dict.fromkeys(views.placeholders(views.TEMPLATES[code]), "x")
					self.assertEqual(views.check(name, code, **params)["code"], name)
		with self.assertRaises(ValueError):
			views.check("row", "period_open", date="2027-01-14")
		with self.assertRaises(ValueError):
			views.check("row", "row_reserved")

	def test_the_check_of_the_transfer_of_output_tax_names_the_voucher_and_the_invoice(self):
		carried = views.check("vat_transfer", "vat_transfer_carried", voucher="ACC-PAY-2027-00001")
		missing = views.check(
			"vat_transfer", "vat_transfer_missing", voucher="ACC-JV-2027-00001", invoice="RE-2027-0003"
		)
		self.assertEqual(
			views.CHECKS["vat_transfer"],
			(
				"vat_transfer_carried",
				"vat_transfer_missing",
				"vat_transfer_no_pairs",
				"vat_transfer_unmerged",
				"vat_transfer_date_differs",
				"vat_transfer_no_bank_date",
				"vat_transfer_refused",
				"vat_transfer_no_invoice",
				"vat_transfer_unallocated",
				"vat_transfer_journal_customer",
				"vat_transfer_taxation_unknown",
				"vat_transfer_app_too_old",
				"vat_transfer_app_failed",
			),
		)
		self.assertEqual(
			carried,
			{
				"code": "vat_transfer",
				"passed": True,
				"sentence": {
					"code": "vat_transfer_carried",
					"template": "{voucher} carries the transfer of the output tax of the sales invoices it settles.",
					"params": {"voucher": "ACC-PAY-2027-00001"},
				},
			},
		)
		self.assertEqual(
			missing,
			{
				"code": "vat_transfer",
				"passed": False,
				"sentence": {
					"code": "vat_transfer_missing",
					"template": "{voucher} settles invoice {invoice} but does not carry the transfer of its output "
					"tax from not yet due to due, which a company taxed on payments received books with each "
					"payment. Book the payment with the workbench, or correct the voucher, before you assign it.",
					"params": {"voucher": "ACC-JV-2027-00001", "invoice": "RE-2027-0003"},
				},
			},
		)
		for code in views.CHECKS["vat_transfer"]:
			with self.subTest(code=code):
				self.assertIn(views.TEMPLATES[code], views.TEXTS)

	def test_the_check_fails_without_vat_transfer_accounts_and_says_to_enter_or_propose_them(self):
		no_pairs = views.check(
			"vat_transfer", "vat_transfer_no_pairs", voucher="ACC-PAY-2027-00001", invoice="RE-2027-0003"
		)
		self.assertEqual(
			no_pairs,
			{
				"code": "vat_transfer",
				"passed": False,
				"sentence": {
					"code": "vat_transfer_no_pairs",
					"template": "{voucher} settles invoice {invoice}, whose output tax a company taxed on payments "
					"received transfers from not yet due to due with each payment, but the Reconciliation Settings "
					"have no VAT transfer accounts. Enter the VAT transfer accounts in the Reconciliation Settings, "
					"or let Propose VAT transfer accounts propose them, before you assign it.",
					"params": {"voucher": "ACC-PAY-2027-00001", "invoice": "RE-2027-0003"},
				},
			},
		)
		self.assertIn(views.TEMPLATES["vat_transfer_no_pairs"], views.TEXTS)

	def test_the_check_fails_for_counter_lines_of_their_own_and_says_to_merge_and_book_again(self):
		unmerged = views.check(
			"vat_transfer", "vat_transfer_unmerged", voucher="ACC-PAY-2027-00001", account="1200 - Giro - EX"
		)
		self.assertEqual(
			unmerged,
			{
				"code": "vat_transfer",
				"passed": False,
				"sentence": {
					"code": "vat_transfer_unmerged",
					"template": "{voucher} carries the transfer of the output tax, but ERPNext booked the counter "
					"lines of its rows on {account} as lines of their own, which the bank reconciliation adds to "
					"the payment, so the voucher would stay open for more than it moves. Tick Merge similar "
					"Account Heads in the Accounts Settings, then cancel the voucher and book it again before you "
					"assign it.",
					"params": {"voucher": "ACC-PAY-2027-00001", "account": "1200 - Giro - EX"},
				},
			},
		)
		self.assertIn(views.TEMPLATES["vat_transfer_unmerged"], views.TEXTS)

	def test_the_check_fails_for_a_voucher_not_dated_on_the_bank_date_and_says_why(self):
		"""The tax becomes due in the period in which the payment is received, and the workbench books the transfer on
		the bank date: a voucher dated on another day, or one whose bank date is not known, carries the right amounts
		in the wrong period or in none known."""
		differs = views.check(
			"vat_transfer",
			"vat_transfer_date_differs",
			voucher="ACC-PAY-2027-00001",
			posting_date="2027-02-01",
			bank_date="2027-01-29",
		)
		unknown = views.check("vat_transfer", "vat_transfer_no_bank_date", voucher="ACC-PAY-2027-00001")
		self.assertEqual(
			differs,
			{
				"code": "vat_transfer",
				"passed": False,
				"sentence": {
					"code": "vat_transfer_date_differs",
					"template": "{voucher} carries the transfer of the output tax, but is dated {posting_date} and the "
					"bank transaction {bank_date}. The tax is due in the period in which the payment is received, and "
					"the workbench books the transfer on the bank date (§ 13 (1) no. 1 (b) UStG). Cancel the voucher "
					"and book it again on the bank date, or book the payment with the workbench, before you assign it.",
					"params": {
						"voucher": "ACC-PAY-2027-00001",
						"posting_date": "2027-02-01",
						"bank_date": "2027-01-29",
					},
				},
			},
		)
		self.assertEqual(
			unknown,
			{
				"code": "vat_transfer",
				"passed": False,
				"sentence": {
					"code": "vat_transfer_no_bank_date",
					"template": "{voucher} carries the transfer of the output tax, but is not reconciled with a bank "
					"transaction, or with bank transactions of different dates, so the day the payment was received, "
					"on which the transfer is booked, is not known. Book the payment with the workbench.",
					"params": {"voucher": "ACC-PAY-2027-00001"},
				},
			},
		)
		self.assertIn(views.TEMPLATES["vat_transfer_date_differs"], views.TEXTS)
		self.assertIn(views.TEMPLATES["vat_transfer_no_bank_date"], views.TEXTS)

	def test_the_check_fails_for_a_case_the_workbench_books_no_transfer_for_and_says_where_it_is_reconciled(
		self,
	):
		"""A voucher for a case the rule refuses cannot be made to pass, so the sentence does not send the person back
		to the workbench or to a corrected voucher."""
		refused = views.check(
			"vat_transfer", "vat_transfer_refused", voucher="ACC-PAY-2027-00001", invoice="RE-2027-0003"
		)
		self.assertEqual(
			refused,
			{
				"code": "vat_transfer",
				"passed": False,
				"sentence": {
					"code": "vat_transfer_refused",
					"template": "{voucher} settles invoice {invoice} in a case for which the workbench books no "
					"transfer of output tax, so it takes no such voucher either. The preview of a payment of the "
					"invoice says why and what to do; a payment the workbench does not book is reconciled in "
					"ERPNext's Bank Reconciliation Tool.",
					"params": {"voucher": "ACC-PAY-2027-00001", "invoice": "RE-2027-0003"},
				},
			},
		)
		self.assertIn(views.TEMPLATES["vat_transfer_refused"], views.TEXTS)

	def test_the_check_fails_for_what_a_customer_pays_beside_its_invoices_and_says_where_it_is_reconciled(
		self,
	):
		for code, more in (
			("vat_transfer_no_invoice", {}),
			("vat_transfer_unallocated", {"invoice": "RE-2027-0003"}),
			("vat_transfer_journal_customer", {"account": "1400 - Receivables - EX"}),
		):
			with self.subTest(code=code):
				params = {"voucher": "ACC-PAY-2027-00001"} | more
				check = views.check("vat_transfer", code, **params)
				self.assertEqual((check["passed"], check["sentence"]["params"]), (False, params))
				template = check["sentence"]["template"]
				self.assertTrue(template.format(**params).startswith("ACC-PAY-2027-00001 "))
				self.assertIn("Bank Reconciliation Tool", template)
				self.assertIn(template, views.TEXTS)

	def test_the_check_fails_while_erp_germany_does_not_say_how_the_company_is_taxed(self):
		for code, more in (
			("vat_transfer_taxation_unknown", {"date": "2027-01-14"}),
			("vat_transfer_app_too_old", {}),
			("vat_transfer_app_failed", {}),
		):
			with self.subTest(code=code):
				params = {"voucher": "ACC-PAY-2027-00001", "invoice": "RE-2027-0003"} | more
				check = views.check("vat_transfer", code, **params)
				self.assertEqual((check["passed"], check["sentence"]["params"]), (False, params))
				self.assertIn("ERP-Germany", check["sentence"]["template"])
				self.assertIn(views.TEMPLATES[code], views.TEXTS)

	def test_the_shown_preview_carries_checks_and_a_digest_of_the_voucher(self):
		row = data.row(deposit=0, withdrawal=7.5, unallocated=7.5)
		preview = views.bank_entry_preview(
			row, data.GIRO, kind="bank_fee", counter_account="4970 - Fees - EX"
		)
		checks = [views.check("row", "row_free"), views.check("row", "row_held")]
		value = views.shown(preview, checks)
		keys_of("preview", value, self)
		self.assertEqual(value["checks"], checks)
		self.assertEqual(len(value["preview_digest"]), 64)
		self.assertEqual(value["preview_digest"], views.digest(preview))
		self.assertEqual(value["preview_digest"], views.digest(value))
		self.assertEqual(views.digest(views.shown(preview, [])), value["preview_digest"])
		other = views.bank_entry_preview(row, data.GIRO, kind="bank_fee", counter_account="4980 - Other - EX")
		self.assertNotEqual(views.digest(other), value["preview_digest"])
		self.assertEqual(views.failed(value), [checks[1]])
		self.assertEqual(views.failed(views.shown(preview, checks[:1])), [])


class TransitViewTest(TestCase):
	def test_the_balance_per_currency_and_the_open_legs(self):
		legs = (
			transfers.Leg(
				voucher="ACC-JV-2027-00003",
				bank_transaction="ACC-BTN-2027-00010",
				bank_account=data.GIRO.name,
				date=date(2027, 1, 14),
				direction="in",
				amount=500.0,
				currency="EUR",
			),
		)
		value = views.transit_view(
			"1360 - Transit - EX",
			{"USD": -0.1, "EUR": 500.0},
			legs,
			[views.note("too_many_legs", limit="500")],
		)
		keys_of("transit", value, self)
		json.dumps(value)
		self.assertEqual(value["account"], "1360 - Transit - EX")
		self.assertEqual(
			value["balances"],
			[{"currency": "EUR", "balance": "500.00"}, {"currency": "USD", "balance": "-0.10"}],
		)
		self.assertEqual(
			value["open_legs"],
			[
				{
					"voucher": "ACC-JV-2027-00003",
					"bank_transaction": "ACC-BTN-2027-00010",
					"bank_account": data.GIRO.name,
					"date": "2027-01-14",
					"direction": "in",
					"amount": "500.00",
					"currency": "EUR",
				}
			],
		)
		self.assertEqual([note["code"] for note in value["notes"]], ["too_many_legs"])

	def test_without_a_transit_account(self):
		value = views.transit_view("", {}, (), [views.note("no_transit_account")])
		self.assertEqual((value["account"], value["balances"], value["open_legs"]), ("", [], []))


class DeterminismTest(TestCase):
	def test_the_same_input_gives_the_same_view(self):
		row = data.row()
		ranked = ranking.candidates(
			row, invoices=[data.sales_invoice()], vouchers=[], parties=data.PARTIES, settings=SETTINGS
		)

		def build() -> str:
			return json.dumps(
				views.detail_view(
					row,
					account=data.GIRO,
					ranked=ranked,
					notes=(),
					settings=SETTINGS,
					proposal=False,
					duplicate=False,
				)
			)

		self.assertEqual(build(), build())


class TextsTest(TestCase):
	def test_lists_every_label_and_template(self):
		for text in (
			"Not known",
			"Not unique",
			"Possible duplicate",
			"Outstanding amount",
			"Not reconciled",
			"Fully reconciled",
			"Bank fee",
			"No transit account is set in the Reconciliation Settings.",
			"Bank reconciliation, bank transaction {bank_transaction}",
		):
			with self.subTest(text=text):
				self.assertIn(text, views.TEXTS)
		self.assertEqual(len(views.TEXTS), len(set(views.TEXTS)))

	def test_the_view_models_are_frozen_dataclasses(self):
		self.assertTrue(all(dataclasses.is_dataclass(model) for model in views.MODELS.values()))
		self.assertEqual(set(views.MODELS), set(views.KEYS))


def discounted_preview(row, invoices, settings=d.SKR03) -> dict:
	settlement = discount.settle(row, invoices, settings)
	return views.payment_preview(
		row,
		settlement.allocation,
		data.GIRO,
		discounts=settlement.discounts,
		refusals=settlement.refusals,
	)


def booked(value: dict) -> list[tuple[str, str, str]]:
	return [(line["account"], line["debit"], line["credit"]) for line in value["lines"]]


class DiscountPreviewTest(TestCase):
	def test_example_1_shows_the_deduction_lines_and_the_month_of_the_tax_correction(self):
		value = discounted_preview(d.deposit(1166.20), [d.sale_19()])
		keys_of("preview", value, self)
		json.dumps(value)
		self.assertEqual(
			booked(value),
			[
				("1220 - Giro - EX", "1166.20", "0.00"),
				(d.GRANTED_19, "20.00", "0.00"),
				(d.OUTPUT_19, "3.80", "0.00"),
				("1400 - Debtors - EX", "0.00", "1190.00"),
			],
		)
		self.assertEqual([line["party"] for line in value["lines"]], ["", "", "", "10001"])
		self.assertEqual(
			(value["total_debit"], value["total_credit"], value["balanced"]), ("1190.00", "1190.00", True)
		)
		self.assertEqual(
			value["allocations"],
			[
				{
					"doctype": "Sales Invoice",
					"invoice": "RE-2027-0003",
					"outstanding": "1190.00",
					"allocated": "1166.20",
					"remainder": "0.00",
				}
			],
		)
		self.assertEqual(
			value["discounts"],
			[
				{
					"invoice": "RE-2027-0003",
					"amount": "23.80",
					"until": "2027-01-12",
					"after_period": False,
					"parts": [
						{
							"account": d.GRANTED_19,
							"tax_accounts": [d.OUTPUT_19],
							"rate": "19.00",
							"amount": "23.80",
							"net": "20.00",
							"tax": "3.80",
						}
					],
				}
			],
		)
		self.assertEqual(
			value["notes"],
			[
				{
					"code": "discount_settles",
					"template": "The amount settles the selected invoices with the early payment discount.",
					"params": {},
				},
				{
					"code": "discount_tax_month",
					"template": "The tax on the early payment discount is corrected in {month} "
					"(§ 17 (1) sentence 8 UStG).",
					"params": {"month": "01/2027"},
				},
			],
		)

	def test_example_4_a_payment_made_lists_the_debit_lines_first(self):
		value = discounted_preview(d.withdrawal(980.0), [d.reverse_charge()])
		self.assertEqual(
			booked(value),
			[
				("1600 - Creditors - EX", "1000.00", "0.00"),
				(d.OUTPUT_13B, "3.80", "0.00"),
				("1220 - Giro - EX", "0.00", "980.00"),
				(d.CONSTRUCTION, "0.00", "20.00"),
				(d.INPUT_13B, "0.00", "3.80"),
			],
		)
		self.assertTrue(value["balanced"])
		(part,) = value["discounts"][0]["parts"]
		self.assertEqual(
			(part["account"], part["tax_accounts"], part["net"], part["tax"]),
			(d.CONSTRUCTION, [d.INPUT_13B, d.OUTPUT_13B], "20.00", "3.80"),
		)

	def test_example_3_shows_each_rate_as_a_part(self):
		value = discounted_preview(d.deposit(897.68), [d.sale_19_and_7()])
		self.assertEqual(
			[
				(p["account"], p["rate"], p["amount"], p["net"], p["tax"])
				for p in value["discounts"][0]["parts"]
			],
			[
				(d.GRANTED_19, "19.00", "11.90", "10.00", "1.90"),
				(d.GRANTED_7, "7.00", "6.42", "6.00", "0.42"),
			],
		)

	def test_t13_after_the_period_the_preview_says_why_there_is_no_discount(self):
		row = d.deposit(1166.20, date=d.UNTIL + timedelta(days=1))
		value = discounted_preview(row, [d.sale_19()])
		self.assertEqual(value["discounts"], [])
		self.assertEqual(
			booked(value),
			[("1220 - Giro - EX", "1166.20", "0.00"), ("1400 - Debtors - EX", "0.00", "1166.20")],
		)
		self.assertEqual(
			[(note["code"], note["params"]) for note in value["notes"]],
			[
				("invoice_stays_open", {"amount": "23.80", "invoice": "RE-2027-0003"}),
				(
					"discount_period_ended_offered",
					{"invoice": "RE-2027-0003", "date": "2027-01-12", "discount": "23.80"},
				),
			],
		)
		self.assertEqual(value["notes"][1]["template"], discount.TEMPLATES["discount_period_ended_offered"])

	def test_a_discount_taken_after_its_period_says_so_in_the_discount_and_in_a_note(self):
		row = d.deposit(1166.20, date=d.UNTIL + timedelta(days=5))
		settlement = discount.settle(row, [d.sale_19()], d.SKR03, late=frozenset({"RE-2027-0003"}))
		value = views.payment_preview(
			row,
			settlement.allocation,
			data.GIRO,
			discounts=settlement.discounts,
			refusals=settlement.refusals,
		)
		keys_of("preview", value, self)
		self.assertEqual(
			[
				(item["invoice"], item["amount"], item["until"], item["after_period"])
				for item in value["discounts"]
			],
			[("RE-2027-0003", "23.80", "2027-01-12", True)],
		)
		self.assertEqual(
			[(note["code"], note["params"]) for note in value["notes"]],
			[
				("discount_settles", {}),
				("discount_after_period", {"invoice": "RE-2027-0003", "date": "2027-01-12"}),
				("discount_tax_month", {"month": "01/2027"}),
			],
		)
		self.assertEqual(
			value["notes"][1]["template"],
			"The early payment discount of invoice {invoice} ran until {date}; it is taken because you said the "
			"other party accepts it.",
		)

	def test_after_the_period_the_preview_offers_the_discount_as_a_note_to_decide_on(self):
		row = d.deposit(1166.20, date=d.UNTIL + timedelta(days=5))
		value = discounted_preview(row, [d.sale_19()])
		self.assertEqual(value["discounts"], [])
		self.assertEqual(
			[(note["code"], note["params"]) for note in value["notes"]],
			[
				("invoice_stays_open", {"amount": "23.80", "invoice": "RE-2027-0003"}),
				(
					"discount_period_ended_offered",
					{"invoice": "RE-2027-0003", "date": "2027-01-12", "discount": "23.80"},
				),
			],
		)

	def test_a_preview_without_discounts_has_an_empty_list(self):
		row = data.row()
		value = views.payment_preview(row, allocation.allocate(row, [data.sales_invoice()]), data.GIRO)
		self.assertEqual(value["discounts"], [])

	def test_every_new_text_is_a_text_to_translate(self):
		for code in (views.DISCOUNT_SETTLES, views.DISCOUNT_TAX_MONTH, views.DISCOUNT_AFTER_PERIOD):
			with self.subTest(code=code):
				self.assertIn(views.TEMPLATES[code], views.TEXTS)


class DiscountNoteTest(TestCase):
	def test_too_many_invoices_for_the_reason_of_an_early_payment_discount_is_a_note_of_the_list(self):
		self.assertEqual(
			views.note(views.TOO_MANY_DISCOUNTS, limit="100"),
			{
				"code": "too_many_discounts",
				"template": "More than {limit} open invoices match an amount less an early payment discount; "
				"the reason is given only for the first {limit}. Narrow the date range.",
				"params": {"limit": "100"},
			},
		)


NOT_DUE_19 = "1766 - Output tax not yet due 19 % - EX"
DUE_19 = "1776 - Output tax 19 % - EX"
NOT_DUE_7 = "1761 - Output tax not yet due 7 % - EX"
DUE_7 = "1771 - Output tax 7 % - EX"
PAIR_19 = VatTransferPair(NOT_DUE_19, DUE_19, Decimal(19))
PAIR_7 = VatTransferPair(NOT_DUE_7, DUE_7, Decimal(7))
GIRO_ACCOUNT = "1220 - Giro - EX"


def transferred_preview(amount: float, invoices, transfers) -> dict:
	row = data.row(deposit=amount, unallocated=amount)
	return views.payment_preview(row, allocation.allocate(row, invoices), data.GIRO, vat_transfers=transfers)


def transfer_note(transfer: VatTransfer) -> dict:
	return {
		"code": "vat_transfer",
		"template": "{amount} of the tax of invoice {invoice} at {rate} % is due with this payment and is "
		"transferred from {not_due} to {due} (§ 13 (1) no. 1 (b) UStG).",
		"params": {
			"amount": f"{transfer.amount:.2f}",
			"invoice": transfer.invoice,
			"rate": f"{transfer.pair.rate.normalize():f}",
			"not_due": transfer.pair.not_due,
			"due": transfer.pair.due,
		},
	}


BANK_PAIR_NOTE = {
	"code": "vat_transfer_bank_pair",
	"template": "Each transfer of tax adds a debit and a credit of the same amount on {account}, which cancel out: "
	"ERPNext books the counter line of every tax row of a payment on its bank account.",
	"params": {"account": GIRO_ACCOUNT},
}


class VatTransferPreviewTest(TestCase):
	"""The preview of a payment to sales invoices of a company taxed on payments received shows the transfer of
	their tax as lines of the voucher and sentences; the digest covers both (docs/reconciliation.md)."""

	def test_a_full_payment_shows_the_pair_and_the_counter_lines_on_the_bank_account(self):
		transfer = VatTransfer("RE-2027-0003", PAIR_19, Decimal("190.00"))
		value = transferred_preview(1190.0, [data.sales_invoice()], (transfer,))
		keys_of("preview", value, self)
		json.dumps(value)
		self.assertEqual(
			booked(value),
			[
				(GIRO_ACCOUNT, "1190.00", "0.00"),
				(NOT_DUE_19, "190.00", "0.00"),
				(GIRO_ACCOUNT, "190.00", "0.00"),
				("1400 - Debtors - EX", "0.00", "1190.00"),
				(DUE_19, "0.00", "190.00"),
				(GIRO_ACCOUNT, "0.00", "190.00"),
			],
		)
		self.assertEqual([line["party"] for line in value["lines"]], ["", "", "", "10001", "", ""])
		self.assertEqual(
			(value["total_debit"], value["total_credit"], value["balanced"]), ("1570.00", "1570.00", True)
		)
		self.assertEqual(
			value["notes"],
			[
				{
					"code": "selection_equals_amount",
					"template": "The selected invoices add up to the amount.",
					"params": {},
				},
				transfer_note(transfer),
				BANK_PAIR_NOTE,
			],
		)
		self.assertEqual(value["discounts"], [])

	def test_the_lines_of_a_pair_add_up_its_invoices_and_the_bank_keeps_one_line_per_row(self):
		first = data.sales_invoice(name="RE-1", outstanding=1190.0)
		second = data.sales_invoice(name="RE-2", outstanding=630.0)
		transfers = (
			VatTransfer("RE-1", PAIR_19, Decimal("190.00")),
			VatTransfer("RE-2", PAIR_19, Decimal("76.00")),
			VatTransfer("RE-2", PAIR_7, Decimal("14.00")),
		)
		value = transferred_preview(1820.0, [first, second], transfers)
		self.assertEqual(
			booked(value),
			[
				(GIRO_ACCOUNT, "1820.00", "0.00"),
				(NOT_DUE_19, "266.00", "0.00"),
				(NOT_DUE_7, "14.00", "0.00"),
				(GIRO_ACCOUNT, "190.00", "0.00"),
				(GIRO_ACCOUNT, "76.00", "0.00"),
				(GIRO_ACCOUNT, "14.00", "0.00"),
				("1400 - Debtors - EX", "0.00", "1820.00"),
				(DUE_19, "0.00", "266.00"),
				(DUE_7, "0.00", "14.00"),
				(GIRO_ACCOUNT, "0.00", "190.00"),
				(GIRO_ACCOUNT, "0.00", "76.00"),
				(GIRO_ACCOUNT, "0.00", "14.00"),
			],
		)
		self.assertEqual(
			(value["total_debit"], value["total_credit"], value["balanced"]), ("2380.00", "2380.00", True)
		)
		self.assertEqual(
			value["notes"][1:], [*(transfer_note(transfer) for transfer in transfers), BANK_PAIR_NOTE]
		)

	def test_a_part_payment_shows_its_share_next_to_what_stays_open(self):
		transfer = VatTransfer("RE-2027-0003", PAIR_19, Decimal("95.00"))
		value = transferred_preview(595.0, [data.sales_invoice()], (transfer,))
		self.assertEqual(
			booked(value),
			[
				(GIRO_ACCOUNT, "595.00", "0.00"),
				(NOT_DUE_19, "95.00", "0.00"),
				(GIRO_ACCOUNT, "95.00", "0.00"),
				("1400 - Debtors - EX", "0.00", "595.00"),
				(DUE_19, "0.00", "95.00"),
				(GIRO_ACCOUNT, "0.00", "95.00"),
			],
		)
		self.assertEqual(
			[note["code"] for note in value["notes"]],
			["invoice_stays_open", "vat_transfer", "vat_transfer_bank_pair"],
		)

	def test_the_digest_covers_the_transfer(self):
		invoices = [data.sales_invoice()]
		plain = transferred_preview(1190.0, invoices, ())
		row = data.row(deposit=1190.0, unallocated=1190.0)
		self.assertEqual(plain, views.payment_preview(row, allocation.allocate(row, invoices), data.GIRO))
		full = transferred_preview(1190.0, invoices, (VatTransfer("RE-2027-0003", PAIR_19, Decimal(190)),))
		other = transferred_preview(1190.0, invoices, (VatTransfer("RE-2027-0003", PAIR_19, Decimal(189)),))
		digests = {views.digest(plain), views.digest(full), views.digest(other)}
		self.assertEqual(len(digests), 3)

	def test_a_transfer_comes_only_with_a_payment_received(self):
		row = data.row(deposit=0, withdrawal=1000.0, unallocated=1000.0)
		result = allocation.allocate(row, [data.purchase_invoice()])
		with self.assertRaises(ValueError):
			views.payment_preview(
				row, result, data.GIRO, vat_transfers=(VatTransfer("RE-1", PAIR_19, Decimal(190)),)
			)

	def test_a_payment_whose_tax_is_not_transferred_says_so_and_is_otherwise_unchanged(self):
		"""Without ERP-Germany a company marked as taxed on payments received is booked as every other, and told."""
		row = data.row(deposit=1190.0, unallocated=1190.0)
		result = allocation.allocate(row, [data.sales_invoice()])
		plain = views.payment_preview(row, result, data.GIRO)
		told = views.payment_preview(row, result, data.GIRO, vat_not_transferred=True)
		self.assertEqual(told["notes"][:-1], plain["notes"])
		self.assertEqual(
			told["notes"][-1],
			{
				"code": "vat_not_transferred",
				"template": views.TEMPLATES["vat_not_transferred"],
				"params": {},
			},
		)
		self.assertIn("ERP-Germany", views.TEMPLATES["vat_not_transferred"])
		self.assertEqual(told | {"notes": []}, plain | {"notes": []})
		self.assertNotEqual(views.digest(told), views.digest(plain))

	def test_the_sentences_are_texts_of_the_page(self):
		for code in ("vat_transfer", "vat_transfer_bank_pair", "vat_not_transferred"):
			with self.subTest(code=code):
				self.assertIn(views.TEMPLATES[code], views.TEXTS)
		self.assertEqual(
			views.TEMPLATES["vat_transfer"],
			transfer_note(VatTransfer("RE-1", PAIR_19, Decimal(1)))["template"],
		)
		self.assertEqual(views.TEMPLATES["vat_transfer_bank_pair"], BANK_PAIR_NOTE["template"])


class FieldKindTest(TestCase):
	def fields(self, **values) -> dict:
		value = views.row_view(data.row(**values), account=data.GIRO, proposal=False, duplicate=False)
		return {field["fieldname"]: field for field in value["fields"]}

	def test_an_amount_is_a_plain_value_of_the_kind_amount(self):
		fields = self.fields(
			fields=(("bankbote_original_currency", "USD"), ("bankbote_original_amount", "1234.50"))
		)
		self.assertEqual(fields["bankbote_original_amount"]["kind"], "amount")
		self.assertEqual(fields["bankbote_original_amount"]["value"], {"known": True, "value": "1234.50"})
		self.assertEqual(fields["bankbote_original_currency"]["kind"], "text")

	def test_an_original_amount_without_its_currency_is_not_given(self):
		"""The column of an amount holds 0 where nothing was delivered; only the currency tells the two apart."""
		for currency in ("", UNKNOWN):
			with self.subTest(currency=currency):
				values = (("bankbote_original_amount", "0.00"),)
				if currency == "":
					values += (("bankbote_original_currency", ""),)
				fields = self.fields(fields=values)
				self.assertEqual(fields["bankbote_original_amount"]["value"], {"known": True, "value": ""})


class FullTextTest(TestCase):
	def test_the_description_and_the_reference_are_shown_as_the_bank_gave_them(self):
		value = views.row_view(
			data.row(description=f"Transfer from {data.CUSTOMER_IBAN} thanks", reference_number="RENT"),
			account=data.GIRO,
			proposal=False,
			duplicate=False,
		)
		self.assertEqual(value["description"]["value"], f"Transfer from {data.CUSTOMER_IBAN} thanks")
		self.assertEqual(value["reference"]["value"], "RENT")

	def test_a_candidate_says_how_close_it_is(self):
		ranked = ranking.candidates(
			data.row(), invoices=[data.sales_invoice()], vouchers=[], parties=data.PARTIES, settings=SETTINGS
		)
		(candidate,) = views.detail_view(
			data.row(),
			account=data.GIRO,
			ranked=ranked,
			notes=(),
			settings=SETTINGS,
			proposal=False,
			duplicate=False,
		)["candidates"]
		self.assertEqual(candidate["closeness"], 0)


class CandidateSplitTest(TestCase):
	"""The detail shows the strong candidates; the weak ones, whose only evidence is the party's IBAN and a date,
	and the strong ones beyond the first ten wait behind a count."""

	def detail(self, ranked):
		return views.detail_view(
			data.row(),
			account=data.GIRO,
			ranked=ranked,
			notes=(),
			settings=SETTINGS,
			proposal=False,
			duplicate=False,
		)

	def ranked(self, strong: int, weak: int):
		invoices = [data.sales_invoice(name=f"S-{index:02}", outstanding=1190.0) for index in range(strong)]
		invoices += [
			data.sales_invoice(name=f"W-{index:02}", outstanding=11.9 * (index + 2)) for index in range(weak)
		]
		return ranking.candidates(
			data.row(description="Payment"),
			invoices=invoices,
			vouchers=[],
			parties=data.PARTIES,
			settings=SETTINGS,
		)

	def test_the_strong_first_at_most_ten_and_the_rest_behind_a_count(self):
		value = self.detail(self.ranked(12, 60))
		keys_of("detail", value, self)
		self.assertEqual((value["shown_count"], value["more_count"]), (10, 62))
		self.assertEqual(len(value["candidates"]), 60)
		self.assertEqual([item["weak"] for item in value["candidates"][9:13]], [False, False, False, True])
		self.assertTrue(value["not_unique"])

	def test_only_weak_candidates_are_not_shown_as_an_equal_first_rank(self):
		value = self.detail(self.ranked(0, 60))
		self.assertEqual((value["shown_count"], value["more_count"], value["not_unique"]), (0, 60, False))
		self.assertEqual(len(value["candidates"]), 50)
		self.assertTrue(all(item["weak"] for item in value["candidates"]))

	def test_one_strong_candidate_is_unique_whatever_the_weak_ones(self):
		value = self.detail(self.ranked(1, 5))
		self.assertEqual((value["shown_count"], value["not_unique"], value["more_count"]), (1, False, 5))

	def test_the_first_rank_shared_by_weak_candidates_only_is_no_question(self):
		row = data.row(description="")
		weak = ranking.candidates(
			row,
			invoices=[
				data.sales_invoice(outstanding=5.0),
				data.sales_invoice(name="RE-2027-0001", outstanding=6.0),
			],
			vouchers=[],
			parties=data.PARTIES,
			settings=SETTINGS,
		)
		self.assertFalse(self.detail(weak)["not_unique"])

	def test_strong_candidates(self):
		self.assertTrue(views.has_strong(self.ranked(1, 5)))
		self.assertFalse(views.has_strong(self.ranked(0, 5)))


class GroupOfTheDetailTest(TestCase):
	def detail(self, row, ranked=()):
		return views.detail_view(
			row,
			account=data.GIRO,
			ranked=ranked,
			notes=(),
			settings=SETTINGS,
			proposal=False,
			duplicate=False,
		)

	def test_the_detail_names_the_group_the_list_has_the_row_in(self):
		strong = ranking.candidates(
			data.row(), invoices=[data.sales_invoice()], vouchers=[], parties=data.PARTIES, settings=SETTINGS
		)
		self.assertEqual(self.detail(data.row(), strong)["group"], "candidate_found")
		self.assertEqual(self.detail(data.row())["group"], "nothing_found")
		self.assertEqual(self.detail(data.row(hold_note="x"))["group"], "held")
		self.assertIsNone(self.detail(data.row(unallocated=0))["group"])


class ListTotalTest(TestCase):
	def test_the_list_says_how_many_rows_the_range_has(self):
		value = views.list_view(views.groups([], with_proposals=False), [], total=7)
		keys_of("list", value, self)
		self.assertEqual(value["total"], 7)
		self.assertEqual(views.list_view([], [])["total"], 0)


class AttachmentsTest(TestCase):
	"""The files of a candidate or a reconciled voucher the page shows next to the row: the newest first, at most
	five; without one, the document's own print, flagged as a print and not the original."""

	FILE = ("a1b2c3", "RE-2027-0003.pdf", "/private/files/RE-2027-0003.pdf", 48213)

	def test_the_files_of_a_document(self):
		files = [self.FILE, ("d4e5f6", "scan.JPG", "/files/scan.JPG", None)]
		self.assertEqual(
			views.attachments("Sales Invoice", "RE-2027-0003", files),
			[
				{
					"name": "a1b2c3",
					"file_name": "RE-2027-0003.pdf",
					"url": "/private/files/RE-2027-0003.pdf",
					"mime_type": "application/pdf",
					"size": 48213,
					"kind": "original",
					"facts": [],
					"currency": "",
				},
				{
					"name": "d4e5f6",
					"file_name": "scan.JPG",
					"url": "/files/scan.JPG",
					"mime_type": "image/jpeg",
					"size": None,
					"kind": "original",
					"facts": [],
					"currency": "",
				},
			],
		)
		self.assertEqual(tuple(views.attachments("Sales Invoice", "x", files)[0]), views.KEYS["attachment"])

	def test_at_most_five(self):
		files = [(f"f{n}", f"{n}.bin", f"/files/{n}.bin", 1) for n in range(7)]
		found = views.attachments("Journal Entry", "ACC-JV-1", files)
		self.assertEqual([item["name"] for item in found], ["f0", "f1", "f2", "f3", "f4"])
		self.assertEqual(found[0]["mime_type"], "application/octet-stream")

	def test_without_a_file_the_internal_print_of_a_purchase_invoice(self):
		"""Frappe's generic format, without letterhead: never the format a site prints for sending, which may
		refuse an ordinary purchase invoice."""
		self.assertEqual(
			views.attachments("Purchase Invoice", "ACC-PINV-2027/1", []),
			[
				{
					"name": "",
					"file_name": "ACC-PINV-2027/1.pdf",
					"url": "/api/method/frappe.utils.print_format.download_pdf"
					"?doctype=Purchase%20Invoice&name=ACC-PINV-2027%2F1&format=Standard&no_letterhead=1",
					"mime_type": "application/pdf",
					"size": None,
					"kind": "print",
					"facts": [],
					"currency": "",
				}
			],
		)

	def test_payments_and_journal_entries_print_internally_too(self):
		for doctype, name, query in (
			("Payment Entry", "ACC-PAY-1", "doctype=Payment%20Entry&name=ACC-PAY-1"),
			("Journal Entry", "ACC-JV-1", "doctype=Journal%20Entry&name=ACC-JV-1"),
		):
			with self.subTest(doctype=doctype):
				(printed,) = views.attachments(doctype, name, [])
				self.assertEqual(
					printed["url"],
					f"/api/method/frappe.utils.print_format.download_pdf?{query}&format=Standard&no_letterhead=1",
				)

	def test_a_sales_invoice_prints_as_the_customer_received_it(self):
		"""The site's default print format of Sales Invoice, which is the invoice that was sent."""
		(printed,) = views.attachments("Sales Invoice", "RE-2027-0003", [])
		self.assertEqual(
			printed["url"],
			"/api/method/frappe.utils.print_format.download_pdf?doctype=Sales%20Invoice&name=RE-2027-0003",
		)
		self.assertEqual(printed["kind"], "print")

	PURCHASE: ClassVar[dict] = {
		"supplier_name": "Beispiel Lieferant GmbH",
		"bill_no": "LF-2027-0815",
		"bill_date": date(2027, 1, 10),
		"posting_date": date(2027, 1, 12),
		"due_date": date(2027, 2, 11),
		"grand_total": 238.0,
		"outstanding_amount": 119.5,
		"currency": "EUR",
	}

	@staticmethod
	def field(fieldname: str, label: str, kind: str, value: str | None, known: bool = True) -> dict:
		return {
			"fieldname": fieldname,
			"label": label,
			"kind": kind,
			"value": {"known": known, "value": value},
		}

	def test_the_print_of_a_purchase_invoice_names_the_facts_to_compare_with_the_supplier_s_invoice(self):
		"""What the generic print hides: the supplier's invoice number and date, and the posting date."""
		(printed,) = views.attachments("Purchase Invoice", "ACC-PINV-2027/1", [], self.PURCHASE)
		keys_of("attachment", printed, self)
		self.assertEqual(printed["currency"], "EUR")
		self.assertEqual(
			printed["facts"],
			[
				self.field("supplier_name", "Supplier", "text", "Beispiel Lieferant GmbH"),
				self.field("bill_no", "Supplier invoice number", "text", "LF-2027-0815"),
				self.field("bill_date", "Invoice date", "date", "2027-01-10"),
				self.field("posting_date", "Posting date", "date", "2027-01-12"),
				self.field("due_date", "Due date", "date", "2027-02-11"),
				self.field("grand_total", "Gross amount", "amount", "238.00"),
				self.field("outstanding_amount", "Outstanding amount", "amount", "119.50"),
			],
		)

	def test_the_facts_of_each_kind_of_document(self):
		for doctype, fieldnames in (
			(
				"Sales Invoice",
				["customer_name", "posting_date", "due_date", "po_no", "grand_total", "outstanding_amount"],
			),
			(
				"Payment Entry",
				["party_name", "posting_date", "reference_no", "reference_date", "paid_amount"],
			),
			("Journal Entry", ["posting_date", "cheque_no", "cheque_date", "total_debit", "user_remark"]),
		):
			with self.subTest(doctype=doctype):
				(printed,) = views.attachments(doctype, "X-1", [], {"currency": "EUR"})
				self.assertEqual([fact["fieldname"] for fact in printed["facts"]], fieldnames)
				self.assertTrue({fact["kind"] for fact in printed["facts"]} <= views.FIELD_KINDS)

	def test_a_value_the_document_lacks_is_not_given_and_one_not_read_is_not_known(self):
		(printed,) = views.attachments(
			"Purchase Invoice", "ACC-PINV-2027/1", [], {"bill_no": None, "currency": "EUR"}
		)
		facts = {fact["fieldname"]: fact["value"] for fact in printed["facts"]}
		self.assertEqual(facts["bill_no"], {"known": True, "value": ""})
		self.assertEqual(facts["supplier_name"], {"known": False, "value": None})

	def test_a_long_value_is_given_whole(self):
		remark = "Abschlussbuchung " * 40
		(printed,) = views.attachments(
			"Journal Entry", "ACC-JV-1", [], {"user_remark": remark, "currency": "EUR"}
		)
		self.assertEqual(printed["facts"][-1]["value"]["value"], remark)

	def test_an_original_carries_no_facts(self):
		(original,) = views.attachments("Purchase Invoice", "ACC-PINV-2027/1", [self.FILE], self.PURCHASE)
		self.assertEqual((original["facts"], original["currency"]), ([], ""))

	def test_the_detail_gives_the_print_of_a_candidate_its_facts(self):
		ranked = ranking.candidates(
			data.row(), invoices=[data.sales_invoice()], vouchers=[], parties=data.PARTIES, settings=SETTINGS
		)
		value = views.detail_view(
			data.row(),
			account=data.GIRO,
			ranked=ranked,
			notes=(),
			settings=SETTINGS,
			proposal=False,
			duplicate=False,
			documents={
				("Sales Invoice", "RE-2027-0003"): {"customer_name": "Beispiel Kunde", "currency": "EUR"}
			},
		)
		(printed,) = value["candidates"][0]["attachments"]
		self.assertEqual(printed["facts"][0]["value"], {"known": True, "value": "Beispiel Kunde"})
		keys_of("detail", value, self)

	def test_a_bank_transaction_has_none_here(self):
		self.assertEqual(views.attachments("Bank Transaction", "ACC-BTN-1", [self.FILE]), [])

	def test_the_candidates_and_vouchers_of_a_detail_carry_them(self):
		ranked = ranking.candidates(
			data.row(), invoices=[data.sales_invoice()], vouchers=[], parties=data.PARTIES, settings=SETTINGS
		)
		files = {("Sales Invoice", "RE-2027-0003"): [self.FILE]}
		value = views.detail_view(
			data.row(unallocated=100.0),
			account=data.GIRO,
			ranked=ranked,
			notes=(),
			settings=SETTINGS,
			proposal=False,
			duplicate=False,
			vouchers=[("Payment Entry", "ACC-PAY-1", 1090.0, False)],
			files=files,
		)
		self.assertEqual(value["candidates"][0]["attachments"][0]["name"], "a1b2c3")
		self.assertEqual(value["vouchers"][0]["attachments"][0]["kind"], "print")
		without = views.detail_view(
			data.row(),
			account=data.GIRO,
			ranked=ranked,
			notes=(),
			settings=SETTINGS,
			proposal=False,
			duplicate=False,
		)
		self.assertEqual(without["candidates"][0]["attachments"][0]["kind"], "print")


class DocumentDataViewTest(TestCase):
	"""The data of a document sits on each candidate and each voucher, beside its attachments."""

	DATA: ClassVar[dict] = {"source": "e_invoice", "number": "R-1"}

	def detail(self, **extra):
		ranked = ranking.candidates(
			data.row(), invoices=[data.sales_invoice()], vouchers=[], parties=data.PARTIES, settings=SETTINGS
		)
		return views.detail_view(
			data.row(unallocated=100.0),
			account=data.GIRO,
			ranked=ranked,
			notes=(),
			settings=SETTINGS,
			proposal=False,
			duplicate=False,
			vouchers=[("Payment Entry", "ACC-PAY-1", 1090.0, False)],
			**extra,
		)

	def test_the_keys(self):
		self.assertEqual(views.KEYS["candidate"][-2:], ("attachments", "data"))
		self.assertEqual(views.KEYS["voucher"][-2:], ("attachments", "data"))
		self.assertEqual(views.NESTED["document_data"]["seller"], "data_party")
		self.assertEqual(views.NESTED["document_data"]["lines"], "data_line")
		self.assertEqual(views.NESTED["document_data"]["totals"], "data_totals")
		self.assertEqual(views.NESTED["document_data"]["differences"], "data_difference")
		self.assertEqual(views.NESTED["data_payment"]["credit_transfers"], "data_account")
		self.assertEqual(views.NESTED["data_payment"]["direct_debit"], "data_debit")

	def test_a_document_has_the_data_that_was_read_for_it(self):
		value = self.detail(
			data={
				("Sales Invoice", "RE-2027-0003"): self.DATA,
				("Payment Entry", "ACC-PAY-1"): {"source": "provider"},
			}
		)
		self.assertEqual(value["candidates"][0]["data"], self.DATA)
		self.assertEqual(value["vouchers"][0]["data"], {"source": "provider"})

	def test_a_document_without_data_has_none(self):
		for value in (self.detail(), self.detail(data={})):
			self.assertIsNone(value["candidates"][0]["data"])
			self.assertIsNone(value["vouchers"][0]["data"])
		keys_of("detail", self.detail(), self)

	def test_the_data_of_a_whole_document_has_exactly_the_documented_keys(self):
		from bankbote.reconciliation import einvoice
		from bankbote.tests import einvoice_samples

		read = einvoice.read(einvoice_samples.cii(debit=True)).data
		keys_of("document_data", read, self)


class NameWordsViewTest(TestCase):
	def test_a_candidate_names_the_words_of_the_row_its_name_reason_matched(self):
		index = ranking.NameIndex([facts.PartyNames("Customer", "10001", "Example Customer", ())])
		row = data.row(counterparty_name="CUSTOMER, EXAMPLE", counterparty_iban=UNKNOWN)
		ranked = ranking.candidates(
			row, invoices=[data.sales_invoice()], vouchers=[], parties=(), settings=SETTINGS, names=index
		)
		value = views.detail_view(
			row,
			account=data.GIRO,
			ranked=ranked,
			notes=(),
			settings=SETTINGS,
			proposal=False,
			duplicate=False,
		)
		self.assertEqual(value["candidates"][0]["name_words"], ["CUSTOMER", "EXAMPLE"])
		self.assertIn("name_words", views.KEYS["candidate"])


class WalkThroughViewTest(TestCase):
	def test_a_candidate_labels_its_dates(self):
		row = data.row(deposit=0, withdrawal=595.0, unallocated=595.0, description="4711")
		invoice = data.purchase_invoice(invoice_date=date(2026, 11, 3), opening=True)
		ranked = ranking.candidates(row, invoices=[invoice], vouchers=[], parties=(), settings=SETTINGS)
		(candidate,) = views.detail_view(
			row,
			account=data.GIRO,
			ranked=ranked,
			notes=(),
			settings=SETTINGS,
			proposal=False,
			duplicate=False,
		)["candidates"]
		self.assertEqual(
			{key: candidate[key] for key in ("date", "posting_date", "invoice_date", "due_date", "opening")},
			{
				"date": "2027-01-05",
				"posting_date": "2027-01-05",
				"invoice_date": "2026-11-03",
				"due_date": "2027-01-19",
				"opening": True,
			},
		)

	def test_strong_candidates_come_before_weak_ones_in_the_list(self):
		row = data.row(description="RE-2027-0009")
		later = data.sales_invoice(
			name="RE-2027-0009", outstanding=5.0, posting_date=row.date + timedelta(days=3)
		)
		weak = data.sales_invoice(outstanding=7.0)
		ranked = ranking.candidates(
			row, invoices=[later, weak], vouchers=[], parties=data.PARTIES, settings=SETTINGS
		)
		value = views.detail_view(
			row,
			account=data.GIRO,
			ranked=ranked,
			notes=(),
			settings=SETTINGS,
			proposal=False,
			duplicate=False,
		)
		self.assertEqual([item["name"] for item in value["candidates"]], ["RE-2027-0009", "RE-2027-0003"])
		self.assertEqual(value["shown_count"], 1)

	def test_a_row_says_whether_its_text_was_not_searched_with_the_pattern(self):
		self.assertFalse(
			views.row_view(data.row(), account=data.GIRO, proposal=False, duplicate=False)[
				"text_not_searched"
			]
		)
		self.assertTrue(
			views.row_view(
				data.row(), account=data.GIRO, proposal=False, duplicate=False, text_not_searched=True
			)["text_not_searched"]
		)

	def test_a_row_says_its_group_and_whether_a_proposal_waits(self):
		value = views.row_view(
			data.row(hold_note="x"), account=data.GIRO, proposal=True, duplicate=False, has_candidates=False
		)
		self.assertEqual((value["state"], value["group"], value["has_proposal"]), ("held", "held", True))
		value = views.row_view(
			data.row(), account=data.GIRO, proposal=False, duplicate=False, has_candidates=True
		)
		self.assertEqual((value["group"], value["has_proposal"]), ("candidate_found", False))
		self.assertIsNone(
			views.row_view(data.row(unallocated=0), account=data.GIRO, proposal=False, duplicate=False)[
				"group"
			]
		)

	def test_the_list_carries_the_selected_row(self):
		row = views.row_view(data.row(), account=data.GIRO, proposal=False, duplicate=False)
		self.assertEqual(views.list_view([], [], selected=row)["selected"], row)
		self.assertIsNone(views.list_view([], [])["selected"])


class IconTest(TestCase):
	"""Every row and every candidate carries an ``icon``, the reference the page draws."""

	LOGO = "/files/example-customer.png"

	def lookups(self, **values) -> icons.Lookups:
		return icons.Lookups(party_images={("Customer", "10001"): self.LOGO}, **values)

	def test_the_keys_of_the_icon_and_where_it_sits(self):
		self.assertEqual(views.KEYS["icon"], ("kind", "url", "name", "text", "color"))
		self.assertEqual(views.NESTED["row"]["icon"], "icon")
		self.assertEqual(views.NESTED["candidate"]["icon"], "icon")
		self.assertEqual(views.KEYS["row"][-1], "icon")
		self.assertEqual(views.KEYS["candidate"][-3:], ("icon", "attachments", "data"))

	def test_a_row_has_an_icon_without_any_lookup(self):
		value = views.row_view(data.row(), account=data.GIRO, proposal=False, duplicate=False)
		keys_of("row", value, self)
		self.assertEqual((value["icon"]["kind"], value["icon"]["text"]), ("initials", "EC"))
		json.dumps(value)

	def test_a_row_takes_the_icon_from_the_lookups(self):
		row = data.row(party_type="Customer", party="10001")
		value = views.row_view(
			row, account=data.GIRO, proposal=False, duplicate=False, lookups=self.lookups()
		)
		self.assertEqual((value["icon"]["kind"], value["icon"]["url"]), ("image", self.LOGO))

	def test_the_fee_of_a_payment_service_has_the_fee_icon(self):
		row = data.row(
			bank_account=data.SERVICE.name,
			counterparty_iban=UNKNOWN,
			counterparty_name=UNKNOWN,
			transaction_type="T0006-fee",
			deposit=0.0,
			withdrawal=3.5,
			unallocated=3.5,
		)
		value = views.row_view(row, account=data.SERVICE, proposal=False, duplicate=False)
		self.assertEqual((value["service_fee"], value["icon"]["name"]), (True, "receipt-cent"))

	def ranked(self):
		return ranking.candidates(
			data.row(), invoices=[data.sales_invoice()], vouchers=[], parties=data.PARTIES, settings=SETTINGS
		)

	def test_the_detail_has_the_icon_of_the_row_and_of_each_candidate(self):
		ranked = self.ranked()
		value = views.detail_view(
			data.row(party_type="Customer", party="10001"),
			account=data.GIRO,
			ranked=ranked,
			notes=(),
			settings=SETTINGS,
			proposal=False,
			duplicate=False,
			lookups=self.lookups(),
		)
		keys_of("detail", value, self)
		self.assertEqual(value["row"]["icon"]["url"], self.LOGO)
		party = ranked[0].candidate.party
		self.assertEqual(
			value["candidates"][0]["icon"],
			icons.party_icon(
				ranked[0].candidate.party_type, party, ranked[0].candidate.party_name, self.lookups()
			),
		)

	def test_a_detail_without_lookups_still_has_every_icon(self):
		value = views.detail_view(
			data.row(),
			account=data.GIRO,
			ranked=self.ranked(),
			notes=(),
			settings=SETTINGS,
			proposal=False,
			duplicate=False,
		)
		keys_of("detail", value, self)
		self.assertTrue(all(item["icon"]["kind"] for item in value["candidates"]))


class PreviewAsOnUpstreamTest(TestCase):
	"""A payment preview without a VAT transfer shows what it showed on upstream 7b57d63: every value of the
	preview goes into its digest (views.digest), so the digests recorded there pin every case, and the keys keep
	their order."""

	RECORDED: ClassVar[dict[str, str]] = {
		"sale_paid": "826f895542d2bcefe94c7c7cd93c784fd727c4e3d36f4e90d0ef565377bf511d",
		"sale_partial": "155b87b96c3ce515d0cb316e4627148da44aa9a0651704b0d330da89b8c96b56",
		"two_sales": "2d0b684a99337a89f894a6dd2c6033706f23a1e19959a4b69711dbe71cc4d91c",
		"purchases_with_credit_left": "51033e0093de2bd11720eeaae833475185f9da122848035d3e8d6668956ed208",
		"sale_discount": "f985dae052fc7f34f49c7e58a7d71b7b8ae6aff07e2720568bb87ef6477b13c8",
		"sale_discount_cash_accounting": "c41276741b34a8ce2b90b98cc32f2086a888c292ff8a78b0c921d7215ae50b9c",
	}

	def cases(self):
		sale = data.sales_invoice()
		row = data.row(deposit=1190.0, unallocated=1190.0)
		yield "sale_paid", views.payment_preview(row, allocation.allocate(row, [sale]), data.GIRO)
		part = data.row(deposit=595.0, unallocated=595.0)
		yield "sale_partial", views.payment_preview(part, allocation.allocate(part, [sale]), data.GIRO)
		both = data.row(deposit=1785.0, unallocated=1785.0)
		two = [sale, data.sales_invoice(name="ACC-SINV-2027-00012", outstanding=595.0)]
		yield "two_sales", views.payment_preview(both, allocation.allocate(both, two), data.GIRO)
		out = data.row(deposit=0, withdrawal=1000.0, unallocated=1000.0)
		bought = [
			data.purchase_invoice(),
			data.purchase_invoice(name="ACC-PINV-2027-00012", outstanding=357.0),
		]
		yield (
			"purchases_with_credit_left",
			views.payment_preview(out, allocation.allocate(out, bought), data.GIRO),
		)
		yield "sale_discount", discounted_preview(d.deposit(1166.20), [d.sale_19()])
		cash = dataclasses.replace(d.SKR03, taxation=facts.Taxation(cash_accounting=True))
		yield "sale_discount_cash_accounting", discounted_preview(d.deposit(1166.20), [d.sale_19()], cash)

	def test_each_preview_has_the_digest_recorded_on_upstream(self):
		shown = dict(self.cases())
		self.assertEqual(set(shown), set(self.RECORDED))
		for case, value in shown.items():
			with self.subTest(case=case):
				self.assertEqual(tuple(value), views.KEYS["preview"])
				self.assertEqual(views.digest(value), self.RECORDED[case])
