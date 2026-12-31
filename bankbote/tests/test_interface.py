"""The interface for the sister apps on a site: the bank-side settings of a company, and a voucher another app
describes, booked with the workbench's own builder, checks and read-back. A voucher booked by hand in the workbench
and the same voucher described by another app for the same row are the same voucher, apart from the remark."""

from unittest import mock

import frappe

from bankbote import interface
from bankbote.reconciliation import api, facts, providers
from bankbote.tests import reconciliation_data as data
from bankbote.tests import reconciliation_site as s
from bankbote.tests.reconciliation_site import COMPANY
from bankbote.tests.test_reconciliation_payment_schedule import HALVES, _template
from bankbote.tests.test_reconciliation_posting import PostingCase

JOURNAL_FIELDS = ("company", "voucher_type", "posting_date", "cheque_no", "cheque_date", "docstatus")
PAYMENT_FIELDS = (
	"company",
	"payment_type",
	"posting_date",
	"party_type",
	"party",
	"paid_from",
	"paid_to",
	"paid_amount",
	"received_amount",
	"reference_no",
	"reference_date",
	"bank_account",
	"unallocated_amount",
	"docstatus",
)


class InterfaceCase(PostingCase):
	def book(self, spec: dict, user: str = s.ACCOUNTANT) -> dict:
		return self.as_user(user, interface.book_voucher, spec)

	def shape(self, doctype: str, name: str) -> dict:
		"""The voucher without its name, its remark and what only the time of its making sets."""
		doc = frappe.get_doc(doctype, name)
		if doctype == "Journal Entry":
			fields = JOURNAL_FIELDS
			rows = [
				(
					row.account,
					row.debit_in_account_currency,
					row.credit_in_account_currency,
					row.party_type or "",
					row.party or "",
					row.cost_center or "",
				)
				for row in doc.accounts
			]
		else:
			fields = PAYMENT_FIELDS
			rows = [
				(row.reference_doctype, row.reference_name, row.payment_term or "", row.allocated_amount)
				for row in doc.references
			]
			rows += [
				(row.account, row.amount, row.cost_center or "", 0.0) for row in doc.get("deductions") or []
			]
			rows += [
				(row.account_head, row.add_deduct_tax, row.description, row.tax_amount)
				for row in doc.get("taxes") or []
			]
		return {
			"fields": {field: doc.get(field) for field in fields},
			"rows": sorted(rows),
			"gl": self.gl(doctype, name),
		}

	def by_hand(self, name: str, kind: str, choice: dict | None = None) -> dict:
		"""What the workbench books for the row, taken back again."""
		before = self.unallocated(name)
		frappe.db.savepoint("by_hand")
		voucher = self.assert_posted(self.post(name, kind, choice))
		found = self.shape(voucher["doctype"], voucher["name"])
		frappe.db.rollback(save_point="by_hand")
		self.assertEqual(self.unallocated(name), before)
		return found


class DescribeTest(InterfaceCase):
	def test_the_interface_names_its_version_and_functions(self):
		self.assertEqual(
			interface.describe(),
			{
				"app": "bankbote",
				"version": frappe.get_attr("bankbote.__version__"),
				"interface": 1,
				"functions": ["bank_settings", "book_voucher", "check_voucher", "describe"],
			},
		)


class BankSettingsTest(InterfaceCase):
	def test_the_settings_of_a_company_with_its_discount_accounts(self):
		settings = frappe.get_doc("Reconciliation Settings", COMPANY)
		settings.transfer_window_days = 7
		settings.sales_invoice_pattern = r"ACC-SINV-\d{4}-\d{5}"
		settings.append(
			"discount_accounts",
			{
				"side": facts.RECEIVED,
				"match_by": facts.BY_TAX_ACCOUNT,
				"tax_account": self.site.tax,
				"use_item_account": 1,
			},
		)
		settings.flags.ignore_validate = True
		settings.save(ignore_permissions=True)
		self.assertEqual(
			interface.bank_settings(COMPANY),
			{
				"company": COMPANY,
				"enabled": True,
				"transit_account": self.site.transit,
				"fee_account": self.site.fee,
				"transfer_window_days": 7,
				"sales_invoice_pattern": r"ACC-SINV-\d{4}-\d{5}",
				"purchase_invoice_pattern": "",
				"discount_accounts": [
					{
						"side": facts.RECEIVED,
						"match_by": facts.BY_TAX_ACCOUNT,
						"tax_account": self.site.tax,
						"item_account": "",
						"discount_account": "",
						"use_item_account": True,
					}
				],
			},
		)

	def test_a_company_without_settings_has_none(self):
		self.assertIsNone(interface.bank_settings("Bankbote Ohne Einstellungen GmbH"))
		self.assertIsNone(interface.bank_settings(""))


class SameVoucherTest(InterfaceCase):
	def test_a_bank_fee_booked_by_hand_and_described_by_another_app(self):
		name = s.bank_row(self.site.giro, -7.5)
		hand = self.by_hand(name, "bank_fee")
		answer = self.book(
			{
				"doctype": "Journal Entry",
				"bank_transaction": name,
				"remark": "Bank fee of the row",
				"lines": [
					{"account": self.site.fee, "debit": "7.50", "credit": "0"},
					{"account": self.site.giro_ledger, "debit": "0", "credit": "7.50"},
				],
			}
		)
		voucher = self.assert_posted(answer)
		self.assertEqual(self.shape("Journal Entry", voucher["name"]), hand)
		self.assertEqual(
			frappe.db.get_value("Journal Entry", voucher["name"], "user_remark"), "Bank fee of the row"
		)
		self.assertEqual(self.unallocated(name), 0)

	def test_a_transfer_leg_booked_by_hand_and_described_by_another_app(self):
		name = s.bank_row(self.site.giro, -250.0, iban=data.SAVINGS_IBAN)
		hand = self.by_hand(name, "transfer_leg")
		voucher = self.assert_posted(
			self.book(
				{
					"doctype": "Journal Entry",
					"bank_transaction": name,
					"remark": "Transfer to savings",
					"lines": [
						{"account": self.site.transit, "debit": "250", "credit": "0"},
						{"account": self.site.giro_ledger, "debit": "0", "credit": "250"},
					],
				}
			)
		)
		self.assertEqual(self.shape("Journal Entry", voucher["name"]), hand)

	def test_a_payment_of_an_invoice_booked_by_hand_and_described_by_another_app(self):
		invoice = s.sales_invoice(1190.0)
		name = s.bank_row(self.site.giro, 1190.0, iban=data.CUSTOMER_IBAN)
		hand = self.by_hand(
			name, "pay_invoices", {"invoices": [{"doctype": "Sales Invoice", "name": invoice}]}
		)
		voucher = self.assert_posted(
			self.book(
				{
					"doctype": "Payment Entry",
					"bank_transaction": name,
					"remark": "Invoice paid",
					"payment_type": "Receive",
					"party_type": "Customer",
					"party": s.CUSTOMER,
					"amount": "1190.00",
					"references": [{"doctype": "Sales Invoice", "name": invoice, "amount": "1190.00"}],
					"unallocated": "0",
				}
			)
		)
		self.assertEqual(self.shape("Payment Entry", voucher["name"]), hand)
		self.assertEqual(frappe.db.get_value("Sales Invoice", invoice, "outstanding_amount"), 0)

	def test_an_overpayment_of_an_invoice_in_two_terms_booked_by_hand_and_described_by_another_app(self):
		_template(HALVES, [("Bankbote half in 10 days", 50, 10), ("Bankbote half in 40 days", 50, 40)])
		invoice = s.sales_invoice(1000.0, payment_terms_template=HALVES)
		name = s.bank_row(self.site.giro, 1200.0, iban=data.CUSTOMER_IBAN)
		hand = self.by_hand(
			name, "pay_invoices", {"invoices": [{"doctype": "Sales Invoice", "name": invoice}]}
		)
		voucher = self.assert_posted(
			self.book(
				{
					"doctype": "Payment Entry",
					"bank_transaction": name,
					"remark": "Invoice paid with more",
					"payment_type": "Receive",
					"party_type": "Customer",
					"party": s.CUSTOMER,
					"amount": "1200.00",
					"references": [{"doctype": "Sales Invoice", "name": invoice, "amount": "1000.00"}],
				}
			)
		)
		found = self.shape("Payment Entry", voucher["name"])
		self.assertEqual(found, hand)
		self.assertEqual(len(found["rows"]), 2)
		self.assertEqual(found["fields"]["unallocated_amount"], 200.0)


class BookingTest(InterfaceCase):
	def test_a_journal_entry_with_a_party_line_on_a_payable_account(self):
		name = s.bank_row(self.site.giro, -300.0)
		voucher = self.assert_posted(
			self.book(
				{
					"doctype": "Journal Entry",
					"bank_transaction": name,
					"remark": "Payment to the supplier",
					"lines": [
						{"account": self.site.giro_ledger, "debit": "0", "credit": "300"},
						{
							"account": self.site.payable,
							"debit": "300",
							"credit": "0",
							"party_type": "Supplier",
							"party": s.SUPPLIER,
						},
					],
				}
			)
		)
		self.assertEqual(
			[line[:4] for line in self.gl("Journal Entry", voucher["name"])],
			sorted([(self.site.payable, 300.0, 0.0, s.SUPPLIER), (self.site.giro_ledger, 0.0, 300.0, "")]),
		)

	def test_nothing_is_recorded_with_a_provider_of_rule_proposals(self):
		name = s.bank_row(self.site.giro, -7.5)
		with mock.patch.object(providers, "after_post") as after_post:
			self.assert_posted(
				self.book(
					{
						"doctype": "Journal Entry",
						"bank_transaction": name,
						"remark": "Bank fee",
						"lines": [
							{"account": self.site.fee, "debit": "7.50", "credit": "0"},
							{"account": self.site.giro_ledger, "debit": "0", "credit": "7.50"},
						],
					}
				)
			)
		after_post.assert_not_called()

	def test_refusals_leave_nothing_behind(self):
		fee = s.bank_row(self.site.giro, -7.5)
		invoice = s.purchase_invoice(595.0, bill_no="IF-1")
		incoming = s.bank_row(self.site.giro, 595.0, iban=data.CUSTOMER_IBAN)
		held = s.bank_row(self.site.giro, -7.5)
		self.assertTrue(
			self.as_user(s.ACCOUNTANT, frappe.get_attr("bankbote.reconciliation.api.hold"), held, "Wait")[
				"ok"
			]
		)

		def journal(row: str, counter: dict, remark: str = "Fee") -> dict:
			return {
				"doctype": "Journal Entry",
				"bank_transaction": row,
				"remark": remark,
				"lines": [counter, {"account": self.site.giro_ledger, "debit": "0", "credit": "7.50"}],
			}

		cases = (
			(
				journal(fee, {"account": self.site.fee, "debit": "7.50", "credit": "0"}, remark=""),
				"spec_invalid",
			),
			(journal(fee, {"account": self.site.fee, "debit": "7.00", "credit": "0"}), "lines_unbalanced"),
			(
				journal(fee, {"account": s.tax_template_account(self.site), "debit": "7.50", "credit": "0"}),
				"tax_account_of_a_template",
			),
			(
				journal(fee, {"account": self.site.payable, "debit": "7.50", "credit": "0"}),
				"account_not_a_counter_account",
			),
			(
				journal(
					fee,
					{
						"account": self.site.fee,
						"debit": "7.50",
						"credit": "0",
						"party_type": "Supplier",
						"party": s.SUPPLIER,
					},
				),
				"party_line_account",
			),
			(
				journal(
					fee,
					{
						"account": self.site.payable,
						"debit": "7.50",
						"credit": "0",
						"party_type": "Supplier",
						"party": "Bankbote Niemand",
					},
				),
				"party_not_found",
			),
			(journal(held, {"account": self.site.fee, "debit": "7.50", "credit": "0"}), "row_held"),
			(
				{
					"doctype": "Payment Entry",
					"bank_transaction": incoming,
					"remark": "Refund",
					"payment_type": "Receive",
					"party_type": "Supplier",
					"party": s.SUPPLIER,
					"amount": "595",
					"references": [{"doctype": "Purchase Invoice", "name": invoice, "amount": "600"}],
				},
				"references_invalid",
			),
			(
				{
					"doctype": "Payment Entry",
					"bank_transaction": incoming,
					"remark": "Refund",
					"payment_type": "Receive",
					"party_type": "Supplier",
					"party": s.DISABLED_SUPPLIER,
					"amount": "595",
					"references": [{"doctype": "Purchase Invoice", "name": invoice, "amount": "595"}],
				},
				"invoice_of_another_party",
			),
		)
		before = self.counts()
		for spec, reason in cases:
			with self.subTest(reason=reason):
				self.assert_refused(self.book(spec), reason)
		self.assertEqual(self.counts(), before)
		self.assertEqual(self.unallocated(fee), 7.5)


def journal_spec(row: str, counter: list[dict], bank: dict, remark: str = "Settlement") -> dict:
	return {"doctype": "Journal Entry", "bank_transaction": row, "remark": remark, "lines": [*counter, bank]}


class PartyAccountTest(InterfaceCase):
	"""A payment books on the party account its invoices are booked on, as the workbench does."""

	def receivable_account(self) -> str:
		parent = frappe.db.get_value("Account", self.site.receivable, "parent_account")
		return s._account("Forderungen Sonder", parent.removesuffix(f" - {s.ABBR}"), "Asset", "Receivable")

	def test_an_invoice_on_a_receivable_account_other_than_the_default(self):
		special = self.receivable_account()
		invoice = s.sales_invoice(500.0, debit_to=special)
		name = s.bank_row(self.site.giro, 500.0, iban=data.CUSTOMER_IBAN)
		hand = self.by_hand(
			name, "pay_invoices", {"invoices": [{"doctype": "Sales Invoice", "name": invoice}]}
		)
		voucher = self.assert_posted(
			self.book(
				{
					"doctype": "Payment Entry",
					"bank_transaction": name,
					"remark": "Invoice paid",
					"payment_type": "Receive",
					"party_type": "Customer",
					"party": s.CUSTOMER,
					"amount": "500",
					"references": [{"doctype": "Sales Invoice", "name": invoice, "amount": "500"}],
				}
			)
		)
		self.assertEqual(frappe.db.get_value("Payment Entry", voucher["name"], "paid_from"), special)
		self.assertEqual(self.shape("Payment Entry", voucher["name"]), hand)

	def test_invoices_on_two_party_accounts_are_paid_separately(self):
		special = self.receivable_account()
		first = s.sales_invoice(100.0, debit_to=special)
		second = s.sales_invoice(100.0)
		name = s.bank_row(self.site.giro, 200.0, iban=data.CUSTOMER_IBAN)
		answer = self.book(
			{
				"doctype": "Payment Entry",
				"bank_transaction": name,
				"remark": "Two invoices",
				"payment_type": "Receive",
				"party_type": "Customer",
				"party": s.CUSTOMER,
				"amount": "200",
				"references": [
					{"doctype": "Sales Invoice", "name": first, "amount": "100"},
					{"doctype": "Sales Invoice", "name": second, "amount": "100"},
				],
			}
		)
		self.assert_refused(answer, "several_party_accounts")


class SettlementTest(InterfaceCase):
	"""A line that declares it settles a tax or liability account may book where a bank entry of the page may not."""

	def bank(self, amount: str, out: bool = True) -> dict:
		return {
			"account": self.site.giro_ledger,
			"debit": "0" if out else amount,
			"credit": amount if out else "0",
		}

	def test_a_payment_to_the_tax_office_on_a_tax_account_a_template_uses(self):
		tax = s.tax_template_account(self.site)
		name = s.bank_row(self.site.giro, -190.0)
		line = {"account": tax, "debit": "190", "credit": "0"}
		self.assert_refused(
			self.book(journal_spec(name, [line], self.bank("190"))), "tax_account_of_a_template"
		)
		voucher = self.assert_posted(
			self.book(journal_spec(name, [line | {"settles": True}], self.bank("190")))
		)
		self.assertIn((tax, 190.0, 0.0), [entry[:3] for entry in self.gl("Journal Entry", voucher["name"])])

	def test_a_settlement_only_on_the_side_that_settles(self):
		tax = s.tax_template_account(self.site)
		name = s.bank_row(self.site.giro, 50.0)
		line = {"account": tax, "debit": "50", "credit": "0", "settles": True}
		other = {"account": self.site.rent, "debit": "0", "credit": "100"}
		bank = self.bank("50", out=False)
		self.assert_refused(self.book(journal_spec(name, [line, other], bank)), "tax_account_of_a_template")
		refund = {"account": tax, "debit": "0", "credit": "50", "settles": True}
		self.assert_posted(self.book(journal_spec(name, [refund], bank)))

	def test_a_party_on_a_liability_account_that_is_no_payable(self):
		wage_tax = s._account("Lohnsteuer Test", "Duties and Taxes", "Liability")
		name = s.bank_row(self.site.giro, -120.0)
		line = {
			"account": wage_tax,
			"debit": "120",
			"credit": "0",
			"party_type": "Supplier",
			"party": s.SUPPLIER,
		}
		self.assert_refused(self.book(journal_spec(name, [line], self.bank("120"))), "party_line_account")
		voucher = self.assert_posted(
			self.book(journal_spec(name, [line | {"settles": True}], self.bank("120")))
		)
		self.assertIn(
			(wage_tax, 120.0, 0.0, s.SUPPLIER),
			[entry[:4] for entry in self.gl("Journal Entry", voucher["name"])],
		)

	def test_never_a_party_on_a_bank_account(self):
		name = s.bank_row(self.site.giro, -10.0)
		line = {
			"account": self.site.savings_ledger,
			"debit": "10",
			"credit": "0",
			"party_type": "Supplier",
			"party": s.SUPPLIER,
			"settles": True,
		}
		self.assert_refused(self.book(journal_spec(name, [line], self.bank("10"))), "party_line_account")

	def group(self, root_type: str) -> str:
		"""A group account of the company with the root type, to put a test account under."""
		filters = {"company": COMPANY, "root_type": root_type, "is_group": 1}
		name = frappe.db.get_value(
			"Account", {**filters, "parent_account": ["is", "set"]}
		) or frappe.db.get_value("Account", filters)
		return name.removesuffix(f" - {s.ABBR}")

	def test_a_settlement_with_a_party_only_on_a_liability_account_and_on_its_side(self):
		input_tax = s._account("Vorsteuer Test", self.group("Asset"), "Asset", "Tax")
		frappe.get_doc(
			{
				"doctype": "Purchase Taxes and Charges Template",
				"title": "Vorsteuer Test",
				"company": COMPANY,
				"taxes": [
					{
						"charge_type": "On Net Total",
						"category": "Total",
						"add_deduct_tax": "Add",
						"account_head": input_tax,
						"description": "Vorsteuer Test",
						"rate": 19,
					}
				],
			}
		).insert(ignore_permissions=True)
		income = s._account("Erloese Test", self.group("Income"), "Income")
		equity = s._account("Kapital Test", self.group("Equity"), "Equity")
		wage_tax = s._account("Lohnsteuer Test", "Duties and Taxes", "Liability")
		party = {"party_type": "Supplier", "party": s.SUPPLIER, "settles": True}
		name = s.bank_row(self.site.giro, -40.0)
		for account in (input_tax, income, equity):
			with self.subTest(account=account):
				line = {"account": account, "debit": "40", "credit": "0", **party}
				self.assert_refused(
					self.book(journal_spec(name, [line], self.bank("40"))), "party_line_account"
				)
		settled = {"account": input_tax, "debit": "40", "credit": "0", "settles": True}
		self.assert_refused(
			self.book(journal_spec(name, [settled], self.bank("40"))), "tax_account_of_a_template"
		)
		deposit = s.bank_row(self.site.giro, 40.0)
		wrong_side = {"account": wage_tax, "debit": "40", "credit": "0", **party}
		other = {"account": self.site.rent, "debit": "0", "credit": "80"}
		self.assert_refused(
			self.book(journal_spec(deposit, [wrong_side, other], self.bank("40", out=False))),
			"party_line_account",
		)

	def test_a_settlement_of_a_template_tax_account_never_with_an_income(self):
		tax = s.tax_template_account(self.site)
		income = s._account("Erloese Test", self.group("Income"), "Income")
		name = s.bank_row(self.site.giro, 119.0)
		lines = [
			{"account": income, "debit": "0", "credit": "100"},
			{"account": tax, "debit": "0", "credit": "19", "settles": True},
		]
		self.assert_refused(
			self.book(journal_spec(name, lines, self.bank("119", out=False))), "settlement_with_other_lines"
		)
		sale = s.bank_row(self.site.giro, 119.0)
		lines = [
			{"account": self.site.rent, "debit": "0", "credit": "100"},
			{"account": tax, "debit": "0", "credit": "19", "settles": True},
		]
		self.assert_refused(
			self.book(journal_spec(sale, lines, self.bank("119", out=False))), "settlement_with_other_lines"
		)
		wage_tax = s._account("Lohnsteuer Test", "Duties and Taxes", "Liability")
		wrong = s.bank_row(self.site.giro, -100.0)
		lines = [
			{"account": tax, "debit": "119", "credit": "0", "settles": True},
			{"account": wage_tax, "debit": "0", "credit": "19", "settles": True},
		]
		self.assert_refused(
			self.book(journal_spec(wrong, lines, self.bank("100"))), "settlement_with_other_lines"
		)
		charge = s.bank_row(self.site.giro, -205.0)
		lines = [
			{"account": tax, "debit": "190", "credit": "0", "settles": True},
			{"account": self.site.rent, "debit": "15", "credit": "0", "settles": True},
		]
		self.assert_posted(self.book(journal_spec(charge, lines, self.bank("205"))))


class CheckVoucherTest(InterfaceCase):
	"""check_voucher answers what book_voucher would, and writes nothing."""

	def fee(self, name: str) -> dict:
		return journal_spec(
			name,
			[{"account": self.site.fee, "debit": "7.50", "credit": "0"}],
			{"account": self.site.giro_ledger, "debit": "0", "credit": "7.50"},
			remark="Fee",
		)

	def test_a_voucher_that_would_be_booked_and_one_that_would_not(self):
		free = s.bank_row(self.site.giro, -7.5)
		held = s.bank_row(self.site.giro, -7.5)
		self.assertTrue(self.as_user(s.ACCOUNTANT, api.hold, held, "Wait")["ok"])
		before = self.counts()
		self.assertEqual(self.as_user(s.ACCOUNTANT, interface.check_voucher, self.fee(free)), {"ok": True})
		self.assert_refused(self.as_user(s.ACCOUNTANT, interface.check_voucher, self.fee(held)), "row_held")
		self.assertEqual(self.counts(), before)
		self.assertEqual(self.unallocated(free), 7.5)
		self.assert_posted(self.book(self.fee(free)))


class VoucherFieldsTest(InterfaceCase):
	"""What ERPNext's own payment of an invoice sets is set here too, and the bank line names its bank account."""

	def test_the_cost_center_of_the_invoice_and_the_bank_account_of_the_bank_line(self):
		invoice = s.sales_invoice(300.0, cost_center=self.site.cost_center)
		name = s.bank_row(self.site.giro, 300.0, iban=data.CUSTOMER_IBAN)
		voucher = self.assert_posted(
			self.book(
				{
					"doctype": "Payment Entry",
					"bank_transaction": name,
					"remark": "Invoice paid",
					"payment_type": "Receive",
					"party_type": "Customer",
					"party": s.CUSTOMER,
					"amount": "300",
					"references": [{"doctype": "Sales Invoice", "name": invoice, "amount": "300"}],
				}
			)
		)
		self.assertEqual(
			frappe.db.get_value("Payment Entry", voucher["name"], "cost_center"), self.site.cost_center
		)
		fee = s.bank_row(self.site.giro, -2.0)
		journal = self.assert_posted(
			self.book(
				journal_spec(
					fee,
					[{"account": self.site.fee, "debit": "2", "credit": "0"}],
					{"account": self.site.giro_ledger, "debit": "0", "credit": "2"},
				)
			)
		)
		self.assertEqual(
			frappe.db.get_value(
				"Journal Entry Account",
				{"parent": journal["name"], "account": self.site.giro_ledger},
				"bank_account",
			),
			self.site.giro,
		)
