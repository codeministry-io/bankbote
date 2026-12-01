<template>
	<section ref="pane" class="bankbote-pane bankbote-list" tabindex="-1" :aria-label="__('Not reconciled')">
		<div v-if="store.list_state === 'failed'" class="bankbote-empty" role="alert">
			<p>{{ __("The bank transactions could not be loaded.") }}</p>
			<button class="btn btn-default btn-xs" @click="store.load_rows({ start: 0 })">{{ __("Try again") }}</button>
		</div>
		<p v-else-if="!store.list" class="bankbote-empty">{{ __("Loading the bank transactions…") }}</p>
		<template v-else>
			<p v-if="store.list.total" class="bankbote-muted bankbote-total">
				{{ __("{0} bank transactions in this date range", [store.list.total]) }}
			</p>
			<p v-for="sentence in store.list.notes" :key="sentence.code" class="bankbote-notice" role="note">
				{{ sentence_text(sentence) }}
			</p>
			<p v-if="!waiting" class="bankbote-empty">
				{{ __("Nothing waiting: no bank transaction in this date range is waiting to be reconciled.") }}
			</p>
			<div v-for="group in store.groups" :key="group.code" class="bankbote-group">
				<button
					class="bankbote-group-head"
					:aria-expanded="is_open(group) ? 'true' : 'false'"
					:disabled="!group.count"
					@click="toggle(group)"
				>
					<span class="bankbote-caret" aria-hidden="true">{{ is_open(group) ? "▾" : "▸" }}</span>
					<span>{{ __(group.label) }}</span>
					<span class="bankbote-count">{{ group.count }}</span>
				</button>
				<ul v-if="is_open(group)" class="bankbote-rows" role="listbox" :aria-label="__(group.label)">
					<DropTarget
						v-for="row in store.rows"
						:key="row.name"
						tag="li"
						:ref="(element) => remember(row.name, element)"
						class="bankbote-row"
						:class="{ selected: row.name === store.selected, marked: store.marked.includes(row.name) }"
						role="option"
						:aria-selected="row.name === store.selected ? 'true' : 'false'"
						:tabindex="row.name === store.selected ? 0 : -1"
						@click="store.open(row.name, { focus: 'list' })"
						@dblclick="store.open(row.name, { focus: 'detail' })"
						@files="(files) => store.drop_files(files, row.name)"
					>
						<input
							type="checkbox"
							class="bankbote-mark"
							tabindex="-1"
							:checked="store.marked.includes(row.name)"
							:aria-label="__('Mark for bulk confirm')"
							@click.stop="store.toggle_mark(row.name)"
						/>
						<span class="bankbote-date">{{ date_text(row.date) }}</span>
						<span class="bankbote-amount" :class="row.direction">
							{{ signed_money(row.unallocated, row.currency, row.direction) }}
						</span>
						<span class="bankbote-symbol" :title="symbol(row).label" :aria-label="symbol(row).label">
							{{ symbol(row).sign }}
						</span>
						<span v-if="moved_to(row) || (row.has_proposal && row.state !== 'proposal')" class="bankbote-row-chips">
							<span v-if="moved_to(row)" class="bankbote-chip">{{ moved_to(row) }}</span>
							<span v-if="row.has_proposal && row.state !== 'proposal'" class="bankbote-chip">● {{ __("Proposal waiting") }}</span>
						</span>
						<span class="bankbote-name">
							<BrandIcon class="bankbote-row-icon" :icon="row.icon" />
							<span class="bankbote-counterparty" :title="__('Counterparty: {0}', [fact_text(row.counterparty)])">
								{{ fact_text(row.counterparty) }}
							</span>
						</span>
						<span class="bankbote-text">{{ shortened(text_of(row), 70) }}</span>
					</DropTarget>
				</ul>
				<div v-if="is_open(group) && store.has_more" class="bankbote-more">
					<button class="btn btn-default btn-xs" @click="store.load_more()">
						{{ __("Show the next {0}", [store.page_size]) }}
					</button>
					<span class="bankbote-label">{{ __("{0} of {1}", [store.rows.length, group.count]) }}</span>
				</div>
			</div>
		</template>
	</section>
</template>

<script setup>
import { computed, ref, watch, nextTick } from "vue";
import { useStore } from "../store.js";
import { date_text, fact_text, is_known, sentence_text, shortened, signed_money } from "../format.js";
import BrandIcon from "./BrandIcon.vue";
import DropTarget from "./DropTarget.vue";

const store = useStore();
const pane = ref(null);
const elements = {};

const waiting = computed(() => store.groups.some((group) => group.count > 0));

function is_open(group) {
	return group.code === store.group && !store.collapsed && group.count > 0;
}

function toggle(group) {
	if (group.code === store.group) {
		store.collapsed = !store.collapsed;
		return;
	}
	store.open_group(group.code);
}

// A row is a drop target, a component, whose root element is the row.
function remember(name, element) {
	const node = element && element.$el ? element.$el : element;
	if (node) elements[name] = node;
	else delete elements[name];
}

function text_of(row) {
	if (is_known(row.description)) return row.description.value;
	return is_known(row.reference) ? row.reference.value : "";
}

// The symbol only repeats the state the server gave the row, so it can be read at a glance.
function symbol(row) {
	if (row.possible_duplicate) return { sign: "⚠", label: __("Possible duplicate") };
	const signs = { proposal: "●", partly: "◐", reserved: "✎", held: "⏸" };
	return { sign: signs[row.state] || "", label: __(row.state_label) };
}

// A row kept in place after it moved, or one held or reserved with a proposal waiting, says so.
function moved_to(row) {
	if (row.group === store.group) return "";
	if (row.group === null) return __("Fully reconciled");
	const group = store.groups.find((group) => group.code === row.group);
	return group ? __("Now in: {0}", [__(group.label)]) : "";
}

// The selected row keeps the keyboard focus while the person moves through the list.
watch(
	() => [store.selected, store.focus, store.focus_request],
	async () => {
		await nextTick();
		if (store.focus !== "list" || is_typing()) return;
		const element = elements[store.selected];
		if (!element) {
			// With the group closed the list itself holds the keys, never the header clicked last.
			pane.value?.focus({ preventScroll: true });
			return;
		}
		element.scrollIntoView({ block: "nearest" });
		element.focus({ preventScroll: true });
	}
);

function is_typing() {
	return $(document.activeElement).is(
		"input:not([type=checkbox]):not([type=radio]), select, textarea, [contenteditable=true]"
	);
}
</script>

<style>
.bankbote-list {
	padding: var(--padding-sm);
	outline: none;
}

.bankbote-group + .bankbote-group {
	margin-top: 2px;
}

.bankbote-group-head {
	display: flex;
	align-items: center;
	gap: var(--margin-xs);
	width: 100%;
	padding: var(--padding-xs) var(--padding-sm);
	border: 0;
	border-radius: var(--border-radius-sm);
	background: none;
	color: var(--heading-color);
	font-weight: var(--weight-medium);
	font-size: var(--text-sm);
	text-align: left;
}

.bankbote-group-head:hover:not(:disabled) {
	background: var(--fg-hover-color);
}

.bankbote-group-head:disabled {
	color: var(--text-muted);
	font-weight: var(--weight-regular);
}

.bankbote-caret {
	width: 1em;
	color: var(--text-muted);
}

.bankbote-count {
	margin-left: auto;
	min-width: 1.75rem;
	padding: 0 6px;
	border-radius: var(--border-radius-full);
	background: var(--subtle-fg);
	color: var(--text-color);
	font-variant-numeric: tabular-nums;
	text-align: center;
}

.bankbote-rows {
	margin: 2px 0 var(--margin-sm);
	padding: 0;
	list-style: none;
}

.bankbote-row {
	display: grid;
	/* The name has a line of its own under date and amount, so it is never cut to a few letters. */
	grid-template-columns: auto 5rem minmax(0, 1fr) 1.25rem;
	grid-template-areas:
		"mark date amount symbol"
		". chips chips chips"
		". name name name"
		". text text text";
	gap: 0 var(--margin-xs);
	align-items: baseline;
	padding: 3px var(--padding-sm);
	border-radius: var(--border-radius-sm);
	font-size: var(--text-sm);
	cursor: pointer;
	outline: none;
}

.bankbote-row:hover {
	background: var(--fg-hover-color);
}

.bankbote-row.marked {
	background: var(--subtle-accent);
}

.bankbote-row.selected {
	background: var(--subtle-fg);
	box-shadow: inset 3px 0 0 var(--primary-color);
}

.bankbote-row:focus-visible {
	box-shadow: inset 3px 0 0 var(--primary-color), 0 0 0 2px var(--primary-color);
}

.bankbote-mark {
	grid-area: mark;
	margin: 0;
}

.bankbote-row .bankbote-date {
	grid-area: date;
	color: var(--text-muted);
	font-variant-numeric: tabular-nums;
}

.bankbote-row .bankbote-amount {
	grid-area: amount;
	text-align: right;
	white-space: nowrap;
}

.bankbote-amount.in {
	color: var(--green-600, var(--text-color));
}

.bankbote-symbol {
	grid-area: symbol;
	color: var(--text-muted);
	text-align: center;
}

.bankbote-row-chips {
	grid-area: chips;
	display: flex;
	flex-wrap: wrap;
	gap: 2px var(--margin-xs);
}

/* The icon is no taller than a line of text, so a row keeps its height. */
.bankbote-name {
	grid-area: name;
	display: flex;
	gap: var(--margin-xs);
	align-items: flex-start;
	min-width: 0;
}

.bankbote-row-icon {
	margin-top: 1px;
}

.bankbote-counterparty {
	flex: 1 1 auto;
	min-width: 0;
	display: -webkit-box;
	-webkit-line-clamp: 2;
	-webkit-box-orient: vertical;
	overflow: hidden;
	overflow-wrap: anywhere;
	color: var(--text-color);
	font-weight: var(--weight-medium);
}

.bankbote-text {
	grid-area: text;
	overflow: hidden;
	white-space: nowrap;
	text-overflow: ellipsis;
	color: var(--text-muted);
	font-size: var(--text-xs);
}

.bankbote-more {
	display: flex;
	gap: var(--margin-sm);
	align-items: center;
	padding: 0 var(--padding-sm) var(--padding-sm);
	font-size: var(--text-sm);
}
</style>
