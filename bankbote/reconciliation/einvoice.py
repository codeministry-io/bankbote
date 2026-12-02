"""Reading an e-invoice of EN 16931 into the data of a document, without Frappe (docs/reconciliation.md, "The data
of a document").

The syntaxes are the two the standard names: UN/CEFACT Cross Industry Invoice (CII) and OASIS UBL 2.1, invoice
and credit note. A file is either that XML or a PDF with such an XML embedded, as the hybrid formats carry it.
`read` takes the bytes of a file and answers the data or, for what is no e-invoice, None and the reason; it never
raises. The names of the business terms (BT-1, BG-4 …) are those of EN 16931-1, the paths those of the syntax
bindings of the standard.

XML is parsed with the standard library's expat and a document with a DOCTYPE is refused: entities and external
entities can only be declared in one, so neither is ever expanded or fetched."""

import dataclasses
import io
import re
import xml.etree.ElementTree as ET
from collections.abc import Iterator
from datetime import date
from typing import NamedTuple
from xml.parsers import expat

import pypdf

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

MAX_BYTES = 10 * 1024 * 1024
"""The largest file read: a PDF or an XML above it is not parsed."""
MAX_EMBEDDED = 20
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

CII = "cii"
UBL = "ubl"
CII_ROOT = "{urn:un:unece:uncefact:data:standard:CrossIndustryInvoice:100}CrossIndustryInvoice"
UBL_INVOICE = "{urn:oasis:names:specification:ubl:schema:xsd:Invoice-2}Invoice"
UBL_CREDIT_NOTE = "{urn:oasis:names:specification:ubl:schema:xsd:CreditNote-2}CreditNote"
SYNTAXES = {CII_ROOT: CII, UBL_INVOICE: UBL, UBL_CREDIT_NOTE: UBL}
# The names the hybrid formats give the XML they embed; any other embedded XML is looked at after these.
KNOWN_NAMES = ("factur-x.xml", "zugferd-invoice.xml", "xrechnung.xml", "ubl-invoice.xml")

DEBIT_MEANS = ("49", "59")
_SKONTO = re.compile(r"#SKONTO#(?P<terms>[^\n]*?)#(?:\s|$)")


class Result(NamedTuple):
	"""The data of the e-invoice, or None and why the bytes are none."""

	data: dict | None
	reason: str


class _Refused(Exception):
	def __init__(self, reason: str):
		super().__init__(reason)
		self.reason = reason


def _refuse_doctype(*_arguments: object) -> None:
	raise _Refused(DOCTYPE)


def _qualified(name: str) -> str:
	"""expat gives a namespaced name as "uri}local"; the tree of ElementTree spells it "{uri}local"."""
	return "{" + name if "}" in name else name


def _parse(content: bytes) -> ET.Element:
	"""The root of an XML document without a DOCTYPE; raises _Refused with the reason."""
	builder = ET.TreeBuilder()
	parser = expat.ParserCreate(None, "}")
	parser.buffer_text = True
	parser.StartElementHandler = lambda name, attributes: builder.start(
		_qualified(name), {_qualified(key): value for key, value in attributes.items()}
	)
	parser.EndElementHandler = lambda name: builder.end(_qualified(name))
	parser.CharacterDataHandler = builder.data
	parser.StartDoctypeDeclHandler = _refuse_doctype
	try:
		parser.Parse(content, True)
		return builder.close()
	except expat.ExpatError:
		raise _Refused(NOT_XML) from None


# ---------------------------------------------------------------------------------------------------------------
# Reading the tree by the local names of its elements, so that a prefix other than the usual one reads the same.

_EMPTY = ET.Element("none")


def _local(node: ET.Element) -> str:
	return node.tag.rsplit("}", 1)[-1] if isinstance(node.tag, str) else ""


def _all(node: ET.Element, *path: str) -> list[ET.Element]:
	found = [node]
	for name in path:
		found = [child for item in found for child in item if _local(child) == name]
	return found


def _find(node: ET.Element, *path: str) -> ET.Element:
	found = _all(node, *path)
	return found[0] if found else _EMPTY


def _text(node: ET.Element, *path: str) -> str:
	return " ".join((_find(node, *path).text or "").split())


def _block(node: ET.Element, *path: str) -> str:
	"""A text of several lines: the words of each line are kept apart by one space, the lines by a line break."""
	lines = [" ".join(line.split()) for line in (_find(node, *path).text or "").splitlines()]
	return "\n".join(line for line in lines if line)


def _attribute(node: ET.Element, name: str) -> str:
	return (node.get(name) or "").strip()


def _amount(text: str) -> str:
	if not text:
		return ""
	try:
		return money.text(text)
	except money.AmountError:
		raise _Refused(UNREADABLE_AMOUNT) from None


def _decimal(text: str) -> str:
	if not text:
		return ""
	try:
		return f"{money.to_decimal(text):f}"
	except money.AmountError:
		raise _Refused(UNREADABLE_AMOUNT) from None


def _iso(text: str) -> str:
	"""A date of the syntax as an ISO text; a date that is none is left out."""
	text = text.strip()
	if re.fullmatch(r"\d{4}-\d{2}-\d{2}(Z|[+-]\d{2}:\d{2})?", text):
		text = text[:10]
	elif re.fullmatch(r"\d{8}", text):
		text = f"{text[:4]}-{text[4:6]}-{text[6:]}"
	else:
		return ""
	try:
		return date.fromisoformat(text).isoformat()
	except ValueError:
		return ""


def _cii_date(node: ET.Element, *path: str) -> str:
	"""A CII date: udt:DateTimeString, format 102 (YYYYMMDD) or, when no format is given, a plain date."""
	holder = _find(node, *path)
	text = _find(holder, "DateTimeString")
	if text is _EMPTY:
		return ""
	form = _attribute(text, "format")
	return _iso(text.text or "") if form in ("", "102") else ""


def _joined(*parts: str) -> str:
	return " ".join(part for part in parts if part)


def _scheme(value: str, scheme: str) -> str:
	return f"{scheme}: {value}" if scheme else value


def _grouped(text: str) -> str:
	return dd.account_text(text) if text else ""


# ---------------------------------------------------------------------------------------------------------------
# CII


def _cii_party(node: ET.Element) -> PartyData | None:
	if node is _EMPTY:
		return None
	legal = _find(node, "SpecifiedLegalOrganization")
	address = _find(node, "PostalTradeAddress")
	contact = _find(node, "DefinedTradeContact")
	registrations = {
		_attribute(_find(registration, "ID"), "schemeID"): _text(registration, "ID")
		for registration in _all(node, "SpecifiedTaxRegistration")
	}
	identifiers = [_scheme(_text(node, "ID"), "")] if _text(node, "ID") else []
	identifiers += [
		_scheme(" ".join((item.text or "").split()), _attribute(item, "schemeID"))
		for item in _all(node, "GlobalID")
		if (item.text or "").strip()
	]
	return PartyData(
		name=_text(node, "Name"),
		trade_name=_text(legal, "TradingBusinessName"),
		vat_id=registrations.get("VA", ""),
		tax_number=registrations.get("FC", ""),
		legal_id=_scheme(_text(legal, "ID"), _attribute(_find(legal, "ID"), "schemeID"))
		if _text(legal, "ID")
		else "",
		identifiers=identifiers,
		address=[
			line
			for line in (
				_text(address, "LineOne"),
				_text(address, "LineTwo"),
				_text(address, "LineThree"),
				_joined(_text(address, "PostcodeCode"), _text(address, "CityName")),
			)
			if line
		],
		country=dd.country(_text(address, "CountryID")),
		contact_name=_joined(_text(contact, "PersonName"), _text(contact, "DepartmentName")),
		phone=_text(contact, "TelephoneUniversalCommunication", "CompleteNumber"),
		email=_text(contact, "EmailURIUniversalCommunication", "URIID"),
	)


def _cii_adjustment(node: ET.Element) -> AdjustmentData:
	tax = _find(node, "CategoryTradeTax")
	return AdjustmentData(
		charge=_text(node, "ChargeIndicator", "Indicator").lower() == "true",
		amount=_amount(_text(node, "ActualAmount")),
		base_amount=_amount(_text(node, "BasisAmount")),
		percent=_decimal(_text(node, "CalculationPercent")),
		reason=_text(node, "Reason"),
		reason_code=_text(node, "ReasonCode"),
		vat_category=_text(tax, "CategoryCode"),
		vat_rate=_decimal(_text(tax, "RateApplicablePercent")),
	)


def _cii_line(node: ET.Element) -> LineData:
	product = _find(node, "SpecifiedTradeProduct")
	agreement = _find(node, "SpecifiedLineTradeAgreement")
	price = _find(agreement, "NetPriceProductTradePrice")
	quantity = _find(node, "SpecifiedLineTradeDelivery", "BilledQuantity")
	settlement = _find(node, "SpecifiedLineTradeSettlement")
	tax = _find(settlement, "ApplicableTradeTax")
	base = _find(price, "BasisQuantity")
	return LineData(
		position=_text(node, "AssociatedDocumentLineDocument", "LineID"),
		item=_text(product, "Name"),
		description=_text(product, "Description"),
		seller_item_id=_text(product, "SellerAssignedID"),
		buyer_item_id=_text(product, "BuyerAssignedID"),
		quantity=_decimal(" ".join((quantity.text or "").split())),
		unit=_attribute(quantity, "unitCode"),
		unit_price=_amount(_text(price, "ChargeAmount")),
		price_base_quantity=_decimal(" ".join((base.text or "").split())),
		line_net=_amount(
			_text(settlement, "SpecifiedTradeSettlementLineMonetarySummation", "LineTotalAmount")
		),
		vat_category=_text(tax, "CategoryCode"),
		vat_rate=_decimal(_text(tax, "RateApplicablePercent")),
		note=_text(node, "AssociatedDocumentLineDocument", "IncludedNote", "Content"),
		adjustments=[_cii_adjustment(item) for item in _all(settlement, "SpecifiedTradeAllowanceCharge")],
	)


def _cii_vat(node: ET.Element) -> VatData:
	return VatData(
		category=_text(node, "CategoryCode"),
		rate=_decimal(_text(node, "RateApplicablePercent")),
		taxable_amount=_amount(_text(node, "BasisAmount")),
		tax_amount=_amount(_text(node, "CalculatedAmount")),
		exemption_reason=_text(node, "ExemptionReason"),
		exemption_code=_text(node, "ExemptionReasonCode"),
	)


def _direct_debit(mandate: str, creditor: str, debited: str, means_code: str) -> DirectDebitData | None:
	"""The direct debit of a payment: its mandate and debited account, and the creditor identifier, which the
	seller carries in every invoice and which says something only when the invoice is paid by direct debit."""
	if not (mandate or debited or (creditor and means_code in DEBIT_MEANS)):
		return None
	return DirectDebitData(mandate, creditor, _grouped(debited))


def _cii_account(node: ET.Element) -> AccountData:
	number = _text(node, "PayeePartyCreditorFinancialAccount", "IBANID")
	other = _text(node, "PayeePartyCreditorFinancialAccount", "ProprietaryID")
	return AccountData(
		iban=_grouped(number),
		account="" if number else other,
		bic=_text(node, "PayeeSpecifiedCreditorFinancialInstitution", "BICID"),
		holder=_text(node, "PayeePartyCreditorFinancialAccount", "AccountName"),
		bank=_text(node, "PayeeSpecifiedCreditorFinancialInstitution", "Name"),
	)


def _cii_discount(node: ET.Element) -> DiscountTermData:
	return DiscountTermData(
		days=_decimal(_text(node, "BasisPeriodMeasure")),
		percent=_decimal(_text(node, "CalculationPercent")),
		base_amount=_amount(_text(node, "BasisAmount")),
		amount=_amount(_text(node, "ActualDiscountAmount")),
		until=_cii_date(node, "BasisDateTime"),
	)


def _cii_payment(settlement: ET.Element) -> PaymentData | None:
	means = _all(settlement, "SpecifiedTradeSettlementPaymentMeans")
	terms = _find(settlement, "SpecifiedTradePaymentTerms")
	first = means[0] if means else _EMPTY
	debited = next(
		(
			_text(item, "PayerPartyDebtorFinancialAccount", "IBANID")
			for item in means
			if _text(item, "PayerPartyDebtorFinancialAccount", "IBANID")
		),
		"",
	)
	mandate = _text(terms, "DirectDebitMandateID")
	creditor = _text(settlement, "CreditorReferenceID")
	text, structured = _terms(_block(terms, "Description"))
	return PaymentData(
		means_code=_text(first, "TypeCode"),
		means_text=_text(first, "Information"),
		reference=_text(settlement, "PaymentReference"),
		terms=text,
		due_date=_cii_date(terms, "DueDateDateTime"),
		credit_transfers=[
			_cii_account(item)
			for item in means
			if _text(item, "PayeePartyCreditorFinancialAccount", "IBANID")
			or _text(item, "PayeePartyCreditorFinancialAccount", "ProprietaryID")
		],
		direct_debit=_direct_debit(mandate, creditor, debited, _text(first, "TypeCode")),
		discounts=[_cii_discount(item) for item in _all(terms, "ApplicableTradePaymentDiscountTerms")]
		or structured,
	)


def _cii(root: ET.Element) -> DocumentData:
	document = _find(root, "ExchangedDocument")
	trade = _find(root, "SupplyChainTradeTransaction")
	agreement = _find(trade, "ApplicableHeaderTradeAgreement")
	delivery = _find(trade, "ApplicableHeaderTradeDelivery")
	settlement = _find(trade, "ApplicableHeaderTradeSettlement")
	period = _find(settlement, "BillingSpecifiedPeriod")
	sums = _find(settlement, "SpecifiedTradeSettlementHeaderMonetarySummation")
	payee = _cii_party(_find(settlement, "PayeeTradeParty"))
	return DocumentData(
		type_code=_text(document, "TypeCode"),
		number=_text(document, "ID"),
		issue_date=_cii_date(document, "IssueDateTime"),
		currency=_text(settlement, "InvoiceCurrencyCode"),
		buyer_reference=_text(agreement, "BuyerReference"),
		order_reference=_text(agreement, "BuyerOrderReferencedDocument", "IssuerAssignedID"),
		sales_order_reference=_text(agreement, "SellerOrderReferencedDocument", "IssuerAssignedID"),
		contract_reference=_text(agreement, "ContractReferencedDocument", "IssuerAssignedID"),
		project_reference=_text(agreement, "SpecifiedProcuringProject", "ID"),
		preceding=[
			PrecedingData(_text(item, "IssuerAssignedID"), _cii_date(item, "FormattedIssueDateTime"))
			for item in _all(settlement, "InvoiceReferencedDocument")
		],
		delivery_date=_cii_date(delivery, "ActualDeliverySupplyChainEvent", "OccurrenceDateTime"),
		period_start=_cii_date(period, "StartDateTime"),
		period_end=_cii_date(period, "EndDateTime"),
		seller=_cii_party(_find(agreement, "SellerTradeParty")),
		buyer=_cii_party(_find(agreement, "BuyerTradeParty")),
		payee=payee if payee and (payee.name or payee.identifiers or payee.legal_id) else None,
		lines=[_cii_line(item) for item in _all(trade, "IncludedSupplyChainTradeLineItem")],
		adjustments=[_cii_adjustment(item) for item in _all(settlement, "SpecifiedTradeAllowanceCharge")],
		vat=[_cii_vat(item) for item in _all(settlement, "ApplicableTradeTax")],
		totals=TotalsData(
			lines_net=_amount(_text(sums, "LineTotalAmount")),
			allowances=_amount(_text(sums, "AllowanceTotalAmount")),
			charges=_amount(_text(sums, "ChargeTotalAmount")),
			net=_amount(_text(sums, "TaxBasisTotalAmount")),
			vat=_amount(_text(sums, "TaxTotalAmount")),
			gross=_amount(_text(sums, "GrandTotalAmount")),
			prepaid=_amount(_text(sums, "TotalPrepaidAmount")),
			rounding=_amount(_text(sums, "RoundingAmount")),
			due=_amount(_text(sums, "DuePayableAmount")),
		),
		payment=_cii_payment(settlement),
		notes=[text for item in _all(document, "IncludedNote") if (text := _text(item, "Content"))],
	)


# ---------------------------------------------------------------------------------------------------------------
# UBL


def _ubl_party(node: ET.Element) -> PartyData | None:
	"""A cac:Party; the party of a role, such as AccountingSupplierParty, holds it, a PayeeParty is one."""
	if node is _EMPTY:
		return None
	legal = _find(node, "PartyLegalEntity")
	address = _find(node, "PostalAddress")
	contact = _find(node, "Contact")
	trade = _text(node, "PartyName", "Name")
	registered = _text(legal, "RegistrationName")
	schemes = {
		_text(item, "TaxScheme", "ID").upper(): _text(item, "CompanyID")
		for item in _all(node, "PartyTaxScheme")
	}
	return PartyData(
		name=registered or trade,
		trade_name=trade if registered and trade != registered else "",
		vat_id=schemes.get("VAT", ""),
		tax_number=next((value for scheme, value in schemes.items() if scheme != "VAT" and value), ""),
		legal_id=_scheme(_text(legal, "CompanyID"), _attribute(_find(legal, "CompanyID"), "schemeID"))
		if _text(legal, "CompanyID")
		else "",
		identifiers=[
			_scheme(_text(item, "ID"), _attribute(_find(item, "ID"), "schemeID"))
			for item in _all(node, "PartyIdentification")
			if _text(item, "ID") and _attribute(_find(item, "ID"), "schemeID") != "SEPA"
		],
		address=[
			line
			for line in (
				_text(address, "StreetName"),
				_text(address, "AdditionalStreetName"),
				_text(address, "AddressLine", "Line"),
				_joined(_text(address, "PostalZone"), _text(address, "CityName")),
			)
			if line
		],
		country=dd.country(_text(address, "Country", "IdentificationCode")),
		contact_name=_text(contact, "Name"),
		phone=_text(contact, "Telephone"),
		email=_text(contact, "ElectronicMail"),
	)


def _ubl_adjustment(node: ET.Element) -> AdjustmentData:
	category = _find(node, "TaxCategory")
	return AdjustmentData(
		charge=_text(node, "ChargeIndicator").lower() == "true",
		amount=_amount(_text(node, "Amount")),
		base_amount=_amount(_text(node, "BaseAmount")),
		percent=_decimal(_text(node, "MultiplierFactorNumeric")),
		reason=_text(node, "AllowanceChargeReason"),
		reason_code=_text(node, "AllowanceChargeReasonCode"),
		vat_category=_text(category, "ID"),
		vat_rate=_decimal(_text(category, "Percent")),
	)


def _ubl_line(node: ET.Element) -> LineData:
	item = _find(node, "Item")
	tax = _find(item, "ClassifiedTaxCategory")
	price = _find(node, "Price")
	quantity = next(
		(
			found
			for name in ("InvoicedQuantity", "CreditedQuantity")
			if (found := _find(node, name)) is not _EMPTY
		),
		_EMPTY,
	)
	base = _find(price, "BaseQuantity")
	return LineData(
		position=_text(node, "ID"),
		item=_text(item, "Name"),
		description=_text(item, "Description"),
		seller_item_id=_text(item, "SellersItemIdentification", "ID"),
		buyer_item_id=_text(item, "BuyersItemIdentification", "ID"),
		quantity=_decimal(" ".join((quantity.text or "").split())),
		unit=_attribute(quantity, "unitCode"),
		unit_price=_amount(_text(price, "PriceAmount")),
		price_base_quantity=_decimal(" ".join((base.text or "").split())),
		line_net=_amount(_text(node, "LineExtensionAmount")),
		vat_category=_text(tax, "ID"),
		vat_rate=_decimal(_text(tax, "Percent")),
		note=_text(node, "Note"),
		adjustments=[_ubl_adjustment(found) for found in _all(node, "AllowanceCharge")],
	)


def _ubl_vat(node: ET.Element) -> VatData:
	category = _find(node, "TaxCategory")
	return VatData(
		category=_text(category, "ID"),
		rate=_decimal(_text(category, "Percent")),
		taxable_amount=_amount(_text(node, "TaxableAmount")),
		tax_amount=_amount(_text(node, "TaxAmount")),
		exemption_reason=_text(category, "TaxExemptionReason"),
		exemption_code=_text(category, "TaxExemptionReasonCode"),
	)


def _ubl_account(node: ET.Element) -> AccountData:
	account = _find(node, "PayeeFinancialAccount")
	number = _text(account, "ID")
	return AccountData(
		iban=_grouped(number) if dd.is_iban(number) else "",
		account="" if dd.is_iban(number) else number,
		bic=_text(account, "FinancialInstitutionBranch", "ID"),
		holder=_text(account, "Name"),
		bank=_text(account, "FinancialInstitutionBranch", "Name"),
	)


def _ubl_payment(root: ET.Element) -> PaymentData | None:
	means = _all(root, "PaymentMeans")
	first = means[0] if means else _EMPTY
	mandate = next((item for item in means if _find(item, "PaymentMandate") is not _EMPTY), _EMPTY)
	creditor = next(
		(
			_text(item, "ID")
			for item in _all(root, "AccountingSupplierParty", "Party", "PartyIdentification")
			if _attribute(_find(item, "ID"), "schemeID") == "SEPA" and _text(item, "ID")
		),
		"",
	)
	debited = _text(mandate, "PaymentMandate", "PayerFinancialAccount", "ID")
	terms, discounts = _terms(_block(root, "PaymentTerms", "Note"))
	due = _iso(_text(root, "DueDate")) or _iso(_text(first, "PaymentDueDate"))
	return PaymentData(
		means_code=_text(first, "PaymentMeansCode"),
		means_text=_attribute(_find(first, "PaymentMeansCode"), "name"),
		reference=_text(first, "PaymentID"),
		terms=terms,
		due_date=due,
		credit_transfers=[_ubl_account(item) for item in means if _text(item, "PayeeFinancialAccount", "ID")],
		direct_debit=_direct_debit(
			_text(mandate, "PaymentMandate", "ID"), creditor, debited, _text(first, "PaymentMeansCode")
		),
		discounts=discounts,
	)


def _ubl(root: ET.Element, credit_note: bool) -> DocumentData:
	period = _find(root, "InvoicePeriod")
	order = _find(root, "OrderReference")
	totals = _find(root, "LegalMonetaryTotal")
	line_name = "CreditNoteLine" if credit_note else "InvoiceLine"
	delivery = _find(root, "Delivery")
	tax_total = _find(root, "TaxTotal")
	payee = _ubl_party(_find(root, "PayeeParty"))
	return DocumentData(
		type_code=_text(root, "CreditNoteTypeCode" if credit_note else "InvoiceTypeCode"),
		number=_text(root, "ID"),
		issue_date=_iso(_text(root, "IssueDate")),
		currency=_text(root, "DocumentCurrencyCode"),
		buyer_reference=_text(root, "BuyerReference"),
		order_reference=_text(order, "ID"),
		sales_order_reference=_text(order, "SalesOrderID"),
		contract_reference=_text(root, "ContractDocumentReference", "ID"),
		project_reference=_text(root, "ProjectReference", "ID"),
		preceding=[
			PrecedingData(_text(item, "ID"), _iso(_text(item, "IssueDate")))
			for item in _all(root, "BillingReference", "InvoiceDocumentReference")
		],
		delivery_date=_iso(_text(delivery, "ActualDeliveryDate")),
		period_start=_iso(_text(period, "StartDate")),
		period_end=_iso(_text(period, "EndDate")),
		seller=_ubl_party(_find(root, "AccountingSupplierParty", "Party")),
		buyer=_ubl_party(_find(root, "AccountingCustomerParty", "Party")),
		payee=payee if payee and (payee.name or payee.identifiers or payee.legal_id) else None,
		lines=[_ubl_line(item) for item in _all(root, line_name)],
		adjustments=[_ubl_adjustment(item) for item in _all(root, "AllowanceCharge")],
		vat=[_ubl_vat(item) for total in _all(root, "TaxTotal") for item in _all(total, "TaxSubtotal")],
		totals=TotalsData(
			lines_net=_amount(_text(totals, "LineExtensionAmount")),
			allowances=_amount(_text(totals, "AllowanceTotalAmount")),
			charges=_amount(_text(totals, "ChargeTotalAmount")),
			net=_amount(_text(totals, "TaxExclusiveAmount")),
			vat=_amount(_text(tax_total, "TaxAmount")),
			gross=_amount(_text(totals, "TaxInclusiveAmount")),
			prepaid=_amount(_text(totals, "PrepaidAmount")),
			rounding=_amount(_text(totals, "PayableRoundingAmount")),
			due=_amount(_text(totals, "PayableAmount")),
		),
		payment=_ubl_payment(root),
		notes=[
			" ".join((item.text or "").split()) for item in _all(root, "Note") if (item.text or "").strip()
		],
	)


# ---------------------------------------------------------------------------------------------------------------
# Payment terms in the structured text of the German CIUS: #SKONTO#TAGE=14#PROZENT=2.00#BASISBETRAG=100.00#


def _structured(line: str) -> DiscountTermData | None:
	"""The early payment discount of a line like ``#SKONTO#TAGE=14#PROZENT=2.00#``, None for any other line."""
	match = _SKONTO.search(line + " ")
	if not match:
		return None
	values = dict(part.split("=", 1) for part in match["terms"].split("#") if "=" in part)
	try:
		return DiscountTermData(
			days=_decimal(values.get("TAGE", "")),
			percent=_decimal(values.get("PROZENT", "")),
			base_amount=_amount(values.get("BASISBETRAG", "")),
		)
	except _Refused:
		return None


def _terms(text: str) -> tuple[str, list[DiscountTermData]]:
	"""The payment terms without their structured lines, and the early payment discounts those lines give. A
	line that does not read stays in the terms."""
	kept: list[str] = []
	found: list[DiscountTermData] = []
	for line in text.splitlines():
		term = _structured(line)
		if term is None:
			kept.append(line)
		else:
			found.append(term)
	return "\n".join(kept), found


# ---------------------------------------------------------------------------------------------------------------


def _document(content: bytes) -> tuple[DocumentData, str]:
	root = _parse(content)
	syntax = SYNTAXES.get(root.tag)
	if syntax is None:
		raise _Refused(NOT_AN_EINVOICE)
	data = _cii(root) if syntax == CII else _ubl(root, root.tag == UBL_CREDIT_NOTE)
	if len(data.lines) > dd.MAX_LINES:
		raise _Refused(TOO_MANY_LINES)
	totals = data.totals
	if not data.number and not (totals and totals.gross):
		raise _Refused(INCOMPLETE)
	return data, syntax


def _embedded(content: bytes) -> Iterator[bytes]:
	"""The XML files embedded in a PDF, the names the hybrid formats use first; raises _Refused when it is no
	PDF that can be read or carries none."""
	try:
		reader = pypdf.PdfReader(io.BytesIO(content))
		if reader.is_encrypted:
			raise _Refused(ENCRYPTED_PDF)
		files = [
			(attachment.name, attachment)
			for _index, attachment in zip(range(MAX_EMBEDDED), reader.attachment_list, strict=False)
			if attachment.name.lower().endswith(".xml")
		]
		files.sort(key=lambda item: item[0].lower() not in KNOWN_NAMES)
		if not files:
			raise _Refused(NO_EMBEDDED_XML)
		for _name, attachment in files:
			yield attachment.content
	except _Refused:
		raise
	except Exception:  # pypdf raises its own and standard errors for damaged files
		raise _Refused(UNREADABLE_PDF) from None


def _read_pdf(content: bytes) -> tuple[DocumentData, str]:
	reason = NOT_AN_EINVOICE
	for xml in _embedded(content):
		if len(xml) > MAX_BYTES:
			reason = TOO_LARGE
			continue
		try:
			return _document(xml)
		except _Refused as refused:
			reason = refused.reason
	raise _Refused(reason)


def read(content: bytes) -> Result:
	"""The data of the e-invoice a file holds, as the dict of document_data.finish with ``source``
	"e_invoice", its ``syntax`` ("cii" or "ubl") and ``container`` ("xml", or "pdf" for an XML embedded in a PDF);
	otherwise None and the reason. The caller names the attached file."""
	try:
		if not isinstance(content, bytes | bytearray) or len(content) > MAX_BYTES:
			raise _Refused(TOO_LARGE)
		pdf = content.lstrip()[:5] == b"%PDF-"
		data, syntax = _read_pdf(bytes(content)) if pdf else _document(bytes(content))
	except _Refused as refused:
		return Result(None, refused.reason)
	data = dataclasses.replace(data, source=dd.E_INVOICE, syntax=syntax, container="pdf" if pdf else "xml")
	return Result(dd.finish(data), "")


def attached_names(content: bytes) -> tuple[str, ...]:
	"""The file names of the additional documents an XML e-invoice says it is sent with (BG-24, the filename of
	BT-125): in CII ``AdditionalReferencedDocument/AttachmentBinaryObject``, in UBL
	``AdditionalDocumentReference/Attachment/EmbeddedDocumentBinaryObject``. Empty for what is no e-invoice; it
	never raises."""
	try:
		if not isinstance(content, bytes | bytearray) or len(content) > MAX_BYTES:
			raise _Refused(TOO_LARGE)
		root = _parse(bytes(content))
	except _Refused:
		return ()
	if SYNTAXES.get(root.tag) == CII:
		path = (
			"SupplyChainTradeTransaction",
			"ApplicableHeaderTradeAgreement",
			"AdditionalReferencedDocument",
		)
		objects = [
			item for document in _all(root, *path) for item in _all(document, "AttachmentBinaryObject")
		]
	else:
		objects = [
			item
			for document in _all(root, "AdditionalDocumentReference")
			for item in _all(document, "Attachment", "EmbeddedDocumentBinaryObject")
		]
	return tuple(name for item in objects if (name := _attribute(item, "filename")))
