"""The transfer of output tax in a voucher another app describes (bankbote.interface): under received consideration
book_voucher carries exactly the transfer the workbench books for the same row, refuses what the workbench refuses and
what it never books, and says so when nothing is transferred. The caller passes nothing for it."""

import contextlib
from unittest import mock

import frappe

from bankbote import interface
from bankbote.reconciliation import api, posting, tax_regime
from bankbote.tests import reconciliation_data as data
from bankbote.tests import reconciliation_site as s
from bankbote.tests import tax_regime_rows as regime
from bankbote.tests.reconciliation_site import COMPANY
from bankbote.tests.test_interface import InterfaceCase, journal_spec
from bankbote.tests.test_reconciliation_posting import CashAccountingCase

MISSING = "bankbote.tests.vat_share.missing"
FAILING = "bankbote.tests.tax_regime_rows.failing"


class TransferInterfaceCase(CashAccountingCase, InterfaceCase):
	def deposit(self, amount: float, days_ago: int = 5) -> str:
		return s.bank_row(self.site.giro, amount, iban=data.CUSTOMER_IBAN, days_ago=days_ago)

	def choice(self, *invoices: str) -> dict:
		return {"invoices": [{"doctype": "Sales Invoice", "name": name} for name in invoices]}

	def spec(self, row: str, amount: float, *invoices: tuple[str, float], **changes) -> dict:
		"""The payment of the row as a rule describes it: the invoices with the amount each is paid."""
		return {
			"doctype": "Payment Entry",
			"bank_transaction": row,
			"remark": "Paid by a rule",
			"payment_type": "Receive",
			"party_type": "Customer",
			"party": s.CUSTOMER,
			"amount": f"{amount:.2f}",
			"references": [
				{"doctype": "Sales Invoice", "name": name, "amount": f"{paid:.2f}"} for name, paid in invoices
			],
		} | changes

	def check(self, spec: dict) -> dict:
		return self.as_user(s.ACCOUNTANT, interface.check_voucher, spec)

	def assert_refused_by_both(self, spec: dict, reason: str) -> str:
		"""check_voucher and book_voucher refuse the voucher alike, and nothing is left behind."""
		before, row = self.counts(), spec["bank_transaction"]
		open_before = self.unallocated(row)
		checked, booked = self.check(spec), self.book(spec)
		self.assert_refused(checked, reason)
		self.assertEqual(booked, checked)
		self.assertEqual((self.counts(), self.unallocated(row)), (before, open_before))
		return checked["message"]

	def taxes(self, voucher: str) -> list[tuple]:
		return [
			(row.account_head, row.add_deduct_tax, row.tax_amount)
			for row in frappe.get_doc("Payment Entry", voucher).taxes
		]


class SameTransferTest(TransferInterfaceCase):
	def assert_same_as_by_hand(self, template: str, not_due: str, due: str, payments):
		"""Each payment described by a rule is the voucher the workbench books for the row, with its transfer."""
		invoice = self.sale(1000.0, template)
		vouchers, moved = [], 0.0
		for number, (amount, tax) in enumerate(payments):
			with self.subTest(amount=amount, tax=tax):
				days_ago = 8 - number
				row = self.deposit(amount, days_ago)
				hand = self.by_hand(row, "pay_invoices", self.choice(invoice))
				spec = self.spec(row, amount, (invoice, amount))
				self.assertEqual(self.check(spec), {"ok": True})
				answer = self.book(spec)
				self.assertEqual(set(answer), {"ok", "voucher"})
				vouchers.append(self.assert_posted(answer)["name"])
				self.assertEqual(self.shape("Payment Entry", vouchers[-1]), hand)
				self.assertEqual(self.taxes(vouchers[-1]), [(not_due, "Deduct", tax), (due, "Add", tax)])
				self.assert_cleared(vouchers[-1], amount, s.day(days_ago))
				self.assertEqual(self.unallocated(row), 0)
				moved = round(moved + tax, 2)
				self.assertEqual(self.balance(due, *vouchers), moved)
		self.assertEqual(frappe.db.get_value("Sales Invoice", invoice, "outstanding_amount"), 0)
		self.assertEqual(self.balance(not_due, invoice, *vouchers), 0)

	def test_a_full_payment(self):
		accounts = self.accounts
		self.assert_same_as_by_hand("", accounts.not_due_19, accounts.due_19, ((1190.0, 190.0),))
		self.assert_same_as_by_hand(
			accounts.template_7, accounts.not_due_7, accounts.due_7, ((1070.0, 70.0),)
		)

	def test_a_part_payment_and_the_rest(self):
		accounts = self.accounts
		self.assert_same_as_by_hand(
			"", accounts.not_due_19, accounts.due_19, ((500.0, 79.83), (690.0, 110.17))
		)
		self.assert_same_as_by_hand(
			accounts.template_7, accounts.not_due_7, accounts.due_7, ((500.0, 32.71), (570.0, 37.29))
		)

	def test_two_invoices_and_both_rates_in_one_payment(self):
		first, second = self.sale(1000.0), self.mixed_sale()
		row = self.deposit(2915.0)
		hand = self.by_hand(row, "pay_invoices", self.choice(first, second))
		voucher = self.assert_posted(self.book(self.spec(row, 2915.0, (first, 1190.0), (second, 1725.0))))
		self.assertEqual(self.shape("Payment Entry", voucher["name"]), hand)
		self.assertEqual(self.balance(self.accounts.due_19, voucher["name"]), 380.0)
		self.assertEqual(self.balance(self.accounts.due_7, voucher["name"]), 35.0)

	def test_a_cancelled_voucher_takes_its_transfer_back_and_the_next_one_carries_it(self):
		invoice = self.sale(1000.0)
		row = self.deposit(1190.0)
		spec = self.spec(row, 1190.0, (invoice, 1190.0))
		first = self.assert_posted(self.book(spec))["name"]
		undone = self.as_user(
			s.ACCOUNTANT, api.undo, row, "Payment Entry", first, "cancel", "The rule was wrong"
		)
		self.assertTrue(undone["ok"], undone)
		self.assertEqual(self.balance(self.accounts.due_19, first), 0)
		self.assertEqual(self.balance(self.accounts.not_due_19, invoice, first), 190.0)
		second = self.assert_posted(self.book(spec))["name"]
		self.assertEqual(self.balance(self.accounts.due_19, first, second), 190.0)

	def test_what_erpnext_books_is_read_back_with_the_transfer_and_its_clearance(self):
		invoice = self.sale(1000.0)
		row = self.deposit(1190.0)
		spec = self.spec(row, 1190.0, (invoice, 1190.0))
		for name in ("_check_vat_transfer_rows", "_check_cleared"):
			with (
				self.subTest(check=name),
				mock.patch.object(posting, name, side_effect=posting.Mismatch(name)) as read,
			):
				before = self.counts()
				self.assert_refused(self.book(spec), "readback_mismatch")
				read.assert_called_once()
				self.assertEqual(self.counts(), before)


class RefusedAsByHandTest(TransferInterfaceCase):
	"""What the workbench refuses for a payment, both functions refuse with the same code and sentence."""

	def assert_refused_as_by_hand(self, reason: str, amount: float, *invoices: tuple[str, float]):
		with self.subTest(reason=reason):
			row = self.deposit(amount)
			shown = self.preview(row, "pay_invoices", self.choice(*(name for name, _paid in invoices)))
			self.assert_refused(shown, reason)
			message = self.assert_refused_by_both(self.spec(row, amount, *invoices), reason)
			self.assertEqual(message, shown["message"])

	def test_the_cases_of_the_first_version(self):
		invoice = self.sale(1000.0)
		self.assert_refused_as_by_hand("vat_transfer_unallocated", 1300.0, (invoice, 1190.0))
		mixed = self.mixed_sale()
		self.assert_refused_as_by_hand("vat_transfer_several_rates_partial", 100.0, (mixed, 100.0))
		due = s.sales_invoice(
			1000.0,
			taxes=[
				{
					"charge_type": "On Net Total",
					"account_head": self.accounts.due_19,
					"rate": 19,
					"description": "Umsatzsteuer 19 %",
				}
			],
		)
		self.assert_refused_as_by_hand("vat_transfer_due_account", 1190.0, (due, 1190.0))
		drafted = self.sale(1000.0)
		self.manual_payment(drafted, 595.0, f"VAT transfer {drafted} 19 %", submit=False)
		self.assert_refused_as_by_hand("vat_transfer_open_draft", 595.0, (drafted, 595.0))
		foreign = self.foreign_sale()
		self.assert_refused_as_by_hand("vat_transfer_foreign_currency", 1071.0, (foreign, 1071.0))

	def test_an_earlier_payment_without_its_transfer(self):
		invoice = self.sale(1000.0)
		s.set_agreed_consideration()
		self.pay(595.0, invoice, days_ago=6)
		s.set_received_consideration()
		self.assert_refused_as_by_hand("vat_transfer_earlier_without_transfer", 595.0, (invoice, 595.0))

	def test_missing_pairs_and_account_heads_that_are_not_merged(self):
		invoice = self.sale(1000.0)
		frappe.db.set_single_value("Accounts Settings", "merge_similar_account_heads", 0)
		self.assert_refused_as_by_hand("vat_transfer_unmerged", 1190.0, (invoice, 1190.0))
		s.set_cash_accounting(self.accounts.pairs()[1:])
		self.assert_refused_as_by_hand("vat_transfer_account_without_pair", 1190.0, (invoice, 1190.0))
		s.set_cash_accounting_without_pairs()
		self.assert_refused_as_by_hand("vat_transfer_no_pairs", 1190.0, (invoice, 1190.0))


class OnlyThroughTheInterfaceTest(TransferInterfaceCase):
	"""Vouchers the workbench offers no way to book: under received consideration they would move what a customer owes
	or is owed without the tax, so they are refused; otherwise they are booked as before."""

	def cases(self) -> list[tuple[str, dict]]:
		without_invoice = self.deposit(119.0)
		payout = s.bank_row(self.site.giro, -119.0, days_ago=5)
		journal = self.deposit(119.0)
		return [
			("vat_transfer_no_invoice", self.spec(without_invoice, 119.0)),
			("vat_transfer_payout", self.spec(payout, 119.0, payment_type="Pay")),
			(
				"vat_transfer_journal_customer",
				journal_spec(
					journal,
					[
						{
							"account": self.site.receivable,
							"debit": "0",
							"credit": "119",
							"party_type": "Customer",
							"party": s.CUSTOMER,
						}
					],
					{"account": self.site.giro_ledger, "debit": "119", "credit": "0"},
				),
			),
		]

	def test_they_are_refused_under_received_consideration(self):
		for reason, spec in self.cases():
			with self.subTest(reason=reason):
				self.assert_refused_by_both(spec, reason)

	def test_they_are_booked_under_agreed_consideration(self):
		s.set_agreed_consideration()
		for reason, spec in self.cases():
			with self.subTest(reason=reason):
				self.assertEqual(self.check(spec), {"ok": True})
				self.assert_posted(self.book(spec))

	def test_a_supplier_is_paid_as_before(self):
		invoice = s.purchase_invoice(595.0, bill_no="IF-VAT-1")
		row = s.bank_row(self.site.giro, -595.0, days_ago=5)
		spec = self.spec(row, 595.0, payment_type="Pay", party_type="Supplier", party=s.SUPPLIER) | {
			"references": [{"doctype": "Purchase Invoice", "name": invoice, "amount": "595.00"}]
		}
		voucher = self.assert_posted(self.book(spec))
		self.assertEqual(self.taxes(voucher["name"]), [])


class OtherTaxationTest(TransferInterfaceCase):
	"""The tax regime of the bank date decides, in the workbench, for a voucher that is assigned, and for one another
	app describes."""

	def unknown(self):
		"""The ways ERP-Germany does not say how the company is taxed, or what the payment contains, with the code each
		payment is refused with."""
		regime.record_regime(COMPANY, (regime.RECEIVED, s.day(4), None))
		yield "no period covers the day", "vat_transfer_taxation_unknown", contextlib.nullcontext()
		s.set_received_consideration()
		for constant, name, code in (
			("TAX_REGIMES", MISSING, "vat_transfer_app_too_old"),
			("TAX_SHARE", MISSING, "vat_transfer_app_too_old"),
			("BEYOND_TAX", "bankbote.tests.no_such_module.BeyondTax", "vat_transfer_app_too_old"),
			("TAX_REGIMES", FAILING, "vat_transfer_app_failed"),
			("REGIME_ON", FAILING, "vat_transfer_app_failed"),
			("TAX_OF_PAYMENT", FAILING, "vat_transfer_app_failed"),
		):
			yield f"{constant} is {name}", code, mock.patch.object(tax_regime, constant, name)

	def test_an_unknown_day_refuses_the_assignment_of_a_voucher_booked_by_hand(self):
		invoice = self.sale(1000.0)
		choice = {"doctype": "Payment Entry", "name": self.manual_payment(invoice, 595.0)}
		row = self.deposit(595.0)
		for case, code, state in self.unknown():
			with self.subTest(case=case), state:
				preview = self.preview(row, "assign_voucher", choice)
				(check,) = [item for item in preview["checks"] if item["code"] == "vat_transfer"]
				self.assertEqual((check["passed"], check["sentence"]["code"]), (False, code))
				self.assert_refused(self.post(row, "assign_voucher", choice), code)
				self.assertEqual(self.unallocated(row), 595.0)

	def test_an_unknown_day_refuses_a_payment_in_the_workbench_and_through_the_interface(self):
		invoice = self.sale(1000.0)
		row = self.deposit(595.0)
		for case, code, state in self.unknown():
			with self.subTest(case=case), state:
				self.assert_refused(
					self.preview(row, "pay_invoices", self.choice(invoice)), code, "ERP-Germany"
				)
				self.assert_refused_by_both(self.spec(row, 595.0, (invoice, 595.0)), code)

	def test_an_unknown_day_leaves_an_invoice_whose_tax_stands_elsewhere_as_it_was(self):
		regime.record_regime(COMPANY, (regime.RECEIVED, s.day(4), None))
		invoice = s.sales_invoice(1190.0)
		spec = self.spec(self.deposit(1190.0), 1190.0, (invoice, 1190.0))
		self.assertEqual(self.check(spec), {"ok": True})
		self.assertEqual(self.taxes(self.assert_posted(self.book(spec))["name"]), [])

	def test_agreed_consideration_books_without_a_transfer_and_without_a_notice(self):
		"""Also with the pairs still in the settings, and on the last day before received consideration starts."""
		regime.record_regime(
			COMPANY, (regime.AGREED, s.day(400), s.day(5)), (regime.RECEIVED, s.day(4), None)
		)
		invoice = self.sale(1000.0)
		row = self.deposit(1190.0)
		self.assertNotIn(
			"vat_not_transferred",
			[note["code"] for note in self.preview(row, "pay_invoices", self.choice(invoice))["notes"]],
		)
		hand = self.by_hand(row, "pay_invoices", self.choice(invoice))
		answer = self.book(self.spec(row, 1190.0, (invoice, 1190.0)))
		self.assertEqual(set(answer), {"ok", "voucher"})
		self.assertEqual(self.shape("Payment Entry", answer["voucher"]["name"]), hand)
		self.assertEqual(self.taxes(answer["voucher"]["name"]), [])
		self.assertEqual(self.balance(self.accounts.not_due_19, invoice, answer["voucher"]["name"]), 190.0)
		second = self.sale(1000.0)
		later = self.deposit(1190.0, days_ago=4)
		voucher = self.assert_posted(self.book(self.spec(later, 1190.0, (second, 1190.0))))
		self.assertEqual(self.balance(self.accounts.due_19, voucher["name"]), 190.0)


class WithoutErpGermanyTest(TransferInterfaceCase):
	"""Without ERP-Germany nothing is transferred: a company that ticks the box is booked as every other and told so,
	in the preview and in the answers of both functions."""

	def setUp(self):
		super().setUp()
		if regime.owner_installed():
			self.skipTest("the box is not read where ERP-Germany is installed")
		regime.clear_regime(COMPANY)

	def tick(self, value: int):
		frappe.db.set_value("Reconciliation Settings", COMPANY, "cash_accounting", value)

	def test_the_box_books_the_payment_and_gives_the_notice(self):
		self.tick(1)
		invoice = self.sale(1000.0)
		row = self.deposit(1190.0)
		preview = self.preview(row, "pay_invoices", self.choice(invoice))
		(notice,) = [note for note in preview["notes"] if note["code"] == "vat_not_transferred"]
		hand = self.by_hand(row, "pay_invoices", self.choice(invoice))
		spec = self.spec(row, 1190.0, (invoice, 1190.0))
		notices = [{"code": "vat_not_transferred", "message": frappe._(notice["template"])}]
		self.assertEqual(self.check(spec), {"ok": True, "notices": notices})
		answer = self.book(spec)
		self.assertEqual((set(answer), answer["notices"]), ({"ok", "voucher", "notices"}, notices))
		self.assertEqual(self.shape("Payment Entry", answer["voucher"]["name"]), hand)
		self.assertEqual(self.taxes(answer["voucher"]["name"]), [])
		self.assertEqual(interface.describe()["interface"], 1)

	def test_only_a_payment_from_a_customer_gives_it(self):
		self.tick(1)
		invoice = s.purchase_invoice(595.0, bill_no="IF-VAT-2")
		row = s.bank_row(self.site.giro, -595.0, days_ago=5)
		choice = {"invoices": [{"doctype": "Purchase Invoice", "name": invoice}]}
		codes = [note["code"] for note in self.preview(row, "pay_invoices", choice)["notes"]]
		self.assertNotIn("vat_not_transferred", codes)
		spec = self.spec(row, 595.0, payment_type="Pay", party_type="Supplier", party=s.SUPPLIER) | {
			"references": [{"doctype": "Purchase Invoice", "name": invoice, "amount": "595.00"}]
		}
		self.assertEqual(self.check(spec), {"ok": True})
		fee = s.bank_row(self.site.giro, -7.5)
		lines = [{"account": self.site.fee, "debit": "7.50", "credit": "0"}]
		bank = {"account": self.site.giro_ledger, "debit": "0", "credit": "7.50"}
		self.assertEqual(self.check(journal_spec(fee, lines, bank)), {"ok": True})

	def test_without_the_box_nothing_is_said(self):
		self.tick(0)
		invoice = self.sale(1000.0)
		row = self.deposit(1190.0)
		notes = self.preview(row, "pay_invoices", self.choice(invoice))["notes"]
		self.assertNotIn("vat_not_transferred", [note["code"] for note in notes])
		spec = self.spec(row, 1190.0, (invoice, 1190.0))
		self.assertEqual(self.check(spec), {"ok": True})
		self.assertEqual(set(self.book(spec)), {"ok", "voucher"})
