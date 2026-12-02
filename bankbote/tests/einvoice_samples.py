"""Invented e-invoices of EN 16931 in both syntaxes, written from the structure of the standard: UN/CEFACT Cross
Industry Invoice and UBL 2.1, an invoice, a credit note and an invoice paid by direct debit, and the same inside
a PDF. Every name, number and IBAN is invented (IBANs with a valid check digit and the bank code 12345678)."""

import io
from xml.sax.saxutils import escape

import pypdf

SELLER_IBAN = "DE33123456780000000004"
BUYER_IBAN = "DE60123456780000000003"

CII_ROOT = (
	'<rsm:CrossIndustryInvoice xmlns:rsm="urn:un:unece:uncefact:data:standard:CrossIndustryInvoice:100" '
	'xmlns:ram="urn:un:unece:uncefact:data:standard:ReusableAggregateBusinessInformationEntity:100" '
	'xmlns:udt="urn:un:unece:uncefact:data:standard:UnqualifiedDataType:100" '
	'xmlns:qdt="urn:un:unece:uncefact:data:standard:QualifiedDataType:100">'
)
UBL_INVOICE_ROOT = (
	'<Invoice xmlns="urn:oasis:names:specification:ubl:schema:xsd:Invoice-2" '
	'xmlns:cac="urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2" '
	'xmlns:cbc="urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2">'
)
UBL_CREDIT_NOTE_ROOT = (
	'<CreditNote xmlns="urn:oasis:names:specification:ubl:schema:xsd:CreditNote-2" '
	'xmlns:cac="urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2" '
	'xmlns:cbc="urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2">'
)


class Markup(str):
	"""Text that is already XML."""


def x(tag: str, *content: object, **attributes: str) -> Markup:
	"""An element: its content is text, which is escaped, or elements made by x."""
	attrs = "".join(f' {name}="{escape(value, {chr(34): "&quot;"})}"' for name, value in attributes.items())
	inner = "".join(item if isinstance(item, Markup) else escape(str(item)) for item in content)
	return Markup(f"<{tag}{attrs}>{inner}</{tag}>")


def document(
	root: str, *content: object, declaration: str = '<?xml version="1.0" encoding="UTF-8"?>'
) -> bytes:
	closing = root.split()[0].lstrip("<")
	return (declaration + root + "".join(str(item) for item in content) + f"</{closing}>").encode("utf-8")


# ---------------------------------------------------------------------------------------------------------------
# Cross Industry Invoice


def _cii_party(
	tag: str, name: str, trade: str, street: str, postcode: str, city: str, vat: str = "", tax: str = ""
) -> Markup:
	return x(
		tag,
		x("ram:ID", "SELLER-17" if vat else "BUYER-5"),
		x("ram:Name", name),
		x(
			"ram:SpecifiedLegalOrganization",
			x("ram:ID", "HRB 12345", schemeID="0002"),
			x("ram:TradingBusinessName", trade),
		),
		x(
			"ram:DefinedTradeContact",
			x("ram:PersonName", "Erika Beispiel"),
			x("ram:TelephoneUniversalCommunication", x("ram:CompleteNumber", "+49 30 5550100")),
			x("ram:EmailURIUniversalCommunication", x("ram:URIID", "erika@example.com")),
		),
		x(
			"ram:PostalTradeAddress",
			x("ram:PostcodeCode", postcode),
			x("ram:LineOne", street),
			x("ram:CityName", city),
			x("ram:CountryID", "DE"),
		),
		*([x("ram:SpecifiedTaxRegistration", x("ram:ID", vat, schemeID="VA"))] if vat else []),
		*([x("ram:SpecifiedTaxRegistration", x("ram:ID", tax, schemeID="FC"))] if tax else []),
	)


def _cii_line(number: str, name: str, quantity: str, unit: str, price: str, net: str, rate: str) -> Markup:
	return x(
		"ram:IncludedSupplyChainTradeLineItem",
		x("ram:AssociatedDocumentLineDocument", x("ram:LineID", number)),
		x(
			"ram:SpecifiedTradeProduct",
			x("ram:SellerAssignedID", f"ART-{number}"),
			x("ram:Name", name),
			x("ram:Description", f"Description of {name}"),
		),
		x(
			"ram:SpecifiedLineTradeAgreement",
			x("ram:NetPriceProductTradePrice", x("ram:ChargeAmount", price)),
		),
		x("ram:SpecifiedLineTradeDelivery", x("ram:BilledQuantity", quantity, unitCode=unit)),
		x(
			"ram:SpecifiedLineTradeSettlement",
			x(
				"ram:ApplicableTradeTax",
				x("ram:TypeCode", "VAT"),
				x("ram:CategoryCode", "S"),
				x("ram:RateApplicablePercent", rate),
			),
			x("ram:SpecifiedTradeSettlementLineMonetarySummation", x("ram:LineTotalAmount", net)),
		),
	)


def _cii_tax(basis: str, amount: str, rate: str) -> Markup:
	return x(
		"ram:ApplicableTradeTax",
		x("ram:CalculatedAmount", amount),
		x("ram:TypeCode", "VAT"),
		x("ram:BasisAmount", basis),
		x("ram:CategoryCode", "S"),
		x("ram:RateApplicablePercent", rate),
	)


def cii(
	number: str = "R-2027-0042",
	type_code: str = "380",
	*,
	debit: bool = False,
	preceding: str = "",
	transfer: bool = True,
	lines: int = 2,
	attachment: str = "",
) -> bytes:
	"""An invoice of 1,100.00 net in two lines, a document allowance of 100.00, VAT of 19 % and 7 %, 78.00 paid
	in advance; by credit transfer or by SEPA direct debit; with ``attachment``, an additional document of that file
	name, as an e-invoice names the PDF it is sent with."""
	means = (
		x(
			"ram:SpecifiedTradeSettlementPaymentMeans",
			x("ram:TypeCode", "59"),
			x("ram:PayerPartyDebtorFinancialAccount", x("ram:IBANID", BUYER_IBAN)),
		)
		if debit
		else x(
			"ram:SpecifiedTradeSettlementPaymentMeans",
			x("ram:TypeCode", "58"),
			x("ram:Information", "Payment by transfer"),
			x(
				"ram:PayeePartyCreditorFinancialAccount",
				x("ram:IBANID", SELLER_IBAN),
				x("ram:AccountName", "Muster Software GmbH"),
			),
			x("ram:PayeeSpecifiedCreditorFinancialInstitution", x("ram:BICID", "EXAMPLEXXX")),
		)
	)
	terms = x(
		"ram:SpecifiedTradePaymentTerms",
		x("ram:Description", "Payable within 30 days.\n#SKONTO#TAGE=14#PROZENT=2.00#BASISBETRAG=1100.00#\n"),
		x("ram:DueDateDateTime", x("udt:DateTimeString", "20270214", format="102")),
		*([x("ram:DirectDebitMandateID", "MANDATE-77")] if debit else []),
	)
	settlement = x(
		"ram:ApplicableHeaderTradeSettlement",
		*([x("ram:CreditorReferenceID", "DE98ZZZ09999999999")] if debit else []),
		x("ram:PaymentReference", "R-2027-0042 Muster"),
		x("ram:InvoiceCurrencyCode", "EUR"),
		*([means] if transfer or debit else []),
		_cii_tax("900.00", "171.00", "19.00"),
		_cii_tax("100.00", "7.00", "7"),
		x(
			"ram:BillingSpecifiedPeriod",
			x("ram:StartDateTime", x("udt:DateTimeString", "20270101", format="102")),
			x("ram:EndDateTime", x("udt:DateTimeString", "20270131", format="102")),
		),
		x(
			"ram:SpecifiedTradeAllowanceCharge",
			x("ram:ChargeIndicator", x("udt:Indicator", "false")),
			x("ram:ActualAmount", "100.00"),
			x("ram:ReasonCode", "95"),
			x("ram:Reason", "Volume discount"),
			x(
				"ram:CategoryTradeTax",
				x("ram:TypeCode", "VAT"),
				x("ram:CategoryCode", "S"),
				x("ram:RateApplicablePercent", "19"),
			),
		),
		terms,
		x(
			"ram:SpecifiedTradeSettlementHeaderMonetarySummation",
			x("ram:LineTotalAmount", "1100.00"),
			x("ram:AllowanceTotalAmount", "100.00"),
			x("ram:TaxBasisTotalAmount", "1000.00"),
			x("ram:TaxTotalAmount", "178.00", currencyID="EUR"),
			x("ram:GrandTotalAmount", "1178.00"),
			x("ram:TotalPrepaidAmount", "78.00"),
			x("ram:DuePayableAmount", "1100.00"),
		),
		*(
			[
				x(
					"ram:InvoiceReferencedDocument",
					x("ram:IssuerAssignedID", preceding),
					x("ram:FormattedIssueDateTime", x("qdt:DateTimeString", "20261215", format="102")),
				)
			]
			if preceding
			else []
		),
	)
	items = [
		_cii_line("1", "Consulting", "10", "HUR", "100.00", "1000.00", "19.00"),
		_cii_line("2", "Handbook", "5", "H87", "20.00", "100.00", "7"),
	][:lines]
	return document(
		CII_ROOT,
		x(
			"rsm:ExchangedDocumentContext",
			x("ram:GuidelineSpecifiedDocumentContextParameter", x("ram:ID", "urn:cen.eu:en16931:2017")),
		),
		x(
			"rsm:ExchangedDocument",
			x("ram:ID", number),
			x("ram:TypeCode", type_code),
			x("ram:IssueDateTime", x("udt:DateTimeString", "20270115", format="102")),
			x("ram:IncludedNote", x("ram:Content", "Thank you for your order.")),
		),
		x(
			"rsm:SupplyChainTradeTransaction",
			*items,
			x(
				"ram:ApplicableHeaderTradeAgreement",
				x("ram:BuyerReference", "04011000-12345-34"),
				_cii_party(
					"ram:SellerTradeParty",
					"Muster Software GmbH",
					"Muster Software",
					"Beispielweg 1",
					"10115",
					"Berlin",
					vat="DE123456789",
					tax="27/123/45678",
				),
				_cii_party(
					"ram:BuyerTradeParty", "Beispiel Handel AG", "", "Probestrasse 2", "20095", "Hamburg"
				),
				x("ram:SellerOrderReferencedDocument", x("ram:IssuerAssignedID", "SO-9")),
				x("ram:BuyerOrderReferencedDocument", x("ram:IssuerAssignedID", "PO-2027-11")),
				x("ram:ContractReferencedDocument", x("ram:IssuerAssignedID", "CONTRACT-3")),
				*(
					[
						x(
							"ram:AdditionalReferencedDocument",
							x("ram:IssuerAssignedID", number),
							x("ram:TypeCode", "916"),
							x(
								"ram:AttachmentBinaryObject",
								"JVBERi0=",
								mimeCode="application/pdf",
								filename=attachment,
							),
						)
					]
					if attachment
					else []
				),
				x(
					"ram:SpecifiedProcuringProject",
					x("ram:ID", "PROJECT-8"),
					x("ram:Name", "Project Reference"),
				),
			),
			x(
				"ram:ApplicableHeaderTradeDelivery",
				x(
					"ram:ActualDeliverySupplyChainEvent",
					x("ram:OccurrenceDateTime", x("udt:DateTimeString", "20270110", format="102")),
				),
			),
			settlement,
		),
	)


REVERSE_CHARGE_SELLER_VAT = "ATU12345675"


def cii_reverse_charge(number: str = "AT-2027-0007", issue: str = "20270115", due: str = "20270214") -> bytes:
	"""An intra-community supply of 200.00 from a seller in Austria: category K, rate 0, no tax, as such an invoice
	prints it; the buyer owes the tax."""
	category = (x("ram:CategoryCode", "K"), x("ram:RateApplicablePercent", "0"))
	return document(
		CII_ROOT,
		x(
			"rsm:ExchangedDocumentContext",
			x("ram:GuidelineSpecifiedDocumentContextParameter", x("ram:ID", "urn:cen.eu:en16931:2017")),
		),
		x(
			"rsm:ExchangedDocument",
			x("ram:ID", number),
			x("ram:TypeCode", "380"),
			x("ram:IssueDateTime", x("udt:DateTimeString", issue, format="102")),
		),
		x(
			"rsm:SupplyChainTradeTransaction",
			x(
				"ram:IncludedSupplyChainTradeLineItem",
				x("ram:AssociatedDocumentLineDocument", x("ram:LineID", "1")),
				x("ram:SpecifiedTradeProduct", x("ram:Name", "Tools")),
				x(
					"ram:SpecifiedLineTradeAgreement",
					x("ram:NetPriceProductTradePrice", x("ram:ChargeAmount", "200.00")),
				),
				x("ram:SpecifiedLineTradeDelivery", x("ram:BilledQuantity", "1", unitCode="H87")),
				x(
					"ram:SpecifiedLineTradeSettlement",
					x("ram:ApplicableTradeTax", x("ram:TypeCode", "VAT"), *category),
					x(
						"ram:SpecifiedTradeSettlementLineMonetarySummation",
						x("ram:LineTotalAmount", "200.00"),
					),
				),
			),
			x(
				"ram:ApplicableHeaderTradeAgreement",
				x(
					"ram:SellerTradeParty",
					x("ram:Name", "Alpen Werkzeug GmbH"),
					x(
						"ram:PostalTradeAddress",
						x("ram:PostcodeCode", "1010"),
						x("ram:LineOne", "Musterweg 3"),
						x("ram:CityName", "Wien"),
						x("ram:CountryID", "AT"),
					),
					x("ram:SpecifiedTaxRegistration", x("ram:ID", REVERSE_CHARGE_SELLER_VAT, schemeID="VA")),
				),
				x(
					"ram:BuyerTradeParty",
					x("ram:Name", "Beispiel Handel AG"),
					x("ram:PostalTradeAddress", x("ram:CityName", "Hamburg"), x("ram:CountryID", "DE")),
					x("ram:SpecifiedTaxRegistration", x("ram:ID", "DE987654321", schemeID="VA")),
				),
			),
			x("ram:ApplicableHeaderTradeDelivery"),
			x(
				"ram:ApplicableHeaderTradeSettlement",
				x("ram:InvoiceCurrencyCode", "EUR"),
				x(
					"ram:ApplicableTradeTax",
					x("ram:CalculatedAmount", "0.00"),
					x("ram:TypeCode", "VAT"),
					x("ram:ExemptionReason", "Intra-community supply"),
					x("ram:BasisAmount", "200.00"),
					*category,
				),
				x(
					"ram:SpecifiedTradePaymentTerms",
					x("ram:DueDateDateTime", x("udt:DateTimeString", due, format="102")),
				),
				x(
					"ram:SpecifiedTradeSettlementHeaderMonetarySummation",
					x("ram:LineTotalAmount", "200.00"),
					x("ram:TaxBasisTotalAmount", "200.00"),
					x("ram:TaxTotalAmount", "0.00", currencyID="EUR"),
					x("ram:GrandTotalAmount", "200.00"),
					x("ram:DuePayableAmount", "200.00"),
				),
			),
		),
	)


# ---------------------------------------------------------------------------------------------------------------
# UBL 2.1


def _ubl_party(
	role: str, name: str, trade: str, street: str, postcode: str, city: str, vat: str = "", tax: str = ""
) -> Markup:
	return x(
		role,
		x(
			"cac:Party",
			x("cbc:EndpointID", "invoices@example.com", schemeID="EM"),
			x("cac:PartyIdentification", x("cbc:ID", "SELLER-17" if vat else "BUYER-5")),
			*(
				[x("cac:PartyIdentification", x("cbc:ID", "DE98ZZZ09999999999", schemeID="SEPA"))]
				if vat
				else []
			),
			x("cac:PartyName", x("cbc:Name", trade or name)),
			x(
				"cac:PostalAddress",
				x("cbc:StreetName", street),
				x("cbc:CityName", city),
				x("cbc:PostalZone", postcode),
				x("cac:Country", x("cbc:IdentificationCode", "DE")),
			),
			*(
				[x("cac:PartyTaxScheme", x("cbc:CompanyID", vat), x("cac:TaxScheme", x("cbc:ID", "VAT")))]
				if vat
				else []
			),
			*(
				[x("cac:PartyTaxScheme", x("cbc:CompanyID", tax), x("cac:TaxScheme", x("cbc:ID", "FC")))]
				if tax
				else []
			),
			x(
				"cac:PartyLegalEntity",
				x("cbc:RegistrationName", name),
				x("cbc:CompanyID", "HRB 12345", schemeID="0002"),
			),
			x(
				"cac:Contact",
				x("cbc:Name", "Erika Beispiel"),
				x("cbc:Telephone", "+49 30 5550100"),
				x("cbc:ElectronicMail", "erika@example.com"),
			),
		),
	)


def _ubl_line(
	tag: str,
	quantity_tag: str,
	number: str,
	name: str,
	quantity: str,
	unit: str,
	price: str,
	net: str,
	rate: str,
) -> Markup:
	return x(
		tag,
		x("cbc:ID", number),
		x("cbc:Note", f"Note {number}"),
		x(quantity_tag, quantity, unitCode=unit),
		x("cbc:LineExtensionAmount", net, currencyID="EUR"),
		x(
			"cac:Item",
			x("cbc:Description", f"Description of {name}"),
			x("cbc:Name", name),
			x("cac:BuyersItemIdentification", x("cbc:ID", f"BUY-{number}")),
			x("cac:SellersItemIdentification", x("cbc:ID", f"ART-{number}")),
			x(
				"cac:ClassifiedTaxCategory",
				x("cbc:ID", "S"),
				x("cbc:Percent", rate),
				x("cac:TaxScheme", x("cbc:ID", "VAT")),
			),
		),
		x(
			"cac:Price",
			x("cbc:PriceAmount", price, currencyID="EUR"),
			x("cbc:BaseQuantity", "1", unitCode=unit),
		),
	)


def _ubl_subtotal(basis: str, amount: str, rate: str) -> Markup:
	return x(
		"cac:TaxSubtotal",
		x("cbc:TaxableAmount", basis, currencyID="EUR"),
		x("cbc:TaxAmount", amount, currencyID="EUR"),
		x(
			"cac:TaxCategory",
			x("cbc:ID", "S"),
			x("cbc:Percent", rate),
			x("cac:TaxScheme", x("cbc:ID", "VAT")),
		),
	)


def ubl(
	number: str = "R-2027-0042",
	*,
	credit_note: bool = False,
	debit: bool = False,
	preceding: str = "",
	attachment: str = "",
) -> bytes:
	"""The same invoice as ``cii`` in UBL, or as a credit note; ``attachment`` as in ``cii``."""
	line, quantity = (
		("cac:CreditNoteLine", "cbc:CreditedQuantity")
		if credit_note
		else ("cac:InvoiceLine", "cbc:InvoicedQuantity")
	)
	means = (
		x(
			"cac:PaymentMeans",
			x("cbc:PaymentMeansCode", "59", name="SEPA direct debit"),
			x("cbc:PaymentID", "R-2027-0042 Muster"),
			x(
				"cac:PaymentMandate",
				x("cbc:ID", "MANDATE-77"),
				x("cac:PayerFinancialAccount", x("cbc:ID", BUYER_IBAN)),
			),
		)
		if debit
		else x(
			"cac:PaymentMeans",
			x("cbc:PaymentMeansCode", "58", name="Payment by transfer"),
			x("cbc:PaymentID", "R-2027-0042 Muster"),
			x(
				"cac:PayeeFinancialAccount",
				x("cbc:ID", SELLER_IBAN),
				x("cbc:Name", "Muster Software GmbH"),
				x("cac:FinancialInstitutionBranch", x("cbc:ID", "EXAMPLEXXX")),
			),
		)
	)
	return document(
		UBL_CREDIT_NOTE_ROOT if credit_note else UBL_INVOICE_ROOT,
		x("cbc:CustomizationID", "urn:cen.eu:en16931:2017"),
		x("cbc:ID", number),
		x("cbc:IssueDate", "2027-01-15"),
		*([] if credit_note else [x("cbc:DueDate", "2027-02-14")]),
		x(
			"cbc:CreditNoteTypeCode" if credit_note else "cbc:InvoiceTypeCode",
			"381" if credit_note else "380",
		),
		x("cbc:Note", "Thank you for your order."),
		x("cbc:DocumentCurrencyCode", "EUR"),
		x("cbc:BuyerReference", "04011000-12345-34"),
		x("cac:InvoicePeriod", x("cbc:StartDate", "2027-01-01"), x("cbc:EndDate", "2027-01-31")),
		x("cac:OrderReference", x("cbc:ID", "PO-2027-11"), x("cbc:SalesOrderID", "SO-9")),
		*(
			[
				x(
					"cac:BillingReference",
					x(
						"cac:InvoiceDocumentReference",
						x("cbc:ID", preceding),
						x("cbc:IssueDate", "2026-12-15"),
					),
				)
			]
			if preceding
			else []
		),
		x("cac:ContractDocumentReference", x("cbc:ID", "CONTRACT-3")),
		*(
			[
				x(
					"cac:AdditionalDocumentReference",
					x("cbc:ID", number),
					x(
						"cac:Attachment",
						x(
							"cbc:EmbeddedDocumentBinaryObject",
							"JVBERi0=",
							mimeCode="application/pdf",
							filename=attachment,
						),
					),
				)
			]
			if attachment
			else []
		),
		*([] if credit_note else [x("cac:ProjectReference", x("cbc:ID", "PROJECT-8"))]),
		_ubl_party(
			"cac:AccountingSupplierParty",
			"Muster Software GmbH",
			"Muster Software",
			"Beispielweg 1",
			"10115",
			"Berlin",
			vat="DE123456789",
			tax="27/123/45678",
		),
		_ubl_party(
			"cac:AccountingCustomerParty", "Beispiel Handel AG", "", "Probestrasse 2", "20095", "Hamburg"
		),
		x(
			"cac:PayeeParty",
			x("cac:PartyIdentification", x("cbc:ID", "PAYEE-1")),
			x("cac:PartyName", x("cbc:Name", "Payment Service Example Ltd")),
		),
		x("cac:Delivery", x("cbc:ActualDeliveryDate", "2027-01-10")),
		means,
		x(
			"cac:PaymentTerms",
			x("cbc:Note", "Payable within 30 days.\n#SKONTO#TAGE=14#PROZENT=2.00#BASISBETRAG=1100.00#\n"),
		),
		x(
			"cac:AllowanceCharge",
			x("cbc:ChargeIndicator", "false"),
			x("cbc:AllowanceChargeReasonCode", "95"),
			x("cbc:AllowanceChargeReason", "Volume discount"),
			x("cbc:Amount", "100.00", currencyID="EUR"),
			x(
				"cac:TaxCategory",
				x("cbc:ID", "S"),
				x("cbc:Percent", "19"),
				x("cac:TaxScheme", x("cbc:ID", "VAT")),
			),
		),
		x(
			"cac:TaxTotal",
			x("cbc:TaxAmount", "178.00", currencyID="EUR"),
			_ubl_subtotal("900.00", "171.00", "19.00"),
			_ubl_subtotal("100.00", "7.00", "7"),
		),
		x(
			"cac:LegalMonetaryTotal",
			x("cbc:LineExtensionAmount", "1100.00", currencyID="EUR"),
			x("cbc:TaxExclusiveAmount", "1000.00", currencyID="EUR"),
			x("cbc:TaxInclusiveAmount", "1178.00", currencyID="EUR"),
			x("cbc:AllowanceTotalAmount", "100.00", currencyID="EUR"),
			x("cbc:PrepaidAmount", "78.00", currencyID="EUR"),
			x("cbc:PayableAmount", "1100.00", currencyID="EUR"),
		),
		_ubl_line(line, quantity, "1", "Consulting", "10", "HUR", "100.00", "1000.00", "19.00"),
		_ubl_line(line, quantity, "2", "Handbook", "5", "H87", "20.00", "100.00", "7"),
	)


# ---------------------------------------------------------------------------------------------------------------
# PDF


def pdf(*embedded: tuple[str, bytes], password: str = "") -> bytes:
	"""A one-page PDF carrying the files as embedded files."""
	writer = pypdf.PdfWriter()
	writer.add_blank_page(595, 842)
	for name, content in embedded:
		writer.add_attachment(name, content)
	if password:
		writer.encrypt(password)
	buffer = io.BytesIO()
	writer.write(buffer)
	return buffer.getvalue()
