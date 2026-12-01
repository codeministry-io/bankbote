"""The names of the capture of a document at a bank transaction, in one place (docs/reconciliation.md, "Capturing a
document at the bank transaction"): the kinds of booking, the origins of a value with their labels, and every
sentence the server gives the page. The labels of the page's own controls are in
public/js/reconciliation_workbench/capture_names.js. A name is changed here and there, in one commit."""

import string

# The kinds of booking of the capture, as they appear in the answers of the server.
CAPTURE_INVOICE = "capture_invoice"
ATTACH_DOCUMENT = "attach_document"

# Where a value of the form comes from. An app that pre-captures adds origins of its own; the form carries the
# origin as a text, and a text without a label here is shown as it is.
FROM_ROW = "row"
FROM_E_INVOICE = "e_invoice"
FROM_LAST_INVOICE = "last_invoice"
TYPED = "typed"

ORIGIN_LABELS = {
	FROM_ROW: "From the bank transaction",
	FROM_E_INVOICE: "From the e-invoice",
	FROM_LAST_INVOICE: "Like the last invoice of this supplier",
	TYPED: "Typed in",
}

SUPPLIER_MISSING = "supplier_missing"
BILL_NO_MISSING = "bill_no_missing"
BILL_DATE_MISSING = "bill_date_missing"
BILL_DATE_INVALID = "bill_date_invalid"
DUE_DATE_INVALID = "due_date_invalid"
LINES_MISSING = "lines_missing"
TOO_MANY_LINES = "too_many_lines"
LINE_ACCOUNT_MISSING = "line_account_missing"
LINE_AMOUNT_INVALID = "line_amount_invalid"
LINE_AMOUNT_NOT_POSITIVE = "line_amount_not_positive"
TEMPLATES_NOT_COMBINABLE = "templates_not_combinable"
TAX_INCLUDED_ONE_TEMPLATE = "tax_included_one_template"
SUPPLIER_DIFFERS = "supplier_differs"
FILES_DIFFER = "files_differ"
XML_UNREADABLE = "xml_unreadable"
PAIRING_UNCLEAR = "pairing_unclear"
PAIRED_BY_NUMBER = "paired_by_number"
PAIRED_BY_NAME = "paired_by_name"
FOREIGN_CURRENCY = "foreign_currency"
CREDIT_NOTE = "credit_note"
INVOICE_TOTAL_DIFFERS = "invoice_total_differs"
TOTAL_BELOW_ROW = "total_below_row"
TOTAL_ABOVE_ROW = "total_above_row"
CAPTURE_REMARK = "capture_remark"
DOCUMENTS_TO_CAPTURE_ONE = "documents_to_capture_one"
DOCUMENTS_TO_CAPTURE = "documents_to_capture"

TEMPLATES = {
	SUPPLIER_MISSING: "Choose the supplier.",
	BILL_NO_MISSING: "Enter the invoice number of the supplier.",
	BILL_DATE_MISSING: "Enter the date of the invoice.",
	BILL_DATE_INVALID: "The date of the invoice is not a date.",
	DUE_DATE_INVALID: "The due date is not a date.",
	LINES_MISSING: "Add at least one line.",
	TOO_MANY_LINES: "A document has at most {limit} lines.",
	LINE_ACCOUNT_MISSING: "Choose the expense account of line {position}.",
	LINE_AMOUNT_INVALID: "The amount of line {position} is not a number.",
	LINE_AMOUNT_NOT_POSITIVE: "The amount of line {position} must be more than 0.",
	TEMPLATES_NOT_COMBINABLE: (
		"The tax templates of the lines cannot be combined in one invoice: every tax row of every template "
		"must be calculated on the net total. Use one template, or open the document in the full form."
	),
	TAX_INCLUDED_ONE_TEMPLATE: (
		"Amounts that include tax can be captured with one tax template for all lines. Use one template, or "
		"enter the amounts without tax."
	),
	SUPPLIER_DIFFERS: (
		"The e-invoice names {seller}, the bank transaction is matched with {party}. "
		"The supplier of the bank transaction is used."
	),
	FILES_DIFFER: (
		"The files of this document differ in the date or in the gross amount of the invoice. "
		"The first file was used."
	),
	XML_UNREADABLE: (
		"The XML file {file} is not a readable e-invoice ({reason}). The document is captured by hand; "
		"both files are attached to it."
	),
	PAIRING_UNCLEAR: "It is not clear which file belongs to {file}. It is captured on its own.",
	PAIRED_BY_NUMBER: "{file} belongs to this document: its text names the invoice number.",
	PAIRED_BY_NAME: "{file} belongs to this document by its file name only. Check that it is the same invoice.",
	FOREIGN_CURRENCY: (
		"The document is in {currency}, the company books in {company_currency}. "
		"The workbench captures only invoices in the currency of the company."
	),
	CREDIT_NOTE: "The document is a credit note. The workbench captures only invoices.",
	INVOICE_TOTAL_DIFFERS: (
		"The invoice would total {total}, but the document says {expected}. "
		"Check the tax template and the amounts."
	),
	TOTAL_BELOW_ROW: (
		"The invoices total {amount} less than the bank transaction. If you go on, {amount} stays unallocated "
		"on the payment."
	),
	TOTAL_ABOVE_ROW: (
		"The invoices total {amount} more than the bank transaction. If you go on, this is a partial payment "
		"and {amount} stays outstanding on the invoices."
	),
	CAPTURE_REMARK: "Captured in the Reconciliation Workbench from bank transaction {bank_transaction}",
	DOCUMENTS_TO_CAPTURE_ONE: "1 document to capture",
	DOCUMENTS_TO_CAPTURE: "{count} documents to capture",
}

TEXTS = tuple(dict.fromkeys((*ORIGIN_LABELS.values(), *TEMPLATES.values())))


def placeholders(template: str) -> set[str]:
	return {name for _, name, _, _ in string.Formatter().parse(template) if name}


def sentence(code: str, **params: str) -> dict:
	"""A sentence for the page: its code, the English template the page translates and the values it fills in."""
	if set(params) != placeholders(TEMPLATES[code]):
		raise ValueError(f"the parameters of {code} are those of its template")
	return {"code": code, "template": TEMPLATES[code], "params": params}
