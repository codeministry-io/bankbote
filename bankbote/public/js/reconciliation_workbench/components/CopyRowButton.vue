<template>
	<button
		type="button"
		class="btn btn-link btn-xs bankbote-copy-row bankbote-copy"
		:title="__('Copy the bank transaction')"
		:aria-label="__('Copy the bank transaction')"
		@click="copy_row(row)"
	>
		<span class="bankbote-copy-row-icon" aria-hidden="true" v-html="ICON"></span>
		<kbd class="bankbote-key" aria-hidden="true">y</kbd>
		<span class="bankbote-copy-row-text">{{ __("Copy row") }}</span>
	</button>
</template>

<script setup>
import { copy_row } from "../copying.js";

defineProps({ row: { type: Object, required: true } });

const ICON = frappe.utils.icon("copy", "xs");
</script>

<style>
/* The one control that is always there: it copies the whole row. Where the head has no room for its words,
they wrap onto a line that is not shown, and the symbol and the key stay. */
.bankbote-copy-row.bankbote-copy {
	display: inline-flex;
	flex: 0 100000000000 auto;
	flex-wrap: wrap;
	gap: 0 4px;
	align-content: flex-start;
	align-items: center;
	justify-content: flex-end;
	width: auto;
	min-width: 2.25rem;
	height: 1.5rem;
	overflow: hidden;
	opacity: 1;
	color: var(--text-muted);
	line-height: 1.5rem;
}

.bankbote-copy-row-icon,
.bankbote-copy-row .bankbote-key {
	flex: none;
}

.bankbote-copy-row-icon {
	display: inline-flex;
	align-items: center;
}

.bankbote-copy-row .bankbote-key {
	height: auto;
	line-height: 1.4;
}

.bankbote-copy-row-icon svg {
	margin: 0;
}
</style>
