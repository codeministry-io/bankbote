"""The interface for the sister apps on a site: the bank-side settings of a company, and a voucher another app
describes, booked with the workbench's own builder, checks and read-back. A voucher booked by hand in the workbench
and the same voucher described by another app for the same row are the same voucher, apart from the remark."""

from unittest import mock

import frappe

from bankbote import interface
from bankbote.reconciliation import facts, providers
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
				"functions": ["bank_settings", "book_voucher", "describe"],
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
				"cash_accounting": False,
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
