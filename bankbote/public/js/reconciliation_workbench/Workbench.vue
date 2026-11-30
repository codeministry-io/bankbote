<template>
	<div class="bankbote-workbench" @click="return_focus">
		<p v-if="store.loading" class="bankbote-note">{{ __("Loading the workbench…") }}</p>
		<div v-else-if="store.failed" class="bankbote-empty" role="alert">
			<p>{{ __("The workbench could not be loaded. Reload the page; if that does not help, ask your administrator.") }}</p>
			<button class="btn btn-default btn-sm" @click="store.load()">{{ __("Reload") }}</button>
		</div>
		<SetupState v-else-if="!store.companies.length" />
		<template v-else>
			<WorkbenchHeader ref="header" />
			<div class="bankbote-bulkbar" role="region" :aria-label="__('Bulk confirm')">
				<template v-if="store.marked.length">
					<strong>{{ __("{0} marked", [store.marked.length]) }}</strong>
					<span v-if="store.marked.length > limit" class="bankbote-chip warning">
						{{ __("At most {0} at once", [limit]) }}
					</span>
					<span class="bankbote-muted">{{ __("Bulk confirm as") }}</span>
					<button
						v-for="kind in bulk_kinds"
						:key="kind.code"
						class="btn btn-default btn-xs"
						:disabled="store.marked.length > limit"
						@click="bulk_confirm(store, kind.code)"
					>
						{{ kind.label }}
					</button>
					<button class="btn btn-link btn-xs" @click="store.marked = []">{{ __("Unmark all") }}</button>
				</template>
				<span v-else class="bankbote-muted">
					{{ __("Mark bank transactions with their checkbox or the space bar to confirm several at once.") }}
				</span>
			</div>
			<div class="bankbote-panes">
				<RowList />
				<RowDetail ref="detail_pane" />
				<VoucherPreview />
			</div>
		</template>
	</div>
</template>

<script setup>
import { onMounted, ref } from "vue";
import { useStore, BULK_LIMIT } from "./store.js";
import { bind_keys } from "./keyboard.js";
import { bulk_confirm } from "./bulk.js";
import SetupState from "./components/SetupState.vue";
import WorkbenchHeader from "./components/WorkbenchHeader.vue";
import RowList from "./components/RowList.vue";
import RowDetail from "./components/RowDetail.vue";
import VoucherPreview from "./components/VoucherPreview.vue";

const props = defineProps({ page: { type: Object, default: null } });

const store = useStore();
const header = ref(null);
const detail_pane = ref(null);
const limit = BULK_LIMIT;

const bulk_kinds = [
	{ code: "bank_fee", label: __("Bank fee") },
	{ code: "transfer_leg", label: __("Transfer leg") },
	{ code: "counter_account", label: __("Counter account") },
];

function find_kind(code) {
	return store.detail ? store.detail.kinds.find((kind) => kind.code === code) : null;
}

// What each key does; a key that has nothing to act on returns false and leaves the browser's own behaviour.
const actions = {
	step: (offset) => (store.companies.length ? store.step(offset) : false),
	open_detail() {
		if (!store.selected) return false;
		store.focus = "detail";
	},
	enter() {
		if (store.focus === "list") return actions.open_detail();
		if (store.preview_state !== "ready") return false;
		store.post();
	},
	candidate(index) {
		const candidate = store.detail?.candidates[index];
		if (!candidate) return false;
		store.focus = "detail";
		store.choose_candidate(candidate);
	},
	mark() {
		if (!store.selected) return false;
		store.toggle_mark(store.selected);
	},
	confirm() {
		if (!store.proposal) return false;
		store.confirm_proposal();
	},
	reject() {
		if (!store.proposal || !store.proposal.actions.reject.allowed) return false;
		store.start_form("reject");
	},
	kind(code) {
		const kind = find_kind(code);
		if (!kind || !kind.available) return false;
		store.focus = "detail";
		if (code === "draft") return void store.open_draft();
		store.choose_kind(code);
		if (code === "counter_account") setTimeout(() => detail_pane.value?.focus_account());
	},
	action(code) {
		if (!store.allows.includes(code)) return false;
		store.start_form(code);
	},
	search() {
		header.value?.focus_search();
	},
	back() {
		if (store.form) return void store.close_form();
		if (store.focus !== "detail") return false;
		store.focus = "list";
	},
};

// A click on a button, checkbox or link of the panes would leave the keyboard focus on it, and Enter or Space
// would press it again; the keys go back to the list or the row instead. Forms and fields keep their focus.
function return_focus(event) {
	const target = event.target.closest?.("button, a, summary, input[type=checkbox], input[type=radio]");
	if (!target || target.closest(".bankbote-form, .bankbote-header, .modal")) return;
	if (!target.closest(".bankbote-panes, .bankbote-bulkbar")) return;
	if (store.selected && target.closest(".bankbote-detail, .bankbote-preview")) store.focus = "detail";
	if (target.closest(".bankbote-list")) store.focus = "list";
	store.focus_pane();
}

onMounted(() => {
	if (props.page) bind_keys(props.page, actions);
});
</script>

<style>
.bankbote-workbench {
	/* Room on both sides, so the controls never touch the desk's sidebar. */
	padding: var(--padding-md) var(--padding-sm);
	min-width: 0;
}

.bankbote-bulkbar {
	min-height: 2.5rem;
	display: flex;
	flex-wrap: wrap;
	gap: var(--margin-xs) var(--margin-sm);
	align-items: center;
	margin-top: var(--margin-md);
	padding: var(--padding-xs) var(--padding-sm);
	border-radius: var(--border-radius);
	background: var(--subtle-accent);
	font-size: var(--text-sm);
}

.bankbote-panes {
	display: grid;
	grid-template-columns: minmax(0, 1fr);
	gap: var(--margin-md);
	margin-top: var(--margin-md);
}

@media (min-width: 1280px) {
	.bankbote-panes {
		grid-template-columns: minmax(0, 1fr) minmax(0, 1.3fr) minmax(0, 1fr);
		align-items: start;
	}

	.bankbote-panes > .bankbote-pane {
		max-height: calc(100vh - 14rem);
		overflow-y: auto;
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

.bankbote-workbench p.bankbote-muted {
	margin: var(--margin-xs) 0;
	font-size: var(--text-sm);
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
