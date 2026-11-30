<template>
	<section class="bankbote-pane bankbote-document" :aria-label="__('Document')">
		<div class="bankbote-document-head">
			<h4>{{ __("Document") }}</h4>
			<span v-if="owner" class="bankbote-muted">{{ __(owner.doctype) }} {{ owner.name }}</span>
		</div>

		<p v-if="!owner" class="bankbote-empty">
			{{ __("Choose a candidate to see its document here, beside the booking.") }}
		</p>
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
				<kbd class="bankbote-key">f</kbd>
			</div>
			<p class="bankbote-file-line">
				<span v-if="current.kind === 'print'" class="bankbote-chip warning">
					{{ __("Print of the document, not the original") }}
				</span>
				<span v-else class="bankbote-chip">{{ __("Original") }}</span>
				<span v-if="current.kind === 'print' && owner.doctype === 'Purchase Invoice'" class="bankbote-muted">
					{{ __("No original is attached to this purchase invoice.") }}
				</span>
				<span class="bankbote-muted">{{ current.file_name }}</span>
				<span class="bankbote-muted">{{ size_text(current) }}</span>
				<a :href="current.url" target="_blank" rel="noopener">{{ __("Open in a new tab") }}</a>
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
			<!-- The browser's own viewer; a new address replaces the frame, which stops loading the old one. -->
			<iframe
				v-if="is_pdf(current)"
				:key="current.url"
				class="bankbote-viewer"
				:src="current.url"
				loading="lazy"
				:title="__('Document {0}', [current.file_name])"
			></iframe>
			<img
				v-else-if="is_image(current)"
				:key="current.url"
				class="bankbote-image"
				:src="current.url"
				loading="lazy"
				:alt="__('Document {0}', [current.file_name])"
			/>
			<p v-else class="bankbote-empty">
				{{ __("This file cannot be shown here. Open it in a new tab.") }}
			</p>
		</template>
	</section>
</template>

<script setup>
import { computed } from "vue";
import { useStore } from "../store.js";
import { date_text, fact_text, is_known, money } from "../format.js";

const store = useStore();

const owner = computed(() => store.document_owner);
const files = computed(() => store.documents);
const current_index = computed(() => Math.min(store.document_index, files.value.length - 1));
const current = computed(() => files.value[current_index.value]);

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
		height: calc(100vh - 14rem);
	}
}

.bankbote-document-head {
	display: flex;
	flex-wrap: wrap;
	gap: var(--margin-sm);
	align-items: baseline;
	font-size: var(--text-sm);
}

.bankbote-document-head h4 {
	margin: 0;
}

.bankbote-files {
	display: flex;
	flex-wrap: wrap;
	gap: var(--margin-xs);
	align-items: center;
}

.bankbote-print-facts {
	margin: 0;
	padding: var(--padding-sm);
	border: 1px solid var(--border-color);
	border-radius: var(--border-radius-sm);
	background: var(--subtle-fg);
}

.bankbote-file-line {
	display: flex;
	flex-wrap: wrap;
	gap: 2px var(--margin-sm);
	align-items: center;
	margin: 0;
	font-size: var(--text-sm);
}

.bankbote-viewer {
	flex: 1 1 auto;
	width: 100%;
	min-height: 32rem;
	border: 1px solid var(--border-color);
	border-radius: var(--border-radius-sm);
	background: var(--bg-color);
}

.bankbote-image {
	max-width: 100%;
	border: 1px solid var(--border-color);
	border-radius: var(--border-radius-sm);
}
</style>
