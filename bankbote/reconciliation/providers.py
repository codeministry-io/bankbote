"""The optional provider of rule proposals (docs/reconciliation.md, "Rule proposals"): an app that names an object
under the hook `bankbote_reconciliation_providers`. The hook is read on every call and its entry resolved with
frappe.get_attr; Bankbote imports nothing of a provider app and names none.

The provider runs in the request of the person and in its transaction. A provider that is missing, speaks another
interface or fails leaves the workbench in manual operation with a notice, and booking by hand stays possible. The
exception is recording a booking by hand: `after_post` raises when the provider cannot record it, so that the
caller rolls back its booking and no voucher stands without its entry in the provider's log."""

from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager, suppress
from dataclasses import dataclass

import frappe
from frappe import _
from frappe.utils import strip_html

from bankbote.reconciliation import provider_contract as contract
from bankbote.reconciliation import reading

HOOK = "bankbote_reconciliation_providers"
UNDO = "record_undo"
"""The optional method that records an undo with the person's reason: called when the provider names it in the
`functions` of `describe()`, or, when it names no functions, when the provider object has it."""
# The refusal of record_undo for a voucher no decision by hand records: there is nothing to tell, so the undo
# goes on.
NOTHING_RECORDED_BY_HAND = "not_recorded_by_hand"
SAVEPOINT = "bankbote_provider_call"
LOG_TITLE = "Bankbote: the provider of rule proposals failed"


class NotRecorded(frappe.ValidationError):
	"""The provider could not record a booking by hand; the caller rolls its booking back. `reason` is the code of
	the workbench's refusal and the message says what is wrong in the person's language."""

	reason = contract.NOT_RECORDED_REASON


@dataclass(frozen=True)
class Found:
	provider: object | None
	status: contract.Status


@contextmanager
def _quiet() -> Iterator[None]:
	"""Drops what a failed provider left for the desk: the workbench says it with its own notice instead."""
	log = frappe.local.message_log
	count = len(log)
	try:
		yield
	except Exception:
		del log[count:]
		raise


def _log_failure() -> None:
	# A failing error log must not turn manual operation into an error of the page.
	with suppress(Exception):
		frappe.log_error(title=LOG_TITLE, defer_insert=True)


def find() -> Found:
	"""The provider this request uses, or none with the status that says why."""
	entry, status = contract.entry(frappe.get_hooks(HOOK))
	if status is not None:
		return Found(None, status)
	try:
		with _quiet():
			provider = frappe.get_attr(entry)
			description = provider.describe()
	except Exception:
		_log_failure()
		return Found(None, contract.UNDESCRIBED)
	status = contract.described(description)
	return Found(provider if status.available else None, status)


def _notice(status: contract.Status) -> str | None:
	if status.notice is None:
		return None
	return _(status.notice.template).format(*status.notice.values)


def status() -> dict:
	"""Whether the workbench uses a provider now, its interface and the notice for the person."""
	found = find()
	return {
		"available": found.status.available,
		"interface": found.status.interface,
		"message": _notice(found.status),
	}


def _unavailable(found: Found) -> dict:
	return contract.refusal(contract.PROVIDER_UNAVAILABLE, _notice(found.status) or _(contract.NO_PROVIDER))


def _failed() -> dict:
	return contract.refusal(contract.PROVIDER_FAILED, _(contract.CALL_FAILED))


def _call(
	found: Found, method: str, *args: object, asked: Sequence[str] = (), writes: bool = False
) -> dict | None:
	"""The provider's answer in the shape of interface 1, or None when the call failed or the answer does not fit.
	A call that writes runs after a savepoint and is rolled back to it when it fails."""
	if writes:
		frappe.db.savepoint(SAVEPOINT)
	try:
		with _quiet():
			fitted = contract.fit(method, getattr(found.provider, method)(*args), asked)
	except Exception:
		fitted = None
	if fitted is None:
		_log_failure()
		if writes:
			frappe.db.rollback(save_point=SAVEPOINT)
	return fitted


def _proposals(found: Found, names: Sequence[str]) -> dict:
	"""The answer of `proposals` for the rows, in calls of at most 200 names. A call that fails is asked again in
	halves, so that a row the provider fails for costs only itself: its name goes to ``unasked``. A refusal is
	passed on; when no row could be asked at all, the call failed."""
	rows: dict = {}
	unasked: list[str] = []
	for chunk in contract.chunks(names):
		answer = _call(found, "proposals", chunk, asked=chunk)
		if answer is None:
			rows.update(_halves(found, chunk, unasked))
		elif not answer["ok"]:
			return answer
		else:
			rows.update(answer["rows"])
	if unasked and len(unasked) == len(names):
		return _failed()
	return {"ok": True, "rows": rows, "unasked": unasked}


def _halves(found: Found, names: Sequence[str], unasked: list[str]) -> dict:
	if len(names) == 1:
		unasked.append(names[0])
		return {}
	rows: dict = {}
	middle = len(names) // 2
	for half in (names[:middle], names[middle:]):
		answer = _call(found, "proposals", half, asked=half)
		if answer is None:
			rows.update(_halves(found, half, unasked))
		elif not answer["ok"]:
			unasked.extend(half)
		else:
			rows.update(answer["rows"])
	return rows


def proposals(names: Sequence[str]) -> dict:
	"""The answer of `proposals` for the rows, asked in calls of at most 200 names and merged; the provider's
	refusal unchanged, or the workbench's own when there is no provider to ask or a call failed."""
	found = find()
	if not found.status.available:
		return _unavailable(found)
	answer = _proposals(found, names)
	answer.pop("unasked", None)
	return answer


def proposal_lookup() -> reading.Proposals:
	"""The provider as the reading of the site takes it (reading.Proposals): reading.NO_PROPOSALS without a provider
	the workbench uses, so the list has no group of proposals; otherwise available, with a look-up that gives the
	names of the rows that have an open proposal, asked in calls of at most 200 names. When a call fails or is
	refused, the look-up gives no row, so every row is reconciled by hand in this request; the page learns why
	from provider_api.proposals, which answers the workbench's refusal `provider_failed`."""
	found = find()
	if not found.status.available:
		return reading.NO_PROPOSALS

	def lookup(bank_transactions: Sequence[str]) -> frozenset[str]:
		names = contract.row_names(bank_transactions)
		if names is None:
			raise ValueError("bank_transactions is not a list of names")
		answer = _proposals(found, names)
		if not answer["ok"]:
			return reading.Proposed(unasked=len(names))
		return reading.Proposed(
			(name for name, proposal in answer["rows"].items() if proposal is not None),
			unasked=len(answer["unasked"]),
		)

	return reading.Proposals(True, lookup)


def call(method: str, *args: object) -> dict:
	"""`confirm`, `reject` or `rule_draft` of the provider: its answer, its refusal unchanged, or the workbench's
	refusal when there is no provider to ask or the call failed. What a failed call wrote is rolled back."""
	found = find()
	if not found.status.available:
		return _unavailable(found)
	return _call(found, method, *args, writes=True) or _failed()


def _record(
	method: Callable,
	check: Callable[[object], dict | None],
	*args: object,
	nothing: frozenset[str] = frozenset(),
) -> dict | None:
	try:
		with _quiet():
			answer = method(*args)
	except Exception as error:
		if getattr(error, "reason", None) in nothing:
			return None
		sentence = getattr(error, "reason", None) and strip_html(str(error)).strip()
		if not sentence:
			_log_failure()
		message = _(contract.NOT_RECORDED).format(sentence) if sentence else _(contract.NOT_RECORDED_UNKNOWN)
		raise NotRecorded(message) from error
	fitted = check(answer)
	if fitted is None:
		_log_failure()
		raise NotRecorded(_(contract.NOT_RECORDED_UNKNOWN))
	return fitted


def after_post(bank_transaction: str, result: dict, shown: dict) -> dict | None:
	"""Records a booking by hand with the provider, in the caller's transaction, after the voucher `result`
	({doctype, name}) was posted or assigned and reconciled with the row. `shown` is what the person saw: the
	`candidates` of the detail view in their order, the `chosen` candidates as a list of {doctype, name}
	(contract.chosen_references), and the `preview_digest` of the preview. Returns the provider's answer, or None
	without a provider the workbench uses. Raises NotRecorded when the provider cannot record it: the caller then
	rolls its booking back, for example to the savepoint it took before posting."""
	found = find()
	if not found.status.available:
		return None
	record = contract.shown(shown["candidates"], shown["chosen"], shown["preview_digest"], _)
	return _record(
		found.provider.record_manual,
		lambda answer: contract.fit("record_manual", answer),
		bank_transaction,
		result,
		record,
	)


def after_undo(bank_transaction: str, result: dict, reason: str) -> dict | None:
	"""Tells the provider that the person undid the voucher `result` ({doctype, name}) of the row with `reason`, in
	the caller's transaction, when the provider offers UNDO (contract.offers); otherwise nothing. Returns the
	provider's answer {"ok": True, "decision"}, or None when the provider refuses with NOTHING_RECORDED_BY_HAND
	because no booking by hand of that voucher was recorded. Raises NotRecorded like after_post when the provider cannot record
	it, also when it names the function but does not have it: the caller then rolls the undo back."""
	found = find()
	if not contract.offers(found.status, UNDO, has_method=callable(getattr(found.provider, UNDO, None))):
		return None
	return _record(
		lambda *args: getattr(found.provider, UNDO)(*args),
		lambda answer: contract.fit(UNDO, answer),
		bank_transaction,
		result,
		reason,
		nothing=frozenset({NOTHING_RECORDED_BY_HAND}),
	)
