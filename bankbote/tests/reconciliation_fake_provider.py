"""A provider of rule proposals for the tests, built from the description of interface 1 alone: each method answers
in the shapes of the interface, and a test changes what it answers through the attributes of PROVIDER. The tests
register it under the hook with `patch_hooks`; no hooks.py names it."""

from collections.abc import Callable

import frappe

ENTRY = "bankbote.tests.reconciliation_fake_provider.PROVIDER"
SECOND_ENTRY = "bankbote.tests.reconciliation_fake_provider.SECOND"
NOTE = "Recorded by the fake provider"


class Refused(frappe.ValidationError):
	"""A refusal of record_manual, as interface 1 raises it: the reason code as an attribute, the sentence as the
	message."""

	def __init__(self, reason: str, message: str) -> None:
		super().__init__(message)
		self.reason = reason


def proposal(name: str, decision: str = "DEC-0001") -> dict:
	return {
		"decision": decision,
		"bank_transaction": name,
		"generation": 1,
		"rule": {"name": "RULE-0001", "key": "bank.rent", "version": 1, "title": "Rent"},
		"preview_digest": "0" * 64,
		"headline": ["A payment of 950.00 EUR.", "Book it as rent."],
		"voucher": {
			"title": "Bank Entry",
			"rows": [{"label": "Posting Date", "value": "02.11.2026"}],
			"lines": [
				{"account": "Rent", "debit": "950.00", "credit": "", "party": ""},
				{"account": "Bank", "debit": "", "credit": "950.00", "party": ""},
			],
			"totals": {"debit": "950.00", "credit": "950.00"},
			"remark": "",
		},
		"no_voucher": "",
		"reasons": ["The IBAN is that of the landlord."],
		"notes": ["The rule runs in the mode Proposal, so a person confirms."],
		"checks": {"failed": [], "not_evaluated": [], "passed": []},
		"actions": {
			"confirm": {"allowed": True, "reason": None, "message": None},
			"reject": {"allowed": True, "reason": None, "message": None},
		},
	}


class FakeProvider:
	def __init__(self) -> None:
		self.reset()

	def reset(self) -> None:
		self.interface: object = 1
		self.with_proposal: set[str] = set()
		self.answers: dict[str, object] = {}
		self.raises: dict[str, Exception] = {}
		self.calls: list[tuple] = []
		self.writes = False
		self.functions: list[str] | None = None
		self.books: Callable[[], dict] | None = None

	def _answer(self, method: str, default: object) -> object:
		if method in self.raises:
			frappe.msgprint(f"{NOTE}: {method} failed")
			raise self.raises[method]
		return self.answers.get(method, default)

	def _write(self, text: str) -> None:
		"""Something the provider stores in the caller's transaction, to see it stand or fall with the caller."""
		if self.writes:
			frappe.get_doc({"doctype": "ToDo", "description": f"{NOTE}: {text}"}).insert(
				ignore_permissions=True
			)

	def describe(self) -> dict:
		self.calls.append(("describe",))
		description = {"app": "fake_rules", "version": "0.0.0", "interface": self.interface}
		if self.functions is not None:
			description["functions"] = self.functions
		return self._answer("describe", description)

	def proposals(self, bank_transactions):
		self.calls.append(("proposals", list(bank_transactions)))
		if len(bank_transactions) > 200:
			return {"ok": False, "reason": "too_many_rows", "message": "At most 200 rows."}
		rows = {name: proposal(name) if name in self.with_proposal else None for name in bank_transactions}
		return self._answer("proposals", {"ok": True, "rows": rows})

	def confirm(self, decision, preview_digest):
		"""Confirms the proposal; with `books` set, it books the voucher of the proposal through it, records its
		decision in the same transaction and answers with the voucher booked."""
		self.calls.append(("confirm", decision, preview_digest))
		voucher = self.books() if self.books else {"doctype": "Journal Entry", "name": "JV-1"}
		self._write("confirm")
		return self._answer("confirm", {"ok": True, "decision": decision, "voucher": voucher})

	def reject(self, decision, reason):
		self.calls.append(("reject", decision, reason))
		self._write("reject")
		return self._answer("reject", {"ok": True, "decision": decision})

	def record_manual(self, bank_transaction, result, shown):
		self.calls.append(("record_manual", bank_transaction, result, shown))
		self._write("record_manual")
		return self._answer("record_manual", {"ok": True, "decision": "DEC-0002", "created": True})

	def rule_draft(self, decision):
		self.calls.append(("rule_draft", decision))
		self._write("rule_draft")
		return self._answer("rule_draft", {"ok": True, "rule": "bank.example-1", "notes": []})


class UndoingProvider(FakeProvider):
	"""A provider that also has record_undo, which a provider may offer next to the six methods of interface 1."""

	def record_undo(self, bank_transaction, result, reason):
		self.calls.append(("record_undo", bank_transaction, result, reason))
		self._write("record_undo")
		return self._answer("record_undo", {"ok": True, "decision": "DEC-0003"})


PROVIDER = FakeProvider()
SECOND = FakeProvider()
UNDOING = UndoingProvider()
UNDOING_ENTRY = "bankbote.tests.reconciliation_fake_provider.UNDOING"
