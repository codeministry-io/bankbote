"""The transfer of output tax from not yet due to due with each payment to a sales invoice of a company taxed on
payments received, without a bench (section 20 UStG, section 13 (1) no. 1 (b) UStG)."""

import csv
import dataclasses
from datetime import date
from decimal import Decimal
from pathlib import Path
from unittest import TestCase

from bankbote.reconciliation import allocation, cash_accounting
from bankbote.reconciliation.cash_accounting import (
	ItemTaxDetail,
	Refusal,
	Settlement,
	TaxRow,
	TransferRow,
	VatTransfer,
	VatTransferDetails,
)
from bankbote.reconciliation.facts import (
	AGREED_CONSIDERATION,
	TAX_REGIME_APP_FAILED,
	TAX_REGIME_APP_TOO_OLD,
	Settings,
	Taxation,
	VatShare,
	VatTransferPair,
)
from bankbote.tests import reconciliation_data as data
from bankbote.tests.vat_share import SHARE

NOT_DUE_19 = "1766 - Umsatzsteuer nicht fällig 19 % - BBN"
DUE_19 = "1776 - Umsatzsteuer 19 % - BBN"
NOT_DUE_7 = "1761 - Umsatzsteuer nicht fällig 7 % - BBN"
DUE_7 = "1771 - Umsatzsteuer 7 % - BBN"
PAIR_19 = VatTransferPair(NOT_DUE_19, DUE_19, Decimal(19))
PAIR_7 = VatTransferPair(NOT_DUE_7, DUE_7, Decimal(7))
DAY = date(2027, 3, 1)


def regime(*rows: tuple[str, date], **values) -> Taxation:
	"""The tax regime ERP-Germany records: per row its kind of VAT taxation and the day it starts."""

	def regime_on(found, day):
		return next((row for row in reversed(found) if row["from_date"] <= day), None)

	return Taxation(
		rows=tuple({"vat_taxation": kind, "from_date": start} for kind, start in rows),
		regime_on=regime_on,
		recorded=True,
		**values,
	)


RECEIVED = regime(("Received Consideration", date(2027, 1, 1)))
AGREED = regime(("Agreed Consideration", date(2027, 1, 1)))
SETTINGS = Settings(taxation=RECEIVED, vat_transfer_pairs=(PAIR_19, PAIR_7))


def invoice(name: str = "RE-1", outstanding: float = 1190.0, **values):
	return data.sales_invoice(name=name, outstanding=outstanding, **values)


def lines(*taxed: tuple[float, float]) -> tuple[ItemTaxDetail, ...]:
	"""The item-wise tax details of a tax row: rate and taxable amount per line."""
	return tuple(ItemTaxDetail(rate=rate, taxable=amount) for rate, amount in taxed)


def tax_row(account: str, rate: float, amount: float, base: float | None, values: dict) -> TaxRow:
	"""A tax row whose one line is taxed at its rate on ``base``, by default the net amount its tax comes from."""
	base = amount * 100 / rate if base is None else base
	return TaxRow(
		**{"account": account, "amount": amount, "rate": rate, "item_taxes": lines((rate, base))} | values
	)


def tax19(amount: float = 190.0, base: float | None = None, **values) -> TaxRow:
	return tax_row(NOT_DUE_19, 19.0, amount, base, values)


def tax7(amount: float = 35.0, base: float | None = None, **values) -> TaxRow:
	return tax_row(NOT_DUE_7, 7.0, amount, base, values)


def details(name: str = "RE-1", gross: float = 1190.0, taxes=None, **values) -> VatTransferDetails:
	taxes = (tax19(),) if taxes is None else taxes
	total = values.pop("total_taxes", sum(row.amount for row in taxes))
	net = values.pop("net_total", Decimal(repr(gross)) - total)
	return VatTransferDetails(
		invoice=name, grand_total=gross, net_total=net, total_taxes=total, taxes=taxes, **values
	)


def paid(voucher: str = "PE-1", amount: float = 595.0, docstatus: int = 1, **values) -> Settlement:
	"""A Payment Ledger Entry of a voucher against the invoice: negative where it lowers the outstanding amount."""
	return Settlement(
		**{"voucher_type": "Payment Entry", "voucher_no": voucher, "amount": -amount, "docstatus": docstatus}
		| values
	)


def rows(
	voucher: str = "PE-1", amount: float = 95.0, invoice_name: str = "RE-1", pair=PAIR_19, **values
) -> tuple[TransferRow, ...]:
	"""The two rows of a payment that transfer ``amount`` of the invoice's tax on the pair."""
	description = cash_accounting.DESCRIPTION.format(invoice=invoice_name, rate=f"{pair.rate.normalize():f}")
	common = {
		"payment_entry": voucher,
		"docstatus": 1,
		"amount": amount,
		"description": description,
		"settles": ((invoice_name, Decimal(595)),),
	} | values
	return (
		TransferRow(account=pair.not_due, add_deduct="Deduct", **common),
		TransferRow(account=pair.due, add_deduct="Add", **common),
	)


def pay(
	amount: float,
	*invoices,
	settings: Settings = SETTINGS,
	share: VatShare = SHARE,
	day: date = DAY,
	**by_name,
):
	invoices = invoices or (invoice(),)
	found = by_name or {item.name: details(item.name, float(item.outstanding)) for item in invoices}
	result = allocation.allocate(data.row(deposit=amount, unallocated=amount), invoices)
	return cash_accounting.vat_transfers(result, found, settings, day, share)


class Case(TestCase):
	def assert_refused(self, outcome, code: str, **params: str):
		self.assertIsInstance(outcome, Refusal)
		self.assertEqual((outcome.code, dict(outcome.params)), (code, params))
		self.assertEqual(outcome.as_dict()["template"], cash_accounting.TEMPLATES[code])


class FullPaymentTest(Case):
	"""A payment that settles an invoice transfers the whole tax of each rate."""

	def test_a_full_payment_at_19_percent_transfers_the_tax_of_the_invoice(self):
		outcome = pay(1190.0)
		self.assertEqual(outcome, (VatTransfer("RE-1", PAIR_19, Decimal("190.00")),))
		self.assertEqual(
			outcome[0].rows(), ((NOT_DUE_19, "Deduct", Decimal("190.00")), (DUE_19, "Add", Decimal("190.00")))
		)
		self.assertEqual(outcome[0].description_params(), {"invoice": "RE-1", "rate": "19"})

	def test_a_full_payment_of_an_invoice_at_19_and_7_percent_transfers_each_rate(self):
		item = invoice(outstanding=1725.0)
		outcome = pay(1725.0, item, **{"RE-1": details(gross=1725.0, taxes=(tax19(), tax7()))})
		self.assertEqual(
			outcome,
			(VatTransfer("RE-1", PAIR_19, Decimal("190.00")), VatTransfer("RE-1", PAIR_7, Decimal("35.00"))),
		)

	def test_one_payment_to_two_invoices_transfers_the_tax_of_each(self):
		first, second = invoice("RE-1"), invoice("RE-2", 535.0)
		outcome = pay(
			1725.0,
			first,
			second,
			**{"RE-1": details("RE-1"), "RE-2": details("RE-2", 535.0, (tax7(),))},
		)
		self.assertEqual(
			outcome,
			(VatTransfer("RE-1", PAIR_19, Decimal("190.00")), VatTransfer("RE-2", PAIR_7, Decimal("35.00"))),
		)

	def test_two_tax_rows_on_one_account_are_one_transfer(self):
		outcome = pay(
			1190.0, **{"RE-1": details(taxes=(tax19(100.0, base=1000.0), tax19(90.0, base=1000.0)))}
		)
		self.assertEqual(outcome, (VatTransfer("RE-1", PAIR_19, Decimal("190.00")),))

	def test_the_description_names_the_invoice_as_a_word_of_its_own_and_the_rate(self):
		self.assertEqual(
			cash_accounting.DESCRIPTION.format(invoice="RE-1", rate="19"), "VAT transfer RE-1 19 %"
		)
		self.assertEqual(
			cash_accounting.named_invoices("VAT transfer RE-1 19 %", ("RE-1", "RE-2")), frozenset({"RE-1"})
		)

	def test_nothing_is_transferred_on_agreed_consideration_without_the_app_or_for_a_purchase_invoice(self):
		pairs = (PAIR_19,)
		for settings in (
			Settings(),
			Settings(vat_transfer_pairs=pairs),
			Settings(taxation=Taxation(cash_accounting=True), vat_transfer_pairs=pairs),
			Settings(taxation=AGREED, vat_transfer_pairs=pairs),
		):
			with self.subTest(settings=settings):
				self.assertEqual(pay(1190.0, settings=settings), ())
		self.assert_refused(pay(1190.0, settings=Settings(taxation=RECEIVED)), cash_accounting.NO_PAIRS)
		bought = data.purchase_invoice(name="ER-1", outstanding=1190.0)
		result = allocation.allocate(data.row(deposit=0.0, withdrawal=1190.0, unallocated=1190.0), (bought,))
		for settings in (SETTINGS, Settings(taxation=RECEIVED)):
			with self.subTest(settings=settings):
				self.assertEqual(cash_accounting.vat_transfers(result, {}, settings, DAY, SHARE), ())

	def test_every_invoice_of_the_payment_needs_its_details(self):
		with self.assertRaises(ValueError):
			pay(1190.0, invoice(), **{"RE-2": details("RE-2")})


class PartialPaymentTest(Case):
	"""A part payment transfers its tax share, the payment that settles the invoice what is left."""

	def test_a_part_payment_transfers_its_share_of_the_tax(self):
		self.assertEqual(pay(595.0), (VatTransfer("RE-1", PAIR_19, Decimal("95.00")),))
		self.assertEqual(pay(238.0), (VatTransfer("RE-1", PAIR_19, Decimal("38.00")),))

	def test_a_part_payment_whose_share_is_not_a_whole_number_of_cents_transfers_it_rounded_half_up(self):
		# 100.00 at 19 % contains 15.966..., 500.00 contains 79.831..., 0.12 contains 0.0191...
		self.assertEqual(pay(100.0), (VatTransfer("RE-1", PAIR_19, Decimal("15.97")),))
		self.assertEqual(pay(500.0), (VatTransfer("RE-1", PAIR_19, Decimal("79.83")),))
		self.assertEqual(pay(0.12), (VatTransfer("RE-1", PAIR_19, Decimal("0.02")),))

	def test_a_part_payment_at_7_percent_transfers_its_share_rounded_half_up(self):
		# 100.00 at 7 % contains 6.542...; 50.00 contains 3.271...
		seven = {"RE-1": details(gross=1070.0, taxes=(tax7(70.0),))}
		for amount, share in ((100.0, "6.54"), (50.0, "3.27")):
			with self.subTest(amount=amount):
				self.assertEqual(
					pay(amount, invoice(outstanding=1070.0), **seven),
					(VatTransfer("RE-1", PAIR_7, Decimal(share)),),
				)

	def test_a_part_payment_of_fractions_of_a_cent_transfers_its_share_rounded(self):
		self.assertEqual(
			pay(0.119, invoice(outstanding=1190.0)), (VatTransfer("RE-1", PAIR_19, Decimal("0.02")),)
		)

	def test_three_part_payments_with_shares_rounded_transfer_together_the_tax_of_the_invoice(self):
		first = pay(100.0)
		second = pay(
			500.0,
			invoice(outstanding=1090.0),
			**{"RE-1": details(settlements=(paid("PE-1", 100.0),), transfer_rows=rows("PE-1", 15.97))},
		)
		third = pay(
			590.0,
			invoice(outstanding=590.0),
			**{
				"RE-1": details(
					settlements=(paid("PE-1", 100.0), paid("PE-2", 500.0)),
					transfer_rows=(*rows("PE-1", 15.97), *rows("PE-2", 79.83)),
				)
			},
		)
		amounts = [outcome[0].amount for outcome in (first, second, third)]
		# The last one takes the rest of the tax, 190.00 less 15.97 and 79.83.
		self.assertEqual(amounts, [Decimal("15.97"), Decimal("79.83"), Decimal("94.20")])
		self.assertEqual(sum(amounts), Decimal("190.00"))

	def test_the_payment_that_settles_takes_the_rest_not_its_rounded_share(self):
		# 10.00 and 10.00 carry 1.60 each (1.5966... rounded); the rest of 1,170.00 is 186.80, its own share 186.81.
		earlier = details(
			settlements=(paid("PE-1", 10.0), paid("PE-2", 10.0)),
			transfer_rows=(*rows("PE-1", 1.60), *rows("PE-2", 1.60)),
		)
		self.assertEqual(
			pay(1170.0, invoice(outstanding=1170.0), **{"RE-1": earlier}),
			(VatTransfer("RE-1", PAIR_19, Decimal("186.80")),),
		)

	def test_an_earlier_payment_with_its_share_rounded_counts_and_one_a_cent_off_is_refused(self):
		for share, refused in ((15.97, False), (15.96, True), (15.98, True)):
			with self.subTest(share=share):
				earlier = details(settlements=(paid("PE-9", 100.0),), transfer_rows=rows("PE-9", share))
				outcome = pay(500.0, invoice(outstanding=1090.0), **{"RE-1": earlier})
				if refused:
					self.assert_refused(
						outcome,
						cash_accounting.EARLIER_NOT_EXACT,
						invoice="RE-1",
						voucher="PE-9",
						amount=f"{share:.2f}",
						settled="100.00",
						rate="19",
					)
				else:
					self.assertEqual(outcome, (VatTransfer("RE-1", PAIR_19, Decimal("79.83")),))

	def test_one_part_payment_cancelled_after_the_settling_one_leaves_its_share_to_the_next(self):
		# PE-1 100.00 with 15.97, PE-2 1,090.00 settled with the rest 174.03; PE-1 is cancelled, so 100.00 is open again.
		# PE-2 is the rest after one part payment: 190.00 less 100.00's share rounded.
		cancelled = details(
			settlements=(paid("PE-1", 100.0, docstatus=2), paid("PE-2", 1090.0)),
			transfer_rows=(*rows("PE-1", 15.97, docstatus=2), *rows("PE-2", 174.03)),
		)
		self.assertEqual(
			pay(100.0, invoice(outstanding=100.0), **{"RE-1": cancelled}),
			(VatTransfer("RE-1", PAIR_19, Decimal("15.97")),),
		)

	def test_the_settling_payment_after_several_part_payments_counts_with_the_rest_it_took(self):
		"""Two part payments of 10.00 carry 1.60 each and the settling one the rest, 186.80, while the share of the 20.00
		left to pay rounded is 3.19 (186.81). Looked at from one of the part payments, as the check of an assignment does,
		the others are earlier payments, and the settling one counts with the rest after the shares of the others."""
		others = details(
			settlements=(paid("PE-2", 10.0), paid("PE-3", 1170.0)),
			transfer_rows=(*rows("PE-2", 1.60), *rows("PE-3", 186.80)),
			withdrawn=Decimal("10.00"),
		)
		self.assertEqual(
			pay(10.0, invoice(outstanding=10.0), **{"RE-1": others}),
			(VatTransfer("RE-1", PAIR_19, Decimal("1.60")),),
		)

	def test_an_earlier_payment_settled_the_invoice_only_if_what_is_open_now_was_reopened_since(self):
		"""PE-1 and PE-9 paid 100.00 each, PE-9 booked by hand with 15.96, a cent off its share rounded; the 990.00 paid
		now were open when each of them was booked, so neither settled the invoice, and 15.96 is not taken as the rest
		of the tax (190.00 less 15.97 and 158.07) although it would add up."""
		hand = details(
			settlements=(paid("PE-1", 100.0), paid("PE-9", 100.0)),
			transfer_rows=(*rows("PE-1", 15.97), *rows("PE-9", 15.96)),
		)
		self.assert_refused(
			pay(990.0, invoice(outstanding=990.0), **{"RE-1": hand}),
			cash_accounting.EARLIER_NOT_EXACT,
			invoice="RE-1",
			voucher="PE-9",
			amount="15.96",
			settled="100.00",
			rate="19",
		)

	def test_one_of_several_part_payments_cancelled_after_the_settling_one_leaves_its_share_to_the_next(self):
		"""The settling payment took the rest after two part payments of 10.00 (186.80); with one of them cancelled the
		next payment of 10.00 takes the place of the cancelled one, and its share, 1.60, makes the transfers add up to
		the tax again."""
		cancelled = details(
			settlements=(paid("PE-1", 10.0, docstatus=2), paid("PE-2", 10.0), paid("PE-3", 1170.0)),
			transfer_rows=(
				*rows("PE-1", 1.60, docstatus=2),
				*rows("PE-2", 1.60),
				*rows("PE-3", 186.80),
			),
		)
		self.assertEqual(
			pay(10.0, invoice(outstanding=10.0), **{"RE-1": cancelled}),
			(VatTransfer("RE-1", PAIR_19, Decimal("1.60")),),
		)

	def test_two_of_several_part_payments_cancelled_after_the_settling_one_refuse_a_part_of_what_is_open(
		self,
	):
		"""With both part payments of 10.00 cancelled, 20.00 are open, and a payment of 10.00 pays part of them: the
		rest of 186.80 the settling payment took is neither its share rounded (186.81), nor the rest after the 20.00
		open (190.00 less 3.19), nor the rest after this payment (190.00 less 1.60), so the payment is refused and
		booked by hand."""
		cancelled = details(
			settlements=(
				paid("PE-1", 10.0, docstatus=2),
				paid("PE-2", 10.0, docstatus=2),
				paid("PE-3", 1170.0),
			),
			transfer_rows=(
				*rows("PE-1", 1.60, docstatus=2),
				*rows("PE-2", 1.60, docstatus=2),
				*rows("PE-3", 186.80),
			),
		)
		self.assert_refused(
			pay(10.0, invoice(outstanding=20.0), **{"RE-1": cancelled}),
			cash_accounting.EARLIER_NOT_EXACT,
			invoice="RE-1",
			voucher="PE-3",
			amount="186.80",
			settled="1170.00",
			rate="19",
		)

	def test_shares_rounded_up_beyond_the_tax_are_refused(self):
		"""1.00 net at 19 % is 1.19 with 0.19 tax; each part payment of 0.04 carries 0.01 (0.0063... rounded). After 19
		of them the tax is transferred while 0.43 is still open, and the next one would go beyond it."""
		earlier = [f"PE-{n}" for n in range(1, 20)]
		item = details(
			gross=1.19,
			taxes=(tax19(0.19, base=1.0),),
			settlements=tuple(paid(voucher, 0.04) for voucher in earlier),
			transfer_rows=tuple(row for voucher in earlier for row in rows(voucher, 0.01)),
		)
		self.assert_refused(
			pay(0.04, invoice(outstanding=0.43), **{"RE-1": item}),
			cash_accounting.BEYOND_TAX,
			invoice="RE-1",
			amount="0.01",
			rest="0.00",
		)

	def test_the_payment_that_settles_the_invoice_transfers_what_is_left_of_its_tax(self):
		# 99.99 net at 19 % is 19.00 tax: the tax is not the gross amount times 19 / 119.
		first = pay(
			59.50,
			invoice(outstanding=118.99),
			**{"RE-1": details(gross=118.99, taxes=(tax19(19.0, base=99.99),))},
		)
		self.assertEqual(first, (VatTransfer("RE-1", PAIR_19, Decimal("9.50")),))
		last = pay(
			59.49,
			invoice(outstanding=59.49),
			**{
				"RE-1": details(
					gross=118.99,
					taxes=(tax19(19.0, base=99.99),),
					settlements=(paid("PE-1", 59.50),),
					transfer_rows=rows("PE-1", 9.50),
				)
			},
		)
		self.assertEqual(last, (VatTransfer("RE-1", PAIR_19, Decimal("9.50")),))

	def test_three_payments_transfer_together_the_tax_of_the_invoice(self):
		first = pay(238.0)
		second = pay(
			357.0,
			invoice(outstanding=952.0),
			**{"RE-1": details(settlements=(paid("PE-1", 238.0),), transfer_rows=rows("PE-1", 38.0))},
		)
		third = pay(
			595.0,
			invoice(outstanding=595.0),
			**{
				"RE-1": details(
					settlements=(paid("PE-1", 238.0), paid("PE-2", 357.0)),
					transfer_rows=(*rows("PE-1", 38.0), *rows("PE-2", 57.0)),
				)
			},
		)
		amounts = [outcome[0].amount for outcome in (first, second, third)]
		self.assertEqual(amounts, [Decimal("38.00"), Decimal("57.00"), Decimal("95.00")])
		self.assertEqual(sum(amounts), Decimal("190.00"))

	def test_an_earlier_row_that_matches_the_rest_of_the_tax_counts_once(self):
		# 59.03 at 19 % is 9.4253..., rounded 9.42; only the rest of the tax, 19.00 less the share of the 59.96 left to
		# pay rounded (9.5734... → 9.57), explains a row of 9.43.
		closing = {"gross": 118.99, "taxes": (tax19(19.0, base=99.99),)}
		# PE-0 paid 59.96 before PE-1 settled the invoice and was cancelled since: its entry delinked, or with the
		# immutable ledger its entry and the reversal, both of the cancelled voucher; it reopened 59.96 either way.
		for cancelled in (
			(paid("PE-0", 59.96, docstatus=2),),
			(paid("PE-0", 59.96, docstatus=2), paid("PE-0", -59.96, docstatus=2)),
		):
			with self.subTest(entries=len(cancelled)):
				once = details(
					**closing,
					settlements=(*cancelled, paid("PE-1", 59.03)),
					transfer_rows=rows("PE-1", 9.43),
				)
				self.assertEqual(
					pay(59.96, invoice(outstanding=59.96), **{"RE-1": once}),
					(VatTransfer("RE-1", PAIR_19, Decimal("9.57")),),
				)
		twice = details(
			**closing,
			settlements=(paid("PE-0", 0.93, docstatus=2), paid("PE-1", 59.03), paid("PE-2", 59.03)),
			transfer_rows=(*rows("PE-1", 9.43), *rows("PE-2", 9.43)),
		)
		self.assert_refused(
			pay(0.93, invoice(outstanding=0.93), **{"RE-1": twice}),
			cash_accounting.EARLIER_NOT_EXACT,
			invoice="RE-1",
			voucher="PE-2",
			amount="9.43",
			settled="59.03",
			rate="19",
		)


class RefusalTest(Case):
	"""What the first version does not transfer is refused with a code, never paid without its transfer."""

	def test_an_amount_that_leaves_credit_with_the_customer_is_refused(self):
		self.assert_refused(pay(1300.0), cash_accounting.UNALLOCATED)

	def test_a_tax_row_on_an_account_without_a_pair_or_on_a_due_account_is_refused(self):
		other = "1777 - Umsatzsteuer 16 % - BBN"
		for account, code in (
			(other, cash_accounting.ACCOUNT_WITHOUT_PAIR),
			(DUE_19, cash_accounting.DUE_ACCOUNT),
			(DUE_7, cash_accounting.DUE_ACCOUNT),
		):
			with self.subTest(account=account):
				outcome = pay(1190.0, **{"RE-1": details(taxes=(tax19(account=account),))})
				self.assert_refused(outcome, code, invoice="RE-1", account=account)

	def test_a_tax_row_not_on_the_net_total_is_refused(self):
		for charge_type in ("Actual", "On Previous Row Amount", "On Previous Row Total", "On Item Quantity"):
			with self.subTest(charge_type=charge_type):
				outcome = pay(1190.0, **{"RE-1": details(taxes=(tax19(charge_type=charge_type),))})
				self.assert_refused(outcome, cash_accounting.ROW_KIND, invoice="RE-1", account=NOT_DUE_19)

	def test_a_tax_row_at_another_rate_than_its_pair_is_refused(self):
		for row in (
			tax19(rate=16.0),
			tax19(item_taxes=lines((19.0, 500.0), (7.0, 500.0))),
			tax19(item_taxes=lines((16.0, 1000.0))),
		):
			with self.subTest(row=row):
				outcome = pay(1190.0, **{"RE-1": details(taxes=(row,))})
				self.assert_refused(
					outcome, cash_accounting.RATE_DIFFERS, invoice="RE-1", account=NOT_DUE_19, rate="19"
				)
		self.assertIsInstance(
			pay(1190.0, **{"RE-1": details(taxes=(tax19(item_taxes=lines((19.0, 1000.0))),))}), tuple
		)

	def test_a_line_taxed_at_0_on_the_account_of_a_pair_is_not_taxed_at_its_rate(self):
		# An Item Tax Template that sets the other rate's account to 0 gives the line an item-wise tax detail at 0
		# on that row (ERPNext 16.61.0, erpnext/controllers/taxes_and_totals.py, _get_tax_rate).
		mixed = details(
			gross=1725.0,
			taxes=(
				tax19(item_taxes=lines((19.0, 1000.0), (0.0, 500.0))),
				tax7(item_taxes=lines((0.0, 1000.0), (7.0, 500.0))),
			),
		)
		self.assertEqual(
			pay(1725.0, invoice(outstanding=1725.0), **{"RE-1": mixed}),
			(VatTransfer("RE-1", PAIR_19, Decimal("190.00")), VatTransfer("RE-1", PAIR_7, Decimal("35.00"))),
		)
		single = details(taxes=(tax19(), tax7(0.0, item_taxes=lines((0.0, 1000.0)))))
		self.assertEqual(pay(1190.0, **{"RE-1": single}), (VatTransfer("RE-1", PAIR_19, Decimal("190.00")),))
		self.assertEqual(pay(595.0, **{"RE-1": single}), (VatTransfer("RE-1", PAIR_19, Decimal("95.00")),))

	def test_a_part_payment_of_an_invoice_with_a_part_not_taxed_at_its_rate_is_refused(self):
		# A line whose Item Tax Template marks the account not applicable has no item-wise tax detail on that row
		# (erpnext/controllers/taxes_and_totals.py, get_current_tax_and_net_amount): 1000.00 at 19 % and 500.00
		# outside the tax are 1690.00, of which 1428.00 do not contain 1428.00 * 19 / 119 of tax.
		passed_on = {"gross": 1690.0, "taxes": (tax19(),)}
		self.assert_refused(
			pay(1428.0, invoice(outstanding=1690.0), **{"RE-1": details(**passed_on)}),
			cash_accounting.PARTLY_TAXED,
			invoice="RE-1",
			rate="19",
		)
		earlier = details(**passed_on, settlements=(paid("PE-1", 1428.0),), transfer_rows=rows("PE-1", 228.0))
		self.assert_refused(
			pay(262.0, invoice(outstanding=262.0), **{"RE-1": earlier}),
			cash_accounting.PARTLY_TAXED,
			invoice="RE-1",
			rate="19",
		)
		self.assertEqual(
			pay(1690.0, invoice(outstanding=1690.0), **{"RE-1": details(**passed_on)}),
			(VatTransfer("RE-1", PAIR_19, Decimal("190.00")),),
		)

	def test_a_row_without_item_wise_tax_details_or_with_its_lines_twice_is_not_taxed_in_full(self):
		for taxes in ((tax19(item_taxes=()),), (tax19(100.0, base=1000.0), tax19(90.0, base=1000.0))):
			with self.subTest(taxes=taxes):
				self.assert_refused(
					pay(595.0, **{"RE-1": details(taxes=taxes)}),
					cash_accounting.PARTLY_TAXED,
					invoice="RE-1",
					rate="19",
				)

	def test_a_part_payment_of_an_invoice_with_nothing_taxed_on_a_pair_transfers_nothing(self):
		self.assertEqual(pay(595.0, **{"RE-1": details(taxes=(tax19(0.0),))}), ())
		earlier = {"settlements": (paid("PE-1"),)}
		self.assertEqual(
			pay(595.0, invoice(outstanding=595.0), **{"RE-1": details(taxes=(tax19(0.0),), **earlier)}), ()
		)
		self.assert_refused(
			pay(
				595.0,
				invoice(outstanding=595.0),
				**{"RE-1": details(taxes=(tax19(0.0),), transfer_rows=rows("PE-1"), **earlier)},
			),
			cash_accounting.EARLIER_WITHOUT_TRANSFER,
			invoice="RE-1",
			voucher="PE-1",
		)

	def test_a_transfer_beyond_the_tax_not_yet_transferred_or_below_nothing_is_refused(self):
		# 1010.00 net and 190.00 tax at 19 % do not match: 1195.95 paid contain 190.95, more than the tax.
		uneven = {"gross": 1200.0, "taxes": (tax19(190.0, base=1010.0),)}
		self.assert_refused(
			pay(1195.95, invoice(outstanding=1200.0), **{"RE-1": details(**uneven)}),
			cash_accounting.BEYOND_TAX,
			invoice="RE-1",
			amount="190.95",
			rest="190.00",
		)
		earlier = details(**uneven, settlements=(paid("PE-1", 1195.95),), transfer_rows=rows("PE-1", 190.95))
		self.assert_refused(
			pay(4.05, invoice(outstanding=4.05), **{"RE-1": earlier}),
			cash_accounting.BEYOND_TAX,
			invoice="RE-1",
			amount="-0.95",
			rest="-0.95",
		)

	def test_a_credit_note_against_the_invoice_is_refused(self):
		outcome = pay(
			1071.0,
			invoice(outstanding=1071.0),
			**{"RE-1": details(settlements=(paid("RE-1-GS", 119.0, voucher_type="Sales Invoice"),))},
		)
		self.assert_refused(outcome, cash_accounting.CREDIT_NOTE, invoice="RE-1", voucher="RE-1-GS")

	def test_a_credit_note_that_leaves_the_outstanding_amount_of_the_invoice_alone_is_refused(self):
		"""A credit note against the invoice that keeps its own outstanding amount settles nothing of the invoice and
		is still a credit note against it."""
		outcome = pay(1190.0, invoice(), **{"RE-1": details(credit_notes=("RE-1-GS",))})
		self.assert_refused(outcome, cash_accounting.CREDIT_NOTE, invoice="RE-1", voucher="RE-1-GS")

	def test_a_part_payment_of_an_invoice_with_several_rates_is_refused(self):
		item = invoice(outstanding=1725.0)
		two = details(gross=1725.0, taxes=(tax19(), tax7()))
		self.assert_refused(
			pay(1070.0, item, **{"RE-1": two}), cash_accounting.SEVERAL_RATES_PARTIAL, invoice="RE-1"
		)
		earlier = details(gross=1725.0, taxes=(tax19(), tax7()), settlements=(paid("PE-1", 107.0),))
		self.assert_refused(
			pay(1618.0, invoice(outstanding=1618.0), **{"RE-1": earlier}),
			cash_accounting.SEVERAL_RATES_PARTIAL,
			invoice="RE-1",
		)

	def test_an_earlier_payment_without_its_transfer_is_refused(self):
		for transfer_rows in (
			(),
			rows("PE-1", 95.0)[:1],
			(rows("PE-1", 95.0)[0], rows("PE-1", 90.0)[1]),
			rows("PE-1", 95.0, pair=PAIR_7),
			tuple(
				dataclasses.replace(row, add_deduct="Add" if row.add_deduct == "Deduct" else "Deduct")
				for row in rows("PE-1", 95.0)
			),
		):
			with self.subTest(transfer_rows=transfer_rows):
				outcome = pay(
					595.0,
					invoice(outstanding=595.0),
					**{"RE-1": details(settlements=(paid("PE-1"),), transfer_rows=transfer_rows)},
				)
				self.assert_refused(
					outcome, cash_accounting.EARLIER_WITHOUT_TRANSFER, invoice="RE-1", voucher="PE-1"
				)

	def test_an_earlier_payment_whose_transfer_is_not_its_share_rounded_is_refused_with_a_booking_by_hand(
		self,
	):
		"""A part payment booked by hand whose transfer is not its share rounded to the cent, such as 79.82 or 79.84
		for 500.00 (79.83), or 90.00 for 595.00 (95.00). The workbench builds the rest of the tax only on the rule, so
		every further payment of the invoice is refused with a sentence that names that transfer and sends this payment
		to a booking by hand as well, not with one that says the earlier payment carries no transfer."""
		for settled, share, amount in ((500.0, 79.82, 690.0), (500.0, 79.84, 119.0), (595.0, 90.0, 595.0)):
			with self.subTest(settled=settled, share=share, amount=amount):
				earlier = details(settlements=(paid("PE-9", settled),), transfer_rows=rows("PE-9", share))
				self.assert_refused(
					pay(amount, invoice(outstanding=1190.0 - settled), **{"RE-1": earlier}),
					cash_accounting.EARLIER_NOT_EXACT,
					invoice="RE-1",
					voucher="PE-9",
					amount=f"{share:.2f}",
					settled=f"{settled:.2f}",
					rate="19",
				)

	def test_a_row_naming_another_invoice_of_the_payment_belongs_to_that_one(self):
		other = rows(
			"PE-1", 95.0, invoice_name="RE-2", settles=(("RE-1", Decimal(595)), ("RE-2", Decimal(595)))
		)
		outcome = pay(
			595.0,
			invoice(outstanding=595.0),
			**{"RE-1": details(settlements=(paid("PE-1"),), transfer_rows=other)},
		)
		self.assert_refused(outcome, cash_accounting.EARLIER_WITHOUT_TRANSFER, invoice="RE-1", voucher="PE-1")

	def test_every_code_has_its_template_and_the_texts_hold_them_and_the_description(self):
		codes = {
			value
			for name, value in vars(cash_accounting).items()
			if name.isupper() and isinstance(value, str) and value.startswith("vat_transfer_")
		}
		self.assertEqual(codes, set(cash_accounting.TEMPLATES))
		self.assertEqual(
			cash_accounting.TEXTS, (*cash_accounting.TEMPLATES.values(), cash_accounting.DESCRIPTION)
		)
		for template in cash_accounting.TEMPLATES.values():
			self.assertTrue(template.endswith("."))

	def test_a_refusal_that_leaves_the_payment_to_a_booking_by_hand_says_where_it_is_reconciled(self):
		"""The check vat_transfer of an assignment refuses a voucher booked by hand for a case the rule refuses, so such
		a sentence sends the payment to ERPNext's Bank Reconciliation Tool and never to a voucher for the workbench."""
		by_hand = {
			cash_accounting.UNALLOCATED,
			cash_accounting.ACCOUNT_WITHOUT_PAIR,
			cash_accounting.DUE_ACCOUNT,
			cash_accounting.ROW_KIND,
			cash_accounting.RATE_DIFFERS,
			cash_accounting.CREDIT_NOTE,
			cash_accounting.SEVERAL_RATES_PARTIAL,
			cash_accounting.PARTLY_TAXED,
			cash_accounting.BEYOND_TAX,
			cash_accounting.OPENING,
			cash_accounting.ROUNDING_ADJUSTMENT,
			cash_accounting.WRITE_OFF,
			cash_accounting.POS,
			cash_accounting.EARLIER_SETTLEMENT,
			cash_accounting.DEDUCTIONS,
			cash_accounting.EARLIER_DEDUCTIONS,
			cash_accounting.EARLIER_NOT_EXACT,
			cash_accounting.FOREIGN_CURRENCY,
		}
		for code, template in cash_accounting.TEMPLATES.items():
			with self.subTest(code=code):
				self.assertNotIn("manual voucher", template)
				self.assertEqual(
					template.endswith(
						"by hand in ERPNext and reconcile it there in the Bank Reconciliation Tool: the workbench "
						"neither books nor assigns such a payment."
					),
					code in by_hand,
				)


class NamedInvoicesTest(TestCase):
	"""A row of a payment belongs to an invoice only by its name as a word of the description."""

	def test_every_translation_of_the_description_keeps_the_invoice_a_word_of_its_own(self):
		"""A translation that glued {invoice} to a neighbour would describe rows the rule no longer finds."""
		path = Path(__file__).resolve().parents[1] / "translations"
		found = 0
		for file in sorted(path.glob("*.csv")):
			with file.open(encoding="utf-8", newline="") as rows:
				for row in csv.reader(rows):
					if row and row[0] == cash_accounting.DESCRIPTION:
						found += 1
						with self.subTest(file=file.name):
							filled = row[1].format(invoice="RE-1", rate="19")
							self.assertEqual(cash_accounting.named_invoices(filled, ("RE-1",)), {"RE-1"})
							self.assertRegex(row[1], r"(^|\s)\{invoice\}(\s|$)")
		self.assertGreaterEqual(found, 1)

	def test_an_invoice_is_named_by_a_word_split_at_white_space_exactly(self):
		names = ("RE-1", "RE-1-1", "RE-2")
		for description, named in (
			("VAT transfer RE-1 19 %", {"RE-1"}),
			("VAT transfer RE-1-1 19 %", {"RE-1-1"}),
			("VAT transfer RE-1, 19 %", set()),
			("VAT transfer re-1 19 %", set()),
			("RE-1\tRE-2", {"RE-1", "RE-2"}),
			("", set()),
		):
			with self.subTest(description=description):
				self.assertEqual(cash_accounting.named_invoices(description, names), frozenset(named))


class OutOfScopeTest(Case):
	"""The further cases the first version refuses."""

	def test_a_row_naming_the_invoice_in_a_submitted_payment_that_no_longer_settles_it_is_refused(self):
		for settles in ((), (("RE-1", Decimal(0)),), (("RE-2", Decimal(595)),)):
			with self.subTest(settles=settles):
				outcome = pay(1190.0, **{"RE-1": details(transfer_rows=rows("PE-1", settles=settles))})
				self.assert_refused(outcome, cash_accounting.ORPHAN_ROW, invoice="RE-1", voucher="PE-1")

	def test_a_row_naming_the_invoice_whose_payment_has_no_settlement_left_is_refused(self):
		reversed_entry = (paid("PE-1", 595.0), paid("PE-1", -595.0))
		outcome = pay(1190.0, **{"RE-1": details(settlements=reversed_entry, transfer_rows=rows("PE-1"))})
		self.assert_refused(outcome, cash_accounting.ORPHAN_ROW, invoice="RE-1", voucher="PE-1")

	def test_a_delinked_entry_of_a_submitted_voucher_is_refused(self):
		outcome = pay(
			595.0,
			invoice(outstanding=595.0),
			**{"RE-1": details(settlements=(paid("PE-1", delinked=True),), transfer_rows=rows("PE-1"))},
		)
		self.assert_refused(outcome, cash_accounting.UNRECONCILED, invoice="RE-1", voucher="PE-1")

	def test_a_row_that_names_not_exactly_one_invoice_in_a_payment_that_settles_it_is_refused(self):
		both = (("RE-1", Decimal(595)), ("RE-2", Decimal(595)))
		for description in ("VAT transfer 19 %", "VAT transfer RE-1 RE-2 19 %"):
			with self.subTest(description=description):
				outcome = pay(
					595.0,
					invoice(outstanding=595.0),
					**{
						"RE-1": details(
							settlements=(paid("PE-1"),),
							transfer_rows=rows("PE-1", description=description, settles=both),
						)
					},
				)
				self.assert_refused(outcome, cash_accounting.UNCLEAR, invoice="RE-1", voucher="PE-1")

	def test_a_row_naming_the_invoice_in_a_draft_is_refused(self):
		outcome = pay(1190.0, **{"RE-1": details(transfer_rows=rows("PE-2", docstatus=0))})
		self.assert_refused(outcome, cash_accounting.OPEN_DRAFT, invoice="RE-1", voucher="PE-2")

	def test_rows_of_a_cancelled_payment_do_not_count(self):
		cancelled = rows("PE-1", docstatus=2)
		self.assertEqual(
			pay(1190.0, **{"RE-1": details(transfer_rows=cancelled)}),
			(VatTransfer("RE-1", PAIR_19, Decimal("190.00")),),
		)

	def test_an_opening_a_rounded_a_written_off_and_a_point_of_sale_invoice_are_refused(self):
		for values, code, extra in (
			({"opening": True}, cash_accounting.OPENING, {}),
			({"opening": True, "taxes": (), "total_taxes": 0}, cash_accounting.OPENING, {}),
			({"rounding_adjustment": 0.4}, cash_accounting.ROUNDING_ADJUSTMENT, {"amount": "0.40"}),
			({"write_off": 10.0}, cash_accounting.WRITE_OFF, {}),
			({"pos": True}, cash_accounting.POS, {}),
		):
			with self.subTest(values=values):
				self.assert_refused(pay(1190.0, **{"RE-1": details(**values)}), code, invoice="RE-1", **extra)

	def test_a_settlement_by_a_voucher_that_is_no_payment_entry_is_refused(self):
		outcome = pay(
			595.0,
			invoice(outstanding=595.0),
			**{"RE-1": details(settlements=(paid("ACC-JV-1", voucher_type="Journal Entry"),))},
		)
		self.assert_refused(outcome, cash_accounting.EARLIER_SETTLEMENT, invoice="RE-1", voucher="ACC-JV-1")


class DeductionsTest(Case):
	"""A payment that settles more of an invoice than it receives, through an early payment discount or another
	deduction, is refused: the rule takes the share of tax from what is received, and how the tax of such a payment
	is transferred is not settled (the workbench refuses the discount for a company taxed on payments received)."""

	def test_a_payment_with_deductions_is_refused_also_when_it_settles_the_invoice(self):
		for amount, item in ((1190.0, invoice()), (595.0, invoice(outstanding=1190.0))):
			with self.subTest(amount=amount):
				result = allocation.allocate(data.row(deposit=amount, unallocated=amount), (item,))
				outcome = cash_accounting.vat_transfers(
					result, {"RE-1": details()}, SETTINGS, DAY, SHARE, deducted=True
				)
				self.assert_refused(outcome, cash_accounting.DEDUCTIONS, invoice="RE-1")

	def test_a_share_settled_in_part_by_an_adjustment_is_refused(self):
		share = allocation.Share(
			invoice=invoice(),
			allocated=Decimal("1166.20"),
			adjustments=(allocation.Adjustment("discount", Decimal("23.80"), "Skonto - BBN"),),
		)
		result = allocation.Allocation(amount=Decimal("1166.20"), shares=(share,))
		self.assert_refused(
			cash_accounting.vat_transfers(result, {"RE-1": details()}, SETTINGS, DAY, SHARE),
			cash_accounting.DEDUCTIONS,
			invoice="RE-1",
		)

	def test_deductions_name_the_first_invoice_with_tax_to_transfer(self):
		export, taxed = invoice("RE-1", 500.0), invoice("RE-2")
		result = allocation.allocate(data.row(deposit=1690.0, unallocated=1690.0), (export, taxed))
		found = {"RE-1": details("RE-1", 500.0, taxes=()), "RE-2": details("RE-2")}
		self.assert_refused(
			cash_accounting.vat_transfers(result, found, SETTINGS, DAY, SHARE, deducted=True),
			cash_accounting.DEDUCTIONS,
			invoice="RE-2",
		)

	def test_a_payment_with_deductions_of_an_invoice_with_nothing_to_transfer_is_as_without_the_switch(self):
		result = allocation.allocate(
			data.row(deposit=500.0, unallocated=500.0), (invoice(outstanding=500.0),)
		)
		found = {"RE-1": details(gross=500.0, taxes=())}
		self.assertEqual(
			cash_accounting.vat_transfers(result, found, SETTINGS, DAY, SHARE, deducted=True), ()
		)

	def test_an_earlier_payment_with_deductions_is_refused_whatever_it_transferred(self):
		for transferred in (95.0, 93.1):
			with self.subTest(transferred=transferred):
				outcome = pay(
					595.0,
					invoice(outstanding=595.0),
					**{
						"RE-1": details(
							settlements=(paid("PE-1", deducted=True),),
							transfer_rows=rows("PE-1", transferred),
						)
					},
				)
				self.assert_refused(
					outcome, cash_accounting.EARLIER_DEDUCTIONS, invoice="RE-1", voucher="PE-1"
				)

	def test_deductions_of_a_cancelled_or_reversed_payment_do_not_count(self):
		for settlements, transfer_rows in (
			((paid("PE-1", docstatus=2, deducted=True),), rows("PE-1", docstatus=2)),
			((paid("PE-1", deducted=True), paid("PE-1", -595.0, deducted=True)), ()),
		):
			with self.subTest(settlements=settlements):
				outcome = pay(
					1190.0, **{"RE-1": details(settlements=settlements, transfer_rows=transfer_rows)}
				)
				self.assertEqual(outcome, (VatTransfer("RE-1", PAIR_19, Decimal("190.00")),))


class ForeignCurrencyTest(Case):
	"""An invoice in another currency than the company is refused, also when its party account is in the company
	currency so that the payment passes the currency checks of the allocation: which exchange rate fixes the tax due
	on a consideration received in another currency (section 16 (6) UStG) is not settled."""

	def test_a_payment_of_an_invoice_in_another_currency_is_refused_whether_it_settles_it_or_not(self):
		for amount in (1071.0, 535.5):
			with self.subTest(amount=amount):
				found = {
					"RE-1": details(
						gross=1071.0,
						taxes=(tax19(171.0),),
						currency="USD",
						company_currency="EUR",
					)
				}
				self.assert_refused(
					pay(amount, invoice(outstanding=1071.0), **found),
					cash_accounting.FOREIGN_CURRENCY,
					invoice="RE-1",
					currency="USD",
					company_currency="EUR",
				)

	def test_an_invoice_in_another_currency_is_refused_before_the_other_reasons_of_the_invoice(self):
		found = {"RE-1": details(currency="USD", company_currency="EUR", opening=True, pos=True)}
		self.assert_refused(
			pay(1190.0, **found),
			cash_accounting.FOREIGN_CURRENCY,
			invoice="RE-1",
			currency="USD",
			company_currency="EUR",
		)

	def test_an_invoice_in_the_company_currency_is_transferred(self):
		found = {"RE-1": details(currency="EUR", company_currency="EUR")}
		self.assertEqual(pay(1190.0, **found), (VatTransfer("RE-1", PAIR_19, Decimal("190.00")),))

	def test_an_invoice_in_another_currency_with_nothing_to_transfer_is_as_without_the_switch(self):
		found = {"RE-1": details(gross=500.0, taxes=(), currency="USD", company_currency="EUR")}
		self.assertEqual(pay(500.0, invoice(outstanding=500.0), **found), ())


class SettlementRuleTest(Case):
	"""Cancelled vouchers do not count, in both forms of ERPNext's ledger, so an invoice can be paid again
	after an undo; entries are added per voucher."""

	def test_a_cancelled_payment_does_not_count_without_the_immutable_ledger(self):
		cancelled = (
			paid("PE-1", docstatus=2, delinked=True),
			paid("PE-1", -595.0, docstatus=2, delinked=True),
		)
		outcome = pay(
			1190.0, **{"RE-1": details(settlements=cancelled, transfer_rows=rows("PE-1", docstatus=2))}
		)
		self.assertEqual(outcome, (VatTransfer("RE-1", PAIR_19, Decimal("190.00")),))

	def test_a_cancelled_payment_does_not_count_with_the_immutable_ledger(self):
		cancelled = (paid("PE-1", docstatus=2), paid("PE-1", -595.0, docstatus=2))
		self.assertEqual(
			pay(595.0, **{"RE-1": details(settlements=cancelled)}),
			(VatTransfer("RE-1", PAIR_19, Decimal("95.00")),),
		)

	def test_the_entries_of_one_voucher_are_added(self):
		split = (paid("PE-1", 300.0), paid("PE-1", 295.0))
		outcome = pay(
			595.0,
			invoice(outstanding=595.0),
			**{"RE-1": details(settlements=split, transfer_rows=rows("PE-1"))},
		)
		self.assertEqual(outcome, (VatTransfer("RE-1", PAIR_19, Decimal("95.00")),))

	def test_a_voucher_whose_entries_add_up_to_nothing_does_not_count(self):
		even = (
			paid("ACC-JV-1", 595.0, voucher_type="Journal Entry"),
			paid("ACC-JV-1", -595.0, voucher_type="Journal Entry"),
		)
		self.assertEqual(
			pay(1190.0, **{"RE-1": details(settlements=even)}),
			(VatTransfer("RE-1", PAIR_19, Decimal("190.00")),),
		)

	def test_after_the_undo_of_a_part_payment_a_new_payment_transfers_its_share(self):
		undone = (paid("PE-1", docstatus=2), paid("PE-1", -595.0, docstatus=2))
		outcome = pay(
			595.0,
			**{"RE-1": details(settlements=undone, transfer_rows=rows("PE-1", docstatus=2))},
		)
		self.assertEqual(outcome, (VatTransfer("RE-1", PAIR_19, Decimal("95.00")),))


class NothingToTransferTest(Case):
	"""An invoice with nothing to transfer is paid as without the switch."""

	def test_an_invoice_without_tax_gets_no_transfer_and_no_refusal(self):
		free = details(taxes=(), total_taxes=0)
		self.assertEqual(pay(1190.0, **{"RE-1": free}), ())
		self.assertEqual(pay(1300.0, **{"RE-1": free}), ())
		self.assertEqual(
			pay(1190.0, **{"RE-1": details(taxes=(tax19(0.0, account="1777 - USt - BBN"),))}), ()
		)

	def test_rows_that_cancel_out_on_other_accounts_are_not_nothing_to_transfer(self):
		cancelling = (
			tax19(190.0, account="1787 - USt 13b - BBN"),
			tax19(-190.0, account="1577 - VSt 13b - BBN"),
		)
		self.assert_refused(
			pay(1190.0, **{"RE-1": details(taxes=cancelling)}),
			cash_accounting.ACCOUNT_WITHOUT_PAIR,
			invoice="RE-1",
			account="1787 - USt 13b - BBN",
		)

	def test_a_row_of_nothing_on_an_account_of_tax_not_yet_due_is_not_nothing_to_transfer(self):
		zero = details(taxes=(tax19(0.0),))
		self.assert_refused(pay(1300.0, **{"RE-1": zero}), cash_accounting.UNALLOCATED)
		self.assertEqual(pay(1190.0, **{"RE-1": zero}), ())

	def test_in_a_payment_with_an_invoice_without_tax_only_the_other_gets_its_transfer(self):
		first, second = invoice("RE-1"), invoice("RE-2", 1000.0)
		outcome = pay(
			2190.0,
			first,
			second,
			**{"RE-1": details("RE-1"), "RE-2": details("RE-2", 1000.0, (), total_taxes=0)},
		)
		self.assertEqual(outcome, (VatTransfer("RE-1", PAIR_19, Decimal("190.00")),))


class NoPairsTest(Case):
	"""A company taxed on payments received without VAT transfer accounts, as every company that had ticked cash
	accounting has after the update: a payment to a sales invoice with tax to transfer is refused, never booked
	without its transfer; one with nothing to transfer is paid as without the switch."""

	NO_PAIRS = Settings(taxation=RECEIVED)

	def pay(self, amount: float, *invoices, **by_name):
		return pay(amount, *invoices, settings=self.NO_PAIRS, **by_name)

	def test_a_payment_to_an_invoice_with_tax_is_refused(self):
		self.assert_refused(self.pay(1190.0), cash_accounting.NO_PAIRS)
		self.assert_refused(self.pay(595.0), cash_accounting.NO_PAIRS)

	def test_a_payment_to_an_invoice_without_tax_and_one_with_tax_is_refused(self):
		first, second = invoice("RE-1", 1000.0), invoice("RE-2")
		outcome = self.pay(
			2190.0,
			first,
			second,
			**{"RE-1": details("RE-1", 1000.0, (), total_taxes=0), "RE-2": details("RE-2")},
		)
		self.assert_refused(outcome, cash_accounting.NO_PAIRS)

	def test_the_missing_pairs_are_named_before_any_other_refusal(self):
		self.assert_refused(self.pay(1300.0), cash_accounting.NO_PAIRS)
		self.assert_refused(self.pay(1190.0, **{"RE-1": details(opening=True)}), cash_accounting.NO_PAIRS)
		opening = details(opening=True, taxes=(), total_taxes=0)
		self.assert_refused(self.pay(1190.0, **{"RE-1": opening}), cash_accounting.NO_PAIRS)

	def test_a_payment_to_an_invoice_with_nothing_to_transfer_is_paid_as_without_the_switch(self):
		free = details(taxes=(), total_taxes=0)
		zero = details(taxes=(tax19(0.0, rate=0.0, item_taxes=lines((0.0, 1190.0))),), total_taxes=0)
		for found in (free, zero):
			with self.subTest(details=found):
				self.assertEqual(self.pay(1190.0, **{"RE-1": found}), ())
				self.assertEqual(self.pay(1300.0, **{"RE-1": found}), ())

	def test_the_refusal_says_to_enter_or_propose_the_pairs(self):
		template = cash_accounting.TEMPLATES[cash_accounting.NO_PAIRS]
		for words in ("Reconciliation Settings", "VAT transfer accounts", "Propose VAT transfer accounts"):
			with self.subTest(words=words):
				self.assertIn(words, template)
		self.assertEqual(self.pay(1190.0).as_dict()["params"], {})


class TaxationOfTheDayTest(Case):
	"""Whether a payment transfers tax is decided by how the company is taxed on the bank date, as ERP-Germany records
	it; where that is not known, a payment is refused as soon as the tax of its invoice stands on an account of the
	pairs, and never booked silently without its transfer."""

	def test_the_day_the_regime_changes_decides(self):
		changing = regime(
			("Agreed Consideration", date(2026, 1, 1)), ("Received Consideration", date(2027, 1, 1))
		)
		settings = dataclasses.replace(SETTINGS, taxation=changing)
		self.assertEqual(pay(1190.0, settings=settings, day=date(2026, 12, 31)), ())
		self.assertEqual(
			pay(1190.0, settings=settings, day=date(2027, 1, 1)),
			(VatTransfer("RE-1", PAIR_19, Decimal("190.00")),),
		)

	def unknown(self):
		def failing(rows, day):
			raise RuntimeError("no rule")

		return (
			(regime(), cash_accounting.TAXATION_UNKNOWN, {"date": "2027-03-01"}),
			(
				Taxation(recorded=True, unavailable=TAX_REGIME_APP_TOO_OLD),
				cash_accounting.APP_TOO_OLD,
				{},
			),
			(Taxation(recorded=True, unavailable=TAX_REGIME_APP_FAILED), cash_accounting.APP_FAILED, {}),
			(Taxation(recorded=True, regime_on=failing), cash_accounting.APP_FAILED, {}),
		)

	def test_an_unknown_day_refuses_an_invoice_whose_tax_stands_on_an_account_of_the_pairs(self):
		on_due = details(taxes=(tax19(account=DUE_19),))
		for taxation, code, params in self.unknown():
			settings = dataclasses.replace(SETTINGS, taxation=taxation)
			for found in (details(), on_due):
				with self.subTest(code=code, account=found.taxes[0].account):
					self.assert_refused(
						pay(1190.0, settings=settings, **{"RE-1": found}), code, invoice="RE-1", **params
					)

	def test_an_unknown_day_names_the_first_invoice_with_such_tax(self):
		free, taxed = invoice("RE-1", 1000.0), invoice("RE-2")
		self.assert_refused(
			pay(
				2190.0,
				free,
				taxed,
				settings=dataclasses.replace(SETTINGS, taxation=regime()),
				**{"RE-1": details("RE-1", 1000.0, ()), "RE-2": details("RE-2")},
			),
			cash_accounting.TAXATION_UNKNOWN,
			invoice="RE-2",
			date="2027-03-01",
		)

	def test_an_unknown_day_leaves_every_other_invoice_as_it_is(self):
		elsewhere = details(taxes=(tax19(account="1777 - Umsatzsteuer 16 % - BBN"),))
		zero = details(gross=1000.0, taxes=(tax19(0.0, base=1000.0, rate=0.0),))
		for taxation, code, _params in self.unknown():
			for case, settings, found in (
				("another account", SETTINGS, elsewhere),
				("no tax", SETTINGS, details(gross=1190.0, taxes=())),
				("tax of nothing", SETTINGS, zero),
				("no pairs", Settings(), details()),
			):
				with self.subTest(code=code, case=case):
					settings = dataclasses.replace(settings, taxation=taxation)
					self.assertEqual(pay(1190.0, settings=settings, **{"RE-1": found}), ())

	def test_the_pairs_are_read_only_where_they_decide_something(self):
		for taxation, asked in (
			(RECEIVED, True),
			(AGREED, False),
			(Taxation(), False),
			(Taxation(cash_accounting=True), False),
			*((taxation, True) for taxation, _code, _params in self.unknown()),
		):
			with self.subTest(taxation=taxation.on(DAY)):
				self.assertEqual(cash_accounting.needs_pairs(Settings(taxation=taxation), DAY), asked)

	def test_only_a_marked_company_without_the_app_is_told_that_nothing_is_transferred(self):
		for taxation, told in (
			(Taxation(cash_accounting=True), True),
			(Taxation(), False),
			(RECEIVED, False),
			(AGREED, False),
			(regime(), False),
		):
			with self.subTest(taxation=taxation.on(DAY)):
				self.assertEqual(cash_accounting.not_transferred(Settings(taxation=taxation), DAY), told)
		self.assertEqual(AGREED.on(DAY), AGREED_CONSIDERATION)


class SharePassedInTest(Case):
	"""The share of tax is computed by the functions passed in, ERP-Germany's; the rule holds no copy of them."""

	def test_an_app_without_the_functions_refuses_what_has_tax_to_transfer(self):
		free = details(gross=1190.0, taxes=())
		for reason, code in (
			(TAX_REGIME_APP_TOO_OLD, cash_accounting.APP_TOO_OLD),
			(TAX_REGIME_APP_FAILED, cash_accounting.APP_FAILED),
		):
			missing = VatShare(unavailable=reason)
			with self.subTest(reason=reason):
				self.assert_refused(pay(1190.0, share=missing), code, invoice="RE-1")
				self.assertEqual(pay(1190.0, share=missing, **{"RE-1": free}), ())
				self.assert_refused(
					pay(1190.0, share=missing, settings=Settings(taxation=RECEIVED)), cash_accounting.NO_PAIRS
				)

	def test_a_function_that_fails_refuses_the_payment(self):
		def failing(*args, **values):
			raise RuntimeError("broken")

		earlier = details(settlements=(paid("PE-1", 595.0),), transfer_rows=rows("PE-1", 95.0))
		for share in (
			dataclasses.replace(SHARE, tax_share=failing),
			dataclasses.replace(SHARE, tax_of_payment=failing),
		):
			with self.subTest(share=share):
				self.assert_refused(
					pay(595.0, invoice(outstanding=595.0), share=share, **{"RE-1": earlier}),
					cash_accounting.APP_FAILED,
					invoice="RE-1",
				)

	def test_the_payment_carries_what_the_function_says(self):
		asked = []

		def tax_of_payment(amount, rate, **values):
			asked.append((amount, rate, values))
			return Decimal("42.00")

		outcome = pay(595.0, share=dataclasses.replace(SHARE, tax_of_payment=tax_of_payment))
		self.assertEqual(outcome, (VatTransfer("RE-1", PAIR_19, Decimal("42.00")),))
		self.assertEqual(
			asked,
			[
				(
					Decimal("595.00"),
					Decimal("19.00"),
					{"tax": Decimal("190.00"), "transferred": Decimal("0.00"), "settles": False},
				)
			],
		)

	def test_the_functions_are_all_there_or_the_reason_is(self):
		for values in ({}, {"tax_share": SHARE.tax_share}, {"unavailable": "something"}):
			with self.subTest(values=values), self.assertRaises(ValueError):
				VatShare(**values)


class VoucherWithoutInvoiceTest(Case):
	"""What another app may describe and the workbench itself never books: under received consideration a voucher that
	moves a customer's account without an invoice carries tax nobody computes, so it is refused."""

	def test_a_payment_from_a_customer_without_an_invoice_and_a_payout_are_refused(self):
		for payment_type, party_type, invoices, code in (
			("Receive", "Customer", 0, cash_accounting.NO_INVOICE),
			("Pay", "Customer", 0, cash_accounting.PAYOUT),
			("Pay", "Customer", 1, cash_accounting.PAYOUT),
		):
			with self.subTest(payment_type=payment_type, invoices=invoices):
				self.assert_refused(
					cash_accounting.payment_refusal(payment_type, party_type, invoices, SETTINGS, DAY), code
				)

	def test_a_payment_of_invoices_and_every_payment_to_or_from_a_supplier_is_not(self):
		for case in (("Receive", "Customer", 1), ("Receive", "Supplier", 0), ("Pay", "Supplier", 0)):
			with self.subTest(case=case):
				self.assertIsNone(cash_accounting.payment_refusal(*case, SETTINGS, DAY))

	def test_a_line_of_a_journal_entry_with_a_customer_on_a_receivable_account_is_refused(self):
		self.assert_refused(
			cash_accounting.line_refusal("Customer", "Receivable", "1400 - Forderungen - BBN", SETTINGS, DAY),
			cash_accounting.JOURNAL_CUSTOMER,
			account="1400 - Forderungen - BBN",
		)
		for party_type, account_type in (("Supplier", "Payable"), ("", "Receivable"), ("Customer", "Tax")):
			with self.subTest(party_type=party_type, account_type=account_type):
				self.assertIsNone(
					cash_accounting.line_refusal(party_type, account_type, "1400", SETTINGS, DAY)
				)

	def test_they_are_refused_only_under_received_consideration(self):
		for taxation in (Taxation(), Taxation(cash_accounting=True), AGREED, regime()):
			settings = dataclasses.replace(SETTINGS, taxation=taxation)
			with self.subTest(taxation=taxation.on(DAY)):
				self.assertIsNone(cash_accounting.payment_refusal("Receive", "Customer", 0, settings, DAY))
				self.assertIsNone(cash_accounting.payment_refusal("Pay", "Customer", 0, settings, DAY))
				self.assertIsNone(
					cash_accounting.line_refusal("Customer", "Receivable", "1400", settings, DAY)
				)


class VoucherCheckTest(Case):
	"""What the check of a voucher booked beside the workbench needs: whether an invoice has tax to transfer at all,
	and whether the rows of the voucher on the accounts of the pairs are exactly those of its transfers."""

	def test_an_invoice_has_tax_to_transfer_unless_nothing_is_taxed_on_it(self):
		self.assertTrue(cash_accounting.has_tax_to_transfer(details(), SETTINGS))
		self.assertTrue(cash_accounting.has_tax_to_transfer(details(), Settings(taxation=RECEIVED)))
		free = details(gross=1000.0, taxes=())
		self.assertFalse(cash_accounting.has_tax_to_transfer(free, SETTINGS))
		self.assertTrue(
			cash_accounting.has_tax_to_transfer(details(gross=1000.0, taxes=(), opening=True), SETTINGS)
		)

	def test_the_rows_carry_the_transfers_in_any_order_and_nothing_else(self):
		transfers = pay(595.0, invoice())
		self.assertEqual([transfer.amount for transfer in transfers], [Decimal("95.00")])
		self.assertTrue(cash_accounting.carries(transfers, rows()))
		self.assertTrue(cash_accounting.carries(transfers, tuple(reversed(rows()))))
		self.assertTrue(cash_accounting.carries((), ()))
		self.assertFalse(cash_accounting.carries(transfers, ()))
		self.assertFalse(cash_accounting.carries((), rows()))
		self.assertFalse(cash_accounting.carries(transfers, rows(amount=90.0)))
		self.assertFalse(cash_accounting.carries(transfers, rows()[:1]))
		self.assertFalse(cash_accounting.carries(transfers, rows() + rows()[:1]))
		self.assertFalse(cash_accounting.carries(transfers, rows(pair=PAIR_7)))
		self.assertFalse(cash_accounting.carries(transfers, rows(description="VAT transfer 19 %")))
		self.assertFalse(
			cash_accounting.carries(
				transfers, rows(description="VAT transfer RE-1 RE-2", settles=(("RE-1", 595), ("RE-2", 1)))
			)
		)
		self.assertFalse(
			cash_accounting.carries(transfers, rows(invoice_name="RE-2", settles=(("RE-2", 595),)))
		)


class BankLinesTest(Case):
	"""ERPNext books the counter line of every row of a transfer on the bank account and its bank reconciliation adds
	up the lines of a voucher on the bank account each on its own: a payment with its transfer is booked only when
	similar account heads are merged, and a voucher is told by its lines whether it counts as more than it moves."""

	def test_a_payment_with_a_transfer_is_refused_unless_similar_account_heads_are_merged(self):
		transfers = pay(595.0, invoice())
		self.assertIsNone(cash_accounting.bank_line_refusal(transfers, merged_heads=True))
		self.assert_refused(
			cash_accounting.bank_line_refusal(transfers, merged_heads=False), cash_accounting.UNMERGED
		)
		self.assertIsNone(cash_accounting.bank_line_refusal((), merged_heads=False))

	def test_the_refusal_says_to_merge_similar_account_heads(self):
		template = cash_accounting.TEMPLATES[cash_accounting.UNMERGED]
		for words in ("Merge similar Account Heads", "Accounts Settings", "never be cleared"):
			with self.subTest(words=words):
				self.assertIn(words, template)

	def test_a_voucher_counts_as_more_than_it_moves_when_its_lines_on_an_account_go_both_ways(self):
		giro, cash = "1200 - Giro - BBN", "1000 - Kasse - BBN"
		merged = [(giro, Decimal("1380.00"), Decimal("190.00"))]
		apart = [(giro, Decimal("1190.00"), 0), (giro, Decimal("190.00"), 0), (giro, 0, Decimal("190.00"))]
		self.assertIsNone(cash_accounting.counted_over(merged))
		self.assertIsNone(cash_accounting.counted_over([(giro, 0, Decimal("595.00"))]))
		self.assertIsNone(cash_accounting.counted_over([(giro, 100, 0), (giro, 200, 0), (cash, 0, 300)]))
		self.assertIsNone(cash_accounting.counted_over([]))
		self.assertEqual(cash_accounting.counted_over(apart), giro)
		self.assertEqual(cash_accounting.counted_over([(cash, 300, 0), *apart]), giro)
		self.assertEqual(cash_accounting.counted_over([(giro, 95.0, 0), (giro, 0, 95.0)]), giro)
