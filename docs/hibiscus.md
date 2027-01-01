# Hibiscus Server

This page records what Bankbote relies on in Hibiscus Server, with the place in the source code. The repositories of Olaf Willuhn on GitHub were read as of 2026-11-27:

| Repository | Commit |
|---|---|
| [willuhn/hibiscus.server](https://github.com/willuhn/hibiscus.server) | `a8a1cfbd` |
| [willuhn/hibiscus](https://github.com/willuhn/hibiscus) | `e8866490` |
| [willuhn/hibiscus.xmlrpc](https://github.com/willuhn/hibiscus.xmlrpc) | `556dfef1` |
| [willuhn/jameica.webadmin](https://github.com/willuhn/jameica.webadmin) | `f9722e17` |
| [willuhn/jameica](https://github.com/willuhn/jameica) | `3852ca2f` |
| [willuhn/datasource](https://github.com/willuhn/datasource) | `003e30ee` |

The evidence for the window of the JSON beans, for the bank's transaction id and for the matching during a fetch ([Stable ids](#stable-ids)) was also read in exactly the versions that the integration test image contains:

| Repository | Version | Commit |
|---|---|---|
| [willuhn/hibiscus](https://github.com/willuhn/hibiscus) | 2.12.4 | `2f610866` |
| [willuhn/hibiscus.server](https://github.com/willuhn/hibiscus.server) | 2.12.4 | `7ca698ef` |
| [willuhn/jameica](https://github.com/willuhn/jameica) | 2.12.0 | `d4e8b0ba` |
| [hbci4j/hbci4java](https://github.com/hbci4j/hbci4java) | hbci4j-core 4.1.10 | `67e401f1` |

In addition, the wiki pages [develop:xmlrpc](https://www.willuhn.de/wiki/doku.php?id=develop:xmlrpc), [develop:xmlrpc:umsatz](https://www.willuhn.de/wiki/doku.php?id=develop:xmlrpc:umsatz) and [develop:xmlrpc:konto](https://www.willuhn.de/wiki/doku.php?id=develop:xmlrpc:konto).

What Bankbote expects from the JSON beans is checked by the integration tests against a running Hibiscus Server 2.12.4 from the image of [encircle360-oss/hibiscus-server-image](https://github.com/encircle360-oss/hibiscus-server-image) with MariaDB 11.8, see [Checked against a running server](#checked-against-a-running-server). Not checked is everything that needs a bank: the FinTS dialog, TAN, real fetches, the notification after a real synchronisation and real field contents.

## Login and TLS

- Jameica Web-Admin listens on port 8080 (`listener.http.port`, `jameica.webadmin/src/de/willuhn/jameica/webadmin/Settings.java`), with HTTPS and login by default (`listener.http.ssl` and `listener.http.auth`, both `true`).
- Jameica creates the certificate itself, self-signed with `CN=<Rechnername>` (`jameica/src/de/willuhn/jameica/security/SSLFactory.java`). Bankbote therefore trusts exactly this certificate and does not check the name in it, see [Security](security.md#tls-to-the-hibiscus-server).
- The login is HTTP Basic. `JameicaLoginService` (`jameica.webadmin/src/de/willuhn/jameica/webadmin/server/JameicaLoginService.java`) knows a single identity, `admin`, does not compare the user name ("Den Usernamen vergleichen wir nicht.", "we do not compare the user name") and only checks whether the password is Jameica's master password. There are no service accounts and no API keys.

## Which interface Bankbote reads

Hibiscus Server has two interfaces for transactions: the XML-RPC service `hibiscus.xmlrpc.umsatz` and the JSON beans of Web-Admin under `/webadmin/rest/hibiscus/…`. **Bankbote reads the JSON beans**, because only they show whether a transaction is pending.

| | XML-RPC `umsatz.list` | JSON bean `konto/<id>/umsaetze/days/<n>` |
|---|---|---|
| "pending" flag (`flags`) | **missing**, neither in the result nor as a filter | **included** |
| Fields | a selection, `zweck` only as SVWZ | every column of the `umsatz` table |
| Amount | `HBCI.DECIMALFORMAT`, depends on the server's language | `Double.toString`, independent of language |
| Filter | account, period, id range | account, last `n` days |
| Limit | `xmlrpc.result.limit`, default 10000, newest first | none |
| Path limits | – | account id and days up to four digits |

Evidence:

- `hibiscus.xmlrpc/src/de/willuhn/jameica/hbci/xmlrpc/server/UmsatzServiceImpl.java`: `list(HashMap)` builds the result from `id`, `konto_id`, `empfaenger_name`, `empfaenger_konto`, `empfaenger_blz`, `art`, `betrag`, `valuta`, `datum`, `zweck`, `saldo`, `primanota`, `customer_ref`, `kommentar`, `gvcode`, `endtoendid`, `zweck_raw` and `umsatz_typ`; `flags` is not among them, and a `flags` filter ends as "unknown parameter".
- `hibiscus.server/src/de/willuhn/jameica/hbci/payment/web/rest/UmsatzBean.java`: `@Path("/hibiscus/konto/([0-9]{1,4})/umsaetze/days/([0-9]{1,4})$")` returns `JsonUtil.toJson(k.getUmsaetze(days))`.
- `hibiscus.server/src/de/willuhn/jameica/hbci/payment/util/JsonUtil.java`: for every attribute of the object (`BeanUtil.getProperties`, for a `GenericObject` the columns of the table) it writes the value with `BeanUtil.toString`, that is `toString()`, plus `id`. A linked object such as the account becomes its id.
- `datasource`, `TypeRegistry` and `TypeGeneric`: columns of type `date` come as `rs.getObject(…)`, a `java.sql.Date` whose `toString()` is `yyyy-MM-dd`; `double` as `Double`. `org.json` omits keys with `null`, so an empty `flags` column is missing from the JSON.
- `hibiscus/src/de/willuhn/jameica/hbci/server/KontoImpl.java`, `getUmsaetze(int days)` (2.12.4, lines 486–499): `datum >= startOfDay(System.currentTimeMillis() − days × 24 h)`, newest first, without a limit. The cut is made on the `datum` column, the booking date, and at a whole day boundary: `DateUtil.startOfDay` (`jameica/src/de/willuhn/jameica/util/DateUtil.java`, lines 346–358) sets the time to 0:00 with `Calendar.getInstance()`, that is, in the time zone of the server's JVM. Because `n × 24 hours` are subtracted and not `n` calendar days, after the change from summer to winter time the cut lies one day later during the last hour of a day. Depending on the time zone, the server's day can be up to two days ahead of Bankbote's.
- `hibiscus.server/src/de/willuhn/jameica/hbci/payment/web/rest/KontoBean.java`: `@Path("/hibiscus/konto/list$")` returns all accounts with `id`, `iban`, `waehrung` and the other columns.
- `jameica.webadmin/src/de/willuhn/jameica/webadmin/server/RestServiceImpl.java`: sets `application/json` only if `json.indent` is greater than 0 (default 2); an error becomes HTTP 500.

Bankbote therefore reads

- the accounts with `GET /webadmin/rest/hibiscus/konto/list`,
- the transactions of an account with `GET /webadmin/rest/hibiscus/konto/<id>/umsaetze/days/<n>`, where `n` covers three days more than the window and Bankbote itself discards the transactions before the first day. Two days cover a server whose day is ahead of Bankbote's, one covers the clock change. This way the first day of the window is also always complete, which the sequence numbers of the `transaction_id` need ([Architecture](architecture.md#sequence-number)); `HibiscusSourceTest` checks this for every hour of two weeks across the clock change and for time zones from −11 to +14 hours.

Reading is done by a small client of its own on `java.net.http`, with Jackson's tree model and without reflection, to suit the native image. Bankbote needs no XML-RPC client.

### Values

| Column | Bankbote reads | Rule |
|---|---|---|
| `id` | identifier of the transaction | if it is missing, the transaction is not delivered |
| `konto_id` | must be the account being read | otherwise not delivered |
| `datum` | booking date | `yyyy-MM-dd`, also with a time, or `dd.MM.yyyy`; anything else is not delivered |
| `valuta` | value date | like `datum`; if it is missing, the booking date is used for the `transaction_id`. The schema requires it (`valuta DATE NOT NULL` in `mysql-create.sql` and `h2-create.sql`); a value date that cannot be read is not delivered |
| `txid` | the bank's transaction id | without leading or trailing spaces; see [Stable ids](#stable-ids) |
| `betrag` | amount | the form of `Double.toString`: digits, a point, an optional exponent; never with thousands separators or a comma. Exactly to the decimal places of the account's currency, otherwise not delivered |
| `flags` | pending | see below |
| `zweck`, `zweck2`, `zweck3` | purpose text | non-empty lines, one line each |
| `empfaenger_name`, `empfaenger_name2` | name of the counterparty | joined with a space |
| `empfaenger_konto` | account of the counterparty | a valid IBAN becomes `bank_party_iban`, anything else `bank_party_account_number` |
| `art` | type of the transaction | as the bank names it |
| `endtoendid`, `customerref` | reference | see [Architecture](architecture.md#fields) |
| `endtoendid`, `mandateid`, `creditorid`, `gvcode`, `addkey`, `purposecode` | structured bank data | see [Structured bank data](#structured-bank-data) |
| `waehrung` of the account | currency | ISO 4217 with fixed decimal places, otherwise the account is not delivered |

A transaction that cannot be read reliably is never delivered and is counted as failed in the summary; the reason is in the log, without the content of the transaction.

## Structured bank data

Targets with the Bankbote app get their own fields for SEPA references and the bank's codes on every transaction ([App](app.md#structured-bank-data)). Read in Hibiscus 2.12.4 (`2f610866`), Hibiscus Server 2.12.4 (`7ca698ef`), hbci4java 4.1.10 (`67e401f1`) and datasource (`e5a9a48`, in the image as `de_willuhn_ds.jar` 2.8.1, build 221; `BeanUtil.getProperties` compared in the bytecode of the jar). At the places below, the versions `e8866490` (Hibiscus) and `a8a1cfbd` (Hibiscus Server) do not differ from 2.12.4. The schema in `plugins/hibiscus/sql/` of the integration test image is byte for byte that of Hibiscus 2.12.4.

**The keys in the JSON are the columns of the table.** `JsonUtil.java` (Hibiscus Server, lines 72–89) writes every attribute from `BeanUtil.getProperties`, and for a `GenericObject` these are the column names from the JDBC metadata, in lower case (datasource, `BeanUtil.java` lines 44–48, `db/AbstractDBObject.java` lines 140 and 180–187). A transaction therefore has exactly the keys `endtoendid`, `mandateid`, `creditorid`, `purposecode`, `gvcode`, `addkey`, `primanota`; derived values such as `EREF` or `SVWZ`, which `UmsatzImpl.getAttribute` (lines 457–539) knows, are not columns and never appear in the JSON. An empty column is missing.

| Column | Type (`sql/mysql-create.sql`) | Getter (`server/UmsatzImpl.java`) | from CAMT (hbci4java, `ParseCamt05200108.java`) | from MT940 (hbci4java, `GV_Result/GVRKUms.java`) | Bankbote |
|---|---|---|---|---|---|
| `endtoendid` | `varchar(100)`, line 311 | `getEndToEndId`, lines 844–846 | `TxDtls/Refs/EndToEndId`, trimmed (line 256) | only through the `EREF+` tag in the purpose, which Hibiscus splits (`Converter.java` lines 133–139) | end-to-end reference |
| `mandateid` | `varchar(100)`, line 312 | `getMandateId`, lines 862–864 | `TxDtls/Refs/MndtId` (line 257) | only through `MREF+` (`Converter.java` lines 143–149) | mandate reference |
| `creditorid` | `varchar(35)`, line 314 | `getCreditorId`, lines 898–900 | `RltdPties/Cdtr/Pty/Id/PrvtId/Othr/Id` for a debit, `RltdPties/Dbtr/…` for a credit, swapped for returns (lines 232–234, 266–279); **not** `CdtrSchmeId` | only through `CRED+` (`Converter.java` lines 153–160, at most 35 characters) | creditor id, **only for a debit** |
| `gvcode` | `varchar(3)`, line 307 | `getGvCode`, lines 736–738 | from `TxDtls/BkTxCd/Prtry/Cd`, split at `+`: with four parts (such as `NTRF+166+9310+997`) the second, with three the first (lines 315–330); never the ISO 20022 code (`Domn`) | the first three characters of field 86 (line 679) | business transaction code |
| `addkey` | `varchar(3)`, line 308 | `getAddKey`, lines 752–754 | the same code, the last part | field 86, `?34` (line 728) | transaction code addition |
| `purposecode` | `varchar(10)`, line 310 | `getPurposeCode`, lines 826–828 | `TxDtls/Purp/Cd` (lines 336–337) | never | Purpose Code |
| `primanota` | `varchar(100)`, line 300 | `getPrimanota`, lines 345–346 | the same code, the third or second part | field 86, `?10` (line 685) | not transferred, see [Architecture](architecture.md#fields) |

`Converter.java` (`HBCIUmsatz2HibiscusUmsatz`, lines 56–238) takes over the values from hbci4java: `gvcode` only if it is not `999` and has at most three characters (lines 99–100, `HBCIProperties.java` line 131), `addkey` with one to three characters (lines 102–103, `HBCIProperties.java` line 136). If a CAMT entry has no `NtryDtls`, all these columns stay empty (`ParseCamt05200108.java` lines 210–214). In camt.052.001.02 (`ParseCamt05200102.java`) the places are the same, at other lines; there the code is read only with four parts.

**SEPA tags in the purpose:** Only for MT940, and only if the column is still empty, does Hibiscus split `EREF+`, `MREF+` and `CRED+` out of the purpose text into the columns (`Converter.java` lines 131–160, `VerwendungszweckUtil.getTag` lines 162–190); the purpose itself stays unchanged. The list of tags (`VerwendungszweckUtil.java` lines 47–104) is `EREF`, `KREF`, `MREF`, `CRED`, `DBET`, `SVWZ`, `ABWA`, `IBAN`, `BIC`, `TAN1`, `TAN`. A value ends only at a `+` after a known tag (lines 237–295); a tag that is not in the list, such as `COAM+` or `OAMT+`, becomes part of the value before it. Checked with the `hibiscus.jar` of the image: from the lines `CRED+` with an invented creditor id of 18 characters, `COAM+0,00OAMT+12,50` and `SVWZ+Rechnung 4711`, `CRED` becomes the whole string from the id to the end of the purpose; it is longer than 35 characters, and `creditorid` stays empty. So these values in the columns are not always clean when a bank sends such tags; Bankbote takes the columns as they are and does not split the purpose itself, because a rule that Hibiscus does not have would arrive at different values than the server.

**Placeholders:** Neither Hibiscus nor hbci4java sets `NOTPROVIDED` or `NONREF` to empty during a fetch; in hbci4java, `NOTPROVIDED` only occurs when creating one's own orders (`AbstractSEPAGV.java` line 34), and in Hibiscus, `NONREF` only during export (`io/MT940UmsatzExporter.java` line 150). Bankbote takes the end-to-end reference, mandate reference and creditor id trimmed and leaves `NOTPROVIDED` and `NONREF` empty, as for `reference_number`; it takes codes trimmed.

**The creditor id only for a debit:** In CAMT, for a credit Hibiscus writes the payer's id into `creditorid`, which is not a creditor id, and the JSON does not say which format a transaction came from. For a debit, both formats name the creditor. Bankbote therefore delivers `creditorid` only for a negative amount. This means it is missing for a credit even when MT940 carries, with `CRED+`, one's own creditor id of a collected direct debit.

**Original amount and original currency:** No column. hbci4java reads an original amount (`UmsLine.orig_value`, `GVRKUms.java` lines 69–75) from `/OCMT/` in field 61 for MT940 (lines 638–674), and for CAMT only for returns from `TxDtls/AmtDtls/InstdAmt/Amt` (`ParseCamt05200108.java` lines 232–243); `Converter.java` never takes it over. The two fields stay empty for Hibiscus Server.

**Transaction id and customer reference** are already covered under [Stable ids](#stable-ids) and [Values](#values); `txid` stays empty for MT940.

## Accounts without an IBAN

Hibiscus also holds accounts that have no IBAN, such as a card account. Bankbote recognises such an account by its account number and delivers it like any other, see [Architecture](architecture.md#account-keys) and [Operation](operation.md#an-account-without-an-iban).

- `hibiscus/sql/mysql-create.sql` (2.12.4, `2f610866`), table `konto`: `kontonummer VARCHAR(16) NOT NULL`, `unterkonto varchar(30) null`, `blz VARCHAR(15) NOT NULL`, `iban VARCHAR(40) NULL`, `bic VARCHAR(15) NULL`. Every account therefore has an account number, but not every one has an IBAN, and the only unique column of the table is `id`: two accounts can carry the same account number, at two banks or with a different `unterkonto`.
- `JsonUtil` omits an empty column (see [above](#which-interface-bankbote-reads)): an account without an IBAN has neither `iban` nor `bic` in `konto/list`, but `kontonummer` and `blz`. Checked against the running server, see [below](#checked-against-a-running-server).

**Rule in Bankbote:** If `iban` is empty, the `kontonummer` is the account's key, in upper case and without white space, provided it consists only of `A`–`Z` and digits and is not a valid IBAN; otherwise the account has no key and cannot be mapped. If `iban` holds anything, only that counts, even if it is not a valid IBAN. Bank code and sub-account are not part of the key; two accounts of the server with the same account number and without an IBAN both get nothing, and the report says so.

**Observed on a Hibiscus Server 2.13 with the card account of one bank, not backed by the source code and not reproduced in a test, which would need a bank:**

- The card account appears in `konto/list` with `id`, `kontonummer` (the card number), `blz`, `kundennummer`, `bezeichnung`, `name`, `waehrung` and `passport_class`, without `iban` and `bic`.
- Its transactions carry only `id`, `konto_id`, `datum`, `valuta`, `betrag`, `art`, `zweck` and `checksum`: no `txid`, no `empfaenger_name` or `empfaenger_konto`, no `customerref`, no `primanota`, no `gvcode`. Bankbote reads booking date, value date, amount, purpose and type from them; the `transaction_id` is of kind `c` with an empty counterparty account ([Architecture](architecture.md#accounts-without-an-iban)), and `reference_number`, `bank_party_name` and the fields of the counterparty account stay empty in ERPNext. Bankbote does not read `checksum`.
- ⚠️ **Whether a pending card transaction is recognised depends on the HBCI4Java of the server.** HBCI4Java up to 4.1.18 (`GV_Result/GVRKreditkartenUmsatz.java`, `getFlatDataUnbooked` is always empty) reports every card transaction as booked: `flags` is missing even for one the bank has not booked yet, and Bankbote takes it as booked and delivers it. If the bank changes the date, value date, amount or purpose when booking it, the booked transaction arrives as a further one, and the pending one stays in ERPNext until someone cancels it.
- **With the HBCI4Java of the codeministry fork** (`codeministry-io/hbci4java`, commit `47c5ca5`, same file, `addTransaction`), only a transaction the bank marks as finalized (field `finalized` with `J`) is booked; one without the mark or with another value is pending. Hibiscus then treats it like any pending transaction: by default the server does not store it at all, and with `umsatz.fetchnotbooked=true` it carries `FLAG_NOTBOOKED`, so that Bankbote counts it as `pending` and never delivers it, see [Pending transactions](#pending-transactions). ⚠️ A bank that never sends the mark therefore gets no card transaction delivered, and with the default of the server the report shows none as pending either: compare the first runs with the statement of the card.

## Pending transactions

- `hibiscus/src/de/willuhn/jameica/hbci/rmi/Umsatz.java`: `FLAG_NOTBOOKED = 1 << 1`, stored in the `flags` column.
- `hibiscus/src/de/willuhn/jameica/hbci/server/hbci/HBCIUmsatzJob.java`: during a fetch, pending transactions get `umsatz.setFlags(Umsatz.FLAG_NOTBOOKED)` and `setSaldo(0d)`. They are rows of their own: if the bank no longer reports a pending transaction, it is deleted; the booked transaction arrives as a new row with a new, higher id. The checksum of a pending transaction gets `notbooked` appended (`UmsatzImpl.java`), so that it does not coincide with that of the booked one.
- `hibiscus.server/cfg/de.willuhn.jameica.hbci.HBCI.properties`: by default the payment server does not fetch pending transactions at all (`umsatz.fetchnotbooked=false`, "Vorgemerkte Umsaetze per Default nicht abrufen", "do not fetch pending transactions by default").

**Rule in Bankbote:** A transaction is pending if `flags` is a number with bit 2 set. If `flags` is missing or empty, it is booked. If it contains anything other than a number, the transaction is not delivered. A pending transaction is never delivered, carries only its id in Bankbote and gets no `transaction_id`; the booked transaction arrives later as a row of its own and only then gets one. This way no duplicate arises even when the server fetches pending transactions.

Over XML-RPC this could not be told apart: there `flags` is missing, and the balance 0 of a pending transaction also occurs for booked ones.

## Stable ids

The `id` of the `umsatz` table is a sequential integer key (`IDENTITY` in H2, `AUTO_INCREMENT` in MySQL). It belongs to the database, not to the transaction: a rebuilt database, or an account deleted and fetched again, gives the same transactions new ids, and a new database counts from 1 again. Bankbote's `transaction_id` is therefore not based on it but on the transaction itself, see [Architecture](architecture.md#the-identifier-transaction_id). Bankbote uses the id only for the order in which the server received the transactions.

**The bank's transaction id (`txid`):**

- `hbci4java`, `GV_Result/GVRKUms.java`, lines 125–129: `UmsLine.id` is filled "NUR BEI CAMT" ("only for CAMT"); "Bei MT940-Abruf ist der Wert leer" ("for an MT940 fetch the value is empty").
- `hbci4java`, `GV/parsers/ParseCamt05200102.java`, lines 202–256, and likewise in the parsers of the other camt.052 versions: `line.id` is `TxDtls/Refs/Prtry/Ref`, trimmed; if that is `null`, the `AcctSvcrRef` of the entry, failing that the one of the transaction details, both untrimmed. `line.id` is set only if the transaction details have `Refs`. Only the first `NtryDtls` of an entry are read, and of those only the first `TxDtls`; an entry with `NtryDtls` but without `TxDtls` is skipped. `line.customerref` is the trimmed `AcctSvcrRef` of the entry, so it can be the same string.
- `hibiscus`, `server/Converter.java`, line 63: `umsatz.setTransactionId(u.id)`, without `clean` and without a check; `UmsatzImpl.java`, lines 805–820, writes it to the `txid` column (`varchar(100)`).
- **Placeholders:** Neither HBCI4Java nor Hibiscus sets placeholders such as `NONREF` or `NOTPROVIDED` in `txid` to empty. In hbci4java both strings occur only when creating one's own SEPA orders (`AbstractSEPAGV.ENDTOEND_ID_NOTPROVIDED`), in Hibiscus only when exporting as MT940 (`MT940UmsatzExporter`). An empty `Prtry/Ref` stays an empty string and does not lead to the `AcctSvcrRef`. Bankbote therefore itself treats an empty id and the placeholders `NONREF`, `NOTPROVIDED`, `NOTAVAILABLE` and `NOREF` as missing, see [Architecture](architecture.md#canonical-form).

**The matching during a fetch:**

- `hibiscus`, `server/UmsatzImpl.java`, `equals`, lines 302–330: a transaction is equal if it has the same id, otherwise if it has the same `txid` when both have one, otherwise if it has the same checksum. The `txid` comparison is exact, including case and spaces.
- `getChecksum`, lines 394–437: a checksum over type, **account id**, amount, customer reference, counterparty account, name, primanota, purpose, booking date and value date. The account id belongs to the database; the checksum is no use as an identifier across databases.
- `server/hbci/HBCIUmsatzJob.java`, lines 191–268: for every booked transaction fetched, Hibiscus counts how many equal ones it already has, and stores it only if the bank sent more equal ones in this fetch than the database holds. During a fetch, booked transactions are only inserted, never changed. Two equal transactions on one day are therefore two rows; the sequence number of the `transaction_id` counts them the same way.

A special case from the source code: if the bank gives a pending transaction and the booked one the same transaction id, Hibiscus may skip the booked one in this fetch as already present and store it only in the next fetch, after the pending one has been deleted. For Bankbote this only means that it arrives one run later.

## The `notify.url` notification

- `hibiscus.server/src/de/willuhn/jameica/hbci/payment/Settings.java`: `notify.url`, according to the Javadoc called "wenn die Synchronisierung lief" ("when the synchronisation ran"); it can also be set in Web-Admin (`web/beans/Settings.java`).
- `hibiscus.server/src/de/willuhn/jameica/hbci/payment/messaging/NotifyMessageConsumer.java`: listens for `SaldoMessage` for a `Konto`. Outside the user interface, only `HBCISaldoJob` sends it, after a successful balance fetch (`hibiscus/src/de/willuhn/jameica/hbci/server/hbci/HBCISaldoJob.java`).

What is sent:

- **one POST per account**, after that account's balance fetch, not after the transaction fetch, and not at all if "Saldo abrufen" ("fetch balance") is off for the account;
- `Content-Type: application/x-www-form-urlencoded`, body `context=` followed by the account as JSON with all columns, not URL-encoded;
- without login, without retry, without a timeout; redirects are followed, a response other than 200 is only logged;
- with `https`, every certificate is accepted (`TrustMessageConsumer`).

The message is passed on asynchronously (`MessagingQueue`), and the balance fetch runs before the transaction fetch. The notification can therefore arrive before the transactions of the same synchronisation are stored.

**Consequences for Bankbote:** The notification is only a hint. Bankbote does not read its body, waits `bankbote.notify-delay` (default 60 s) and then starts a run over all accounts; all notifications within that time result in the same run. The schedule catches synchronisations without a balance fetch. Because Hibiscus Server cannot send a login and trusts every certificate, the notification is intended to go to `http://127.0.0.1:8089/notify` within the shared network namespace, see [Security](security.md#the-endpoints).

## Electronic statements

Hibiscus fetches electronic statements (PDF) over FinTS and stores each one as a file. Bankbote delivers these files if `bankbote.statements.directory` is set, see [Operation](operation.md#electronic-statements). Read in Hibiscus 2.12.4 (`2f610866`), Hibiscus Server 2.12.4 (`7ca698ef`) and hibiscus.xmlrpc (`556dfef1`, in the image as 2.11.0-nightly).

**No interface other than the files.**

- `hibiscus.server/src/de/willuhn/jameica/hbci/payment/web/rest/` has exactly five beans: `BankBean` (`/hibiscus/bank/search`), `JobsBean` (`/hibiscus/jobs/list$`), `KontoBean` (`/hibiscus/konto/list$`), `UeberweisungBean` (`/hibiscus/ueberweisung/…`) and `UmsatzBean` (`/hibiscus/konto/…/umsaetze…`, `/hibiscus/umsaetze/query/…`). None of them returns statements; "kontoauszug" occurs in the whole repository only in the web console (`lib/velocity/account.vm` line 62, `web/beans/Account.java` line 127).
- hibiscus.xmlrpc registers seven services in `plugin.xml` (lines 24–30): `address`, `konto`, `umsatz`, `sepaueberweisung`, `sepalastschrift`, `sepasammellastschrift`, `sepasammelueberweisung`. None of them reads statements.
- In the integration test image, `plugins/hibiscus.server/hibiscus.server.jar` and `plugins/hibiscus.xmlrpc/hibiscus.xmlrpc.jar` contain no class with "Kontoauszug"; fetching and storing (`HBCISynchronizeJobKontoauszugPdf`, `KontoauszugPdfUtil`) are in `plugins/hibiscus/hibiscus.jar` and also run without a user interface.

**Where the files are** (`hibiscus/src/de/willuhn/jameica/hbci/MetaKey.java`, lines 89–99, and `server/KontoauszugPdfUtil.java`):

| Setting per account | Key | Default |
|---|---|---|
| Storage location | `kontoauszug.store.path` | working directory of the Hibiscus plugin plus `kontoauszuege`, so in the image `/data/hibiscus/kontoauszuege` |
| Folder | `kontoauszug.template.path` | `${iban}/${jahr}` |
| File name | `kontoauszug.template.name` | `${jahr}-${nummer}`, plus `.pdf` |

- `KontoauszugPdfUtil.createPath`, lines 410–414: `${iban}` is the account's IBAN without spaces, in the spelling in which Hibiscus holds it; if the account has no IBAN, the account number, otherwise nothing. `${nummer}` has three digits, padded with zeros (lines 444–445), such as `2026-010.pdf`.
- Lines 276–282 create missing folders and abort with "Erstellen des Ordners fehlgeschlagen" ("creating the folder failed") or "Kein Schreibzugriff" ("no write access") if Hibiscus may not write there. An existing file is never overwritten; a further one gets `-00001` before the extension (lines 293–336).
- With `kontoauszug.store.messaging`, Hibiscus stores the statements in an archive plugin instead of the file system (lines 259–267); then there is nothing for Bankbote to read.

**Year and number in the path.** In `document` mode (see [Operation](operation.md#attachment-or-document)), Bankbote sends the year and number of a statement along if its first page states them or, failing that, its path follows the Hibiscus default. Read in Hibiscus 2.12.4 (`2f610866`) and hbci4java 4.1.10 (`67e401f1`):

- `hibiscus/src/de/willuhn/jameica/hbci/MetaKey.java`, lines 94 and 99: folder template `${iban}` + `File.separator` + `${jahr}`, name template `${jahr}-${nummer}`.
- `server/KontoauszugPdfUtil.java`, `createPath`, lines 435–436: `${jahr}` is the year of the statement as `Integer.toString`; without a year, that of the creation date; otherwise the current one. Lines 444–445: `${nummer}` is `String.format("%03d", …)` of the number, **`001` without a number**; beyond 999 it gets longer, such as `1000`. Lines 510–515: after it come `.` and the extension of the format, `pdf` without a format; `hbci4java`, `GV_Result/GVRKontoauszug.java`, lines 41–51, knows `sta` (MT940), `iso` (ISO 8583) and `pdf`.
- `server/Converter.java`, `HBCIKontoauszug2HibiscusKontoauszug`, lines 355–375: without a year from the bank, Hibiscus takes the year of the start, end or creation of the statement, and as a last resort the current one. Lines 386–400: **without a number from the bank, Hibiscus counts up itself**, from the highest number of the account (`KontoauszugPdfUtil.getNewestWithNumber`, lines 620–633, sorted by year and number in descending order, so also across a year change) plus 1; if there is none, the number stays empty and the name carries `001`.
- `KontoauszugPdfUtil.receive`, lines 292–306, and `indexedFile`, line 334: if the file already exists, Hibiscus appends `-00001`, `-00002` … before the extension. **So a number can repeat within a year**, for example when the bank delivers no number or an estimated number coincides with a real one; the second file is then named `2026-010-00001.pdf`.

A bank that delivers no number over FinTS still prints it on the statement. Its first statement then lies as `2026/2026-001.pdf`, the next one, with that name taken, as `2026/2026-001-00001.pdf`, while their first pages say `Kontoauszug 13/2026` and `Kontoauszug 14/2026`. The name alone would make the first one number 1 and give the second one nothing.

Bankbote therefore takes year and number first from the heading of the statement (`statements/StatementText`, checked in `StatementTextTest`): only for content that starts with `%PDF-`, only from the first page, and only when that page names exactly one statement in a heading of the form `Kontoauszug 13/2026` at the start of a line. The word `Kontoauszug`, capitalised or in capitals, has nothing but white space before it on its line (so not `Depot-Kontoauszug`, `Depot Kontoauszug`, `siehe Kontoauszug 3/2026` or the end of a word broken over two lines), optionally with `Nr.`, `Nummer` or as `Kontoauszugsnummer`, followed by the number in one to three digits (at least 1), a slash and the year in four digits, with at most a few horizontal white space characters (a non-breaking space included, no line break) between the parts, and after the year no digit, slash or further part such as `-01`, `.1`, `- 13/2026`, `– 13/2026` or `bis 13/2026`; upper and lower case do not matter. A bare `Auszug 12/2026` does not count, as statements name their predecessor that way (`Kontostand am 30.11.2026, Auszug Nr. 12`). Two different headings on the first page give nothing, and so does a heading beside a mention of another statement anywhere on the page, such as `Übertrag aus Kontoauszug 12/2026`. The year of the heading must be that of the account's year folder in the path or next to it (a statement of December may arrive in January); a path without a year folder takes nothing from the text. If the name gives a number above 1 as well and the heading names another year or number, neither is sent, with one warning in the log that names the masked IBAN of the account, without the file and without the values of the heading.

Reading is bounded: after 65,536 characters or 200,000 operators on the first page Bankbote stops and takes nothing from the text, and a PDF that cannot be read (one that needs a password to open, a broken file, too much text, even an exhausted memory or stack) gives nothing either, with one warning in the log that names only the kind of failure, never the content; the statement is delivered all the same. PDFBox's own log lines are switched off, as they carry names from the document. The native program carries the resources of PDFBox that text extraction needs (`META-INF/native-image/com.encircle360.oss/statement-text/reachability-metadata.json`) and an invented statement with an embedded font and three standard fonts that are not embedded; `bankbote --check-statement-text` reads it and exits with 0 only if it finds its year and number, which the smoke test of every image and program checks.

When the text gives nothing, Bankbote takes year and number from the path, but only for a path below the account's folder of the form `<year>/<year>-<number>.<pdf|sta|iso>`, in which both years are equal and have four digits, and the number is written exactly as `%03d` writes it and is **at least 2** (`statements/StatementNumber`, checked in `StatementNumberTest`). Any other path, including one with `-00001`, with an upper-case extension or with a further level, sends neither of the two values. `001` sends neither either: Hibiscus writes it for a statement that came without a number, and the name cannot tell that from the first statement of a year. A number above 1 is the one Hibiscus keeps: if the bank delivered none, it may be estimated, and Bankbote cannot tell this from the name. The identifier of a statement remains its content, never year and number.


**What Bankbote makes of it:** The first level below the directory is the account's IBAN; everything below it belongs to that account. Bankbote compares the folder name with the IBAN after normalisation, so it also matches with spaces or lower-case letters. The folder template and the storage location must therefore stay as they are, or start with `${iban}`; an account without an IBAN ends up in a folder named after its account number, which Bankbote maps to no account and reports as a file without an account, even if the account itself is mapped to a target by its account number. The folder name appears neither in the log nor in the health endpoint.

**Turning on the fetch:**

- The server's web console has the checkbox "Elektr. Kontoauszüge abrufen" ("fetch electronic statements") per account (`lib/velocity/account.vm` line 62). In `web/beans/Account.java` line 127 it sets `SynchronizeOptions.setSyncKontoauszuegePdf`, stored as `sync.konto.<id>.kontoauszugpdf` in the plugin's settings (`hibiscus/src/de/willuhn/jameica/hbci/SynchronizeOptions.java`, lines 147 and 235; off by default).
- That alone does not fetch anything yet. `synchronize/hbci/HBCISynchronizeJobProviderKontoauszugPdf.java`, lines 55–66, creates the job only if the **interval** is also due: `kontoauszug.interval` (`MetaKey.java` line 74) with the values `never` (default), `always`, `weekly`, `biweekly` and `monthly` (`KontoauszugInterval.java`, lines 36–47). With `never`, the synchronisation never fetches a statement.
- The interval cannot be set in the web console; it has no field for it, nor for the storage location and the templates. It can be set in the Hibiscus desktop client (the electronic statement settings of an account, `KontoauszugPdfSettingsDialog`) or in the server's database: the values per account are in the `property` table under `meta.konto.<ID des Kontos>.kontoauszug.interval` (`AbstractHibiscusDBObject.java` lines 44–72, `DBPropertyUtil.java` lines 239–277), for example with the value `monthly`. This is a limit of the web console, not of Bankbote; it was read from the source code, not checked against a running server with a bank.

## Checked against a running server

The `hibiscusTest` suite (see [Development](development.md#integration-tests)) starts Hibiscus Server 2.12.4 from the image of encircle360-oss/hibiscus-server-image with MariaDB 11.8 in `utf8mb3`, the way an operator runs it: read-only root file system, without capabilities, master password and database password as files, both newly generated on every run. There is no bank; the test writes accounts and transactions over JDBC into the `konto` and `umsatz` tables of the vendor's schema (`plugins/hibiscus/sql/mysql-create.sql`), with invented values.

| Assumption | Result |
|---|---|
| The JSON beans respond as soon as the server is running | **refuted:** a start goes through four phases, measured with a loop that starts before the container: connection refused while the port is not published; connection accepted and closed during the TLS handshake while the published port has nobody behind it; HTTP 500 with `no command found for REST url` for about half a second, even after the entry point's `all plugins initialised` message, because the beans are registered only after the web server (`RestMessageConsumer`, "searching auto rest beans"); then 200. On the CI runner the phases take longer. Bankbote treats all three the same, as a source that cannot be read yet, and repeats such a run once after `notify-delay` (`StartBesideHibiscusTest`); the tests wait with `Readiness` through all three phases until `konto/list` responds with 200 (`ReadinessTest`) |
| The server sees rows written into the database beside it | **confirmed:** immediately, without a restart; the checksum (`checksum`) and other derived columns may stay empty |
| Login with any user name and the master password | **confirmed**, with one restriction: an **empty** user name results in 401, like a wrong or missing password. Bankbote therefore no longer starts with an empty `bankbote.hibiscus.username` |
| `konto/list` with `id`, `iban`, `waehrung` | **confirmed;** an account without an IBAN has no `iban` key |
| An account without IBAN and BIC | **confirmed:** `konto/list` names it with `kontonummer` and `blz`, without `iban` and `bic`; a transaction that has only booking date, value date, amount, type and purpose comes without `txid`, `empfaenger_name`, `empfaenger_konto` and `flags` and is read. The test writes the rows itself; what a bank delivers for a card account is not checked by this |
| `datum` as `yyyy-MM-dd` | **confirmed** |
| `betrag` like `Double.toString` | **confirmed:** `-1234.56`, `7.1`, `-0.5`, `0.0`, from ten million on in exponent notation, such as `1.0E7`, `1.23456789E7`, `9.999999999E7`; Bankbote reads all of them exactly |
| `flags` with `FLAG_NOTBOOKED` | **confirmed:** `2` and `3` pending, `0` and `1` booked, an empty column is missing from the JSON. The column cannot hold an empty text; it is a number |
| Umlauts, the euro sign and characters outside Latin-1 in purpose and name | **confirmed:** `ä ö ü ß €`, `Ł`, `Ω` and typographic quotation marks arrive unchanged, even with the vendor's JDBC parameters (`characterEncoding=ISO8859_1`) |
| Content type and character set | `application/json` **without** `charset`, the content is UTF-8; Bankbote reads `application/json` as UTF-8 |
| Window `days/<n>` | **confirmed:** `n` days back from the server's day (time zone Europe/Berlin), bookings dated in the future included; Bankbote discards the extra days itself |
| `valuta` and `txid` | **confirmed:** `valuta` as `yyyy-MM-dd`, even when it differs from the booking date; `txid` unchanged, with leading and trailing spaces, an empty column is missing from the JSON |
| Order and limit | newest first by `datum`, then by `id` descending; **no limit**, 10,051 transactions arrived completely |
| An account that does not exist | HTTP 500, Bankbote reports it as an error of the account |
| Certificate | CN from `HIBISCUS_CERT_HOSTNAME`, `O=Jameica Certificate`, without subjectAlternativeName; the server presents exactly the certificate of the `jameica` entry in `/data/cfg/jameica.keystore`. Web-Admin does **not** show its fingerprint, see [Operation](operation.md#the-certificate-of-the-hibiscus-server) |
| Passwords in the server's log | none |
| Columns with SEPA data | **confirmed:** `endtoendid`, `mandateid`, `creditorid`, `gvcode`, `addkey`, `purposecode` and `primanota` arrive under these names and unchanged, leading and trailing spaces included; empty columns are missing. Bankbote reads them as described under [Structured bank data](#structured-bank-data): trimmed, `NOTPROVIDED` empty, the creditor id only for a debit (`HibiscusServerIT`) |

Another test starts the whole Bankbote service against this server and two fake ERPNext instances: every account goes to its target, pending transactions and unmapped accounts go nowhere, two equal transactions on one day arrive as `…-1` and `…-2`, a notification over `/notify` triggers a run that delivers nothing twice, after all transactions of the account are deleted and inserted again with new ids in a different order a further run also delivers nothing, and the log contains neither password nor IBAN, purpose or name.
