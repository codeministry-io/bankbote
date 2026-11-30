"""Invented test data of the reconciliation: IBANs with a valid check digit and the bank code 12345678, names of
parties that do not exist."""

from datetime import date

from bankbote.reconciliation.facts import (
	UNKNOWN,
	BankRow,
	OpenInvoice,
	OwnBankAccount,
	PartyBankAccount,
	PostedVoucher,
)

GIRO_IBAN = "DE17123456780000000001"
SAVINGS_IBAN = "DE87123456780000000002"
CUSTOMER_IBAN = "DE60123456780000000003"
SUPPLIER_IBAN = "DE33123456780000000004"
SERVICE_IBAN = "DE06123456780000000005"
OTHER_IBAN = "DE76123456780000000006"

GIRO = OwnBankAccount(name="Giro - Example", gl_account="1220 - Giro - EX", iban=GIRO_IBAN, account_number="")
SAVINGS = OwnBankAccount(
	name="Savings - Example", gl_account="1230 - Savings - EX", iban=SAVINGS_IBAN, account_number=""
)
SERVICE = OwnBankAccount(
	name="PayPal - Example",
	gl_account="1240 - PayPal - EX",
	iban="",
	account_number="PAYPAL:AB2CDEFGH3JMN:EUR",
)
ACCOUNTS = (GIRO, SAVINGS, SERVICE)

CUSTOMER_ACCOUNT = PartyBankAccount(
	party_type="Customer", party="10001", party_name="Example Customer", iban=CUSTOMER_IBAN
)
SUPPLIER_ACCOUNT = PartyBankAccount(
	party_type="Supplier", party="70002", party_name="Example Supplier", iban=SUPPLIER_IBAN
)
PARTIES = (CUSTOMER_ACCOUNT, SUPPLIER_ACCOUNT)


def row(**values) -> BankRow:
	"""A deposit of 1,190.00 on the giro account, with whatever the test changes."""
	defaults = {
		"name": "ACC-BTN-2027-00001",
		"bank_account": GIRO.name,
		"date": date(2027, 1, 14),
		"deposit": 1190.0,
		"withdrawal": 0.0,
		"unallocated": 1190.0,
		"currency": "EUR",
		"description": "Invoice RE-2027-0003 thank you",
		"reference_number": "",
		"counterparty_name": "Example Customer",
		"counterparty_iban": CUSTOMER_IBAN,
		"transaction_id": "b1-r-0001",
		"transaction_type": "",
		"party_type": "",
		"party": "",
	}
	defaults.update(values)
	return BankRow(**defaults)


def unknown_row(**values) -> BankRow:
	"""A row of a site whose optional fields were never delivered."""
	defaults = {
		"name": "ACC-BTN-2027-00002",
		"bank_account": GIRO.name,
		"date": date(2027, 1, 15),
		"deposit": 0.0,
		"withdrawal": 7.5,
		"unallocated": 7.5,
		"currency": "EUR",
	}
	defaults.update(values)
	return BankRow(**defaults)


def sales_invoice(**values) -> OpenInvoice:
	defaults = {
		"doctype": "Sales Invoice",
		"name": "RE-2027-0003",
		"party_type": "Customer",
		"party": "10001",
		"party_name": "Example Customer",
		"party_account": "1400 - Debtors - EX",
		"posting_date": date(2027, 1, 2),
		"due_date": date(2027, 1, 16),
		"currency": "EUR",
		"outstanding": 1190.0,
		"bill_no": UNKNOWN,
	}
	defaults.update(values)
	return OpenInvoice(**defaults)


def purchase_invoice(**values) -> OpenInvoice:
	defaults = {
		"doctype": "Purchase Invoice",
		"name": "ACC-PINV-2027-00011",
		"party_type": "Supplier",
		"party": "70002",
		"party_name": "Example Supplier",
		"party_account": "1600 - Creditors - EX",
		"posting_date": date(2027, 1, 5),
		"due_date": date(2027, 1, 19),
		"currency": "EUR",
		"outstanding": 595.0,
		"bill_no": "4711",
	}
	defaults.update(values)
	return OpenInvoice(**defaults)


def payment(**values) -> PostedVoucher:
	defaults = {
		"doctype": "Payment Entry",
		"name": "ACC-PAY-2027-00005",
		"posting_date": date(2027, 1, 13),
		"direction": "in",
		"amount": 1190.0,
		"currency": "EUR",
		"reference_no": "",
		"party_type": "Customer",
		"party": "10001",
		"party_name": "Example Customer",
	}
	defaults.update(values)
	return PostedVoucher(**defaults)
