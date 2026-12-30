"""The app as bench installs it, read from the files without a bench: its package data, its hooks and the one
version it shares with the connector."""

import re
import tomllib
from pathlib import Path
from unittest import TestCase

from bankbote import __version__, hooks

APP = Path(__file__).resolve().parents[1]
ROOT = APP.parent
GRADLE_BUILD = ROOT / "connector" / "build.gradle.kts"
# docs/development.md, "A release": X.Y.Z of the connector is X.Y.Z of the app, X.Y.Z-SNAPSHOT is X.Y.Z.dev0.
RELEASE = re.compile(r"(\d+)\.(\d+)\.(\d+)")
SNAPSHOT = re.compile(r"(\d+)\.(\d+)\.(\d+)-SNAPSHOT")


def connector_version() -> str:
	(version,) = re.findall(r'^version = "([^"]+)"$', GRADLE_BUILD.read_text(encoding="utf-8"), re.MULTILINE)
	return version


def app_version_for(connector: str) -> str:
	if RELEASE.fullmatch(connector):
		return connector
	if match := SNAPSHOT.fullmatch(connector):
		return f"{match[1]}.{match[2]}.{match[3]}.dev0"
	raise ValueError(f"not a version of the connector: {connector}")


class VersionTest(TestCase):
	def test_maps_a_release_and_a_snapshot(self):
		self.assertEqual(app_version_for("1.2.3"), "1.2.3")
		self.assertEqual(app_version_for("0.4.0-SNAPSHOT"), "0.4.0.dev0")
		for wrong in ("1.2", "1.2.3-rc1", "v1.2.3"):
			with self.subTest(version=wrong), self.assertRaises(ValueError):
				app_version_for(wrong)

	def test_the_app_carries_the_version_of_the_connector(self):
		self.assertEqual(__version__, app_version_for(connector_version()))


class PackageTest(TestCase):
	def setUp(self):
		self.project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))

	def test_names_the_app_its_licence_and_the_versions_of_frappe_and_erpnext(self):
		project = self.project["project"]
		self.assertEqual(project["name"], "bankbote")
		self.assertEqual(project["license"], "AGPL-3.0-or-later")
		self.assertEqual(project["dynamic"], ["version"])
		self.assertEqual(project["requires-python"], ">=3.14")
		self.assertEqual(
			project["dependencies"],
			[
				"einvoice-parser @ git+https://github.com/encircle360-oss/einvoice-parser"
				"@8bd305dcaf736716451f29d172d5b234ce9ff8f6"
			],
		)
		self.assertEqual(
			self.project["tool"]["bench"]["frappe-dependencies"],
			{"frappe": ">=16.0.0,<17.0.0", "erpnext": ">=16.0.0,<17.0.0"},
		)
		self.assertEqual(self.project["build-system"]["build-backend"], "flit_core.buildapi")

	def test_the_package_is_the_only_python_package_of_the_repository(self):
		"""flit builds the package named like the project; the connector holds no Python."""
		packages = sorted(path.parent.name for path in ROOT.glob("*/__init__.py"))
		self.assertEqual(packages, ["bankbote"])
		self.assertEqual(list((ROOT / "connector").rglob("*.py")), [])

	def test_hooks_name_the_app_and_need_erpnext(self):
		self.assertEqual((hooks.app_name, hooks.app_title), ("bankbote", "Bankbote"))
		self.assertEqual(hooks.app_publisher, "encircle360 GmbH")
		self.assertEqual(hooks.app_license, "AGPL-3.0-or-later")
		self.assertEqual(hooks.required_apps, ["frappe/erpnext"])
		self.assertEqual(
			(APP / "modules.txt").read_text(encoding="utf-8"), "Bankbote\nBankbote Reconciliation\n"
		)

	def test_hooks_install_the_role_and_the_connections_of_the_bank_account(self):
		self.assertEqual(hooks.after_install, ["bankbote.install.after_install"])
		self.assertEqual(hooks.after_migrate, ["bankbote.install.after_migrate"])
		self.assertEqual(
			hooks.override_doctype_dashboards, {"Bank Account": "bankbote.dashboard.bank_account_dashboard"}
		)

	def test_the_app_changes_nothing_else_a_user_sees(self):
		"""No property setters, no scripts on stock forms, no scheduler beyond the one job of the logo provider, no
		apps screen entry; the custom fields of structured bank data come from bankbote.install, not from
		fixtures."""
		names = {name for name in vars(hooks) if not name.startswith("_")}
		self.assertEqual(
			sorted(
				names
				& {
					"doctype_js",
					"doctype_list_js",
					"app_include_js",
					"app_include_css",
					"doc_events",
					"add_to_apps_screen",
					"override_doctype_class",
					"override_whitelisted_methods",
					"permission_query_conditions",
					"has_permission",
					"website_route_rules",
				}
			),
			[],
		)
		self.assertEqual(
			hooks.fixtures, [{"dt": "Custom HTML Block", "filters": [["name", "=", "Über Bankbote"]]}]
		)

	def test_the_one_scheduled_job_is_the_logo_job(self):
		self.assertEqual(hooks.scheduler_events, {"hourly_long": ["bankbote.reconciliation.logo_job.run"]})
