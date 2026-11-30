import { createApp } from "vue";
import Workbench from "./Workbench.vue";
import { useStore } from "./store.js";

class ReconciliationWorkbench {
	constructor({ wrapper, page }) {
		this.page = page;
		this.store = useStore();
		const app = createApp(Workbench, { page });
		SetVueGlobals(app);
		this.app = app.mount(wrapper);
		this.show();
		this.store.load();
	}

	// The form of a bank transaction can open the page on it: /app/reconciliation-workbench with the route
	// option bank_transaction.
	show() {
		const name = frappe.route_options && frappe.route_options.bank_transaction;
		if (!name) return;
		frappe.route_options = null;
		this.store.open_requested(name);
	}
}

frappe.provide("bankbote.reconciliation");
bankbote.reconciliation.Workbench = ReconciliationWorkbench;
export default ReconciliationWorkbench;
