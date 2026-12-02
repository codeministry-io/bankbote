<template>
	<div class="bankbote-facts">
		<!-- One head of the same height for every row: the icon beside the name it belongs to and the amount,
		below them one line with the direction, the date, the state and the bank transaction itself. -->
		<header class="bankbote-head">
			<BrandIcon class="bankbote-head-icon" :icon="row.icon" size="xxl" />
			<span class="bankbote-head-title bankbote-copyable">
				<span class="bankbote-head-name" :title="__('Counterparty: {0}', [fact_text(row.counterparty)])">
					<strong v-if="is_known(row.counterparty)">
						<component :is="piece.hit ? 'mark' : 'span'" v-for="(piece, index) in name_pieces(row.counterparty.value)" :key="index">{{ piece.text }}</component>
					</strong>
					<strong v-else>{{ fact_text(row.counterparty) }}</strong>
				</span>
				<CopyButton :value="entry('counterparty')" :label="__('Counterparty')" />
			</span>
			<span class="bankbote-head-amount bankbote-copyable">
				<strong class="bankbote-amount bankbote-big" :class="row.direction">
					{{ signed_money(row.amount, row.currency, row.direction) }}
				</strong>
				<CopyButton :value="entry('amount')" :label="__('Amount')" />
			</span>
			<div class="bankbote-head-meta">
				<span class="bankbote-direction" :class="row.direction">
					{{ row.direction === "in" ? __("Money in") : __("Money out") }}
				</span>
				<span class="bankbote-copyable bankbote-head-date">
					<span class="bankbote-date">{{ date_text(row.date) }}</span>
					<CopyButton :value="entry('date')" :label="__('Bank date')" />
				</span>
				<span class="bankbote-chip bankbote-head-state" :title="__(row.state_label)">{{ __(row.state_label) }}</span>
				<span v-if="row.possible_duplicate" class="bankbote-chip danger" :title="__('Possible duplicate')">
					{{ __("Possible duplicate") }}
				</span>
				<span v-if="row.payment_service" class="bankbote-chip" :title="__('Payment service')">
					{{ __("Payment service") }}
				</span>
				<OpenLink class="bankbote-open" doctype="Bank Transaction" :name="row.name" :text="row.name" />
				<CopyRowButton :row="row" />
			</div>
		</header>
		<dl class="bankbote-fact-list">
			<dt class="bankbote-description-label">
				<span>{{ __("Description") }}</span>
				<CopyButton :value="entry('description')" :label="__('Description')" />
				<button
					v-if="clamp.long"
					type="button"
					class="btn btn-link btn-xs bankbote-more"
					:class="{ 'with-match': clamp.hidden_match && !open }"
					:aria-expanded="open ? 'true' : 'false'"
					:title="open ? __('Show the first lines of the description') : clamp.hidden_match ? __('A marked fragment is in the part that is not shown') : __('Show the whole description')"
					@click="open = !open"
				>
					{{ open ? __("less") : clamp.hidden_match ? __("more (match)") : __("more") }}
				</button>
			</dt>
			<dd ref="description" class="bankbote-description" :class="{ unknown: !is_known(row.description), open }">
				<template v-if="is_known(row.description)">
					<component :is="piece.hit ? 'mark' : 'span'" v-for="(piece, index) in pieces(row.description.value)" :key="index">{{ piece.text }}</component>
				</template>
				<template v-else>{{ fact_text(row.description) }}</template>
			</dd>
			<dt>{{ __("Reference") }}<CopyButton :value="entry('reference')" :label="__('Reference')" /></dt>
			<dd class="bankbote-one-line bankbote-reference" :class="{ unknown: !is_known(row.reference) }">
				<template v-if="is_known(row.reference)">
					<component :is="piece.hit ? 'mark' : 'span'" v-for="(piece, index) in pieces(row.reference.value)" :key="index">{{ piece.text }}</component>
				</template>
				<template v-else>{{ fact_text(row.reference) }}</template>
			</dd>
			<dt>{{ __("IBAN") }}<CopyButton :value="entry('iban')" :label="__('IBAN')" /></dt>
			<dd class="bankbote-one-line bankbote-iban" :class="{ unknown: !is_known(row.iban) }">
				<mark v-if="iban_found && is_known(row.iban)">{{ row.iban.value }}</mark>
				<template v-else>{{ fact_text(row.iban) }}</template>
			</dd>
			<dt>{{ __("Bank Account") }}<CopyButton :value="entry('bank_account')" :label="__('Bank Account')" /></dt>
			<dd class="bankbote-with-link">
				<span class="bankbote-one-line">{{ row.bank_account }}</span>
				<OpenLink v-if="row.bank_account" doctype="Bank Account" :name="row.bank_account" />
			</dd>
			<template v-if="row.state === 'partly'">
				<dt>{{ __("Reconciled so far") }}</dt>
				<dd>{{ money(row.allocated, row.currency) }}</dd>
				<dt>{{ __("Not reconciled") }}</dt>
				<dd>{{ money(row.unallocated, row.currency) }}</dd>
			</template>
			<dt :title="__('Party suggested by ERPNext') + ' ' + __('(shown only, never a reason)')">
				<span class="bankbote-one-line">{{ __("Suggested party") }}</span>
			</dt>
			<dd
				class="bankbote-with-link"
				:class="{ unknown: !is_known(row.suggested_party) }"
				:title="__('Party suggested by ERPNext') + ' ' + __('(shown only, never a reason)')"
			>
				<span class="bankbote-one-line" :title="__('Party: {0}', [suggested_party])">{{ suggested_party }}</span>
				<OpenLink
					v-if="is_known(row.suggested_party) && is_known(row.suggested_party_type)"
					:doctype="row.suggested_party_type.value"
					:name="row.suggested_party.value"
				/>
				<span v-if="is_known(row.suggested_party)" class="bankbote-muted bankbote-one-line bankbote-suffix">
					{{ __("ERPNext, shown only") }}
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
					<div v-for="voucher in detail.vouchers" :key="voucher.doctype + voucher.name" class="bankbote-voucher">
						<OpenLink
							class="bankbote-voucher-name"
							:doctype="voucher.doctype"
							:name="voucher.name"
							:text="`${__(voucher.doctype)} ${voucher.name}`"
						/>
						<span class="bankbote-voucher-amount">{{ money(voucher.amount, row.currency) }}</span>
						<span v-if="voucher.created_here" class="bankbote-muted bankbote-one-line">{{ __("created here") }}</span>
						<span v-if="voucher.data && voucher.data.source === 'e_invoice'" class="bankbote-chip">
							{{ __("E-invoice") }}
						</span>
						<button
							v-if="voucher.attachments.length"
							type="button"
							class="btn btn-link btn-xs bankbote-doc-button"
							:title="__('Show the document')"
							:aria-label="__('Show the document')"
							@click="show_document(voucher)"
							v-html="FILE_ICON"
						></button>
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
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { useStore } from "../store.js";
import { clamp_state } from "../description_clamp.js";
import { found_texts, marked_pieces, names_iban } from "../evidence.js";
import { date_text, fact_text, is_known, money, party_text, signed_money } from "../format.js";
import { entries_of } from "../copying.js";
import { entry_of } from "../copy.js";
import BrandIcon from "./BrandIcon.vue";
import CopyButton from "./CopyButton.vue";
import CopyRowButton from "./CopyRowButton.vue";
import OpenLink from "./OpenLink.vue";

// `pending` says that only the row is known yet: nothing is marked from the candidates of the row before.
const props = defineProps({ detail: { type: Object, required: true }, pending: { type: Boolean, default: false } });

const row = computed(() => props.detail.row);
const FILE_ICON = frappe.utils.icon("file", "sm");

// The bank text marks what the candidate in view was found by: the one chosen or pointed at, otherwise those of
// the first rank.
const store = useStore();
const in_view = computed(() => {
	// Only what is on screen: a candidate behind "More" marks nothing until it is shown.
	const candidates = props.pending ? [] : store.visible_candidates;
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

const suggested_party = computed(() => suggested_party_text(props.detail.row));

// The description shows its first lines and offers the rest; what the control says is measured, because only
// the browser knows where a line ends (description_clamp.js). Every row starts with the description closed.
const description = ref(null);
const open = ref(false);
const clamp = ref({ long: false, hidden_match: false });

function measure() {
	const element = description.value;
	// Measured on the closed description; while it is open the answer stays what it was.
	if (!element || open.value) return;
	const box = element.getBoundingClientRect();
	clamp.value = clamp_state({
		full_height: element.scrollHeight,
		shown_height: element.clientHeight,
		mark_tops: Array.from(element.querySelectorAll("mark"), (mark) => mark.getBoundingClientRect().top - box.top),
	});
}

const watcher = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(() => measure());
onMounted(() => {
	if (description.value) watcher?.observe(description.value);
	measure();
});
onBeforeUnmount(() => watcher?.disconnect());
watch(
	() => props.detail.row.name,
	() => (open.value = false)
);
watch(
	() => [props.detail.row.name, props.detail.row.description, needles.value, open.value],
	() => nextTick(() => measure())
);

function suggested_party_text(row) {
	if (!is_known(row.suggested_party)) return fact_text(row.suggested_party);
	const type = is_known(row.suggested_party_type) ? row.suggested_party_type.value : "";
	return party_text(type, row.suggested_party.value, row.suggested_party_label?.value);
}
</script>

<style>
/* The head: the tile of the icon, the name and the amount on one line, and one line of what else identifies
the bank transaction. Nothing in it wraps, so it is as tall for one row as for the next. */
.bankbote-head {
	display: grid;
	grid-template-columns: 36px minmax(0, 1fr) max-content;
	grid-template-areas:
		"icon title amount"
		"meta meta meta";
	gap: 6px var(--margin-sm);
	align-items: center;
	color: var(--heading-color);
}

.bankbote-head-icon {
	grid-area: icon;
}

.bankbote-head-title {
	grid-area: title;
	min-width: 0;
	font-size: var(--text-lg, 1rem);
	line-height: 1.3;
}

.bankbote-head-name {
	min-width: 0;
	overflow: hidden;
	white-space: nowrap;
	text-overflow: ellipsis;
}

.bankbote-head-title .bankbote-copy {
	flex: none;
}

/* The copy control of the amount shows before it, over the end of the title, so the amount ends at the edge of
the pane like the lines below and the name keeps the room. */
.bankbote-head-amount {
	position: relative;
	grid-area: amount;
	white-space: nowrap;
}

.bankbote-head-amount .bankbote-copy {
	position: absolute;
	top: 50%;
	right: 100%;
	z-index: 1;
	transform: translateY(-50%);
	background: var(--card-bg);
	box-shadow: 0 0 0 1px var(--border-color);
	pointer-events: none;
}

.bankbote-head-amount:hover .bankbote-copy,
.bankbote-head-amount .bankbote-copy:focus-visible {
	pointer-events: auto;
}

.bankbote-big {
	font-size: var(--text-xl, 1.25rem);
	font-variant-numeric: tabular-nums;
}

/* What gives way when the pane is narrow, strictly in this order: the words beside the copy symbol, the name
of the bank transaction from its start (its link stays), the state, and last what else the row says about
itself. The direction and the date are never cut. The order comes from shrink factors far apart, so that
nothing is cut before what gives way before it has given all. */
.bankbote-head-meta {
	grid-area: meta;
	display: flex;
	gap: 6px;
	align-items: center;
	min-width: 0;
	height: 1.5rem;
	font-size: var(--text-sm);
	white-space: nowrap;
}

.bankbote-direction {
	flex: none;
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

/* The copy control of the date shows over what follows the date, so it takes no room of the line. */
.bankbote-head-date {
	position: relative;
	flex: none;
	font-variant-numeric: tabular-nums;
}

.bankbote-head-date .bankbote-copy {
	position: absolute;
	top: 50%;
	left: 100%;
	z-index: 1;
	transform: translateY(-50%);
	background: var(--card-bg);
	box-shadow: 0 0 0 1px var(--border-color);
	pointer-events: none;
}

.bankbote-head-date:hover .bankbote-copy,
.bankbote-head-date .bankbote-copy:focus-visible {
	pointer-events: auto;
}

.bankbote-head-meta > .bankbote-chip {
	flex: 0 1 auto;
	min-width: 2.5rem;
	overflow: hidden;
	text-overflow: ellipsis;
}

.bankbote-head-meta > .bankbote-chip.bankbote-head-state {
	flex-shrink: 1000;
}

.bankbote-head-meta .bankbote-open {
	display: inline-flex;
	flex: 0 10000000 auto;
	align-items: center;
	min-width: 1.75rem;
	margin-left: auto;
	font-variant-numeric: tabular-nums;
}

/* Cut at its start: the end of the name of a bank transaction is what tells it from the next. */
.bankbote-head-meta .bankbote-open-text {
	min-width: 0;
	overflow: hidden;
	direction: rtl;
	text-overflow: ellipsis;
}

.bankbote-head-meta .bankbote-open-icon {
	flex: none;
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

/* The facts: a narrow column of short labels, each value on one line, the description on two. The block is as
tall for one row as for the next of its kind. */
.bankbote-fact-list {
	display: grid;
	grid-template-columns: minmax(7rem, max-content) minmax(0, 1fr);
	gap: 2px var(--margin-md);
	margin: var(--margin-sm) 0 0;
	font-size: var(--text-sm);
}

.bankbote-facts > .bankbote-fact-list {
	grid-template-columns: 8rem minmax(0, 1fr);
	gap: 1px var(--margin-sm);
	line-height: 1.5;
}

.bankbote-fact-list dt {
	color: var(--text-muted);
	font-weight: var(--weight-regular);
}

/* A label is one line with its copy control at the end of the column. */
.bankbote-facts > .bankbote-fact-list > dt {
	display: flex;
	gap: 0 2px;
	align-items: center;
	justify-content: space-between;
	min-width: 0;
	height: 1.5em;
	overflow: hidden;
	white-space: nowrap;
}

/* The label of the description and, on the second of its two lines, the control that shows the rest. */
.bankbote-facts > .bankbote-fact-list > dt.bankbote-description-label {
	flex-wrap: wrap;
	align-content: flex-start;
	height: 3em;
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

.bankbote-one-line {
	min-width: 0;
	overflow: hidden;
	white-space: nowrap;
	text-overflow: ellipsis;
}

/* A voucher reconciled with the row is one line: its name gives way, its amount and its document stay. */
.bankbote-voucher {
	display: flex;
	gap: var(--margin-xs);
	align-items: center;
	min-width: 0;
	white-space: nowrap;
}

.bankbote-voucher > * {
	flex: none;
}

.bankbote-voucher > .bankbote-voucher-name {
	display: inline-flex;
	flex: 0 1 auto;
	min-width: 4rem;
}

.bankbote-voucher-name .bankbote-open-text {
	min-width: 0;
	overflow: hidden;
	text-overflow: ellipsis;
}

.bankbote-voucher > .bankbote-one-line {
	flex: 0 100000 auto;
}

.bankbote-voucher-amount {
	font-variant-numeric: tabular-nums;
}

/* A value with the link to its document: the text is cut, the link stays. */
.bankbote-with-link {
	display: flex;
	gap: var(--margin-xs);
	align-items: baseline;
	min-width: 0;
}

.bankbote-with-link .bankbote-open-link {
	flex: none;
}

/* What is said about the value gives way before the value. */
.bankbote-with-link .bankbote-suffix {
	flex: 0 100000 auto;
	font-size: var(--text-xs);
}

.bankbote-iban {
	/* Breaks only between the blocks of four. */
	white-space: normal;
	word-spacing: 0.1em;
	font-variant-numeric: tabular-nums;
	letter-spacing: 0.02em;
}

/* In the facts of the row the IBAN and the reference stay on their line, in figures of one width. */
.bankbote-facts .bankbote-iban,
.bankbote-facts .bankbote-reference {
	white-space: nowrap;
	font-variant-numeric: tabular-nums;
}

/* The description shows two lines, and takes the room of two lines also when it is shorter. */
.bankbote-description {
	display: -webkit-box;
	-webkit-box-orient: vertical;
	-webkit-line-clamp: 2;
	height: 3em;
	overflow: hidden;
}

.bankbote-description.open {
	display: block;
	-webkit-line-clamp: unset;
	height: auto;
	min-height: 3em;
}

.bankbote-more {
	flex: 0 0 100%;
	min-width: 0;
	padding: 0;
	overflow: hidden;
	white-space: nowrap;
	text-overflow: ellipsis;
	color: var(--text-muted);
	font-size: var(--text-xs);
	line-height: 1.5;
	text-align: left;
	text-decoration: underline dotted;
}

/* A marked fragment in the part that is not shown: the control carries the colour of the marks. */
.bankbote-more.with-match {
	flex: 0 1 auto;
	padding: 0 4px;
	border-radius: 3px;
	background: var(--alert-bg-warning);
	color: var(--alert-text-warning);
	text-decoration: none;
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
