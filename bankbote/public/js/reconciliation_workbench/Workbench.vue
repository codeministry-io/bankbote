<template>
	<div class="bankbote-workbench">
		<p v-if="store.loading" class="bankbote-note">{{ __("Loading the workbench…") }}</p>
		<div v-else-if="store.failed" class="bankbote-empty">
			<p>{{ __("The workbench could not be loaded. Reload the page; if that does not help, ask your administrator.") }}</p>
			<button class="btn btn-default btn-sm" @click="store.load()">{{ __("Reload") }}</button>
		</div>
		<SetupState v-else-if="!store.companies.length" />
		<template v-else>
			<WorkbenchHeader />
			<div class="bankbote-panes">
				<RowList />
				<RowDetail />
				<VoucherPreview />
			</div>
		</template>
	</div>
</template>

<script setup>
import { useStore } from "./store.js";
import SetupState from "./components/SetupState.vue";
import WorkbenchHeader from "./components/WorkbenchHeader.vue";
import RowList from "./components/RowList.vue";
import RowDetail from "./components/RowDetail.vue";
import VoucherPreview from "./components/VoucherPreview.vue";

const store = useStore();
</script>

<style>
.bankbote-workbench {
	padding: var(--padding-md) 0;
}

.bankbote-panes {
	display: grid;
	grid-template-columns: minmax(0, 1fr);
	gap: var(--margin-md);
	margin-top: var(--margin-md);
}

@media (min-width: 1280px) {
	.bankbote-panes {
		grid-template-columns: minmax(0, 1fr) minmax(0, 1.4fr) minmax(0, 1fr);
	}
}

.bankbote-pane {
	min-height: 16rem;
	padding: var(--padding-md);
	border: 1px solid var(--border-color);
	border-radius: var(--border-radius);
	background-color: var(--card-bg);
}

.bankbote-pane h4 {
	margin: 0 0 var(--margin-md);
	font-size: var(--text-base);
	color: var(--heading-color);
}

.bankbote-note,
.bankbote-empty {
	color: var(--text-muted);
	font-size: var(--text-sm);
}

.bankbote-empty {
	padding: var(--padding-lg) var(--padding-md);
	text-align: center;
}
</style>
