<template>
	<button
		type="button"
		class="bankbote-copy"
		v-if="value"
		:aria-label="__('Copy {0}', [label])"
		:title="__('Copy')"
		@click="copy_value(value)"
		v-html="ICON"
	></button>
</template>

<script setup>
import { copy_value } from "../copying.js";

// The value is the data of the row, never what is drawn: a highlighted text is copied without its marks.
defineProps({ value: { type: String, default: "" }, label: { type: String, required: true } });

const ICON = frappe.utils.icon("copy", "xs");
</script>

<style>
/* It keeps its place when it is not shown, so nothing moves when it appears. */
.bankbote-copy {
	display: inline-flex;
	align-items: center;
	justify-content: center;
	width: 1.25rem;
	height: 1.25rem;
	padding: 0;
	border: 0;
	border-radius: var(--border-radius-sm, 3px);
	background: transparent;
	color: var(--text-muted);
	vertical-align: middle;
	cursor: pointer;
	opacity: 0;
}

.bankbote-copy:hover,
.bankbote-copy:focus-visible,
.bankbote-copy:focus-within,
.bankbote-copyable:hover .bankbote-copy,
.bankbote-fact-list dt:has(+ dd:hover) .bankbote-copy,
.bankbote-fact-list dt:hover .bankbote-copy {
	opacity: 1;
}

.bankbote-copy:focus-visible {
	outline: 2px solid var(--primary, currentColor);
	outline-offset: 1px;
}

/* Without a pointer there is no hover, so the controls are always there, and quiet. */
@media (hover: none) {
	.bankbote-copy {
		opacity: 0.6;
	}
}

.bankbote-copy-fallback {
	position: fixed;
	top: 0;
	left: 0;
	width: 1px;
	height: 1px;
	opacity: 0;
}
</style>
