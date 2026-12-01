<template>
	<section class="bankbote-pane bankbote-document" :class="{ large }" :aria-label="__('Document')">
		<div class="bankbote-document-head">
			<!-- Beside the booking the name of the document says what the pane shows. -->
			<h4 :class="{ 'sr-only': owner && !large }">{{ __("Document") }}</h4>
			<span v-if="owner" class="bankbote-muted bankbote-document-owner" :title="`${__(owner.doctype)} ${owner.name}`">
				<OpenLink :doctype="owner.doctype" :name="owner.name" :text="`${__(owner.doctype)} ${owner.name}`" />
			</span>
			<span v-if="owner" class="bankbote-view-toggle" role="group" :aria-label="__('Show the document as')">
				<button
					type="button"
					class="btn btn-xs"
					:class="showing_data ? 'btn-primary' : 'btn-default'"
					:aria-pressed="showing_data ? 'true' : 'false'"
					:disabled="!store.can_switch_view"
					:title="store.can_switch_view ? '' : __('No data could be read for this document.')"
					@click="store.set_document_view('data')"
				>
					{{ __("Data") }}
				</button>
				<button
					type="button"
					class="btn btn-xs"
					:class="showing_data ? 'btn-default' : 'btn-primary'"
					:aria-pressed="showing_data ? 'false' : 'true'"
					@click="store.set_document_view('image')"
				>
					{{ __("Image") }}
				</button>
				<kbd class="bankbote-key" :title="__('Show the document as its data or as its image')">m</kbd>
			</span>
			<span class="bankbote-document-keys">
				<span v-if="store.can_zoom_document" class="bankbote-zoom" role="group" :aria-label="__('Zoom the document')">
					<button
						type="button"
						class="btn btn-default btn-xs"
						:title="__('Smaller')"
						:aria-label="__('Smaller')"
						@click="store.zoom_document(-25)"
					>
						<template v-if="large"><kbd class="bankbote-key">−</kbd> {{ __("Smaller") }}</template>
						<template v-else>−</template>
					</button>
					<button
						type="button"
						class="btn btn-default btn-xs"
						:disabled="store.document_zoom === 100"
						:title="__('Back to 100 %')"
						@click="store.reset_zoom()"
					>
						{{ store.document_zoom }} %<kbd v-if="large" class="bankbote-key">0</kbd>
					</button>
					<button
						type="button"
						class="btn btn-default btn-xs"
						:title="__('Larger')"
						:aria-label="__('Larger')"
						@click="store.zoom_document(25)"
					>
						<template v-if="large"><kbd class="bankbote-key">+</kbd> {{ __("Larger") }}</template>
						<template v-else>+</template>
					</button>
				</span>
				<template v-if="!large">
					<button type="button" class="btn btn-default btn-xs" :disabled="!files.length" @click="store.toggle_document_focus()">
						<kbd class="bankbote-key">v</kbd> {{ __("Large") }}
					</button>
				</template>
				<template v-else>
					<button type="button" class="btn btn-default btn-xs" @click="store.toggle_document_focus()">
						<kbd class="bankbote-key">Esc</kbd> {{ __("Back") }}
					</button>
				</template>
				<span v-if="files.length > 1 && !showing_data" class="bankbote-muted">
					<kbd class="bankbote-key">f</kbd> {{ __("Next file") }}
				</span>
			</span>
		</div>

		<p v-if="document_data" class="bankbote-data-source">
			<span class="bankbote-chip" :class="{ warning: document_data.source !== 'e_invoice' }">{{ source_chip(document_data) }}</span>
			<span class="bankbote-muted bankbote-data-source-text" :title="source_line(document_data).label">{{ source_line(document_data).label }}</span>
			<button
				v-if="document_data.file && showing_data && file_index(document_data) >= 0"
				type="button"
				class="btn btn-link btn-xs"
				@click="store.show_data_file()"
			>
				{{ __("Show the file") }}
			</button>
		</p>
		<p v-if="document_data && document_data.differences.length" class="bankbote-data-differs" role="status">
			{{ differences_text(document_data) }}
		</p>

		<p v-if="!owner" class="bankbote-empty">
			{{ __("Choose a candidate to see its document here, beside the booking.") }}
		</p>
		<div v-else-if="showing_data" class="bankbote-viewer-box">
			<DocumentSheet :document_data="document_data" />
		</div>
		<p v-else-if="!files.length" class="bankbote-empty">
			{{ __("No document is attached to {0}.", [owner.name]) }}
		</p>
		<template v-else>
			<div v-if="files.length > 1" class="bankbote-files" role="tablist" :aria-label="__('Files of the document')">
				<button
					v-for="(attachment, index) in files"
					:key="attachment.url"
					role="tab"
					class="btn btn-xs"
					:class="index === current_index ? 'btn-primary' : 'btn-default'"
					:aria-selected="index === current_index ? 'true' : 'false'"
					@click="store.document_index = index"
				>
					{{ label(attachment) }}
				</button>
			</div>
			<p class="bankbote-file-line">
				<span v-if="current.kind === 'print' && owner.doctype === 'Sales Invoice'" class="bankbote-chip">
					{{ __("Print of the sales invoice") }}
				</span>
				<span v-else-if="current.kind === 'print'" class="bankbote-chip warning">
					{{ __("Print of the document, not the original") }}
				</span>
				<span v-else class="bankbote-chip">{{ __("Original") }}</span>
				<span v-if="current.kind === 'print' && owner.doctype === 'Purchase Invoice'" class="bankbote-muted">
					{{ __("No original is attached to this purchase invoice.") }}
				</span>
				<span class="bankbote-muted">{{ current.file_name }}</span>
				<span v-if="!names_document(current)" class="bankbote-muted">{{ __("for {0}", [owner.name]) }}</span>
				<span class="bankbote-muted">{{ size_text(current) }}</span>
				<a v-if="file_link(current.url)" :href="file_link(current.url)" target="_blank" rel="noopener">{{ __("Open in a new tab") }}</a>
			</p>
			<dl
				v-if="facts_of(current).length"
				class="bankbote-fact-list bankbote-print-facts"
				:aria-label="__('Facts of the document')"
			>
				<template v-for="field in facts_of(current)" :key="field.fieldname">
					<dt>{{ __(field.label) }}</dt>
					<dd :class="{ unknown: !is_known(field.value) }">{{ field_text(field, current) }}</dd>
				</template>
			</dl>
			<p v-if="large && is_pdf(current)" class="bankbote-muted bankbote-keys-hint">
				{{ __("The keys act on the page. After a click into the document, click beside it to use them again.") }}
			</p>
			<div class="bankbote-viewer-box">
				<!-- The browser's own viewer; a new address replaces the frame, which stops loading the old one. -->
				<iframe
					v-if="is_pdf(current)"
					:key="current.url"
					class="bankbote-viewer"
					:style="frame_style(store.document_zoom)"
					:src="viewer_url(current.url)"
					loading="lazy"
					@load="keep_focus"
					:title="__('Document {0}', [current.file_name])"
				></iframe>
				<img
					v-else-if="is_image(current)"
					:key="current.url"
					class="bankbote-image"
					:style="{ width: `${store.document_zoom}%` }"
					:src="current.url"
					loading="lazy"
					:alt="__('Document {0}', [current.file_name])"
				/>
				<p v-else class="bankbote-empty">
					{{ __("This file cannot be shown here. Open it in a new tab.") }}
				</p>
			</div>
		</template>
	</section>
</template>

<script setup>
import { computed, watch } from "vue";
import { useStore } from "../store.js";
import { date_text, fact_text, is_known, money } from "../format.js";
import { frame_style, viewer_url } from "../zoom.js";
import { file_link } from "../links.js";
import DocumentSheet from "./DocumentSheet.vue";
import OpenLink from "./OpenLink.vue";

const store = useStore();

const owner = computed(() => store.document_owner);
const document_data = computed(() => store.document_data);
const showing_data = computed(() => store.document_view === "data");
const files = computed(() => store.documents);
const current_index = computed(() => Math.min(store.document_index, files.value.length - 1));
const current = computed(() => files.value[current_index.value]);

const props = defineProps({ large: { type: Boolean, default: false } });

// Another file starts at 100 %.
watch(
	() => (current.value ? current.value.url : null),
	() => store.reset_zoom()
);

// A viewer that takes the focus when it loads would swallow the keys of the page; the large view takes it back.
function keep_focus(event) {
	if (!props.large || document.activeElement !== event.target) return;
	event.target.closest(".bankbote-focus")?.focus({ preventScroll: true });
}

// A file whose name does not carry the document's number gets the number beside it.
function names_document(attachment) {
	const plain = (text) => String(text || "").toLowerCase().replace(/[^a-z0-9]/g, "");
	return plain(attachment.file_name).includes(plain(owner.value.name));
}

function is_pdf(attachment) {
	return attachment.mime_type === "application/pdf" || attachment.kind === "print";
}

function is_image(attachment) {
	return String(attachment.mime_type || "").startsWith("image/");
}

function label(attachment) {
	return attachment.kind === "print" ? __("Print copy") : attachment.file_name;
}

// A print shows what the original would: the facts of its document, which the generic print partly leaves out.
function facts_of(attachment) {
	return attachment.kind === "print" ? attachment.facts || [] : [];
}

function field_text(field, attachment) {
	if (!is_known(field.value)) return fact_text(field.value);
	if (field.kind === "amount") return money(field.value.value, attachment.currency);
	if (field.kind === "date") return date_text(field.value.value);
	return field.value.value;
}

// Where the data of the document comes from, in a word and in a sentence; the sheet never passes for the original.
function source_chip(document_data) {
	if (document_data.source === "e_invoice") return __("E-invoice");
	if (document_data.source === "provider") return __("Read by an app");
	return __("Posted document");
}

function source_text(document_data) {
	if (document_data.source === "e_invoice") {
		const syntax = document_data.syntax === "cii" ? "UN/CEFACT CII" : "UBL";
		const container = document_data.container === "pdf" ? __("XML inside a PDF") : __("XML file");
		return __("Data read from {0} ({1}, {2}).", [document_data.file_name, syntax, container]);
	}
	if (document_data.source === "provider") {
		const note = document_data.confidence ? ` ${document_data.confidence}` : "";
		return `${__("Data from {0}.", [document_data.label])}${note}`;
	}
	return __("Data of the posted document: what ERPNext holds, not what the document says.");
}

function file_index(document_data) {
	return files.value.findIndex((attachment) => attachment.name === document_data.file);
}

// Where the posted document says something else than the e-invoice, in plain words, both values.
function differences_text(document_data) {
	const parts = document_data.differences.map((data_difference) =>
		data_difference.subject === "number"
			? __("invoice number {0}, the e-invoice has {1}", [data_difference.posted, data_difference.document])
			: __("gross amount {0}, the e-invoice has {1}", [
					money(data_difference.posted, document_data.currency),
					money(data_difference.document, document_data.currency),
				])
	);
	return __("The posted document differs from the e-invoice: {0}.", [parts.join("; ")]);
}

// The sentence about where the data comes from, also as the tooltip of its line where the line cuts it.
function source_line(document_data) {
	return { label: source_text(document_data) };
}

function size_text(attachment) {
	const bytes = attachment.size;
	if (!bytes) return "";
	if (bytes < 1024 * 1024) return __("{0} KB", [format_number(bytes / 1024, null, 0)]);
	return __("{0} MB", [format_number(bytes / 1024 / 1024, null, 1)]);
}
</script>

<style>
.bankbote-document {
	display: flex;
	flex-direction: column;
	gap: var(--margin-xs);
}

@media (min-width: 1280px) {
	.bankbote-document {
		height: var(--bankbote-pane-height, calc(100vh - 10rem));
	}
}

/* One line beside the document: what it belongs to gives way, from its start, to the controls. */
.bankbote-document-head {
	display: flex;
	gap: var(--margin-sm);
	align-items: center;
	min-width: 0;
	font-size: var(--text-sm);
	white-space: nowrap;
}

.bankbote-document-head > * {
	flex: none;
}

.bankbote-document .bankbote-document-head h4 {
	margin: 0;
}

.bankbote-document-head > .bankbote-document-owner {
	display: flex;
	flex: 0 1 auto;
	min-width: 2rem;
}

.bankbote-document-owner .bankbote-open-link {
	display: inline-flex;
	min-width: 0;
}

.bankbote-document-owner .bankbote-open-text {
	min-width: 0;
	overflow: hidden;
	direction: rtl;
	text-overflow: ellipsis;
}

.bankbote-document-owner .bankbote-open-icon {
	flex: none;
}

.bankbote-files {
	display: flex;
	flex-wrap: wrap;
	gap: var(--margin-xs);
	align-items: center;
}

.bankbote-view-toggle {
	display: inline-flex;
	gap: 2px;
	align-items: center;
}

.bankbote-view-toggle .btn[aria-pressed="true"] {
	font-weight: var(--weight-semibold);
}

/* Where the data comes from is one line: its sentence is cut, the chip and the way to the file stay. */
.bankbote-data-source {
	display: flex;
	gap: var(--margin-sm);
	align-items: center;
	margin: 0;
	font-size: var(--text-sm);
	white-space: nowrap;
}

.bankbote-data-source > * {
	flex: none;
}

.bankbote-data-source > .bankbote-data-source-text {
	flex: 0 1 auto;
	min-width: 0;
	overflow: hidden;
	text-overflow: ellipsis;
}

.bankbote-data-differs {
	margin: 0;
	padding: var(--padding-xs) var(--padding-sm);
	border-radius: var(--border-radius-sm);
	background: var(--alert-bg-warning);
	color: var(--alert-text-warning);
	font-size: var(--text-sm);
}

.bankbote-print-facts {
	margin: 0;
	padding: var(--padding-sm);
	border: 1px solid var(--border-color);
	border-radius: var(--border-radius-sm);
	background: var(--subtle-fg);
}

.bankbote-document-keys {
	display: flex;
	gap: var(--margin-xs);
	align-items: center;
	margin-left: auto;
}

.bankbote-document.large {
	height: 100%;
}

.bankbote-zoom {
	display: inline-flex;
	gap: 2px;
	align-items: center;
}

.bankbote-keys-hint {
	margin: 0;
	font-size: var(--text-xs);
}

.bankbote-file-line {
	display: flex;
	flex-wrap: wrap;
	gap: 2px var(--margin-sm);
	align-items: center;
	margin: 0;
	font-size: var(--text-sm);
}

.bankbote-file-line .bankbote-chip {
	white-space: normal;
}

.bankbote-viewer-box {
	flex: 1 1 auto;
	min-height: 0;
	overflow: auto;
}

.bankbote-viewer {
	display: block;
	box-sizing: border-box;
	width: 100%;
	height: 100%;
	min-height: 32rem;
	border: 1px solid var(--border-color);
	border-radius: var(--border-radius-sm);
	background: var(--bg-color);
}

.bankbote-image {
	display: block;
	width: 100%;
	max-width: none;
	border: 1px solid var(--border-color);
	border-radius: var(--border-radius-sm);
}
</style>
