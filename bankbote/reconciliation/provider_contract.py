"""The workbench's side of interface 1 of a provider of rule proposals, without Frappe (docs/reconciliation.md,
"Rule proposals").

A provider is an optional app that names an object under the hook `bankbote_reconciliation_providers`. This module
decides from the hook entries and the provider's `describe()` whether the workbench uses it, checks every answer of
the provider against the shapes of interface 1 before anything is handed on, and builds what a person was shown
before posting by hand, within the limits of the interface. An answer that does not have its shape counts as a
failed call; keys the interface does not name are dropped, so that the page only ever gets the keys of interface 1.
Bankbote names no provider app here or anywhere else."""

import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass

SUPPORTED = frozenset({1})
"""The interface versions this Bankbote speaks."""
ROW_LIMIT = 200
"""The most rows one call of `proposals` may name."""
SHOWN_CANDIDATES = 50
SHOWN_REASONS = 20
SHOWN_TEXT = 500
SHOWN_DIGEST = 128
ELLIPSIS = "…"

PROVIDER_UNAVAILABLE = "provider_unavailable"
PROVIDER_FAILED = "provider_failed"
INVALID_INPUT = "invalid_input"
NOT_RECORDED_REASON = "not_recorded"

SEVERAL_PROVIDERS = (
	"More than one installed app provides rule proposals, and the workbench works with one only, so no proposals "
	"are shown. Reconcile by hand and ask your administrator to keep one of these apps."
)
NOT_DESCRIBED = (
	"The app that provides rule proposals does not say which interface it speaks, so its proposals are not "
	"shown. Reconcile by hand and ask your administrator to check that app."
)
UNSUPPORTED = (
	"The app {0} speaks interface {1} for rule proposals, this Bankbote knows {2}: update one of the two apps. "
	"Until then, reconcile by hand."
)
CALL_FAILED = (
	"The app that provides rule proposals did not answer as expected, so its proposals are not available this "
	"time. You can still reconcile by hand; if this happens again, ask your administrator."
)
NO_PROVIDER = (
	"No app that provides rule proposals is installed, so there are no proposals to confirm or reject. "
	"Reconcile by hand."
)
NOT_RECORDED = (
	"Nothing was booked, because the app that provides rule proposals could not record the booking: {0}"
)
NOT_RECORDED_UNKNOWN = (
	"Nothing was booked, because the app that provides rule proposals could not record the booking. Try again; "
	"if this happens again, ask your administrator."
)
NAMES_INVALID = "Name the bank transactions as a list of their names."
MESSAGES = (
	SEVERAL_PROVIDERS,
	NOT_DESCRIBED,
	UNSUPPORTED,
	CALL_FAILED,
	NO_PROVIDER,
	NOT_RECORDED,
	NOT_RECORDED_UNKNOWN,
	NAMES_INVALID,
)

_DIGEST = re.compile(r"[0-9a-f]{64}")
_PLAIN_NAME = re.compile(r"[a-z][a-z0-9]*(?:_[a-z0-9]+)*(?:\.[a-z][a-z0-9]*(?:_[a-z0-9]+)*)*")


@dataclass(frozen=True)
class Notice:
	"""A sentence for the person: the English template, translated by the caller, and the values for its
	placeholders {0}, {1} …"""

	template: str
	values: tuple[str, ...] = ()


@dataclass(frozen=True)
class Status:
	"""Whether the workbench uses a provider in this request, the interface it speaks when it said one, the
	notice for the person when there is a provider the workbench cannot use, and the functions the provider names
	in `describe()` (None when it names none)."""

	available: bool
	interface: int | None = None
	notice: Notice | None = None
	functions: frozenset[str] | None = None


NONE = Status(False)
SEVERAL = Status(False, notice=Notice(SEVERAL_PROVIDERS))
UNDESCRIBED = Status(False, notice=Notice(NOT_DESCRIBED))


def entry(entries: object) -> tuple[str | None, Status | None]:
	"""The one hook entry to resolve, or the status without a provider: no entry is plain manual operation, more
	than one distinct entry is refused with a notice, since a row has at most one proposal of one provider."""
	distinct = list(dict.fromkeys(entries)) if isinstance(entries, list | tuple) else []
	if not distinct:
		return None, NONE
	if len(distinct) > 1:
		return None, SEVERAL
	return distinct[0], None


def described(description: object) -> Status:
	"""The status after `describe()`: usable for a supported interface, otherwise manual operation with the notice
	that says which interface the provider speaks and which this Bankbote knows."""
	if not isinstance(description, Mapping):
		return UNDESCRIBED
	app, interface = description.get("app"), description.get("interface")
	if not _is_integer(interface) or not isinstance(app, str) or not app.strip():
		return UNDESCRIBED
	if interface not in SUPPORTED:
		known = ", ".join(str(version) for version in sorted(SUPPORTED))
		return Status(False, interface, Notice(UNSUPPORTED, (app.strip(), str(interface), known)))
	return Status(True, interface, functions=_functions(description.get("functions")))


def _functions(value: object) -> frozenset[str] | None:
	"""The additive key `functions` of a description, a list of names; anything else is ignored like an unknown
	key."""
	if isinstance(value, list | tuple) and all(isinstance(name, str) for name in value):
		return frozenset(value)
	return None


def offers(status: Status, function: str, *, has_method: bool) -> bool:
	"""Whether the workbench calls an optional function of a provider it uses: as the provider names its functions
	in `describe()` when it does, otherwise as the provider object has the method."""
	if not status.available:
		return False
	return function in status.functions if status.functions is not None else has_method


def row_names(value: object) -> list[str] | None:
	"""The names of Bank Transactions, once each in their order, or None for anything but a list of names."""
	if not isinstance(value, list | tuple) or not all(
		isinstance(name, str) and name.strip() for name in value
	):
		return None
	return list(dict.fromkeys(name.strip() for name in value))


def chunks(names: Sequence[str]) -> list[list[str]]:
	"""The names in calls of at most ROW_LIMIT each."""
	return [list(names[start : start + ROW_LIMIT]) for start in range(0, len(names), ROW_LIMIT)]


class _Misfit(Exception):
	pass


Schema = Callable[[object], object]


def _is_integer(value: object) -> bool:
	return isinstance(value, int) and not isinstance(value, bool)


def _text(value: object) -> str:
	if not isinstance(value, str):
		raise _Misfit
	return value


def _name(value: object) -> str:
	if not _text(value).strip():
		raise _Misfit
	return value  # type: ignore[return-value]


def _flag(value: object) -> bool:
	if not isinstance(value, bool):
		raise _Misfit
	return value


def _integer(value: object) -> int:
	if not _is_integer(value):
		raise _Misfit
	return value  # type: ignore[return-value]


def _counted(value: object) -> int:
	if _integer(value) < 1:
		raise _Misfit
	return value  # type: ignore[return-value]


def _digest(value: object) -> str:
	if not _DIGEST.fullmatch(_text(value)):
		raise _Misfit
	return value  # type: ignore[return-value]


def _constant(expected: bool) -> Schema:
	def check(value: object) -> bool:
		if value is not expected:
			raise _Misfit
		return expected

	return check


def _maybe(schema: Schema) -> Schema:
	return lambda value: None if value is None else schema(value)


def _list(schema: Schema) -> Schema:
	def check(value: object) -> list:
		if not isinstance(value, list | tuple):
			raise _Misfit
		return [schema(item) for item in value]

	return check


def _record(**fields: Schema) -> Schema:
	"""A dict with at least these keys, each of its shape; the keys the interface does not name are dropped."""

	def check(value: object) -> dict:
		if not isinstance(value, Mapping) or not all(key in value for key in fields):
			raise _Misfit
		return {key: schema(value[key]) for key, schema in fields.items()}

	return check


def _permission(value: object) -> dict:
	permission = _record(allowed=_flag, reason=_maybe(_name), message=_maybe(_name))(value)
	if not permission["allowed"] and (permission["reason"] is None or permission["message"] is None):
		raise _Misfit
	return permission


_CHECK = _record(name=_text, title=_text, text=_text)
_VOUCHER = _record(
	title=_text,
	rows=_list(_record(label=_text, value=_text)),
	lines=_list(_record(account=_text, debit=_text, credit=_text, party=_text)),
	totals=_maybe(_record(debit=_text, credit=_text)),
	remark=_text,
)
PROPOSAL = _record(
	decision=_name,
	bank_transaction=_name,
	generation=_counted,
	rule=_record(name=_name, key=_text, version=_integer, title=_text),
	preview_digest=_digest,
	headline=_list(_text),
	voucher=_maybe(_VOUCHER),
	no_voucher=_text,
	reasons=_list(_text),
	notes=_list(_text),
	checks=_record(failed=_list(_CHECK), not_evaluated=_list(_CHECK), passed=_list(_CHECK)),
	actions=_record(confirm=_permission, reject=_permission),
)
_REFUSAL = _record(ok=_constant(False), reason=_name, message=_name)
_SUCCESS = {
	"confirm": _record(ok=_constant(True), decision=_name, voucher=_record(doctype=_name, name=_name)),
	"reject": _record(ok=_constant(True), decision=_name),
	"rule_draft": _record(ok=_constant(True), rule=_name, notes=_list(_text)),
	"record_manual": _record(ok=_constant(True), decision=_name, created=_flag),
	"record_undo": _record(ok=_constant(True), decision=_name),
}
REFUSING = ("proposals", "confirm", "reject", "rule_draft")
"""The methods that answer a refusal; `record_manual` and `record_undo` raise instead."""


def _rows(asked: Sequence[str]) -> Schema:
	def check(value: object) -> dict:
		if not isinstance(value, Mapping):
			raise _Misfit
		rows = {}
		for name, proposal in value.items():
			if name not in asked:
				raise _Misfit
			fitted = _maybe(PROPOSAL)(proposal)
			if fitted is not None and fitted["bank_transaction"] != name:
				raise _Misfit
			rows[name] = fitted
		return rows

	return check


def fit(method: str, answer: object, asked: Sequence[str] = ()) -> dict | None:
	"""The answer of a provider method in the shape of interface 1, with only the keys it names, or None when it
	does not have that shape. A refusal is `{"ok": False, "reason", "message"}`; for `proposals`, `asked` are the
	names of the call, and an answer about another row does not fit."""
	success = _record(ok=_constant(True), rows=_rows(asked)) if method == "proposals" else _SUCCESS[method]
	refusing = isinstance(answer, Mapping) and answer.get("ok") is False and method in REFUSING
	try:
		return (_REFUSAL if refusing else success)(answer)  # type: ignore[return-value]
	except _Misfit:
		return None


def refusal(reason: str, message: str) -> dict:
	return {"ok": False, "reason": reason, "message": message}


def chosen_references(kind: object, choice: object) -> list[dict]:
	"""The candidates a person chose for a posting, each as {doctype, name} once, in the order chosen: the voucher
	assigned, or every invoice paid; none for a posting that chose no candidate, such as one to an account."""
	if not isinstance(choice, Mapping):
		return []
	if kind == "pay_invoices":
		invoices = choice.get("invoices")
		chosen = list(invoices) if isinstance(invoices, list | tuple) else []
	elif kind == "assign_voucher":
		chosen = [choice]
	else:
		return []
	references = [_reference(item) for item in chosen]
	return list({tuple(item.values()): item for item in references if item is not None}.values())


def _reference(item: object) -> dict | None:
	if not isinstance(item, Mapping):
		return None
	doctype, name = item.get("doctype"), item.get("name")
	if isinstance(doctype, str) and doctype.strip() and isinstance(name, str) and name.strip():
		return {"doctype": doctype, "name": name}
	return None


def _shortened(text: str) -> str:
	text = text.strip()
	return text if len(text) <= SHOWN_TEXT else text[: SHOWN_TEXT - len(ELLIPSIS)].rstrip() + ELLIPSIS


def _shown_candidate(view: Mapping, translate: Callable[[str], str]) -> dict:
	rank, kind = view["rank"], view["kind"]
	if not _is_integer(rank) or rank < 1 or not isinstance(kind, str) or not _PLAIN_NAME.fullmatch(kind):
		raise ValueError("candidates")
	doctype, name = view.get("doctype") or "", view.get("name") or ""
	sentences = [
		_shortened(translate(reason["template"]).format_map(reason["params"])) for reason in view["reasons"]
	]
	return {
		"rank": rank,
		"kind": kind,
		"reference": {"doctype": doctype, "name": name} if doctype.strip() and name.strip() else None,
		"reasons": [sentence for sentence in sentences if sentence][:SHOWN_REASONS],
	}


def _indexes(candidates: Sequence[Mapping], chosen: Mapping | Sequence[Mapping] | None) -> list[int]:
	if chosen is None:
		return []
	wanted = {
		(item.get("doctype"), item.get("name"))
		for item in ([chosen] if isinstance(chosen, Mapping) else chosen)
	}
	return [
		index for index, view in enumerate(candidates) if (view.get("doctype"), view.get("name")) in wanted
	]


def shown(
	candidates: Sequence[Mapping],
	chosen: Mapping | Sequence[Mapping] | None,
	preview_digest: str,
	translate: Callable[[str], str],
) -> dict:
	"""What a person was shown before posting by hand, as `record_manual` takes it: the candidates of the detail
	view in their order with rank, kind, the document they name and their reasons as the person read them
	(`translate` gives the template in the person's language); `chosen`, the index of the one candidate chosen, the
	list of the indexes in the order of the page when the person chose several (such as invoices paid together),
	or None; and the digest of the preview. `chosen` comes in as the references of chosen_references (or one
	reference). At most SHOWN_CANDIDATES candidates: chosen ones further down take the last places, so the order
	stays that of the page; of more than SHOWN_CANDIDATES chosen ones, the first are kept. At most SHOWN_REASONS
	reasons, each shortened to SHOWN_TEXT characters. Raises ValueError for candidates or a digest the workbench
	itself got wrong."""
	digest = preview_digest.strip() if isinstance(preview_digest, str) else ""
	if not 0 < len(digest) <= SHOWN_DIGEST:
		raise ValueError("preview_digest")
	picked = _indexes(candidates, chosen)[:SHOWN_CANDIDATES]
	others = [index for index in range(len(candidates)) if index not in picked]
	kept = sorted(picked + others[: SHOWN_CANDIDATES - len(picked)])
	positions = [kept.index(index) for index in picked]
	return {
		"candidates": [_shown_candidate(candidates[index], translate) for index in kept],
		"chosen": None if not positions else positions[0] if len(positions) == 1 else positions,
		"preview_digest": digest,
	}
