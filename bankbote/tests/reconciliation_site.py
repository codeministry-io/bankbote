"""A company of the reconciliation in a site, for the Frappe tests of reading and posting.

An invented company with ERPNext's standard chart of accounts, fiscal years around today, a giro, a savings and a
payment-service account, a customer and a supplier with bank accounts, a transit, a fee and a rent account and
enabled Reconciliation Settings. A fresh site has none of the master data an invoice needs (groups, territory,
party types, unit, price lists), so it is made here too. Everything is committed and looked up before it is made,
so a second run finds it; the rows, invoices and vouchers of a test are made inside the test and rolled back."""

import json
import os
import unittest
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

import erpnext
import frappe
from frappe.utils import getdate

from bankbote.tests import helpers
from bankbote.tests import reconciliation_data as data
from bankbote.tests import tax_regime_rows as regime

COMPANY = "Bankbote Abgleich GmbH"
ABBR = "BBA"
CURRENCY = "EUR"
SERVICE_NUMBER = "PAYPAL:AB2CDEFGH3JMN:EUR"
ITEM = "BANKBOTE-SERVICE"
CUSTOMER = "Bankbote Testkunde"
SUPPLIER = "Bankbote Testlieferant"
OTHER_CUSTOMER = "Bankbote Zweitkunde"
DISABLED_SUPPLIER = "Bankbote Altlieferant"
OTHER_IBAN = data.OTHER_IBAN

ACCOUNTANT = "bankbote-accountant@example.com"
ACCOUNTANT_HERE_ONLY = "bankbote-accountant-abgleich@example.com"


@dataclass(frozen=True)
class Site:
	giro: str
	savings: str
	service: str
	giro_ledger: str
	savings_ledger: str
	service_ledger: str
	transit: str
	fee: str
	rent: str
	tax: str
	tax_payments: str
	receivable: str
	payable: str
	cost_center: str


def _ensure(doctype: str, docname: str, **values) -> str:
	if not frappe.db.exists(doctype, docname):
		frappe.get_doc({"doctype": doctype, **values}).insert(ignore_permissions=True)
	return docname


def _masters():
	"""What the setup wizard would have made and an invoice needs."""
	_ensure("Party Type", "Customer", party_type="Customer", account_type="Receivable")
	_ensure("Party Type", "Supplier", party_type="Supplier", account_type="Payable")
	_ensure("Customer Group", "All Customer Groups", customer_group_name="All Customer Groups", is_group=1)
	_ensure(
		"Customer Group",
		"Bankbote Customers",
		customer_group_name="Bankbote Customers",
		parent_customer_group="All Customer Groups",
	)
	_ensure("Supplier Group", "All Supplier Groups", supplier_group_name="All Supplier Groups", is_group=1)
	_ensure(
		"Supplier Group",
		"Bankbote Suppliers",
		supplier_group_name="Bankbote Suppliers",
		parent_supplier_group="All Supplier Groups",
	)
	_ensure("Territory", "All Territories", territory_name="All Territories", is_group=1)
	_ensure(
		"Territory",
		"Bankbote Territory",
		territory_name="Bankbote Territory",
		parent_territory="All Territories",
	)
	_ensure("Item Group", "All Item Groups", item_group_name="All Item Groups", is_group=1)
	_ensure(
		"Item Group", "Bankbote Items", item_group_name="Bankbote Items", parent_item_group="All Item Groups"
	)
	_ensure("UOM", "Nos", uom_name="Nos")
	_ensure("Warehouse Type", "Transit", name="Transit")
	_ensure(
		"Price List", "Bankbote Selling", price_list_name="Bankbote Selling", currency=CURRENCY, selling=1
	)
	_ensure("Price List", "Bankbote Buying", price_list_name="Bankbote Buying", currency=CURRENCY, buying=1)
	year = getdate().year
	for number in (year - 1, year, year + 1):
		_ensure(
			"Fiscal Year",
			str(number),
			year=str(number),
			year_start_date=f"{number}-01-01",
			year_end_date=f"{number}-12-31",
		)


def _company():
	if not frappe.db.exists("Company", COMPANY):
		frappe.get_doc(
			{
				"doctype": "Company",
				"company_name": COMPANY,
				"abbr": ABBR,
				"default_currency": CURRENCY,
				"country": "Germany",
				"chart_of_accounts": "Standard",
			}
		).insert(ignore_permissions=True)


def _account(name: str, parent: str, root_type: str, account_type: str = "") -> str:
	docname = f"{name} - {ABBR}"
	if not frappe.db.exists("Account", docname):
		frappe.get_doc(
			{
				"doctype": "Account",
				"company": COMPANY,
				"account_name": name,
				"parent_account": f"{parent} - {ABBR}",
				"root_type": root_type,
				"account_type": account_type,
				"account_currency": CURRENCY,
			}
		).insert(ignore_permissions=True)
	return docname


def _bank_account(name: str, ledger: str, iban: str = "", number: str = "") -> str:
	_ensure("Bank", helpers.BANK, bank_name=helpers.BANK)
	docname = f"{name} - {helpers.BANK}"
	if not frappe.db.exists("Bank Account", docname):
		frappe.get_doc(
			{
				"doctype": "Bank Account",
				"account_name": name,
				"bank": helpers.BANK,
				"iban": iban,
				"bank_account_no": number,
				"is_company_account": 1,
				"company": COMPANY,
				"account": ledger,
			}
		).insert(ignore_permissions=True)
	return docname


def _party(doctype: str, name: str, iban: str, disabled: int = 0) -> str:
	if not frappe.db.exists(doctype, name):
		values = {"doctype": doctype, "disabled": disabled}
		if doctype == "Customer":
			values |= {
				"customer_name": name,
				"customer_group": "Bankbote Customers",
				"territory": "Bankbote Territory",
			}
		else:
			values |= {"supplier_name": name, "supplier_group": "Bankbote Suppliers"}
		frappe.get_doc(values).insert(ignore_permissions=True)
	account = f"{name} - {helpers.BANK}"
	if not frappe.db.exists("Bank Account", account):
		frappe.get_doc(
			{
				"doctype": "Bank Account",
				"account_name": name,
				"bank": helpers.BANK,
				"iban": iban,
				"party_type": doctype,
				"party": name,
			}
		).insert(ignore_permissions=True)
	return name


def make_site() -> Site:
	helpers.make_data()
	_masters()
	_company()
	site = Site(
		giro=_bank_account(
			"Abgleich Giro", _account("Giro", "Bank Accounts", "Asset", "Bank"), data.GIRO_IBAN
		),
		savings=_bank_account(
			"Abgleich Tagesgeld", _account("Tagesgeld", "Bank Accounts", "Asset", "Bank"), data.SAVINGS_IBAN
		),
		service=_bank_account(
			"Abgleich PayPal", _account("PayPal", "Bank Accounts", "Asset", "Bank"), number=SERVICE_NUMBER
		),
		giro_ledger=f"Giro - {ABBR}",
		savings_ledger=f"Tagesgeld - {ABBR}",
		service_ledger=f"PayPal - {ABBR}",
		transit=_account("Geldtransit", "Current Assets", "Asset"),
		fee=_account("Bankgebühren", "Indirect Expenses", "Expense"),
		rent=_account("Miete", "Indirect Expenses", "Expense"),
		tax=_account("Umsatzsteuer Test", "Duties and Taxes", "Liability", "Tax"),
		tax_payments=_account("Umsatzsteuer-Vorauszahlungen Test", "Duties and Taxes", "Liability", "Tax"),
		receivable=frappe.db.get_value("Company", COMPANY, "default_receivable_account"),
		payable=frappe.db.get_value("Company", COMPANY, "default_payable_account"),
		cost_center=frappe.db.get_value("Company", COMPANY, "cost_center"),
	)
	_ensure(
		"Item",
		ITEM,
		item_code=ITEM,
		item_name="Bankbote service",
		item_group="Bankbote Items",
		stock_uom="Nos",
		is_stock_item=0,
	)
	_party("Customer", CUSTOMER, data.CUSTOMER_IBAN)
	_party("Customer", OTHER_CUSTOMER, "DE49123456780000000007")
	_party("Supplier", SUPPLIER, data.SUPPLIER_IBAN)
	_party("Supplier", DISABLED_SUPPLIER, "DE22123456780000000008", disabled=1)
	if not frappe.db.exists("Reconciliation Settings", COMPANY):
		frappe.get_doc(
			{
				"doctype": "Reconciliation Settings",
				"company": COMPANY,
				"transit_account": site.transit,
				"fee_account": site.fee,
			}
		).insert(ignore_permissions=True)
	helpers.make_settings(helpers.SOUTH)
	helpers.make_user(ACCOUNTANT, ["Accounts User"])
	helpers.make_user(ACCOUNTANT_HERE_ONLY, ["Accounts User"], company=COMPANY)
	frappe.db.commit()  # nosemgrep: frappe-manual-commit -- the requests of the tests run in their own connection
	return site


def tax_template_account(site: Site) -> str:
	"""The tax account of the site, named by a sales tax template, as the tax account of invoices is."""
	name = f"Umsatzsteuer Test - {ABBR}"
	if not frappe.db.exists("Sales Taxes and Charges Template", name):
		frappe.get_doc(
			{
				"doctype": "Sales Taxes and Charges Template",
				"title": "Umsatzsteuer Test",
				"company": COMPANY,
				"taxes": [
					{
						"charge_type": "On Net Total",
						"account_head": site.tax,
						"description": "Umsatzsteuer Test",
						"rate": 19,
					}
				],
			}
		).insert(ignore_permissions=True)
	return site.tax


# ---------------------------------------------------------------------------------------------------------------
# Cash accounting: the accounts of output tax not yet due and due, and the switch with and without their pairs.

SETTINGS = "Reconciliation Settings"
ACCOUNTS_SETTINGS = "Accounts Settings"
VAT_TRANSFER_ACCOUNT = "Reconciliation VAT Transfer Account"
ITEM_NOT_DUE_19 = "BANKBOTE-SERVICE-NOT-DUE-19"
ITEM_NOT_DUE_7 = "BANKBOTE-SERVICE-NOT-DUE-7"


@dataclass(frozen=True)
class VatTransferAccounts:
	"""Accounts of output tax not yet due and due of the company at 19 % and 7 % with their tax rates, once with the
	numbers of SKR 03 and once with those of SKR 04, and the sales tax templates and items that book an invoice's
	tax on the accounts not yet due. The due accounts of SKR 03 are the output tax accounts the tests of the early
	payment discount book on."""

	not_due_19: str
	due_19: str
	not_due_7: str
	due_7: str
	skr04_not_due_19: str
	skr04_due_19: str
	skr04_not_due_7: str
	skr04_due_7: str
	template_19: str
	template_7: str
	template_19_and_7: str
	skr04_template_19: str

	def pairs(self, chart: str = "SKR03") -> list[tuple[str, str]]:
		"""The pairs a person enters for the chart: not yet due to due, 19 % first."""
		if chart == "SKR04":
			return [(self.skr04_not_due_19, self.skr04_due_19), (self.skr04_not_due_7, self.skr04_due_7)]
		return [(self.not_due_19, self.due_19), (self.not_due_7, self.due_7)]

	def due_for(self, account: str) -> str:
		"""A due account at the rate of the account, other than the account itself."""
		rate = frappe.db.get_value("Account", account, "tax_rate")
		return next(
			due
			for due in (self.due_19, self.skr04_due_19, self.due_7, self.skr04_due_7)
			if due != account and frappe.db.get_value("Account", due, "tax_rate") == rate
		)


def numbered_account(
	number: str, name: str, parent: str, root_type: str, account_type: str, rate: float
) -> str:
	"""An account of the company with a number of the chart and a tax rate, named as ERPNext names it."""
	docname = f"{number} - {name} - {ABBR}"
	if not frappe.db.exists("Account", docname):
		frappe.get_doc(
			{
				"doctype": "Account",
				"company": COMPANY,
				"account_number": number,
				"account_name": name,
				"parent_account": f"{parent} - {ABBR}",
				"root_type": root_type,
				"account_type": account_type,
				"tax_rate": rate,
				"account_currency": CURRENCY,
			}
		).insert(ignore_permissions=True)
	return docname


def _output_tax(number: str, name: str, rate: float) -> str:
	return numbered_account(number, name, "Duties and Taxes", "Liability", "Tax", rate)


def _sales_template(title: str, rows: list[tuple[str, float]]) -> str:
	name = f"{title} - {ABBR}"
	if not frappe.db.exists("Sales Taxes and Charges Template", name):
		frappe.get_doc(
			{
				"doctype": "Sales Taxes and Charges Template",
				"title": title,
				"company": COMPANY,
				"taxes": [
					{
						"charge_type": "On Net Total",
						"account_head": account,
						"description": f"Umsatzsteuer {rate:g} %",
						"rate": rate,
					}
					for account, rate in rows
				],
			}
		).insert(ignore_permissions=True)
	return name


def _item_with_tax(item: str, title: str, taxes: list[tuple[str, float]]):
	template = f"{title} - {ABBR}"
	if not frappe.db.exists("Item Tax Template", template):
		frappe.get_doc(
			{
				"doctype": "Item Tax Template",
				"title": title,
				"company": COMPANY,
				"taxes": [{"tax_type": account, "tax_rate": rate} for account, rate in taxes],
			}
		).insert(ignore_permissions=True)
	_ensure(
		"Item",
		item,
		item_code=item,
		item_name=item,
		item_group="Bankbote Items",
		stock_uom="Nos",
		is_stock_item=0,
		taxes=[{"item_tax_template": template}],
	)


def make_vat_transfer_accounts() -> VatTransferAccounts:
	"""The accounts of the pairs of SKR 03 (1766 to 1776, 1761 to 1771) and SKR 04 (3816 to 3806, 3811 to 3801), a
	sales tax template per rate and chart on the accounts not yet due, one with both rates of SKR 03, and an item
	taxed at 19 % and one at 7 % on those of SKR 03, so an invoice with both rates taxes each line at its own; made
	once and committed."""
	not_due_19 = _output_tax("1766", "Umsatzsteuer nicht fällig 19 %", 19)
	not_due_7 = _output_tax("1761", "Umsatzsteuer nicht fällig 7 %", 7)
	skr04_not_due_19 = _output_tax("3816", "Umsatzsteuer nicht fällig 19 % SKR 04", 19)
	skr04_not_due_7 = _output_tax("3811", "Umsatzsteuer nicht fällig 7 % SKR 04", 7)
	accounts = VatTransferAccounts(
		not_due_19=not_due_19,
		due_19=_output_tax("1776", "Umsatzsteuer 19 %", 19),
		not_due_7=not_due_7,
		due_7=_output_tax("1771", "Umsatzsteuer 7 %", 7),
		skr04_not_due_19=skr04_not_due_19,
		skr04_due_19=_output_tax("3806", "Umsatzsteuer 19 % SKR 04", 19),
		skr04_not_due_7=skr04_not_due_7,
		skr04_due_7=_output_tax("3801", "Umsatzsteuer 7 % SKR 04", 7),
		template_19=_sales_template("Nicht fällig 19 %", [(not_due_19, 19)]),
		template_7=_sales_template("Nicht fällig 7 %", [(not_due_7, 7)]),
		template_19_and_7=_sales_template("Nicht fällig 19 % und 7 %", [(not_due_19, 19), (not_due_7, 7)]),
		skr04_template_19=_sales_template("Nicht fällig 19 % SKR 04", [(skr04_not_due_19, 19)]),
	)
	# Only the accounts of SKR 03: ERPNext adds a tax row for every account of an item's template an invoice lacks.
	_item_with_tax(ITEM_NOT_DUE_19, "Nicht fällig 19", [(not_due_19, 19), (not_due_7, 0)])
	_item_with_tax(ITEM_NOT_DUE_7, "Nicht fällig 7", [(not_due_19, 0), (not_due_7, 7)])
	frappe.db.commit()  # nosemgrep: frappe-manual-commit -- the requests of the tests run in their own connection
	return accounts


def taxes_of(template: str) -> dict:
	"""The template and its rows as an invoice made in a test takes them: ERPNext fills the rows of a template only
	in the form, not when a document is inserted."""
	rows = frappe.get_all(
		"Sales Taxes and Charges",
		filters={"parenttype": "Sales Taxes and Charges Template", "parent": template},
		fields=["charge_type", "account_head", "description", "rate"],
		order_by="idx asc",
	)
	return {"taxes_and_charges": template, "taxes": [dict(row) for row in rows]}


def set_cash_accounting(pairs: list[tuple[str, str]], company: str = COMPANY):
	"""Cash accounting: the tax regime of the company is received consideration, and its settings get the pairs as a
	person saves them, through the document and its checks; ticks Merge similar Account Heads in the Accounts Settings,
	which a payment with its transfer needs. Rolled back with the test."""
	frappe.db.set_single_value(ACCOUNTS_SETTINGS, "merge_similar_account_heads", 1)
	set_received_consideration(company)
	settings = frappe.get_doc(SETTINGS, company)
	settings.set(
		"vat_transfer_accounts",
		[{"not_due_account": not_due, "due_account": due} for not_due, due in pairs],
	)
	settings.save(ignore_permissions=True)


class WithCashAccounting:
	"""Mixed in before a test class of a function the workbench keeps unchanged for a company taxed on payments
	received, it runs every test of the class again for the company with cash accounting and its VAT transfer
	accounts."""

	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.vat_transfer_accounts = make_vat_transfer_accounts()

	def setUp(self):
		super().setUp()
		set_cash_accounting(self.vat_transfer_accounts.pairs())

	def tearDown(self):
		super().tearDown()
		# A test that changes the schema (a Property Setter on a column, say) commits implicitly in MariaDB, and
		# with it the cash accounting of setUp: the classes after it must find the company as before.
		if regime.recorded(COMPANY):
			unset_cash_accounting()


def unset_cash_accounting(company: str = COMPANY):
	"""No tax regime and no pair, similar account heads not merged, committed: the settings of the test company
	and the site as the site set them up."""
	frappe.db.delete(VAT_TRANSFER_ACCOUNT, {"parenttype": SETTINGS, "parent": company})
	regime.clear_regime(company)
	frappe.db.set_single_value(ACCOUNTS_SETTINGS, "merge_similar_account_heads", 0)
	frappe.db.commit()  # nosemgrep: frappe-manual-commit -- undoes what an implicit commit of a test left


def set_cash_accounting_without_pairs(company: str = COMPANY):
	"""Received consideration without any pair, as a company stands whose settings were saved before its tax regime
	was recorded; rolled back with the test."""
	frappe.db.delete(VAT_TRANSFER_ACCOUNT, {"parenttype": SETTINGS, "parent": company})
	set_received_consideration(company)


def set_received_consideration(company: str = COMPANY):
	"""The company is taxed on payments received on every day of the tests; its settings stay as they are."""
	regime.record_always(company, regime.RECEIVED)


def set_agreed_consideration(company: str = COMPANY):
	"""The company is taxed on agreed consideration on every day of the tests; its settings, with pairs or without,
	stay as they are."""
	regime.record_always(company, regime.AGREED)


def set_cash_accounting_on(account: str, accounts: VatTransferAccounts, company: str = COMPANY):
	"""Sets cash accounting with one pair whose account not yet due is the given one, such as the output tax account
	invoices of the tests are taxed on, and whose due account is another one at its rate."""
	set_cash_accounting([(account, accounts.due_for(account))], company)


def day(days_ago: int) -> date:
	return getdate() - timedelta(days=days_ago)


def bank_row(
	bank_account: str,
	amount: float,
	*,
	days_ago: int = 3,
	description: str = "",
	iban: str = "",
	name: str = "",
	transaction_id: str = "",
	reference: str = "",
	transaction_type: str = "",
	company: str = COMPANY,
	docname: str = "",
	**fields,
) -> str:
	"""A submitted Bank Transaction: a positive amount is a deposit, a negative one a withdrawal. With a docname it
	gets that name instead of one of the naming series, for previews that must not change from run to run."""
	row = frappe.get_doc(
		{
			"doctype": "Bank Transaction",
			"date": day(days_ago),
			"bank_account": bank_account,
			"company": company,
			"deposit": amount if amount > 0 else 0,
			"withdrawal": -amount if amount < 0 else 0,
			"currency": CURRENCY,
			"description": description,
			"reference_number": reference,
			"bank_party_name": name,
			"bank_party_iban": iban,
			"transaction_id": transaction_id,
			"transaction_type": transaction_type,
			**fields,
		}
	)
	row.insert(ignore_permissions=True, set_name=docname or None)
	row.submit()
	return row.name


def _invoice(doctype: str, amount: float, days_ago: int, due_in: int, docname: str = "", **values) -> str:
	party = {"Sales Invoice": {"customer": CUSTOMER}, "Purchase Invoice": {"supplier": SUPPLIER}}[doctype]
	price_list = {"Sales Invoice": "selling_price_list", "Purchase Invoice": "buying_price_list"}[doctype]
	invoice = frappe.get_doc(
		{
			"doctype": doctype,
			"company": COMPANY,
			**party,
			"posting_date": day(days_ago),
			"set_posting_time": 1,
			"due_date": day(days_ago - due_in),
			"currency": CURRENCY,
			price_list: "Bankbote Selling" if doctype == "Sales Invoice" else "Bankbote Buying",
			"items": [{"item_code": ITEM, "qty": 1, "rate": abs(amount)}],
			**values,
		}
	)
	if amount < 0:
		invoice.is_return = 1
		invoice.items[0].qty = -1
	invoice.insert(ignore_permissions=True, set_name=docname or None)
	invoice.submit()
	return invoice.name


def sales_invoice(amount: float, *, days_ago: int = 20, due_in: int = 30, **values) -> str:
	return _invoice("Sales Invoice", amount, days_ago, due_in, **values)


def purchase_invoice(
	amount: float, *, bill_no: str = "", days_ago: int = 20, due_in: int = 30, **values
) -> str:
	return _invoice("Purchase Invoice", amount, days_ago, due_in, bill_no=bill_no, **values)


def payment(
	site: Site,
	amount: float,
	*,
	payment_type: str = "Receive",
	ledger: str = "",
	reference_no: str = "REF-1",
	days_ago: int = 3,
	submit: bool = True,
	docname: str = "",
) -> str:
	"""A Payment Entry of the customer (Receive) or to the supplier (Pay) on a bank ledger account, without
	references: an advance."""
	ledger = ledger or site.giro_ledger
	receive = payment_type == "Receive"
	entry = frappe.get_doc(
		{
			"doctype": "Payment Entry",
			"payment_type": payment_type,
			"company": COMPANY,
			"posting_date": day(days_ago),
			"party_type": "Customer" if receive else "Supplier",
			"party": CUSTOMER if receive else SUPPLIER,
			"paid_from": site.receivable if receive else ledger,
			"paid_to": ledger if receive else site.payable,
			"paid_amount": amount,
			"received_amount": amount,
			"source_exchange_rate": 1,
			"target_exchange_rate": 1,
			"reference_no": reference_no,
			"reference_date": day(days_ago),
		}
	)
	entry.insert(ignore_permissions=True, set_name=docname or None)
	if submit:
		entry.submit()
	return entry.name


def journal(
	site: Site,
	lines: list[tuple[str, float, float]],
	*,
	cheque_no: str = "REF-1",
	days_ago: int = 3,
	submit: bool = True,
) -> str:
	"""A Journal Entry of the type Bank Entry with (account, debit, credit) lines."""
	entry = frappe.get_doc(
		{
			"doctype": "Journal Entry",
			"voucher_type": "Bank Entry",
			"company": COMPANY,
			"posting_date": day(days_ago),
			"cheque_no": cheque_no,
			"cheque_date": day(days_ago),
			"accounts": [
				{
					"account": account,
					"debit_in_account_currency": debit,
					"credit_in_account_currency": credit,
					"cost_center": site.cost_center,
				}
				for account, debit, credit in lines
			],
		}
	)
	entry.insert(ignore_permissions=True)
	if submit:
		entry.submit()
	return entry.name


# ---------------------------------------------------------------------------------------------------------------
# Golden previews: what the workbench showed and cost on upstream before a change, compared after it.

GOLDEN = Path(__file__).with_name("reconciliation_golden_previews.json")
GOLDEN_COMMIT = "7b57d632e566c2846d296e249ba86323479697ae"
GOLDEN_DAY = "2026-11-16"
GOLDEN_TIME = f"{GOLDEN_DAY} 10:00:00"
RECORD_GOLDEN = "BANKBOTE_RECORD_GOLDEN"
GOLDEN_REQUIRED = "BANKBOTE_GOLDEN_REQUIRED"


def recording_golden() -> bool:
	return os.environ.get(RECORD_GOLDEN) == "1"


def site_versions() -> dict:
	return {"frappe": frappe.__version__, "erpnext": erpnext.__version__}


def golden_required() -> bool:
	return os.environ.get(GOLDEN_REQUIRED) == "1"


def _golden_fixture() -> dict:
	if not GOLDEN.exists():
		raise AssertionError(f"{GOLDEN.name} is missing: record it as docs/development.md describes")
	return json.loads(GOLDEN.read_text(encoding="utf-8"))


def require_golden_versions():
	"""Skips the comparison on versions of Frappe and ERPNext other than those the fixture was recorded on, with
	that reason: a preview of another version may differ for reasons of that version, and comparing it would prove
	nothing. Where the comparison has to run, as in the CI job golden on the recorded versions,
	BANKBOTE_GOLDEN_REQUIRED=1 makes the difference fail instead, so it cannot pass by being skipped there. A
	recording writes the versions of the site and is never skipped."""
	if recording_golden():
		return
	recorded = _golden_fixture()["versions"]
	if recorded == site_versions():
		return
	reason = (
		f"{GOLDEN.name} was recorded on {recorded}, this site runs {site_versions()}: the comparison runs on "
		"the recorded versions, or record it again on this version from the commit it names, as "
		"docs/development.md describes"
	)
	if golden_required():
		raise AssertionError(reason)
	raise unittest.SkipTest(reason)


def golden(section: str) -> dict:
	"""The recorded values of a section, only on the versions of Frappe and ERPNext they were recorded on."""
	require_golden_versions()
	fixture = _golden_fixture()
	if section not in fixture:
		raise AssertionError(f"{GOLDEN.name} has no section {section!r}: record it")
	return fixture[section]


def record_golden(section: str, values: dict):
	"""Writes the values of a section with the commit and versions they were recorded on and the day of the
	recording; called outside a frozen clock."""
	fixture = json.loads(GOLDEN.read_text(encoding="utf-8")) if GOLDEN.exists() else {}
	fixture |= {
		"upstream_commit": GOLDEN_COMMIT,
		"versions": site_versions(),
		"day": GOLDEN_DAY,
		"recorded": str(getdate()),
	}
	fixture.setdefault(section, {}).update(values)
	GOLDEN.write_text(json.dumps(fixture, ensure_ascii=False, indent="\t") + "\n", encoding="utf-8")


def golden_fiscal_year():
	"""The fiscal year of the frozen day, which the years around today stop holding after a while."""
	number = GOLDEN_DAY[:4]
	_ensure(
		"Fiscal Year",
		number,
		year=number,
		year_start_date=f"{number}-01-01",
		year_end_date=f"{number}-12-31",
	)
