"""What the icons of a page need from the site (icons.py), read for the whole page at once: two
queries (customers and suppliers) when a party appears, one for the images attached to the banks, and the logo
of the company. The number of queries does not grow with the number of rows. Every read goes through ``frappe.get_list``, so a person who may
not read a party gets its initials and never its image."""

import mimetypes
from collections.abc import Collection, Iterable, Sequence

import frappe

from bankbote.reconciliation import icons
from bankbote.reconciliation.facts import BankRow, OwnBankAccount, PartyBankAccount, has_value, normalise_iban

# The field of a party DocType that tells a natural person from a company.
PARTY_KINDS = {"Customer": "customer_type", "Supplier": "supplier_type"}
INDIVIDUAL = "Individual"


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
		if has_value(row.party_type) and has_value(row.party) and row.party_type in PARTY_KINDS
	}
	wanted |= {party for iban, party in by_iban.items() if iban in page_ibans}
	wanted |= {party for party in extra_parties if party[0] in PARTY_KINDS and party[1]}
	images, individuals = _parties(wanted)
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
	)


def _parties(wanted: Collection[tuple[str, str]]) -> tuple[dict[tuple[str, str], str], frozenset]:
	images: dict[tuple[str, str], object] = {}
	individuals = set()
	for party_type, kind_field in PARTY_KINDS.items():
		if not wanted:
			break
		# Both kinds are asked for whenever a party appears, so that the cost of a page is the same whichever
		# kinds its rows happen to have.
		names = sorted(party for kind, party in wanted if kind == party_type) or [""]
		for values in frappe.get_list(
			party_type,
			filters={"name": ["in", names]},
			fields=["name", "image", kind_field],
			limit_page_length=0,
		):
			images[(party_type, values.name)] = values.get("image")
			if values.get(kind_field) == INDIVIDUAL:
				individuals.add((party_type, values.name))
	return icons.safe_images(images), frozenset(individuals)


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
