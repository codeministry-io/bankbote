# Qonto

Bankbote can read the bank accounts of **Qonto organizations** directly through Qonto's Business API, without a Hibiscus Server in between. Each organization is a source of its own; its accounts are accounts with an IBAN and go to ERPNext exactly like the accounts of a Hibiscus Server.

> **The Qonto source has run against one real Qonto organization, on 2026-12-27.** What that run showed is listed under [Observed in a real organization](#observed-in-a-real-organization): observations of one organization on one day, not rules of Qonto. Everything else follows Qonto's documentation, and the tests run against the fake server `FakeQonto`, which answers as that documentation says. What no real account has shown yet is listed under [Not checked against a real Qonto account](#not-checked-against-a-real-qonto-account), above all a completed transaction that Qonto changes or reverses after Bankbote delivered it. Before the first run with an organization of your own, go through the [checklist](#checklist-before-the-first-real-run) against a copy of the ERPNext site.

## Configuration

One entry under `bankbote.qonto.organizations` per organization at Qonto, with a name of your choice and the two parts of the organization's API key as files. The keys and their checks: [Configuration](configuration.md#qonto).

```yaml
bankbote:
  qonto:
    organizations:
      - name: unternehmen-a
        login-file: /run/secrets/qonto-a/login
        secret-key-file: /run/secrets/qonto-a/secret-key
      - name: unternehmen-b
        login-file: /run/secrets/qonto-b/login
        secret-key-file: /run/secrets/qonto-b/secret-key
  accounts:
    - iban: DE17123456780000000001
      qonto: unternehmen-a
      target: unternehmen-a
    - iban: DE87123456780000000002
      qonto: unternehmen-b
      target: unternehmen-b
    - iban: DE60123456780000000003   # without qonto: an account at Hibiscus Server
      target: unternehmen-a
```

- **The API key** is the pair of *login* and *secret key* that Qonto shows in the web app in the settings under *Integrations and Partnerships*, *API key*. Write each into a file with one line. The key reads everything of the organization that the API offers; Bankbote calls two endpoints with `GET` and nothing else, see [Reading](#reading-accounts).
- **An account** names its IBAN and, with `qonto`, the organization that holds it. An account with `qonto` belongs to exactly that organization, an account with an IBAN and without `qonto` to Hibiscus Server. Bankbote delivers an account only from the source the configuration gives it to, and a source that cannot be read holds back only its own accounts. Every organization needs at least one account, and `qonto` must name a configured organization, see [Configuration](configuration.md#accounts).
- **A source is called** `qonto-<name>` in the log, the report and the health output, for example `qonto-unternehmen-a`. The name is yours; nothing Qonto says about the organization is shown.
- **Without Hibiscus Server:** Bankbote starts with `bankbote.qonto` alone. There are then no statements (`bankbote.statements` needs `bankbote.hibiscus`) and no notifications, so the schedule and `POST /run` start the runs.

## Setting up in ERPNext

In ERPNext, nothing differs from an account of a bank behind Hibiscus Server: the company's ERPNext needs a **Bank Account** with the IBAN of the Qonto account, marked as a company account, with a ledger account in euros. Bankbote finds it through the IBAN. See [Operation](operation.md#qonto).

## Fields in ERPNext

Every completed transaction of Qonto becomes one submitted Bank Transaction.

| Field in ERPNext | From Qonto | Remark |
|---|---|---|
| `date` | `settled_at` | the day in `bankbote.time-zone` |
| `deposit` / `withdrawal` | `amount_cents`, `side` | the cents as an exact decimal number with the decimals of the currency; `credit` is a deposit, `debit` a withdrawal. The floating-point `amount` is never read |
| `currency` | `currency` of the bank account | a transaction in another currency than its account is not delivered |
| `description` | `reference`, `note`, `operation_type`, and for a payment in another currency `local_amount_cents` with `local_currency` | one per line, without empty and repeated lines. A payment whose `local_currency` is not the currency of the account gets a last line `Original amount: 12.34 USD`, the cents as an exact decimal number with the decimals of that currency. A card payment without reference and note thus reads `card` and, below it, the original amount. The line is left out, and the row still delivered, when `local_amount_cents` is missing or no whole number of zero or more, or `local_currency` is missing or no ISO 4217 code with fixed decimals. The floating-point `local_amount` is never read |
| `reference_number` | `transaction_id` | Qonto's readable id of the transaction, such as `example-gmbh-1234-1-transaction-42`; left empty when longer than 140 characters |
| `transaction_type` | `operation_type` | such as `transfer`, `income`, `card`, `direct_debit`; cut to 50 characters like every type |
| `bank_party_name` | `label` | the counterparty as Qonto names it |
| `bank_party_iban` | `counterparty_account_number` of `transfer`, `income`, `swift_income`, `direct_debit` or `direct_debit_collection` | only when `counterparty_account_number_format` is `IBAN` |
| `transaction_id` | `id` | not the id itself: the fixed id of Bankbote, of kind `p`, computed from the IBAN, the day of `created_at` in UTC, the amount and Qonto's `id`, see [Architecture](architecture.md) |

Not delivered: the value date (Qonto names none), the structured bank data of the Bankbote app (end-to-end reference, mandate reference, creditor id, codes; see [below](#structured-bank-data)), attachments, labels, VAT amounts, categories, the card and the person who initiated the transaction.

### Structured bank data

The app's fields stay empty for a Qonto row. Qonto's `direct_debit` object carries `unique_mandate_reference`, but the example in the documentation shows a value there that has the form of a creditor identifier, and no field is documented for the end-to-end reference. Bankbote invents nothing: until a real account shows what the fields hold, none of them is transferred.

### Which day identifies a transaction

The fixed `transaction_id` uses the UTC day of `created_at`, not the booking date: `created_at` is set once, while `settled_at` exists only for a completed transaction and is not documented to stay the same. The booking date in ERPNext is still the day of `settled_at`.

## What is delivered and what is not

| Status at Qonto | Bankbote |
|---|---|
| `completed` | delivered, by `settled_at` within the window |
| `pending` | counted as `pending` in the report, never delivered; delivered by a later run once it is completed |
| `declined` | counted as `denied`, never delivered |
| `reversed` | counted as `releases` in the report, never delivered, and never a failure of the account |

Qonto's documentation describes `reversed` as "a transaction that has been reversed after being completed" and says that `settled_at` "can be `null`" for transactions that are not completed, "(i.e. `pending`, `reversed` and `declined`)" ([List transactions](https://docs.qonto.com/api-reference/business-api/transactions-statements/transactions/list-transactions), retrieved 2026-12-27). It does not say whether a reversal also produces a row of its own. In the one real organization observed, every reversed row was a card payment that had never been booked, see [Observed in a real organization](#observed-in-a-real-organization); this is why a reversed row is counted beside the holds and releases and nothing more.

**What Bankbote notices only through the balance check:** a transaction that was completed, delivered by Bankbote and reversed by Qonto afterwards. Read by the documentation's wording, that can happen; no real data has shown it. Bankbote never changes or cancels a Bank Transaction it delivered, so that Bank Transaction would stay in ERPNext. It would show in the bank reconciliation as a difference between the balance in ERPNext and the balance at Qonto, and a person would have to cancel it there. The [balance check](#balance-check) reports it as `balance differs` for as long as the place lies in the window, without saying which transaction it is.

A transaction that cannot be read safely is never delivered and counts as `failed`: no `id` that is a UUID, another `bank_account_id` than the account asked for, no readable `settled_at` or `created_at`, `amount_cents` that is not a whole number of zero or more, a `side` that is neither `credit` nor `debit`, or another currency than the account. The log names it by its position in the answer and the reason, never by an id or a content.

## Balance check

Qonto gives every completed transaction the balance of the account after it, `settled_balance_cents`. For each account, Bankbote compares these balances along the completed transactions of the window, in the order of `settled_at`:

```text
settled_balance_cents of the transaction before
  + amount_cents of the transaction (credit) or - amount_cents (debit)
  = settled_balance_cents of the transaction ?
```

The result appears per account in the report, the log and the health output as `balance`:

- `matches`: every comparison held.
- `differs`: at least one did not. With `bankbote.qonto.balance-check: enforce` (the default), the run is then not successful (health `DOWN`), but keeps no backfill open and still delivers everything; with `report`, it only appears in the report.
- `not checked`: there was nothing to compare (no or one completed transaction in the window), a completed transaction of the window carries no `settled_balance_cents` that is a whole number, a completed transaction of the window cannot be read, or the check is `off`. Like every `not checked`, this leaves the run successful even with `enforce`.

Amounts and balances appear nowhere, only the result.

How the edges are handled:

- **The first transaction of the window** has none before it. It starts the chain and is not compared; Bankbote asks for no transaction before the window.
- **Transactions settled at the same instant** have no order among themselves. They are compared as a group: it holds when the balances before and after its transactions can form one chain that starts at the balance before the group. Every transaction of the group must be part of that one chain: transactions that only cancel each other out, such as a credit and a debit of the same amount between two balances that do not connect to the chain, are a break, and so is a single transaction of amount zero whose balance is not the one before it. The order in which Qonto lists them never causes a break. A group at the very start of the window is compared within itself.
- **A transaction without `settled_balance_cents`** (missing, `null` or no whole number; the documentation says the balance "might be empty" for an external transaction) is delivered as always, and the account is `not checked` in that run. The value may be negative.
- **After a break**, the chain starts again at the next transaction; the account stays `differs` for that run.
- **The end of the chain is not compared with `balance_cents` of the account.** The account is read in another request than its transactions, so a transaction settled in between would differ without anything being wrong.
- **The balance is read from the cents**, never from the floating-point `settled_balance`.

**What the check can show and what it cannot:** a break means that a completed transaction is missing between two listed ones or that an amount or a balance was changed, for example a transaction that Qonto took back after it was completed and after Bankbote delivered it. The check does not say which transaction, and it does not notice a transaction missing before the first or after the last one of the window. It does not notice what is missing in ERPNext although it was read: the counters show that. The message stays for as long as the break lies in the window. **If the check differs although nothing is missing in ERPNext, set `balance-check` to `report`** and report it in the issue tracker, without amounts.

In one real organization, the chain held over the whole history of an account, see [Observed in a real organization](#observed-in-a-real-organization).

## Limits and errors of the source

- **Window:** every run reads from the start of the first day of the window (`lookback-days`, or `backfill-from`) in `bankbote.time-zone` until now: completed transactions by `settled_at`, the others by `updated_at`.
- **Ten thousand transactions per search.** Qonto lists at most 10,000 transactions per search. Bankbote never asks beyond them: when the count of a range reaches 10,000 (`total_count` of 10,000 or more, or the 100 pages that 10,000 fill), it halves the range, down to one minute. A count of exactly 10,000 is treated like a larger one, because the documentation does not say whether `total_count` stops at 10,000 for a larger result; if it did, reading the 10,000 would silently leave out the rest. A minute whose count still reaches 10,000 fails the account (`holds more than the 10000 transactions it lists, even in the shortest range Bankbote asks for`). The search for pending, declined and reversed transactions is not split; a count there that reaches 10,000 fails the account the same way.
- **A list that changes while it is read** (another total on a later page) fails the account for this run rather than risk a transaction that slipped between two pages.
- **Rate limit:** on HTTP 429, Bankbote waits one second, then twice as long each time, for at most `rate-limit-wait` per call; on HTTP 503 with `Retry-After` in seconds, it waits that long, within the same limit. After that the call fails.
- **A refused key** (HTTP 401 or 403) fails the organization: `Qonto for organization unternehmen-b refused the login and secret key (HTTP 401)`. Qonto throttles an address after 200 refused requests in an hour; Bankbote makes one request per run and organization in that case.
- **Other answers** (HTTP 5xx, a redirect, an answer that is no JSON object or larger than 16 MiB, a list that does not match its own counts) fail the organization or the account with the HTTP status and Qonto's error code, never with a text of the answer.
- **An organization that cannot be read fails only its own accounts** (`the source qonto-unternehmen-b could not be read in this run`). Hibiscus Server, PayPal and the other organizations deliver in the same run, and the other way round: without Hibiscus Server, the accounts at Qonto still arrive. The run is unsuccessful and is repeated once, see [Operation](operation.md#a-source-fails).
- **An account that the organization does not list** (closed long ago, a wrong IBAN, the IBAN of another organization, a masked IBAN) is unsuccessful in every run: `the source qonto-unternehmen-b has no account with this IBAN`, on the line of the account with its masked IBAN. It is never silently empty.
- **An account that another source lists too.** Bankbote delivers an account only from the source it belongs to. When Hibiscus Server lists an IBAN that the configuration gives to an organization, or an organization lists an IBAN of Hibiscus Server or of another organization, that other account is never delivered; it appears in the report as unmapped at the source that listed it (`account DE87…0002 (id 7 at the source hibiscus) is mapped to no target`). Moving an account from one source to the other later delivers its transactions of the window a second time, since each source computes the fixed `transaction_id` its own way: move an account only together with a look at the window, or keep it where it is.
- **A masked IBAN.** Until Qonto has verified an organization, it masks the IBANs of its accounts with `X`. Such an account has no IBAN Bankbote can use: it is listed as unmapped without a key, and the source carries the note `1 account(s) have no valid IBAN and are not delivered; Qonto masks the IBAN until the organization is verified`. The configured account then fails as one the organization does not list.
- **Closed accounts.** Qonto keeps a closed bank account in its list, with the status `closed`. A closed account that `bankbote.accounts` gives to the organization is read like an active one, so that the last transactions before closing still arrive. A closed account that the configuration does not name is left out: it is not reported as unmapped in every run, and the source carries the note `1 closed account(s) that bankbote.accounts does not name are not read`. An account with another status, or none, counts as not closed. **External accounts** that an organization connected to Qonto are not asked for and never read.
- **Balance check:** see [Balance check](#balance-check).
- **The sandbox is not supported.** Qonto's sandbox needs an additional header with a staging token, which Bankbote does not send.

## Checklist before the first real run

1. Use a copy of the ERPNext site, not the productive one.
2. Configure one organization and one account, `lookback-days` small, and start a run.
3. Compare, for a week of transactions, each Bank Transaction with Qonto's own list: date, amount and direction, counterparty, IBAN of the counterparty, description, reference.
4. Check the report: `found` against Qonto's count of completed transactions in the window, `pending`, `denied` and `releases` against Qonto's list of pending, declined and reversed ones, `outside window` zero or small.
5. Start a second run: it must deliver nothing (`delivered 0`, `existing` as many as before).
6. Compare what you see with [Observed in a real organization](#observed-in-a-real-organization), look at each item under [Not checked against a real Qonto account](#not-checked-against-a-real-qonto-account) with your data, and report what differs.

## Hosts and TLS

Bankbote talks to `https://thirdparty.qonto.com` and to no other host of Qonto; Qonto never calls Bankbote. The certificate is checked against the certificate authorities of the system, and its host name against the host Bankbote asked for. Another address needs `bankbote.qonto.certificate-authorities`, which is meant for tests and for a proxy with an authority of its own. Redirects are not followed. Every request carries `User-Agent: bankbote-connector`, because Qonto's troubleshooting page says that requests with the default user agent of some HTTP libraries are refused.

## Authentication

The header `Authorization: <login>:<secret-key>`, as it is, without a scheme and without Base64. Bankbote reads both files once at start, so a new key needs a restart. Neither value is ever in a log, a message or the health output.

## Reading accounts

`GET /v2/organization`, once per run. Bankbote reads `organization.bank_accounts[]` with `id`, `iban`, `currency`, `status` and `is_external_account`, and nothing else of the organization. External accounts are not requested (`include_external_accounts` is left at its default `false`); one that is listed anyway is skipped and counted in a note. An account is known inside Bankbote by its position in this list, never by Qonto's id.

## Reading transactions

`GET /v2/transactions` per account, with `bank_account_id`, `per_page=100` and `page` from 1:

- **Completed:** `status[]=completed`, `settled_at_from` and `settled_at_to`, `sort_by=settled_at:asc`.
- **The others:** `status[]=pending`, `status[]=declined`, `status[]=reversed`, `updated_at_from` and `updated_at_to`, `sort_by=updated_at:asc`.

The documentation does not say whether the bounds of a date filter belong to the range. Bankbote asks for one second more on each side and keeps only what lies in its own range, start included and end excluded; what it drops, it counts as `outside window`. Every page must carry `meta.total_count` and `meta.total_pages`, hold at most 100 transactions, and all pages together exactly `total_count` transactions.

## Errors and limits

| Answer | Bankbote |
|---|---|
| 401 `authorization_header_missing`, `authorization_token_invalid` | `refused the login and secret key (HTTP 401)` |
| 403 `forbidden` | `refused the request (HTTP 403)` |
| 422 `search_limit_reached`, or 10,000 or more in `total_count`, or 100 or more in `total_pages` | the range is halved, see above |
| 429 `too_many_requests` | wait and repeat within `rate-limit-wait` |
| 503 with `Retry-After` | wait and repeat within `rate-limit-wait`; without a readable `Retry-After`, a failure |
| other 4xx, such as 404 `not_found` for a bank account | `answered HTTP 404 not_found` |
| 3xx | `answered HTTP 302, a redirect, which Bankbote does not follow` |
| 5xx | `answered HTTP 500` with Qonto's error code when the answer names one |

Of an error, Bankbote shows the status and `errors[0].code` when it has the form of a code (lower case letters, digits and underscores); never `detail`, `source` or `trace_id`.

## The fake server

`testing/FakeQonto` serves both endpoints over HTTPS with the field names, parameters, defaults and errors of the pages below, and refuses what a real Qonto is documented to refuse. `testing/QontoFront` puts several organizations behind one address, chosen by the login. Its answers are checked against the documentation by hand; no schema validator is used. All of its data is invented.

## Evidence

Qonto's own documentation, retrieved on 2026-12-27:

| Page | What Bankbote takes from it |
|---|---|
| [API key](https://docs.qonto.com/guides/authentication/api-key) | the `Authorization` header of login and secret key, HTTP 401 for a wrong one |
| [Base URLs](https://docs.qonto.com/api-reference/business-api/introduction/base-urls) | the production host; the sandbox needs `X-Qonto-Staging-Token` |
| [Retrieve the authenticated organization and list bank accounts](https://docs.qonto.com/api-reference/business-api/organization-accounts/organizations/retrieve-the-authenticated-organization-and-list-bank-accounts) | `GET /v2/organization`, the fields of a bank account, `include_external_accounts`, the status `active` or `closed` |
| [List transactions](https://docs.qonto.com/api-reference/business-api/transactions-statements/transactions/list-transactions) | `GET /v2/transactions`, its parameters and defaults, the four statuses and what `reversed` means, `settled_at` only for a completed transaction, the limit of 10,000 with `search_limit_reached`, the errors 400, 401, 403, 404, 422 and 503 with `Retry-After`, the fields of a transaction and its nested objects, `local_amount_cents` and `local_currency`, `settled_balance_cents` and that it might be empty for an external transaction |
| [Pagination](https://docs.qonto.com/api-reference/business-api/introduction/pagination) | `page`, `per_page` and the fields of `meta` |
| [Errors](https://docs.qonto.com/api-reference/business-api/introduction/errors) | `errors[]` with `code`, `detail` and `source`, and `trace_id` |
| [Rate limits](https://docs.qonto.com/api-reference/business-api/introduction/rate-limits) | HTTP 429 `too_many_requests` without `Retry-After`, the advice to back off from one second, the throttling after 200 refused requests in an hour |
| [Troubleshooting](https://docs.qonto.com/faq-articles/api-questions/api-questions-troubleshooting) | masked IBANs until the organization is verified, refused default user agents |
| [Deprecated organization endpoints](https://docs.qonto.com/guides/migrations/deprecated-organization-endpoints) | `/v2/organization` is the endpoint that stays |

## Observed in a real organization

A native image built from this source ran against one real Qonto organization on 2026-12-27, and the answers of the API were looked at read-only: counts and yes/no only, no contents. These are observations of one organization on one day, not rules of Qonto; where the documentation says something else, both are named.

- Two runs of Bankbote delivered the completed transactions of the window once; the second run found them existing and delivered nothing. Accounts of a Hibiscus Server were delivered in the same runs.
- The IBANs of the bank accounts came complete, not masked.
- A closed bank account stayed in `bank_accounts` with the status `closed`, and its transactions could still be read.
- `settled_at_from` returned no row settled before the bound. Several `status[]` values and `updated_at_from` worked together, and so did the filter by `bank_account_id`. Without a status filter, the list held exactly the completed transactions.
- On every row, `id` was a UUID and `bank_account_id` was set; `amount_cents` was never negative; the `currency` of a row was the currency of its account. Every completed row carried `created_at`, `emitted_at` and `settled_at`.
- A card payment in a foreign currency carried the currency of the account in `currency` and `amount_cents`, and the original in `local_currency` and `local_amount_cents`.
- Over the whole history of one account, 1,247 completed rows ordered by `settled_at`: `settled_balance_cents` of every row was that of the row before plus or minus its `amount_cents`, without a single break, and that of the last row was `balance_cents` of the account. The [balance check](#balance-check) is based on this.
- The same history held 22 reversed rows. None was part of that chain of balances; none shared its `id` with a completed row; none had a `settled_at`; all were card debits. From `created_at` to the reversal it took between the same day and 168 days. The declined and pending rows were card debits without `settled_at` as well.
- A refund on a card appeared as a completed credit row of its own, with `operation_type` `card`.
- The answers carried the headers `x-ratelimit-limit`, `x-ratelimit-remaining` and `x-ratelimit-reset`.

**Where this differs from the documentation:** the documentation words `reversed` as "reversed after being completed". In this data, a reversed transaction was a card authorization that was released and never touched the booked balance. The data cannot show whether a transaction that was completed can become `reversed` as well; that stays unchecked, see below.

## Not checked against a real Qonto account

Each item is an assumption of the code. Where a test states it, the test is named.

- **Whether the upper bounds `settled_at_to` and `updated_at_to`, and the lower bound `updated_at_from`, belong to the range.** Bankbote works with both readings (`QontoClientTest.aRowSettledOutsideTheRangeIsCountedAndNotReturnedWhateverTheBoundsOfTheFilterMean`).
- **That a status change always sets `updated_at`**, as the documentation says ("any state change will trigger a bump of this timestamp"). If it did not, a pending transaction could go uncounted; a completed transaction would still be delivered.
- **A completed transaction that is reversed afterwards.** Whether it can happen, whether the row then keeps its `id`, and whether the money that came back is a row of its own. Bankbote only counts a reversed row (`QontoSourceTest.aReversedTransactionIsOnlyCountedAndNeverFailsTheAccount`) and would not notice that it had delivered it before, see [What is delivered and what is not](#what-is-delivered-and-what-is-not). Only the balance check shows it, and only if Qonto leaves the balances of the later transactions as they were (`QontoBesideHibiscusTest.aDeliveredTransactionThatQontoReversesIsABreakIfTheBalancesAfterItStayAsTheyWere`); if Qonto recomputed them, the chain would hold.
- **That `id`, `created_at` and `amount_cents` of a completed transaction never change.** The fixed `transaction_id` is computed from them; if one changed, the transaction would be delivered a second time.
- **That `settled_at` of a completed transaction does not change** and is never later than the moment the transaction first shows as completed by more than the window. A transaction that is completed today with a `settled_at` before the window would be missed.
- **That `amount_cents` is never negative in other organizations too**; a negative value is refused as unreadable.
- **That every transaction carries `bank_account_id` in other organizations too**; otherwise it is refused as unreadable.
- **That every account is in euros**, as the documentation says.
- **Masked IBANs:** their exact form, and that a masked IBAN never passes the check of an IBAN. The observed organization had none.
- **The body of an HTTP 403 and of errors in general**: only the status and a code of the documented form are used.
- **`counterparty_account_number_format`**: that the value for an IBAN is exactly `IBAN`. With another spelling, the IBAN of the counterparty stays empty.
- **`unique_mandate_reference` and other SEPA data**: not transferred, see [Structured bank data](#structured-bank-data).
- **How `total_count` behaves while new transactions arrive.** A total that changes between two pages fails the account for that run (`QontoClientTest.aListThatChangesWhileItIsReadFailsClosed`); on a very busy account this could happen often.
- **Whether the user agent of the Java HTTP client would be refused.** Bankbote sends its own.
- **The balance check on other accounts:** that `settled_balance_cents` is set on every completed transaction, that the chain holds where transactions share a `settled_at`, and what a break looks like in real data (`QontoBalanceChainTest`). No break has been seen.
- **Rate limits in practice**: 15 requests per second and organization are documented; Bankbote makes its requests one after another, does not count them and does not read the `x-ratelimit-*` headers. No request was limited in the observed runs.
- **More than 10,000 transactions in one search**: the halving of the range has only run against the fake server.
- **Whether `total_count` stops at 10,000** for a search with more transactions. The documentation does not say; this is why a count that reaches 10,000 already counts as too large and the range is halved (`QontoClientTest.aCountThatReachesTheLimitIsHalvedBecauseQontoMayStopCountingAtTenThousand`).
