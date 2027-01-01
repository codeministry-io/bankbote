"""The methods the page calls for the proposals of the optional provider of rule proposals (docs/reconciliation.md,
"Rule proposals"). Each starts with check_access; the provider then checks the person's rights itself, and its
refusals reach the page unchanged as {"ok": false, "reason", "message"}. Without a provider the workbench can use,
or when a call fails, the answer is the workbench's own refusal `provider_unavailable` or `provider_failed`."""

import frappe
from frappe import _

from bankbote.reconciliation import posting, providers, reading, views
from bankbote.reconciliation import provider_contract as contract
from bankbote.reconciliation.api import check_access
from bankbote.reconciliation.facts import JOURNAL_ENTRY, PAYMENT_ENTRY

VAT_TRANSFER_SAVEPOINT = "bankbote_confirm_vat_transfer"
CONFIRMED_WITHOUT_TRANSFER = "vat_transfer_confirmed_without_transfer"
CONFIRMED_WITHOUT_TRANSFER_MESSAGE = (
	"The proposal booked {voucher}, which settles invoice {invoice} without the transfer of its output tax from not "
	"yet due to due that a company taxed on payments received books with each payment. Nothing was booked; book "
	"the payment with the workbench, or correct the rule."
)


# The outcomes of the check whose own sentence says what is wrong with a voucher that carries rows of the transfer,
# what the settings lack, or that the workbench books no such payment; every other failed check is a payment without
# its transfer.
PASSED_ON = (
	views.VAT_TRANSFER_NO_PAIRS,
	views.VAT_TRANSFER_UNMERGED,
	views.VAT_TRANSFER_DATE_DIFFERS,
	views.VAT_TRANSFER_NO_BANK_DATE,
	views.VAT_TRANSFER_REFUSED,
	views.VAT_TRANSFER_NO_INVOICE,
	views.VAT_TRANSFER_UNALLOCATED,
	views.VAT_TRANSFER_JOURNAL_CUSTOMER,
	views.VAT_TRANSFER_TAXATION_UNKNOWN,
	views.VAT_TRANSFER_APP_TOO_OLD,
	views.VAT_TRANSFER_APP_FAILED,
)


class _WithoutTransfer(Exception):
	def __init__(self, answer: dict) -> None:
		super().__init__(answer["reason"])
		self.answer = answer


def _vat_transfer_refusal(answer: object) -> dict | None:
	"""The refusal of a confirmed proposal whose voucher settles a sales invoice with tax not yet due of a company
	taxed on payments received without carrying the transfer of its share, or is a customer's payment without an
	invoice; None for every other answer, which is
	passed on unchanged."""
	voucher = answer.get("voucher") if isinstance(answer, dict) and answer.get("ok") else None
	if not isinstance(voucher, dict) or voucher.get("doctype") not in (PAYMENT_ENTRY, JOURNAL_ENTRY):
		return None
	doctype, name = voucher["doctype"], voucher.get("name")
	booked = (
		frappe.db.get_value(doctype, name, ["company", "posting_date"], as_dict=True)
		if isinstance(name, str)
		else None
	)
	if not booked:
		return None
	bank_date = reading.reconciled_bank_date(doctype, name)
	# A voucher reconciled with no bank row, or with rows of different dates, has no bank date: its own date says
	# how the company is taxed.
	day = bank_date or booked.posting_date
	check = reading.vat_transfer_check(
		booked.company, reading.transfer_settings(booked.company, day), doctype, name, bank_date, day
	)
	if check is None or check["passed"]:
		return None
	sentence = check["sentence"]
	if sentence["code"] in PASSED_ON:
		return contract.refusal(sentence["code"], _(sentence["template"]).format(**sentence["params"]))
	return contract.refusal(
		CONFIRMED_WITHOUT_TRANSFER, _(CONFIRMED_WITHOUT_TRANSFER_MESSAGE).format(**sentence["params"])
	)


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
	"voucher": {doctype, name}} or a refusal. For a company taxed on payments received a voucher that settles a sales
	invoice with tax not yet due stands only with the transfer of its share of tax: otherwise the voucher and what
	the provider recorded with it are rolled back and the answer is vat_transfer_confirmed_without_transfer, or
	vat_transfer_no_pairs without VAT transfer accounts, naming the voucher. So is a voucher with the transfer that is
	not dated on the bank date of the bank transaction the provider reconciled it with, the date on which the
	workbench books the transfer (vat_transfer_date_differs), or that is reconciled with none (vat_transfer_no_bank_date),
	a voucher for a case whose transfer the workbench refuses (vat_transfer_refused), and one with which a customer pays
	without an invoice or more than its invoices (vat_transfer_no_invoice, vat_transfer_journal_customer,
	vat_transfer_unallocated). While ERP-Germany does not say
	how the company is taxed on that date, a voucher that settles an invoice with tax on a VAT transfer account is
	rolled back as well (vat_transfer_taxation_unknown, vat_transfer_app_too_old, vat_transfer_app_failed)."""
	check_access("write")
	try:
		with posting.savepoint(VAT_TRANSFER_SAVEPOINT):
			answer = providers.call("confirm", decision, preview_digest)
			refusal = _vat_transfer_refusal(answer)
			if refusal is not None:
				raise _WithoutTransfer(refusal)
	except _WithoutTransfer as without:
		return without.answer
	return answer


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
