frappe.pages["reconciliation-workbench"].on_page_load = function (wrapper) {
	frappe.ui.make_app_page({
		parent: wrapper,
		title: __("Reconciliation Workbench"),
		single_column: true,
	});

	frappe.require("reconciliation_workbench.bundle.js").then(() => {
		wrapper.workbench = new bankbote.reconciliation.Workbench({
			wrapper: $(wrapper).find(".layout-main-section").get(0),
			page: wrapper.page,
		});
	});
};

frappe.pages["reconciliation-workbench"].on_page_show = function (wrapper) {
	wrapper.workbench?.show();
};
