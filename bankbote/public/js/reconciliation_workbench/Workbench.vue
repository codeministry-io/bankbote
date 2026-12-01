<template>
	<div class="bankbote-workbench" ref="root" @click="return_focus" @dragover="keep_the_page" @drop="keep_the_page">
		<p v-if="store.loading" class="bankbote-note">{{ __("Loading the workbench…") }}</p>
		<div v-else-if="store.failed" class="bankbote-empty" role="alert">
			<p>{{ __("The workbench could not be loaded. Reload the page; if that does not help, ask your administrator.") }}</p>
			<button class="btn btn-default btn-sm" @click="store.load()">{{ __("Reload") }}</button>
		</div>
		<SetupState v-else-if="!store.companies.length" />
		<template v-else>
			<WorkbenchHeader ref="header" />
			<div
				ref="panes"
				class="bankbote-panes"
				:class="{ resizing: store.resizing }"
				:style="columns"
			>
				<RowList />
				<PaneSeparator v-if="beside" :name="separators.left" :names="separators" :label="__('Width of the list')" />
				<!-- The booking and its preview share the middle column. With room for it the document stands beside
				them, wide enough to read; otherwise it opens large. -->
				<div class="bankbote-middle">
					<RowDetail ref="detail_pane" />
					<button
						v-if="!wide && store.documents.length"
						class="btn btn-default btn-xs bankbote-open-document"
						@click="store.toggle_document_focus()"
					>
						<kbd class="bankbote-key">v</kbd>
						{{ __("Show the document large ({0} files)", [store.documents.length]) }}
					</button>
					<CaptureForm v-if="store.capture_open" />
					<VoucherPreview v-else />
				</div>
				<PaneSeparator v-if="beside && wide" :name="separators.right" :names="separators" :label="__('Width of the document')" />
				<DocumentView v-if="wide" />
			</div>
			<!-- Over the foot of the panes, only while something is marked, so that marking moves nothing. -->
			<div v-if="store.marked.length" class="bankbote-bulkbar" role="region" :aria-label="__('Bulk confirm')">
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
			</div>
			<DocumentFocus v-if="store.document_focus" />
		</template>
	</div>
</template>

<script setup>
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { useStore, BULK_LIMIT } from "./store.js";
import { bind_keys } from "./keyboard.js";
import { bulk_confirm } from "./bulk.js";
import { copy_row } from "./copying.js";
import { carries_files } from "./capture_drop.js";
import { NARROW, SEPARATOR_WIDTH, WIDE as WIDE_SEPARATORS, pane_columns } from "./layout.js";
import SetupState from "./components/SetupState.vue";
import WorkbenchHeader from "./components/WorkbenchHeader.vue";
import RowList from "./components/RowList.vue";
import RowDetail from "./components/RowDetail.vue";
import VoucherPreview from "./components/VoucherPreview.vue";
import CaptureForm from "./components/CaptureForm.vue";
import DocumentView from "./components/DocumentView.vue";
import DocumentFocus from "./components/DocumentFocus.vue";
import PaneSeparator from "./components/PaneSeparator.vue";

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
	if (store.selected && target.closest(".bankbote-middle, .bankbote-document")) store.focus = "detail";
	if (target.closest(".bankbote-list")) store.focus = "list";
	store.focus_pane();
}

// From this width the document has a column of its own beside the booking; below, the person switches.
const WIDE = window.matchMedia("(min-width: 1600px)");
// From this width the panes stand beside each other, with a separator between each two; below, they stack.
const BESIDE = window.matchMedia("(min-width: 1280px)");
const panes = ref(null);
const wide = ref(WIDE.matches);
const beside = ref(BESIDE.matches);
const follow_wide = (event) => (wide.value = event.matches);
const follow_beside = (event) => (beside.value = event.matches);
WIDE.addEventListener("change", follow_wide);
BESIDE.addEventListener("change", follow_beside);

const separators = computed(() => (wide.value ? WIDE_SEPARATORS : NARROW));

// The width of the panes as the browser lays them out, and where they start on the page; the columns are computed
// from the width, so that no pane gets narrower than it can be read, whatever the browser remembered, and the
// panes end at the foot of the window wherever the header ends.
const root = ref(null);
const width = ref(0);
const top = ref(0);
const watcher = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(() => measure());

function measure() {
	if (!panes.value) return;
	const box = panes.value.getBoundingClientRect();
	width.value = box.width;
	top.value = Math.round(box.top + window.scrollY);
}

watch(panes, (element, before) => {
	if (before) watcher?.unobserve(before);
	if (element) watcher?.observe(element);
	measure();
});

// The header grows when it has notices to show, and the panes move down with it.
watch(root, (element) => element && watcher?.observe(element));

const columns = computed(() => {
	const height = top.value ? { "--bankbote-pane-height": `calc(100vh - ${top.value}px - var(--padding-md))` } : {};
	if (!beside.value) return height;
	const room = `${SEPARATOR_WIDTH}px`;
	const shares = store.pane_widths;
	const { left, right } = separators.value;
	// Until the page is measured, the shares themselves.
	if (!width.value) {
		const outer = right ? ` ${room} ${shares[right]}%` : "";
		return { ...height, gridTemplateColumns: `${shares[left]}% ${room} minmax(0, 1fr)${outer}` };
	}
	const widths = pane_columns(width.value, shares, separators.value);
	const outer = right ? ` ${room} ${widths.right}px` : "";
	return { ...height, gridTemplateColumns: `${widths.left}px ${room} minmax(0, 1fr)${outer}` };
});

onBeforeUnmount(() => {
	WIDE.removeEventListener("change", follow_wide);
	BESIDE.removeEventListener("change", follow_beside);
	watcher?.disconnect();
});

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

/* What is done with the marked bank transactions floats over the foot of the panes. */
.bankbote-bulkbar {
	position: fixed;
	bottom: var(--margin-lg);
	left: 50%;
	z-index: 20;
	display: flex;
	flex-wrap: wrap;
	gap: var(--margin-xs) var(--margin-sm);
	align-items: center;
	max-width: calc(100vw - 2 * var(--margin-lg));
	padding: var(--padding-xs) var(--padding-md);
	transform: translateX(-50%);
	border: 1px solid var(--border-color);
	border-radius: var(--border-radius-lg, var(--border-radius));
	background: var(--fg-color);
	box-shadow: var(--shadow-lg, var(--shadow-base));
	font-size: var(--text-sm);
}

.bankbote-panes {
	display: grid;
	grid-template-columns: minmax(0, 1fr);
	gap: var(--margin-md);
	margin-top: var(--margin-sm);
}

.bankbote-middle {
	display: flex;
	flex-direction: column;
	gap: var(--margin-sm);
	min-width: 0;
}

.bankbote-middle > .bankbote-pane {
	flex: 0 0 auto;
}

/* Beside each other: the list and the booking with its preview, and with room for it the document, each two
with a separator between them, which takes the place of a gap. The widths of the columns are set on the element,
and the panes end at the foot of the window. */
@media (min-width: 1280px) {
	.bankbote-panes {
		grid-template-columns: 32% 14px minmax(0, 1fr);
		gap: var(--margin-md) 0;
		align-items: start;
	}

	.bankbote-panes > .bankbote-pane,
	.bankbote-panes > .bankbote-middle {
		max-height: var(--bankbote-pane-height, calc(100vh - 10rem));
		overflow-y: auto;
	}
}

/* While a separator is dragged nothing is selected and the frame of a document takes no pointer. */
.bankbote-panes.resizing {
	cursor: col-resize;
	user-select: none;
}

.bankbote-panes.resizing iframe {
	pointer-events: none;
}

.bankbote-open-document {
	align-self: flex-start;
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
