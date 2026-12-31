# Development

## Repository layout

The service, Bankbote Connector, is a Gradle project in the directory `connector/`. It holds the wrapper, build, source code, tests and `Containerfile`; documentation, CI and pre-commit are in the root directory of the repository. The Frappe app `bankbote` is also in the root directory, with `pyproject.toml` and the package `bankbote/`, see [The app](#the-app).

| Path | Content |
|---|---|
| `connector/build.gradle.kts`, `connector/settings.gradle.kts`, `connector/gradle.properties`, `connector/gradlew` | build with the Gradle wrapper; version of the service in `connector/build.gradle.kts` |
| `connector/src/main/java/com/encircle360/oss/bankbote/` | the service, packages as in [Architecture](architecture.md#building-blocks) |
| `connector/src/main/resources/application.yaml` | defaults for server, Actuator and `bankbote.*` |
| `connector/src/main/resources/META-INF/spring.factories` | registers the analysis for a faulty configuration |
| `connector/src/test/java/com/encircle360/oss/bankbote/` | the tests, each class next to its package |
| `connector/src/integrationTest/java/` | integration tests against real servers in containers, see [Integration tests](#integration-tests) |
| `connector/src/integrationTest/images/Dockerfile` | the images of the integration tests, each with tag and digest; never built |
| `connector/src/test/java/com/encircle360/oss/bankbote/testing/` | fake servers: `FakeHttpServer` (the JDK's HTTP and HTTPS), `FakeHibiscus` (JSON beans with its own certificate and master password), `FakeErpNext` (bank accounts, bank transactions, files and folders of the REST API with token; on request the app Bankbote with `ping`, `deliver_statement` as multipart and Bank Statement, without it Frappe's responses for a missing app), `FakeQonto` (the organization and the transactions of Qonto's Business API over HTTPS with an API key, several behind one address with `QontoFront`), `FakeSource` (source in memory), `FakeStatements` (statements in memory), `TestCertificate` (self-signed certificates with `keytool`, only in the temporary directory) |
| `connector/Containerfile`, `connector/.dockerignore` | native image with GraalVM, runtime on distroless; the build context is `connector/` |
| `.github/workflows/` | CI, see below |
| `.github/scripts/smoke-test.sh` | smoke test of the image: hardened, with a mounted `application.yaml` without arguments, probe port from outside the container, start without and with a faulty configuration; with `--program <file>` the same checks for the native program or the jar as a hardened systemd service with the unit from [Running without containers](without-containers.md) (needs systemd and `sudo`, creates the user `bankbote`) |
| `.github/scripts/check-glibc.sh` | checks that the native program needs no library other than glibc and no newer glibc than [Running without containers](without-containers.md#requirements) states |
| `pyproject.toml`, `bankbote/` | the Frappe app, see [The app](#the-app) and [App](app.md) |
| `docs/` | documentation |

## Setup

You need a JDK 25. Gradle comes through the wrapper (`connector/gradlew`), whose distribution is pinned with SHA-256. The build does not download a toolchain itself; `JAVA_HOME` or the `PATH` must point to a JDK 25. On NixOS, for example, a JDK 25 from nixpkgs in a `nix shell`. All commands with `./gradlew` on this page run in the directory `connector/`.

```bash
cd connector
./gradlew check            # tests, format check and the coverage gate
./gradlew spotlessApply    # formats the sources with google-java-format
./gradlew bootRun --args='--spring.config.additional-location=file:./local/'   # runs against a local configuration
```

Only CI builds the native image, in a container. Locally it works in the root directory with `docker build -f connector/Containerfile -t bankbote-connector connector`, but needs several GB of memory and a few minutes; after that, `.github/scripts/smoke-test.sh bankbote-connector` checks it as CI does (needs `docker`, `curl` and `openssl`).

pre-commit runs as in the other projects, in the root directory; the hook for Spotless calls `connector/gradlew`:

```bash
python -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
.venv/bin/pre-commit install
.venv/bin/pre-commit run --all-files
```

## Tests

Every rule has a test, and the test comes first, as its own commit before the code that makes it pass. `./gradlew check` requires **100% line and branch coverage** (JaCoCo); the only exception is `BankboteApplication`, the `main` method.

The tests run on the JVM and only against servers on `127.0.0.1` that they start themselves. There are no real hosts, banks, IBANs or credentials: IBANs are invented, with a valid check digit and the bank code `12345678`, addresses end in `example.com`, certificates are created during the test with `keytool` in the temporary directory, and there is no key in the repository.

| Test | checks |
|---|---|
| `IbanTest`, `SecretTest`, `TlsContextsTest` | IBAN, secrets, pinned certificate and certificate authorities |
| `HibiscusValuesTest` | amounts with exponent, negative and to the decimal places of the currency; thousands separators and commas are rejected; dates, flags, references |
| `HibiscusSourceTest` | the JSON beans over HTTPS with master password, pending and unreadable transactions, value date and the bank's transaction id, window with a complete first day in every time zone of the server, redirects, foreign certificate, time limit, size limit, character set |
| `ErpNextClientTest` | bank accounts page by page, existing transactions, creating and submitting, attachments of a bank account, folders, uploading as a private file, kinds of errors, token never to another address |
| `StatementDirectoryTest` | the directory of statements: per account the folder with its IBAN, hidden entries, extensions, symbolic links when searching and reading, paths outside, files of the last minute, size limit, unreadable folders, files without an account |
| `StatementDeliveryTest` | statements after the transactions: off without a key, private on the bank account in the folder, second run, the same statement for two accounts, deleted file, creating the folder or not, failed and paused target, 403 when attaching, file not private or not attached, errors that hold up no transaction |
| `BankTransactionMapperTest` | the fields of the bank transaction, also of a PayPal row, and the structured bank data only in the fields the target has |
| `StructuredDataDeliveryTest`, `StructuredDataTest` | structured bank data: one `ping` per target and run, only when needed; with the app all fields, without the app, with an older app, with an unreadable response none and a note, an app with some of the fields; existing rows stay as they are, the identifier does not depend on the fields |
| `PayPalValuesTest` | amounts to the decimal places of the currency according to PayPal, times according to RFC 3339, fields of a transaction, name of the payer, balances, scopes, `Retry-After` |
| `PayPalDetailsTest`, `PayPalDescriptionTest`, `PayPalEventCodesTest` | details only for the description, read strictly and never a reason to reject a record; order, labels, clean-up and limits of the description, items, reference to a record of the same read; the table of T-codes and its source in `docs/paypal.md` |
| `PayPalClientTest` | the client against `FakePayPal` over HTTPS with its own certificate: token and its renewal, scopes, chunks of 31 days, pages, `RESULTSET_TOO_LARGE`, HTTP 429, shifted pages, status changes, foreign `account_id`, three years, errors without content |
| `PayPalSourceTest` | the source of a merchant: accounts per currency, check of the `account_id`, one fetch per run, gross and fee rows, status, refunds, holds, balance check, notes on the period; every assumption about PayPal in the name of a test |
| `PayPalConfigurationTest` | the configuration rules for PayPal, the names of the sources and the binding from environment variables |
| `QontoValuesTest` | amounts from cents with the sign from `side`, times according to ISO 8601, the fields of a bank account and of a transaction, the IBAN of the counterparty, the description, error codes, `Retry-After` |
| `QontoClientTest` | the client against `FakeQonto` over HTTPS with its own certificate: the API key in the header, pages, the bounds of the date filters, halving a range at the limit of 10,000 transactions, a list that changes while it is read, HTTP 429 and 503, redirects, errors without content, the host name of the certificate |
| `QontoSourceTest` | the source of an organization: accounts by IBAN and position, masked IBANs, external and closed accounts, the window, completed, pending, declined and reversed transactions, unreadable ones; every assumption about Qonto in the name of a test |
| `QontoBalanceChainTest` | the balance check of Qonto: the chain of balances along the completed transactions, breaks, transactions settled at the same instant, the start of the window, a transaction without a balance |
| `QontoBesideHibiscusTest` | a run over a source of banks, a Qonto organization and a source without IBANs: each account to its target, a second run, an IBAN at both sources, an organization that cannot be read, a masked IBAN, an unmapped account, a delivered transaction that Qonto reverses afterwards |
| `QontoConfigurationTest` | the configuration rules for Qonto, the start with Qonto alone and the binding from environment variables; in the runs of the service built from the configuration, an IBAN that Hibiscus Server and an organization both list goes only to the organization, and a refused key holds back no account of Hibiscus Server |
| `StripeValuesTest` | a balance transaction read strictly: ids, times in seconds, amounts by the minor unit of the currency according to Stripe, `net` as `amount - fee`, status, balance, fees; the details of the object behind it only for the description |
| `StripeClientTest` | the client against `FakeStripe` over HTTPS with its own certificate: the key as HTTP Basic, the pinned version, the account of the key, the window by `created`, pages by cursor, `expand[]=data.source` only when asked for, HTTP 401, 403 and 429, answers that are no list, nothing of Stripe in a message |
| `StripeSourceTest` | the source of a Stripe account: accounts per mapped currency, check of the account id, one fetch per run, gross and fee rows that sum to `net`, pending balance transactions, the identifier without any text, notes on currencies and other balances; every assumption about Stripe in the name of a test |
| `StripeConfigurationTest` | the configuration rules for Stripe, the names of the sources and the binding from environment variables |
| `SeveralSourcesTest`, `SourceDetailsTest` | several sources in one run, one account in two sources, account numbers instead of IBAN, what a source says about an account |
| `TransactionIdsTest` | the `transaction_id`: the examples from [Architecture](architecture.md#examples), normalisation, placeholders, sequence numbers, a rebuilt source |
| `DeliveryTest` | tenant separation with two and three targets, failed and slow targets and targets that reject the key, idempotency also after a rebuilt source, identical transactions of one day, drafts, mapping of bank accounts, pending and unreadable transactions |
| `EarliestDateTest` | the earliest date: what was booked before it is only counted, a second run, without a date, a date in the future, what the source says about the account stays, the running numbers of an account with an IBAN when the date is removed later, a transaction the source cannot read |
| `StatementEarliestDateTest` | the earliest date for statements: a statement of an earlier year is only counted, the whole year of the date is delivered, a path without a year, a second run, the date moved back or removed, without a date, nothing left to deliver, a stopped target |
| `RunCoordinatorTest` | one run at a time, merging requests, backfill until a run without errors, waiting time of the notification |
| `ConfigurationCheckTest`, `StartupFailureTest`, `BankboteConfigurationTest` | every configuration rule and the start with a wrong mapping; the earliest date in the runs of the service built from the configuration |
| `BankboteServiceTest` | the whole service against `FakeHibiscus` and three `FakeErpNext`, with notification, health and log without secrets and personal data, without statements |
| `BankbotePayPalServiceTest` | the whole service against `FakeHibiscus`, two `FakePayPal` behind one address (`PayPalFront`) and two `FakeErpNext`: backfill over more than 31 days, each source to its company, fees with both signs, several currencies, unmapped currency, change from `P` to `S`, PayPal unreachable, foreign `account_id`, health and log without PayPal values |
| `BankboteQontoServiceTest` | the whole service without Hibiscus Server against two `FakeQonto` behind one address (`QontoFront`) and two `FakeErpNext`: backfill, each organization to its company, a second run, change from pending to completed, a refused key, a reversed transaction, health and log without Qonto values |
| `BankboteStripeServiceTest` | the whole service against `FakeHibiscus`, two `FakeStripe` behind one address (`StripeFront`) and two `FakeErpNext`: each source to its company, gross and fee rows, refund and payout, a balance transaction that becomes available, Stripe down, the key of another account, health and log without a value from Stripe |
| `StatementDocumentDeliveryTest` | statements in the mode `document`: Bank Statements with path, year and number only from the Hibiscus default, `ping` once per run and only when needed, also together with the transactions, an unreachable `ping` pauses the target, without the app, with API 2, unreadable or unreachable no statements and no attachment, second run, the same statement for two accounts, deleted document, `created: false`, 403, 404, 417 and `PdfReadError`, responses with another bank account, another SHA-256 or not private, two targets in different modes |
| `StatementNumberTest` | year and number only from a path exactly in the Hibiscus default, see [Hibiscus Server](hibiscus.md#electronic-statements) |
| `BankboteStatementDocumentsServiceTest` | the whole service with three targets: documents with the app, attachments, documents without the app; mode per target in health and log, without names, paths, bank accounts and full IBANs, second run |
| `BankboteStatementsServiceTest` | the whole service with statements from a directory as from Hibiscus, health and log without names, paths and full IBANs, second run |
| `ReportsTest`, `DeliveryHealthIndicatorTest`, `TriggerControllerTest` | summary, log, health, endpoints only from loopback |
| `ProbePortTest` | the probe port answers only `GET` and `HEAD` of liveness and readiness, with the status alone, also after a failed run, and everything else with 404; the main port keeps everything; a faulty probe port and a separate management server prevent the start |

What can only be checked against a real Hibiscus Server and a real ERPNext is described in the [README](../README.md#what-is-tested-and-what-is-not) and in [Operation](operation.md#the-service-user-in-erpnext).

## The app

The app needs Python 3.14, and for its tests with Frappe a bench with Frappe and ERPNext 16 and a site with ERPNext. Without a bench, the modules without a Frappe import (`bankbote/rules.py`, `bankbote/about.py`, `bankbote/bank_transaction_fields.py` and those of the reconciliation listed in `pyproject.toml`) and the tests that only read files run:

```bash
python3.14 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
.venv/bin/pytest           # the tests without bench, testpaths in pyproject.toml
.venv/bin/pytest --cov     # with coverage of the modules without Frappe; fails below 100 %
```

`requirements-dev.txt` also names einvoice-parser, the e-invoice reader of the app family, at the same commit as `pyproject.toml` (a test checks that both name it alike and that the installed one is that commit; pip fetches it from GitHub with git, and Dependabot does not update a dependency pinned to a commit, so a newer commit is an update by hand in both files; the library raises its version with every change from `0.1.0.dev1` on, so `pip install -r requirements-dev.txt` updates an existing environment to a newer commit; an environment that still has `0.1.0.dev0` takes it once with `pip install --force-reinstall --no-deps` and the line of `requirements-dev.txt`, because pip keeps an installed copy of the same version number), and pins what it needs, `pypdf` and `cryptography`, within the ranges it asks for; `pypdf` is also what the tests build PDFs with an embedded e-invoice with. The rules of the page that decide between the data and the image of a document (`data_view.js`) are tested by running the file with Node, which GitHub's runners have; without Node on your machine those tests are skipped.

With a bench:

```bash
cd $PATH_TO_YOUR_BENCH
bench get-app --soft-link ~/src/bankbote
bench --site <site> install-app bankbote
bench --site <site> set-config allow_tests true
bench --site <site> run-tests --app bankbote --coverage
```

The tests with Frappe create invented companies, bank accounts and users and commit them, because their HTTP requests run in their own threads with their own database connection (`bankbote/tests/helpers.py`); use a site only for tests. A local bench is not necessary: the CI job `frappe` builds one.

| Test | checks |
|---|---|
| `test_rules.py` | year, number, file name, source path, content, SHA-256 and title of a delivered statement |
| `test_reconciliation_*.py` | amounts, facts, tokens, reasons and ranking, transfers, allocation, early payment discount and view models of the reconciliation ([Reconciliation](reconciliation-matching.md)); the pure modules import no Frappe |
| `test_bank_transaction_fields.py` | names, types, properties and order of the fields of the structured bank data that the app creates and names in `ping` |
| `test_structured_fields.py` | the fields in a site after installation and migrate, a second migrate, a field created by hand, `ping`, a bank transaction with all fields through the REST API with the role Bankbote |
| `test_doctype_files.py`, `test_app_files.py` | definition of the DocType according to the contract with the connector, package data, hooks, the version against that of the connector, no further changes to ERPNext |
| `test_menu.py`, `test_about_files.py`, `test_translations.py` | sidebar, dock entry and workspace with icons the desk has (`tests/desk_symbols.txt`); the "About Bankbote" block; every German line |
| `test_bank_statement.py` | what Accounts User, Accounts Manager and the service user see and may do, User Permissions on Company, deleting with the file, a statement created by hand through the REST API, the unique index |
| `test_api.py` | `ping` and `deliver_statement` over HTTP with every status of the [API](app.md#api), simultaneous requests, removal of the file |
| `test_role.py` | permissions of the role, standard permissions of the other roles, role created by hand, second migrate |
| `test_desk.py` | workspace, sidebar, ERPNext dock, block, the page of the workbench and connections on the bank account in a site |
| `test_reconciliation_settings_rules.py`, `test_reconciliation_header.py` | the rules of the Reconciliation Settings and the header of the workbench without a bench (`bankbote/reconciliation/settings.py`, `header.py`, covered to 100%) |
| `test_reconciliation_files.py` | module, DocType, page and Vue bundle of the workbench from their files, the keys of the page, and that the transport imports nothing of it |
| `test_reconciliation_page_contract.py` | every key the page reads from a view model against `views.KEYS` and `view_keys.js`, and the server methods it calls; `workbench_samples.py` writes sample view models for looking at the page |
| `test_reconciliation_layout.py` | the layout of the workbench: the widths of the panes and their separators (`layout.js` and the store, run with Node), the description that shows two lines (`description_clamp.js`), the row that stands in while its detail loads (`detail_in_view.js`), and from the components that rows, head, facts and candidates do not wrap, that the header is one row, that the document pane and the capture form cut no amount and no button |
| `test_workbench_harness.py` | the fixtures of the [harness of the workbench](#the-harness-of-the-workbench): the keys of the view models, the cases they cover, only invented data, and that the app neither imports nor bundles the harness |
| `test_reconciliation_settings.py`, `test_reconciliation_api.py` | the settings in a site with their rules and permissions; `context` and `check_access` over HTTP and directly |
| `test_reconciliation_reading.py` | what the workbench reads in a site ([Reconciliation Workbench](reconciliation.md#what-the-workbench-reads)): list, detail, preview, transit, permissions and the number of queries, on a company with a full chart of accounts that `tests/reconciliation_site.py` makes |
| `test_reconciliation_provider_contract.py` | without a bench: which provider of rule proposals the workbench uses, every shape of interface 1 and what a person was shown (`provider_contract.py`, covered to 100%) |
| `test_reconciliation_providers.py` | in a site, with the fake provider `reconciliation_fake_provider.py` registered under the hook through `patch_hooks`: no provider, interface 1, older and newer interfaces, failing and misfitting calls, refusals, `record_manual` rolling the booking back ([Rule proposals](reconciliation.md#rule-proposals)) |
| `test_reconciliation_provider_wiring.py` | the fake provider wired into the methods of the page: proposals in list and detail, bookings and undos recorded, a failed record rolling back only its row, an undo with nothing recorded by hand, no provider |
| `test_reconciliation_payment_schedule.py` | the payment schedule of an invoice the workbench pays: one term, several terms, a partial payment across terms, two invoices in one payment, an invoice without a template, undo, a schedule other than expected rolled back |
| `test_vat_share.py` | without a bench: `tests/vat_share.py`, which stands in for the functions of ERP-Germany that compute the tax in a payment, against `tests/vat_share_cases.json`, an unchanged copy of `tests/vat_share_cases.json` of ERP-Germany. The rules are tested with this stand-in, so that they need no bench and no ERP-Germany; when the cases change there, copy the file again |
| `test_interface_vat_transfer.py` | in a site: the transfer of output tax in vouchers of other apps ([Interfaces](interfaces.md)). Without ERP-Germany, `tests/tax_regime_rows.py` stands in for its tax regime |
| `test_reconciliation_vat_share_site.py` | in a site with ERP-Germany only: its functions against the same cases, and the tests of the transfer again with nothing standing in for it |
| `test_reconciliation_posting.py` | what the workbench books in a site ([Reconciliation Workbench](reconciliation.md#what-the-workbench-books-and-how)): every kind of voucher, every refusal, undo, drafts, holds, duplicates, two people on one row and the pitfalls of ERPNext's posting functions |

Before the installation, the job `frappe` in `app.yml` creates the role `Bankbote` by hand, as the connector's instructions used to require, installs the app, runs `bench migrate` twice and then compares the permissions on Bank Transaction and Bank Account (`bankbote/tests/ci.py`), builds the assets of the app with `bench build --app bankbote` and checks the page, the DocType and the bundle of the workbench, runs the tests with coverage, installs ERP-Germany at one commit and runs the tests that need it, removes the app and checks the site without it.

**Icons:** `bankbote/tests/desk_symbols.txt` lists the symbols of the sprites of Frappe 16.61.0 and ERPNext 16.61.0. For a new version, list the `<symbol>` elements with `id` `icon-…` or `es-…` again from the files under `app_include_icons` in their `hooks.py`.

### Golden previews

`bankbote/tests/reconciliation_golden_previews.json` holds what the workbench showed and cost before a change to it: the previews of every kind of voucher of a company with their digests (`GoldenPreviewTest` in `test_reconciliation_posting.py`) and the absolute number of queries of the list of 3 and of 33 rows, the detail of a row and the preview of 1 and of 10 invoices (`GoldenQueriesTest` in `test_reconciliation_reading.py`). The tests compare character for character and count for count; nothing is normalised. Fixed document names (the `docname` of the helpers in `tests/reconciliation_site.py`, passed to `insert(set_name=…)`) and a frozen day (`IntegrationTestCase.freeze_time` of Frappe, `frappe/tests/classes/context_managers.py`, which needs `freezegun` from `bench setup requirements --dev`) keep every value the same from run to run. Without a bench, `PreviewAsOnUpstreamTest` in `test_reconciliation_views.py` pins the digests of payment previews built from invented data the same way.

The file names the commit it was recorded on (`upstream_commit`), the versions of Frappe and ERPNext and the day of the recording. The comparison runs only on those versions, because a preview of another version may differ for reasons of that version and comparing it would prove nothing. On a site with other versions both classes are skipped before they build anything, with the recorded and the running versions as the reason (`require_golden_versions` in `tests/reconciliation_site.py`); with the variable `BANKBOTE_GOLDEN_REQUIRED=1` the same difference fails instead, so the comparison cannot pass by being skipped where it has to run. `GoldenVersionsTest` in `test_reconciliation_reading.py` checks both. To record, check out the named commit with only the tests of the change on top (the app's own code unchanged), then run both classes with the variable `BANKBOTE_RECORD_GOLDEN=1`, which writes the file instead of comparing:

```bash
BANKBOTE_RECORD_GOLDEN=1 bench --site <site> run-tests --app bankbote --module bankbote.tests.test_reconciliation_posting --case GoldenPreviewTest
BANKBOTE_RECORD_GOLDEN=1 bench --site <site> run-tests --app bankbote --module bankbote.tests.test_reconciliation_reading --case GoldenQueriesTest
```

The file in the repository was recorded on the image `frappe/erpnext:v16.61.0` (Frappe 16.62.0, ERPNext 16.61.0), on a bench whose `sites/assets` points to the image's built assets. The CI job `frappe` builds the moving head of `version-16`, so there both classes are skipped with the reason above. The CI job `golden` of `.github/workflows/app.yml` reads the versions from the file, builds a bench with Frappe and ERPNext at exactly those tags (`v16.62.0` and `v16.61.0`) and runs both classes with `BANKBOTE_GOLDEN_REQUIRED=1`; a file recorded again on other versions moves that job with it. To compare locally the same way:

```bash
BANKBOTE_GOLDEN_REQUIRED=1 bench --site <site> run-tests --app bankbote --module bankbote.tests.test_reconciliation_posting --case GoldenPreviewTest
BANKBOTE_GOLDEN_REQUIRED=1 bench --site <site> run-tests --app bankbote --module bankbote.tests.test_reconciliation_reading --case GoldenQueriesTest
```

### The harness of the workbench

`bankbote/tests/workbench_harness/` shows the Reconciliation Workbench in a browser without a bench: the real page script and the real components, built with the esbuild and Vue versions of Frappe 16, against a stand-in for the desk and answers of the server that the modules of the reconciliation build from invented data. It is for looking at a change of the page before it reaches a site and for screenshots of the documentation; it is development tooling that the app neither imports nor bundles, and the only place of the repository with a `package.json`. How to run it, what its fixtures cover and how it measures the jump between two bank transactions is in its [README](../bankbote/tests/workbench_harness/README.md).

### Pictures of the README

The pictures of the workbench in the README and in `README.de.md` are under `docs/bilder/`, as in the sibling apps: PNG in the light theme, the German interface, in a table of two columns, each with an alt text and a caption in the language of its README. They are taken in a window of 1600 × 1000 pixels, the width from which the document stands beside the booking, and cut to the page itself, from the title to the right edge of the panes (or to the large view where it is open), without the harness's stand-in of the desk's sidebar; so they hold more per pixel than a picture of the whole window and are shown 400 pixels wide instead of the 280 of the sibling apps. They are brought down to 256 colours. `readme.mjs` in the harness makes all of them from the fixtures, deterministically: the same fixtures and the same Chromium give the same files.

```bash
cd bankbote/tests/workbench_harness
(cd ../../.. && .venv/bin/python -m bankbote.tests.workbench_harness.fixtures bankbote/tests/workbench_harness/dist)
nix shell nixpkgs#chromium nixpkgs#pngquant -c node readme.mjs     # writes ../../../docs/bilder/*.png
```

It finds `chromium` and `pngquant` on the `PATH`, or takes `--chromium <path>` and `--pngquant <path>` (or the variables `CHROMIUM` and `PNGQUANT`); `--out <folder>` writes elsewhere. Each entry of `PICTURES` in `readme.mjs` is one picture. `test_workbench_harness.py` checks that every picture under `docs/bilder/` is shown by both READMEs and every picture they show is there. The one picture there that is not of the workbench is the figure of the Bankbote, `bankbote-bote.svg`, which both READMEs show at the top in place of the logo tile; the logo tile stays the icon of the app in the desk.

## Integration tests

The integration tests under `connector/src/integrationTest` run Bankbote against real servers in containers. They have their own source set and their own Gradle tasks, are outside the coverage gate of the unit tests and do not run with `./gradlew check`. Where a real server is missing, they also use the fake servers of the unit tests.

| Task | Tag | Server | Duration, memory |
|---|---|---|---|
| `./gradlew hibiscusTest` | `hibiscus` | Hibiscus Server 2.12.4 from the image of encircle360-oss/hibiscus-server-image with MariaDB 11.8 | locally about 40 s after loading the images; Hibiscus Server up to about 500 MiB, MariaDB about 150 MiB, plus the JVM of the tests |
| `./gradlew erpnextTest` | `erpnext` | ERPNext 16.61 from the image of [ERP-Germany](https://github.com/encircle360-oss/erp-germany) with MariaDB 11.8 and Redis, for `ErpNextStatementDocumentsIT` with the app Bankbote from this checkout; plus Hibiscus Server with MariaDB for the whole chain | locally about 7 min after loading the images, of which about 1.5 min per test class for a new site; ERPNext (gunicorn with two workers) about 300 MiB, MariaDB about 250 MiB, Redis a few MiB; the whole chain together with Hibiscus Server under 1.5 GiB |

You need a Docker that Testcontainers can reach, and a JDK 25. Every task has a time limit (`hibiscusTest` 10 min, `erpnextTest` 20 min), and every wait for a container has a deadline: `LogOrExit` waits for a line of output and fails at once with the exit code and the end of the output if the container ends before that; `Readiness` waits through refused connections, closed handshakes, timeouts and 5xx. A failed test carries the end of the servers' logs with masked passwords (`ServerLogOnFailure`). Every test class starts its containers itself and holds them together with Testcontainers; Testcontainers' helper `ryuk` cleans up after an abort. Run the suites one after the other, not at the same time.

**Hibiscus Server:** the test generates the master password and the database password on every run, puts them into the container as read-only files and starts the server with a read-only root file system. On start, the server creates the vendor's schema in MariaDB; `HibiscusServer.start` then waits with `Readiness` for up to three minutes until `konto/list` answers with 200, and until then treats refused connections, closed handshakes, timeouts and 5xx as "not ready yet"; only at the end of the deadline does the start fail, with the end of `/data/jameica.log`. If a test fails, `ServerLogOnFailure` attaches the last lines of `/data/jameica.log`, with masked passwords, to the report. `HibiscusFixtures` writes invented accounts and transactions over JDBC into the tables `konto` and `umsatz`; the server sees them at once. `HibiscusServer.certificateFromKeyStore()` takes the certificate from `/data/cfg/jameica.keystore`, as [Operation](operation.md#the-certificate-of-the-hibiscus-server) describes. The results are in [Hibiscus Server](hibiscus.md#checked-against-a-running-server).

**ERPNext:** the site is called `localhost`, because Frappe chooses the site by the host of the request and the tests reach it at `http://localhost:<port>`. A script in the container writes the common configuration, creates the site with ERPNext only, generates its encryption key before gunicorn starts with several workers (otherwise workers can generate different keys, and an API secret can no longer be decrypted), and then starts gunicorn as the image does. `ErpNextFixtures` sets up, through the REST API as Administrator, the setup wizard, a second company, bank, ledger and bank accounts and the service user; it sets the service user's permissions through the Permission Manager, as an administrator would, and shares bank accounts as with the share button of the desk. `ErpNextStatementsIT` checks the statements: which permissions attaching needs and what else they allow, who sees the files, how Frappe names files, stores identical content and forms `content_hash`, and that a delivery uploads nothing twice across accounts, runs and deleted files. `ErpNextPayPalIT` delivers through the fake PayPal into bank accounts without IBAN, found through `bank_account_no`, with a separate ledger account per currency (EUR and USD), and checks gross and fee rows, the rejection by ERPNext for a ledger account in another currency, and the second run. `ErpNextStatementDocumentsIT` checks the statements as documents of the app Bankbote on a separate site, on which `ErpNextServer.startWithApp` installs the app from this checkout: Gradle names the root directory in the system property `bankbote.app`, the container gets `bankbote/` and `pyproject.toml` mounted read-only, copies them to `apps/bankbote` and, as the image does for its own apps, creates a `.pth` file, without pip and without network; `bench new-site` then installs ERPNext and the app. Frappe reads every uploaded PDF; the tests therefore send small, valid PDF files (`Pdfs`). The results are in [Operation](operation.md#the-service-user-in-erpnext).

**Images:** every image, including `testcontainers/ryuk`, is listed with tag and digest in `connector/src/integrationTest/images/Dockerfile`, which Dependabot keeps up to date. The tests read it; `connector/build.gradle.kts` gives Testcontainers the `ryuk` image through `TESTCONTAINERS_RYUK_CONTAINER_IMAGE`. A variable `BANKBOTE_IMAGE_<STAGE>` replaces an image, for example one you built yourself:

```bash
(cd ../../hibiscus-server-image && ./build.sh)       # builds hibiscus-server:local
BANKBOTE_IMAGE_HIBISCUS_SERVER=hibiscus-server:local ./gradlew hibiscusTest
```

## Style

- Java 25, Spring Boot 4, google-java-format through Spotless; `javac` with `-Xlint:all -Werror`.
- The app: Python 3.14, `ruff` with the configuration in `pyproject.toml`, tabs as in the Frappe ecosystem; English as the source language of the user interface, German in `bankbote/translations/de.csv`.
- Code, comments, commits, documentation, issues and pull requests in English; `README.de.md` is the German entry point.
- Money is `BigDecimal`, never `double`; amounts are never rounded, but read exactly or rejected.
- Whatever carries secrets or personal data has a `toString()` that does not show them.
- Comments state a condition the code cannot show, never the history of a change.
- Dependencies only when there is no way without: today they are Spring Boot with Web MVC, Actuator and Validation; HTTP goes through `java.net.http`, JSON through Jackson's tree model from Spring Boot. Anything added is pinned exactly and justified.

## CI

| Workflow | Jobs |
|---|---|
| `tests.yml` | `./gradlew check` in `connector/`: tests, format, coverage; in pull requests only when they touch `connector/` |
| `app.yml` | the app: tests without a bench with coverage, Frappe's semgrep rules, and in a site with Frappe and ERPNext `version-16` installation over a role created by hand, two migrates, the tests with coverage and the removal; only when a change touches the app, `pyproject.toml`, `requirements-dev.txt`, the README, `docs/app.md` or `connector/build.gradle.kts` (the version) |
| `integration-erpnext.yml` | `./gradlew erpnextTest` in pull requests that touch the ERPNext client, delivery, configuration, the suite or the build, on `main` and weekly, with a 35 min time limit; a failed weekly run opens or adds to an issue. The image is large and a new site takes minutes, so not in every pull request |
| `integration.yml` | `./gradlew hibiscusTest` in every pull request that touches `connector/`, on `main` and weekly: the suite takes about one minute, and the weekly run notices changes to images or runners between pull requests |
| `linters.yml` | pre-commit: file hygiene, `shellcheck`, `hadolint`, `zizmor`, Spotless, `ruff` |
| `security.yml` | `gitleaks` over the whole history, `zizmor`, Trivy over the libraries of the executable jar, CodeQL for Java and Python |
| `image.yml` | native image and container from `connector/` for `linux/amd64` and `linux/arm64` on dedicated runners, smoke test with invented credentials, hardened and with probe port; plus the release files: the native program, copied from the tested image, checked on a runner of its platform with `check-glibc.sh` and as a systemd service with the smoke test, the executable jar from `./gradlew bootJar` with Java 25 likewise and with SBOM, both named after the version, with `SHA256SUMS`, as the artefact `release-files`. In pull requests that touch the service, its build, the scripts or `docs/without-containers.md`. Publishes only when `release.yml` calls it: it then checks that the pushed image contains the same program, and attests the files before the image gets its tags |
| `release.yml` | on a tag `vX.Y.Z`: checks the tag against `version` in `connector/build.gradle.kts`, `__version__` in `bankbote/__init__.py` and `CHANGELOG.md`, publishes `ghcr.io/encircle360-oss/bankbote-connector:X.Y.Z` and `:X.Y` with SBOM and provenance, and creates the GitHub release with the section from the changelog, with the files from `image.yml`: `bankbote-connector-X.Y.Z.jar`, `bankbote-connector-X.Y.Z-linux-amd64`, `bankbote-connector-X.Y.Z-linux-arm64`, `SHA256SUMS` and the SBOMs `bankbote-connector-vX.Y.Z-amd64.spdx.json`, `-arm64.spdx.json` and `-jar.spdx.json` |

All Actions are pinned by commit SHA with the version as a comment, the base images and the images of the integration tests by digest, Gradle by the SHA-256 of the distribution, the plugins and libraries exactly (the libraries through Spring Boot's BOM). Dependabot proposes updates weekly, with a waiting period of seven days.

## A release

Connector and app share one version and one tag. The app writes it in PEP 440 form: `X.Y.Z` in the connector is `X.Y.Z` in the app, `X.Y.Z-SNAPSHOT` is `X.Y.Z.dev0`. `bankbote/tests/test_app_files.py` compares the two in every run of `app.yml`, and `release.yml` compares the tag with both.

1. Set `version` in `connector/build.gradle.kts` and `__version__` in `bankbote/__init__.py` to `X.Y.Z`, and add the section `## [X.Y.Z] - YYYY-MM-DD` to `CHANGELOG.md`, through a pull request.
2. After the merge, put the tag `vX.Y.Z` on the merge commit. `release.yml` builds, checks and publishes the image and attaches to the GitHub release the jar `bankbote-connector-X.Y.Z.jar`, the native programs `bankbote-connector-X.Y.Z-linux-amd64` and `bankbote-connector-X.Y.Z-linux-arm64`, `SHA256SUMS` over these three, and the SBOMs of the two images and of the jar; the three files are attested like the image, see [Running without containers](without-containers.md#download-and-verify). A site installs the app with `bench get-app … --branch vX.Y.Z`.
3. After that, set `version` to the next `-SNAPSHOT` and `__version__` to the matching `.dev0`.
