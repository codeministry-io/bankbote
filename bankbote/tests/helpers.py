"""Test data and an HTTP client for the Frappe tests.

Two invented companies with a company bank account each and a bank account of a supplier, the service user with
the role Bankbote and users of the accounting. The data is committed, because the HTTP requests run in a
connection of their own, and every name is looked up before it is made, so a second run finds it."""

import io
import threading
import uuid
from contextlib import contextmanager
from dataclasses import dataclass
from unittest import mock

import frappe
from frappe.core.doctype.system_settings.system_settings import clear_system_settings_cache
from frappe.utils import get_test_client

NORTH = "Bankbote Nord GmbH"
SOUTH = "Bankbote Süd GmbH"
BANK = "Bankbote Testbank"
# Invented IBANs with valid check digits and the bank code 12345678.
NORTH_IBAN = "DE33123456780000000101"
SOUTH_IBAN = "DE22123456780000000202"
SUPPLIER_IBAN = "DE11123456780000000303"

SERVICE = "bankbote-service@example.com"
SERVICE_NORTH_ONLY = "bankbote-service-nord@example.com"
READER = "bankbote-reader@example.com"
READER_NORTH_ONLY = "bankbote-reader-nord@example.com"
MANAGER = "bankbote-manager@example.com"


@dataclass(frozen=True)
class Accounts:
	north: str
	south: str
	supplier: str


def make_company(name: str, abbr: str) -> str:
	"""A company without ERPNext's chart of accounts; make_bank_account adds the one account it needs."""
	if not frappe.db.exists("Company", name):
		company = frappe.new_doc("Company")
		company.update({"company_name": name, "abbr": abbr, "default_currency": "EUR", "country": "Germany"})
		frappe.local.flags.ignore_chart_of_accounts = True
		try:
			company.insert(ignore_permissions=True)
		finally:
			frappe.local.flags.ignore_chart_of_accounts = False
	return name


ROOTS = {"Asset": "Assets", "Expense": "Expenses", "Income": "Income", "Liability": "Liabilities"}


def _root(company: str, root_type: str) -> str:
	existing = frappe.db.get_value(
		"Account",
		{"company": company, "is_group": 1, "root_type": root_type, "parent_account": ["is", "not set"]},
	)
	if existing:
		return existing
	root = frappe.get_doc(
		{
			"doctype": "Account",
			"company": company,
			"account_name": ROOTS[root_type],
			"is_group": 1,
			"root_type": root_type,
		}
	)
	root.flags.ignore_mandatory = True
	return root.insert(ignore_permissions=True).name


def _assets(company: str) -> str:
	return _root(company, "Asset")


def make_account(
	company: str, name: str, root_type: str, account_type: str = "", disabled: int = 0, number: str = ""
) -> str:
	"""A ledger account below the root of its type, made once; with a number, ERPNext puts it in front of the
	name."""
	abbr = frappe.db.get_value("Company", company, "abbr")
	docname = f"{number} - {name} - {abbr}" if number else f"{name} - {abbr}"
	if not frappe.db.exists("Account", docname):
		frappe.get_doc(
			{
				"doctype": "Account",
				"company": company,
				"account_name": name,
				"account_number": number,
				"parent_account": _root(company, root_type),
				"root_type": root_type,
				"account_type": account_type,
				"disabled": disabled,
			}
		).insert(ignore_permissions=True)
	return docname


def make_bank_account(name: str, company: str | None, iban: str) -> str:
	"""A company account with its ledger account of type Bank, or without a company the account of a supplier."""
	if not frappe.db.exists("Bank", BANK):
		frappe.get_doc({"doctype": "Bank", "bank_name": BANK}).insert(ignore_permissions=True)
	docname = f"{name} - {BANK}"
	if frappe.db.exists("Bank Account", docname):
		return docname
	values = {"doctype": "Bank Account", "account_name": name, "bank": BANK, "iban": iban}
	if company:
		ledger = frappe.get_doc(
			{
				"doctype": "Account",
				"company": company,
				"account_name": f"Bank {name}",
				"parent_account": _assets(company),
				"account_type": "Bank",
				"root_type": "Asset",
			}
		).insert(ignore_permissions=True)
		values |= {"is_company_account": 1, "company": company, "account": ledger.name}
	return frappe.get_doc(values).insert(ignore_permissions=True).name


def make_user(email: str, roles: list[str], company: str | None = None) -> str:
	"""A user with these roles, without a welcome mail, and with a User Permission on one company if given."""
	if not frappe.db.exists("User", email):
		frappe.get_doc(
			{
				"doctype": "User",
				"email": email,
				"first_name": "Bankbote",
				"send_welcome_email": 0,
				"roles": [{"role": role} for role in roles],
			}
		).insert(ignore_permissions=True)
	if company and not frappe.db.exists("User Permission", {"user": email, "allow": "Company"}):
		frappe.get_doc(
			{"doctype": "User Permission", "user": email, "allow": "Company", "for_value": company}
		).insert(ignore_permissions=True)
	return email


def make_data() -> Accounts:
	make_company(NORTH, "BBN")
	make_company(SOUTH, "BBS")
	accounts = Accounts(
		north=make_bank_account("Giro Nord", NORTH, NORTH_IBAN),
		south=make_bank_account("Giro Süd", SOUTH, SOUTH_IBAN),
		supplier=make_bank_account("Lieferant", None, SUPPLIER_IBAN),
	)
	make_user(SERVICE, ["Bankbote"])
	make_user(SERVICE_NORTH_ONLY, ["Bankbote"], company=NORTH)
	make_user(READER, ["Accounts User"])
	make_user(READER_NORTH_ONLY, ["Accounts User"], company=NORTH)
	make_user(MANAGER, ["Accounts Manager"])
	frappe.db.commit()  # nosemgrep: frappe-manual-commit -- the requests of the tests run in their own connection
	return accounts


@dataclass(frozen=True)
class ReconciliationAccounts:
	transit: str
	cash: str
	bank: str
	group: str
	disabled: str
	fee: str
	income: str
	transit_south: str


def make_reconciliation_accounts() -> ReconciliationAccounts:
	"""Ledger accounts of the company North of every kind the Reconciliation Settings tell apart, and a transit
	account of the company South."""
	make_data()
	accounts = ReconciliationAccounts(
		transit=make_account(NORTH, "Geldtransit", "Asset"),
		cash=make_account(NORTH, "Kasse", "Asset", account_type="Cash"),
		bank=frappe.db.get_value("Bank Account", f"Giro Nord - {BANK}", "account"),
		group=_assets(NORTH),
		disabled=make_account(NORTH, "Altes Transitkonto", "Asset", disabled=1),
		fee=make_account(NORTH, "Bankgebühren", "Expense"),
		income=make_account(NORTH, "Zinserträge", "Income"),
		transit_south=make_account(SOUTH, "Geldtransit", "Asset"),
	)
	frappe.db.commit()  # nosemgrep: frappe-manual-commit -- the requests of the tests run in their own connection
	return accounts


@dataclass(frozen=True)
class DiscountAccounts:
	output_19: str
	reverse_charge: str
	supply: str
	granted_19: str
	without_number: str
	without_rate: str
	granted_19_south: str


def make_discount_accounts() -> DiscountAccounts:
	"""Accounts of the company North with the numbers of SKR03 for the table of discount accounts: output tax,
	tax owed as recipient, a revenue account without tax, discount accounts with and without a number, one whose
	number stands for no single rate, and a discount account of the company South."""
	make_data()
	accounts = DiscountAccounts(
		output_19=make_account(NORTH, "Umsatzsteuer 19 %", "Liability", "Tax", number="1776"),
		reverse_charge=make_account(
			NORTH, "Umsatzsteuer nach § 13b UStG 19 %", "Liability", "Tax", number="1787"
		),
		supply=make_account(NORTH, "Steuerfreie innergemeinschaftliche Lieferungen", "Income", number="8125"),
		granted_19=make_account(NORTH, "Gewährte Skonti 19 % USt", "Income", number="8736"),
		without_number=make_account(NORTH, "Skonti ohne Nummer", "Income"),
		without_rate=make_account(NORTH, "Gewährte Skonti", "Income", number="8730"),
		granted_19_south=make_account(SOUTH, "Gewährte Skonti 19 % USt", "Income", number="8736"),
	)
	frappe.db.commit()  # nosemgrep: frappe-manual-commit -- the requests of the tests run in their own connection
	return accounts


@dataclass(frozen=True)
class VatTransferAccounts:
	not_due_19: str
	due_19: str
	not_due_7: str
	due_7: str
	without_rate: str
	disabled: str
	group: str
	income: str
	receivable: str
	not_due_19_south: str


def _with_rate(account: str, rate: float) -> str:
	frappe.db.set_value("Account", account, "tax_rate", rate)
	return account


def make_vat_transfer_accounts() -> VatTransferAccounts:
	"""Accounts of the company North with the numbers of SKR03 for the table of VAT transfer accounts: output tax
	not yet due and due at 19 % and 7 % with their tax rates (the due one at 19 % is the output tax of the discount
	accounts), and an account for each rule of the table: one without a rate, a disabled one, a group, an income
	and a receivable account, and one of the company South."""
	make_discount_accounts()
	accounts = VatTransferAccounts(
		not_due_19=_with_rate(
			make_account(NORTH, "Umsatzsteuer nicht fällig 19 %", "Liability", "Tax", number="1766"), 19
		),
		due_19=_with_rate(make_account(NORTH, "Umsatzsteuer 19 %", "Liability", "Tax", number="1776"), 19),
		not_due_7=_with_rate(
			make_account(NORTH, "Umsatzsteuer nicht fällig 7 %", "Liability", "Tax", number="1761"), 7
		),
		# Without the number 1771: the proposal of discount accounts would then miss a discount account for it.
		due_7=_with_rate(make_account(NORTH, "Umsatzsteuer fällig 7 %", "Liability", "Tax"), 7),
		without_rate=make_account(NORTH, "Umsatzsteuer ohne Satz", "Liability", "Tax", number="1770"),
		disabled=_with_rate(
			make_account(NORTH, "Alte Umsatzsteuer nicht fällig", "Liability", "Tax", disabled=1), 19
		),
		group=_root(NORTH, "Liability"),
		income=make_account(NORTH, "Zinserträge", "Income"),
		receivable=_with_rate(
			make_account(NORTH, "Forderungen mit Satz", "Asset", account_type="Receivable"), 19
		),
		not_due_19_south=_with_rate(
			make_account(SOUTH, "Umsatzsteuer nicht fällig 19 %", "Liability", "Tax", number="1766"), 19
		),
	)
	frappe.db.commit()  # nosemgrep: frappe-manual-commit -- the requests of the tests run in their own connection
	return accounts


SKR03_COMPANY = "Bankbote Kontenrahmen 03 GmbH"
SKR04_COMPANY = "Bankbote Kontenrahmen 04 GmbH"


def make_company_with_chart(name: str, abbr: str, chart: str) -> str:
	"""A company set up with one of ERPNext's own charts of accounts, as a person sets it up, made once."""
	if not frappe.db.exists("Company", name):
		frappe.get_doc(
			{
				"doctype": "Company",
				"company_name": name,
				"abbr": abbr,
				"default_currency": "EUR",
				"country": "Germany",
				"create_chart_of_accounts_based_on": "Standard Template",
				"chart_of_accounts": chart,
			}
		).insert(ignore_permissions=True)
		frappe.db.commit()  # nosemgrep: frappe-manual-commit -- the chart is made once for every test class
	return name


def make_settings(company: str, enabled: int = 1) -> str:
	"""Reconciliation Settings of a company, committed, with the window it has by default."""
	if frappe.db.exists("Reconciliation Settings", company):
		frappe.db.set_value("Reconciliation Settings", company, "enabled", enabled)
	else:
		frappe.get_doc({"doctype": "Reconciliation Settings", "company": company, "enabled": enabled}).insert(
			ignore_permissions=True
		)
	frappe.db.commit()  # nosemgrep: frappe-manual-commit -- the requests of the tests run in their own connection
	return company


def make_pdf(text: str | None = None) -> bytes:
	"""A small valid PDF; the text, a fresh one by default, makes its content and so its hash unique."""
	text = text or uuid.uuid4().hex
	stream = f"0 0 m 100 100 l S\n% {text}\n".encode()
	objects = [
		b"<< /Type /Catalog /Pages 2 0 R >>",
		b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
		b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 200 200] /Contents 4 0 R >>",
		b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"endstream",
	]
	pdf = bytearray(b"%PDF-1.4\n")
	offsets = []
	for number, body in enumerate(objects, start=1):
		offsets.append(len(pdf))
		pdf += b"%d 0 obj\n" % number + body + b"\nendobj\n"
	xref = len(pdf)
	pdf += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
	pdf += b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
	pdf += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)
	return bytes(pdf)


def api_token(email: str) -> str:
	"""API key and secret of a user for the header Authorization, made anew for each test class."""
	user = frappe.get_doc("User", email)
	user.api_key = user.api_key or frappe.generate_hash(length=15)
	secret = frappe.generate_hash(length=15)
	user.api_secret = secret
	user.save(ignore_permissions=True)
	frappe.db.commit()  # nosemgrep: frappe-manual-commit -- the requests of the tests run in their own connection
	return f"token {user.api_key}:{secret}"


class Response:
	def __init__(self, status: int, json: dict | None, text: str):
		self.status = status
		self.json = json or {}
		self.text = text

	@property
	def message(self):
		return self.json.get("message")


def _open(site: str, method: str, path: str, token: str | None, kwargs: dict, results: list, index: int):
	headers = {
		"Accept": "application/json",
		**({"Authorization": token} if token else {}),
		**kwargs.pop("headers", {}),
	}
	response = get_test_client(use_cookies=False).open(path, method=method, headers=headers, **kwargs)
	body = response.get_json(silent=True)
	results[index] = Response(response.status_code, body, response.get_data(as_text=True))


def parallel(*calls: tuple[str, str, str | None, dict]) -> list[Response]:
	"""HTTP requests to the site through Frappe's WSGI application, each in a thread with its own connection and
	transaction, as requests of the connector would run, all at the same time. The transaction of the test is
	committed before and started anew after, so each side sees what the other committed."""
	frappe.db.commit()  # nosemgrep: frappe-manual-commit -- the requests run in their own connections
	site = frappe.local.site
	results: list = [None] * len(calls)
	with mock.patch("frappe.app.get_site_name", return_value=site):
		threads = [
			threading.Thread(target=_open, args=(site, method, path, token, kwargs, results, index))
			for index, (method, path, token, kwargs) in enumerate(calls)
		]
		for thread in threads:
			thread.start()
		for thread in threads:
			thread.join()
	frappe.db.rollback()
	return results


def request(method: str, path: str, token: str | None = None, **kwargs) -> Response:
	(response,) = parallel((method, path, token, kwargs))
	return response


DELIVER = "/api/method/bankbote.api.deliver_statement"


def delivery(
	bank_account: str | None, content: bytes | None, file_name: str = "2026-010.pdf", **parts
) -> dict:
	"""The parts of a delivery as the connector sends them, multipart/form-data."""
	data = {key: str(value) for key, value in parts.items() if value is not None}
	if bank_account is not None:
		data["bank_account"] = bank_account
	if content is not None:
		# As the connector sends it: the content type of the part tells the app nothing.
		data["file"] = (io.BytesIO(content), file_name, "application/octet-stream")
	return {"data": data}


def raw_delivery(bank_account: str, content: bytes, disposition: str) -> dict:
	"""A body of multipart/form-data written by hand, for a part file with this Content-Disposition."""
	boundary = "bankbote-" + uuid.uuid4().hex
	body = (
		(
			f'--{boundary}\r\nContent-Disposition: form-data; name="bank_account"\r\n\r\n{bank_account}\r\n'
			f"--{boundary}\r\nContent-Disposition: {disposition}\r\nContent-Type: application/octet-stream\r\n\r\n"
		).encode()
		+ content
		+ f"\r\n--{boundary}--\r\n".encode()
	)
	return {"data": body, "content_type": f"multipart/form-data; boundary={boundary}"}


def deliver(
	token: str | None,
	bank_account: str | None,
	content: bytes | None,
	file_name: str = "2026-010.pdf",
	**parts,
) -> Response:
	return request("POST", DELIVER, token, **delivery(bank_account, content, file_name, **parts))


@contextmanager
def system_settings(**values):
	"""System Settings with these values for the requests inside, and as before after."""
	before = {key: frappe.db.get_single_value("System Settings", key) for key in values}
	try:
		for key, value in values.items():
			frappe.db.set_single_value("System Settings", key, value)
		frappe.db.commit()  # nosemgrep: frappe-manual-commit -- the requests run in their own connection
		clear_system_settings_cache()
		yield
	finally:
		for key, value in before.items():
			frappe.db.set_single_value("System Settings", key, value)
		frappe.db.commit()  # nosemgrep: frappe-manual-commit -- the requests run in their own connection
		clear_system_settings_cache()
