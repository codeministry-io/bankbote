<template>
	<div class="bankbote-proposal">
		<h5 class="bankbote-heading">{{ __("Proposal of a rule") }}</h5>
		<p v-if="store.proposal_state === 'failed'" class="bankbote-muted">
			{{ __("The proposal cannot be shown now. The bank transaction can still be posted by hand below.") }}
		</p>
		<p v-else-if="!proposal && store.proposal_state === 'ready'" class="bankbote-muted">
			{{ __("No proposal waits for this bank transaction any more. Reload the list.") }}
		</p>
		<p v-else-if="!proposal" class="bankbote-muted">{{ __("Loading the proposal…") }}</p>
		<template v-else>
			<p v-for="sentence in proposal.headline" :key="sentence" class="bankbote-headline">{{ sentence }}</p>
			<p v-if="proposal.rule.title" class="bankbote-muted">{{ proposal.rule.title }}</p>

			<template v-if="proposal.voucher">
				<p class="bankbote-voucher-head"><strong>{{ proposal_voucher.title }}</strong></p>
				<dl v-if="proposal_voucher.rows.length" class="bankbote-fact-list">
					<template v-for="proposal_field in proposal_voucher.rows" :key="proposal_field.label">
						<dt>{{ proposal_field.label }}</dt>
						<dd>{{ proposal_field.value }}</dd>
					</template>
				</dl>
				<table v-if="proposal_voucher.lines.length" class="bankbote-table">
					<thead>
						<tr>
							<th>{{ __("Account") }}</th>
							<th class="number">{{ __("Debit") }}</th>
							<th class="number">{{ __("Credit") }}</th>
						</tr>
					</thead>
					<tbody>
						<tr v-for="(proposal_line, index) in proposal_voucher.lines" :key="index">
							<td>
								{{ proposal_line.account }}
								<div v-if="proposal_line.party" class="bankbote-muted">{{ proposal_line.party }}</div>
							</td>
							<td class="number">{{ proposal_line.debit }}</td>
							<td class="number">{{ proposal_line.credit }}</td>
						</tr>
					</tbody>
					<tfoot v-if="proposal_voucher.totals">
						<tr>
							<th>{{ __("Total") }}</th>
							<th class="number">{{ totals.debit }}</th>
							<th class="number">{{ totals.credit }}</th>
						</tr>
					</tfoot>
				</table>
				<p v-if="proposal_voucher.remark" class="bankbote-muted">{{ proposal_voucher.remark }}</p>
			</template>
			<p v-else-if="unique_sentences.no_voucher" class="bankbote-muted">{{ proposal.no_voucher }}</p>

			<ul v-if="proposal.reasons.length" class="bankbote-reasons bankbote-proposal-list bankbote-checks">
				<li v-for="(entry, index) in reasons" :key="index" :class="entry.state">
					<span aria-hidden="true">{{ MARKS[entry.state] }}</span> {{ entry.text }}
				</li>
			</ul>
			<p v-for="note in unique_sentences.notes" :key="note" class="bankbote-muted">{{ note }}</p>

			<!-- One primary action, named after what it does: post the proposed voucher, or only record the decision. -->
			<div class="bankbote-actions">
				<button class="btn btn-primary btn-sm" :disabled="!confirm.allowed" @click="store.confirm_proposal()">
					<kbd class="bankbote-key">a</kbd>
					<kbd class="bankbote-key">{{ __("Enter") }}</kbd>
					{{ proposal.voucher ? __("Confirm and post") : __("Record the decision; nothing is posted") }}
				</button>
				<button class="btn btn-default btn-xs" :disabled="!reject.allowed" @click="store.start_form('reject')">
					<kbd class="bankbote-key">x</kbd> {{ __("Reject") }}
				</button>
			</div>
			<p v-if="!confirm.allowed && confirm.message" class="bankbote-muted">{{ confirm.message }}</p>
			<p v-if="!reject.allowed && reject.message && reject.message !== confirm.message" class="bankbote-muted">
				{{ reject.message }}
			</p>

			<!-- The checks behind their count, so the candidates stay on screen; a key opens them. -->
			<button
				type="button"
				class="btn btn-link btn-xs bankbote-checks-toggle"
				:class="{ against: proposal_checks.failed.length }"
				:aria-expanded="checks_open ? 'true' : 'false'"
				@click="store.proposal_checks_open = !checks_open"
			>
				<kbd class="bankbote-key">i</kbd>
				{{ checks_summary }}
			</button>
			<ul v-if="checks_open" class="bankbote-sentences bankbote-checks">
				<li v-for="proposal_check in proposal_checks.failed" :key="proposal_check.title" class="failed">
					<span aria-hidden="true">✗</span> {{ check_text(proposal_check) }}
				</li>
				<li v-for="proposal_check in proposal_checks.not_evaluated" :key="proposal_check.title">
					<span aria-hidden="true">–</span> {{ check_text(proposal_check) }}
				</li>
				<li v-for="proposal_check in proposal_checks.passed" :key="proposal_check.title" class="passed">
					<span aria-hidden="true">✓</span> {{ check_text(proposal_check) }}
				</li>
			</ul>
			<p v-if="!reject.allowed && reject.message && reject.message !== confirm.message" class="bankbote-muted">
				{{ reject.message }}
			</p>
		</template>
	</div>
</template>

<script setup>
import { computed } from "vue";
import { useStore } from "../store.js";

const store = useStore();

const proposal = computed(() => store.proposal);
const proposal_voucher = computed(() => store.proposal.voucher);
const totals = computed(() => store.proposal.voucher.totals);
const proposal_checks = computed(() => store.proposal.checks);
const confirm = computed(() => store.proposal.actions.confirm);
const checks_open = computed(() => store.proposal_checks_open);

const checks_summary = computed(() => {
	const passed = store.proposal.checks.passed.length;
	const against = store.proposal.checks.failed.length;
	const open = store.proposal.checks.not_evaluated.length;
	if (against && open) return __("{0} checks passed, {1} against, {2} not evaluated", [passed, against, open]);
	if (against) return __("{0} checks passed, {1} against", [passed, against]);
	if (open) return __("{0} checks passed, {1} not evaluated", [passed, open]);
	return __("{0} checks passed", [passed]);
});

// Each of the provider's sentences once: a reason for no voucher that the headline already says, or a note that
// repeats it, is not shown again; a check whose sentence was shown keeps only its title.
const unique_sentences = computed(() => {
	const shown = new Set(store.proposal.headline);
	const no_voucher = store.proposal.no_voucher && !shown.has(store.proposal.no_voucher);
	if (store.proposal.no_voucher) shown.add(store.proposal.no_voucher);
	const notes = store.proposal.notes.filter((note) => !shown.has(note) && shown.add(note));
	return { no_voucher, notes, shown };
});

function check_text(proposal_check) {
	if (unique_sentences.value.shown.has(proposal_check.text)) return proposal_check.title;
	return `${proposal_check.title}: ${proposal_check.text}`;
}

// Interface 1 sends a reason as a plain sentence, shown without a mark of the page's own; a reason that carries
// its own state is shown with it.
const MARKS = { passed: "✓", failed: "✗", neutral: "•" };
const reasons = computed(() => store.proposal.reasons.map(reason_view));

function reason_view(proposal_reason) {
	if (typeof proposal_reason === "string") return { text: proposal_reason, state: "neutral" };
	const states = { true: "passed", false: "failed" };
	return { text: proposal_reason.text, state: states[proposal_reason.passed] || "neutral" };
}
const reject = computed(() => store.proposal.actions.reject);
</script>

<style>
.bankbote-proposal {
	margin-top: var(--margin-sm);
	padding: var(--padding-sm);
	border: 1px solid var(--border-color);
	border-radius: var(--border-radius);
	background: var(--subtle-accent);
}

.bankbote-proposal .bankbote-heading {
	margin-top: 0;
}

.bankbote-headline {
	margin: 0;
	color: var(--text-color);
	font-size: var(--text-sm);
}

.bankbote-headline + .bankbote-headline {
	font-weight: var(--weight-medium);
}

.bankbote-checks-toggle {
	padding: 0;
	color: var(--text-muted);
	font-size: var(--text-sm);
}

.bankbote-checks-toggle.against {
	color: var(--alert-text-danger);
}

.bankbote-proposal-list {
	margin-left: 0;
}
</style>
