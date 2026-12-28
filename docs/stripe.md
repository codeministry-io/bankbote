# Stripe

This page records what the Bankbote connector knows about Stripe's API, with the place in Stripe's own documentation, and how a Stripe account is set up as a source: [Configuration](#configuration), [Setting up in ERPNext](#setting-up-in-erpnext), [Fields](#fields-in-erpnext), [Balance check](#balance-check), [Limits and errors](#limits-and-errors-of-the-source). The rest of the page describes the client: package `stripe/`, `StripeClient`; the source built on it is `StripeSource`, `StripeValues` reads a balance transaction, and `StripeDescription` builds the description of a row.

> **The Stripe source has read one real Stripe account and delivered it once, into an ERPNext set up only for that run.** On 2026-12-27 the client and the source of this page read one live account with a restricted key and delivered two weeks of it into a site in a container; what that showed is under [Observed in a real account](#observed-in-a-real-account). Everything else is built from Stripe's documentation as read on the same day and checked in the CI against the fake server `testing/FakeStripe`, which follows the same pages. No row from Stripe has reached an ERPNext that is used for accounting, and refunds, disputes, other currencies and a sandbox have not been read at all, see [Not checked against a real Stripe account](#not-checked-against-a-real-stripe-account); before the source delivers the transactions of an account, go through the [checklist](#checklist-before-the-first-real-run) on a copy of the site.

## Configuration

Every Stripe account is an entry under `bankbote.stripe.accounts`, with its account id and a file for its API key; every currency that is to be delivered is an account under `bankbote.accounts` with `stripe`, `currency` and `target`. All keys and checks: [Configuration](configuration.md#stripe).

```yaml
bankbote:
  stripe:
    accounts:
      - account-id: acct_1Ab2Cd3Ef4Gh5Jk6
        api-key-file: /run/secrets/stripe-a/api-key
  accounts:
    - stripe: acct_1Ab2Cd3Ef4Gh5Jk6
      currency: EUR
      target: unternehmen-a
```

The key should be a restricted key that may read the balance and the account it belongs to and nothing else: "Balance" on Read (`balance_read`) for the balance transactions and the mode of the key, and "Accounts" on Read (`connected_account_read`) for the check of the account, see [Keys and permissions](#keys-and-permissions). Bankbote reads nothing from the key, not even its prefix; whether a key is one of live mode, Stripe says in every run, see [The account of a key](#the-account-of-a-key).

| Key | Default | Meaning |
|---|---|---|
| `bankbote.stripe.accounts[n].test-mode` | `false` | `false` reads the account only with a key of live mode; `true` only with a key of test mode or of a sandbox, which is the way to try the source out. A key of the other mode delivers nothing |

Without `bankbote.stripe`, everything is off. `bankbote.hibiscus` may be missing when a Stripe account is configured. In reports, the log and the health output, the source of an account is named `stripe-` followed by its masked id, for example `stripe-1A…k6`; if two accounts share the mask, the later one also gets its position in the list, for example `stripe-1A…k6-3`. An account is named `STRIPE:1A…K6:EUR` there.

`bankbote.stripe.source-details: true` asks Stripe for the object behind every balance transaction (the charge, the refund, the dispute, the payout) in the same request and adds what it says to the description of a row, see [The description of a row](#the-description-of-a-row). It costs no further request, but the key then needs more permissions, and a missing one fails the reading: in the observed account "Balance Transaction Sources" on Read (`balance_transaction_source_read`); the read permissions of the kinds of objects that occur (charges, disputes, payouts) were set as well in that run and not tested without, see [Keys and permissions](#keys-and-permissions).

## Setting up in ERPNext

1. Create a bank "Stripe" (*Bank*).
2. For each currency that is delivered, create a **separate ledger account** of type *Bank* in that currency under the company's *Bank Accounts* (*Account*, *Account Currency* = the currency). ERPNext accepts a Bank Transaction only in the currency of the ledger account of its bank account, see [PayPal](paypal.md#setting-up-in-erpnext).
3. For each currency, a **bank account** (*Bank Account*): bank "Stripe", *Is Company Account* on, the ledger account from step 2, **no IBAN**, and in *Bank Account No* `STRIPE:<ACCOUNT-ID>:<CURRENCY>`: the account id **without `acct_`**, for example `STRIPE:1AB2CD3EF4GH5JK6:EUR` for `acct_1Ab2Cd3Ef4Gh5Jk6` (27 characters; the field holds 30). Case and spaces do not matter in the comparison. Exactly one bank account of the company may carry this value; ERPNext does not check this, and otherwise Bankbote delivers nothing to this account.
4. The service user needs nothing extra, as for PayPal.

**Why the id is shortened:** an account number of Bankbote holds only letters and digits in segments and at most 30 characters, the length of *Bank Account No*. `STRIPE:` takes 7 characters and `:EUR` 4. The id of a Stripe account begins with `acct_`, whose underscore an account number does not hold; the example `acct_1Ab2Cd3Ef4Gh5Jk6` has 21 characters with the prefix and 16 without. Bankbote therefore leaves the prefix out and accepts an account id of `acct_` and up to 19 letters and digits: 7 + 19 + 4 = 30 characters at most. The comparison ignores case, while Stripe's ids distinguish it; two accounts whose ids differ only in case would share a key. The configuration therefore refuses two entries under `bankbote.stripe.accounts` whose ids differ only in case, as one account configured twice.

**Mapping the counterparty:** with `source-details`, the id of the customer (`cus_…`) goes into *Bank Party Account Number* and the name of the billing details into *Bank Party Name*. A party with a *Bank Account* (not a company account) that carries the customer id in *Bank Account No* is then found by ERPNext's party matching, under the conditions described for [PayPal](paypal.md#setting-up-in-erpnext). Not checked against a real ERPNext.

**A payout and the bank account:** a payout leaves the Stripe account as one row (`payout`, an outflow) and arrives on the company's bank account, which Hibiscus Server or a Qonto organization delivers, as one inflow of the same amount. In ERPNext the two are a transfer between the two ledger accounts. What the row of the bank says is the bank's text; with `source-details` the row of the Stripe account names the payout's `statement_descriptor`, its expected arrival and, when Stripe knows it, the reference of the receiving bank, see [Payouts](#payouts).

## Fields in ERPNext

Every balance transaction of the payments balance becomes a **gross row** and, if Stripe names a fee other than 0, a **fee row**, each a submitted Bank Transaction. Together they are the `net` of the balance transaction, which Stripe defines as `amount - fee` (Balance transaction object); a balance transaction whose `net` is not `amount - fee` is unreadable and not delivered (`StripeValuesTest`, `StripeSourceTest.aBalanceTransactionBecomesAGrossRowAndAFeeRowThatTogetherAreItsNet`).

| Bank Transaction | Gross row | Fee row |
|---|---|---|
| `date` | day of `created` in `bankbote.time-zone` | the same |
| `deposit` / `withdrawal` | `amount`, positive as an inflow, negative as an outflow | `fee`, negated: a charged fee (positive at Stripe) as an outflow, a refunded one as an inflow |
| `currency` | the currency of the account; every row has it, because an account is split by the currency of the balance transaction | the same |
| `description` | see [The description of a row](#the-description-of-a-row), last `Stripe <id>` | one line per entry of `fee_details`, `Source: …`, `Stripe fee <id>` |
| `reference_number` | the id of the balance transaction (`txn_…`) | the same |
| `transaction_type` | Stripe's `type`, for example `charge`, `payment`, `refund`, `payout`, `stripe_fee` | the type with `-fee`, for example `charge-fee`, `payment-fee` |
| `bank_party_name` | with `source-details`: `billing_details.name` of a charge, also of one behind a balance transaction of type `payment`; otherwise empty | empty |
| `bank_party_account_number` | with `source-details`: the id of the customer; otherwise empty | empty |
| `transaction_id` | identifier of kind `p` with part `m`; see [Architecture](architecture.md#kind-p-the-transaction-identifies-itself) | identifier of kind `p` with part `f` |

**One fee row, not one per fee:** Stripe gives the total in `fee` and the breakdown in `fee_details`. Bankbote delivers the total as one row, as the PayPal source does, and writes the breakdown into its description. Fees that Stripe charges on their own are balance transactions of their own (type `stripe_fee` and others) and arrive as gross rows. In the observed account, such a balance transaction had a `fee` of 0, no `fee_details` and no object behind it (`source` was null, also with `source-details`): it is one row without a fee row and without a `Source: …` line, and what it is for is in Stripe's `description`.

**Every type is delivered.** Charges and payments, refunds, disputes and their reversals (type `adjustment`), payouts, failed and cancelled payouts (`payout_failure`, `payout_cancel`), Stripe's fees and every other type of the payments balance are rows; Bankbote keeps no list of types, so a type Stripe adds later is delivered as well. A type that is no name of letters, digits and underscores makes the record unreadable.

**Pending balance transactions are delivered too.** `status` is `pending` until the net amount is available in the balance, and `available` afterwards (Balance transaction object; Balance transaction types describes a new payment as pending at first). Unlike a pending record of a bank or of PayPal, a pending balance transaction is not a transaction that may still vanish: Stripe's list of types names a type of its own for a payment that fails later (`payment_failure_refund`), so a failure arrives as a second balance transaction. Waiting for `available` would also lose rows, because the list filters by `created` and a payment can stay pending longer than the window. Whether Stripe ever changes the amount or fee of a balance transaction after creating it is **not stated on the pages read**, see [below](#not-checked-against-a-real-stripe-account). A `status` that is neither of the two makes the record unreadable.

**The booking date is the day of `created`,** not of `available_on`: `created` is the day the customer paid or the payout began, which is the day an invoice was paid; `available_on` goes into the description. The identifier uses the UTC day of `created` and Stripe's id, so neither the time zone nor a later text changes it.

**Other balances are not delivered.** `balance_type` names the balance a transaction moves: `payments`, `issuing`, `refund_and_dispute_prefunding` or `risk_reserved`. Only `payments`, and a balance transaction without the field, are delivered; the others are counted, and the source says so in a note (`n record(s) of another balance than the payments balance are not delivered`).

**Structured bank data** of the Bankbote app stays empty for a Stripe row.

### The description of a row

`StripeDescription` writes one entry per line, always in this order; empty lines are dropped, and equal lines appear once:

| # | Line | from | needs `source-details` |
|---|---|---|---|
| 1 | Stripe's description, without a label | `description` of the balance transaction | no |
| 2 | the description of the object, when it differs | `source.description` | yes |
| 3 | `E-mail: …` | `source.billing_details.email`, otherwise `source.receipt_email` | yes |
| 4 | `Customer: …` | `source.customer` | yes |
| 5 | `Receipt: …` | `source.receipt_number` | yes |
| 6 | `Payment intent: …` | `source.payment_intent` | yes |
| 7 | `Charge: …` | `source.charge`, the charge of a refund or a dispute | yes |
| 8 | `Statement descriptor: …` | `source.statement_descriptor`, otherwise `source.calculated_statement_descriptor` | yes |
| 9 | `Arrival: <date>` | `source.arrival_date` of a payout, as a UTC date | yes |
| 10 | `Trace id: …` | `source.trace_id.value` of a payout | yes |
| 11 | `Category: …` | `reporting_category` | no |
| 12 | `Exchange rate: …` | `exchange_rate`, when Stripe converted | no |
| 13 | `Available: <date>` | `available_on`, in `bankbote.time-zone` | no |
| 14 | `Source: …` | the id of the object behind the balance transaction, for example `ch_…`, `py_…`, `re_…`, `po_…`; no line when Stripe names no object | no |
| 15 | `Stripe <id>` | always, as the last line | no |

The **fee row** carries one line per entry of `fee_details` (`Fee <type>: <amount> <currency> - <description>`), the `Source: …` line and `Stripe fee <id>`, nothing personal.

Bankbote does not look at the form of an id of Stripe: `source` is taken as it is, as the id itself or as `id` of the expanded object, and the lines 2 to 10 are read from whatever object Stripe expands, by the names of its fields. In the observed account, the object behind a `payment` had an id that begins with `py_` and was an object `charge`; a `stripe_fee` had no object, so its row has the lines 1, 11, 13 and 15 with and without `source-details`.

Every value becomes one line: control and format characters and every kind of white space become a space, runs of spaces one, and a line has at most 200 characters, a longer one ends with `…`. So no value can fake a line of its own. None of these lines is part of the identifier (`StripeSourceTest.theIdentifierOfARowDependsOnNoTextSoObjectsChangeNothing`): switching `source-details` on or off later delivers nothing again and changes no row that is in ERPNext.

**The invoice number is not in the row.** The charge of the pinned API version names no invoice (Charge object, read 2026-12-27); the link from a payment to an invoice is the invoice payment (`GET /v1/invoice_payments`), a further list. Matching a customer payment to an invoice in ERPNext therefore goes through the customer, the amount, the date and Stripe's ids, see [Ideas](#ideas-not-built).

### Personal data in ERPNext

Without `source-details`, a row carries what Stripe writes into `description` of the balance transaction and Stripe's ids. With it, the name and e-mail address of the billing details, the id of the customer and the texts of the object go into the one ERPNext of the account as well. None of it appears in the log, in exceptions, in `toString()` or in the health output; `BankboteStripeServiceTest` checks this with name, e-mail address, ids, texts, amounts, both keys and both account ids.

## Balance check

**There is none: `balance` is always `not checked`, and no setting claims otherwise.** Stripe gives the balance of an account only as of now (`GET /v1/balance`: `available` and `pending` per currency, Balance object); it has no balance at an earlier time and none per balance transaction. A check as for PayPal needs the balance at the start of the window. The balance of now equals the sum of all balance transactions since the account began, which no window reads. Comparing two runs would need a stored balance, and Bankbote stores nothing. Bankbote therefore reads none of the amounts of the balance; it asks for the balance only for its `livemode`, see [The account of a key](#the-account-of-a-key).

What the source proves instead, per balance transaction: `net` equals `amount - fee`, every fee of `fee_details` is in the currency of the amount, and the gross and the fee row sum to `net`. What nothing proves: that the list returned every balance transaction of the window. See [Ideas](#ideas-not-built) for a check through the payouts.

## Limits and errors of the source

- **Window:** as for every source, `bankbote.lookback-days` (default 14) back, by `created`.
- **Currencies:** the accounts of a Stripe account are the currencies under `bankbote.accounts`. A balance transaction in another currency is not delivered; the source names the currency in a note (`records in GBP have no account in bankbote.accounts and are not delivered`).
- **Minor units:** Stripe gives amounts in the smallest unit of the currency. Bankbote does not divide for Stripe's zero-decimal currencies (BIF, CLP, DJF, GNF, JPY, KMF, KRW, MGA, PYG, RWF, VND, VUV, XAF, XOF, XPF; Supported currencies), and divides by 100 for every currency that has two decimals in ISO 4217 and for ISK, which Stripe gives with two decimals although ISO 4217 has none. UGX, which the same page lists as zero-decimal and describes with two decimals, and the currencies with three decimals in ISO 4217 (BHD, JOD, KWD, OMR, TND), which the page does not mention, make a record unreadable (`the minor unit of the currency UGX is not certain`), and so does every other currency (`the minor unit of the currency LYD is not known`): a wrong guess would deliver amounts off by a power of ten. The configuration refuses an account under `bankbote.accounts` that routes such a currency to a Stripe account.
- **Pages:** one reading asks for at most 1,000 pages of 100 balance transactions. A window that holds more is refused as a whole (`… with more balance transactions than Bankbote reads in one run`) and never delivered in part.
- **Rate:** on HTTP 429, Bankbote waits for the time of `Retry-After` when Stripe names one in seconds, otherwise 1 s, then 2 s, then 4 s and so on, at most `bankbote.stripe.rate-limit-wait` per call in total; after that, the fetch for this account ends for the run.
- **Errors:** an error while checking the account ends this account's run before any transaction is read: its accounts appear in the report with `the source stripe-1A…k6 could not be read in this run`, the other sources carry on. An error while reading the balance transactions affects all currencies of this account, without asking Stripe again per currency.
- **Unreadable records** carry no id of Stripe in the report, only the reason; they appear with every currency of the account, because a record that cannot be read has no certain currency.
- **Nothing is changed:** Bankbote never changes a row that is in ERPNext, not even when Stripe later changes the record.

## Checklist before the first real run

On a **copy** of the site, first with the key of a sandbox and `test-mode: true` on its account, then with a restricted key of the real account and `test-mode` removed:

1. Create the restricted key as described under [Keys and permissions](#keys-and-permissions), with "Balance" and "Accounts" on Read, and enter the account id. If the first run fails with `HTTP 403 … to v1/account`, the key may not read the account it belongs to, and nothing is delivered: in the observed account the missing permission was "Accounts" on Read (`connected_account_read`). Bankbote does not show Stripe's message, which names the missing permission; find the request at Stripe by the id in Bankbote's message. If Stripe names another permission for your account, report it in the issue tracker, without the id of the account.
2. The first run must not fail with "another account" or with "answered in test mode" or "answered in live mode" either; the latter two mean that `test-mode` does not fit the key.
3. Create bank accounts and ledger accounts per currency as described above; the report must not show `has no company bank account with this account number`.
4. Do a run over a month with known transactions and check in ERPNext: per payment a gross row and a fee row with the right sign, date and amount; a refund, a dispute and a payout as rows of their own; nothing twice.
5. Do a second run: `delivered 0`.
6. Watch a payment from `pending` to `available`: `delivered 0` for it in every later run, and one row in ERPNext with the amount and fee Stripe shows at the end.
7. Compare a payout: the outflow of the Stripe account and the inflow of the bank account carry the same amount; note what the bank writes into its text.
8. Add up one month by hand: the balance at Stripe at the start plus all rows of the month gives the balance at the end. Nothing in Bankbote does this.
9. Go through the log and the health output: no names, e-mail addresses, amounts or ids from Stripe, and the account id only masked.
10. With `source-details: true`: if the run fails with `HTTP 403 … to v1/balance_transactions`, add "Balance Transaction Sources" on Read (`balance_transaction_source_read`), which the observed account needed, and the read permission of the object Stripe names, or switch the setting off.

## Evidence

Stripe's own documentation, retrieved on 2026-12-27; what one real account showed beside it is under [Observed in a real account](#observed-in-a-real-account):

| Short name | Document |
|---|---|
| **Authentication** | [docs.stripe.com/api/authentication](https://docs.stripe.com/api/authentication) |
| **Restricted API keys** | [docs.stripe.com/keys/restricted-api-keys](https://docs.stripe.com/keys/restricted-api-keys) |
| **Permissions reference** | [docs.stripe.com/keys/permissions-reference](https://docs.stripe.com/keys/permissions-reference) |
| **Versioning** | [docs.stripe.com/api/versioning](https://docs.stripe.com/api/versioning) |
| **Errors** | [docs.stripe.com/api/errors](https://docs.stripe.com/api/errors) |
| **Rate limits** | [docs.stripe.com/rate-limits](https://docs.stripe.com/rate-limits) |
| **Pagination** | [docs.stripe.com/pagination](https://docs.stripe.com/pagination) |
| **Expanding responses** | [docs.stripe.com/api/expanding_objects](https://docs.stripe.com/api/expanding_objects) |
| **Balance transaction object** | [docs.stripe.com/api/balance_transactions/object](https://docs.stripe.com/api/balance_transactions/object) |
| **List balance transactions** | [docs.stripe.com/api/balance_transactions/list](https://docs.stripe.com/api/balance_transactions/list) |
| **Balance transaction types** | [docs.stripe.com/reports/balance-transaction-types](https://docs.stripe.com/reports/balance-transaction-types) |
| **Reporting categories** | [docs.stripe.com/reports/reporting-categories](https://docs.stripe.com/reports/reporting-categories) |
| **Balance object** | [docs.stripe.com/api/balance/balance_object](https://docs.stripe.com/api/balance/balance_object) |
| **Payout object** | [docs.stripe.com/api/payouts/object](https://docs.stripe.com/api/payouts/object) |
| **Payout reconciliation** | [docs.stripe.com/payouts/reconciliation](https://docs.stripe.com/payouts/reconciliation) |
| **Charge object** | [docs.stripe.com/api/charges/object](https://docs.stripe.com/api/charges/object) |
| **Retrieve account** | [docs.stripe.com/api/accounts/retrieve](https://docs.stripe.com/api/accounts/retrieve) |
| **List invoice payments** | [docs.stripe.com/api/invoice-payment/list](https://docs.stripe.com/api/invoice-payment/list) |
| **Supported currencies** | [docs.stripe.com/currencies](https://docs.stripe.com/currencies) |

## Hosts and TLS

`https://api.stripe.com`; Stripe answers only over HTTPS, and a call over plain HTTP fails (Authentication). The client accepts only a bare `https` address, verifies the certificate against the authorities of the system and the name of the host, and never follows a redirect, so the key reaches no other host. The configuration accepts another address only with `bankbote.stripe.certificate-authorities`; that is how the tests reach the fake server.

## Authentication

Stripe authenticates a request by HTTP Basic with the API key as the user name and no password (Authentication). The client sends the key from `api-key-file` this way with every request and nowhere else; it is never logged and appears in no exception.

Every request names the version of the API with the header `Stripe-Version: 2026-12-16.endive`, the current version on the day the pages were read (Versioning). Without the header, the default version of the account would decide what the answers look like. A later version of Bankbote may name a later one.

The header `Stripe-Account`, with which a platform reads its connected accounts, is not sent: every account is read with a key of its own.

### Keys and permissions

A restricted key (`rk_live_…`, in a sandbox `rk_test_…`) carries one of None, Read and Write per resource; a request without the permission gets a permission error, HTTP 403 (Restricted API keys, Errors). What Bankbote needs, according to the Permissions reference and to [one real account](#observed-in-a-real-account):

| Request | Permission | Known from |
|---|---|---|
| `GET /v1/balance_transactions` | `balance_read` ("Balance", Read) | the reference; enough in the observed account |
| `GET /v1/balance`, for `livemode` only | `balance_read` ("Balance", Read) | the reference; enough in the observed account |
| `GET /v1/account` | `connected_account_read` ("Accounts", Read) | the observed account; not in the reference, see [The account of a key](#the-account-of-a-key) |
| with `source-details`: `expand[]=data.source` | `balance_transaction_source_read` ("Balance Transaction Sources", Read) | the observed account |
| with `source-details`: charges and refunds | `charge_read` | an assumption; set in the observed run, not tested without |
| with `source-details`: disputes | `dispute_read` | the same |
| with `source-details`: payouts | `payout_read` | the same |

So the least a key needs is Balance and Accounts on Read; with `source-details`, Balance Transaction Sources on Read as well and, until someone has tested without them, the read permission of every kind of object that occurs.

The reference lists permissions per endpoint, not per expanded object. That expanding an object needs the permission to read it is stated for one case only: Payout reconciliation says that expanding `data.source` needs `application_fee_read` when application fees occur, and fails with HTTP 403 otherwise. In the observed account, the expansion was refused with HTTP 403 while the key had Balance, Charges, Disputes and Payouts on Read, and Stripe's message named Balance Transaction Sources Read (`balance_transaction_source_read`); with that permission added, it answered. Whether the permissions of the objects are needed beside it was not separated, so that they are needed for charges, refunds, disputes and payouts stays an assumption; the account of a business may also hold further kinds of objects (transfers, top-ups, application fees), each with a permission of its own.

Bankbote sends only `GET` requests. No permission of the key needs Write.

## The account of a key

Each run begins with `GET /v1/account` and compares `id` of the answer with the configured account id. If they differ, the account delivers nothing (`StripeException.Kind.WRONG_ACCOUNT`); so a key file that was swapped with that of another company never delivers one company's Stripe account into another's ERPNext. If Stripe refuses the request, the account delivers nothing either: Bankbote does not deliver from a key whose account it cannot name.

**The mode of the key:** once the id matches, the run reads `GET /v1/balance` and takes `livemode` from it, which the Balance object documents as a boolean that is true when the object exists in live mode and false in test mode. With `bankbote.stripe.accounts[n].test-mode` false, the default, only `livemode: true` is accepted; with `true`, only `livemode: false`. Either mismatch delivers nothing (`StripeException.Kind.WRONG_MODE`), also a key of live mode under `test-mode: true`, and so does an answer without `livemode` as true or false (`INVALID_ANSWER`); after a refusal, no balance transaction is read. So a key of test mode or of a sandbox that answers with the configured id never delivers test data as Bank Transactions. Nothing else of the balance is read: its amounts are not kept, logged or put into a message. The same budget for HTTP 429 covers both requests of the check.

`GET /v1/account` without an id is **not on the pages read**: the reference shows `GET /v1/accounts/{id}` (Retrieve account, permission `connected_account_read` in the Permissions reference), and the Permissions reference has no row for `/v1/account`. In the observed account the endpoint exists and answers with the account of the key: with a restricted key that had only Balance on Read, it answered HTTP 403 with the code `more_permissions_required`, and the message named Accounts Read (`connected_account_read`), the permission the reference gives for `GET /v1/accounts/{id}`; with that permission set, it answered HTTP 200, and `id` was the account id of the key. So the check works with a restricted key, and the key needs this second permission for it. This is known from one account; a key that may not read its account delivers nothing, and the message of Bankbote says `HTTP 403 … to v1/account`.

## Reading balance transactions

`GET /v1/balance_transactions` with `limit=100` (the largest value), `created[gte]` and `created[lt]` in seconds since 1970 for the window from the start of the first local day until now, and, with `source-details`, `expand[]=data.source` (List balance transactions; Expanding responses: a list expands with the prefix `data.`, up to four levels deep).

**Pages:** the answer is `{object: "list", data: […], has_more: …}`, sorted with the most recent balance transaction first. While `has_more` is true, the next request names the id of the last object as `starting_after` (Pagination). The client refuses a page that is no list, that holds more than 100 objects, that promises more without an object to continue from, or that leads to a cursor it has already used. An id that appears twice in a reading counts once.

**What is counted and not delivered:** an object whose `created` lies outside the range although Stripe filters by it (`outside window`), and an object of another balance than `payments`.

**Fields read** (Balance transaction object): `id`, `created`, `available_on`, `currency`, `amount`, `fee`, `net`, `type`, `reporting_category`, `status`, `balance_type`, `description`, `exchange_rate`, `source`, `fee_details[].amount`, `.currency`, `.type`, `.description`. Read strictly, so that a record that does not hold them is unreadable: `id`, `created`, `currency`, `amount`, `fee`, `net`, `type`, `status`, `balance_type` and the currency of a fee. Everything else only fills texts and never refuses a record.

**`amount`** is the gross amount in the smallest unit of the currency, positive for funds charged to another party and negative for funds sent to one. **`fee`** is positive when Stripe charges it. **`net`** is the effect on the balance, `amount - fee`.

**`exchange_rate`:** a charge in another currency than the one the account settles in is converted by Stripe; the balance transaction then is in the settlement currency, with `amount` after the conversion and the rate in `exchange_rate`. Bankbote delivers the balance transaction as it is, in its own currency, and writes the rate into the description. The original amount and currency are on the object behind it and are not delivered.

**Types and categories:** `type` has about fifty values (Balance transaction object); `reporting_category` groups them for accounting (Reporting categories: `charge` and `payment` are `charge`, `refund` and `payment_refund` are `refund`, `payout_cancel` and `payout_failure` are `payout_reversal`, `stripe_fee` is `fee`; `adjustment` is split into disputes, dispute reversals and failed refunds). The type is `transaction_type` of the row, the category a line of the description; a rule in ERPNext can key on either.

**Cost of the expansion:** no further request. Stripe notes that deep expansions on many list requests can make the answers slower; `data.source` is one level below the list.

## Payouts

A payout is a balance transaction of type `payout` with a negative `amount`; a payout that fails or is cancelled comes back as a balance transaction of type `payout_failure` or `payout_cancel` (Balance transaction types; Payout object, `failure_balance_transaction`: the balance transaction that reverses the first one and returns the funds to the balance). Both are rows, so a failed payout is an outflow and a later inflow of the Stripe account, and the bank account shows nothing or a returned amount.

The payout object behind it, with `source-details`, gives three lines of the description: `arrival_date`, the day the payout is expected at the bank; `statement_descriptor`, further text that appears on the bank statement; and `trace_id`, a value from the receiving bank with which a payout can be traced there. The same page warns that a payout that fails can first show as `paid`.

For automatic payouts, Stripe can list the balance transactions a payout pays out (`payout=<id>` on the list; Payout reconciliation). Bankbote does not use this, see [Ideas](#ideas-not-built).

## Reading balances

Bankbote reads `GET /v1/balance` in every run for `livemode` only, see [The account of a key](#the-account-of-a-key); it reads none of the amounts, see [Balance check](#balance-check).

## Errors and limits

**Errors** (Errors): the body is `{"error": {"type", "code", "message", …}}`. HTTP 401 means no valid API key, 403 a key without the permission for the request, 429 too many requests in too short a time, 5xx an error at Stripe. A message of Bankbote names the masked account, the HTTP status, `type` and `code` when they are plain names, the path and Stripe's id of the request (`Request-Id`, `req_…`), with which Stripe's request log finds it. It never carries `message`, which can repeat parts of a request.

| Answer | Kind | Consequence |
|---|---|---|
| HTTP 401 | `AUTHENTICATION` | the account is not read in this run |
| HTTP 403 | `NOT_PERMITTED` | the same; the message names the path the key may not read |
| HTTP 429 beyond `rate-limit-wait` | `RATE_LIMITED` | the same |
| another HTTP 4xx | `REFUSED` | the same |
| HTTP 3xx, 5xx, no answer, an interrupted wait | `UNAVAILABLE` | the same |
| an answer that is no JSON object, no page of a list, a balance without `livemode`, more than 1,000 pages, or larger than 32 MiB | `INVALID_ANSWER` | the same |
| the key belongs to another account | `WRONG_ACCOUNT` | the same |
| the key is of another mode than `test-mode` says | `WRONG_MODE` | the same |

**Rate limits** (Rate limits): 100 requests per second in live mode and 25 in a sandbox, and 25 per second per endpoint; beyond that HTTP 429, with the header `Stripe-Rate-Limited-Reason`. Stripe recommends an exponential backoff with jitter and documents no `Retry-After`. The client sends one request at a time, honours `Retry-After` should Stripe send it, and otherwise doubles its wait from one second; it adds no jitter, because it never sends two requests at once. A run of 14 days reads one page per 100 balance transactions and two requests for the account and the mode of its key.

**Read allocation:** the same page names an allocation of read requests per account: 500 per transaction of the account over 30 days, and at least 10,000 a month. An hourly run uses about 2,200 requests a month for a small account.

## The fake server

`testing/FakeStripe` answers as the pages above describe: the key as the user of HTTP Basic, otherwise HTTP 401; `GET /v1/account`; `GET /v1/balance` with `livemode` true unless a test switches it; the list with `created[gte]`, `created[lt]`, `limit`, `starting_after` and `expand[]=data.source`, newest first, with `has_more`; Stripe's error object with a `Request-Id`. `testing/StripeFront` serves several accounts at one address, each by its key, as Stripe does. Everything in it is invented, also the code of its HTTP 403 (`permission_denied`): the observed account answered a missing permission with the code `more_permissions_required`. Bankbote decides by the HTTP status and only repeats the code in its message.

## Decisions

| Decision | Reason |
|---|---|
| The key is `STRIPE:<account id without acct_, upper case>:<currency>` | the form of the PayPal key within what an account number and *Bank Account No* hold |
| The account id is required and checked in every run | a swapped key file must not deliver into another company's ERPNext |
| The mode of the key is checked in every run against `test-mode`, from `livemode` of the balance | a key of test mode or of a sandbox that answers with the configured id must not deliver test data as Bank Transactions; Stripe's answer says the mode, while the prefix of a key is not read |
| A currency whose minor unit is not known is refused | a guessed number of decimals can be off by a power of ten |
| At most 1,000 pages per reading | a reading is complete or refused; a part of it would leave rows out without a sign |
| One gross row and one fee row per balance transaction | as the PayPal source; the two sum to `net`, and a rule on the type does not book the fee as the payment |
| The booking date is the day of `created` | the day the payment was made; it never changes, unlike availability |
| Pending balance transactions are delivered | Stripe reverses with a new balance transaction; waiting for `available` can outlast the window |
| No balance check | Stripe has no balance at an earlier time; a check that proves nothing is not offered |
| `source-details` is off by default | the least permissions of the key (`balance_read` for the balance transactions and the mode, `connected_account_read` for the check of the account) are enough without it, and nothing personal is fetched |
| A missing permission fails the reading instead of leaving texts out | a row is never changed later, so rows delivered without the texts would keep lacking them without a sign |
| No list of types | every movement of the balance belongs to the account; a new type must not go missing |

## Observed in a real account

`StripeClient` and `StripeSource`, built as `BankboteConfiguration` builds them, read one real live account on 2026-12-27 with a restricted key, and the answers of the API were looked at beside it, read-only: counts and yes/no only, no contents. Afterwards the same window was delivered into an ERPNext 16 in a container, the site the suite `erpnextTest` starts, which held nothing else and was removed after the run. The account is a German one whose only currency is the euro; the requests named the pinned version `2026-12-16.endive`. These are observations of one account on one day, not rules of Stripe; where the documentation says something else or nothing, both are named.

- **The account of the key:** `GET /v1/account` without an id exists. With a key that had only Balance on Read, it answered HTTP 403 with the code `more_permissions_required`, and the message named the missing permission as Accounts Read (`connected_account_read`). With that permission on Read, it answered HTTP 200, and `id` was the account id of the key.
- **Balance on Read alone** was enough for `GET /v1/balance_transactions` and for `GET /v1/balance`, from which Bankbote reads `livemode`.
- **The expansion:** `GET /v1/balance_transactions` with `expand[]=data.source` answered HTTP 403 `more_permissions_required` while the key had Balance, Charges, Disputes and Payouts on Read; the message named Balance Transaction Sources Read (`balance_transaction_source_read`). With that permission added, it answered HTTP 200. Charges, Disputes and Payouts stayed on Read the whole time; whether the expansion needs them was not tried.
- **The newest 100 balance transactions** were 28 of type `payment`, 20 of type `payout` and 52 of type `stripe_fee`, and of no other type. All had the `balance_type` `payments` and the one currency; 97 had the `status` `available` and 3 `pending`. `net` was `amount - fee` on all 100. `reporting_category` was `charge` for the payments and `fee` for the `stripe_fee` rows, as Reporting categories says, and `payout` for the payouts.
- **The 28 payments** each had a fee, with entries of the type `stripe_fee` only in `fee_details`. The id in `source` began with `py_`, not with `ch_`; expanded, it was an object `charge`, paid by SEPA Direct Debit (`payment_method_details.type` was `sepa_debit`), with `customer`, `billing_details`, `payment_intent`, `description` and `receipt_email` filled. `statement_descriptor` was filled on 6 of the 28. The charge carried no field that names an invoice, as [the description of a row](#the-description-of-a-row) assumes.
- **The 52 `stripe_fee` rows** had `source` null, also when expanded, a `fee` of 0 and no `fee_details`. They were fees of Stripe products, described in `description`.
- **The 20 payouts** had no fee. Expanded, `source` was an object `payout` with `arrival_date`, `automatic`, `destination`, `reconciliation_status`, `trace_id` and `description` filled.
- **The source over a window of 14 days,** in the time zone `Europe/Berlin`, once without and once with `source-details`, returned 27 rows each time, and no two rows shared an id: 6 gross rows of payments, their 6 fee rows, 4 payouts and 11 `stripe_fee` rows. The payments were inflows; the fee rows, the payouts and the `stripe_fee` rows were outflows. No record was unreadable, none was pending in that window, and no row was booked before the start of the window; the balance was `not checked`.
- **Without `source-details`,** every one of the 27 rows had a description, and none had a name or an account of a counterparty. **With it,** the 6 payments carried the name and the account of the counterparty, and the longest description had 297 characters.
- **The delivery** of the same 14 days into the ERPNext in a container, with one bank account without IBAN whose *Bank Account No* was `STRIPE:<ACCOUNT-ID>:EUR` and a service user with only the permissions of [Operation](operation.md#the-service-user-in-erpnext): the first run reported `delivered 27`, a second run `delivered 0, existing 27`, and a third run with `source-details` switched off `delivered 0, existing 27` again. ERPNext then held 27 submitted Bank Transactions in EUR with the status Unreconciled: the 6 payments as deposits, their 6 fee rows, the 4 payouts and the 11 `stripe_fee` rows as withdrawals. Deposits less withdrawals were the sum of `net` that Stripe's list gave for the same window, which had 21 balance transactions, 6 of them with a fee. The 6 payments had *Bank Party Name* filled and an id beginning with `cus_` in *Bank Party Account Number*; no row had a *Bank Party IBAN*.

**Where this goes beyond the documentation:** the pages read show neither `GET /v1/account` without an id nor a permission for it, and they name the permission of an expansion for application fees only. Both are now known for one key of one account, see [Keys and permissions](#keys-and-permissions). That the object behind a `payment` is a charge whose id begins with `py_` changes nothing for Bankbote, which does not read the form of an id.

## Not checked against a real Stripe account

What the one observed account and the one delivery did not show. Each item is an assumption of the code or of this page.

- **Delivery into an ERPNext that is used for accounting.** The one delivery went into a site that held nothing else: **ERPNext's party matching** through the customer id in *Bank Account No*, the reconciliation of a payment with an invoice and of a payout with the inflow at the bank, and the checks of the [checklist](#checklist-before-the-first-real-run) that follow a payment or a payout over days are open.
- **Refunds, disputes and their reversals, failed and cancelled payouts, and every type other than `payment`, `payout` and `stripe_fee`:** none occurred. The fields read from the objects of a refund and a dispute (`charge`) are not on the pages read; the fields of a charge and a payout were read on the pages above and were filled in the observed account, `trace_id.value` only by its description.
- **Payments other than SEPA Direct Debit,** such as a card payment of type `charge` with an id `ch_…`.
- **Other currencies:** a converted charge with `exchange_rate`, an account with several currencies, amounts in zero-decimal currencies and the special cases of ISK, HUF and TWD, which Stripe gives with two decimals. **That `fee` and `fee_details` are in the currency of the balance transaction** was seen for one currency only; a fee detail in another currency makes the record unreadable.
- **A sandbox and test mode** and their keys (`rk_test_…`). That `GET /v1/balance` answers `livemode` is taken from the API reference (Balance object) and was not seen against a key of test mode or of a sandbox; the observed run used a key of live mode. The pages read do not say which account id `GET /v1/account` answers with for a key of test mode or of a sandbox.
- **Permissions beyond the observed key:** whether an expansion needs the read permission of the objects beside `balance_transaction_source_read`, whether Stripe asks the same of every account and every version, and what the objects of further kinds need (application fees are the one documented case).
- **Whether a balance transaction ever changes** after its creation, in `amount`, `fee` or `created`, for example while it is pending. The identifier holds the amount: a changed amount would deliver a second row beside the first. `status` and `available_on` may change freely. The pending balance transactions that were seen were not followed until they became available.
- **What Stripe writes into `description`** of a balance transaction for a payment of an invoice of Stripe Billing, and whether a bookkeeper can tell the invoice from it.
- **The text of a payout on the bank statement** and whether the bank receives exactly the `amount` of the payout, also for an instant payout with a fee.
- **The header `Request-Id`** of an answer, which is not on the pages read.
- **Balance transactions of other balances** (`issuing` and the others) and whether a balance transaction without `balance_type` occurs under the pinned version.
- **More than one page:** the window that was read fit into one page, so `has_more` and `starting_after` have only run against the fake server. **The order within one second** and pages while new balance transactions arrive: the cursor names an id, so a new object should not shift a page.
- **Rate limits:** HTTP 429 and what Stripe sends with it have only run against the fake server.

## Ideas, not built

- **A check through the payouts.** For an automatic payout whose `reconciliation_status` is `completed`, `GET /v1/balance_transactions?payout=<id>` lists what it pays out; their `net` must sum to the payout. This would show a balance transaction the window did not return. It costs one list per payout and the permission `payout_read`.
- **The invoice of a payment.** `GET /v1/invoice_payments` lists invoice payments by `created`, each with its invoice and its payment intent; one further list per run, joined by the payment intent of the charge, would name the invoice (and, with the invoice, its number) without one request per row. It needs `source-details` and further permissions.
- **A balance summary.** Stripe's financial reports give a starting and an ending balance for a period; they are created by a request that writes, which a read-only key cannot send.
