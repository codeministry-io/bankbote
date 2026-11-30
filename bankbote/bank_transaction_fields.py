"""The structured bank data the app adds to the stock DocType Bank Transaction as custom fields: values of the
source that the Bankbote Connector delivers beside the fields of ERPNext (docs/app.md, "Structured bank data").

They are information only: nothing in ERPNext depends on them, nobody edits them, and a copied Bank Transaction
leaves them behind. Every field is named with the prefix of the app, so no field of ERPNext or of another app can
take its name, and carries the module of the app, which tells it from a field of that name made by hand."""

DOCTYPE = "Bank Transaction"
MODULE = "Bankbote"
SECTION = "bankbote_structured_data_section"
# The last field of Bank Transaction in ERPNext 16 (erpnext/accounts/doctype/bank_transaction/bank_transaction.json).
AFTER = "excluded_fee"

_COMMON = {"read_only": 1, "no_copy": 1, "permlevel": 0, "translatable": 0, "module": MODULE}

# Data fields keep Frappe's length of 140: no source gives a longer value, and a narrower column would let ERPNext
# refuse a whole Bank Transaction for one informational value.
_DATA = (
	(
		"bankbote_end_to_end_id",
		"End-to-End Reference",
		"The SEPA end-to-end reference the payer gave, as the bank delivered it.",
		1,
	),
	(
		"bankbote_mandate_reference",
		"Mandate Reference",
		"The mandate reference of a SEPA direct debit.",
		1,
	),
	(
		"bankbote_creditor_id",
		"Creditor Identifier",
		"The creditor identifier of a SEPA direct debit.",
		1,
	),
	(
		"bankbote_transaction_code",
		"Business Transaction Code",
		"The three-digit business transaction code of the bank (GVC), or the event code (T-code) of a PayPal record.",
		0,
	),
	(
		"bankbote_transaction_code_addition",
		"Transaction Code Addition",
		"What the bank adds to the business transaction code (Textschlüsselergänzung).",
		0,
	),
	(
		"bankbote_purpose_code",
		"Purpose Code",
		"The ISO 20022 purpose code of the payment.",
		0,
	),
	(
		"bankbote_paypal_bank_reference_id",
		"PayPal Bank Reference",
		"The reference of the bank for a deposit to or withdrawal from the PayPal balance, as on the bank account.",
		1,
	),
	(
		"bankbote_paypal_reference_id",
		"Related PayPal Transaction",
		"The id of the PayPal transaction this one relates to.",
		1,
	),
)

FIELDS = (
	{
		"fieldname": SECTION,
		"fieldtype": "Section Break",
		"label": "Structured Bank Data",
		"insert_after": AFTER,
		"collapsible": 1,
		**_COMMON,
	},
	*(
		{
			"fieldname": fieldname,
			"fieldtype": "Data",
			"label": label,
			"description": description,
			"search_index": search_index,
			**_COMMON,
		}
		for fieldname, label, description, search_index in _DATA
	),
	{
		"fieldname": "bankbote_original_currency",
		"fieldtype": "Link",
		"options": "Currency",
		"label": "Original Currency",
		"description": "The currency of the original amount, where the source states one.",
		**_COMMON,
	},
	{
		"fieldname": "bankbote_original_amount",
		"fieldtype": "Currency",
		"options": "bankbote_original_currency",
		"label": "Original Amount",
		"description": "The amount in its original currency, without sign, where the source states one.",
		**_COMMON,
	},
)


def _chained(fields: tuple[dict, ...]) -> tuple[dict, ...]:
	"""Each field after the one before it, the section after the last field of ERPNext."""
	chained = [fields[0]]
	for field in fields[1:]:
		chained.append({**field, "insert_after": chained[-1]["fieldname"]})
	return tuple(chained)


FIELDS = _chained(FIELDS)
NAMES = tuple(field["fieldname"] for field in FIELDS)
# The fields that hold a value, which the ping names; the section only groups them.
VALUE_FIELDS = tuple(field["fieldname"] for field in FIELDS if field["fieldtype"] != "Section Break")
TEXTS = tuple(text for field in FIELDS for text in (field["label"], field.get("description")) if text)


def to_create(custom_modules: dict[str, str | None], standard: set[str]) -> list[dict]:
	"""The fields to create or bring up to date: every field of the app except one whose name the DocType holds
	already as its own field or as a custom field of another module, such as one made by hand, which stays as it is.

	:param custom_modules: the module of each custom field of the DocType by its name, None for no module
	:param standard: the names of the DocType's own fields"""
	return [
		dict(field)
		for field in FIELDS
		if field["fieldname"] not in standard and custom_modules.get(field["fieldname"], MODULE) == MODULE
	]


def provided(custom_modules: dict[str, str | None]) -> list[str]:
	"""The value fields the app keeps on the site, in the order of FIELDS: those whose custom field is the app's."""
	return [name for name in VALUE_FIELDS if custom_modules.get(name, "") == MODULE]
