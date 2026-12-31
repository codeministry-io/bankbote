"""The tax regime of a company in a test on a site, recorded the way the site can: with ERP-Germany as rows of the Tax
Regime of the company; without it through a stand-in, so that the transfer of output tax, which needs ERP-Germany, is
tested on the CI's site without it as well.

The stand-in answers for ERP-Germany only while a test has recorded a regime: the rows lie in the database, so they
roll back with the test and a request in another connection sees them once they are committed, and without a row the
site is one without ERP-Germany, as it really is. It replaces the names under which tax_regime.py looks the functions
up; test_reconciliation_vat_share_site.py runs the same payments against ERP-Germany's own functions."""

import json
from collections.abc import Mapping, Sequence
from datetime import date, timedelta

import frappe
from frappe.utils import getdate

from bankbote.reconciliation import tax_regime

OWNER = "erp_germany"
RECEIVED = "Received Consideration"
AGREED = "Agreed Consideration"
STORE = "bankbote_test_tax_regime"
REPLACED = {
	"TAX_REGIMES": "bankbote.tests.tax_regime_rows.tax_regimes",
	"REGIME_ON": "bankbote.tests.tax_regime_rows.regime_on",
	"TAX_SHARE": "bankbote.tests.vat_share.tax_share",
	"TAX_OF_PAYMENT": "bankbote.tests.vat_share.tax_of_payment",
	"BEYOND_TAX": "bankbote.tests.vat_share.BeyondTax",
}
_real: dict = {}


def owner_installed() -> bool:
	return OWNER in frappe.get_installed_apps()


def start_stand_in() -> None:
	"""From the first regime a test records on a site without ERP-Germany; asked again it does nothing."""
	if _real or owner_installed():
		return
	_real["app_installed"] = tax_regime.app_installed
	tax_regime.app_installed = _app_installed
	for name, path in REPLACED.items():
		_real[name] = getattr(tax_regime, name)
		setattr(tax_regime, name, path)


def stop_stand_in() -> None:
	"""The module as it is: for tests that count its queries, since the stand-in asks for its rows."""
	for name, value in _real.items():
		setattr(tax_regime, name, value)
	_real.clear()


def _app_installed() -> bool:
	"""Whether a test has recorded a regime. The real answer comes from the cache and costs no query, so this one goes
	past ``frappe.db.sql``, on which the tests of a fixed cost count."""
	if _real["app_installed"]():
		return True
	db = frappe.local.db
	return bool(type(db).sql(db, "select name from `tabDefaultValue` where parent = %s limit 1", (STORE,)))


def _stored(company: str | None) -> list[dict]:
	filters = {"parent": STORE} | ({"defkey": company} if company else {})
	rows = frappe.get_all("DefaultValue", filters=filters, pluck="defvalue")
	return [
		{
			key: date.fromisoformat(value) if key.endswith("date") and value else value
			for key, value in row.items()
		}
		for row in map(json.loads, rows)
	]


def tax_regimes(company: str, start: date, end: date) -> list[dict]:
	"""As erp_germany.identity.tax_regimes: the rows that cover a day of the range, by their first day."""
	return sorted(
		(
			row
			for row in _stored(company)
			if row["from_date"] <= end and (row["to_date"] is None or row["to_date"] >= start)
		),
		key=lambda row: row["from_date"],
	)


def regime_on(rows: Sequence[Mapping], day: date) -> Mapping | None:
	"""As erp_germany.identity_rules.regime_on: the row that covers the day, None for unknown."""
	return next(
		(
			row
			for row in rows
			if row["from_date"] <= day and (row["to_date"] is None or row["to_date"] >= day)
		),
		None,
	)


def recorded(company: str) -> bool:
	if owner_installed():
		return bool(frappe.db.count("Company Tax Regime", {"parent": company, "parenttype": "Company"}))
	return bool(_stored(company))


def clear_regime(company: str) -> None:
	"""No regime of the company: unknown with ERP-Germany, a site without the app otherwise."""
	if owner_installed():
		frappe.db.delete("Company Tax Regime", {"parent": company, "parenttype": "Company"})
	else:
		frappe.db.delete("DefaultValue", {"parent": STORE, "defkey": company})


def record_regime(company: str, *periods: tuple[str, date, date | None]) -> None:
	"""The tax regime of the company is exactly these periods: the kind of VAT taxation, the first and the last day. The
	rows are written without saving the company, which would run every hook of ERPNext's Company."""
	clear_regime(company)
	start_stand_in()
	for number, (kind, start, end) in enumerate(periods, start=1):
		if owner_installed():
			values = {
				"doctype": "Company Tax Regime",
				"parent": company,
				"parenttype": "Company",
				"parentfield": "tax_regimes",
				"idx": number,
				"vat_taxation": kind,
				"small_business": 0,
				"permanent_extension": 0,
				"from_date": start,
				"to_date": end,
			}
		else:
			row = {
				"vat_taxation": kind,
				"from_date": start.isoformat(),
				"to_date": end.isoformat() if end else None,
			}
			values = {
				"doctype": "DefaultValue",
				"parent": STORE,
				"defkey": company,
				"defvalue": json.dumps(row),
			}
		frappe.get_doc(values).db_insert()


def record_always(company: str, kind: str) -> None:
	"""One period of this kind that covers every day the tests use."""
	record_regime(company, (kind, getdate() - timedelta(days=1500), None))


def failing(*args, **values):
	"""A function of ERP-Germany that fails, for the tests that put its name in the place of a working one."""
	raise RuntimeError("the app failed")
