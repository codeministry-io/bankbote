<template>
	<a
		v-if="href"
		class="bankbote-open-link"
		:href="href"
		target="_blank"
		rel="noopener"
		:aria-label="__('Open {0} in a new tab', [target])"
		:title="__('Open in a new tab')"
	>
		<span v-if="text" class="bankbote-open-text">{{ text }}</span>
		<span class="bankbote-open-icon" aria-hidden="true" v-html="ICON"></span>
	</a>
	<span v-else-if="text">{{ text }}</span>
</template>

<script setup>
import { computed } from "vue";
import { form_link } from "../links.js";

// A document is a link to its form in a new tab, made from its DocType and its name; what has neither is only text.
const props = defineProps({
	doctype: { type: String, default: "" },
	name: { type: String, default: "" },
	text: { type: String, default: "" },
});

const ICON = frappe.utils.icon("external-link", "xs");
const href = computed(() => form_link(props.doctype, props.name));
const target = computed(() => `${__(props.doctype)} ${props.name}`);
</script>

<style>
.bankbote-open-link {
	white-space: nowrap;
}

.bankbote-open-icon {
	margin-left: 2px;
	opacity: 0.6;
}

.bankbote-open-link:hover .bankbote-open-icon,
.bankbote-open-link:focus-visible .bankbote-open-icon {
	opacity: 1;
}
</style>
