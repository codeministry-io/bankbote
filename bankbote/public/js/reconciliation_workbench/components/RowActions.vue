<template>
	<div v-if="buttons.length || duplicate" class="bankbote-actions" :class="{ duplicate }">
		<template v-if="duplicate">
			<span class="bankbote-muted">
				{{ __("Another bank transaction of this account has the same transaction ID. Settle it before reconciling.") }}
			</span>
			<button class="btn btn-default btn-xs" @click="store.start_form('duplicate')">
				{{ __("This is a duplicate…") }}
			</button>
			<button class="btn btn-default btn-xs" @click="store.settle_duplicate('not_a_duplicate')">
				{{ __("Not a duplicate") }}
			</button>
		</template>
		<button
			v-for="button in buttons"
			:key="button.action"
			class="btn btn-default btn-xs"
			:disabled="button.disabled"
			@click="button.run()"
		>
			<kbd v-if="button.key" class="bankbote-key">{{ button.key }}</kbd>
			{{ button.label }}
		</button>
	</div>
</template>

<script setup>
import { computed } from "vue";
import { useStore } from "../store.js";
import { ACTION_KEYS } from "../keyboard.js";

const store = useStore();

const duplicate = computed(() => store.allows.includes("settle_duplicate"));

// Only what the server allows for the row in its state; posting and the proposal have their own place.
const buttons = computed(() => {
	const all = {
		hold: { label: __("Put on hold…"), run: () => store.start_form("hold") },
		release: { label: __("Take up again"), run: () => store.release() },
		open_draft: {
			label: __("Open the draft"),
			run: () => store.open_reserving_draft(),
			disabled: !store.detail.row.reserved_doctype,
		},
		undo: { label: __("Undo"), run: () => store.start_form("undo") },
	};
	return store.allows
		.filter((action) => action in all)
		.map((action) => ({ action, key: ACTION_KEYS[action], ...all[action] }));
});
</script>

<style>
.bankbote-actions {
	display: flex;
	flex-wrap: wrap;
	gap: var(--margin-xs) var(--margin-sm);
	align-items: center;
	margin-top: var(--margin-sm);
	font-size: var(--text-sm);
}

/* The sentence about a possible duplicate takes a row of its own. */
.bankbote-actions.duplicate {
	flex-basis: 100%;
}
</style>
