<template>
	<component
		:is="tag"
		class="bankbote-drop"
		:class="{ over }"
		@dragenter="enter"
		@dragover="enter"
		@dragleave="leave"
		@drop="drop"
	>
		<slot />
		<span v-if="over" class="bankbote-drop-hint" aria-hidden="true">{{ NAMES.drop_hint }}</span>
	</component>
</template>

<script setup>
// An area that takes files dropped on it. Only a drag of files lights it; a drag of text or of a link passes it by.
import { ref } from "vue";
import { carries_files, dropped_files } from "../capture_drop.js";
import { NAMES } from "../capture_names.js";

defineProps({ tag: { type: String, default: "div" } });
const emit = defineEmits(["files"]);
const over = ref(false);

function enter(event) {
	if (!carries_files(event.dataTransfer)) return;
	event.preventDefault();
	over.value = true;
}

// The pointer moving over a child of the area fires a leave for the area; only leaving it altogether counts.
function leave(event) {
	if (event.currentTarget.contains(event.relatedTarget)) return;
	over.value = false;
}

function drop(event) {
	if (!carries_files(event.dataTransfer)) return;
	event.preventDefault();
	over.value = false;
	const files = dropped_files(event.dataTransfer);
	if (files.length) emit("files", files);
}
</script>

<style>
.bankbote-drop {
	position: relative;
}

.bankbote-drop.over {
	outline: 2px dashed var(--primary-color);
	outline-offset: -2px;
	background: var(--subtle-accent);
}

.bankbote-drop-hint {
	position: absolute;
	inset: 0;
	display: flex;
	align-items: center;
	justify-content: center;
	background: var(--subtle-accent);
	color: var(--primary-color);
	font-weight: var(--weight-semibold);
	font-size: var(--text-sm);
	pointer-events: none;
}
</style>
