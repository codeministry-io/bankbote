# The Reconciliation Workbench

The Frappe app `bankbote` brings a desk page on which a person works through the bank transactions of a company that are not reconciled yet: for each transaction the candidates with the reasons why they fit, the voucher as a preview with debit and credit, posting and reconciling in one step, and undoing by cancelling. The page is called **Reconciliation Workbench** (*Bankabgleich* in the German user interface). It posts only through ERPNext's own functions and always as the person who is logged in.

How the candidates are found and ranked, and what the page will render, is in [Reconciliation: candidates, reasons and view models](reconciliation-matching.md).

**State of this version:** the page is a working shell. It shows the header with company, bank account, date range and search, and the empty three panes for the list, the candidates and the preview. The settings of a company and the permission check are complete, and the server reads everything the page needs: the list with its groups, a transaction with its candidates, the preview of every kind of voucher with its checks, and the transit account ([What the workbench reads](#what-the-workbench-reads)), and it books ([What the workbench books and how](#what-the-workbench-books-and-how)). The page uses these methods in a later version; until then the list says so instead of pretending that nothing is open.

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

Parameter: `bank_transaction`. Returns the detail view model with the ranked candidates and their reasons, the kinds of voucher without a candidate, the notes, the vouchers already reconciled with it (`vouchers`, each with `created_here`) and `row_version`.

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
| `row` | 18, plus one for each voucher already reconciled with the row |
| `preview` | 11 to 12 |
| `transit` | 4 |

The candidates are compared in memory: every open row against every open invoice of its direction. With the limits of 500 rows and 2,000 invoices that is at most a million comparisons of a few tokens; a company with that many open items narrows the date range or sets invoice patterns.

## Rule proposals

The workbench works completely on its own. Another app may add **rule proposals**: an app that keeps rules that propose a voucher for a bank transaction, such as [Automatisierungsbote](https://github.com/encircle360-oss/automatisierungsbote), and a person confirms or rejects such a proposal on the page. Bankbote imports nothing of such an app and decides only by a hook; it speaks to the provider through **interface 1**. The authoritative definition of interface 1, with every function, every key of its answers, the refusal codes, the transaction semantics and a fake provider for tests, is [Interface for the Bankbote reconciliation workbench](https://github.com/encircle360-oss/automatisierungsbote/blob/main/docs/en/bankbote-interface.md) in the Automatisierungsbote repository. This section describes what Bankbote does with it.

**State of this version:** the server side is complete (`bankbote/reconciliation/providers.py`, `provider_api.py`, `provider_contract.py`) and wired into the methods of the page: the list, the detail and the preview show the state and the group "Proposal of a rule" when a usable provider is installed, a posting by hand is recorded with `record_manual`, and an undo with `record_undo`. Without a provider nothing changes.

### The hook

A provider app names one object in its `hooks.py`, as Automatisierungsbote does:

```python
bankbote_reconciliation_providers = ["automatisierungsbote.integrations.bankbote.PROVIDER"]
```

Bankbote reads `frappe.get_hooks("bankbote_reconciliation_providers")` on every call and resolves the entry with `frappe.get_attr`. Without Bankbote nobody reads the hook, so the entry costs the provider app nothing. The object has the functions of [interface 1](#interface-1-in-short). They are Python calls in the same process and the same request, not methods of the desk or of REST.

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

### Interface 1 in short

The [definition of interface 1](https://github.com/encircle360-oss/automatisierungsbote/blob/main/docs/en/bankbote-interface.md) is authoritative; this is a summary.

| Function | What it does | Answer |
|---|---|---|
| `describe()` | names the app, its version and the interface it speaks; may add `functions`, the names of the functions it offers | `{app, version, interface}` |
| `proposals(bank_transactions)` | reads the open proposals of at most 200 rows | `{ok, rows: {name: proposal or None}}`; a proposal has its decision, rule, preview digest, headline, voucher as debit and credit, reasons, notes, checks and what the person may do |
| `confirm(decision, preview_digest)` | posts the voucher of a proposal exactly as it was shown | `{ok, decision, voucher: {doctype, name}}` |
| `reject(decision, reason)` | rejects a proposal; nothing is posted | `{ok, decision}` |
| `record_manual(bank_transaction, result, shown)` | records a booking by hand with what the person was shown | `{ok, decision, created}`; raises when it cannot record |
| `rule_draft(decision)` | saves a draft of a rule made from a decision | `{ok, rule, notes}` |
| `record_undo(bank_transaction, result, reason)` | optional: records that the person undid a voucher, with the reason | `{ok, decision}`; raises when it cannot record |

Every function runs in the person's request and transaction, checks the person's rights itself and never commits or rolls back the transaction. A refusal is `{"ok": False, "reason", "message"}` and has changed nothing; `record_manual` and `record_undo` raise instead.

### What Bankbote does with the answers

- **Shapes.** Every answer is checked against the shapes of interface 1 before it is handed on (`provider_contract.py`). Keys the interface does not name are dropped, so the page gets only the keys of interface 1; a refusal with a code Bankbote does not know is passed on with its message. Within interface 1 an answer may gain keys; anything else needs interface 2.
- **Optional functions.** `record_undo` is called when the provider names it in the `functions` of `describe()`, or, when it names no functions, when the provider object has the method. A `functions` that is not a list of names is ignored like any unknown key.
- **What the person was shown.** For `record_manual`, Bankbote builds `shown` from the candidates of the detail view within the limits of the interface: at most 50 candidates in the order of the page, where chosen candidates further down take the last places (of more than 50 chosen ones, the first 50 are kept); at most 20 reasons each, as the person read them, a longer sentence shortened to 500 characters with "…"; `chosen` is the index of the one candidate chosen (the voucher assigned), the list of the indexes in the order of the page when several were chosen (invoices paid together), or None for a posting to an account; and the digest of the preview the person saw.
- **Fail closed.** When `record_manual` or `record_undo` raises or answers without its shape, or the provider names `record_undo` but does not have it, Bankbote raises `NotRecorded`: a `frappe.ValidationError` with `reason` `not_recorded` and a message that starts "Nothing was booked, because the app that provides rule proposals could not record the booking" and ends with the provider's sentence when it gave one. The code that posted or undid rolls its change back, for example to the savepoint it took before, so that no voucher stands, and no undo happens, without its entry in the provider's log. The one exception: `record_undo` refusing with `not_recorded_by_hand` (no booking by hand of that voucher was recorded) is nothing to tell; `after_undo` then returns None and the undo goes on.

### The methods of the page

Each starts with `check_access` (read to look; write to confirm and reject). The provider then checks the person's rights itself; a person without the role the provider requires gets its refusal, whose sentence the page shows. A provider the workbench cannot use answers `{"ok": false, "reason": "provider_unavailable", "message": …}` with the notice of the table above, or "No app that provides rule proposals is installed …" when there is none; a failed call answers `provider_failed`.

| Method | HTTP | Right | Answer |
|---|---|---|---|
| `bankbote.reconciliation.provider_api.status()` | GET | read | `{"available": bool, "interface": int or null, "message": str or null}`: `available` is true only for a provider of interface 1; `interface` is the one the provider said; `message` is the notice when there is a provider the workbench cannot use |
| `…provider_api.proposals(bank_transactions)` | GET | read | `bank_transactions` as a JSON list of names, any number of them; the answer of `proposals` above, merged from calls of 200 names. Anything but a list of names is refused with `invalid_input` |
| `…provider_api.confirm(decision, preview_digest)` | POST | write | the answer of `confirm` above |
| `…provider_api.reject(decision, reason)` | POST | write | the answer of `reject` above |
| `…provider_api.rule_draft(decision)` | POST | read | the answer of `rule_draft` above; it changes no bank transaction, and the provider decides who may write rules |

Every method of the page (`rows`, `row`, `preview` and every write) takes the provider once per request as `providers.proposal_lookup()`, a `reading.Proposals`: `reading.NO_PROPOSALS` without a provider the workbench uses (no group "Proposal of a rule"), otherwise available with a look-up that gives the names of the rows with an open proposal, asked in calls of at most 200 names. When a call fails or is refused, the look-up gives no row, so every row is reconciled by hand in this request; the page learns why from `provider_api.proposals`, which then answers `provider_failed` with the notice.
## What the workbench books and how

Every write is a `POST` to `bankbote.reconciliation.api`, runs as the person who is logged in and starts with `check_access("write", company)`: a person who has only the role `Bankbote` is refused everywhere. Beyond that, the rights of the voucher's DocType apply to the person, because the voucher is inserted, submitted and cancelled as the person (create, submit and cancel on Payment Entry or Journal Entry, cancel on Bank Transaction to settle a duplicate). A permission Frappe or ERPNext refuses is an exception (403); every other refusal is a normal answer `{"ok": false, "reason": "<code>", "message": "<translated sentence>"}`. Posting is `bankbote/reconciliation/posting.py`.

### What is booked

| `kind` | Voucher | Built and reconciled with |
|---|---|---|
| `assign_voucher` | none; the posted voucher is linked | ERPNext's `reconcile_vouchers`, which checks write on the row and the voucher |
| `pay_invoices` | Payment Entry, Receive or Pay, of one party | built by the workbench: bank against the party's account, one reference per invoice with at most its outstanding amount, the rest unallocated credit of the party; `insert`, `submit`, then `reconcile_vouchers` |
| `bank_entry`, `bank_fee`, `transfer_leg` | Journal Entry, type Bank Entry, over the unallocated amount of the row | built by the workbench from the lines of the preview: bank against the chosen account, the fee account or the transit account; a line on an income or expense account gets the company's cost center; `insert`, `submit`, then `reconcile_vouchers` |

Every voucher the workbench creates:

- is posted on the **bank date** of the row, never another date; each leg of a transfer on its own bank date;
- names the row as its reference (`reference_no` of a Payment Entry, `cheque_no` of a Journal Entry) and the bank date as reference date (`reference_date`, `cheque_date`);
- has the remark `Bank reconciliation, bank transaction <row>` in the language of the person who posts (German: `Bankabgleich, Banktransaktion <row>`), followed by `: <remark>` when the person adds one to a bank entry; the remark is kept as written (`custom_remarks` of a Payment Entry, `custom_remark` of a Journal Entry);
- has no tax line, no deduction and no early payment discount: an expense with input tax is entered in ERPNext as a paid purchase invoice and assigned. The deductions of a payment come from the adjustments of the allocation, which the workbench does not add today; that is where an early payment discount will be booked;
- never sets `created_from_bank_transaction`, a field another app may add.

The workbench does not use ERPNext's `get_payment_entry`, which posts on today, allocates the outstanding amount of an invoice even when the payment is smaller or larger, and deducts an early payment discount on its own when the reference date lies in the discount period. Nor does it use `create_bank_entry_and_reconcile`, which writes the bank transaction's description as the remark and builds its lines from the caller's entries.

### Exactly what was shown

`post(bank_transaction, kind, choice, preview_digest, row_version)`:

1. locks the row with `SELECT … FOR UPDATE` and reads it again;
2. refuses `row_changed` when its `modified` is not `row_version`, the version the detail showed;
3. builds the preview anew under the lock and refuses `preview_changed` when its digest is not `preview_digest`, and with the reason of the first failed check (`row_held`, `accounts_frozen`, …) when a check fails;
4. creates, submits and reconciles the voucher;
5. reads back the voucher and the row and compares them exactly with the preview: date, reference, reference date, remark, the General Ledger lines of the voucher by account and party, the references and the unallocated amount of a payment, no taxes and no deductions, and the amount the row received; any difference is refused as `readback_mismatch`;
6. calls `posting.after_post(bank_transaction, result, shown)`, which records the booking by hand with the provider of rule proposals, if one is used ([Rule proposals](#rule-proposals)): `result` is the voucher `{doctype, name}`, `shown` what the person saw, that is the candidates of the detail in the order of the page, the chosen ones (`provider_contract.chosen_references`) and the digest of the preview. When the provider cannot record it, the posting is rolled back and refused as `not_recorded` with the provider's sentence; in `post_many` only that row is skipped. Any other failure there is refused as `after_post_failed`.

Steps 4 to 6 run in a savepoint: a refusal or an error rolls back the voucher and everything ERPNext changed, and drops the callbacks and messages ERPNext queued meanwhile. A validation error of ERPNext is refused as `erpnext_refused` with ERPNext's message. Answer: `{"ok": true, "voucher": {"doctype", "name"}, "row": <detail after>}`.

**Two people on one row:** the second posting presents a `row_version` that no longer matches and is refused; nothing is posted twice. ERPNext's own check that a row is "already fully reconciled" (`bank_transaction.py:161-162`) stays as the last lock and is refused as `erpnext_refused`, with everything rolled back.

**Periods:** the posting date is always the bank date. A date in a frozen or closed period is refused with the reason, by the same three locks ERPNext applies: the company's freezing date, the last Period Closing Voucher and a closed Accounting Period ([assumptions](app.md#what-the-reconciliation-workbench-assumes-about-erpnext)).

`post_many(items)` takes at most 100 items of the same shape as `post` and answers `{"ok": true, "results": [{bank_transaction, ok, voucher | reason + message}, …]}`; each item is checked and posted on its own, in its own savepoint, and an item the person may not post is `not_permitted`.

| `reason` of a write | When |
|---|---|
| `row_changed`, `preview_changed` | see above |
| `row_held`, `row_reserved`, `row_duplicate`, `row_reconciled`, `accounts_frozen`, `books_closed`, `accounting_period_closed`, `foreign_currency` | a failed check |
| every refusal of the preview | the choice cannot be shown any more |
| `readback_mismatch`, `after_post_failed`, `erpnext_refused`, `not_recorded` | see above |
| `too_many`, `not_permitted` | `post_many` |
| `not_linked`, `reason_missing`, `mode_not_possible` | undo |
| `no_draft_of_an_assignment` | draft |
| `note_missing`, `already_held`, `not_held` | hold and release |
| `invalid_decision`, `not_a_possible_duplicate`, `duplicate_reconciled` | settle a duplicate |

### Undo

`GET undo_options(bank_transaction, voucher_doctype, voucher_name)` → `{"ok": true, "modes", "reversal_date", "created_here"}`; `POST undo(bank_transaction, voucher_doctype, voucher_name, mode, reason)` → `{"ok": true, "row", "reversal_date"}`.

- **Created here** means: the voucher names the row as its reference and its remark begins with the workbench's remark in English or in a language the app translates. ERPNext's reconciliation type of the link ("Voucher Created" or "Matched") is never relied on, because another app may store every link as "Matched".
- A voucher created here offers only `cancel`: it is cancelled explicitly with `Document.cancel()`, and ERPNext removes it from the row when it is cancelled (`accounts_controller.py:2301`).
- A voucher reconciled outside the workbench, or assigned in it, offers `cancel` and `unlink`, and the person chooses: unlinking removes the link from the row and keeps the voucher, with its clearance date removed.
- `cancel` is offered only to a person who may cancel the voucher. The **reversal date** is the posting date of the voucher, or today when ERPNext's immutable ledger is enabled; a reversal date in a frozen or closed period is refused with the reason.
- The reason is required and stays as a comment on the voucher. Afterwards the row is open again.
- After the cancel or unlink, inside the same savepoint, the provider of rule proposals is told with `record_undo` when it offers that function. When it cannot record the undo, the undo is rolled back and refused as `not_recorded`. When it answers that no booking by hand of that voucher was recorded (`not_recorded_by_hand`), there is nothing to tell, and the undo goes through.

### Drafts, holds and duplicates

- `draft(bank_transaction, kind, choice)` → `{"ok": true, "doctype", "name"}`: the voucher of the kind as a draft, with the row as its reference, the bank date and the remark; the page opens it in the full form. The draft **reserves** the row until it is submitted (then it is the first candidate, "names this bank transaction") or deleted. `bank_entry` with an empty choice drafts a Bank Entry with only the line on the bank's ledger account over the unallocated amount, for the person to complete; ERPNext checks the balance of a Journal Entry only on submit. A draft is made also in a closed period, because the person can change the date in the form; a held, reserved or duplicate row is refused. `assign_voucher` cannot be drafted.
- `hold(bank_transaction, note)` assigns the row to the person with Frappe's own assignment (a ToDo) with the note; `release(bank_transaction)` closes every open assignment on it. No field of the app.
- `settle_duplicate(bank_transaction, decision)`: `is_duplicate` cancels the row, which ERPNext offers for a Bank Transaction and which takes it out of every list, with a comment that names its twins; it needs the right to cancel bank transactions (Accounts Manager; Accounts User has none) and a row without any voucher. The answer is `{"ok": true, "row": null}`, because a cancelled row has no detail. `not_a_duplicate` tags the row `Not a duplicate`, Frappe's own mark that anyone sees in the desk and can remove to flag the row again, with a comment that names the twins; a tagged row no longer counts as a duplicate of anything.

## How it is built

| Part | Where |
|---|---|
| Frappe module "Bankbote Reconciliation" (*Abgleich*) | `bankbote/bankbote_reconciliation/`: only the DocType and the page |
| DocType Reconciliation Settings | `bankbote/bankbote_reconciliation/doctype/reconciliation_settings/`, with the form script that filters the account fields |
| Page `reconciliation-workbench` | `bankbote/bankbote_reconciliation/page/reconciliation_workbench/`; it loads the bundle with `frappe.require` |
| Rule proposals | `provider_contract.py` without a Frappe import (which provider, the shapes of interface 1, `shown`), `providers.py` (the hook, the calls, `after_post`, `proposal_lookup`) and `provider_api.py` (the methods of the page), see [Rule proposals](#rule-proposals) |
| Logic | the Python package `bankbote/reconciliation/`: `settings.py` (the rules) and `header.py` (the header, with the masking of `facts.py`) and the matching modules without a Frappe import and covered to 100% by the tests without a bench; `reading.py` reads the site, `posting.py` books; `api.py` with `check_access` and the methods of the page |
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
| Every kind of voucher with date, reference, remark (also in German), lines and allocations; capping and unallocated credit; partial payment; no early payment discount; transfer legs on their own dates; a partly reconciled row; every refusal; two people on one row; ERPNext's own guard; a voucher other than the preview rolled back; the hook after posting; the rights of the voucher's DocType; `post_many`; undo by cancelling and unlinking, with an immutable ledger, in a closed period, with a link stored as "Matched"; the vouchers of a row; drafts, holds and duplicates | `test_reconciliation_posting.py` in a site |

What no test checks yet: how the page looks and behaves in a browser. There is no browser test in the CI; adding one would be a new dependency.
