"""What the capture reads from the site (docs/reconciliation.md, "Capturing a document at the bank transaction"):
the files waiting at a row, the e-invoices among them, the supplier a row or an e-invoice points at, the last
invoice of a supplier and the tax templates of the company. Nothing here writes. The rules are in capture.py and
capture_bundle.py, which have no Frappe."""

import frappe

from bankbote.reconciliation import capture, document_sources, einvoice, money, party_names, reading, views
from bankbote.reconciliation import capture_bundle as bundle
from bankbote.reconciliation import capture_names as names
from bankbote.reconciliation import document_data as dd
from bankbote.reconciliation.facts import BANK_TRANSACTION, PURCHASE_INVOICE, has_value

MAX_FILES = 20
TEMPLATE = "Purchase Taxes and Charges Template"
TEMPLATE_ROW = "Purchase Taxes and Charges"
NO_CONTENT = "no_content"
FILE_FIELDS = ("name", "file_name", "file_url", "file_size", "content_hash", "attached_to_name", "creation")
FOLDER_ROOT = "Home/Bankbote Capture"


def folder_of(bank_transaction: str) -> str:
	"""The folder of ERPNext's File in which the documents wait that were dropped on a bank transaction."""
	return f"{FOLDER_ROOT}/{bank_transaction}"


def ensure_folder(bank_transaction: str) -> str:
	"""The folder of a bank transaction, made with its parent when it is not there; the name the page uploads
	into. A folder is no document of the books, so it is made for the person without their rights on File."""
	parent = "Home"
	for title in (FOLDER_ROOT.rsplit("/", 1)[1], bank_transaction):
		name = f"{parent}/{title}"
		if not frappe.db.exists("File", name):
			frappe.get_doc({"doctype": "File", "file_name": title, "is_folder": 1, "folder": parent}).insert(
				ignore_permissions=True
			)
		parent = name
	return parent


def _attachments_in_force(file: dict, limit: int) -> list[dict]:
	"""The invoices and vouchers that carry a file of the same content and are not cancelled. A cancelled document
	keeps its attachment, but its document is no longer booked: the file is free to be captured again."""
	if not file.content_hash:
		return []
	found = frappe.get_all(
		"File",
		filters={
			"content_hash": file.content_hash,
			"name": ["!=", file.name],
			"attached_to_doctype": ["in", sorted(views.DOCUMENTS)],
		},
		fields=["attached_to_doctype", "attached_to_name"],
		limit_page_length=limit,
	)
	return [
		attachment
		for attachment in found
		if frappe.db.get_value(attachment.attached_to_doctype, attachment.attached_to_name, "docstatus") != 2
	]


def _captured_elsewhere(file: dict) -> bool:
	"""Whether a file of the same content is attached to an invoice or voucher in force already: a file left at the
	bank transaction by an earlier version, which ERPNext will not let the workbench delete, is then done with."""
	return bool(_attachments_in_force(file, 20))


def pending_files(bank_transaction: str) -> list[dict]:
	"""The documents that wait to be captured at the row, oldest first. A file dropped on the row is an
	unattached private File of the person who dropped it, in the folder of the bank transaction (folder_of): it
	hangs on no submitted document, so ERPNext can move and delete it at any time even where the DocType
	protects its attached files. A file an earlier version attached to the bank transaction itself waits too,
	until a file of the same content is attached to an invoice or voucher. A file leaves this list when it is
	attached to an invoice or a voucher."""
	own = frappe.get_all(
		"File",
		filters={
			"folder": folder_of(bank_transaction),
			"owner": frappe.session.user,
			"is_folder": 0,
			"attached_to_name": ["is", "not set"],
		},
		fields=list(FILE_FIELDS),
		limit_page_length=MAX_FILES,
	)
	legacy = [
		file
		for file in frappe.get_all(
			"File",
			filters={
				"attached_to_doctype": BANK_TRANSACTION,
				"attached_to_name": bank_transaction,
				"is_folder": 0,
			},
			fields=list(FILE_FIELDS),
			limit_page_length=MAX_FILES,
		)
		if not _captured_elsewhere(file)
	]
	return sorted(own + legacy, key=lambda file: (file.creation, file.name))[:MAX_FILES]


def read_items(files: list[dict]) -> list[bundle.Item]:
	"""Each file as the pairing needs it: its kind, the data of the e-invoice it holds, for a PDF without one its
	text, for an XML the documents it names, and the name it was dropped with where Frappe stored it under
	another."""
	items = []
	for file in files:
		file_name = file.file_name or file.name
		kind = bundle.kind_of(file_name)
		dropped = bundle.as_dropped(file_name, file.content_hash or "")
		content = document_sources.file_content(file.name) if kind != bundle.OTHER else None
		if content is None:
			items.append(
				bundle.Item(
					file.name,
					file_name,
					kind,
					None,
					NO_CONTENT if kind == bundle.XML else "",
					dropped_name=dropped,
				)
			)
			continue
		result = einvoice.read(content)
		text = bundle.pdf_text(content) if kind == bundle.PDF and not result.data else ""
		items.append(
			bundle.Item(
				file.name,
				file_name,
				kind,
				result.data,
				result.reason if kind == bundle.XML else "",
				text,
				dropped_name=dropped,
				references=einvoice.attached_names(content) if kind == bundle.XML else (),
			)
		)
	return items


def attachment(file: dict) -> tuple[str, str, str, int | None]:
	return file.name, file.file_name or file.name, file.file_url or "", file.file_size or None


# ---------------------------------------------------------------------------------------------------------------
# Suppliers


def _squeezed(text: str) -> str:
	return "".join(text.split()).upper()


def _only(found: list[str]) -> str:
	return found[0] if len(found) == 1 else ""


def _enabled(names_: list[str]) -> list[str]:
	return frappe.get_all("Supplier", filters={"name": ["in", names_ or [""]], "disabled": 0}, pluck="name")


def suppliers_of_row(company: str, values: dict) -> dict:
	"""What the bank transaction says of its supplier, as capture.choose_supplier weighs it: ``party`` the enabled
	supplier ERPNext's own matching wrote on the row, which may be a guess; ``iban_owners`` the enabled suppliers
	whose bank account carries the counterparty's IBAN; ``named`` the one supplier named like the counterparty,
	looked up only where neither is there."""
	row = reading.bank_row(values)
	party = ""
	if row.party_type == "Supplier" and has_value(row.party):
		party = _only(_enabled([row.party]))
	owners = sorted(
		{account.party for account in reading._parties(company, [row]) if account.party_type == "Supplier"}
	)
	named = ""
	if not party and not owners and has_value(row.counterparty_name):
		named = _only(
			frappe.get_all(
				"Supplier",
				filters={"supplier_name": row.counterparty_name.strip(), "disabled": 0},
				pluck="name",
				limit_page_length=2,
			)
		)
	return {"party": party, "iban_owners": owners, "named": named}


def supplier_titles(suppliers: list[str]) -> dict[str, str]:
	"""The name of each supplier, for the sentences of the form."""
	wanted = sorted({name for name in suppliers if name})
	if not wanted:
		return {}
	return {
		supplier.name: supplier.supplier_name or supplier.name
		for supplier in frappe.get_all(
			"Supplier", filters={"name": ["in", wanted]}, fields=["name", "supplier_name"]
		)
	}


def supplier_label(supplier: str) -> str:
	"""A supplier the person put into the form, named by its name with its id behind it; the id alone where the
	supplier does not exist or the person may not read it, so the page shows no name it was not allowed to read."""
	if not supplier or not frappe.db.exists("Supplier", supplier):
		return party_names.label(supplier)
	if not frappe.has_permission("Supplier", "read", doc=supplier):
		return party_names.label(supplier)
	return party_names.label(supplier, frappe.db.get_value("Supplier", supplier, "supplier_name"))


def supplier_of_document(data: dict | None) -> str:
	"""The supplier whose VAT id is the seller's, else the one named like the seller."""
	seller = (data or {}).get("seller") or {}
	vat = _squeezed(str(seller.get("vat_id") or ""))
	if vat:
		found = [
			name
			for name, tax_id in frappe.get_all(
				"Supplier",
				filters={"tax_id": ["is", "set"], "disabled": 0},
				fields=["name", "tax_id"],
				as_list=True,
			)
			if _squeezed(tax_id) == vat
		]
		if found:
			return _only(found)
	name = str(seller.get("name") or "").strip()
	if name:
		return _only(
			frappe.get_all(
				"Supplier", filters={"supplier_name": name, "disabled": 0}, pluck="name", limit_page_length=2
			)
		)
	return ""


# ---------------------------------------------------------------------------------------------------------------
# The last invoice and the tax templates


def last_invoice(company: str, supplier: str) -> dict | None:
	"""Account, cost center and tax template of the supplier's most recent submitted invoice, from its first line,
	and the Item Tax Template each expense account of its lines posted, the first line of an account counting."""
	if not supplier:
		return None
	found = frappe.get_all(
		PURCHASE_INVOICE,
		filters={"company": company, "supplier": supplier, "docstatus": 1, "is_return": 0},
		fields=["name", "taxes_and_charges"],
		order_by="posting_date desc, creation desc",
		limit_page_length=1,
	)
	if not found:
		return None
	item = frappe.get_all(
		"Purchase Invoice Item",
		filters={"parent": found[0].name, "parenttype": PURCHASE_INVOICE},
		fields=["expense_account", "cost_center", "item_tax_template"],
		order_by="idx asc",
		limit_page_length=capture.MAX_LINES,
	)
	posted: dict[str, str] = {}
	for line in item:
		posted.setdefault(line.expense_account or "", line.item_tax_template or "")
	return {
		"name": found[0].name,
		"taxes_and_charges": found[0].taxes_and_charges or "",
		"expense_account": item[0].expense_account if item else "",
		"cost_center": item[0].cost_center if item else "",
		"item_tax_template": (item[0].item_tax_template or "") if item else "",
		"item_tax_templates": posted,
	}


def template_rows(templates: list[str]) -> dict[str, list[dict]]:
	"""The tax rows of the templates, in their order."""
	rows: dict[str, list[dict]] = {name: [] for name in templates}
	if not templates:
		return rows
	for row in frappe.get_all(
		TEMPLATE_ROW,
		filters={"parenttype": TEMPLATE, "parent": ["in", templates]},
		fields=["parent", "account_head", "charge_type", "rate", "add_deduct_tax"],
		order_by="parent asc, idx asc",
	):
		rows[row.pop("parent")].append(row)
	return rows


def template_rows_in_full(template: str) -> list[dict]:
	"""The tax rows of a template as an invoice takes them over: every field of the row, without those a row
	has by being a row of that template. A template is the company's configuration and offered by name
	(tax_templates); the roles of the page may select it but not always read it, so the rows are read without
	the permission on the template."""
	from frappe.model import child_table_fields, default_fields

	rows = []
	for values in frappe.get_all(
		TEMPLATE_ROW,
		filters={"parenttype": TEMPLATE, "parent": template},
		fields=["*"],
		order_by="idx asc",
	):
		for fieldname in (*default_fields, *child_table_fields):
			values.pop(fieldname, None)
		rows.append(values)
	return rows


def item_tax_templates(company: str) -> list[dict]:
	"""The enabled Item Tax Templates of the company with the rate each carries (the highest of its rows that apply: a chart rates the input tax account and the
	account of the reverse charge with the same rate)
	and the tax accounts it names: where a chart keeps the rates of its tax templates."""
	found = frappe.get_all(
		"Item Tax Template", filters={"company": company, "disabled": 0}, pluck="name", order_by="name asc"
	)
	rows: dict[str, list[dict]] = {name: [] for name in found}
	if found:
		for row in frappe.get_all(
			"Item Tax Template Detail",
			filters={"parenttype": "Item Tax Template", "parent": ["in", found]},
			fields=["parent", "tax_type", "tax_rate", "not_applicable"],
			order_by="parent asc, idx asc",
		):
			rows[row.pop("parent")].append(row)
	return [
		{
			"name": name,
			"rate": max(
				(money.to_decimal(row.tax_rate or 0) for row in rows[name] if not row.not_applicable),
				default=money.ZERO,
			),
			"accounts": frozenset(row.tax_type for row in rows[name] if not row.not_applicable),
		}
		for name in found
	]


def tax_templates(company: str) -> tuple[list[dict], dict[str, list[dict]], list[dict]]:
	"""The enabled purchase tax templates of the company with the rate each takes from the net total (None where
	it takes none that way), their rows, and the Item Tax Templates. A template is ``item_mode`` where its rows
	carry no rate (every row is on the net total with rate 0, adding or deducting) and an Item Tax Template of the company names one of its tax accounts: the
	rate then comes from the Item Tax Template of each line. A template ``deducts`` where a row deducts, as one for a
	reverse charge or an intra-community acquisition adds the input tax and deducts the tax owed. That is read from
	the data of the company, never from names."""
	found = frappe.get_all(
		TEMPLATE, filters={"company": company, "disabled": 0}, pluck="name", order_by="name asc"
	)
	rows = template_rows(found)
	items = item_tax_templates(company)
	named = set().union(*(item["accounts"] for item in items)) if items else set()
	templates = []
	for name in found:
		rate = capture.template_rate(rows[name])
		item_mode = capture.carries_no_rate(rows[name]) and any(
			row["account_head"] in named for row in rows[name]
		)
		templates.append(
			{
				"name": name,
				"rate": rate,
				"item_mode": item_mode,
				"deducts": capture.has_deduction(rows[name]),
			}
		)
	return templates, rows, items


# ---------------------------------------------------------------------------------------------------------------
# Refusals that need the site


def already_attached(file: dict) -> dict | None:
	"""The invoice or voucher in force that carries a file of the same content, which the person may read; a
	cancelled one does not count."""
	for found in _attachments_in_force(file, 20):
		if frappe.has_permission(found.attached_to_doctype, "read", doc=found.attached_to_name):
			return {"doctype": found.attached_to_doctype, "name": found.attached_to_name}
	return None


def invoice_of_supplier(supplier: str, bill_no: str) -> str:
	"""A purchase invoice of the supplier with this number that is not cancelled, the person may read."""
	for name in frappe.get_all(
		PURCHASE_INVOICE,
		filters={"supplier": supplier, "bill_no": bill_no, "docstatus": ["<", 2]},
		pluck="name",
		limit_page_length=5,
	):
		if frappe.has_permission(PURCHASE_INVOICE, "read", doc=name):
			return name
	return ""


def captured_invoices(bank_transaction: str, payment_entry: str) -> list[dict]:
	"""The purchase invoices the workbench captured at this row that the payment entry pays and the person may
	cancel: the ones whose remark is the capture's."""
	references = frappe.get_all(
		"Payment Entry Reference",
		filters={
			"parent": payment_entry,
			"parenttype": "Payment Entry",
			"reference_doctype": PURCHASE_INVOICE,
		},
		pluck="reference_name",
	)
	beginnings = reading._remark_beginnings(bank_transaction, names.TEMPLATES[names.CAPTURE_REMARK])
	found = []
	for invoice in dict.fromkeys(references):
		values = frappe.db.get_value(PURCHASE_INVOICE, invoice, ["remarks", "docstatus"], as_dict=True)
		if (
			values
			and values.docstatus == 1
			and any((values.remarks or "").startswith(beginning) for beginning in beginnings)
			and frappe.has_permission(PURCHASE_INVOICE, "cancel", doc=invoice)
		):
			found.append({"doctype": PURCHASE_INVOICE, "name": invoice})
	return found


# ---------------------------------------------------------------------------------------------------------------
# What the page is given


def _document(group: bundle.Group, files: dict[str, dict]) -> dict:
	"""A document of the drop for the page: its files with their parts, how it looks beside the booking and the
	data of its e-invoice."""
	members = [
		{
			**{"name": item.name, "file_name": item.file_name, "part": part},
			"size": files[item.name].file_size or None,
		}
		for item, part in group.members
	]
	data = None
	if group.data:
		holder = next(item for item, _part in group.members if item.data)
		data = {**group.data, "file": holder.name, "file_name": holder.file_name}
		data = dd.with_country_names(data, document_sources.country_names(dd.country_codes(data)))
	attachments = views.attachments(
		PURCHASE_INVOICE, "", [attachment(files[item.name]) for item, _part in group.members]
	)
	return {
		"id": group.id,
		"title": group.members[0][0].file_name,
		"files": members,
		"attachments": attachments,
		"data": data,
		"notes": list(group.notes),
	}


def documents(files: list[dict]) -> list[dict]:
	"""The documents of the files waiting at a row: paired by the rules of the bundle."""
	by_name = {file.name: file for file in files}
	return [_document(group, by_name) for group in bundle.pair(read_items(files))]
