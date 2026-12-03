"""The capture of a document at a bank transaction, without Frappe (docs/reconciliation.md, "Capturing a document
at the bank transaction"): what the form is pre-filled with and where each value comes from, what a form must
hold before it is booked, the tax rows of an invoice with several tax templates, what the invoices total against
the bank transaction, and the digest of what was shown.

A value of the form is `{"value", "origin"}`. The origin says where the value came from (capture_names) and is
empty for a value nobody gave; the person's own edits are marked "typed" by the page. Amounts are exact decimals
(money.py), never rounded here."""

import dataclasses
import hashlib
import json
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from bankbote.reconciliation import capture_names as names
from bankbote.reconciliation import money, party_names
from bankbote.reconciliation.capture_names import sentence
from bankbote.reconciliation.facts import IN, ON_NET_TOTAL, OUT

MAX_LINES = 200
MAX_DESCRIBED = 3
MAX_DESCRIPTION = 140
CREDIT_NOTE_CODES = frozenset({"381", "261"})
ADD = "Add"
CENT = Decimal("0.01")

INVOICE = "invoice"
ATTACH_INVOICE = "attach_invoice"
VOUCHER = "voucher"


@dataclass(frozen=True)
class Line:
	description: str
	account: str
	amount: Decimal
	tax_template: str
	item_tax_template: str = ""


@dataclass(frozen=True)
class Invoice:
	"""A purchase invoice as the form asks for it. ``amount`` of a line is net, or gross when ``tax_included``;
	``expected_gross`` is what the document itself says the invoice totals, when it says, and ``expected_taxes``
	the tax amounts of its VAT breakdown, each rate once. ``bill_date`` is the supplier's date, ``posting_date`` the
	one the person chose for the books, None where they left it to the date of the document. ``item_tax_template`` of a line is the Item Tax Template
	that carries the rate where the tax template of the line has rows without a rate."""

	supplier: str
	bill_no: str
	bill_date: date
	due_date: date | None
	tax_included: bool
	cost_center: str
	lines: tuple[Line, ...]
	expected_gross: Decimal | None
	files: tuple[str, ...]
	expected_taxes: tuple[Decimal, ...] = ()
	posting_date: date | None = None

	@property
	def posted_on(self) -> date:
		"""The posting date the person chose, else the date of the document."""
		return self.posting_date or self.bill_date


@dataclass(frozen=True)
class TaxPlan:
	"""The tax rows of an invoice: the templates it uses and the rows. ``actual`` says that the rows are given as
	fixed amounts (``tax_amount`` on each row, to the cent) because the lines do not all take the rows of one
	template as they are."""

	templates: tuple[str, ...]
	rows: tuple[dict, ...]
	actual: bool = False
	problem: dict | None = None


def value(text: object, origin: str) -> dict:
	"""A value of the form; a value nobody gave has no origin."""
	text = "" if text is None else text
	return {"value": text, "origin": origin if text != "" else ""}


def _decimal(text: object) -> Decimal | None:
	try:
		return money.to_decimal(text) if text not in ("", None) else None
	except money.AmountError:
		return None


# ---------------------------------------------------------------------------------------------------------------
# Pre-filling the form


def _describe(data: Mapping, rate: Decimal | None) -> str:
	"""The items of the lines taxed at this rate, the first few; the number of the invoice for a line that
	names none."""
	items = [
		str(line.get("item") or line.get("description") or "").strip()
		for line in data.get("lines") or []
		if rate is None or _decimal(line.get("vat_rate")) == rate
	]
	items = [item for item in items if item]
	text = "; ".join(items[:MAX_DESCRIBED]) + (" …" if len(items) > MAX_DESCRIBED else "")
	return (text or str(data.get("number") or ""))[:MAX_DESCRIPTION]


def _einvoice_groups(data: Mapping) -> list[tuple[Decimal | None, Decimal]]:
	"""(rate, net amount) per row of the VAT breakdown; one group without a rate when the breakdown is missing."""
	groups = [
		(_decimal(row.get("rate")), net)
		for row in data.get("vat") or []
		if (net := _decimal(row.get("taxable_amount"))) is not None
	]
	if groups:
		return groups
	totals = data.get("totals") or {}
	net = _decimal(totals.get("net"))
	net = net if net is not None else _decimal(totals.get("lines_net"))
	return [(None, net)] if net is not None else []


def _expected_taxes(data: Mapping) -> list[Decimal]:
	"""The tax amounts of the VAT breakdown of the document, without the rows that carry no tax."""
	taxes = [_decimal(row.get("tax_amount")) for row in data.get("vat") or []]
	return [tax for tax in taxes if tax]


def _expected_gross(data: Mapping) -> Decimal | None:
	gross = _decimal((data.get("totals") or {}).get("gross"))
	if gross is not None:
		return gross
	rows = [
		(_decimal(row.get("taxable_amount")), _decimal(row.get("tax_amount")))
		for row in data.get("vat") or []
	]
	if rows and all(net is not None and tax is not None for net, tax in rows):
		return sum((net + tax for net, tax in rows), money.ZERO)
	return None


def _item_mode_names(templates: Sequence[Mapping]) -> list[str]:
	return [template["name"] for template in templates if template.get("item_mode")]


def pick_template(
	rate: Decimal | None,
	last_invoice: Mapping | None,
	templates: Sequence[Mapping],
) -> tuple[str, str]:
	"""The tax template for a line and where the choice came from: the one of the supplier's last invoice when
	it fits the line's rate (a template whose rows carry no rate, because Item Tax Templates do, fits any rate),
	else the only template of the company with this rate, else the only template that takes its rates from Item
	Tax Templates, else none."""
	own = {template["name"]: template.get("rate") for template in templates if not template.get("item_mode")}
	item_mode = _item_mode_names(templates)
	last = (last_invoice or {}).get("taxes_and_charges") or ""
	if last in item_mode or (last in own and (rate is None or own[last] == rate)):
		return last, names.FROM_LAST_INVOICE
	if rate is not None:
		matching = [name for name, template_rate in own.items() if template_rate == rate]
		if len(matching) == 1:
			return matching[0], names.FROM_E_INVOICE
		if not matching and len(item_mode) == 1:
			return item_mode[0], names.FROM_E_INVOICE
	return "", ""


def _deducting_names(templates: Sequence[Mapping]) -> set[str]:
	return {template["name"] for template in templates if template.get("deducts")}


def pick_item_template(
	rate: Decimal | None, last_invoice: Mapping | None, item_templates: Sequence[Mapping]
) -> tuple[str, str]:
	"""The Item Tax Template for a line of a tax template that takes its rates from them: the only one with the
	line's rate, else (for a line without a rate) the one the supplier's last invoice used, else none. Never a
	guess: a line without a template is not booked."""
	if rate is not None:
		matching = [item["name"] for item in item_templates if item.get("rate") == rate]
		return (matching[0], names.FROM_E_INVOICE) if len(matching) == 1 else ("", "")
	last = (last_invoice or {}).get("item_tax_template") or ""
	if last in {item["name"] for item in item_templates}:
		return last, names.FROM_LAST_INVOICE
	return "", ""


def pick_pair_item_template(
	template: str, account: str, last_invoice: Mapping | None, item_templates: Sequence[Mapping]
) -> tuple[str, str]:
	"""The Item Tax Template for a line of a tax template that adds the input tax and deducts the tax owed (a
	reverse charge or an intra-community acquisition): its rate is the German rate of the supply, which the
	document does not print, so it is what the supplier's last invoice posted on the line's account under the same
	template, never a rate of 0 and never the rate the document prints; else none, for the person to choose."""
	last = last_invoice or {}
	if not template or last.get("taxes_and_charges") != template:
		return "", ""
	posted = last.get("item_tax_templates")
	if posted is None:
		posted = {last.get("expense_account") or "": last.get("item_tax_template") or ""}
	chosen = posted.get(account) or ""
	rates = {item["name"]: item.get("rate") for item in item_templates}
	if chosen in rates and rates[chosen] != 0:
		return chosen, names.FROM_LAST_INVOICE
	return "", ""


def _line(
	description: dict,
	account: dict,
	amount: dict,
	template: dict,
	rate: Decimal | None,
	item_template: dict | None = None,
) -> dict:
	return {
		"description": description,
		"account": account,
		"amount": amount,
		"tax_template": template,
		"item_tax_template": item_template or value("", ""),
		"rate": "" if rate is None else f"{rate:f}",
	}


def _stop(data: Mapping | None, company_currency: str) -> dict | None:
	if not data:
		return None
	currency = str(data.get("currency") or "")
	if currency and currency != company_currency:
		return sentence(names.FOREIGN_CURRENCY, currency=currency, company_currency=company_currency)
	gross = _decimal((data.get("totals") or {}).get("gross"))
	if data.get("type_code") in CREDIT_NOTE_CODES or (gross is not None and gross < 0):
		return sentence(names.CREDIT_NOTE)
	return None


def posting_reason(
	day: date, bank_date: date, bank_year: tuple[date, date] | None, closed: bool
) -> dict | None:
	"""Why a date is not taken as the posting date of the invoice without a choice: it lies in a closed period of the
	books, after the payment of the bank transaction (the payment would come before the invoice), or in another fiscal
	year than the payment (``bank_year``, its first and last day); None when nothing speaks against it."""
	if closed:
		return sentence(names.POSTING_PERIOD_CLOSED, date=day.isoformat())
	if day > bank_date:
		return sentence(names.POSTING_AFTER_PAYMENT, date=day.isoformat(), bank_date=bank_date.isoformat())
	if bank_year is not None and not bank_year[0] <= day <= bank_year[1]:
		return sentence(
			names.POSTING_OTHER_FISCAL_YEAR, date=day.isoformat(), bank_date=bank_date.isoformat()
		)
	return None


def _posting_date(bill_date: dict, posting: Callable[[date], dict | None] | None, notes: list) -> dict:
	"""The posting date proposed for the bill date of a document: the same date where nothing speaks against it,
	else none, with the reason among the notes of the form."""
	day = _date(bill_date["value"])
	if day is None:
		return value("", "")
	reason = posting(day) if posting else None
	if reason:
		notes.append(reason)
		return value("", "")
	return dict(bill_date)


def choose_supplier(suppliers: Mapping) -> tuple[dict, list[dict]]:
	"""The supplier the form is pre-filled with, chosen by evidence, and the sentences where the sources disagree.

	``suppliers`` holds what the reading found, each a Supplier or empty: ``e_invoice`` the seller of the
	e-invoice, ``iban_owners`` the enabled suppliers whose bank account carries the row's IBAN, ``party`` the
	supplier ERPNext's own matching wrote on the row, ``named`` the one supplier named like the counterparty, and
	``titles`` the name of each supplier, which the sentences put before its id. The order: the seller of the e-invoice; else the one
	owner of the IBAN; else the party, which ERPNext may have guessed from a name or the purpose text, only where no
	owner of the IBAN speaks against it, and then said to be its suggestion; else, without a party, the supplier
	named like the counterparty. Never a guess among several."""
	from_document = suppliers.get("e_invoice") or ""
	owners = sorted(set(suppliers.get("iban_owners") or ()))
	party = suppliers.get("party") or ""
	titles = suppliers.get("titles") or {}

	def called(supplier: str) -> str:
		return party_names.label(supplier, titles.get(supplier, ""))

	owner = owners[0] if len(owners) == 1 else ""
	notes = []
	if from_document:
		supplier = value(from_document, names.FROM_E_INVOICE)
	elif owner:
		supplier = value(owner, names.FROM_BANK_ACCOUNT)
	elif party and not owners:
		supplier = value(party, names.FROM_PARTY)
		notes.append(sentence(names.PARTY_SUGGESTED, party=called(party)))
	elif not party and not owners:
		supplier = value(suppliers.get("named") or "", names.FROM_ROW)
	else:
		supplier = value("", "")
	chosen = supplier["value"]
	if owner and owner != chosen:
		notes.append(sentence(names.IBAN_OWNER_DIFFERS, owner=called(owner), supplier=called(chosen)))
	if len(owners) > 1:
		notes.append(sentence(names.IBAN_OWNERS_SEVERAL, owners=", ".join(called(name) for name in owners)))
	if party and party != chosen:
		if chosen:
			notes.append(sentence(names.PARTY_OVERRULED, party=called(party), supplier=called(chosen)))
		else:
			notes.append(sentence(names.PARTY_CONTRADICTED, party=called(party)))
	return supplier, notes


def prefill(
	*,
	row: Mapping,
	document: Mapping,
	company_currency: str,
	suppliers: Mapping,
	last_invoice: Mapping | None,
	templates: Sequence[Mapping],
	item_templates: Sequence[Mapping] = (),
	posting: Callable[[date], dict | None] | None = None,
) -> dict:
	"""The form of one document, filled only with what is known without a model: the bank transaction (its
	open amount as the one line), the supplier the evidence names (choose_supplier), the e-invoice of the document when it has
	one (number, dates, supplier, a line per rate of the VAT breakdown) and the last invoice of the supplier
	(account, cost center, tax template). Every value says where it came from; what is not known stays empty.

	``row`` holds ``amount`` (the open amount, a Decimal); ``suppliers`` what the reading found of the supplier, as
	choose_supplier takes it, whose choice ``last_invoice`` must follow; ``document`` holds ``id``, ``title``, ``files``,
	``data`` (the data of the e-invoice or None) and ``notes``. ``templates`` are the tax templates of the company
	(``name``, ``rate``, ``item_mode`` where the rows carry no rate and Item Tax Templates do, and ``deducts`` where
	a row deducts), ``item_templates`` the Item Tax Templates of the company (``name``, ``rate``). ``last_invoice``
	may name the Item Tax Template of each expense account its lines posted (``item_tax_templates``). ``posting``
	says why a date needs a choice as the posting date (posting_reason for the bank transaction); the bill date of
	the document is proposed as the posting date where it gives no reason. ``supplier_label`` names the supplier
	chosen by its name from ``titles`` with its id behind it, for the line under the supplier field."""
	data = document.get("data")
	last_invoice = last_invoice or {}
	supplier, supplier_notes = choose_supplier(suppliers)
	notes = [*(document.get("notes") or []), *supplier_notes]
	account = value(last_invoice.get("expense_account") or "", names.FROM_LAST_INVOICE)
	item_mode = _item_mode_names(templates)
	deducting = _deducting_names(templates)
	missing_rate = ""
	if data:
		payment = data.get("payment") or {}
		lines = []
		for rate, net in _einvoice_groups(data):
			template, origin = pick_template(rate, last_invoice, templates)
			item_template = value("", "")
			if template in deducting and template in item_mode:
				item_template = value(
					*pick_pair_item_template(template, account["value"], last_invoice, item_templates)
				)
			elif template in item_mode:
				item_template = value(*pick_item_template(rate, last_invoice, item_templates))
				if not item_template["value"] and rate is not None:
					missing_rate = missing_rate or f"{rate:f}"
			lines.append(
				_line(
					value(_describe(data, rate), names.FROM_E_INVOICE),
					account,
					value(money.text(net), names.FROM_E_INVOICE),
					value(template, origin),
					rate,
					item_template,
				)
			)
		bill_no = value(data.get("number") or "", names.FROM_E_INVOICE)
		bill_date = value(data.get("issue_date") or "", names.FROM_E_INVOICE)
		due_date = value(payment.get("due_date") or "", names.FROM_E_INVOICE)
		expected = _expected_gross(data)
		tax_included = False
	else:
		template, origin = pick_template(None, last_invoice, templates)
		item_template = value("", "")
		if template in deducting and template in item_mode:
			item_template = value(
				*pick_pair_item_template(template, account["value"], last_invoice, item_templates)
			)
		elif template in item_mode:
			item_template = value(*pick_item_template(None, last_invoice, item_templates))
		lines = [
			_line(
				value("", ""),
				account,
				value(money.text(row["amount"]), names.FROM_ROW),
				value(template, origin),
				None,
				item_template,
			)
		]
		bill_no = bill_date = due_date = value("", "")
		expected = None
		tax_included = True
	return {
		"id": document["id"],
		"title": document.get("title") or document["id"],
		"files": list(document.get("files") or []),
		"fields": {
			"supplier": supplier,
			"bill_no": bill_no,
			"bill_date": bill_date,
			"posting_date": _posting_date(bill_date, posting, notes),
			"due_date": due_date,
			"cost_center": value(last_invoice.get("cost_center") or "", names.FROM_LAST_INVOICE),
		},
		"supplier_label": party_names.label(
			supplier["value"], (suppliers.get("titles") or {}).get(supplier["value"], "")
		),
		"tax_included": tax_included,
		"lines": lines,
		"expected_gross": None if expected is None else money.text(expected),
		"expected_taxes": [money.text(tax) for tax in _expected_taxes(data)] if data else [],
		"item_mode": item_mode,
		"item_templates": [
			{"name": item["name"], "rate": money.text(item["rate"])} for item in item_templates
		],
		"notes": notes,
		"stop": _stop(data, company_currency)
		or (sentence(names.ITEM_TEMPLATE_FOR_RATE_MISSING, rate=missing_rate) if missing_rate else None),
	}


# ---------------------------------------------------------------------------------------------------------------
# What a form must hold


def _date(text: object) -> date | None:
	try:
		return date.fromisoformat(text) if isinstance(text, str) else None
	except ValueError:
		return None


def _text(source: Mapping, key: str) -> str:
	found = source.get(key)
	return found.strip() if isinstance(found, str) else ""


def _list(found: object) -> list:
	return found if isinstance(found, list) else []


def parse(values: Mapping) -> tuple[Invoice | None, list[dict]]:
	"""The invoice a form asks for, or None and the sentences that say what is missing or wrong, in the order
	of the form."""
	problems: list[dict] = []
	supplier, bill_no = _text(values, "supplier"), _text(values, "bill_no")
	if not supplier:
		problems.append(sentence(names.SUPPLIER_MISSING))
	if not bill_no:
		problems.append(sentence(names.BILL_NO_MISSING))
	bill_date = _date(values.get("bill_date"))
	if not _text(values, "bill_date"):
		problems.append(sentence(names.BILL_DATE_MISSING))
	elif bill_date is None:
		problems.append(sentence(names.BILL_DATE_INVALID))
	posting_date = _date(values.get("posting_date"))
	if _text(values, "posting_date") and posting_date is None:
		problems.append(sentence(names.POSTING_DATE_INVALID))
	due_date = _date(values.get("due_date"))
	if _text(values, "due_date") and due_date is None:
		problems.append(sentence(names.DUE_DATE_INVALID))
	raw = values.get("lines")
	raw = raw if isinstance(raw, list) else []
	if not raw:
		problems.append(sentence(names.LINES_MISSING))
	elif len(raw) > MAX_LINES:
		problems.append(sentence(names.TOO_MANY_LINES, limit=str(MAX_LINES)))
	lines = []
	for position, item in enumerate(raw[:MAX_LINES], start=1):
		item = item if isinstance(item, Mapping) else {}
		line_account = _text(item, "account")
		if not line_account:
			problems.append(sentence(names.LINE_ACCOUNT_MISSING, position=str(position)))
		amount = _decimal(_text(item, "amount"))
		if amount is None:
			problems.append(sentence(names.LINE_AMOUNT_INVALID, position=str(position)))
		elif amount <= 0:
			problems.append(sentence(names.LINE_AMOUNT_NOT_POSITIVE, position=str(position)))
		lines.append(
			Line(
				_text(item, "description")[:MAX_DESCRIPTION],
				line_account,
				amount or money.ZERO,
				_text(item, "tax_template"),
				_text(item, "item_tax_template"),
			)
		)
	if problems:
		return None, problems
	files = values.get("files")
	return (
		Invoice(
			supplier=supplier,
			bill_no=bill_no,
			bill_date=bill_date,
			due_date=due_date,
			tax_included=bool(values.get("tax_included")),
			cost_center=_text(values, "cost_center"),
			lines=tuple(lines),
			expected_gross=_decimal(_text(values, "expected_gross")),
			files=tuple(str(name) for name in files) if isinstance(files, list) else (),
			expected_taxes=tuple(
				tax
				for tax in (_decimal(_text({"x": item}, "x")) for item in _list(values.get("expected_taxes")))
				if tax
			),
			posting_date=posting_date,
		),
		[],
	)


# ---------------------------------------------------------------------------------------------------------------
# Tax rows


def template_rate(rows: Sequence[Mapping]) -> Decimal | None:
	"""The rate a tax template takes from the net total, the sum of its rows; None when a row is of another kind
	or the template has none."""
	if not rows or any(row.get("charge_type") != ON_NET_TOTAL or _adds(row) is False for row in rows):
		return None
	rates = [_decimal(row.get("rate")) for row in rows]
	return None if None in rates else sum(rates, money.ZERO)


def carries_no_rate(rows: Sequence[Mapping]) -> bool:
	"""Whether the rows of a tax template are all calculated on the net total with the rate 0, adding or deducting:
	the template names tax accounts and leaves the rates to the Item Tax Templates of the lines (a reverse charge
	adds the input tax and deducts the tax owed, so it has both kinds of row)."""
	return bool(rows) and all(
		row.get("charge_type") == ON_NET_TOTAL and _decimal(row.get("rate")) == 0 for row in rows
	)


def has_deduction(rows: Sequence[Mapping]) -> bool:
	return any(not _adds(row) for row in rows)


def _adds(row: Mapping) -> bool:
	return (row.get("add_deduct_tax") or ADD) == ADD


def tax_plan(
	lines: Sequence[Line],
	template_rows: Mapping[str, Sequence[Mapping]],
	tax_included: bool = False,
	item_mode: Collection[str] = (),
) -> TaxPlan:
	"""The tax rows of an invoice. With one template for every line the invoice takes the template's rows as
	they are. With several templates, or lines that have none, ERPNext cannot give a line its own rates through
	one template, so the rows become fixed amounts: for each tax account the tax of the lines that use a
	template that names it, rounded to the cent once per account. That works only for net amounts, and only where
	every row is calculated on the net total."""
	used = tuple(dict.fromkeys(line.tax_template for line in lines if line.tax_template))
	if not used:
		return TaxPlan((), ())
	if len(used) == 1 and all(line.tax_template for line in lines):
		return TaxPlan(used, tuple(dict(row) for row in template_rows[used[0]]))
	if any(name in item_mode for name in used):
		return TaxPlan(used, (), problem=sentence(names.ITEM_MODE_ONE_TEMPLATE))
	if tax_included:
		return TaxPlan(used, (), problem=sentence(names.TAX_INCLUDED_ONE_TEMPLATE))
	if any(
		row.get("charge_type") != ON_NET_TOTAL or not _adds(row)
		for name in used
		for row in template_rows[name]
	):
		return TaxPlan(used, (), problem=sentence(names.TEMPLATES_NOT_COMBINABLE))
	amounts: dict[str, list] = {}
	for line in lines:
		for row in template_rows[line.tax_template] if line.tax_template else ():
			entry = amounts.setdefault(row["account_head"], [dict(row), money.ZERO])
			entry[1] += line.amount * (_decimal(row.get("rate")) or money.ZERO) / 100
	rows = tuple(
		{**row, "tax_amount": total.quantize(CENT, rounding=ROUND_HALF_UP)} for row, total in amounts.values()
	)
	return TaxPlan(used, rows, actual=True)


# ---------------------------------------------------------------------------------------------------------------
# Against the bank transaction


def missing_rates(lines: Sequence[Line], item_mode: Collection[str], offered: Collection[str]) -> list[dict]:
	"""What a line of a tax template that takes its rates from Item Tax Templates lacks: the Item Tax Template
	that carries the rate, which is never assumed to be none; and one the company does not offer."""
	found = []
	for position, line in enumerate(lines, start=1):
		if line.tax_template not in item_mode:
			continue
		if not line.item_tax_template:
			found.append(sentence(names.ITEM_TAX_TEMPLATE_MISSING, position=str(position)))
		elif line.item_tax_template not in offered:
			found.append(
				sentence(
					names.ITEM_TAX_TEMPLATE_NOT_OFFERED,
					template=line.item_tax_template,
					position=str(position),
				)
			)
	return found


def tax_problems(
	invoice: Invoice,
	tax_amounts: Sequence[object],
	gross: object,
	item_rates: Mapping[str, Decimal],
	item_mode: Collection[str],
	deducting: Collection[str] = (),
) -> list[dict]:
	"""What the tax ERPNext computed says against the form, for one invoice. ``tax_amounts`` are the amounts of its
	tax rows, negative where a row deducts; ``item_rates`` the rates of the Item Tax Templates by name; ``deducting``
	the tax templates that add the input tax and deduct the tax owed.

	Under such a template the tax is owed and deducted at the German rate of the supply: a line with an Item Tax
	Template of rate 0, or a pair that computes nothing, books an acquisition or a reverse charge without its tax, so
	both stop the invoice. Otherwise a tax of nothing where tax rows exist and nobody chose a zero rate (an Item Tax
	Template of rate 0, or a template without tax rows) stops it. Where the invoice totals what the document says, its
	tax must be the document's own breakdown: per rate, or under a template that adds and deducts, the tax of the pair
	together, which the document prints as none."""
	amounts = [money.to_decimal(amount) for amount in tax_amounts]
	paired = [
		(position, line)
		for position, line in enumerate(invoice.lines, start=1)
		if line.tax_template in deducting
	]
	zero = [
		sentence(names.REVERSE_CHARGE_ZERO_RATE, position=str(position), template=line.tax_template)
		for position, line in paired
		if line.tax_template in item_mode and item_rates.get(line.item_tax_template) == 0
	]
	if zero:
		return zero
	if paired and not any(amounts):
		return [sentence(names.REVERSE_CHARGE_WITHOUT_TAX, template=paired[0][1].tax_template)]
	chosen = [line.item_tax_template for line in invoice.lines if line.tax_template in item_mode]
	explicit_zero = bool(chosen) and all(item_rates.get(name) == 0 for name in chosen)
	if amounts and not any(amounts) and not explicit_zero:
		return [sentence(names.TAX_IS_ZERO)]
	if invoice.expected_gross is None or money.to_decimal(gross) != invoice.expected_gross:
		return []
	if paired:
		computed, expected = [sum(amounts, money.ZERO)], [sum(invoice.expected_taxes, money.ZERO)]
	elif invoice.expected_taxes:
		computed = sorted(amount for amount in amounts if amount)
		expected = sorted(invoice.expected_taxes)
	else:
		return []
	if computed == expected:
		return []
	return [
		sentence(
			names.TAX_BREAKDOWN_DIFFERS,
			computed=", ".join(money.text(amount) for amount in computed) or money.text(0),
			expected=", ".join(money.text(amount) for amount in expected),
		)
	]


def difference(total: object, open_amount: object) -> dict | None:
	"""How far the invoices total from the open amount of the bank transaction: None when they agree, otherwise
	the signed difference (invoices minus bank transaction) and the sentence that says what happens."""
	gap = money.to_decimal(total) - money.to_decimal(open_amount)
	if gap == 0:
		return None
	text = money.text(abs(gap))
	code = names.TOTAL_ABOVE_ROW if gap > 0 else names.TOTAL_BELOW_ROW
	return {"signed": money.text(gap), "sentence": sentence(code, amount=text)}


def accepts(gap: Mapping | None, accepted: object) -> bool:
	"""Whether the person accepted exactly this difference: none to accept, or the signed amount they were shown."""
	if gap is None:
		return True
	try:
		return money.to_decimal(accepted) == money.to_decimal(gap["signed"])
	except money.AmountError:
		return False


def mode(direction: str, unallocated: object) -> str:
	"""What a document dropped on a row is for: an invoice of the supplier for money out that is still open, an
	existing sales invoice for money in that is still open, otherwise the voucher that books the row."""
	if money.to_decimal(unallocated) <= 0:
		return VOUCHER
	return INVOICE if direction == OUT else ATTACH_INVOICE if direction == IN else VOUCHER


def pending(count: int) -> dict | None:
	"""The sentence that says how many documents wait on a row, None when none does."""
	if count <= 0:
		return None
	if count == 1:
		return sentence(names.DOCUMENTS_TO_CAPTURE_ONE)
	return sentence(names.DOCUMENTS_TO_CAPTURE, count=str(count))


# ---------------------------------------------------------------------------------------------------------------
# What was shown


def _canonical(shown: object, tokens: Mapping[str, str]) -> object:
	if isinstance(shown, str):
		return tokens.get(shown, shown)
	if isinstance(shown, Mapping):
		return {key: _canonical(item, tokens) for key, item in shown.items()}
	if isinstance(shown, Sequence):
		return [_canonical(item, tokens) for item in shown]
	return shown


def digest(invoices: Sequence[Invoice], payment: Mapping, invoice_names: Sequence[str]) -> str:
	"""The SHA-256 of what a person was shown before they confirm: the invoices as the form asks for them and the
	payment as previewed, with the names of the invoices (which ERPNext gives only when it creates them) replaced
	by their place in the list, so the same document and the same payment have the same digest."""
	tokens = {name: f"#{index}" for index, name in enumerate(invoice_names)}
	shown = {
		"invoices": [dataclasses.asdict(invoice) for invoice in invoices],
		"payment": _canonical({key: item for key, item in payment.items() if key not in _UNSIGNED}, tokens),
	}
	return hashlib.sha256(
		json.dumps(shown, sort_keys=True, separators=(",", ":"), default=str).encode()
	).hexdigest()


_UNSIGNED = ("checks", "preview_digest", "voucher_name")
