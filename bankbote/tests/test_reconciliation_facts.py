"""The facts the reconciliation works on, without a bench: frozen, exact amounts, unknown apart from empty."""

import dataclasses
from decimal import Decimal
from unittest import TestCase

from bankbote.reconciliation import facts
from bankbote.reconciliation.facts import (
	UNKNOWN,
	DiscountAccount,
	InvoiceDetails,
	InvoiceItem,
	InvoiceTax,
	ItemTax,
	PaymentTerm,
	Settings,
)
from bankbote.tests import reconciliation_data as data


class UnknownTest(TestCase):
	def test_unknown_is_neither_empty_nor_known(self):
		self.assertFalse(facts.is_known(UNKNOWN))
		self.assertTrue(facts.is_known(""))
		self.assertTrue(facts.is_known(None))
		self.assertNotEqual(UNKNOWN, "")
		self.assertEqual(repr(UNKNOWN), "UNKNOWN")

	def test_has_value_only_for_a_known_text_with_content(self):
		self.assertFalse(facts.has_value(UNKNOWN))
		self.assertFalse(facts.has_value(""))
		self.assertFalse(facts.has_value("  "))
		self.assertTrue(facts.has_value("RE-1"))


class IbanTest(TestCase):
	def test_normalises_spaces_and_case(self):
		self.assertEqual(facts.normalise_iban(" de17 1234 5678 0000 0000 01 "), data.GIRO_IBAN)

	def test_shows_an_iban_in_full_in_groups_of_four(self):
		self.assertEqual(facts.group_iban(" de17123456780000000001"), "DE17 1234 5678 0000 0000 01")
		self.assertEqual(facts.group_iban("DE17 1234 5678 0000 0000 01"), "DE17 1234 5678 0000 0000 01")
		self.assertEqual(facts.group_iban("DE1712"), "DE17 12")


class BankRowTest(TestCase):
	def test_reads_floats_as_exact_amounts(self):
		row = data.row(deposit=0.1, unallocated=0.1)
		self.assertEqual((row.deposit, row.withdrawal, row.unallocated), (Decimal("0.1"), 0, Decimal("0.1")))
		self.assertEqual((row.direction, row.amount, row.allocated), ("in", Decimal("0.1"), 0))

	def test_a_withdrawal_goes_out(self):
		row = data.row(deposit=0.0, withdrawal=952.0, unallocated=500.0)
		self.assertEqual((row.direction, row.amount, row.allocated), ("out", Decimal(952), Decimal(452)))

	def test_is_frozen(self):
		with self.assertRaises(dataclasses.FrozenInstanceError):
			data.row().name = "other"  # type: ignore[misc]

	def test_refuses_a_row_that_is_neither_or_both_directions(self):
		for deposit, withdrawal in ((0, 0), (1, 1), (-1, 0), (0, -1)):
			with self.subTest(deposit=deposit, withdrawal=withdrawal), self.assertRaises(ValueError):
				data.row(deposit=deposit, withdrawal=withdrawal, unallocated=0)

	def test_refuses_an_unallocated_amount_outside_the_amount(self):
		for unallocated in (-1, 1190.01):
			with self.subTest(unallocated=unallocated), self.assertRaises(ValueError):
				data.row(unallocated=unallocated)

	def test_optional_facts_are_unknown_unless_given(self):
		row = data.unknown_row()
		for name in (
			"description",
			"reference_number",
			"counterparty_name",
			"counterparty_iban",
			"transaction_id",
			"transaction_type",
			"party_type",
			"party",
		):
			with self.subTest(name=name):
				self.assertIs(getattr(row, name), UNKNOWN)
		self.assertEqual((row.reserved_by, row.reserved_doctype, row.hold_note), ("", "", None))

	def test_a_field_of_the_app_is_unknown_when_the_site_does_not_have_it(self):
		row = data.row(fields=(("bankbote_end_to_end_id", ""), ("bankbote_purpose_code", "SALA")))
		self.assertEqual(row.field("bankbote_end_to_end_id"), "")
		self.assertEqual(row.field("bankbote_purpose_code"), "SALA")
		self.assertIs(row.field("bankbote_mandate_reference"), UNKNOWN)

	def test_texts_are_the_known_description_and_reference(self):
		self.assertEqual(data.row(reference_number="R-1").texts, ("Invoice RE-2027-0003 thank you", "R-1"))
		self.assertEqual(data.unknown_row().texts, ())


class OpenInvoiceTest(TestCase):
	def test_the_direction_follows_the_doctype(self):
		self.assertEqual(data.sales_invoice().direction, "in")
		self.assertEqual(data.purchase_invoice().direction, "out")

	def test_reads_the_outstanding_amount_exactly(self):
		self.assertEqual(data.sales_invoice(outstanding=0.3).outstanding, Decimal("0.3"))

	def test_refuses_another_doctype(self):
		with self.assertRaises(ValueError):
			data.sales_invoice(doctype="Sales Order")


class PostedVoucherTest(TestCase):
	def test_reads_the_amount_exactly(self):
		self.assertEqual(data.payment(amount=0.1).amount, Decimal("0.1"))

	def test_refuses_an_unknown_direction(self):
		with self.assertRaises(ValueError):
			data.payment(direction="sideways")


class OwnBankAccountTest(TestCase):
	def test_a_payment_service_account_has_the_account_number_the_connector_sets(self):
		self.assertTrue(data.SERVICE.is_payment_service)
		self.assertTrue(
			dataclasses.replace(data.SERVICE, account_number=" paypal:ab2cdefgh3jmn:eur").is_payment_service
		)
		self.assertFalse(data.GIRO.is_payment_service)
		self.assertFalse(dataclasses.replace(data.GIRO, account_number=UNKNOWN).is_payment_service)


class SettingsTest(TestCase):
	def test_defaults(self):
		settings = Settings()
		self.assertEqual(settings.transfer_window_days, 5)
		self.assertEqual((settings.transit_account, settings.fee_account), ("", ""))
		self.assertEqual(settings.payment_service_ibans, frozenset())

	def test_normalises_the_ibans_of_payment_services(self):
		self.assertEqual(
			Settings(payment_service_ibans=("de06 1234 5678 0000 0000 05",)).payment_service_ibans,
			frozenset({data.SERVICE_IBAN}),
		)

	def test_refuses_a_pattern_that_is_no_regular_expression(self):
		with self.assertRaises(ValueError):
			Settings(sales_invoice_pattern="RE-(")

	def test_refuses_a_negative_window(self):
		with self.assertRaises(ValueError):
			Settings(transfer_window_days=-1)

	def test_has_no_discount_accounts_and_no_cash_accounting_unless_given(self):
		settings = Settings()
		self.assertEqual((settings.discount_accounts, settings.cash_accounting), ((), False))
		self.assertIsNone(settings.discount_account(facts.GRANTED, "1776 - USt 19 % - EX"))

	def test_finds_the_discount_account_of_a_side_and_a_key(self):
		granted = DiscountAccount(facts.GRANTED, tax_account="1776", discount_account="8736")
		received = DiscountAccount(facts.RECEIVED, tax_account="1776", discount_account="3736")
		without = DiscountAccount(facts.GRANTED, item_account="8125", discount_account="8743")
		settings = Settings(discount_accounts=(granted, received, without))
		self.assertIs(settings.discount_account(facts.GRANTED, "1776"), granted)
		self.assertIs(settings.discount_account(facts.RECEIVED, "1776"), received)
		self.assertIs(settings.discount_account(facts.GRANTED, "8125"), without)
		self.assertIsNone(settings.discount_account(facts.RECEIVED, "8125"))

	def test_refuses_two_discount_accounts_for_one_side_and_key(self):
		with self.assertRaises(ValueError):
			Settings(
				discount_accounts=(
					DiscountAccount(facts.GRANTED, tax_account="1776", discount_account="8736"),
					DiscountAccount(facts.GRANTED, tax_account="1776", discount_account="8730"),
				)
			)


class DiscountAccountTest(TestCase):
	def test_is_keyed_by_a_tax_account_or_an_account_without_tax(self):
		self.assertEqual(
			DiscountAccount(facts.GRANTED, tax_account="1776", discount_account="8736").key, "1776"
		)
		self.assertEqual(
			DiscountAccount(facts.GRANTED, item_account="8125", discount_account="8743").key, "8125"
		)

	def test_books_a_discount_received_on_reverse_charge_on_the_account_of_the_line(self):
		row = DiscountAccount(facts.RECEIVED, tax_account="1787", use_item_account=True)
		self.assertEqual((row.key, row.discount_account), ("1787", ""))

	def test_refuses_what_the_table_cannot_hold(self):
		for values in (
			{"side": "Sideways", "tax_account": "1776", "discount_account": "8736"},
			{"side": facts.GRANTED, "discount_account": "8736"},
			{
				"side": facts.GRANTED,
				"tax_account": "1776",
				"item_account": "8400",
				"discount_account": "8736",
			},
			{"side": facts.GRANTED, "tax_account": "1776"},
			{
				"side": facts.RECEIVED,
				"tax_account": "1787",
				"discount_account": "3736",
				"use_item_account": True,
			},
			{"side": facts.GRANTED, "tax_account": "1776", "use_item_account": True},
			{"side": facts.RECEIVED, "item_account": "3400", "use_item_account": True},
		):
			with self.subTest(values=values), self.assertRaises(ValueError):
				DiscountAccount(**values)


class InvoiceDetailsTest(TestCase):
	def test_reads_every_amount_exactly(self):
		details = InvoiceDetails(
			grand_total=0.3,
			company_currency="EUR",
			terms=(PaymentTerm(outstanding=0.3, discount=0.1, discounted_amount=0.2),),
			taxes=(InvoiceTax("1776", 19.5),),
			items=(InvoiceItem("8400", "8400", 0.1, (ItemTax(0, 19.5, 0.02),)),),
			credited=0.1,
			rounding_adjustment=0.01,
		)
		self.assertEqual(
			(details.grand_total, details.credited, details.rounding_adjustment),
			(Decimal("0.3"), Decimal("0.1"), Decimal("0.01")),
		)
		(term,) = details.terms
		self.assertEqual(
			(term.outstanding, term.discount, term.discounted_amount, term.discount_type),
			(Decimal("0.3"), Decimal("0.1"), Decimal("0.2"), facts.PERCENTAGE),
		)
		self.assertEqual(details.taxes[0].rate, Decimal("19.5"))
		((item_tax,),) = [item.taxes for item in details.items]
		self.assertEqual(
			(details.items[0].net, item_tax.rate, item_tax.amount),
			(Decimal("0.1"), Decimal("19.5"), Decimal("0.02")),
		)
		self.assertEqual(
			(details.taxes[0].deduct, details.taxes[0].charge_type, details.taxes[0].category),
			(False, "On Net Total", "Total"),
		)

	def test_refuses_a_line_taxed_by_a_row_the_invoice_does_not_have(self):
		for row in (-1, 1):
			with self.subTest(row=row), self.assertRaises(ValueError):
				InvoiceDetails(
					grand_total=119,
					company_currency="EUR",
					terms=(),
					taxes=(InvoiceTax("1776", 19),),
					items=(InvoiceItem("8400", "8400", 100, (ItemTax(row, 19, 19),)),),
				)

	def test_refuses_a_term_with_another_kind_of_discount_or_a_negative_one(self):
		for values in ({"discount_type": "Days"}, {"discount_type": ""}, {"discount": -2}):
			with self.subTest(values=values), self.assertRaises(ValueError):
				PaymentTerm(outstanding=100, **values)

	def test_an_invoice_names_the_side_of_its_discount_and_has_no_details_unless_given(self):
		self.assertEqual(data.sales_invoice().discount_side, facts.GRANTED)
		self.assertEqual(data.purchase_invoice().discount_side, facts.RECEIVED)
		self.assertIsNone(data.sales_invoice().details)


class VatTransferPairTest(TestCase):
	def pair(
		self,
		not_due: str = "1766 - USt nicht fällig 19 % - BBN",
		due: str = "1776 - USt 19 % - BBN",
		rate=19.0,
	):
		return facts.VatTransferPair(not_due=not_due, due=due, rate=rate)

	def test_a_pair_keeps_its_rate_exact(self):
		self.assertEqual(self.pair(rate=19.0).rate, Decimal("19.0"))
		with self.assertRaises(dataclasses.FrozenInstanceError):
			self.pair().rate = Decimal(7)

	def test_a_pair_has_a_rate_above_zero_and_two_accounts(self):
		for rate in (0, -7):
			with self.subTest(rate=rate), self.assertRaises(ValueError):
				self.pair(rate=rate)
		with self.assertRaises(ValueError):
			self.pair(due="1766 - USt nicht fällig 19 % - BBN")

	def test_cash_accounting_is_the_one_switch_and_holds_without_pairs_as_after_migrate(self):
		pair = self.pair()
		self.assertEqual(Settings().vat_transfer_pairs, ())
		marked = Settings(cash_accounting=True)
		self.assertTrue(marked.cash_accounting)
		self.assertEqual(marked.vat_transfer_pairs, ())
		self.assertEqual(
			Settings(cash_accounting=True, vat_transfer_pairs=(pair,)).vat_transfer_pairs, (pair,)
		)
		# No second switch derived from the pairs: a company marked without pairs is not one without the transfer.
		for settings in (Settings(), marked):
			with self.subTest(settings=settings):
				self.assertFalse(hasattr(settings, "vat_transfer"))

	def test_an_account_is_in_one_pair_only_in_either_column(self):
		first = self.pair()
		for second in (
			self.pair(due="1771 - USt 7 % - BBN", rate=7),
			self.pair(not_due="1761 - USt nicht fällig 7 % - BBN", rate=7),
			self.pair(not_due="1776 - USt 19 % - BBN", due="1777 - USt - BBN"),
		):
			with self.subTest(second=second), self.assertRaises(ValueError):
				Settings(vat_transfer_pairs=(first, second))

	def test_the_pair_of_an_account_is_found_by_either_column(self):
		first = self.pair()
		second = self.pair("1761 - USt nicht fällig 7 % - BBN", "1771 - USt 7 % - BBN", 7)
		settings = Settings(cash_accounting=True, vat_transfer_pairs=(first, second))
		self.assertEqual(settings.vat_transfer_pair("1761 - USt nicht fällig 7 % - BBN"), second)
		self.assertIsNone(settings.vat_transfer_pair("1771 - USt 7 % - BBN"))
		self.assertEqual(settings.vat_transfer_due_pair("1771 - USt 7 % - BBN"), second)
		self.assertIsNone(settings.vat_transfer_due_pair("1761 - USt nicht fällig 7 % - BBN"))
