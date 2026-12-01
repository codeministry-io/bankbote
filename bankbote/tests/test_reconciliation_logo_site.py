"""The logo job and the cached logos in a site: nothing is requested without a provider and a key, only domains
of companies are requested, each once, the files are private files of the settings, and the icons of the workbench
show them. The HTTP client is a fake one; every brand and domain is invented."""

import json
from datetime import timedelta
from unittest import mock

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import now_datetime
from frappe.utils.password import set_encrypted_password

from bankbote.reconciliation import api, brands, icon_reading, icons, logo_job, logos
from bankbote.tests import helpers
from bankbote.tests import reconciliation_data as data
from bankbote.tests import reconciliation_site as s
from bankbote.tests.reconciliation_site import COMPANY

KEY = "sk_invented_key_for_tests"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
SETTINGS = "Reconciliation Settings"
ALIASES = brands.parse(
	{
		"aliases": [
			{
				"brand": "examplemarkt",
				"name": "Examplemarkt",
				"category": "retail",
				"names": ["Examplemarkt"],
				"domain": "examplemarkt.example",
			}
		]
	},
	frozenset(icons.CATEGORIES) | frozenset(icons.BRAND_CATEGORIES),
)


class FakeClient:
	def __init__(self, found: bool = True):
		self.found = found
		self.requests: list[logos.Request] = []

	def get(self, request: logos.Request, *, timeout: float) -> logos.Response:
		self.requests.append(request)
		if request.url.startswith(logos.API):
			if not self.found:
				return logos.Response(404, {}, b"{}")
			body = {"data": {"url": "https://files.example.com/logo?sig=1", "etag": "e"}}
			return logos.Response(200, {}, json.dumps(body).encode())
		return logos.Response(200, {}, PNG)

	@property
	def domains(self) -> list[str]:
		return [
			r.url.removeprefix(logos.API + "?domain=") for r in self.requests if r.url.startswith(logos.API)
		]


class LogoCase(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.site = s.make_site()

	def setUp(self):
		frappe.set_user("Administrator")
		frappe.db.delete("Bank Transaction", {"company": ["in", [COMPANY, helpers.SOUTH]]})
		self.patch = mock.patch.object(icons, "brand_table", return_value=ALIASES)
		self.patch.start()

	def tearDown(self):
		self.patch.stop()
		frappe.set_user("Administrator")
		frappe.db.rollback()
		frappe.clear_document_cache(SETTINGS, COMPANY)
		super().tearDown()

	def switch_on(self, key: str | None = KEY):
		frappe.db.set_value(SETTINGS, COMPANY, "logo_provider", "Logo.dev")
		if key:
			set_encrypted_password(SETTINGS, COMPANY, key, "logo_provider_key")
		frappe.clear_document_cache(SETTINGS, COMPANY)

	def files(self, prefix: str = logos.NAME_PREFIX) -> list[dict]:
		return frappe.get_all(
			"File",
			filters={
				"attached_to_doctype": SETTINGS,
				"attached_to_name": COMPANY,
				"file_name": ["like", f"{prefix}%"],
			},
			fields=["name", "file_name", "file_url", "is_private"],
		)

	def brand_row(self, **values) -> str:
		return s.bank_row(self.site.giro, -12.5, name="Examplemarkt Filiale 3", **values)


class NothingWithoutProviderTest(LogoCase):
	def test_without_a_provider_nothing_is_requested(self):
		self.brand_row()
		client = FakeClient()
		self.assertIsNone(logo_job.run_company(COMPANY, client))
		self.assertEqual(client.requests, [])

	def test_a_provider_without_a_key_requests_nothing(self):
		self.switch_on(key=None)
		self.brand_row()
		client = FakeClient()
		self.assertIsNone(logo_job.run_company(COMPANY, client))
		self.assertEqual(client.requests, [])

	def test_the_scheduled_job_skips_companies_without_a_provider(self):
		self.brand_row()
		with mock.patch.object(logo_job, "RequestsClient") as client:
			logo_job.run()
		client.assert_not_called()
		self.assertEqual(self.files(), [])

	def test_a_failing_company_does_not_stop_the_job_and_logs_no_text(self):
		self.switch_on()
		with (
			mock.patch.object(logo_job, "run_company", side_effect=RuntimeError("secret " + KEY)),
			mock.patch.object(frappe, "logger") as logger,
		):
			logo_job.run()
		logged = repr(logger.return_value.warning.call_args)
		self.assertNotIn(KEY, logged)
		self.assertIn("RuntimeError", logged)


class JobTest(LogoCase):
	def test_a_recognised_brand_is_fetched_once_and_cached_as_a_private_file(self):
		self.switch_on()
		self.brand_row()
		client = FakeClient()
		summary = logo_job.run_company(COMPANY, client)
		self.assertEqual((summary.saved, summary.failed), (1, 0))
		self.assertEqual(client.domains, ["examplemarkt.example"])
		(file,) = self.files()
		self.assertEqual(file.file_name, "bankbote-logo-examplemarkt.example.png")
		self.assertEqual(file.is_private, 1)
		self.assertTrue(file.file_url.startswith("/private/files/"))

		again = FakeClient()
		logo_job.run_company(COMPANY, again)
		self.assertEqual(again.requests, [])

	def test_the_key_is_sent_only_to_the_api_and_no_text_of_a_row_is_sent_at_all(self):
		self.switch_on()
		self.brand_row(description="Rechnung 4711 Max Mustermann", iban=data.CUSTOMER_IBAN)
		client = FakeClient()
		logo_job.run_company(COMPANY, client)
		sent = " ".join(request.url for request in client.requests)
		for text in ("Mustermann", "4711", "Filiale", data.CUSTOMER_IBAN, "12.5", KEY):
			self.assertNotIn(text, sent)
		for request in client.requests:
			has_key = "Authorization" in request.headers
			self.assertEqual(has_key, request.url.startswith(logos.API))

	def test_a_domain_without_a_logo_is_recorded_and_not_asked_again_for_a_while(self):
		self.switch_on()
		self.brand_row()
		logo_job.run_company(COMPANY, FakeClient(found=False))
		(marker,) = self.files("bankbote-logo-miss-")
		self.assertEqual(marker.file_name, "bankbote-logo-miss-examplemarkt.example.txt")
		self.assertEqual(self.files("bankbote-logo-examplemarkt"), [])

		client = FakeClient()
		logo_job.run_company(COMPANY, client)
		self.assertEqual(client.requests, [])

		old = now_datetime() - timedelta(days=logos.MISS_RETRY_DAYS + 1)
		frappe.db.set_value("File", marker.name, "creation", old, update_modified=False)
		logo_job.run_company(COMPANY, client)
		self.assertEqual(client.domains, ["examplemarkt.example"])
		self.assertEqual(self.files("bankbote-logo-miss-"), [])

	def test_the_website_of_a_company_is_requested_and_the_website_of_a_person_never(self):
		self.switch_on()
		frappe.db.set_value(
			"Customer", s.CUSTOMER, {"customer_type": "Individual", "website": "person.example"}
		)
		frappe.db.set_value(
			"Supplier", s.SUPPLIER, {"supplier_type": "Company", "website": "https://www.firma.example/x"}
		)
		s.bank_row(
			self.site.giro,
			50.0,
			name="Anything",
			party_type="Customer",
			party=s.CUSTOMER,
			transaction_id="p-1",
		)
		s.bank_row(
			self.site.giro,
			-60.0,
			name="Anything",
			party_type="Supplier",
			party=s.SUPPLIER,
			transaction_id="p-2",
		)
		client = FakeClient()
		logo_job.run_company(COMPANY, client)
		self.assertEqual(client.domains, ["firma.example"])

	def test_a_person_is_never_looked_up_by_the_name_of_a_brand(self):
		self.switch_on()
		frappe.db.set_value("Customer", s.CUSTOMER, "customer_type", "Individual")
		s.bank_row(
			self.site.giro,
			50.0,
			name="Examplemarkt",
			party_type="Customer",
			party=s.CUSTOMER,
			transaction_id="p-3",
		)
		client = FakeClient()
		logo_job.run_company(COMPANY, client)
		self.assertEqual(client.requests, [])

	def test_the_website_of_a_bank_is_requested(self):
		self.switch_on()
		frappe.db.set_value("Bank", helpers.BANK, "website", "https://www.testbank.example")
		client = FakeClient()
		logo_job.run_company(COMPANY, client)
		self.assertEqual(client.domains, ["testbank.example"])

	def test_a_run_asks_for_at_most_a_batch(self):
		self.switch_on()
		wanted = {f"d{number}.example" for number in range(logos.BATCH_SIZE + 5)}
		client = FakeClient()
		with (
			mock.patch.object(logo_job, "wanted_domains", return_value=wanted),
			mock.patch.object(logos, "MIN_INTERVAL", 0),
		):
			logo_job.run_company(COMPANY, client)
		self.assertEqual(len(client.domains), logos.BATCH_SIZE)

	def test_the_status_counts_the_files(self):
		self.switch_on()
		self.brand_row()
		logo_job.run_company(COMPANY, FakeClient())
		status = logo_job.status(COMPANY)
		self.assertEqual((status["cached"], status["missed"]), (1, 0))


class IconsTest(LogoCase):
	def cache(self, domain: str = "examplemarkt.example") -> str:
		return (
			frappe.get_doc(
				{
					"doctype": "File",
					"file_name": logos.logo_name(domain, "png"),
					"attached_to_doctype": SETTINGS,
					"attached_to_name": COMPANY,
					"is_private": 1,
					"content": PNG,
				}
			)
			.insert(ignore_permissions=True)
			.file_url
		)

	def rows(self) -> list[dict]:
		frappe.set_user(s.ACCOUNTANT)
		try:
			return api.rows(
				company=COMPANY, from_date=str(s.day(40)), to_date=str(s.day(0)), group="nothing_found"
			)["rows"]
		finally:
			frappe.set_user("Administrator")

	def test_a_row_of_a_brand_shows_the_cached_logo_when_a_provider_is_on(self):
		self.switch_on()
		url = self.cache()
		self.brand_row()
		(row,) = self.rows()
		self.assertEqual((row["icon"]["kind"], row["icon"]["url"]), ("image", url))
		self.assertTrue(url.startswith("/private/files/"))

	def test_without_a_provider_the_cached_logo_is_not_used(self):
		self.cache()
		self.brand_row()
		(row,) = self.rows()
		self.assertEqual(row["icon"]["kind"], "icon")

	def test_the_logo_of_the_party_website_is_shown_for_a_company_only(self):
		self.switch_on()
		url = self.cache("firma.example")
		frappe.db.set_value("Supplier", s.SUPPLIER, {"supplier_type": "Company", "website": "firma.example"})
		s.bank_row(self.site.giro, -60.0, name="Anything", party_type="Supplier", party=s.SUPPLIER)
		(row,) = self.rows()
		self.assertEqual(row["icon"]["url"], url)
		frappe.db.set_value("Supplier", s.SUPPLIER, "supplier_type", "Individual")
		(row,) = self.rows()
		self.assertEqual(row["icon"]["kind"], "initials")

	def test_the_header_shows_the_cached_logo_of_the_bank_of_an_account(self):
		self.switch_on()
		url = self.cache("testbank.example")
		frappe.db.set_value("Bank", helpers.BANK, "website", "https://www.testbank.example")
		found = icon_reading.bank_logos([{"name": self.site.giro, "company": COMPANY, "bank": helpers.BANK}])
		self.assertEqual(found, {self.site.giro: url})

	def test_no_bank_logo_without_a_provider(self):
		self.cache("testbank.example")
		frappe.db.set_value("Bank", helpers.BANK, "website", "https://www.testbank.example")
		self.assertEqual(
			icon_reading.bank_logos([{"name": self.site.giro, "company": COMPANY, "bank": helpers.BANK}]), {}
		)

	def test_a_list_costs_the_same_queries_for_few_and_for_many_rows_with_a_provider(self):
		self.switch_on()
		self.cache()

		def queries() -> int:
			self.rows()
			with mock.patch.object(frappe.db, "sql", wraps=frappe.db.sql) as sql:
				self.rows()
			return sql.call_count

		for index in range(2):
			self.brand_row(transaction_id=f"l-{index}")
		few = queries()
		for index in range(30):
			self.brand_row(transaction_id=f"m-{index}")
		self.assertEqual(queries(), few)
