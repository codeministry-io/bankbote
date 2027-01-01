# Configuration

Like any Spring Boot application, Bankbote reads its configuration from three sources, from the lowest to the highest:

1. from `/config/application.yaml` in the container. The image runs in the working directory `/`, and Spring loads `./config/application.yaml` of the working directory on its own, without an argument. The file is optional; if it is missing, Bankbote starts up to the configuration check and names what is missing;
2. from environment variables such as `BANKBOTE_LOOKBACK_DAYS=30`;
3. from `--bankbote.…=…` at start.

A higher source overrides a single key of a lower one. **Lists** such as `bankbote.targets` and `bankbote.accounts`, however, it overrides completely: Spring binds a list entirely from the highest source that names any of its entries, and does not merge. The IBAN or account number and the target of an account must therefore come from the same source; the simplest way is to put each list wholly in the file or wholly in environment variables:

```bash
BANKBOTE_ACCOUNTS_0_IBAN=DE17123456780000000001
BANKBOTE_ACCOUNTS_0_TARGET=unternehmen-a
BANKBOTE_ACCOUNTS_1_IBAN=DE60123456780000000003
BANKBOTE_ACCOUNTS_1_TARGET=unternehmen-b
```

Secrets never belong in the configuration, in environment variables or on the command line, but in files whose paths the configuration names.

## Check at start

`ConfigurationCheck` checks the whole configuration before Bankbote starts, reads every file with a secret and every certificate, and names every error at once:

```text
***************************
APPLICATION FAILED TO START
***************************

Description:

The configuration of Bankbote has 3 problem(s):
  - bankbote.targets: the name unternehmen-a is used 2 times
  - bankbote.accounts[0] (DE17…0001) is mapped to the unknown target unternehmen-x
  - bankbote.accounts: the account DE17…0001 is mapped 2 times

Action:

Correct the configuration under bankbote.*; every key is described in docs/configuration.md.
```

The messages name keys, paths and masked IBANs and account numbers, never the content of a file. Errors on the probe port and a set `management.server.*` are checked before the server is created, and therefore appear on their own, before the others.

## General

| Key | Default | Meaning and check |
|---|---|---|
| `bankbote.lookback-days` | `14` | how many days a run looks back, 1 to 9996. A window longer than the longest pause of Hibiscus Server misses nothing |
| `bankbote.backfill-from` | – | first booking date of every run after the start, until one of them has gone through completely (every source read, every target and every account without errors on the transactions; statements do not count), `YYYY-MM-DD`, not in the future. After that, `lookback-days` applies again. Remove it again after the backfill, otherwise every restart repeats it. See [Backfill](operation.md#backfill) |
| `bankbote.earliest-date` | – | first booking date that is delivered at all, as an ISO date such as `2027-01-01`. A transaction booked before it is never delivered, from any source, whatever `lookback-days` and `backfill-from` say; the report counts it as `before earliest date`. The day may lie in the future: until then nothing is delivered. For [statements](operation.md#electronic-statements) only its year counts: a statement whose path names an earlier year is not delivered and counted as `before earliest date`, one of the same or a later year is delivered, and one whose path names no year is delivered and counted as `without a year`. Without the key, every booking date and every statement is delivered. See [Operation](operation.md#earliest-date) |
| `bankbote.time-zone` | `Europe/Berlin` | time zone that decides which day today is, for the window and the schedule |
| `bankbote.schedule` | `0 0 * * * *` | schedule as a Spring cron expression (second, minute, hour, day, month, weekday), `-` for none |
| `bankbote.notify-delay` | `60s` | wait after a notification from Hibiscus Server, and before the single repetition of a run that could not read a source; not negative |

## Hibiscus Server

Without `bankbote.hibiscus`, Bankbote starts only if [PayPal](#paypal), [Qonto](#qonto) or [Stripe](#stripe) is configured; then there are no statements and no accounts with `account-number`, and every account with an IBAN names its organization with `qonto`.

| Key | Default | Meaning and check |
|---|---|---|
| `bankbote.hibiscus.url` | – | base address, such as `https://127.0.0.1:8080`. Only `https`, without user, query or fragment. A path is kept |
| `bankbote.hibiscus.certificate` | – | PEM file with exactly one certificate, that of the server. Bankbote trusts only this certificate and does not check the name in it |
| `bankbote.hibiscus.username` | `admin` | user name; Hibiscus Server accepts any except an empty one and checks only the password. Not empty |
| `bankbote.hibiscus.password-file` | – | file with the master password on one line; a line ending at the end is ignored |
| `bankbote.hibiscus.connect-timeout` | `10s` | timeout for establishing the connection, positive |
| `bankbote.hibiscus.request-timeout` | `120s` | timeout for a response, positive |

## PayPal

One merchant (`merchants[n]`) per business account at PayPal; each is a source of its own. What PayPal delivers and how it arrives in ERPNext: [PayPal](paypal.md). **The source has run against one real PayPal account so far.**

| Key | Default | Meaning and check |
|---|---|---|
| `bankbote.paypal.url` | `https://api-m.paypal.com` | address of PayPal; `https://api-m.sandbox.paypal.com` for the sandbox. Only `https`, without user, path, query or fragment. An address other than these two only with `certificate-authorities` |
| `bankbote.paypal.certificate-authorities` | – | PEM file with certificate authorities instead of those of the system, for example for a proxy with its own authority. Not needed for PayPal itself |
| `bankbote.paypal.merchants[n].merchant-id` | – | merchant id (payer ID) of the business account, 13 characters from `A`–`Z` without `I` and `O`, and `2`–`9`, as PayPal shows it in the account settings; unique. Every run checks that the balances belong to it and, if PayPal refuses the balances, that `account_number` of every transaction search response names it ([PayPal](paypal.md#the-merchant-id-without-balances)) |
| `bankbote.paypal.merchants[n].client-id-file` | – | file with the client ID of the account's REST app, one line |
| `bankbote.paypal.merchants[n].client-secret-file` | – | file with the secret of this app, one line |
| `bankbote.paypal.connect-timeout` | `10s` | timeout for establishing the connection, positive |
| `bankbote.paypal.request-timeout` | `60s` | timeout for a response, positive |
| `bankbote.paypal.rate-limit-wait` | `60s` | how long a call waits for PayPal in total on HTTP 429, not negative; after that, the fetch for the merchant ends for this run |
| `bankbote.paypal.balance-check` | `enforce` | balance check, see [PayPal](paypal.md#balance-check): `enforce` (a difference makes the run unsuccessful), `report` (only in the report) or `off`. If PayPal refuses the app the balances (HTTP 403 `NOT_AUTHORIZED`), every account of the merchant is `not checked`, with a note on the source; the run then stays successful even with `enforce`. Whether the app has the balances scope in its list does not matter, see [Scopes](paypal.md#scopes-and-the-app-at-paypal) |

A merchant without an account under `bankbote.accounts` prevents the start (`bankbote.paypal.merchants[0] (AB…MN) has no account in bankbote.accounts`). The merchants are a list like the targets and come wholly from one configuration source, for example as environment variables:

```bash
BANKBOTE_PAYPAL_MERCHANTS_0_MERCHANT_ID=AB2CDEFGH3JMN
BANKBOTE_PAYPAL_MERCHANTS_0_CLIENT_ID_FILE=/run/secrets/paypal-a/client-id
BANKBOTE_PAYPAL_MERCHANTS_0_CLIENT_SECRET_FILE=/run/secrets/paypal-a/client-secret
```

## Stripe

One entry (`accounts[n]`) per Stripe account; each is a source of its own. What Stripe delivers and how it arrives in ERPNext: [Stripe](stripe.md). **The source has read one real Stripe account and delivered it once, into an ERPNext set up only for that run**, see [Observed in a real account](stripe.md#observed-in-a-real-account).

| Key | Default | Meaning and check |
|---|---|---|
| `bankbote.stripe.url` | `https://api.stripe.com` | address of Stripe. Only `https`, without user, path, query or fragment. Another address only with `certificate-authorities` |
| `bankbote.stripe.certificate-authorities` | – | PEM file with certificate authorities instead of those of the system, for example for a proxy with its own authority. Not needed for Stripe itself |
| `bankbote.stripe.accounts[n].account-id` | – | id of the Stripe account, `acct_` and 1 to 19 letters and digits, as Stripe shows it in the account settings; unique, also without regard to case (`bankbote.stripe.accounts: the account 1A…k6 is configured 2 times`). Every run checks that the key belongs to this account, see [Stripe](stripe.md#the-account-of-a-key) |
| `bankbote.stripe.accounts[n].api-key-file` | – | file with the API key, one line; a restricted key that may read the balance and the account it belongs to ("Balance" and "Accounts" on Read), see [Keys and permissions](stripe.md#keys-and-permissions) |
| `bankbote.stripe.accounts[n].test-mode` | `false` | `false` expects a key of live mode, `true` a key of test mode or of a sandbox. Every run reads `livemode` of `GET /v1/balance` and delivers nothing from a key of the other mode, see [Stripe](stripe.md#the-account-of-a-key) |
| `bankbote.stripe.connect-timeout` | `10s` | timeout for establishing the connection, positive |
| `bankbote.stripe.request-timeout` | `60s` | timeout for a response, positive |
| `bankbote.stripe.rate-limit-wait` | `60s` | how long a call waits for Stripe in total on HTTP 429, not negative; after that, the fetch for the account ends for this run |
| `bankbote.stripe.source-details` | `false` | `true` asks Stripe for the object behind every balance transaction and adds customer, e-mail address, ids and, for a payout, arrival and bank reference to the description of a row, see [Stripe](stripe.md#the-description-of-a-row). No further request, but the key needs more permissions ("Balance Transaction Sources" on Read and, as far as is known, the read permission of every kind of object that occurs), see [Keys and permissions](stripe.md#keys-and-permissions); a missing one fails the reading |

There is no balance check for Stripe, see [Stripe](stripe.md#balance-check). A Stripe account without an account under `bankbote.accounts` prevents the start (`bankbote.stripe.accounts[0] (1A…k6) has no account in bankbote.accounts`). The accounts are a list like the targets and come wholly from one configuration source, for example as environment variables:

```bash
BANKBOTE_STRIPE_ACCOUNTS_0_ACCOUNT_ID=acct_1Ab2Cd3Ef4Gh5Jk6
BANKBOTE_STRIPE_ACCOUNTS_0_API_KEY_FILE=/run/secrets/stripe-a/api-key
```

## Targets

A target is the ERPNext installation of a company, a tenant.

| Key | Default | Meaning and check |
|---|---|---|
| `bankbote.targets[n].name` | – | name the accounts refer to. 1 to 63 lower-case letters, digits or hyphens, unique |
| `bankbote.targets[n].url` | – | address of the site, such as `https://erp.unternehmen-a.example.com`. `https`, without user, query or fragment. Two targets must not have the same address: an ERPNext with several companies is one target, to which the accounts of all its companies are mapped |
| `bankbote.targets[n].api-key-file` | – | file with the API key of the service user |
| `bankbote.targets[n].api-secret-file` | – | file with the API secret of the service user |
| `bankbote.targets[n].certificate-authorities` | – | PEM file with certificate authorities that Bankbote trusts for this target instead of those of the system, such as an own authority. The name in the certificate is checked |
| `bankbote.targets[n].allow-plain-http` | `false` | allow `http` instead of `https`, for a site in the same trusted network. Keys and transactions then travel unencrypted |
| `bankbote.targets[n].connect-timeout` | `10s` | timeout for establishing the connection, positive |
| `bankbote.targets[n].request-timeout` | `60s` | timeout for a response, positive. A slow target holds up only itself |
| `bankbote.targets[n].statement-mode` | `attachment` | how [statements](#statements) reach this target: `attachment` as a private file on the bank account, `document` as a "Bank Statement" document of the Bankbote app, see [Operation](operation.md#attachment-or-document). Case does not matter, just as for Spring, which compares only letters and digits. Any other value prevents the start (`bankbote.targets[0].statement-mode is neither attachment nor document: …`). Without `bankbote.statements.directory` it has no effect and causes no message. As an environment variable `BANKBOTE_TARGETS_0_STATEMENT_MODE=document`; the list of targets then comes wholly from environment variables, see above |

At least one target is required.

## Qonto

One organization (`organizations[n]`) per organization at Qonto; each is a source of its own, called `qonto-<name>`, whose bank accounts are the accounts under `bankbote.accounts` that name it with `qonto`. What Qonto delivers and how it arrives in ERPNext: [Qonto](qonto.md). The source has run against one real Qonto organization so far, see [Qonto](qonto.md#observed-in-a-real-organization).

| Key | Default | Meaning and check |
|---|---|---|
| `bankbote.qonto.url` | `https://thirdparty.qonto.com` | address of Qonto's Business API. Only `https`, without user, path, query or fragment. Another address needs `certificate-authorities` (`bankbote.qonto.url must be https://thirdparty.qonto.com unless bankbote.qonto.certificate-authorities is set`); Qonto's sandbox is not supported |
| `bankbote.qonto.certificate-authorities` | – | PEM file with certificate authorities instead of those of the system, for example for a proxy with its own authority. Not needed for Qonto itself |
| `bankbote.qonto.organizations[n].name` | – | the name of the organization in log, report and health output, 1 to 63 lowercase letters, digits or dashes, each only once. It is yours to choose and need not be the name of a target |
| `bankbote.qonto.organizations[n].login-file` | – | file with the login of the organization's API key, one line |
| `bankbote.qonto.organizations[n].secret-key-file` | – | file with the secret key of the API key, one line |
| `bankbote.qonto.connect-timeout` | `10s` | timeout for establishing the connection, positive |
| `bankbote.qonto.request-timeout` | `60s` | timeout for a response, positive |
| `bankbote.qonto.rate-limit-wait` | `60s` | how long a call waits for Qonto in total on HTTP 429 and on HTTP 503 with `Retry-After`, not negative; after that, the call fails for this run |
| `bankbote.qonto.balance-check` | `enforce` | balance check, see [Qonto](qonto.md#balance-check): `enforce` (a break in the balances makes the run unsuccessful), `report` (only in the report) or `off`. Everything is delivered in every mode |

`bankbote.qonto` without an organization prevents the start (`bankbote.qonto.organizations is empty`), and so does an organization that no account under `bankbote.accounts` names with `qonto` (`bankbote.qonto.organizations[1] (unternehmen-b) has no account in bankbote.accounts`). The organizations are a list like the targets and come as a whole either from the file or from environment variables:

```bash
BANKBOTE_QONTO_ORGANIZATIONS_0_NAME=unternehmen-a
BANKBOTE_QONTO_ORGANIZATIONS_0_LOGIN_FILE=/run/secrets/qonto-a/login
BANKBOTE_QONTO_ORGANIZATIONS_0_SECRET_KEY_FILE=/run/secrets/qonto-a/secret-key
```

## Accounts

An account is an account at Hibiscus Server, with its IBAN or, if it has none, with its account number, an account with an IBAN at a Qonto organization, one currency of a PayPal business account or one currency of a Stripe account. It has exactly one of `iban`, `account-number`, `paypal` and `stripe`. Bankbote delivers an account only from the source it names, and a source that cannot be read holds back only its own accounts.

| Key | Meaning and check |
|---|---|
| `bankbote.accounts[n].iban` | IBAN of the account, with or without spaces; must be valid. Without `qonto`, the account is one of Hibiscus Server and requires `bankbote.hibiscus` (`… is an account with IBAN, which needs bankbote.hibiscus`; with Qonto configured `… is an account with IBAN and without qonto, which needs bankbote.hibiscus`) |
| `bankbote.accounts[n].account-number` | instead of `iban`, for an account that the Hibiscus Server holds without an IBAN, such as a card account: its account number as the server names it (`kontonummer`), with or without spaces. At most 30 characters of `A`–`Z` and digits, without a colon, not an IBAN. Requires `bankbote.hibiscus` (`… is an account with account number, which needs bankbote.hibiscus`). In ERPNext, the same number is in the *Bank Account No* field (`bank_account_no`) of the bank account, see [Operation](operation.md#an-account-without-an-iban) |
| `bankbote.accounts[n].qonto` | only with `iban`: the name of the organization under `bankbote.qonto.organizations` that holds the account. An unknown name prevents the start (`… names an organization that bankbote.qonto.organizations does not configure`), and so does `qonto` on an account with `account-number` and on a PayPal or Stripe account (`bankbote.accounts[1].qonto belongs to an account with IBAN only`) |
| `bankbote.accounts[n].paypal` | instead of `iban` and `account-number`: the merchant id of a business account configured under `bankbote.paypal.merchants` |
| `bankbote.accounts[n].stripe` | instead of `iban` and `account-number`: the account id of a Stripe account configured under `bankbote.stripe.accounts` |
| `bankbote.accounts[n].currency` | only with `paypal` or `stripe`: the currency, ISO 4217 in upper case with a fixed number of decimal places, such as `EUR`. With `stripe`, only a currency whose minor unit Bankbote knows for Stripe: one of Stripe's zero-decimal currencies, ISK, or one with two decimals in ISO 4217, see [Stripe](stripe.md#limits-and-errors-of-the-source); any other prevents the start (`bankbote.accounts[3].currency names a currency whose minor unit Bankbote does not know for Stripe: LYD`) |
| `bankbote.accounts[n].target` | name of a configured target |

Each IBAN, each account number, each pair of merchant and currency and each pair of Stripe account and currency may appear only once, and not once per target either. For Bankbote, an account number is a secret like an IBAN: messages at start, log and health output show it only masked, a card number for example as `99…01`. At least one account is required. Accounts of Hibiscus Server or of a Qonto organization and currencies of a merchant that are missing here are delivered nowhere by Bankbote; they appear as unmapped in the report. In ERPNext, a PayPal account needs a bank account of the company without an IBAN, with `PAYPAL:<MERCHANT-ID>:<CURRENCY>` in the *Bank Account No* field (`bank_account_no`), see [PayPal](paypal.md#setting-up-in-erpnext). A Stripe account needs the same with `STRIPE:<ACCOUNT-ID>:<CURRENCY>`, the account id without `acct_`, see [Stripe](stripe.md#setting-up-in-erpnext); a currency of a Stripe account that is missing here is not reported as unmapped but named in a note of the source.

As environment variables, the whole list comes from them, accounts at Hibiscus Server with an IBAN or an account number, at Qonto, at PayPal and at Stripe together:

```bash
BANKBOTE_ACCOUNTS_0_IBAN=DE17123456780000000001
BANKBOTE_ACCOUNTS_0_TARGET=unternehmen-a
BANKBOTE_ACCOUNTS_1_PAYPAL=AB2CDEFGH3JMN
BANKBOTE_ACCOUNTS_1_CURRENCY=EUR
BANKBOTE_ACCOUNTS_1_TARGET=unternehmen-a
BANKBOTE_ACCOUNTS_2_IBAN=DE87123456780000000002
BANKBOTE_ACCOUNTS_2_QONTO=unternehmen-b
BANKBOTE_ACCOUNTS_2_TARGET=unternehmen-b
BANKBOTE_ACCOUNTS_3_STRIPE=acct_1Ab2Cd3Ef4Gh5Jk6
BANKBOTE_ACCOUNTS_3_CURRENCY=EUR
BANKBOTE_ACCOUNTS_3_TARGET=unternehmen-a
BANKBOTE_ACCOUNTS_4_ACCOUNT_NUMBER=9999123456780001
BANKBOTE_ACCOUNTS_4_TARGET=unternehmen-a
```

In the file:

```yaml
bankbote:
  accounts:
    - account-number: 9999 1234 5678 0001   # card account of A, without an IBAN
      target: unternehmen-a
```

## Statements

Without `bankbote.statements.directory`, Bankbote delivers no statements, and the log and the health output stay as they are. What is delivered and which permissions it needs in ERPNext: [Operation](operation.md#electronic-statements).

| Key | Environment variable | Default | Meaning and check |
|---|---|---|---|
| `bankbote.statements.directory` | `BANKBOTE_STATEMENTS_DIRECTORY` | – | the directory under which Hibiscus stores the statements, one folder per account with the IBAN as its name, such as the server's mounted folder `/data/hibiscus/kontoauszuege`. Must be a readable directory. Turns statements on |
| `bankbote.statements.folder` | `BANKBOTE_STATEMENTS_FOLDER` | `Home/Kontoauszüge` | the folder in the ERPNext File Manager that the files go into. `Home` or a folder below it, without empty levels, `.` or `..`. If it is missing, Bankbote creates it. Applies only to targets with `statement-mode: attachment`; for a target with `document`, Bankbote creates no folder and asks for none |
| `bankbote.statements.max-size` | `BANKBOTE_STATEMENTS_MAX_SIZE` | `20MB` | the largest file Bankbote delivers, such as `20MB` or `500KB`; 1 B to 100 MB. Larger ones count as failed. ERPNext's own limit is 25 MB without a setting of its own |
| `bankbote.statements.extensions` | `BANKBOTE_STATEMENTS_EXTENSIONS` | `pdf` | the extensions of the files Bankbote delivers, without a dot, as a list or separated by commas, such as `pdf,xml`; letters and digits, regardless of case. Others count as skipped |

```yaml
bankbote:
  statements:
    directory: /statements
    folder: Home/Kontoauszüge
    max-size: 20MB
    extensions: [pdf]
```

If only `folder`, `max-size` or `extensions` is set, but not `directory`, Bankbote does not start (`bankbote.statements.directory is missing`).

## Example with two targets

```yaml
bankbote:
  lookback-days: 14
  hibiscus:
    url: https://127.0.0.1:8080
    certificate: /run/secrets/hibiscus/certificate.pem
    password-file: /run/secrets/hibiscus/master-password
  targets:
    - name: unternehmen-a
      url: https://erp.unternehmen-a.example.com
      api-key-file: /run/secrets/unternehmen-a/api-key
      api-secret-file: /run/secrets/unternehmen-a/api-secret
    - name: unternehmen-b
      url: https://erp.unternehmen-b.example.com
      api-key-file: /run/secrets/unternehmen-b/api-key
      api-secret-file: /run/secrets/unternehmen-b/api-secret
      certificate-authorities: /run/secrets/unternehmen-b/ca.pem
  accounts:
    - iban: DE17 1234 5678 0000 0000 01
      target: unternehmen-a
    - iban: DE87 1234 5678 0000 0000 02
      target: unternehmen-a
    - iban: DE60 1234 5678 0000 0000 03
      target: unternehmen-b
```

Company A gets the transactions of the first two accounts, company B those of the third. If Hibiscus Server had a fourth account, it would go nowhere and would appear in the summary of every run.

## Server and health

The first three keys are those of Spring Boot; their defaults are in `connector/src/main/resources/application.yaml`.

| Key | Default | Meaning and check |
|---|---|---|
| `server.address` | `127.0.0.1` | Bankbote listens only on loopback, see [Security](security.md#the-endpoints) |
| `server.port` | `8089` | port for `/notify`, `/run` and `/actuator/health` |
| `management.endpoint.health.show-details` | `always` | the last run in the health endpoint; contains no secrets and no personal data. The `liveness` and `readiness` probes show none of it, only their status |
| `bankbote.probes.port` | – | turns on the probe port, which answers only `GET` and `HEAD` of `/actuator/health/liveness` and `/actuator/health/readiness`, see [Probes](operation.md#probes). 1 to 65535, not equal to `server.port` |
| `bankbote.probes.address` | all addresses | IP address the probe port listens on, such as `0.0.0.0` or `::`. Only an IP address, not a name; only together with `bankbote.probes.port` |
| `management.server.port`, `management.server.address` | – | **not supported**; Bankbote does not start with them. The native image is built without a management server of its own, see [Probes](operation.md#probes) |
