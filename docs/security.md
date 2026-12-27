# Security

## The problem

A Hibiscus Server holds the bank access of several accounts, often of several companies. It knows exactly one identity, `admin`, and exactly one credential, the **master password** of Jameica (`JameicaLoginService` in jameica.webadmin, see [Hibiscus Server](hibiscus.md#login-and-tls)). The same password protects the stored PINs. There are no service accounts with restricted permissions and no API keys.

If every ERPNext fetched its transactions from the Hibiscus Server itself, the master password would sit in every ERPNext, and every ERPNext could read the accounts of all companies and send orders to the bank through the Hibiscus Server.

## The model

Bankbote reverses the direction:

- **Only the Hibiscus Server and Bankbote know the master password.** Bankbote runs next to the Hibiscus Server, reads there and pushes into the ERPNext installations. No ERPNext holds credentials for the Hibiscus Server.
- **Each ERPNext gets only its own accounts.** Each account is mapped to exactly one target; the mapping is fixed in the configuration, is checked at startup and fails closed: an unmapped account goes nowhere, and an account with two mappings or with an unknown target prevents startup.
- **Each ERPNext has its own narrow key.** The service user may read, create and submit bank transactions and read bank accounts, nothing else ([Operation](operation.md#the-service-user-in-erpnext)); with statements, it may also write the shared bank accounts ([Statements](#statements)). Bankbote reads only the company's bank accounts, bank transactions with its own identifiers, and the attachments of the bank accounts it delivers to.
- **The key of an ERPNext goes only to that ERPNext's address.** Each target has its own client, which builds every request from its configured address and a fixed path and never follows redirects. A redirect, even one to another site, ends as a failure of that target. Tested with two and three targets, with redirects to foreign servers and with failures.
- **No target can hold up another.** Each target runs in its own thread with its own time limits.

## TLS to the Hibiscus Server

For the Hibiscus Server, Bankbote trusts exactly the configured certificate: the certificate the server presents must be this one, byte for byte. No certificate authority is trusted, not even those of the system. Because Jameica generates its certificate itself, usually with a name under which the server is not reached in the pod, Bankbote does not check the name; the exact comparison replaces this check.

The master password goes as HTTP Basic in the encrypted channel, only to the configured address, never through a redirect.

## TLS to ERPNext

Bankbote checks the certificate of each site against the certificate authorities of the system or, if `certificate-authorities` is set, only against those, in each case with a check of the name. `allow-plain-http` turns TLS off for a target; this is intended only for a site in the same trusted network, and it sends keys and transactions unencrypted.

## PayPal

- **What goes to PayPal:** the client ID and secret of a merchant's REST app (HTTP Basic, only to `/v1/oauth2/token` of the configured address), after that only the token, periods and page numbers. No transaction, no name and nothing from ERPNext goes to PayPal.
- **TLS:** only `https`, with the certificate authorities of the system and a check of the name, no redirect. The configuration allows an address other than `api-m.paypal.com` and `api-m.sandbox.paypal.com` only with custom `certificate-authorities`, for a proxy or the fake server of the tests; there is no `http` for PayPal.
- **One account, one target:** every run checks with `GET /v1/reporting/balances` that `account_id` is the configured merchant id; otherwise this merchant delivers nothing. In this way, swapped credential files never end up in another company's ERPNext. Each PayPal account goes only to the bank account that carries `PAYPAL:<MERCHANT-ID>:<CURRENCY>`, in the one configured target.
- **What the source can read:** only the two reading endpoints of the Reporting API, transaction search and balances, with the scopes `reporting/search/read` and `reporting/balances/read`; in a real account, PayPal also gave the balances to a token without the second scope. Bankbote calls no endpoint that moves money, creates payments or changes settings. What else the app may do at PayPal is set by its configuration in the Developer Dashboard; enable only the transaction search feature there, see [PayPal](paypal.md#scopes-and-the-app-at-paypal).
- **What goes to ERPNext:** in the description of a row, also the email address and postal address of the counterparty, the recipient and address of a shipment, items and the bank reference, see [PayPal](paypal.md#personal-data-in-erpnext); only into the one target of the account.
- **What never appears in the log:** ids, names, email addresses, postal addresses, subject, note, items, invoice number, custom field, bank reference, amounts and balances from PayPal, the counterparty's PayPal id, client ID and secret. The merchant id appears only masked (`AB…MN`), an account as `PAYPAL:AB…MN:EUR`, a transaction only with its Bankbote `transaction_id`. The test of the whole service with two merchants checks this.

## Stripe

- **What goes to Stripe:** the API key of an account (HTTP Basic, only to the configured address), the window as two times, cursors and, with `source-details`, the request to include the object behind each balance transaction. No transaction, no name and nothing from ERPNext goes to Stripe.
- **TLS:** only `https`, with the certificate authorities of the system and a check of the name, no redirect. The configuration allows an address other than `api.stripe.com` only with custom `certificate-authorities`, for a proxy or the fake server of the tests.
- **One account, one target:** every run checks with `GET /v1/account` that the key belongs to the configured account id, and then with `livemode` of `GET /v1/balance` that the key is of the mode `test-mode` names, live mode by default; otherwise, and when Stripe does not say, this account delivers nothing. So a key of test mode or of a sandbox never delivers test data, and swapped key files never end up in another company's ERPNext.
- **What the source can read:** Bankbote sends only `GET` requests, to the account, to the balance for its `livemode` only, and to the list of balance transactions. Use a restricted key that may read the balance and the account it belongs to and nothing else, see [Keys and permissions](stripe.md#keys-and-permissions); a full secret key could do everything in the account, and Bankbote does not need it. Bankbote does not look at the kind of a key.
- **What goes to ERPNext:** Stripe's description and ids of a balance transaction; with `source-details` also the name and e-mail address of the billing details and the id of the customer, see [Stripe](stripe.md#personal-data-in-erpnext); only into the one target of the account.
- **What never appears in the log:** ids, names, e-mail addresses, descriptions and amounts from Stripe, the API key and the text of an error at Stripe. The account id appears only masked (`1A…k6`), an account as `STRIPE:1A…K6:EUR`; a failed request is named by Stripe's id of the request.

## Secrets

- The master password, API keys and API secrets, PayPal client IDs and secrets, and Stripe API keys come from files, never from the configuration itself, from environment variables or from the command line.
- A secret shows only `Secret[****]` in `toString()`; error messages name the path of the file, never its content.
- The Actuator exposes only `health`; `env` and `configprops` cannot be reached. Bankbote refuses a separate management server at startup.

## Personal data

Purpose texts, counterparty names and amounts are personal data. Bankbote holds them in memory only during a run, to pass them to the one ERPNext that owns the account, and writes them nowhere:

- The log and the health output contain counters, target names, ids of transactions in the Hibiscus Server, and IBANs only masked (country, check digits, last four characters).
- From ERPNext error messages, Bankbote takes only the HTTP status and Frappe's class name (`exc_type`), never the text of the response.
- The records that carry transactions show only their id in `toString()`.

A test of the whole service checks that the log and the health output contain neither secrets nor full IBANs, purposes or names; the CI smoke test checks the log of the native image.

**Structured bank data** ([App](app.md#structured-bank-data)) goes only into the one ERPNext of the account, and only if its app has the fields: end-to-end reference, mandate reference, creditor id, business transaction code, transaction code addition, Purpose Code and two PayPal references. For a company, the mandate reference and creditor id are business data. If the counterparty is a person, they are personal data: the mandate reference links a direct debit to a mandate of this person, the creditor id can belong to a person who collects direct debits themselves, and the end-to-end reference can carry a name or a customer number. ERPNext stores exactly what the Hibiscus Server holds in the columns; the same details are usually in the purpose text anyway. Anyone who may read the Bank Transaction sees them. They never appear in the log, exceptions, `toString()` or the health output; `StructuredData` shows nothing in `toString()`, and `BankboteServiceTest` checks the log and health with a mandate reference, creditor id and end-to-end reference.

## Logos from an outside service

The Reconciliation Workbench makes **no outbound request by default**. An operator can choose a logo provider in the Reconciliation Settings (Logo.dev, the only one); then a background job on the server sends one request per domain, to `api.logo.dev`, and downloads the file the answer names. What leaves the server is a domain such as `example.com` (from the app's table of brands, from the website of a customer or supplier that is a company, or from the website of a bank), and the provider's secret key in a request header. A counterparty name, IBAN, account number, amount or purpose text never does, and the website of a person never does. The key is stored in the Password field of the settings, read only by the job, and logged nowhere. The provider sees the domain and the address of the server; it offers a data processing agreement. The logos are stored as private files of the site. See [Logos from an outside service](reconciliation.md#logos-from-an-outside-service) for the details and the provider's terms, which the operator keeps.

## Statements

Only if `bankbote.statements.directory` is set ([Operation](operation.md#electronic-statements)).

**What Bankbote can read:** everything in the mounted directory that is readable for user 65532. Of that, it delivers only what lies under the folder of a mapped IBAN, meets the rules on extension and size, and is a regular file; each statement goes to the one target of its account, like that account's transactions. Bankbote never follows symbolic links, not even when opening a file, and it does not leave the directory. It writes nothing there.

**Mount only the statements folder, and only read-only.** Besides the statements, the Hibiscus Server's volume `/data` holds the configuration, the key store with the server's private key (`/data/cfg/jameica.keystore`) and the encrypted bank credentials. Bankbote needs none of this; a bug in Bankbote or a wrong configuration must not be able to reach any of it. Therefore only `hibiscus/kontoauszuege` is mounted, as `subPath` and `readOnly`, see the [Kubernetes example](operation.md#kubernetes-next-to-the-hibiscus-server). Mounted writable, a faulty Bankbote could change statements that Hibiscus does not fetch again.

**What the service user may do in ERPNext for this, in mode `attachment`:** Write on exactly the bank accounts that are shared with it ([Permissions for statements](operation.md#permissions-for-statements)). With this, the key can also change these bank accounts, for example their IBAN or their ledger account; ERPNext records this in the version history. It cannot change other bank accounts, for example those of suppliers. Write on Bank Account in the role, by contrast, would open up all bank accounts of the site; this is not intended. Like every System User, the service user may also create folders and change, make public and delete its own files. Bankbote only uploads, always privately, and checks every response: if ERPNext does not keep a file private and on the right bank account, Bankbote delivers no further statements to this target in this run.

**In mode `document`** ([Attachment or document](operation.md#attachment-or-document)), the previous paragraph does not apply. The service user then needs only the role "Bankbote" of the [App](app.md): read, create and submit bank transactions, read bank accounts, and read and create Bank Statements. It needs no Write on a bank account, no bank account is shared with it, and it cannot change any (HTTP 403, shown by `erpnextTest`). It can neither change nor delete a Bank Statement; the role has neither Write nor Delete on the DocType. The app itself creates the file as private and attaches it to the new document. If the bank account already has a Bank Statement with the same content, the app creates nothing. Bankbote checks every response as in mode `attachment`.

**Who sees the statements in mode `document`:** anyone who may read Bank Statement, according to the app's DocType Accounts User, Accounts Manager, Auditor, System Manager and the role Bankbote; the file is private and can be fetched only when logged in. Accounts User reads the list, the document and the file, but creates, changes and deletes none (HTTP 403, shown by `erpnextTest`). So a Bank Statement can also be seen by someone who may not read the bank account itself but has one of these roles; a User Permission on Company restricts this to the user's companies, see [App](app.md).

**Who sees the statements in mode `attachment` in ERPNext:** every user who may read the bank account, and nobody else; the file is private and can be fetched only when logged in. The log and the health output contain only masked IBANs and counters, never names, paths or contents of files. The name of the file in ERPNext contains the full IBAN; it is in the bank account there anyway.

## The endpoints

`POST /notify` (for the Hibiscus Server) and `POST /run` trigger a run. The Hibiscus Server cannot send any authentication with its notification. The endpoints are therefore built so that authentication would have nothing to protect:

- **Assumption:** Bankbote runs in the network namespace of the Hibiscus Server, and only processes that are trusted with the master password anyway run in this namespace.
- By default, Bankbote listens only on `127.0.0.1`. Even if the server listens more widely, `/notify` and `/run` answer only calls from a loopback address, and all others with 403.
- For probes from outside there is a separate probe port, off by default. It answers only `GET` and `HEAD` of `/actuator/health/liveness` and `/actuator/health/readiness`, with the status alone, and everything else, including `/notify`, `/run` and the health endpoint with the last run, with 404 ([Probes](operation.md#probes)).
- The endpoints accept no input. Bankbote does not read the body of the notification, the account as JSON; a call can choose neither an account, a target nor a period.
- The worst a call can do is cause a run, which delivers nothing twice. Runs never happen at the same time, and all calls during a run or a waiting time together lead to at most one further run.

## What Bankbote does not protect

- **Whoever takes over the namespace or the Hibiscus Server** has the master password and all accounts; this holds with and without Bankbote.
- **Whoever can change the configuration or the secret files** can map accounts to other targets. They belong mounted read-only and in the hands of the same people who operate the Hibiscus Server.
- **An ERPNext to which an account is mapped** sees that account's transactions in full. The mapping is the boundary.
- Bankbote does not check whether the bank booked correctly, and it reconciles nothing.

Please do not report security vulnerabilities publicly; report them as described in [SECURITY.md](../SECURITY.md).
