"""How the page writes a party, run with Node (format.js imports nothing, so its source runs as it is): its kind,
then the name with the id behind it as the server labels it, or the id alone where the server gives no label.
Where Node is missing the tests are skipped."""

from unittest import TestCase, skipUnless

from bankbote.tests.test_reconciliation_capture_form import BUNDLE, NODE, run

DESK = "globalThis.__ = (text) => `[${text}]`"


def party_text(*args: str) -> str:
	arguments = ", ".join(f"{argument!r}" for argument in args)
	return run("format.js", f"({DESK}, party_text({arguments}))")


@skipUnless(NODE, "Node is not installed")
class PartyTextTest(TestCase):
	def test_the_kind_and_the_name_with_the_id_behind_it(self):
		self.assertEqual(
			party_text("Supplier", "70404", "Example Parcel Ltd (70404)"),
			"[Supplier] Example Parcel Ltd (70404)",
		)

	def test_the_id_alone_where_the_server_gives_no_label(self):
		self.assertEqual(party_text("Supplier", "70404", ""), "[Supplier] 70404")

	def test_without_a_kind_only_the_label(self):
		self.assertEqual(party_text("", "70404", "Example Parcel Ltd (70404)"), "Example Parcel Ltd (70404)")

	def test_no_party_no_text(self):
		self.assertEqual(party_text("Supplier", "", ""), "")


COMPONENTS = BUNDLE / "components"


class WhereThePartyIsShownTest(TestCase):
	"""Where there is room the page shows the full label; where space is tight, the name alone with the full label
	as the tooltip and as text a screen reader reads. Never the id alone for want of space."""

	def source(self, name: str) -> str:
		return (COMPONENTS / name).read_text(encoding="utf-8")

	def test_only_the_compact_candidate_line_shows_the_name_alone(self):
		for path in sorted(COMPONENTS.glob("*.vue")):
			with self.subTest(component=path.name):
				count = path.read_text(encoding="utf-8").count("party_name ||")
				self.assertEqual(count, 1 if path.name == "RowDetail.vue" else 0)

	def test_the_compact_candidate_line_gives_the_full_label_as_tooltip_and_to_a_screen_reader(self):
		source = self.source("RowDetail.vue")
		self.assertIn(
			"""<span class="bankbote-party" :title="__('Party: {0}', [party_of(candidate)])" aria-hidden="true">""",
			source,
		)
		self.assertIn(
			"""<span class="sr-only">{{ __("Party: {0}", [party_of(candidate)]) }}</span>""", source
		)

	def test_the_suggested_party_keeps_its_full_label_as_tooltip_where_the_line_is_cut(self):
		self.assertIn(
			"""<span class="bankbote-one-line" :title="__('Party: {0}', [suggested_party])">{{ suggested_party }}</span>""",
			self.source("RowFacts.vue"),
		)
