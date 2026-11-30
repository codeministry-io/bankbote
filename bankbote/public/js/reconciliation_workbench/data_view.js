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
