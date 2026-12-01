"""Sample view models of the Reconciliation Workbench, built by views.py from the invented test data, as the
page receives them: one row in each state and group, its detail, and the previews of its vouchers. For looking
at the page without a bench (a stubbed desk renders the built bundle with them) and for the contract test.

	python -m bankbote.tests.workbench_samples > samples.json
"""

import dataclasses
import json
import sys
from datetime import date, timedelta
from decimal import Decimal

from bankbote.reconciliation import allocation, discount, ranking, transfers, views
from bankbote.reconciliation import document_data as dd
from bankbote.reconciliation.facts import PartyNames, Settings, group_iban
from bankbote.reconciliation.transfers import Leg
from bankbote.tests import discount_data
from bankbote.tests import reconciliation_data as data

SETTINGS = Settings(
	transit_account="1360 - Transit - EX",
	fee_account="4970 - Fees - EX",
	payment_service_ibans=(data.SERVICE_IBAN,),
)

INVOICES = (
	data.sales_invoice(),
	data.sales_invoice(name="RE-2027-0001", outstanding=595.0, posting_date=date(2026, 12, 20)),
	data.purchase_invoice(),
	data.purchase_invoice(name="ACC-PINV-2027-00012", bill_no="4712", outstanding=357.0),
	data.purchase_invoice(name="ACC-PINV-2027-00009", bill_no="4698", outstanding=120.0),
)

# Parties known by their names only: a name written the other way round, one with an initial, and one name that
# two parties share.
NAMES = ranking.NameIndex(
	(
		PartyNames("Customer", "10001", "Example Customer"),
		PartyNames("Supplier", "70002", "Example Supplier"),
		PartyNames("Customer", "10003", "Jana Beispielfrau"),
		PartyNames("Customer", "10004", "Jonas Musterberg"),
		PartyNames("Customer", "10005", "Lena Probe"),
		PartyNames("Customer", "10006", "Lena Probe"),
	)
)
NAME_INVOICES = (
	data.sales_invoice(
		name="RE-2027-0010",
		party="10003",
		party_name="Jana Beispielfrau",
		outstanding=240.0,
		due_date=date(2027, 1, 30),
	),
	data.sales_invoice(
		name="RE-2027-0011",
		party="10004",
		party_name="Jonas Musterberg",
		outstanding=120.0,
		due_date=date(2027, 1, 30),
	),
	data.sales_invoice(
		name="RE-2027-0012",
		party="10005",
		party_name="Lena Probe",
		outstanding=80.0,
		due_date=date(2027, 1, 30),
	),
)

ROWS = (
	data.row(),
	data.row(
		name="ACC-BTN-2027-00003",
		date=date(2027, 1, 16),
		deposit=0.0,
		withdrawal=952.0,
		unallocated=952.0,
		description="RE 4711 RE 4712",
		counterparty_name="Example Supplier",
		counterparty_iban=data.SUPPLIER_IBAN,
		transaction_id="b1-r-0003",
		party_type="Supplier",
		party="70002",
	),
	data.unknown_row(),
	data.row(
		name="ACC-BTN-2027-00004",
		date=date(2027, 1, 17),
		deposit=0.0,
		withdrawal=500.0,
		unallocated=500.0,
		description="Transfer to savings",
		counterparty_name="Example GmbH",
		counterparty_iban=data.SAVINGS_IBAN,
		transaction_id="b1-r-0004",
	),
	data.row(
		name="ACC-BTN-2027-00005",
		bank_account=data.SAVINGS.name,
		date=date(2027, 1, 18),
		deposit=500.0,
		unallocated=500.0,
		description="Transfer from giro",
		counterparty_name="Example GmbH",
		counterparty_iban=data.GIRO_IBAN,
		transaction_id="b2-r-0001",
	),
	data.row(
		name="ACC-BTN-2027-00006",
		date=date(2027, 1, 18),
		deposit=0.0,
		withdrawal=49.0,
		unallocated=49.0,
		description="Subscription January 2027 customer 88812",
		counterparty_name="Example Software",
		counterparty_iban=data.OTHER_IBAN,
		transaction_id="b1-r-0006",
		hold_note="Ask the office whether this is a business expense.",
	),
	data.row(
		name="ACC-BTN-2027-00007",
		date=date(2027, 1, 19),
		deposit=0.0,
		withdrawal=230.0,
		unallocated=230.0,
		description="Rent February",
		counterparty_name="Example Landlord",
		counterparty_iban=data.OTHER_IBAN,
		transaction_id="b1-r-0007",
		reserved_by="ACC-JV-2027-00031",
		reserved_doctype="Journal Entry",
	),
	data.row(
		name="ACC-BTN-2027-00008",
		date=date(2027, 1, 20),
		deposit=1000.0,
		unallocated=405.0,
		description="Invoice RE-2027-0001 and advance",
		transaction_id="b1-r-0008",
	),
	data.row(
		name="ACC-BTN-2027-00009",
		date=date(2027, 1, 21),
		deposit=0.0,
		withdrawal=19.9,
		unallocated=19.9,
		description="Card payment 4471",
		counterparty_name="Example Shop",
		counterparty_iban=data.OTHER_IBAN,
		transaction_id="b1-r-0009",
	),
	data.row(
		name="ACC-BTN-2027-00010",
		date=date(2027, 1, 21),
		deposit=0.0,
		withdrawal=19.9,
		unallocated=19.9,
		description="Card payment 4471",
		counterparty_name="Example Shop",
		counterparty_iban=data.OTHER_IBAN,
		transaction_id="b1-r-0009",
	),
	data.row(
		name="ACC-BTN-2027-00011",
		date=date(2027, 1, 22),
		deposit=0.0,
		withdrawal=7.5,
		unallocated=7.5,
		description="Account fee January",
		counterparty_name="Example Bank",
		counterparty_iban=data.OTHER_IBAN,
		transaction_id="b1-r-0011",
	),
	data.row(
		name="ACC-BTN-2027-00012",
		bank_account=data.SERVICE.name,
		date=date(2027, 1, 22),
		deposit=0.0,
		withdrawal=3.79,
		unallocated=3.79,
		description="Fee of payment 9XY12345AB678901C",
		counterparty_name="PayPal",
		counterparty_iban="",
		transaction_id="p-0012",
		transaction_type="T0006-fee",
	),
	data.row(
		name="ACC-BTN-2027-00013",
		date=date(2027, 1, 23),
		deposit=240.0,
		unallocated=240.0,
		description="Payment January",
		counterparty_name="Beispielfrau, Jana",
		counterparty_iban=data.OTHER_IBAN,
		transaction_id="b1-r-0013",
	),
	data.row(
		name="ACC-BTN-2027-00014",
		date=date(2027, 1, 24),
		deposit=120.0,
		unallocated=120.0,
		description="Membership 2027",
		counterparty_name="J. Musterberg",
		counterparty_iban=data.OTHER_IBAN,
		transaction_id="b1-r-0014",
	),
	data.row(
		name="ACC-BTN-2027-00015",
		date=date(2027, 1, 25),
		deposit=80.0,
		unallocated=80.0,
		description="Course fee",
		counterparty_name="Lena Probe",
		counterparty_iban=data.OTHER_IBAN,
		transaction_id="b1-r-0015",
	),
	data.row(
		name="ACC-BTN-2027-00016",
		date=date(2027, 1, 26),
		deposit=99.0,
		unallocated=99.0,
		description="Advance",
		counterparty_name="Jana Beispielfrau",
		counterparty_iban=data.OTHER_IBAN,
		transaction_id="b1-r-0016",
	),
	data.row(
		name="ACC-BTN-2027-00017",
		date=date(2027, 1, 27),
		deposit=0.0,
		withdrawal=50.0,
		unallocated=50.0,
		description="Refund",
		counterparty_name="Example Customer",
		counterparty_iban=data.CUSTOMER_IBAN,
		transaction_id="b1-r-0017",
	),
)
PROPOSALS = frozenset({"ACC-BTN-2027-00011"})
ROW_VERSION = "2027-01-31 10:00:00.000000"
# The files of the documents, (name, file name, URL, size), newest first; a document without one gets its print.
FILES = {
	("Purchase Invoice", "ACC-PINV-2027-00011"): (
		("f-0001", "invoice-4711.pdf", "files/invoice-4711.pdf", 30817),
		("f-0002", "receipt-4712.png", "files/receipt-4712.png", 35459),
	),
	("Purchase Invoice", "ACC-PINV-2027-00012"): (
		("f-0003", "receipt-4712.png", "files/receipt-4712.png", 35459),
	),
	("Payment Entry", "ACC-PAY-2027-00005"): (
		("f-0004", "invoice-4711.pdf", "files/invoice-4711.pdf", 30817),
	),
}
# The fields of the documents without a file, as the site reads them for the facts above their print.
DOCUMENTS = {
	**{
		(invoice.doctype, invoice.name): {
			"supplier_name" if invoice.doctype == "Purchase Invoice" else "customer_name": invoice.party_name,
			**(
				{"bill_no": invoice.bill_no, "bill_date": invoice.posting_date - timedelta(days=2)}
				if invoice.doctype == "Purchase Invoice"
				else {"po_no": None}
			),
			"posting_date": invoice.posting_date,
			"due_date": invoice.due_date,
			"grand_total": invoice.outstanding,
			"outstanding_amount": invoice.outstanding,
			"currency": invoice.currency,
		}
		for invoice in INVOICES
		if (invoice.doctype, invoice.name) not in FILES
	},
	("Journal Entry", "ACC-JV-2027-00012"): {
		"posting_date": date(2027, 1, 14),
		"cheque_no": "UMB-2027-0003",
		"cheque_date": date(2027, 1, 14),
		"total_debit": Decimal("95.00"),
		"user_remark": "Rebooking of a payment received on the wrong customer account",
		"currency": "EUR",
	},
}


def _e_invoice(number: str, gross: str, *, file: str, file_name: str, container: str = "pdf") -> dict:
	"""The data of an invoice of 500.00 net in two lines, read from an attached e-invoice."""
	return dd.finish(
		dd.DocumentData(
			source=dd.E_INVOICE,
			file=file,
			file_name=file_name,
			syntax="cii",
			container=container,
			type_code="380",
			number=number,
			issue_date="2027-01-03",
			currency="EUR",
			buyer_reference="04011000-12345-34",
			order_reference="PO-2027-11",
			delivery_date="2027-01-02",
			period_start="2026-12-01",
			period_end="2026-12-31",
			seller=dd.PartyData(
				name="Example Office Supplies & Furniture GmbH",
				trade_name="Example Office Supplies",
				vat_id="DE123456789",
				tax_number="27/123/45678",
				legal_id="0002: HRB 12345",
				identifiers=["SELLER-17", "0088: 4012345000009"],
				address=["Beispielweg 1", "10115 Berlin"],
				country="DE",
				contact_name="Erika Beispiel",
				phone="+49 30 5550100",
				email="erika@example.com",
			),
			buyer=dd.PartyData(
				name="Example GmbH",
				vat_id="DE987654321",
				address=["Probestrasse 2", "L-1111 Luxembourg"],
				country="LU",
			),
			lines=[
				dd.LineData(
					position="1",
					item="Standing desk, height-adjustable, 160 x 80 cm, oak veneer, with cable tray",
					description="Delivered flat-packed with assembly instructions and a ten-year warranty on the frame",
					seller_item_id="DESK-160-OAK",
					quantity="2",
					unit="H87",
					unit_price="195.00",
					line_net="390.00",
					vat_category="S",
					vat_rate="19",
				),
				dd.LineData(
					position="2",
					item="Assembly",
					quantity="2.5",
					unit="HUR",
					unit_price="48.00",
					line_net="120.00",
					vat_category="S",
					vat_rate="19",
					adjustments=[dd.AdjustmentData(amount="2.50", reason="Rounded to the minute")],
				),
				dd.LineData(
					position="3",
					item="Delivery to the branch in Luxembourg",
					quantity="1",
					unit="C62",
					unit_price="0.00",
					line_net="0.00",
					vat_category="AE",
					vat_rate="0",
				),
			],
			adjustments=[
				dd.AdjustmentData(
					amount="10.00",
					reason="Volume discount",
					reason_code="95",
					vat_category="S",
					vat_rate="19",
				)
			],
			vat=[
				dd.VatData(category="S", rate="19", taxable_amount="500.00", tax_amount="95.00"),
			],
			totals=dd.TotalsData(
				lines_net="510.00", allowances="10.00", net="500.00", vat="95.00", gross=gross, due=gross
			),
			payment=dd.PaymentData(
				means_code="58",
				reference=f"{number} Example",
				terms="Payable within 14 days without deduction.\nThereafter 30 days net.\nLate payment is charged with default interest.\nThe place of performance is Berlin.\nThe law of Germany applies.",
				due_date="2027-01-19",
				credit_transfers=[
					dd.AccountData(
						iban=group_iban(data.SUPPLIER_IBAN),
						bic="EXAMPLEXXX",
						holder="Example Office Supplies GmbH",
					)
				],
				discounts=[dd.DiscountTermData(days="14", percent="2.00", base_amount="595.00")],
			),
			notes=[
				"Thank you for your order.",
				"Goods remain our property until paid in full. "
				+ "Resale is allowed in the ordinary course of business; the claims against the buyers are assigned to us in advance up to the amount of our invoice, and the buyer keeps them only as our agent. "
				* 2,
			],
		)
	)


def _direct_debit_invoice() -> dict:
	"""The data of a credit note with a preceding invoice and a direct debit, from a Universal Business Language file."""
	return dd.finish(
		dd.DocumentData(
			source=dd.E_INVOICE,
			file="f-0009",
			file_name="credit-note.xml",
			syntax="ubl",
			container="xml",
			type_code="381",
			number="G-2027-0003",
			issue_date="2027-01-12",
			currency="EUR",
			preceding=[dd.PrecedingData("RE-2027-0001", "2026-12-20")],
			seller=dd.PartyData(name="Example Customer Consulting Partners KG", vat_id="DE111222333"),
			buyer=dd.PartyData(name="Example GmbH"),
			lines=[
				dd.LineData(
					position="1",
					item="Consulting, credited",
					quantity="1",
					unit="C62",
					unit_price="100.00",
					line_net="100.00",
					vat_category="S",
					vat_rate="19",
				)
			],
			vat=[dd.VatData(category="S", rate="19", taxable_amount="100.00", tax_amount="19.00")],
			totals=dd.TotalsData(net="100.00", vat="19.00", gross="119.00", due="119.00"),
			payment=dd.PaymentData(
				means_code="59",
				direct_debit=dd.DirectDebitData(
					"MANDATE-77", "DE98ZZZ09999999999", group_iban(data.GIRO_IBAN)
				),
			),
		)
	)


def _provider_data() -> dict:
	return dd.fit(
		{
			"source": "Scan reader, page 1",
			"confidence": "Read from a scan; check the amounts.",
			"number": "4698",
			"issue_date": "2027-01-04",
			"currency": "EUR",
			"seller": {"name": "Example Supplier", "address": ["Beispielweg 1", "10115 Berlin"]},
			"lines": [
				{
					"position": "1",
					"item": "Paper A4, 80 g",
					"quantity": "10",
					"unit": "BX",
					"unit_price": "12.00",
					"line_net": "120.00",
				}
			],
			"totals": {"gross": "120.00", "due": "120.00"},
		}
	)


def _posted(invoice) -> dict:
	purchase = invoice.doctype == "Purchase Invoice"
	values = {
		"name": invoice.name,
		"company": "Example GmbH",
		"posting_date": invoice.posting_date,
		"due_date": invoice.due_date,
		"currency": invoice.currency,
		"net_total": float(invoice.outstanding) / 1.19,
		"total_taxes_and_charges": float(invoice.outstanding) - float(invoice.outstanding) / 1.19,
		"grand_total": float(invoice.outstanding),
		"outstanding_amount": float(invoice.outstanding),
		**(
			{
				"supplier": "70002",
				"supplier_name": invoice.party_name,
				"bill_no": invoice.bill_no,
				"bill_date": invoice.posting_date - timedelta(days=2),
			}
			if purchase
			else {"customer": "10001", "customer_name": invoice.party_name, "po_no": "PO-2027-11"}
		),
	}
	items = [
		{
			"idx": 1,
			"item_name": "Service",
			"qty": 1,
			"uom": "Nos",
			"rate": values["net_total"],
			"amount": values["net_total"],
		}
	]
	taxes = [
		{
			"description": "VAT 19 % - EX",
			"rate": 19,
			"tax_amount": values["total_taxes_and_charges"],
			"charge_type": "On Net Total",
		}
	]
	return dd.posted(invoice.doctype, values, items, taxes)


def _named(data: dict) -> dict:
	return dd.with_country_names(data, {"DE": "Germany", "LU": "Luxembourg"})


def _data() -> dict:
	"""The data the page shows for some of the documents: an e-invoice read from the file the document has, an
	e-invoice that disagrees with the posted document, a credit note by direct debit, a provider's answer, and the
	posted document of every other invoice."""
	found = {(invoice.doctype, invoice.name): _posted(invoice) for invoice in INVOICES + NAME_INVOICES}
	found[("Purchase Invoice", "ACC-PINV-2027-00011")] = _e_invoice(
		"4711", "595.00", file="f-0001", file_name="invoice-4711.pdf"
	)
	found[("Sales Invoice", "RE-2027-0001")] = {
		**_e_invoice("RE-2027-0001", "599.00", file="f-0010", file_name="RE-2027-0001.xml", container="xml"),
		"differences": [dataclasses.asdict(dd.DifferenceData("gross", "595.00", "599.00"))],
	}
	found[("Purchase Invoice", "ACC-PINV-2027-00009")] = _provider_data()
	found[("Sales Invoice", "RE-2027-0003")] = _direct_debit_invoice()
	return {key: _named(value) for key, value in found.items()}


DATA = _data()


# The vouchers already reconciled with a row: (doctype, name, allocated amount, created here).
VOUCHERS = {
	"ACC-BTN-2027-00008": (
		("Payment Entry", "ACC-PAY-2027-00005", Decimal("500.00"), True),
		("Journal Entry", "ACC-JV-2027-00012", Decimal("95.00"), False),
	)
}


def _account(row):
	return next(account for account in data.ACCOUNTS if account.name == row.bank_account)


def _ranked(row):
	found = transfers.find(row, data.ACCOUNTS, ROWS, SETTINGS)
	ranked = ranking.candidates(
		row,
		invoices=INVOICES + NAME_INVOICES,
		vouchers=[],
		parties=data.PARTIES,
		settings=SETTINGS,
		others=found.candidates,
		names=NAMES,
	)
	several = NAMES.note(row)
	notes = (*found.notes, *((several,) if several else ()))
	if not ranked:
		# What was looked for and not found, as the server says it for a row without a candidate.
		index = ranking.InvoiceIndex(INVOICES + NAME_INVOICES, SETTINGS)
		notes = (*notes, *ranking.explain(row, index, data.PARTIES, NAMES))
	return ranked, notes


def _discounted() -> dict:
	"""A payment of an invoice less its early payment discount, with the deduction lines."""
	row = discount_data.deposit(1166.20)
	settlement = discount.settle(row, [discount_data.sale_19()], discount_data.SKR03)
	return views.payment_preview(
		row, settlement.allocation, data.GIRO, discounts=settlement.discounts, refusals=settlement.refusals
	)


def samples() -> dict:
	duplicates = views.possible_duplicates(ROWS)
	rows, details, codes = {}, {}, []
	for row in ROWS:
		ranked, notes = _ranked(row)
		proposal = row.name in PROPOSALS
		duplicate = row.name in duplicates
		details[row.name] = views.detail_view(
			row,
			account=_account(row),
			ranked=ranked,
			notes=notes,
			settings=SETTINGS,
			proposal=proposal,
			duplicate=duplicate,
			row_version=ROW_VERSION,
			vouchers=VOUCHERS.get(row.name, ()),
			files=FILES,
			documents=DOCUMENTS,
			data=DATA,
		)
		# The group as the server reads it from the detail, so list, row and detail agree.
		code = details[row.name]["group"]
		codes.append(code)
		rows.setdefault(code, []).append(
			views.row_view(
				row,
				account=_account(row),
				proposal=proposal,
				duplicate=duplicate,
				has_candidates=code == views.CANDIDATE_FOUND,
			)
		)
	supplier_row = ROWS[1]
	passed = [
		views.check(views.PERIOD, views.PERIOD_OPEN, date="2027-01-16"),
		views.check(views.ROW, views.ROW_FREE),
		views.check(views.CURRENCY, views.CURRENCY_MATCHES, currency="EUR"),
	]
	frozen = [
		views.check(views.PERIOD, views.ACCOUNTS_FROZEN, company="Example GmbH", date="2027-01-31"),
		*passed[1:],
	]
	return {
		"groups": views.groups(codes, with_proposals=True),
		"rows": rows,
		"notes": [views.note(views.TOO_MANY_ROWS, total="612", limit="500")],
		"details": details,
		"previews": {
			"pay_invoices": views.shown(
				views.payment_preview(
					supplier_row, allocation.allocate(supplier_row, INVOICES[2:4]), data.GIRO
				),
				passed,
			),
			"pay_one_supplier_invoice": views.shown(
				views.payment_preview(
					supplier_row, allocation.allocate(supplier_row, INVOICES[2:3]), data.GIRO
				),
				passed,
			),
			"pay_invoice_with_credit": views.shown(
				views.payment_preview(ROWS[0], allocation.allocate(ROWS[0], INVOICES[1:2]), data.GIRO), passed
			),
			"pay_invoice_with_discount": views.shown(_discounted(), passed),
			**{
				f"pay:{row.name}": views.shown(
					views.payment_preview(row, allocation.allocate(row, [invoice]), data.GIRO), passed
				)
				for row, invoice in zip(ROWS[-5:-1], (*NAME_INVOICES, NAME_INVOICES[0]), strict=True)
			},
			"bank_fee": views.shown(
				views.bank_entry_preview(
					ROWS[-2], data.GIRO, kind="bank_fee", counter_account=SETTINGS.fee_account
				),
				passed,
			),
			"bank_fee_frozen": views.shown(
				views.bank_entry_preview(
					ROWS[-2], data.GIRO, kind="bank_fee", counter_account=SETTINGS.fee_account
				),
				frozen,
			),
			"transfer_leg": views.shown(
				views.bank_entry_preview(
					ROWS[3], data.GIRO, kind="transfer_leg", counter_account=SETTINGS.transit_account
				),
				passed,
			),
		},
		"transit": views.transit_view(
			SETTINGS.transit_account,
			{"EUR": Decimal("500.00")},
			[
				Leg(
					"ACC-JV-2027-00020",
					ROWS[3].name,
					data.GIRO.name,
					ROWS[3].date,
					"in",
					Decimal("500.00"),
					"EUR",
				)
			],
		),
	}


if __name__ == "__main__":
	json.dump(samples(), sys.stdout, indent="\t", ensure_ascii=False)
