# Operation

> This page describes operation as the tests check it, against a running Hibiscus Server and a running ERPNext 16 in the CI; the steps that only real systems can confirm are named as such. The first production use of Bankbote is still ahead, see the [status](../README.md#bankbote).

## The image

`ghcr.io/encircle360-oss/bankbote-connector:<version>`, the image of the Bankbote Connector service, contains only the native image `/bankbote` on a base without a shell that has nothing but glibc, CA certificates and time zones. It runs as the user `nonroot` (UID 65532), for `linux/amd64` and `linux/arm64`. Each release also carries an SBOM (SPDX) and a provenance attestation per platform, which can be checked with `gh attestation verify oci://ghcr.io/encircle360-oss/bankbote-connector:<version> --owner encircle360-oss`. Up to 0.3.0 the image was called `ghcr.io/encircle360-oss/bankbote`, see [From 0.3.x to 0.4.0](#from-03x-to-040-new-name-of-the-image). To build the image yourself, run `docker build -f connector/Containerfile -t bankbote-connector connector` in the root directory of the repository; building the native image needs several GB of memory.

Without a container, Bankbote runs as an executable jar with Java 25 or as the same native program that is in the image; every release from 0.4.1 on carries both, see [Running without containers](without-containers.md).

The native image starts in a fraction of a second and needs little memory; there is no JVM in the image.

The working directory of the image is `/`. Spring therefore reads `/config/application.yaml` without any further argument, see [Configuration](configuration.md).

**Run it hardened.** Bankbote needs no capabilities, no new privileges and no writable root file system, but it does need a **writable `/tmp`**: the embedded Tomcat creates its working directory there at startup and does not start without it (`Unable to create tempDir. java.io.tmpdir is set to /tmp`). A small tmpfs is enough; Bankbote writes nothing else:

```bash
docker run --read-only --tmpfs /tmp --cap-drop ALL --security-opt no-new-privileges \
  --network container:hibiscus \
  -v ./config:/config:ro -v ./secrets:/run/secrets:ro \
  ghcr.io/encircle360-oss/bankbote-connector:<version>
```

This is how the CI smoke test starts the image on both platforms. In Kubernetes this is an `emptyDir` on `/tmp`, see [Kubernetes](#kubernetes-next-to-the-hibiscus-server).

## Network namespace

Bankbote listens on `127.0.0.1:8089` and is meant to run in the **network namespace of the Hibiscus Server**, so that the two reach each other over loopback and nobody else reaches Bankbote:

- **Kubernetes:** Bankbote as a second container in the pod of the Hibiscus Server. Both share the namespace; `https://127.0.0.1:8080` is the Hibiscus Server, `http://127.0.0.1:8089` is Bankbote.
- **docker:** `docker run --network container:<hibiscus>` or, in compose, `network_mode: "service:hibiscus"`.

In compose, hardened:

```yaml
services:
  hibiscus:
    image: ghcr.io/encircle360-oss/hibiscus-server:<version>
    # database, volumes and master password as in the documentation of this image
  bankbote:
    image: ghcr.io/encircle360-oss/bankbote-connector:<version>
    network_mode: "service:hibiscus"
    read_only: true
    tmpfs:
      - /tmp
    cap_drop: [ALL]
    security_opt: ["no-new-privileges:true"]
    volumes:
      - ./config:/config:ro
      - ./secrets:/run/secrets:ro
```

A health check by docker or compose (`HEALTHCHECK`, `healthcheck:`) does not work: it runs as a command inside the container, and the image has neither a shell nor `curl`.

Outbound, Bankbote needs HTTPS to each ERPNext site and, with PayPal, to `api-m.paypal.com`, with Qonto, to `thirdparty.qonto.com`, and nothing else. A network policy can restrict outbound traffic to exactly these addresses.

## Files

| Path in the container | Content |
|---|---|
| `/config/application.yaml` | the configuration, see [Configuration](configuration.md); optional if everything comes from environment variables or arguments |
| freely chosen, for example `/run/secrets/…` | master password, certificate of the Hibiscus Server, API key and API secret per target, client ID and secret per PayPal merchant, login and secret key per Qonto organization, one file each |
| `/tmp` | writable, for example as a tmpfs: working directory of the embedded Tomcat |
| freely chosen, for example `/statements` | only with [statements](#electronic-statements): the folder `hibiscus/kontoauszuege` from `/data` of the Hibiscus Server, read-only, for example `-v ./hibiscus-data/hibiscus/kontoauszuege:/statements:ro` if `/data` is a directory `./hibiscus-data` of the host. Both images run as user 65532, so Bankbote can read what Hibiscus stores |

User 65532 must be able to read the files; mount them read-only. In Kubernetes, secrets as a volume fit; the master password should be a secret of its own that only this pod mounts.

Bankbote reads secrets only at startup. After a key changes, restart Bankbote.

## The certificate of the Hibiscus Server

Bankbote trusts exactly one certificate for the Hibiscus Server. Jameica creates it itself at its first start, self-signed, with `CN=<name>, O=Jameica Certificate` and without a subjectAlternativeName, and keeps it under the entry `jameica` in the key store `/data/cfg/jameica.keystore`, which the master password opens.

The safest way to get the certificate is **from the key store**, without having to trust the connection. With the image `ghcr.io/encircle360-oss/hibiscus-server` and the `keytool` of a JDK:

```bash
docker cp hibiscus:/data/cfg/jameica.keystore ./jameica.keystore
keytool -exportcert -rfc -alias jameica -keystore jameica.keystore \
  -storepass:file /run/secrets/hibiscus/master-password > certificate.pem
rm jameica.keystore
```

The copy of the key store contains the private key of the server; delete it again at once.

If you fetch the certificate over the connection, from the shared namespace, compare its fingerprint with the one from the key store (`keytool -list -v -alias jameica -keystore …`) before the file goes into Bankbote:

```bash
openssl s_client -connect 127.0.0.1:8080 -showcerts </dev/null 2>/dev/null \
  | openssl x509 -outform PEM > certificate.pem
openssl x509 -in certificate.pem -noout -fingerprint -sha256
# or without openssl: keytool -printcert -sslserver 127.0.0.1:8080 -rfc > certificate.pem
```

Web-Admin does not show the fingerprint of the server's own certificate: the list of certificates there (`/webadmin/`, and likewise `/webadmin/rest/certs/list`) contains only the certificates Jameica trusts, not its own. The integration tests take the certificate from the key store and check that the server presents exactly this one.

If Jameica creates a new certificate, for example on a new volume, Bankbote refuses the connection until the new file is mounted and Bankbote has been restarted.

## The Hibiscus Server

- Jameica's Web-Admin must be running, with HTTPS and login, as by default (`listener.http.ssl=true`, `listener.http.auth=true`). Bankbote reads the JSON beans under `/webadmin/rest/hibiscus/…`.
- Keep `json.indent` greater than 0 (default 2) so that the server sends `application/json`; it sends it without a `charset` but writes UTF-8, and that is how Bankbote reads it. Without a content type, Bankbote reads the response as ISO-8859-1.
- Right after startup, the server briefly refuses connections, closes the TLS handshake or answers with HTTP 500, because it registers the JSON beans only after the web server. If Bankbote starts together with it, the first run can fail because of this; Bankbote repeats a run that could not read the source once, after `bankbote.notify-delay`. A `bankbote.backfill-from` that is set is not lost in the process, see [Backfill](#backfill).
- The user name can be anything, but it must not be empty; with an empty name the server answers 401, and Bankbote does not start at all with an empty `bankbote.hibiscus.username`.
- **Notification:** set the notification URL of the Hibiscus Server (`notify.url`) to `http://127.0.0.1:8089/notify`. With the image [hibiscus-server-image](https://github.com/encircle360-oss/hibiscus-server-image) this is done through its environment variable `HIBISCUS_NOTIFY_URL`: the image rewrites the setting from it at every start, and an entry in the server's web interface only lasts there until the next restart. The notification comes per account after the balance fetch; if "Saldo abrufen" (fetch balance) is off for an account, it does not come, and the schedule fetches that account's transactions. Details under [Hibiscus Server](hibiscus.md#the-notifyurl-notification).
- The server may or may not fetch pending transactions (`umsatz.fetchnotbooked`, default `false` for the Payment-Server); Bankbote never delivers them.

## The service user in ERPNext

In each ERPNext, create a user of its own just for Bankbote, as a *System User*, with a role of its own, for example "Bankbote", and only this role, and generate a key and secret for it under *API Access*. Set the permissions of the role in the *Role Permissions Manager*, not in the DocType definition:

| DocType | Permissions |
|---|---|
| Bank Transaction | Read, Create, Submit |
| Bank Account | Read |

The suite `erpnextTest` creates exactly this role in a real ERPNext 16.61 and shows (see [Development](development.md#integration-tests)):

- **Enough:** with these permissions, Bankbote reads the bank accounts of all companies of the site, finds existing transactions and creates transactions with `docstatus` 1, which ERPNext submits in the same request. This needs no further permissions, for example on Currency or Company; ERPNext fills in the company itself from the bank account.
- **The role cannot submit a draft:** that needs the Write permission on Bank Transaction (HTTP 403 with `PUT … {"docstatus": 1}` as with `frappe.client.submit`). Bankbote therefore submits no draft. If ERPNext holds a `transaction_id` of Bankbote as a draft, for example one created by hand, the transaction counts as failed with the message `… holds b1-…-1 as a draft; submit or delete it there`, and Bankbote does not create it a second time. A person submits or deletes the draft.
- **No more:** the key reads no sales invoices, postings (GL Entry), customers, ledger accounts and no individual users (HTTP 403), creates no bank accounts, changes and deletes none (403), and cancels and deletes no bank transactions (403). It can list **the names** of all users (their email addresses) and of all companies of the site; Frappe allows that to every System User.

For an ERPNext with several companies, a User Permission on *Company* can additionally restrict the user to the companies whose accounts Bankbote delivers; this is not tested.

**With the Bankbote app** ([App](app.md)), the role need not be created by hand: the app brings the role "Bankbote" with these permissions, plus Read and Create on its DocType Bank Statement. A role of the same name already created by hand stays correct; the App workflow shows this with a real site ([App](app.md)). The suite `erpnextTest` gives the service user only the app's role and shows that it is enough for transactions and statements.

### Permissions for statements

Only needed if Bankbote delivers [statements](#electronic-statements). Without `bankbote.statements.directory`, the role stays as above.

This section applies to targets with `statement-mode: attachment`, the default. For a target with `statement-mode: document`, the service user needs only the app's role "Bankbote" and no shared bank account, see [Attachment or document](#attachment-or-document).

Frappe 16 lets only someone who may **write this document** attach a file to a document: `upload_file` and `frappe.client.attach_file` check this first (`frappe/handler.py`, `check_write_permission`), and every creation of a File document with `attached_to_*` checks it again (`frappe/core/doctype/file/file.py`, `validate_attachment_references`). The role above with Read on Bank Account is not enough for that. The smallest grant is:

| What | How | Shown by |
|---|---|---|
| Write on exactly the bank accounts that Bankbote delivers to | in ERPNext, open each of these bank accounts, *Share* (Teilen) with the service user, "Can Write" ("Kann schreiben"); the role stays at Read on Bank Account | attaching to a shared bank account 200, to a bank account that is not shared 403 |

What is not needed in addition, because Frappe gives it to every System User (role "All" on File with Read, Create, Write and Delete):

- **Reading the attachments of a bank account:** list of File with `attached_to_doctype` and `attached_to_name` with the role as above: 200. Frappe shows the attachments of the DocTypes the user may read.
- **Creating the folder:** `frappe.core.api.file.create_new_folder` with the role as above: 200. The folder then belongs to the service user.

What the suite `erpnextTest` (`ErpNextStatementsIT`) has shown on this in a real ERPNext 16.61:

| Attempt | Without Write on the bank account | Consequences |
|---|---|---|
| `frappe.client.attach_file` to the bank account | 403 | – |
| `upload_file` with `doctype` and `docname` | 403 | – |
| `POST /api/resource/File` with `attached_to_doctype` and `attached_to_name` | 403 | – |
| upload the file without attachment, private, in the folder | 200 | only the service user and the Administrator see it; a user with the role Accounts User gets 403 on document and file and does not see it in the folder's list. Useless for accounting |
| then add `attached_to_*` to the same file | 403 | – |
| Write on Bank Account in the **role** | attaching 200 | the key may change **every** bank account of the site, including those of suppliers and customers, for example their IBAN (`PUT` 200). Not recommended |
| Write by **sharing** individual bank accounts | attaching 200, to others 403 | the key may change exactly these bank accounts (`PUT` 200), others not (403). ERPNext records changes to bank accounts in the version history with the service user as author |

An attached private statement is readable by everyone who may read the bank account (Accounts User: document and download 200), and by nobody else. In addition, every System User, and so the service user too, can make files they uploaded themselves public and delete them; Bankbote never does either.

If ERPNext refuses the attachment with 403, Bankbote counts the statements of this account as failed with the message `… refused to attach a statement to the bank account (HTTP 403); the service user needs write access to this Bank Account` and continues with the next account.

For each account, the ERPNext needs exactly one bank account with "Is Company Account" and the IBAN of the account, with or without spaces. If there is none or there are several, Bankbote delivers nothing for this account and says so in the summary.

**The address must name the site.** Frappe chooses the site by the host of the request. `bankbote.targets[n].url` is therefore the address under which the site is known, for example `https://erp.unternehmen-a.example.com`; ERPNext answers the address of a container or an IP address with 404, as long as no reverse proxy in front of it sets the host of the site.

For a first check against a real ERPNext, a copy of the site with one account and `backfill-from` set to a few days is suitable:

1. Start Bankbote and read the log of the first run.
2. In the copy, look at the bank transactions created: company, bank account, amounts, side, purpose, reference, counterparty account, submitted.
3. `curl -X POST http://127.0.0.1:8089/run` and check that the second run counts everything as existing.

### An account without an IBAN

Bankbote delivers an account that the Hibiscus Server holds without an IBAN, such as a card account, by its account number:

1. In the configuration, `bankbote.accounts[n].account-number` with the account number as the Hibiscus Server shows it for the account, and `target`, see [Configuration](configuration.md#accounts).
2. In ERPNext, a bank account of the company ("Is Company Account") without an IBAN, with the same number in the field *Bank Account No* (`bank_account_no`), with or without spaces, and a ledger account of its own. Exactly one bank account of the company may hold the number. The service user needs nothing in addition.

Log, summary and health output show the number only masked, in the health output under `account` instead of `iban`. In the configuration and in ERPNext it is in full; whoever does not want to keep a full card number there cannot have such an account delivered.

What is different from an account with an IBAN:

- **Pending card transactions are recognised only by a server that reports them as such.** A Hibiscus Server with HBCI4Java up to 4.1.18 reports every card transaction as booked, and Bankbote delivers it like one; if the bank changes it when booking it, it is in ERPNext twice, and the earlier one has to be cancelled there. A server that tells them apart holds back what the bank has not marked as finalized. See [Hibiscus Server](hibiscus.md#accounts-without-an-iban).
- **The transactions carry less.** Counterparty, reference and the bank's transaction id are missing; `with bank id` stays 0, and the `transaction_id` follows from booking date, value date, amount and purpose.
- **No statements.** Bankbote delivers statements only for accounts with an IBAN; a folder that Hibiscus names after the account number counts as files without an account.
- **Two accounts with the same number** at the Hibiscus Server both get nothing (`the source has 2 accounts with this account number`).

## Electronic statements

Hibiscus can fetch the electronic statements (PDF) of an account and stores them as files, by default under `/data/hibiscus/kontoauszuege/<IBAN>/<year>/<year>-<number>.pdf`, see [Hibiscus Server](hibiscus.md#electronic-statements). The server has no interface for them. If `bankbote.statements.directory` is set, Bankbote reads this directory and attaches each statement as a **private file to the bank account** (Bank Account) of the account in its ERPNext, in the folder `bankbote.statements.folder` of the File Manager (default `Home/Kontoauszüge`). Without the key, nothing changes.

**Turn it on in Hibiscus.** For each account, tick "Elektr. Kontoauszüge abrufen" (fetch electronic statements) in the web console **and** set the interval. The interval (`kontoauszug.interval`) is "nie" (never) by default, and the web console has no field for it. It can be set in the Hibiscus desktop client, or in the server's database as a row of the table `property` with the name `meta.konto.<ID of the account>.kontoauszug.interval` and one of the values `always`, `weekly`, `biweekly` or `monthly`. Do not change the storage location, the folder template `${iban}/${jahr}` or the name template; Bankbote expects the folder with the IBAN as the first level. Shown by the Hibiscus source code, not checked against a real bank.

**What Bankbote reads:**

- Under the directory, per account, the folder whose name is the IBAN, with everything below it. Folders of unmapped accounts, folders that are not an IBAN, and files directly in the directory go nowhere and are listed in the summary.
- Only regular files with an extension from `bankbote.statements.extensions` (default `pdf`) and at most `bankbote.statements.max-size` (default 20 MB). Larger ones count as failed, other extensions as skipped.
- Bankbote never follows symbolic links, neither when searching nor when reading; a link counts as skipped. It passes over hidden files and folders (name starting with `.`). A file that changed in the last minute waits for the next run, because Hibiscus might still be writing it.
- The directory is read-only for Bankbote; it never writes, renames or deletes anything there.

**When and how delivery happens.** After the transactions of a target, per account, in every run all statements of the account, not only those of the window. Whatever happens to a statement holds up no transaction. A target that is stopped for transactions in this run gets no statements either. If the run cannot read the source, it delivers no statements either.

- **Already existing** is a statement if a file with the same content is attached to the bank account, compared via `content_hash`, the MD5 of the content, which Frappe computes itself on upload. Bankbote asks ERPNext about it before uploading and has no state of its own. A second run uploads nothing; the same statement for two accounts reaches both; a statement whose File document was deleted in ERPNext comes again.
- **The name** in ERPNext is `<IBAN>_<file name>`, for example `DE17123456780000000001_2026-010.pdf`. The name is only for people: Frappe renames a file if the name is already taken on disk, and stores identical contents only once. `ErpNextStatementsIT` shows both.
- **Every response is checked:** the file must be private (`is_private`, address under `/private/files/`), be attached to the right bank account, carry the content sent and be in the folder. Otherwise Bankbote delivers no more statements to this target in this run.
- **The folder** is created if it is missing, even several levels below `Home`; Frappe allows that to every System User. If an ERPNext does not allow it, Bankbote reports `… does not let the service user create the folder … (HTTP 403); create it there`; then create the folder in ERPNext.
- **Permissions:** attaching needs Write on the bank account, see [Permissions for statements](#permissions-for-statements).
- Frappe reads every PDF file on upload; it refuses a file that is not a valid PDF (HTTP 500 with `PdfReadError` or `PdfStreamError`). Bankbote counts it as failed and goes on delivering the others. According to the source code, Frappe also refuses files above its own limit (System Settings, "Max File Size", 25 MB without an entry; `frappe/core/api/file.py`, `get_max_file_size`); `bankbote.statements.max-size` should stay below it.

### Structured bank data

With the Bankbote app in the site, each new bank transaction additionally carries end-to-end reference, mandate reference, creditor id, business transaction code, transaction code addition and Purpose Code from the Hibiscus Server, and the T-code, the bank reference and the associated record from PayPal, in fields of their own in the collapsed section "Structured Bank Data" (German UI: "Strukturierte Bankdaten") ([App](app.md#structured-bank-data), sources in [Architecture](architecture.md#structured-bank-data)). The role needs no further permission for this.

**A target without the app** gets its transactions as before, with all fields of ERPNext and without the structured bank data; the end-to-end reference is in `reference_number` there as always. This is not an error. Bankbote asks for the app once per target and run, before it creates the first new transaction, and sends the fields only if the app names them; otherwise ERPNext would pass over them without an error. The log then has, once per run, a line like

```text
target unternehmen-a: structured bank data is not stored there: it has no Bankbote app
```

and the health output has, for the target, `"note": "structured bank data is not stored there: it has no Bankbote app"`. Other reasons are an older app (`its Bankbote app is older and has none`), a different API (`its Bankbote app speaks API 2`) or a response that Bankbote cannot read. If the app is there and names only some of the fields, for example because a field of the same name had been created by hand, the note names the missing fields. If `ping` does not answer at all, or answers with HTTP 5xx or a redirect, the target stops for this run as with any other request.

**Transactions that are already in ERPNext** do not get the fields afterwards: Bankbote changes no existing row, and only `transaction_id` decides whether a transaction is there. After installing the app, therefore, only the transactions that arrive afterwards carry structured bank data. If you need them on rows delivered earlier, for example on a test system, you can cancel and delete these bank transactions in ERPNext; the next run delivers them again with the fields, as far as they lie in the window (`lookback-days`, otherwise once with `backfill-from`). Reconciled rows must first be released from the reconciliation; in a production system with postings this is usually not advisable.

### Attachment or document

Per target, `bankbote.targets[n].statement-mode` chooses how the statements arrive ([Configuration](configuration.md#targets)):

| | `attachment` (default) | `document` |
|---|---|---|
| in ERPNext | private file on the bank account, in the folder `bankbote.statements.folder` | one "Bank Statement" document (German "Kontoauszug") per statement with private file, bank account, company and, where the first page of the statement or its path provides them, year and number |
| needs | only ERPNext 16 | the Bankbote app from this repository in the site, see [App](app.md) |
| permissions of the service user | the role above and Write on the bank accounts delivered to, by sharing, see [Permissions for statements](#permissions-for-statements) | only the role "Bankbote" that the app brings; no bank account needs to be shared |
| a statement exists if | a file with its MD5 (`content_hash`) is attached to the bank account | the bank account has a Bank Statement with its SHA-256 (`content_sha256`) |
| folder in the File Manager | is created if it is missing | none |
| who sees it | whoever may read the bank account | whoever may read Bank Statement: Accounts User, Accounts Manager, Auditor, System Manager and the role Bankbote (DocType of the app); a User Permission on Company restricts this |

**In the mode `document`**, Bankbote asks the app (`bankbote.api.ping`) per target and run before the first statement, if it has not already asked it for the transactions of this run. If the app is missing, has an interface version other than 1, or answers unreadably, the target gets no statements in this run, and the summary names the reason, for example `ERPNext unternehmen-a has no Bankbote app: its ping answered HTTP 417; install the app there or use the statement mode attachment`. The transactions have already been delivered by then. In this case Bankbote never attaches files as a substitute. Otherwise it reads the Bank Statements of the bank account (name and `content_sha256`) and hands over each missing statement with `bankbote.api.deliver_statement`: bank account, file with its name at the source (for example `2026-010.pdf`), path below the account's folder (`source_path`, for example `2026/2026-010.pdf`), and year and number only if the path follows the Hibiscus default ([Hibiscus Server](hibiscus.md#electronic-statements)). Every response is checked: the right bank account, the SHA-256 sent, a private file under `/private/files/`. Otherwise the target gets no more statements in this run.

| Response of the app | Consequence |
|---|---|
| HTTP 403 | the statements of this account, with the note on the role Bankbote and the Read permission on the bank account |
| HTTP 404, bank account unknown | the statements of this account |
| HTTP 417: no bank account of the company, no file or an empty file, no readable PDF, year outside 1000 to 9999, extension that the System Settings do not allow, larger than "Max File Size" of the System Settings | only this file |
| HTTP 413: the request is larger than `max_file_size` of the site (`site_config.json`, 25 MB without an entry); Frappe aborts it before the app sees it | only this file, with the message `… refused a statement as larger than the site accepts (HTTP 413); raise max_file_size of the site or lower bankbote.statements.max-size` |
| `created: false`, although the list did not show it | counts as existing: another run has delivered it in the meantime |
| a different bank account, a different SHA-256, not private | no more statements to this target in this run |

A deleted Bank Statement comes again in the next run, like a deleted file in the mode `attachment`. For an account of such a target, the log has `statements as documents: found …` instead of `statements: found …`, and the health endpoint has `"statementMode": "document"` for the target.

**What the suite `erpnextTest` (`ErpNextStatementDocumentsIT`) shows in a real ERPNext 16.61 with the app from this repository:**

- A site without the app answers `bankbote.api.ping` with HTTP 417 and `ValidationError` (Frappe 16, `frappe/handler.py`, `execute_cmd`, and `frappe/__init__.py`, `get_attr`) and the list `Bank Statement` with 403, because Frappe checks the permission before the DocType; Bankbote asks for it only after a successful `ping` and delivers no statements without the app.
- With the app, `ping` answers GET with `app`, the version of the app, `api` 1 and the fields of the structured bank data (`bank_transaction_fields`), exactly those that the fake ERPNext of the unit tests names, and answers POST with 403.
- With the app's role alone, Bankbote creates a submitted bank transaction with end-to-end reference, mandate reference, creditor id, business transaction code, transaction code addition and Purpose Code; a second run finds it and does not change it. Without the app, ERPNext passes over the same fields on creation with HTTP 200 (`ErpNextIT`).
- The app's role "Bankbote" alone is enough: Bankbote reads the bank accounts and Bank Statements and creates statements, without any bank account shared with the service user and without a folder in the File Manager. The key cannot change a bank account (403).
- A Bank Statement has a random name of ten characters, the company of the bank account, year and number from the path or 0, the title `<bank account> <year>/<number>` or `<bank account> <file name>`, and a private file attached to it in the field `file`. A file name with umlauts arrives unchanged via `filename*`.
- A user with only the role Accounts User reads list, document and file and gets 403 on create, change and delete.
- A second run delivers nothing. The same statement in the folders of two accounts becomes two Bank Statements; if one is deleted, the file of the other stays retrievable, and the next run delivers exactly the deleted one again.
- The responses: `created` as a boolean, `is_private` as the number 1, the SHA-256 in 64 lower-case characters, the file under `/private/files/`; the same content again gives `created: false` and the same document, and two identical deliveries at the same time result in one document. 404 for an unknown bank account, 417 for a bank account that is not one of the company, an empty file, no readable PDF, a year outside the range and an explicitly sent 0, 413 for a request over 25 MB.

Not shown in this suite but in the tests of the app ([App](app.md)): 403 for a bank account that the service user may not read because of a User Permission, the restriction by User Permissions on Company, the extensions and "Max File Size" of the System Settings, PDF files with JavaScript.

**Backfill.** A failed statement makes the run unsuccessful (health `DOWN`), but does not keep a [backfill](#backfill) open: the backfill concerns the window of the transactions, and statements are all considered in every run.

## PayPal

> **The PayPal source has run against one real PayPal account so far.** Before the first run with an account of your own, go through the [checklist](paypal.md#checklist-before-the-first-real-run) on a copy of the site.

1. At PayPal, in the Developer Dashboard, create a REST app just for Bankbote with the business account and write the client ID and secret each into a file, see [PayPal](paypal.md#scopes-and-the-app-at-paypal).
2. Enter the merchant id (Payer ID) from PayPal's account settings under `bankbote.paypal.merchants[n].merchant-id`, and per currency an account under `bankbote.accounts` with `paypal`, `currency` and `target`, see [Configuration](configuration.md#paypal).
3. In ERPNext, create the bank "PayPal", per currency a ledger account in this currency, and a bank account of the company without an IBAN with `PAYPAL:<MERCHANT-ID>:<CURRENCY>` in *Bank Account No*, see [Setting up in ERPNext](paypal.md#setting-up-in-erpnext).
4. **Network:** outbound, Bankbote needs HTTPS to `api-m.paypal.com` (port 443), for the sandbox to `api-m.sandbox.paypal.com`, and nothing else from PayPal; PayPal never calls Bankbote.

The PayPal transactions come with every run: after startup, by schedule and after every notification from the Hibiscus Server; there is no schedule of its own for PayPal. Without a Hibiscus Server, the schedule is enough (`bankbote.schedule`, default hourly).

The log has one line per source and per account per run, for example:

```text
source paypal-AB…MN: 2 account(s); read 2 of 2 pieces of the range
target unternehmen-a account PAYPAL:AB…MN:EUR: found 6, delivered 5, existing 0, pending 1, failed 0, with bank id 0; denied 0, holds 2, releases 2, unresolved releases 0, outside window 0, balance matches
```

The counters after the semicolon come from the PayPal source; none of them is included in `found`, except the unresolved releases, which count under both `found` and `failed`:

| Counter | Meaning |
|---|---|
| `pending` | pending records (`P`) that may still be booked later, including a hold whose release has not been read yet; never delivered |
| `denied` | denied records (`D`); never delivered |
| `holds` | holds (`P`) whose release is in the same reading; never delivered and no longer under `pending` |
| `releases` | releases of a hold that is in the reading or in the 29 days before it; never delivered |
| `unresolved releases` | records that look like a release but cannot be matched to any hold; never delivered, also count as `failed`, the account is not successful |
| `outside window` | records that PayPal delivered for the extended window but that started outside the window |
| `balance` | balance check: `matches`, `differs` or `not checked` |

What counts as a hold and a release: [Holds and their releases](paypal.md#holds-and-their-releases).

In the health endpoint, a PayPal account has `"account": "PAYPAL:AB…MN:EUR"` instead of `iban`, plus `"denied"`, `"holds"`, `"releases"`, `"unresolvedReleases"`, `"outsideWindow"` and `"balance"` (`matches`, `differs` or `not checked`), and the source has `"notes"` with the notes on the period. A balance check with `differs` turns `delivery` to `DOWN` with `bankbote.paypal.balance-check: enforce`, see [Balance check](paypal.md#balance-check).

If PayPal fails or the credentials do not match the merchant id, only this merchant gets nothing, see [A source fails](#a-source-fails); the message names the merchant masked, the HTTP status and the name of the error at PayPal.


## Qonto

> **The Qonto source has run against one real Qonto organization so far**, see [Qonto](qonto.md#observed-in-a-real-organization). Before the first run with an organization of your own, go through the [checklist](qonto.md#checklist-before-the-first-real-run) on a copy of the ERPNext site.

1. At Qonto, in the settings of the organization under *Integrations and Partnerships*, *API key*, read the login and the secret key and write each into a file, see [Qonto](qonto.md#configuration). The key is not limited to reading; keep the files like the master password.
2. Enter the organization under `bankbote.qonto.organizations[n]` with a name of your choice, and each of its accounts under `bankbote.accounts` with `iban`, `qonto` (that name) and `target`, see [Configuration](configuration.md#qonto).
3. In ERPNext, the company needs a bank account with the IBAN of the Qonto account, marked as a company account, as for every account with an IBAN.
4. **Network:** outbound, Bankbote needs HTTPS to `thirdparty.qonto.com` (port 443) and nothing else from Qonto; Qonto never calls Bankbote.
5. An account belongs to one source. If it is also set up in Hibiscus Server, only the source the configuration names delivers it, and the other one reports it as unmapped; do not move an account between the two without looking at the window, see [Qonto](qonto.md#limits-and-errors-of-the-source).

The Qonto transactions come with every run: after startup, by schedule and after every notification from the Hibiscus Server; there is no schedule of its own for Qonto. Without a Hibiscus Server, the schedule and `POST /run` start the runs.

```text
source qonto-unternehmen-b: 1 account(s)
target unternehmen-b account DE87…0002: found 6, delivered 5, existing 0, pending 1, failed 0, with bank id 0; denied 0, holds 0, releases 0, unresolved releases 0, outside window 0, balance matches
```

`pending` counts the transactions Qonto has not completed, `denied` the declined ones, `outside window` what Qonto listed for the range asked for but settled outside it; `releases` counts the transactions Qonto reversed, which are never delivered; holds belong to PayPal and stay zero. `balance` is the result of the [balance check](qonto.md#balance-check) along the completed transactions of the window: `matches`, `differs` or `not checked`; `differs` makes the run unsuccessful unless `bankbote.qonto.balance-check` is `report`. A transaction that Qonto reverses after Bankbote delivered it shows only there, see [Qonto](qonto.md#what-is-delivered-and-what-is-not).

If Qonto fails or refuses the key of an organization, only the accounts of this organization get nothing in that run, see [A source fails](#a-source-fails); the message names the organization by its configured name, the HTTP status and Qonto's error code. An account that the organization does not list fails with `the source qonto-unternehmen-b has no account with this IBAN`.

## Stripe

> **The Stripe source has read one real Stripe account and delivered it once, into an ERPNext set up only for that run**, see [Observed in a real account](stripe.md#observed-in-a-real-account). Before the first run with an account of your own, go through the [checklist](stripe.md#checklist-before-the-first-real-run) on a copy of the site, first with the key of a sandbox and `bankbote.stripe.accounts[n].test-mode: true`.

1. At Stripe, create a restricted API key just for Bankbote that may read the balance and the account it belongs to and nothing else ("Balance" and "Accounts" on Read), and write it into a file, see [Keys and permissions](stripe.md#keys-and-permissions).
2. Enter the account id (`acct_…`) from Stripe's account settings under `bankbote.stripe.accounts[n].account-id`, and per currency an account under `bankbote.accounts` with `stripe`, `currency` and `target`, see [Configuration](configuration.md#stripe).
3. In ERPNext, create the bank "Stripe", per currency a ledger account in this currency, and a bank account of the company without an IBAN with `STRIPE:<ACCOUNT-ID>:<CURRENCY>` in *Bank Account No*, the account id without `acct_`, see [Setting up in ERPNext](stripe.md#setting-up-in-erpnext).
4. **Network:** outbound, Bankbote needs HTTPS to `api.stripe.com` (port 443) and nothing else from Stripe; Stripe never calls Bankbote.

The Stripe transactions come with every run, like those of PayPal. The log has one line per source and per account per run, for example:

```text
source stripe-1A…k6: 2 account(s); records in GBP have no account in bankbote.accounts and are not delivered
target unternehmen-a account STRIPE:1A…K6:EUR: found 6, delivered 6, existing 0, pending 0, failed 0, with bank id 0; denied 0, holds 0, releases 0, unresolved releases 0, outside window 0, balance not checked
```

Of the counters after the semicolon, a Stripe account uses only `outside window`, for balance transactions that Stripe returned although they were created outside the window; `pending`, `denied`, `holds` and the releases stay 0, because every balance transaction is delivered whether its funds are available yet or not, see [Stripe](stripe.md#fields-in-erpnext). `balance` is always `not checked`: Stripe has no balance at an earlier time, see [Balance check](stripe.md#balance-check). The notes of the source name the currencies that have balance transactions but no account under `bankbote.accounts`, and how many balance transactions of another balance than the payments balance it left out.

If Stripe fails, the key belongs to another account, the key is of another mode than `test-mode` names (`answered in test mode, while the configuration expects live mode`) or Stripe does not tell the key which account or mode it belongs to, only this account gets nothing, see [A source fails](#a-source-fails); the message names the account masked, the HTTP status, the type and code of the error at Stripe, the path and Stripe's id of the request.

## Backfill

Each run, Bankbote looks back `lookback-days` days. For older transactions, for example at first setup, set `bankbote.backfill-from` and restart Bankbote:

```bash
docker run … ghcr.io/encircle360-oss/bankbote-connector:<version> --bankbote.backfill-from=2026-01-01
```

Every run after startup goes back that far until one of them has gone through completely: every source could be read, and every target and every account ran without errors in the transactions; [statements](#electronic-statements) do not count for this. Only then does `lookback-days` apply again, and the log reports once `the backfill from 2026-01-01 is complete; runs go back 14 days from now on`. Until then, the line at the end of each run names the day (`run from 2026-01-01 …`), and the health endpoint shows `backfillFrom`, see [Health and log](#health-and-log).

With several sources, the backfill stays open until a run from `backfill-from` has read all of them; the accounts of a source that was read get their older transactions earlier, and the later runs skip what is already in ERPNext by then.

Next to a Hibiscus Server that is still starting, the first run often fails because the server does not answer yet (see [The Hibiscus Server](#the-hibiscus-server)). The repeated run, or the next run after a notification or by schedule, then takes over the backfill. Likewise, a target that was unreachable during the first run gets the older transactions as soon as it answers again.

What is already in ERPNext is skipped, so the backfill can be repeated safely. A lasting error, for example a transaction that cannot be read or a target that fails permanently, therefore makes every run read the whole period from `backfill-from` again. This does no harm but takes time; then fix the cause or remove `backfill-from`.

When the backfill is done, remove the key from the configuration. Otherwise every restart backfills the whole period again, harmless but slow. The Hibiscus Server returns at most 9999 days, PayPal three years; the PayPal source cuts off an earlier start there and says so in the report. A balance check with `differs` does not keep the backfill open.

## Earliest date

An installation that goes productive on a fixed day and must not receive older transactions sets that day:

```yaml
bankbote:
  earliest-date: 2027-01-01
```

A transaction booked before this day is never delivered: not by a regular run whose window of `lookback-days` reaches back across the day, not by a [backfill](#backfill) from an earlier day, and from no source. The booking date is the one that would stand in `date` of the Bank Transaction, in `bankbote.time-zone`. Without the key, nothing changes.

The bound holds on each transaction, after the source has answered, and does not change what a run asks the sources for: a run still reads its whole window, so the `run from` of the log, the counters of the source and the balance checks of [PayPal](#paypal) and [Qonto](#qonto) are the same with and without it. What was left out appears as a count per account, in the log and, as `beforeEarliestDate`, in the health output, and only when there is something to count:

```text
target unternehmen-a account DE17…0001: found 9, delivered 3, existing 0, pending 1, failed 0, with bank id 2, before earliest date 5
```

`found` still counts everything the source holds in the window; `before earliest date` is the part of it that was booked too early. Such transactions make no run unsuccessful and keep no backfill open. A transaction the source cannot read has no date Bankbote could compare: it still counts as `failed`, makes the run unsuccessful and keeps a backfill open, whatever its real booking date. No date, amount or text of a single transaction is logged.

- **Pending transactions** have no booking date yet; they are counted as `pending` as always and are delivered once they are booked, if that day is not before the earliest date.
- **A day in the future** is allowed: until then, every booked transaction is counted as too early and nothing is delivered.
- **Changing the day later.** Moving it back delivers the older transactions with the next run whose window reaches them; use `backfill-from` to reach further. Moving it forward removes nothing from ERPNext: Bankbote never changes or cancels what it delivered.
- **Electronic statements** are bounded by the year of the day, not by the day itself, see [Statements and the earliest date](#statements-and-the-earliest-date).
- **One day for all accounts.** There is no earliest date per account or per target.

### Statements and the earliest date

A statement is a file, and Bankbote knows no period, statement date or creation date of it: Hibiscus Server has no interface for statements, and the heading Bankbote reads for year and number has no part in this. The only date it goes by is the **year of the folder** in the path, which Hibiscus writes in its default layout `<year>/<year>-<number>.<extension>` below the folder of the account (`statements/StatementNumber`, `yearOf`). It holds for every name in that folder, also one with a counter such as `2026/2026-001-00001.pdf`, which Hibiscus gives the further statements of a bank that sends no number. Hibiscus takes that year from the bank; when the bank gives none, from the start, the end or the creation of the statement, and as a last resort the current year. So with `earliest-date` set:

- A statement whose path names a year **before the year** of `earliest-date` is not delivered and counted as `before earliest date`.
- A statement of the **same or a later year** is delivered. The bound works on whole years: with `earliest-date: 2027-03-01`, the statements of January and February 2027 still come, and so does a statement of 2026 that Hibiscus filed under 2027.
- A statement whose path names **no year**, because it does not begin with the folder of a year (another folder template) or its name begins with another year than its folder, is delivered as before and counted as `without a year`, so that it is visible.

```text
target unternehmen-a account DE17…0001: found 9, delivered 3, existing 0, pending 1, failed 0, with bank id 2, before earliest date 5; statements: found 5, delivered 2, existing 0, skipped 0, failed 0, before earliest date 2, without a year 1
```

The health endpoint carries them as `beforeEarliestDate` and `withoutYear` in `statements` of the account, both only when they are not 0. `found` still counts every statement of the account. Statements left out make no run unsuccessful. Bankbote keeps no record of them, so when the key is removed or moved back to an earlier year, the next run delivers them, as it delivers every statement of the account in every run. Without `earliest-date`, every statement is delivered as before and neither count appears.

## Health and log

`GET http://127.0.0.1:8089/actuator/health` shows the last run under `components.delivery`:

```json
{
  "status": "UP",
  "details": {
    "running": false,
    "lastRun": {
      "startedAt": "2026-11-27T09:00:00Z",
      "finishedAt": "2026-11-27T09:00:02Z",
      "from": "2026-11-13",
      "successful": true,
      "sourceError": null,
      "sources": [{"name": "hibiscus", "accounts": 5, "successful": true, "error": null}],
      "targets": [
        {
          "name": "unternehmen-a",
          "successful": true,
          "error": null,
          "note": "structured bank data is not stored there: it has no Bankbote app",
          "accounts": [
            {"iban": "DE17…0001", "found": 12, "delivered": 3, "existing": 8, "pending": 1, "failed": 0, "withBankId": 11, "error": null}
          ]
        }
      ],
      "unmapped": [{"iban": "DE06…0005", "source": "hibiscus", "sourceId": "5", "found": 4}]
    }
  }
}
```

`delivery` is `DOWN` if the last run had an error, otherwise `UP`; the overall status follows it. `sources` names each source of the run with the number of its accounts and, if it could not be read, the error; `sourceError` sums it up: with one source as its message, as before, with several sources each with its name in front. `note` appears for a target only if it does not store all [structured bank data](#structured-bank-data); it does not make the target `DOWN`. An account with an IBAN appears with `iban`, an account with an account number instead of an IBAN with `account`, for example `"account": "WALLET:AB…MN:EUR"`, both masked, see [Architecture](architecture.md#account-keys); an unmapped account also names its source (`source`). An account of which transactions were left out because of the [earliest date](#earliest-date) carries their number as `beforeEarliestDate`. As long as a [backfill](#backfill) is pending, `"backfillFrom": "2026-01-01"` with the day from `bankbote.backfill-from` appears next to `running`; without a backfill, and as soon as it is done, the entry is absent. This endpoint with all details can only be reached on `127.0.0.1:8089`, that is from within the namespace, in Kubernetes for example with `kubectl port-forward`.

### Probes

`/actuator/health/liveness` and `/actuator/health/readiness` do not depend on the last run and show only their status, `{"status":"UP"}` with HTTP 200, otherwise `DOWN` with HTTP 503. On `127.0.0.1:8089` they always answer.

For probes from outside the namespace, for example an `httpGet` probe of the kubelet, the image has a **probe port**, off by default. `bankbote.probes.port` (environment variable `BANKBOTE_PROBES_PORT`) turns it on; it listens on all addresses of the namespace or on `bankbote.probes.address`:

| Address | Path | Response |
|---|---|---|
| `127.0.0.1:8089` | `/notify`, `/run` (POST) | triggers a run, see [Security](security.md#the-endpoints) |
| `127.0.0.1:8089` | `/actuator/health` | the last run with names of the targets, masked IBANs, counters and error messages |
| `127.0.0.1:8089` | `/actuator/health/liveness`, `/actuator/health/readiness` | only the status |
| probe port, all addresses | `GET`/`HEAD` `/actuator/health/liveness`, `/actuator/health/readiness` | only the status |
| probe port, all addresses | everything else, including `/run`, `/notify` and `/actuator/health` | HTTP 404 without content |

The probe port is a second listener of the same server. It compares method and path exactly as they arrive; a different spelling, a trailing slash or a parameter in the path gets 404. Port 8089 stays on loopback; `/notify` and `/run` cannot be reached from outside the namespace, not even through the probe port. The CI smoke test checks this on both platforms from outside the container.

**No separate management server.** Bankbote rejects Spring Boot's `management.server.port` and `management.server.address` at startup. The native image fixes at build time whether the Actuator has a server of its own; it is built without one. Up to 0.1.0, `management.server.port` was therefore silently ignored, and together with `management.server.address` startup aborted with `Management-specific server address cannot be configured as the management server is not listening on a separate port`. A separate management server would also have exposed the whole health endpoint with the last run and taken it away from port 8089; the probe port exposes only the two probes.

### A source fails

With several sources, the failure of one source affects only the mapped accounts it can hold; the Hibiscus Server holds the accounts with an IBAN that name no Qonto organization and those with `account-number`, a Qonto organization the accounts that name it, a PayPal merchant its own currencies. These accounts appear in the report with `the source <name> could not be read in this run`; the accounts of the other sources go through in the same run. The run is not successful (health `DOWN`), is repeated once after `bankbote.notify-delay` and keeps a [backfill](#backfill) open. If no source can be read, the run asks no target, as with a single source. If more than one source offers the same account, it gets nothing (`the sources … each have an account with this IBAN`); this is a setup error that a person must fix.

Per run, the log has one line per account and target, one per unmapped account and a final line; with several sources, first one per source, `source hibiscus: 5 account(s)` or `source <name> cannot be read: …`, and for an unmapped account the name of the source (`id 5 at the source hibiscus`):

```text
target unternehmen-a account DE17…0001: found 12, delivered 3, existing 8, pending 1, failed 0, with bank id 11
account DE06…0005 (id 5 at the source) is mapped to no target; its 4 transaction(s) in the window go nowhere
run from 2026-11-13 succeeded in 2104 ms
```

With [statements](#electronic-statements), each line of an account carries their summary at the end, and files without an account get lines of their own:

```text
target unternehmen-a account DE17…0001: found 12, delivered 3, existing 8, pending 1, failed 0, with bank id 11; statements: found 4, delivered 1, existing 3, skipped 0, failed 0
the statements of account DE06…0005 are mapped to no target; its 2 file(s) go nowhere
1 file(s) of the statements directory are not below a directory named by a valid IBAN; they go nowhere
```

The health endpoint then has, per account, `"statements": {"found": 4, "delivered": 1, "existing": 3, "skipped": 0, "failed": 0, "error": null}` and, in the run, `"unmappedStatements": [{"iban": "DE06…0005", "files": 2}]`, with `none` for files that are not below any folder with a valid IBAN. `skipped` counts entries that are not a statement (other extension, link, not a regular file) and does not make the run fail; `failed` counts statements that were not delivered and makes it fail. With an [earliest date](#statements-and-the-earliest-date), `beforeEarliestDate` and `withoutYear` appear in `statements` when they are not 0, in the log `before earliest date` and `without a year`. Without statements, these entries are absent entirely. File names, paths and contents never appear in the log or in the health endpoint.

`with bank id` (in the health endpoint `withBankId`) counts the booked transactions to which the bank has given a transaction id of its own; if it always shows 0 for an account, the bank provides none, and the `transaction_id` follows from the content, see [Architecture](architecture.md#the-identifier-transaction_id). Errors appear as `WARN` with a reason, for example `ERPNext unternehmen-b is unavailable (HTTP 503)`. The log never contains secrets, full IBANs or account numbers, amounts, purpose texts, names or IDs that a source gives a transaction; a transaction that identifies itself appears there only with its `transaction_id`.

## Kubernetes: next to the Hibiscus Server

Bankbote runs as a second container in the pod of the Hibiscus Server. The configuration comes from a ConfigMap, the secrets as files from Secrets, the list of accounts from environment variables. An example with invented names and two targets:

```yaml
apiVersion: v1
kind: ConfigMap
metadata:
  name: bankbote-config
data:
  application.yaml: |
    bankbote:
      hibiscus:
        url: https://127.0.0.1:8080
        certificate: /run/secrets/hibiscus/certificate.pem
        password-file: /run/secrets/hibiscus/master-password
      # Only with PayPal: one Secret per merchant with the files client-id and client-secret.
      paypal:
        merchants:
          - merchant-id: AB2CDEFGH3JMN
            client-id-file: /run/secrets/paypal-a/client-id
            client-secret-file: /run/secrets/paypal-a/client-secret
      targets:
        - name: unternehmen-a
          url: https://erp.unternehmen-a.example.com
          api-key-file: /run/secrets/unternehmen-a/api-key
          api-secret-file: /run/secrets/unternehmen-a/api-secret
        - name: unternehmen-b
          url: https://erp.unternehmen-b.example.com
          api-key-file: /run/secrets/unternehmen-b/api-key
          api-secret-file: /run/secrets/unternehmen-b/api-secret
          # Only with statements and the Bankbote app in this site, see "Attachment or document".
          statement-mode: document
---
apiVersion: apps/v1
kind: Deployment
metadata:
  name: hibiscus
spec:
  replicas: 1                # one Bankbote instance per Hibiscus Server
  strategy:
    type: Recreate
  selector:
    matchLabels:
      app: hibiscus
  template:
    metadata:
      labels:
        app: hibiscus
    spec:
      initContainers:
        # Only with statements: creates their folder as the user of the Hibiscus Server before the
        # kubelet would create it as root for the subPath of bankbote.
        - name: kontoauszuege
          image: busybox:<version>
          command: ["mkdir", "-p", "/data/hibiscus/kontoauszuege"]
          securityContext:
            runAsUser: 65532
            runAsGroup: 65532
            runAsNonRoot: true
            readOnlyRootFilesystem: true
            allowPrivilegeEscalation: false
            capabilities:
              drop: [ALL]
          volumeMounts:
            - name: hibiscus-data
              mountPath: /data
      containers:
        - name: hibiscus-server
          image: ghcr.io/encircle360-oss/hibiscus-server:<version>
          # Database, volumes and master password as in the documentation of this image;
          # the volume hibiscus-data is its /data.
        - name: bankbote
          image: ghcr.io/encircle360-oss/bankbote-connector:<version>
          env:
            - name: BANKBOTE_PROBES_PORT
              value: "8090"
            # Only with statements: the directory under which Hibiscus stores them.
            - name: BANKBOTE_STATEMENTS_DIRECTORY
              value: /statements
            # The whole list of accounts from environment variables: the IBAN and the target of an
            # account must come from the same source.
            - name: BANKBOTE_ACCOUNTS_0_IBAN
              value: DE17123456780000000001
            - name: BANKBOTE_ACCOUNTS_0_TARGET
              value: unternehmen-a
            - name: BANKBOTE_ACCOUNTS_1_IBAN
              value: DE60123456780000000003
            - name: BANKBOTE_ACCOUNTS_1_TARGET
              value: unternehmen-b
            # Only with PayPal: the currency EUR of the merchant from the ConfigMap.
            - name: BANKBOTE_ACCOUNTS_2_PAYPAL
              value: AB2CDEFGH3JMN
            - name: BANKBOTE_ACCOUNTS_2_CURRENCY
              value: EUR
            - name: BANKBOTE_ACCOUNTS_2_TARGET
              value: unternehmen-a
          ports:
            - name: probes
              containerPort: 8090
          livenessProbe:
            httpGet:
              path: /actuator/health/liveness
              port: probes
          readinessProbe:
            httpGet:
              path: /actuator/health/readiness
              port: probes
          securityContext:
            runAsNonRoot: true
            readOnlyRootFilesystem: true
            allowPrivilegeEscalation: false
            capabilities:
              drop: [ALL]
            seccompProfile:
              type: RuntimeDefault
          volumeMounts:
            - name: config
              mountPath: /config
              readOnly: true
            - name: hibiscus
              mountPath: /run/secrets/hibiscus
              readOnly: true
            - name: unternehmen-a
              mountPath: /run/secrets/unternehmen-a
              readOnly: true
            - name: unternehmen-b
              mountPath: /run/secrets/unternehmen-b
              readOnly: true
            - name: paypal-a
              mountPath: /run/secrets/paypal-a
              readOnly: true
            - name: tmp
              mountPath: /tmp
            # Only the folder of the statements, read-only, not the whole /data of the server.
            - name: hibiscus-data
              mountPath: /statements
              subPath: hibiscus/kontoauszuege
              readOnly: true
      volumes:
        - name: config
          configMap:
            name: bankbote-config
        - name: hibiscus           # files master-password and certificate.pem
          secret:
            secretName: bankbote-hibiscus
        - name: unternehmen-a      # files api-key and api-secret
          secret:
            secretName: bankbote-unternehmen-a
        - name: unternehmen-b
          secret:
            secretName: bankbote-unternehmen-b
        - name: paypal-a           # files client-id and client-secret
          secret:
            secretName: bankbote-paypal-a
        - name: tmp
          emptyDir:
            medium: Memory
            sizeLimit: 16Mi
        - name: hibiscus-data      # the volume /data of the Hibiscus Server
          persistentVolumeClaim:
            claimName: hibiscus-data
```

- **Configuration file:** the ConfigMap ends up as `/config/application.yaml`, which Bankbote reads without an argument. A `workingDir` must not be set on the container, otherwise Spring looks for `./config/` there.
- **Secrets as files:** Secrets as a volume, read-only; by default the files are readable by everyone (mode 0644), and so by user 65532 too. Only this pod mounts the Secret with the master password.
- **Lists from one source:** Spring binds a list such as `bankbote.accounts` or `bankbote.targets` entirely from one source, the one with the highest rank, and does not merge it. If the accounts are in the environment variables, they do not also belong in the file; splitting the IBAN and the target of one account between file and environment results in an account without an IBAN or without a target, and Bankbote does not start.
- **`/tmp`:** the `emptyDir` is the writable directory that Tomcat needs at startup.
- **Probes:** only through the probe port, see [Probes](#probes). `kubectl port-forward deploy/hibiscus 8089:8089` and then `curl -s http://127.0.0.1:8089/actuator/health` show the last run; the port forward arrives in the pod over loopback. Triggering a run works the same way with `curl -X POST http://127.0.0.1:8089/run`.
- **Network:** outbound, the pod needs only HTTPS to the ERPNext sites and, with PayPal, to `api-m.paypal.com`, with Qonto, to `thirdparty.qonto.com`; inbound for Bankbote, only the probe port from the kubelet. A NetworkPolicy for egress knows no host names; restricting egress needs an egress proxy or a cluster rule with names, and with a proxy with its own certificate authority, `bankbote.paypal.certificate-authorities`.
- **PayPal accounts from environment variables:** if the accounts are in the environment as `BANKBOTE_ACCOUNTS_<n>_…`, the PayPal accounts are there too, as `BANKBOTE_ACCOUNTS_<n>_PAYPAL`, `BANKBOTE_ACCOUNTS_<n>_CURRENCY` and `BANKBOTE_ACCOUNTS_<n>_TARGET`, see [Configuration](configuration.md#accounts).
- **Statements:** without [statements](#electronic-statements), the init container, the variable `BANKBOTE_STATEMENTS_DIRECTORY` and the volume `hibiscus-data` on bankbote are dropped. With them, bankbote mounts **only** the folder `hibiscus/kontoauszuege` of the volume, as a `subPath` and read-only. The whole `/data` would also hold the configuration and the key store of the server, see [Security](security.md#statements).
- **`subPath` trap:** if the folder of a `subPath` is missing in the volume, the kubelet creates it when the container starts, as root and with the mode of the root of the volume (`pkg/kubelet/kubelet_pods.go`, `makeMounts`, and `pkg/volume/util/subpath/subpath_linux.go`, `doSafeMakeDir`, without `chown`; read in Kubernetes v1.37.3). On a new volume, `hibiscus/kontoauszuege` only exists once Hibiscus stores the first statement; if bankbote starts before that, the folder belongs to root, and Hibiscus, which runs as user 65532, can no longer store statements there ("Erstellen des Ordners fehlgeschlagen" (creating the folder failed) or "Kein Schreibzugriff" (no write access)). The init container above therefore creates the folder beforehand as 65532; the kubelet creates a `subPath` only when each individual container starts and leaves an existing one as it is. If it has already happened, give the folder to the server's user once with `chown 65532:65532`. This is inferred from the kubelet source code and **not checked in a cluster**.

## Updates

A new image replaces the old one; Bankbote has no state apart from the report of the last run. After startup, the first run catches up on what was booked in the meantime, as far as it lies in the window. If Bankbote was off for longer than `lookback-days`, start it once with `backfill-from`.

Run only one instance per Hibiscus Server, see [Architecture](architecture.md#idempotency).

Without a container, the new file replaces the old one, see [Running without containers](without-containers.md#updates).

### Structured bank data after an update

A connector with structured bank data also works with an older app or without the app; it sends the fields only once the app names them. Updating the app first or afterwards is equally fine. After `bench migrate` with the new app, the bank transactions that arrive from then on have the fields; older rows keep what they have, see [Structured bank data](#structured-bank-data).

### From 0.3.x to 0.4.0: new name of the image

The image is now called `ghcr.io/encircle360-oss/bankbote-connector` instead of `ghcr.io/encircle360-oss/bankbote`. For the update it is enough to change the name of the image, for example in compose `image: ghcr.io/encircle360-oss/bankbote-connector:<version>` or in the pod the `image:` of the container `bankbote`. Nothing else changes: configuration under `bankbote.*`, environment variables `BANKBOTE_*`, ports, endpoints, health output, log and the program `/bankbote` in the image stay as they are. No new versions appear under the old name `ghcr.io/encircle360-oss/bankbote`, and the versions up to and including 0.3.0 are not kept there permanently.

### Statements and the earliest date after an update

Up to 0.16.0, `bankbote.earliest-date` did not limit statements. From 0.17.0 on, an installation that sets it together with `bankbote.statements.directory` no longer delivers the statements whose path names a year before the year of the earliest date, see [Statements and the earliest date](#statements-and-the-earliest-date). What was delivered before stays in ERPNext. If those older statements are wanted, remove the key or move it back to an earlier year; without the key, nothing changes.

### Switching statements from attachments to documents

An installation that delivers statements as attachments switches a target like this:

1. Install the Bankbote app in the site, see [App](app.md). It brings the role "Bankbote"; it takes over a role of the same name created by hand, as the App workflow shows.
2. Set `statement-mode: document` on the target (or `BANKBOTE_TARGETS_<n>_STATEMENT_MODE=document`) and restart Bankbote.
3. After the first run, withdraw the shares of the bank accounts for the service user (*Share*, remove the service user); in the mode `document` it no longer needs them.

**What happens to the statements already attached:** nothing. They stay attached to the bank account. The two modes know nothing of each other: in the mode `document`, Bankbote asks only for Bank Statements, not for attachments. The first run after the switch therefore creates a Bank Statement for **every** statement in the directory, including those already attached as a file to the bank account; each statement is then in ERPNext twice, once as an attachment and once as a document. If you no longer want the old attachments, delete them in ERPNext by hand: in the bank account under the attachments, or in the File Manager in the folder `bankbote.statements.folder` (default `Home/Kontoauszüge`). The files of the Bank Statements are not in this folder. Switching back to `attachment` works the same way; the next run then attaches every statement again that is not already attached as a file to the bank account.

### From 0.1.x to 0.2.0

0.2.0 forms the `transaction_id` anew, from the transaction instead of from the ID in the Hibiscus Server, see [Architecture](architecture.md#the-identifier-transaction_id). 0.2.0 does not recognise identifiers of 0.1.x (`hibiscus:4711`). The first run after the update therefore delivers all transactions in the window (`lookback-days`, when backfilling from `backfill-from`) a second time.

Before the update, either cancel and delete the bank transactions of Bankbote from this window in each ERPNext, recognizable by a `transaction_id` that starts with `hibiscus:`, or cancel and delete the duplicates after the update; they then carry a `transaction_id` that starts with `b1-` and the same data. If an old transaction is already reconciled, delete the new duplicate instead of the old one. `bankbote.source-key` no longer exists; remove the key from the configuration.
