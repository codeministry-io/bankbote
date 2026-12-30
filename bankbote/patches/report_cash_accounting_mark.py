"""A site may hold the column cash_accounting of the Reconciliation Settings: a mark without a period that the
company is taxed on payments received. The workbench reads the tax regime of the company from ERP-Germany for each
bank date (docs/reconciliation.md, "Early payment discount"), whose rows have a period and also say whether the
company is a small business and has a permanent extension, which the mark does not say; so the mark is not copied.
For each company with the mark, this patch says in the output of migrate and in the Error Log what ERP-Germany
records for the day of the migration, and changes nothing. Frappe keeps the column of a field the DocType no longer
has, so the mark stays readable."""

from datetime import date

import frappe
from frappe.utils import getdate

from bankbote.reconciliation import facts, reading

SETTINGS = "Reconciliation Settings"
MARK = "cash_accounting"
LOG_TITLE = "Bankbote: mark of cash accounting"


def marked_companies() -> list[str]:
	"""The companies whose Reconciliation Settings carry the mark, in the order of their names."""
	if not frappe.db.has_column(SETTINGS, MARK):
		return []
	table = frappe.qb.DocType(SETTINGS)
	return [
		row[0]
		for row in frappe.qb.from_(table).select(table.name).where(table[MARK] == 1).orderby(table.name).run()
	]


def report(company: str, today: date) -> str:
	"""What the mark of the company means now, for the day of the migration."""
	marked = (
		f"The Reconciliation Settings of {company} marked the company as taxed on payments received (cash "
		"accounting). Bankbote now reads the tax regime of the company from ERP-Germany, for each bank date; the "
		"mark had no period and is not copied."
	)
	taxation = reading.taxation(company).on(today)
	if taxation == facts.NO_TAX_REGIME_APP:
		return (
			f"{marked} ERP-Germany is not installed: install it and record the tax regime of the company there. "
			"Until then the workbench books early payment discounts as for a company taxed on agreed "
			"consideration; to book none, empty the discount accounts of the Reconciliation Settings."
		)
	if taxation == facts.RECEIVED_CONSIDERATION:
		return f"{marked} ERP-Germany records taxation on payments received for {today}; nothing to do."
	if taxation == facts.AGREED_CONSIDERATION:
		return (
			f"{marked} This is a conflict: ERP-Germany records taxation on agreed consideration for {today}, and "
			"the workbench follows ERP-Germany. Nothing was changed; check the tax regime of the company."
		)
	return (
		f"{marked} ERP-Germany records no tax regime of the company for {today}. Record it with its period on the "
		"company (Legal and Tax); until a period covers a bank date, the workbench books no early payment "
		"discount for it."
	)


def execute():
	today = getdate()
	for company in marked_companies():
		message = report(company, today)
		print(message)  # noqa: T201 -- the output of migrate says what the mark of each company means now
		frappe.log_error(title=LOG_TITLE, message=message)
