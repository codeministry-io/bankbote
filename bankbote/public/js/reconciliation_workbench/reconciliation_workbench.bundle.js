import { createApp } from "vue";
import Workbench from "./Workbench.vue";
import { useStore } from "./store.js";

class ReconciliationWorkbench {
	constructor({ wrapper, page }) {
		this.page = page;
		this.store = useStore();
		const app = createApp(Workbench);
		SetVueGlobals(app);
		this.app = app.mount(wrapper);
		this.store.load();
	}
}

frappe.provide("bankbote.reconciliation");
bankbote.reconciliation.Workbench = ReconciliationWorkbench;
export default ReconciliationWorkbench;
