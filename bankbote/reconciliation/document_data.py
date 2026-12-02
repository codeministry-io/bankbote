"""The structured data of a document the workbench shows beside the booking, without Frappe (docs/reconciliation.md,
"The data of a document").

One structure for three sources: an e-invoice attached to the document (einvoice.py), a provider app that
names an object under the hook `bankbote_document_data_providers`, and the posted document itself. The structure is
a tree of dataclasses; every amount is an exact decimal text, every date an ISO text, every part that is not
there an empty text or list, so the page leaves it out. `fit` checks the answer of a provider against it and
drops every key it does not name; an answer that does not fit is refused as a whole."""

import dataclasses
import re
import types
import typing
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from fractions import Fraction

from bankbote.reconciliation import money
from bankbote.reconciliation.facts import PURCHASE_INVOICE, SALES_INVOICE, group_iban, normalise_iban

HOOK = "bankbote_document_data_providers"
INTERFACE = 1
"""The interface of a provider of document data this Bankbote speaks."""

E_INVOICE = "e_invoice"
PROVIDER = "provider"
POSTED_DOCUMENT = "posted_document"
SOURCES = (E_INVOICE, PROVIDER, POSTED_DOCUMENT)

MAX_TEXT = 2000
MAX_LINES = 1000
MAX_ROWS = 100
MAX_LABEL = 80
MAX_CONFIDENCE = 300
"""The limits of an answer: characters of a text, lines of a document, entries of every other list, characters
of the label and of the note of confidence. An answer beyond one of them is refused as a whole, not shortened."""

# What the page translates: the words the server names by code. Each has a German row in translations/de.csv.
TYPE_WORDS = {
	"380": "Invoice",
	"381": "Credit note",
	"383": "Debit note",
	"384": "Corrected invoice",
	"386": "Prepayment invoice",
	"389": "Self-billed invoice",
	"326": "Partial invoice",
	"261": "Self-billed credit note",
}
UNIT_WORDS = {
	"C62": "unit",
	"H87": "piece",
	"HUR": "hour",
	"MIN": "minute",
	"DAY": "day",
	"WEE": "week",
	"MON": "month",
	"ANN": "year",
	"KGM": "kilogram",
	"GRM": "gram",
	"TNE": "tonne",
	"LTR": "litre",
	"MTR": "metre",
	"KMT": "kilometre",
	"MTK": "square metre",
	"MTQ": "cubic metre",
	"KWH": "kilowatt hour",
	"SET": "set",
	"PR": "pair",
	"LS": "lump sum",
	"BX": "box",
	"PA": "packet",
}
MEANS_WORDS = {
	"1": "Not defined",
	"10": "Cash",
	"20": "Cheque",
	"30": "Credit transfer",
	"31": "Debit transfer",
	"42": "Payment to a bank account",
	"48": "Bank card",
	"49": "Direct debit",
	"54": "Credit card",
	"55": "Debit card",
	"57": "Standing agreement",
	"58": "SEPA credit transfer",
	"59": "SEPA direct debit",
	"97": "Clearing between partners",
}
CATEGORY_WORDS = {
	"S": "Standard rate",
	"Z": "Zero rate",
	"E": "Exempt from tax",
	"AE": "Reverse charge",
	"K": "Intra-community supply",
	"G": "Export outside the EU",
	"O": "Outside the scope of tax",
	"L": "Canary Islands tax",
	"M": "Tax for Ceuta and Melilla",
}
TEXTS = tuple(
	dict.fromkeys(
		(*TYPE_WORDS.values(), *UNIT_WORDS.values(), *MEANS_WORDS.values(), *CATEGORY_WORDS.values())
	)
)

_ISO_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
_COUNTRY = re.compile(r"[A-Za-z]{2}")
_IBAN = re.compile(r"[A-Z]{2}\d{2}[A-Z0-9]{11,30}")


@dataclass(frozen=True)
class PartyData:
	"""A party of the document: its names, identifiers (``vat_id``, ``tax_number``, ``legal_id`` and other
	``identifiers`` as "scheme: value"), its address as lines, the ISO code of its ``country``, the ``country_name`` in the person's language
	and its contact."""

	name: str = field(default="")
	trade_name: str = field(default="")
	vat_id: str = field(default="")
	tax_number: str = field(default="")
	legal_id: str = field(default="")
	identifiers: list[str] = field(default_factory=list)
	address: list[str] = field(default_factory=list)
	country: str = field(default="", metadata={"kind": "country"})
	country_name: str = field(default="", metadata={"kind": "derived"})
	contact_name: str = field(default="")
	phone: str = field(default="")
	email: str = field(default="")


@dataclass(frozen=True)
class AdjustmentData:
	"""An allowance or a charge, of the document or of a line."""

	charge: bool = False
	amount: str = field(default="", metadata={"kind": "amount"})
	base_amount: str = field(default="", metadata={"kind": "amount"})
	percent: str = field(default="", metadata={"kind": "decimal"})
	reason: str = field(default="")
	reason_code: str = field(default="")
	vat_category: str = field(default="")
	vat_category_word: str = field(default="", metadata={"kind": "derived"})
	vat_rate: str = field(default="", metadata={"kind": "decimal"})


@dataclass(frozen=True)
class LineData:
	"""A line: ``unit`` is the code the document gives (UN/ECE Recommendation 20), ``unit_word`` its word when
	Bankbote knows it, ``price_base_quantity`` the quantity ``unit_price`` is for when that is not one."""

	position: str = field(default="")
	item: str = field(default="")
	description: str = field(default="")
	seller_item_id: str = field(default="")
	buyer_item_id: str = field(default="")
	quantity: str = field(default="", metadata={"kind": "decimal"})
	unit: str = field(default="")
	unit_word: str = field(default="", metadata={"kind": "derived"})
	unit_price: str = field(default="", metadata={"kind": "amount"})
	price_base_quantity: str = field(default="", metadata={"kind": "decimal"})
	line_net: str = field(default="", metadata={"kind": "amount"})
	vat_category: str = field(default="")
	vat_category_word: str = field(default="", metadata={"kind": "derived"})
	vat_rate: str = field(default="", metadata={"kind": "decimal"})
	note: str = field(default="")
	adjustments: list[AdjustmentData] = field(default_factory=list)


@dataclass(frozen=True)
class VatData:
	"""One row of the VAT breakdown. ``description`` names a row of a posted document, which has no category."""

	category: str = field(default="")
	category_word: str = field(default="", metadata={"kind": "derived"})
	rate: str = field(default="", metadata={"kind": "decimal"})
	taxable_amount: str = field(default="", metadata={"kind": "amount"})
	tax_amount: str = field(default="", metadata={"kind": "amount"})
	exemption_reason: str = field(default="")
	exemption_code: str = field(default="")
	description: str = field(default="")


@dataclass(frozen=True)
class TotalsData:
	lines_net: str = field(default="", metadata={"kind": "amount"})
	allowances: str = field(default="", metadata={"kind": "amount"})
	charges: str = field(default="", metadata={"kind": "amount"})
	net: str = field(default="", metadata={"kind": "amount"})
	vat: str = field(default="", metadata={"kind": "amount"})
	gross: str = field(default="", metadata={"kind": "amount"})
	prepaid: str = field(default="", metadata={"kind": "amount"})
	rounding: str = field(default="", metadata={"kind": "amount"})
	due: str = field(default="", metadata={"kind": "amount"})
	line_allowances: str = field(default="", metadata={"kind": "derived"})
	line_charges: str = field(default="", metadata={"kind": "derived"})


@dataclass(frozen=True)
class AccountData:
	"""The account to pay to: an IBAN, in groups of four, or another account number."""

	iban: str = field(default="", metadata={"kind": "iban"})
	account: str = field(default="")
	bic: str = field(default="")
	holder: str = field(default="")
	bank: str = field(default="")


@dataclass(frozen=True)
class DirectDebitData:
	mandate: str = field(default="")
	creditor_id: str = field(default="")
	debited_account: str = field(default="", metadata={"kind": "account"})


@dataclass(frozen=True)
class DiscountTermData:
	"""An early payment discount: ``percent`` or ``amount`` off when paid within ``days`` or until ``until``."""

	days: str = field(default="", metadata={"kind": "decimal"})
	percent: str = field(default="", metadata={"kind": "decimal"})
	base_amount: str = field(default="", metadata={"kind": "amount"})
	amount: str = field(default="", metadata={"kind": "amount"})
	until: str = field(default="", metadata={"kind": "date"})


@dataclass(frozen=True)
class PaymentData:
	means_code: str = field(default="")
	means: str = field(default="", metadata={"kind": "derived"})
	means_text: str = field(default="")
	reference: str = field(default="")
	terms: str = field(default="")
	due_date: str = field(default="", metadata={"kind": "date"})
	credit_transfers: list[AccountData] = field(default_factory=list)
	direct_debit: DirectDebitData | None = None
	discounts: list[DiscountTermData] = field(default_factory=list)


@dataclass(frozen=True)
class PrecedingData:
	number: str = field(default="")
	date: str = field(default="", metadata={"kind": "date"})


@dataclass(frozen=True)
class DifferenceData:
	"""What the posted document says where the e-invoice says something else: ``subject`` is "number" or "gross"."""

	subject: str = field(default="", metadata={"kind": "derived"})
	posted: str = field(default="", metadata={"kind": "derived"})
	document: str = field(default="", metadata={"kind": "derived"})


@dataclass(frozen=True)
class DocumentData:
	"""The data of one document. ``source`` is one of SOURCES; ``label`` is the provider's name for where its data
	comes from, ``confidence`` its note on how far to trust it; for an e-invoice ``file`` is the File (its name) and
	``file_name`` the name of the attached file it was read from, ``syntax`` is "cii" or "ubl" and ``container`` "xml" or "pdf" (the XML embedded in a PDF)."""

	source: str = field(default="", metadata={"kind": "derived"})
	label: str = field(default="", metadata={"kind": "derived"})
	confidence: str = field(default="", metadata={"kind": "derived"})
	file: str = field(default="", metadata={"kind": "derived"})
	file_name: str = field(default="", metadata={"kind": "derived"})
	syntax: str = field(default="", metadata={"kind": "derived"})
	container: str = field(default="", metadata={"kind": "derived"})
	type_code: str = field(default="")
	type: str = field(default="", metadata={"kind": "derived"})
	number: str = field(default="")
	issue_date: str = field(default="", metadata={"kind": "date"})
	posting_date: str = field(default="", metadata={"kind": "date"})
	currency: str = field(default="")
	buyer_reference: str = field(default="")
	order_reference: str = field(default="")
	sales_order_reference: str = field(default="")
	contract_reference: str = field(default="")
	project_reference: str = field(default="")
	preceding: list[PrecedingData] = field(default_factory=list)
	delivery_date: str = field(default="", metadata={"kind": "date"})
	period_start: str = field(default="", metadata={"kind": "date"})
	period_end: str = field(default="", metadata={"kind": "date"})
	seller: PartyData | None = None
	buyer: PartyData | None = None
	payee: PartyData | None = None
	lines: list[LineData] = field(default_factory=list, metadata={"max": MAX_LINES})
	adjustments: list[AdjustmentData] = field(default_factory=list)
	vat: list[VatData] = field(default_factory=list)
	totals: TotalsData | None = None
	payment: PaymentData | None = None
	notes: list[str] = field(default_factory=list)
	differences: list[DifferenceData] = field(default_factory=list, metadata={"kind": "derived"})


class Misfit(ValueError):
	"""An answer that does not have the structure."""


def decimal_text(value: object) -> str:
	"""A quantity or rate as plain exact text, with the places it was given with: "2", "0.125"."""
	try:
		return f"{money.to_decimal(value):f}"
	except money.AmountError:
		raise Misfit("decimal") from None


def amount_text(value: object) -> str:
	try:
		return money.text(value)
	except money.AmountError:
		raise Misfit("amount") from None


def account_text(value: str) -> str:
	"""An IBAN in groups of four; any other account number as it is."""
	text = normalise_iban(value)
	return group_iban(text) if _IBAN.fullmatch(text) else value.strip()


def is_iban(value: str) -> bool:
	return bool(_IBAN.fullmatch(normalise_iban(value)))


def _adjustment_word(item: AdjustmentData) -> AdjustmentData:
	return dataclasses.replace(item, vat_category_word=CATEGORY_WORDS.get(item.vat_category, ""))


# A percentage is shown when it is exact to this many places; a third is not a percentage anyone can check.
_PERCENT_PLACES = 4
_BASE_PLACES = 6


def _exact(value: Fraction, places: int) -> Decimal | None:
	"""The fraction as a decimal when it has at most ``places`` decimal places, else None."""
	scaled = value * 10**places
	if scaled.denominator != 1:
		return None
	return Decimal(scaled.numerator) / Decimal(10**places)


def _line_base(line: LineData) -> Fraction | None:
	"""What the line comes to before its allowances and charges: the unit price times the quantity, for the
	quantity the price is for."""
	if not line.unit_price or not line.quantity:
		return None
	price_for = (
		Fraction(money.to_decimal(line.price_base_quantity)) if line.price_base_quantity else Fraction(1)
	)
	if not price_for:
		return None
	return Fraction(money.to_decimal(line.unit_price)) * Fraction(money.to_decimal(line.quantity)) / price_for


def _with_percent(line: LineData, item: AdjustmentData) -> AdjustmentData:
	"""A line adjustment with its percentage of the base, when the document gives none and it comes out exact:
	the base is the one the document gives, else the price times the quantity."""
	if item.percent or not item.amount:
		return item
	given = Fraction(money.to_decimal(item.base_amount)) if item.base_amount else None
	base = given if given is not None else _line_base(line)
	if not base:
		return item
	share = _exact(Fraction(money.to_decimal(item.amount)) * 100 / base, _PERCENT_PLACES)
	if share is None or share <= 0:
		return item
	exact_base = _exact(base, _BASE_PLACES)
	return dataclasses.replace(
		item,
		percent=f"{share.normalize():f}",
		base_amount=item.base_amount or (money.text(exact_base) if exact_base is not None else ""),
	)


def _line_sum(lines: Sequence[LineData], *, charge: bool) -> str:
	amounts = [
		item.amount for line in lines for item in line.adjustments if item.charge is charge and item.amount
	]
	return money.text(money.total(amounts)) if amounts else ""


def _words(data: DocumentData) -> DocumentData:
	"""The words of the codes Bankbote knows, which the page translates, and what follows from the lines: the
	percentage of a line adjustment and the sum of the line allowances and charges, which the net amount
	already includes."""
	payment = data.payment
	if payment is not None:
		payment = dataclasses.replace(payment, means=MEANS_WORDS.get(payment.means_code, ""))
	return dataclasses.replace(
		data,
		type=TYPE_WORDS.get(data.type_code, ""),
		lines=[
			dataclasses.replace(
				line,
				unit_word=UNIT_WORDS.get(line.unit, ""),
				vat_category_word=CATEGORY_WORDS.get(line.vat_category, ""),
				adjustments=[_adjustment_word(_with_percent(line, item)) for item in line.adjustments],
			)
			for line in data.lines
		],
		adjustments=[_adjustment_word(item) for item in data.adjustments],
		vat=[
			dataclasses.replace(row, category_word=CATEGORY_WORDS.get(row.category, "")) for row in data.vat
		],
		payment=payment,
		totals=None
		if data.totals is None
		else dataclasses.replace(
			data.totals,
			line_allowances=_line_sum(data.lines, charge=False),
			line_charges=_line_sum(data.lines, charge=True),
		),
	)


def country(text: str) -> str:
	"""An ISO 3166 alpha-2 code in upper case, or "" for anything else."""
	text = text.strip()
	return text.upper() if _COUNTRY.fullmatch(text) else ""


def country_codes(data: Mapping) -> set[str]:
	"""The country codes the parties of a document name."""
	return {
		party["country"]
		for party in (data.get("seller"), data.get("buyer"), data.get("payee"))
		if party and party["country"]
	}


def with_country_names(data: dict, names: Mapping[str, str]) -> dict:
	"""The data with the name of each party's country, as ``names`` gives it by code; a code without a name keeps
	none. The data given is not changed."""
	return {
		**data,
		**{
			role: {**data[role], "country_name": names.get(data[role]["country"], "")} if data[role] else None
			for role in ("seller", "buyer", "payee")
		},
	}


def finish(data: DocumentData) -> dict:
	"""The data as the plain dict the view model holds, with the words of its codes."""
	return dataclasses.asdict(_words(data))


# ---------------------------------------------------------------------------------------------------------------
# The answer of a provider


def described(description: object) -> bool:
	"""Whether a provider's `describe()` names the app and the interface this Bankbote speaks."""
	if not isinstance(description, Mapping):
		return False
	app, interface = description.get("app"), description.get("interface")
	return isinstance(app, str) and bool(app.strip()) and type(interface) is int and interface == INTERFACE


def _convert(hint: object, value: object, meta: Mapping, name: str) -> object:
	origin = typing.get_origin(hint)
	if origin is list:
		if value is None:
			return []
		if not isinstance(value, list | tuple) or len(value) > meta.get("max", MAX_ROWS):
			raise Misfit(name)
		(inner,) = typing.get_args(hint)
		return [_convert(inner, item, {}, name) for item in value]
	if origin is types.UnionType:
		if value is None:
			return None
		inner = next(arg for arg in typing.get_args(hint) if arg is not type(None))
		return _convert(inner, value, meta, name)
	if dataclasses.is_dataclass(hint):
		return _construct(hint, value)
	if hint is bool:
		if not isinstance(value, bool):
			raise Misfit(name)
		return value
	return _string(value, meta.get("kind", "text"), name)


def _string(value: object, kind: str, name: str) -> str:
	if value is None:
		return ""
	if not isinstance(value, str) or len(value) > MAX_TEXT:
		raise Misfit(name)
	text = value.strip()
	if not text:
		return ""
	if kind == "amount":
		return amount_text(text)
	if kind == "decimal":
		return decimal_text(text)
	if kind == "date":
		if not _ISO_DATE.fullmatch(text):
			raise Misfit(name)
		try:
			return date.fromisoformat(text).isoformat()
		except ValueError:
			raise Misfit(name) from None
	if kind == "country":
		if not _COUNTRY.fullmatch(text):
			raise Misfit(name)
		return text.upper()
	if kind == "iban":
		return group_iban(text) if is_iban(text) else text
	if kind == "account":
		return account_text(text)
	return text


def _construct(model: type, value: object) -> object:
	if not isinstance(value, Mapping):
		raise Misfit(model.__name__)
	hints = typing.get_type_hints(model)
	given = {}
	for item in dataclasses.fields(model):
		if item.metadata.get("kind") == "derived" or item.name not in value:
			continue
		given[item.name] = _convert(hints[item.name], value[item.name], item.metadata, item.name)
	return model(**given)


def _is_empty(data: DocumentData) -> bool:
	return data == DocumentData()


def fit(answer: object) -> dict | None:
	"""The answer of a provider as the data of a document, or None when it says there is none (None, or an answer
	with a label and nothing else). Raises Misfit when it does not have the structure of interface 1: not a
	mapping, no `source` label, a text, a list or a value beyond its limits, an amount, a quantity or a date that
	is none. Keys the interface does not name are dropped."""
	if answer is None:
		return None
	if not isinstance(answer, Mapping):
		raise Misfit("answer")
	label = answer.get("source")
	if not isinstance(label, str) or not label.strip() or len(label.strip()) > MAX_LABEL:
		raise Misfit("source")
	confidence = answer.get("confidence")
	if confidence is not None and (
		not isinstance(confidence, str) or len(confidence.strip()) > MAX_CONFIDENCE
	):
		raise Misfit("confidence")
	content = _construct(DocumentData, answer)
	if _is_empty(content):
		return None
	data = dataclasses.replace(
		content, source=PROVIDER, label=label.strip(), confidence=(confidence or "").strip()
	)
	return finish(data)


# ---------------------------------------------------------------------------------------------------------------
# The posted document


def _present(values: Mapping, key: str) -> bool:
	return values.get(key) not in (None, "")


def _amount(values: Mapping, key: str) -> str:
	return money.text(values[key]) if _present(values, key) else ""


def _date(values: Mapping, key: str) -> str:
	value = values.get(key)
	if not value:
		return ""
	return value.isoformat() if hasattr(value, "isoformat") else str(value)


def _nonzero(values: Mapping, key: str) -> str:
	return money.text(values[key]) if _present(values, key) and money.to_decimal(values[key]) else ""


def _item_discount(item: Mapping) -> tuple[str, AdjustmentData | None]:
	"""The list price of an item and its discount for the whole line. ERPNext keeps the discount per unit on the
	price list rate; where it has no list price, the list price is the rate plus the discount."""
	rate = money.to_decimal(item["rate"]) if _present(item, "rate") else money.ZERO
	listed = money.to_decimal(item["price_list_rate"]) if _present(item, "price_list_rate") else money.ZERO
	per_unit = money.to_decimal(item["discount_amount"]) if _present(item, "discount_amount") else money.ZERO
	if not per_unit and listed > rate:
		per_unit = listed - rate
	if not per_unit or not _present(item, "qty"):
		return _amount(item, "rate"), None
	price = listed if listed and listed - per_unit == rate else rate + per_unit
	quantity = money.to_decimal(item["qty"])
	percent = (
		money.to_decimal(item["discount_percentage"]) if _present(item, "discount_percentage") else money.ZERO
	)
	return money.text(price), AdjustmentData(
		amount=money.text(per_unit * quantity),
		base_amount=money.text(price * quantity),
		percent=f"{percent.normalize():f}" if percent and per_unit == listed * percent / 100 else "",
	)


def _line(item: Mapping) -> LineData:
	price, discount = _item_discount(item)
	return LineData(
		position=str(item.get("idx") or ""),
		item=str(item.get("item_name") or item.get("item_code") or ""),
		quantity=f"{money.to_decimal(item['qty']).normalize():f}" if _present(item, "qty") else "",
		unit=str(item.get("uom") or ""),
		unit_price=price,
		line_net=_amount(item, "amount"),
		adjustments=[discount] if discount else [],
	)


def _tax(row: Mapping, net: str, conversion_rate: Decimal) -> VatData:
	"""A tax row of a posted invoice. Where ERPNext computed it per item (``computed``, from its item-wise tax
	details), the rate is the one those details agree on, empty where they differ, and the taxable amount is theirs
	in the currency of the invoice; a chart that keeps its rates in Item Tax Templates leaves the rate of the row 0.
	Otherwise the row says its rate, and a row on the net total is taken on the whole net total."""
	computed = row.get("computed") or []
	if computed:
		rates = {money.to_decimal(detail["rate"] or 0) for detail in computed}
		base = sum((money.to_decimal(detail["taxable_amount"] or 0) for detail in computed), money.ZERO)
		rate = money.text(rates.pop()) if len(rates) == 1 else ""
		taxable = money.text((abs(base) / conversion_rate).quantize(CENT, rounding=ROUND_HALF_UP))
	else:
		rate = _nonzero(row, "rate")
		taxable = net if row.get("charge_type") == "On Net Total" else ""
	return VatData(
		rate=decimal_text(rate) if rate else "",
		taxable_amount=taxable,
		tax_amount=_amount(row, "tax_amount"),
		description=str(row.get("description") or row.get("account_head") or ""),
	)


CENT = Decimal("0.01")


def _conversion_rate(values: Mapping) -> Decimal:
	rate = money.to_decimal(values["conversion_rate"]) if _present(values, "conversion_rate") else money.ZERO
	return rate or Decimal(1)


def _number(doctype: str, values: Mapping) -> str:
	"""The number of the document: ERPNext's name for a sales invoice, the supplier's own for a purchase invoice."""
	return str(values.get("name" if doctype == SALES_INVOICE else "bill_no") or "").strip()


def posted(doctype: str, values: Mapping, items: Sequence[Mapping], taxes: Sequence[Mapping]) -> dict | None:
	"""What ERPNext holds for a Sales Invoice or Purchase Invoice, as the data of a document: the party and the
	company, the number (the supplier's own on a purchase invoice, ERPNext's on a sales invoice), the dates, the
	items, the tax rows and the totals. None for any other document, and for one with more items than MAX_LINES."""
	if doctype not in (SALES_INVOICE, PURCHASE_INVOICE):
		return None
	if len(items) > MAX_LINES:
		return None
	sales = doctype == SALES_INVOICE
	company = PartyData(name=str(values.get("company") or ""))
	party = PartyData(
		name=str(values.get("customer_name" if sales else "supplier_name") or ""),
		identifiers=[str(values["customer" if sales else "supplier"])]
		if _present(values, "customer" if sales else "supplier")
		else [],
	)
	net = _amount(values, "net_total")
	returned = bool(values.get("is_return"))
	adjustment = _nonzero(values, "discount_amount")
	data = DocumentData(
		source=POSTED_DOCUMENT,
		type_code="381" if returned else "380",
		number=_number(doctype, values),
		issue_date=_date(values, "posting_date" if sales else "bill_date"),
		posting_date=_date(values, "posting_date"),
		currency=str(values.get("currency") or ""),
		order_reference=str(values.get("po_no") or "") if sales else "",
		seller=company if sales else party,
		buyer=party if sales else company,
		lines=[_line(item) for item in items],
		adjustments=[AdjustmentData(amount=adjustment)] if adjustment else [],
		vat=[_tax(row, net, _conversion_rate(values)) for row in taxes],
		totals=TotalsData(
			net=net,
			vat=_amount(values, "total_taxes_and_charges"),
			gross=_amount(values, "grand_total"),
			prepaid=_nonzero(values, "total_advance"),
			rounding=_nonzero(values, "rounding_adjustment"),
			due=_amount(values, "outstanding_amount"),
		),
		payment=PaymentData(due_date=_date(values, "due_date")) if _present(values, "due_date") else None,
	)
	return finish(data)


def comparable(doctype: str, values: Mapping) -> dict:
	"""What a posted document says that an e-invoice says as well: its number and gross amount, in its currency."""
	return {
		"number": _number(doctype, values),
		"gross": _amount(values, "grand_total"),
		"currency": str(values.get("currency") or ""),
	}


def differences(einvoice: Mapping, posted_values: Mapping) -> list[dict]:
	"""Where the posted document says something else than the e-invoice: its invoice number and its gross amount.
	Both are compared only when both sides give them, and the amounts only in one currency."""
	found = []
	number, posted_number = (einvoice.get("number") or "").strip(), posted_values["number"]
	if number and posted_number and number != posted_number:
		found.append(DifferenceData("number", posted_number, number))
	gross = (einvoice.get("totals") or {}).get("gross") or ""
	same_currency = (einvoice.get("currency") or "") == posted_values["currency"]
	if gross and posted_values["gross"] and same_currency and not money.equal(gross, posted_values["gross"]):
		found.append(DifferenceData("gross", posted_values["gross"], gross))
	return [dataclasses.asdict(item) for item in found]


def choose(*sources: dict | None) -> dict | None:
	"""The data to show from the sources in their order of precedence, e-invoice, provider, posted document: the
	first one there is."""
	return next((source for source in sources if source), None)
