<template>
	<div class="bankbote-facts">
		<div class="bankbote-facts-head">
			<span class="bankbote-direction" :class="row.direction">
				{{ row.direction === "in" ? __("Money in") : __("Money out") }}
			</span>
			<span class="bankbote-copyable">
				<strong class="bankbote-amount bankbote-big" :class="row.direction">
					{{ signed_money(row.amount, row.currency, row.direction) }}
				</strong>
				<CopyButton :value="entry('amount')" :label="__('Amount')" />
			</span>
			<span class="bankbote-copyable">
				<span class="bankbote-date">{{ date_text(row.date) }}</span>
				<CopyButton :value="entry('date')" :label="__('Bank date')" />
			</span>
			<BrandIcon class="bankbote-facts-icon" :icon="row.icon" size="lg" />
			<span class="bankbote-copyable">
				<strong v-if="is_known(row.counterparty)">
					<component :is="piece.hit ? 'mark' : 'span'" v-for="(piece, index) in name_pieces(row.counterparty.value)" :key="index">{{ piece.text }}</component>
				</strong>
				<strong v-else>{{ fact_text(row.counterparty) }}</strong>
				<CopyButton :value="entry('counterparty')" :label="__('Counterparty')" />
			</span>
			<span class="bankbote-chip">{{ __(row.state_label) }}</span>
			<span v-if="row.possible_duplicate" class="bankbote-chip danger">{{ __("Possible duplicate") }}</span>
			<span v-if="row.payment_service" class="bankbote-chip">{{ __("Payment service") }}</span>
			<CopyRowButton :row="row" />
			<OpenLink class="bankbote-open" doctype="Bank Transaction" :name="row.name" :text="row.name" />
		</div>
		<dl class="bankbote-fact-list">
			<dt>{{ __("Description") }}<CopyButton :value="entry('description')" :label="__('Description')" /></dt>
			<dd :class="{ unknown: !is_known(row.description) }">
				<template v-if="is_known(row.description)">
					<component :is="piece.hit ? 'mark' : 'span'" v-for="(piece, index) in pieces(row.description.value)" :key="index">{{ piece.text }}</component>
				</template>
				<template v-else>{{ fact_text(row.description) }}</template>
			</dd>
			<dt>{{ __("Reference") }}<CopyButton :value="entry('reference')" :label="__('Reference')" /></dt>
			<dd :class="{ unknown: !is_known(row.reference) }">
				<template v-if="is_known(row.reference)">
					<component :is="piece.hit ? 'mark' : 'span'" v-for="(piece, index) in pieces(row.reference.value)" :key="index">{{ piece.text }}</component>
				</template>
				<template v-else>{{ fact_text(row.reference) }}</template>
			</dd>
			<dt>{{ __("IBAN") }}<CopyButton :value="entry('iban')" :label="__('IBAN')" /></dt>
			<dd class="bankbote-iban" :class="{ unknown: !is_known(row.iban) }">
				<mark v-if="iban_found && is_known(row.iban)">{{ row.iban.value }}</mark>
				<template v-else>{{ fact_text(row.iban) }}</template>
			</dd>
			<dt>{{ __("Bank Account") }}<CopyButton :value="entry('bank_account')" :label="__('Bank Account')" /></dt>
			<dd>
				{{ row.bank_account }}
				<OpenLink v-if="row.bank_account" doctype="Bank Account" :name="row.bank_account" />
			</dd>
			<template v-if="row.state === 'partly'">
				<dt>{{ __("Reconciled so far") }}</dt>
				<dd>{{ money(row.allocated, row.currency) }}</dd>
				<dt>{{ __("Not reconciled") }}</dt>
				<dd>{{ money(row.unallocated, row.currency) }}</dd>
			</template>
			<dt>{{ __("Party suggested by ERPNext") }}</dt>
			<dd :class="{ unknown: !is_known(row.suggested_party) }">
				{{ suggested_party }}
				<OpenLink
					v-if="is_known(row.suggested_party) && is_known(row.suggested_party_type)"
					:doctype="row.suggested_party_type.value"
					:name="row.suggested_party.value"
				/>
				<span v-if="is_known(row.suggested_party)" class="bankbote-muted">
					{{ __("(shown only, never a reason)") }}
				</span>
			</dd>
			<template v-if="row.hold_note">
				<dt>{{ __("Note") }}</dt>
				<dd>{{ row.hold_note }}</dd>
			</template>
			<template v-if="row.reserved_by">
				<dt>{{ __("Reserved by draft") }}</dt>
				<dd>{{ row.reserved_doctype ? `${__(row.reserved_doctype)} ${row.reserved_by}` : row.reserved_by }}</dd>
			</template>
			<template v-if="detail.vouchers.length">
				<dt>{{ __("Vouchers") }}</dt>
				<dd>
					<div v-for="voucher in detail.vouchers" :key="voucher.doctype + voucher.name">
						<OpenLink :doctype="voucher.doctype" :name="voucher.name" :text="`${__(voucher.doctype)} ${voucher.name}`" />
						{{ money(voucher.amount, row.currency) }}
						<span v-if="voucher.created_here" class="bankbote-muted">{{ __("created here") }}</span>
						<span v-if="voucher.data && voucher.data.source === 'e_invoice'" class="bankbote-chip">
							{{ __("E-invoice") }}
						</span>
						<button
							v-if="voucher.attachments.length"
							type="button"
							class="btn btn-link btn-xs"
							@click="show_document(voucher)"
						>
							{{ __("Show the document") }}
						</button>
					</div>
				</dd>
			</template>
		</dl>
		<details class="bankbote-bank-data">
			<summary>{{ __("Bank data") }}</summary>
			<dl class="bankbote-fact-list">
				<dt>{{ __("Transaction ID") }}<CopyButton :value="entry('transaction_id')" :label="__('Transaction ID')" /></dt>
				<dd :class="{ unknown: !is_known(row.transaction_id) }">{{ fact_text(row.transaction_id) }}</dd>
				<dt>{{ __("Transaction type") }}</dt>
				<dd :class="{ unknown: !is_known(row.transaction_type) }">{{ fact_text(row.transaction_type) }}</dd>
				<template v-for="field in row.fields" :key="field.fieldname">
					<dt>{{ __(field.label) }}<CopyButton :value="entry(field.fieldname)" :label="__(field.label)" /></dt>
					<dd :class="{ unknown: !is_known(field.value) }">
						{{ field.kind === "amount" && is_known(field.value) ? money(field.value.value, row.currency) : fact_text(field.value) }}
					</dd>
				</template>
			</dl>
		</details>
	</div>
</template>

<script setup>
import { computed } from "vue";
import { useStore } from "../store.js";
import { found_texts, marked_pieces, names_iban } from "../evidence.js";
import { date_text, fact_text, is_known, money, signed_money } from "../format.js";
import { entries_of } from "../copying.js";
import { entry_of } from "../copy.js";
import BrandIcon from "./BrandIcon.vue";
import CopyButton from "./CopyButton.vue";
import CopyRowButton from "./CopyRowButton.vue";
import OpenLink from "./OpenLink.vue";

const props = defineProps({ detail: { type: Object, required: true } });

const row = computed(() => props.detail.row);

// The bank text marks what the candidate in view was found by: the one chosen or pointed at, otherwise those of
// the first rank.
const store = useStore();
const in_view = computed(() => {
	// Only what is on screen: a candidate behind "More" marks nothing until it is shown.
	const candidates = store.visible_candidates;
	const pointed = candidates.filter((candidate) => candidate.name === store.focused_candidate);
	return pointed.length ? pointed : candidates.filter((candidate) => candidate.rank === 1);
});
const needles = computed(() => in_view.value.flatMap((candidate) => found_texts(candidate.reasons)));
const iban_found = computed(() => in_view.value.some((candidate) => names_iban(candidate.reasons)));

function show_document(voucher) {
	store.point_at(voucher);
	store.document_focus = true;
}

// The words of the counterparty's name that matched, as the server gives them for the candidate in view; each
// is marked on its own, in whatever order the name has them.
const name_words = computed(() => in_view.value.flatMap((candidate) => candidate.name_words));

function name_pieces(text) {
	return marked_pieces(text, name_words.value);
}

function pieces(text) {
	return marked_pieces(text, needles.value);
}
// What the controls copy: the values of the row as the server gave them, in the order of the whole row.
const entries = computed(() => entries_of(props.detail.row));

function entry(key) {
	return entry_of(entries.value, key)?.value || "";
}

const suggested_party = computed(() => party_text(props.detail.row));

function party_text(row) {
	if (!is_known(row.suggested_party)) return fact_text(row.suggested_party);
	const type = is_known(row.suggested_party_type) ? `${__(row.suggested_party_type.value)} ` : "";
	return `${type}${row.suggested_party.value}`;
}
</script>

<style>
.bankbote-facts-icon {
	align-self: center;
}

.bankbote-facts-head {
	display: flex;
	flex-wrap: wrap;
	gap: 2px var(--margin-sm);
	align-items: baseline;
	color: var(--heading-color);
}

.bankbote-big {
	font-size: var(--text-xl, 1.25rem);
	font-variant-numeric: tabular-nums;
}

.bankbote-direction {
	padding: 0 6px;
	border-radius: var(--border-radius-full);
	font-size: var(--text-xs);
	font-weight: var(--weight-medium);
	background: var(--subtle-fg);
	color: var(--text-color);
}

.bankbote-direction.in {
	background: var(--alert-bg-success);
	color: var(--alert-text-success);
}

.bankbote-iban {
	/* Breaks only between the blocks of four. */
	white-space: normal;
	word-spacing: 0.1em;
	font-variant-numeric: tabular-nums;
	letter-spacing: 0.02em;
}

.bankbote-facts mark {
	padding: 0 2px;
	border-radius: 3px;
	background: var(--alert-bg-warning);
	color: var(--alert-text-warning);
}

.bankbote-copyable {
	display: inline-flex;
	gap: 2px;
	align-items: baseline;
}

.bankbote-open {
	margin-left: auto;
	font-size: var(--text-sm);
}

.bankbote-fact-list {
	display: grid;
	grid-template-columns: minmax(7rem, max-content) minmax(0, 1fr);
	gap: 2px var(--margin-md);
	margin: var(--margin-sm) 0 0;
	font-size: var(--text-sm);
}

.bankbote-fact-list dt {
	color: var(--text-muted);
	font-weight: var(--weight-regular);
}

.bankbote-fact-list dd {
	margin: 0;
	color: var(--text-color);
	overflow-wrap: anywhere;
}

.bankbote-fact-list dd.unknown {
	color: var(--text-muted);
	font-style: italic;
}

.bankbote-bank-data {
	margin-top: var(--margin-xs);
	font-size: var(--text-sm);
}

.bankbote-bank-data summary {
	color: var(--text-muted);
	cursor: pointer;
}
</style>
