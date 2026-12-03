"""How the workbench names a party: party_names.py, without Frappe."""

from unittest import TestCase

from bankbote.reconciliation import party_names


class LabelTest(TestCase):
	def test_the_name_with_the_id_behind_it(self):
		self.assertEqual(party_names.label("70404", "Example Parcel Ltd"), "Example Parcel Ltd (70404)")
		self.assertEqual(party_names.label(" 70404 ", " Example Parcel Ltd "), "Example Parcel Ltd (70404)")

	def test_the_id_alone_where_the_name_is_the_id_or_not_known(self):
		self.assertEqual(party_names.label("Example Supplier", "Example Supplier"), "Example Supplier")
		self.assertEqual(party_names.label("70404", ""), "70404")
		self.assertEqual(party_names.label("70404", None), "70404")
		self.assertEqual(party_names.label("70404", "  "), "70404")

	def test_no_party_has_no_label(self):
		self.assertEqual(party_names.label("", "Example Parcel Ltd"), "")
		self.assertEqual(party_names.label(None, None), "")

	def test_a_label_from_the_names_of_a_page(self):
		names = {("Supplier", "70404"): "Example Parcel Ltd"}
		self.assertEqual(party_names.of(names, "Supplier", "70404"), "Example Parcel Ltd (70404)")
		self.assertEqual(party_names.of(names, "Customer", "70404"), "70404")
		self.assertEqual(party_names.of(names, "", ""), "")
