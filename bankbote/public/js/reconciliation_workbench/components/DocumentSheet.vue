<template>
	<article class="bankbote-sheet" :aria-label="__('Data of the document')">
		<header class="bankbote-sheet-head">
			<h5 class="bankbote-sheet-title">
				{{ title }}
				<span v-if="document_data.number" class="bankbote-sheet-number">{{ document_data.number }}</span>
				<span v-if="document_data.issue_date" class="bankbote-sheet-date">
					{{ __("of {0}", [date_text(document_data.issue_date)]) }}
				</span>
			</h5>
			<dl v-if="head_facts.length" class="bankbote-sheet-meta">
				<template v-for="entry in head_facts" :key="entry.label">
					<dt>{{ entry.label }}</dt>
					<dd>{{ entry.value }}</dd>
				</template>
				<template v-for="(data_preceding, index) in document_data.preceding" :key="index">
					<dt>{{ __("Preceding invoice") }}</dt>
					<dd>
						{{ data_preceding.number }}
						<template v-if="data_preceding.date">{{ __("of {0}", [date_text(data_preceding.date)]) }}</template>
					</dd>
				</template>
			</dl>
		</header>

		<section v-if="parties.length" class="bankbote-sheet-parties" :aria-label="__('Seller and buyer')">
			<div v-for="{ role, data_party } in parties" :key="role" class="bankbote-sheet-party">
				<h6 class="bankbote-sheet-label">{{ role }}</h6>
				<p class="bankbote-sheet-name">{{ data_party.name || "–" }}</p>
				<p v-if="data_party.trade_name" class="bankbote-sheet-line">{{ data_party.trade_name }}</p>
				<p v-for="(line, index) in data_party.address" :key="index" class="bankbote-sheet-line">{{ line }}</p>
				<p v-if="data_party.country" class="bankbote-sheet-line" :title="__('Country code {0}', [data_party.country])">
					{{ data_party.country_name || data_party.country }}
				</p>
				<dl class="bankbote-sheet-ids">
					<template v-for="id in party_ids(data_party)" :key="id.label + id.value">
						<dt>{{ id.label }}</dt>
						<dd :title="id.scheme ? __('Scheme {0}', [id.scheme]) : ''">{{ id.value }}</dd>
					</template>
				</dl>
			</div>
		</section>

		<section v-if="document_data.lines.length" class="bankbote-sheet-block">
			<div class="bankbote-sheet-scroll">
				<table class="bankbote-sheet-table">
					<caption class="bankbote-sheet-caption">{{ __("Lines of the document") }}</caption>
					<thead>
						<tr>
							<th scope="col" class="bankbote-sheet-pos">{{ __("Line") }}</th>
							<th scope="col">{{ __("Item") }}</th>
							<th scope="col" class="bankbote-sheet-num">{{ __("Quantity") }}</th>
							<th scope="col" class="bankbote-sheet-num">{{ __("Unit price") }}</th>
							<th scope="col" class="bankbote-sheet-num">{{ __("VAT") }}</th>
							<th scope="col" class="bankbote-sheet-num">{{ __("Net amount") }}</th>
						</tr>
					</thead>
					<tbody>
						<template v-for="(data_line, index) in document_data.lines" :key="index">
						<tr>
							<td class="bankbote-sheet-pos">{{ data_line.position || index + 1 }}</td>
							<td class="bankbote-sheet-item">
								<span class="bankbote-sheet-strong">{{ data_line.item || data_line.description || "–" }}</span>
								<span v-if="data_line.item && data_line.description" class="bankbote-sheet-sub">
									<ClampedText :value="data_line.description" />
								</span>
								<span v-if="data_line.seller_item_id" class="bankbote-sheet-sub">
									{{ __("Article no. {0}", [data_line.seller_item_id]) }}
								</span>
								<span v-if="data_line.buyer_item_id" class="bankbote-sheet-sub">
									{{ __("Your article no. {0}", [data_line.buyer_item_id]) }}
								</span>
								<span v-if="data_line.note" class="bankbote-sheet-sub">{{ data_line.note }}</span>
							</td>
							<td class="bankbote-sheet-num">
								{{ quantity_text(data_line.quantity) }}
								<span v-if="data_line.unit_word || data_line.unit" class="bankbote-sheet-unit">
									{{ data_line.unit_word ? __(data_line.unit_word) : data_line.unit }}
								</span>
							</td>
							<td class="bankbote-sheet-num">
								{{ money(data_line.unit_price, document_data.currency) }}
								<span v-if="per(data_line.price_base_quantity)" class="bankbote-sheet-unit">
									{{ __("per {0}", [quantity_text(data_line.price_base_quantity)]) }}
								</span>
							</td>
							<td class="bankbote-sheet-num">
								<template v-if="data_line.vat_rate">{{ percent(data_line.vat_rate) }}</template>
								<span v-if="shows_category(data_line.vat_category)" class="bankbote-sheet-unit bankbote-sheet-category">
									{{ data_line.vat_category_word ? __(data_line.vat_category_word) : data_line.vat_category }}
								</span>
							</td>
							<td class="bankbote-sheet-num bankbote-sheet-strong">{{ money(data_line.line_net, document_data.currency) }}</td>
						</tr>
						<tr
							v-if="data_line.adjustments.length"
							class="bankbote-sheet-adjustment"
						>
							<td></td>
							<td colspan="5">
								<span v-for="(data_adjustment, at) in data_line.adjustments" :key="at" class="bankbote-sheet-adjust-line">
									<span>{{ adjustment_text(data_adjustment) }}</span>
									<span class="bankbote-sheet-num">{{ signed(data_adjustment) }}</span>
								</span>
							</td>
						</tr>
						</template>
					</tbody>
				</table>
			</div>
		</section>

		<section v-if="document_data.adjustments.length" class="bankbote-sheet-block">
			<div class="bankbote-sheet-scroll">
				<table class="bankbote-sheet-table">
					<caption class="bankbote-sheet-caption">{{ __("Allowances and charges") }}</caption>
					<thead>
						<tr>
							<th scope="col">{{ __("Description") }}</th>
							<th scope="col" class="bankbote-sheet-num">{{ __("VAT") }}</th>
							<th scope="col" class="bankbote-sheet-num">{{ __("Amount") }}</th>
						</tr>
					</thead>
					<tbody>
						<tr v-for="(data_adjustment, index) in document_data.adjustments" :key="index">
							<td>{{ adjustment_text(data_adjustment) }}</td>
							<td class="bankbote-sheet-num">
								<template v-if="data_adjustment.vat_rate">{{ percent(data_adjustment.vat_rate) }}</template>
								<span v-if="shows_category(data_adjustment.vat_category)" class="bankbote-sheet-unit bankbote-sheet-category">
									{{ data_adjustment.vat_category_word ? __(data_adjustment.vat_category_word) : data_adjustment.vat_category }}
								</span>
							</td>
							<td class="bankbote-sheet-num bankbote-sheet-strong">{{ signed(data_adjustment) }}</td>
						</tr>
					</tbody>
				</table>
			</div>
		</section>

		<div v-if="document_data.vat.length || totals.length" class="bankbote-sheet-summary">
			<div v-if="document_data.vat.length" class="bankbote-sheet-scroll">
				<table class="bankbote-sheet-table">
					<caption class="bankbote-sheet-caption">{{ __("VAT breakdown") }}</caption>
					<thead>
						<tr>
							<th scope="col">{{ __("Category") }}</th>
							<th scope="col" class="bankbote-sheet-num">{{ __("Rate") }}</th>
							<th scope="col" class="bankbote-sheet-num">{{ __("Taxable amount") }}</th>
							<th scope="col" class="bankbote-sheet-num">{{ __("VAT amount") }}</th>
						</tr>
					</thead>
					<tbody>
						<tr v-for="(data_vat, index) in document_data.vat" :key="index">
							<td>
								<span v-if="data_vat.category_word">{{ __(data_vat.category_word) }}</span>
								<span v-else-if="data_vat.description">{{ data_vat.description }}</span>
								<span v-if="data_vat.category && !data_vat.category_word" class="bankbote-sheet-unit">{{ data_vat.category }}</span>
								<span v-if="data_vat.exemption_reason || data_vat.exemption_code" class="bankbote-sheet-sub">
									{{ [data_vat.exemption_reason, data_vat.exemption_code].filter(Boolean).join(" · ") }}
								</span>
							</td>
							<td class="bankbote-sheet-num">{{ data_vat.rate ? percent(data_vat.rate) : "" }}</td>
							<td class="bankbote-sheet-num">{{ money(data_vat.taxable_amount, document_data.currency) }}</td>
							<td class="bankbote-sheet-num">{{ money(data_vat.tax_amount, document_data.currency) }}</td>
						</tr>
					</tbody>
				</table>
			</div>
			<dl v-if="totals.length" class="bankbote-sheet-totals">
				<template v-for="total in totals" :key="total.label">
					<dt :class="{ strong: total.strong, 'bankbote-sheet-included': total.included }">{{ total.label }}</dt>
					<dd class="bankbote-sheet-num" :class="{ strong: total.strong, 'bankbote-sheet-included': total.included }">{{ total.value }}</dd>
				</template>
			</dl>
		</div>

		<section v-if="payment_rows.length || has_payment_details" class="bankbote-sheet-block">
			<h6 class="bankbote-sheet-label">{{ __("Payment") }}</h6>
			<dl class="bankbote-sheet-meta">
				<template v-for="entry in payment_rows" :key="entry.label">
					<dt>{{ entry.label }}</dt>
					<dd>
						<ClampedText v-if="entry.lines" :value="entry.value" />
						<template v-else>{{ entry.value }}</template>
					</dd>
				</template>
				<template v-for="(data_discount, index) in discounts" :key="`discount-${index}`">
					<dt>{{ __("Early payment discount") }}</dt>
					<dd>{{ discount_text(data_discount) }}</dd>
				</template>
			</dl>
			<div v-for="(data_account, index) in accounts" :key="`account-${index}`" class="bankbote-sheet-account">
				<h6 class="bankbote-sheet-sublabel">{{ __("Pay to") }}</h6>
				<dl class="bankbote-sheet-meta">
					<template v-if="data_account.iban">
						<dt>{{ __("IBAN") }}</dt>
						<dd class="bankbote-iban">{{ data_account.iban }}</dd>
					</template>
					<template v-if="data_account.account">
						<dt>{{ __("Account") }}</dt>
						<dd>{{ data_account.account }}</dd>
					</template>
					<template v-if="data_account.bic">
						<dt>{{ __("BIC") }}</dt>
						<dd>{{ data_account.bic }}</dd>
					</template>
					<template v-if="data_account.holder">
						<dt>{{ __("Account holder") }}</dt>
						<dd>{{ data_account.holder }}</dd>
					</template>
					<template v-if="data_account.bank">
						<dt>{{ __("Bank name") }}</dt>
						<dd>{{ data_account.bank }}</dd>
					</template>
				</dl>
			</div>
			<div v-if="direct_debit" class="bankbote-sheet-account">
				<h6 class="bankbote-sheet-sublabel">{{ __("Direct debit") }}</h6>
				<dl class="bankbote-sheet-meta">
					<template v-for="entry in debit_rows(direct_debit)" :key="entry.label">
						<dt>{{ entry.label }}</dt>
						<dd :class="{ 'bankbote-iban': entry.iban }">{{ entry.value }}</dd>
					</template>
				</dl>
			</div>
		</section>

		<section v-if="document_data.notes.length" class="bankbote-sheet-block">
			<h6 class="bankbote-sheet-label">{{ __("Notes") }}</h6>
			<p v-for="(note, index) in document_data.notes" :key="index" class="bankbote-sheet-note">
				<ClampedText :value="note" />
			</p>
		</section>
	</article>
</template>

<script setup>
import { computed } from "vue";
import { date_text, money, percent, quantity_text } from "../format.js";
import { scheme_word, shows_category, split_scheme } from "../data_view.js";
import ClampedText from "./ClampedText.vue";

const props = defineProps({ document_data: { type: Object, required: true } });

const currency = computed(() => props.document_data.currency);
const payment = computed(() => props.document_data.payment);

const title = computed(() => {
	const document_data = props.document_data;
	if (document_data.type) return __(document_data.type);
	return document_data.type_code ? __("Document of type {0}", [document_data.type_code]) : __("Document");
});

// Only what the document gives: a line without a value is left out, with no placeholder in its place.
function facts(pairs) {
	return pairs.filter((pair) => pair.value);
}

const head_facts = computed(() => {
	const document_data = props.document_data;
	const period =
		document_data.period_start && document_data.period_end
			? `${date_text(document_data.period_start)} – ${date_text(document_data.period_end)}`
			: date_text(document_data.period_start || document_data.period_end);
	return facts([
		{ label: __("Posting date"), value: date_text(document_data.posting_date) },
		{ label: __("Delivery date"), value: date_text(document_data.delivery_date) },
		{ label: __("Billing period"), value: period },
		{ label: __("Currency"), value: document_data.currency },
		{ label: __("Buyer reference"), value: document_data.buyer_reference },
		{ label: __("Order reference"), value: document_data.order_reference },
		{ label: __("Sales order reference"), value: document_data.sales_order_reference },
		{ label: __("Contract reference"), value: document_data.contract_reference },
		{ label: __("Project reference"), value: document_data.project_reference },
	]);
});

const parties = computed(() => {
	const document_data = props.document_data;
	return [
		{ role: __("Seller"), data_party: document_data.seller },
		{ role: __("Buyer"), data_party: document_data.buyer },
		{ role: __("Payee"), data_party: document_data.payee },
	].filter((party) => party.data_party);
});

// An identifier without its scheme prefix; the scheme is its tooltip, or a word where the code list names one.
function scheme_of(text) {
	const { scheme, value } = split_scheme(text);
	const word = scheme_word(scheme);
	return { value, scheme, word };
}

function identity(label, text) {
	const { value, scheme, word } = scheme_of(text);
	return { label: word || label, value, scheme };
}

function party_ids(data_party) {
	const identifiers = data_party.identifiers;
	return facts([
		{ label: __("VAT ID"), value: data_party.vat_id },
		{ label: __("Tax number"), value: data_party.tax_number },
		identity(__("Registration"), data_party.legal_id),
		...identifiers.map((text) => identity(__("Identifier"), text)),
		{ label: __("Contact"), value: data_party.contact_name },
		{ label: __("Phone"), value: data_party.phone },
		{ label: __("Email"), value: data_party.email },
	]);
}

// The totals the document gives; the two amounts that matter in bold.
const totals = computed(() => {
	const document_data = props.document_data;
	const data_totals = document_data.totals;
	if (!data_totals) return [];
	const shown = (text) => (text ? money(text, currency.value) : "");
	return facts([
		{ label: __("Total of the lines"), value: shown(data_totals.lines_net) },
		{ label: __("Allowances"), value: shown(data_totals.allowances) },
		{ label: __("Charges"), value: shown(data_totals.charges) },
		{ label: __("Net amount"), value: shown(data_totals.net) },
		// Already inside the net amount, so they are shown as information and never subtracted again.
		{ label: __("Included line discounts"), value: shown(data_totals.line_allowances), included: true },
		{ label: __("Included line charges"), value: shown(data_totals.line_charges), included: true },
		{ label: __("VAT"), value: shown(data_totals.vat) },
		{ label: __("Rounding"), value: shown(data_totals.rounding) },
		{ label: __("Gross amount"), value: shown(data_totals.gross), strong: true },
		{ label: __("Prepaid"), value: shown(data_totals.prepaid) },
		{
			label: document_data.source === "posted_document" ? __("Outstanding amount") : __("Amount due"),
			value: shown(data_totals.due),
			strong: true,
		},
	]);
});

function of_payment(read, empty) {
	return computed(() => {
		const data_payment = payment.value;
		return data_payment ? read(data_payment) : empty;
	});
}

const discounts = of_payment((data_payment) => data_payment.discounts, []);
const accounts = of_payment((data_payment) => data_payment.credit_transfers, []);
const direct_debit = of_payment((data_payment) => data_payment.direct_debit, null);
const has_payment_details = computed(() => discounts.value.length > 0 || accounts.value.length > 0 || Boolean(direct_debit.value));

const payment_rows = computed(() => {
	const data_payment = payment.value;
	if (!data_payment) return [];
	const means = data_payment.means ? __(data_payment.means) : data_payment.means_code;
	return facts([
		{ label: __("Payment means"), value: [means, data_payment.means_text].filter(Boolean).join(" · ") },
		{ label: __("Payment reference"), value: data_payment.reference },
		{ label: __("Payment terms"), value: data_payment.terms, lines: true },
		{ label: __("Due date"), value: date_text(data_payment.due_date) },
	]);
});

function debit_rows(data_debit) {
	return facts([
		{ label: __("Mandate"), value: data_debit.mandate },
		{ label: __("Creditor identifier"), value: data_debit.creditor_id },
		{ label: __("Debited account"), value: data_debit.debited_account, iban: true },
	]);
}

function per(quantity) {
	return quantity !== "" && Number(quantity) !== 1;
}

// An allowance or a charge in words: its kind, its reason and, when the document gives it, how it came about.
function adjustment_text(data_adjustment) {
	const kind = data_adjustment.charge ? __("Charge") : __("Allowance");
	const reason = [data_adjustment.reason, data_adjustment.reason_code].filter(Boolean).join(" · ");
	const text = [kind, reason].filter(Boolean).join(": ");
	if (!data_adjustment.percent) return text;
	const base = data_adjustment.base_amount ? money(data_adjustment.base_amount, currency.value) : "";
	return `${text} (${base ? __("{0} of {1}", [percent(data_adjustment.percent), base]) : percent(data_adjustment.percent)})`;
}

function signed(data_adjustment) {
	return `${data_adjustment.charge ? "+" : "−"} ${money(data_adjustment.amount, currency.value)}`;
}

function discount_text(data_discount) {
	const what = data_discount.percent ? percent(data_discount.percent) : money(data_discount.amount, currency.value);
	let text = what;
	if (data_discount.days) text = __("{0} if paid within {1} days", [what, data_discount.days]);
	else if (data_discount.until) text = __("{0} if paid until {1}", [what, date_text(data_discount.until)]);
	return data_discount.base_amount
		? `${text} (${__("on {0}", [money(data_discount.base_amount, currency.value)])})`
		: text;
}
</script>

<style>
/* A sheet in the colours of the page: a card with a quiet border, numbers right-aligned in tabular figures. */
.bankbote-sheet {
	container-type: inline-size;
	display: flex;
	flex-direction: column;
	gap: var(--margin-md);
	padding: var(--padding-md);
	border: 1px solid var(--border-color);
	border-radius: var(--border-radius-sm);
	background: var(--card-bg, var(--bg-color));
	color: var(--text-color);
	font-size: var(--text-sm);
	line-height: 1.45;
}

.bankbote-sheet-head {
	display: flex;
	flex-direction: column;
	gap: var(--margin-sm);
}

.bankbote-sheet-title {
	display: flex;
	flex-wrap: wrap;
	gap: var(--margin-xs) var(--margin-sm);
	align-items: baseline;
	margin: 0;
	font-size: var(--text-xl);
	color: var(--heading-color);
}

.bankbote-sheet-date {
	font-size: var(--text-md);
	font-weight: var(--weight-regular);
	color: var(--text-color);
}

.bankbote-sheet-number {
	font-weight: var(--weight-regular);
	color: var(--text-muted);
	overflow-wrap: anywhere;
}

.bankbote-sheet-meta {
	display: grid;
	grid-template-columns: minmax(7rem, max-content) minmax(0, 1fr);
	gap: 2px var(--margin-md);
	margin: 0;
}

.bankbote-sheet-meta dt,
.bankbote-sheet-ids dt {
	color: var(--text-muted);
	font-weight: var(--weight-regular);
}

.bankbote-sheet-meta dd,
.bankbote-sheet-ids dd {
	margin: 0;
	overflow-wrap: anywhere;
}

.bankbote-sheet-meta dd.lines {
	white-space: pre-line;
}

.bankbote-sheet-parties {
	display: grid;
	grid-template-columns: repeat(auto-fit, minmax(14rem, 1fr));
	gap: var(--margin-md);
}

.bankbote-sheet-party p {
	margin: 0;
	overflow-wrap: anywhere;
}

.bankbote-sheet-name {
	font-weight: var(--weight-semibold);
	color: var(--heading-color);
}

.bankbote-sheet-ids {
	display: grid;
	grid-template-columns: minmax(5rem, max-content) minmax(0, 1fr);
	gap: 1px var(--margin-sm);
	margin: var(--margin-xs) 0 0;
	font-size: var(--text-xs);
}

.bankbote-sheet-label,
.bankbote-sheet-sublabel {
	margin: 0 0 var(--margin-xs);
	font-size: var(--text-xs);
	font-weight: var(--weight-semibold);
	letter-spacing: 0.04em;
	text-transform: uppercase;
	color: var(--text-muted);
}

.bankbote-sheet-sublabel {
	margin-top: var(--margin-sm);
}

.bankbote-sheet-scroll {
	overflow-x: auto;
}

.bankbote-sheet-table {
	width: 100%;
	border-collapse: collapse;
}

.bankbote-sheet-caption {
	padding: 0 0 var(--padding-xs);
	caption-side: top;
	text-align: left;
	font-size: var(--text-xs);
	font-weight: var(--weight-semibold);
	letter-spacing: 0.04em;
	text-transform: uppercase;
	color: var(--text-muted);
}

.bankbote-sheet-table th,
.bankbote-sheet-table td {
	padding: 4px var(--padding-xs);
	border-bottom: 1px solid var(--border-color);
	vertical-align: top;
	text-align: left;
}

.bankbote-sheet-table thead th {
	border-bottom-color: var(--gray-500, var(--border-color));
	color: var(--text-muted);
	font-weight: var(--weight-regular);
	white-space: normal;
	hyphens: auto;
}

.bankbote-sheet-table .bankbote-sheet-num,
.bankbote-sheet-totals .bankbote-sheet-num {
	text-align: right;
	white-space: nowrap;
	font-variant-numeric: tabular-nums;
}

.bankbote-sheet-pos {
	width: 2.5rem;
	color: var(--text-muted);
}

.bankbote-sheet-item {
	overflow-wrap: anywhere;
}

.bankbote-sheet-item > span,
.bankbote-sheet-table td > span.bankbote-sheet-sub {
	display: block;
}

.bankbote-sheet-table tr:has(+ .bankbote-sheet-adjustment) td {
	border-bottom: 0;
}

.bankbote-sheet-adjustment td {
	padding-top: 0;
	color: var(--text-muted);
	font-size: var(--text-sm);
}

.bankbote-sheet-adjust-line {
	display: flex;
	justify-content: space-between;
	gap: var(--margin-md);
}

.bankbote-sheet-totals .bankbote-sheet-included {
	color: var(--text-muted);
	font-size: var(--text-sm);
	font-style: italic;
}

.bankbote-sheet-strong {
	font-weight: var(--weight-semibold);
}

.bankbote-sheet-sub {
	color: var(--text-muted);
	font-size: var(--text-xs);
}

.bankbote-sheet-category {
	display: block;
	max-width: 9rem;
	margin: 0 0 0 auto;
	white-space: normal;
	text-align: right;
}

.bankbote-sheet-unit {
	margin-left: 0.25em;
	color: var(--text-muted);
	font-size: var(--text-xs);
}

/* The breakdown of the VAT beside the totals where both fit whole, otherwise the totals below it: an amount
is never cut. */
.bankbote-sheet-summary {
	display: flex;
	flex-wrap: wrap;
	gap: var(--margin-md);
	align-items: flex-start;
}

.bankbote-sheet-summary > .bankbote-sheet-scroll {
	flex: 1 1 26rem;
	min-width: 0;
}

.bankbote-sheet-summary > .bankbote-sheet-totals {
	flex: 1 0 15rem;
}

.bankbote-sheet-totals {
	display: grid;
	grid-template-columns: minmax(0, 1fr) max-content;
	gap: 3px var(--margin-md);
	margin: 0;
	padding: var(--padding-sm);
	border-radius: var(--border-radius-sm);
	background: var(--subtle-fg);
}

.bankbote-sheet-totals dt {
	color: var(--text-muted);
	font-weight: var(--weight-regular);
}

.bankbote-sheet-totals dd {
	margin: 0;
}

.bankbote-sheet-totals .strong {
	color: var(--heading-color);
	font-size: var(--text-md);
	font-weight: var(--weight-semibold);
}

.bankbote-sheet-account {
	margin-top: var(--margin-xs);
}

/* In a narrow pane the tables leave out the number of the line, which their order gives, put the unit below
its figure and set their headings smaller, so that the description keeps room to be read. */
@container (max-width: 30rem) {
	.bankbote-sheet-table .bankbote-sheet-pos {
		display: none;
	}

	.bankbote-sheet-table .bankbote-sheet-unit {
		display: block;
		margin-left: 0;
	}

	.bankbote-sheet-table thead th {
		font-size: var(--text-xs);
	}

	.bankbote-sheet-table th,
	.bankbote-sheet-table td {
		padding-right: 4px;
		padding-left: 4px;
	}
}

.bankbote-sheet-note {
	margin: 0 0 var(--margin-xs);
	white-space: pre-line;
	overflow-wrap: anywhere;
}
</style>
