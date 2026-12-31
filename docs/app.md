# The app for ERPNext

The Frappe app `bankbote` lives at the root of the repository, next to the service in `connector/`. It gives ERPNext 16 its own document for electronic statements, the role of the service user, fields for structured bank data on Bank Transaction, and a method through which the Bankbote Connector delivers a statement. Without the app, the connector delivers as before: transactions through the REST API without the structured bank data, statements as private attachments on the bank account ([Operation](operation.md#electronic-statements)).

## What the app brings

| What | Name | What for |
|---|---|---|
| Module | Bankbote | holds the DocType, the workspace and the sidebar |
| Module | Bankbote Reconciliation (Abgleich in the German user interface) | holds the DocType Reconciliation Settings and the page Reconciliation Workbench, see [Reconciliation Workbench](reconciliation.md) |
| DocType | `Reconciliation Settings` (Abgleich-Einstellungen) | per company: transit account, fee account, window for transfers, optional patterns for invoice numbers |
| Page | `reconciliation-workbench`, Reconciliation Workbench (Bankabgleich) | the bank reconciliation of a company for Accounts User and Accounts Manager, built from Vue components that Frappe's build compiles |
| DocType | `Bank Statement` (Kontoauszug in the German user interface) | one statement as a private PDF file on a bank account of the company |
| Role | `Bankbote` | the role of the service user, see [The role Bankbote](#the-role-bankbote) |
| Fields on Bank Transaction | section "Structured Bank Data" | SEPA references, codes of the bank and references from PayPal, see [Structured bank data](#structured-bank-data) |
| API | `bankbote.api.ping`, `bankbote.api.deliver_statement` | see [API](#api) |
| Methods of the page | `bankbote.reconciliation.api.context`, `rows`, `row`, `preview`, `transit`, `post`, `post_many`, `undo_options`, `undo`, `draft`, `hold`, `release`, `duplicate_options`, `settle_duplicate`, `capture_options`, `supplier_label`, `prepare_drop`, `drop_file`, `remove_file`, `capture_preview`, `capture_post`, `attach_document` | for the page only, refused to the role `Bankbote`, see [Reconciliation Workbench](reconciliation.md#permissions) |
| Methods of the settings | `propose_discount_accounts`, `logo_status` of `Reconciliation Settings` | the proposal of discount accounts and how many logos the logo job has cached, for the form of the settings, see [Settings](reconciliation.md#settings) |
| Methods of the page for rule proposals | `bankbote.reconciliation.provider_api.status`, `proposals`, `confirm`, `reject`, `rule_draft` | pass on the answers of an optional app that provides rule proposals, see [Rule proposals](reconciliation.md#rule-proposals) |
| Scheduled job | `bankbote.reconciliation.logo_job.run`, hourly in the long queue | caches the logos of the logo provider an operator switched on; without one it does nothing, see [Logos from an outside service](reconciliation.md#logos-from-an-outside-service) |
| Hook read by the app | `bankbote_reconciliation_providers` | where an app that provides rule proposals names its provider; Bankbote reads it and defines no entry itself, see [Interface for a provider of rule proposals](#interface-for-a-provider-of-rule-proposals) |
| Connections on the bank account | group "Statements" | the statements of a bank account in the form of the bank account, next to what ERPNext shows there |
| Workspace | Bankbote | Bank Statements, Bank Transactions and Bank Accounts, then the Reconciliation Workbench and its settings, below them the "About Bankbote" block with the installed version |
| Sidebar | Bankbote | the same lists, the page and the workspace, each with an icon, reached through an entry in the ERPNext dock |

Apart from that, the app changes nothing on ERPNext's own documents: no further fields, no scripts in their forms. It sends no emails, and its one scheduled job does nothing unless an operator switched a logo provider on. Its own page and its own DocType for the reconciliation have their own form script and Vue components; they act only when a person opens them. The sidebars and workspaces of ERPNext stay unchanged; the app brings its own, so that an ERPNext update does not overwrite them.

## Installation

The app needs Frappe and ERPNext 16 and Python 3.14.

```bash
bench get-app https://github.com/encircle360-oss/bankbote --branch vX.Y.Z
bench --site <site> install-app bankbote
bench --site <site> migrate
```

`bench get-app` clones the whole repository; only the Python package `bankbote/` is installed, the connector and the documentation are not part of it. pip installs with it the one library the app declares, [einvoice-parser](https://github.com/encircle360-oss/einvoice-parser), the e-invoice reader of the app family, from its repository at the commit `pyproject.toml` names, so the bench needs `git` and access to GitHub during the install; an installation that puts the app on the path without pip has to install that library itself. The library raises its version with every change (`0.1.0.dev1` is the first such version), so after an update of the app that names a newer commit, `bench update` installs that commit like any other new version. Only an installation that still has einvoice-parser `0.1.0.dev0` takes the newer commit once with `bench pip install --force-reinstall --no-deps` and the line from `pyproject.toml`; pip keeps an installed copy of the same version number. The version of the app is that of the connector; one tag `vX.Y.Z` applies to both ([Development](development.md#a-release)).

After installing, create the service user as described in [The service user in ERPNext](operation.md#the-service-user-in-erpnext) and give it the role `Bankbote`. The app sets the role's permissions itself.

## The role Bankbote

The app creates the role if it does not exist yet, with desk access. On installation and on every `bench migrate` it gives the role these permissions:

| DocType | Permissions | From |
|---|---|---|
| Bank Statement | Read, Create | from the definition of the DocType |
| Bank Transaction | Read, Create, Submit | as a rule in the Role Permissions Manager |
| Bank Account | Read | as a rule in the Role Permissions Manager |

The app sets the permissions on ERPNext's DocTypes through the same Frappe interface that the Role Permissions Manager uses (`frappe.permissions.add_permission`, `frappe.core.doctype.custom_docperm.custom_docperm.update_custom_docperm`). The first rule on a DocType copies its standard permissions to *Custom DocPerm* (`frappe.permissions.setup_custom_perms`), so all other roles keep what they had. This is the same consequence as with a change made by hand: if ERPNext later changes the standard permissions of these two DocTypes, the site keeps using the copy until someone chooses *Restore Original Permissions* in the Role Permissions Manager (after that, the next `bench migrate` sets the role's rule again).

- **A role created by hand:** if the role `Bankbote` already exists with exactly these permissions, as the connector's instructions used to have it created, the installation changes nothing about it. The Role Permissions Manager also gives a new rule Export; a role created that way keeps it. If the app creates the rule itself, the rule has exactly the permissions of the table. If a permission is missing, it is added. Permissions beyond that, such as Write on shared bank accounts, stay; the app never takes a permission away.
- **A second `bench migrate`** writes nothing if nothing is missing.

## Structured bank data

On Bank Transaction, the app creates its own collapsed section "Structured Bank Data" (`bankbote_structured_data_section`) after ERPNext's last field (`excluded_fee`), with these fields:

| Field | Type | Label | Content |
|---|---|---|---|
| `bankbote_end_to_end_id` | Data (140) | End-to-End Reference | the payer's SEPA end-to-end reference |
| `bankbote_mandate_reference` | Data (140) | Mandate Reference | the mandate reference of a SEPA direct debit |
| `bankbote_creditor_id` | Data (140) | Creditor Identifier | the creditor identifier of a SEPA direct debit |
| `bankbote_transaction_code` | Data (140) | Business Transaction Code | the bank's three-digit business transaction code (GVC), or PayPal's event code (T-code) of the record, such as `T0006` |
| `bankbote_transaction_code_addition` | Data (140) | Transaction Code Addition | what the bank adds to the business transaction code |
| `bankbote_purpose_code` | Data (140) | Purpose Code | the ISO 20022 purpose code of the payment |
| `bankbote_paypal_bank_reference_id` | Data (140) | PayPal Bank Reference | PayPal's `bank_reference_id` of a deposit to or withdrawal from the PayPal balance, the value that also appears in the text of the matching row on the bank account |
| `bankbote_paypal_reference_id` | Data (140) | Related PayPal Transaction | the id of the PayPal record the row refers to (`paypal_reference_id` of type `TXN`) |
| `bankbote_original_currency` | Link to Currency | Original Currency | the currency of the original amount |
| `bankbote_original_amount` | Currency in `bankbote_original_currency` | Original Amount | the amount in its original currency, without sign |

Where each value comes from, and which fields a source leaves empty today, is described in [Architecture](architecture.md#structured-bank-data). No source fills original currency and original amount today; the fields exist so that a source that states an unambiguous original amount can fill them without a change to the app.

- **Names:** every field starts with `bankbote_`, the name of the app; this way no field of ERPNext or of another app can have the same name. Other projects may rely on exactly these names.
- **Length:** Data fields have the 140 characters Frappe defaults to. No source gives longer values (Hibiscus holds at most 100), and a narrower column would let ERPNext reject a whole bank transaction because of one detail; the connector does not send a longer value at all, rather than truncating it.
- **Properties:** read-only in the form, permission level 0 (whoever may read the bank transaction reads them, and the role Bankbote can set them on creation), `no_copy` (a copy does not take them over), not translatable, not mandatory. End-to-end reference, mandate reference, creditor id and the two PayPal references have a database index, so that searching for them in the list is fast. The desk does not show empty fields, like any read-only empty field.
- **Information only:** nothing in ERPNext depends on these fields, no field fetches values from them, and bank reconciliation keeps using `reference_number`, where the end-to-end reference also appears.
- **Creation:** on `install-app` and on every `bench migrate`, through Frappe's own interface for Custom Fields (`frappe.custom.doctype.custom_field.custom_field.create_custom_fields`); it creates what is missing and saves a field only when its definition has changed, so a second migrate writes nothing. Every field carries the module Bankbote and `is_system_generated`.
- **A field of the same name created by hand:** if a site already has a Custom Field with one of these names that does not belong to the module Bankbote, or if ERPNext itself has a field of that name, the app leaves it as it is and does not name it in `ping`; the connector then does not send that one value.

## The bank statement

A bank statement (`Bank Statement`) belongs to exactly one bank account with "Is Company Account". It is not a submittable document and is never changed: all fields are read-only, and no one has the permission Write. Frappe records changes to the document in the version history.

| Field | Content |
|---|---|
| Bank Account (`bank_account`) | the bank account; set only on creation |
| Company (`company`) | taken from the bank account |
| Year (`statement_year`), Number (`statement_number`) | from the path of the file at Hibiscus, 0 if unknown; never unique |
| File (`file`) | the private PDF file, attached to the document and to this field |
| File Name (`file_name`), Source Path (`source_path`) | what the file was called at Hibiscus and where it lay below the folder of the account |
| Content SHA-256 (`content_sha256`) | computed by ERPNext from the content of the file, never taken from the request |
| Title (`title`) | bank account with year and number, such as `Giro Nord - Testbank 2026/10`, otherwise bank account with file name |

The names are random, ten characters such as `a1b2c3d4e5`; a sequential counter would make two simultaneous deliveries compete for one database row, and MariaDB 11.8 then aborts one of them. The connector treats the names as opaque. Year and number are information as the source has it: they may repeat, and the app checks no sequence and derives nothing from them. A bank account holds each content only once: `(bank_account, content_sha256)` is unique, in the controller and as a unique database index (`unique_bank_account_content`). The same statement on two bank accounts is two bank statements.

In the desk, the list offers no "Add" button; bank statements come from the connector. Whoever has the permission Create can create one through the REST API: first upload the file as private, then create the document with `bank_account` and `file`. The controller then computes the SHA-256 from the file and attaches it. It rejects a public file, and also a file the user may not read.

### Who sees what

| Role | Permissions |
|---|---|
| Bankbote | Read, Create |
| Accounts User | Read |
| Accounts Manager | Read, Delete, Export, Report |
| Auditor | Read, Export, Report |
| System Manager | Read, Delete, Export, Report |

Whoever may read the bank statement sees the file, because it is attached to the statement; otherwise only the Administrator does. A User Permission on *Company* restricts the list, the document and the file to the user's companies, as with any ERPNext document. If someone deletes a bank statement, Frappe deletes the file with it; the connector then delivers the statement again on the next run. If another bank account has a bank statement with the same content, that statement's file stays: Frappe stores identical content only once on disk and deletes the file only when no other File entry has the same `content_hash` (`File._delete_file_on_disk` in `frappe/core/doctype/file/file.py`); `test_bank_statement.py` shows this.

## API

Both methods need a logged-in user; for the connector, the API key and secret of the service user (`Authorization: token <key>:<secret>`). Guests get 403.

### `GET /api/method/bankbote.api.ping`

```json
{"message": {"app": "bankbote", "version": "0.12.1", "api": 1,
             "bank_transaction_fields": ["bankbote_end_to_end_id", "bankbote_mandate_reference",
                                         "bankbote_creditor_id", "bankbote_transaction_code",
                                         "bankbote_transaction_code_addition", "bankbote_purpose_code",
                                         "bankbote_paypal_bank_reference_id", "bankbote_paypal_reference_id",
                                         "bankbote_original_currency", "bankbote_original_amount"]}}
```

`version` is the installed version of the app, during development for example `0.17.1.dev0`. `api` changes only with an incompatible change to the methods. `bank_transaction_fields` names, in this order, the fields of the [structured bank data](#structured-bank-data) that the site has as fields of the app, without the section; a field of the same name created by hand is missing from it. The list is a compatible addition: `api` stays 1, and an app without it is older. The connector sends a value only into a field this list names ([Architecture](architecture.md#structured-bank-data)). `GET` only; every logged-in user gets the response.

### `POST /api/method/bankbote.api.deliver_statement`

`multipart/form-data` with these parts:

| Part | Content |
|---|---|
| `bank_account` | the name (docname) of the bank account |
| `file` | the file with its name, without a path; any Content-Type for the part. A name that is not pure ASCII is also given in `filename*=UTF-8''…` (RFC 5987); the app takes the name that Frappe's parser reads from it, and the parser prefers `filename*` |
| `source_path` | optional, relative, without `..` |
| `statement_year` | optional; missing or empty: unknown, otherwise 1000 to 9999 |
| `statement_number` | optional; missing or empty: unknown, otherwise 1 to 999999999 |

Everything happens in the transaction of the request:

1. The user must be allowed to create bank statements and to read the bank account; the bank account must exist, and it must be a company account.
2. ERPNext computes the SHA-256 of the content. If the bank account already holds a bank statement with this content, nothing is written, and the response names that statement with `"created": false`.
3. Otherwise ERPNext creates the file as private and the bank statement whose field `file` it is attached to. Frappe's checks for files apply: size, allowed extensions, and a PDF file must be readable and must not contain JavaScript.

```json
{"message": {"name": "a1b2c3d4e5", "created": true, "bank_account": "Giro Nord - Testbank",
             "content_sha256": "…", "file_url": "/private/files/2026-010.pdf", "is_private": 1}}
```

The types of the responses are fixed: `created` is a JSON boolean, `is_private` the number 1, `api` a number, `content_sha256` 64 lower-case hexadecimal digits, and `file_url` starts with `/private/files/`.

If two requests deliver the same content for the same bank account at the same time, the unique index decides: the second request rolls back its transaction, with its file, and responds with the first request's bank statement and `"created": false`.

If a request fails after Frappe has already written the file, Frappe rolls back the transaction and deletes the file from disk again, unless another file of the site has the same content (`File.on_rollback` in `frappe/core/doctype/file/file.py`).

**Errors:** every message names the cause and never a value from the request, so neither the content of the file nor the name, IBAN or number of the bank account.

| Case | Status |
|---|---|
| not logged in | 403 |
| user without the permission to create bank statements, such as Accounts User | 403 |
| bank account the user may not read, for example because of a User Permission | 403 |
| bank account that does not exist | 404 |
| `bank_account` missing | 417 |
| bank account that is not a company account | 417 |
| no file, empty file | 417 |
| file name with a path (`/` or `\`) or control characters | 417 |
| `source_path` absolute, with `..` or with control characters | 417 |
| invalid year or invalid number, including `0` | 417 |
| no readable PDF file | 417, "The file is not a readable PDF." (without the app, Frappe responds with 500 here) |
| PDF with JavaScript | 417 |
| extension the System Settings do not allow | 417 |
| file above "Max File Size" of the System Settings | 417 |
| request above `max_file_size` of the site configuration, 25 MB without an entry | 413, before the app sees the request |
| `GET` instead of `POST`, for `ping` `POST` instead of `GET` | 403 (Frappe checks the method with `frappe.throw_permission_error`, `frappe/handler.py`, `is_valid_http_method`) |

Frappe reads the body of every request except `upload_file` only up to `max_file_size` of the site configuration, 25 MB without an entry (`frappe/app.py`, `init_request`), and not up to the limit of the System Settings. If "Max File Size" in the System Settings is set higher than 25 MB, the limit of the site configuration still applies to bank statements.

### What a bank account already holds

Without a method of its own, through Frappe's REST API, page by page:

```text
GET /api/resource/Bank Statement?filters=[["bank_account","=","<bank account>"]]&fields=["name","content_sha256"]&limit_start=0&limit_page_length=100
```

The role's permission Read is enough.

## Interface for a provider of rule proposals

Next to the API for the connector, the app has a second, optional interface: another app that keeps rules for bank transactions, such as Automatisierungsbote, can show its proposals on the Reconciliation Workbench and record what a person booked by hand. Bankbote imports nothing of such an app and finds it only through a hook.

- **Hook:** the provider app sets `bankbote_reconciliation_providers = ["<module path>.PROVIDER"]` in its `hooks.py`. Bankbote reads the hook on every call and resolves the entry with `frappe.get_attr`.
- **Methods of the provider:** `describe`, `proposals`, `confirm`, `reject`, `record_manual` and `rule_draft`, called in the person's request and transaction; optionally `record_undo`, when `describe()` names it in `functions` or the provider has it.
- **Version:** `describe()` says which interface the provider speaks. This Bankbote supports interface 1. Any other answer, a provider that fails, or a second provider leaves the workbench in manual operation with a notice; recording a booking by hand fails closed and rolls the booking back.

Interface 1 is defined in [Interface for the Bankbote reconciliation workbench](https://github.com/encircle360-oss/automatisierungsbote/blob/main/docs/en/bankbote-interface.md) in the Automatisierungsbote repository. What Bankbote calls when and what it does in each case are in [Rule proposals](reconciliation.md#rule-proposals). The connector's API (`bankbote.api`, `api` 1) does not change.

## Interfaces for the sister apps

Bankbote is the single source of the bank-side settings of the app family, and the Reconciliation Workbench builds every voucher for a bank row, also those a sister app books by rule. `bankbote.interface` offers `describe`, `bank_settings(company)` and `book_voucher(spec)` as Python calls looked up at call time; Bankbote imports nothing of the caller. The contract is [Interfaces for the sister apps](interfaces.md).

The other way round, Bankbote reads the tax regime of a company from [ERP-Germany](https://github.com/encircle360-oss/erp-germany), which keeps the legal and tax identity of a company, when it is installed: whether the company is taxed on payments received on a bank date decides whether the workbench books an early payment discount and whether it transfers the output tax a customer's payment contains ([What Bankbote reads from ERP-Germany](interfaces.md#what-bankbote-reads-from-erp-germany)). Without ERP-Germany, the box "Taxed on payments received" of the Reconciliation Settings says it instead for the discount, and no output tax is transferred. With ERP-Germany, Bankbote needs its first release that contains the company's tax regime (the image 16.64.1-5 or later); an older one is reported as too old and no discount is booked. The transfer of output tax also needs `erp_germany.vat_share`, which computes the tax a payment contains. Bankbote needs ERP-Germany for nothing else and works without it.

## Removal

```bash
bench --site <site> uninstall-app bankbote
```

Frappe deletes the modules together with the DocTypes Bank Statement and Reconciliation Settings, their tables, the page Reconciliation Workbench, the workspace, the sidebar and the fields of the structured bank data on Bank Transaction, because they carry a module of the app. The app then deletes what has no module: its entry in the ERPNext dock with all rows that point to the sidebar, and the "About Bankbote" block. On removal, Frappe deletes the sidebar without running its `on_trash` (`frappe/installer.py`, `_delete_linked_documents`), which would otherwise take the dock rows with it.

**What stays:**

- **The files of the bank statements**, as private files that only the Administrator and the service user can still open. Whoever wants to keep them downloads them beforehand or attaches them to the bank account in the File Manager.
- **The columns of the structured bank data in the table of Bank Transaction**, with the values of the delivered transactions. Frappe never deletes a Custom Field's column when it removes the field; the desk no longer shows the values, and installing the app again shows them again.
- **The role `Bankbote` and its permissions on Bank Transaction and Bank Account.** A connector that keeps delivering transactions keeps working without the app. Whoever no longer needs the role removes its rules in the Role Permissions Manager and then the role.

The suite checks this in CI: after `uninstall-app`, the DocTypes, tables, modules, page, workspace, sidebar, block, dock entry and the fields on Bank Transaction no longer exist, their columns are still there, the role and its permissions are still there, the connections of a bank account show what ERPNext shows, the files are private and not readable for an Accounts User, and a further `bench migrate` runs through.

## What the Reconciliation Workbench assumes about ERPNext

The [Reconciliation Workbench](reconciliation.md) reads and posts through ERPNext's own documents and functions. What it relies on, checked in the source of ERPNext and Frappe at the tag `v16.61.0`; a new minor version of v16 is checked against this table:

| Assumption | Source (ERPNext `v16.61.0` unless named) |
|---|---|
| `transaction_id` of a Bank Transaction is not unique, so the workbench marks rows with the same id on one bank account as possible duplicates | `erpnext/accounts/doctype/bank_transaction/bank_transaction.json:130-134`, no `unique` |
| The unallocated amount of a row is its amount minus what its vouchers are allocated | `bank_transaction.py:110-118`, `update_allocated_amount` |
| What a voucher can still give a row is the amount of its General Ledger lines on the bank's ledger account minus what other submitted rows already hold of it; ERPNext allocates the smaller of that and the row's unallocated amount, and the amount a caller passes is not used | `bank_transaction.py:481-515` (`get_related_bank_gl_entries`), `:518-554` (`get_total_allocated_amount`), `:202-224` (`allocate_payment_entries`, `min(allocable_amount, remaining_amount)`), `:154-173` (`add_payment_entries` appends every voucher with `allocated_amount` 0) |
| Accounts are frozen up to the company's `accounts_frozen_till_date` for everyone but the role `role_allowed_for_frozen_entries`, and always for Administrator | `erpnext/accounts/general_ledger.py:843-863`, `check_freezing_date` |
| Nothing is posted on or before the `period_end_date` of the last submitted Period Closing Voucher of the company | `general_ledger.py:881-893`, `validate_against_pcv` |
| An enabled Accounting Period whose Closed Document row closes the voucher type refuses postings in its dates, except for its `exempted_role` | `general_ledger.py:156-188`, `validate_accounting_period`; `erpnext/accounts/doctype/accounting_period/accounting_period.py:109-153` |
| A voucher is reconciled with `reconcile_vouchers`, which checks write on the row and on the voucher, refuses a row with nothing unallocated ("already fully reconciled") and saves the row as the person | `bank_reconciliation_tool.py:1235-1258`; `bank_transaction.py:154-173` |
| The vouchers a row is reconciled with are the rows of its table `payment_entries` (Bank Transaction Payments), each naming its voucher in `payment_document` and `payment_entry`; the check `vat_transfer` of a confirmed rule proposal reads from them the bank date of the submitted rows that hold the voucher | `bank_transaction.json` (`payment_entries`, options Bank Transaction Payments), `bank_transaction_payments.json`, `bank_transaction.py:154-173` (`add_payment_entries`) |
| The reconciliation type ERPNext stores on a link is not reliable for telling a created voucher from a matched one: `_reconcile_vouchers` passes `is_new_voucher` on positionally to `add_payment_entries`, which another app may override | `bank_reconciliation_tool.py:1261-1266` |
| Cancelling a Payment Entry or Journal Entry removes it from every Bank Transaction it is reconciled with | `erpnext/controllers/accounts_controller.py:2292-2301`, `bank_transaction.py:572-587` (`remove_from_bank_transaction`) |
| With the immutable ledger enabled, a cancellation books its reversal on today (or a `posting_date` of the request, which the workbench's methods do not have); without it, on the voucher's posting date | `general_ledger.py:763-764`, `:833-835` |
| ERPNext updates the payment schedule of an invoice on submit of a Payment Entry only for references that name a payment term: the term's outstanding amount goes down by the reference's allocated amount, its paid amount up by that less the part counted as discount; on cancel it reverses that and then makes the schedule's outstanding match the invoice's (`sync_payment_schedule_outstanding`). A reference that names a term may not exceed the term's outstanding amount. ERPNext's own payment builds one reference per term in schedule order | `payment_entry.py:928-1060` (`update_payment_schedule`), `:271`, `:383-388`, `:594-598`; `erpnext/accounts/utils.py:2325-2370`; `payment_entry.py:524-584` (term outstanding checked), `:3811-3855` (`get_reference_as_per_payment_terms`) |
| ERPNext counts as discounted on a term only deduction lines on the invoice's tax accounts, its round-off account and the company's default discount account, at most the discount of the term when the reference date lies in its period and none was taken on it yet | `payment_entry.py:1062-1121` (`set_payment_term_discounts`) |
| `get_payment_entry` posts on today, allocates the outstanding amount of the invoice and applies an early payment discount when the reference date lies in its period; the workbench therefore builds its Payment Entry itself | `payment_entry.py:3160-3240` (`posting_date = nowdate()` at `:3224`), `:3641-3680` (`apply_early_payment_discount`) |
| A Payment Entry keeps a remark marked as custom; a Journal Entry keeps its remark when `custom_remark` is set | `payment_entry.py:1452-1454`; `journal_entry.py:1073-1080` |
| A Journal Entry is checked for equal debit and credit only when it is submitted, so a draft with only the bank line can be saved | `journal_entry.py:212-215` |
| A Payment Entry on a bank ledger account needs a reference number and date | `payment_entry.py:1444-1450` |
| Rolling back to a savepoint undoes only the database: the callbacks queued for the commit (`frappe.db.before_commit`, `after_commit`, kept in the `_functions` deque of a `CallbackManager`) and the messages for the page stay, so the workbench drops those queued after its savepoint itself | Frappe `v16.61.0`: `frappe/database/database.py:1249-1253` and `:1272-1280`, `frappe/utils/__init__.py:1129-1160` |
| Accounts User may read Bank Transactions, Bank Accounts, invoices, Payment and Journal Entries and GL Entries; it may write Bank Transactions but not cancel them; it may create, submit and cancel Payment and Journal Entries | the `permissions` of `bank_transaction.json:291`, `payment_entry.json`, `journal_entry.json` |
| The file of a document is read from disk with `File.get_full_path`, which refuses a path outside the files directories, and only for a file that is not remote; `File.get_content` decodes text and is not used for an XML with its own encoding | Frappe `v16.61.0`: `frappe/core/doctype/file/file.py:829` (`get_full_path`), `:89` (`is_remote_file`), `:791` (`get_content`) |
| A file is uploaded as private into a folder, attached to nothing, with `upload_file`; moving it to an invoice or voucher saves the File with another `attached_to`, which checks write on both documents, and a submitted document takes attachments | `frappe/handler.py`, `upload_file`, `check_write_permission`; `frappe/core/doctype/file/file.py`, `validate_attachment_references`, `validate_attachment_change`; `frappe/permissions.py` has no check of `docstatus` |
| Deleting a File deletes its file on disk only when no other File shares the content, and refuses it for a document whose DocType protects its files (`protect_attached_files`, which Bank Transaction, Purchase Invoice, Sales Invoice, Payment Entry and Journal Entry do not set by default) | `file.py`, `on_trash`, `validate_protected_file`, `_delete_file_on_disk` |
| A Purchase Invoice inserted without `credit_to`, `due_date` or totals gets them in `validate` (`set_missing_values(for_validate=True)`, `calculate_taxes_and_totals`), taxes of the template only when the rows are given | `erpnext/controllers/accounts_controller.py`, `validate`; `purchase_invoice.py`, `set_missing_values` |
| A line of a Purchase Invoice needs `item_name`, `uom`, `qty`, `rate`, `conversion_factor` and, without an item, an expense account; the item tax rate of every line is recomputed from the line's own item tax template on each calculation, so a rate of the workbench's own on a line would be lost | `purchase_invoice_item.json`; `erpnext/controllers/taxes_and_totals.py`, `update_item_tax_map` |
| An item row's `item_tax_template` (a company's Item Tax Template, without an item code no further check) sets the item tax rate of each tax account of that row, over the rate of the tax row, which is how a chart with rate-0 rows and Item Tax Templates gets its tax | `taxes_and_totals.py`, `update_item_tax_map`; `stock/get_item_details.py`, `_get_item_tax_map`; `validate_item_tax_template` checks only rows with an item code |
| A tax row marked `included_in_print_rate` makes the rates of the lines gross; a row of the charge type `Actual` carries its own `tax_amount` | `taxes_and_totals.py`, `get_current_tax_fraction`, `get_current_tax_and_net_amount` |
| The PDF library of Frappe 16 is `pypdf`, pinned, and Frappe 16 installs `cryptography`; the e-invoice reader of the app family, einvoice-parser, which the app declares as its one dependency of its own, asks for `pypdf>=6.21.4,<8` and `cryptography>=50.0.0`, so it resolves beside these pins and adds no other library; it parses XML with `xml.parsers.expat` of the standard library, every DOCTYPE refused | Frappe `v16.61.0`: `pyproject.toml:27` (`pypdf==6.21.4`); Frappe `version-16`: `pyproject.toml` (`pypdf==6.21.4`, `cryptography~=50.0.0`); einvoice-parser: `pyproject.toml` (`dependencies`) |
| A request has its own `frappe.local.cache`, in which the workbench keeps what it read from files and providers for the request | Frappe `v16.61.0`: `frappe/__init__.py:215` and `:387` |
| The fields the data of a posted invoice is read from exist: `customer`, `customer_name`, `po_no`, `supplier`, `supplier_name`, `bill_no`, `bill_date`, `posting_date`, `due_date`, `currency`, `net_total`, `total_taxes_and_charges`, `grand_total`, `total_advance`, `rounding_adjustment`, `outstanding_amount`, `discount_amount`, `is_return` on the invoices, `idx`, `item_name`, `item_code`, `qty`, `uom`, `rate`, `amount` on their item tables, `description`, `account_head`, `rate`, `tax_amount`, `charge_type` on their tax tables | ERPNext `v16.0.0`: `erpnext/accounts/doctype/{sales_invoice,purchase_invoice,sales_invoice_item,purchase_invoice_item,sales_taxes_and_charges,purchase_taxes_and_charges}/*.json` |
| A Payment Entry carries rows of taxes and charges (`taxes`, Advance Taxes and Charges); a row of the charge type `Actual` keeps its own `tax_amount`, and a row that deducts counts negative, so a row that deducts and one that adds of the same amount leave total taxes of 0. A row not `included_in_paid_amount` leaves the paid and received amount as they are | `payment_entry.json:607-610`; `payment_entry.py:2004-2055` (`calculate_taxes`), `:2057-2081` (`get_current_tax_amount`), `:1202-1218` (`set_amounts_after_tax`) |
| For a payment received, ERPNext books a tax row that adds as a credit and one that deducts as a debit on its account, and for every row not included in the paid amount the counter line on the account the payment is paid to (`paid_to`, the bank's ledger account); so the rows of the transfer of output tax leave a debit and a credit of the same amount on the bank account | `payment_entry.py:1837-1900` (`add_tax_gl_entries`), `:1926-1930` (`get_party_account_for_taxes`) |
| With *Merge similar Account Heads* (Accounts Settings, `merge_similar_account_heads`, off by default), ERPNext merges the General Ledger lines of a Payment Entry or Journal Entry with the same account, cost centre, party, `voucher_detail_no`, against voucher, project, finance book, voucher, advance voucher and accounting dimensions into one line, adding debit and credit each on its own; the counter lines of the tax rows of a Payment Entry carry no `voucher_detail_no`, the cost centre, project and dimensions of the Payment Entry and no party, like its bank line, so with the setting the bank line and the counter lines are one line with debit and credit (1,380.00 and 190.00 for a payment of 1,190.00 with a transfer of 190.00), which is not netted because the bank line comes first and does not ask for its net value; without the setting the bank account has three lines. A Payment Entry reads the setting through `frappe.get_single_value`, the cached value, when it books | `erpnext/accounts/doctype/accounts_settings/accounts_settings.json:404-409`; `payment_entry.py:1513-1522` (`build_gl_map`), `:1539-1545` (`make_gl_entries`), `:1800-1835` (`add_bank_gl_entries`), `:1875-1898` (the counter line in `add_tax_gl_entries`); `erpnext/controllers/accounts_controller.py:1619-1667` (`get_gl_dict` takes `voucher_detail_no` only from its arguments and the dimensions from the row); `erpnext/accounts/general_ledger.py:191-203` (`process_gl_map`), `:307-395` (`merge_similar_entries`, `get_merge_properties`, `check_if_in_list`), `:397-432` (`toggle_debit_credit_if_negative`); Frappe `v16.61.0`: `frappe/model/document.py:4037-4043` (`get_single_value`) |
| ERPNext's bank reconciliation expects one General Ledger line of a Payment Entry on the bank's ledger account (several only for a Journal Entry): what a voucher can give the rows is the sum of the amounts without sign, `ABS(credit - debit)`, of each of its lines on an account of type Bank, and it clears the voucher only when the rows hold all of that. So the three lines of a payment of 1,190.00 with a transfer of 190.00 booked without merged account heads count as 1,570.00: the payment is never cleared and 380.00 of it stays open for another row, and the workbench refuses to book a transfer without the setting, checks the count and the clearance date of every voucher it books, and does not assign a voucher with a transfer whose lines on a bank account count more than they move | `bank_transaction.py:420-427` (`get_clearance_details`), `:481-515` (`get_related_bank_gl_entries`), `:202-224` (`allocate_payment_entries`, `should_clear`) |
| Cancelling a Payment Entry reverses all its General Ledger lines, the tax rows included, on the dates of the immutable ledger rule above | `payment_entry.py:366-386` (`on_cancel`, `make_gl_entries(cancel=1)`), `general_ledger.py:724` (`make_reverse_gl_entries`) |
| ERPNext's Unreconcile Payment leaves the Payment Entry and its tax rows booked: it sets the allocated amount of the reference to 0, points the Payment Ledger Entries of the payment back to the payment itself, and marks Advance Payment Ledger Entries `delinked`, which happens only with a separate advance account | `erpnext/accounts/doctype/unreconcile_payment/unreconcile_payment.py:64-82`; `erpnext/accounts/utils.py:1031-1035` (`unlink_ref_doc_from_payment_entries`), `:960-1028` (`update_accounting_ledgers_after_reference_removal`), `:1196-1200` |
| `bench migrate` creates the table of a new child DocType such as Reconciliation VAT Transfer Account and changes no stored value of the settings | Frappe `v16.61.0`: `frappe/core/doctype/doctype/doctype.py:553-560` (`on_update`, `updatedb`) |
| After a rollback to a version without that child DocType, `bench migrate` deletes the DocType record as an orphan but not its table: the rows stay in the database, and the version with the DocType finds them again | Frappe `v16.61.0`: `frappe/migrate.py:197-198`, `frappe/model/sync.py:216-241` (`remove_orphan_doctypes`, "Deleting the entry doesn't delete any data"), `frappe/model/delete_doc.py:116-161` |
| The Account form shows the field Tax Rate on a saved account only when its Account Type is Tax (on a new account it shows it until the type is changed), and ERPNext's SKR04 chart gives its accounts of output tax not yet due (3816, 3811) no account type and no tax rate, while 3806 and 3801 have the type Tax and their rate; so the settings and the proposal of the VAT transfer accounts say to set the Account Type to Tax before the rate, and a missing account is opened as a new Account of type Tax | `erpnext/accounts/doctype/account/account.js:28-32` (`refresh`), `:41-49`, `:72-76` (`account_type`: `toggle_display(["tax_rate"], frm.doc.account_type == "Tax")`); `chart_of_accounts/verified/de_kontenplan_SKR04.json:1429-1472` |

## What is documented

| Statement | Evidence |
|---|---|
| Fields, permissions, list, filters, name and title of the DocType | `bankbote/tests/test_doctype_files.py` without a bench; `test_bank_statement.py` in a site |
| Accounts User reads list, document and file, and changes, deletes and creates nothing; a User Permission on Company restricts list, document and file | `test_bank_statement.py` over HTTP |
| Deleting a bank statement deletes the file on disk | `test_bank_statement.py` |
| unique index, also when two requests have passed the checks; two simultaneous requests | `test_api.py`, `test_bank_statement.py` |
| every status of the table above, no IBAN and no content in a response, no entry in the Error Log | `test_api.py` over HTTP against Frappe's WSGI application |
| Removal of the file on disk when the request fails | `test_api.py` |
| Permissions of the role, standard permissions of the other roles, role created by hand, second migrate | `test_role.py`; in CI also a site on which the role is created by hand before installation, and two `bench migrate` runs without a change to any rule |
| Connections on the bank account add to those of ERPNext | `test_desk.py`; ERPNext's groups are in `erpnext/accounts/doctype/bank_account/bank_account.json` (`links`), and Frappe calls the hook after them (`frappe/model/meta.py`, `get_dashboard_data`) |
| Workspace, sidebar, dock entry, block with the installed version | `test_menu.py` and `test_about_files.py` without a bench, `test_desk.py` in a site |
| Fields of the structured bank data: names, types, properties, order, a field created by hand, German labels | `test_bank_transaction_fields.py` and `test_translations.py` without a bench; `test_structured_fields.py` in a site: present after installation and migrate, a second migrate changes nothing, a field created by hand stays and is missing from `ping`, the service user creates a submitted bank transaction with all fields through the REST API |
| `ping` names the fields | `test_api.py`, `test_structured_fields.py`; against the connector `ErpNextStatementDocumentsIT` |
| Removal | the job `frappe` in `.github/workflows/app.yml` |
| Reconciliation Workbench: settings, page, methods, bundle | see [Reconciliation Workbench](reconciliation.md#what-is-tested) |
| Interface for a provider of rule proposals | see [Reconciliation Workbench](reconciliation.md#what-is-tested) |
| Interfaces for the sister apps | see [Interfaces for the sister apps](interfaces.md#what-is-tested) |

Against the connector, document mode is checked in the CI by `ErpNextStatementDocumentsIT` on a site with the app. The first production use of the app is still ahead, see the [status](../README.md#bankbote).
