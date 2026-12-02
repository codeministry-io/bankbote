import { reactive } from "vue";
import { can_switch, effective_view, file_index, other_view, valid_choice } from "./data_view.js";
import {
	accepted_difference,
	all_complete,
	can_confirm,
	copy_form,
	payload,
	signature,
	take_supplier_name,
	wants_supplier_name,
} from "./form_rules.js";
import { SEPARATORS, clamped_share, limited_share, saved_shares } from "./layout.js";
import { ZOOM_RESET, stepped_zoom } from "./zoom.js";

const API = "bankbote.reconciliation.api.";
const PROVIDER = "bankbote.reconciliation.provider_api.";
export const PAGE_SIZE = 50;
export const BULK_LIMIT = 100;
// The account types the server refuses for a booking on a counter account (docs/reconciliation.md).
export const COUNTER_ACCOUNT_EXCLUDED = ["Receivable", "Payable", "Bank", "Cash", "Stock"];

// The field of a counter account: the desk would list its filters with their English values, so it gets a
// sentence of its own.
export function counter_account_df(company, extra = {}) {
	return {
		fieldtype: "Link",
		options: "Account",
		label: __("Counter account"),
		filter_description: __(
			"Accounts of {0} that take entries; no receivable, payable, bank, cash or stock accounts, and tax accounts only when no tax template uses them, such as for a payment to the tax office.",
			[company]
		),
		get_query: () => ({
			filters: {
				company,
				is_group: 0,
				disabled: 0,
				account_type: ["not in", COUNTER_ACCOUNT_EXCLUDED],
			},
		}),
		...extra,
	};
}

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

// The company, bank account and dates a person chose last, per person, in this browser. The page works the same
// when the browser keeps nothing.
function storage_key() {
	return `bankbote.reconciliation_workbench.${frappe.session.user}`;
}

function remembered() {
	try {
		return JSON.parse(window.localStorage.getItem(storage_key())) || {};
	} catch (error) {
		return {};
	}
}

function remember(values) {
	try {
		window.localStorage.setItem(storage_key(), JSON.stringify(values));
	} catch (error) {
		return false;
	}
	return true;
}

function layout_key() {
	return `bankbote.reconciliation_workbench.layout.${frappe.session.user}`;
}

function saved_layout() {
	try {
		return JSON.parse(window.localStorage.getItem(layout_key())) || {};
	} catch (error) {
		return {};
	}
}

// What the person arranged on the page: the widths of the panes and the view a document opens in. One value
// is changed without losing the others.
function remember_layout(values) {
	try {
		window.localStorage.setItem(layout_key(), JSON.stringify({ ...saved_layout(), ...values }));
	} catch (error) {
		return false;
	}
	return true;
}

// A file of the person goes to Frappe's own upload as a private file in the folder of the bank transaction,
// attached to no document, so it can be moved and deleted whatever the site protects; the server then takes it
// as a document to capture.
async function upload_file(file, folder) {
	const body = new FormData();
	body.append("file", file, file.name);
	body.append("file_name", file.name);
	body.append("is_private", "1");
	body.append("folder", folder);
	const response = await fetch("/api/method/upload_file", {
		method: "POST",
		headers: { Accept: "application/json", "X-Frappe-CSRF-Token": frappe.csrf_token },
		body,
	});
	const answer = await response.json().catch(() => ({}));
	if (!response.ok || !answer.message) throw answer;
	return answer.message.name;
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
	collapsed: false,
	focus_request: 0,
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

	// The documents waiting at the open row (bankbote.reconciliation.api.capture_options), the working copy of
	// each one's form, which one is shown, the preview of what would be booked and whether the person accepted
	// the difference it names.
	capture: null,
	capture_forms: [],
	capture_open: false,
	capture_tab: 0,
	capture_preview: null,
	capture_state: "idle",
	capture_accepted: false,
	capture_target: null,

	show_more: false,
	focused_candidate: null,
	document_index: 0,
	document_focus: false,
	proposal_checks_open: false,
	document_zoom: ZOOM_RESET,
	// The share of the page each separator gives its pane, in percent (layout.js), and whether one is dragged.
	pane_widths: saved_shares(saved_layout()),
	resizing: false,
	// "data" or "image" once the person has chosen; until then the document decides (data_view.js).
	document_view_choice: valid_choice(saved_layout().document_view),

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

	is_chosen(candidate) {
		if (candidate.kind === "invoice") return this.invoices.some((invoice) => invoice.name === candidate.name);
		return Boolean(this.choice) && this.choice.key === candidate.name;
	},

	// The candidates on screen: as many as the server shows at once, the rest after "More". Once one is chosen,
	// only the chosen ones, so that the preview and its button stand right below them; "Show all candidates"
	// brings the rest back.
	get visible_candidates() {
		if (!this.detail) return [];
		const candidates = this.detail.candidates;
		if (this.show_more) return candidates;
		const chosen = candidates.filter((candidate) => this.is_chosen(candidate));
		return chosen.length ? chosen : candidates.slice(0, this.detail.shown_count);
	},

	// Whether the list is cut to the chosen candidates, with others left out.
	get showing_chosen() {
		return Boolean(this.detail) && !this.show_more && this.visible_candidates.length < this.detail.candidates.length
			&& this.detail.candidates.some((candidate) => this.is_chosen(candidate));
	},

	// The candidates on screen with their place in the whole list, which their number and key are, so the numbers
	// do not shift when the list is cut to the chosen ones.
	get numbered_candidates() {
		const candidates = this.detail ? this.detail.candidates : [];
		return this.visible_candidates.map((candidate) => ({ candidate, index: candidates.indexOf(candidate) }));
	},

	// The candidate a number key chooses: by its place in the whole list, among the first the server shows, the
	// chosen ones and, after "More", all.
	keyed_candidate(index) {
		const candidate = this.detail ? this.detail.candidates[index] : null;
		if (!candidate) return null;
		return this.show_more || index < this.detail.shown_count || this.is_chosen(candidate) ? candidate : null;
	},

	key_of(candidate) {
		const index = candidate && this.detail ? this.detail.candidates.indexOf(candidate) : -1;
		return index >= 0 && index < 9 && this.keyed_candidate(index) === candidate ? String(index + 1) : "";
	},

	// Whose document the document pane shows: the candidate the person chose or pointed at last, otherwise the
	// first voucher already reconciled with the row, otherwise the first candidate.
	// The one candidate the page is about: the one chosen, else the one pointed at with the mouse or a key, else
	// the first strong one on screen. The document shows its file and the preview names it, so both speak of the
	// same document; it is posted only once chosen.
	get candidate_in_view() {
		if (!this.detail) return null;
		const candidates = this.detail.candidates;
		const chosen = this.choice && candidates.find((candidate) => candidate.name === this.choice.key);
		if (chosen) return chosen;
		const invoice = this.invoices.length && candidates.find((candidate) => candidate.name === this.invoices[0].name);
		if (invoice) return invoice;
		const pointed = candidates.find((candidate) => candidate.name === this.focused_candidate);
		if (pointed) return pointed;
		return this.visible_candidates.find((candidate) => !candidate.weak) || null;
	},

	// A voucher already reconciled with the row that the person asked to see, else the candidate in view, else the
	// first such voucher.
	get document_owner() {
		if (!this.detail) return null;
		if (this.capture_open && this.capture_document) return this.capture_document;
		const voucher = this.detail.vouchers.find((voucher) => voucher.name === this.focused_candidate);
		if (voucher) return voucher;
		return this.candidate_in_view || this.detail.vouchers[0] || null;
	},

	get documents() {
		return this.document_owner ? this.document_owner.attachments : [];
	},

	// The document of the drop the form is open on, as the document pane takes it.
	get capture_document() {
		const documents = this.capture ? this.capture.documents : [];
		const capture_document = documents[Math.min(this.capture_tab, documents.length - 1)];
		return capture_document
			? { doctype: "Document", name: capture_document.title, attachments: capture_document.attachments, data: capture_document.data }
			: null;
	},

	get capture_waiting() {
		return this.capture ? this.capture.documents.length : 0;
	},

	// The data of the document in view, when the server read some, and the view the pane shows.
	get document_data() {
		return this.document_owner ? this.document_owner.data : null;
	},

	get document_view() {
		return effective_view(this.document_owner, this.document_view_choice);
	},

	// A file in the image view: the data sheet has no zoom.
	get can_zoom_document() {
		return this.documents.length > 0 && this.document_view === "image";
	},

	get can_switch_view() {
		return can_switch(this.document_owner);
	},

	async load() {
		this.loading = true;
		this.failed = false;
		try {
			const context = await read("context");
			this.companies = context.companies;
			this.can_set_up = context.can_set_up;
			this.restore(remembered());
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

	restore(saved) {
		this.company = this.preferred_company(saved.company);
		if (saved.company === this.company) {
			const accounts = this.bank_accounts.map((account) => account.name);
			if (accounts.includes(saved.bank_account)) this.bank_account = saved.bank_account;
			if (saved.from_date && saved.to_date) {
				this.from_date = saved.from_date;
				this.to_date = saved.to_date;
			}
		}
	},

	// The company chosen last comes first while it is still offered, then the person's default company.
	preferred_company(saved) {
		const names = this.companies.map((company) => company.name);
		const usual = frappe.defaults.get_user_default("Company");
		if (names.includes(this.company)) return this.company;
		if (names.includes(saved)) return saved;
		if (names.includes(usual)) return usual;
		return names.length ? names[0] : null;
	},

	remember_filters() {
		remember({
			company: this.company,
			bank_account: this.bank_account,
			from_date: this.from_date,
			to_date: this.to_date,
		});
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
		this.remember_filters();
		this.reload();
	},

	set_filter(key, value) {
		if (this[key] === value) return;
		this[key] = value;
		this.remember_filters();
		this.reload();
	},

	// A new filter starts the list again at the first group that has rows, as the server chooses it.
	reload() {
		this.group = null;
		this.collapsed = false;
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

	// keep: the row to select again; with force also when it is no longer in this group, such as a row taken up
	// again. fallback: the row to select when keep is gone, such as the next row after a stale one.
	async load_rows({ start = 0, append = false, keep = null, force = false, fallback = null, pin = true } = {}) {
		this.list_state = "loading";
		const args = { ...this.filters(), group: this.group, start, selected: this.selected };
		const before = this.rows.map((row) => row.name).indexOf(this.selected);
		try {
			const list = await read("rows", args);
			if (append && this.list) {
				this.list = { ...list, rows: [...this.list.rows, ...list.rows] };
			} else {
				this.list = list;
				this.start = start;
				if (pin) this.pin_selected(list.selected, before);
			}
			if (append) this.start = start;
			const first = this.first_group_with_rows();
			if (!append && this.group && first && first !== this.group && !this.current_group?.count) {
				// The group emptied by a write gives way to the first one that still has rows.
				this.group = first;
				return this.load_rows({ start: 0, keep, force, fallback });
			}
			this.group = this.group || first;
			this.list_state = "ready";
			this.keep_selection(keep, { force, fallback });
		} catch (error) {
			this.list_state = "failed";
		}
	},

	first_group_with_rows() {
		const group = this.groups.find((group) => group.count > 0);
		return group ? group.code : null;
	},

	keep_selection(keep, { force = false, fallback = null } = {}) {
		if (this.requested) {
			const requested = this.requested;
			this.requested = null;
			return this.open(requested, { focus: "detail" });
		}
		const names = this.rows.map((row) => row.name);
		if (keep && (force || names.includes(keep))) return this.open(keep, { focus: this.focus });
		if (fallback && names.includes(fallback)) return this.open(fallback, { focus: this.focus });
		if (!keep && this.selected && names.includes(this.selected)) return;
		if (names.length) return this.open(names[0], { focus: this.focus });
		this.clear_detail();
	},

	// The open row stays where it was in the list while the person works on it, also when it now belongs to
	// another group, which it shows; when the server says it is no open row of the filters any more, the page
	// forgets it.
	pin_selected(selected, before) {
		if (!this.selected) return;
		if (selected === null) {
			if (!this.requested) this.selected = null;
			return;
		}
		if (!selected || this.list.rows.some((row) => row.name === selected.name)) return;
		const rows = this.list.rows.slice();
		rows.splice(Math.max(0, Math.min(before, rows.length)), 0, selected);
		this.list.rows = rows;
	},

	point_at(candidate) {
		this.focused_candidate = candidate.name;
		this.document_index = 0;
	},

	// The document large over the page, with the facts of the row beside it; the same key or Esc returns.
	toggle_document_focus() {
		if (!this.document_focus && !this.documents.length) return false;
		this.document_focus = !this.document_focus;
		this.document_zoom = ZOOM_RESET;
	},

	zoom_document(step) {
		if (!this.can_zoom_document) return false;
		this.document_zoom = stepped_zoom(this.document_zoom, step);
	},

	reset_zoom() {
		this.document_zoom = ZOOM_RESET;
	},

	// The share a separator gives its pane, remembered in this browser. `page` is the width of the panes and
	// their separators as they stand; with it no pane gets narrower than it can be read.
	set_pane_width(name, percent, page = null) {
		const share = page
			? limited_share(name, percent, { ...page, shares: this.pane_widths })
			: clamped_share(name, percent);
		this.pane_widths[name] = share;
		remember_layout({ [SEPARATORS[name].key]: share });
	},

	// The person's choice of view, remembered in this browser; it holds for every document that has data.
	set_document_view(view) {
		if (!this.can_switch_view || !valid_choice(view)) return false;
		// Back to the image from an e-invoice's data: the file the data was read from, not the first one.
		if (view === "image" && this.document_view === "data" && this.document_data) {
			const at = file_index(this.documents, this.document_data.file);
			if (at >= 0) this.document_index = at;
		}
		this.document_view_choice = view;
		remember_layout({ document_view: view });
	},

	toggle_document_view() {
		if (!this.can_switch_view) return false;
		this.set_document_view(other_view(this.document_view));
	},

	// From the data to the file it was read from.
	show_data_file() {
		this.set_document_view("image");
	},

	next_document() {
		if (!this.documents.length || this.document_view === "data") return false;
		this.document_index = (this.document_index + 1) % this.documents.length;
	},

	// After a click on a button of the page the keys belong to the list or the row again.
	focus_pane() {
		this.focus_request += 1;
	},

	// A bank transaction named in the address, such as from its form, is opened once the list is there, also
	// when it is reconciled and so not in the list.
	open_requested(name) {
		this.requested = name;
		if (this.list_state === "ready") this.keep_selection(null);
	},

	open_group(code) {
		this.collapsed = false;
		if (code === this.group) return;
		this.group = code;
		this.marked = [];
		// Opening another group leaves the row: it is not kept in a group it does not belong to.
		this.load_rows({ start: 0, pin: false });
	},

	load_more() {
		if (this.has_more) return this.load_rows({ start: this.start + PAGE_SIZE, append: true });
	},

	clear_detail() {
		this.forget_capture();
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
		this.show_more = false;
		this.focused_candidate = null;
		this.document_index = 0;
		this.forget_capture();
		this.detail_state = "loading";
		try {
			const detail = await read("row", { bank_transaction: name });
			if (this.selected !== name) return;
			if (this.follow_company(name, detail.company)) return;
			this.detail = detail;
			this.detail_state = "ready";
			if (detail.row.state === "proposal" && this.provider.available) this.load_proposal(name);
			this.preview_suggestion();
			this.load_capture(name);
		} catch (error) {
			if (this.selected === name) this.detail_state = "failed";
		}
	},

	// A row opened by a link may be of another company than the one in the header: the page switches to that
	// company (all its bank accounts) and opens the row there, so the list, the accounts the forms offer and the
	// row are always of one company. A company the page does not offer is refused with a sentence.
	follow_company(name, company) {
		if (!company || company === this.company) return false;
		this.selected = null;
		this.detail = null;
		this.detail_state = "idle";
		if (!this.companies.some((offered) => offered.name === company)) {
			frappe.msgprint(
				__("Bank transaction {0} belongs to {1}, which the Reconciliation Workbench does not offer you.", [
					name,
					company,
				])
			);
			return true;
		}
		this.company = company;
		this.bank_account = "";
		this.remember_filters();
		this.requested = name;
		this.reload();
		return true;
	},

	reopen() {
		if (this.selected) return this.open(this.selected, { focus: this.focus });
	},

	// After a refusal because the row changed: the list again, with the row when it is still open, otherwise
	// the row after it.
	reload_selected() {
		const name = this.selected;
		const names = this.rows.map((row) => row.name);
		const index = names.indexOf(name);
		const next = names[index + 1] || names[index - 1] || null;
		this.load_transit();
		return this.load_rows({ start: 0, keep: name, fallback: next });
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
		// With no group open the keys open the first group that has rows, so they never run into nothing.
		if (this.collapsed || !this.rows.length) {
			this.collapsed = false;
			const first = this.first_group_with_rows();
			if (!first) return false;
			if (first !== this.group || !this.rows.length) {
				this.group = first;
				this.load_rows({ start: 0, pin: false });
				return true;
			}
			if (!this.rows.some((row) => row.name === this.selected)) this.open(this.rows[0].name);
			return true;
		}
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
		this.point_at(candidate);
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

	// A discount after its period is taken only for the invoices the person says the other party accepts it for.
	set_late_discount(invoice, taken) {
		if (this.choice?.kind !== "pay_invoices") return;
		const late = (this.choice.choice.late_discounts || []).filter((name) => name !== invoice);
		if (taken) late.push(invoice);
		const { late_discounts: _dropped, ...choice } = this.choice.choice;
		this.ask_preview("pay_invoices", late.length ? { ...choice, late_discounts: late } : choice, this.choice.key);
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
		this.capture_open = false;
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
			if (result.ok) {
				// What a write changed on the transit account shows at once; an answer without the flag is read
				// as a change.
				if (result.transit_changed !== false) this.load_transit();
				return result;
			}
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
		if (type === "duplicate") return this.start_duplicate_form();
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

	// The question before a row is cancelled as a duplicate: the server's sentences and the rows it duplicates,
	// or the page's own sentence when the server cannot answer.
	async start_duplicate_form() {
		this.form = { type: "duplicate", twins: [], text: null, other: null, reason_required: true };
		const form = this.form;
		try {
			const duplicate = await read("duplicate_options", { bank_transaction: this.selected });
			if (this.form !== form) return;
			if (!duplicate.ok) {
				form.refused = duplicate.message;
				return;
			}
			form.twins = duplicate.twins;
			form.text = duplicate.is_duplicate;
			form.other = duplicate.not_a_duplicate;
			form.reason_required = duplicate.reason_required;
		} catch (error) {
			form.twins = [];
		}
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
		if (result) this.updated(name, result.row);
	},

	// "is_duplicate" cancels the row and needs the reason; "not_a_duplicate" only marks it.
	async settle_duplicate(decision, reason = null) {
		const name = this.selected;
		const result = await this.call_write("settle_duplicate", {
			bank_transaction: name,
			decision,
			...(reason ? { reason } : {}),
		});
		if (!result) return false;
		// A row settled as a duplicate is cancelled and has no detail any more; the list moves on.
		if (result.row) this.updated(name, result.row);
		else this.after_done(name);
		return true;
	},

	// A row that stays open stays selected, also when it moved to another group, and the list is usable again.
	updated(name, detail = null) {
		// The row's group in the answer, where the server gives it, is opened with the row in it.
		if (detail && detail.group) {
			this.group = detail.group;
			this.collapsed = false;
		}
		this.load_rows({ start: 0, keep: name, force: true });
	},

	undo_options(voucher) {
		return read("undo_options", {
			bank_transaction: this.selected,
			voucher_doctype: voucher.doctype,
			voucher_name: voucher.name,
		});
	},

	async undo(voucher, mode, reason, name = this.selected, cancel_invoices = false) {
		const result = await this.call_write("undo", {
			bank_transaction: name,
			voucher_doctype: voucher.doctype,
			voucher_name: voucher.name,
			mode,
			reason,
			cancel_invoices: cancel_invoices ? 1 : 0,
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

	// ---- Capturing a document at the open row (docs/reconciliation.md, "Capturing a document at the bank
	// transaction"). The server reads the files, pairs them and pre-fills the form; the page keeps the person's
	// edits, asks what would be booked and confirms exactly that.

	forget_capture() {
		this.capture = null;
		this.capture_forms = [];
		this.capture_open = false;
		this.capture_tab = 0;
		this.capture_preview = null;
		this.capture_state = "idle";
		this.capture_accepted = false;
		this.capture_target = null;
	},

	// The documents waiting at the row; the working copy of a form the person already edited is kept.
	take_capture(answer) {
		const edited = new Map(this.capture_forms.map((form) => [form.id, form]));
		this.capture = answer;
		this.capture_forms = answer.documents
			.filter((capture_document) => capture_document.form)
			.map((capture_document) => edited.get(capture_document.form.id) || copy_form(capture_document.form));
		this.capture_tab = Math.min(this.capture_tab, Math.max(0, answer.documents.length - 1));
		this.capture_preview = null;
		this.capture_accepted = false;
		this.capture_target = null;
		if (!answer.documents.length) this.capture_open = false;
		this.ask_capture_preview();
	},

	async load_capture(name) {
		try {
			const answer = await read("capture_options", { bank_transaction: name });
			if (this.selected !== name || !answer.ok) return;
			this.take_capture(answer);
		} catch (error) {
			this.capture = null;
		}
	},

	// Files dropped on a row, or chosen with the button: the row is opened, the files are uploaded to it as
	// private files of Frappe, and the server takes them as documents to capture.
	async drop_files(files, name = this.selected) {
		if (!files.length || !name) return;
		if (name !== this.selected) await this.open(name, { focus: "detail" });
		this.capture_state = "uploading";
		this.refusal = null;
		try {
			const prepared = await this.call_write("prepare_drop", { bank_transaction: name });
			if (!prepared) return;
			const uploaded = [];
			// With each file the name it was dropped with: Frappe stores a file under another name when its name is
			// taken, and the server pairs a PDF with its XML by what they are and the names they came with.
			for (const file of files) uploaded.push({ name: await upload_file(file, prepared.folder), file_name: file.name });
			const answer = await this.call_write("drop_file", { bank_transaction: name, files: JSON.stringify(uploaded) });
			if (answer && this.selected === name) {
				this.take_capture(answer);
				// A refused file is deleted again, so the form stays open to say why, even with no document left.
				if (answer.refused.length) {
					this.refusal = { ok: false, reason: "refused", message: answer.refused.map((refused) => refused.message).join(" ") };
				}
				this.capture_open = answer.documents.length > 0 || answer.refused.length > 0;
			}
		} catch (error) {
			this.refusal = { ok: false, reason: "failed", message: server_sentence(error) || __("The file could not be uploaded.") };
		} finally {
			this.capture_state = "idle";
		}
	},

	open_capture() {
		if (this.capture && this.capture.documents.length) this.capture_open = true;
	},

	close_capture() {
		this.capture_open = false;
		this.refusal = null;
	},

	set_capture_tab(index) {
		this.capture_tab = index;
	},

	// The name of a supplier the person put into a form, as the server lets them read it; a name that cannot be
	// read is not shown.
	async name_capture_supplier(form) {
		if (!wants_supplier_name(form)) return;
		const supplier = form.fields.supplier.value;
		try {
			take_supplier_name(form, supplier, await read("supplier_label", { supplier }));
		} catch (error) {
			return;
		}
	},

	// What would be booked, asked again only when the forms ask the server something new.
	async ask_capture_preview() {
		const forms = this.capture_forms;
		if (!this.capture || this.capture.mode !== "invoice" || !all_complete(forms)) {
			this.capture_preview = null;
			this.capture_state = "idle";
			return;
		}
		const asked = signature(forms);
		if (this.capture_preview && this.capture_preview.signature === asked) return;
		const name = this.selected;
		this.capture_state = "previewing";
		this.capture_accepted = false;
		try {
			const answer = await write("capture_preview", { bank_transaction: name, documents: JSON.stringify(forms.map(payload)) });
			if (this.selected !== name || signature(this.capture_forms) !== asked) return;
			this.capture_preview = { ...answer, signature: asked };
		} catch (error) {
			if (this.selected === name) this.capture_preview = { ok: false, reason: "failed", message: server_sentence(error) || __("The preview could not be built.") };
		} finally {
			if (this.selected === name) this.capture_state = "idle";
		}
	},

	// Confirming is possible only on the preview of the forms as they are now.
	get capture_can_confirm() {
		const current = this.capture_preview && this.capture_preview.signature === signature(this.capture_forms);
		return Boolean(current) && can_confirm(this.capture_forms, this.capture_preview, this.capture_accepted);
	},

	async confirm_capture() {
		if (!this.capture_can_confirm || this.capture_state === "posting") return;
		const name = this.selected;
		this.capture_state = "posting";
		const result = await this.call_write("capture_post", {
			bank_transaction: name,
			documents: JSON.stringify(this.capture_forms.map(payload)),
			capture_digest: this.capture_preview.capture_digest,
			row_version: this.detail.row_version,
			accept_difference: accepted_difference(this.capture_preview, this.capture_accepted),
		});
		if (!result) {
			this.capture_state = "idle";
			return;
		}
		this.last_posted = { bank_transaction: name, voucher: result.voucher, invoices: result.invoices };
		frappe.show_alert({ message: __("Posted {0}.", [result.voucher.name]), indicator: "green" });
		this.forget_capture();
		this.after_done(name);
	},

	// A document dropped by mistake: its files are deleted again; nothing was created for it.
	async remove_document(document) {
		const name = this.selected;
		const answer = await this.call_write("remove_file", {
			bank_transaction: name,
			files: JSON.stringify(document.files.map((file) => file.name)),
		});
		if (answer && this.selected === name) this.take_capture(answer);
	},

	// The waiting files become the original of an invoice or the evidence of a voucher. For money in, the invoice
	// is chosen afterwards, so the payment shows in the preview and one key posts it.
	async attach_to(target) {
		const name = this.selected;
		const files = this.capture.documents.map((document) => document.files.map((file) => file.name)).flat();
		const answer = await this.call_write("attach_document", {
			bank_transaction: name,
			files: JSON.stringify(files),
			doctype: target.doctype,
			name: target.name,
		});
		if (!answer) return;
		frappe.show_alert({ message: __("Attached to {0}.", [target.name]), indicator: "green" });
		await this.open(name, { focus: "detail" });
		const candidate = this.detail && this.detail.candidates.find((found) => found.name === target.name);
		if (candidate) this.choose_candidate(candidate);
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
		this.load_transit();
		this.marked = [];
		this.load_rows({ start: 0 });
		return result;
	},
});

export function useStore() {
	return store;
}
