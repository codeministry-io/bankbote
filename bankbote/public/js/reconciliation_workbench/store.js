import { reactive } from "vue";

const API = "bankbote.reconciliation.api.";
const PROVIDER = "bankbote.reconciliation.provider_api.";
export const PAGE_SIZE = 50;
export const BULK_LIMIT = 100;
// The account types the server refuses for a booking on a counter account (docs/reconciliation.md).
export const COUNTER_ACCOUNT_EXCLUDED = ["Tax", "Receivable", "Payable", "Bank", "Cash", "Stock"];

// The kind of voucher the server previews for each kind of candidate.
const CANDIDATE_KINDS = {
	invoice: "pay_invoices",
	voucher: "assign_voucher",
	transfer_leg: "transfer_leg",
	service_pair: "transfer_leg",
};

function call(method, args, type) {
	return new Promise((resolve, reject) => {
		frappe.call({
			method,
			args,
			type,
			callback: (response) => resolve(response.message),
			error: (response) => reject(response || {}),
		});
	});
}

function read(method, args = {}) {
	return call(API + method, args, "GET");
}

function write(method, args) {
	return call(API + method, args, "POST");
}

// The sentence of an exception of the server, such as a missing permission, as the desk received it.
function server_sentence(response) {
	try {
		return JSON.parse(response._server_messages || "[]")
			.map((text) => $("<div>").html(JSON.parse(text).message).text())
			.join(" ");
	} catch (error) {
		return "";
	}
}

// From the first day of the last month to today, so the rows of a month close are in view at its start.
function default_period() {
	return {
		from_date: moment().subtract(1, "months").startOf("month").format("YYYY-MM-DD"),
		to_date: frappe.datetime.get_today(),
	};
}

function choice_of(candidate) {
	if (candidate.kind === "invoice") return { invoices: [{ doctype: candidate.doctype, name: candidate.name }] };
	if (candidate.kind === "voucher") return { doctype: candidate.doctype, name: candidate.name };
	return { counter_row: candidate.name };
}

// The one state of the page. The header writes the selection; the list, the detail and the preview read it.
// Everything that decides (groups, states, the actions a row allows, candidates, the voucher) comes from the
// server; the store only remembers what the person chose and asks the server again.
const store = reactive({
	loading: true,
	failed: false,
	companies: [],
	can_set_up: false,
	company: null,
	bank_account: "",
	...default_period(),
	search: "",

	provider: { available: false, interface: null, message: null },
	provider_notice: null,
	proposal_state: "idle",
	transit: null,

	list: null,
	list_state: "idle",
	group: null,
	start: 0,
	marked: [],

	selected: null,
	detail: null,
	detail_state: "idle",
	proposal: null,
	focus: "list",

	choice: null,
	invoices: [],
	preview: null,
	preview_state: "idle",
	refusal: null,
	form: null,
	last_posted: null,
	requested: null,

	get bank_accounts() {
		const company = this.companies.find((company) => company.name === this.company);
		return company ? company.bank_accounts : [];
	},

	get page_size() {
		return PAGE_SIZE;
	},

	get rows() {
		return this.list ? this.list.rows : [];
	},

	get groups() {
		return this.list ? this.list.groups : [];
	},

	get current_group() {
		return this.groups.find((group) => group.code === this.group) || null;
	},

	get has_more() {
		const group = this.current_group;
		return Boolean(group) && this.start + PAGE_SIZE < group.count;
	},

	get allows() {
		return this.detail ? this.detail.row.actions : [];
	},

	async load() {
		this.loading = true;
		this.failed = false;
		try {
			const context = await read("context");
			this.companies = context.companies;
			this.can_set_up = context.can_set_up;
			this.company = this.preferred_company();
		} catch (error) {
			this.failed = true;
		} finally {
			this.loading = false;
		}
		if (!this.failed && this.company) {
			this.load_provider();
			this.reload();
		}
	},

	preferred_company() {
		const names = this.companies.map((company) => company.name);
		const usual = frappe.defaults.get_user_default("Company");
		if (names.includes(this.company)) return this.company;
		if (names.includes(usual)) return usual;
		return names.length ? names[0] : null;
	},

	async load_provider() {
		try {
			this.provider = await call(PROVIDER + "status", {}, "GET");
		} catch (error) {
			this.provider = { available: false, interface: null, message: null };
		}
	},

	select_company(name) {
		if (name === this.company) return;
		this.company = name;
		this.bank_account = "";
		this.reload();
	},

	set_filter(key, value) {
		if (this[key] === value) return;
		this[key] = value;
		this.reload();
	},

	// A new filter starts the list again at the first group that has rows, as the server chooses it.
	reload() {
		this.group = null;
		this.marked = [];
		this.load_transit();
		return this.load_rows({ start: 0 });
	},

	filters() {
		return {
			company: this.company,
			bank_account: this.bank_account || null,
			from_date: this.from_date,
			to_date: this.to_date,
			search: this.search || null,
		};
	},

	async load_transit() {
		try {
			this.transit = await read("transit", { company: this.company });
		} catch (error) {
			this.transit = null;
		}
	},

	async load_rows({ start = 0, append = false, keep = null } = {}) {
		this.list_state = "loading";
		const args = { ...this.filters(), group: this.group, start };
		try {
			const list = await read("rows", args);
			if (append && this.list) {
				this.list = { groups: list.groups, rows: [...this.list.rows, ...list.rows] };
			} else {
				this.list = list;
				this.start = start;
			}
			if (append) this.start = start;
			this.group = this.group || this.first_group_with_rows();
			this.list_state = "ready";
			this.keep_selection(keep);
		} catch (error) {
			this.list_state = "failed";
		}
	},

	first_group_with_rows() {
		const group = this.groups.find((group) => group.count > 0);
		return group ? group.code : null;
	},

	keep_selection(keep) {
		if (this.requested) {
			const requested = this.requested;
			this.requested = null;
			return this.open(requested, { focus: "detail" });
		}
		const names = this.rows.map((row) => row.name);
		if (keep && names.includes(keep)) return this.open(keep, { focus: this.focus });
		if (this.selected && names.includes(this.selected)) return;
		if (names.length) return this.open(names[0], { focus: this.focus });
		this.clear_detail();
	},

	// A bank transaction named in the address, such as from its form, is opened once the list is there, also
	// when it is reconciled and so not in the list.
	open_requested(name) {
		this.requested = name;
		if (this.list_state === "ready") this.keep_selection(null);
	},

	open_group(code) {
		if (code === this.group) return;
		this.group = code;
		this.marked = [];
		this.load_rows({ start: 0 });
	},

	load_more() {
		if (this.has_more) return this.load_rows({ start: this.start + PAGE_SIZE, append: true });
	},

	clear_detail() {
		this.selected = null;
		this.detail = null;
		this.detail_state = "idle";
		this.proposal = null;
		this.clear_choice();
	},

	clear_choice() {
		this.choice = null;
		this.invoices = [];
		this.preview = null;
		this.preview_state = "idle";
		this.refusal = null;
		this.form = null;
	},

	async open(name, { focus = "list" } = {}) {
		this.selected = name;
		this.focus = focus;
		this.clear_choice();
		this.proposal = null;
		this.detail_state = "loading";
		try {
			const detail = await read("row", { bank_transaction: name });
			if (this.selected !== name) return;
			this.detail = detail;
			this.detail_state = "ready";
			if (detail.row.state === "proposal" && this.provider.available) this.load_proposal(name);
			this.preview_suggestion();
		} catch (error) {
			if (this.selected === name) this.detail_state = "failed";
		}
	},

	reopen() {
		if (this.selected) return this.open(this.selected, { focus: this.focus });
	},

	// A suggested kind (a fee row of a payment service) is previewed at once, so one key posts it.
	preview_suggestion() {
		const suggested = this.detail.kinds.find((kind) => kind.suggested && kind.available);
		if (suggested) this.choose_kind(suggested.code);
	},

	async load_proposal(name) {
		this.proposal_state = "loading";
		try {
			const proposals = await call(PROVIDER + "proposals", { bank_transactions: [name] }, "GET");
			if (this.selected !== name) return;
			this.proposal = proposals.ok ? proposals.rows[name] || null : null;
			this.provider_notice = proposals.ok ? null : proposals.message;
			this.proposal_state = proposals.ok ? "ready" : "failed";
		} catch (error) {
			this.proposal = null;
			this.proposal_state = "failed";
		}
	},

	step(offset) {
		const names = this.rows.map((row) => row.name);
		const index = names.indexOf(this.selected);
		const next = index + offset;
		if (next >= names.length && this.has_more) {
			return this.load_more().then(() => this.step(offset));
		}
		if (next < 0 || next >= names.length) return false;
		this.open(names[next], { focus: "list" });
		return true;
	},

	// After a row is done the list moves on to the row that followed it.
	after_done(name) {
		const names = this.rows.map((row) => row.name);
		const index = names.indexOf(name);
		const next = names[index + 1] || names[index - 1] || null;
		return this.load_rows({ start: 0, keep: next });
	},

	toggle_mark(name) {
		const index = this.marked.indexOf(name);
		if (index === -1) this.marked.push(name);
		else this.marked.splice(index, 1);
	},

	choose_candidate(candidate) {
		if (!this.allows.includes("post")) return;
		if (candidate.kind === "invoice") return this.toggle_invoice(candidate);
		this.invoices = [];
		this.ask_preview(CANDIDATE_KINDS[candidate.kind], choice_of(candidate), candidate.name);
	},

	// Invoices are paid in the order they are chosen; choosing one again takes it out.
	toggle_invoice(candidate) {
		const index = this.invoices.findIndex((invoice) => invoice.name === candidate.name);
		if (index === -1) this.invoices.push({ doctype: candidate.doctype, name: candidate.name, amount: candidate.amount });
		else this.invoices.splice(index, 1);
		if (!this.invoices.length) return this.clear_choice();
		const invoices = this.invoices.map(({ doctype, name }) => ({ doctype, name }));
		this.ask_preview("pay_invoices", { invoices }, "invoices");
	},

	choose_kind(code, extra = {}) {
		if (!this.allows.includes("post")) return;
		this.invoices = [];
		if (code === "bank_fee") return this.ask_preview("bank_fee", {}, code);
		if (code === "transfer_leg") return this.ask_preview("transfer_leg", {}, code);
		if (code === "counter_account") {
			if (!extra.account) {
				this.clear_choice();
				this.choice = { kind: "bank_entry", choice: {}, key: code };
				return;
			}
			return this.ask_preview("bank_entry", extra, code);
		}
	},

	async ask_preview(kind, choice, key) {
		this.choice = { kind, choice, key };
		this.preview = null;
		this.refusal = null;
		this.form = null;
		this.preview_state = "loading";
		const name = this.selected;
		try {
			const result = await read("preview", { bank_transaction: name, kind, choice });
			if (this.selected !== name || this.choice?.key !== key) return;
			if (result.ok === false) {
				this.refusal = result;
				this.preview_state = "refused";
				return;
			}
			this.preview = result;
			this.preview_state = "ready";
		} catch (error) {
			if (this.selected === name) this.preview_state = "failed";
		}
	},

	async post() {
		if (!this.preview || !this.allows.includes("post") || this.preview_state === "posting") return;
		const name = this.selected;
		this.preview_state = "posting";
		const result = await this.call_write("post", {
			bank_transaction: name,
			kind: this.choice.kind,
			choice: this.choice.choice,
			preview_digest: this.preview.preview_digest,
			row_version: this.detail.row_version,
		});
		if (!result) return (this.preview_state = "ready");
		this.last_posted = { bank_transaction: name, voucher: result.voucher };
		frappe.show_alert({ message: __("Posted {0}.", [result.voucher.name]), indicator: "green" });
		this.after_done(name);
	},

	// A write that the server refuses keeps the row as it is and shows the refusal where the person looks.
	call_write(method, args) {
		return this.attempt(write(method, args));
	},

	call_provider(method, args) {
		return this.attempt(call(PROVIDER + method, args, "POST"));
	},

	async attempt(request) {
		this.refusal = null;
		try {
			const result = await request;
			if (result.ok) return result;
			this.refusal = result;
		} catch (error) {
			this.refusal = {
				ok: false,
				reason: "failed",
				message:
					server_sentence(error) ||
					__("The server did not finish the request. Reload the row and try again."),
			};
		}
		return null;
	},

	// Hold, undo and reject ask for a note or a reason in the preview pane, so row and candidates stay in view.
	start_form(type) {
		this.refusal = null;
		if (type !== "undo") {
			this.form = { type };
			return;
		}
		const vouchers = this.undo_targets();
		if (!vouchers.length) {
			this.refusal = {
				ok: false,
				reason: "no_voucher",
				message: __("No voucher of this bank transaction is known here. Reload the row and try again."),
			};
			return;
		}
		this.form = { type, vouchers, voucher: null, options: null, failed: false, refused: null };
		this.choose_undo_voucher(vouchers[0]);
	},

	undo_targets() {
		const vouchers = this.detail.vouchers.slice();
		const last = this.last_posted;
		if (last && last.bank_transaction === this.selected) {
			if (!vouchers.some((voucher) => voucher.name === last.voucher.name)) vouchers.push(last.voucher);
		}
		return vouchers;
	},

	async choose_undo_voucher(voucher) {
		const form = this.form;
		form.voucher = voucher;
		form.options = null;
		form.failed = false;
		form.refused = null;
		try {
			const options = await this.undo_options(voucher);
			if (this.form !== form || form.voucher !== voucher) return;
			if (options.ok === false) form.refused = options.message;
			else form.options = options;
		} catch (error) {
			if (this.form === form) form.failed = true;
		}
	},

	// The row that was posted last can be undone from the bar above the preview, also after the list moved on.
	async undo_last_posted() {
		const last = this.last_posted;
		if (!last) return;
		await this.open(last.bank_transaction, { focus: "detail" });
		this.start_form("undo");
	},

	close_form() {
		this.form = null;
	},

	async hold(note) {
		const name = this.selected;
		if (await this.call_write("hold", { bank_transaction: name, note })) {
			frappe.show_alert({ message: __("Put on hold."), indicator: "blue" });
			this.after_done(name);
		}
	},

	async release() {
		const name = this.selected;
		const result = await this.call_write("release", { bank_transaction: name });
		if (result) this.updated(result.row);
	},

	async settle_duplicate(decision) {
		const name = this.selected;
		const result = await this.call_write("settle_duplicate", { bank_transaction: name, decision });
		if (!result) return;
		// A row settled as a duplicate is cancelled and has no detail any more; the list moves on.
		if (result.row) this.updated(result.row);
		else this.after_done(name);
	},

	// The row's new view replaces it in the list until the list is loaded again.
	updated(row) {
		this.load_rows({ start: 0, keep: row.name });
	},

	undo_options(voucher) {
		return read("undo_options", {
			bank_transaction: this.selected,
			voucher_doctype: voucher.doctype,
			voucher_name: voucher.name,
		});
	},

	async undo(voucher, mode, reason, name = this.selected) {
		const result = await this.call_write("undo", {
			bank_transaction: name,
			voucher_doctype: voucher.doctype,
			voucher_name: voucher.name,
			mode,
			reason,
		});
		if (!result) return null;
		frappe.show_alert({ message: __("Undone. The bank transaction is open again."), indicator: "blue" });
		if (this.last_posted && this.last_posted.voucher.name === voucher.name) this.last_posted = null;
		this.load_rows({ start: 0, keep: name });
		return result;
	},

	// A draft opens in a tab of its own; when the person comes back, the row shows that the draft reserves it.
	async open_draft() {
		const name = this.selected;
		const choice = this.choice || { kind: "bank_entry", choice: {} };
		const result = await this.call_write("draft", { bank_transaction: name, kind: choice.kind, choice: choice.choice });
		if (!result) return;
		this.watch_return(name);
		window.open(frappe.utils.get_form_link(result.doctype, result.name), "_blank");
	},

	// A reservation through a field another app may add names no DocType; that app opens its draft.
	open_reserving_draft() {
		const row = this.detail.row;
		if (!row.reserved_by || !row.reserved_doctype) return;
		this.watch_return(this.selected);
		window.open(frappe.utils.get_form_link(row.reserved_doctype, row.reserved_by), "_blank");
	},

	watch_return(name) {
		const back = () => {
			if (document.visibilityState !== "visible") return;
			document.removeEventListener("visibilitychange", back);
			this.load_rows({ start: 0, keep: name });
		};
		document.addEventListener("visibilitychange", back);
	},

	async confirm_proposal() {
		const proposal = this.proposal;
		if (!proposal || !proposal.actions.confirm.allowed) return;
		const name = this.selected;
		const result = await this.call_provider("confirm", {
			decision: proposal.decision,
			preview_digest: proposal.preview_digest,
		});
		if (!result) return;
		frappe.show_alert({ message: __("Posted {0}.", [result.voucher.name]), indicator: "green" });
		this.after_done(name);
	},

	async reject_proposal(reason) {
		const proposal = this.proposal;
		if (!proposal || !proposal.actions.reject.allowed) return;
		const name = this.selected;
		if (await this.call_provider("reject", { decision: proposal.decision, reason })) {
			frappe.show_alert({ message: __("The proposal is rejected."), indicator: "blue" });
			this.load_rows({ start: 0, keep: name });
		}
	},

	bulk_previews(kind, choice) {
		return Promise.all(
			this.marked.map((name) =>
				Promise.all([
					read("row", { bank_transaction: name }),
					read("preview", { bank_transaction: name, kind, choice }),
				]).then(([detail, preview]) => ({ name, detail, preview }))
			)
		);
	},

	async post_many(items) {
		const result = await write("post_many", { items });
		this.marked = [];
		this.load_rows({ start: 0 });
		return result;
	},
});

export function useStore() {
	return store;
}
