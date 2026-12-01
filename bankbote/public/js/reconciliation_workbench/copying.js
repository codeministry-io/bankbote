// Copying on the page: the labels, the desk's decimal separator, the clipboard of the browser and the short
// confirmation. The rules are in copy.js and clipboard.js.
import { COPIED, copy_text } from "./clipboard.js";
import { entry_of, row_entries, row_text } from "./copy.js";
import { date_text } from "./format.js";

function label(key, field) {
	if (field) return __(field.label);
	const labels = {
		bank_transaction: __("Bank transaction"),
		date: __("Bank date"),
		amount: __("Amount"),
		counterparty: __("Counterparty"),
		iban: __("IBAN"),
		bank_account: __("Bank Account"),
		transaction_id: __("Transaction ID"),
		reference: __("Reference"),
		description: __("Description"),
	};
	return labels[key] || key;
}

function decimal_separator() {
	return get_number_format_info(frappe.sys_defaults.number_format || "#,###.##").decimal_str;
}

export function entries_of(row) {
	return row_entries(row, label, { separator: decimal_separator(), date: date_text });
}

export function entry(row, key) {
	return entry_of(entries_of(row), key);
}

// The text is put in a field out of the way and selected; where the browser copies from it, that is all, and
// where it does not, the selection stays until the person moves on, so that Ctrl+C copies it.
function select_in_page(text) {
	const before = document.activeElement;
	const area = document.createElement("textarea");
	area.value = text;
	area.readOnly = true;
	area.className = "bankbote-copy-fallback";
	area.setAttribute("aria-label", __("Copy"));
	document.body.appendChild(area);
	area.focus();
	area.select();
	let copied = false;
	try {
		copied = document.execCommand("copy");
	} catch (error) {
		copied = false;
	}
	const remove = () => {
		area.remove();
		if (before && before.isConnected && before.focus) before.focus({ preventScroll: true });
	};
	if (copied) {
		remove();
		return COPIED;
	}
	area.addEventListener("blur", remove, { once: true });
	return "selected";
}

export async function copy_value(text) {
	const result = await copy_text(text, {
		secure: window.isSecureContext,
		clipboard: navigator.clipboard || null,
		fallback: select_in_page,
	});
	frappe.show_alert(
		{
			message: result === COPIED ? __("Copied") : __("Selected. Press Ctrl+C to copy."),
			indicator: result === COPIED ? "green" : "orange",
		},
		3
	);
}

export function copy_row(row) {
	return copy_value(row_text(entries_of(row)));
}
