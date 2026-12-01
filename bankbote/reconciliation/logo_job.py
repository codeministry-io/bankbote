"""The background job that caches the logos of a switched-on logo provider (logos.py) as private files of the
site. It runs from the scheduler, never in a page request, and never raises: a company whose run fails is logged
by the kind of error and the next one is tried.

Per company with a provider and a key, one run
1. collects the domains that have no cached logo yet: the brands the alias table recognises in the counterparty
   names of the company's recent bank transactions, the website of the customers and suppliers that appear on
   them and are companies (never a person), and the website of the banks of its bank accounts;
2. asks the provider for at most ``logos.BATCH_SIZE`` of them, one at a time and below its rate limit;
3. stores each logo as a private File attached to the company's Reconciliation Settings, named
   ``bankbote-logo-<domain>.<ext>``, and each domain without a logo as a File ``bankbote-logo-miss-<domain>.txt``
   that keeps it from being asked again for ``logos.MISS_RETRY_DAYS`` days.

Only the domain leaves the site. The key is read from the Password field of the settings and is not logged."""

import dataclasses
from datetime import timedelta

import frappe
import requests
from frappe.utils import add_days, now_datetime, today

from bankbote.reconciliation import brands, icons, logos

SETTINGS = "Reconciliation Settings"
JOB = "bankbote.reconciliation.logo_job.run"
TRANSACTION = "Bank Transaction"
PARTY_KINDS = {"Customer": "customer_type", "Supplier": "supplier_type"}
INDIVIDUAL = "Individual"
RECENT_DAYS = 90
ROW_LIMIT = 2000


class RequestsClient:
	"""The HTTP client of the job: ``requests``, which Frappe ships, without following redirects, reading at most
	``logos.MAX_BYTES`` + 1 bytes of an answer."""

	def get(self, request: logos.Request, *, timeout: float) -> logos.Response:
		with requests.get(
			request.url, headers=dict(request.headers), timeout=timeout, allow_redirects=False, stream=True
		) as response:
			body = response.raw.read(logos.MAX_BYTES + 1, decode_content=True)
			return logos.Response(response.status_code, dict(response.headers), body)


def run() -> None:
	"""The scheduled job: every company that switched a provider on."""
	for company in frappe.get_all(
		SETTINGS, filters={"enabled": 1, "logo_provider": ["in", list(logos.PROVIDERS)]}, pluck="company"
	):
		try:
			run_company(company)
		except Exception as error:
			# Only the kind of error is logged: its text could carry a domain or a key.
			frappe.logger("bankbote").warning("logo job for %s failed: %s", company, type(error).__name__)


def run_company(company: str, client: logos.Client | None = None) -> logos.Summary | None:
	"""One run for one company; None when it has no provider or no key, in which case nothing is requested."""
	settings = frappe.get_doc(SETTINGS, company)
	key = settings.get_password("logo_provider_key", raise_exception=False)
	provider = logos.start(settings.logo_provider, key, client or RequestsClient())
	if provider is None:
		return None
	cached, missed = _cached(company)
	todo = logos.plan(wanted_domains(company), cached=cached, missed=missed, limit=logos.BATCH_SIZE)
	summary = logos.run_batch(
		provider, todo, save=lambda logo: _save(company, logo), miss=lambda domain: _miss(company, domain)
	)
	frappe.logger("bankbote").info("logo job for %s: %s", company, dataclasses.asdict(summary))
	return summary


def wanted_domains(company: str) -> set[str]:
	"""The domains whose logo the company may want: see the module description."""
	meta = frappe.get_meta(TRANSACTION)
	fields = [name for name in ("bank_party_name", "party_type", "party") if meta.has_field(name)]
	rows = frappe.get_all(
		TRANSACTION,
		filters={"company": company, "docstatus": 1, "date": [">=", add_days(today(), -RECENT_DAYS)]},
		fields=fields,
		order_by="date desc",
		limit_page_length=ROW_LIMIT,
	)
	parties = {(row.get("party_type"), row.get("party")) for row in rows if row.get("party")}
	websites, individuals = _party_websites(parties)
	domains = {host for site in websites.values() if (host := logos.host_of(site))}
	table = icons.brand_table()
	for row in rows:
		party = (row.get("party_type"), row.get("party"))
		name = (row.get("bank_party_name") or row.get("party") or "").strip()
		if name and party not in individuals and (brand := brands.match(name, table)) and brand.domain:
			domains.add(brand.domain)
	domains |= _bank_domains(company)
	return domains


def _party_websites(parties: set[tuple]) -> tuple[dict[tuple[str, str], str], set[tuple[str, str]]]:
	websites: dict[tuple[str, str], str] = {}
	individuals: set[tuple[str, str]] = set()
	for party_type, kind_field in PARTY_KINDS.items():
		names = sorted(party for kind, party in parties if kind == party_type)
		if not names:
			continue
		for values in frappe.get_all(
			party_type,
			filters={"name": ["in", names]},
			fields=["name", "website", kind_field],
			limit_page_length=0,
		):
			if values.get(kind_field) == INDIVIDUAL:
				individuals.add((party_type, values.name))
			elif values.get("website"):
				websites[(party_type, values.name)] = values.website
	return websites, individuals


def _bank_domains(company: str) -> set[str]:
	banks = frappe.get_all(
		"Bank Account",
		filters={"company": company, "is_company_account": 1},
		pluck="bank",
		limit_page_length=0,
	)
	banks = sorted({bank for bank in banks if bank})
	if not banks:
		return set()
	sites = frappe.get_all("Bank", filters={"name": ["in", banks]}, pluck="website", limit_page_length=0)
	return {host for site in sites if (host := logos.host_of(site))}


def _files(company: str, prefix: str) -> list[dict]:
	return frappe.get_all(
		"File",
		filters={
			"attached_to_doctype": SETTINGS,
			"attached_to_name": company,
			"file_name": ["like", f"{prefix}%"],
			"is_folder": 0,
		},
		fields=["name", "file_name", "creation"],
		order_by="creation asc",
		limit_page_length=0,
	)


def _cached(company: str) -> tuple[set[str], set[str]]:
	"""The domains with a cached logo and those with a recent miss; a miss older than ``MISS_RETRY_DAYS`` is removed
	so that the domain is asked for again."""
	files = _files(company, logos.NAME_PREFIX)
	cached = {domain for item in files if (domain := logos.domain_of(item.file_name))}
	missed: set[str] = set()
	limit = now_datetime() - timedelta(days=logos.MISS_RETRY_DAYS)
	for item in files:
		if not (domain := logos.missed_domain(item.file_name)):
			continue
		if item.creation < limit:
			frappe.delete_doc("File", item.name, ignore_permissions=True, force=True)
		else:
			missed.add(domain)
	return cached, missed


def _attach(company: str, file_name: str, content: bytes) -> None:
	frappe.get_doc(
		{
			"doctype": "File",
			"file_name": file_name,
			"attached_to_doctype": SETTINGS,
			"attached_to_name": company,
			"is_private": 1,
			"content": content,
		}
	).insert(ignore_permissions=True)


def _save(company: str, logo: logos.Logo) -> None:
	_attach(company, logos.logo_name(logo.domain, logo.extension), logo.content)


def _miss(company: str, domain: str) -> None:
	_attach(company, logos.miss_name(domain), b"miss")


def status(company: str) -> dict:
	"""What the settings form shows: how many logos are cached, how many domains have no logo, when the job last
	ran."""
	files = _files(company, logos.NAME_PREFIX)
	last = frappe.db.get_value("Scheduled Job Type", {"method": JOB}, "last_execution")
	return {
		"cached": sum(1 for item in files if logos.domain_of(item.file_name)),
		"missed": sum(1 for item in files if logos.missed_domain(item.file_name)),
		"last_run": str(last) if last else "",
	}
