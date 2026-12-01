<template>
	<button
		type="button"
		class="btn btn-link btn-xs bankbote-copy-row bankbote-copy"
		:title="__('Copy the bank transaction')"
		@click="copy_row(row)"
	>
		<span aria-hidden="true" v-html="ICON"></span>
		{{ __("Copy row") }}
		<kbd class="bankbote-key" aria-hidden="true">y</kbd>
	</button>
</template>

<script setup>
import { copy_row } from "../copying.js";

defineProps({ row: { type: Object, required: true } });

const ICON = frappe.utils.icon("copy", "xs");
</script>

<style>
/* The one control that is always there: it copies the whole row. */
.bankbote-copy-row.bankbote-copy {
	width: auto;
	height: auto;
	opacity: 1;
	color: var(--text-muted);
}
</style>
