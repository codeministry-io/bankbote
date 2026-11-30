import { reactive } from "vue";

const CONTEXT = "bankbote.reconciliation.api.context";

// From the first day of the last month to today, so the rows of a month close are in view at its start.
function default_period() {
	return {
		from_date: moment().subtract(1, "months").startOf("month").format("YYYY-MM-DD"),
		to_date: frappe.datetime.get_today(),
	};
}

// The one state of the page. The header writes the selection; the list, the detail and the preview read it.
// rows stays null until the server lists bank transactions, so the list can tell "not loaded" from "none".
const store = reactive({
	loading: true,
	failed: false,
	companies: [],
	can_set_up: false,
	company: null,
	bank_account: "",
	...default_period(),
	search: "",
	rows: null,
	selected_row: null,
	candidates: [],
	preview: null,

	get bank_accounts() {
		const company = this.companies.find((row) => row.name === this.company);
		return company ? company.bank_accounts : [];
	},

	async load() {
		this.loading = true;
		this.failed = false;
		try {
			const context = await frappe.xcall(CONTEXT, {}, "GET");
			this.companies = context.companies;
			this.can_set_up = context.can_set_up;
			this.select_company(this.preferred_company());
		} catch (error) {
			this.failed = true;
		} finally {
			this.loading = false;
		}
	},

	preferred_company() {
		const names = this.companies.map((row) => row.name);
		const usual = frappe.defaults.get_user_default("Company");
		if (names.includes(this.company)) return this.company;
		if (names.includes(usual)) return usual;
		return names.length ? names[0] : null;
	},

	select_company(name) {
		this.company = name;
		this.bank_account = "";
		this.select_row(null);
	},

	select_row(row) {
		this.selected_row = row;
		this.candidates = [];
		this.preview = null;
	},
});

export function useStore() {
	return store;
}
