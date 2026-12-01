<template>
	<span class="bankbote-clamped">
		<span ref="text" class="bankbote-clamped-text" :class="{ open }">{{ value }}</span>
		<button
			v-if="long"
			type="button"
			class="btn btn-link btn-xs bankbote-clamped-button"
			:aria-expanded="open ? 'true' : 'false'"
			@click="open = !open"
		>
			{{ open ? __("Show less") : __("Show all") }}
		</button>
	</span>
</template>

<script setup>
import { nextTick, onMounted, ref, watch } from "vue";

// A long text of the document (an item description, a note, the payment terms) shows its first lines and offers
// the rest; the person sees whether there is more, and a number is never put in here.
const props = defineProps({ value: { type: String, required: true } });

const text = ref(null);
const open = ref(false);
const long = ref(false);

function measure() {
	const element = text.value;
	if (!element) return;
	// Measured with the clamp on; once open the answer stays what it was.
	if (!open.value) long.value = element.scrollHeight > element.clientHeight + 1;
}

onMounted(() => nextTick(() => measure()));
watch(() => props.value, () => nextTick(() => measure()));
</script>

<style>
.bankbote-clamped-text {
	display: -webkit-box;
	-webkit-box-orient: vertical;
	-webkit-line-clamp: 3;
	overflow: hidden;
	white-space: pre-line;
	overflow-wrap: anywhere;
}

.bankbote-clamped-text.open {
	display: block;
	-webkit-line-clamp: unset;
}

.bankbote-clamped-button {
	padding: 0;
}
</style>
