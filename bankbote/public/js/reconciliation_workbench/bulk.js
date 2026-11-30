// Bulk confirm: the marked bank transactions get one kind of voucher each, the person sees every voucher's
// lines summed per account and the list of transactions, confirms once, and then reads for each transaction
// whether it was posted or skipped, and why. The server checks and posts each one on its own.
import { BULK_LIMIT, COUNTER_ACCOUNT_EXCLUDED } from "./store.js";
import { add_amounts, date_text, fact_text, is_zero, money, signed_money } from "./format.js";

const KINDS = {
	bank_fee: { kind: "bank_fee", label: () => __("Bank fee") },
	transfer_leg: { kind: "transfer_leg", label: () => __("Transfer leg") },
	counter_account: { kind: "bank_entry", label: () => __("Counter account") },
};

const escape = (text) => frappe.utils.escape_html(String(text ?? ""));

function ask_account(store) {
	return new Promise((resolve) => {
		const dialog = new frappe.ui.Dialog({
			title: __("Counter account for the marked bank transactions"),
			fields: [
				{
					fieldtype: "Link",
					fieldname: "account",
					label: __("Counter account"),
					options: "Account",
					reqd: 1,
					get_query: () => ({
						filters: {
							company: store.company,
							is_group: 0,
							disabled: 0,
							account_type: ["not in", COUNTER_ACCOUNT_EXCLUDED],
						},
					}),
				},
			],
			primary_action_label: __("Show the vouchers"),
			primary_action: ({ account }) => {
				dialog.hide();
				resolve(account);
			},
		});
		dialog.onhide = () => resolve(null);
		dialog.show();
	});
}

// The lines of all vouchers per account and currency, summed exactly, for the person to compare.
function sums(entries) {
	const accounts = new Map();
	for (const { detail, preview } of entries) {
		for (const line of preview.lines) {
			const key = `${line.account}\u0000${detail.row.currency}`;
			const sum = accounts.get(key) || { account: line.account, currency: detail.row.currency, debit: [], credit: [] };
			sum.debit.push(line.debit);
			sum.credit.push(line.credit);
			accounts.set(key, sum);
		}
	}
	return [...accounts.values()].map((sum) => ({ ...sum, debit: add_amounts(sum.debit), credit: add_amounts(sum.credit) }));
}

function row_line(detail) {
	const row = detail.row;
	return `${escape(date_text(row.date))} · ${escape(signed_money(row.unallocated, row.currency, row.direction))} · ${escape(fact_text(row.counterparty))}`;
}

function summary_html(postable, refused) {
	const accounts = sums(postable)
		.map(
			(sum) => `<tr><td>${escape(sum.account)}</td>
				<td class="number">${is_zero(sum.debit) ? "" : escape(money(sum.debit, sum.currency))}</td>
				<td class="number">${is_zero(sum.credit) ? "" : escape(money(sum.credit, sum.currency))}</td></tr>`
		)
		.join("");
	const rows = postable.map(({ detail }) => `<li>${row_line(detail)}</li>`).join("");
	const skipped = refused
		.map(({ detail, preview: result }) => `<li>${row_line(detail)}: ${escape(result.message)}</li>`)
		.join("");
	return `<div class="bankbote-bulk">
		${postable.length ? `<table class="bankbote-table"><thead><tr><th>${escape(__("Account"))}</th>
			<th class="number">${escape(__("Debit"))}</th><th class="number">${escape(__("Credit"))}</th></tr></thead>
			<tbody>${accounts}</tbody></table>
			<h5 class="bankbote-heading">${escape(__("Bank transactions ({0})", [postable.length]))}</h5>
			<ul class="bankbote-sentences">${rows}</ul>` : ""}
		${skipped ? `<h5 class="bankbote-heading">${escape(__("Cannot be posted this way ({0})", [refused.length]))}</h5>
			<ul class="bankbote-sentences">${skipped}</ul>` : ""}
		<p class="bankbote-muted">${escape(__("Each bank transaction is checked and posted on its own. Skipped ones stay open."))}</p>
	</div>`;
}

function result_html(result, postable) {
	const rows = new Map(postable.map(({ name, detail }) => [name, detail]));
	const items = result.results;
	const posted = items.filter((item) => item.ok).length;
	const lines = items
		.map((item) => {
			const detail = rows.get(item.bank_transaction);
			const what = detail ? row_line(detail) : escape(item.bank_transaction);
			return item.ok
				? `<li class="passed">✓ ${what}: ${escape(__("posted as {0}", [item.voucher.name]))}</li>`
				: `<li class="failed">✗ ${what}: ${escape(item.message)}</li>`;
		})
		.join("");
	return `<div class="bankbote-bulk">
		<p><strong>${escape(__("{0} posted · {1} skipped", [posted, items.length - posted]))}</strong></p>
		<ul class="bankbote-sentences bankbote-checks">${lines}</ul>
	</div>`;
}

export async function bulk_confirm(store, code) {
	const marked = store.marked.length;
	if (!marked) return;
	if (marked > BULK_LIMIT) {
		frappe.msgprint(__("At most {0} bank transactions can be confirmed at once. Unmark some and try again.", [BULK_LIMIT]));
		return;
	}
	const { kind, label } = KINDS[code];
	let choice = {};
	if (code === "counter_account") {
		const account = await ask_account(store);
		if (!account) return;
		choice = { account };
	}

	const dialog = new frappe.ui.Dialog({
		title: __("Confirm {0} bank transactions: {1}", [marked, label()]),
		size: "large",
		fields: [{ fieldtype: "HTML", fieldname: "body" }],
	});
	const body = dialog.fields_dict.body.$wrapper;
	body.html(`<p class="bankbote-muted">${escape(__("Building the vouchers…"))}</p>`);
	dialog.show();

	let entries;
	try {
		entries = await store.bulk_previews(kind, choice);
	} catch (error) {
		body.html(`<p class="bankbote-refusal">${escape(__("The vouchers could not be built. Close this and try again."))}</p>`);
		return;
	}
	const postable = entries.filter(({ preview: result }) => result.ok !== false);
	const refused = entries.filter(({ preview: result }) => result.ok === false);
	body.html(summary_html(postable, refused));
	if (!postable.length) return;

	dialog.set_primary_action(__("Post {0} vouchers", [postable.length]), async () => {
		dialog.get_primary_btn().prop("disabled", true);
		const items = postable.map(({ name, detail, preview }) => ({
			bank_transaction: name,
			kind,
			choice,
			preview_digest: preview.preview_digest,
			row_version: detail.row_version,
		}));
		try {
			const result = await store.post_many(items);
			body.html(result_html(result, postable));
			dialog.get_primary_btn().addClass("hide");
		} catch (error) {
			body.append(`<p class="bankbote-refusal">${escape(__("The server did not finish the request. Reload the list to see what was posted."))}</p>`);
		}
	});
}
