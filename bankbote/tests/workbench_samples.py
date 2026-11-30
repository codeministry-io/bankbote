"""Sample view models of the Reconciliation Workbench, built by views.py from the invented test data, as the
page receives them: one row in each state and group, its detail, and the previews of its vouchers. For looking
at the page without a bench (a stubbed desk renders the built bundle with them) and for the contract test.

	python -m bankbote.tests.workbench_samples > samples.json
"""

import json
import sys
from datetime import date, timedelta
from decimal import Decimal

from bankbote.reconciliation import allocation, discount, ranking, transfers, views
from bankbote.reconciliation.facts import PartyNames, Settings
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
