"""Reading an e-invoice into the data of a document, without Frappe (docs/reconciliation.md, "The data of a
document").

The reading itself is einvoice-parser's: UN/CEFACT CII and OASIS UBL 2.1, invoice and credit note, as XML or
embedded in a PDF, without the network and without the file system. This module shapes its neutral model into the
``DocumentData`` of document_data.py and words what it refuses in the reasons of the reconciliation. `read` takes
the bytes of a file and answers the data or, for what is no e-invoice, None and the reason; it never raises.

The reconciliation is strict: a reading with the finding ``incomplete``, ``unreadable_amount`` or
``too_many_lines`` has no data, with that finding as its reason. The other findings of the parser do not refuse."""

import datetime
from decimal import Decimal
from typing import NamedTuple

import einvoice_parser
from einvoice_parser import (
	Adjustment,
	DiscountTerm,
	FindingCode,
	Identifier,
	Line,
	Party,
	Reading,
	Reason,
	Refusal,
	VatRow,
)

from bankbote.reconciliation import document_data as dd
from bankbote.reconciliation import money
from bankbote.reconciliation.document_data import (
	AccountData,
	AdjustmentData,
	DirectDebitData,
	DiscountTermData,
	DocumentData,
	LineData,
	PartyData,
	PaymentData,
	PrecedingData,
	TotalsData,
	VatData,
)

MAX_BYTES = einvoice_parser.MAX_BYTES
"""The largest file read: a PDF or an XML above it is not parsed."""
MAX_EMBEDDED = einvoice_parser.MAX_EMBEDDED
"""How many embedded files of a PDF are looked at."""

TOO_LARGE = "too_large"
NOT_XML = "not_xml"
DOCTYPE = "doctype"
NOT_AN_EINVOICE = "not_an_einvoice"
INCOMPLETE = "incomplete"
UNREADABLE_AMOUNT = "unreadable_amount"
TOO_MANY_LINES = "too_many_lines"
UNREADABLE_PDF = "unreadable_pdf"
ENCRYPTED_PDF = "encrypted_pdf"
NO_EMBEDDED_XML = "no_embedded_xml"

# The parser's refusals the reconciliation words otherwise; every other reason is passed on as it is, also the
# parser's `internal_error`, so that a failure of the parser shows as one.
_REASONS = {
	Reason.NOT_BYTES: TOO_LARGE,
	Reason.TOO_DEEP: NOT_XML,
	Reason.UNSUPPORTED_FORMAT: NOT_AN_EINVOICE,
}
_REFUSING = (FindingCode.UNREADABLE_AMOUNT, FindingCode.TOO_MANY_LINES, FindingCode.INCOMPLETE)
"""The findings that refuse a reading, the first one present giving the reason."""


class Result(NamedTuple):
	"""The data of the e-invoice, or None and why the bytes are none."""

	data: dict | None
	reason: str


def _amount(value: Decimal | None) -> str:
	return "" if value is None else money.text(value)


def _decimal(value: Decimal | None) -> str:
	return "" if value is None else f"{money.to_decimal(value):f}"


def _date(value: datetime.date | None) -> str:
	return value.isoformat() if value is not None else ""


def _scheme(identifier: Identifier) -> str:
	return f"{identifier.scheme}: {identifier.value}" if identifier.scheme else identifier.value


def _joined(*parts: str) -> str:
	return " ".join(part for part in parts if part)


def _grouped(text: str) -> str:
	return dd.account_text(text) if text else ""


def _party(party: Party | None) -> PartyData | None:
	if party is None:
		return None
	address = party.address
	return PartyData(
		name=party.name,
		trade_name=party.trade_name,
		vat_id=party.vat_id,
		tax_number=party.tax_number,
		legal_id=_scheme(party.legal_registration) if party.legal_registration else "",
		identifiers=[_scheme(item) for item in party.identifiers],
		address=[
			line
			for line in (
				address.line_one,
				address.line_two,
				address.line_three,
				_joined(address.postcode, address.city),
			)
			if line
		],
		country=address.country,
		contact_name=_joined(party.contact.person, party.contact.department),
		phone=party.contact.phone,
		email=party.contact.email,
	)


def _adjustment(item: Adjustment) -> AdjustmentData:
	return AdjustmentData(
		charge=item.charge,
		amount=_amount(item.amount),
		base_amount=_amount(item.base_amount),
		percent=_decimal(item.percent),
		reason=item.reason,
		reason_code=item.reason_code,
		vat_category=item.vat_category,
		vat_rate=_decimal(item.vat_rate),
	)


def _line(line: Line) -> LineData:
	return LineData(
		position=line.position,
		item=line.item,
		description=line.description,
		seller_item_id=line.seller_item_id,
		buyer_item_id=line.buyer_item_id,
		quantity=_decimal(line.quantity),
		unit=line.unit,
		unit_price=_amount(line.unit_price),
		price_base_quantity=_decimal(line.price_base_quantity),
		line_net=_amount(line.net),
		vat_category=line.vat_category,
		vat_rate=_decimal(line.vat_rate),
		note=line.note,
		adjustments=[_adjustment(item) for item in line.adjustments],
	)


def _vat(row: VatRow) -> VatData:
	return VatData(
		category=row.category,
		rate=_decimal(row.rate),
		taxable_amount=_amount(row.taxable_amount),
		tax_amount=_amount(row.tax_amount),
		exemption_reason=row.exemption_reason,
		exemption_code=row.exemption_code,
	)


def _discount(term: DiscountTerm) -> DiscountTermData:
	return DiscountTermData(
		days=_decimal(term.days),
		percent=_decimal(term.percent),
		base_amount=_amount(term.base_amount),
		amount=_amount(term.amount),
		until=_date(term.until),
	)


def _document(reading: Reading) -> DocumentData:
	document = reading.document
	totals = document.totals
	payment = document.payment
	debit = payment.direct_debit
	return DocumentData(
		source=dd.E_INVOICE,
		syntax=str(reading.format.syntax),
		container=str(reading.container),
		type_code=document.type_code,
		number=document.number,
		issue_date=_date(document.issue_date),
		currency=document.currency,
		buyer_reference=document.buyer_reference,
		order_reference=document.order_reference,
		sales_order_reference=document.sales_order_reference,
		contract_reference=document.contract_reference,
		project_reference=document.project_reference,
		preceding=[PrecedingData(item.number, _date(item.date)) for item in document.preceding],
		delivery_date=_date(document.delivery_date),
		period_start=_date(document.period_start),
		period_end=_date(document.period_end),
		seller=_party(document.seller),
		buyer=_party(document.buyer),
		payee=_party(document.payee),
		lines=[_line(line) for line in document.lines],
		adjustments=[_adjustment(item) for item in document.adjustments],
		vat=[_vat(row) for row in document.vat],
		totals=TotalsData(
			lines_net=_amount(totals.lines_net),
			allowances=_amount(totals.allowances),
			charges=_amount(totals.charges),
			net=_amount(totals.net),
			vat=_amount(totals.vat),
			gross=_amount(totals.gross),
			prepaid=_amount(totals.prepaid),
			rounding=_amount(totals.rounding),
			due=_amount(totals.due),
		),
		payment=PaymentData(
			means_code=payment.means_code,
			means_text=payment.means_text,
			reference=payment.reference,
			terms=payment.terms,
			due_date=_date(payment.due_date),
			credit_transfers=[
				AccountData(
					iban=_grouped(account.iban),
					account=account.account,
					bic=account.bic,
					holder=account.holder,
					bank=account.bank,
				)
				for account in payment.credit_transfers
			],
			direct_debit=None
			if debit is None
			else DirectDebitData(debit.mandate, debit.creditor_id, _grouped(debit.debited_account)),
			discounts=[_discount(term) for term in payment.discounts],
		),
		notes=list(document.notes),
	)


def read(content: bytes) -> Result:
	"""The data of the e-invoice a file holds, as the dict of document_data.finish with ``source``
	"e_invoice", its ``syntax`` ("cii" or "ubl") and ``container`` ("xml", or "pdf" for an XML embedded in a PDF);
	otherwise None and the reason. The caller names the attached file."""
	result = einvoice_parser.read(content)
	if isinstance(result, Refusal):
		return Result(None, _REASONS.get(result.reason, result.reason.value))
	refusing = next((code for code in _REFUSING if result.has(code)), None)
	if refusing is not None:
		return Result(None, refusing.value)
	return Result(dd.finish(_document(result)), "")


def attached_names(content: bytes) -> tuple[str, ...]:
	"""The file names of the additional documents an XML e-invoice says it is sent with (BG-24, the filename of
	BT-125). Empty for what is no e-invoice; it never raises."""
	return einvoice_parser.attached_names(content)
