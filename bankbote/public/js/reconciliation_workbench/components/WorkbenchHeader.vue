<template>
	<!-- One row: the filters as fields that name themselves, as in the desk's lists, and the transit account. -->
	<div class="bankbote-header">
		<div class="bankbote-filters">
			<DeskControl
				class="bankbote-field bankbote-company-field"
				:df="{ fieldtype: 'Select', placeholder: __('Company'), fieldname: 'company', options: company_options }"
				:model-value="store.company"
				@update:model-value="(value) => store.select_company(value)"
			/>
			<div class="bankbote-field bankbote-account-field">
				<BrandIcon v-if="account" class="bankbote-account-icon" :icon="account.icon" size="md" />
				<DeskControl
					class="bankbote-account-control"
					:df="{ fieldtype: 'Select', placeholder: __('Bank Account'), fieldname: 'bank_account', options: account_options }"
					:model-value="store.bank_account"
					@update:model-value="(value) => store.set_filter('bank_account', value)"
				/>
				<OpenLink v-if="account" class="bankbote-account-open" doctype="Bank Account" :name="account.name" />
			</div>
			<span class="bankbote-dates">
				<span class="bankbote-label bankbote-dates-label">{{ __("Bank date") }}</span>
				<DeskControl
					class="bankbote-datefield"
					:df="{ fieldtype: 'Date', placeholder: __('First bank date'), fieldname: 'from_date' }"
					:model-value="store.from_date"
					@update:model-value="(value) => value && store.set_filter('from_date', value)"
				/>
				<span class="bankbote-muted" aria-hidden="true">–</span>
				<DeskControl
					class="bankbote-datefield"
					:df="{ fieldtype: 'Date', placeholder: __('Last bank date'), fieldname: 'to_date' }"
					:model-value="store.to_date"
					@update:model-value="(value) => value && store.set_filter('to_date', value)"
				/>
			</span>
			<DeskControl
				ref="search"
				class="bankbote-field bankbote-search"
				:df="{ fieldtype: 'Data', placeholder: __('Search text, party or amount'), fieldname: 'search' }"
				:model-value="store.search"
				@update:model-value="(value) => store.set_filter('search', value.trim())"
			/>
			<div v-if="store.transit" class="bankbote-transit" aria-live="polite">
				<span class="bankbote-label">{{ __("Transit account") }}</span>
				<span v-if="!store.transit.balances.length" class="bankbote-amount">{{ money("0.00", "") }}</span>
				<span v-for="balance in store.transit.balances" :key="balance.currency" class="bankbote-amount">
					{{ money(balance.balance, balance.currency) }}
				</span>
				<span class="bankbote-label">{{ __("Open legs") }}</span>
				<span class="bankbote-amount">{{ store.transit.open_legs.length }}</span>
			</div>
		</div>
		<div v-if="notices.length" class="bankbote-status" aria-live="polite">
			<p v-for="notice in notices" :key="notice" class="bankbote-notice">{{ notice }}</p>
		</div>
	</div>
</template>

<script setup>
import { computed, ref } from "vue";
import { useStore } from "../store.js";
import { money, sentence_text } from "../format.js";
import BrandIcon from "./BrandIcon.vue";
import DeskControl from "./DeskControl.vue";
import OpenLink from "./OpenLink.vue";

const store = useStore();
const search = ref(null);

const company_options = computed(() =>
	store.companies.map((company) => ({ label: company.name, value: company.name }))
);
// The account the list is limited to; with "All bank accounts" there is none and no icon.
const account = computed(() => store.bank_accounts.find((entry) => entry.name === store.bank_account));
const account_options = computed(() => [
	{ label: __("All bank accounts"), value: "" },
	...store.bank_accounts.map((account) => ({
		label: account.iban ? `${account.label} · ${account.iban}` : account.label,
		value: account.name,
	})),
]);

// What the server reports about the page itself: the state of the provider of rule proposals and the notes of
// the transit account, such as a missing transit account in the settings.
const notices = computed(() => [
	...(store.provider.message ? [store.provider.message] : []),
	...(store.provider_notice ? [store.provider_notice] : []),
	...(store.transit ? store.transit.notes.map((sentence) => sentence_text(sentence)) : []),
]);

defineExpose({ focus_search: () => search.value?.focus() });
</script>

<style>
.bankbote-header {
	display: flex;
	flex-direction: column;
	gap: var(--margin-xs);
}

/* The filters stay one row in a window of 1280 pixels: the row wraps by the bases of the fields, so they are small,
and each field grows from there; the search takes what is left. */
.bankbote-filters {
	display: flex;
	flex-wrap: wrap;
	gap: var(--margin-xs) var(--margin-sm);
	align-items: center;
	min-width: 0;
}

.bankbote-filters .frappe-control,
.bankbote-filters .form-group {
	margin: 0;
}

.bankbote-field {
	min-width: 0;
}

.bankbote-company-field {
	flex: 1 1 8rem;
	min-width: 7rem;
	max-width: 14rem;
}

.bankbote-account-field {
	display: flex;
	flex: 1 1 10rem;
	gap: var(--margin-xs);
	align-items: center;
	min-width: 9rem;
	max-width: 20rem;
}

.bankbote-account-control {
	flex: 1 1 auto;
	min-width: 0;
}

.bankbote-account-open {
	flex: none;
}

.bankbote-dates {
	display: flex;
	flex: none;
	gap: 4px;
	align-items: flex-start;
}

.bankbote-dates > .bankbote-muted {
	line-height: 28px;
}

/* A filled date shows no placeholder: the pair says what it limits beside it, in the same row. */
.bankbote-dates-label {
	font-size: var(--text-sm);
	line-height: 28px;
	white-space: nowrap;
}

.bankbote-datefield {
	width: 6.25rem;
}

.bankbote-search {
	flex: 2 1 7rem;
	min-width: 7rem;
	max-width: 24rem;
}

.bankbote-transit {
	display: flex;
	flex: none;
	gap: var(--margin-xs);
	align-items: baseline;
	margin-left: auto;
	font-size: var(--text-sm);
	white-space: nowrap;
}

.bankbote-transit .bankbote-amount + .bankbote-label {
	margin-left: var(--margin-xs);
}

.bankbote-status {
	display: flex;
	flex-wrap: wrap;
	gap: 4px var(--margin-sm);
	font-size: var(--text-sm);
}

.bankbote-label {
	color: var(--text-muted);
}

.bankbote-amount {
	font-variant-numeric: tabular-nums;
	color: var(--text-color);
	font-weight: var(--weight-medium);
}

.bankbote-notice {
	margin: 0;
	padding: 2px var(--padding-sm);
	border-radius: var(--border-radius-sm);
	background: var(--alert-bg-warning);
	color: var(--alert-text-warning);
}
</style>
