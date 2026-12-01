<template>
	<form class="bankbote-form" @submit.prevent="submit" @keydown.esc.stop.prevent="store.close_form()">
		<h5 class="bankbote-heading">{{ title }}</h5>

		<template v-if="form.type === 'undo'">
			<DeskControl
				v-if="form.vouchers.length > 1"
				:df="{ fieldtype: 'Select', label: __('Voucher'), fieldname: 'voucher', options: voucher_options }"
				:model-value="form.voucher ? form.voucher.name : ''"
				@update:model-value="(name) => store.choose_undo_voucher(form.vouchers.find((voucher) => voucher.name === name))"
			/>
			<p v-else class="bankbote-line">
				<span class="bankbote-muted">{{ __("Voucher") }}</span>
				{{ form.voucher ? voucher_label(form.voucher) : "" }}
			</p>
			<p v-if="form.refused" class="bankbote-refusal">{{ form.refused }}</p>
			<p v-else-if="form.failed" class="bankbote-refusal">{{ __("What can be undone could not be loaded. Reload the bank transaction.") }}</p>
			<p v-else-if="!options" class="bankbote-muted">{{ __("Loading what can be undone…") }}</p>
			<template v-else>
				<p v-if="!options.modes.length" class="bankbote-refusal">{{ __("This voucher cannot be undone here.") }}</p>
				<div v-else-if="options.modes.length > 1" class="bankbote-modes" role="radiogroup" :aria-label="__('Undo')">
					<label v-for="code in options.modes" :key="code">
						<input v-model="mode" type="radio" name="bankbote-undo-mode" :value="code" />
						{{ MODE_LABELS[code] }}
					</label>
				</div>
				<p v-else class="bankbote-line">{{ MODE_LABELS[options.modes[0]] }}</p>
				<label v-if="options.modes.includes('cancel') && options.invoices.length && mode !== 'unlink'" class="bankbote-line">
					<input v-model="cancel_invoices" type="checkbox" />
					{{ __("Cancel the invoice made with the document as well: {0}. The document stays attached to the cancelled invoice; drop it again to capture it anew.", [options.invoices.map((invoice) => invoice.name).join(", ")]) }}
				</label>
				<p v-if="options.modes.includes('cancel')" class="bankbote-line">
					<span class="bankbote-muted">{{ __("Reversal date") }}</span>
					{{ date_text(options.reversal_date) }}
					<span class="bankbote-muted">{{ __("(when the voucher is cancelled)") }}</span>
				</p>
			</template>
		</template>

		<template v-if="form.type === 'duplicate'">
			<p v-if="form.refused" class="bankbote-refusal">{{ form.refused }}</p>
			<p class="bankbote-warning">{{ duplicate_text }}</p>
			<p v-if="form.other" class="bankbote-muted">
				{{ form.other }}
				<button type="button" class="btn btn-link btn-xs" @click="store.settle_duplicate('not_a_duplicate')">
					{{ __("Not a duplicate") }}
				</button>
			</p>
		</template>

		<DeskControl
			ref="text"
			:df="{ fieldtype: 'Data', label: text_label, fieldname: 'text', reqd: 1 }"
			:model-value="value"
			@update:model-value="(text) => (value = text)"
			@enter="(text) => submit_with(text)"
		/>
		<p v-if="missing" class="bankbote-refusal">{{ missing }}</p>

		<div class="bankbote-form-buttons">
			<button type="submit" class="btn btn-primary btn-xs" :disabled="busy || !ready">{{ submit_label }}</button>
			<button type="button" class="btn btn-default btn-xs" @click="store.close_form()">{{ __("Close") }}</button>
		</div>
	</form>
</template>

<script setup>
import { computed, nextTick, onMounted, ref, watch } from "vue";
import { useStore } from "../store.js";
import { date_text, money } from "../format.js";
import DeskControl from "./DeskControl.vue";

const store = useStore();
const text = ref(null);
const value = ref("");
const mode = ref("");
const busy = ref(false);
const missing = ref("");
const cancel_invoices = ref(false);

const MODE_LABELS = { cancel: __("Cancel voucher"), unlink: __("Unlink only") };

const form = computed(() => store.form);

function voucher_label(voucher) {
	const parts = [`${__(voucher.doctype)} ${voucher.name}`];
	if (voucher.amount) parts.push(money(voucher.amount, store.detail.row.currency));
	if (voucher.created_here) parts.push(__("created here"));
	return parts.join(" · ");
}
const options = computed(() => store.form.options);
const voucher_options = computed(() =>
	store.form.vouchers.map((voucher) => ({ label: voucher_label(voucher), value: voucher.name }))
);

const title = computed(
	() =>
		({
			hold: __("Put on hold…"),
			undo: __("Undo"),
			reject: __("Reject the proposal"),
			duplicate: __("Cancel as a duplicate"),
		})[store.form.type]
);
const text_label = computed(() => (store.form.type === "hold" ? __("Note") : __("Reason")));
const submit_label = computed(
	() =>
		({
			hold: __("Hold the bank transaction"),
			undo: { cancel: __("Cancel voucher"), unlink: __("Unlink only") }[mode.value] || __("Undo"),
			reject: __("Reject"),
			duplicate: __("Cancel the bank transaction"),
		})[store.form.type]
);
// Cancelling cannot be undone on this page, so the question says what happens and to which rows.
const duplicate_text = computed(() =>
	store.form.text
		? store.form.text
		: store.form.twins && store.form.twins.length
		? __(
				"This bank transaction will be cancelled as a duplicate of {0}. A cancelled bank transaction cannot be restored on this page.",
				[store.form.twins.map((twin) => (typeof twin === "string" ? twin : twin.name)).join(", ")]
		  )
		: __(
				"This bank transaction will be cancelled as a duplicate of another bank transaction of this account with the same transaction ID. A cancelled bank transaction cannot be restored on this page."
		  )
);

const ready = computed(() => store.form.type !== "undo" || Boolean(store.form.options && mode.value));

// With one way to undo there is nothing to choose; with two the person chooses, and nothing is preselected.
watch(
	() => store.form?.options,
	(options) => {
		mode.value = options && options.modes.length === 1 ? options.modes[0] : "";
		cancel_invoices.value = false;
	}
);

onMounted(() => nextTick(() => text.value?.focus()));

function submit() {
	return submit_with(value.value);
}

async function submit_with(entered) {
	const reason = (entered || "").trim();
	missing.value = "";
	if (!reason && !(store.form.type === "duplicate" && store.form.reason_required === false)) {
		missing.value = store.form.type === "hold" ? __("Write a note for the others.") : __("Give a reason.");
		return;
	}
	if (!ready.value) {
		missing.value = __("Choose whether to cancel the voucher or only unlink it.");
		return;
	}
	busy.value = true;
	try {
		if (store.form.type === "hold") await store.hold(reason);
		if (store.form.type === "reject") await store.reject_proposal(reason);
		if (store.form.type === "undo") await store.undo(store.form.voucher, mode.value, reason, store.selected, cancel_invoices.value && mode.value === "cancel");
		if (store.form.type === "duplicate") await store.settle_duplicate("is_duplicate", reason);
	} finally {
		busy.value = false;
	}
	if (!store.refusal) store.close_form();
}
</script>

<style>
.bankbote-form {
	display: flex;
	flex-direction: column;
	gap: var(--margin-xs);
	margin-bottom: var(--margin-md);
	padding: var(--padding-sm);
	border: 1px solid var(--primary-color);
	border-radius: var(--border-radius);
	background: var(--fg-color);
	font-size: var(--text-sm);
}

.bankbote-form .bankbote-heading {
	margin-top: 0;
}

.bankbote-modes {
	display: flex;
	flex-wrap: wrap;
	gap: var(--margin-md);
}

.bankbote-modes label {
	display: flex;
	gap: var(--margin-xs);
	align-items: center;
	margin: 0;
	font-weight: var(--weight-regular);
}

.bankbote-warning {
	margin: 0;
	padding: var(--padding-xs) var(--padding-sm);
	border-radius: var(--border-radius-sm);
	background: var(--alert-bg-warning);
	color: var(--alert-text-warning);
}

.bankbote-form-buttons {
	display: flex;
	gap: var(--margin-sm);
}
</style>
