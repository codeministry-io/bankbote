<template>
	<div class="bankbote-header">
		<div class="bankbote-filters">
			<DeskControl
				class="bankbote-field"
				:df="{ fieldtype: 'Select', label: __('Company'), fieldname: 'company', options: company_options }"
				:model-value="store.company"
				@update:model-value="(value) => store.select_company(value)"
			/>
			<div class="bankbote-field bankbote-account-field">
				<BrandIcon v-if="account" class="bankbote-account-icon" :icon="account.icon" size="md" />
				<DeskControl
					class="bankbote-account-control"
					:df="{ fieldtype: 'Select', label: __('Bank Account'), fieldname: 'bank_account', options: account_options }"
					:model-value="store.bank_account"
					@update:model-value="(value) => store.set_filter('bank_account', value)"
				/>
				<OpenLink v-if="account" class="bankbote-account-open" doctype="Bank Account" :name="account.name" />
			</div>
			<DeskControl
				class="bankbote-field bankbote-datefield"
				:df="{ fieldtype: 'Date', label: __('First bank date'), fieldname: 'from_date' }"
				:model-value="store.from_date"
				@update:model-value="(value) => value && store.set_filter('from_date', value)"
			/>
			<DeskControl
				class="bankbote-field bankbote-datefield"
				:df="{ fieldtype: 'Date', label: __('Last bank date'), fieldname: 'to_date' }"
				:model-value="store.to_date"
				@update:model-value="(value) => value && store.set_filter('to_date', value)"
			/>
			<DeskControl
				ref="search"
				class="bankbote-field bankbote-search"
				:df="{ fieldtype: 'Data', label: __('Search text, party or amount'), fieldname: 'search' }"
				:model-value="store.search"
				@update:model-value="(value) => store.set_filter('search', value.trim())"
			/>
		</div>
		<div class="bankbote-status" aria-live="polite">
			<div v-if="store.transit" class="bankbote-transit">
				<span class="bankbote-label">{{ __("Transit account") }}</span>
				<span v-if="!store.transit.balances.length" class="bankbote-amount">{{ money("0.00", "") }}</span>
				<span v-for="balance in store.transit.balances" :key="balance.currency" class="bankbote-amount">
					{{ money(balance.balance, balance.currency) }}
				</span>
				<span class="bankbote-label">{{ __("Open legs") }}</span>
				<span class="bankbote-amount">{{ store.transit.open_legs.length }}</span>
			</div>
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
	display: grid;
	grid-template-columns: minmax(0, 1fr);
	gap: var(--margin-sm) var(--margin-lg);
	align-items: end;
}

/* Beside the filters only when there is room; the transit figures never push the filters off the page. */
@media (min-width: 1280px) {
	.bankbote-header {
		grid-template-columns: minmax(0, 1fr) minmax(0, max-content);
	}
}

.bankbote-filters {
	display: flex;
	flex-wrap: wrap;
	gap: var(--margin-sm) var(--margin-md);
	align-items: flex-end;
	min-width: 0;
}

.bankbote-field {
	flex: 1 1 11rem;
	min-width: 9rem;
	max-width: 16rem;
}

.bankbote-account-field {
	display: flex;
	gap: var(--margin-xs);
	align-items: flex-end;
}

.bankbote-account-open {
	align-self: flex-end;
	padding-bottom: var(--padding-xs);
}

.bankbote-account-control {
	flex: 1 1 auto;
	min-width: 0;
}

.bankbote-account-icon {
	margin-bottom: 4px;
}

.bankbote-datefield {
	flex: 1 1 8rem;
	min-width: 7.5rem;
	max-width: 10rem;
}

.bankbote-search {
	flex: 2 1 14rem;
	max-width: 28rem;
}

.bankbote-field .control-label {
	font-size: var(--text-sm);
	color: var(--text-muted);
}

.bankbote-status {
	display: flex;
	flex-direction: column;
	align-items: flex-start;
	gap: 4px;
	min-width: 0;
	max-width: 32rem;
	font-size: var(--text-sm);
}

@media (min-width: 1280px) {
	.bankbote-status {
		align-items: flex-end;
		text-align: right;
	}
}

.bankbote-transit {
	display: flex;
	flex-wrap: wrap;
	gap: 4px var(--margin-sm);
	align-items: baseline;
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
