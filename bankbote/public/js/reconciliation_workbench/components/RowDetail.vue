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
		<template v-else>
			<RowFacts :detail="detail" />

			<div v-if="detail.notes.length" class="bankbote-notes" role="note">
				<p v-for="sentence in detail.notes" :key="sentence.code">{{ sentence_text(sentence) }}</p>
			</div>

			<RowActions />

			<ProposalView v-if="detail.row.state === 'proposal' && store.provider.available" />

			<h5 class="bankbote-heading">
				{{ __("Candidates") }}
				<span v-if="detail.not_unique" class="bankbote-chip warning">{{ __("Not unique") }}</span>
			</h5>
			<p v-if="!detail.candidates.length" class="bankbote-note">
				{{ __("No candidate fits this bank transaction. Choose a kind of voucher below.") }}
			</p>
			<ol v-else class="bankbote-candidates">
				<li
					v-for="(candidate, index) in detail.candidates"
					:key="candidate.doctype + candidate.name"
					class="bankbote-candidate"
					:class="{ chosen: is_chosen(candidate) }"
				>
					<label class="bankbote-candidate-head">
						<input
							:type="candidate.kind === 'invoice' ? 'checkbox' : 'radio'"
							name="bankbote-candidate"
							tabindex="-1"
							:checked="is_chosen(candidate)"
							:disabled="!can_post"
							@change="store.choose_candidate(candidate)"
						/>
						<kbd v-if="index < 9" class="bankbote-key">{{ index + 1 }}</kbd>
						<span class="bankbote-rank">{{ __("Rank {0}", [candidate.rank]) }}</span>
						<span v-if="!candidate.unique" class="bankbote-chip warning">{{ __("Not unique") }}</span>
						<a :href="link(candidate)" target="_blank" rel="noopener" @click.stop>{{ candidate.name }}</a>
						<span class="bankbote-muted">{{ __(candidate.doctype) }}</span>
						<span class="bankbote-party">{{ party_of(candidate) }}</span>
						<span class="bankbote-muted">{{ date_text(candidate.date) }}</span>
						<span class="bankbote-amount">
							<span v-if="candidate.kind === 'invoice'" class="bankbote-muted">{{ __("Outstanding amount") }}</span>
							{{ money(candidate.amount, detail.row.currency) }}
						</span>
					</label>
					<ul class="bankbote-reasons">
						<li v-for="sentence in candidate.reasons" :key="sentence.code">✓ {{ sentence_text(sentence, detail.row.currency) }}</li>
					</ul>
				</li>
			</ol>
			<p v-if="store.invoices.length" class="bankbote-sum" :class="sum_state">
				{{ __("Sum of the chosen invoices") }}
				<strong>{{ money(chosen_sum, detail.row.currency) }}</strong>
				·
				{{ __("Amount of the bank transaction") }}
				<strong>{{ money(detail.row.unallocated, detail.row.currency) }}</strong>
				· <span>{{ sum_text }}</span>
			</p>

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
						:df="{
							fieldtype: 'Link',
							options: 'Account',
							label: __('Counter account'),
							fieldname: 'counter_account',
							get_query: account_query,
						}"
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
	</section>
</template>

<script setup>
import { computed, nextTick, ref, watch } from "vue";
import { useStore } from "../store.js";
import { KIND_KEYS } from "../keyboard.js";
import { COUNTER_ACCOUNT_EXCLUDED } from "../store.js";
import { add_amounts, compare_amounts, date_text, money, sentence_text } from "../format.js";
import DeskControl from "./DeskControl.vue";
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

function link(candidate) {
	return frappe.utils.get_form_link(candidate.doctype, candidate.name);
}

function party_of(candidate) {
	if (!candidate.party) return "";
	return candidate.party_name ? `${candidate.party_name} (${candidate.party})` : candidate.party;
}

const chosen_sum = computed(() => add_amounts(store.invoices.map((invoice) => invoice.amount)));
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

// Only accounts the server takes as a counter account: of the company, taking entries, and no tax, party,
// bank, cash or stock account. The server checks the chosen account again.
function account_query() {
	return {
		filters: {
			company: store.company,
			is_group: 0,
			disabled: 0,
			account_type: ["not in", COUNTER_ACCOUNT_EXCLUDED],
		},
	};
}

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
	() => store.focus,
	(focus) => {
		if (focus === "detail") nextTick(() => pane.value?.focus({ preventScroll: true }));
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

.bankbote-candidate {
	padding: var(--padding-xs) var(--padding-sm);
	border: 1px solid transparent;
	border-radius: var(--border-radius-sm);
}

.bankbote-candidate + .bankbote-candidate {
	border-top-color: var(--border-color);
}

.bankbote-candidate.chosen {
	border-color: var(--primary-color);
	background: var(--subtle-accent);
}

.bankbote-candidate-head {
	display: flex;
	flex-wrap: wrap;
	gap: 2px var(--margin-sm);
	align-items: baseline;
	margin: 0;
	font-size: var(--text-sm);
	font-weight: var(--weight-regular);
	cursor: pointer;
}

.bankbote-candidate-head .bankbote-amount {
	margin-left: auto;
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
	margin: 2px 0 0 1.75rem;
	padding: 0;
	list-style: none;
	color: var(--text-muted);
	font-size: var(--text-sm);
}

.bankbote-sum {
	margin: var(--margin-sm) 0 0;
	font-size: var(--text-sm);
}

.bankbote-sum.equal span {
	color: var(--alert-text-success);
}

.bankbote-sum.above span,
.bankbote-sum.below span {
	color: var(--alert-text-warning);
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
