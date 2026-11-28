"""The connections of a Bank Account: ERPNext declares them in the links of its DocType, which Frappe turns into
the groups of the dashboard before it calls this hook (frappe/model/meta.py, get_dashboard_data)."""

GROUP = "Statements"
DOCTYPE = "Bank Statement"
FIELD = "bank_account"


def bank_account_dashboard(data):
	"""The groups ERPNext shows, and after them a group with the Bank Statements of the account."""
	data.setdefault("transactions", [])
	if not any(DOCTYPE in group.get("items", []) for group in data["transactions"]):
		data["transactions"].append({"label": GROUP, "items": [DOCTYPE], "fieldnames": {DOCTYPE: FIELD}})
	data.setdefault("non_standard_fieldnames", {})[DOCTYPE] = FIELD
	return data
