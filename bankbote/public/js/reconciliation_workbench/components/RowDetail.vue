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
		<p v-else-if="!detail" class="bankbote-empty">
			{{ __("Loading the bank transaction…") }}
		</p>
		<!-- A file dropped anywhere on the open bank transaction is taken, not only on its button. -->
		<DropTarget v-else class="bankbote-detail-drop" @files="(files) => store.drop_files(files)">
			<RowFacts :detail="detail" :pending="pending" />

			<!-- One row for what is done with the bank transaction itself: add a document, set it aside. -->
			<div class="bankbote-toolbar">
				<div class="bankbote-documents" :class="{ waiting: store.capture && store.capture.pending }">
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
						class="btn btn-xs"
						:class="document_missing ? 'btn-primary' : 'btn-default'"
						:disabled="pending || store.capture_state === 'uploading'"
						@click="picker.click()"
					>
						<span v-html="ADD_ICON"></span>
						{{ NAMES.add_document }}
					</button>
					<span v-if="store.capture_state === 'uploading'" class="bankbote-muted" role="status">{{ __("Uploading…") }}</span>
					<template v-else-if="!pending && store.capture && store.capture.pending">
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
					<span v-else class="bankbote-muted bankbote-drop-note">{{ NAMES.drop_hint }}</span>
				</div>
				<RowActions v-if="!pending" />
			</div>

			<!-- While a document is captured, its form takes the place of the candidates and the kinds below. -->
			<template v-if="!store.capture_open">
				<div v-if="other_notes.length" class="bankbote-notes" role="note">
					<p v-for="(sentence, index) in other_notes" :key="`${sentence.code}-${index}`">{{ sentence_text(sentence) }}</p>
				</div>

				<ProposalView v-if="!pending && detail.row.state === 'proposal' && store.provider.available" />

				<h5 class="bankbote-heading bankbote-candidates-heading">
					{{ __("Candidates") }}
					<span v-if="detail.not_unique" class="bankbote-chip warning">{{ __("Not unique") }}</span>
					<span v-if="detail.candidates.length" class="bankbote-legend-anchor">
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
				</h5>
				<p v-if="pending" class="bankbote-muted bankbote-pending" role="status">
					{{ __("Loading the bank transaction…") }}
				</p>
				<div v-else-if="!detail.candidates.length" class="bankbote-nothing" role="note">
					<p v-for="sentence in why_nothing" :key="sentence.code">{{ sentence_text(sentence, detail.row.currency) }}</p>
					<p class="bankbote-muted">
						{{ __("No candidate fits this bank transaction. Choose a kind of voucher below.") }}
					</p>
				</div>
				<template v-else>
					<ol class="bankbote-candidates">
						<li
							v-for="{ candidate, index } in store.numbered_candidates"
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
							<!-- Every candidate has the same two lines: what it is, its party and its amount; why it fits and
							when it is from. Only the one in view adds its reasons as sentences. -->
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
									<OpenLink class="bankbote-candidate-name" :doctype="candidate.doctype" :name="candidate.name" :text="candidate.name" @click.stop />
									<button
										v-if="candidate.attachments.length"
										type="button"
										class="btn btn-link btn-xs bankbote-doc-button"
										:title="__('Show the document')"
										:aria-label="__('Show the document')"
										@click.prevent.stop="show_document(candidate)"
										v-html="FILE_ICON"
									></button>
									<BrandIcon class="bankbote-party-icon" :icon="candidate.icon" />
									<span class="bankbote-party" :title="__('Party: {0}', [party_of(candidate)])" aria-hidden="true">{{ party_name(candidate) }}</span>
									<span class="sr-only">{{ __("Party: {0}", [party_of(candidate)]) }}</span>
									<OpenLink
										v-if="candidate.party_type && candidate.party"
										:doctype="candidate.party_type"
										:name="candidate.party"
										@click.stop
									/>
								</span>
								<span class="number bankbote-amount">{{ money(candidate.amount, detail.row.currency) }}</span>
								<span class="bankbote-candidate-evidence">
									<span class="bankbote-marks" :title="__('Reasons: {0}', [reasons_text(candidate)])">
										<span
											v-for="mark in marks(candidate)"
											:key="mark.code"
											class="bankbote-evidence"
											:class="{ on: mark.on, weaker: mark.weaker }"
											:aria-label="mark.on ? mark.label : __('{0}: no', [mark.label])"
										><span v-if="mark.on" aria-hidden="true">{{ mark.weaker ? "~" : "✓" }}</span>{{ mark.short }}</span>
									</span>
									<span class="bankbote-date" :title="__('Dates: {0}', [dates_text(candidate)])">{{ short_dates(candidate) }}</span>
									<span
										v-if="dated_after_payment(candidate.reasons)"
										class="bankbote-chip warning bankbote-candidate-warning"
										:title="__('Dated after the payment')"
									>
										<span aria-hidden="true">⚠</span> {{ __("Dated after the payment") }}
									</span>
									<span v-if="tied(candidate)" class="bankbote-chip warning bankbote-candidate-warning" :title="__('Not unique')">
										<span aria-hidden="true">⚠</span> {{ __("Not unique") }}
									</span>
									<span class="bankbote-candidate-extra">
										<span
											v-if="days_text(candidate.closeness)"
											class="bankbote-candidate-days"
											:title="__('Days between the bank date and the date of the document')"
										>
											{{ days_text(candidate.closeness) }}
										</span>
										<span
											v-if="candidate.data && candidate.data.source === 'e_invoice'"
											class="bankbote-chip"
											:title="__('An e-invoice is attached; its data shows beside the booking.')"
										>
											{{ __("E-invoice") }}
										</span>
										<span class="bankbote-candidate-kind" :title="__(candidate.doctype)">{{ __(candidate.doctype) }}</span>
									</span>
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
						v-if="detail.more_count && !store.show_more && !store.showing_chosen"
						class="btn btn-link btn-xs"
						@click="store.show_more = true"
					>
						{{ __("More ({0})", [detail.more_count]) }}
					</button>
					<button
						v-else-if="store.showing_chosen"
						class="btn btn-link btn-xs"
						@click="store.show_more = true"
					>
						{{ __("Show all candidates ({0})", [detail.candidates.length]) }}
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
			</template>
		</DropTarget>
	</section>
</template>

<script setup>
import { computed, nextTick, ref, watch } from "vue";
import { useStore } from "../store.js";
import { KIND_KEYS } from "../keyboard.js";
import { counter_account_df } from "../store.js";
import { add_amounts, compare_amounts, date_text, money, party_text, sentence_text, subtract_amounts } from "../format.js";
import { NOTHING_FOUND_NOTES, dated_after_payment, evidence_legend, evidence_marks } from "../evidence.js";
import { candidate_dates, candidate_dates_short } from "../format.js";
import { NAMES } from "../capture_names.js";
import { detail_in_view } from "../detail_in_view.js";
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

// The detail of the selected row, or, while it loads, the row as the list has it (detail_in_view.js).
const in_view = computed(() => detail_in_view(store.detail, store.detail_state, store.selected, store.rows));
const detail = computed(() => in_view.value.detail);
const pending = computed(() => in_view.value.pending);
const can_post = computed(() => store.allows.includes("post"));

function is_chosen(candidate) {
	return store.is_chosen(candidate);
}

function party_of(candidate) {
	return party_text("", candidate.party, candidate.party_label);
}

// The name of the party alone; its number is in the tooltip and behind its link.
function party_name(candidate) {
	return candidate.party_name || candidate.party || "";
}

// "Not unique" is said once in the heading for the candidates of the first rank; a card says it only for a tie
// further down.
function tied(candidate) {
	return !candidate.unique && !(store.detail.not_unique && candidate.rank === 1);
}

const chosen_sum = computed(() => add_amounts(store.invoices.map((invoice) => invoice.amount)));
const difference = computed(() => subtract_amounts(chosen_sum.value, store.detail.row.unallocated));

// The strongest candidates are those of the first rank that the server does not call weak.
function is_strongest(candidate) {
	return candidate.rank === 1 && !candidate.weak;
}

// Why nothing was found stands where the candidates would be; the other notes stay above.
function notes_of(detail) {
	return detail ? detail.notes : [];
}
const notes = computed(() => notes_of(in_view.value.detail));
const why_nothing = computed(() => notes.value.filter((sentence) => NOTHING_FOUND_NOTES.includes(sentence.code)));
const other_notes = computed(() => notes.value.filter((sentence) => !NOTHING_FOUND_NOTES.includes(sentence.code)));
// Money out whose text names a document no open invoice carries: capturing that document is the first thing to do.
const document_missing = computed(
	() =>
		in_view.value.detail?.row.direction === "out" &&
		notes.value.some((sentence) => sentence.code === "named_number_not_open")
);

function dates_text(candidate) {
	return candidate_dates(candidate);
}

function short_dates(candidate) {
	return candidate_dates_short(candidate);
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

/* Adding a document and setting the bank transaction aside share one row. A button is never cut: the hint
beside the first one shows whole or not at all, and gives way to the actions. Only a document that waits, or
the sentence about a duplicate, adds a row. */
.bankbote-toolbar {
	display: flex;
	flex-wrap: wrap;
	gap: var(--margin-xs) var(--margin-sm);
	align-items: center;
	min-height: 1.75rem;
	margin-top: var(--margin-sm);
	font-size: var(--text-sm);
}

.bankbote-toolbar .btn {
	flex: none;
	white-space: nowrap;
}

.bankbote-documents {
	display: flex;
	flex: 1 1 0;
	flex-wrap: wrap;
	gap: 0 var(--margin-sm);
	align-content: flex-start;
	align-items: center;
	min-width: min-content;
	height: 1.75rem;
	overflow: hidden;
}

.bankbote-documents.waiting {
	flex-basis: auto;
	gap: var(--margin-xs) var(--margin-sm);
	height: auto;
	overflow: visible;
}

.bankbote-documents > * {
	flex: none;
}

.bankbote-documents > .bankbote-drop-note {
	line-height: 1.75rem;
	white-space: nowrap;
}

.bankbote-toolbar .bankbote-actions {
	margin-top: 0;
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

/* Every candidate is the same two lines: the document, the party and the amount; the evidence, the dates and
what else the candidate says about itself. Nothing in a line wraps, so no candidate is taller than the next. */
.bankbote-candidate-line {
	display: grid;
	grid-template-columns: 2.25rem minmax(0, 1fr) max-content;
	grid-template-areas:
		"pick main amount"
		"pick evidence evidence";
	gap: 2px 8px;
	align-items: center;
}

.bankbote-candidate-line .bankbote-pick {
	grid-area: pick;
	align-self: start;
	height: 1.5em;
}

.bankbote-candidate-line > .bankbote-amount {
	grid-area: amount;
}

.bankbote-candidate-main {
	grid-area: main;
	display: flex;
	gap: 0 var(--margin-xs);
	min-width: 0;
	align-items: center;
	white-space: nowrap;
}

.bankbote-candidate-main > * {
	flex: none;
}

/* The party gives way first, down to a few letters beside its icon; then the start of the document's name. */
.bankbote-candidate-main .bankbote-candidate-name {
	display: inline-flex;
	flex: 0 1 auto;
	min-width: 5.5rem;
}

.bankbote-candidate-name .bankbote-open-text {
	min-width: 0;
	overflow: hidden;
	direction: rtl;
	text-overflow: ellipsis;
}

.bankbote-candidate-name .bankbote-open-icon {
	flex: none;
}

.bankbote-candidate-main .bankbote-party {
	flex: 0 100000 auto;
	min-width: 2.5rem;
	font-weight: var(--weight-medium);
}

.bankbote-candidate-evidence {
	grid-area: evidence;
	display: flex;
	gap: 0 var(--margin-sm);
	align-items: center;
	min-width: 0;
	height: 1.25rem;
	overflow: hidden;
	color: var(--text-muted);
	font-size: var(--text-xs);
	font-variant-numeric: tabular-nums;
	white-space: nowrap;
}

/* The evidence and the dates are never cut. */
.bankbote-candidate-evidence > * {
	flex: none;
}

/* After them a warning, which is cut down to its sign before it adds a line; then the days between the
candidate and the bank date, the e-invoice and the kind of document, each whole or not at all: what has no room
wraps onto a line that is not shown. */
.bankbote-candidate-evidence > .bankbote-candidate-warning {
	flex: 0 1 auto;
	min-width: 1.6rem;
	padding: 0 5px;
	overflow: hidden;
	font-size: 11px;
	line-height: 1.45;
	text-overflow: ellipsis;
}

.bankbote-candidate-evidence > .bankbote-candidate-extra {
	display: flex;
	flex: 1 1 0;
	flex-wrap: wrap;
	gap: 0 var(--margin-sm);
	align-content: flex-start;
	align-items: center;
	min-width: 0;
	height: 1.25rem;
	overflow: hidden;
	line-height: 1.25rem;
}

/* An empty first item, so that even the first one wraps when it has no room. */
.bankbote-candidate-extra::before {
	content: "";
	flex: none;
	width: 0;
	height: 1.25rem;
	margin-right: calc(-1 * var(--margin-sm));
}

.bankbote-candidate-extra > * {
	flex: none;
}

.bankbote-candidate-extra > .bankbote-chip {
	padding: 0 5px;
	font-size: 11px;
	line-height: 1.45;
}

.bankbote-candidate-kind {
	color: var(--text-muted);
}

.bankbote-candidate-days {
	color: var(--text-muted);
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
	flex: none;
	margin: 0;
}

.bankbote-pick .bankbote-key {
	line-height: 1.4;
}

.bankbote-marks {
	display: flex;
	gap: 2px;
}

/* Lit and unlit differ in tick, weight and border, not in colour alone. */
.bankbote-evidence {
	display: inline-flex;
	gap: 1px;
	justify-content: center;
	min-width: 1.5rem;
	padding: 0 2px;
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

/* The legend of the evidence opens from the heading of the candidates, over them. */
.bankbote-candidates-heading {
	position: relative;
}

.bankbote-legend-anchor {
	margin-left: auto;
	font-weight: var(--weight-regular);
}

.bankbote-legend-button {
	padding: 0;
	font-size: var(--text-xs);
	color: var(--text-muted);
}

.bankbote-legend {
	position: absolute;
	/* Across the candidate list, so it stays inside the pane at every width. */
	top: 100%;
	left: 0;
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
	color: var(--text-muted);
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

.bankbote-pending {
	margin: 0;
	font-size: var(--text-sm);
}

.bankbote-reasons {
	margin: 0 0 4px 3.25rem;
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
