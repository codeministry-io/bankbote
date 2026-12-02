// The rules of the capture form that need no desk and no server: what an edit does to a value and to where it
// came from, what the form must hold before it can be confirmed, and what is sent to the server. The server
// decides what is booked; this only keeps the form honest while the person types (bankbote/tests/
// test_reconciliation_capture_form.py runs this file as it is).

export const TYPED = "typed";

// The form of a document is a copy of what the server sent, so editing never changes the answer it came in.
export function copy_form(form) {
	return JSON.parse(JSON.stringify(form));
}

function typed(value) {
	return { value, origin: value === "" ? "" : TYPED };
}

// A field the person changes becomes theirs: its origin is "typed"; the same text leaves it as it was.
export function edit_field(form, name, text) {
	if (form.fields[name].value === text) return;
	form.fields[name] = typed(text);
	if (name === "supplier") form.supplier_label = "";
}

// Under the supplier field, the supplier as the server labels it, "Name (id)"; nothing where the label is the id
// alone, as for a supplier whose name is its id or that the person may not read.
export function supplier_name_text(supplier, label) {
	return supplier && label && label !== supplier ? label : "";
}

// A supplier without a label, one the person put into the field, is named once the server has read it.
export function wants_supplier_name(form) {
	return Boolean(form.fields.supplier.value) && !form.supplier_label;
}

// A label read for a supplier the field no longer holds is dropped.
export function take_supplier_name(form, supplier, label) {
	if (form.fields.supplier.value === supplier) form.supplier_label = label;
}

// The account of a line fills the lines that have none yet, so a new supplier's account is chosen once.
export function edit_line(form, index, key, text) {
	const line = form.lines[index];
	if (!line || line[key].value === text) return;
	line[key] = typed(text);
	if (key !== "account" || text === "") return;
	for (const other of form.lines) {
		if (other.account.value === "") other.account = typed(text);
	}
}

export function set_tax_included(form, included) {
	form.tax_included = Boolean(included);
}

// A new line starts with the account and tax template of the last one.
export function add_line(form) {
	const last = form.lines[form.lines.length - 1];
	form.lines.push({
		description: { value: "", origin: "" },
		account: last ? { ...last.account } : { value: "", origin: "" },
		amount: { value: "", origin: "" },
		tax_template: last ? { ...last.tax_template } : { value: "", origin: "" },
		item_tax_template: last ? { ...last.item_tax_template } : { value: "", origin: "" },
		rate: "",
	});
}

export function remove_line(form, index) {
	if (form.lines.length > 1) form.lines.splice(index, 1);
}

// A line whose tax template has rows without a rate takes the rate from an Item Tax Template, which has to be
// chosen: a line without one would be booked without tax.
export function takes_item_rate(form, entry) {
	return form.item_mode.includes(entry.tax_template.value);
}

// The choices of a line's tax rate: each named by its rate, whole; the template's name is added only where two
// templates of the company carry the same rate.
export function rate_options(item_templates, percent_text) {
	const count = (rate) => item_templates.filter((other) => Number(other.rate) === Number(rate)).length;
	return item_templates.map((capture_item_template) => ({
		label:
			count(capture_item_template.rate) > 1
				? `${percent_text(capture_item_template.rate)} · ${capture_item_template.name}`
				: percent_text(capture_item_template.rate),
		value: capture_item_template.name,
	}));
}

const DECIMAL = /^-?\d+(\.\d+)?$/;
const ISO_DATE = /^\d{4}-\d{2}-\d{2}$/;

// What is still missing, in the order of the form, as codes the page turns into sentences; the server checks the
// same and says it in words.
export function missing(form) {
	const found = [];
	if (!form.fields.supplier.value.trim()) found.push({ code: "supplier" });
	if (!form.fields.bill_no.value.trim()) found.push({ code: "bill_no" });
	if (!ISO_DATE.test(form.fields.bill_date.value)) found.push({ code: "bill_date" });
	if (form.fields.due_date.value && !ISO_DATE.test(form.fields.due_date.value)) found.push({ code: "due_date" });
	form.lines.forEach((entry, index) => {
		if (!entry.account.value.trim()) found.push({ code: "account", position: index + 1 });
		const amount = entry.amount.value.trim().replace(",", ".");
		if (!DECIMAL.test(amount) || Number(amount) <= 0) found.push({ code: "amount", position: index + 1 });
		if (takes_item_rate(form, entry) && !entry.item_tax_template.value) found.push({ code: "item_tax_template", position: index + 1 });
	});
	if (!form.lines.length) found.push({ code: "lines" });
	return found;
}

export function is_complete(form) {
	return missing(form).length === 0;
}

export function all_complete(forms) {
	return forms.length > 0 && forms.every(is_complete);
}

// What the server asks for of a document: the values of the form without their origins.
export function payload(form) {
	return {
		id: form.id,
		supplier: form.fields.supplier.value.trim(),
		bill_no: form.fields.bill_no.value.trim(),
		bill_date: form.fields.bill_date.value,
		posting_date: form.fields.posting_date ? form.fields.posting_date.value : "",
		due_date: form.fields.due_date.value,
		cost_center: form.fields.cost_center.value,
		tax_included: form.tax_included,
		expected_gross: form.expected_gross,
		files: form.files.map((file) => file.name),
		lines: form.lines.map((entry) => ({
			description: entry.description.value,
			account: entry.account.value,
			amount: entry.amount.value.trim().replace(",", "."),
			tax_template: entry.tax_template.value,
			item_tax_template: takes_item_rate(form, entry) ? entry.item_tax_template.value : "",
		})),
		expected_taxes: form.expected_taxes,
	};
}

// Whether two states of the forms ask the server the same thing, so a preview is asked for again only when
// something changed.
export function signature(forms) {
	return JSON.stringify(forms.map(payload));
}

// A document the server cannot capture as an invoice has to go to the full form.
export function is_stopped(form) {
	return Boolean(form.stop);
}

// The difference a preview names is accepted by sending back exactly the signed amount it showed.
export function accepted_difference(capture_preview, accepted) {
	return capture_preview && capture_preview.difference && accepted ? capture_preview.difference.signed : null;
}

export function can_confirm(forms, capture_preview, accepted) {
	if (!all_complete(forms) || forms.some(is_stopped)) return false;
	if (!capture_preview || capture_preview.ok === false || capture_preview.problems.length) return false;
	if (!capture_preview.payment.balanced || capture_preview.payment.checks.some((check) => !check.passed)) return false;
	return !capture_preview.difference || Boolean(accepted);
}

// The link to the full form of a purchase invoice with what the form knows, for a document the workbench does
// not capture. The file stays at the row until it is attached to the invoice.
export function full_form_route(form, company) {
	const query = { company, supplier: form.fields.supplier.value, bill_no: form.fields.bill_no.value, bill_date: form.fields.bill_date.value };
	const parts = Object.entries(query)
		.filter(([, value]) => value)
		.map(([key, value]) => `${key}=${encodeURIComponent(value)}`);
	return `/app/purchase-invoice/new${parts.length ? `?${parts.join("&")}` : ""}`;
}
