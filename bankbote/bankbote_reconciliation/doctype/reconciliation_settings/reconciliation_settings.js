// The account fields offer only what the server accepts (bankbote/reconciliation/settings.py).
frappe.ui.form.on("Reconciliation Settings", {
	setup(frm) {
		frm.set_query("transit_account", () => ({
			filters: {
				company: frm.doc.company,
				is_group: 0,
				disabled: 0,
				account_type: ["not in", ["Bank", "Cash"]],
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
	},

	company(frm) {
		// An account of the company chosen before no longer fits.
		frm.set_value("transit_account", null);
		frm.set_value("fee_account", null);
	},
});
