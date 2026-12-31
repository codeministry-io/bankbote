"""How a company is taxed for VAT, from exactly one source per site (docs/reconciliation.md, "Taxed on payments
received"): with ERP-Germany, its tax regime of the company; without it, the box of the Reconciliation Settings.
ERP-Germany is looked up at call time and never imported at module level. The settings form and the patch import
this module, so it imports nothing that needs the e-invoice reader."""

from datetime import date

import frappe

from bankbote.reconciliation import facts

APP = "erp_germany"
# ERP-Germany's interface (its docs/schnittstellen.md): the rows of the tax regime that cover a range, and its rule
# for the row of a day.
TAX_REGIMES = "erp_germany.identity.tax_regimes"
REGIME_ON = "erp_germany.identity_rules.regime_on"
# Its functions for the tax a payment contains, and the exception the second one raises.
TAX_SHARE = "erp_germany.vat_share.tax_share"
TAX_OF_PAYMENT = "erp_germany.vat_share.tax_of_payment"
BEYOND_TAX = "erp_germany.vat_share.BeyondTax"


def app_installed() -> bool:
	return APP in frappe.get_installed_apps()


def taxation(company: str, start: date, end: date, cash_accounting: bool = False) -> facts.Taxation:
	"""For the days from ``start`` to ``end``: with ERP-Germany, the rows of its tax regime of the company for that
	range, one call whatever the number of days, and the box is not read; without it, ``cash_accounting``, the box.
	An ERP-Germany without the two functions is too old, one that raises has failed: every day is then unknown, said
	as such, and nothing raises here."""
	if not app_installed():
		return facts.Taxation(cash_accounting=cash_accounting)
	try:
		tax_regimes = frappe.get_attr(TAX_REGIMES)
		regime_on = frappe.get_attr(REGIME_ON)
	except ImportError, AttributeError:
		return facts.Taxation(recorded=True, unavailable=facts.TAX_REGIME_APP_TOO_OLD)
	try:
		rows = tuple(tax_regimes(company, start, end))
	except Exception:
		# A frappe.throw of the app queues its message for the person; the refusal says it instead.
		frappe.clear_last_message()
		return facts.Taxation(recorded=True, unavailable=facts.TAX_REGIME_APP_FAILED)
	return facts.Taxation(rows=rows, regime_on=regime_on, recorded=True)


def received_on(company: str, day: date) -> bool:
	"""Whether ERP-Germany records the company as taxed on payments received on the day."""
	return app_installed() and taxation(company, day, day).on(day) == facts.RECEIVED_CONSIDERATION


def received_between(company: str, start: date, end: date) -> bool:
	"""Whether ERP-Germany records the company as taxed on payments received on any day of the range."""
	return app_installed() and any(
		facts.taxation_of(row) == facts.RECEIVED_CONSIDERATION for row in taxation(company, start, end).rows
	)


def vat_share() -> facts.VatShare:
	"""ERP-Germany's functions for the tax a payment contains, for a company it records as taxed on payments received.
	An ERP-Germany without them is too old, which refuses the payments that need them. Asked only once ERP-Germany has
	said how the company is taxed, so the app is installed."""
	try:
		return facts.VatShare(
			tax_share=frappe.get_attr(TAX_SHARE),
			tax_of_payment=frappe.get_attr(TAX_OF_PAYMENT),
			beyond_tax=frappe.get_attr(BEYOND_TAX),
		)
	except ImportError, AttributeError:
		return facts.VatShare(unavailable=facts.TAX_REGIME_APP_TOO_OLD)
	except Exception:
		return facts.VatShare(unavailable=facts.TAX_REGIME_APP_FAILED)
