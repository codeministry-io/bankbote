"""Invented invoices with early payment discounts and the discount accounts of a company on SKR03 and on SKR04,
with the account numbers of these charts. The amounts are those of the worked examples in docs/reconciliation.md."""

from datetime import date

from bankbote.reconciliation.facts import (
	GRANTED,
	PERCENTAGE,
	RECEIVED,
	DiscountAccount,
	InvoiceDetails,
	InvoiceItem,
	InvoiceTax,
	ItemTax,
	OpenInvoice,
	PaymentTerm,
	Settings,
)
from bankbote.tests import reconciliation_data as data

UNTIL = date(2027, 1, 12)


def account(number: str, name: str) -> str:
	return f"{number} - {name} - EX"


# SKR03
OUTPUT_19 = account("1776", "Umsatzsteuer 19 %")
OUTPUT_7 = account("1771", "Umsatzsteuer 7 %")
INPUT_19 = account("1576", "Abziehbare Vorsteuer 19 %")
INPUT_7 = account("1571", "Abziehbare Vorsteuer 7 %")
INPUT_13B = account("1577", "Abziehbare Vorsteuer nach § 13b UStG 19 %")
OUTPUT_13B = account("1787", "Umsatzsteuer nach § 13b UStG 19 %")
INPUT_ACQUISITION = account("1574", "Abziehbare Vorsteuer aus innergemeinschaftlichem Erwerb 19 %")
OUTPUT_ACQUISITION = account("1774", "Umsatzsteuer aus innergemeinschaftlichem Erwerb 19 %")
REVENUE_19 = account("8400", "Erlöse 19 % USt")
REVENUE_7 = account("8300", "Erlöse 7 % USt")
REVENUE_EU_SUPPLY = account("8125", "Steuerfreie innergemeinschaftliche Lieferungen § 4 Nr. 1b UStG")
GOODS_19 = account("3400", "Wareneingang 19 % Vorsteuer")
GOODS_7 = account("3300", "Wareneingang 7 % Vorsteuer")
ACQUISITION = account("3425", "Innergemeinschaftlicher Erwerb 19 % Vorsteuer und 19 % Umsatzsteuer")
CONSTRUCTION = account(
	"3120", "Bauleistungen eines im Inland ansässigen Unternehmers 19 % Vorsteuer und 19 % USt"
)
OTHER_COSTS = account("4900", "Sonstige betriebliche Aufwendungen")
GRANTED_19 = account("8736", "Gewährte Skonti 19 % USt")
GRANTED_7 = account("8731", "Gewährte Skonti 7 % USt")
GRANTED_EU_SUPPLY = account("8743", "Gewährte Skonti aus steuerfreien innergemeinschaftlichen Lieferungen")
RECEIVED_19 = account("3736", "Erhaltene Skonti 19 % Vorsteuer")
RECEIVED_7 = account("3731", "Erhaltene Skonti 7 % Vorsteuer")
RECEIVED_ACQUISITION = account(
	"3748", "Erhaltene Skonti aus steuerpflichtigem innergemeinschaftlichem Erwerb 19 %"
)

SKR03_TABLE = (
	DiscountAccount(GRANTED, tax_account=OUTPUT_19, discount_account=GRANTED_19),
	DiscountAccount(GRANTED, tax_account=OUTPUT_7, discount_account=GRANTED_7),
	DiscountAccount(GRANTED, item_account=REVENUE_EU_SUPPLY, discount_account=GRANTED_EU_SUPPLY),
	DiscountAccount(RECEIVED, tax_account=INPUT_19, discount_account=RECEIVED_19),
	DiscountAccount(RECEIVED, tax_account=INPUT_7, discount_account=RECEIVED_7),
	DiscountAccount(RECEIVED, tax_account=OUTPUT_ACQUISITION, discount_account=RECEIVED_ACQUISITION),
	DiscountAccount(RECEIVED, tax_account=OUTPUT_13B, use_item_account=True),
)
SKR03 = Settings(discount_accounts=SKR03_TABLE)

# SKR04
SKR04_OUTPUT_19 = account("3806", "Umsatzsteuer 19 %")
SKR04_OUTPUT_7 = account("3801", "Umsatzsteuer 7 %")
SKR04_INPUT_19 = account("1406", "Abziehbare Vorsteuer 19 %")
SKR04_REVENUE_19 = account("4400", "Erlöse 19 % USt")
SKR04_REVENUE_7 = account("4300", "Erlöse 7 % USt")
SKR04_GOODS_19 = account("5400", "Wareneingang 19 % Vorsteuer")
SKR04_GRANTED_19 = account("4736", "Gew. Skonti 19 % USt")
SKR04_GRANTED_7 = account("4731", "Gew. Skonti 7 % USt")
SKR04_RECEIVED_19 = account("5736", "Erh. Skonti 19 % Vorsteuer")
SKR04 = Settings(
	discount_accounts=(
		DiscountAccount(GRANTED, tax_account=SKR04_OUTPUT_19, discount_account=SKR04_GRANTED_19),
		DiscountAccount(GRANTED, tax_account=SKR04_OUTPUT_7, discount_account=SKR04_GRANTED_7),
		DiscountAccount(RECEIVED, tax_account=SKR04_INPUT_19, discount_account=SKR04_RECEIVED_19),
	)
)


def term(discount: float, outstanding: float, until: date | None = UNTIL, **values) -> PaymentTerm:
	return PaymentTerm(outstanding=outstanding, discount=discount, discount_date=until, **values)


def line(account_name: str, net: float, *taxes: tuple[int, float, float]) -> InvoiceItem:
	"""An invoice line; each tax is (position of the tax row, rate, amount)."""
	return InvoiceItem(
		account=account_name,
		account_number=account_name.split(" ", 1)[0],
		net=net,
		taxes=tuple(ItemTax(tax=row, rate=rate, amount=amount) for row, rate, amount in taxes),
	)


def invoice(
	*,
	grand_total: float,
	items: tuple[InvoiceItem, ...],
	taxes: tuple[InvoiceTax, ...] = (),
	terms: tuple[PaymentTerm, ...] | None = None,
	discount: float = 2,
	discount_type: str = PERCENTAGE,
	purchase: bool = False,
	outstanding: float | None = None,
	until: date | None = UNTIL,
	invoice_values: dict | None = None,
	**details,
) -> OpenInvoice:
	"""A Sales Invoice, or a Purchase Invoice, with one payment term of ``discount`` until ``until``;
	``invoice_values`` change the invoice itself, such as its name or currency."""
	outstanding = grand_total if outstanding is None else outstanding
	if terms is None:
		terms = (term(discount, outstanding, until, discount_type=discount_type),)
	built = InvoiceDetails(
		grand_total=grand_total,
		company_currency="EUR",
		terms=terms,
		taxes=taxes,
		items=items,
		**details,
	)
	make = data.purchase_invoice if purchase else data.sales_invoice
	return make(outstanding=outstanding, details=built, **(invoice_values or {}))


def sale_19(net: float = 1000.0, tax: float = 190.0, **values) -> OpenInvoice:
	"""Worked example 1: a Sales Invoice of 1,190.00 at 19 %."""
	return invoice(
		grand_total=net + tax,
		taxes=(InvoiceTax(OUTPUT_19, 19),),
		items=(line(REVENUE_19, net, (0, 19, tax)),),
		**values,
	)


def purchase_19(**values) -> OpenInvoice:
	"""Worked example 2: a Purchase Invoice of 1,190.00 at 19 %, 3 %."""
	return invoice(
		grand_total=1190.0,
		taxes=(InvoiceTax(INPUT_19, 19),),
		items=(line(GOODS_19, 1000.0, (0, 19, 190.0)),),
		discount=3,
		purchase=True,
		**values,
	)


def sale_19_and_7(**values) -> OpenInvoice:
	"""Worked example 3: a Sales Invoice with 19 % and 7 %."""
	return invoice(
		grand_total=916.0,
		taxes=(InvoiceTax(OUTPUT_19, 19), InvoiceTax(OUTPUT_7, 7)),
		items=(
			line(REVENUE_19, 500.0, (0, 19, 95.0), (1, 0, 0)),
			line(REVENUE_7, 300.0, (0, 0, 0), (1, 7, 21.0)),
		),
		**values,
	)


def reverse_charge(item_account: str = CONSTRUCTION, **values) -> OpenInvoice:
	"""Worked example 4: a Purchase Invoice for construction work whose tax the company owes as recipient."""
	return invoice(
		grand_total=1000.0,
		taxes=(InvoiceTax(INPUT_13B, 19), InvoiceTax(OUTPUT_13B, 19, deduct=True)),
		items=(line(item_account, 1000.0, (0, 19, 190.0), (1, 19, 190.0)),),
		purchase=True,
		**values,
	)


def rounding(**values) -> OpenInvoice:
	"""Worked example 6: 10.23 at 19 % and 10.24 at 7 %, where spreading the discount leaves a cent."""
	return invoice(
		grand_total=20.47,
		taxes=(InvoiceTax(OUTPUT_19, 19), InvoiceTax(OUTPUT_7, 7)),
		items=(
			line(REVENUE_19, 8.60, (0, 19, 1.63)),
			line(REVENUE_7, 9.57, (1, 7, 0.67)),
		),
		**values,
	)


def deposit(amount: float, **values):
	"""A deposit on the last day of the discount period, unless the test gives another date."""
	return data.row(deposit=amount, unallocated=amount, **({"date": UNTIL} | values))


def withdrawal(amount: float, **values):
	return data.row(
		deposit=0,
		withdrawal=amount,
		unallocated=amount,
		date=UNTIL,
		counterparty_iban=data.SUPPLIER_IBAN,
		**values,
	)
