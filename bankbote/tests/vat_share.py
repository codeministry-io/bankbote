"""ERP-Germany's functions for the tax a payment contains (erp_germany.vat_share), written a second time for the tests
that run without ERP-Germany: the app itself computes no share, it is given these functions at call time
(tax_regime.vat_share).

test_vat_share.py checks this module against vat_share_cases.json, a verbatim copy of the file of the same name in the
tests of ERP-Germany, and test_reconciliation_vat_share_site.py checks ERP-Germany's own functions against it where
ERP-Germany is installed. It is no part of what Bankbote does: nothing outside the tests may import it."""

from decimal import ROUND_HALF_UP, Decimal

from bankbote.reconciliation.facts import VatShare

CENT = Decimal("0.01")


class BeyondTax(ValueError):
	def __init__(self, amount: Decimal, rest: Decimal):
		super().__init__(f"{amount} of {rest}")
		self.amount = amount
		self.rest = rest


def tax_share(amount: Decimal, rate: Decimal) -> Decimal:
	"""The tax contained in an amount received: amount * rate / (100 + rate), rounded commercially to the cent. The
	amounts of the tests are far below the precision of a decimal division."""
	return (amount * rate / (100 + rate)).quantize(CENT, ROUND_HALF_UP)


def tax_of_payment(
	amount: Decimal, rate: Decimal, *, tax: Decimal, transferred: Decimal, settles: bool
) -> Decimal:
	rest = tax - transferred
	part = rest if settles else tax_share(amount, rate)
	if not 0 <= part <= rest:
		raise BeyondTax(part, rest)
	return part


SHARE = VatShare(tax_share=tax_share, tax_of_payment=tax_of_payment, beyond_tax=BeyondTax)
