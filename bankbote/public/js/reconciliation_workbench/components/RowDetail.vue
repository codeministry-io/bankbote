<template>
	<section
		ref="pane"
		class="bankbote-pane bankbote-detail"
		:class="{ focused: store.focus === 'detail' }"
		:aria-label="__('Bank transaction and candidates')"
		tabindex="-1"
	>
		<p v-if="!store.selected" class="bankbote-empty">
			{{ __("Choose a bank transaction in the list to see its candidates and the reasons for each.") }}
		</p>
		<div v-else-if="store.detail_state === 'failed'" class="bankbote-empty" role="alert">
			<p>{{ __("The bank transaction could not be loaded.") }}</p>
			<button class="btn btn-default btn-xs" @click="store.reopen()">{{ __("Try again") }}</button>
		</div>
		<p v-else-if="!detail || store.detail_state === 'loading'" class="bankbote-empty">
			{{ __("Loading the bank transaction…") }}
		</p>
		<DropTarget v-else class="bankbote-detail-drop" @files="(files) => store.drop_files(files)">
			<RowFacts :detail="detail" />

			<div class="bankbote-documents">
				<input
					ref="picker"
					type="file"
					multiple
					class="sr-only"
					tabindex="-1"
					:aria-label="__('Choose files')"
					@change="picked"
				/>
				<button
					type="button"
					class="btn btn-default btn-xs"
					:disabled="store.capture_state === 'uploading'"
					@click="picker.click()"
				>
					<span v-html="ADD_ICON"></span>
					{{ NAMES.add_document }}
				</button>
				<span class="bankbote-muted">{{ NAMES.drop_hint }}</span>
				<span v-if="store.capture_state === 'uploading'" class="bankbote-muted" role="status">{{ __("Uploading…") }}</span>
				<template v-if="store.capture && store.capture.pending">
					<span class="bankbote-chip warning">{{ sentence_text(store.capture.pending) }}</span>
					<button
						v-if="!store.capture_open"
						type="button"
						class="btn btn-link btn-xs"
						@click="store.open_capture()"
					>
						{{ capture_label }}
					</button>
				</template>
			</div>

			<div v-if="other_notes.length" class="bankbote-notes" role="note">
				<p v-for="sentence in other_notes" :key="sentence.code">{{ sentence_text(sentence) }}</p>
			</div>

			<RowActions />

			<ProposalView v-if="detail.row.state === 'proposal' && store.provider.available" />

			<h5 class="bankbote-heading">
				{{ __("Candidates") }}
				<span v-if="detail.not_unique" class="bankbote-chip warning">{{ __("Not unique") }}</span>
			</h5>
			<div v-if="!detail.candidates.length" class="bankbote-nothing" role="note">
				<p v-for="sentence in why_nothing" :key="sentence.code">{{ sentence_text(sentence, detail.row.currency) }}</p>
				<p class="bankbote-muted">
					{{ __("No candidate fits this bank transaction. Choose a kind of voucher below.") }}
				</p>
			</div>
			<template v-else>
				<div class="bankbote-candidate-legend">
					<span></span>
					<span class="bankbote-legend-head">
						<span>{{ __("Document and party") }}</span>
						<span class="bankbote-legend-anchor">
							<button
								type="button"
								class="btn btn-link btn-xs bankbote-legend-button"
								:aria-expanded="legend_open ? 'true' : 'false'"
								:title="__('What the marks mean')"
								@click="legend_open = !legend_open"
							>
								{{ __("Evidence") }} ⓘ
							</button>
							<span v-if="legend_open" class="bankbote-legend" role="note">
								<span v-for="mark in legend" :key="mark.code" class="bankbote-legend-line">
									<span class="bankbote-evidence on">✓ {{ mark.short }}</span>
									{{ mark.label }}
								</span>
								<span class="bankbote-legend-line">
									<span class="bankbote-evidence on weaker">~ {{ legend[4].short }}</span>
									{{ __("A tilde and a dashed border: weaker evidence, such as a name that matches but for an initial.") }}
								</span>
								<span class="bankbote-legend-line">
									<span class="bankbote-evidence">{{ legend[0].short }}</span>
									{{ __("Pale and without a tick: this evidence is missing.") }}
								</span>
							</span>
						</span>
					</span>
					<span class="number">{{ __("Amount") }}</span>
				</div>
				<ol class="bankbote-candidates">
					<li
						v-for="(candidate, index) in store.visible_candidates"
						:key="candidate.doctype + candidate.name"
						class="bankbote-candidate"
						:class="{
							chosen: is_chosen(candidate),
							strongest: is_strongest(candidate),
							weak: candidate.weak,
							pointed: store.focused_candidate === candidate.name,
						}"
						@mouseenter="store.point_at(candidate)"
					>
						<label class="bankbote-candidate-line">
							<span class="bankbote-pick">
								<input
									:type="candidate.kind === 'invoice' ? 'checkbox' : 'radio'"
									name="bankbote-candidate"
									tabindex="-1"
									:checked="is_chosen(candidate)"
									:disabled="!can_post"
									@change="store.choose_candidate(candidate)"
								/>
								<kbd v-if="index < 9" class="bankbote-key">{{ index + 1 }}</kbd>
							</span>
							<span class="bankbote-candidate-main">
								<OpenLink :doctype="candidate.doctype" :name="candidate.name" :text="candidate.name" @click.stop />
								<BrandIcon class="bankbote-party-icon" :icon="candidate.icon" />
								<span class="bankbote-party" :title="__('Party: {0}', [party_of(candidate)])">{{ party_of(candidate) }}</span>
								<OpenLink
									v-if="candidate.party_type && candidate.party"
									:doctype="candidate.party_type"
									:name="candidate.party"
									@click.stop
								/>
							</span>
							<span class="number bankbote-amount">{{ money(candidate.amount, detail.row.currency) }}</span>
							<span class="bankbote-candidate-meta">
								<span class="bankbote-marks" :title="__('Reasons: {0}', [reasons_text(candidate)])">
									<span
										v-for="mark in marks(candidate)"
										:key="mark.code"
										class="bankbote-evidence"
										:class="{ on: mark.on, weaker: mark.weaker }"
										:aria-label="mark.on ? mark.label : __('{0}: no', [mark.label])"
									><span v-if="mark.on" aria-hidden="true">{{ mark.weaker ? "~" : "✓" }}</span>{{ mark.short }}</span>
								</span>
								<span>{{ __(candidate.doctype) }}</span>
								<span class="bankbote-date">{{ dates_text(candidate) }}</span>
								<span v-if="dated_after_payment(candidate.reasons)" class="bankbote-chip warning">
									{{ __("Dated after the payment") }}
								</span>
								<span v-if="days_text(candidate.closeness)" :title="__('Days between the bank date and the date of the document')">
									{{ days_text(candidate.closeness) }}
								</span>
								<span v-if="!candidate.unique" class="bankbote-chip warning">{{ __("Not unique") }}</span>
								<span
									v-if="candidate.data && candidate.data.source === 'e_invoice'"
									class="bankbote-chip"
									:title="__('An e-invoice is attached; its data shows beside the booking.')"
								>
									{{ __("E-invoice") }}
								</span>
								<button
									v-if="candidate.attachments.length"
									type="button"
									class="btn btn-link btn-xs bankbote-doc-button"
									:title="__('Show the document')"
									:aria-label="__('Show the document')"
									@click.prevent.stop="show_document(candidate)"
									v-html="FILE_ICON"
								></button>
							</span>
						</label>
						<ul v-if="is_chosen(candidate) || store.focused_candidate === candidate.name" class="bankbote-reasons">
							<li v-for="sentence in candidate.reasons" :key="sentence.code">
								{{ sentence_text(sentence, detail.row.currency) }}
							</li>
						</ul>
					</li>
				</ol>
				<button
					v-if="detail.more_count && !store.show_more"
					class="btn btn-link btn-xs"
					@click="store.show_more = true"
				>
					{{ __("More ({0})", [detail.more_count]) }}
				</button>
			</template>
			<div v-if="store.invoices.length" class="bankbote-meeting" :class="sum_state">
				<div>
					<span class="bankbote-muted">{{ __("Bank transaction") }}</span>
					<strong class="number">{{ money(detail.row.unallocated, detail.row.currency) }}</strong>
				</div>
				<div>
					<span class="bankbote-muted">{{ __("Chosen invoices") }}</span>
					<strong class="number">{{ money(chosen_sum, detail.row.currency) }}</strong>
				</div>
				<div>
					<span class="bankbote-muted">{{ __("Difference") }}</span>
					<strong class="number">{{ sum_state === "equal" ? "0" : money(difference, detail.row.currency) }}</strong>
				</div>
				<p>{{ sum_text }}</p>
			</div>

			<template v-if="detail.kinds.length">
				<h5 class="bankbote-heading">{{ __("Without a candidate") }}</h5>
				<div class="bankbote-kinds">
					<div v-for="kind in detail.kinds" :key="kind.code" class="bankbote-kind">
						<button
							class="btn btn-xs"
							:class="store.choice?.key === kind.code ? 'btn-primary' : 'btn-default'"
							:disabled="!kind.available"
							:aria-describedby="kind.reason ? `bankbote-kind-${kind.code}` : null"
							@click="choose(kind)"
						>
							<kbd class="bankbote-key">{{ KIND_KEYS[kind.code] }}</kbd>
							{{ __(kind.label) }}
						</button>
						<span v-if="kind.suggested" class="bankbote-chip">{{ __("Suggested") }}</span>
						<span v-if="kind.reason" :id="`bankbote-kind-${kind.code}`" class="bankbote-muted">
							{{ sentence_text(kind.reason) }}
						</span>
					</div>
				</div>
				<div v-if="store.choice?.key === 'counter_account'" class="bankbote-counter">
					<DeskControl
						ref="account_control"
						:df="counter_df"
						:model-value="store.choice.choice.account || ''"
						@update:model-value="(account) => account && preview_account(account)"
					/>
					<DeskControl
						:df="{ fieldtype: 'Data', label: __('Remark (optional)'), fieldname: 'remark' }"
						:model-value="remark"
						@update:model-value="(value) => (remark = value)"
						@enter="() => store.choice.choice.account && preview_account(store.choice.choice.account)"
					/>
				</div>
			</template>
		</DropTarget>
	</section>
</template>

<script setup>
import { computed, nextTick, ref, watch } from "vue";
import { useStore } from "../store.js";
import { KIND_KEYS } from "../keyboard.js";
import { counter_account_df } from "../store.js";
import { add_amounts, compare_amounts, date_text, money, sentence_text, subtract_amounts } from "../format.js";
import { NOTHING_FOUND_NOTES, dated_after_payment, evidence_legend, evidence_marks } from "../evidence.js";
import { candidate_dates } from "../format.js";
import { NAMES } from "../capture_names.js";
import BrandIcon from "./BrandIcon.vue";
import DeskControl from "./DeskControl.vue";
import DropTarget from "./DropTarget.vue";
import OpenLink from "./OpenLink.vue";
import ProposalView from "./ProposalView.vue";
import RowActions from "./RowActions.vue";
import RowFacts from "./RowFacts.vue";

const store = useStore();
const pane = ref(null);
const account_control = ref(null);
const remark = ref("");

const detail = computed(() => store.detail);
const can_post = computed(() => store.allows.includes("post"));

function is_chosen(candidate) {
	if (candidate.kind === "invoice") return store.invoices.some((invoice) => invoice.name === candidate.name);
	return store.choice?.key === candidate.name;
}

function party_of(candidate) {
	if (!candidate.party) return "";
	return candidate.party_name ? `${candidate.party_name} (${candidate.party})` : candidate.party;
}

const chosen_sum = computed(() => add_amounts(store.invoices.map((invoice) => invoice.amount)));
const difference = computed(() => subtract_amounts(chosen_sum.value, store.detail.row.unallocated));

// The strongest candidates are those of the first rank that the server does not call weak.
function is_strongest(candidate) {
	return candidate.rank === 1 && !candidate.weak;
}

// Why nothing was found stands where the candidates would be; the other notes stay above.
const why_nothing = computed(() => store.detail.notes.filter((sentence) => NOTHING_FOUND_NOTES.includes(sentence.code)));
const other_notes = computed(() => store.detail.notes.filter((sentence) => !NOTHING_FOUND_NOTES.includes(sentence.code)));

function dates_text(candidate) {
	return candidate_dates(candidate);
}

const legend_open = ref(false);
const legend = computed(() => evidence_legend());

function marks(candidate) {
	return evidence_marks(candidate.reasons);
}

function reasons_text(candidate) {
	return candidate.reasons.map((sentence) => sentence_text(sentence, store.detail.row.currency)).join("\n");
}

function days_text(days) {
	if (days === null || days === undefined) return "";
	return __("{0} d", [days]);
}

const FILE_ICON = frappe.utils.icon("file", "sm");
const ADD_ICON = frappe.utils.icon("file-plus", "sm");

const picker = ref(null);
// The button is the way to a file for the keyboard and for touch, where there is nothing to drag.
function picked(event) {
	const files = Array.from(event.target.files || []);
	event.target.value = "";
	store.drop_files(files);
}

const capture_label = computed(() =>
	store.capture.mode === "invoice" ? NAMES.capture_title : store.capture.mode === "voucher" ? NAMES.attach_voucher : NAMES.attach_invoice
);

function show_document(candidate) {
	store.point_at(candidate);
	store.document_focus = true;
}
const sum_state = computed(() => {
	const order = compare_amounts(chosen_sum.value, store.detail.row.unallocated);
	return order === 0 ? "equal" : order < 0 ? "below" : "above";
});
const sum_text = computed(
	() =>
		({
			equal: __("The chosen invoices add up to the amount."),
			below: __("Less than the amount; the preview shows what stays with the party."),
			above: __("More than the amount; the preview shows what each invoice receives."),
		})[sum_state.value]
);

const counter_df = computed(() => counter_account_df(store.company, { fieldname: "counter_account" }));

function choose(kind) {
	if (kind.code === "draft") return store.open_draft();
	store.choose_kind(kind.code);
	if (kind.code === "counter_account") nextTick(() => account_control.value?.focus());
}

function preview_account(name) {
	const choice = remark.value ? { account: name, remark: remark.value } : { account: name };
	store.choose_kind("counter_account", choice);
}

watch(
	() => store.selected,
	() => (remark.value = "")
);

watch(
	() => [store.focus, store.focus_request],
	([focus]) => {
		if (focus !== "detail") return;
		nextTick(() => {
			// A field the person is typing in, such as the counter account, keeps its focus.
			if ($(document.activeElement).is("input:not([type=checkbox]):not([type=radio]), textarea")) return;
			pane.value?.focus({ preventScroll: true });
		});
	}
);

defineExpose({ focus_account: () => account_control.value?.focus() });
</script>

<style>
.bankbote-detail {
	outline: none;
}

.bankbote-detail.focused {
	border-color: var(--primary-color);
}

.bankbote-documents {
	display: flex;
	flex-wrap: wrap;
	gap: var(--margin-xs) var(--margin-sm);
	align-items: center;
	margin-top: var(--margin-sm);
	padding: var(--padding-xs) var(--padding-sm);
	border: 1px dashed var(--border-color);
	border-radius: var(--border-radius-sm);
	font-size: var(--text-sm);
}

.bankbote-heading {
	display: flex;
	gap: var(--margin-sm);
	align-items: center;
	margin: var(--margin-md) 0 var(--margin-xs);
	font-size: var(--text-sm);
	font-weight: var(--weight-semibold);
	color: var(--heading-color);
}

.bankbote-chip {
	display: inline-block;
	padding: 0 6px;
	border-radius: var(--border-radius-full);
	background: var(--subtle-fg);
	color: var(--text-color);
	font-size: var(--text-xs);
	font-weight: var(--weight-regular);
	white-space: nowrap;
}

.bankbote-chip.warning {
	background: var(--alert-bg-warning);
	color: var(--alert-text-warning);
}

.bankbote-chip.danger {
	background: var(--alert-bg-danger);
	color: var(--alert-text-danger);
}

.bankbote-muted {
	color: var(--text-muted);
}

.bankbote-notes {
	margin-top: var(--margin-sm);
	padding: var(--padding-xs) var(--padding-sm);
	border-radius: var(--border-radius-sm);
	background: var(--alert-bg-info);
	color: var(--alert-text-info);
	font-size: var(--text-sm);
}

.bankbote-notes p {
	margin: 0;
}

.bankbote-candidates {
	margin: 0;
	padding: 0;
	list-style: none;
}

/* One line per candidate with the same columns as the legend, so the eye runs down a column. */
.bankbote-candidate-legend,
.bankbote-candidate-line {
	display: grid;
	grid-template-columns: 2.75rem minmax(0, 1fr) max-content;
	gap: 0 var(--margin-sm);
	align-items: baseline;
}

.bankbote-candidate-line .bankbote-pick {
	grid-row: span 2;
	align-self: center;
}

.bankbote-legend-head {
	display: flex;
	gap: var(--margin-md);
}

.bankbote-candidate-main a {
	white-space: nowrap;
}

.bankbote-candidate-main {
	display: flex;
	flex-wrap: wrap;
	gap: 0 var(--margin-sm);
	min-width: 0;
	align-items: baseline;
}

.bankbote-candidate-main .bankbote-party-icon {
	align-self: center;
}

/* The party wraps instead of being cut: its name is one of the first things looked for. */
.bankbote-candidate-main .bankbote-party {
	overflow: visible;
	white-space: normal;
	overflow-wrap: anywhere;
	font-weight: var(--weight-medium);
}

.bankbote-candidate-meta {
	grid-column: 2 / span 2;
	display: flex;
	flex-wrap: wrap;
	gap: 0 var(--margin-sm);
	align-items: center;
	color: var(--text-muted);
	font-size: var(--text-xs);
	font-variant-numeric: tabular-nums;
}

.bankbote-candidate-legend {
	padding: 0 var(--padding-sm) 2px;
	color: var(--text-muted);
	font-size: var(--text-xs);
}

.bankbote-candidate {
	border-left: 3px solid transparent;
	border-radius: var(--border-radius-sm);
}

.bankbote-candidate + .bankbote-candidate {
	margin-top: 2px;
}

.bankbote-candidate-line {
	margin: 0;
	padding: 5px var(--padding-sm);
	font-size: var(--text-sm);
	font-weight: var(--weight-regular);
	cursor: pointer;
}

.bankbote-candidate.strongest {
	border-left-color: var(--primary-color);
	background: var(--subtle-accent);
}

.bankbote-candidate.strongest .bankbote-amount {
	font-weight: var(--weight-semibold);
}

.bankbote-candidate.weak {
	opacity: 0.72;
}

.bankbote-candidate.pointed {
	background: var(--fg-hover-color);
}

.bankbote-candidate.chosen {
	border-left-color: var(--primary-color);
	background: var(--subtle-fg);
	box-shadow: inset 0 0 0 1px var(--primary-color);
}

.bankbote-pick {
	display: flex;
	gap: 4px;
	align-items: center;
}

.bankbote-pick input {
	margin: 0;
}

.bankbote-marks {
	display: flex;
	gap: 3px;
}

/* Lit and unlit differ in tick, weight and border, not in colour alone. */
.bankbote-evidence {
	display: inline-flex;
	gap: 1px;
	justify-content: center;
	min-width: 1.75rem;
	padding: 0 3px;
	border: 1px dashed var(--border-color);
	border-radius: var(--border-radius-tiny, 3px);
	color: var(--text-muted);
	opacity: 0.7;
	font-size: 0.68rem;
	font-weight: var(--weight-regular);
	line-height: 1.45;
	white-space: nowrap;
}

.bankbote-evidence.on {
	border: 1px solid var(--alert-text-success);
	background: var(--alert-bg-success);
	color: var(--alert-text-success);
	opacity: 1;
	font-weight: var(--weight-bold);
}

/* Weaker evidence keeps the colour of a lit mark but loses its weight and solid border, as weak candidates do. */
.bankbote-evidence.on.weaker {
	border-style: dashed;
	opacity: 0.72;
	font-weight: var(--weight-regular);
}

.bankbote-candidate-legend {
	position: relative;
}

.bankbote-legend-button {
	padding: 0;
	font-size: inherit;
	color: inherit;
}

.bankbote-legend {
	position: absolute;
	/* Across the candidate list, so it stays inside the pane at every width. */
	top: 100%;
	left: 2.75rem;
	right: 0;
	z-index: 5;
	display: flex;
	flex-direction: column;
	gap: 4px;
	padding: var(--padding-sm);
	border: 1px solid var(--border-color);
	border-radius: var(--border-radius);
	background: var(--fg-color);
	box-shadow: var(--shadow-base);
	color: var(--text-color);
	font-size: var(--text-xs);
}

.bankbote-legend-line {
	display: flex;
	gap: var(--margin-xs);
	align-items: center;
}

.bankbote-doc-button {
	padding: 0 2px;
	line-height: 1;
}

.bankbote-party {
	overflow: hidden;
	white-space: nowrap;
	text-overflow: ellipsis;
}

.bankbote-detail .number {
	text-align: right;
	white-space: nowrap;
	font-variant-numeric: tabular-nums;
}

.bankbote-nothing {
	padding: var(--padding-xs) var(--padding-sm);
	border-left: 3px solid var(--alert-text-warning);
	border-radius: var(--border-radius-sm);
	background: var(--alert-bg-warning);
	color: var(--alert-text-warning);
	font-size: var(--text-sm);
}

.bankbote-nothing p {
	margin: 0 0 var(--margin-xs);
}

.bankbote-meeting {
	display: flex;
	flex-wrap: wrap;
	gap: var(--margin-xs) var(--margin-lg);
	align-items: baseline;
	margin-top: var(--margin-sm);
	padding: var(--padding-xs) var(--padding-sm);
	border-radius: var(--border-radius-sm);
	background: var(--alert-bg-warning);
	color: var(--alert-text-warning);
	font-size: var(--text-sm);
}

.bankbote-meeting.equal {
	background: var(--alert-bg-success);
	color: var(--alert-text-success);
}

.bankbote-meeting div {
	display: flex;
	flex-direction: column;
}

.bankbote-meeting .bankbote-muted {
	color: inherit;
	opacity: 0.8;
	font-size: var(--text-xs);
}

.bankbote-meeting p {
	flex-basis: 100%;
	margin: 0;
}

.bankbote-key {
	padding: 0 4px;
	border: 1px solid var(--border-color);
	border-radius: var(--border-radius-tiny, 3px);
	background: var(--fg-color);
	color: var(--text-muted);
	font-size: var(--text-xs);
	font-family: inherit;
	box-shadow: none;
}

.bankbote-rank {
	font-weight: var(--weight-medium);
}

.bankbote-reasons {
	margin: 0 0 4px 3.5rem;
	padding: 0;
	list-style: none;
	color: var(--text-muted);
	font-size: var(--text-sm);
}

.bankbote-kinds {
	display: flex;
	flex-direction: column;
	gap: var(--margin-xs);
}

.bankbote-kind {
	display: flex;
	flex-wrap: wrap;
	gap: var(--margin-sm);
	align-items: center;
	font-size: var(--text-sm);
}

.bankbote-counter {
	display: grid;
	grid-template-columns: repeat(auto-fit, minmax(12rem, 1fr));
	gap: var(--margin-sm);
	margin-top: var(--margin-sm);
}
</style>
