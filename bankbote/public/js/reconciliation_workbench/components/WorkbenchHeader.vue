<template>
	<div class="bankbote-header">
		<label class="bankbote-field">
			<span>{{ __("Company") }}</span>
			<select
				class="form-control input-xs"
				:value="store.company"
				@change="store.select_company($event.target.value)"
			>
				<option v-for="company in store.companies" :key="company.name" :value="company.name">
					{{ company.name }}
				</option>
			</select>
		</label>
		<label class="bankbote-field">
			<span>{{ __("Bank Account") }}</span>
			<select v-model="store.bank_account" class="form-control input-xs">
				<option value="">{{ __("All bank accounts") }}</option>
				<option v-for="account in store.bank_accounts" :key="account.name" :value="account.name">
					{{ account.iban ? `${account.label} · ${account.iban}` : account.label }}
				</option>
			</select>
		</label>
		<div class="bankbote-field">
			<span>{{ __("Date range") }}</span>
			<div class="bankbote-range">
				<input
					v-model="store.from_date"
					type="date"
					class="form-control input-xs"
					:aria-label="__('First bank date')"
					:max="store.to_date"
				/>
				<input
					v-model="store.to_date"
					type="date"
					class="form-control input-xs"
					:aria-label="__('Last bank date')"
					:min="store.from_date"
				/>
			</div>
		</div>
		<label class="bankbote-field bankbote-search">
			<span>{{ __("Search text, party or amount") }}</span>
			<input v-model.trim="store.search" type="search" class="form-control input-xs" />
		</label>
	</div>
</template>

<script setup>
import { useStore } from "../store.js";

const store = useStore();
</script>

<style>
.bankbote-header {
	display: flex;
	flex-wrap: wrap;
	gap: var(--margin-md);
	align-items: flex-end;
}

.bankbote-field {
	display: flex;
	flex-direction: column;
	gap: 4px;
	min-width: 12rem;
	margin: 0;
	font-size: var(--text-sm);
	color: var(--text-muted);
}

.bankbote-range {
	display: flex;
	gap: 4px;
}

.bankbote-search {
	flex: 1 1 16rem;
}
</style>
