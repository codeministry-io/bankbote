<template>
	<section class="bankbote-pane bankbote-preview" :aria-label="__('Preview')">
		<div v-if="store.last_posted" class="bankbote-posted">
			<span>{{ __("Posted last") }}</span>
			<OpenLink
				:doctype="store.last_posted.voucher.doctype"
				:name="store.last_posted.voucher.name"
				:text="store.last_posted.voucher.name"
			/>
			<button class="btn btn-default btn-xs" @click="store.undo_last_posted()">{{ __("Undo") }}</button>
		</div>

		<div v-if="store.refusal" class="bankbote-refusal" role="alert">
			<p>{{ store.refusal.message }}</p>
			<button class="btn btn-default btn-xs" @click="store.reload_selected()">{{ __("Reload the bank transaction") }}</button>
		</div>

		<ActionForm v-if="store.form" />

		<h4>{{ __("Preview") }}</h4>
		<p v-if="store.preview_state === 'loading'" class="bankbote-empty">{{ __("Building the preview…") }}</p>
		<div v-else-if="store.preview_state === 'failed'" class="bankbote-empty" role="alert">
			<p>{{ __("The preview could not be built.") }}</p>
			<button class="btn btn-default btn-xs" @click="retry()">{{ __("Try again") }}</button>
		</div>
		<p v-else-if="store.choice && store.choice.key === 'counter_account' && !preview" class="bankbote-empty">
			{{ __("Choose the counter account to see the voucher.") }}
		</p>
		<div v-else-if="!preview && in_view" class="bankbote-in-view">
			<p>
				<span class="bankbote-muted">{{ __("Candidate in view") }}</span>
				<strong>
					<OpenLink :doctype="in_view.doctype" :name="in_view.name" :text="in_view.name" />
				</strong>
				<BrandIcon :icon="in_view.icon" />
				{{ party_text("", in_view.party, in_view.party_label) }}
				<strong class="bankbote-amount">{{ money(in_view.amount, currency) }}</strong>
			</p>
			<p class="bankbote-muted">
				<template v-if="in_view_key">
					{{ __("Press {0} to choose it and see the voucher with its debit and credit lines.", [in_view_key]) }}
				</template>
				<template v-else>{{ __("Choose it to see the voucher with its debit and credit lines.") }}</template>
			</p>
		</div>
		<p v-else-if="!preview" class="bankbote-empty">
			{{ __("Choose a candidate to see the voucher with its debit and credit lines before it is posted.") }}
		</p>
		<template v-else>
			<p class="bankbote-voucher-head">
				<strong>{{ __(preview.doctype) }} {{ preview.voucher_name }}</strong>
				<span>{{ __("Posting date") }} {{ date_text(preview.posting_date) }}</span>
				<span v-if="preview.party">{{ party_text(preview.party_type, preview.party, preview.party_label) }}</span>
			</p>
			<table class="bankbote-table">
				<thead>
					<tr>
						<th>{{ __("Account") }}</th>
						<th class="number">{{ __("Debit") }}</th>
						<th class="number">{{ __("Credit") }}</th>
					</tr>
				</thead>
				<tbody>
					<tr v-for="(line, index) in preview.lines" :key="index">
						<td>
							{{ line.account }}
							<div v-if="line.party" class="bankbote-muted">{{ party_text("", line.party, line.party_label) }}</div>
						</td>
						<td class="number">{{ is_zero(line.debit) ? "" : money(line.debit, currency) }}</td>
						<td class="number">{{ is_zero(line.credit) ? "" : money(line.credit, currency) }}</td>
					</tr>
				</tbody>
				<tfoot>
					<tr>
						<th>{{ __("Total") }}</th>
						<th class="number">{{ money(preview.total_debit, currency) }}</th>
						<th class="number">{{ money(preview.total_credit, currency) }}</th>
					</tr>
				</tfoot>
			</table>
			<p v-if="!preview.balanced" class="bankbote-refusal">{{ __("Debit and credit differ; this voucher cannot be posted.") }}</p>

			<template v-if="preview.allocations.length">
				<h5 class="bankbote-heading">{{ __("Allocations") }}</h5>
				<table class="bankbote-table">
					<thead>
						<tr>
							<th>{{ __("Invoice") }}</th>
							<th class="number">{{ __("Outstanding amount") }}</th>
							<th class="number">{{ __("Allocated") }}</th>
							<th class="number">{{ __("Remainder") }}</th>
						</tr>
					</thead>
					<tbody>
						<tr v-for="allocation in preview.allocations" :key="allocation.invoice">
							<td>
								<OpenLink :doctype="allocation.doctype" :name="allocation.invoice" :text="allocation.invoice" />
							</td>
							<td class="number">{{ money(allocation.outstanding, currency) }}</td>
							<td class="number">{{ money(allocation.allocated, currency) }}</td>
							<td class="number">{{ money(allocation.remainder, currency) }}</td>
						</tr>
					</tbody>
				</table>
				<p class="bankbote-line">
					<span class="bankbote-muted">{{ __("Unallocated") }}</span>
					{{ money(preview.unallocated, currency) }}
				</p>
			</template>

			<section v-if="preview.discounts.length" class="bankbote-discounts" :aria-label="__('Early payment discount')">
				<h5 class="bankbote-heading">{{ __("Early payment discount") }}</h5>
				<div v-for="discount in preview.discounts" :key="discount.invoice" class="bankbote-discount">
					<p class="bankbote-line">
						<strong>{{ discount.invoice }}</strong>
						{{ money(discount.amount, currency) }}
						<span class="bankbote-muted">{{ __("until {0}", [date_text(discount.until)]) }}</span>
						<template v-if="discount.after_period">
							<span class="bankbote-late">{{ __("Taken after its period") }}</span>
							<button
								class="btn btn-default btn-xs"
								:disabled="store.preview_state === 'posting'"
								@click="store.set_late_discount(discount.invoice, false)"
							>
								{{ __("Do not take it") }}
							</button>
						</template>
					</p>
					<table class="bankbote-table">
						<thead>
							<tr>
								<th>{{ __("Discount account") }}</th>
								<th class="number">{{ __("Tax rate") }}</th>
								<th class="number">{{ __("Net") }}</th>
								<th class="number">{{ __("Tax") }}</th>
							</tr>
						</thead>
						<tbody>
							<tr v-for="discount_part in discount.parts" :key="discount_part.account + discount_part.rate">
								<td>
									{{ discount_part.account }}
									<div v-for="tax_account in discount_part.tax_accounts" :key="tax_account" class="bankbote-muted">
										{{ tax_account }}
									</div>
								</td>
								<td class="number">{{ percent(discount_part.rate) }}</td>
								<td class="number">{{ money(discount_part.net, currency) }}</td>
								<td class="number">{{ money(discount_part.tax, currency) }}</td>
							</tr>
						</tbody>
						<tfoot v-if="discount.parts.length > 1">
							<tr>
								<th colspan="3">{{ __("Total") }}</th>
								<th class="number">{{ money(discount.amount, currency) }}</th>
							</tr>
						</tfoot>
					</table>
				</div>
			</section>

			<ul v-if="preview.notes.length" class="bankbote-sentences">
				<li v-for="sentence in preview.notes" :key="sentence.code + sentence_text(sentence)">
					{{ sentence_text(sentence, currency) }}
					<!-- After its period the discount is the person's decision: offered, never taken on its own. -->
					<button
						v-if="sentence.code === 'discount_period_ended_offered'"
						class="btn btn-default btn-xs bankbote-take-late"
						:disabled="store.preview_state === 'posting'"
						@click="store.set_late_discount(sentence.params.invoice, true)"
					>
						{{ __("The other party accepts it: take the discount") }}
					</button>
				</li>
			</ul>

			<h5 class="bankbote-heading">{{ __("Checks") }}</h5>
			<ul class="bankbote-sentences bankbote-checks">
				<li v-for="check in preview.checks" :key="check.sentence.code" :class="check.passed ? 'passed' : 'failed'">
					<span aria-hidden="true">{{ check.passed ? "✓" : "✗" }}</span>
					{{ sentence_text(check.sentence, currency) }}
				</li>
			</ul>

			<dl class="bankbote-fact-list">
				<dt>{{ __("Reference") }}</dt>
				<dd>{{ preview.reference_no }}</dd>
				<dt>{{ __("Remark") }}</dt>
				<dd>
					{{ sentence_text(preview.remark) }}
					<template v-if="preview.user_remark">· {{ preview.user_remark }}</template>
				</dd>
			</dl>

			<div class="bankbote-post">
				<!-- On a proposal of a rule, confirming the proposal is the primary action; posting by hand is the other way. -->
				<button
					v-if="is_proposal"
					class="btn btn-default btn-sm"
					:disabled="!can_post || store.preview_state === 'posting'"
					@click="store.post()"
				>
					{{ store.preview_state === "posting" ? __("Posting…") : __("Post by hand instead") }}
				</button>
				<button
					v-else
					class="btn btn-primary btn-sm"
					:disabled="!can_post || store.preview_state === 'posting'"
					@click="store.post()"
				>
					<kbd class="bankbote-key">{{ __("Enter") }}</kbd>
					{{ store.preview_state === "posting" ? __("Posting…") : __("Post and reconcile") }}
				</button>
				<span v-if="failed_check" class="bankbote-muted">{{ __("A check failed; this voucher cannot be posted.") }}</span>
			</div>
		</template>
	</section>
</template>

<script setup>
import { computed } from "vue";
import { useStore } from "../store.js";
import { date_text, is_zero, money, party_text, percent, sentence_text } from "../format.js";
import ActionForm from "./ActionForm.vue";
import BrandIcon from "./BrandIcon.vue";
import OpenLink from "./OpenLink.vue";

const store = useStore();

const preview = computed(() => store.preview);
const in_view = computed(() => store.candidate_in_view);
const is_proposal = computed(() => store.detail?.row.state === "proposal" && Boolean(store.proposal));
// The key that chooses the candidate in view, when it is one of the first nine of the list.
const in_view_key = computed(() => store.key_of(in_view.value));
const currency = computed(() => store.detail?.row.currency || "");
const failed_check = computed(() => store.preview.checks.some((check) => !check.passed));
const can_post = computed(
	() => store.allows.includes("post") && store.preview.balanced && !failed_check.value
);

function retry() {
	const choice = store.choice;
	if (choice) store.ask_preview(choice.kind, choice.choice, choice.key);
}
</script>

<style>
.bankbote-preview h4 {
	margin-top: 0;
}

.bankbote-posted {
	display: flex;
	flex-wrap: wrap;
	gap: var(--margin-sm);
	align-items: center;
	margin-bottom: var(--margin-sm);
	padding: var(--padding-xs) var(--padding-sm);
	border-radius: var(--border-radius-sm);
	background: var(--alert-bg-success);
	color: var(--alert-text-success);
	font-size: var(--text-sm);
}

.bankbote-refusal {
	margin-bottom: var(--margin-sm);
	padding: var(--padding-xs) var(--padding-sm);
	border-radius: var(--border-radius-sm);
	background: var(--alert-bg-danger);
	color: var(--alert-text-danger);
	font-size: var(--text-sm);
}

.bankbote-refusal p {
	margin: 0 0 var(--margin-xs);
}

.bankbote-voucher-head {
	display: flex;
	flex-wrap: wrap;
	gap: 2px var(--margin-sm);
	margin: 0 0 var(--margin-xs);
	font-size: var(--text-sm);
	color: var(--text-color);
}

.bankbote-table {
	width: 100%;
	margin-bottom: var(--margin-xs);
	border-collapse: collapse;
	font-size: var(--text-sm);
	color: var(--text-color);
}

.bankbote-table th,
.bankbote-table td {
	padding: 3px var(--padding-xs);
	border-bottom: 1px solid var(--border-color);
	vertical-align: top;
	text-align: left;
}

.bankbote-table thead th {
	color: var(--text-muted);
	font-weight: var(--weight-regular);
	/* Headings wrap instead of being cut, also in a narrow pane. */
	white-space: normal;
	overflow: visible;
	text-overflow: clip;
}

.bankbote-table td:first-child {
	overflow-wrap: anywhere;
}

.bankbote-in-view p {
	margin: 0 0 var(--margin-xs);
	font-size: var(--text-sm);
}

.bankbote-in-view p:first-child {
	display: flex;
	flex-wrap: wrap;
	gap: 0 var(--margin-sm);
	align-items: baseline;
}

.bankbote-table tfoot th {
	border-bottom: 0;
	font-weight: var(--weight-semibold);
}

.bankbote-table .number {
	text-align: right;
	white-space: nowrap;
	font-variant-numeric: tabular-nums;
}

.bankbote-discounts {
	margin: var(--margin-sm) 0;
	padding: var(--padding-xs) var(--padding-sm);
	border-left: 3px solid var(--border-color);
	background: var(--subtle-accent);
	border-radius: var(--border-radius-sm);
}

.bankbote-late {
	padding: 0 var(--padding-xs);
	border-radius: var(--border-radius-sm);
	background: var(--alert-bg-warning);
	color: var(--alert-text-warning);
	font-size: var(--text-xs);
}

.bankbote-take-late {
	margin-left: var(--margin-xs);
}

.bankbote-discounts .bankbote-heading {
	margin-top: 0;
}

.bankbote-line {
	margin: 0;
	font-size: var(--text-sm);
}

.bankbote-sentences {
	margin: var(--margin-xs) 0;
	padding-left: 1.25rem;
	font-size: var(--text-sm);
	color: var(--text-color);
}

.bankbote-checks {
	padding-left: 0;
	list-style: none;
}

.bankbote-checks .passed span {
	color: var(--alert-text-success);
}

.bankbote-checks .failed {
	color: var(--alert-text-danger);
}

.bankbote-post {
	display: flex;
	flex-wrap: wrap;
	gap: var(--margin-sm);
	align-items: center;
	margin-top: var(--margin-md);
	font-size: var(--text-sm);
}

.bankbote-post .bankbote-key {
	background: transparent;
	color: inherit;
	border-color: currentColor;
}
</style>
