import frappe
from frappe import _
from frappe.model.document import Document

from bankbote.reconciliation import settings

ACCOUNT_VALUES = ("company", "is_group", "disabled", "account_type", "root_type")


class ReconciliationSettings(Document):
	# begin: auto-generated types
	# This code is auto-generated. Do not modify anything in this block.

	from typing import TYPE_CHECKING

	if TYPE_CHECKING:
		from frappe.types import DF

		company: DF.Link
		enabled: DF.Check
		fee_account: DF.Link | None
		purchase_invoice_pattern: DF.Data | None
		sales_invoice_pattern: DF.Data | None
		transfer_window_days: DF.Int
		transit_account: DF.Link | None
	# end: auto-generated types

	def validate(self):
		# Frappe puts the company back to the name after this method, so the rules must see that one.
		if not self.is_new():
			self.company = self.name
		try:
			self.transfer_window_days = settings.transfer_window_days(
				_whole_number(self.transfer_window_days)
			)
			if self.transit_account:
				settings.check_transit_account(_account(self.transit_account), self.company)
			if self.fee_account:
				settings.check_fee_account(_account(self.fee_account), self.company)
			self.sales_invoice_pattern = settings.invoice_pattern(
				self.sales_invoice_pattern, settings.SALES_PATTERN_INVALID
			)
			self.purchase_invoice_pattern = settings.invoice_pattern(
				self.purchase_invoice_pattern, settings.PURCHASE_PATTERN_INVALID
			)
		except settings.Refused as refused:
			frappe.throw(_(refused.message).format(*refused.arguments))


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
	)
