"""The answers of the server that the visual harness of the Reconciliation Workbench shows, built by the modules
of the reconciliation from invented data, in the shape the page receives them: about forty bank transactions
with the cases that are hard to lay out, their details, the previews of their candidates, a proposal of a rule,
a document waiting to be captured, and the files the document pane shows.

	python -m bankbote.tests.workbench_harness.fixtures bankbote/tests/workbench_harness/dist

writes ``fixtures.json`` and the folder ``files`` there. Every name, bank, account number and amount is
invented; the IBANs carry a valid check digit and the bank code 12345678."""

import dataclasses
import json
import struct
import sys
import zlib
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

from bankbote.reconciliation import (
	brands,
	capture,
	discount,
	header,
	icons,
	party_names,
	ranking,
	transfers,
	views,
)
from bankbote.reconciliation import document_data as dd
from bankbote.reconciliation.facts import (
	GRANTED,
	BankRow,
	DiscountAccount,
	InvoiceDetails,
	InvoiceItem,
	InvoiceTax,
	ItemTax,
	OpenInvoice,
	OwnBankAccount,
	PartyBankAccount,
	PartyNames,
	PaymentTerm,
	Settings,
	group_iban,
)
from bankbote.reconciliation.transfers import Leg
from bankbote.tests import workbench_samples as samples

COMPANY = "Example GmbH"
TODAY = date(2027, 1, 29)
ROW_VERSION = "2027-01-29 10:00:00.000000"
BANK_CODE = "12345678"


def iban(account: int) -> str:
	"""A German IBAN of the invented bank with its check digits."""
	number = f"{BANK_CODE}{account:010d}"
	check = 98 - int(f"{number}131400") % 97
	return f"DE{check:02d}{number}"


GIRO = OwnBankAccount(name="Giro - Example", gl_account="1220 - Giro - EX", iban=iban(1), account_number="")
SAVINGS = OwnBankAccount(
	name="Savings - Example", gl_account="1230 - Savings - EX", iban=iban(2), account_number=""
)
SERVICE = OwnBankAccount(
	name="PayPal - Example",
	gl_account="1240 - PayPal - EX",
	iban="",
	account_number="PAYPAL:AB2CDEFGH3JMN:EUR",
)
ACCOUNTS = (GIRO, SAVINGS, SERVICE)
SERVICE_IBAN = iban(5)
OUTPUT_19 = "1776 - Umsatzsteuer 19 % - EX"
REVENUE_19 = "8400 - Erlöse 19 % USt - EX"
SETTINGS = Settings(
	transit_account="1360 - Transit - EX",
	fee_account="4970 - Fees - EX",
	payment_service_ibans=frozenset({SERVICE_IBAN}),
	discount_accounts=(
		DiscountAccount(
			GRANTED, tax_account=OUTPUT_19, discount_account="8736 - Gewährte Skonti 19 % USt - EX"
		),
	),
)

# The parties: (party type, party, name, account number of its IBAN or None).
LONG_NAME = "Muster & Probe Maschinenbau GmbH & Co. KG Niederlassung Beispielstadt-Süd"
PARTY_LIST = (
	("Customer", "10001", "Beispielwerke Nordhafen GmbH", 101),
	("Customer", "10002", LONG_NAME, 102),
	("Customer", "10003", "Jana Beispielfrau", 103),
	("Customer", "10004", "Praxisgemeinschaft Dr. Muster und Kollegen", 104),
	("Customer", "10005", "Testhaus Hotel Betriebsgesellschaft mbH", 105),
	("Customer", "10006", "Jonas Musterberg", None),
	("Customer", "10007", "Lena Probe", None),
	("Customer", "10008", "Lena Probe", None),
	("Customer", "10009", "Beispielhof Gastronomie GmbH", 106),
	("Supplier", "70001", "Beispiel Energie AG", 201),
	("Supplier", "70002", "Musterdruck Papier- und Bürobedarf e. K.", 202),
	("Supplier", "70003", "Probe Logistik Spedition GmbH", 203),
	("Supplier", "70004", "Exempel Software Ltd.", None),
	("Supplier", "70005", "Stadtwerke Beispielstadt", 205),
	("Supplier", "70006", "Kontorhaus Probe Bürobedarf GmbH", 206),
)
PARTIES = tuple(
	PartyBankAccount(party_type=kind, party=party, party_name=name, iban=iban(account))
	for kind, party, name, account in PARTY_LIST
	if account
)
NAMES = ranking.NameIndex(tuple(PartyNames(kind, party, name) for kind, party, name, _ in PARTY_LIST))
PARTY_NAMES = {party: name for _, party, name, _ in PARTY_LIST}

# Invented brand images, drawn by the harness itself, and invented brands with a category of business.
BRAND_IMAGES = {
	("Customer", "10001"): "/files/brand-nordhafen.svg",
	("Supplier", "70001"): "/files/brand-energie.svg",
	("Supplier", "70003"): "/files/brand-logistik.svg",
	("Customer", "10005"): "/files/brand-missing.svg",
}
ALIASES = (
	brands.Alias("probemarkt", "Probemarkt", "retail", (("probemarkt",),)),
	brands.Alias("mustertank", "Mustertank", "fuel", (("mustertank",),)),
	brands.Alias("beispielbahn", "Beispielbahn", "rail", (("beispielbahn",),)),
	brands.Alias("testfunk", "Testfunk", "telecom", (("testfunk",),)),
	brands.Alias("exempelschutz", "Exempelschutz", "insurance", (("exempelschutz",),)),
)
LOOKUPS = icons.Lookups(
	party_images=BRAND_IMAGES,
	party_by_iban=icons.party_by_iban(
		(account.iban, account.party_type, account.party) for account in PARTIES
	),
	individuals=frozenset({("Customer", "10003"), ("Customer", "10006"), ("Customer", "10007")}),
	own_ibans=frozenset({GIRO.iban, SAVINGS.iban}),
	aliases=ALIASES,
	party_names={(kind, party): name for kind, party, name, _ in PARTY_LIST},
)


def sales(name: str, party: str, outstanding: str, posted: date, days: int = 14) -> OpenInvoice:
	return OpenInvoice(
		doctype="Sales Invoice",
		name=name,
		party_type="Customer",
		party=party,
		party_name=PARTY_NAMES[party],
		party_account="1400 - Debtors - EX",
		posting_date=posted,
		due_date=posted + timedelta(days=days),
		currency="EUR",
		outstanding=Decimal(outstanding),
	)


def with_discount(invoice: OpenInvoice, percent: str, until: date) -> OpenInvoice:
	"""A Sales Invoice at 19 % whose one payment term allows an early payment discount until ``until``."""
	net = (invoice.outstanding / Decimal("1.19")).quantize(Decimal("0.01"))
	details = InvoiceDetails(
		grand_total=invoice.outstanding,
		company_currency="EUR",
		terms=(PaymentTerm(outstanding=invoice.outstanding, discount=Decimal(percent), discount_date=until),),
		taxes=(InvoiceTax(OUTPUT_19, Decimal("19")),),
		items=(
			InvoiceItem(
				REVENUE_19,
				REVENUE_19.split(" ", 1)[0],
				net,
				(ItemTax(0, Decimal("19"), invoice.outstanding - net),),
			),
		),
	)
	return dataclasses.replace(invoice, details=details)


def purchase(
	name: str, party: str, bill_no: str, outstanding: str, posted: date, days: int = 14
) -> OpenInvoice:
	return OpenInvoice(
		doctype="Purchase Invoice",
		name=name,
		party_type="Supplier",
		party=party,
		party_name=PARTY_NAMES[party],
		party_account="1600 - Creditors - EX",
		posting_date=posted,
		due_date=posted + timedelta(days=days),
		currency="EUR",
		outstanding=Decimal(outstanding),
		bill_no=bill_no,
		invoice_date=posted - timedelta(days=2),
	)


def january(day: int) -> date:
	return date(2027, 1, day)


# Twenty open invoices of the carrier: a row that names three of them shows twenty candidates.
CARRIER_INVOICES = tuple(
	purchase(
		f"ACC-PINV-2027-{100 + index:05d}",
		"70003",
		f"FR-{5200 + index}",
		f"{180 + 37 * index}.{(index * 17) % 100:02d}",
		date(2026, 12, 1) + timedelta(days=2 * index),
		30,
	)
	for index in range(20)
)
INVOICES = (
	sales("RE-2027-0003", "10001", "1190.00", january(2)),
	sales("RE-2027-0004", "10001", "2380.00", january(9)),
	sales("RE-2027-0011", "10002", "4879.00", january(4), 30),
	sales("RE-2027-0012", "10002", "1309.00", january(5), 30),
	sales("RE-2027-0013", "10002", "773.50", january(8), 30),
	sales("RE-2027-0014", "10002", "2796.50", january(11), 30),
	sales("RE-2027-0015", "10002", "59.50", january(12), 30),
	sales("RE-2027-0021", "10003", "240.00", january(6)),
	sales("RE-2027-0022", "10004", "1785.00", january(7)),
	sales("RE-2027-0023", "10005", "6545.00", january(10), 30),
	sales("RE-2027-0024", "10006", "120.00", january(12)),
	sales("RE-2027-0025", "10007", "80.00", january(13)),
	# 2 % early payment discount until 14 January; the customer pays less the discount on 27 January.
	with_discount(sales("RE-2027-0026", "10009", "1547.00", january(4), 30), "2", january(14)),
	purchase("ACC-PINV-2027-00011", "70002", "4711", "595.00", january(5)),
	purchase("ACC-PINV-2027-00012", "70002", "4712", "357.00", january(6)),
	purchase("ACC-PINV-2027-00031", "70001", "EN-88-2027-01", "1428.00", january(3), 21),
	purchase("ACC-PINV-2027-00041", "70005", "SW-2027-000184", "312.44", january(8)),
	purchase("ACC-PINV-2027-00051", "70004", "INV-EX-90017", "49.00", january(15)),
	*CARRIER_INVOICES,
)

LONG_TEXT = (
	"SEPA-Überweisung Sammelzahlung Rechnungen RE-2027-0011 und RE-2027-0012 vom Januar abzüglich "
	"Gutschrift GS-2026-0098 wegen Transportschaden, Kundennummer 10002, Projekt Hallenerweiterung "
	"Beispielstadt-Süd Bauabschnitt 3, Auftrag AB-2026-4471, Ansprechpartnerin Frau Probe Einkauf, "
	"Zahlung laut Vereinbarung vom 12.01.2027 mit Skonto, Restbetrag folgt mit RE-2027-0014 nach "
	"Abnahme der Anlage, bei Rückfragen bitte an buchhaltung@example.com EREF+MP-2027-000184223 "
	"MREF+NICHT ANGEGEBEN CRED+DE98ZZZ09999999999 SVWZ+RE-2027-0011 RE-2027-0012"
)


def row(
	number: int, day: int, amount: str, text: str, name: str = "", account: int | None = None, **more
) -> BankRow:
	"""A bank transaction of the giro account: a negative amount is money out. ``account`` is the account
	number of the counterparty's IBAN."""
	value = Decimal(amount)
	values = {
		"name": f"ACC-BTN-2027-{number:05d}",
		"bank_account": GIRO.name,
		"date": january(day),
		"deposit": max(value, Decimal(0)),
		"withdrawal": max(-value, Decimal(0)),
		"unallocated": abs(value),
		"currency": "EUR",
		"description": text,
		"reference_number": "",
		"counterparty_name": name,
		"counterparty_iban": iban(account) if account else "",
		"transaction_id": f"b1-r-{number:04d}",
		"transaction_type": "",
		"party_type": "",
		"party": "",
	}
	values.update(more)
	return BankRow(**values)


def paypal(number: int, day: int, amount: str, text: str, name: str, code: str, **more) -> BankRow:
	"""A row of the balance of the payment service: no IBAN, the references of the service instead."""
	fields = (
		("bankbote_paypal_transaction_id", f"7EX{number:05d}AMPLE{number:03d}"),
		("bankbote_transaction_code", code),
		*more.pop("fields", ()),
	)
	return row(
		number,
		day,
		amount,
		text,
		name,
		bank_account=SERVICE.name,
		transaction_type=code,
		fields=fields,
		**more,
	)


ROWS = (
	row(1, 14, "1190.00", "Rechnung RE-2027-0003 vielen Dank", "Beispielwerke Nordhafen GmbH", 101),
	row(2, 14, "-952.00", "RE 4711 RE 4712", "Musterdruck Papier- und Bürobedarf e. K.", 202),
	row(
		3,
		15,
		"6188.00",
		LONG_TEXT,
		LONG_NAME,
		102,
		reference_number="MP-2027-000184223",
		party_type="Customer",
		party="10002",
		fields=(
			("bankbote_end_to_end_id", "MP-2027-000184223"),
			("bankbote_creditor_id", "DE98ZZZ09999999999"),
		),
	),
	row(
		4,
		15,
		"-1069.94",
		"Frachtrechnungen FR-5203 FR-5207 und FR-5211 Dezember, Kundennr. 4471",
		"Probe Logistik Spedition GmbH",
		203,
		reference_number="FR-5203",
	),
	paypal(5, 15, "-49.00", "Exempel Software Ltd. Abo Januar", "Exempel Software Ltd.", "T0006"),
	paypal(6, 15, "-1.72", "Gebühr zu 7EX00005AMPLE005", "PayPal", "T0006-fee"),
	row(7, 16, "-500.00", "Übertrag auf Tagesgeld", COMPANY, 2),
	row(8, 16, "500.00", "Übertrag vom Girokonto", COMPANY, 1, bank_account=SAVINGS.name),
	row(9, 16, "-1428.00", "Abschlag Strom EN-88-2027-01 Vertragskonto 0048812", "Beispiel Energie AG", 201),
	row(10, 17, "240.00", "Danke fuer die schnelle Lieferung", "Beispielfrau, Jana", 103),
	row(11, 17, "1785.00", "Rechnung RE-2027-0022", "Praxisgemeinschaft Dr. Muster und Kollegen", 104),
	row(12, 17, "-7.50", "", "", transaction_type="Entgelt"),
	row(
		13,
		18,
		"-312.44",
		"Wasser und Abwasser SW-2027-000184 Verbrauchsstelle 17",
		"Stadtwerke Beispielstadt",
		205,
	),
	row(14, 18, "6545.00", "RE-2027-0023 Tagung Januar", "Testhaus Hotel Betriebsgesellschaft mbH", 105),
	row(
		15,
		18,
		"-4820.15",
		"Umsatzsteuer-Vorauszahlung Dezember 2026 St.-Nr. 12/345/67890",
		"Finanzamt Beispielstadt",
		301,
	),
	row(
		16,
		19,
		"-12480.00",
		"Gehälter Januar 2027",
		"Sammelüberweisung",
		fields=(("bankbote_purpose_code", "SALA"),),
	),
	row(
		17,
		19,
		"-86.40",
		"Kartenzahlung 18.01. Mustertank Station 114 Beispielstadt",
		"Mustertank GmbH",
		302,
		transaction_type="Kartenzahlung",
	),
	row(
		18,
		19,
		"-23.80",
		"Probemarkt Filiale 0452 Beispielstadt",
		"Probemarkt Handels GmbH",
		303,
		transaction_type="Kartenzahlung",
	),
	row(
		19,
		19,
		"0.37",
		"Habenzinsen 4. Quartal 2026",
		"",
		bank_account=SAVINGS.name,
		transaction_type="Zinsen",
	),
	row(20, 20, "120.00", "Rechnung Januar", "J. Musterberg", 304),
	row(21, 20, "80.00", "Kursgebuehr", "Lena Probe", 305),
	row(22, 20, "-59.99", "Mobilfunk Rechnung 01/2027 Kundenkonto 880012", "Testfunk Service GmbH", 306),
	row(23, 20, "-149.00", "Fahrkarten Dienstreise Beispielstadt", "Beispielbahn Vertrieb", 307),
	row(24, 21, "2380.00", "RE-2027-0004", "Beispielwerke Nordhafen GmbH", 101),
	row(
		25,
		21,
		"-39.00",
		"Ruecklastschrift Mandat M-0042",
		"Probe Fitness Studio",
		308,
		transaction_type="Rücklastschrift",
	),
	row(
		26,
		21,
		"-214.20",
		"Beitrag Betriebshaftpflicht 2027 Vertrag 55-0091-22",
		"Exempelschutz Versicherung AG",
		309,
	),
	row(27, 22, "773.50", "RE-2027-0013 Teilzahlung", LONG_NAME, 102),
	row(
		28,
		22,
		"-595.00",
		"Rechnung 4711",
		"Musterdruck Papier- und Bürobedarf e. K.",
		202,
		transaction_id="b1-r-0028",
	),
	row(
		29,
		22,
		"-595.00",
		"Rechnung 4711",
		"Musterdruck Papier- und Bürobedarf e. K.",
		202,
		transaction_id="b1-r-0028",
	),
	row(
		30,
		23,
		"-49.00",
		"Abo Januar 2027 Kunde 88812",
		"Exempel Software Ltd.",
		310,
		hold_note="Im Büro nachfragen, ob das Abo noch gebraucht wird.",
	),
	row(
		31,
		23,
		"-333.00",
		"Anzahlung Messestand",
		"Beispielmesse Veranstaltungs GmbH",
		311,
		reserved_by="ACC-JV-2027-00031",
		reserved_doctype="Journal Entry",
	),
	row(
		32,
		24,
		"-595.00",
		"Rechnungen 4698 und 4711",
		"Musterdruck Papier- und Bürobedarf e. K.",
		202,
		unallocated=Decimal("95.00"),
	),
	row(33, 24, "-18.90", "Kontoführung Januar 2027", "Beispielbank AG", transaction_type="Entgelt"),
	row(34, 25, "-275.00", "Miete Stellplatz 02/2027", "Probe Immobilienverwaltung GbR", 312),
	row(35, 25, "999.00", "Gutschrift ohne Angabe", "Unbekannt Handels UG (haftungsbeschränkt)", 313),
	row(
		36,
		26,
		"-64.26",
		"Büromaterial Bestellung 20270126-778",
		"Musterdruck Papier- und Bürobedarf e. K.",
		202,
	),
	paypal(37, 26, "129.00", "Zahlung von Jana Beispielfrau, Bestellung 4455", "Jana Beispielfrau", "T0006"),
	row(38, 27, "-1500.00", "Übertrag an PayPal", "PayPal", 5),
	row(39, 27, "59.50", "RE-2027-0015 Ersatzteil", LONG_NAME, 102),
	row(40, 28, "-88.00", "Fachbuch Bestellung 77120", "Beispielbuch Versand", 314),
	row(
		42,
		29,
		"-141.55",
		"Rechnung 2027-0815 Kundennr. 30417",
		"Kontorhaus Probe Bürobedarf GmbH",
		206,
		party_type="Supplier",
		party="70002",
	),
	row(43, 27, "1516.06", "RE-2027-0026 abzgl. 2 % Skonto", "Beispielhof Gastronomie GmbH", 106),
	BankRow(
		name="ACC-BTN-2027-00041",
		bank_account=GIRO.name,
		date=january(28),
		deposit=Decimal(0),
		withdrawal=Decimal("7.50"),
		unallocated=Decimal("7.50"),
		currency="EUR",
	),
)
PROPOSALS = frozenset({"ACC-BTN-2027-00034", "ACC-BTN-2027-00036"})
PENDING = "ACC-BTN-2027-00040"
# A second waiting document, on a chart that keeps its rates on the rows of its tax templates, with every field
# filled, so that the form shows what the preview would book.
PENDING_FILLED = "ACC-BTN-2027-00018"
# A third, on a chart that keeps its rates in Item Tax Templates, completed with a rate on each line: two rates in
# one invoice, as the screenshots of the README show it.
PENDING_RATES = "ACC-BTN-2027-00042"
# ERPNext's own matching wrote the stationer on the row of the third document, by the word the two names share;
# the row's IBAN is on record for the office supplier, the stronger evidence.
SUGGESTED_SUPPLIER = "70002"
CAPTURED_SUPPLIER = "70006"
# A customer pays an invoice less its early payment discount after the discount's last day.
LATE_DISCOUNT = "ACC-BTN-2027-00043"
LATE_DISCOUNT_INVOICE = "RE-2027-0026"

FILES = {
	("Purchase Invoice", "ACC-PINV-2027-00011"): (
		("f-0001", "invoice-4711.pdf", "/files/invoice-4711.pdf", 0),
		("f-0002", "receipt-4712.png", "/files/receipt-4712.png", 0),
	),
	("Purchase Invoice", "ACC-PINV-2027-00012"): (
		("f-0003", "receipt-4712.png", "/files/receipt-4712.png", 0),
	),
	("Purchase Invoice", "ACC-PINV-2027-00031"): (
		("f-0004", "invoice-4711.pdf", "/files/invoice-4711.pdf", 0),
	),
	("Payment Entry", "ACC-PAY-2027-00005"): (("f-0005", "invoice-4711.pdf", "/files/invoice-4711.pdf", 0),),
}
VOUCHERS = {"ACC-BTN-2027-00032": (("Payment Entry", "ACC-PAY-2027-00005", Decimal("500.00"), True),)}


def _checks(bank_row: BankRow, duplicate: bool) -> list[dict]:
	"""The checks of a preview as reading.checks builds them for the row, with every period open: the site's
	locks are read from its database, which the harness does not have."""
	if duplicate:
		row = views.check(views.ROW, views.ROW_DUPLICATE)
	elif bank_row.hold_note is not None:
		row = views.check(views.ROW, views.ROW_HELD)
	elif bank_row.reserved_by:
		row = views.check(views.ROW, views.ROW_RESERVED, voucher=bank_row.reserved_by)
	else:
		row = views.check(views.ROW, views.ROW_FREE)
	return [
		views.check(views.PERIOD, views.PERIOD_OPEN, date=bank_row.date.isoformat()),
		row,
		views.check(views.CURRENCY, views.CURRENCY_MATCHES, currency=bank_row.currency),
	]


def _documents() -> dict:
	"""The fields of the invoices without a file, for the facts above their print."""
	return {
		(invoice.doctype, invoice.name): {
			"supplier_name" if invoice.doctype == "Purchase Invoice" else "customer_name": invoice.party_name,
			**(
				{"bill_no": invoice.bill_no, "bill_date": invoice.invoice_date}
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
	}


def _data() -> dict:
	"""The data of the e-invoice in invoice-4711.pdf: the same lines, rates and totals as its print."""
	e_invoice = dd.finish(
		dd.DocumentData(
			source=dd.E_INVOICE,
			file="f-0001",
			file_name="invoice-4711.pdf",
			syntax="cii",
			container="pdf",
			type_code="380",
			number="4711",
			issue_date="2027-01-03",
			currency="EUR",
			order_reference="B-2026-118",
			delivery_date="2027-01-02",
			seller=dd.PartyData(
				name="Musterdruck Papier- und Bürobedarf e. K.",
				vat_id="DE123456789",
				tax_number="27/123/45678",
				address=["Beispielweg 12", "12345 Beispielstadt"],
				contact_name="Erika Beispiel",
				phone="+49 30 5550100",
				email="info@example.com",
			),
			buyer=dd.PartyData(
				name=COMPANY,
				vat_id="DE987654321",
				identifiers=["70002"],
				address=["Probestraße 3", "12345 Beispielstadt"],
			),
			lines=[dd.LineData(**line, vat_category="S") for line in INVOICE_4711_LINES],
			vat=[
				dd.VatData(category="S", rate="19", taxable_amount="393.00", tax_amount="74.67"),
				dd.VatData(category="S", rate="7", taxable_amount="119.00", tax_amount="8.33"),
			],
			totals=dd.TotalsData(lines_net="512.00", net="512.00", vat="83.00", gross="595.00", due="595.00"),
			payment=dd.PaymentData(
				means_code="58",
				reference="Rechnung 4711",
				terms="Zahlbar bis 17.01.2027 ohne Abzug.",
				due_date="2027-01-17",
				credit_transfers=[
					dd.AccountData(
						iban=group_iban(iban(202)),
						bic="BEISDEXXXXX",
						holder="Musterdruck Papier- und Bürobedarf",
					)
				],
			),
			notes=["Vielen Dank für Ihren Auftrag."],
		)
	)
	return {("Purchase Invoice", "ACC-PINV-2027-00011"): samples._named(e_invoice)}


# The lines of invoice 4711, in its print and in its e-invoice: paper and envelopes at 19 %, a book at 7 %.
INVOICE_4711_LINES = (
	{
		"position": "1",
		"item": "Kopierpapier A4, 80 g/m², Karton à 2.500 Blatt",
		"seller_item_id": "KP-A4-80",
		"quantity": "6",
		"unit": "H87",
		"unit_price": "45.50",
		"line_net": "273.00",
		"vat_rate": "19",
	},
	{
		"position": "2",
		"item": "Briefumschläge DIN lang, mit Fenster, 1.000 Stück",
		"seller_item_id": "BU-DL-F",
		"quantity": "4",
		"unit": "H87",
		"unit_price": "30.00",
		"line_net": "120.00",
		"vat_rate": "19",
	},
	{
		"position": "3",
		"item": "Fachbuch „Ordnung im Büro“, 3. Auflage",
		"seller_item_id": "FB-ORD-3",
		"quantity": "2",
		"unit": "H87",
		"unit_price": "59.50",
		"line_net": "119.00",
		"vat_rate": "7",
	},
)


def _account(bank_row: BankRow) -> OwnBankAccount:
	return next(account for account in ACCOUNTS if account.name == bank_row.bank_account)


def _ranked(bank_row: BankRow):
	found = transfers.find(bank_row, ACCOUNTS, ROWS, SETTINGS)
	ranked = ranking.candidates(
		bank_row,
		invoices=INVOICES,
		vouchers=[],
		parties=PARTIES,
		settings=SETTINGS,
		others=found.candidates,
		names=NAMES,
	)
	several = NAMES.note(bank_row)
	notes = (*found.notes, *((several,) if several else ()))
	if not any(not item.weak for item in ranked):
		index = ranking.InvoiceIndex(INVOICES, SETTINGS)
		notes = (*notes, *ranking.explain(bank_row, index, PARTIES, NAMES))
	return ranked, notes


def _previews(bank_row: BankRow, detail: dict, duplicate: bool) -> dict:
	"""The preview of each candidate that is an invoice and of the kinds that need no candidate."""
	account = _account(bank_row)
	by_name = {invoice.name: invoice for invoice in INVOICES}
	previews = {}
	for candidate in detail["candidates"]:
		if candidate["kind"] == "invoice":
			settlement = discount.settle(bank_row, [by_name[candidate["name"]]], SETTINGS)
			previews[f"pay_invoices:{candidate['name']}"] = views.shown(
				views.payment_preview(
					bank_row,
					settlement.allocation,
					account,
					discounts=settlement.discounts,
					refusals=settlement.refusals,
				),
				_checks(bank_row, duplicate),
			)
	for kind, counter in (("bank_fee", SETTINGS.fee_account), ("transfer_leg", SETTINGS.transit_account)):
		if any(entry["code"] == kind and entry["available"] for entry in detail["kinds"]):
			previews[kind] = views.shown(
				views.bank_entry_preview(bank_row, account, kind=kind, counter_account=counter),
				_checks(bank_row, duplicate),
			)
	return previews


# The sentences of a proposal come from its provider in the language of the person; the harness has both.
PROPOSAL_TEXTS = {
	"en": {
		"rule": "Monthly rent of the parking space",
		"headline": [
			'The rule "Monthly rent of the parking space" fits this bank transaction.',
			"It books the amount on the expense account of the rule.",
		],
		"reasons": [
			'The name of the counterparty contains "Immobilienverwaltung".',
			"The amount is between 250.00 and 300.00.",
		],
		"checks": [
			("Period", "The posting period is open."),
			("Account", "The expense account takes entries."),
		],
	},
	"de": {
		"rule": "Miete Stellplatz monatlich",
		"headline": [
			"Die Regel »Miete Stellplatz monatlich« passt auf diese Banktransaktion.",
			"Sie bucht den Betrag auf das Aufwandskonto der Regel.",
		],
		"reasons": [
			"Der Name der Gegenseite enthält »Immobilienverwaltung«.",
			"Der Betrag liegt zwischen 250,00 und 300,00.",
		],
		"checks": [
			("Periode", "Die Buchungsperiode ist offen."),
			("Konto", "Das Aufwandskonto nimmt Buchungen an."),
		],
	},
}


def _proposal(bank_row: BankRow, language: str) -> dict:
	"""A proposal of a rule in the shape of interface 1 of the provider of rule proposals."""
	amount = f"{bank_row.amount:.2f}"
	texts = PROPOSAL_TEXTS[language]
	return {
		"decision": f"DEC-{bank_row.name[-5:]}",
		"rule": {"title": texts["rule"]},
		"preview_digest": "harness",
		"headline": texts["headline"],
		"voucher": {
			"title": "Journal Entry",
			"rows": [{"label": "Posting Date", "value": bank_row.date.isoformat()}],
			"lines": [
				{"account": "4210 - Rent - EX", "debit": amount, "credit": "0.00", "party": ""},
				{"account": GIRO.gl_account, "debit": "0.00", "credit": amount, "party": ""},
			],
			"totals": {"debit": amount, "credit": amount},
			"remark": bank_row.description,
		},
		"no_voucher": None,
		"reasons": [{"text": text, "passed": True} for text in texts["reasons"]],
		"notes": [],
		"checks": {
			"failed": [],
			"not_evaluated": [],
			"passed": [{"title": title, "text": text} for title, text in texts["checks"]],
		},
		"actions": {
			"confirm": {"allowed": True, "message": None},
			"reject": {"allowed": True, "message": None},
		},
	}


def _document(file_id: str, file_name: str) -> dict:
	return {
		"id": file_id,
		"title": file_name,
		"files": [{"name": file_id, "file_name": file_name, "part": "original"}],
		"attachments": views.attachments(
			"Purchase Invoice", "", ((file_id, file_name, f"/files/{file_name}", 0),)
		),
		"data": None,
		"notes": [],
	}


def _answer(bank_row: BankRow, document: dict, form: dict) -> dict:
	return {
		"ok": True,
		"bank_transaction": bank_row.name,
		"mode": capture.mode(bank_row.direction, bank_row.unallocated),
		"can_create": True,
		"pending": capture.pending(1),
		"documents": [{**document, "form": form}],
	}


def _capture(bank_row: BankRow) -> dict:
	"""One document waiting at a row of money out, with the form the server fills without a model."""
	document = _document("f-0101", "invoice-4711.pdf")
	form = capture.prefill(
		row={"amount": bank_row.unallocated},
		document=document,
		company_currency="EUR",
		suppliers={},
		last_invoice={"taxes_and_charges": "Domestic - EX"},
		# A chart that keeps its rates in Item Tax Templates, so the form shows the rate of each line to choose.
		templates=[{"name": "Domestic - EX", "rate": Decimal("0"), "item_mode": True}],
		item_templates=[
			{"name": "19 % - EX", "rate": Decimal("19")},
			{"name": "7 % - EX", "rate": Decimal("7")},
			{"name": "0 % - EX", "rate": Decimal("0")},
		],
	)
	return _answer(bank_row, document, form)


FILLED_TEMPLATE = "Vorsteuer 19 % - EX"
FILLED_ACCOUNT = "4930 - Bürobedarf - EX"


def _filled_capture(bank_row: BankRow) -> dict:
	"""A waiting document whose form the person has completed: the supplier from the row, account, cost center
	and tax template like the supplier's last invoice, number, date and description typed in."""
	document = _document("f-0102", "receipt-4712.png")
	form = capture.prefill(
		row={"amount": bank_row.unallocated},
		document=document,
		company_currency="EUR",
		suppliers={"named": bank_row.counterparty_name},
		last_invoice={
			"expense_account": FILLED_ACCOUNT,
			"cost_center": "Hauptkostenstelle - EX",
			"taxes_and_charges": FILLED_TEMPLATE,
		},
		templates=[
			{"name": FILLED_TEMPLATE, "rate": Decimal("19")},
			{"name": "Vorsteuer 7 % - EX", "rate": Decimal("7")},
		],
	)
	typed = {"value": "", "origin": "typed"}
	form["fields"]["bill_no"] = {**typed, "value": "0452-118"}
	form["fields"]["bill_date"] = {**typed, "value": bank_row.date.isoformat()}
	form["fields"]["posting_date"] = {**typed, "value": bank_row.date.isoformat()}
	form["lines"][0]["description"] = {**typed, "value": "Büromaterial"}
	return _answer(bank_row, document, form)


RATES_TEMPLATE = "Vorsteuer Inland - EX"
# What the receipt of the third waiting document lists, gross: a book at 7 %, paper and shipping at 19 %.
RATES_LINES = (
	("Fachbuch Steuerrecht kompakt", "64.20", "7 % - EX", "4940 - Zeitschriften, Bücher - EX"),
	("Druckerpapier A4, 5 Pakete", "71.40", "19 % - EX", FILLED_ACCOUNT),
	("Versandkosten", "5.95", "19 % - EX", "4730 - Ausgangsfrachten - EX"),
)


def _rates_capture(bank_row: BankRow) -> dict:
	"""A waiting document on a chart with Item Tax Templates whose form is complete: a line per position of the
	receipt, each with its rate. The supplier is the owner of the row's IBAN, not the party ERPNext suggested."""
	document = _document("f-0103", "rechnung-2027-0815.pdf")
	owners = [
		account.party
		for account in PARTIES
		if account.party_type == "Supplier" and account.iban == bank_row.counterparty_iban
	]
	form = capture.prefill(
		row={"amount": bank_row.unallocated},
		document=document,
		company_currency="EUR",
		suppliers={
			"iban_owners": owners,
			"party": bank_row.party,
			"titles": {supplier: PARTY_NAMES[supplier] for supplier in (*owners, bank_row.party)},
		},
		last_invoice={
			"expense_account": FILLED_ACCOUNT,
			"cost_center": "Hauptkostenstelle - EX",
			"taxes_and_charges": RATES_TEMPLATE,
		},
		templates=[{"name": RATES_TEMPLATE, "rate": Decimal("0"), "item_mode": True}],
		item_templates=[
			{"name": "19 % - EX", "rate": Decimal("19")},
			{"name": "7 % - EX", "rate": Decimal("7")},
			{"name": "0 % - EX", "rate": Decimal("0")},
		],
	)
	typed = {"value": "", "origin": "typed"}
	form["fields"]["bill_no"] = {**typed, "value": "2027-0815"}
	form["fields"]["bill_date"] = {**typed, "value": january(26).isoformat()}
	form["fields"]["posting_date"] = {**typed, "value": january(26).isoformat()}
	first = form["lines"][0]
	form["lines"] = [
		{
			**first,
			"description": {**typed, "value": description},
			"amount": {**typed, "value": amount},
			"account": {**typed, "value": account} if account != FILLED_ACCOUNT else first["account"],
			"item_tax_template": {**typed, "value": rate},
		}
		for description, amount, rate, account in RATES_LINES
	]
	return _answer(bank_row, document, form)


def _rates_preview(bank_row: BankRow) -> dict:
	"""What the server would book for the third form: three lines, input tax at 7 % and at 19 %."""
	nets = (Decimal("60.00"), Decimal("60.00"), Decimal("5.00"))
	taxes = (
		("1571 - Abziehbare Vorsteuer 7 % - EX", "7.00", Decimal("4.20")),
		("1576 - Abziehbare Vorsteuer 19 % - EX", "19.00", Decimal("12.35")),
	)
	net, tax = sum(nets), sum(amount for _, _, amount in taxes)
	total = net + tax
	return {
		"ok": True,
		"kind": "capture_invoice",
		"invoices": [
			{
				"id": "0",
				"supplier": CAPTURED_SUPPLIER,
				"supplier_label": party_names.label(CAPTURED_SUPPLIER, PARTY_NAMES[CAPTURED_SUPPLIER]),
				"bill_no": "2027-0815",
				"posting_date": january(26).isoformat(),
				"due_date": january(26).isoformat(),
				"net_total": str(net),
				"tax_total": str(tax),
				"total": str(total),
				"outstanding": str(total),
				"lines": [
					{"description": description, "account": account, "amount": str(amount)}
					for (description, _, _, account), amount in zip(RATES_LINES, nets, strict=True)
				],
				"taxes": [
					{"account": account, "rate": rate, "amount": str(amount)}
					for account, rate, amount in taxes
				],
			}
		],
		"payment": {
			"lines": [
				{
					"account": "1600 - Verbindlichkeiten - EX",
					"party": CAPTURED_SUPPLIER,
					"debit": str(total),
					"credit": "0",
				},
				{"account": "1200 - Giro - EX", "party": "", "debit": "0", "credit": str(total)},
			],
			"checks": [],
			"notes": [],
		},
		"difference": None,
		"problems": [],
		"capture_digest": "harness",
		"row_version": ROW_VERSION,
	}


def _filled_preview(bank_row: BankRow) -> dict:
	"""What the server would book for the completed form: the invoice with its tax and the payment against it."""
	net, tax = Decimal("20.00"), Decimal("3.80")
	return {
		"ok": True,
		"kind": "capture_invoice",
		"invoices": [
			{
				"id": "0",
				"supplier": bank_row.counterparty_name,
				"bill_no": "0452-118",
				"posting_date": bank_row.date.isoformat(),
				"due_date": bank_row.date.isoformat(),
				"net_total": str(net),
				"tax_total": str(tax),
				"total": str(net + tax),
				"outstanding": str(net + tax),
				"lines": [{"description": "Büromaterial", "account": FILLED_ACCOUNT, "amount": str(net)}],
				"taxes": [
					{"account": "1576 - Abziehbare Vorsteuer 19 % - EX", "rate": "19.00", "amount": str(tax)}
				],
			}
		],
		"payment": {
			"lines": [
				{
					"account": "1600 - Verbindlichkeiten - EX",
					"party": bank_row.counterparty_name,
					"debit": str(net + tax),
					"credit": "0",
				},
				{"account": "1200 - Giro - EX", "party": "", "debit": "0", "credit": str(net + tax)},
			],
			"checks": [],
			"notes": [],
		},
		"difference": None,
		"problems": [],
		"capture_digest": "harness",
		"row_version": ROW_VERSION,
	}


def fixtures() -> dict:
	duplicates = views.possible_duplicates(ROWS)
	documents, data = _documents(), _data()
	rows, details, previews, codes = {}, {}, {}, []
	for bank_row in ROWS:
		ranked, notes = _ranked(bank_row)
		proposal = bank_row.name in PROPOSALS
		duplicate = bank_row.name in duplicates
		detail = views.detail_view(
			bank_row,
			account=_account(bank_row),
			ranked=ranked,
			notes=notes,
			settings=SETTINGS,
			proposal=proposal,
			duplicate=duplicate,
			row_version=ROW_VERSION,
			vouchers=VOUCHERS.get(bank_row.name, ()),
			files=FILES,
			documents=documents,
			data=data,
			lookups=LOOKUPS,
		)
		details[bank_row.name] = detail
		previews[bank_row.name] = _previews(bank_row, detail, duplicate)
		codes.append(detail["group"])
		rows.setdefault(detail["group"], []).append(
			views.row_view(
				bank_row,
				account=_account(bank_row),
				proposal=proposal,
				duplicate=duplicate,
				has_candidates=detail["group"] == views.CANDIDATE_FOUND,
				lookups=LOOKUPS,
			)
		)
	by_name = {bank_row.name: bank_row for bank_row in ROWS}
	return {
		"today": TODAY.isoformat(),
		"context": header.build(
			[{"company": COMPANY}],
			[
				{
					"name": GIRO.name,
					"account_name": "Giro",
					"company": COMPANY,
					"iban": GIRO.iban,
					"bank": "Beispielbank",
				},
				{
					"name": SAVINGS.name,
					"account_name": "Tagesgeld",
					"company": COMPANY,
					"iban": SAVINGS.iban,
					"bank": "Beispielbank",
				},
				{"name": SERVICE.name, "account_name": "PayPal", "company": COMPANY, "iban": "", "bank": ""},
			],
			can_set_up=True,
		),
		"groups": views.groups(codes, with_proposals=True),
		"rows": rows,
		"details": details,
		"previews": previews,
		"proposals": {
			language: {name: _proposal(by_name[name], language) for name in sorted(PROPOSALS)}
			for language in PROPOSAL_TEXTS
		},
		"captures": {
			PENDING: _capture(by_name[PENDING]),
			PENDING_FILLED: _filled_capture(by_name[PENDING_FILLED]),
			PENDING_RATES: _rates_capture(by_name[PENDING_RATES]),
		},
		# A supplier the person chooses in the capture form is named as the server names it.
		"supplier_labels": {
			party: party_names.label(party, name) for kind, party, name, _ in PARTY_LIST if kind == "Supplier"
		},
		"capture_previews": {
			PENDING_FILLED: _filled_preview(by_name[PENDING_FILLED]),
			PENDING_RATES: _rates_preview(by_name[PENDING_RATES]),
		},
		"transit": views.transit_view(
			SETTINGS.transit_account,
			{"EUR": Decimal("500.00")},
			[
				Leg(
					"ACC-JV-2027-00020",
					ROWS[6].name,
					GIRO.name,
					ROWS[6].date,
					"out",
					Decimal("500.00"),
					"EUR",
				)
			],
		),
	}


# ---------------------------------------------------------------------------------------------------------------
# The files the document pane shows, drawn here so that nothing of anybody else is in them


def _pdf(lines: list[tuple[int, int, int, str]]) -> bytes:
	"""A one-page A4 PDF with the lines (x, y, size, text) in a standard font."""
	text = "".join(
		f"BT /F1 {size} Tf {x} {y} Td ({line.replace('(', '[').replace(')', ']')}) Tj ET\n"
		for x, y, size, line in lines
	)
	stream = text.encode("cp1252", "replace")
	objects = [
		b"<< /Type /Catalog /Pages 2 0 R >>",
		b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
		b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R "
		b"/Resources << /Font << /F1 5 0 R >> >> >>",
		b"<< /Length %d >>\nstream\n%s\nendstream" % (len(stream), stream),
		b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
	]
	body = b"%PDF-1.4\n"
	offsets = []
	for number, content in enumerate(objects, start=1):
		offsets.append(len(body))
		body += b"%d 0 obj\n%s\nendobj\n" % (number, content)
	xref = len(body)
	body += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
	body += b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
	body += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)
	return body


def euro(amount: Decimal | str) -> str:
	"""An amount as a German print shows it: 1.190,00."""
	return f"{Decimal(amount):,.2f}".replace(",", " ").replace(".", ",").replace(" ", ".")


FOOT = (60, 120, 9, "Erfundener Beleg des Schaukastens der Abgleich-Werkbank. Kein echtes Dokument.")


def _letter(sender: str, sender_line: str, recipient: list[str], title: str, dated: str) -> list:
	return [
		(60, 780, 18, sender),
		(60, 762, 10, sender_line),
		*((60, 700 - 14 * index, 11, line) for index, line in enumerate(recipient)),
		(60, 620, 16, title),
		(380, 620, 11, dated),
	]


def _positions(lines: list[tuple[str, str, str, str]], top: int = 580) -> list:
	"""The table of positions: description, quantity, unit price and amount in columns."""
	table = [
		(60, top, 10, "Pos."),
		(90, top, 10, "Bezeichnung"),
		(330, top, 10, "Menge"),
		(380, top, 10, "Einzelpreis"),
	]
	table += [(450, top, 10, "USt."), (490, top, 10, "Betrag")]
	for index, (text, quantity, price, rate) in enumerate(lines, start=1):
		y = top - 18 * index
		amount = Decimal(quantity) * Decimal(price)
		table += [
			(60, y, 10, str(index)),
			(90, y, 10, text),
			(330, y, 10, quantity),
			(380, y, 10, euro(price)),
		]
		table += [(450, y, 10, f"{rate} %"), (490, y, 10, euro(amount))]
	return table


def invoice_pdf() -> bytes:
	"""Invoice 4711 of the stationer, the print of the e-invoice in its data: two rates."""
	lines = _letter(
		"Musterdruck Papier- und Bürobedarf e. K.",
		"Beispielweg 12, 12345 Beispielstadt, info@example.com",
		[COMPANY, "Probestraße 3", "12345 Beispielstadt"],
		"Rechnung 4711",
		"Rechnungsdatum 03.01.2027",
	)
	lines += _positions(
		[
			(line["item"], line["quantity"], line["unit_price"], line["vat_rate"])
			for line in INVOICE_4711_LINES
		]
	)
	lines += [
		(380, 480, 11, "Netto 19 %          393,00"),
		(380, 466, 11, "Umsatzsteuer 19 %   74,67"),
		(380, 452, 11, "Netto 7 %            119,00"),
		(380, 438, 11, "Umsatzsteuer 7 %      8,33"),
		(380, 416, 13, "Rechnungsbetrag  595,00 EUR"),
		(60, 380, 10, "Zahlbar bis 17.01.2027 ohne Abzug."),
		(60, 364, 10, f"IBAN {iban(202)}   Beispielbank"),
		FOOT,
	]
	return _pdf(lines)


def office_pdf() -> bytes:
	"""Invoice 2027-0815 of the office supplier, waiting to be captured: gross amounts at 7 % and 19 %."""
	lines = _letter(
		"Kontorhaus Probe Bürobedarf GmbH",
		"Musterallee 5, 12345 Beispielstadt, service@example.com",
		[COMPANY, "Kundennr. 30417", "Probestraße 3", "12345 Beispielstadt"],
		"Rechnung 2027-0815",
		"Datum 26.01.2027",
	)
	lines += _positions(
		[
			("Fachbuch Steuerrecht kompakt", "1", "64.20", "7"),
			("Druckerpapier A4, 500 Blatt", "5", "14.28", "19"),
			("Versandkosten", "1", "5.95", "19"),
		]
	)
	lines += [
		(330, 490, 10, "Preise inklusive Umsatzsteuer"),
		(380, 466, 11, "enthaltene USt. 7 %        4,20"),
		(380, 452, 11, "enthaltene USt. 19 %     12,35"),
		(380, 430, 13, "Gesamtbetrag   141,55 EUR"),
		(60, 390, 10, "Bezahlt per Überweisung am 29.01.2027."),
		FOOT,
	]
	return _pdf(lines)


def sales_print_pdf(invoice: OpenInvoice) -> bytes:
	"""The print of one of the company's own sales invoices: one position at 19 %."""
	net = (invoice.outstanding / Decimal("1.19")).quantize(Decimal("0.01"))
	lines = _letter(
		COMPANY,
		"Probestraße 3, 12345 Beispielstadt, buchhaltung@example.com",
		[invoice.party_name[:60], "Musterstraße 1", "12345 Beispielstadt"],
		f"Rechnung {invoice.name}",
		f"Rechnungsdatum {invoice.posting_date:%d.%m.%Y}",
	)
	lines += _positions([("Leistungen laut Auftrag", "1", str(net), "19")])
	lines += [
		(380, 520, 11, f"Netto              {euro(net)}"),
		(380, 506, 11, f"Umsatzsteuer 19 %  {euro(invoice.outstanding - net)}"),
		(380, 484, 13, f"Rechnungsbetrag  {euro(invoice.outstanding)} EUR"),
		(60, 440, 10, _payment_terms(invoice)),
		(60, 424, 10, f"IBAN {iban(1)}   Beispielbank"),
		FOOT,
	]
	return _pdf(lines)


def _payment_terms(invoice: OpenInvoice) -> str:
	"""The line of the print that says until when to pay, with the early payment discount where there is one."""
	terms = invoice.details.terms if invoice.details else ()
	offered = [term for term in terms if term.discount and term.discount_date]
	if not offered:
		return f"Zahlbar bis {invoice.due_date:%d.%m.%Y} ohne Abzug."
	(term,) = offered
	return (
		f"Zahlbar bis {term.discount_date:%d.%m.%Y} mit {term.discount:f} % Skonto, "
		f"bis {invoice.due_date:%d.%m.%Y} ohne Abzug."
	)


def _chunk(kind: bytes, content: bytes) -> bytes:
	return struct.pack(">I", len(content)) + kind + content + struct.pack(">I", zlib.crc32(kind + content))


def receipt_png(width: int = 480, height: int = 720) -> bytes:
	"""A till receipt as a grey-scale image: bars where its lines of text would be."""
	paper, ink, pale = 250, 60, 190
	rows = [[paper] * width for _ in range(height)]

	def bar(top: int, left: int, right: int, thickness: int = 9, shade: int = ink) -> None:
		for y in range(top, top + thickness):
			rows[y][left:right] = [shade] * (right - left)

	bar(40, 140, 340, 22)
	bar(74, 170, 310, 8, pale)
	for index in range(11):
		top = 130 + index * 34
		bar(top, 40, 150 + (index * 53) % 160)
		bar(top, 360, 440)
	bar(520, 40, 440, 2, pale)
	bar(540, 40, 150, 14)
	bar(540, 330, 440, 14)
	for index in range(3):
		bar(600 + index * 26, 110, 370, 7, pale)
	raw = b"".join(b"\x00" + bytes(line) for line in rows)
	header_chunk = struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0)
	return (
		b"\x89PNG\r\n\x1a\n"
		+ _chunk(b"IHDR", header_chunk)
		+ _chunk(b"IDAT", zlib.compress(raw, 9))
		+ _chunk(b"IEND", b"")
	)


def brand_svg(letters: str, background: str, shape: str) -> bytes:
	"""A placeholder for the image of a party: a coloured tile with a shape and letters, no real logo."""
	shapes = {
		"wave": '<path d="M8 42c8-10 16-10 24 0s16 10 24 0" fill="none" stroke="#fff" stroke-width="5"/>',
		"bolt": '<path d="M36 6 16 36h14l-4 22 22-32H34z" fill="#fff"/>',
		"box": '<path d="M12 22 32 12l20 10v22L32 54 12 44z" fill="none" stroke="#fff" stroke-width="4"/>',
	}
	return (
		f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">'
		f'<rect width="64" height="64" fill="{background}"/>{shapes[shape]}'
		f'<text x="32" y="26" font-family="sans-serif" font-size="14" font-weight="700" fill="#fff" '
		f'text-anchor="middle" opacity="{0 if shape == "bolt" else 1}">{letters}</text></svg>'
	).encode()


FILE_CONTENTS = {
	"invoice-4711.pdf": invoice_pdf,
	"rechnung-2027-0815.pdf": office_pdf,
	"receipt-4712.png": receipt_png,
	"brand-nordhafen.svg": lambda: brand_svg("BN", "#1f6f8b", "wave"),
	"brand-energie.svg": lambda: brand_svg("BE", "#c9731a", "bolt"),
	"brand-logistik.svg": lambda: brand_svg("PL", "#4a5d23", "box"),
}


def write(folder: Path) -> None:
	(folder / "files").mkdir(parents=True, exist_ok=True)
	sizes = {}
	for name, build in FILE_CONTENTS.items():
		content = build()
		(folder / "files" / name).write_bytes(content)
		sizes[f"/files/{name}"] = len(content)
	(folder / "files" / "print").mkdir(exist_ok=True)
	for invoice in INVOICES:
		if invoice.doctype == "Sales Invoice":
			(folder / "files" / "print" / f"{invoice.name}.pdf").write_bytes(sales_print_pdf(invoice))
	answers = fixtures()
	for detail in answers["details"].values():
		for owner in (*detail["candidates"], *detail["vouchers"]):
			for attachment in owner["attachments"]:
				attachment["size"] = sizes.get(attachment["url"], attachment["size"])
	(folder / "fixtures.json").write_text(
		json.dumps(answers, indent="\t", ensure_ascii=False, default=str), encoding="utf-8"
	)


if __name__ == "__main__":
	write(Path(sys.argv[1]))
