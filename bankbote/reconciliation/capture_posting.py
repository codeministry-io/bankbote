"""Capturing a document at a bank transaction, as the person who reconciles (docs/reconciliation.md, "Capturing a
document at the bank transaction"): what the page is given for the files waiting at a row, the preview of the
invoices and of the payment, the booking of both in one step, and the removal and attaching of files.

The preview creates the invoices for real, reads what ERPNext made of them, builds the payment against them and
rolls everything back: what the person is shown is what ERPNext computed, never an estimate. The booking creates
the same invoices in the savepoint of the posting, builds the payment again, refuses when the two differ, moves
the files from the row to their invoices and books the payment with the workbench's own path (posting.book), so
that an invoice, its payment and the reconciliation are made together or not at all."""

from collections.abc import Callable, Collection, Sequence
from contextlib import suppress
from datetime import date

import frappe
from frappe import _
from frappe.utils import getdate

from bankbote.reconciliation import capture, money, party_names, posting, reading
from bankbote.reconciliation import capture_bundle as bundle
from bankbote.reconciliation import capture_names as names
from bankbote.reconciliation import capture_reading as capturing
from bankbote.reconciliation.facts import (
	JOURNAL_ENTRY,
	PAYMENT_ENTRY,
	PURCHASE_INVOICE,
	SALES_INVOICE,
)
from bankbote.reconciliation.reading import Proposals, Refused, refuse

ATTACHABLE = (SALES_INVOICE, PURCHASE_INVOICE, PAYMENT_ENTRY, JOURNAL_ENTRY)
MAX_DOCUMENTS = 20
DEFAULT_UOM = "Nos"

NOT_WAITING = "{0} is not a document waiting at bank transaction {1}. Reload it."
NO_RIGHT_TO_CREATE = (
	"You may not create and submit purchase invoices, so a document cannot be captured as one. Attach it to an "
	"existing invoice or voucher, or ask an Accounts Manager."
)
FILE_ALREADY_ATTACHED = "{0} was not added: the same file is already attached to {1} {2}."
FILE_ALREADY_WAITING = "{0} was not added: the same file already waits at this bank transaction as {1}."
SUPPLIER_INVOICE_EXISTS = (
	"The invoice number {0} of supplier {1} is already booked in {2}. Attach the document to it instead."
)
FORM_INCOMPLETE = "The form is not complete: {0}"
TEMPLATE_NOT_OFFERED = "The tax template {0} is not an enabled template of {1}."
TOO_MANY_DOCUMENTS = "At most {0} documents can be captured at once."
NO_DOCUMENTS = "Add a document to capture."
DOCUMENT_TWICE = "A file belongs to one document only."
TOTAL_DIFFERS = "{0} The invoice was not created."
DIFFERENCE_NOT_ACCEPTED = (
	"The invoices total differently from the bank transaction, and the difference was not accepted. {0}"
)
NOT_ATTACHABLE = (
	"A document can be attached to a sales or purchase invoice, a payment entry or a journal entry."
)
TARGET_NOT_FOUND = "{0} {1} was not found among the documents of {2} that you may change."
NO_FILES = "Choose the files to attach."
FILE_PROTECTED = (
	"{0} was dropped by an earlier version and hangs on the bank transaction, whose DocType protects its attached "
	"files, so it cannot be removed here. Capture it, or ask a person who may change the property Protect "
	"Attached Files."
)
MESSAGES = (
	NOT_WAITING,
	NO_RIGHT_TO_CREATE,
	FILE_ALREADY_ATTACHED,
	FILE_ALREADY_WAITING,
	SUPPLIER_INVOICE_EXISTS,
	FORM_INCOMPLETE,
	TEMPLATE_NOT_OFFERED,
	TOO_MANY_DOCUMENTS,
	NO_DOCUMENTS,
	DOCUMENT_TWICE,
	TOTAL_DIFFERS,
	DIFFERENCE_NOT_ACCEPTED,
	NOT_ATTACHABLE,
	TARGET_NOT_FOUND,
	NO_FILES,
	FILE_PROTECTED,
)


def _posting_reason(company: str, bank_date) -> Callable[[date], dict | None]:
	"""Why a date needs a choice as the posting date of an invoice the payment of this bank date pays: the locks of
	ERPNext on posting a Purchase Invoice (reading.period_check), a date after the payment, a date in another fiscal
	year than the payment."""
	from erpnext.accounts.utils import get_fiscal_year

	found = get_fiscal_year(bank_date, company=company, raise_on_missing=False)
	year = (getdate(found[1]), getdate(found[2])) if found else None

	def reason(day: date) -> dict | None:
		closed = not reading.period_check(company, PURCHASE_INVOICE, day)["passed"]
		return capture.posting_reason(day, getdate(bank_date), year, closed)

	return reason


def can_create() -> bool:
	return bool(
		frappe.has_permission(PURCHASE_INVOICE, "create")
		and frappe.has_permission(PURCHASE_INVOICE, "submit")
	)


def _sentence_text(sentence: dict) -> str:
	return _(sentence["template"]).format(**sentence["params"])


# ---------------------------------------------------------------------------------------------------------------
# What the page is given


def state(values: dict) -> dict:
	"""The documents waiting at the row, each with its files, its e-invoice and, when an invoice is to be
	captured, the form pre-filled with what is known without a model."""
	row = reading.bank_row(values)
	files = capturing.pending_files(values.name)
	mode = capture.mode(row.direction, row.unallocated)
	answer = {
		"ok": True,
		"bank_transaction": values.name,
		"mode": mode,
		"kind": names.CAPTURE_INVOICE if mode == capture.INVOICE else names.ATTACH_DOCUMENT,
		"can_create": can_create(),
		"pending": capture.pending(len(files)),
		"documents": [],
	}
	if not files:
		return answer
	documents = capturing.documents(files)
	if mode != capture.INVOICE:
		answer["documents"] = [{**document, "form": None} for document in documents]
		return answer
	company = values.company
	templates, _rows, item_templates = capturing.tax_templates(company)
	currency = frappe.get_cached_value("Company", company, "default_currency") or ""
	from_row = capturing.suppliers_of_row(company, values)
	posting = _posting_reason(company, row.date)
	for document in documents:
		suppliers = {**from_row, "e_invoice": capturing.supplier_of_document(document["data"])}
		suppliers["titles"] = capturing.supplier_titles(
			[suppliers["e_invoice"], suppliers["party"], suppliers["named"], *suppliers["iban_owners"]]
		)
		supplier, _notes = capture.choose_supplier(suppliers)
		form = capture.prefill(
			row={"amount": row.unallocated},
			document=document,
			company_currency=currency,
			suppliers=suppliers,
			last_invoice=capturing.last_invoice(company, supplier["value"]),
			templates=templates,
			item_templates=item_templates,
			posting=posting,
		)
		answer["documents"].append({**document, "form": form})
	return answer


# ---------------------------------------------------------------------------------------------------------------
# Files at the row


def _waiting(bank_transaction: str, wanted: object) -> list[dict]:
	"""The named files, which must wait at this row."""
	found = {file.name: file for file in capturing.pending_files(bank_transaction)}
	wanted = frappe.parse_json(wanted) if isinstance(wanted, str) else wanted
	wanted = wanted if isinstance(wanted, list) else []
	chosen = []
	for name in dict.fromkeys(str(name) for name in wanted):
		if name not in found:
			raise refuse("not_waiting", NOT_WAITING, name, bank_transaction)
		chosen.append(found[name])
	return chosen


def _delete(file: dict) -> None:
	"""Delete a waiting file. Only a file an earlier version attached to the submitted bank transaction can be
	refused: ERPNext protects the attached files of such a document where its DocType says so, and the
	protection is never worked around."""
	try:
		frappe.delete_doc("File", file.name)
	except frappe.ValidationError:
		frappe.clear_last_message()
		raise refuse("file_protected", FILE_PROTECTED, file.file_name) from None


def _dropped(files: object) -> tuple[list[str], dict[str, str]]:
	"""The names of the uploaded files and the names the page dropped them with: the page sends each file as its
	name, or as its name with the name of the file on the person's computer."""
	files = frappe.parse_json(files) if isinstance(files, str) else files
	files = files if isinstance(files, list) else []
	names_of = [str(file.get("name") or "") if isinstance(file, dict) else str(file) for file in files]
	dropped = {
		str(file.get("name") or ""): str(file.get("file_name") or "")
		for file in files
		if isinstance(file, dict) and file.get("file_name")
	}
	return names_of, dropped


def _drop(values: dict, files: object) -> dict:
	wanted, dropped = _dropped(files)
	chosen = _waiting(values.name, wanted)
	refused = []
	row = reading.bank_row(values)
	blocked = capture.mode(row.direction, row.unallocated) == capture.INVOICE and not can_create()
	chosen_names = {file.name for file in chosen}
	# The first file of each content that waits at the row; a later one of the same content is the same document.
	waiting = {
		file.content_hash: file
		for file in reversed(capturing.pending_files(values.name))
		if file.content_hash and file.name not in chosen_names
	}
	for file in chosen:
		twin = None if blocked else capturing.already_attached(file)
		first = file if blocked or twin else waiting.setdefault(file.content_hash or file.name, file)
		if blocked:
			refusal = {"reason": "no_right_to_create", "message": _(NO_RIGHT_TO_CREATE)}
		elif twin:
			refusal = {
				"reason": "already_attached",
				"message": _(FILE_ALREADY_ATTACHED).format(file.file_name, _(twin["doctype"]), twin["name"]),
				"invoice": twin,
			}
		elif first is not file:
			refusal = {
				"reason": "already_waiting",
				"message": _(FILE_ALREADY_WAITING).format(file.file_name, first.file_name),
			}
		else:
			# Frappe stores a file under another name when its name is taken on disk; the file waits under the name
			# the person dropped it with, which pairs it with the files dropped together.
			name = dropped.get(file.name, "")
			if name != file.file_name and bundle.stored_as(name, file.file_name or ""):
				frappe.db.set_value("File", file.name, "file_name", name, update_modified=False)
			continue
		_delete(file)
		refused.append({"file_name": file.file_name, **refusal})
	return {**state(values), "refused": refused}


def prepare(values: dict) -> dict:
	"""The folder of ERPNext's File the page uploads the dropped files into, made when it is not there."""
	return posting._guarded(
		"bankbote_prepare", lambda: {"ok": True, "folder": capturing.ensure_folder(values.name)}
	)


def drop(values: dict, files: object) -> dict:
	"""Take the files the page uploaded to the row. A file that cannot be captured is deleted again with the
	sentence that says why, never silently; the rest stay and are captured."""
	return posting._guarded("bankbote_drop", lambda: _drop(values, files))


def remove(values: dict, files: object) -> dict:
	"""Remove files that wait at the row: the documents were dropped by mistake. Nothing was created for them."""

	def step() -> dict:
		for file in _waiting(values.name, files):
			_delete(file)
		return state(values)

	return posting._guarded("bankbote_remove", step)


def _move(files: list[dict], doctype: str, name: str) -> None:
	"""Attach waiting files to a document, a draft invoice before it is submitted or an existing submitted
	document. An unattached file moves: ERPNext checks the protection of the document a file leaves, not of the
	one it comes to. A file an earlier version attached to the bank transaction gets a copy attached to the
	document, the way ERPNext attaches a file to a second document; the original is deleted where ERPNext
	allows it and stays where the site protects it, which the pending list tolerates."""
	for file in files:
		document = frappe.get_doc("File", file.name)
		if file.attached_to_name:
			document.create_attachment_copy(doctype, name)
			with suppress(Refused):
				_delete(file)
			continue
		document.attached_to_doctype = doctype
		document.attached_to_name = name
		document.folder = frappe.db.get_value("File", {"is_attachments_folder": 1})
		document.save()


def _attach(bank_transaction: str, files: object, doctype: str, name: str) -> dict:
	if doctype not in ATTACHABLE:
		raise refuse("not_attachable", NOT_ATTACHABLE)
	chosen = _waiting(bank_transaction, files)
	if not chosen:
		raise refuse("no_files", NO_FILES)
	values = posting.lock(bank_transaction)
	found = frappe.get_list(doctype, filters={"name": str(name or ""), "company": values.company}, limit=1)
	if not found or not frappe.has_permission(doctype, "write", doc=name):
		raise refuse("target_not_found", TARGET_NOT_FOUND, _(doctype), name, values.company)
	_move(chosen, doctype, name)
	return {"doctype": doctype, "name": name}


def attach(bank_transaction: str, files: object, doctype: str, name: str, proposals: Proposals) -> dict:
	"""Attach the waiting files to an invoice or voucher of the row's company: as the original of a sales
	invoice that money in pays, or as the evidence of the voucher that books the row."""
	answer = posting._guarded(
		"bankbote_attach", lambda: {"target": _attach(bank_transaction, files, doctype, name)}
	)
	if "target" not in answer:
		return answer
	values = reading.find_row(bank_transaction)
	return {
		"ok": True,
		"target": answer["target"],
		"capture": state(values),
		"row": reading.detail_of(values, proposals),
	}


# ---------------------------------------------------------------------------------------------------------------
# The invoices


def _form_values(documents: object) -> list[dict]:
	documents = frappe.parse_json(documents) if isinstance(documents, str) else documents
	if (
		not isinstance(documents, list)
		or not documents
		or not all(isinstance(item, dict) for item in documents)
	):
		raise refuse("no_documents", NO_DOCUMENTS)
	if len(documents) > MAX_DOCUMENTS:
		raise refuse("too_many_documents", TOO_MANY_DOCUMENTS, MAX_DOCUMENTS)
	return documents


def _prepare(values: dict, documents: object) -> tuple[list[capture.Invoice], dict, dict]:
	"""The invoices the forms ask for, checked against the files that wait at the row and the templates the
	company offers; refused with the first thing that is missing."""
	forms = _form_values(documents)
	waiting = {file.name for file in capturing.pending_files(values.name)}
	invoices, used = [], set()
	for form in forms:
		invoice, problems = capture.parse(form)
		if problems:
			raise refuse("form_incomplete", FORM_INCOMPLETE, _sentence_text(problems[0]))
		if not invoice.files:
			raise refuse("no_documents", NO_DOCUMENTS)
		for file in invoice.files:
			if file not in waiting:
				raise refuse("not_waiting", NOT_WAITING, file, values.name)
			if file in used:
				raise refuse("document_twice", DOCUMENT_TWICE)
			used.add(file)
		invoices.append(invoice)
	reason = _posting_reason(values.company, values.date)
	for invoice in invoices:
		problem = reason(invoice.posted_on)
		# A date the person chose may come after the payment or lie in another fiscal year, never in a closed period.
		if problem and (invoice.posting_date is None or problem["code"] == names.POSTING_PERIOD_CLOSED):
			raise Refused(problem["code"], _sentence_text(problem))
	templates, rows, item_templates = capturing.tax_templates(values.company)
	offered = {template["name"] for template in templates}
	taxes = {
		"rows": rows,
		"item_mode": frozenset(template["name"] for template in templates if template["item_mode"]),
		"item_rates": {item["name"]: item["rate"] for item in item_templates},
		"deducting": frozenset(template["name"] for template in templates if template["deducts"]),
	}
	for invoice in invoices:
		for line in invoice.lines:
			if line.tax_template and line.tax_template not in offered:
				raise refuse("template_not_offered", TEMPLATE_NOT_OFFERED, line.tax_template, values.company)
		lacking = capture.missing_rates(invoice.lines, taxes["item_mode"], taxes["item_rates"])
		if lacking:
			raise Refused(lacking[0]["code"], _sentence_text(lacking[0]))
		plans = capture.tax_plan(invoice.lines, rows, invoice.tax_included, taxes["item_mode"])
		if plans.problem:
			raise Refused(plans.problem["code"], _sentence_text(plans.problem))
	return invoices, taxes


def _uom() -> str:
	return frappe.db.get_single_value("Stock Settings", "stock_uom") or DEFAULT_UOM


def _item(invoice: capture.Invoice, line: capture.Line, cost_center: str, item_mode: Collection[str]) -> dict:
	"""A line of the invoice. Where its tax template takes the rates from Item Tax Templates, the line names the
	one the person chose and ERPNext derives the item tax rate from it, as for every item."""
	title = (line.description or invoice.bill_no)[: capture.MAX_DESCRIPTION]
	return {
		**({"item_tax_template": line.item_tax_template} if line.tax_template in item_mode else {}),
		"item_name": title,
		"description": line.description or invoice.bill_no,
		"qty": 1,
		"uom": _uom(),
		"conversion_factor": 1,
		"rate": float(line.amount),
		"expense_account": line.account,
		"cost_center": cost_center,
	}


def _tax_rows(invoice: capture.Invoice, plan: capture.TaxPlan, cost_center: str) -> list[dict]:
	"""The tax rows as the templates hold them, with the company's cost center where a template names none. For
	amounts that include tax the rows carry the flag that tells ERPNext so; when the plan gives fixed amounts,
	each row is an Actual row of that amount on the tax account of the template."""
	full = {template: capturing.template_rows_in_full(template) for template in plan.templates}
	if not plan.actual:
		rows = list(full[plan.templates[0]]) if plan.templates else []
		# A template that deducts (a reverse charge) adds and deducts the same tax: the amount is the net one.
		flagged = not capture.has_deduction(rows)
		for row in rows:
			row["cost_center"] = row.get("cost_center") or cost_center
			if invoice.tax_included and flagged and row.get("charge_type") == "On Net Total":
				row["included_in_print_rate"] = 1
		return rows
	rows = []
	for fixed in plan.rows:
		held = next(
			row
			for template in plan.templates
			for row in full[template]
			if row["account_head"] == fixed["account_head"]
		)
		rows.append(
			{
				**held,
				"charge_type": "Actual",
				"tax_amount": float(fixed["tax_amount"]),
				"rate": 0,
				"row_id": None,
				"cost_center": held.get("cost_center") or cost_center,
			}
		)
	return rows


def make_invoice(
	values: dict,
	invoice: capture.Invoice,
	plan: capture.TaxPlan,
	files: Sequence[dict] = (),
	item_mode: Collection[str] = (),
):
	"""The purchase invoice the form asks for, inserted and submitted as the person: posted on the posting date the
	person chose, else on the date of the document, which is always its bill date, with the workbench's remark, and
	with the tax rows of its templates."""
	company = values.company
	cost_center = invoice.cost_center or frappe.get_cached_value("Company", company, "cost_center")
	doc = frappe.new_doc(PURCHASE_INVOICE)
	doc.update(
		{
			"company": company,
			"currency": frappe.get_cached_value("Company", company, "default_currency"),
			"conversion_rate": 1,
			"supplier": invoice.supplier,
			"posting_date": invoice.posted_on,
			"set_posting_time": 1,
			"bill_no": invoice.bill_no,
			"bill_date": invoice.bill_date,
			"remarks": _(names.TEMPLATES[names.CAPTURE_REMARK]).format(bank_transaction=values.name),
		}
	)
	if invoice.due_date and invoice.due_date >= max(invoice.bill_date, invoice.posted_on):
		doc.due_date = invoice.due_date
	if len(plan.templates) == 1 and not plan.actual:
		doc.taxes_and_charges = plan.templates[0]
	for line in invoice.lines:
		doc.append("items", _item(invoice, line, cost_center, item_mode))
	for row in _tax_rows(invoice, plan, cost_center):
		doc.append("taxes", row)
	if frappe.db.exists(
		PURCHASE_INVOICE, {"supplier": invoice.supplier, "bill_no": invoice.bill_no, "docstatus": ["<", 2]}
	):
		raise refuse(
			"supplier_invoice_exists",
			SUPPLIER_INVOICE_EXISTS,
			invoice.bill_no,
			party_names.label(
				invoice.supplier, frappe.db.get_value("Supplier", invoice.supplier, "supplier_name")
			),
			capturing.invoice_of_supplier(invoice.supplier, invoice.bill_no) or _(PURCHASE_INVOICE),
		)
	doc.insert()
	# The files go onto the draft: ERPNext lets a file of a draft move and refuses it once the document is
	# submitted, where its DocType protects attached files.
	_move(list(files), PURCHASE_INVOICE, doc.name)
	doc.submit()
	return doc


def _summary(invoice_id: str, doc) -> dict:
	return {
		"id": invoice_id,
		"supplier": doc.supplier,
		"supplier_label": party_names.label(doc.supplier, doc.supplier_name),
		"bill_no": doc.bill_no,
		"posting_date": str(getdate(doc.posting_date)),
		"due_date": str(getdate(doc.due_date)) if doc.due_date else "",
		"net_total": money.text(doc.net_total),
		"tax_total": money.text(doc.total_taxes_and_charges),
		"total": money.text(doc.grand_total),
		"outstanding": money.text(doc.outstanding_amount),
		"lines": [
			{
				"description": item.item_name,
				"account": item.expense_account,
				"amount": money.text(item.net_amount if item.net_amount is not None else item.amount),
			}
			for item in doc.items
		],
		"taxes": [
			{
				"account": tax.account_head,
				"rate": _computed_rate(doc, tax),
				"amount": money.text(tax.tax_amount),
			}
			for tax in doc.taxes
		],
	}


def _computed_rate(doc, tax) -> str:
	"""The rate of a tax row as ERPNext computed it: the rate its item-wise tax details give the row for every item
	they tax, where the rows of a chart carry rate 0 and the Item Tax Templates the rates; empty where the items
	differ, and the rate of the row where no item has a detail for it."""
	rates = {
		money.to_decimal(detail.rate or 0)
		for detail in doc.get("item_wise_tax_details") or []
		if detail.tax_row == tax.name
	}
	if not rates:
		return money.text(tax.rate or 0)
	return money.text(rates.pop()) if len(rates) == 1 else ""


def _create_all(
	values: dict, documents: object, proposals: Proposals, waiting: dict | None = None
) -> tuple[list, list, reading.Plan, dict]:
	"""The invoices of all forms created, and the payment of the row against them as the workbench would book it."""
	invoices, taxes = _prepare(values, documents)
	docs = [
		make_invoice(
			values,
			invoice,
			capture.tax_plan(invoice.lines, taxes["rows"], invoice.tax_included, taxes["item_mode"]),
			[waiting[file] for file in invoice.files] if waiting else (),
			taxes["item_mode"],
		)
		for invoice in invoices
	]
	choice = {"invoices": [{"doctype": PURCHASE_INVOICE, "name": doc.name} for doc in docs]}
	plan = reading.plan(values, "pay_invoices", choice, proposals)
	bank_date = getdate(values.date)
	for invoice in invoices:
		if invoice.posted_on > bank_date:
			plan.preview["notes"].append(
				names.sentence(
					names.PAID_BEFORE_POSTING,
					date=invoice.posted_on.isoformat(),
					bank_date=bank_date.isoformat(),
				)
			)
	return invoices, docs, plan, taxes


def _problems(invoices: list, docs: list, taxes: dict) -> list[dict]:
	"""What the invoices ERPNext made say against the documents: a total other than the document's own, no tax
	where nobody chose a zero rate or where a template owes and deducts it, a breakdown other than the document's."""
	found = []
	for index, (invoice, doc) in enumerate(zip(invoices, docs, strict=True)):
		total = money.to_decimal(doc.grand_total)
		if invoice.expected_gross is not None and total != invoice.expected_gross:
			found.append(
				{
					"index": index,
					"sentence": names.sentence(
						names.INVOICE_TOTAL_DIFFERS,
						total=money.text(total),
						expected=money.text(invoice.expected_gross),
					),
				}
			)
		found += [
			{"index": index, "sentence": sentence}
			for sentence in capture.tax_problems(
				invoice,
				[-tax.tax_amount if tax.add_deduct_tax == "Deduct" else tax.tax_amount for tax in doc.taxes],
				total,
				taxes["item_rates"],
				taxes["item_mode"],
				taxes["deducting"],
			)
		]
	return found


class _Previewed(Exception):
	def __init__(self, answer: dict):
		super().__init__("previewed")
		self.answer = answer


def preview(values: dict, documents: object, proposals: Proposals) -> dict:
	"""What would be booked: the invoices as ERPNext computes them and the payment against them, with the
	difference to the bank transaction and the digest a booking must present. Everything is rolled back."""

	def step() -> dict:
		invoices, docs, plan, taxes = _create_all(values, documents, proposals)
		total = money.total(doc.outstanding_amount for doc in docs)
		raise _Previewed(
			{
				"ok": True,
				"kind": names.CAPTURE_INVOICE,
				"invoices": [_summary(str(index), doc) for index, doc in enumerate(docs)],
				"payment": plan.preview,
				"difference": capture.difference(total, plan.row.unallocated),
				"problems": _problems(invoices, docs, taxes),
				"capture_digest": capture.digest(invoices, plan.preview, [doc.name for doc in docs]),
				"row_version": str(values.modified),
			}
		)

	try:
		with posting.savepoint("bankbote_capture_preview"):
			step()
	except _Previewed as done:
		return done.answer
	except Refused as refused:
		return refused.answer()
	except frappe.PermissionError:
		raise
	except frappe.ValidationError as error:
		return refuse("erpnext_refused", posting.ERPNEXT_REFUSED, posting._message(error)).answer()
	raise AssertionError("the preview always ends in _Previewed")  # pragma: no cover


def _post(
	name: str, documents: object, capture_digest: str, row_version: str, accept: object, proposals: Proposals
):
	values = posting.lock(name)
	posting._check_version(values, row_version)
	waiting = {file.name: file for file in capturing.pending_files(name)}
	invoices, docs, plan, taxes = _create_all(values, documents, proposals, waiting)
	problems = _problems(invoices, docs, taxes)
	if problems:
		raise Refused(
			problems[0]["sentence"]["code"], _(TOTAL_DIFFERS).format(_sentence_text(problems[0]["sentence"]))
		)
	if capture.digest(invoices, plan.preview, [doc.name for doc in docs]) != capture_digest:
		raise refuse("preview_changed", posting.PREVIEW_CHANGED)
	gap = capture.difference(money.total(doc.outstanding_amount for doc in docs), plan.row.unallocated)
	if not capture.accepts(gap, accept):
		raise refuse("difference_not_accepted", DIFFERENCE_NOT_ACCEPTED, _sentence_text(gap["sentence"]))
	choice = {"invoices": [{"doctype": PURCHASE_INVOICE, "name": doc.name} for doc in docs]}
	voucher = posting.book(values, plan, "pay_invoices", choice, proposals)
	return {"voucher": voucher, "invoices": [doc.name for doc in docs]}


def post(
	bank_transaction: str,
	documents: object,
	capture_digest: str,
	row_version: str,
	accept_difference: object,
	proposals: Proposals,
) -> dict:
	"""Create the invoices, move the files to them, book the payment and reconcile the row: one step, in one
	savepoint, exactly the preview the person saw and the difference they accepted."""
	answer = posting._guarded(
		"bankbote_capture",
		lambda: _post(bank_transaction, documents, capture_digest, row_version, accept_difference, proposals),
	)
	if "voucher" not in answer:
		return answer
	values = reading.find_row(bank_transaction)
	voucher = answer["voucher"]
	return {
		"ok": True,
		"voucher": voucher,
		"invoices": answer["invoices"],
		"row": reading.detail_of(values, proposals),
		"transit_changed": posting._touches_transit(values.company, voucher["doctype"], voucher["name"]),
	}
