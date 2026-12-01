<template>
	<div class="bankbote-workbench" @click="return_focus" @dragover="keep_the_page" @drop="keep_the_page">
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
			<div
				ref="panes"
				class="bankbote-panes"
				:class="{ 'with-document': wide }"
				:style="wide ? { '--bankbote-document-width': `${store.document_width}%` } : null"
			>
				<RowList />
				<!-- With room for the document, booking and preview share the middle column, so the document beside
				them is wide enough to read; otherwise the preview has a column and the document opens large. -->
				<div v-if="wide" class="bankbote-middle">
					<RowDetail ref="detail_pane" />
					<CaptureForm v-if="store.capture_open" />
					<VoucherPreview v-else />
				</div>
				<template v-else>
					<RowDetail ref="detail_pane" />
					<div class="bankbote-right">
						<button
							v-if="store.documents.length"
							class="btn btn-default btn-sm bankbote-open-document"
							@click="store.toggle_document_focus()"
						>
							<kbd class="bankbote-key">v</kbd>
							{{ __("Show the document large ({0} files)", [store.documents.length]) }}
						</button>
						<CaptureForm v-if="store.capture_open" />
						<VoucherPreview v-else />
					</div>
				</template>
				<div
					v-if="wide"
					class="bankbote-divider"
					role="separator"
					aria-orientation="vertical"
					tabindex="0"
					:aria-label="__('Width of the document')"
					:aria-valuenow="store.document_width"
					aria-valuemin="30"
					aria-valuemax="65"
					@pointerdown="start_resize"
					@keydown.left.prevent="store.set_document_width(store.document_width + 2)"
					@keydown.right.prevent="store.set_document_width(store.document_width - 2)"
				></div>
				<DocumentView v-if="wide" />
			</div>
			<DocumentFocus v-if="store.document_focus" />
		</template>
	</div>
</template>

<script setup>
import { onBeforeUnmount, onMounted, ref } from "vue";
import { useStore, BULK_LIMIT } from "./store.js";
import { bind_keys } from "./keyboard.js";
import { bulk_confirm } from "./bulk.js";
import { copy_row } from "./copying.js";
import { carries_files } from "./capture_drop.js";
import SetupState from "./components/SetupState.vue";
import WorkbenchHeader from "./components/WorkbenchHeader.vue";
import RowList from "./components/RowList.vue";
import RowDetail from "./components/RowDetail.vue";
import VoucherPreview from "./components/VoucherPreview.vue";
import CaptureForm from "./components/CaptureForm.vue";
import DocumentView from "./components/DocumentView.vue";
import DocumentFocus from "./components/DocumentFocus.vue";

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
		if (store.capture_open) return false;
		if (store.focus === "list") return actions.open_detail();
		// On a proposal of a rule with nothing chosen by hand, Enter is the primary action: confirm the proposal.
		if (store.proposal && !store.choice && store.proposal.actions.confirm.allowed) {
			return void store.confirm_proposal();
		}
		if (store.preview_state !== "ready") return false;
		store.post();
	},
	candidate(index) {
		const candidate = store.visible_candidates[index];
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
	document() {
		if (!store.detail) return false;
		return store.toggle_document_focus();
	},
	view() {
		return store.toggle_document_view();
	},
	checks() {
		if (!store.proposal) return false;
		store.proposal_checks_open = !store.proposal_checks_open;
	},
	zooming: () => store.document_focus && store.can_zoom_document,
	zoom: (step) => store.zoom_document(step),
	zoom_reset: () => store.reset_zoom(),
	next_file() {
		return store.next_document();
	},
	search() {
		header.value?.focus_search();
	},
	copy_row() {
		const row = store.detail?.row.name === store.selected ? store.detail.row : store.rows.find((entry) => entry.name === store.selected);
		if (!row) return false;
		copy_row(row);
	},
	back() {
		if (store.document_focus) return void store.toggle_document_focus();
		if (store.capture_open) return void store.close_capture();
		if (store.form) return void store.close_form();
		if (store.focus !== "detail") return false;
		store.focus = "list";
	},
};

// A file dropped beside a drop target would make the browser leave the page for the file; it is ignored instead.
function keep_the_page(event) {
	if (carries_files(event.dataTransfer)) event.preventDefault();
}

// A click on a button, checkbox or link of the panes would leave the keyboard focus on it, and Enter or Space
// would press it again; the keys go back to the list or the row instead. Forms and fields keep their focus.
function return_focus(event) {
	const target = event.target.closest?.("button, a, summary, input[type=checkbox], input[type=radio]");
	if (!target || target.closest(".bankbote-form, .bankbote-header, .modal, .bankbote-copy")) return;
	if (!target.closest(".bankbote-panes, .bankbote-bulkbar")) return;
	if (store.selected && target.closest(".bankbote-detail, .bankbote-right, .bankbote-document")) store.focus = "detail";
	if (target.closest(".bankbote-list")) store.focus = "list";
	store.focus_pane();
}

// From this width the document has a column of its own beside the booking; below, the person switches.
const WIDE = window.matchMedia("(min-width: 1600px)");
const panes = ref(null);

// The divider between booking and document: dragging sets the document's share of the panes.
function start_resize(event) {
	const box = panes.value.getBoundingClientRect();
	const move = (moved) => store.set_document_width(((box.right - moved.clientX) / box.width) * 100);
	const stop = () => {
		window.removeEventListener("pointermove", move);
		window.removeEventListener("pointerup", stop);
	};
	window.addEventListener("pointermove", move);
	window.addEventListener("pointerup", stop);
	event.preventDefault();
}
const wide = ref(WIDE.matches);
const follow_width = (event) => (wide.value = event.matches);
WIDE.addEventListener("change", follow_width);
onBeforeUnmount(() => WIDE.removeEventListener("change", follow_width));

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

	.bankbote-panes > .bankbote-pane,
	.bankbote-right > .bankbote-pane {
		max-height: calc(100vh - 14rem);
		overflow-y: auto;
	}
}

@media (min-width: 1600px) {
	.bankbote-panes.with-document {
		grid-template-columns: minmax(15rem, 0.6fr) minmax(24rem, 1fr) 0.5rem var(--bankbote-document-width, 46%);
		gap: var(--margin-md) var(--margin-sm);
	}

	.bankbote-middle {
		display: flex;
		flex-direction: column;
		gap: var(--margin-md);
		min-width: 0;
		max-height: calc(100vh - 14rem);
		overflow-y: auto;
	}

	.bankbote-middle > .bankbote-pane {
		flex: 0 0 auto;
		max-height: none;
		overflow: visible;
	}
}

.bankbote-divider {
	align-self: stretch;
	width: 0.5rem;
	border-radius: var(--border-radius-full);
	background: var(--border-color);
	cursor: col-resize;
	opacity: 0.5;
}

.bankbote-divider:hover,
.bankbote-divider:focus-visible {
	opacity: 1;
	outline: none;
	background: var(--primary-color);
}

.bankbote-open-document {
	align-self: stretch;
	text-align: left;
}

.bankbote-right {
	display: flex;
	flex-direction: column;
	gap: var(--margin-xs);
	min-width: 0;
}

.bankbote-switch {
	display: flex;
	gap: var(--margin-xs);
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
