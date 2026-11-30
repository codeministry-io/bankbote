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

## Rule proposals

The workbench works completely on its own. Another app may add **rule proposals**: an app that provides rule proposals keeps rules that propose a voucher for a bank transaction, and a person confirms or rejects such a proposal on the page. Bankbote knows no such app by name and imports nothing of it; it finds one at run time through a hook and speaks to it through **interface 1**, described here so that any app can provide it.

**State of this version:** the server side is complete and tested on its own (`bankbote/reconciliation/providers.py`, `provider_api.py`, `provider_contract.py`). The page does not show proposals yet, and posting by hand does not call the provider yet; both follow when the list, the detail and posting are wired in.

### The hook

A provider app names one object in its `hooks.py`:

```python
bankbote_reconciliation_providers = ["example_rules.integrations.bankbote.PROVIDER"]
```

Bankbote reads `frappe.get_hooks("bankbote_reconciliation_providers")` on every call and resolves the entry with `frappe.get_attr`. Without Bankbote nobody reads the hook, so the entry costs the provider app nothing. The object has the methods below. They are Python calls in the same process and the same request, not methods of the desk or of REST.

### When the workbench uses a provider

| Situation | What the workbench does |
|---|---|
| No app names an entry | Manual operation, no notice. The group "Proposal of a rule" is not shown. |
| More than one distinct entry | Manual operation with a notice that asks the administrator to keep one of the apps. A row has at most one proposal of one provider, so the workbench does not merge two. |
| The entry cannot be resolved, `describe()` raises or does not answer `app` (a non-empty text) and `interface` (an integer) | Manual operation with a notice that the app does not say which interface it speaks. |
| `interface` is not one this Bankbote supports (today only `1`) | Manual operation with the notice "The app *app* speaks interface *n* for rule proposals, this Bankbote knows 1: update one of the two apps." No half proposals. |
| A call raises, or its answer does not have the shape of interface 1 (a key missing, a value of another type, a row that was not asked for) | A notice and manual operation for this request; booking by hand stays possible. The answer is never passed on. What the call wrote is rolled back to a savepoint taken before it. The failure goes to the Error Log with the title "Bankbote: the provider of rule proposals failed". |
| `record_manual` raises or does not answer in its shape | The booking by hand is not made: the caller rolls it back (see below). |

The workbench checks `describe()` on every call, so updating either app takes effect with the next request. Keys of an answer that interface 1 does not name are dropped before the page sees it.

### What the workbench calls, and when

| Call | When |
|---|---|
| `describe()` | before every use of the provider |
| `proposals(bank_transactions)` | when the page lists or shows rows, with the names of the rows, in calls of at most 200 names |
| `confirm(decision, preview_digest)` | when a person confirms a proposal on the page |
| `reject(decision, reason)` | when a person rejects a proposal with a reason |
| `record_manual(bank_transaction, result, shown)` | after a person posted or assigned a voucher by hand and reconciled it, in the same transaction |
| `rule_draft(decision)` | when a person asks for a rule made from a decision |
| `record_undo(bank_transaction, result, reason)` | after a person undid a voucher of a row, in the same transaction, only if the provider offers this optional function (see below) |

### Interface 1

**Transactions and rights.** Every method runs in the request of the person logged in (`frappe.session.user`) and checks that person's rights itself. No method commits or rolls back the transaction; a method that writes uses savepoints of its own and rolls back only to them, so that what the workbench posted and what the provider recorded are committed or rolled back together. Arguments are Python values, not JSON text. Every answer is a dict that `json.dumps` writes as it is, with the key `ok`, except the answer of `describe`. Texts of an answer are in the language of the person and are for showing.

**Refusals.** A method that refuses returns `{"ok": False, "reason": <code>, "message": <sentence>}` and has changed nothing. `reason` is a stable code of the provider, and `message` says in the person's language what is wrong and what to do. The workbench passes a refusal to the page unchanged and shows the message also for a code it does not know. Only `record_manual` raises instead of refusing.

**`describe()`** never refuses and needs no right: `{"app": <str>, "version": <str>, "interface": 1}`. It may add `functions`, the list of the names of the functions the provider offers; the workbench then decides by this list whether to call an optional function, and otherwise by whether the provider object has the method. A `functions` that is not a list of names is ignored like any unknown key.

**`proposals(bank_transactions)`** reads only. `bank_transactions` is a list of at most 200 names of Bank Transactions. The answer is `{"ok": True, "rows": {<name>: <proposal or None>}}`: one key for each named row the person may read, never one for a row that was not asked for; `None` when the row has no proposal that waits for a person. A proposal is a dict:

| Key | Type | Meaning |
|---|---|---|
| `decision` | str, not empty | the provider's name of the decision, for `confirm` and `reject` |
| `bank_transaction` | str | the name of the row, the same as its key in `rows` |
| `generation` | int, from 1 | the count of the evaluation of the row |
| `rule` | dict | `name` (str, not empty), `key` (str), `version` (int), `title` (str, may be empty) |
| `preview_digest` | str | 64 lower-case hexadecimal characters; passed back to `confirm` unchanged |
| `headline` | list of str | what the row is and what is proposed |
| `voucher` | dict or None | the voucher that would be posted: `title` (str), `rows` (list of `{label, value}`, str each), `lines` (list of `{account, debit, credit, party}`, str each, empty where a line has none), `totals` (`{debit, credit}`, str each, or None), `remark` (str) |
| `no_voucher` | str | why there is no voucher when `voucher` is None, otherwise `""` |
| `reasons` | list of str | why the rule proposes this voucher |
| `notes` | list of str | why a person decides |
| `checks` | dict | `failed`, `not_evaluated` and `passed`, each a list of `{name, title, text}`, str each |
| `actions` | dict | `confirm` and `reject`, each `{allowed: bool, reason: str or None, message: str or None}`; when `allowed` is false, `reason` and `message` are not empty, and the page shows the closed button with that sentence |

**`confirm(decision, preview_digest)`** posts the voucher of an open proposal exactly as it was shown and refuses when the digest is not that of the stored preview: `{"ok": True, "decision": <str>, "voucher": {"doctype": <str>, "name": <str>}}`.

**`reject(decision, reason)`** rejects an open proposal with the person's reason; nothing is posted: `{"ok": True, "decision": <str>}`.

**`rule_draft(decision)`** saves a draft of a rule made from a decision: `{"ok": True, "rule": <str, the name to open the form>, "notes": [<str>, …]}`.

**`record_manual(bank_transaction, result, shown)`** records that the person posted or assigned a voucher for the row by hand. `result` is `{"doctype": <str>, "name": <str>}` of the submitted voucher that is reconciled with the row. `shown` is what the person saw, with exactly these keys:

| Key | Type | Meaning |
|---|---|---|
| `candidates` | list, at most 50 | the candidates of the detail view in the order shown, each with exactly `rank` (int, from 1; equal ranks share it), `kind` (a plain name: lower-case words joined by `_`, in groups joined by `.`, such as `invoice`), `reference` (`{doctype, name}` or None) and `reasons` (at most 20 sentences as the person read them, each 1 to 500 characters) |
| `chosen` | int, list of int, or None | the index of the candidate the person chose, from 0; the list of the distinct indexes, in the order of the page, when the person chose several, such as invoices paid together; None for a posting that chose none, such as one to an account |
| `preview_digest` | str, 1 to 128 characters | the `preview_digest` of the preview the person saw before posting |

The workbench builds `shown` within these limits: chosen candidates further down than the 50th take the last places, so the order stays that of the page (of more than 50 chosen ones, the first 50 are kept); reasons beyond 20 are left out and a longer sentence is shortened with "…"; the chosen candidates are the voucher assigned or every invoice paid, a single one as its index and several as the list of their indexes. The answer is `{"ok": True, "decision": <str>, "created": <bool>}`. **Fail closed:** whatever the provider cannot record, it raises, for a refusal with an exception whose attribute `reason` is its code and whose message is its sentence. The workbench then raises `NotRecorded` (a `frappe.ValidationError` with `reason` `not_recorded` and a message that starts "Nothing was booked, because the app that provides rule proposals could not record the booking" and ends with the provider's sentence), and the code that posted rolls its posting back, for example to the savepoint it took before posting, so that no voucher stands without its entry in the provider's log.

**`record_undo(bank_transaction, result, reason)`**, an optional function, tells the provider that the person undid the voucher `result` (`{doctype, name}`) of the row, with the person's `reason` (str, required). The workbench calls it when the provider names it in `functions`, or, when `describe()` names no functions, when the provider object has the method; otherwise the undo goes on without it. It answers `{"ok": True, "decision": <str>, …}` and raises like `record_manual` when it cannot record the undo; the workbench then raises `NotRecorded` and the code that undid rolls the undo back. An answer without `decision`, or a provider that names the function but does not have it, counts as a failure too.

**Versioning.** Within interface 1, an answer may gain keys and a refusal may come with a code not named here; the workbench ignores the keys and shows the message. Anything else, such as removing or renaming a key, changing its type or meaning, a new required argument or other transaction semantics, needs interface 2, and an app speaking it leaves this Bankbote in manual operation with the notice above until Bankbote supports it. The workbench sends only the arguments named here.

### The methods of the page

Each starts with `check_access` (read to look; write to confirm and reject). The provider then checks the person's rights itself; a person without the role the provider requires gets its refusal, whose sentence the page shows. A provider the workbench cannot use answers `{"ok": false, "reason": "provider_unavailable", "message": …}` with the notice of the table above, or "No app that provides rule proposals is installed …" when there is none; a failed call answers `provider_failed`.

| Method | HTTP | Right | Answer |
|---|---|---|---|
| `bankbote.reconciliation.provider_api.status()` | GET | read | `{"available": bool, "interface": int or null, "message": str or null}`: `available` is true only for a provider of interface 1; `interface` is the one the provider said; `message` is the notice when there is a provider the workbench cannot use |
| `…provider_api.proposals(bank_transactions)` | GET | read | `bank_transactions` as a JSON list of names, any number of them; the answer of `proposals` above, merged from calls of 200 names. Anything but a list of names is refused with `invalid_input` |
| `…provider_api.confirm(decision, preview_digest)` | POST | write | the answer of `confirm` above |
| `…provider_api.reject(decision, reason)` | POST | write | the answer of `reject` above |
| `…provider_api.rule_draft(decision)` | POST | read | the answer of `rule_draft` above; it changes no bank transaction, and the provider decides who may write rules |

For the list and the detail, the server's reading uses `providers.proposal_lookup(bank_transactions)`: `{"available", "interface", "message", "proposals": {<name>: <proposal>}}` with only the rows that have an open proposal. When a call fails or is refused, `available` is false, `proposals` is empty and `message` is the notice, so that every row is reconciled by hand in this request.

## How it is built

| Part | Where |
|---|---|
| Frappe module "Bankbote Reconciliation" (*Abgleich*) | `bankbote/bankbote_reconciliation/`: only the DocType and the page |
| DocType Reconciliation Settings | `bankbote/bankbote_reconciliation/doctype/reconciliation_settings/`, with the form script that filters the account fields |
| Page `reconciliation-workbench` | `bankbote/bankbote_reconciliation/page/reconciliation_workbench/`; it loads the bundle with `frappe.require` |
| Logic | the Python package `bankbote/reconciliation/`: `settings.py` (the rules) and `header.py` (the header, with the masking of `facts.py`) and the matching modules without a Frappe import and covered to 100% by the tests without a bench; `reading.py` reads the site; `api.py` with `check_access` and the methods of the page |
| Rule proposals | `provider_contract.py` without a Frappe import (which provider, the shapes of interface 1, `shown`), `providers.py` (the hook, the calls, `after_post`, `proposal_lookup`) and `provider_api.py` (the methods of the page), see [Rule proposals](#rule-proposals) |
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
| Rule proposals: which provider is used, the notices, every shape of interface 1, the limits of `shown`, calls of 200 names | `test_reconciliation_provider_contract.py` without a bench (`provider_contract.py`, covered to 100%) |
| Rule proposals in a site: no provider, interface 1, an older and a newer interface, two providers, `describe` failing, a call failing or answering without its shape, refusals passed on, a failed write rolled back, `record_manual` rolling the booking back, `record_undo` with the reason, only when the provider offers it and rolling the undo back, several invoices paid sent as the list of their indexes, calls of 200 names, the service user refused | `test_reconciliation_providers.py` with a fake provider (`reconciliation_fake_provider.py`) registered under the hook through `patch_hooks` |

What no test checks yet: how the page looks and behaves in a browser. There is no browser test in the CI; adding one would be a new dependency.
