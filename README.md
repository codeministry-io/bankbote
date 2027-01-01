<div align="center">

<img src="docs/bilder/bankbote-bote.svg" alt="The Bankbote: a messenger figure in blue with a helmet, a mask and a cape, the mark of Bankbote on its chest and a bank statement in its hand" width="200">

# Bankbote

**Bank transactions from a Hibiscus Server into ERPNext 16, and a workbench to reconcile them: by hand, or with the rule proposals and automatic postings of Automatisierungsbote.**

Part of [ERP-Germany](https://github.com/encircle360-oss/erp-germany), the free ERP for German companies, built on ERPNext.

[![Tests](https://github.com/encircle360-oss/bankbote/actions/workflows/tests.yml/badge.svg)](https://github.com/encircle360-oss/bankbote/actions/workflows/tests.yml)
[![App](https://github.com/encircle360-oss/bankbote/actions/workflows/app.yml/badge.svg)](https://github.com/encircle360-oss/bankbote/actions/workflows/app.yml)
[![Integration](https://github.com/encircle360-oss/bankbote/actions/workflows/integration.yml/badge.svg)](https://github.com/encircle360-oss/bankbote/actions/workflows/integration.yml)
[![Security](https://github.com/encircle360-oss/bankbote/actions/workflows/security.yml/badge.svg)](https://github.com/encircle360-oss/bankbote/actions/workflows/security.yml)
[![Release](https://img.shields.io/github/v/release/encircle360-oss/bankbote?label=Release&color=blue)](https://github.com/encircle360-oss/bankbote/releases/latest)
[![Last commit](https://img.shields.io/github/last-commit/encircle360-oss/bankbote?label=Last%20commit)](https://github.com/encircle360-oss/bankbote/commits/main)
[![License](https://img.shields.io/github/license/encircle360-oss/bankbote?label=License)](LICENSE)
[![Image](https://img.shields.io/badge/ghcr.io-bankbote--connector-blue?logo=docker&logoColor=white)](https://github.com/encircle360-oss/bankbote/pkgs/container/bankbote-connector)
[![ERPNext 16](https://img.shields.io/badge/ERPNext-16-0089FF)](https://github.com/frappe/erpnext)
[![Matrix](https://img.shields.io/badge/Matrix-Join%20Chat-0dbd8b?logo=matrix&logoColor=white)](https://matrix.to/#/#oss:encircle360.com)

[Pictures](#the-reconciliation-workbench-in-pictures) · [Quick start](#quick-start) · [Documentation](#documentation) · [Community](#contributing-and-community) · [Deutsch](README.de.md)

</div>

<p align="center">
  <a href="docs/bilder/abgleich-ein-kandidat.png"><img src="docs/bilder/abgleich-ein-kandidat.png" width="820" alt="Reconciliation Workbench with the list of bank transactions grouped by what was found, an incoming payment of 1,190.00 EUR with the invoice number marked in its text and its IBAN marked, one candidate, sales invoice RE-2027-0003, with number, amount, IBAN, due date and name confirmed, and the print of that invoice beside it"></a>
</p>

<div align="center">

<table width="820">
  <tr>
    <td align="center" valign="top" width="33%">
      <a href="docs/bilder/abgleich-zwei-rechnungen.png"><img src="docs/bilder/abgleich-zwei-rechnungen.png" width="260" alt="A payment of 952.00 EUR to a stationer with two candidates, purchase invoices of 595.00 and 357.00 EUR, both chosen with their reasons; the chosen invoices meet the bank amount with a difference of 0; beside it the data of the e-invoice of the first invoice"></a>
      <br><sub>One payment, two invoices</sub>
    </td>
    <td align="center" valign="top" width="33%">
      <a href="docs/bilder/abgleich-beleg-erfassen.png"><img src="docs/bilder/abgleich-beleg-erfassen.png" width="260" alt="Capturing a purchase invoice from a waiting document: the supplier found by the IBAN on record, named by its name under its field, with the note that ERPNext had suggested another supplier and the stronger evidence is pre-filled; invoice number, invoice and posting date, three lines with description, gross amount, expense account and tax rate 7 % or 19 %; beside it the PDF of the receipt"></a>
      <br><sub>Capture a purchase invoice</sub>
    </td>
    <td align="center" valign="top" width="33%">
      <a href="docs/bilder/abgleich-e-rechnung.png"><img src="docs/bilder/abgleich-e-rechnung.png" width="260" alt="The data of an e-invoice in the large view: seller and buyer with VAT ids, three lines with quantity, unit price, rate and net amount, the VAT breakdown at 19 % and 7 %, the totals, payment terms and the account to pay to; on the left the bank transaction and the candidate in view"></a>
      <br><sub>E-invoice data</sub>
    </td>
  </tr>
</table>

</div>

<p align="center"><sub>All data shown is invented example data.</sub></p>

> **Status: before 1.0, first production use still ahead.** Configuration keys, the app's documents and its interfaces may still change before 1.0. See [Status](#status).

Bankbote delivers bank transactions from a [Hibiscus Server](https://github.com/willuhn/hibiscus.server) to ERPNext 16: every booked transaction of an account becomes a submitted `Bank Transaction` in the ERPNext installation of the company that owns the account. Bankbote runs permanently next to the Hibiscus Server, fetches the new transactions after every synchronisation and on a schedule, and pushes them through the REST API of ERPNext to the right company. ERPNext needs no app for this and never gets access to the Hibiscus Server.

**Together with Automatisierungsbote.** Bankbote alone reconciles nothing by itself; on its workbench, a person does. With [Automatisierungsbote](https://github.com/encircle360-oss/automatisierungsbote) on the same site, its rules decide the submitted bank transactions, the workbench shows their proposals for a person to confirm or reject, and Automatisierungsbote records what a person posts by hand ([Rule proposals](docs/reconciliation.md#rule-proposals)). A rule starts in the mode Shadow and may be set to Automatic only after its hit-rate gate has passed; then, and only when the company has switched on Allow Automatic Execution, Automatisierungsbote posts and reconciles, without a person, a case that is certain and passes its checks, and everything else stays a proposal for a person.

**Together with ERP-Germany.** Whether a company is taxed on payments received, for which the workbench books no early payment discount, belongs to the tax identity of the company that [ERP-Germany](https://github.com/encircle360-oss/erp-germany) keeps by period; with ERP-Germany on the site, the workbench reads it there for each bank date. This needs the first release of ERP-Germany that contains the company's tax regime, which is the image 16.64.1-5 or later; with an older one, no discount is booked and the workbench says why. On a site without ERP-Germany, a box in the Reconciliation Settings says it instead ([Taxed on payments received](docs/reconciliation.md#taxed-on-payments-received)).

The name is German: "Bank" means bank, and "Bote" means messenger.

As a second source, Bankbote can read **PayPal business accounts** through PayPal's Reporting API and deliver each currency of an account to a bank account without an IBAN in the company's ERPNext, with one row per payment and one per fee, see [PayPal](docs/paypal.md). **The PayPal source has read one real business account so far**; what that showed and what is still unchecked is under [PayPal](docs/paypal.md#observed-in-a-real-account).

As a third source, Bankbote can read the bank accounts of **Qonto organizations** through Qonto's Business API, without a Hibiscus Server in between: accounts with an IBAN like those of a bank, one row per completed transaction, see [Qonto](docs/qonto.md). **The Qonto source has run against one real Qonto organization so far**; what that showed is listed under [Qonto](docs/qonto.md#observed-in-a-real-organization), and what no real account has shown yet under [Qonto](docs/qonto.md#not-checked-against-a-real-qonto-account).

As a fourth source, Bankbote can read **Stripe accounts** through the balance transactions of Stripe's API and deliver each currency of an account like a currency of a PayPal account: charges, refunds, disputes, fees and payouts, with one row per balance transaction and one per fee, so that a payout leaves the Stripe account with the amount that arrives on the bank account, see [Stripe](docs/stripe.md). **The Stripe source has read one real Stripe account and delivered it once, into an ERPNext set up only for that run**, see [Observed in a real account](docs/stripe.md#observed-in-a-real-account); apart from that it is built from Stripe's documentation and checked against a fake server.

## Who it is for

For companies and groups of companies that fetch their accounts with Hibiscus Server over FinTS/HBCI and do their bookkeeping in ERPNext, one ERPNext installation per company. Bankbote is multi-tenant: one Hibiscus Server with the accounts of several companies supplies, with one Bankbote instance, any number of ERPNext installations, each with its own address and its own API key.

## How it works

```text
 ┌──────────────────── shared network namespace (pod) ────────────────────┐
 │                                                                         │
 │  Hibiscus Server ─ after every synchronisation: POST /notify ──▶ Bankbote
 │       ▲                                                          │      │
 │       └──── HTTPS, pinned certificate, master password ─────────┘      │
 │             GET /webadmin/rest/hibiscus/konto/…/umsaetze/days/n         │
 └───────────────────────────────────────────────────────────────┬────────┘
                                                                 │ exactly one target per account,
                                                                 │ an API key of its own per target
                        ┌────────────────────────────────────────┼────────────────────────┐
                        ▼                                        ▼                        ▼
             ERPNext company A                        ERPNext company B         ERPNext company C
             POST /api/resource/Bank Transaction      (only B's accounts)       (only C's accounts)
```

1. **Trigger.** After fetching an account, the Hibiscus Server calls its `notify.url`; Bankbote waits a configurable time (default 60 s) so that the transactions are stored, and then starts a run. In addition there is a run after the start and one on a schedule (default hourly). Never more than one run runs at a time.
2. **Read.** Bankbote reads the accounts and, for each mapped account, the transactions of the last days (default 14). Pending transactions, which the bank has not booked yet, are recognised and never delivered.
3. **Map.** Every account is mapped by its IBAN to exactly one target, an account without an IBAN such as a card account by its account number. Bankbote looks in this ERPNext for the one bank account of the company with this IBAN or with this number in `bank_account_no` and does not deliver if there is none or more than one. Accounts without a mapping go nowhere and are listed in the summary.
4. **Deliver.** Every transaction gets a fixed `transaction_id`, such as `b1-c-e2a692a01368e5b6c192945bb8bcc12c-1`, computed from the account, booking date, amount and the bank's transaction id or, if the bank provides none, value date, counterparty account and purpose text; identical transactions of one day are numbered in sequence. What ERPNext already has with this identifier is skipped; a draft with this identifier is reported, not created a second time. Running twice, overlapping periods, a crash in the middle of a run and a rebuilt database of the Hibiscus Server create no duplicates. If the site has the Bankbote app, every new Bank Transaction also carries structured bank data in fields of its own: end-to-end reference, mandate reference, creditor id, business transaction code, transaction code addition and purpose code from the Hibiscus Server, bank reference and related record from PayPal; without the app, the transactions arrive as before, see [Operation](docs/operation.md#structured-bank-data).
5. **Statements, if switched on.** If Hibiscus stores electronic statements as PDF files and `bankbote.statements.directory` is set, Bankbote attaches every statement, after the transactions, as a private file to the bank account in ERPNext. What is already attached there with the same content is not uploaded again. With the Bankbote app in the site, a target can instead receive the statements as "Bank Statement" documents (`statement-mode: document`), without the service user being allowed to write bank accounts. See [Operation](docs/operation.md#attachment-or-document).
6. **Report.** Every run ends with a summary per target and account (found, delivered, already present, pending, failed, with the bank's transaction id) in the log and in the health endpoint, with masked IBANs and without purpose texts or names.

Details: [Architecture](docs/architecture.md).

## The Reconciliation Workbench in pictures

The pictures come from the [harness of the workbench](bankbote/tests/workbench_harness/README.md) and show the page of the app in German with its invented data: companies, names, IBANs, invoice numbers and amounts are made up. A click on a picture opens it in full size.

<table>
  <tr>
    <td align="center" valign="top">
      <a href="docs/bilder/abgleich-ein-kandidat.png"><img src="docs/bilder/abgleich-ein-kandidat.png" width="400" alt="Reconciliation Workbench with the list of bank transactions grouped by what was found, an incoming payment of 1,190.00 EUR with the invoice number marked in its text and its IBAN marked, one candidate, sales invoice RE-2027-0003, with number, amount, IBAN, due date and name confirmed, and the print of that invoice beside it"></a><br>
      List, booking and document side by side: one candidate with all its evidence, the matching number and IBAN marked in the bank transaction, the invoice beside it.
    </td>
    <td align="center" valign="top">
      <a href="docs/bilder/abgleich-zwei-rechnungen.png"><img src="docs/bilder/abgleich-zwei-rechnungen.png" width="400" alt="A payment of 952.00 EUR to a stationer with two candidates, purchase invoices of 595.00 and 357.00 EUR, both chosen with their reasons; the chosen invoices meet the bank amount with a difference of 0; beside it the data of the e-invoice of the first invoice"></a><br>
      One payment for two invoices: both chosen, each with the reasons why it fits, and the sum that meets the bank amount.
    </td>
  </tr>
  <tr>
    <td align="center" valign="top">
      <a href="docs/bilder/abgleich-skonto-nach-frist.png"><img src="docs/bilder/abgleich-skonto-nach-frist.png" width="400" alt="An incoming payment of 1,516.06 EUR for an invoice of 1,547.00 EUR less its 2 % early payment discount, paid after the discount's last day; the invoice chosen as the one candidate, the preview books a partial payment with 30.94 EUR left open, says that the discount period ended on 14.01.2027 and offers a button to take the discount when the other party accepts it; beside it the print of the invoice"></a><br>
      A discount after its period: the payment is booked as a partial payment, and the discount is taken only when the person confirms that the other party accepts it.
    </td>
    <td align="center" valign="top">
      <a href="docs/bilder/abgleich-ohne-kandidat.png"><img src="docs/bilder/abgleich-ohne-kandidat.png" width="400" alt="The group of bank transactions without a candidate, each with the brand or category icon of its counterparty; an account fee of the bank, booked as a bank fee with one key, with the journal entry it would post and the checks it passed"></a><br>
      Without a candidate: the counterparties by their icons, and a bank fee booked with one key after its preview.
    </td>
  </tr>
  <tr>
    <td align="center" valign="top">
      <a href="docs/bilder/abgleich-beleg-erfassen.png"><img src="docs/bilder/abgleich-beleg-erfassen.png" width="400" alt="Capturing a purchase invoice from a waiting document: the supplier found by the IBAN on record, named by its name under its field, with the note that ERPNext had suggested another supplier and the stronger evidence is pre-filled; invoice number, invoice and posting date, three lines with description, gross amount, expense account and tax rate 7 % or 19 %; beside it the PDF of the receipt"></a><br>
      A waiting document becomes a purchase invoice beside its PDF: the supplier by the stronger evidence, a line per position, each with its tax rate.
    </td>
    <td align="center" valign="top">
      <a href="docs/bilder/abgleich-e-rechnung.png"><img src="docs/bilder/abgleich-e-rechnung.png" width="400" alt="The data of an e-invoice in the large view: seller and buyer with VAT ids, three lines with quantity, unit price, rate and net amount, the VAT breakdown at 19 % and 7 %, the totals, payment terms and the account to pay to; on the left the bank transaction and the candidate in view"></a><br>
      The data of an attached e-invoice, large: parties, lines, the VAT breakdown per rate and the totals, beside the bank transaction.
    </td>
  </tr>
</table>

To make the pictures again, see [Pictures of the README](docs/development.md#pictures-of-the-readme).

## Security model

The Hibiscus Server knows exactly one identity and one kind of access: the user `admin` with the **master password**, which also protects the stored PINs of the bank logins. There are no service accounts or API keys (`JameicaLoginService` in jameica.webadmin checks only the master password). An ERPNext that fetched from the Hibiscus Server itself would therefore hold the key to all accounts of all companies.

Bankbote reverses the direction: it runs next to the Hibiscus Server, is the only thing besides it that knows the master password, and pushes the transactions of each account, with a narrowly permitted API key, into the ERPNext of the company that owns the account.

- No ERPNext ever holds access to the Hibiscus Server.
- An ERPNext receives only the transactions of the accounts mapped to it, and Bankbote never sends the key of an ERPNext to another address, not on redirects or errors either.
- For the Hibiscus Server, Bankbote trusts exactly the configured certificate, reads all secrets from files and writes neither secrets nor purpose texts, names or full IBANs into logs, error messages or the health output.
- Bankbote listens only on the loopback address; the endpoints that trigger a run accept no input.

What this requires and where its limits are: [Security](docs/security.md).

## Tenants: what a company sees and what it does not

Every target is a tenant: an ERPNext with its own address, its own API key and its own secret, each from files of its own.

**A company sees** in its ERPNext the booked transactions of exactly the accounts mapped to it, as submitted Bank Transactions on its own bank account, with date, amount, purpose text, reference, counterparty account and type, plus the `transaction_id` that Bankbote computes from the transaction.

**A company does not see**: the accounts and transactions of other companies, not even how many there are; the master password or any access to the Hibiscus Server; the addresses and keys of the other targets; pending transactions. A company's API key allows Bankbote only what the role of its service user allows, see [Operation](docs/operation.md#the-service-user-in-erpnext).

**The operator of Bankbote** sees in the log and in the health endpoint the names of all targets, masked IBANs such as `DE17…0001` and counters, but no amounts, purpose texts or names.

A configuration with two targets, in which a wrongly mapped account would prevent the start:

```yaml
bankbote:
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
  accounts:
    - iban: DE17 1234 5678 0000 0000 01   # business account of A
      target: unternehmen-a
    - iban: DE87 1234 5678 0000 0000 02   # savings account of A
      target: unternehmen-a
    - iban: DE60 1234 5678 0000 0000 03   # business account of B
      target: unternehmen-b
```

Two targets with the same name, two targets with the same address, an account with an unknown target, or the same account mapped twice: Bankbote does not start and names every error on its own.

## Status

**Status: before 1.0, first production use still ahead.** The connector and the modules of the app without Frappe are covered by unit tests with 100% line and branch coverage, the connector also as a whole service against fake servers. In the CI, the app's tests also run in a Frappe site with ERPNext 16, and the connector runs against a running Hibiscus Server from the image of [hibiscus-server-image](https://github.com/encircle360-oss/hibiscus-server-image), with accounts and transactions the test writes into its database, against a running ERPNext 16 with invented companies, and through the whole chain from Hibiscus Server through Bankbote into ERPNext. What only a real bank and a real ERPNext installation can show is listed under [What is tested and what is not](#what-is-tested-and-what-is-not). Configuration keys, the app's documents and its interfaces may still change before 1.0. Before relying on Bankbote, try it with a copy of your ERPNext site, and keep reconciling the delivered transactions with your bank's statements.

## Quick start

> Try it with a copy of your ERPNext site first, see the status above.

1. In every ERPNext, create a service user with the role from [Operation](docs/operation.md#the-service-user-in-erpnext), generate an API key and secret and write each into a file. For every account, ERPNext must have exactly one bank account of the company with that IBAN.
2. Check the service in the Hibiscus Server: the JSON beans under `/webadmin/rest/` need Jameica's web admin with HTTPS and login (the default). Store the server's certificate as a PEM file, see [Operation](docs/operation.md#the-certificate-of-the-hibiscus-server), and write the master password into a file.
3. Put an `application.yaml` like the one above into `/config/` and start Bankbote in the network namespace of the Hibiscus Server:

   ```bash
   docker run --network container:hibiscus \
     --read-only --tmpfs /tmp --cap-drop ALL --security-opt no-new-privileges \
     -v ./config:/config:ro -v ./secrets:/run/secrets:ro \
     ghcr.io/encircle360-oss/bankbote-connector:<version>
   ```

   Bankbote reads `/config/application.yaml` without any further argument. The root file system may be read-only; only `/tmp` must be writable. For Kubernetes, an example as a container next to the Hibiscus Server, with probes, is under [Operation](docs/operation.md#kubernetes-next-to-the-hibiscus-server).
4. In the Hibiscus Server, set the notification URL to `http://127.0.0.1:8089/notify`; with the image hibiscus-server-image, through its environment variable `HIBISCUS_NOTIFY_URL`, see [Operation](docs/operation.md#the-hibiscus-server).
5. Check the run: `curl -s http://127.0.0.1:8089/actuator/health` in the same namespace, or the log.

Everything else: [Operation](docs/operation.md) and [Configuration](docs/configuration.md).

## Configuration

Bankbote is set up through Spring configuration under `bankbote.*`, from `/config/application.yaml`, from environment variables or from arguments; a list such as `bankbote.accounts` comes entirely from one of these. Secrets are never in the configuration itself and never on the command line, but in files whose paths the configuration names. At start, Bankbote checks the whole configuration and reads every file; if anything is wrong, it does not start and names every error.

| Key | Default | Meaning |
|---|---|---|
| `bankbote.hibiscus.url` | – | address of the Hibiscus Server, `https` only |
| `bankbote.hibiscus.certificate` | – | PEM file with the server's certificate, the only one Bankbote trusts there |
| `bankbote.hibiscus.password-file` | – | file with the master password |
| `bankbote.targets[n].name` | – | name of the target, which the accounts refer to |
| `bankbote.targets[n].url` | – | address of the ERPNext site |
| `bankbote.targets[n].api-key-file`, `api-secret-file` | – | files with the API key and secret of the service user |
| `bankbote.accounts[n].iban`, `target` | – | IBAN of an account and name of its target |
| `bankbote.accounts[n].account-number` | – | instead of `iban`: the account number of an account that the Hibiscus Server holds without an IBAN, such as a card account |
| `bankbote.lookback-days` | `14` | how many days a run looks back |
| `bankbote.backfill-from` | – | first booking date of the runs after the start, until one of them has gone through completely, for a backfill; remove it afterwards |
| `bankbote.earliest-date` | – | first booking date that is delivered at all, such as `2027-01-01`; older transactions are never delivered, from any source, and only counted; statements of an earlier year are not delivered either |
| `bankbote.schedule` | `0 0 * * * *` | schedule as a cron expression, `-` for none |
| `bankbote.notify-delay` | `60s` | waiting time after a notification |
| `bankbote.probes.port` | – | probe port for liveness and readiness from outside the namespace, for example for the kubelet |
| `bankbote.statements.directory` | – | directory of the statements that Hibiscus stores; switches on their delivery |
| `bankbote.statements.folder` | `Home/Kontoauszüge` | folder in the File Manager of ERPNext |
| `bankbote.statements.max-size`, `extensions` | `20MB`, `pdf` | largest file and allowed extensions |
| `bankbote.targets[n].statement-mode` | `attachment` | statements as an attachment on the bank account or, with the Bankbote app, as a document (`document`) |

All keys with their validation rules, timeouts and custom certificate authorities: [Configuration](docs/configuration.md).

## What is tested and what is not

Bankbote is developed test-first; the CI requires 100% line and branch coverage. Tested, with fake servers on the local machine:

- reading the JSON beans of a Hibiscus Server over HTTPS with a pinned certificate and master password, also with a foreign certificate, timeout, rejected password, redirect, truncated response and character sets;
- recognising pending transactions and reading amounts and dates exactly;
- the REST API of ERPNext for bank accounts and Bank Transactions with pages, filters, submitting, errors and redirects;
- tenant separation with two and three ERPNext installations: every account only to its target, every key only to its address, a target that is down, slow or rejects the key without consequences for the others;
- idempotency: running twice, overlapping periods, drafts, cancelled transactions;
- the whole service as a Spring application against a fake Hibiscus Server and three fake ERPNext instances, with notification, health output and a log that contains no secrets, IBANs, purpose texts or names;
- the start with a wrong mapping;
- in the CI, the native image in a container for `linux/amd64` and `linux/arm64`, started with invented credentials from a mounted `application.yaml` without arguments, with a read-only root file system, without capabilities and without new privileges; from outside the container the probe port answers only liveness and readiness, and port 8089 cannot be reached there;
- in the CI, the same native program outside a container on both platforms, and the executable jar with Java 25 on Linux `amd64`, each as a hardened systemd service with the same checks, see [Running without containers](docs/without-containers.md#what-is-tested-and-what-is-not).

Against a **running Hibiscus Server 2.12.4** with MariaDB in containers, with invented accounts and transactions in its database, in every pull request:

- login with any non-empty user name, a wrong or missing password and an empty user name;
- accounts with IBAN and currency, an account without IBAN and BIC with its account number, dates, amounts including ten million and above in exponent notation and with one decimal place, the "pending" flag set, not set and empty, umlauts and the euro sign, value date and the bank's transaction id, the columns with SEPA data and codes of the bank, content type and character set, the edges of the window, the order and the absence of a limit with more than 10,000 transactions;
- the certificate from the server's key store, pinned;
- the whole service against this server and two fake ERPNext instances, including two identical transactions of one day and a run that delivers nothing twice after all transactions of an account have been deleted and inserted again with new ids in a different order.

What came out of this is under [Hibiscus Server](docs/hibiscus.md#checked-against-a-running-server).

Against a **running ERPNext 16.61** with MariaDB and Redis in containers, with two invented companies on one site and the service user with exactly the role from [Operation](docs/operation.md#the-service-user-in-erpnext), whenever a pull request touches the ERPNext client, the delivery, the configuration or the suite, on `main` and weekly:

- `transaction_id` is taken over on creation through the API and comes back in the response, creating with `docstatus` 1 submits in the same request, the company follows from the bank account;
- filters and pages when reading the bank accounts and existing transactions, a second run delivers nothing twice, a cancelled transaction counts as present, amounts of 0, the lengths of the fields, long multi-line purpose texts with umlauts;
- what the role may do and what it may not, including that it cannot submit a draft;
- statements as private files on bank accounts: which permission attaching needs (Write on the bank account, at its smallest by sharing single bank accounts) and what else it allows, who sees the files, `content_hash` as MD5, renaming for the same name, the same content for two accounts, a second run without uploading, a deleted file that comes back, and files that are not a valid PDF;
- that ERPNext without the app skips an unknown field on creation without an error, and with the app the structured bank data of a Bank Transaction, created with the app's role alone;
- statements as "Bank Statement" documents of the Bankbote app from this repository, on a site of its own with the app: that the app's role alone is enough, without a shared bank account, who sees the documents and their files, the responses and status codes of the app, a second run without delivery, deleted documents that come back, and the same statement for two accounts;
- the whole chain: running Hibiscus Server with fixtures → Bankbote → running ERPNext;
- PayPal through the fake server into bank accounts without an IBAN, found through `bank_account_no`, with ledger accounts in EUR and USD: gross and fee rows with sign, date, reference, type and counterparty, submitted; a hold and its release become no row, the card payment after it becomes one; ERPNext rejects a row into a ledger account of another currency, and Bankbote counts it as failed; a second run delivers nothing.

The **app**, with its Reconciliation Workbench, is tested without a bench (its modules without Frappe to 100%) and in a Frappe site with ERPNext 16 on every change to it: installation, migration and removal, the role and its permissions, the API for the connector, and every kind of booking, refusal and undo of the workbench as the person who posts. What each test proves is listed in [App](docs/app.md#what-is-documented) and [Reconciliation Workbench](docs/reconciliation.md#what-is-tested).

Against **Stripe** in the CI only with the fake server `FakeStripe`, which follows Stripe's documentation. Outside the CI, the source has read one real Stripe account and delivered two weeks of it once into an ERPNext in a container, see [Observed in a real account](docs/stripe.md#observed-in-a-real-account); no row from Stripe has reached an ERPNext that is used for accounting, and refunds, disputes, other currencies and a sandbox were not part of it, see [Not checked against a real Stripe account](docs/stripe.md#not-checked-against-a-real-stripe-account).

Against **PayPal** in the CI only with the fake server `FakePayPal`, which follows PayPal's documentation. Outside the CI, Bankbote has read one real business account and delivered its rows into an ERPNext 16 site; what that showed is under [Observed in a real account](docs/paypal.md#observed-in-a-real-account), what is still unchecked under [Not checked against a real PayPal account](docs/paypal.md#not-checked-against-a-real-paypal-account).

Against **Qonto** with the fake server `FakeQonto`, which follows Qonto's documentation, and in one run against one real organization, see [Qonto](docs/qonto.md#observed-in-a-real-organization); never against the sandbox.

**Not tested**, because it is only possible with real systems:

- against a real bank: the FinTS dialogue, TAN methods, real fetches, and what pending transactions, references, counterparty accounts and types look like at a particular bank;
- the notification `notify.url` after a real synchronisation;
- an ERPNext with real data, custom permissions, User Permissions on companies, further apps or a reverse proxy in front of it; ERPNext versions other than 16.61;
- statements that a Hibiscus Server really fetches from a bank, and mounting their folder as a `subPath` in a real cluster;
- PayPal beyond that one real business account, and the sandbox: status changes, refunds and fees with real data, which that account did not show; the automatic matching of the counterparty in ERPNext through the PayPal id. A read-only look at a real business account showed that PayPal gives the balances even to a token without their scope, and that `account_id` of the balances and `account_number` of the transaction search were the merchant id there, see [PayPal](docs/paypal.md#observed-in-a-real-account).

## Known limitations

- **Four kinds of sources.** Hibiscus Server and Qonto organizations for accounts with an IBAN, PayPal business accounts and Stripe accounts, each on its own: every account names the source it belongs to, so if one source fails, the accounts of the others still go through, see [Architecture](docs/architecture.md#sources).
- **Qonto little checked.** The Qonto source has run against one real organization. A transaction that Qonto reverses after Bankbote delivered it shows only as `balance differs` in the balance check along the completed transactions and in the bank reconciliation; the structured bank data stays empty, and the sandbox is not supported. Details: [Qonto](docs/qonto.md#limits-and-errors-of-the-source).
- **PayPal little checked.** The PayPal source has run against one real account so far. It reads the window of `lookback-days` days; PayPal shows transactions up to three hours later and at most three years back, and PayPal does not publish rate limits. A transaction that stays pending longer than the window is no longer delivered. Details: [PayPal](docs/paypal.md#limits-and-errors-of-the-source).
- **Stripe little checked.** The Stripe source has read one real account and delivered it once, into an ERPNext set up only for that run; refunds, disputes and other currencies were not part of it. Its key needs two read permissions, for the balance and for the account. It has no balance check, because Stripe gives a balance only as of now, and it delivers a balance transaction as soon as Stripe lists it, before its funds are available. The invoice of a payment is not in the row. Details: [Stripe](docs/stripe.md#limits-and-errors-of-the-source).
- **Account ids up to 9999 and periods up to 9996 days.** The paths of the JSON beans allow no more: they take at most 9999 days, and Bankbote asks for three days more than the window.
- **One instance per Hibiscus Server.** Two Bankbote instances on the same Hibiscus Server and the same targets could overtake each other and create duplicates; the lock against simultaneous runs applies per process.
- **The `transaction_id` follows from the transaction.** It survives a rebuilt database of the Hibiscus Server, a newly fetched account and a change of source with the same data from the bank. It does not survive the bank starting or stopping to provide its transaction id, or sending different texts for transactions without an id: then the window of one run is delivered a second time. If a bank changes a booked transaction afterwards, it arrives as a new one. 0.2.0 does not recognise identifiers from 0.1.x, see [Updates](docs/operation.md#from-01x-to-020). Details: [Architecture](docs/architecture.md#the-identifier-transaction_id).
- **No deleting, no changing.** What is in ERPNext once, Bankbote does not change, not even when it is changed or deleted in the Hibiscus Server. A transaction cancelled in ERPNext stays cancelled.
- **The notification of the Hibiscus Server is a hint.** It comes per account after the balance fetch, not after the transaction fetch, and only when the balance is synchronised too. The schedule catches what it misses.
- **Purpose texts as Hibiscus stores them.** The lines are joined; SEPA markers such as `EREF+` stay in place.
- **Reconciliation by a person, not automatic.** The connector creates Bank Transactions and reconciles nothing. With the app, a person reconciles them on the [Reconciliation Workbench](docs/reconciliation.md): candidates with the reasons why they fit, the payment posted and reconciled in one step, an early payment discount within its period and, when the person accepts it, after it, a missing purchase invoice captured from a dropped document with the supplier pre-filled by evidence, holding a row and undoing a booking. Nothing is booked without a person's confirmation; proposals of rules come only from an optional app, see [Rule proposals](docs/reconciliation.md#rule-proposals). ERPNext's own reconciliation tools keep working beside it. This holds for Bankbote alone; with Automatisierungsbote, rules in the mode Automatic may post and reconcile without a person, see **Together with Automatisierungsbote** at the top of this page.
- **Statements as attachments need Write on the bank account.** This applies to `statement-mode: attachment`, the default; with the Bankbote app and `document`, its role is enough. Frappe attaches a file only to a document that the user may write. Whoever switches on statements shares the bank accounts with the service user for writing; the key can then also change these bank accounts. See [Operation](docs/operation.md#permissions-for-statements).
- **Pending transactions of a card account are recognised only by a server that reports them as such.** A Hibiscus Server with HBCI4Java up to 4.1.18 does not; Bankbote then delivers them like booked ones, and a transaction that the bank changes when booking it is in ERPNext twice, see [Hibiscus Server](docs/hibiscus.md#accounts-without-an-iban). There are no statements for an account without an IBAN.
- **Statements only from files.** Hibiscus Server has no interface for them; Bankbote needs the folder into which Hibiscus stores them, and its default folder template `${iban}/${jahr}`. The fetch interval cannot be set in the server's web console.

## Two parts

The repository holds two parts with one version and one tag:

- **Bankbote Connector** under `connector/`: the service as described above, as the image `ghcr.io/encircle360-oss/bankbote-connector` and, for running without containers, as an executable jar and a native program for Linux on the GitHub release, see [Running without containers](docs/without-containers.md). For transactions, ERPNext needs nothing else.
- **The Frappe app `bankbote`** in the root directory, optional: it gives ERPNext 16 a document type of its own for electronic statements (`Bank Statement`), the role `Bankbote` for the service user, fields for structured bank data on Bank Transaction, an API through which the connector delivers statements, and the [Reconciliation Workbench](docs/reconciliation.md), a page on which a person reconciles bank transactions with invoices and vouchers, posts payments, fees and transfers and captures missing purchase invoices from their documents. Installation with `bench get-app` and `bench install-app`, see [App](docs/app.md). With `statement-mode: document`, the connector delivers statements to the app; without it, it attaches them to the bank account as before, see [Operation](docs/operation.md#attachment-or-document).

## Documentation

- [Architecture](docs/architecture.md): building blocks, the course of a run, decisions
- [Hibiscus Server](docs/hibiscus.md): which interface Bankbote reads and why, pending transactions, notification, with evidence in the source code
- [PayPal](docs/paypal.md): PayPal business accounts as a source, setup in ERPNext, fields, balance check, what is unchecked, with evidence in PayPal's documentation
- [Qonto](docs/qonto.md): Qonto organizations as a source of accounts with an IBAN, fields, limits, what is unchecked, with evidence in Qonto's documentation
- [Stripe](docs/stripe.md): Stripe accounts as a source, the restricted key and its permissions, setup in ERPNext, fields, what one real account showed and what is unchecked, with evidence in Stripe's documentation
- [Operation](docs/operation.md): container, network namespace, service user in ERPNext, certificate, backfill, health and log
- [Running without containers](docs/without-containers.md): the executable jar and the native program on the release, checking the download, systemd service
- [Configuration](docs/configuration.md): all keys and how they are checked
- [Security](docs/security.md): security model, assumptions, limits
- [App](docs/app.md): the Frappe app for ERPNext: statements as a document type of their own, role of the service user, API, installation and removal
- [Reconciliation Workbench](docs/reconciliation.md): the page of the app for reconciling bank transactions, its settings per company and its permissions; [Reconciliation: candidates, reasons and view models](docs/reconciliation-matching.md): how it finds and ranks candidates
- [Development](docs/development.md): structure, tests, style, CI
- [Contributing](CONTRIBUTING.md), [Notes for coding agents](AGENTS.md), [Reporting vulnerabilities](SECURITY.md), [Changes](CHANGELOG.md)

## Contributing and community

Contributions are welcome: pull requests, tests with other banks and ERPNext setups, documentation, bug reports and suggestions. How a contribution works is described in [Contributing](CONTRIBUTING.md).

- **Matrix:** [#oss:encircle360.com](https://matrix.to/#/#oss:encircle360.com)
- **Issues:** [Bugs and requests](https://github.com/encircle360-oss/bankbote/issues)
- **Discussions:** [Questions and discussion](https://github.com/encircle360-oss/bankbote/discussions)
- **Bugs in Hibiscus or ERPNext themselves** please report to the project concerned: [willuhn/hibiscus](https://github.com/willuhn/hibiscus/issues), [frappe/erpnext](https://github.com/frappe/erpnext/issues)

For introduction, operation and customisation: **hello@encircle360.com**

Who uses the projects is listed at ERP-Germany under [Used by](https://github.com/encircle360-oss/erp-germany/blob/main/ADOPTERS.md).

## Disclaimer

Bankbote is provided "AS IS" and without warranty of any kind, express or implied, including but not limited to the warranties of merchantability, fitness for a particular purpose and non-infringement of third-party rights.

Bankbote is software, not bookkeeping and not advice. By using it, you acknowledge:

- You use Bankbote at your own risk. You remain responsible for your books, for their correctness, completeness and proper keeping.
- Transfers can be missing, duplicated, land on the wrong account or carry wrong values, even when all checks are green. Reconcile the Bank Transactions in ERPNext regularly with your bank's statements.
- Hibiscus Server, the banks, PayPal, Qonto, Stripe and ERPNext change. Bankbote may lag behind.
- The maintainers, encircle360 GmbH and all contributors are not liable for damage or loss of any kind arising from the use or the inability to use Bankbote, in particular not for wrong bookings, missed deadlines, dunning fees, interest or the cost of rework. This applies to the extent that a disclaimer of liability is permitted by law.
- Bankbote is not an offering of Olaf Willuhn, of Frappe Technologies Pvt. Ltd., of PayPal, of Qonto or of Stripe. Hibiscus and Hibiscus Server are software by Olaf Willuhn, Frappe and ERPNext are projects of Frappe Technologies Pvt. Ltd., PayPal is a trademark of PayPal, Qonto is a trademark of its owner, and Stripe is a trademark of Stripe. Bankbote is affiliated with none of them.

For use with guaranteed support and response times, talk to us: **hello@encircle360.com**

## Licence

Bankbote is licensed under the [GNU Affero General Public License v3.0 or later](LICENSE) (AGPL-3.0-or-later). Bankbote contains no code from Hibiscus or ERPNext and talks to both only through their interfaces.

## Maintainer

Bankbote is developed and maintained by **[encircle360 GmbH](https://encircle360.com)**.

## Credits and contributors

Thanks to all contributors and the open-source community, in particular to Olaf Willuhn for [Hibiscus](https://github.com/willuhn/hibiscus) (GPL-2.0-or-later) and [Hibiscus Server](https://github.com/willuhn/hibiscus.server) (GPL according to `plugin.xml`), from which Bankbote gets the transactions, and to the [Frappe/ERPNext project](https://github.com/frappe/erpnext) (GPL-3.0), into which Bankbote delivers them. All contributors are in the [list of contributors](https://github.com/encircle360-oss/bankbote/graphs/contributors).
