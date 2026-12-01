<template>
	<div
		class="bankbote-separator"
		:class="{ dragging }"
		role="separator"
		aria-orientation="vertical"
		tabindex="0"
		:aria-label="props.label"
		:aria-valuenow="Math.round(store.pane_widths[name])"
		:aria-valuemin="limits.min"
		:aria-valuemax="limits.max"
		:title="__('Drag to change the width; double-click for the default width')"
		@pointerdown="start"
		@pointermove="move"
		@pointerup="stop"
		@pointercancel="stop"
		@dblclick="store.set_pane_width(name, limits.fallback)"
		@keydown="key"
	></div>
</template>

<script setup>
// The separator between two panes: dragging it, the arrow keys, Home and End set the share of the pane on its
// outer side, a double-click or Enter returns to the default. One component for every separator of the page;
// the rules are in layout.js.
import { computed, ref } from "vue";
import { useStore } from "../store.js";
import { SEPARATORS, keyed_share, share_at } from "../layout.js";

const props = defineProps({
	// The separator of layout.js this is, and the two the page has now.
	name: { type: String, required: true },
	names: { type: Object, required: true },
	label: { type: String, required: true },
});

const store = useStore();
const limits = computed(() => SEPARATORS[props.name]);
const dragging = ref(false);

// The panes and their separators as they stand: what a new share is limited by.
function page(element) {
	const box = element.parentElement.getBoundingClientRect();
	return { box, room: { width: box.width, names: props.names } };
}

// The pointer stays the separator's until it is released, also over the frame of a document.
function start(event) {
	if (event.button !== 0) return;
	event.preventDefault();
	event.currentTarget.setPointerCapture(event.pointerId);
	dragging.value = true;
	store.resizing = true;
}

function move(event) {
	if (!dragging.value) return;
	const { box, room } = page(event.currentTarget);
	store.set_pane_width(props.name, share_at(props.name, event.clientX, box), room);
}

function stop() {
	dragging.value = false;
	store.resizing = false;
}

// A key of the separator is not also a key of the page: Enter would post the preview and the right arrow
// open the bank transaction.
function key(event) {
	if (event.ctrlKey || event.metaKey || event.altKey) return;
	const share = keyed_share(props.name, store.pane_widths[props.name], event.key);
	if (share === null) return;
	event.preventDefault();
	event.stopPropagation();
	store.set_pane_width(props.name, share, page(event.currentTarget).room);
}
</script>

<style>
.bankbote-separator {
	position: relative;
	align-self: stretch;
	min-height: 4rem;
	cursor: col-resize;
	outline: none;
	touch-action: none;
}

/* A thin line in the middle of the room between two panes; the whole room takes the pointer. */
.bankbote-separator::before {
	content: "";
	position: absolute;
	top: 0;
	bottom: 0;
	left: calc(50% - 2px);
	width: 4px;
	border-radius: var(--border-radius-full);
	background: var(--border-color);
}

.bankbote-separator:hover::before,
.bankbote-separator:focus-visible::before,
.bankbote-separator.dragging::before {
	background: var(--primary-color);
}
</style>
