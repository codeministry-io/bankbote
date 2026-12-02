<template>
	<section
		ref="pane"
		class="bankbote-pane bankbote-capture"
		:aria-label="__('Capture a document')"
		@keydown.esc.stop.prevent="store.close_capture()"
	>
		<div v-if="store.refusal" class="bankbote-refusal" role="alert">
			<p>{{ store.refusal.message }}</p>
		</div>

		<!-- One line: what is captured, for whom, and the way out. The counterparty gives way first. -->
		<div class="bankbote-capture-head">
			<h4>{{ heading }}</h4>
			<span class="bankbote-capture-party" :title="__('Counterparty: {0}', [fact_text(store.detail.row.counterparty)])">
				<BrandIcon :icon="store.detail.row.icon" />
				<span class="bankbote-muted">{{ fact_text(store.detail.row.counterparty) }}</span>
			</span>
			<CopyRowButton :row="store.detail.row" />
			<button type="button" class="btn btn-default btn-xs" @click="store.close_capture()">
				<kbd class="bankbote-key">Esc</kbd> {{ __("Close") }}
			</button>
		</div>

		<div v-if="store.capture.documents.length > 1" class="bankbote-capture-tabs" role="tablist" :aria-label="__('Documents')">
			<button
				v-for="(capture_document, index) in store.capture.documents"
				:key="capture_document.id"
				type="button"
				role="tab"
				class="btn btn-xs"
				:class="index === store.capture_tab ? 'btn-primary' : 'btn-default'"
				:aria-selected="index === store.capture_tab ? 'true' : 'false'"
				@click="store.set_capture_tab(index)"
			>
				<span v-if="invoice_mode" aria-hidden="true">{{ complete_at(index) ? "✓" : "…" }}</span>
				{{ shortened(capture_document.title, 28) }}
			</button>
		</div>

		<template v-for="capture_document in documents_shown" :key="capture_document.id">
			<ul class="bankbote-capture-files" :aria-label="__('Files of the document')">
				<li v-for="capture_file in capture_document.files" :key="capture_file.name">
					<span>{{ capture_file.file_name }}</span>
					<span class="bankbote-chip">{{ PART_LABELS[capture_file.part] || capture_file.part }}</span>
				</li>
			</ul>
			<p v-for="sentence in notes" :key="sentence.code + sentence_text(sentence)" class="bankbote-warning" role="note">
				{{ sentence_text(sentence, currency) }}
			</p>

			<template v-for="capture_form in forms_shown" :key="capture_form.id">
				<p v-if="!store.capture.can_create" class="bankbote-refusal" role="alert">
					{{ __("You may not create and submit purchase invoices. Attach the document to an existing invoice instead.") }}
				</p>
				<p v-if="capture_form.stop" class="bankbote-refusal" role="alert">
					{{ sentence_text(capture_form.stop) }}
					{{ __("Open it in the full form; the file stays at the bank transaction until you attach it to the invoice.") }}
				</p>
				<p v-if="missing_text" class="bankbote-muted" role="status">{{ __("Still missing: {0}", [missing_text]) }}</p>
				<p class="bankbote-muted">{{ __("Please check the highlighted fields.") }}</p>

				<div class="bankbote-capture-fields">
					<div
						v-for="name in FIELDS"
						:key="name"
						class="bankbote-capture-field"
						:class="{ prefilled: origin_of(capture_form, name) }"
						:title="LONG_LABELS[name].label"
					>
						<DeskControl
							:df="field_df(name)"
							:model-value="field_value(capture_form, name)"
							@update:model-value="(text) => edit(name, text)"
						/>
						<span
							v-if="name === 'supplier' && supplier_name(capture_form)"
							class="bankbote-capture-supplier-name"
							:title="__('Supplier: {0}', [supplier_name(capture_form)])"
						>
							{{ supplier_name(capture_form) }}
						</span>
						<span v-if="origin_of(capture_form, name)" class="bankbote-origin" :title="origin_note(origin_of(capture_form, name)).label">
							{{ origin_note(origin_of(capture_form, name)).label }}
						</span>
					</div>
				</div>
				<label class="bankbote-capture-included">
					<input type="checkbox" :checked="capture_form.tax_included" @change="set_included($event.target.checked)" />
					{{ __("The amounts include tax") }}
				</label>

				<!-- Each line is a block of two rows, so nothing is cut at any width of the pane: what it is and its
				amount, then where it is booked and its tax. Where a value came from is one muted line below. -->
				<ol class="bankbote-capture-lines" :aria-label="__('Lines')">
					<li
						v-for="(capture_line, index) in capture_form.lines"
						:key="index"
						class="bankbote-capture-line"
						:class="{ 'with-rate': takes_item_rate(capture_form, capture_line) }"
					>
						<DeskControl
							class="bankbote-capture-description"
							:df="{ fieldtype: 'Data', fieldname: 'description', placeholder: __('Description') }"
							:model-value="capture_line.description.value"
							@update:model-value="(text) => edit_line(index, 'description', text)"
						/>
						<DeskControl
							class="bankbote-capture-amount"
							:class="{ prefilled: capture_line.amount.origin }"
							:df="{ fieldtype: 'Data', fieldname: 'amount', placeholder: __('Amount') }"
							:model-value="amount_input_text(capture_line.amount.value, currency)"
							@update:model-value="(text) => edit_line(index, 'amount', canonical_amount(text, currency))"
						/>
						<button
							type="button"
							class="btn btn-link btn-xs bankbote-capture-remove"
							:disabled="capture_form.lines.length < 2"
							:title="__('Remove the line')"
							:aria-label="__('Remove the line')"
							@click="remove_line_at(index)"
						>
							×
						</button>
						<DeskControl
							class="bankbote-capture-account"
							:class="{ prefilled: capture_line.account.origin }"
							:df="account_df"
							:model-value="capture_line.account.value"
							@update:model-value="(text) => edit_line(index, 'account', text)"
						/>
						<DeskControl
							class="bankbote-capture-template"
							:class="{ prefilled: capture_line.tax_template.origin }"
							:df="template_df"
							:model-value="capture_line.tax_template.value"
							@update:model-value="(text) => edit_line(index, 'tax_template', text)"
						/>
						<DeskControl
							v-if="takes_item_rate(capture_form, capture_line)"
							class="bankbote-capture-rate"
							:class="{ prefilled: capture_line.item_tax_template.origin, wanted: !capture_line.item_tax_template.value }"
							:df="item_template_df(capture_form)"
							:model-value="capture_line.item_tax_template.value"
							@update:model-value="(text) => edit_line(index, 'item_tax_template', text)"
						/>
						<span
							v-if="line_note(capture_form, capture_line).label"
							class="bankbote-origin bankbote-capture-line-note"
							:class="{ wanted: line_note(capture_form, capture_line).wanted }"
							:title="line_note(capture_form, capture_line).label"
						>
							{{ line_note(capture_form, capture_line).label }}
						</span>
					</li>
				</ol>
				<button type="button" class="btn btn-default btn-xs" @click="add_line_here()">{{ __("Add a line") }}</button>
				<p v-if="capture_form.expected_gross" class="bankbote-line">
					<span class="bankbote-muted">{{ __("The document totals") }}</span>
					{{ money(capture_form.expected_gross, currency) }}
				</p>
				<p v-if="capture_form.expected_taxes.length" class="bankbote-line">
					<span class="bankbote-muted">{{ __("The document's tax") }}</span>
					{{ capture_form.expected_taxes.map((tax) => money(tax, currency)).join(" · ") }}
				</p>
				<p v-if="rate_wanted(capture_form)" class="bankbote-muted">{{ __("Choose the tax rate of each line.") }}</p>

				<template v-if="!capture_form.stop">
					<p v-if="store.capture_state === 'previewing'" class="bankbote-muted" role="status">{{ __("Building the preview…") }}</p>
					<div v-else-if="store.capture_preview && store.capture_preview.ok === false" class="bankbote-refusal" role="alert">
						<p>{{ store.capture_preview.message }}</p>
					</div>
					<template v-else-if="store.capture_preview">
						<h5 class="bankbote-heading">{{ __("Purchase Invoice") }}</h5>
						<div v-for="capture_invoice in store.capture_preview.invoices" :key="capture_invoice.bill_no" class="bankbote-capture-invoice">
							<p class="bankbote-voucher-head">
								<strong>{{ party_text("", capture_invoice.supplier, capture_invoice.supplier_label) }} · {{ capture_invoice.bill_no }}</strong>
								<span>{{ __("Posting date") }} {{ date_text(capture_invoice.posting_date) }}</span>
								<span v-if="capture_invoice.due_date">{{ __("Due Date") }} {{ date_text(capture_invoice.due_date) }}</span>
							</p>
							<table class="bankbote-table">
								<tbody>
									<tr v-for="(capture_invoice_line, index) in capture_invoice.lines" :key="index">
										<td>{{ capture_invoice_line.description }}<div class="bankbote-muted">{{ capture_invoice_line.account }}</div></td>
										<td class="number">{{ money(capture_invoice_line.amount, currency) }}</td>
									</tr>
									<tr v-for="(capture_invoice_tax, index) in capture_invoice.taxes" :key="`tax${index}`">
										<td>{{ capture_invoice_tax.account }} <span v-if="capture_invoice_tax.rate" class="bankbote-muted">{{ percent(capture_invoice_tax.rate) }}</span></td>
										<td class="number">{{ money(capture_invoice_tax.amount, currency) }}</td>
									</tr>
								</tbody>
								<tfoot>
									<tr>
										<th>{{ __("Net") }} {{ money(capture_invoice.net_total, currency) }} · {{ __("Tax") }} {{ money(capture_invoice.tax_total, currency) }}</th>
										<th class="number">{{ money(capture_invoice.total, currency) }}</th>
									</tr>
								</tfoot>
							</table>
						</div>
						<ul v-if="store.capture_preview.problems.length" class="bankbote-sentences">
							<li v-for="capture_problem in store.capture_preview.problems" :key="capture_problem.sentence.code" class="bankbote-refusal">
								{{ sentence_text(capture_problem.sentence, currency) }}
							</li>
						</ul>

						<h5 class="bankbote-heading">{{ __("Payment Entry") }}</h5>
						<table class="bankbote-table">
							<thead>
								<tr>
									<th>{{ __("Account") }}</th>
									<th class="number">{{ __("Debit") }}</th>
									<th class="number">{{ __("Credit") }}</th>
								</tr>
							</thead>
							<tbody>
								<tr v-for="(line, index) in store.capture_preview.payment.lines" :key="index">
									<td>{{ line.account }}<div v-if="line.party" class="bankbote-muted">{{ party_text("", line.party, line.party_label) }}</div></td>
									<td class="number">{{ is_zero(line.debit) ? "" : money(line.debit, currency) }}</td>
									<td class="number">{{ is_zero(line.credit) ? "" : money(line.credit, currency) }}</td>
								</tr>
							</tbody>
						</table>
						<ul class="bankbote-sentences bankbote-checks">
							<li v-for="check in store.capture_preview.payment.checks" :key="check.sentence.code" :class="check.passed ? 'passed' : 'failed'">
								<span aria-hidden="true">{{ check.passed ? "✓" : "✗" }}</span>
								{{ sentence_text(check.sentence, currency) }}
							</li>
						</ul>
						<ul class="bankbote-sentences">
							<li v-for="sentence in store.capture_preview.payment.notes" :key="sentence.code + sentence_text(sentence)">
								{{ sentence_text(sentence, currency) }}
							</li>
						</ul>

						<div v-if="store.capture_preview.difference" class="bankbote-warning" role="alert">
							<p>{{ sentence_text(store.capture_preview.difference.sentence, currency) }}</p>
							<label>
								<input v-model="store.capture_accepted" type="checkbox" />
								{{ __("This is right: go on with this difference") }}
							</label>
						</div>
					</template>
				</template>
			</template>

			<template v-if="!invoice_mode">
				<p class="bankbote-muted">
					{{
						store.capture.mode === "voucher"
							? __("The document becomes the evidence of the voucher that books this bank transaction.")
							: __("The document becomes the original of the invoice this payment settles. The payment is previewed afterwards.")
					}}
				</p>
				<div role="radiogroup" :aria-label="__('Attach to')" class="bankbote-capture-targets">
					<label v-for="found in targets" :key="found.doctype + found.name" class="bankbote-capture-target">
						<input v-model="choice" type="radio" name="bankbote-capture-target" :value="found.doctype + '|' + found.name" />
						{{ __(found.doctype) }} {{ found.name }}
						<span class="bankbote-muted">{{ found.label }}</span>
					</label>
					<p v-if="!targets.length" class="bankbote-muted">{{ __("Nothing to attach it to has been found. Choose a document below.") }}</p>
				</div>
				<DeskControl
					:df="{ fieldtype: 'Link', options: other_doctype, fieldname: 'other', label: __(other_doctype), get_query: other_query }"
					:model-value="other"
					@update:model-value="(text) => (other = text)"
				/>
			</template>

			<!-- What the preview books, beside the bank transaction, right above the button that books it. -->
			<dl v-if="invoice_mode && sums" class="bankbote-capture-sum" :class="{ equal: !store.capture_preview.difference }">
				<div>
					<dt>{{ __("Net") }}</dt>
					<dd>{{ money(sums.net, currency) }}</dd>
				</div>
				<div v-for="tax in sums.taxes" :key="tax.rate">
					<dt>{{ __("Tax") }} {{ tax.rate ? percent(tax.rate) : "" }}</dt>
					<dd>{{ money(tax.amount, currency) }}</dd>
				</div>
				<div>
					<dt>{{ __("Gross amount") }}</dt>
					<dd>{{ money(sums.total, currency) }}</dd>
				</div>
				<div>
					<dt>{{ __("Bank transaction") }}</dt>
					<dd>{{ money(store.detail.row.unallocated, currency) }}</dd>
				</div>
			</dl>

			<div class="bankbote-form-buttons">
				<button
					v-if="invoice_mode"
					type="button"
					class="btn btn-primary btn-sm"
					:disabled="!store.capture_can_confirm || store.capture_state === 'posting' || store.capture_state === 'previewing'"
					@click="store.confirm_capture()"
				>
					{{ store.capture_state === "posting" ? __("Posting…") : NAMES.post }}
				</button>
				<button v-else type="button" class="btn btn-primary btn-sm" :disabled="!picked" @click="attach()">
					{{ store.capture.mode === "voucher" ? NAMES.attach_voucher : NAMES.attach_invoice }}
				</button>
				<template v-if="invoice_mode">
					<a
						v-for="capture_form in forms_shown"
						:key="capture_form.id"
						class="btn btn-default btn-sm"
						:href="full_form_route(capture_form, store.company)"
						target="_blank"
						rel="noopener"
					>
						{{ NAMES.full_form }}
					</a>
				</template>
				<button type="button" class="btn btn-default btn-sm" @click="remove()">{{ NAMES.remove }}</button>
			</div>
			<details v-if="invoice_mode" class="bankbote-capture-attach">
				<summary>{{ NAMES.attach_invoice }}</summary>
				<DeskControl
					:df="{ fieldtype: 'Link', options: 'Purchase Invoice', fieldname: 'existing', label: __('Purchase Invoice'), get_query: other_query }"
					:model-value="other"
					@update:model-value="(text) => (other = text)"
				/>
				<button type="button" class="btn btn-default btn-xs" :disabled="!other" @click="store.attach_to({ doctype: 'Purchase Invoice', name: other })">
					{{ NAMES.attach_invoice }}
				</button>
			</details>
		</template>
	</section>
</template>

<script setup>
import { computed, nextTick, onMounted, ref, watch } from "vue";
import { useStore } from "../store.js";
import { NAMES, origin_label } from "../capture_names.js";
import { add_line, edit_field, edit_line as edit_line_of, full_form_route, missing, rate_options, remove_line, set_tax_included, signature, supplier_name_text, takes_item_rate } from "../form_rules.js";
import { add_amounts, amount_input_text, canonical_amount, date_text, fact_text, is_zero, money, party_text, percent, sentence_text, shortened } from "../format.js";
import BrandIcon from "./BrandIcon.vue";
import CopyRowButton from "./CopyRowButton.vue";
import DeskControl from "./DeskControl.vue";

const store = useStore();

const FIELDS = ["supplier", "bill_no", "bill_date", "posting_date", "due_date", "cost_center"];
const PART_LABELS = {
	both: __("Data and view"),
	data: __("Data"),
	view: __("View"),
	document: __("Document"),
	unreadable_xml: __("XML that could not be read"),
};

const invoice_mode = computed(() => store.capture.mode === "invoice");
// The document and the form the tab shows, as one-item lists, so that the template names them like the server does.
const current_document = computed(() => store.capture.documents[Math.min(store.capture_tab, store.capture.documents.length - 1)]);
const current_form = computed(() => store.capture_forms[Math.min(store.capture_tab, store.capture_forms.length - 1)] || null);
const documents_shown = computed(() => (current_document.value ? [current_document.value] : []));
const forms_shown = computed(() => (invoice_mode.value && current_form.value ? [current_form.value] : []));
const currency = computed(() => store.detail.row.currency);
function notes_for(capture_document, capture_form) {
	return capture_form ? capture_form.notes : capture_document.notes;
}
const notes = computed(() => notes_for(current_document.value, invoice_mode.value ? current_form.value : null));
const heading = computed(() =>
	invoice_mode.value ? NAMES.capture_title : store.capture.mode === "voucher" ? NAMES.attach_voucher : NAMES.attach_invoice
);

function complete_at(index) {
	return store.capture_forms[index] ? missing(store.capture_forms[index]).length === 0 : false;
}

const MISSING_WORDS = {
	supplier: () => __("the supplier"),
	bill_no: () => __("the invoice number of the supplier"),
	bill_date: () => __("the date of the invoice"),
	due_date: () => __("a valid due date"),
	account: (position) => __("the expense account of line {0}", [position]),
	amount: (position) => __("the amount of line {0}", [position]),
	lines: () => __("a line"),
	item_tax_template: (position) => __("the tax rate of line {0}", [position]),
};
const missing_text = computed(() =>
	current_form.value ? missing(current_form.value).map((found) => MISSING_WORDS[found.code](found.position)).join(", ") : ""
);

function origin_of(capture_form, name) {
	const capture_value = capture_form.fields[name];
	return capture_value.origin;
}

function field_value(capture_form, name) {
	const capture_value = capture_form.fields[name];
	return capture_value.value;
}

// Short labels keep the fields in line; the full name of each is its tooltip.
const LABELS = {
	supplier: () => __("Supplier"),
	bill_no: () => __("Invoice no."),
	bill_date: () => __("Invoice date"),
	posting_date: () => __("Posting date"),
	due_date: () => __("Due date"),
	cost_center: () => __("Cost Center"),
};
const LONG_LABELS = {
	supplier: { label: __("Supplier") },
	bill_no: { label: __("Supplier Invoice No") },
	bill_date: { label: __("Supplier Invoice Date") },
	posting_date: { label: __("Posting date") },
	due_date: { label: __("Due Date") },
	cost_center: { label: __("Cost Center") },
};

// The supplier's name under its field, also where the site shows a Link to Supplier by its id alone.
function supplier_name(capture_form) {
	return supplier_name_text(capture_form.fields.supplier.value, capture_form.supplier_label);
}
watch(
	() => current_form.value && current_form.value.fields.supplier.value,
	() => {
		if (current_form.value) store.name_capture_supplier(current_form.value);
	},
	{ immediate: true }
);

function origin_note(origin) {
	return { label: origin_label(origin) };
}
function field_df(name) {
	const df = { fieldname: name, label: LABELS[name](), reqd: ["supplier", "bill_no", "bill_date"].includes(name) ? 1 : 0 };
	if (name === "supplier") return { ...df, fieldtype: "Link", options: "Supplier" };
	if (name === "cost_center") {
		return { ...df, fieldtype: "Link", options: "Cost Center", get_query: () => ({ filters: { company: store.company, is_group: 0, disabled: 0 } }) };
	}
	return { ...df, fieldtype: name === "bill_no" ? "Data" : "Date" };
}

const account_df = computed(() => ({
	fieldtype: "Link",
	options: "Account",
	fieldname: "expense_account",
	placeholder: __("Expense account"),
	filter_description: __("Expense accounts of {0} that take entries.", [store.company]),
	get_query: () => ({ filters: { company: store.company, is_group: 0, disabled: 0, root_type: "Expense" } }),
}));
const template_df = computed(() => ({
	fieldtype: "Link",
	options: "Purchase Taxes and Charges Template",
	fieldname: "tax_template",
	placeholder: __("Tax template"),
	get_query: () => ({ filters: { company: store.company, disabled: 0 } }),
}));

// The rates the company's Item Tax Templates carry, named by the rate, to choose from for a line whose tax template takes its rates from them.
function item_template_df(capture_form) {
	const options = [{ label: __("Tax rate"), value: "" }].concat(rate_options(capture_form.item_templates, percent));
	return { fieldtype: "Select", fieldname: "item_tax_template", placeholder: __("Tax rate"), options };
}

// Under a line, in one muted line: the rate of the e-invoice and where its values came from, or that its rate
// is still to be chosen.
function line_note(capture_form, capture_line) {
	if (takes_item_rate(capture_form, capture_line) && !capture_line.item_tax_template.value) {
		return { label: __("Choose the rate: without it no tax is booked."), wanted: true };
	}
	const origins = ["amount", "account", "tax_template", "item_tax_template"]
		.map((key) => capture_line[key].origin)
		.filter(Boolean);
	const parts = [...new Set(origins)].map((origin) => origin_label(origin));
	if (capture_line.rate) parts.unshift(`${__("Tax rate")} ${percent(capture_line.rate)}`);
	return { label: parts.join(" · "), wanted: false };
}

function rate_wanted(capture_form) {
	return (
		capture_form.item_mode.length > 0 &&
		capture_form.lines.some((capture_line) => takes_item_rate(capture_form, capture_line) && !capture_line.item_tax_template.value)
	);
}

// The totals of the invoices the preview would book, the tax per rate.
const sums = computed(() => {
	const answer = store.capture_preview;
	if (!answer || answer.ok === false || !answer.invoices) return null;
	const by_rate = new Map();
	for (const capture_invoice of answer.invoices) {
		for (const tax of capture_invoice.taxes) {
			const rate = tax.rate || "";
			by_rate.set(rate, add_amounts([by_rate.get(rate) || "0", tax.amount]));
		}
	}
	return {
		net: add_amounts(answer.invoices.map((capture_invoice) => capture_invoice.net_total)),
		taxes: [...by_rate].filter(([, amount]) => !is_zero(amount)).map(([rate, amount]) => ({ rate, amount })),
		total: add_amounts(answer.invoices.map((capture_invoice) => capture_invoice.total)),
	};
});

// The form opens in view with the keys in the first field still missing, as the server's order names them.
const pane = ref(null);
const MISSING_FIELDS = {
	supplier: "supplier",
	bill_no: "bill_no",
	bill_date: "bill_date",
	due_date: "due_date",
	account: "expense_account",
	amount: "amount",
	item_tax_template: "item_tax_template",
};
function bring_into_view() {
	nextTick(() => {
		const element = pane.value;
		if (!element) return;
		// The facts of the row stay above the form while its start is well in view; otherwise the form moves up.
		const scroller = element.closest(".bankbote-middle");
		const top = element.getBoundingClientRect().top;
		const view = scroller ? scroller.getBoundingClientRect() : { top: 0, bottom: window.innerHeight };
		if (top < view.top || top > view.bottom - 240) element.scrollIntoView({ block: "start" });
		const first = current_form.value ? missing(current_form.value)[0] : null;
		const fieldname = first && MISSING_FIELDS[first.code];
		if (!fieldname) return;
		const scope = first.position ? element.querySelectorAll(".bankbote-capture-line")[first.position - 1] : element;
		scope?.querySelector(`[data-fieldname="${fieldname}"] input, [data-fieldname="${fieldname}"] select`)?.focus({ preventScroll: true });
	});
}
onMounted(bring_into_view);
watch(() => store.capture_tab, bring_into_view);

function edit(name, text) {
	edit_field(current_form.value, name, text);
}
function edit_line(index, key, text) {
	edit_line_of(current_form.value, index, key, text);
}
function set_included(included) {
	set_tax_included(current_form.value, included);
}
function add_line_here() {
	add_line(current_form.value);
}
function remove_line_at(index) {
	remove_line(current_form.value, index);
}

// What the forms ask of the server is asked again a moment after the last edit, not at every key.
let timer = null;
watch(
	() => signature(store.capture_forms),
	() => {
		clearTimeout(timer);
		timer = setTimeout(() => store.ask_capture_preview(), 600);
	}
);

function remove() {
	frappe.confirm(__("Remove {0}? The file is deleted from the bank transaction.", [current_document.value.title]), () =>
		store.remove_document(current_document.value)
	);
}

// Attaching: the documents the file may become the original or the evidence of.
const choice = ref("");
const other = ref("");
const other_doctype = computed(() => (store.capture.mode === "voucher" ? "Payment Entry" : "Sales Invoice"));
const other_query = () => ({ filters: { company: store.company } });
const targets = computed(() => {
	if (store.capture.mode === "voucher") {
		return store.detail.vouchers.map((voucher) => ({
			doctype: voucher.doctype,
			name: voucher.name,
			label: money(voucher.amount, currency.value),
		}));
	}
	return store.detail.candidates
		.filter((candidate) => candidate.doctype === "Sales Invoice")
		.map((candidate) => ({
			doctype: candidate.doctype,
			name: candidate.name,
			label: `${party_text("", candidate.party, candidate.party_label)} · ${money(candidate.amount, currency.value)}`,
		}));
});
const picked = computed(() => {
	if (other.value) return { doctype: other_doctype.value, name: other.value };
	const [doctype, name] = choice.value.split("|");
	return name ? { doctype, name } : null;
});
function attach() {
	if (picked.value) store.attach_to(picked.value);
}
</script>

<style>
/* The head is one line: the counterparty gives way to the title, copy row and the way out. */
.bankbote-capture-head {
	display: flex;
	gap: var(--margin-sm);
	align-items: center;
	min-width: 0;
	white-space: nowrap;
}

.bankbote-capture-head > * {
	flex: none;
}

.bankbote-capture-head > .bankbote-capture-party {
	display: flex;
	flex: 0 1 auto;
	gap: var(--margin-xs);
	align-items: center;
	min-width: 0;
	margin-right: auto;
	overflow: hidden;
}

.bankbote-capture-party > .bankbote-muted {
	min-width: 0;
	overflow: hidden;
	text-overflow: ellipsis;
}

.bankbote-capture .bankbote-capture-head h4 {
	margin: 0;
}

.bankbote-capture-tabs {
	display: flex;
	flex-wrap: wrap;
	gap: var(--margin-xs);
	margin-bottom: var(--margin-sm);
}

.bankbote-capture-files {
	display: flex;
	flex-direction: column;
	gap: 2px;
	margin: var(--margin-xs) 0;
	padding: 0;
	list-style: none;
	font-size: var(--text-sm);
}

.bankbote-capture-files li {
	display: flex;
	gap: var(--margin-sm);
	align-items: center;
	overflow-wrap: anywhere;
}

/* The fields stand in columns of one width; a short label keeps every field in line with its neighbour. */
.bankbote-capture-fields {
	display: grid;
	grid-template-columns: repeat(auto-fill, minmax(12rem, 1fr));
	gap: var(--margin-xs) var(--margin-sm);
	margin-top: var(--margin-sm);
}

.bankbote-capture-fields .frappe-control,
.bankbote-capture-fields .form-group,
.bankbote-capture-lines .frappe-control,
.bankbote-capture-lines .form-group {
	margin-bottom: 0;
}

.bankbote-capture-fields .control-label {
	overflow: hidden;
	white-space: nowrap;
	text-overflow: ellipsis;
}

/* A value the page filled in is tinted, so it is checked; where it came from is the muted line below. */
.bankbote-capture .prefilled input,
.bankbote-capture .prefilled select {
	background: var(--alert-bg-info, var(--subtle-accent));
}

.bankbote-capture .wanted select {
	box-shadow: inset 0 0 0 1px var(--alert-text-warning);
}

/* Where a value came from is one line under it, read with the value; the whole sentence is its tooltip. */
.bankbote-origin {
	display: block;
	overflow: hidden;
	color: var(--text-muted);
	font-size: var(--text-xs);
	white-space: nowrap;
	text-overflow: ellipsis;
}

/* The supplier's name wraps rather than losing its id at the end. */
.bankbote-capture-supplier-name {
	display: block;
	color: var(--text-muted);
	font-size: var(--text-xs);
	overflow-wrap: anywhere;
}

.bankbote-capture-included {
	display: flex;
	gap: var(--margin-xs);
	align-items: center;
	margin: var(--margin-sm) 0;
	font-size: var(--text-sm);
}

/* A line is a block: its description, amount and removal; its account; its tax template and, where the chart
keeps its rates in Item Tax Templates, the rate. Where the pane is wide enough the account and the tax share a
row. */
.bankbote-capture-lines {
	display: flex;
	flex-direction: column;
	gap: var(--margin-xs);
	margin: 0 0 var(--margin-xs);
	padding: 0;
	list-style: none;
	container-type: inline-size;
}

.bankbote-capture-line {
	display: grid;
	grid-template-columns: minmax(0, 1fr) minmax(6.5rem, 0.45fr) 1.5rem;
	grid-template-areas:
		"description amount remove"
		"account account ."
		"template template .";
	gap: 4px var(--margin-xs);
	align-items: center;
	padding: var(--padding-xs) 0;
	border-bottom: 1px solid var(--border-color);
}

.bankbote-capture-line.with-rate {
	grid-template-areas:
		"description amount remove"
		"account account ."
		"template rate .";
}

@container (min-width: 34rem) {
	.bankbote-capture-line {
		grid-template-columns: minmax(0, 1.4fr) minmax(0, 1fr) minmax(6.5rem, 0.5fr) 1.5rem;
		grid-template-areas:
			"description description amount remove"
			"account template template .";
	}

	.bankbote-capture-line.with-rate {
		grid-template-areas:
			"description description amount remove"
			"account template rate .";
	}
}

.bankbote-capture-description {
	grid-area: description;
	min-width: 0;
}

.bankbote-capture-amount {
	grid-area: amount;
	min-width: 0;
}

.bankbote-capture-amount input {
	text-align: right;
	font-variant-numeric: tabular-nums;
}

.bankbote-capture-remove {
	grid-area: remove;
	padding: 0;
}

.bankbote-capture-account {
	grid-area: account;
	min-width: 0;
}

.bankbote-capture-template {
	grid-area: template;
	min-width: 0;
}

.bankbote-capture-rate {
	grid-area: rate;
	min-width: 0;
}

.bankbote-capture-line-note {
	grid-column: 1 / -1;
}

.bankbote-capture-line-note.wanted {
	color: var(--alert-text-warning);
}

/* What would be booked beside the bank transaction, green when they meet. */
.bankbote-capture-sum {
	display: flex;
	flex-wrap: wrap;
	gap: var(--margin-xs) var(--margin-lg);
	margin: var(--margin-md) 0 0;
	padding: var(--padding-xs) var(--padding-sm);
	border-radius: var(--border-radius-sm);
	background: var(--alert-bg-warning);
	color: var(--alert-text-warning);
	font-size: var(--text-sm);
}

.bankbote-capture-sum.equal {
	background: var(--alert-bg-success);
	color: var(--alert-text-success);
}

.bankbote-capture-sum dt {
	opacity: 0.8;
	font-size: var(--text-xs);
	font-weight: var(--weight-regular);
}

.bankbote-capture-sum dd {
	margin: 0;
	font-weight: var(--weight-semibold);
	font-variant-numeric: tabular-nums;
	white-space: nowrap;
}

.bankbote-capture-invoice {
	margin-bottom: var(--margin-sm);
}

.bankbote-capture-targets {
	display: flex;
	flex-direction: column;
	gap: var(--margin-xs);
	margin: var(--margin-sm) 0;
}

.bankbote-capture-target {
	display: flex;
	gap: var(--margin-xs);
	align-items: center;
	margin: 0;
	font-weight: var(--weight-regular);
}

.bankbote-capture .bankbote-form-buttons {
	flex-wrap: wrap;
	margin-top: var(--margin-sm);
}

.bankbote-capture-attach {
	margin-top: var(--margin-md);
	font-size: var(--text-sm);
}
</style>
