"""A provider of document data for the tests, built from the interface alone: `describe()` and `document_data()`
answer as the contract in docs/reconciliation.md says, and a test changes what they answer through the attributes
of PROVIDER. The tests register it under the hook with `patch_hooks`; no hooks.py names it."""

ENTRY = "bankbote.tests.document_data_fake_provider.PROVIDER"
SECOND_ENTRY = "bankbote.tests.document_data_fake_provider.SECOND"
LABEL = "Scan reader (test)"


def answer(**changes: object) -> dict:
	"""An answer with the label, a note of confidence, a number and a gross amount."""
	return {
		"source": LABEL,
		"confidence": "Read from a scan.",
		"number": "SCAN-1",
		"currency": "EUR",
		"totals": {"gross": "238.00"},
		**changes,
	}


class FakeDocumentDataProvider:
	def __init__(self) -> None:
		self.reset()

	def reset(self) -> None:
		self.description: object = {"app": "fake_scan_reader", "version": "0.0.0", "interface": 1}
		self.answers: dict[str, object] = {}
		self.default: object = None
		self.raises: Exception | None = None
		self.calls: list[tuple[str, str]] = []

	def describe(self) -> object:
		if isinstance(self.description, Exception):
			raise self.description
		return self.description

	def document_data(self, doctype: str, name: str) -> object:
		self.calls.append((doctype, name))
		if self.raises is not None:
			raise self.raises
		return self.answers.get(name, self.default)


PROVIDER = FakeDocumentDataProvider()
SECOND = FakeDocumentDataProvider()
