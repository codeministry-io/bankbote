"""The custom fields of structured bank data on Bank Transaction, read without a bench: their names, which another
project reads, their properties, and which of them the app creates and names in its ping."""

from unittest import TestCase

from bankbote import bank_transaction_fields
from bankbote.bank_transaction_fields import FIELDS, MODULE, NAMES, SECTION, VALUE_FIELDS, provided, to_create

# The contract: these names and types, in this order.
EXPECTED = [
	("bankbote_structured_data_section", "Section Break", None),
	("bankbote_end_to_end_id", "Data", None),
	("bankbote_mandate_reference", "Data", None),
	("bankbote_creditor_id", "Data", None),
	("bankbote_transaction_code", "Data", None),
	("bankbote_transaction_code_addition", "Data", None),
	("bankbote_purpose_code", "Data", None),
	("bankbote_paypal_bank_reference_id", "Data", None),
	("bankbote_paypal_reference_id", "Data", None),
	("bankbote_original_currency", "Link", "Currency"),
	("bankbote_original_amount", "Currency", "bankbote_original_currency"),
]


class FieldsTest(TestCase):
	def test_names_types_and_options_of_the_contract(self):
		self.assertEqual([(f["fieldname"], f["fieldtype"], f.get("options")) for f in FIELDS], EXPECTED)
		self.assertEqual(NAMES, tuple(name for name, _type, _options in EXPECTED))
		self.assertEqual(VALUE_FIELDS, NAMES[1:])

	def test_every_field_carries_the_prefix_of_the_app_and_fits_a_column_name(self):
		for name in NAMES:
			with self.subTest(field=name):
				self.assertRegex(name, r"\Abankbote_[a-z0-9_]+\Z")
				self.assertLessEqual(len(name), 64)

	def test_every_field_is_read_only_level_0_not_copied_and_of_the_module_of_the_app(self):
		for field in FIELDS:
			with self.subTest(field=field["fieldname"]):
				self.assertEqual(
					(field["read_only"], field["permlevel"], field["no_copy"], field["module"]),
					(1, 0, 1, MODULE),
				)
				self.assertNotIn("reqd", field)
				self.assertNotIn("allow_on_submit", field)
				self.assertNotIn("length", field)

	def test_the_fields_follow_one_another_in_a_collapsed_section_after_the_last_field_of_erpnext(self):
		self.assertEqual(FIELDS[0]["fieldname"], SECTION)
		self.assertEqual(FIELDS[0]["insert_after"], "excluded_fee")
		self.assertEqual(FIELDS[0]["collapsible"], 1)
		self.assertEqual([f["insert_after"] for f in FIELDS[1:]], list(NAMES[:-1]))

	def test_the_identifiers_a_person_searches_for_have_an_index(self):
		indexed = [f["fieldname"] for f in FIELDS if f.get("search_index")]
		self.assertEqual(
			indexed,
			[
				"bankbote_end_to_end_id",
				"bankbote_mandate_reference",
				"bankbote_creditor_id",
				"bankbote_paypal_bank_reference_id",
				"bankbote_paypal_reference_id",
			],
		)

	def test_every_field_has_a_label_and_every_value_field_a_description(self):
		for field in FIELDS:
			with self.subTest(field=field["fieldname"]):
				self.assertTrue(field["label"])
				self.assertEqual(bool(field.get("description")), field["fieldname"] != SECTION)
		self.assertEqual(len(bank_transaction_fields.TEXTS), 2 * len(FIELDS) - 1)


class CreateTest(TestCase):
	def test_a_site_without_the_fields_gets_all(self):
		self.assertEqual([f["fieldname"] for f in to_create({}, {"date", "excluded_fee"})], list(NAMES))

	def test_the_fields_of_the_app_are_brought_up_to_date(self):
		self.assertEqual(
			[f["fieldname"] for f in to_create(dict.fromkeys(NAMES, MODULE), set())], list(NAMES)
		)

	def test_a_field_of_that_name_made_by_hand_or_by_erpnext_stays_as_it_is(self):
		created = to_create(
			{"bankbote_mandate_reference": None, "bankbote_creditor_id": "Accounts"},
			{"bankbote_purpose_code"},
		)
		self.assertEqual(
			[f["fieldname"] for f in created],
			[
				n
				for n in NAMES
				if n not in {"bankbote_mandate_reference", "bankbote_creditor_id", "bankbote_purpose_code"}
			],
		)

	def test_the_definitions_are_copies(self):
		created = to_create({}, set())
		created[0]["label"] = "changed"
		self.assertEqual(FIELDS[0]["label"], "Structured Bank Data")


class ProvidedTest(TestCase):
	def test_names_the_value_fields_of_the_app_in_their_order(self):
		self.assertEqual(provided(dict.fromkeys(NAMES, MODULE)), list(VALUE_FIELDS))

	def test_leaves_out_a_missing_field_and_one_made_by_hand(self):
		modules = {**dict.fromkeys(NAMES, MODULE), "bankbote_end_to_end_id": None}
		del modules["bankbote_purpose_code"]
		self.assertEqual(
			provided(modules),
			[n for n in VALUE_FIELDS if n not in {"bankbote_end_to_end_id", "bankbote_purpose_code"}],
		)
		self.assertEqual(provided({}), [])
