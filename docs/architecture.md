# Architecture

Bankbote is a small Spring Boot service in Java 25, built as a native image with GraalVM. It has no database and no state of its own apart from the report of the last run: ERPNext knows what has already been delivered.

## Building blocks

| Package | Purpose |
|---|---|
| `account` | `AccountKey`: what identifies an account, with a canonical and a masked form and the field of the bank account in ERPNext that holds it; `Iban`: checks an IBAN according to ISO 13616 (mod 97), normalises it and shows it in `toString()` only masked, for example `DE17…0001`; `AccountNumber`: an account number that is not an IBAN, see [Account keys](#account-keys) |
| `secret` | `Secret`: reads a secret from a file with one line; `toString()` never shows the value |
| `tls` | `TlsContexts`: the context with exactly one pinned certificate for the Hibiscus Server, and the one with custom certificate authorities and those of the system for ERPNext |
| `net` | `Failures`: describes a failed connection by class and message, without content |
| `source` | the interface `TransactionSource` with `SourceAccount`, `SourceTransaction`, `SourceIdentity` and `SourceEntries`, independent of Hibiscus |
| `paypal` | `PayPalClient` reads the token, the transaction search and the balances of the Reporting API per merchant, `PayPalValues` amounts, times and fields, `PayPalDetails` the details used only for the description, `PayPalDescription` the description of a row with the names from `PayPalEventCodes`, `PayPalSource` turns this into one account per currency per merchant, with gross and fee rows, and checks the balance, see [PayPal](paypal.md) |
| `qonto` | `QontoClient` reads the bank accounts and the transactions of an organization from Qonto's Business API, page by page and never beyond the 10,000 transactions a search lists, `QontoValues` amounts from cents, times and fields, `QontoSource` turns this into the accounts with an IBAN of one organization, see [Qonto](qonto.md) |
| `stripe` | `StripeClient` checks the account of a key and reads the balance transactions per account, `StripeValues` reads a balance transaction and its amounts, `StripeDescription` builds the description of a row, `StripeSource` turns this into one account per currency per Stripe account, with gross and fee rows, see [Stripe](stripe.md) |
| `hibiscus` | `HibiscusClient` reads the JSON beans, `HibiscusSource` turns them into accounts and transactions, `HibiscusValues` reads amounts, dates, flags and references, see [Hibiscus Server](hibiscus.md) |
| `statements` | `StatementSource` with `StatementDirectory`: reads the statements that Hibiscus stores as files, per account from the folder named after its IBAN, without following symbolic links; `Statement`, `StatementScan`, `UnmappedDirectory`; `StatementNumber` and `StatementText` give year and number of a statement from its first page or its path |
| `erpnext` | `ErpNextClient`: one client per target for the REST API, with the key of that target, without redirects; `BankTransactionDocument`, `AttachedFile` and the responses |
| `delivery` | `Delivery` performs a run over all sources (`Delivery.Source`: a source with a name), `BankTransactionMapper` builds the fields, `RunCoordinator` ensures one run at a time, `ScheduledRuns` handles start and schedule, `RunReportLog` and the reports (`RunReport`, `SourceReport`, `TargetReport`, `AccountReport`, `UnmappedAccount`) handle the summary |
| `config` | `BankboteProperties`, `ConfigurationCheck` with all rules, `BankboteConfiguration` builds the service from them, `InvalidConfigurationFailureAnalyzer` shows the errors at startup |
| `web` | `TriggerController` with `POST /notify` and `POST /run`, `DeliveryHealthIndicator` for the health endpoint, `ProbePort` for the optional probe port, which answers only liveness and readiness |

## Sources

A run reads a list of sources, each under a short name for reports and the log; the Hibiscus Server is called `hibiscus`, each PayPal merchant `paypal-` followed by its masked id, for example `paypal-AB…MN`, each Qonto organization `qonto-` followed by its configured name, each Stripe account `stripe-` followed by its masked id, for example `stripe-1A…k6`. `BankboteConfiguration` builds the Hibiscus Server source when `bankbote.hibiscus` is set, a `PayPalSource` for each merchant under `bankbote.paypal.merchants`, a `QontoSource` for each organization under `bankbote.qonto.organizations` and a `StripeSource` for each account under `bankbote.stripe.accounts`; it takes further sources as beans of type `Delivery.Source` from the context and places them after these.

**The PayPal source:** `accounts()` begins a run: it reads the balances and checks that `account_id` is the merchant id; otherwise the merchant fails closed. Then it creates an account `PAYPAL:<MERCHANT-ID>:<CURRENCY>` for each currency with a balance and for each mapped currency. It requests the balances whatever scopes the token names. If PayPal refuses them with HTTP 403 `NOT_AUTHORIZED`, which the client remembers until the next token, there are only the mapped currencies, and the read of the window checks the `account_number` of every response of the transaction search against the merchant id before it hands out a transaction ([PayPal](paypal.md#the-merchant-id-without-balances)); the balance stays `not checked`. The first account that asks for transactions reads the merchant's whole window in all currencies; the other accounts take their part of it, by the currency of the amount. The next call of `accounts()`, that is the next run and also its retry, reads again. Every record with `S` or `V` becomes a gross row and, if it has a fee, also a fee row, both with a `SourceIdentity` (UTC day of the start, `transaction_id`, part `m` or `f`); `P` becomes pending, `D` is counted, any other status is unreadable. `PayPalHolds` pairs a hold (`P`) with its release (`S` or `V`, linked through `paypal_reference_id` of type `TXN`, with an amount that cancels it exactly); neither is delivered, and a release that cannot be paired with a hold is unreadable. For links that the read does not resolve, the source reads the 29 days before the window once per run, for this purpose only ([PayPal](paypal.md#holds-and-their-releases)). The `id` of a row is its position in the read, never PayPal's id. What the source says about an account (`SourceDetails`: rejected, holds, releases, unresolved releases, outside the window, balance check; meaning of the counters in [Operation](operation.md#paypal)) appears in the report, the log and the health output; notes about the period (`TransactionSource.notes`) appear with the source. Fields and balance check: [PayPal](paypal.md#fields-in-erpnext).

**The Qonto source:** `accounts()` reads the bank accounts of the organization and gives each the IBAN Qonto names; an account is known by its position in that list, never by Qonto's id. `mayHold` is true for exactly the accounts that name the organization with `bankbote.accounts[n].qonto`, and the Hibiscus Server source holds the accounts with an IBAN that name none and those with `account-number`; so each of them failing fails only its own accounts. `transactions()` reads the completed transactions settled in the window and, apart from them, the pending, declined and reversed ones changed in it; a completed one becomes a transaction with a `SourceIdentity` of the UTC day of `created_at`, Qonto's `id` and the part `m` (kind `p`), a pending one is only counted as pending, a declined one as denied and a reversed one as a release; the balances along the completed ones are compared as a chain (`QontoBalanceChain`) ([Qonto](qonto.md#what-is-delivered-and-what-is-not)).

**The Stripe source:** `accounts()` begins a run: it asks Stripe for the account of the key and checks that it is the configured account id; otherwise, and also when Stripe does not say, the account fails closed. Its accounts are `STRIPE:<ACCOUNT-ID>:<CURRENCY>` for each mapped currency, the account id without `acct_` and in upper case, because an account number holds only letters and digits; it does not ask for the balance. The first account that asks for transactions reads the whole window of the Stripe account in all currencies, page by page; the other accounts take their part of it, by the currency of the balance transaction. Every balance transaction of the payments balance becomes a gross row and, if it has a fee, also a fee row, both with a `SourceIdentity` (UTC day of `created`, the id of the balance transaction, part `m` or `f`), whether its funds are available yet or not; none is pending for Bankbote. The `id` of a row is its position in the read, never Stripe's id. `SourceDetails` carries only the count of records outside the window, and the balance is always `not checked`; notes name currencies without a mapped account and records of other balances. Fields and reasons: [Stripe](stripe.md#fields-in-erpnext).

A further source implements `TransactionSource` and keeps its rules: accounts with an IBAN or an account number (`SourceAccount.withNumber`) and a currency; transactions with booking date, value date, exact amount, purpose text, counterparty account, the bank's transaction id if there is one, and the "pending" flag; whatever cannot be read reliably, as `Unreadable`. There are two ways to get the identifier:

- **Identifier from bank reference or content** (kinds `r` and `c`), for accounts with an IBAN or an account number: ids that, by their numeric value, are in the order in which the source received the transactions, and every booked transaction of a day complete, because the sequence number depends on it. What the source has to provide for this does not depend on how the account is recognised.
- **The transaction identifies itself** (kind `p`, `SourceIdentity`): the source gives each record its own stable id, a day that never changes, and a marker for the part of the record. Bankbote then needs neither complete days nor a fixed order, see [Kind `p`](#kind-p-the-transaction-identifies-itself). The source's id appears nowhere, not even as the `id` of the transaction, because that id appears in the log.

`TransactionSource.mayHold` says which account keys can come from a source; the Hibiscus Server holds accounts with an IBAN and accounts with an account number of one section, so no key of another source such as `PAYPAL:…`; the default is every key. The rest of Bankbote stays as it is; the `transaction_id` does not depend on the source, see [The identifier](#the-identifier-transaction_id).

### Failure of a source

A source that cannot name its accounts fails only those mapped accounts that it can hold (`mayHold`): Bankbote then cannot rule out that it holds one of them as well. The accounts of the other sources go through in the same run. If no source can be read, the run ends without asking any target. `RunReport.sourceError` is set when at least one source could not be read: with one source, it is that source's message as before; with several, each message with its source's name, for example `wallet: … cannot be reached: ConnectException`. Such a run is not successful, is retried once and keeps a backfill open, see [A run](#a-run).

**An account in two sources** is delivered by neither: if more than one source that may hold it offers an account with the same key, the account fails with `the sources hibiscus and … each have an account with this IBAN`, and Bankbote reads its transactions from neither source. Bankbote cannot decide which of the two is right, and it must not deliver twice.

**An account a source may not hold** is never delivered from that source: when a source lists an account whose key the configuration gives to another source (`mayHold` is false), the run treats it like an unmapped account of that source and reports it so. The mapped account is delivered from the source that may hold it, or fails with `the source … has no account with this IBAN` when that one does not list it; with several sources that may hold it, `no source has an account with this IBAN`.

### Account keys

An account is recognised by its key (`AccountKey`): in the source, in the mapping to a target (`Route`) and in ERPNext. Every key has a canonical form for requests to ERPNext and for the identifier, a masked form for the log, reports and the health output, and a kind that names the field of the bank account in ERPNext:

| Kind | Key | Canonical | Masked | Field in ERPNext |
|---|---|---|---|---|
| IBAN | `Iban` | upper case, without spaces, check digits according to ISO 13616 | country, check digits and the last four characters: `DE17…0001` | `iban` |
| Account number | `AccountNumber` | upper case, without whitespace; sections of `A`–`Z` and digits, separated by `:`; at most 30 characters, the length of `bank_account_no` in ERPNext 16 | see below | `bank_account_no` |

**Mask of an account number:** of several sections, the first stays; it names the kind of account. Of three or more, the last stays as well, for example a currency. What lies between them is the number: it shows its first and last two characters, `WALLET:ABCDEFGHJKLMN:EUR` becomes `WALLET:AB…MN:EUR`, and a number of fewer than eight characters shows only `…`. An account number of one section is all number: `1234567890` becomes `12…90`.

**An account of the Hibiscus Server without an IBAN**, such as a card account, is recognised by its account number, the column `kontonummer` in upper case and without whitespace (`HibiscusSource.accountNumber`): one section of `A`–`Z` and digits, without a colon, so that no account of the Hibiscus Server can carry the key of another source, and not a valid IBAN, because that belongs in the column `iban`. The bank code is not part of the key: in ERPNext, `bank_account_no` holds the number as the bank names it, and the mask, as for an IBAN, shows nothing of the bank. If two accounts of the server hold the same number, for example at two banks or as sub-accounts, neither gets anything (`the source has 2 accounts with this account number`). A card number becomes `99…01`. If the server holds an IBAN, only that counts, even if it is invalid; the account then has no key, as before. See [Hibiscus Server](hibiscus.md#accounts-without-an-iban).

In ERPNext, Bankbote looks for the one bank account of the company (`is_company_account = 1`) that holds the key in its field: an IBAN in the field `iban`, compared as an IBAN; an account number in the field `bank_account_no`, compared in upper case and without whitespace. One field never stands in for the other. If there is none, or more than one, the account gets nothing, and the report names it. In ERPNext 16, `bank_account_no` is a field of type Data with 30 characters, not unique and without its own permission level (`erpnext/accounts/doctype/bank_account/bank_account.json` on the branch `version-16`, commit `d770a3a`); the role's Read permission on Bank Account is enough, and the suite `erpnextTest` reads it with the narrow key.

## A run

1. `RunCoordinator` starts the run on its single thread. The first day of the window is today minus `lookback-days` in the time zone `time-zone`; with `backfill-from`, it is that day instead, on every run after the start until one of them was successful (`RunReport.successful()`: every source read, every target and every account without errors). A run that fails this test, also through an unexpected error, leaves the backfill in place for the next one. For the backfill only the transactions count (`RunReport.transactionsSuccessful()`); a failed statement makes the run unsuccessful but does not keep the backfill open, because every run looks at all statements anyway.
2. `Delivery` reads the accounts of every source and maps them by their key, a valid IBAN or account number. Unmapped accounts are counted per source as `UnmappedAccount`; their transactions are only counted, never delivered.
3. For each target, `Delivery` starts a virtual thread. A target processes its accounts one after another:
   1. If a source that can hold the account could not be read, if no source has the key, if one source has it more than once, or if two sources have it, the account is not delivered, see [Sources](#sources).
   2. Read the window's transactions from the account's source; count pending ones, count unreadable ones as failed. Every booked transaction gets its `transaction_id`, see [The identifier](#the-identifier-transaction_id); one that cannot be identified counts as failed.
   3. If there is something to deliver, fetch the company's bank accounts the first time (`Bank Account` with `is_company_account = 1`, the fields `name`, `iban` and `bank_account_no`) and pick the one with the key, compared after normalisation, so also with spaces or lower case in ERPNext, see [Account keys](#account-keys).
   4. Look up in ERPNext which `transaction_id` values of these transactions the bank account already has (50 per request).
   5. For each transaction, oldest first: already submitted or cancelled → skipped; present only as a draft → failed with a message, because the service user must not submit a draft; otherwise created and submitted in the same request.
4. With statements, the target then attaches the statements to the bank account for each account with an IBAN, see [Statements](#statements). Whatever fails there no longer changes anything about the transactions.
5. Each thread returns a `TargetReport`; `Delivery` assembles the `RunReport`, `RunReportLog` writes it to the log, `DeliveryHealthIndicator` shows it.

### Failures

A failure affects as little as possible:

| Failure | Consequence |
|---|---|
| no source reachable or password rejected | the run ends with `sourceError`, no target is asked; `RunCoordinator` retries it once after `notify-delay`, and after that only after a successful run |
| one of several sources not reachable | only the mapped accounts that it can hold; the run has `sourceError` and is retried once as above |
| two sources have an account with the same key | only this account, delivered by no source |
| transactions of an account not readable | only this account |
| a transaction unreadable or unidentifiable | only this transaction, counted as failed |
| no bank account, or more than one, with the IBAN or account number | only this account |
| ERPNext rejects a transaction (HTTP 4xx, for example `ValidationError`) | only this transaction |
| ERPNext not reachable, slow, HTTP 5xx or redirect | this target for the rest of the run; its remaining transactions count as failed |
| ERPNext rejects the key (HTTP 401, 403) | this target for the rest of the run |
| ERPNext does not keep the `transaction_id` | this target for the rest of the run, because further deliveries could create duplicates |
| an unexpected error in the run | the run ends with a report, the next one runs normally |

The other targets continue in their own threads with their own clients and their own time limits; one target can neither hold them up nor make them fail.

## Statements

With `bankbote.statements.directory`, each target delivers, after its transactions, the statements of its accounts with an IBAN that Hibiscus stores as files ([Hibiscus Server](hibiscus.md#electronic-statements), [Operation](operation.md#electronic-statements)):

1. `StatementDirectory` reads the folder named after the account's IBAN and everything below it: regular files with an allowed extension that have not changed for one minute and are not too large. Links, hidden entries and other extensions are left alone.
2. If there is something to deliver, the target looks up the bank account as for the transactions, creates the File Manager folder once per run if it is missing, and asks ERPNext for the files on the bank account (`File` with `attached_to_doctype` = `Bank Account`).
3. For each statement: read the content and compute its MD5; if a file with this `content_hash` is attached to the bank account, the statement is present. Otherwise Bankbote uploads it with `frappe.client.attach_file` as a private file to the bank account, into the folder, and checks the response.

**The identifier of a statement is its content.** Frappe 16 computes `content_hash` itself on upload as the MD5 of the bytes (`frappe/core/doctype/file/utils.py`, `get_content_hash`), and the suite `erpnextTest` confirms that it equals the MD5 of the file. The name is no use: Frappe renames a file when a file of the same name already exists on disk (`2026-020.pdf` becomes `2026-020` with the last six characters of the MD5), and for identical content it points to the file that already exists, whose name may come from another account. Frappe does not prevent the same content from being attached twice to the same document; the check beforehand prevents that. So, without any state of its own: a second run uploads nothing; the same statement for two accounts reaches both, because the check is made per bank account; a statement whose File document was deleted comes again. If the bank later delivers the same statement with different bytes, it arrives a second time.

| Failure | Consequence |
|---|---|
| folder of the account not readable | only the statements of this account |
| file too large or not readable, ERPNext rejects a file (for example not a valid PDF) | only this file, counted as failed |
| ERPNext rejects the attachment with 403 | the statements of this account |
| ERPNext not reachable, folder cannot be created, file not private or not on the right bank account | the statements of this target for the rest of the run; the transactions are already delivered by then |
| an unexpected error | the statements of this account |

### As a document of the app

For a target with `statement-mode: document`, the statements do not go as attachments but as documents of the DocType "Bank Statement" of the Bankbote app from this repository ([App](app.md), [Operation](operation.md#attachment-or-document)). Steps 1 and 2 stay, without the folder; in addition, before the first statement per target and run, Bankbote calls `bankbote.api.ping`, which requires the app and version 1 of its interface. Step 3 becomes:

3. For each statement: read the content and compute its SHA-256; if the bank account has a Bank Statement with this `content_sha256` (list via `GET /api/resource/Bank Statement`), the statement is present. Otherwise it goes as `multipart/form-data` to `bankbote.api.deliver_statement`, with the bank account, the file, `source_path` and `statement_year` and `statement_number` where the heading on the first page of the statement states them unambiguously (within a year of the year folder and not against a number of the name above 1) or, failing that, for a path in Hibiscus's default layout with a number above 1 (`statements/StatementText`, `statements/StatementNumber`, evidence under [Hibiscus Server](hibiscus.md#electronic-statements)). The response must carry the bank account, the SHA-256 that was sent and a private file.

Here too the identifier is the content, per bank account; the app keeps `(bank_account, content_sha256)` unique and creates nothing for content that is already present (`created: false`). Bankbote counts this response as present: it comes only when another run delivered the statement between the list and the handover. Bankbote computes the SHA-256 itself with the JDK; year and number are only details for people, not an identifier. Without the app, with a different version, or with an unreadable response to `ping`, the target gets no statements in this run; there is no fallback to attachments, because a target would otherwise hold statements in two places. Failures follow the table above; in addition, a 404 response (bank account unknown), like 403, ends only the statements of the account.

## Idempotency

The `transaction_id` follows from the transaction itself, not from the source's database, see [The identifier](#the-identifier-transaction_id). It is the same for every run. Before creating anything, Bankbote asks ERPNext for exactly these identifiers on the bank account:

- **Running twice, overlapping windows:** whatever is present is skipped.
- **Crash or timeout while creating:** Bankbote creates with `docstatus` 1; ERPNext creates and submits in one request, with no draft in between. If the response was lost, the next run finds the transaction and skips it.
- **Draft:** if ERPNext holds a transaction with this identifier only as a draft, for example one created by hand, it counts as failed with the message `… holds b1-…-1 as a draft; submit or delete it there`, and Bankbote does not create it again. Bankbote could submit it only with the Write permission, which the service user does not have, see [Operation](operation.md#the-service-user-in-erpnext). The same applies if ERPNext answers a create with a draft.
- **Identifier not unique in ERPNext:** `transaction_id` is not unique in the database. If ERPNext holds an identifier more than once, it counts as present and the log says so.
- **ERPNext does not keep the identifier:** every response to a create must carry the `transaction_id` that was sent. If it is missing, Bankbote stops the target, because the check for existing transactions would otherwise find nothing.
- **Rebuilt source:** a new database of the Hibiscus Server, or an account that was deleted and fetched again, gives the same transactions new ids. The identifiers stay the same; Bankbote delivers nothing twice and skips no new transaction.

The lock against concurrent runs applies within the process. Running two instances against the same targets is not intended.

## The identifier `transaction_id`

The identifier is defined so that another implementation or another source can recompute it from the same bank data. Its form is

```text
b1-<kind>-<hash>-<sequence number>
```

- `b1` is the version of the scheme. Anyone who changes the procedure below needs a new version; with it, all identifiers change.
- `<kind>` is `r` if the bank gave the transaction its own transaction id (**bank reference**), otherwise `c` (**content**); `p` if the transaction identifies itself, see [Kind `p`](#kind-p-the-transaction-identifies-itself).
- `<hash>` is the first 128 bits of SHA-256 over the canonical form, 32 hexadecimal characters in lower case.
- `<sequence number>` is the rank of the transaction among all booked transactions of the same account with the same key (`b1-<kind>-<hash>`), in the order of the source, starting at 1.

An identifier consists only of `[a-z0-9-]`, is 39 characters long with a one-digit number, far below the 140 of a field of type Data, and contains no colon; it cannot coincide with an identifier of Bankbote 0.1.x (`hibiscus:4711`).

### Canonical form

The fields are in a fixed order, separated by `|`, which cannot occur in any field after normalisation, with `b1` and the kind in front. The string is hashed as UTF-8.

| Kind | Canonical form |
|---|---|
| Bank reference | `b1\|r\|<account key>\|<booking date>\|<amount>\|<bank id>` |
| Content | `b1\|c\|<account key>\|<booking date>\|<value date>\|<amount>\|<counterparty account>\|<purpose text>` |
| Self-identified | `b1\|p\|<account key>\|<source day>\|<amount>\|<source id>\|<part>` |

| Field | Form |
|---|---|
| Account key | the canonical form of the [account key](#account-keys): the IBAN of the account, in upper case, without spaces; for an account without an IBAN, its account number, in upper case, without whitespace |
| Booking date, value date | ISO 8601, `YYYY-MM-DD`. If the source has no value date, the booking date applies |
| Amount | decimal number with sign, without trailing zeros and without exponent: `-119`, `0.5`, `1234.56`, `0`. The source's number of decimal places therefore does not matter |
| Bank id, counterparty account, purpose text | text, a missing value is empty: Unicode normalisation form NFKC, then upper case regardless of language (`Locale.ROOT`, `ß` becomes `SS`), then only letters (Unicode categories L) and decimal digits (Nd) remain. Line breaks, spaces and punctuation therefore change nothing |

A bank id counts as missing if its normal form is empty or one of the placeholders `NONREF`, `NOTPROVIDED`, `NOTAVAILABLE` or `NOREF`; the key from the content then applies.

**Why the bank id is normalised rather than only trimmed:** another source or another format can render the same id with different spaces or punctuation, which with mere trimming would lead to duplicate deliveries. Two ids that become equal only through normalisation lose nothing: they get different sequence numbers and are both delivered.

The type of the transaction, the name of the counterparty and the references are not part of the key; the bank writes them differently depending on the format.

### Sequence number

Two transactions that differ in nothing, for example the same card payment twice on one day, have the same key. The sequence number turns them into `…-1` and `…-2`, just as Hibiscus counts on fetch how many identical transactions it already has (see [Hibiscus Server](hibiscus.md#stable-ids)). The rules:

- Only booked transactions are counted; a pending one never counts.
- Counting follows the order of the source; for the Hibiscus Server, ascending id, compared as a number.
- The key contains the booking date, so counting is per day. Bankbote therefore reads every day of the window completely, including the first, see [Hibiscus Server](hibiscus.md#which-interface-bankbote-reads).
- If another identical transaction of the same day arrives later, it gets the next number and is delivered; the earlier ones keep theirs.
- If transactions with the same bank id have different content, because a bank assigns an id more than once, they are delivered with sequence numbers, and the log states their number once per run and account, with a masked account key and without content.

### Examples

Computed by the code; `TransactionIdsTest` checks the same values. Account `DE17123456780000000001`, counterparty account `DE87 1234 5678 0000 0000 02`, purpose `Rechnung 2026-0042` and `für Müller & Söhne` on two lines:

| Booking date | Value date | Amount | Counterparty account | Purpose | Bank id | Number | `transaction_id` |
|---|---|---|---|---|---|---|---|
| 2026-11-20 | 2026-11-20 | -119.00 | as above | as above | – | 1 | `b1-c-e2a692a01368e5b6c192945bb8bcc12c-1` |
| 2026-11-20 | 2026-11-20 | -119.00 | as above | as above | `NOTPROVIDED` | 1 | `b1-c-e2a692a01368e5b6c192945bb8bcc12c-1` |
| 2026-11-20 | 2026-11-20 | -119.00 | as above | as above | `TX-2026-0001` | 1 | `b1-r-99684f9a4eb07a1404badb1bf21830fd-1` |
| 2026-11-21 | – | -4.50 | – | `Kartenzahlung Bäckerei` | – | 2 | `b1-c-dabc3fbdda7aa130d25f753ffb4c3807-2` |
| 2026-11-22 | 2026-11-23 | 1234.560 | – | `Gutschrift` | – | 1 | `b1-c-21c5d87925d386bbfb59abd480bc2a32-1` |

The canonical form of the first row is `b1|c|DE17123456780000000001|2026-11-20|2026-11-20|-119|DE87123456780000000002|RECHNUNG20260042FÜRMÜLLERSÖHNE`, that of the third `b1|r|DE17123456780000000001|2026-11-20|-119|TX20260001`.

### Accounts without an IBAN

The kinds `r` and `c` apply to every account, whether it is recognised by an IBAN or by an account number; in the place of the account stands the canonical form of its key. Up to 0.8.0, both kinds were defined only for accounts with an IBAN, and an account without an IBAN accepted only transactions of kind `p`. The version `b1` stays: for an account with an IBAN, the canonical form is the same as before character for character, and so is every identifier; for an account without an IBAN, there was no identifier of these kinds before that could change. An account number and an IBAN are different strings, and the identifiers are compared per bank account in ERPNext.

A card account of the Hibiscus Server delivers only booking date, value date, amount, type and purpose per transaction, neither a counterparty account nor the bank's transaction id ([Hibiscus Server](hibiscus.md#accounts-without-an-iban)). Its identifiers are therefore of kind `c` with an empty counterparty account. The key does not have to be unique for this, only stable: two payments with the same day, value date, amount and purpose get the sequence numbers 1 and 2, as on every account, and Hibiscus keeps them as two rows, because it counts the same way on fetch. The checksum and the id that Hibiscus gives a transaction belong to the server's database and never to the identifier, see [Stable ids](hibiscus.md#stable-ids).

Examples, computed by the code and checked with `TransactionIdsTest`; each hash is also computed independently from the canonical form. Account `9999123456780001`, no counterparty account, purpose `Beispielmarkt Musterstadt`:

| Booking date | Value date | Amount | Bank id | Number | `transaction_id` |
|---|---|---|---|---|---|
| 2026-11-21 | 2026-11-23 | -42.90 | – | 1 | `b1-c-4f5c5cd8e8076ff4ee5dd929ab15995e-1` |
| 2026-11-21 | 2026-11-23 | -42.90 | `NONREF` | 2 | `b1-c-4f5c5cd8e8076ff4ee5dd929ab15995e-2` |
| 2026-11-21 | 2026-11-23 | -42.90 | `TX-2026-0001` | 1 | `b1-r-1391b3b2bd72c7ecaa8556a4969351c1-1` |

The canonical form of the first row is `b1|c|9999123456780001|2026-11-21|2026-11-23|-42.9||BEISPIELMARKTMUSTERSTADT`, that of the third `b1|r|9999123456780001|2026-11-21|-42.9|TX20260001`.

### Kind `p`: the transaction identifies itself

A source that gives each record its own stable id passes a `SourceIdentity` with the transaction: the day that never changes for the record, independent of Bankbote's time zone; the id; and the part, in lower case, for example `m` for the main row, when one record becomes several transactions. The canonical form is shown above; in addition:

| Field | Form |
|---|---|
| Account key | the canonical form of the [account key](#account-keys), an IBAN or an account number |
| Source day | ISO 8601, `YYYY-MM-DD`; not the booking date, which can depend on the time zone |
| Amount | as above, the amount of this transaction |
| Source id | text as above; an id that is empty after this makes the transaction unreadable |
| Part | unchanged, lower case only; otherwise the transaction is unreadable |

Status, time of the last change and texts are not part of it, because the source can change them later. The sequence number is always 1:

- **Two different transactions with the same key** are both not delivered and are counted as unidentifiable; the log names them with the identifier they would have, and without content.
- **Exactly identical transactions**, for example because the pages of a source's list shifted during the read, are one: it is delivered once and counted once; the log states the number of copies. Identical means identical in all fields except the `id` of the transaction.
- **An account can have transactions of both ways**, with an IBAN or an account number: a transaction without a `SourceIdentity` gets the kind `r` or `c`, and their sequence numbers count only their own transactions.

This kind is still open to change until the first production delivery of a source that uses it.

Examples, computed by the code and checked with `TransactionIdsTest`; each hash is also computed independently from the canonical form, for example `printf '%s' 'b1|p|WALLET:ABCDEFGHJKLMN:EUR|2026-11-20|-119|7XY12345AB678901C|m' | sha256sum | cut -c1-32`:

| Account key | Day | Amount | Source id | Part | `transaction_id` |
|---|---|---|---|---|---|
| `WALLET:ABCDEFGHJKLMN:EUR` | 2026-11-20 | -119.00 | `7XY12345AB678901C` | `m` | `b1-p-ab6f01306a570453af4b360725f81376-1` |
| `WALLET:ABCDEFGHJKLMN:EUR` | 2026-11-20 | -3.79 | `7XY12345AB678901C` | `f` | `b1-p-f0ffa378a28754956ca50f9bfb6e3d25-1` |
| `wallet:abcdefghjklmn:usd` | 2026-11-22 | 1234.560 | `1ab-23cd 45` | `m` | `b1-p-5f2629f11c8c857a5083f9fdc8adf4c7-1` |
| `DE17123456780000000001` | 2026-11-21 | 0.00 | `TX-2026-0001` | `m` | `b1-p-5139bf1ca37ab9d58113fd9b8a73177d-1` |

With the account key of a PayPal account, from `PayPalSource.key` (merchant id and currency invented), checked and computed independently in the same way:

| Account key | Day | Amount | Source id | Part | `transaction_id` |
|---|---|---|---|---|---|
| `PAYPAL:AB2CDEFGH3JMN:EUR` | 2026-11-20 | 119.00 | `1AB34567CD890123E` | `m` | `b1-p-587057dd27568ab7edebbbb36c64f48f-1` |
| `PAYPAL:AB2CDEFGH3JMN:EUR` | 2026-11-20 | -3.79 | `1AB34567CD890123E` | `f` | `b1-p-602e97d7a39594ed46f70cfd2788f530-1` |

with the canonical forms `b1|p|PAYPAL:AB2CDEFGH3JMN:EUR|2026-11-20|119|1AB34567CD890123E|m` and `b1|p|PAYPAL:AB2CDEFGH3JMN:EUR|2026-11-20|-3.79|1AB34567CD890123E|f`.

The canonical forms of the neutral examples are, in order, `b1|p|WALLET:ABCDEFGHJKLMN:EUR|2026-11-20|-119|7XY12345AB678901C|m`, `b1|p|WALLET:ABCDEFGHJKLMN:EUR|2026-11-20|-3.79|7XY12345AB678901C|f`, `b1|p|WALLET:ABCDEFGHJKLMN:USD|2026-11-22|1234.56|1AB23CD45|m` and `b1|p|DE17123456780000000001|2026-11-21|0|TX20260001|m`.

### What the identifier survives and what it does not

It survives a rebuilt database of the Hibiscus Server, an account that was deleted and fetched again, a different order of the rows, and a different source with the same bank data.

It does not survive:

- **The bank starts or stops delivering its transaction id**, for example after a switch from MT940 to CAMT: the transactions in the window get the other kind of key and are delivered a second time.
- **The bank delivers a different text for transactions without their own id**, for example a purpose text assembled differently or a different counterparty account: the affected transactions in the window are delivered a second time.
- **The bank changes a booked transaction afterwards** in booking date, value date, amount, counterparty account, purpose or id: it arrives as a new transaction, and the old one stays in ERPNext.
- **The source shows a pending transaction as booked**, as a Hibiscus Server with HBCI4Java up to 4.1.18 does for card accounts ([Hibiscus Server](hibiscus.md#accounts-without-an-iban)): it is delivered, and if the bank changes the day, value date, amount or purpose when booking it, the booked transaction arrives as a further one.

Duplicates of this kind affect at most the window of one run and appear side by side in ERPNext; they can be cancelled there.

## Fields

| Bank Transaction | from | Rule |
|---|---|---|
| `date` | booking date (`datum`) | |
| `bank_account` | the one bank account of the company with the IBAN or account number | ERPNext derives the company from it |
| `currency` | currency of the account in the source | |
| `deposit`, `withdrawal` | amount | positive → `deposit`, negative → `withdrawal` with the amount without sign, the other side 0; 0 on both sides for 0 |
| `description` | purpose text | all lines, not shortened |
| `reference_number` | end-to-end reference (`endtoendid`), otherwise customer reference (`customerref`) | without `NOTPROVIDED` and `NONREF`; Small Text, not shortened |
| `transaction_id` | account key, booking date, value date, amount, counterparty account, purpose or the bank's transaction id (`txid`) | see [The identifier](#the-identifier-transaction_id) |
| `transaction_type` | type (`art`) | shortened to 50 characters, the length of the field in ERPNext 16 |
| `bank_party_name` | name of the counterparty | |
| `bank_party_iban` | account of the counterparty, if it is a valid IBAN | normalised |
| `bank_party_account_number` | account of the counterparty, if it is not an IBAN | for PayPal, PayPal's id of the counterparty or their email address, see [PayPal](paypal.md#the-counterparty-of-a-row) |

The fields of a PayPal row, including its description and `reference_number`, are described under [PayPal](paypal.md#fields-in-erpnext), those of a Stripe row under [Stripe](stripe.md#fields-in-erpnext).

### Structured bank data

If the target's site has the Bankbote app, a new Bank Transaction also carries the app's fields ([App](app.md#structured-bank-data)). They are details from the source for people: none of them is part of the `transaction_id`, none decides whether a transaction is already in ERPNext, and nothing in ERPNext depends on them.

| Field of the app | Hibiscus Server | PayPal |
|---|---|---|
| `bankbote_end_to_end_id` | `endtoendid`, without `NOTPROVIDED` and `NONREF` | empty |
| `bankbote_mandate_reference` | `mandateid`, likewise | empty |
| `bankbote_creditor_id` | `creditorid`, likewise, only for a debit | empty |
| `bankbote_transaction_code` | `gvcode` | `transaction_event_code` (T-code), only in the gross row |
| `bankbote_transaction_code_addition` | `addkey` | empty |
| `bankbote_purpose_code` | `purposecode` | empty |
| `bankbote_paypal_bank_reference_id` | empty | `bank_reference_id`, only in the gross row |
| `bankbote_paypal_reference_id` | empty | `paypal_reference_id` of type `TXN`, if it is not the record's own id; gross and fee row |
| `bankbote_original_currency`, `bankbote_original_amount` | empty: no column, see [Hibiscus Server](hibiscus.md#structured-bank-data) | empty: no original amount of a record, see [PayPal](paypal.md#fields-in-erpnext) |

Each value is trimmed as the source has it; an empty value is not sent, and neither is one over 140 characters, because a shortened identifier would be a different one. The end-to-end reference also stays in `reference_number`. Why Bankbote does not search the purpose itself for `EREF+` and other markers, and why it delivers the creditor id only for debits, is explained under [Hibiscus Server](hibiscus.md#structured-bank-data).

**Only to targets that have the fields.** When a document is created through the REST API, ERPNext ignores every field that the DocType does not have, without an error and with HTTP 200 (observed on a real ERPNext 16 on 2026-11-29; `ErpNextIT` shows it against ERPNext 16.61). Before the first new transaction or statement as a document, Bankbote therefore calls `bankbote.api.ping` once per target and run, and sends only the fields that the app names under `bank_transaction_fields`:

| Response to `ping` | Transactions | Report of the target |
|---|---|---|
| app with API 1 and all fields | with the fields | nothing |
| app with API 1 that names only some of the fields | with these fields | `structured bank data is not stored in <fields>: its Bankbote app does not name them` |
| no app (HTTP 417) | as before, without the fields | `structured bank data is not stored there: it has no Bankbote app` |
| app without `bank_transaction_fields`, that is from before this version | likewise | `… there: its Bankbote app is older and has none` |
| API other than 1 | likewise | `… there: its Bankbote app speaks API 2` |
| unreadable, including a list that is not a list of strings | likewise | `… there: its Bankbote app answered the ping with something Bankbote cannot read` or `… names them in a way Bankbote cannot read` |
| not reachable, HTTP 5xx, redirect, key rejected | none: the target is stopped for the rest of the run, as with any other request | the error of the target |

The note is not an error: the run and the target stay successful, and nothing is retried because of it. The response applies to the whole run, also to the statements in mode `document`, which check the same response. A target that gets nothing new in a run is not asked. There is no setting per target for this: only the app of a target knows what it has, and a switch could only send fields to a target that ignores them, or hold back details that change nothing in ERPNext.

Fields of type Data are shortened to Frappe's 140 characters, `transaction_type` to its 50. An amount of 0 arrives as 0 on both sides; ERPNext accepts it and sets the status "Reconciled".

**Why the end-to-end reference becomes `reference_number`:** ERPNext's bank reconciliation compares `reference_number` with the reference of payments. The payer sets the end-to-end reference of a SEPA payment, often to the invoice number; it is the most useful one for reconciliation. The customer reference is the substitute when the bank delivers no end-to-end reference. The primanota is an internal number of the bank with nothing to compare it to in ERPNext; it is not transferred.

## Decisions

- **JSON beans instead of XML-RPC:** only they show pending transactions, see [Hibiscus Server](hibiscus.md#which-interface-bankbote-reads).
- **Create with `docstatus` 1:** no draft between create and submit, and the Create and Submit permissions are enough; drafts that exist anyway are reported by Bankbote instead of submitted.
- **The identifier of an account without an IBAN follows from the transaction, as for every account**, not from the checksum or the id that Hibiscus gives it: both belong to the server's database, and a rebuilt database would give the same transactions different ones. For this, the account key stands in the kinds `r` and `c` where the IBAN stood before, see [Accounts without an IBAN](#accounts-without-an-iban).
- **Sources side by side, not dependent on one another:** every source is read in every run; its failure affects only the accounts it can hold. An account that two sources offer goes nowhere, because an account has exactly one target and must not arrive twice.
- **One run for all accounts instead of one per account:** the Hibiscus Server's notification names an account, but it comes before that account's transactions and not for every synchronisation. One run over all accounts with a delay is simpler and misses nothing.
- **No state of its own:** without a database, nothing can drift apart between Bankbote and ERPNext. The price is a few requests per account and run.
- **Statements from files:** Hibiscus Server has neither a JSON bean nor an XML-RPC service for statements ([Hibiscus Server](hibiscus.md#electronic-statements)); the files on the shared volume are the only interface. ERPNext 16 has no DocType of its own for statements; the Bankbote app of this repository brings one, "Bank Statement". With it, a target gets the statements as documents (`statement-mode: document`); without it, they arrive as attachments to the bank account (`attachment`, the default), so that the connector also works with ERPNext alone.
- **Virtual threads per target:** targets are independent of one another; within a target, the order of the transactions is kept.
- **No dependencies apart from Spring Boot:** HTTP through `java.net.http`, JSON through Jackson's tree model from Spring Boot. This keeps the native image free of reflection on its own classes.

## The app in ERPNext

Besides the connector, the repository holds the Frappe app `bankbote` ([App](app.md)). It runs in ERPNext, not next to the Hibiscus Server, and knows the connector only through its API: `bankbote.api.ping` says whether the app is there, which version of the API it speaks and which fields of the structured bank data the site has; `bankbote.api.deliver_statement` creates a statement as a private file on a new `Bank Statement`, in one transaction and only once per bank account and SHA-256 of the content. The connector reads what a bank account already holds through Frappe's REST API.

| Module | Purpose |
|---|---|
| `bankbote/rules.py` | year, number, file name, path at the source, content, SHA-256 and title of a statement, without Frappe |
| `bankbote/api.py` | the two methods of the API |
| `bankbote/bankbote/doctype/bank_statement/` | the DocType with controller and unique index |
| `bankbote/bank_transaction_fields.py` | the fields of the structured bank data on Bank Transaction, and which of them the app creates and names, without Frappe |
| `bankbote/install.py` | the permissions of the role `Bankbote` and the fields on Bank Transaction on install and migrate; on removal, the "About Bankbote" block |
| `bankbote/dashboard.py` | the statements in the connections of a bank account |
| `bankbote/about.py`, `bankbote/about_block.py` | the "About Bankbote" block in the workspace |
