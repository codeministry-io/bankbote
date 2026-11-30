# The Reconciliation Workbench

The Frappe app `bankbote` brings a desk page on which a person works through the bank transactions of a company that are not reconciled yet: for each transaction the candidates with the reasons why they fit, the voucher as a preview with debit and credit, posting and reconciling in one step, and undoing by cancelling. The page is called **Reconciliation Workbench** (*Bankabgleich* in the German user interface). It posts only through ERPNext's own functions and always as the person who is logged in.

How the candidates are found and ranked, and what the page will render, is in [Reconciliation: candidates, reasons and view models](reconciliation-matching.md).

**State of this version:** the page is a working shell. It shows the header with company, bank account, date range and search, and the empty three panes for the list, the candidates and the preview. The settings of a company and the permission check are complete, and the server reads everything the page needs: the list with its groups, a transaction with its candidates, the preview of every kind of voucher with its checks, and the transit account ([What the workbench reads](#what-the-workbench-reads)). Posting follows in a later version; until then the list says so instead of pretending that nothing is open.

## What it is not

- **No automation.** No rules, no background job, no scheduled run. It posts only when a person confirms.
- **No import.** The bank transactions come from the Bankbote Connector or from ERPNext's own import.
- **No replacement for ERPNext's Payment Reconciliation**, which matches payments and invoices without a bank transaction.
- **No tax logic.** An expense with input tax is entered in ERPNext as a paid purchase invoice and reconciled afterwards as an existing voucher.

## Opening it

In the sidebar *Bankbote* (the Bankbote entry in the ERPNext dock), or on the workspace *Bankbote*: **Reconciliation Workbench**. The address is `/app/reconciliation-workbench`. The page is open to the roles Accounts User and Accounts Manager.

The header offers:

| Field | What it holds |
|---|---|
| Company | the companies whose [settings](#settings) are enabled and that the person may use under their User Permissions on Company; the person's default company is selected when it is among them |
| Bank Account | "All bank accounts" or one company bank account of that company that is not disabled, with its name and the IBAN masked to the first four and the last four characters, such as `DE33…0101` |
| Date range | the first and the last bank date; at the start, the first day of the last month to today |
| Search | text, party or amount |

Below the header are the three panes: the bank transactions that are not reconciled, the selected transaction with its candidates, and the preview of the voucher. From a window width of 1,280 pixels they stand side by side; below that they are stacked.

**No company set up yet:** the page says so instead of showing empty panes. An Accounts Manager gets a button that opens new [settings](#settings); everyone else is asked to turn to an Accounts Manager.

## Settings

Each company that is reconciled on the page needs one document **Reconciliation Settings** (*Abgleich-Einstellungen*), named after the company. It is in the sidebar and on the workspace as **Reconciliation Setup** (*Abgleich einrichten*). Every field explains itself in the form; this is what they mean:

| Field | Type | Required | What for |
|---|---|---|---|
| `company` Company | Link to Company | yes, unique, cannot change later | the company the settings are for; the document carries its name |
| `enabled` Use in the workbench | Check, ticked for new settings | | the page offers only companies whose settings are enabled; unticking hides the company without losing the settings |
| `transit_account` Transit account | Link to Account | no | the account through which a transfer between two of the company's own accounts is booked, each side on its own bank date, so that its balance shows what is still on the way. Without it, the page offers no transfers |
| `fee_account` Bank fee account | Link to Account | no | the expense account for bank fees and fees of payment services, booked without tax. Without it, the page offers no booking of fees |
| `transfer_window_days` Transfer window in days | Int, 5 | yes | how many days apart the two sides of a transfer between own accounts may be booked and still be shown as a pair |
| `sales_invoice_pattern` Pattern for sales invoice numbers | Data | no | in the collapsed section "Advanced: invoice numbers": a regular expression (Python syntax) that the number of a sales invoice must match completely before it is looked for in a text, such as `RE-\d{4}-\d{4}` |
| `purchase_invoice_pattern` Pattern for purchase invoice numbers | Data | no | the same for the supplier invoice number of a purchase invoice, such as `\d{5,}` |

Without a pattern, the page looks for the number of every open invoice in the text of a bank transaction (the name of a sales invoice, the supplier invoice number of a purchase invoice). A pattern narrows this to numbers of one form: an invoice whose number does not match it is not looked for by its number. How numbers are found in a text is in [Reconciliation: candidates, reasons and view models](reconciliation-matching.md).

The server checks every rule when the settings are saved, also when they come through the REST API, and says what is wrong and what to do:

| Rule | Why |
|---|---|
| Transit and fee account belong to the company of the settings, are no group accounts and are not disabled | a voucher of one company cannot book on an account of another, and a group account takes no entries |
| The transit account is not of the account type Bank or Cash | ERPNext counts every line on such an account into the clearance of a voucher, so a transfer leg booked against it would look like a bank movement of its own |
| The fee account is an expense account (root type Expense) | fees are an expense |
| The transfer window is a whole number from 1 to 31 | |
| A pattern, if given, is a valid regular expression | the candidate search compiles it |

The form offers in its account fields only accounts that pass these rules: accounts of the company that are no groups and not disabled; for the transit account none of type Bank or Cash, for the fee account only expense accounts. Changing the company of new settings empties both account fields. Every change is kept in the history of the document (`track_changes`).

## Permissions

| Role | Settings | Page and its methods |
|---|---|---|
| Accounts Manager | read, create, change, delete, export | yes |
| Accounts User | read | yes |
| `Bankbote` (the service user of the connector) | none | refused |
| any other role | none | refused |

User Permissions on Company apply: a person restricted to one company sees only its settings, and the page offers only that company.

Every method of the page starts with one check, `bankbote.reconciliation.api.check_access(right, company)`: the person holds Accounts User or Accounts Manager; they have the right on Bank Transaction that the method needs (read to look, write to reconcile); and, if a company is named, they may read that company under their User Permissions. The role `Bankbote` holds read, create and submit on Bank Transaction, so the right on the DocType alone would let the service user in; the role check refuses it. The role `Bankbote` keeps exactly the permissions in [The role Bankbote](app.md#the-role-bankbote) and gets nothing to post with: ERPNext's posting functions require write on Bank Transaction, which it does not have.

### `GET /api/method/bankbote.reconciliation.api.context`

The header of the page. No parameters.

```json
{
  "message": {
    "companies": [
      {
        "name": "Bankbote Nord GmbH",
        "bank_accounts": [
          {"name": "Giro Nord - Bankbote Testbank", "label": "Giro Nord", "iban": "DE33…0101"}
        ]
      }
    ],
    "can_set_up": false
  }
}
```

`companies` is sorted by name, `bank_accounts` by label; `iban` is `null` for an account without one. `can_set_up` is true when the person may create settings. A full IBAN never leaves the server. A person without a role of the page gets 403 with the message that says which roles it is open to.

## What the workbench reads

The methods of the page are in `bankbote.reconciliation.api`; reading from the site is `bankbote/reconciliation/reading.py`. Every method starts with `check_access("read", company)`: a person without Accounts User or Accounts Manager, such as the service user with the role `Bankbote`, gets 403. A method that names a bank transaction looks it up with the person's permissions first and then checks its company; a transaction the person may not read is "not found". All read methods answer only `GET`.

Every query is limited to the company and runs through `frappe.get_list`, so the person's permissions and User Permissions apply: a person restricted to one company never sees a row, invoice, voucher or account of another. Three queries deliberately read without the person's permissions, because they only decide whether a row may be posted and hiding one of them would let the person book a row twice: the draft vouchers that reserve a row, the open assignments that hold it, and the rows that share its transaction id. They return names and notes, nothing else.

A company is read only when its settings are enabled; otherwise the methods refuse with "The Reconciliation Workbench is not set up for …".

### What is read

| Fact | From the site |
|---|---|
| bank rows | submitted Bank Transactions of the company with an unallocated amount above 0, between the dates widened by the transfer window (so the counter leg of every listed row is there), at most 500 (note `too_many_rows`) |
| known and unknown | a field the site does not have, such as a field of the structured bank data on a site without it, is unknown ("Not known"); a field the site has without a value is known and empty |
| own bank accounts | Bank Accounts of the company marked as company account, disabled ones included; an account whose Bank Account No begins with `PAYPAL:` is the balance at a payment service |
| parties | Bank Accounts of enabled customers and suppliers whose IBAN is exactly a counterparty IBAN of the rows; one that names a company counts only for that company |
| open invoices | submitted Sales and Purchase Invoices of the company with an outstanding amount above 0, no credit notes, oldest first, at most 2,000 of each (note `too_many_invoices`) |
| posted vouchers | submitted Payment Entries and Journal Entries of the company without a clearance date that book on the ledger account of an own bank account, posted up to 60 days before or after, at most 200 of each (note `too_many_vouchers`) |
| IBANs of the payment service | learnt from the data: the counterparty IBANs of bank rows of the last 400 days paired with a service row by its bank reference, at most 2,000 rows; no query when the company has no account at a payment service ([details](reconciliation-matching.md#how-candidates-are-found)) |
| reserved | a draft Journal Entry whose reference number (`cheque_no`) or a draft Payment Entry whose `reference_no` is the name of the row; or, where the site has it, a field `reserved_voucher` another app may add to Bank Transaction |
| on hold | an open ToDo (Frappe's own assignment) on the row; its description is the note |
| possible duplicate | another submitted row of the same bank account with the same transaction id, except rows a person has settled as "not a duplicate" (tag `Not a duplicate`) |
| proposal | rows for which the optional provider of rule proposals has an open proposal; without a provider, none and no group |

### `GET /api/method/bankbote.reconciliation.api.rows`

Parameters: `company`, `from_date`, `to_date` (bank dates), optional `bank_account`, `search`, `group`, `start`. Returns the list view model (`groups`, `rows`, `notes`): every group with its count, and 50 rows of `group` from `start`, by default of the first group that has rows, ordered by bank date and name. `search` matches a row whose amount equals it exactly (a comma counts as decimal point) or whose description, reference, counterparty, party or name contains it, ignoring case. The counts follow the filters.

### `GET /api/method/bankbote.reconciliation.api.row`

Parameter: `bank_transaction`. Returns the detail view model with the ranked candidates and their reasons, the kinds of voucher without a candidate, the notes and `row_version`.

### `GET /api/method/bankbote.reconciliation.api.preview`

Parameters: `bank_transaction`, `kind`, `choice` (JSON). Returns the preview view model with `checks` and `preview_digest`, and writes nothing. A choice that cannot be shown is a normal answer `{"ok": false, "reason": "<code>", "message": "<translated sentence>"}`.

| `kind` | `choice` | Preview |
|---|---|---|
| `assign_voucher` | `{"doctype", "name"}`: a submitted Payment Entry or Journal Entry of the company | the voucher, what of it is still unallocated on the bank's ledger account (as ERPNext computes it) and what goes to the row |
| `pay_invoices` | `{"invoices": [{"doctype", "name"}, …]}` in the chosen order | a Payment Entry: each invoice at most its outstanding amount, the rest as unallocated credit of the party |
| `bank_entry` | `{"account", "remark"?}` | a Journal Entry (Bank Entry) of the unallocated amount against the account; the kind of the preview is `counter_account` |
| `bank_fee` | `{}` | the same against the fee account of the settings |
| `transfer_leg` | `{"counter_row"?}` | the same against the transit account, naming the other leg when given |

| `reason` | When |
|---|---|
| `unknown_kind`, `invalid_choice` | a kind the page does not offer, a choice without what the kind needs |
| `no_invoice`, `invoice_twice`, `wrong_direction`, `other_currency`, `nothing_outstanding`, `several_parties`, `several_party_accounts`, `amount_used_up` | the selection of invoices, see [Allocation](reconciliation-matching.md#allocation-of-a-payment) |
| `invoice_not_open` | an invoice that is not submitted, paid, a credit note, of another company or not readable |
| `voucher_not_found`, `voucher_not_on_account`, `voucher_wrong_direction`, `voucher_used_up`, `voucher_already_assigned` | the voucher to assign |
| `no_fee_account`, `no_transit_account` | the settings lack the account |
| `account_not_found`, `account_not_postable`, `account_not_a_counter_account`, `account_in_another_currency` | the account of a bank entry: not of the company or not readable; a group or disabled; a tax, receivable, payable, bank, cash or stock account (the workbench books no tax line: an expense with input tax is entered as a paid purchase invoice); another currency |
| `counter_row_not_found` | the other leg is not a submitted row of the company the person may read |
| `row_reconciled` | nothing is left to reconcile |

The checks of a preview: the **period** (not for an assignment, which posts nothing) is open by ERPNext's three locks, the **row** is free (not a possible duplicate, not on hold, not reserved), and the **currency** of the row is that of the company. A check that fails stays in the preview with its sentence; posting refuses it.

### `GET /api/method/bankbote.reconciliation.api.transit`

Parameter: `company`. Returns the transit view model: the balance of the transit account per currency from the General Ledger, and the legs still open on it among its latest 500 lines (note `too_many_legs`), paired with the transfer window of the settings. Without a transit account, an empty view with the note `no_transit_account`. The person needs read on GL Entry.

### Cost

Each method costs a fixed number of database queries, whatever the number of rows, invoices or vouchers; the limits above keep every query bounded. Measured on a site (`test_reconciliation_reading.py` checks that the list costs the same for 3 and for 33 rows):

| Method | Queries |
|---|---|
| `rows` | 16 (one fewer per party type no row's IBAN belongs to; one more with a payment service account) |
| `row` | 17 |
| `preview` | 11 to 12 |
| `transit` | 4 |

The candidates are compared in memory: every open row against every open invoice of its direction. With the limits of 500 rows and 2,000 invoices that is at most a million comparisons of a few tokens; a company with that many open items narrows the date range or sets invoice patterns.

## How it is built

| Part | Where |
|---|---|
| Frappe module "Bankbote Reconciliation" (*Abgleich*) | `bankbote/bankbote_reconciliation/`: only the DocType and the page |
| DocType Reconciliation Settings | `bankbote/bankbote_reconciliation/doctype/reconciliation_settings/`, with the form script that filters the account fields |
| Page `reconciliation-workbench` | `bankbote/bankbote_reconciliation/page/reconciliation_workbench/`; it loads the bundle with `frappe.require` |
| Logic | the Python package `bankbote/reconciliation/`: `settings.py` (the rules) and `header.py` (the header, with the masking of `facts.py`) and the matching modules without a Frappe import and covered to 100% by the tests without a bench; `reading.py` reads the site; `api.py` with `check_access` and the methods of the page |
| Vue components | `bankbote/public/js/reconciliation_workbench/`: `reconciliation_workbench.bundle.js` mounts `Workbench.vue`; the header, the list (`RowList.vue`), the detail (`RowDetail.vue`) and the preview (`VoucherPreview.vue`) are components of their own that read one store (`store.js`) |

The components are Vue 3 single-file components that Frappe's own build compiles into an app bundle, as it does for its form and workflow builders: `bench build --app bankbote` writes `sites/assets/bankbote/dist/js/reconciliation_workbench.bundle.<hash>.js` with the styles of the components in front. Vue comes with Frappe; the app has no `package.json` and adds no dependency. After updating the app, `bench build --app bankbote` (which `bench update` runs) brings the new bundle; `bench migrate` alone does not.

The module adds no field to an ERPNext document, no hook on ERPNext documents, no form script on ERPNext's DocTypes and no scheduled job. Nothing of the connector's API (`bankbote.api`) imports the workbench, and `settings.py` and `header.py` import no Frappe; `bankbote/tests/test_reconciliation_boundary.py` checks both.

## Removal

`bench --site <site> uninstall-app bankbote` removes the module "Bankbote Reconciliation" with the DocType Reconciliation Settings, its table with the settings of every company, and the page; the entries in the sidebar and on the workspace go with them. Vouchers and reconciliations made on the page belong to ERPNext and stay. The CI checks this after removing the app (`bankbote/tests/ci.py`, `check_the_site_without_the_app`).

## What is tested

| Statement | Evidence |
|---|---|
| Rules of the settings with their messages | `test_reconciliation_settings_rules.py` without a bench; `test_reconciliation_settings.py` in a site, also with the German message |
| One settings per company, named by it; the company cannot change; changes tracked | `test_reconciliation_settings.py` |
| Fields, descriptions, collapsed section, permissions, filters of the account fields | `test_reconciliation_files.py` without a bench |
| Accounts Manager, Accounts User, User Permission on Company, service user | `test_reconciliation_settings.py`, `test_reconciliation_api.py` over HTTP, `test_role.py` |
| Header: companies, bank accounts, masked IBAN, disabled settings and bank accounts | `test_reconciliation_header.py` without a bench; `test_reconciliation_api.py` in a site |
| Page and DocType installed with their roles; the bundle builds; removal | the job `frappe` in `.github/workflows/app.yml` (`ci.py`, `check_the_workbench`), `test_desk.py` |
| Sidebar, workspace, German texts of the form, the messages and the components | `test_menu.py`, `test_translations.py` |
| List with groups, counts, paging, search, provider of proposals, notes; reserved, held, partly reconciled and duplicate rows; known and unknown facts; candidates of every kind; IBANs of the payment service learnt from pairs; every kind of preview, its refusals and checks, the three period locks; a preview writes nothing; transit balance and open legs; a person restricted to one company; the service user; queries per list | `test_reconciliation_reading.py` in a site, with a company with a full chart of accounts (`tests/reconciliation_site.py`) |

What no test checks yet: how the page looks and behaves in a browser. There is no browser test in the CI; adding one would be a new dependency.
