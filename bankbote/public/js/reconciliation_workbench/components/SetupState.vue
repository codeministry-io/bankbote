<template>
	<div class="bankbote-pane bankbote-empty">
		<h4>{{ __("No company is set up for reconciliation yet.") }}</h4>
		<template v-if="store.can_set_up">
			<p>
				{{ __("Create the Reconciliation Settings of a company to start. They name the accounts the workbench books to.") }}
			</p>
			<button class="btn btn-primary btn-sm" @click="set_up">{{ __("Set up a company") }}</button>
		</template>
		<p v-else>
			{{ __("Ask an Accounts Manager to create the Reconciliation Settings of your company.") }}
		</p>
	</div>
</template>

<script setup>
import { useStore } from "../store.js";

const store = useStore();

function set_up() {
	frappe.new_doc("Reconciliation Settings");
}
</script>
