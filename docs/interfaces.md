# Interfaces for the sister apps

Bankbote is the one place of the app family where the bank-side settings of a company live, and the Reconciliation Workbench is the one place where a voucher for a bank row is built, checked and read back. A sister app that decides bookings by rules, such as [Automatisierungsbote](https://github.com/encircle360-oss/automatisierungsbote), keeps no copy of either: it reads the settings and books its vouchers through the functions on this page.

The functions are Python calls in the same process, in the module `bankbote.interface`; they are no methods of the desk and no REST endpoints. A sister app checks that `"bankbote"` is among `frappe.get_installed_apps()` and looks a function up when it needs it, `frappe.get_attr("bankbote.interface.bank_settings")`; it never imports Bankbote when its own modules are imported. Bankbote imports nothing of a sister app.

The other direction, an app that shows its rule proposals on the workbench, is the hook `bankbote_reconciliation_providers` ([Rule proposals](reconciliation.md#rule-proposals)).

## describe()

No arguments, never refuses.

| Key | Type | Meaning |
|---|---|---|
| `app` | str | always `"bankbote"` |
| `version` | str | the version of the installed app |
| `interface` | int | the version of this interface: `1` |
| `functions` | list of str | the functions offered, sorted: `bank_settings`, `book_voucher`, `check_voucher`, `describe` |

Within interface 1 a result may gain keys and a refusal may come with a code this page does not name yet; a caller ignores keys it does not know and shows the `message` of a code it does not know. Anything else needs interface 2.

## bank_settings(company)

The [Reconciliation Settings](reconciliation.md#settings) of a company, or `None` when the company has none. They are read without the person's permissions, like a DocType read by name: the caller decides who sees what it does with them. Each value is the one the form shows; a text that is not set is `""`.

| Key | Type | Meaning |
|---|---|---|
| `company` | str | the company |
| `enabled` | bool | Use in the workbench |
| `transit_account` | str | the account through which a transfer between two own accounts is booked, each leg on its own bank date |
| `fee_account` | str | the expense account for bank fees and fees of payment services, booked without tax |
| `transfer_window_days` | int | how many days apart the two legs of a transfer may be, 1 to 31 |
| `sales_invoice_pattern` | str | a pattern of the family's safe subset (`reconciliation/safe_pattern.py`, written like a regular expression) the number of a sales invoice matches |
| `purchase_invoice_pattern` | str | the same for the supplier's number of a purchase invoice |
| `discount_accounts` | list of dict | the rows of the table of discount accounts, in their order, each with `side`, `match_by`, `tax_account`, `item_account`, `discount_account` (str each) and `use_item_account` (bool) |

The rules each value obeys are those the form checks on saving ([Settings](reconciliation.md#settings)); a pattern is always in the family's safe subset (`reconciliation/safe_pattern.py`), so Automatisierungsbote's rules read it as the workbench does. How Bankbote itself reads a pattern, and what a sister app does with it, may differ: Bankbote looks for a number that matches the pattern completely, standing on its own in the text.

## book_voucher(spec)

Books the voucher a spec describes for one bank row and reconciles it with the row, as the session user, with the same builder, the same checks and the same read-back as a booking in the workbench: a fee, a transfer leg or a payment of invoices described here becomes the same voucher, apart from its remark, as the one a person books on the page for the same row. Nothing is recorded with a provider of rule proposals; the caller records its own decision.

**The spec** is a dict. Amounts are `Decimal`, `int` or a decimal text; a float is refused.

| Key | Journal Entry | Payment Entry | Meaning |
|---|---|---|---|
| `doctype` | `"Journal Entry"` | `"Payment Entry"` | the kind of voucher |
| `bank_transaction` | yes | yes | the name of the Bank Transaction |
| `remark` | yes | yes | the remark of the voucher, 1 to 1,000 characters; the user remark of a Journal Entry, the remarks of a Payment Entry |
| `lines` | yes | | at least two lines, each with `account`, `debit`, `credit` and, for a line with a party, `party_type` and `party`; a line may carry `settles` (bool): it settles a tax or liability account, such as a payment to the tax office or a refund from it |
| `payment_type` | | yes | `"Receive"` for a deposit, `"Pay"` for a withdrawal |
| `party_type`, `party` | | yes | a `"Customer"` or a `"Supplier"` |
| `amount` | | yes | the unallocated amount of the row |
| `references` | | yes | the invoices it pays, each with `doctype` (Sales Invoice for a customer, Purchase Invoice for a supplier), `name` and `amount`; may be empty |
| `unallocated` | | no | the amount it leaves unallocated with the party, which must be `amount` less the references |

**What is checked**, in this order; the first that fails is the refusal and nothing is booked:

1. The row exists, is submitted and the person may read it (it is locked with `SELECT … FOR UPDATE` for the rest of the request), its company has Reconciliation Settings that are enabled, its bank account has a ledger account, and something of it is still unallocated.
2. The spec has the form above. Exactly one line of a Journal Entry is on the ledger account of the row's bank account, without a party, with the whole unallocated amount on the side of the row (debit for a deposit); every line has either a debit or a credit; the lines balance. A Payment Entry pays the whole unallocated amount; the references name each invoice once and together at most the amount.
3. Each other line of a Journal Entry is a line the workbench books: without a party, a counter account of the company in its currency that takes entries and is no receivable, payable, bank, cash or stock account and no tax account of a tax template; with a party, a receivable or payable account of the company in its currency, and a party the person may read. A line that `settles` a liability, on the side that settles it (the debit of a withdrawal, the credit of a deposit), may also book on a tax account of root type Liability that a tax template uses, and may carry a party on an account of root type Liability that is no payable. Any other party line is on a receivable or payable account, and a tax account of a template of any other root type, such as input tax, stays refused. A voucher that settles a tax account of a template has no other counter lines than lines that really settle a liability (declared, root type Liability, on its settling side) and, on a withdrawal, debits of expenses: never an income and never an expense on the other side (`settlement_with_other_lines`). A withdrawal that debits an expense next to a tax settlement has the shape of a payment to the tax office with a charge for late payment and is trusted to the caller. A refund from the tax office that also refunds a charge paid before, such as a late-payment surcharge, is refused as `settlement_with_other_lines` on a chart whose one VAT account is also the tax account of its tax templates: the refunded charge would be an income, or a credit to an expense, on a deposit. Such a refund is booked by hand as a Journal Entry and then assigned to the bank row on the workbench.
4. Each invoice of a Payment Entry is an open invoice of the company and of the party, with at least its amount outstanding, and all its invoices are booked on one party account, which the Payment Entry books on; a payment without invoices books on the party's default account of the company.
5. For a company taxed on payments received on the bank date ([Cash accounting](reconciliation.md#cash-accounting)), the transfer of the output tax a payment of sales invoices contains is worked out by the function the workbench uses, and refused as there. The spec does not mention the transfer. What would settle or raise what a customer owes without it is refused: a customer's payment without an invoice, a payment to a customer, and a line of a Journal Entry with a customer on a receivable account.
6. The checks of every preview of the workbench: the period is open for the voucher on the bank date, the row is not a possible duplicate, on hold or reserved by a draft, and it is in the company currency.

**What is booked.** A Journal Entry of the type Bank Entry on the bank date with the row's name as its reference number and the lines of the spec, where a line on an income or expense account gets the company's cost center; or a Payment Entry on the bank date with the row as its reference, bank against the party's account, each invoice its amount spread over the terms of its payment schedule in due order as ERPNext's own payment by terms does, with the cost center and the mode of payment of its invoices where they all agree on one. The bank line of a Journal Entry names the row's bank account. The remark is the caller's, as it is: the rule that booked says so in its own words. A payment of sales invoices of a company taxed on payments received also carries the rows that transfer its output tax, as the workbench books them. The voucher is submitted and reconciled with the row by ERPNext's own `reconcile_vouchers`, then read back: its fields, its General Ledger lines, its references, its unallocated amount, its tax rows, the payment schedules and the row must be exactly what the spec and the transfer say, and the bank reconciliation must count the voucher as what it moves and clear it.

**Result.** `{"ok": True, "voucher": {"doctype": <str>, "name": <str>}}`, or a refusal `{"ok": False, "reason": <code>, "message": <sentence>}` in the language of the person. A result that is `ok` has the key `notices`, a list of `{"code", "message"}`, only when the caller should know something about the voucher; so far this is `vat_not_transferred`, for a customer's payment of a company marked as taxed on payments received on a site without ERP-Germany, where nothing transfers the output tax. A refusal has changed nothing: everything is rolled back to Bankbote's own savepoint. The function commits nothing; the caller's request commits or rolls back. A permission that ERPNext or Frappe refuses stays an exception.

| Code | What is wrong |
|---|---|
| `spec_invalid`, `line_invalid`, `amount_invalid`, `bank_line_invalid`, `lines_unbalanced`, `references_invalid` | the spec does not have the form above; the message names the part |
| `not_set_up` | the company has no enabled Reconciliation Settings |
| `row_reconciled` | nothing of the row is unallocated |
| `account_not_found`, `account_not_postable`, `account_not_a_counter_account`, `account_in_another_currency`, `tax_account_of_a_template` | a line names an account the workbench does not book on, as for a bank entry on the page |
| `party_line_account`, `party_not_found`, `settlement_with_other_lines` | a line with a party is on an account it may not carry a party on, its party does not exist, or a settlement of a template tax account comes with an income |
| `invoice_not_open`, `invoice_of_another_party`, `more_than_outstanding`, `several_party_accounts` | an invoice of a Payment Entry cannot take its amount, or the invoices are booked on different party accounts |
| `vat_transfer_…` | the company is taxed on payments received on the bank date, or its taxation is not known, and the payment cannot be booked with the transfer of its output tax ([What cash accounting refuses](reconciliation.md#what-cash-accounting-refuses)) |
| `accounts_frozen`, `books_closed`, `accounting_period_closed`, `row_duplicate`, `row_held`, `row_reserved`, `foreign_currency` | a check of every preview fails, as on the page ([preview](reconciliation.md#get-apimethodbankbotereconciliationapipreview)) |
| `erpnext_refused` | ERPNext refused the voucher; the message ends with its reason |
| `readback_mismatch` | ERPNext booked something other than the spec |

## check_voucher(spec)

The checks of `book_voucher` up to the booking, as the session user, without booking, locking or writing anything: `{"ok": True}`, with the `notices` of `book_voucher` if there are any, when the voucher would be booked as the site stands now, otherwise the refusal `book_voucher` would give, with the same codes. A rule asks it when it decides, so that a decision it calls certain is one Bankbote books.

## What Bankbote reads from ERP-Germany

The legal and tax identity of a company belongs to [ERP-Germany](https://github.com/encircle360-oss/erp-germany) (its page `docs/schnittstellen.md`, section "Identität des Unternehmens"); Bankbote keeps no copy of any of it. It reads two things, by their documented names and only when `"erp_germany"` is among `frappe.get_installed_apps()`; it never imports ERP-Germany:

| What | Where in ERP-Germany | What Bankbote does with it |
|---|---|---|
| How the company is taxed for VAT, by period | `erp_germany.identity.tax_regimes(company, from_date, to_date)`: the rows of the tax regime of the company (`tax_regimes`, DocType Company Tax Regime) that cover a day of the range, called once per request for the range of its bank dates; and `erp_germany.identity_rules.regime_on(rows, day)`, ERP-Germany's own rule for the row of a day, or None for unknown. Both are looked up at call time with `frappe.get_attr` in `reconciliation/tax_regime.py`, the one place that calls them | books no early payment discount for a bank date taxed on payments received, and none for a bank date no row covers ([Taxed on payments received](reconciliation.md#taxed-on-payments-received)); transfers the output tax of payments on a bank date taxed on payments received ([Cash accounting](reconciliation.md#cash-accounting)) |
| The tax a payment contains | `erp_germany.vat_share` (its page `docs/schnittstellen.md`, section "Steueranteil einer Zahlung"): `tax_share(amount, rate)`, `tax_of_payment(amount, rate, *, tax, transferred, settles)` and the exception `BeyondTax`, looked up in the same place in the same way and passed into the rules of the transfer | the amount of every transfer; Bankbote has no formula of its own |

For the tax regime, Bankbote needs the first release of ERP-Germany that contains its two functions: the image 16.64.1-5 or later (the app `erp_germany` 16.64.1.5). An installed ERP-Germany without them (no module `erp_germany.identity`, or no function in it) counts as too old, and an exception raised by `tax_regimes` or `regime_on` as failed: the day is then unknown, no discount is booked, the refusal says which of the two it is, and nothing in Bankbote raises because of it. A payment to a sales invoice whose tax stands on an account of a VAT transfer pair is refused then, never booked without its transfer. The share of tax is newer than the tax regime: an ERP-Germany without `erp_germany.vat_share` still answers for the discount, and only a payment with tax to transfer is refused, as too old. The range function keeps a list of the workbench at a fixed number of queries, whatever the number of bank dates, and Bankbote keeps no rule of its own for which row covers a day: a day without a row is unknown, never "agreed". Without ERP-Germany the box "Taxed on payments received" of the Reconciliation Settings is the source instead, and with ERP-Germany that box is not read: each site has exactly one source. Bankbote holds no other fact of the company's identity: it validates no tax number or VAT id of its own, and the VAT id of a seller on an e-invoice is only compared with the `tax_id` of the suppliers to find the supplier.

## Chart of accounts

The only knowledge of a chart of accounts in Bankbote is what its own settings need: recognising SKR03 and SKR04 (by the chart the company was set up with, or by the tax account 1776 or 3806) and the preset rows of the table of discount accounts ([Setting up the discount accounts](reconciliation.md#setting-up-the-discount-accounts)). Steuerbote recognises the same two charts for its filings; the two do not share code, and a change to the markers belongs in both.

## What is tested

| Statement | Evidence |
|---|---|
| The form of a spec and every refusal of its form | `test_reconciliation_voucher_spec.py` without a bench |
| The settings of a company and of none | `test_interface.py` in a site |
| The tax regime by period from ERP-Germany: the rule for a day, unknown days, the box without the app and not read with it | `test_reconciliation_facts.py` and `test_reconciliation_discount.py` without a bench; `test_reconciliation_tax_regime_site.py` in a site without ERP-Germany and, in the CI, again after installing ERP-Germany at one commit |
| The share of tax: the functions of ERP-Germany and the stand-in of the tests give what the shared cases say (`bankbote/tests/vat_share_cases.json`, a copy of ERP-Germany's `tests/vat_share_cases.json`) | `test_vat_share.py` without a bench; `test_reconciliation_vat_share_site.py` in a site with ERP-Germany |
| The transfer of output tax in a voucher described here, its refusals, the notice without ERP-Germany | `test_interface_vat_transfer.py` |
| A fee, a transfer leg, a payment of an invoice and an overpayment of an invoice in two terms, booked by hand and described here for the same row, are the same voucher | `test_interface.py` |
| A line with a party on a payable account; nothing recorded with a provider; each refusal leaves nothing behind | `test_interface.py` |
| A payment on the party account of its invoices, also a non-default one; two party accounts refused; a settlement on a tax account of a template and a party on a liability account, only when declared and on the settling side; `check_voucher` writes nothing; cost center of the invoice and bank account of the bank line | `test_interface.py` |
