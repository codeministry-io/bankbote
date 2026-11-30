"""The facts the reconciliation works on, without a bench: frozen, exact amounts, unknown apart from empty."""

import dataclasses
from decimal import Decimal
from unittest import TestCase

from bankbote.reconciliation import facts
from bankbote.reconciliation.facts import UNKNOWN, Settings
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

	def test_masks_all_but_the_first_and_last_four_characters(self):
		self.assertEqual(facts.mask_iban("DE17 1234 5678 0000 0000 01"), "DE17…0001")

	def test_masks_a_short_value_completely(self):
		self.assertEqual(facts.mask_iban("DE171234"), "…")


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
