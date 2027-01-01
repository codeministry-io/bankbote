<template>
	<section ref="pane" class="bankbote-pane bankbote-list" tabindex="-1" :aria-label="__('Not reconciled')">
		<div v-if="store.list_state === 'failed'" class="bankbote-empty" role="alert">
			<p>{{ __("The bank transactions could not be loaded.") }}</p>
			<button class="btn btn-default btn-xs" @click="store.load_rows({ start: 0 })">{{ __("Try again") }}</button>
		</div>
		<p v-else-if="!store.list" class="bankbote-empty">{{ __("Loading the bank transactions…") }}</p>
		<template v-else>
			<p v-if="store.list.total" class="bankbote-muted bankbote-total" :title="__('{0} bank transactions in this date range', [store.list.total])">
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
							:title="__('Mark bank transactions with their checkbox or the space bar to confirm several at once.')"
							@click.stop="store.toggle_mark(row.name)"
						/>
						<BrandIcon class="bankbote-row-icon" :icon="row.icon" size="xl" />
						<span class="bankbote-counterparty" :title="__('Counterparty: {0}', [fact_text(row.counterparty)])">
							{{ fact_text(row.counterparty) }}
						</span>
						<span class="bankbote-amount" :class="row.direction">
							{{ signed_money(row.unallocated, row.currency, row.direction) }}
						</span>
						<span class="bankbote-row-second">
							<span class="bankbote-text">
								<span class="bankbote-date">{{ date_text(row.date) }}</span>
								<template v-if="text_of(row)"> · {{ text_of(row) }}</template>
							</span>
							<span v-if="moved(row).label" class="bankbote-chip" :title="moved(row).label">{{ moved(row).label }}</span>
							<span
								v-if="row.has_proposal && row.state !== 'proposal'"
								class="bankbote-chip"
								:title="__('Proposal waiting')"
							>
								● {{ __("Proposal waiting") }}
							</span>
							<span
								v-if="row.text_not_searched"
								class="bankbote-chip"
								:title="__('The text is too long to search with the pattern of the settings; read it yourself before you choose.')"
							>
								⚠ {{ __("Text not searched") }}
							</span>
							<span v-if="symbol(row).sign" class="bankbote-symbol" :title="symbol(row).label" :aria-label="symbol(row).label">
								{{ symbol(row).sign }}
							</span>
						</span>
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
import { date_text, fact_text, is_known, sentence_text, signed_money } from "../format.js";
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

// A row kept in place after it moved says where it is now; the label is empty for a row of the open group.
function moved(row) {
	if (row.group === store.group) return { label: "" };
	if (row.group === null) return { label: __("Fully reconciled") };
	const group = store.groups.find((group) => group.code === row.group);
	return { label: group ? __("Now in: {0}", [__(group.label)]) : "" };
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

.bankbote-workbench .bankbote-list p.bankbote-total {
	margin: 0 0 var(--margin-xs);
	padding: 0 var(--padding-sm);
	overflow: hidden;
	white-space: nowrap;
	text-overflow: ellipsis;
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

/* Every row is the same two lines: the counterparty and the amount, below them the date and the text. The tile
of the icon stands beside both. */
.bankbote-row {
	display: grid;
	grid-template-columns: auto 32px minmax(0, 1fr) max-content;
	grid-template-areas:
		"mark icon name amount"
		"mark icon second second";
	gap: 0 6px;
	align-items: center;
	padding: 5px var(--padding-sm);
	border-radius: var(--border-radius-sm);
	font-size: var(--text-sm);
	line-height: 1.4;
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

.bankbote-row-icon {
	grid-area: icon;
}

.bankbote-counterparty {
	grid-area: name;
	min-width: 0;
	overflow: hidden;
	white-space: nowrap;
	text-overflow: ellipsis;
	color: var(--text-color);
	font-weight: var(--weight-medium);
}

.bankbote-row .bankbote-amount {
	grid-area: amount;
	text-align: right;
	white-space: nowrap;
}

.bankbote-amount.in {
	color: var(--green-600, var(--text-color));
}

/* The second line: the date and the text, and at its end what the row says about its state. A chip is cut
before it adds a line. */
.bankbote-row-second {
	grid-area: second;
	display: flex;
	gap: var(--margin-xs);
	align-items: center;
	min-width: 0;
	color: var(--text-muted);
	font-size: var(--text-xs);
}

.bankbote-text {
	flex: 1 1 auto;
	min-width: 0;
	overflow: hidden;
	white-space: nowrap;
	text-overflow: ellipsis;
}

.bankbote-row .bankbote-date {
	font-variant-numeric: tabular-nums;
}

.bankbote-row-second .bankbote-chip {
	flex: 0 1 auto;
	min-width: 0;
	max-width: 60%;
	overflow: hidden;
	text-overflow: ellipsis;
	line-height: 1.3;
}

.bankbote-symbol {
	flex: none;
	width: 1.25em;
	font-size: var(--text-sm);
	line-height: 1;
	text-align: center;
}

.bankbote-more {
	display: flex;
	gap: var(--margin-sm);
	align-items: center;
	padding: 0 var(--padding-sm) var(--padding-sm);
	font-size: var(--text-sm);
}
</style>
