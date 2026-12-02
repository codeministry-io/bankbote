"""What the icons of a page need from the site (icons.py), read for the whole page at once: two
queries (customers and suppliers) when a party appears, which also read the names of the parties for their labels
(party_names.py), one more for the names of employees when an employee appears, one for the images attached to the banks, and the logo
of the company; when the company switched a logo provider on, one more for the logos the provider job cached
(logo_job.py). The number of queries does not grow with the number of rows. Every read goes through
``frappe.get_list``, so a person who may not read a party gets its initials and never its image."""

import mimetypes
from collections.abc import Collection, Iterable, Mapping, Sequence

import frappe

from bankbote.reconciliation import icons, logos
from bankbote.reconciliation.facts import BankRow, OwnBankAccount, PartyBankAccount, has_value, normalise_iban

# The field of a party DocType that tells a natural person from a company.
PARTY_KINDS = {"Customer": "customer_type", "Supplier": "supplier_type"}
# The field that holds the name of a party, of every party type a row or a candidate may name.
NAME_FIELDS = {"Customer": "customer_name", "Supplier": "supplier_name", "Employee": "employee_name"}
INDIVIDUAL = "Individual"
SETTINGS = "Reconciliation Settings"


def lookups(
	company: str,
	accounts: Sequence[OwnBankAccount],
	parties: Sequence[PartyBankAccount],
	rows: Sequence[BankRow],
	extra_parties: Iterable[tuple[str, str]] = (),
) -> icons.Lookups:
	"""The lookups for the icons of ``rows`` and of the parties of their candidates (``extra_parties``)."""
	by_iban = icons.party_by_iban((party.iban, party.party_type, party.party) for party in parties)
	page_ibans = {normalise_iban(row.counterparty_iban) for row in rows if has_value(row.counterparty_iban)}
	wanted = {
		(row.party_type, row.party)
		for row in rows
		if has_value(row.party_type) and has_value(row.party) and row.party_type in NAME_FIELDS
	}
	wanted |= {party for iban, party in by_iban.items() if iban in page_ibans}
	wanted |= {party for party in extra_parties if party[0] in NAME_FIELDS and party[1]}
	images, individuals, websites, names = _parties(wanted)
	on = logos_on(company)
	own_ibans = frozenset(normalise_iban(account.iban) for account in accounts if has_value(account.iban))
	return icons.Lookups(
		party_images=images,
		party_by_iban=by_iban,
		individuals=individuals,
		own_ibans=own_ibans,
		company_logo=icons.site_file(frappe.get_cached_value("Company", company, "company_logo"))
		if own_ibans
		else "",
		aliases=icons.brand_table(),
		domain_logos=cached_logos(company) if on else {},
		party_domains=_party_domains(websites, individuals) if on else {},
		party_names=names,
	)


def logos_on(company: str) -> bool:
	"""Whether the company switched a logo provider on."""
	return frappe.get_cached_value(SETTINGS, company, "logo_provider") in logos.PROVIDERS


def cached_logos(company: str) -> dict[str, str]:
	"""The logo files the provider job cached for the company, by domain, in one query."""
	found: dict[str, str] = {}
	for values in frappe.get_list(
		"File",
		filters={
			"attached_to_doctype": SETTINGS,
			"attached_to_name": company,
			"file_name": ["like", f"{logos.NAME_PREFIX}%"],
			"is_folder": 0,
		},
		fields=["file_name", "file_url"],
		order_by="creation asc, name asc",
		limit_page_length=0,
	):
		domain = logos.domain_of(values.file_name)
		if domain and domain not in found and (url := icons.site_file(values.file_url)):
			found[domain] = url
	return found


def _party_domains(websites: dict, individuals: frozenset) -> dict[tuple[str, str], str]:
	"""The domain of the website of each party that is a company; a person's website is never used."""
	return {
		party: host
		for party, website in websites.items()
		if party not in individuals and (host := logos.host_of(website))
	}


def bank_logos(accounts: Iterable[Mapping]) -> dict[str, str]:
	"""The cached logo of the website of each bank account's bank, by the account's name, for the companies that
	switched a provider on: one query for the websites of the banks and one per such company for the logos."""
	by_company: dict[str, list[Mapping]] = {}
	for account in accounts:
		if account.get("bank") and logos_on(account["company"]):
			by_company.setdefault(account["company"], []).append(account)
	if not by_company:
		return {}
	banks = {account["bank"] for rows in by_company.values() for account in rows}
	hosts = {
		values.name: logos.host_of(values.website)
		for values in frappe.get_list(
			"Bank", filters={"name": ["in", sorted(banks)]}, fields=["name", "website"], limit_page_length=0
		)
	}
	found: dict[str, str] = {}
	for company, rows in by_company.items():
		cached = cached_logos(company)
		for account in rows:
			if (url := cached.get(hosts.get(account["bank"]) or "")) is not None:
				found[account["name"]] = url
	return found


def _parties(
	wanted: Collection[tuple[str, str]],
) -> tuple[dict[tuple[str, str], str], frozenset, dict, dict[tuple[str, str], str]]:
	images: dict[tuple[str, str], object] = {}
	websites: dict[tuple[str, str], object] = {}
	names: dict[tuple[str, str], str] = {}
	individuals = set()
	customers_and_suppliers = {party for party in wanted if party[0] in PARTY_KINDS}
	for party_type, kind_field in PARTY_KINDS.items():
		if not customers_and_suppliers:
			break
		# Both kinds are asked for whenever a party appears, so that the cost of a page is the same whichever
		# kinds its rows happen to have.
		chosen = sorted(party for kind, party in wanted if kind == party_type) or [""]
		name_field = NAME_FIELDS[party_type]
		for values in frappe.get_list(
			party_type,
			filters={"name": ["in", chosen]},
			fields=["name", "image", "website", kind_field, name_field],
			limit_page_length=0,
		):
			images[(party_type, values.name)] = values.get("image")
			websites[(party_type, values.name)] = values.get("website")
			names[(party_type, values.name)] = values.get(name_field) or ""
			if values.get(kind_field) == INDIVIDUAL:
				individuals.add((party_type, values.name))
	employees = sorted(party for kind, party in wanted if kind == "Employee")
	if employees:
		for values in frappe.get_list(
			"Employee",
			filters={"name": ["in", employees]},
			fields=["name", NAME_FIELDS["Employee"]],
			limit_page_length=0,
		):
			names[("Employee", values.name)] = values.get(NAME_FIELDS["Employee"]) or ""
	return icons.safe_images(images), frozenset(individuals), websites, names


def bank_images(banks: Collection[str]) -> dict[str, str]:
	"""The first image file attached to each bank, by the bank's name, in one query. ERPNext's Bank has no image
	field; a file attached to the Bank is its logo."""
	names = sorted(bank for bank in banks if bank)
	if not names:
		return {}
	found: dict[str, str] = {}
	for values in frappe.get_list(
		"File",
		filters={"attached_to_doctype": "Bank", "attached_to_name": ["in", names], "is_folder": 0},
		fields=["attached_to_name", "file_url", "file_name"],
		order_by="creation asc, name asc",
		limit_page_length=0,
	):
		kind = mimetypes.guess_type(values.file_name or values.file_url or "")[0] or ""
		if values.attached_to_name in found or not kind.startswith("image/"):
			continue
		if url := icons.site_file(values.file_url):
			found[values.attached_to_name] = url
	return found
