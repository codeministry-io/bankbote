"""The methods the page calls for the proposals of the optional provider of rule proposals (docs/reconciliation.md,
"Rule proposals"). Each starts with check_access; the provider then checks the person's rights itself, and its
refusals reach the page unchanged as {"ok": false, "reason", "message"}. Without a provider the workbench can use,
or when a call fails, the answer is the workbench's own refusal `provider_unavailable` or `provider_failed`."""

import frappe
from frappe import _

from bankbote.reconciliation import provider_contract as contract
from bankbote.reconciliation import providers
from bankbote.reconciliation.api import check_access


@frappe.whitelist(methods=["GET"])
def status() -> dict:
	"""Whether the page shows rule proposals: `available`, the `interface` the provider speaks when it said one,
	and the `message` for the person when there is a provider the workbench cannot use."""
	check_access("read")
	return providers.status()


@frappe.whitelist(methods=["GET"])
def proposals(bank_transactions: str | list | None = None) -> dict:
	"""The open proposals of the rows named in `bank_transactions` (a JSON list of names), as interface 1 answers
	`proposals`: {"ok": true, "rows": {name: proposal or null}}. Any number of rows; the provider is asked for at
	most 200 at a time."""
	check_access("read")
	try:
		names = contract.row_names(frappe.parse_json(bank_transactions))
	except ValueError:
		names = None
	if names is None:
		return contract.refusal(contract.INVALID_INPUT, _(contract.NAMES_INVALID))
	return providers.proposals(names)


@frappe.whitelist(methods=["POST"])
def confirm(decision: str | None = None, preview_digest: str | None = None) -> dict:
	"""Posts the voucher of a proposal exactly as it was shown, through the provider: {"ok": true, "decision",
	"voucher": {doctype, name}} or a refusal."""
	check_access("write")
	return providers.call("confirm", decision, preview_digest)


@frappe.whitelist(methods=["POST"])
def reject(decision: str | None = None, reason: str | None = None) -> dict:
	"""Rejects a proposal with the person's reason, through the provider: {"ok": true, "decision"} or a refusal."""
	check_access("write")
	return providers.call("reject", decision, reason)


@frappe.whitelist(methods=["POST"])
def rule_draft(decision: str | None = None) -> dict:
	"""Saves a draft of a rule made from a decision, through the provider: {"ok": true, "rule", "notes"} or a
	refusal. It changes no bank transaction, so reading them is enough here; the provider decides who may write
	rules."""
	check_access("read")
	return providers.call("rule_draft", decision)
