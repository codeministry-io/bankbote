// The account fields offer only what the server accepts (bankbote/reconciliation/settings.py).
const PROPOSE =
	"bankbote.bankbote_reconciliation.doctype.reconciliation_settings.reconciliation_settings.propose_discount_accounts";
const DERIVE =
	"bankbote.bankbote_reconciliation.doctype.reconciliation_settings.reconciliation_settings.derive_invoice_pattern";
const PROPOSE_PAIRS =
	"bankbote.bankbote_reconciliation.doctype.reconciliation_settings.reconciliation_settings.propose_vat_transfer_accounts";
const VAT_TRANSFER_SHOWN =
	"bankbote.bankbote_reconciliation.doctype.reconciliation_settings.reconciliation_settings.vat_transfer_shown";
const LOGO_STATUS =
	"bankbote.bankbote_reconciliation.doctype.reconciliation_settings.reconciliation_settings.logo_status";
const TAX_ACCOUNT = "Tax Account";
const RECEIVED = "Received from suppliers";
// The kinds of account the server refuses as transit account (NOT_A_TRANSIT_ACCOUNT in settings.py).
const NOT_A_TRANSIT = [
	"Bank",
	"Cash",
	"Receivable",
	"Payable",
	"Tax",
	"Stock",
	"Fixed Asset",
	"Accumulated Depreciation",
	"Capital Work in Progress",
	"Depreciation",
	"Asset Received But Not Billed",
	"Service Received But Not Billed",
	"Stock Received But Not Billed",
	"Stock Adjustment",
	"Cost of Goods Sold",
	"Expenses Included In Asset Valuation",
	"Expenses Included In Valuation",
	"Temporary",
	"Equity",
	"Round Off",
	"Chargeable",
];

frappe.ui.form.on("Reconciliation Settings", {
	setup(frm) {
		frm.set_query("transit_account", () => ({
			filters: {
				company: frm.doc.company,
				is_group: 0,
				disabled: 0,
				account_type: ["not in", NOT_A_TRANSIT],
				root_type: "Asset",
			},
		}));
		frm.set_query("fee_account", () => ({
			filters: {
				company: frm.doc.company,
				is_group: 0,
				disabled: 0,
				root_type: "Expense",
			},
		}));
		frm.set_query("tax_account", "discount_accounts", () => ({
			filters: {
				company: frm.doc.company,
				is_group: 0,
				disabled: 0,
				root_type: ["in", ["Asset", "Liability"]],
				account_type: ["not in", ["Bank", "Cash", "Receivable", "Payable"]],
			},
		}));
		frm.set_query("item_account", "discount_accounts", (doc, cdt, cdn) => {
			const row = locals[cdt][cdn];
			return {
				filters: {
					company: frm.doc.company,
					is_group: 0,
					disabled: 0,
					root_type: row.side === RECEIVED ? "Expense" : "Income",
				},
			};
		});
		frm.set_query("discount_account", "discount_accounts", () => ({
			filters: {
				company: frm.doc.company,
				is_group: 0,
				disabled: 0,
				root_type: ["in", ["Income", "Expense"]],
				account_type: ["not in", ["Tax", "Bank", "Cash", "Receivable", "Payable"]],
			},
		}));
		frm.set_query("not_due_account", "vat_transfer_accounts", () => ({
			filters: {
				company: frm.doc.company,
				is_group: 0,
				disabled: 0,
				root_type: ["in", ["Asset", "Liability"]],
				account_type: ["not in", ["Bank", "Cash", "Receivable", "Payable"]],
				tax_rate: [">", 0],
			},
		}));
		frm.set_query("due_account", "vat_transfer_accounts", () => ({
			filters: {
				company: frm.doc.company,
				is_group: 0,
				disabled: 0,
				root_type: ["in", ["Asset", "Liability"]],
				account_type: ["not in", ["Bank", "Cash", "Receivable", "Payable"]],
				tax_rate: [">", 0],
			},
		}));
	},

	// The desk puts a button's label into its title untranslated and lists a field's filters with their English
	// values; both get the person's language here.
	refresh(frm) {
		const button = frm.fields_dict.propose_discount_accounts?.$input;
		button?.attr("title", __("Propose discount accounts"));
		button?.attr("aria-label", __("Propose discount accounts"));
		const pairs = frm.fields_dict.propose_vat_transfer_accounts?.$input;
		pairs?.attr("title", __("Propose VAT transfer accounts"));
		pairs?.attr("aria-label", __("Propose VAT transfer accounts"));
		describe_filters(frm);
		show_logo_status(frm);
		offer_derived_patterns(frm);
		show_tax_regime(frm);
		show_vat_transfer(frm);
	},

	logo_provider(frm) {
		if (!frm.doc.logo_provider) {
			frm.set_value("logo_provider_key", null);
		}
	},

	company(frm) {
		// An account of the company chosen before no longer fits.
		frm.set_value("transit_account", null);
		frm.set_value("fee_account", null);
		frm.clear_table("discount_accounts");
		frm.refresh_field("discount_accounts");
		frm.clear_table("vat_transfer_accounts");
		frm.refresh_field("vat_transfer_accounts");
		show_vat_transfer(frm);
		describe_filters(frm);
	},

	propose_discount_accounts(frm) {
		propose_discount_accounts(frm);
	},

	propose_vat_transfer_accounts(frm) {
		propose_vat_transfer_accounts(frm);
	},
});

frappe.ui.form.on("Reconciliation Discount Account", {
	side(frm, cdt, cdn) {
		const row = locals[cdt][cdn];
		frappe.model.set_value(cdt, cdn, "item_account", null);
		if (row.side !== RECEIVED) {
			frappe.model.set_value(cdt, cdn, "use_item_account", 0);
		}
	},

	match_by(frm, cdt, cdn) {
		const row = locals[cdt][cdn];
		if (row.match_by === TAX_ACCOUNT) {
			frappe.model.set_value(cdt, cdn, "item_account", null);
		} else {
			frappe.model.set_value(cdt, cdn, "tax_account", null);
			frappe.model.set_value(cdt, cdn, "use_item_account", 0);
		}
	},

	use_item_account(frm, cdt, cdn) {
		if (locals[cdt][cdn].use_item_account) {
			frappe.model.set_value(cdt, cdn, "discount_account", null);
		}
	},
});

// The note about the logo cache is optional: it is read with a plain GET, as the method allows, and a failure
// shows nothing (frappe.call would open a dialog for a refusal).
async function show_logo_status(frm) {
	frm.dashboard.clear_headline();
	if (frm.is_new() || !frm.doc.logo_provider) return;
	const company = frm.doc.company;
	try {
		const response = await fetch(`/api/method/${LOGO_STATUS}?company=${encodeURIComponent(company)}`, {
			method: "GET",
			headers: { Accept: "application/json" },
		});
		if (!response.ok) return;
		const status = (await response.json()).message;
		if (!status || frm.doc.company !== company) return;
		const when = status.last_run ? frappe.datetime.str_to_user(status.last_run) : __("not yet");
		frm.dashboard.set_headline(
			frappe.utils.escape_html(
				__("{0} logos are cached on this site, {1} domains have none. The job last ran: {2}.", [
					status.cached,
					status.missed,
					when,
				])
			)
		);
	} catch (error) {
		// Nothing to show: the note is a convenience.
	}
}

// With ERP-Germany its Tax Regime of the company decides and the box is neither shown nor read. What keeps a
// discount from being booked today (no regime recorded, an ERP-Germany that does not give it, a ticked box that
// ERP-Germany contradicts) stays visible as a note until it is resolved.
function show_tax_regime(frm) {
	const regime = frm.doc.__onload?.tax_regime;
	const recorded = Boolean(regime?.recorded);
	frm.toggle_display("cash_accounting", !recorded);
	frm.set_intro("");
	if (!recorded) return;
	if (regime.note) {
		frm.set_intro(frappe.utils.escape_html(regime.note), "orange");
		if (regime.removable && frm.has_perm("write")) {
			frm.add_custom_button(__("Remove the mark"), () => {
				frm.set_value("cash_accounting", 0);
				frm.save();
			});
		}
	} else {
		frm.set_intro(frappe.utils.escape_html(regime.where), "blue");
	}
}

// The VAT transfer accounts are shown where ERP-Germany records received consideration for the company, now or within a
// year, or where it has rows already. A saved document brings the answer along; for a new one the server is asked,
// since it cannot be saved without a pair while the company is taxed on payments received.
async function show_vat_transfer(frm) {
	const show = (shown) => frm.toggle_display("section_vat_transfer", Boolean(shown));
	if (!frm.is_new()) {
		show(frm.doc.__onload?.vat_transfer_shown);
		return;
	}
	show(false);
	const company = frm.doc.company;
	if (!company) return;
	const response = await frappe.call({ method: VAT_TRANSFER_SHOWN, type: "GET", args: { company } });
	if (frm.is_new() && frm.doc.company === company) show(response.message);
}

function describe_filters(frm) {
	const company = frm.doc.company || __("the company");
	frm.set_df_property(
		"transit_account",
		"filter_description",
		__("Accounts of {0} that take entries; no bank or cash accounts.", [company])
	);
	frm.set_df_property(
		"fee_account",
		"filter_description",
		__("Expense accounts of {0} that take entries.", [company])
	);
	describe_pair_filters(frm, company);
	const grid = frm.fields_dict.discount_accounts?.grid;
	if (!grid) return;
	grid.update_docfield_property(
		"tax_account",
		"filter_description",
		__(
			"Asset or liability accounts of {0} that take entries, such as tax accounts; no bank, cash, receivable or payable accounts.",
			[company]
		)
	);
	grid.update_docfield_property(
		"item_account",
		"filter_description",
		__("Income or expense accounts of {0} that take entries, matching the side.", [company])
	);
	grid.update_docfield_property(
		"discount_account",
		"filter_description",
		__(
			"Income or expense accounts of {0} that take entries; no tax, bank, cash, receivable or payable accounts.",
			[company]
		)
	);
}

function describe_pair_filters(frm, company) {
	const grid = frm.fields_dict.vat_transfer_accounts?.grid;
	if (!grid) return;
	const description = __(
		"Asset or liability accounts of {0} that take entries and carry a tax rate; no bank, cash, receivable or payable accounts.",
		[company]
	);
	grid.update_docfield_property("not_due_account", "filter_description", description);
	grid.update_docfield_property("due_account", "filter_description", description);
}

function propose_discount_accounts(frm) {
	const company = frm.doc.company;
	if (!company) {
		frappe.msgprint(__("Choose the company first."));
		return;
	}
	const existing = (frm.doc.discount_accounts || []).map((row) => [
		row.side,
		row.match_by === TAX_ACCOUNT ? row.tax_account : row.item_account,
	]);
	frappe.call({
		method: PROPOSE,
		args: { company, existing: JSON.stringify(existing) },
		freeze: true,
		callback: (r) => show_proposal(frm, company, r.message),
	});
}

function show_proposal(frm, company, proposal) {
	const dialog = new frappe.ui.Dialog({
		title: __("Propose discount accounts"),
		size: "extra-large",
		fields: [{ fieldtype: "HTML", fieldname: "proposal" }],
		primary_action_label: proposal.rows.length
			? __("Add {0} rows", [proposal.rows.length])
			: __("Close"),
		primary_action() {
			for (const row of proposal.rows) {
				frm.add_child("discount_accounts", { ...row, use_item_account: row.use_item_account ? 1 : 0 });
			}
			frm.refresh_field("discount_accounts");
			if (proposal.rows.length) {
				frm.dirty();
				frappe.show_alert({
					message: __("The rows are added. Check them and save the settings."),
					indicator: "green",
				});
			}
			dialog.hide();
		},
	});
	dialog.fields_dict.proposal.$wrapper.html(proposal_html(proposal));
	dialog.$wrapper.on("click", "[data-create-account]", (event) => {
		const missing = proposal.missing[Number(event.currentTarget.dataset.createAccount)];
		dialog.hide();
		frappe.new_doc("Account", {
			company,
			account_number: missing.number,
			account_name: missing.name,
			parent_account: missing.parent || undefined,
		});
	});
	dialog.$wrapper.on("click", "[data-open-account]", (event) => {
		const missing = proposal.missing[Number(event.currentTarget.dataset.openAccount)];
		dialog.hide();
		frappe.set_route("Form", "Account", missing.disabled);
	});
	dialog.show();
}

function proposal_html(proposal) {
	const esc = frappe.utils.escape_html;
	if (!proposal.chart) {
		return `<p>${esc(
			__(
				"The chart of accounts of this company is neither SKR03 nor SKR04, so there is nothing to propose. Fill in the table by hand."
			)
		)}</p>`;
	}
	const parts = [`<p class="text-muted">${esc(__("Chart of accounts: {0}", [proposal.chart]))}</p>`];
	if (proposal.rows.length) {
		parts.push(`<h5>${esc(__("These rows would be added"))}</h5>`);
		parts.push(
			table(
				[__("Side"), __("Applies to"), __("For account"), __("Discount account")],
				proposal.rows.map((row) => [
					esc(__(row.side)),
					esc(__(row.match_by)),
					esc(row.tax_account || row.item_account),
					esc(row.use_item_account ? __("Account of the invoice line") : row.discount_account),
				])
			)
		);
	} else {
		parts.push(
			`<p>${esc(
				__(
					"No row to add: the table already has a row for every account the proposal knows, or the discount accounts are missing."
				)
			)}</p>`
		);
	}
	if (proposal.missing.length) {
		parts.push(`<h5>${esc(__("Discount accounts the chart lacks"))}</h5>`);
		parts.push(
			`<p>${esc(
				__(
					"Create them with the number shown, then propose again. The number matters: the VAT return recognises a discount account by its number. Nothing is created without you."
				)
			)}</p>`
		);
		parts.push(
			table(
				[__("Account number"), __("Account name"), __("Belongs in"), __("For account"), ""],
				proposal.missing.map((missing, index) => [
					esc(missing.number),
					esc(missing.name),
					esc(missing.parent || group_hint(missing.side)),
					`${esc(__(missing.side))}: ${esc(missing.key)}`,
					missing.disabled
						? `<span class="text-muted">${esc(__("Exists but is disabled"))}</span>
							<button class="btn btn-xs btn-default" data-open-account="${index}">${esc(__("Open the account"))}</button>`
						: `<button class="btn btn-xs btn-default" data-create-account="${index}">${esc(__("Create the account"))}</button>`,
				])
			)
		);
	}
	return parts.join("");
}

function group_hint(side) {
	return side === RECEIVED
		? __("A group of the purchase costs; choose it in the form")
		: __("A group of the revenue reductions; choose it in the form");
}

function table(headings, rows) {
	const head = headings.map((heading) => `<th>${frappe.utils.escape_html(heading)}</th>`).join("");
	const body = rows
		.map((cells) => `<tr>${cells.map((cell) => `<td>${cell}</td>`).join("")}</tr>`)
		.join("");
	return `<table class="table table-bordered table-sm"><thead><tr>${head}</tr></thead><tbody>${body}</tbody></table>`;
}

// Derive from My Invoices, below each pattern of invoice numbers: the server proposes a pattern from the numbers of
// the company's invoices and says which share of them it matches; the person takes it into the field or not.
const PATTERNS = { sales_invoice_pattern: "sales", purchase_invoice_pattern: "purchase" };

function offer_derived_patterns(frm) {
	for (const [fieldname, kind] of Object.entries(PATTERNS)) {
		const field = frm.fields_dict[fieldname];
		if (!field || !field.$wrapper) {
			continue;
		}
		field.$wrapper.find(".bankbote-derive").remove();
		if (frm.is_new() || !frm.doc.company || !frm.has_perm("write")) {
			continue;
		}
		const button = $('<button type="button" class="btn btn-xs btn-default"></button>').text(
			__("Derive from My Invoices")
		);
		$('<div class="bankbote-derive" style="margin-bottom: var(--margin-sm);"></div>')
			.append(button)
			.on("click", "button", () => derive_pattern(frm, fieldname, kind))
			.appendTo(field.$wrapper);
	}
}

function derive_pattern(frm, fieldname, kind) {
	const { company } = frm.doc;
	frappe
		.call({ method: DERIVE, type: "GET", args: { company, kind }, freeze: true })
		.then(({ message }) => {
			if (!message.pattern) {
				frappe.msgprint(__("There are no invoices of this kind to derive a pattern from."));
				return;
			}
			const lines = [
				__("This pattern matches {0} of your {1} invoice numbers ({2} %).", [
					message.matched,
					message.total,
					message.share,
				]),
				__("Numbers like these: {0}", [message.examples.join(", ")]),
			];
			if (message.matched < message.total) {
				lines.push(
					__("An invoice whose number the pattern does not match is not looked for by its number in the text of a bank transaction.")
				);
			}
			const dialog = new frappe.ui.Dialog({
				title: __("Pattern from Your Invoices"),
				fields: [
					{
						fieldtype: "HTML",
						options: lines.map((line) => `<p>${frappe.utils.escape_html(line)}</p>`).join(""),
					},
					{ fieldtype: "Data", fieldname: "pattern", label: __("Pattern"), default: message.pattern, read_only: 1 },
				],
				primary_action_label: __("Use This Pattern"),
				primary_action() {
					frm.set_value(fieldname, message.pattern);
					dialog.hide();
				},
			});
			dialog.show();
		});
}

function propose_vat_transfer_accounts(frm) {
	const company = frm.doc.company;
	if (!company) {
		frappe.msgprint(__("Choose the company first."));
		return;
	}
	const existing = (frm.doc.vat_transfer_accounts || [])
		.flatMap((row) => [row.not_due_account, row.due_account])
		.filter(Boolean);
	frappe.call({
		method: PROPOSE_PAIRS,
		args: { company, existing: JSON.stringify(existing) },
		freeze: true,
		callback: (r) =>
			with_tax_rates(r.message, (rates) => show_vat_transfer_proposal(frm, company, r.message, rates)),
	});
}

// The rate of each proposed account, so that the dialog shows an account whose rate is missing before it is added.
function with_tax_rates(proposal, then) {
	const names = proposal.rows.flatMap((row) => [row.not_due_account, row.due_account]);
	if (!names.length) {
		then({});
		return;
	}
	frappe.db
		.get_list("Account", {
			filters: { name: ["in", names] },
			fields: ["name", "tax_rate"],
			limit: names.length,
		})
		.then((accounts) =>
			then(Object.fromEntries(accounts.map((account) => [account.name, account.tax_rate])))
		);
}

function show_vat_transfer_proposal(frm, company, proposal, rates) {
	const dialog = new frappe.ui.Dialog({
		title: __("Propose VAT transfer accounts"),
		size: "extra-large",
		fields: [{ fieldtype: "HTML", fieldname: "proposal" }],
		primary_action_label: proposal.rows.length
			? __("Add {0} pairs", [proposal.rows.length])
			: __("Close"),
		primary_action() {
			for (const row of proposal.rows) {
				frm.add_child("vat_transfer_accounts", row);
			}
			frm.refresh_field("vat_transfer_accounts");
			if (proposal.rows.length) {
				frm.dirty();
				frappe.show_alert({
					message: __("The pairs are added. Check them and save the settings."),
					indicator: "green",
				});
			}
			dialog.hide();
		},
	});
	dialog.fields_dict.proposal.$wrapper.html(vat_transfer_proposal_html(proposal, rates));
	dialog.$wrapper.on("click", "[data-create-account]", (event) => {
		const missing = proposal.missing[Number(event.currentTarget.dataset.createAccount)];
		dialog.hide();
		frappe.new_doc("Account", {
			company,
			account_number: missing.number,
			account_name: missing.name,
			parent_account: missing.parent || undefined,
			// ERPNext's Account form shows Tax Rate on a saved account only for the Account Type Tax.
			account_type: "Tax",
		});
	});
	dialog.$wrapper.on("click", "[data-open-account]", (event) => {
		const missing = proposal.missing[Number(event.currentTarget.dataset.openAccount)];
		dialog.hide();
		frappe.set_route("Form", "Account", missing.disabled);
	});
	dialog.show();
}

function vat_transfer_proposal_html(proposal, rates) {
	const esc = frappe.utils.escape_html;
	if (!proposal.chart) {
		return `<p>${esc(
			__(
				"The chart of accounts of this company is neither SKR03 nor SKR04, so there is nothing to propose. Fill in the table by hand."
			)
		)}</p>`;
	}
	const rate = (account) =>
		rates[account]
			? `${esc(String(rates[account]))} %`
			: `<span class="text-danger">${esc(__("None"))}</span>`;
	const parts = [`<p class="text-muted">${esc(__("Chart of accounts: {0}", [proposal.chart]))}</p>`];
	if (proposal.rows.length) {
		parts.push(`<h5>${esc(__("These pairs would be added"))}</h5>`);
		parts.push(
			table(
				[__("Output tax not yet due"), __("Tax Rate"), __("Output tax due"), __("Tax Rate")],
				proposal.rows.map((row) => [
					esc(row.not_due_account),
					rate(row.not_due_account),
					esc(row.due_account),
					rate(row.due_account),
				])
			)
		);
		if (proposal.rows.some((row) => !rates[row.not_due_account] || !rates[row.due_account])) {
			parts.push(
				`<p class="text-danger">${esc(
					__(
						"An account without a tax rate cannot be saved in a pair. Set the Account Type of the account to Tax, which makes ERPNext show the field Tax Rate, and enter its rate there before you save the settings."
					)
				)}</p>`
			);
		}
	} else {
		parts.push(
			`<p>${esc(
				__(
					"No pair to add: the table already names the accounts the proposal knows, or accounts of the pairs are missing."
				)
			)}</p>`
		);
	}
	if (proposal.missing.length) {
		parts.push(`<h5>${esc(__("Accounts of the pairs the chart lacks"))}</h5>`);
		parts.push(
			`<p>${esc(
				__(
					"Create them with the number shown and, in the field Tax Rate, the rate in their name; the form opens with the Account Type Tax. Then propose again. Nothing is created without you."
				)
			)}</p>`
		);
		parts.push(
			table(
				[__("Account number"), __("Account name"), __("Belongs in"), ""],
				proposal.missing.map((missing, index) => [
					esc(missing.number),
					esc(missing.name),
					esc(missing.parent || __("The group of the output tax; choose it in the form")),
					missing.disabled
						? `<span class="text-muted">${esc(__("Exists but is disabled"))}</span>
							<button class="btn btn-xs btn-default" data-open-account="${index}">${esc(__("Open the account"))}</button>`
						: `<button class="btn btn-xs btn-default" data-create-account="${index}">${esc(__("Create the account"))}</button>`,
				])
			)
		);
	}
	return parts.join("");
}
