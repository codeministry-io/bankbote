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
FROM_BANK_ACCOUNT = "bank_account"
FROM_PARTY = "party_suggested"
TYPED = "typed"

ORIGIN_LABELS = {
	FROM_ROW: "From the bank transaction",
	FROM_E_INVOICE: "From the e-invoice",
	FROM_LAST_INVOICE: "Like the last invoice of this supplier",
	FROM_BANK_ACCOUNT: "By the IBAN on record",
	FROM_PARTY: "Suggested by ERPNext",
	TYPED: "Typed in",
}

SUPPLIER_MISSING = "supplier_missing"
BILL_NO_MISSING = "bill_no_missing"
BILL_DATE_MISSING = "bill_date_missing"
BILL_DATE_INVALID = "bill_date_invalid"
DUE_DATE_INVALID = "due_date_invalid"
POSTING_DATE_INVALID = "posting_date_invalid"
POSTING_AFTER_PAYMENT = "posting_after_payment"
POSTING_OTHER_FISCAL_YEAR = "posting_other_fiscal_year"
POSTING_PERIOD_CLOSED = "posting_period_closed"
PAID_BEFORE_POSTING = "paid_before_posting"
LINES_MISSING = "lines_missing"
TOO_MANY_LINES = "too_many_lines"
LINE_ACCOUNT_MISSING = "line_account_missing"
LINE_AMOUNT_INVALID = "line_amount_invalid"
LINE_AMOUNT_NOT_POSITIVE = "line_amount_not_positive"
TEMPLATES_NOT_COMBINABLE = "templates_not_combinable"
TAX_INCLUDED_ONE_TEMPLATE = "tax_included_one_template"
ITEM_MODE_ONE_TEMPLATE = "item_mode_one_template"
ITEM_TAX_TEMPLATE_MISSING = "item_tax_template_missing"
ITEM_TAX_TEMPLATE_NOT_OFFERED = "item_tax_template_not_offered"
ITEM_TEMPLATE_FOR_RATE_MISSING = "item_template_for_rate_missing"
TAX_IS_ZERO = "tax_is_zero"
REVERSE_CHARGE_ZERO_RATE = "reverse_charge_zero_rate"
REVERSE_CHARGE_WITHOUT_TAX = "reverse_charge_without_tax"
TAX_BREAKDOWN_DIFFERS = "tax_breakdown_differs"
PARTY_SUGGESTED = "party_suggested"
PARTY_OVERRULED = "party_overruled"
PARTY_CONTRADICTED = "party_contradicted"
IBAN_OWNER_DIFFERS = "iban_owner_differs"
IBAN_OWNERS_SEVERAL = "iban_owners_several"
FILES_DIFFER = "files_differ"
XML_UNREADABLE = "xml_unreadable"
PAIRING_UNCLEAR = "pairing_unclear"
PAIRED_BY_NUMBER = "paired_by_number"
PAIRED_BY_NAME = "paired_by_name"
PAIRED_BY_REFERENCE = "paired_by_reference"
PAIRED_BY_NUMBER_AND_TOTAL = "paired_by_number_and_total"
REFERENCE_CONTRADICTED = "reference_contradicted"
SAME_AS_EMBEDDED = "same_as_embedded"
OTHER_INVOICE = "other_invoice"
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
	POSTING_DATE_INVALID: "The posting date is not a date.",
	POSTING_AFTER_PAYMENT: (
		"The document is dated {date}, after the payment of {bank_date}. Choose the posting date: the bank date "
		"books the invoice on the day of the payment; the document's date books the payment first, as a prepayment "
		"on the supplier's account, and the invoice on its date."
	),
	POSTING_OTHER_FISCAL_YEAR: (
		"The document's date {date} lies in another fiscal year than the payment of {bank_date}. Choose the posting "
		"date: the document's date books the invoice in its own fiscal year, the bank date in the year of the payment."
	),
	POSTING_PERIOD_CLOSED: (
		"The date {date} lies in a closed period of the books. Choose a posting date in an open period, such as the "
		"bank date."
	),
	PAID_BEFORE_POSTING: (
		"The invoice is posted on {date}, after the payment of {bank_date}: the payment is booked on {bank_date} "
		"against the invoice, so until {date} it stands as a prepayment on the supplier's account."
	),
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
	ITEM_MODE_ONE_TEMPLATE: (
		"The tax rate of this tax template comes from Item Tax Templates, which one invoice can combine only under "
		"one tax template for all lines. Use one tax template, or open the document in the full form."
	),
	ITEM_TAX_TEMPLATE_MISSING: (
		"Choose the tax rate of line {position}: the tax template of the line takes its rates from Item Tax "
		"Templates, and without one no tax would be booked."
	),
	ITEM_TAX_TEMPLATE_NOT_OFFERED: "The Item Tax Template {template} of line {position} is not offered for this company.",
	ITEM_TEMPLATE_FOR_RATE_MISSING: (
		"The document has a VAT rate of {rate} %, and the company has no Item Tax Template with that rate. Open it "
		"in the full form."
	),
	TAX_IS_ZERO: (
		"The invoice would carry no tax, because no rate was chosen. Choose the Item Tax Template that carries the "
		"rate (a zero rate on purpose is a template of rate 0), or a tax template without tax rows."
	),
	REVERSE_CHARGE_ZERO_RATE: (
		"Line {position} has the tax rate 0, but {template} adds the input tax and deducts the tax owed: the "
		"company owes the tax of an intra-community acquisition or a reverse charge itself, so no tax would be booked. "
		"Choose the German rate of the supply, 19 % or 7 %, not the 0 % the document prints."
	),
	REVERSE_CHARGE_WITHOUT_TAX: (
		"{template} adds the input tax and deducts the tax owed, but the invoice would book 0.00 for both. Choose for "
		"each line the German rate of the supply, 19 % or 7 %, with an Item Tax Template that rates the accounts of "
		"the template."
	),
	TAX_BREAKDOWN_DIFFERS: (
		"The tax of the invoice, {computed}, is not the tax of the document's own breakdown, {expected}. Check "
		"the tax rate of each line."
	),
	PARTY_SUGGESTED: (
		"{party} is the party ERPNext's own matching suggested for the bank transaction; no e-invoice and no bank "
		"account on record confirm it. Check the supplier."
	),
	PARTY_OVERRULED: (
		"ERPNext's own matching suggested {party} for the bank transaction. {supplier} is pre-filled: the stronger "
		"evidence names it."
	),
	PARTY_CONTRADICTED: (
		"ERPNext's own matching suggested {party} for the bank transaction, but the IBAN of the bank transaction is on "
		"record for other suppliers as well. Choose the supplier."
	),
	IBAN_OWNER_DIFFERS: (
		"The IBAN of the bank transaction is on record for {owner}, the e-invoice names {supplier}. "
		"The supplier of the e-invoice is pre-filled."
	),
	IBAN_OWNERS_SEVERAL: "The IBAN of the bank transaction is on record for several suppliers: {owners}.",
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
	PAIRED_BY_REFERENCE: "{file} belongs to this document: the e-invoice names it as the document it is sent with.",
	PAIRED_BY_NUMBER_AND_TOTAL: (
		"{file} belongs to this document: its text names the invoice number and the gross total."
	),
	REFERENCE_CONTRADICTED: (
		"The e-invoice names {file} as the document it is sent with, but the text of {file} names another "
		"invoice of this drop. They are captured apart."
	),
	SAME_AS_EMBEDDED: "{file} is the e-invoice that {pdf} carries inside; both are attached to the invoice.",
	OTHER_INVOICE: "{file} has the file name of {other}, but holds another invoice. It is captured on its own.",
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
