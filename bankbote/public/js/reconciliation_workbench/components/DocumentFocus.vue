<template>
	<div
		ref="layer"
		class="bankbote-focus"
		role="region"
		tabindex="-1"
		:aria-label="__('Document, large')"
		@keydown.esc.stop.prevent="store.toggle_document_focus()"
	>
		<aside v-if="row" class="bankbote-focus-facts">
			<h5 class="bankbote-heading">{{ __("Bank transaction") }}</h5>
			<p class="bankbote-big bankbote-amount" :class="row.direction">
				{{ signed_money(row.amount, row.currency, row.direction) }}
			</p>
			<dl class="bankbote-fact-list">
				<dt>{{ __("Bank date") }}</dt>
				<dd>{{ date_text(row.date) }}</dd>
				<dt>{{ __("Counterparty") }}</dt>
				<dd class="bankbote-with-icon">
					<BrandIcon :icon="row.icon" />
					<span>{{ fact_text(row.counterparty) }}</span>
				</dd>
				<dt>{{ __("IBAN") }}</dt>
				<dd class="bankbote-iban">{{ fact_text(row.iban) }}</dd>
				<dt>{{ __("Reference") }}</dt>
				<dd>{{ fact_text(row.reference) }}</dd>
				<dt>{{ __("Description") }}</dt>
				<dd>{{ fact_text(row.description) }}</dd>
			</dl>
			<template v-if="candidate">
				<h5 class="bankbote-heading">{{ __("Candidate in view") }}</h5>
				<dl class="bankbote-fact-list">
					<dt>{{ __(candidate.doctype) }}</dt>
					<dd><OpenLink :doctype="candidate.doctype" :name="candidate.name" :text="candidate.name" /></dd>
					<dt>{{ __("Party") }}</dt>
					<dd class="bankbote-with-icon">
						<BrandIcon :icon="candidate.icon" />
						<span>{{ party_text("", candidate.party, candidate.party_label) }}</span>
						<OpenLink v-if="candidate.party_type" :doctype="candidate.party_type" :name="candidate.party" />
					</dd>
					<dt>{{ __("Dates") }}</dt>
					<dd>{{ candidate_dates(candidate) }}</dd>
					<dt>{{ __("Amount") }}</dt>
					<dd class="bankbote-amount">{{ money(candidate.amount, row.currency) }}</dd>
				</dl>
			</template>
		</aside>
		<DocumentView large />
	</div>
</template>

<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from "vue";
import { useStore } from "../store.js";
import { candidate_dates, date_text, fact_text, money, party_text, signed_money } from "../format.js";
import BrandIcon from "./BrandIcon.vue";
import DocumentView from "./DocumentView.vue";
import OpenLink from "./OpenLink.vue";

const store = useStore();
const layer = ref(null);
const row = computed(() => (store.detail ? store.detail.row : null));
const candidate = computed(() => store.candidate_in_view);

// The keys return where they were before the document was enlarged.
let before = null;
onMounted(() => {
	before = document.activeElement;
	nextTick(() => layer.value?.focus({ preventScroll: true }));
});
onBeforeUnmount(() => before?.focus?.({ preventScroll: true }));
</script>

<style>
/* Over the page, but not over the desk's dialogs: most of the window for the document, the facts beside it. */
.bankbote-focus {
	position: fixed;
	inset: 1rem;
	z-index: 1030;
	display: grid;
	grid-template-columns: minmax(14rem, 22rem) minmax(0, 1fr);
	gap: var(--margin-md);
	padding: var(--padding-md);
	border: 1px solid var(--border-color);
	border-radius: var(--border-radius-lg, var(--border-radius));
	background: var(--bg-color);
	box-shadow: var(--shadow-lg, 0 8px 32px rgba(0, 0, 0, 0.25));
	outline: none;
}

.bankbote-focus-facts {
	overflow-y: auto;
	font-size: var(--text-sm);
}

.bankbote-focus-facts .bankbote-iban {
	white-space: nowrap;
}

.bankbote-focus-facts .bankbote-with-icon {
	display: flex;
	gap: var(--margin-xs);
	align-items: center;
}

.bankbote-focus-facts .bankbote-fact-list {
	grid-template-columns: minmax(6rem, max-content) minmax(0, 1fr);
}

.bankbote-focus .bankbote-document {
	height: auto;
	min-height: 0;
	overflow: hidden;
}

@media (max-width: 900px) {
	.bankbote-focus {
		grid-template-columns: minmax(0, 1fr);
		grid-template-rows: auto minmax(0, 1fr);
	}
}
</style>
