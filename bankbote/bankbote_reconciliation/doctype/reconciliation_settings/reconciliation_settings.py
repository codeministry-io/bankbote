import dataclasses
import json

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import add_days, getdate
from frappe.utils.password import remove_encrypted_password

from bankbote.reconciliation import facts, logo_job, number_patterns, settings, tax_regime

DOCTYPE = "Reconciliation Settings"
ACCOUNT_VALUES = (
	"company",
	"is_group",
	"disabled",
	"account_type",
	"root_type",
	"account_number",
	"account_currency",
	"tax_rate",
)


class ReconciliationSettings(Document):
	# begin: auto-generated types
	# This code is auto-generated. Do not modify anything in this block.

	from typing import TYPE_CHECKING

	if TYPE_CHECKING:
		from frappe.types import DF

		from bankbote.bankbote_reconciliation.doctype.reconciliation_discount_account.reconciliation_discount_account import (
			ReconciliationDiscountAccount,
		)
		from bankbote.bankbote_reconciliation.doctype.reconciliation_vat_transfer_account.reconciliation_vat_transfer_account import (
			ReconciliationVATTransferAccount,
		)

		cash_accounting: DF.Check
		company: DF.Link
		discount_accounts: DF.Table[ReconciliationDiscountAccount]
		enabled: DF.Check
		fee_account: DF.Link | None
		logo_provider: DF.Literal["", "Logo.dev"]
		logo_provider_key: DF.Password | None
		purchase_invoice_pattern: DF.Data | None
		sales_invoice_pattern: DF.Data | None
		transfer_window_days: DF.Int
		transit_account: DF.Link | None
		vat_transfer_accounts: DF.Table[ReconciliationVATTransferAccount]
	# end: auto-generated types

	def onload(self):
		"""For the form: whether ERP-Germany records the tax regime, which then hides the box, and the note about a
		box still ticked that ERP-Germany contradicts or does not record for today; and whether the VAT transfer
		accounts are shown."""
		self.set_onload("tax_regime", tax_regime_note(self.company, bool(self.cash_accounting), getdate()))
		self.set_onload("vat_transfer_shown", _vat_transfer_shown(self.company))

	def on_update(self):
		"""Without a provider no key is kept: clearing the provider clears the key."""
		if not self.logo_provider:
			remove_encrypted_password(DOCTYPE, self.name, "logo_provider_key")

	def validate(self):
		# Frappe puts the company back to the name after this method, so the rules must see that one.
		if not self.is_new():
			self.company = self.name
		try:
			self.transfer_window_days = settings.transfer_window_days(
				_whole_number(self.transfer_window_days)
			)
			warning = None
			if self.transit_account:
				before = self.get_doc_before_save()
				kept = bool(before) and before.transit_account == self.transit_account
				warning = settings.check_transit_account(
					_account(self.transit_account), self.company, kept=kept
				)
			if self.fee_account:
				settings.check_fee_account(_account(self.fee_account), self.company)
			self.sales_invoice_pattern = settings.invoice_pattern(self.sales_invoice_pattern)
			self.purchase_invoice_pattern = settings.invoice_pattern(self.purchase_invoice_pattern)
			rows = self._discount_rows()
			currency = frappe.get_cached_value("Company", self.company, "default_currency")
			settings.discount_accounts(rows, self.company, currency)
			settings.vat_transfer_accounts(
				self._vat_transfer_rows(),
				self.company,
				used=tax_regime.app_installed(),
				required=tax_regime.received_on(self.company, getdate()),
			)
		except settings.Refused as refused:
			frappe.throw(_(refused.message).format(*(_worded(argument) for argument in refused.arguments)))
		if warning:
			frappe.msgprint(_(warning[0]).format(*warning[1]), indicator="orange", alert=True)
		for message, arguments in settings.discount_warnings(rows):
			frappe.msgprint(_(message).format(*arguments), indicator="orange", alert=True)

	def _discount_rows(self) -> list[settings.DiscountRow]:
		"""The rows of the table for the rules, without the accounts a row does not use: the form hides them, so a
		value left in one must not count."""
		rows = []
		for row in self.discount_accounts:
			if row.match_by == facts.BY_TAX_ACCOUNT:
				row.item_account = None
			elif row.match_by == facts.BY_ACCOUNT_WITHOUT_TAX:
				row.tax_account = None
			if row.use_item_account:
				row.discount_account = None
			rows.append(
				settings.DiscountRow(
					number=row.idx,
					side=row.side or "",
					match_by=row.match_by or "",
					tax_account=_account(row.tax_account) if row.tax_account else None,
					item_account=_account(row.item_account) if row.item_account else None,
					discount_account=_account(row.discount_account) if row.discount_account else None,
					use_item_account=bool(row.use_item_account),
				)
			)
		return rows

	def _vat_transfer_rows(self) -> list[settings.VatTransferRow]:
		"""The rows of the table of VAT transfer accounts for the rules. Without ERP-Germany the rules do not read
		them, so no account is looked up for a hidden table."""
		if not tax_regime.app_installed():
			return []
		return [
			settings.VatTransferRow(
				number=row.idx,
				not_due_account=_account(row.not_due_account) if row.not_due_account else None,
				due_account=_account(row.due_account) if row.due_account else None,
			)
			for row in self.vat_transfer_accounts
		]


def _worded(argument: str | settings.Sentence) -> str:
	"""An argument of a refusal in the person's language: a Sentence through translation, a name as it is."""
	if isinstance(argument, settings.Sentence):
		return _(argument.template).format(**dict(argument.params))
	return argument


def tax_regime_note(company: str, marked: bool, today) -> dict:
	"""``recorded``: ERP-Germany records the tax regime on this site; ``where`` says where, ``note`` what is wrong
	for ``today`` (settings.regime_note) or None, ``removable`` whether the note asks to remove the ticked box."""
	if not company or not tax_regime.app_installed():
		return {"recorded": False, "where": None, "note": None, "removable": False}
	note = settings.regime_note(marked, tax_regime.taxation(company, today, today).on(today))
	return {
		"recorded": True,
		"where": _(settings.TAX_REGIME_IN_ERP_GERMANY),
		"note": _(note) if note else None,
		"removable": marked and note in (settings.MARK_CONFLICT, settings.MARK_NOT_RECORDED),
	}


def _vat_transfer_shown(company: str) -> bool:
	"""Whether the form shows the VAT transfer accounts: with ERP-Germany, when the company is taxed on payments
	received today or will be within a year, so that the pairs can be entered before the change, or when it has rows
	already. Without ERP-Germany nothing is transferred, and the rows of the hidden table stay as they are."""
	if not company or not tax_regime.app_installed():
		return False
	today = getdate()
	return tax_regime.received_between(company, today, add_days(today, 366)) or bool(
		frappe.db.exists("Reconciliation VAT Transfer Account", {"parenttype": DOCTYPE, "parent": company})
	)


@frappe.whitelist(methods=["GET"])
def vat_transfer_shown(company: str) -> bool:
	"""Whether the form shows the VAT transfer accounts for the company chosen in a document not yet saved, which has
	no onload."""
	frappe.has_permission(DOCTYPE, "write", throw=True)
	frappe.has_permission("Company", "read", doc=company, throw=True)
	return _vat_transfer_shown(company)


@frappe.whitelist(methods=["POST"])
def propose_discount_accounts(company: str, existing: str = "[]") -> dict:
	"""The rows "Propose discount accounts" would add to the table of the company, which already holds the
	(side, account) pairs in ``existing``, and the discount accounts its chart lacks. Nothing is written."""
	frappe.has_permission(DOCTYPE, "write", throw=True)
	frappe.has_permission("Company", "read", doc=company, throw=True)
	pairs = [(str(side), str(account)) for side, account in json.loads(existing or "[]")]
	chart = frappe.db.get_value("Company", company, "chart_of_accounts") or ""
	proposal = settings.propose(chart, _chart_accounts(company), pairs)
	return {
		"chart": proposal.chart,
		"rows": [dataclasses.asdict(row) for row in proposal.rows],
		"missing": [dataclasses.asdict(item) for item in proposal.missing],
	}


@frappe.whitelist(methods=["POST"])
def propose_vat_transfer_accounts(company: str, existing: str = "[]") -> dict:
	"""The pairs "Propose VAT transfer accounts" would add to the table of the company, which already names the
	accounts in ``existing``, and the accounts of a pair its chart lacks. Nothing is written."""
	frappe.has_permission(DOCTYPE, "write", throw=True)
	frappe.has_permission("Company", "read", doc=company, throw=True)
	named = [str(account) for account in json.loads(existing or "[]")]
	chart = frappe.db.get_value("Company", company, "chart_of_accounts") or ""
	proposal = settings.propose_vat_transfer_accounts(chart, _chart_accounts(company), named)
	return {
		"chart": proposal.chart,
		"rows": [dataclasses.asdict(row) for row in proposal.rows],
		"missing": [dataclasses.asdict(item) for item in proposal.missing],
	}


def _chart_accounts(company: str) -> list[settings.ChartAccount]:
	return [
		settings.ChartAccount(
			name=account.name,
			number=account.account_number or "",
			parent=account.parent_account or "",
			is_group=bool(account.is_group),
			disabled=bool(account.disabled),
		)
		for account in frappe.get_all(
			"Account",
			filters={"company": company},
			fields=["name", "account_number", "parent_account", "is_group", "disabled"],
		)
	]


@frappe.whitelist(methods=["GET"])
def logo_status(company: str) -> dict:
	"""How many logos the provider job has cached for the company, how many domains it found no logo for and when
	the job last ran; for the note on the settings form."""
	frappe.has_permission(DOCTYPE, "read", doc=company, throw=True)
	return logo_job.status(company)


INVOICE_NUMBERS = {"sales": ("Sales Invoice", "name"), "purchase": ("Purchase Invoice", "bill_no")}
"""Where the numbers of each kind of invoice stand: the name of a sales invoice, the supplier's number of a purchase
invoice."""
DERIVE_LIMIT = 2000
KIND_UNKNOWN = "Choose whether the pattern is for sales or for purchase invoices."


@frappe.whitelist(methods=["GET"])
def derive_invoice_pattern(company: str, kind: str) -> dict:
	"""Derive from My Invoices: a pattern proposed from the numbers of the company's submitted invoices of a kind
	that the person may read, the latest first and at most DERIVE_LIMIT, with how many of them it matches completely
	and an example of each shape it takes. Nothing is saved; the person takes the pattern into the field or not."""
	frappe.has_permission(DOCTYPE, "write", throw=True)
	frappe.has_permission("Company", "read", doc=company, throw=True)
	if kind not in INVOICE_NUMBERS:
		frappe.throw(_(KIND_UNKNOWN))
	doctype, field = INVOICE_NUMBERS[kind]
	numbers = frappe.get_list(
		doctype,
		filters={"company": company, "docstatus": 1},
		pluck=field,
		order_by="posting_date desc, creation desc",
		limit_page_length=DERIVE_LIMIT,
	)
	derived = number_patterns.derive_pattern(numbers)
	return {
		"pattern": derived.pattern,
		"matched": derived.matched,
		"total": derived.total,
		"share": derived.share,
		"examples": list(derived.examples),
	}


def _whole_number(value: object) -> object:
	"""A request through the REST API may send the window as text; the form sends a number."""
	if isinstance(value, str) and value.strip().isdecimal():
		return int(value)
	return value


def _account(name: str) -> settings.Account:
	values = frappe.db.get_value("Account", name, ACCOUNT_VALUES, as_dict=True)
	return settings.Account(
		name=name,
		company=values.company,
		is_group=bool(values.is_group),
		disabled=bool(values.disabled),
		account_type=values.account_type,
		root_type=values.root_type,
		account_number=values.account_number or "",
		account_currency=values.account_currency or "",
		tax_rate=values.tax_rate,
	)
