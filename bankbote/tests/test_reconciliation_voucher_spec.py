"""The voucher another app asks the workbench to book for a bank row, read and checked without a bench."""

from datetime import date
from decimal import Decimal
from unittest import TestCase

from bankbote.reconciliation import voucher_spec as vs
from bankbote.reconciliation.facts import BankRow

BANK = "1200 Giro - BBN"
FEES = "4970 Nebenkosten des Geldverkehrs - BBN"
RENT = "4210 Miete - BBN"
PAYABLE = "1600 Verbindlichkeiten - BBN"


def row(amount: str = "-7.50", unallocated: str | None = None) -> BankRow:
	value = Decimal(amount)
	return BankRow(
		name="ACC-BTN-2027-00001",
		bank_account="Giro - Muster Bank",
		date=date(2027, 1, 15),
		deposit=value if value > 0 else Decimal(0),
		withdrawal=-value if value < 0 else Decimal(0),
		unallocated=Decimal(unallocated) if unallocated is not None else abs(value),
		currency="EUR",
	)


def journal(**changes) -> dict:
	return {
		"doctype": "Journal Entry",
		"bank_transaction": "ACC-BTN-2027-00001",
		"remark": "Bank fee, Automatisierungsbote",
		"lines": [
			{"account": FEES, "debit": Decimal("7.50"), "credit": Decimal(0)},
			{"account": BANK, "debit": Decimal(0), "credit": Decimal("7.50")},
		],
	} | changes


def payment(**changes) -> dict:
	return {
		"doctype": "Payment Entry",
		"bank_transaction": "ACC-BTN-2027-00001",
		"remark": "Invoice paid, Automatisierungsbote",
		"payment_type": "Receive",
		"party_type": "Customer",
		"party": "Muster GmbH",
		"amount": Decimal("1190.00"),
		"references": [{"doctype": "Sales Invoice", "name": "ACC-SINV-2027-00001", "amount": "1000.00"}],
		"unallocated": Decimal("190.00"),
	} | changes


class SpecTest(TestCase):
	def refused(self, spec: object, bank_row: BankRow | None = None) -> tuple[str, str]:
		with self.assertRaises(vs.Refused) as caught:
			vs.read(spec, bank_row or row(), BANK)
		return caught.exception.code, caught.exception.field

	def test_a_journal_entry_of_the_row_is_read_with_its_lines(self):
		spec = vs.read(journal(), row(), BANK)
		self.assertEqual(
			spec,
			vs.Spec(
				doctype="Journal Entry",
				bank_transaction="ACC-BTN-2027-00001",
				bank_ledger=BANK,
				remark="Bank fee, Automatisierungsbote",
				lines=(
					vs.Line(FEES, Decimal("7.50"), Decimal(0)),
					vs.Line(BANK, Decimal(0), Decimal("7.50")),
				),
			),
		)

	def test_a_journal_entry_may_have_several_lines_and_party_lines(self):
		lines = [
			{"account": BANK, "debit": "0", "credit": "300.00"},
			{
				"account": PAYABLE,
				"debit": "200.00",
				"credit": "0",
				"party_type": "Supplier",
				"party": "Finanzamt",
			},
			{"account": RENT, "debit": 100, "credit": 0},
		]
		spec = vs.read(journal(lines=lines), row("-300.00"), BANK)
		self.assertEqual(
			spec.lines,
			(
				vs.Line(BANK, Decimal(0), Decimal("300.00")),
				vs.Line(PAYABLE, Decimal("200.00"), Decimal(0), "Supplier", "Finanzamt"),
				vs.Line(RENT, Decimal(100), Decimal(0)),
			),
		)
		self.assertEqual(spec.counter_lines, spec.lines[1:])

	def test_a_line_may_declare_that_it_settles_a_tax_or_liability_account(self):
		lines = [
			{"account": BANK, "debit": "0", "credit": "300.00"},
			{"account": PAYABLE, "debit": "300.00", "credit": "0", "settles": True},
		]
		spec = vs.read(journal(lines=lines), row("-300.00"), BANK)
		self.assertEqual(spec.lines[1], vs.Line(PAYABLE, Decimal("300.00"), Decimal(0), settles=True))
		self.assertFalse(spec.lines[0].settles)
		lines[1]["settles"] = "yes"
		self.assertEqual(self.refused(journal(lines=lines), row("-300.00")), ("line_invalid", "lines"))
		lines[1]["settles"] = False
		lines[0]["settles"] = True
		self.assertEqual(self.refused(journal(lines=lines), row("-300.00")), ("bank_line_invalid", "lines"))

	def test_a_deposit_is_debited_to_the_bank(self):
		lines = [
			{"account": BANK, "debit": "12.00", "credit": "0"},
			{"account": RENT, "debit": "0", "credit": "12.00"},
		]
		self.assertEqual(len(vs.read(journal(lines=lines), row("12.00"), BANK).lines), 2)
		self.assertEqual(self.refused(journal(lines=lines)), ("bank_line_invalid", "lines"))

	def test_the_bank_line_holds_the_unallocated_amount_of_the_row_exactly_once(self):
		self.assertEqual(self.refused(journal(), row("-7.50", "5.00")), ("bank_line_invalid", "lines"))
		twice = [
			{"account": BANK, "debit": "7.50", "credit": "0"},
			{"account": BANK, "debit": "0", "credit": "7.50"},
		]
		self.assertEqual(self.refused(journal(lines=twice)), ("bank_line_invalid", "lines"))
		none = [
			{"account": FEES, "debit": "7.50", "credit": "0"},
			{"account": RENT, "debit": "0", "credit": "7.50"},
		]
		self.assertEqual(self.refused(journal(lines=none)), ("bank_line_invalid", "lines"))
		with_party = [
			{"account": FEES, "debit": "7.50", "credit": "0"},
			{"account": BANK, "debit": "0", "credit": "7.50", "party_type": "Supplier", "party": "Muster AG"},
		]
		self.assertEqual(self.refused(journal(lines=with_party)), ("bank_line_invalid", "lines"))

	def test_the_lines_balance(self):
		lines = [
			{"account": FEES, "debit": "7.00", "credit": "0"},
			{"account": BANK, "debit": "0", "credit": "7.50"},
		]
		self.assertEqual(self.refused(journal(lines=lines)), ("lines_unbalanced", "lines"))

	def test_a_line_that_does_not_have_the_documented_form_is_refused(self):
		bank = {"account": BANK, "debit": "0", "credit": "7.50"}
		for line in (
			"4970",
			{"account": "", "debit": "7.50", "credit": "0"},
			{"account": FEES, "debit": "7.50"},
			{"account": FEES, "debit": "7.50", "credit": "0", "cost_center": "Main"},
			{"account": FEES, "debit": "7.50", "credit": "7.50"},
			{"account": FEES, "debit": "0", "credit": "0"},
			{"account": FEES, "debit": "-7.50", "credit": "0"},
			{"account": FEES, "debit": "7.50", "credit": "0", "party_type": "Supplier"},
			{"account": FEES, "debit": "7.50", "credit": "0", "party_type": "", "party": "Muster AG"},
			{"account": FEES, "debit": "7.50", "credit": "0", "party_type": 1, "party": "Muster AG"},
		):
			with self.subTest(line=line):
				self.assertEqual(self.refused(journal(lines=[line, bank])), ("line_invalid", "lines"))
		for lines in ("lines", [bank], []):
			with self.subTest(lines=lines):
				self.assertEqual(self.refused(journal(lines=lines)), ("line_invalid", "lines"))

	def test_an_amount_is_exact(self):
		for value in (7.5, True, None, "seven", "NaN", "Infinity", [1]):
			with self.subTest(value=value):
				lines = [
					{"account": FEES, "debit": value, "credit": "0"},
					{"account": BANK, "debit": "0", "credit": "7.50"},
				]
				self.assertEqual(self.refused(journal(lines=lines)), ("amount_invalid", "lines"))
		self.assertEqual(self.refused(payment(amount=1190.0), row("1190.00")), ("amount_invalid", "amount"))

	def test_the_spec_names_the_row_a_known_doctype_and_a_remark(self):
		self.assertEqual(self.refused("spec"), ("spec_invalid", "spec"))
		self.assertEqual(self.refused(journal(cost_center="Main")), ("spec_invalid", "cost_center"))
		self.assertEqual(
			self.refused(journal(bank_transaction="OTHER")), ("spec_invalid", "bank_transaction")
		)
		self.assertEqual(self.refused(journal(doctype="Sales Invoice")), ("spec_invalid", "doctype"))
		for remark in ("", "   ", None, "x" * (vs.MAX_REMARK + 1)):
			with self.subTest(remark=remark):
				self.assertEqual(self.refused(journal(remark=remark)), ("spec_invalid", "remark"))
		self.assertEqual(vs.read(journal(remark="  Fee  "), row(), BANK).remark, "Fee")

	def test_a_journal_entry_names_no_payment_fields(self):
		self.assertEqual(self.refused(journal(party="Muster GmbH")), ("spec_invalid", "party"))
		self.assertEqual(self.refused(payment(lines=[]), row("1190.00")), ("spec_invalid", "lines"))

	def test_a_payment_of_invoices_is_read_with_its_references(self):
		spec = vs.read(payment(), row("1190.00"), BANK)
		self.assertEqual(
			spec,
			vs.Spec(
				doctype="Payment Entry",
				bank_transaction="ACC-BTN-2027-00001",
				bank_ledger=BANK,
				remark="Invoice paid, Automatisierungsbote",
				payment_type="Receive",
				party_type="Customer",
				party="Muster GmbH",
				amount=Decimal("1190.00"),
				references=(vs.Reference("Sales Invoice", "ACC-SINV-2027-00001", Decimal("1000.00")),),
				unallocated=Decimal("190.00"),
			),
		)
		self.assertEqual(spec.counter_lines, ())

	def test_a_payment_without_references_or_the_rest_left_open(self):
		spec = vs.read(payment(references=[], unallocated=None), row("1190.00"), BANK)
		self.assertEqual((spec.references, spec.unallocated), ((), None))
		paid = payment(
			payment_type="Pay",
			party_type="Supplier",
			party="Muster AG",
			amount="595.00",
			references=[{"doctype": "Purchase Invoice", "name": "ACC-PINV-2027-00001", "amount": "595.00"}],
			unallocated="0",
		)
		self.assertEqual(vs.read(paid, row("-595.00"), BANK).unallocated, Decimal(0))

	def test_a_payment_fits_the_row(self):
		self.assertEqual(self.refused(payment(), row("1000.00")), ("amount_invalid", "amount"))
		self.assertEqual(self.refused(payment(), row("-1190.00")), ("spec_invalid", "payment_type"))
		self.assertEqual(
			self.refused(payment(payment_type="Internal Transfer"), row("1190.00")),
			("spec_invalid", "payment_type"),
		)

	def test_a_payment_names_a_customer_or_a_supplier(self):
		for changes in ({"party_type": "Employee"}, {"party_type": ""}, {"party": ""}, {"party": 3}):
			with self.subTest(changes=changes):
				field = "party" if "party" in changes else "party_type"
				self.assertEqual(self.refused(payment(**changes), row("1190.00")), ("spec_invalid", field))

	def test_a_refund_from_a_supplier_is_received_against_its_purchase_invoices(self):
		refund = payment(
			party_type="Supplier",
			references=[{"doctype": "Purchase Invoice", "name": "ACC-PINV-2027-00002", "amount": "1190.00"}],
			unallocated=None,
		)
		self.assertEqual(vs.read(refund, row("1190.00"), BANK).party_type, "Supplier")
		self.assertEqual(
			self.refused(payment(party_type="Supplier"), row("1190.00")), ("references_invalid", "references")
		)

	def test_the_references_are_open_invoices_of_the_party_kind_within_the_amount(self):
		for references in (
			"ACC-SINV-2027-00001",
			[{"doctype": "Purchase Invoice", "name": "ACC-PINV-2027-00001", "amount": "1000.00"}],
			[{"doctype": "Sales Invoice", "name": "", "amount": "1000.00"}],
			[{"doctype": "Sales Invoice", "name": "ACC-SINV-2027-00001", "amount": "0"}],
			[{"doctype": "Sales Invoice", "name": "ACC-SINV-2027-00001"}],
			[{"doctype": "Sales Invoice", "name": "ACC-SINV-2027-00001", "amount": "1", "term": "Half"}],
			[
				{"doctype": "Sales Invoice", "name": "ACC-SINV-2027-00001", "amount": "500.00"},
				{"doctype": "Sales Invoice", "name": "ACC-SINV-2027-00001", "amount": "500.00"},
			],
			[{"doctype": "Sales Invoice", "name": "ACC-SINV-2027-00001", "amount": "1190.01"}],
		):
			with self.subTest(references=references):
				spec = payment(references=references, unallocated=None)
				self.assertEqual(self.refused(spec, row("1190.00")), ("references_invalid", "references"))
		self.assertEqual(
			self.refused(payment(unallocated="0"), row("1190.00")), ("references_invalid", "unallocated")
		)
		self.assertEqual(
			self.refused(payment(unallocated="x"), row("1190.00")), ("amount_invalid", "unallocated")
		)
