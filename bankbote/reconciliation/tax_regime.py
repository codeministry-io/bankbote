"""How a company is taxed for VAT, from exactly one source per site (docs/reconciliation.md, "Taxed on payments
received"): with ERP-Germany, the periods of its tax regime of the company; without it, the box of the Reconciliation
Settings. ERP-Germany is looked up at call time and never imported. The settings form and the patch import this
module, so it imports nothing that needs the e-invoice reader."""

import frappe
from frappe.utils import getdate

from bankbote.reconciliation import facts

APP = "erp_germany"


def app_installed() -> bool:
	return APP in frappe.get_installed_apps()


def taxation(company: str, cash_accounting: bool = False) -> facts.Taxation:
	"""With ERP-Germany, the periods of its tax regime of the company, and the box is not read; without it,
	``cash_accounting``, the box of the settings."""
	if not app_installed():
		return facts.Taxation(cash_accounting=cash_accounting)
	return facts.taxation_from(rows(company))


def rows(company: str) -> list[dict]:
	"""The rows of the tax regime ERP-Germany keeps on the company, read through the DocType Company as its interface
	allows: one read of the company, whatever the number of days. The one place that reads them from ERP-Germany."""
	return [
		{
			"from_date": getdate(row.from_date) if row.from_date else None,
			"to_date": getdate(row.to_date) if row.to_date else None,
			"vat_taxation": row.vat_taxation,
		}
		for row in frappe.get_doc("Company", company).get("tax_regimes") or []
	]
