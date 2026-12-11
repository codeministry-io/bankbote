"""The visual harness of the Reconciliation Workbench (bankbote/tests/workbench_harness): its fixtures are the
view models of the server, built from invented data, and cover the cases that are hard to lay out; the harness
is development tooling that the app neither ships in its bundle nor imports."""

import json
import re
from datetime import date
from decimal import Decimal
from pathlib import Path
from unittest import TestCase

from bankbote.reconciliation import brands, icons, views
from bankbote.tests.workbench_harness import fixtures

APP = Path(__file__).resolve().parents[1]
HARNESS = APP / "tests" / "workbench_harness"
IBAN = re.compile(r"\bDE\d{2}(?: ?\d{4}){4} ?\d{2}\b")


def valid(iban: str) -> bool:
	digits = iban.replace(" ", "")
	return int(digits[4:] + "1314" + digits[2:4]) % 97 == 1


class Answers(TestCase):
	@classmethod
	def setUpClass(cls):
		cls.answers = fixtures.fixtures()
		cls.details = cls.answers["details"]
		cls.rows = [row for rows in cls.answers["rows"].values() for row in rows]
		cls.text = json.dumps(cls.answers, ensure_ascii=False, default=str)


class FixturesTest(Answers):
	def test_the_answers_have_the_keys_of_the_view_models(self):
		for row in self.rows:
			self.assertEqual(set(row), set(views.KEYS["row"]))
		for detail in self.details.values():
			self.assertEqual(set(detail), set(views.KEYS["detail"]))
			for candidate in detail["candidates"]:
				self.assertEqual(set(candidate), set(views.KEYS["candidate"]))
		self.assertEqual(set(self.answers["transit"]), set(views.KEYS["transit"]))
		self.assertEqual({group["code"] for group in self.answers["groups"]}, set(views.GROUP_LABELS))

	def test_the_list_is_about_forty_rows_in_every_group(self):
		self.assertGreaterEqual(len(self.rows), 40)
		self.assertEqual(sum(group["count"] for group in self.answers["groups"]), len(self.rows))
		self.assertTrue(all(group["count"] for group in self.answers["groups"]))

	def test_rows_with_one_five_and_twenty_candidates(self):
		counts = {len(detail["candidates"]) for detail in self.details.values()}
		self.assertTrue({0, 1, 5, 20} <= counts, counts)

	def test_long_names_and_a_very_long_description_with_matches(self):
		longest = max(self.rows, key=lambda row: len(row["description"]["value"] or ""))
		self.assertGreater(len(longest["description"]["value"]), 400)
		self.assertGreater(len(longest["counterparty"]["value"]), 60)
		found = [
			reason["params"]["number"]
			for candidate in self.details[longest["name"]]["candidates"]
			for reason in candidate["reasons"]
			if reason["code"] == "invoice_number_in_text"
		]
		self.assertGreaterEqual(len(found), 2)
		# A match stands beyond the first lines, where a clamped description hides it.
		self.assertTrue(any(longest["description"]["value"].rfind(number) > 300 for number in found))

	def test_images_initials_and_category_icons(self):
		kinds = {row["icon"]["kind"] for row in self.rows}
		self.assertEqual(kinds, {"image", "icon", "initials"})
		glyphs = {row["icon"]["name"] for row in self.rows if row["icon"]["kind"] == "icon"}
		self.assertGreaterEqual(len(glyphs), 8)
		images = {row["icon"]["url"] for row in self.rows if row["icon"]["kind"] == "image"}
		drawn = {f"/files/{name}" for name in fixtures.FILE_CONTENTS}
		self.assertGreaterEqual(len(images & drawn), 3)
		# One image is missing, so the page shows what it draws instead.
		self.assertEqual(len(images - drawn), 1)

	def test_money_in_and_out_and_rows_of_a_payment_service_without_an_iban(self):
		self.assertEqual({row["direction"] for row in self.rows}, {"in", "out"})
		service = [row for row in self.rows if row["payment_service"]]
		self.assertGreaterEqual(len(service), 3)
		self.assertTrue(all(row["iban"]["value"] == "" for row in service))

	def test_a_proposal_a_waiting_document_and_every_state(self):
		self.assertEqual(set(self.answers["proposals"]), {"de", "en"})
		for proposals in self.answers["proposals"].values():
			self.assertEqual(set(proposals), set(fixtures.PROPOSALS))
		capture = self.answers["captures"][fixtures.PENDING]
		self.assertEqual((capture["mode"], len(capture["documents"])), ("invoice", 1))
		self.assertIsNotNone(capture["documents"][0]["form"])
		self.assertEqual(
			{row["state"] for row in self.rows}, {"open", "proposal", "partly", "reserved", "held"}
		)
		self.assertTrue(any(row["possible_duplicate"] for row in self.rows))

	def test_a_suggested_party_is_named_with_its_id_behind_its_name(self):
		labels = {
			row["suggested_party"]["value"]: row["suggested_party_label"]["value"]
			for row in self.rows
			if row["suggested_party"]["known"] and row["suggested_party"]["value"]
		}
		self.assertEqual(labels["10002"], f"{fixtures.LONG_NAME} (10002)")

	def test_a_waiting_document_on_each_kind_of_chart_and_one_form_complete_with_its_preview(self):
		"""One chart keeps its rates in Item Tax Templates, so its line asks for the rate; the other keeps them
		on the rows of its templates, and its form is complete, so the page shows what would be booked."""
		waiting = self.answers["captures"][fixtures.PENDING]["documents"][0]["form"]
		self.assertTrue(waiting["item_mode"])
		self.assertEqual(waiting["lines"][0]["tax_template"]["value"], waiting["item_mode"][0])
		filled = self.answers["captures"][fixtures.PENDING_FILLED]["documents"][0]["form"]
		self.assertEqual(filled["item_mode"], [])
		self.assertTrue(
			all(
				entry["value"]
				for entry in filled["fields"].values()
				if entry is not filled["fields"]["due_date"]
			)
		)
		preview = self.answers["capture_previews"][fixtures.PENDING_FILLED]
		self.assertTrue(preview["ok"])
		invoice = preview["invoices"][0]
		self.assertEqual(
			Decimal(invoice["net_total"]) + Decimal(invoice["tax_total"]), Decimal(invoice["total"])
		)
		row = next(row for row in self.rows if row["name"] == fixtures.PENDING_FILLED)
		self.assertEqual(Decimal(invoice["total"]), Decimal(row["unallocated"]))
		self.assertEqual(
			set(self.answers["capture_previews"]), {fixtures.PENDING_FILLED, fixtures.PENDING_RATES}
		)

	def test_a_completed_form_with_a_rate_on_each_line_and_two_rates_in_its_preview(self):
		form = self.answers["captures"][fixtures.PENDING_RATES]["documents"][0]["form"]
		self.assertTrue(form["item_mode"])
		rates = [line["item_tax_template"]["value"] for line in form["lines"]]
		self.assertEqual(rates, ["7 % - EX", "19 % - EX", "19 % - EX"])
		self.assertEqual({template["name"] for template in form["item_templates"]} >= set(rates), True)
		row = next(row for row in self.rows if row["name"] == fixtures.PENDING_RATES)
		gross = sum(Decimal(line["amount"]["value"]) for line in form["lines"])
		self.assertEqual(gross, Decimal(row["unallocated"]))
		invoice = self.answers["capture_previews"][fixtures.PENDING_RATES]["invoices"][0]
		self.assertEqual([tax["rate"] for tax in invoice["taxes"]], ["7.00", "19.00"])
		self.assertEqual(Decimal(invoice["total"]), gross)
		self.assertEqual(
			Decimal(invoice["net_total"]) + Decimal(invoice["tax_total"]), Decimal(invoice["total"])
		)

	def test_the_completed_form_takes_the_supplier_of_the_iban_over_the_party_erpnext_suggested(self):
		"""ERPNext's own matching wrote another supplier on the row; the owner of the IBAN is the stronger evidence,
		so the form pre-fills it and says that it overruled ERPNext's suggestion."""
		row = next(row for row in self.rows if row["name"] == fixtures.PENDING_RATES)
		self.assertEqual(row["suggested_party"]["value"], fixtures.SUGGESTED_SUPPLIER)
		form = self.answers["captures"][fixtures.PENDING_RATES]["documents"][0]["form"]
		self.assertEqual(
			form["fields"]["supplier"], {"value": fixtures.CAPTURED_SUPPLIER, "origin": "bank_account"}
		)
		self.assertNotEqual(fixtures.CAPTURED_SUPPLIER, fixtures.SUGGESTED_SUPPLIER)
		self.assertEqual(
			[(note["code"], note["params"]) for note in form["notes"]],
			[
				(
					"party_overruled",
					{
						"party": f"{fixtures.PARTY_NAMES[fixtures.SUGGESTED_SUPPLIER]} ({fixtures.SUGGESTED_SUPPLIER})",
						"supplier": f"{fixtures.PARTY_NAMES[fixtures.CAPTURED_SUPPLIER]} ({fixtures.CAPTURED_SUPPLIER})",
					},
				)
			],
		)

	def test_the_completed_form_names_its_supplier_and_each_supplier_can_be_named(self):
		"""The form under its supplier field, and a supplier the person chooses in the harness, read as the server
		names them."""
		label = f"{fixtures.PARTY_NAMES[fixtures.CAPTURED_SUPPLIER]} ({fixtures.CAPTURED_SUPPLIER})"
		form = self.answers["captures"][fixtures.PENDING_RATES]["documents"][0]["form"]
		self.assertEqual(form["supplier_label"], label)
		self.assertEqual(self.answers["supplier_labels"][fixtures.CAPTURED_SUPPLIER], label)
		self.assertIn(fixtures.SUGGESTED_SUPPLIER, self.answers["supplier_labels"])

	def test_a_payment_less_its_discount_after_the_period_offers_the_discount_to_the_person(self):
		"""The amount is the invoice less its early payment discount, paid after the discount's last day: the
		invoice is a candidate by that amount, and its preview books a partial payment and offers the discount."""
		detail = self.details[fixtures.LATE_DISCOUNT]
		(candidate,) = detail["candidates"]
		self.assertEqual(candidate["name"], fixtures.LATE_DISCOUNT_INVOICE)
		self.assertIn(
			"amount_equals_discounted_after_period", [reason["code"] for reason in candidate["reasons"]]
		)
		preview = self.answers["previews"][fixtures.LATE_DISCOUNT][
			f"pay_invoices:{fixtures.LATE_DISCOUNT_INVOICE}"
		]
		self.assertEqual(preview["discounts"], [])
		codes = [note["code"] for note in preview["notes"]]
		self.assertIn("invoice_stays_open", codes)
		self.assertIn("discount_period_ended_offered", codes)
		row = next(row for row in self.rows if row["name"] == fixtures.LATE_DISCOUNT)
		invoice = next(item for item in fixtures.INVOICES if item.name == fixtures.LATE_DISCOUNT_INVOICE)
		(term,) = invoice.details.terms
		self.assertGreater(date.fromisoformat(row["date"]), term.discount_date)

	def test_the_e_invoice_says_what_its_print_says(self):
		"""The data view and the print of invoice 4711 show the same lines, rates and totals."""
		data = fixtures._data()[("Purchase Invoice", "ACC-PINV-2027-00011")]
		self.assertEqual([vat["rate"] for vat in data["vat"]], ["19", "7"])
		self.assertEqual(
			sum(Decimal(line["line_net"]) for line in data["lines"]), Decimal(data["totals"]["net"])
		)
		self.assertEqual(
			Decimal(data["totals"]["net"]) + Decimal(data["totals"]["vat"]), Decimal(data["totals"]["gross"])
		)
		self.assertEqual(data["totals"]["gross"], "595.00")
		pdf = fixtures.invoice_pdf().decode("cp1252")
		for line in data["lines"]:
			with self.subTest(line=line["position"]):
				self.assertIn(line["item"], pdf)
		self.assertIn("595,00 EUR", pdf)

	def test_each_sales_invoice_has_its_own_print(self):
		for invoice in fixtures.INVOICES:
			if invoice.doctype == "Sales Invoice":
				with self.subTest(invoice=invoice.name):
					pdf = fixtures.sales_print_pdf(invoice).decode("cp1252")
					self.assertIn(f"Rechnung {invoice.name}", pdf)
					self.assertIn(f"{fixtures.euro(invoice.outstanding)} EUR", pdf)

	def test_every_candidate_that_is_an_invoice_has_its_preview(self):
		for name, detail in self.details.items():
			for candidate in detail["candidates"]:
				if candidate["kind"] == "invoice":
					preview = self.answers["previews"][name][f"pay_invoices:{candidate['name']}"]
					self.assertEqual(set(preview), set(views.KEYS["preview"]))

	def test_the_print_of_an_invoice_with_a_discount_names_the_discount(self):
		invoice = next(item for item in fixtures.INVOICES if item.name == fixtures.LATE_DISCOUNT_INVOICE)
		pdf = fixtures.sales_print_pdf(invoice).decode("cp1252")
		self.assertIn("Zahlbar bis 14.01.2027 mit 2 % Skonto, bis 03.02.2027 ohne Abzug.", pdf)
		plain = next(item for item in fixtures.INVOICES if item.name == "RE-2027-0003")
		self.assertIn("Zahlbar bis 16.01.2027 ohne Abzug.", fixtures.sales_print_pdf(plain).decode("cp1252"))

	def test_the_checks_of_a_preview_are_those_of_its_row(self):
		"""The period check names the bank date of the row the preview posts, and the row check says what the
		row's state is, as the server's checks do."""
		rows = {row["name"]: row for row in self.rows}
		for name, previews in self.answers["previews"].items():
			for key, preview in previews.items():
				with self.subTest(row=name, preview=key):
					sentences = {item["code"]: item["sentence"] for item in preview["checks"]}
					self.assertEqual(sentences["period"]["code"], "period_open")
					self.assertEqual(sentences["period"]["params"], {"date": rows[name]["date"]})
					expected = "row_free"
					if rows[name]["possible_duplicate"]:
						expected = "row_duplicate"
					elif rows[name]["held"]:
						expected = "row_held"
					elif rows[name]["reserved_by"]:
						expected = "row_reserved"
					self.assertEqual(sentences["row"]["code"], expected)

	def test_a_pdf_and_an_image_for_the_document_pane(self):
		self.assertTrue(fixtures.invoice_pdf().startswith(b"%PDF-1.4"))
		self.assertTrue(fixtures.invoice_pdf().rstrip().endswith(b"%%EOF"))
		self.assertTrue(fixtures.receipt_png().startswith(b"\x89PNG\r\n\x1a\n"))
		urls = {
			attachment["url"]
			for detail in self.details.values()
			for candidate in detail["candidates"]
			for attachment in candidate["attachments"]
		}
		self.assertTrue({"/files/invoice-4711.pdf", "/files/receipt-4712.png"} <= urls)


class InventedDataTest(Answers):
	def test_every_iban_has_the_invented_bank_code_and_a_valid_check_digit(self):
		found = set(IBAN.findall(self.text)) | set(IBAN.findall(fixtures.invoice_pdf().decode("latin-1")))
		self.assertGreater(len(found), 15)
		for iban in found:
			with self.subTest(iban=iban):
				self.assertEqual(iban.replace(" ", "")[4:12], fixtures.BANK_CODE)
				self.assertTrue(valid(iban))

	def test_every_address_is_under_example_com(self):
		addresses = set(re.findall(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", self.text))
		self.assertTrue(addresses)
		self.assertEqual({address for address in addresses if not address.endswith("@example.com")}, set())

	def test_no_brand_of_the_alias_table_is_in_the_fixtures(self):
		"""The table of brand aliases holds real brand names; the harness draws invented ones only. The payment
		service whose rows the connector delivers is the one name the project uses."""
		table = icons.brand_table()
		named = {row["counterparty"]["value"] for row in self.rows if row["counterparty"]["value"]}
		found = {name: brands.match(name, table) for name in named}
		self.assertEqual({name for name, brand in found.items() if brand and brand.brand != "paypal"}, set())


class ToolingTest(TestCase):
	def test_the_app_does_not_import_the_harness_and_its_bundle_does_not_contain_it(self):
		sources = [
			path
			for folder in APP.iterdir()
			if folder.is_dir() and folder.name not in {"tests", "__pycache__"}
			for path in folder.rglob("*")
			if path.suffix in {".py", ".js", ".vue", ".json"}
		]
		self.assertGreater(len(sources), 80)
		for path in (*sources, *APP.glob("*.py")):
			with self.subTest(file=path.relative_to(APP).as_posix()):
				self.assertNotIn("workbench_harness", path.read_text(encoding="utf-8"))
		# Frappe builds every *.bundle.js under public; the harness has none and is not under public.
		self.assertEqual([path.name for path in HARNESS.glob("*.bundle.*")], [])
		self.assertNotIn("public", HARNESS.relative_to(APP).parts)

	def test_the_tools_of_the_harness_are_pinned_exactly(self):
		package = json.loads((HARNESS / "package.json").read_text(encoding="utf-8"))
		self.assertTrue(package["private"])
		self.assertNotIn("dependencies", package)
		self.assertEqual(sorted(package["devDependencies"]), ["esbuild", "playwright-core", "vue"])
		for name, version in package["devDependencies"].items():
			with self.subTest(tool=name):
				self.assertRegex(version, r"^\d+\.\d+\.\d+$")
		self.assertTrue((HARNESS / "package-lock.json").is_file())

	def test_what_the_harness_builds_stays_out_of_the_repository(self):
		ignored = (HARNESS / ".gitignore").read_text(encoding="utf-8").split()
		self.assertEqual(sorted(ignored), ["dist/", "node_modules/"])

	def test_the_stand_ins_draw_nothing_from_outside(self):
		for name in ("index.html", "desk.js", "desk.css", "harness.css", "frame.css", "icons.svg"):
			with self.subTest(file=name):
				text = (HARNESS / name).read_text(encoding="utf-8")
				self.assertNotRegex(text.replace("http://www.w3.org/2000/svg", ""), r"https?://")


class ReadmePicturesTest(TestCase):
	"""Both READMEs show every picture of the workbench under docs/bilder and, at the top, the figure of the
	Bankbote, and nothing else from there."""

	ROOT = Path(__file__).resolve().parents[2]
	FIGURE = "docs/bilder/bankbote-bote.svg"
	READMES = ("README.md", "README.de.md")

	def text(self, readme: str) -> str:
		return (self.ROOT / readme).read_text(encoding="utf-8")

	def shown(self, readme: str) -> set[str]:
		return set(re.findall(r'<img src="(docs/bilder/[^"]+)"', self.text(readme)))

	def test_every_picture_is_shown_by_both_readmes_and_every_picture_shown_is_there(self):
		pictures = {f"docs/bilder/{path.name}" for path in (self.ROOT / "docs" / "bilder").glob("*.png")}
		self.assertEqual(len(pictures), 6)
		for readme in self.READMES:
			with self.subTest(readme=readme):
				self.assertEqual(self.shown(readme), pictures | {self.FIGURE})
				for picture in self.shown(readme):
					self.assertTrue((self.ROOT / picture).is_file(), picture)

	def test_the_figure_takes_the_place_of_the_logo_tile_at_the_top_of_both_readmes(self):
		for readme in self.READMES:
			with self.subTest(readme=readme):
				header = self.text(readme).split("</div>", 1)[0]
				self.assertRegex(header, rf'<img src="{re.escape(self.FIGURE)}" alt="[^"]+" width="200">')
				self.assertNotIn("bankbote-logo.svg", header)
				self.assertIn("https://github.com/encircle360-oss/erp-germany", header)

	def test_the_script_makes_each_picture(self):
		script = (Path(__file__).resolve().parent / "workbench_harness" / "readme.mjs").read_text(
			encoding="utf-8"
		)
		for picture in (self.ROOT / "docs" / "bilder").glob("*.png"):
			with self.subTest(picture=picture.name):
				self.assertIn(f'"{picture.stem}": async', script)
