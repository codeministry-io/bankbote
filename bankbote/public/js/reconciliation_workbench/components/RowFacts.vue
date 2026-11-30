<template>
	<div class="bankbote-facts">
		<div class="bankbote-facts-head">
			<span class="bankbote-muted">{{ date_text(row.date) }}</span>
			<strong class="bankbote-amount" :class="row.direction">
				{{ signed_money(row.amount, row.currency, row.direction) }}
			</strong>
			<strong>{{ fact_text(row.counterparty) }}</strong>
			<span class="bankbote-chip">{{ __(row.state_label) }}</span>
			<span v-if="row.possible_duplicate" class="bankbote-chip danger">{{ __("Possible duplicate") }}</span>
			<span v-if="row.payment_service" class="bankbote-chip">{{ __("Payment service") }}</span>
			<a class="bankbote-open" :href="link" target="_blank" rel="noopener">{{ row.name }}</a>
		</div>
		<dl class="bankbote-fact-list">
			<dt>{{ __("Description") }}</dt>
			<dd :class="{ unknown: !is_known(row.description) }">{{ fact_text(row.description) }}</dd>
			<dt>{{ __("Reference") }}</dt>
			<dd :class="{ unknown: !is_known(row.reference) }">{{ fact_text(row.reference) }}</dd>
			<dt>{{ __("IBAN") }}</dt>
			<dd :class="{ unknown: !is_known(row.iban) }">{{ fact_text(row.iban) }}</dd>
			<dt>{{ __("Bank Account") }}</dt>
			<dd>{{ row.bank_account }}</dd>
			<template v-if="row.state === 'partly'">
				<dt>{{ __("Reconciled so far") }}</dt>
				<dd>{{ money(row.allocated, row.currency) }}</dd>
				<dt>{{ __("Not reconciled") }}</dt>
				<dd>{{ money(row.unallocated, row.currency) }}</dd>
			</template>
			<dt>{{ __("Party suggested by ERPNext") }}</dt>
			<dd :class="{ unknown: !is_known(row.suggested_party) }">
				{{ suggested_party }}
				<span v-if="is_known(row.suggested_party)" class="bankbote-muted">
					{{ __("(shown only, never a reason)") }}
				</span>
			</dd>
			<template v-if="row.hold_note">
				<dt>{{ __("Note") }}</dt>
				<dd>{{ row.hold_note }}</dd>
			</template>
			<template v-if="row.reserved_by">
				<dt>{{ __("Reserved by draft") }}</dt>
				<dd>{{ row.reserved_doctype ? `${__(row.reserved_doctype)} ${row.reserved_by}` : row.reserved_by }}</dd>
			</template>
			<template v-if="detail.vouchers.length">
				<dt>{{ __("Vouchers") }}</dt>
				<dd>
					<div v-for="voucher in detail.vouchers" :key="voucher.doctype + voucher.name">
						<a :href="frappe.utils.get_form_link(voucher.doctype, voucher.name)" target="_blank" rel="noopener">
							{{ __(voucher.doctype) }} {{ voucher.name }}
						</a>
						{{ money(voucher.amount, row.currency) }}
						<span v-if="voucher.created_here" class="bankbote-muted">{{ __("created here") }}</span>
					</div>
				</dd>
			</template>
		</dl>
		<details class="bankbote-bank-data">
			<summary>{{ __("Bank data") }}</summary>
			<dl class="bankbote-fact-list">
				<dt>{{ __("Transaction ID") }}</dt>
				<dd :class="{ unknown: !is_known(row.transaction_id) }">{{ fact_text(row.transaction_id) }}</dd>
				<dt>{{ __("Transaction type") }}</dt>
				<dd :class="{ unknown: !is_known(row.transaction_type) }">{{ fact_text(row.transaction_type) }}</dd>
				<template v-for="field in row.fields" :key="field.fieldname">
					<dt>{{ __(field.label) }}</dt>
					<dd :class="{ unknown: !is_known(field.value) }">{{ fact_text(field.value) }}</dd>
				</template>
			</dl>
		</details>
	</div>
</template>

<script setup>
import { computed } from "vue";
import { date_text, fact_text, is_known, money, signed_money } from "../format.js";

const props = defineProps({ detail: { type: Object, required: true } });

const row = computed(() => props.detail.row);
const link = computed(() => frappe.utils.get_form_link("Bank Transaction", props.detail.row.name));
const suggested_party = computed(() => party_text(props.detail.row));

function party_text(row) {
	if (!is_known(row.suggested_party)) return fact_text(row.suggested_party);
	const type = is_known(row.suggested_party_type) ? `${__(row.suggested_party_type.value)} ` : "";
	return `${type}${row.suggested_party.value}`;
}
</script>

<style>
.bankbote-facts-head {
	display: flex;
	flex-wrap: wrap;
	gap: 2px var(--margin-sm);
	align-items: baseline;
	color: var(--heading-color);
}

.bankbote-facts-head .bankbote-amount {
	font-size: var(--text-lg);
}

.bankbote-open {
	margin-left: auto;
	font-size: var(--text-sm);
}

.bankbote-fact-list {
	display: grid;
	grid-template-columns: minmax(7rem, max-content) minmax(0, 1fr);
	gap: 2px var(--margin-md);
	margin: var(--margin-sm) 0 0;
	font-size: var(--text-sm);
}

.bankbote-fact-list dt {
	color: var(--text-muted);
	font-weight: var(--weight-regular);
}

.bankbote-fact-list dd {
	margin: 0;
	color: var(--text-color);
	overflow-wrap: anywhere;
}

.bankbote-fact-list dd.unknown {
	color: var(--text-muted);
	font-style: italic;
}

.bankbote-bank-data {
	margin-top: var(--margin-xs);
	font-size: var(--text-sm);
}

.bankbote-bank-data summary {
	color: var(--text-muted);
	cursor: pointer;
}
</style>
