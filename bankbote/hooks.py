app_name = "bankbote"
app_title = "Bankbote"
app_publisher = "encircle360 GmbH"
app_description = (
	"Electronic bank statements for ERPNext: a Bank Statement per PDF, delivered by the Bankbote Connector "
	"from Hibiscus Server"
)
app_email = "oss@encircle360.com"
app_license = "AGPL-3.0-or-later"

required_apps = ["frappe/erpnext"]

# The icon of the module on the rail of ERPNext (dock/bankbote) and in the header of its sidebar.
app_include_icons = ["/assets/bankbote/icons/module-icons.svg"]

# The block Über Bankbote at the bottom of the workspace Bankbote is a Custom HTML Block, which has no module;
# bench migrate imports it anew each time, and removing the app removes it (bankbote.install.after_uninstall).
fixtures = [{"dt": "Custom HTML Block", "filters": [["name", "=", "Über Bankbote"]]}]

# The role Bankbote gets its rights on Bank Transaction and Bank Account on install and on every migrate.
after_install = ["bankbote.install.after_install"]
after_migrate = ["bankbote.install.after_migrate"]
after_uninstall = ["bankbote.install.after_uninstall"]

# The connections of a Bank Account list its Bank Statements next to what ERPNext shows there.
override_doctype_dashboards = {"Bank Account": "bankbote.dashboard.bank_account_dashboard"}

# The one job of the app: it caches the logos of the logo provider an operator switched on, and does nothing
# without one (bankbote.reconciliation.logo_job).
scheduler_events = {"hourly_long": ["bankbote.reconciliation.logo_job.run"]}
