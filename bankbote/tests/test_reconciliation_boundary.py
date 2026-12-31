"""The pure modules of the reconciliation stay without Frappe, and the connector's part of the app does not depend
on the reconciliation."""

import ast
import sys
from pathlib import Path
from unittest import TestCase

APP = Path(__file__).resolve().parents[1]
PURE = (
	"money",
	"facts",
	"ranking",
	"transfers",
	"allocation",
	"discount",
	"views",
	"settings",
	"number_patterns",
	"header",
	"icons",
	"logos",
	"brands",
	"provider_contract",
	"document_data",
	"einvoice",
	"capture",
	"capture_names",
	"capture_bundle",
	"voucher_spec",
	"cash_accounting",
	"safe_pattern",
)
# The only module outside the reconciliation that its pure modules may import: the names of the app's fields.
ALLOWED = {"bankbote.bank_transaction_fields"}
# The e-invoice reader of the app family, and the PDF library of Frappe 16 for the text of a PDF.
EXTRA = {"einvoice": {"einvoice_parser"}, "capture_bundle": {"pypdf"}}


def imports(path: Path) -> set[str]:
	found = set()
	for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
		if isinstance(node, ast.Import):
			found |= {alias.name for alias in node.names}
		elif isinstance(node, ast.ImportFrom):
			found |= {node.module} | {f"{node.module}.{alias.name}" for alias in node.names}
	return found


class BoundaryTest(TestCase):
	def test_the_pure_modules_import_only_the_standard_library_each_other_and_the_field_names(self):
		for name in PURE:
			with self.subTest(module=name):
				foreign = {
					module
					for module in imports(APP / "reconciliation" / f"{name}.py")
					if module.split(".")[0] not in sys.stdlib_module_names
					and not module.startswith("bankbote.reconciliation")
					and module not in ALLOWED
					and module.split(".")[0] not in EXTRA.get(name, set())
					and module != "bankbote"
				}
				self.assertEqual(foreign, set())

	def test_the_connectors_part_of_the_app_does_not_import_the_reconciliation(self):
		for name in ("api.py", "install.py", "bank_transaction_fields.py", "rules.py"):
			with self.subTest(module=name):
				self.assertEqual(
					{module for module in imports(APP / name) if "reconciliation" in module}, set()
				)

	def test_the_settings_form_and_the_patch_read_the_tax_regime_without_the_reading_of_the_workbench(self):
		"""The settings and the patch must import where the e-invoice reader is not installed yet, as on a site that
		takes the app without pip; the reading of the workbench imports it, the tax regime module does not."""
		for path in (
			APP
			/ "bankbote_reconciliation"
			/ "doctype"
			/ "reconciliation_settings"
			/ "reconciliation_settings.py",
			APP / "patches" / "report_cash_accounting_mark.py",
			APP / "reconciliation" / "tax_regime.py",
		):
			with self.subTest(module=path.name):
				found = imports(path)
				self.assertNotIn("bankbote.reconciliation.reading", found)
				self.assertNotIn("bankbote.reconciliation.document_sources", found)
				self.assertNotIn("bankbote.reconciliation.einvoice", found)
