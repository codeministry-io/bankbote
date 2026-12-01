// Which view of a document the pane shows: its data, laid out as a sheet, or its image, the original file. The
// rules are here, without a dependency, so that they can be tested on their own (bankbote/tests/
// test_reconciliation_data_view.py runs this file as it is).

export const DATA = "data";
export const IMAGE = "image";

// The data of an e-invoice is what the supplier sent as data, so it is shown first; the data of a posted
// document or of a provider is shown when the person asks for it.
export function default_view(owner) {
	return owner && owner.data && owner.data.source === "e_invoice" ? DATA : IMAGE;
}

// A choice the browser gave back is a view or nothing.
export function valid_choice(value) {
	return value === DATA || value === IMAGE ? value : null;
}

// The view of a document: what the person chose, where the document has data to show; otherwise the default.
export function effective_view(owner, choice) {
	if (!owner || !owner.data) return IMAGE;
	return valid_choice(choice) || default_view(owner);
}

export function can_switch(owner) {
	return Boolean(owner && owner.data);
}

export function other_view(view) {
	return view === DATA ? IMAGE : DATA;
}

// An identifier the data gives as "scheme: value" ("0088: 4012345000009"): the value is what a person reads, the
// scheme goes into a tooltip, or into a word when the code list names one.
export function split_scheme(text) {
	const found = /^(\d{4}|[A-Z]{2,4}): (.+)$/.exec(String(text || ""));
	return found ? { scheme: found[1], value: found[2] } : { scheme: "", value: String(text || "") };
}

// Schemes of the code list of electronic address and identifier schemes (EN 16931 / CEF EAS and ICD) with a name
// of their own that needs no translation; any other scheme stays a tooltip.
const SCHEME_WORDS = { "0088": "GLN", "0060": "DUNS", "0204": "Leitweg-ID" };

export function scheme_word(scheme) {
	return SCHEME_WORDS[scheme] || "";
}

// The VAT category is shown where it is not the standard rate; for the standard rate it is noise.
export function shows_category(category) {
	return Boolean(category) && category !== "S";
}

// Where the file of the data is among the files of the document, -1 when it is not.
export function file_index(files, file) {
	return file ? files.findIndex((attachment) => attachment.name === file) : -1;
}
