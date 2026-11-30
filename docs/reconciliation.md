# The Reconciliation Workbench

The Frappe app `bankbote` brings a desk page on which a person works through the bank transactions of a company that are not reconciled yet: for each transaction the candidates with the reasons why they fit, the voucher as a preview with debit and credit, posting and reconciling in one step, and undoing by cancelling. The page is called **Reconciliation Workbench** (*Bankabgleich* in the German user interface). It posts only through ERPNext's own functions and always as the person who is logged in.

How the candidates are found and ranked, and what the page will render, is in [Reconciliation: candidates, reasons and view models](reconciliation-matching.md).

**State of this version:** the page is a working shell. It shows the header with company, bank account, date range and search, and the empty three panes for the list, the candidates and the preview. The settings of a company and the permission check are complete. Listing the transactions, the candidates, the preview and posting follow in later versions; until then the list says so instead of pretending that nothing is open.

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

## How it is built

| Part | Where |
|---|---|
| Frappe module "Bankbote Reconciliation" (*Abgleich*) | `bankbote/bankbote_reconciliation/`: only the DocType and the page |
| DocType Reconciliation Settings | `bankbote/bankbote_reconciliation/doctype/reconciliation_settings/`, with the form script that filters the account fields |
| Page `reconciliation-workbench` | `bankbote/bankbote_reconciliation/page/reconciliation_workbench/`; it loads the bundle with `frappe.require` |
| Logic | the Python package `bankbote/reconciliation/`: `settings.py` (the rules) and `header.py` (the header, with the masking of `facts.py`) without a Frappe import and covered to 100% by the tests without a bench; `api.py` with `check_access` and `context` |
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

What no test checks yet: how the page looks and behaves in a browser. There is no browser test in the CI; adding one would be a new dependency.
