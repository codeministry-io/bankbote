// What the page copies of a bank transaction, as plain values taken from the data of the row and never from the
// markup it is drawn with, so that a text with marked fragments is copied without them. The rules are here,
// without a dependency, so that they can be tested on their own (bankbote/tests/test_reconciliation_copy_and_links.py
// runs this file as it is).

// The fields of the structured bank data that hold a reference number of the bank.
export const REFERENCE_FIELDS = [
	"bankbote_end_to_end_id",
	"bankbote_mandate_reference",
	"bankbote_creditor_id",
	"bankbote_paypal_bank_reference_id",
	"bankbote_paypal_reference_id",
];

function given(fact) {
	return fact && fact.known && fact.value !== "" && fact.value !== null ? String(fact.value) : "";
}

// The server groups an IBAN in fours to be read; what is copied is the IBAN to paste into a form.
export function plain_iban(text) {
	return String(text).replace(/\s+/g, "");
}

// The exact decimal text of the amount with the decimal separator of the site, without currency.
export function plain_amount(text, separator) {
	return String(text).replace(".", separator);
}

// The values of a row that can be copied, in the order the lines of the whole row have; each has the key the
// controls ask for, its label, the value that is copied and the text of its line. `label(key, field)` gives the
// translated label of a key or of a field of the structured bank data; `formats` holds the desk's `separator`
// of decimals and its `date(iso)`, the date in the format the person has set. What the site does not have is not
// offered.
export function row_entries(row, label, formats) {
	const entries = [];
	const add = (key, value, text, field) => {
		if (value) entries.push({ key, label: label(key, field), value, text: text || value });
	};
	add("bank_transaction", row.name);
	add("date", row.date ? formats.date(row.date) : "");
	const amount = row.amount ? plain_amount(row.amount, formats.separator) : "";
	add("amount", amount, `${row.direction === "out" ? "-" : ""}${amount} ${row.currency || ""}`.trim());
	add("counterparty", given(row.counterparty));
	const iban = given(row.iban);
	add("iban", iban ? plain_iban(iban) : "");
	add("bank_account", row.bank_account);
	add("transaction_id", given(row.transaction_id));
	for (const field of row.fields || []) {
		if (REFERENCE_FIELDS.includes(field.fieldname)) add(field.fieldname, given(field.value), "", field);
	}
	add("reference", given(row.reference));
	add("description", given(row.description));
	return entries;
}

export function entry_of(entries, key) {
	return entries.find((entry) => entry.key === key) || null;
}

// The whole row as a few labelled lines, to paste into a mail or a ticket.
export function row_text(entries) {
	return entries.map((entry) => `${entry.label}: ${entry.text}`).join("\n");
}
