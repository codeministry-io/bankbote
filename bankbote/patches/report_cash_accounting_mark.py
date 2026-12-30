"""On a site with ERP-Germany, the box "Taxed on payments received" of the Reconciliation Settings is not read: the
tax regime of the company in ERP-Germany decides for each bank date (docs/reconciliation.md, "Taxed on payments
received"). Its rows have a period and also say whether the company is a small business and has a permanent
extension, which the box does not say, so the box is not copied. For each company whose box is ticked, this patch
says in the output of migrate and in the Error Log what ERP-Germany records for the day of the migration, and changes
nothing; the settings form shows a conflict or a missing record as a note until it is resolved. On a site without
ERP-Germany the box decides, and there is nothing to report."""

from datetime import date

import frappe
from frappe.utils import getdate

from bankbote.reconciliation import facts, tax_regime

SETTINGS = "Reconciliation Settings"
LOG_TITLE = "Bankbote: mark of cash accounting"


def marked_companies() -> list[str]:
	"""The companies whose Reconciliation Settings have the box ticked, in the order of their names."""
	return frappe.get_all(SETTINGS, filters={"cash_accounting": 1}, pluck="name", order_by="name asc")


def report(company: str, today: date) -> str:
	"""What the ticked box of the company means on a site with ERP-Germany, for the day of the migration."""
	marked = (
		f'The Reconciliation Settings of {company} have the box "Taxed on payments received" ticked. With '
		"ERP-Germany installed, the box is not read: the tax regime of the company in ERP-Germany decides for each "
		"bank date. The box has no period and is not copied."
	)
	taxation = tax_regime.taxation(company, today, today).on(today)
	if taxation == facts.RECEIVED_CONSIDERATION:
		return f"{marked} ERP-Germany records taxation on payments received for {today}; confirmed, nothing to do."
	if taxation == facts.AGREED_CONSIDERATION:
		return (
			f"{marked} This is a conflict: ERP-Germany records taxation on agreed consideration for {today}, and "
			"the workbench follows ERP-Germany. Nothing was changed; check the tax regime of the company, then "
			"remove the mark in the settings form."
		)
	return (
		f"{marked} ERP-Germany records no tax regime of the company for {today}, so the workbench books no early "
		"payment discount for such a day. Record the tax regime with its period on the company (Legal and Tax), "
		"then remove the mark in the settings form."
	)


def execute():
	if not tax_regime.app_installed():
		return
	today = getdate()
	for company in marked_companies():
		message = report(company, today)
		print(message)  # noqa: T201 -- the output of migrate says what the box of each company means now
		frappe.log_error(title=LOG_TITLE, message=message)
