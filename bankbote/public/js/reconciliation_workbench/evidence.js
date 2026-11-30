// The evidence of a candidate as marks in a fixed order, each lit when the server gave a reason of its kind: the
// number in the text, the exact amount, the IBAN of the party, the date, the name. The marks only sort the
// server's reasons for the eye; which reasons there are, and the ranking, are the server's. This table is the one
// place that maps reason codes to marks.
const MARKS = [
	{
		code: "number",
		short: () => __("No."),
		label: () => __("The invoice or reference number is in the bank text"),
		reasons: ["voucher_names_row", "invoice_number_in_text", "reference_matches", "service_reference_in_text"],
	},
	{
		code: "amount",
		short: () => __("Amt."),
		label: () => __("The amount is exactly the open amount"),
		reasons: ["amount_equals_outstanding", "amount_equals_document"],
	},
	{
		code: "iban",
		short: () => __("IBAN"),
		label: () => __("The IBAN is a bank account of the party"),
		reasons: ["party_iban", "own_account_iban"],
	},
	{
		code: "date",
		short: () => __("Term"),
		label: () => __("The bank date is within the payment terms or the transfer window"),
		reasons: ["within_payment_terms", "within_transfer_window"],
	},
	{
		code: "name",
		short: () => __("Name"),
		label: () => __("The counterparty's name is the party's name"),
		// The server's reason codes for a matching name, and the parameter that names the matched words, are
		// entered here once the server has them.
		reasons: [],
		words: [],
	},
];

// The four marks with their meaning, for the legend.
export function evidence_legend() {
	return MARKS.map((mark) => ({ code: mark.code, short: mark.short(), label: mark.label() }));
}

export function evidence_marks(reasons) {
	const codes = new Set(reasons.map((sentence) => sentence.code));
	return MARKS.map((mark) => ({
		code: mark.code,
		short: mark.short(),
		label: mark.label(),
		on: mark.reasons.some((code) => codes.has(code)),
	}));
}

// The texts a candidate was found by, to mark them in the bank text: the numbers and references of its reasons.
export function found_texts(reasons) {
	const texts = [];
	for (const sentence of reasons) {
		for (const key of ["number", "reference"]) {
			if (sentence.params && sentence.params[key]) texts.push(sentence.params[key]);
		}
	}
	return texts;
}

// The words of the counterparty's name a candidate was found by, to mark them on the row.
export function found_name_words(reasons) {
	const mark = MARKS.find((mark) => mark.code === "name");
	const words = [];
	for (const sentence of reasons) {
		if (!mark.reasons.includes(sentence.code)) continue;
		for (const key of mark.words) {
			const value = sentence.params && sentence.params[key];
			if (value) words.push(...String(value).split(/[\s,]+/).filter(Boolean));
		}
	}
	return words;
}

export function names_iban(reasons) {
	return reasons.some((sentence) => ["party_iban", "own_account_iban"].includes(sentence.code));
}

// Built from a text, because Frappe's build target knows no Unicode classes in regular expression literals.
const TOKEN = new RegExp("[\\p{L}\\p{N}]+", "gu");

// Pieces of a text with the found numbers marked. A number is found as its runs of letters and digits in the
// same order with anything else between them, as the server looks for it (docs/reconciliation-matching.md).
export function marked_pieces(text, needles) {
	const patterns = needles
		.map((needle) => (String(needle).match(TOKEN) || []).map((token) => token.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")))
		.filter((tokens) => tokens.length)
		.map((tokens) => `(?<![\\p{L}\\p{N}])${tokens.join("[^\\p{L}\\p{N}]+")}(?![\\p{L}\\p{N}])`);
	if (!text || !patterns.length) return [{ text: text || "", hit: false }];
	const pattern = new RegExp(patterns.join("|"), "giu");
	const pieces = [];
	let last = 0;
	for (const match of text.matchAll(pattern)) {
		if (match.index > last) pieces.push({ text: text.slice(last, match.index), hit: false });
		pieces.push({ text: match[0], hit: true });
		last = match.index + match[0].length;
	}
	if (last < text.length) pieces.push({ text: text.slice(last), hit: false });
	return pieces;
}
