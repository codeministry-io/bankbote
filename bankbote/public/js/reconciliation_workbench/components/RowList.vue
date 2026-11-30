<template>
	<section class="bankbote-pane" :aria-label="__('Not reconciled')">
		<h4>{{ __("Not reconciled") }}</h4>
		<p v-if="store.rows === null" class="bankbote-empty">
			{{ __("This version of Bankbote does not list bank transactions here yet.") }}
		</p>
		<p v-else-if="!store.rows.length" class="bankbote-empty">
			{{ __("No bank transaction in this date range is waiting to be reconciled.") }}
		</p>
	</section>
</template>

<script setup>
import { useStore } from "../store.js";

const store = useStore();
</script>
