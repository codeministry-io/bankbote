<template>
	<section class="bankbote-pane" :aria-label="__('Preview')">
		<h4>{{ __("Preview") }}</h4>
		<p v-if="!store.preview" class="bankbote-empty">
			{{ __("Choose a candidate to see the voucher with its debit and credit lines before it is posted.") }}
		</p>
	</section>
</template>

<script setup>
import { useStore } from "../store.js";

const store = useStore();
</script>
