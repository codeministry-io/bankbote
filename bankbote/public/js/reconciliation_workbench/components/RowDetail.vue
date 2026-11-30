<template>
	<section class="bankbote-pane" :aria-label="__('Candidates')">
		<h4>{{ __("Candidates") }}</h4>
		<p v-if="!store.selected_row" class="bankbote-empty">
			{{ __("Choose a bank transaction in the list to see its candidates and the reasons for each.") }}
		</p>
	</section>
</template>

<script setup>
import { useStore } from "../store.js";

const store = useStore();
</script>
