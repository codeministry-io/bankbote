<template>
	<span class="bankbote-icon" :class="[colour_class(icon), `size-${size}`, `is-${shown.kind}`]" aria-hidden="true">
		<img
			v-if="shown.kind === 'image'"
			:src="icon.url"
			alt=""
			loading="lazy"
			decoding="async"
			:width="pixels"
			:height="pixels"
			@error="broken = true"
		/>
		<span v-else-if="shown.kind === 'icon'" class="bankbote-icon-glyph" v-html="glyph"></span>
		<span v-else class="bankbote-icon-letters">{{ shown.text }}</span>
	</span>
</template>

<script setup>
// The reference of the server to what stands beside a counterparty, a party or a bank account: its image, an icon
// of the desk, or coloured initials. It only decorates; the name stays in the text beside it, so it is hidden
// from assistive technology and takes no focus.
import { computed, ref, watch } from "vue";
import { colour_class, face } from "../icon_view.js";

// The tile of a row of the list is xl, the one in the head of the open bank transaction xxl.
const SIZES = { sm: 16, md: 20, lg: 24, xl: 32, xxl: 36 };

const props = defineProps({
	icon: { type: Object, default: null },
	size: { type: String, default: "sm" },
});

const broken = ref(false);
watch(
	() => props.icon && props.icon.url,
	() => (broken.value = false)
);

const shown = computed(() => face(props.icon, broken.value));
const pixels = computed(() => SIZES[props.size] || SIZES.sm);
const glyph = computed(() => frappe.utils.icon(shown.value.name, "sm"));
</script>

<style>
.bankbote-icon {
	display: inline-flex;
	flex: none;
	align-items: center;
	justify-content: center;
	overflow: hidden;
	border-radius: var(--border-radius-sm);
	background: var(--subtle-fg);
	color: var(--text-color);
	font-weight: var(--weight-semibold, 600);
	line-height: 1;
	vertical-align: middle;
	user-select: none;
}

.bankbote-icon.size-sm {
	width: 16px;
	height: 16px;
	font-size: 8px;
}

.bankbote-icon.size-md {
	width: 20px;
	height: 20px;
	font-size: 10px;
}

.bankbote-icon.size-lg {
	width: 24px;
	height: 24px;
	font-size: 12px;
}

.bankbote-icon.size-xl {
	width: 32px;
	height: 32px;
	font-size: 12px;
}

.bankbote-icon.size-xxl {
	width: 36px;
	height: 36px;
	font-size: 14px;
}

.bankbote-icon img {
	width: 100%;
	height: 100%;
	object-fit: contain;
}

.bankbote-icon.is-image {
	background: var(--fg-color);
	box-shadow: inset 0 0 0 1px var(--border-color);
}

.bankbote-icon-glyph {
	display: inline-flex;
}

.bankbote-icon-glyph svg {
	width: 70%;
	height: 70%;
}

.bankbote-icon.color-blue {
	background: var(--bg-blue, var(--subtle-fg));
	color: var(--text-on-blue, var(--text-color));
}

.bankbote-icon.color-green {
	background: var(--bg-green, var(--subtle-fg));
	color: var(--text-on-green, var(--text-color));
}

.bankbote-icon.color-yellow {
	background: var(--bg-yellow, var(--subtle-fg));
	color: var(--text-on-yellow, var(--text-color));
}

.bankbote-icon.color-orange {
	background: var(--bg-orange, var(--subtle-fg));
	color: var(--text-on-orange, var(--text-color));
}

.bankbote-icon.color-red {
	background: var(--bg-red, var(--subtle-fg));
	color: var(--text-on-red, var(--text-color));
}

.bankbote-icon.color-purple {
	background: var(--bg-purple, var(--subtle-fg));
	color: var(--text-on-purple, var(--text-color));
}

.bankbote-icon.color-pink {
	background: var(--bg-pink, var(--subtle-fg));
	color: var(--text-on-pink, var(--text-color));
}

.bankbote-icon.color-cyan {
	background: var(--bg-cyan, var(--subtle-fg));
	color: var(--text-on-cyan, var(--text-color));
}

.bankbote-icon.is-image {
	background: var(--fg-color);
}
</style>
