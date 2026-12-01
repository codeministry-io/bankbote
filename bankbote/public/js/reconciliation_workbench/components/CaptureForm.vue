<template>
	<section
		class="bankbote-pane bankbote-capture"
		:aria-label="__('Capture a document')"
		@keydown.esc.stop.prevent="store.close_capture()"
	>
		<div v-if="store.refusal" class="bankbote-refusal" role="alert">
			<p>{{ store.refusal.message }}</p>
		</div>

		<div class="bankbote-capture-head">
			<h4>{{ heading }}</h4>
			<span class="bankbote-capture-party">
				<BrandIcon :icon="store.detail.row.icon" />
				<span class="bankbote-muted">{{ fact_text(store.detail.row.counterparty) }}</span>
			</span>
			<CopyRowButton :row="store.detail.row" />
			<button type="button" class="btn btn-default btn-xs" @click="store.close_capture()">
				<kbd class="bankbote-key">Esc</kbd> {{ __("Close") }}
			</button>
		</div>
		<p v-if="store.capture.pending" class="bankbote-muted">{{ sentence_text(store.capture.pending) }}</p>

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
					<div v-for="name in FIELDS" :key="name" class="bankbote-capture-field">
						<DeskControl
							:df="field_df(name)"
							:model-value="field_value(capture_form, name)"
							@update:model-value="(text) => edit(name, text)"
						/>
						<span v-if="origin_of(capture_form, name)" class="bankbote-origin">{{ origin_label(origin_of(capture_form, name)) }}</span>
					</div>
				</div>
				<label class="bankbote-capture-included">
					<input type="checkbox" :checked="capture_form.tax_included" @change="set_included($event.target.checked)" />
					{{ __("The amounts include tax") }}
				</label>

				<table class="bankbote-table bankbote-capture-lines">
					<thead>
						<tr>
							<th>{{ __("Description") }}</th>
							<th>{{ __("Expense account") }}</th>
							<th class="number">{{ capture_form.tax_included ? __("Gross amount") : __("Net amount") }}</th>
							<th>{{ __("Tax template") }}</th>
							<th><span class="sr-only">{{ __("Remove the line") }}</span></th>
						</tr>
					</thead>
					<tbody>
						<tr v-for="(capture_line, index) in capture_form.lines" :key="index">
							<td>
								<DeskControl
									:df="{ fieldtype: 'Data', fieldname: 'description', placeholder: __('Description') }"
									:model-value="capture_line.description.value"
									@update:model-value="(text) => edit_line(index, 'description', text)"
								/>
							</td>
							<td>
								<DeskControl
									:df="account_df"
									:model-value="capture_line.account.value"
									@update:model-value="(text) => edit_line(index, 'account', text)"
								/>
								<span v-if="capture_line.account.origin" class="bankbote-origin">{{ origin_label(capture_line.account.origin) }}</span>
							</td>
							<td class="number">
								<DeskControl
									:df="{ fieldtype: 'Data', fieldname: 'amount', placeholder: __('Amount') }"
									:model-value="capture_line.amount.value"
									@update:model-value="(text) => edit_line(index, 'amount', text)"
								/>
								<span v-if="capture_line.amount.origin" class="bankbote-origin">{{ origin_label(capture_line.amount.origin) }}</span>
								<span v-if="capture_line.rate" class="bankbote-muted">{{ percent(capture_line.rate) }}</span>
							</td>
							<td>
								<DeskControl
									:df="template_df"
									:model-value="capture_line.tax_template.value"
									@update:model-value="(text) => edit_line(index, 'tax_template', text)"
								/>
								<span v-if="capture_line.tax_template.origin" class="bankbote-origin">{{ origin_label(capture_line.tax_template.origin) }}</span>
								<template v-if="takes_item_rate(capture_form, capture_line)">
									<DeskControl
										:df="item_template_df(capture_form)"
										:model-value="capture_line.item_tax_template.value"
										@update:model-value="(text) => edit_line(index, 'item_tax_template', text)"
									/>
									<span v-if="capture_line.item_tax_template.origin" class="bankbote-origin">{{ origin_label(capture_line.item_tax_template.origin) }}</span>
									<span v-else class="bankbote-origin">{{ __("Choose the rate: without it no tax is booked.") }}</span>
								</template>
							</td>
							<td>
								<button
									type="button"
									class="btn btn-link btn-xs"
									:disabled="capture_form.lines.length < 2"
									:title="__('Remove the line')"
									:aria-label="__('Remove the line')"
									@click="remove_line_at(index)"
								>
									×
								</button>
							</td>
						</tr>
					</tbody>
				</table>
				<button type="button" class="btn btn-default btn-xs" @click="add_line_here()">{{ __("Add a line") }}</button>
				<p v-if="capture_form.expected_gross" class="bankbote-line">
					<span class="bankbote-muted">{{ __("The document totals") }}</span>
					{{ money(capture_form.expected_gross, currency) }}
				</p>
				<p v-if="capture_form.expected_taxes.length" class="bankbote-line">
					<span class="bankbote-muted">{{ __("The document's tax") }}</span>
					{{ capture_form.expected_taxes.map((tax) => money(tax, currency)).join(" · ") }}
				</p>
				<p v-if="capture_form.item_mode.length" class="bankbote-muted">
					{{ __("This chart takes the tax rates from Item Tax Templates: choose the rate of each line.") }}
				</p>

				<template v-if="!capture_form.stop">
					<p v-if="store.capture_state === 'previewing'" class="bankbote-muted" role="status">{{ __("Building the preview…") }}</p>
					<div v-else-if="store.capture_preview && store.capture_preview.ok === false" class="bankbote-refusal" role="alert">
						<p>{{ store.capture_preview.message }}</p>
					</div>
					<template v-else-if="store.capture_preview">
						<h5 class="bankbote-heading">{{ __("Purchase Invoice") }}</h5>
						<div v-for="capture_invoice in store.capture_preview.invoices" :key="capture_invoice.bill_no" class="bankbote-capture-invoice">
							<p class="bankbote-voucher-head">
								<strong>{{ capture_invoice.supplier }} · {{ capture_invoice.bill_no }}</strong>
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
									<td>{{ line.account }}<div v-if="line.party" class="bankbote-muted">{{ line.party }}</div></td>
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
import { computed, ref, watch } from "vue";
import { useStore } from "../store.js";
import { NAMES, origin_label } from "../capture_names.js";
import { add_line, edit_field, edit_line as edit_line_of, full_form_route, missing, remove_line, set_tax_included, signature, takes_item_rate } from "../form_rules.js";
import { date_text, fact_text, is_zero, money, percent, sentence_text, shortened } from "../format.js";
import BrandIcon from "./BrandIcon.vue";
import CopyRowButton from "./CopyRowButton.vue";
import DeskControl from "./DeskControl.vue";

const store = useStore();

const FIELDS = ["supplier", "bill_no", "bill_date", "due_date", "cost_center"];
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

const LABELS = {
	supplier: () => __("Supplier"),
	bill_no: () => __("Supplier Invoice No"),
	bill_date: () => __("Supplier Invoice Date"),
	due_date: () => __("Due Date"),
	cost_center: () => __("Cost Center"),
};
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

// The rates the company's Item Tax Templates carry, to choose from for a line whose tax template takes its rates from them.
function item_template_df(capture_form) {
	const options = [{ label: "", value: "" }].concat(
		capture_form.item_templates.map((capture_item_template) => ({
			label: `${capture_item_template.name} (${percent(capture_item_template.rate)})`,
			value: capture_item_template.name,
		}))
	);
	return { fieldtype: "Select", fieldname: "item_tax_template", placeholder: __("Tax rate"), options };
}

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
			label: `${candidate.party_name || candidate.party} · ${money(candidate.amount, currency.value)}`,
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
.bankbote-capture-head {
	display: flex;
	gap: var(--margin-sm);
	align-items: center;
	justify-content: space-between;
}

.bankbote-capture-party {
	display: flex;
	gap: var(--margin-xs);
	align-items: center;
	min-width: 0;
	margin-right: auto;
}

.bankbote-capture-head h4 {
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

.bankbote-capture-fields {
	display: grid;
	grid-template-columns: repeat(auto-fit, minmax(11rem, 1fr));
	gap: var(--margin-sm);
	margin-top: var(--margin-sm);
}

.bankbote-capture-field.unsure .bankbote-control {
	opacity: 1;
}

/* The origin of a value is a line under it, so it is read with the value and never hidden in a tooltip. */
.bankbote-origin {
	display: block;
	color: var(--text-muted);
	font-size: var(--text-xs);
}

.bankbote-capture-included {
	display: flex;
	gap: var(--margin-xs);
	align-items: center;
	margin: var(--margin-sm) 0;
	font-size: var(--text-sm);
}

.bankbote-capture-lines td {
	min-width: 7rem;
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
