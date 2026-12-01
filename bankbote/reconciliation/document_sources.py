"""The data of the documents of one detail, read from the site (docs/reconciliation.md, "The data of a document"):
an e-invoice among the files of a document, the answer of a provider app under the hook
`bankbote_document_data_providers`, and the posted document itself. The e-invoice wins over the provider and the
provider over the posted document.

The files and the providers cost the most, so only the first MAX_DOCUMENTS documents of a detail are looked at
for them, and at most MAX_FILES files are read; every other document has the data of its posted document. A file
or a provider that fails costs the document its data from that source and nothing else: the page keeps working,
and a provider that failed is logged once per request. Nothing here writes."""

import dataclasses
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager, suppress

import frappe

from bankbote.reconciliation import document_data as dd
from bankbote.reconciliation import einvoice
from bankbote.reconciliation.facts import PURCHASE_INVOICE, SALES_INVOICE

MAX_DOCUMENTS = 12
MAX_FILES = 15
MAX_ROWS = 20000
"""At most this many lines and tax rows of the posted documents of one detail are read."""
LOG_TITLE = "Bankbote: a provider of document data failed"
CACHE = "bankbote_document_data"

HEADER_FIELDS = (
	"company",
	"posting_date",
	"due_date",
	"currency",
	"net_total",
	"total_taxes_and_charges",
	"grand_total",
	"total_advance",
	"rounding_adjustment",
	"outstanding_amount",
	"discount_amount",
	"is_return",
	"conversion_rate",
)
PARTY_FIELDS = {
	SALES_INVOICE: ("customer", "customer_name", "po_no"),
	PURCHASE_INVOICE: ("supplier", "supplier_name", "bill_no", "bill_date"),
}
TABLES = {
	SALES_INVOICE: ("Sales Invoice Item", "Sales Taxes and Charges"),
	PURCHASE_INVOICE: ("Purchase Invoice Item", "Purchase Taxes and Charges"),
}
ITEM_FIELDS = (
	"parent",
	"idx",
	"item_name",
	"item_code",
	"qty",
	"uom",
	"price_list_rate",
	"discount_percentage",
	"discount_amount",
	"rate",
	"amount",
)
TAX_FIELDS = ("parent", "name", "description", "account_head", "rate", "tax_amount", "charge_type")

Key = tuple[str, str]
Files = Sequence[tuple[str, str, str, int | None]]


@contextmanager
def _quiet() -> Iterator[None]:
	"""Drops what a failed call left for the desk: a message the person did not ask for."""
	log = frappe.local.message_log
	count = len(log)
	try:
		yield
	except Exception:
		del log[count:]
		raise


def _cache() -> dict:
	return frappe.local.cache.setdefault(CACHE, {})


@dataclasses.dataclass
class Budget:
	"""What one detail may still read: documents whose files and providers are looked at, and files."""

	documents: int = dataclasses.field(default_factory=lambda: MAX_DOCUMENTS)
	files: int = dataclasses.field(default_factory=lambda: MAX_FILES)


# ---------------------------------------------------------------------------------------------------------------
# E-invoices


def file_content(file: str) -> bytes | None:
	"""The bytes of a file, at most einvoice.MAX_BYTES and one more; None for a remote file, one that is not on
	disk or one whose path Frappe refuses."""
	try:
		with _quiet():
			document = frappe.get_doc("File", file)
			if document.is_folder or document.is_remote_file:
				return None
			path = document.get_full_path()
		# nosemgrep: frappe-security-file-traversal -- the path is the one File.get_full_path gave, which refuses any outside the files directories
		with open(path, "rb") as stream:
			return stream.read(einvoice.MAX_BYTES + 1)
	except Exception:
		return None


def _candidate_files(files: Files) -> Iterator[tuple[str, str]]:
	for file, file_name, _url, size in files:
		if file_name.lower().endswith((".xml", ".pdf")) and (size is None or size <= einvoice.MAX_BYTES):
			yield file, file_name


def e_invoice(files: Files, budget: Budget) -> dict | None:
	"""The data of the first file that is an e-invoice, with the file it came from; none when no file of the
	document is one, or when the budget of files is used up. A file is parsed once per request."""
	cache = _cache()
	for file, file_name in _candidate_files(files):
		if ("file", file) not in cache:
			if budget.files <= 0:
				return None
			budget.files -= 1
			content = file_content(file)
			cache[("file", file)] = einvoice.read(content).data if content is not None else None
		data = cache[("file", file)]
		if data is not None:
			return {**data, "file": file, "file_name": file_name}
	return None


# ---------------------------------------------------------------------------------------------------------------
# Providers


def _log_failure(entry: str) -> None:
	"""Once per provider and request; a failing error log must not break the page."""
	failed = _cache().setdefault("failed", set())
	if entry not in failed:
		failed.add(entry)
		with suppress(Exception):
			frappe.log_error(title=LOG_TITLE, defer_insert=True)


def providers() -> list[tuple[str, object]]:
	"""The providers of this request that speak interface 1, in the order of the hook: (entry, object). One that
	cannot be resolved or does not describe itself as such is left out and logged once."""
	cache = _cache()
	if "providers" not in cache:
		found = []
		for entry in dict.fromkeys(frappe.get_hooks(dd.HOOK)):
			try:
				with _quiet():
					provider = frappe.get_attr(entry)
					usable = dd.described(provider.describe())
			except Exception:
				usable = False
			if usable:
				found.append((entry, provider))
			else:
				_log_failure(entry)
		cache["providers"] = found
	return cache["providers"]


def from_provider(doctype: str, name: str) -> dict | None:
	"""The data the first provider that has some gives for the document; a provider that raises or answers
	something else is ignored."""
	cache = _cache()
	key = ("provider", doctype, name)
	if key not in cache:
		cache[key] = None
		for entry, provider in providers():
			try:
				with _quiet():
					data = dd.fit(provider.document_data(doctype, name))
			except Exception:
				_log_failure(entry)
				continue
			if data is not None:
				cache[key] = data
				break
	return cache[key]


# ---------------------------------------------------------------------------------------------------------------
# The posted documents


def posted_values(documents: Sequence[Key]) -> dict[Key, tuple[dict, list[dict], list[dict]]]:
	"""The fields, lines and tax rows of the invoices among the documents: four queries per kind of invoice. Each tax
	row carries what ERPNext computed for it per item (``computed``: rate and taxable amount of its Item Wise Tax
	Detail rows, in company currency). The documents are the ones the person got through their permissions."""
	wanted: dict[str, set[str]] = {}
	for doctype, name in documents:
		if doctype in TABLES:
			wanted.setdefault(doctype, set()).add(name)
	found: dict[Key, tuple[dict, list[dict], list[dict]]] = {}
	for doctype, names in wanted.items():
		items_doctype, taxes_doctype = TABLES[doctype]
		ordered = sorted(names)
		items: dict[str, list[dict]] = {}
		taxes: dict[str, list[dict]] = {}
		item_rows = frappe.get_all(
			items_doctype,
			filters={"parenttype": doctype, "parent": ["in", ordered]},
			fields=list(ITEM_FIELDS),
			order_by="parent asc, idx asc",
			limit_page_length=MAX_ROWS,
		)
		tax_rows = frappe.get_all(
			taxes_doctype,
			filters={"parenttype": doctype, "parentfield": "taxes", "parent": ["in", ordered]},
			fields=list(TAX_FIELDS),
			order_by="parent asc, idx asc",
			limit_page_length=MAX_ROWS,
		)
		if MAX_ROWS in (len(item_rows), len(tax_rows)):
			# Some document may be cut short, and a table that stops early would pass for the whole.
			continue
		computed: dict[str, list[dict]] = {}
		for detail in frappe.get_all(
			"Item Wise Tax Detail",
			filters={"parenttype": doctype, "parent": ["in", ordered]},
			fields=["tax_row", "rate", "taxable_amount"],
		):
			computed.setdefault(detail.pop("tax_row"), []).append(detail)
		for item in item_rows:
			items.setdefault(item.pop("parent"), []).append(item)
		for tax in tax_rows:
			tax["computed"] = computed.get(tax.pop("name"), [])
			taxes.setdefault(tax.pop("parent"), []).append(tax)
		for values in frappe.get_all(
			doctype,
			filters={"name": ["in", ordered]},
			fields=["name", *HEADER_FIELDS, *PARTY_FIELDS[doctype]],
		):
			found[(doctype, values.name)] = (values, items.get(values.name, []), taxes.get(values.name, []))
	return found


# ---------------------------------------------------------------------------------------------------------------


def country_names(codes: set[str]) -> dict[str, str]:
	"""The names of the countries with these ISO codes in the language of the person, one query for all of them:
	a Country is named by its English name and has its code in lower case; the desk translates the name."""
	if not codes:
		return {}
	return {
		country.code.upper(): frappe._(country.name)
		for country in frappe.get_all(
			"Country",
			filters={"code": ["in", sorted(code.lower() for code in codes)]},
			fields=["name", "code"],
		)
		if country.code
	}


def read(documents: Sequence[Key], files: Mapping[Key, Files]) -> dict[Key, dict]:
	"""The data of each document that has some, by (doctype, name): from an e-invoice among its files, else from
	a provider, else from the posted document; the first MAX_DOCUMENTS documents are looked at for the first
	two. An e-invoice carries where the posted document differs from it. ``files`` are the files of the
	documents as reading.files gives them."""
	posted = posted_values(documents)
	budget = Budget()
	found: dict[Key, dict] = {}
	for key in dict.fromkeys(documents):
		doctype, name = key
		own = posted.get(key)
		data = None
		if budget.documents > 0:
			budget.documents -= 1
			data = e_invoice(files.get(key, ()), budget)
			if data is not None and own is not None:
				data = {**data, "differences": dd.differences(data, dd.comparable(doctype, own[0]))}
			data = data or from_provider(doctype, name)
		data = data or (dd.posted(doctype, *own) if own is not None else None)
		if data is not None:
			found[key] = data
	names = country_names(set().union(*(dd.country_codes(data) for data in found.values())))
	return {key: dd.with_country_names(data, names) for key, data in found.items()}
