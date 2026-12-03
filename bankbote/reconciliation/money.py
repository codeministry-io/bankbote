"""Amounts of the reconciliation, without Frappe. Frappe delivers Currency fields as floats; a float becomes the
Decimal of its shortest decimal representation, which is the number the desk showed, and every comparison and sum
after that is exact. Nothing here rounds."""

import re
from collections.abc import Iterable
from decimal import Context, Decimal, InvalidOperation

ZERO = Decimal(0)
_CENTS = Decimal("0.01")
# Wide enough that adding the zeros of the second decimal place never rounds an amount Frappe can hold.
_WIDE = Context(prec=100)


class AmountError(ValueError):
	"""A value that is not an amount: None, a bool, an unreadable text, NaN or an infinity."""


def to_decimal(value: object) -> Decimal:
	"""The exact amount of a float, int, Decimal or text; -0 becomes 0."""
	if isinstance(value, Decimal):
		amount = value
	elif isinstance(value, bool):
		raise AmountError(f"not an amount: {type(value).__name__}")
	elif isinstance(value, int):
		amount = Decimal(value)
	elif isinstance(value, float):
		amount = Decimal(repr(value))
	elif isinstance(value, str):
		try:
			amount = Decimal(value.strip())
		except InvalidOperation:
			raise AmountError("not an amount: unreadable text") from None
	else:
		raise AmountError(f"not an amount: {type(value).__name__}")
	if not amount.is_finite():
		raise AmountError("not an amount: not finite")
	return amount.copy_abs() if amount.is_zero() else amount


def equal(first: object, second: object) -> bool:
	return to_decimal(first) == to_decimal(second)


def total(values: Iterable[object]) -> Decimal:
	return sum((to_decimal(value) for value in values), ZERO)


def text(value: object) -> str:
	"""The amount as plain text with at least two decimal places, for a view model: "1190.00", "0.125"."""
	amount = to_decimal(value)
	if amount.as_tuple().exponent > -2:
		amount = amount.quantize(_CENTS, context=_WIDE)
	return f"{amount:f}"


_CURRENCY = re.compile(r"(?i)\s*(?:€|eur)\s*$")
_GROUPED = re.compile(r"(\d{1,3}(?:([.,])\d{3})+)(?:([.,])(\d+))?")
_PLAIN = re.compile(r"(\d+)(?:[.,](\d+))?")


def searched_amounts(text: str) -> frozenset[Decimal]:
	"""The amounts a search text can mean, as a person types it or copies it from the list: with a sign, with the
	currency after it, with a decimal comma or point, with points or commas between thousands. "1.234" can be
	either, so both count. Empty when the text is no amount."""
	value = _CURRENCY.sub("", text.strip()).lstrip("+-\u2212\u2013 ")
	found = set()
	grouped = _GROUPED.fullmatch(value)
	if grouped and grouped.group(3) != grouped.group(2):
		decimals = grouped.group(4)
		found.add(Decimal(re.sub(r"[.,]", "", grouped.group(1)) + (f".{decimals}" if decimals else "")))
	plain = _PLAIN.fullmatch(value)
	if plain:
		found.add(Decimal(plain.group(1) + (f".{plain.group(2)}" if plain.group(2) else "")))
	return frozenset(found)
