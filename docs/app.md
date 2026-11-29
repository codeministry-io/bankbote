# Die App für ERPNext

Die Frappe-App `bankbote` liegt an der Wurzel des Repositories, neben dem Dienst unter `connector/`. Sie gibt ERPNext 16 einen eigenen Beleg für elektronische Kontoauszüge, die Rolle des Dienstbenutzers, Felder für strukturierte Bankdaten an Bank Transaction und eine Methode, über die der Bankbote Connector einen Auszug liefert. Ohne die App liefert der Connector wie bisher: Umsätze über die REST-API ohne die strukturierten Bankdaten, Kontoauszüge als private Anhänge am Bankkonto ([Betrieb](betrieb.md#elektronische-kontoauszüge)).

## Was die App mitbringt

| Was | Name | Wofür |
|---|---|---|
| Modul | Bankbote | hält DocType, Arbeitsbereich und Seitenleiste |
| DocType | `Bank Statement` (Kontoauszug) | ein Auszug als private PDF-Datei an einem Bankkonto des Unternehmens |
| Rolle | `Bankbote` | die Rolle des Dienstbenutzers, siehe [Die Rolle Bankbote](#die-rolle-bankbote) |
| Felder an Bank Transaction | Abschnitt „Strukturierte Bankdaten“ | SEPA-Referenzen, Codes der Bank und Referenzen von PayPal, siehe [Strukturierte Bankdaten](#strukturierte-bankdaten) |
| API | `bankbote.api.ping`, `bankbote.api.deliver_statement` | siehe [API](#api) |
| Verbindungen am Bankkonto | Gruppe „Kontoauszüge“ | die Auszüge eines Bankkontos im Formular des Bankkontos, neben dem, was ERPNext dort zeigt |
| Arbeitsbereich | Bankbote | Kontoauszüge, Banktransaktionen und Bankkonten, darunter der Kasten „Über Bankbote“ mit der installierten Version |
| Seitenleiste | Bankbote | dieselben drei Listen und der Arbeitsbereich, je mit Symbol, erreichbar über einen Eintrag in der Leiste von ERPNext |

Sonst ändert die App nichts, was ein Benutzer sieht: keine weiteren Felder an Dokumenten von ERPNext, keine Skripte in deren Formularen, keine geplanten Aufgaben, keine E-Mails. Die Seitenleisten und Arbeitsbereiche von ERPNext bleiben unverändert; die App bringt ihre eigenen, damit ein Update von ERPNext sie nicht überschreibt.

## Installation

Die App braucht Frappe und ERPNext 16 und Python 3.14.

```bash
bench get-app https://github.com/encircle360-oss/bankbote --branch vX.Y.Z
bench --site <site> install-app bankbote
bench --site <site> migrate
```

`bench get-app` klont das ganze Repository; installiert wird nur das Python-Paket `bankbote/`, der Connector und die Dokumentation gehören nicht dazu. Die Version der App ist die des Connectors, ein Tag `vX.Y.Z` gilt für beide ([Entwicklung](entwicklung.md#ein-release)).

Nach dem Installieren den Dienstbenutzer anlegen, wie unter [Der Dienstbenutzer in ERPNext](betrieb.md#der-dienstbenutzer-in-erpnext) beschrieben, und ihm die Rolle `Bankbote` geben. Ihre Rechte setzt die App selbst.

## Die Rolle Bankbote

Die App legt die Rolle an, wenn es sie noch nicht gibt, mit Zugang zum Desk. Bei der Installation und bei jedem `bench migrate` gibt sie ihr diese Rechte:

| DocType | Rechte | Woher |
|---|---|---|
| Bank Statement | Read, Create | aus der Definition des DocTypes |
| Bank Transaction | Read, Create, Submit | als Regel im Role Permissions Manager |
| Bank Account | Read | als Regel im Role Permissions Manager |

Die Rechte auf den DocTypes von ERPNext setzt die App über dieselbe Schnittstelle von Frappe, die der Role Permissions Manager benutzt (`frappe.permissions.add_permission`, `frappe.core.doctype.custom_docperm.custom_docperm.update_custom_docperm`). Die erste Regel an einem DocType kopiert dessen Standardrechte nach *Custom DocPerm* (`frappe.permissions.setup_custom_perms`), so dass alle anderen Rollen behalten, was sie hatten. Das ist dieselbe Folge wie bei einer Änderung von Hand: Ändert ERPNext später die Standardrechte dieser beiden DocTypes, gilt auf der Site weiter die Kopie, bis jemand im Role Permissions Manager *Zurücksetzen* wählt (danach setzt der nächste `bench migrate` die Regel der Rolle wieder).

- **Eine Rolle von Hand:** Gibt es die Rolle `Bankbote` schon mit genau diesen Rechten, wie die Anleitung des Connectors sie bisher anlegen ließ, ändert die Installation nichts daran. Der Role Permissions Manager gibt einer neuen Regel zusätzlich Export; eine so angelegte Rolle behält es. Legt die App die Regel selbst an, hat sie genau die Rechte der Tabelle. Fehlt ihr ein Recht, kommt es dazu. Rechte darüber hinaus, etwa Write auf geteilte Bankkonten, bleiben; die App nimmt nie ein Recht weg.
- **Ein zweiter `bench migrate`** schreibt nichts, wenn nichts fehlt.

## Strukturierte Bankdaten

Die App legt an Bank Transaction einen eigenen, zugeklappten Abschnitt „Strukturierte Bankdaten“ (`bankbote_structured_data_section`) hinter dem letzten Feld von ERPNext (`excluded_fee`) an, mit diesen Feldern:

| Feld | Typ | Bezeichnung | Inhalt |
|---|---|---|---|
| `bankbote_end_to_end_id` | Data (140) | Ende-zu-Ende-Referenz | die SEPA-Ende-zu-Ende-Referenz des Zahlers |
| `bankbote_mandate_reference` | Data (140) | Mandatsreferenz | die Mandatsreferenz einer SEPA-Lastschrift |
| `bankbote_creditor_id` | Data (140) | Gläubiger-ID | die Gläubiger-Identifikationsnummer einer SEPA-Lastschrift |
| `bankbote_transaction_code` | Data (140) | Geschäftsvorfallcode | der dreistellige Geschäftsvorfallcode der Bank (GVC) |
| `bankbote_transaction_code_addition` | Data (140) | Textschlüsselergänzung | was die Bank zum Geschäftsvorfallcode ergänzt |
| `bankbote_purpose_code` | Data (140) | Purpose Code | der Purpose Code der Zahlung nach ISO 20022 |
| `bankbote_paypal_bank_reference_id` | Data (140) | Bankreferenz von PayPal | PayPals `bank_reference_id` einer Einzahlung auf das oder Auszahlung vom PayPal-Guthaben, der Wert, der auch im Text der passenden Zeile am Bankkonto steht |
| `bankbote_paypal_reference_id` | Data (140) | Zugehörige PayPal-Transaktion | die ID des PayPal-Datensatzes, auf den sich die Zeile bezieht (`paypal_reference_id` vom Typ `TXN`) |
| `bankbote_original_currency` | Link auf Currency | Originalwährung | die Währung des Originalbetrags |
| `bankbote_original_amount` | Currency in `bankbote_original_currency` | Originalbetrag | der Betrag in seiner Originalwährung, ohne Vorzeichen |

Woher jeder Wert kommt und welche Felder eine Quelle heute leer lässt, steht unter [Architektur](architektur.md#strukturierte-bankdaten). Originalwährung und Originalbetrag füllt heute keine Quelle; die Felder sind da, damit eine Quelle, die einen eindeutigen Originalbetrag nennt, sie füllen kann, ohne dass die App sich ändert.

- **Namen:** Jedes Feld beginnt mit `bankbote_`, wie die Felder der App Steuerbote mit `steuerbote_`; so kann kein Feld von ERPNext oder einer anderen App denselben Namen haben. Andere Projekte dürfen sich auf genau diese Namen verlassen.
- **Länge:** Data-Felder haben die 140 Zeichen, die Frappe vorgibt. Keine Quelle gibt längere Werte (Hibiscus hält höchstens 100), und eine engere Spalte ließe ERPNext einen ganzen Bankumsatz wegen einer Angabe ablehnen; der Connector sendet einen längeren Wert gar nicht, statt ihn zu kürzen.
- **Eigenschaften:** schreibgeschützt im Formular, Berechtigungsstufe 0 (wer den Bankumsatz lesen darf, liest sie, die Rolle Bankbote kann sie beim Anlegen setzen), `no_copy` (eine Kopie übernimmt sie nicht), nicht übersetzbar, nicht Pflicht. Ende-zu-Ende-Referenz, Mandatsreferenz, Gläubiger-ID und die beiden Referenzen von PayPal haben einen Index der Datenbank, damit die Suche nach ihnen in der Liste schnell ist. Leere Felder zeigt der Desk nicht, wie jedes schreibgeschützte leere Feld.
- **Nur Angaben:** Nichts in ERPNext hängt an diesen Feldern, kein Feld holt Werte aus ihnen, und der Bankabgleich nutzt weiter `reference_number`, wo die Ende-zu-Ende-Referenz auch steht.
- **Anlegen:** bei `install-app` und bei jedem `bench migrate` über Frappes eigene Schnittstelle für Custom Fields (`frappe.custom.doctype.custom_field.custom_field.create_custom_fields`); sie legt an, was fehlt, und speichert ein Feld nur, wenn sich seine Definition geändert hat, so dass ein zweiter Migrate nichts schreibt. Jedes Feld trägt das Modul Bankbote und `is_system_generated`.
- **Ein Feld dieses Namens von Hand:** Hat eine Site schon ein Custom Field mit einem dieser Namen, das nicht zum Modul Bankbote gehört, oder hat ERPNext selbst ein Feld dieses Namens, lässt die App es, wie es ist, und nennt es nicht in `ping`; der Connector sendet dann diesen einen Wert nicht.

## Der Kontoauszug

Ein Kontoauszug (`Bank Statement`) gehört zu genau einem Bankkonto mit „Is Company Account“. Er ist kein einreichbarer Beleg und wird nicht geändert: Alle Felder sind schreibgeschützt, und niemand hat das Recht Write. Änderungen am Dokument führt Frappe in der Versionshistorie.

| Feld | Inhalt |
|---|---|
| Bankkonto (`bank_account`) | das Bankkonto; nur beim Anlegen gesetzt |
| Unternehmen (`company`) | aus dem Bankkonto übernommen |
| Jahr (`statement_year`), Nummer (`statement_number`) | aus dem Pfad der Datei bei Hibiscus, 0, wenn unbekannt; nie eindeutig |
| Datei (`file`) | die private PDF-Datei, am Dokument und an diesem Feld angehängt |
| Dateiname (`file_name`), Pfad an der Quelle (`source_path`) | wie die Datei bei Hibiscus hieß und wo sie unter dem Ordner des Kontos lag |
| SHA-256 des Inhalts (`content_sha256`) | von ERPNext aus dem Inhalt der Datei berechnet, nie aus der Anfrage übernommen |
| Titel (`title`) | Bankkonto mit Jahr und Nummer, etwa `Giro Nord - Testbank 2026/10`, sonst Bankkonto mit Dateiname |

Die Namen sind zufällig, zehn Zeichen wie `a1b2c3d4e5`; ein fortlaufender Zähler würde zwei gleichzeitige Lieferungen um eine Zeile der Datenbank streiten lassen, und MariaDB 11.8 bricht eine davon dann ab. Der Connector behandelt die Namen als undurchsichtig. Jahr und Nummer sind Angaben, wie die Quelle sie hat: Sie dürfen sich wiederholen, die App prüft keine Folge und leitet aus ihnen nichts ab. Ein Bankkonto hält jeden Inhalt nur einmal: `(bank_account, content_sha256)` ist eindeutig, im Controller und als eindeutiger Index der Datenbank (`unique_bank_account_content`). Derselbe Auszug an zwei Bankkonten ist zweimal ein Kontoauszug.

Im Desk bietet die Liste keinen Knopf „Neu“; Kontoauszüge kommen vom Connector. Wer das Recht Create hat, kann einen über die REST-API anlegen: erst die Datei privat hochladen, dann das Dokument mit `bank_account` und `file`. Der Controller berechnet dann den SHA-256 aus der Datei und hängt sie an. Eine öffentliche Datei lehnt er ab, ebenso eine, die der Benutzer nicht lesen darf.

### Wer was sieht

| Rolle | Rechte |
|---|---|
| Bankbote | Read, Create |
| Accounts User | Read |
| Accounts Manager | Read, Delete, Export, Report |
| Auditor | Read, Export, Report |
| System Manager | Read, Delete, Export, Report |

Die Datei sieht, wer den Kontoauszug lesen darf, denn sie hängt an ihm; sonst nur der Administrator. Eine User Permission auf *Company* beschränkt die Liste, das Dokument und die Datei wie bei jedem Beleg von ERPNext auf die Unternehmen des Benutzers. Löscht jemand einen Kontoauszug, löscht Frappe die Datei mit; der Connector liefert den Auszug dann beim nächsten Lauf neu. Hat ein anderes Bankkonto einen Kontoauszug mit demselben Inhalt, bleibt dessen Datei: Frappe legt gleiche Inhalte nur einmal auf der Platte ab und löscht die Datei erst, wenn kein anderer File-Eintrag denselben `content_hash` hat (`File._delete_file_on_disk` in `frappe/core/doctype/file/file.py`); `test_bank_statement.py` belegt das.

## API

Beide Methoden brauchen einen angemeldeten Benutzer, für den Connector API-Schlüssel und Geheimnis des Dienstbenutzers (`Authorization: token <key>:<secret>`). Gäste bekommen 403.

### `GET /api/method/bankbote.api.ping`

```json
{"message": {"app": "bankbote", "version": "0.6.1", "api": 1,
             "bank_transaction_fields": ["bankbote_end_to_end_id", "bankbote_mandate_reference",
                                         "bankbote_creditor_id", "bankbote_transaction_code",
                                         "bankbote_transaction_code_addition", "bankbote_purpose_code",
                                         "bankbote_paypal_bank_reference_id", "bankbote_paypal_reference_id",
                                         "bankbote_original_currency", "bankbote_original_amount"]}}
```

`version` ist die installierte Version der App, während der Entwicklung etwa `0.6.1.dev0`. `api` ändert sich nur mit einer inkompatiblen Änderung der Methoden. `bank_transaction_fields` nennt in dieser Reihenfolge die Felder der [strukturierten Bankdaten](#strukturierte-bankdaten), die die Site als Felder der App hat, ohne den Abschnitt; ein Feld gleichen Namens von Hand fehlt darin. Die Liste ist eine kompatible Ergänzung: `api` bleibt 1, und eine App ohne sie ist älter. Der Connector sendet einen Wert nur in ein Feld, das diese Liste nennt ([Architektur](architektur.md#strukturierte-bankdaten)). Nur `GET`; jeder angemeldete Benutzer bekommt die Antwort.

### `POST /api/method/bankbote.api.deliver_statement`

`multipart/form-data` mit diesen Teilen:

| Teil | Inhalt |
|---|---|
| `bank_account` | der Name (docname) des Bankkontos |
| `file` | die Datei mit ihrem Namen, ohne Pfad; Content-Type des Teils beliebig. Ein Name, der nicht reines ASCII ist, steht zusätzlich in `filename*=UTF-8''…` (RFC 5987); die App nimmt den Namen, den der Parser von Frappe daraus liest, und der bevorzugt `filename*` |
| `source_path` | optional, relativ, ohne `..` |
| `statement_year` | optional; fehlt oder leer: unbekannt, sonst 1000 bis 9999 |
| `statement_number` | optional; fehlt oder leer: unbekannt, sonst 1 bis 999999999 |

Alles geschieht in der Transaktion der Anfrage:

1. Der Benutzer muss Kontoauszüge anlegen und das Bankkonto lesen dürfen; das Bankkonto muss es geben, und es muss ein Konto des Unternehmens sein.
2. ERPNext berechnet den SHA-256 des Inhalts. Hält das Bankkonto schon einen Kontoauszug mit diesem Inhalt, wird nichts geschrieben, und die Antwort nennt ihn mit `"created": false`.
3. Sonst legt ERPNext die Datei privat an und den Kontoauszug, an dessen Feld `file` sie hängt. Es gelten die Prüfungen von Frappe für Dateien: Größe, erlaubte Endungen, und eine PDF-Datei muss sich lesen lassen und darf kein JavaScript enthalten.

```json
{"message": {"name": "a1b2c3d4e5", "created": true, "bank_account": "Giro Nord - Testbank",
             "content_sha256": "…", "file_url": "/private/files/2026-010.pdf", "is_private": 1}}
```

Die Typen der Antworten sind fest: `created` ist ein JSON-Boolean, `is_private` die Zahl 1, `api` eine Zahl, `content_sha256` 64 kleine Hexadezimalziffern, `file_url` beginnt mit `/private/files/`.

Liefern zwei Anfragen denselben Inhalt für dasselbe Bankkonto gleichzeitig, entscheidet der eindeutige Index: Die zweite Anfrage rollt ihre Transaktion zurück, mit ihrer Datei, und antwortet mit dem Kontoauszug der ersten und `"created": false`.

Scheitert eine Anfrage, nachdem Frappe die Datei schon geschrieben hat, rollt Frappe die Transaktion zurück und löscht die Datei auf der Platte wieder, außer eine andere Datei der Site hat denselben Inhalt (`File.on_rollback` in `frappe/core/doctype/file/file.py`).

**Fehler:** Jede Meldung nennt die Ursache und nie einen Wert der Anfrage, also weder den Inhalt der Datei noch Namen, IBAN oder Nummer des Bankkontos.

| Fall | Status |
|---|---|
| nicht angemeldet | 403 |
| Benutzer ohne das Recht, Kontoauszüge anzulegen, etwa Accounts User | 403 |
| Bankkonto, das der Benutzer nicht lesen darf, etwa wegen einer User Permission | 403 |
| Bankkonto, das es nicht gibt | 404 |
| `bank_account` fehlt | 417 |
| Bankkonto, das kein Konto des Unternehmens ist | 417 |
| keine Datei, leere Datei | 417 |
| Dateiname mit Pfad (`/` oder `\`) oder Steuerzeichen | 417 |
| `source_path` absolut, mit `..` oder Steuerzeichen | 417 |
| ungültiges Jahr oder ungültige Nummer, auch `0` | 417 |
| keine lesbare PDF-Datei | 417, „The file is not a readable PDF.“ (ohne die App antwortet Frappe hier mit 500) |
| PDF mit JavaScript | 417 |
| Endung, die die System Settings nicht erlauben | 417 |
| Datei über „Max File Size“ der System Settings | 417 |
| Anfrage über `max_file_size` der Site-Konfiguration, ohne Eintrag 25 MB | 413, bevor die App die Anfrage sieht |
| `GET` statt `POST`, bei `ping` `POST` statt `GET` | 403 (Frappe prüft die Methode mit `frappe.throw_permission_error`, `frappe/handler.py`, `is_valid_http_method`) |

Frappe liest den Körper jeder Anfrage außer `upload_file` nur bis `max_file_size` der Site-Konfiguration, ohne Eintrag 25 MB (`frappe/app.py`, `init_request`), und nicht bis zur Grenze der System Settings. Steht „Max File Size“ in den System Settings höher als 25 MB, gilt für Kontoauszüge trotzdem die Grenze der Site-Konfiguration.

### Was ein Bankkonto schon hält

Ohne eigene Methode, über die REST-API von Frappe, seitenweise:

```text
GET /api/resource/Bank Statement?filters=[["bank_account","=","<Bankkonto>"]]&fields=["name","content_sha256"]&limit_start=0&limit_page_length=100
```

Das Recht Read der Rolle genügt.

## Entfernen

```bash
bench --site <site> uninstall-app bankbote
```

Frappe löscht das Modul mit dem DocType Bank Statement, seiner Tabelle, dem Arbeitsbereich, der Seitenleiste und den Feldern der strukturierten Bankdaten an Bank Transaction, denn sie tragen das Modul. Die App löscht danach, was kein Modul hat: ihren Eintrag in der Leiste von ERPNext (Dock) mit allen Zeilen, die auf die Seitenleiste zeigen, und den Kasten „Über Bankbote“. Frappe löscht die Seitenleiste beim Entfernen ohne deren `on_trash` (`frappe/installer.py`, `_delete_linked_documents`), das sonst die Zeilen der Leiste mitnähme.

**Was bleibt:**

- **Die Dateien der Kontoauszüge**, als private Dateien, die nur noch der Administrator und der Dienstbenutzer öffnen können. Wer sie behalten will, lädt sie vorher herunter oder hängt sie im Dateimanager an das Bankkonto.
- **Die Spalten der strukturierten Bankdaten in der Tabelle von Bank Transaction**, mit den Werten der gelieferten Umsätze. Frappe löscht beim Entfernen eines Custom Fields nie dessen Spalte; der Desk zeigt die Werte nicht mehr, ein erneutes Installieren der App zeigt sie wieder.
- **Die Rolle `Bankbote` und ihre Rechte auf Bank Transaction und Bank Account.** Ein Connector, der weiter Umsätze liefert, arbeitet ohne die App weiter. Wer die Rolle nicht mehr braucht, entfernt ihre Regeln im Role Permissions Manager und die Rolle.

Die Suite prüft das in der CI: Nach `uninstall-app` gibt es DocType, Tabelle, Modul, Arbeitsbereich, Seitenleiste, Kasten, Eintrag in der Leiste und die Felder an Bank Transaction nicht mehr, ihre Spalten stehen noch, Rolle und Rechte stehen, die Verbindungen eines Bankkontos zeigen, was ERPNext zeigt, die Dateien sind privat und für einen Accounts User nicht lesbar, und ein weiterer `bench migrate` läuft durch.

## Was belegt ist

| Aussage | Wo belegt |
|---|---|
| Felder, Rechte, Liste, Filter, Name und Titel des DocTypes | `bankbote/tests/test_doctype_files.py` ohne Bench; `test_bank_statement.py` in einer Site |
| Accounts User liest Liste, Dokument und Datei, ändert, löscht und legt nichts an; eine User Permission auf Company beschränkt Liste, Dokument und Datei | `test_bank_statement.py` über HTTP |
| Löschen eines Kontoauszugs löscht die Datei auf der Platte | `test_bank_statement.py` |
| eindeutiger Index, auch wenn zwei Anfragen die Prüfungen passiert haben; zwei gleichzeitige Anfragen | `test_api.py`, `test_bank_statement.py` |
| jeder Status der Tabelle oben, keine IBAN und kein Inhalt in einer Antwort, kein Eintrag im Error Log | `test_api.py` über HTTP gegen die WSGI-Anwendung von Frappe |
| Rücknahme der Datei auf der Platte, wenn die Anfrage scheitert | `test_api.py` |
| Rechte der Rolle, Standardrechte der anderen Rollen, Rolle von Hand, zweiter Migrate | `test_role.py`; in der CI dazu eine Site, auf der die Rolle vor der Installation von Hand angelegt wird, und zwei `bench migrate` ohne Änderung an einer Regel |
| Verbindungen am Bankkonto ergänzen die von ERPNext | `test_desk.py`; die Gruppen von ERPNext stehen in `erpnext/accounts/doctype/bank_account/bank_account.json` (`links`), Frappe ruft den Hook danach auf (`frappe/model/meta.py`, `get_dashboard_data`) |
| Arbeitsbereich, Seitenleiste, Eintrag in der Leiste, Kasten mit der installierten Version | `test_menu.py` und `test_about_files.py` ohne Bench, `test_desk.py` in einer Site |
| Felder der strukturierten Bankdaten: Namen, Typen, Eigenschaften, Reihenfolge, ein Feld von Hand, deutsche Bezeichnungen | `test_bank_transaction_fields.py` und `test_translations.py` ohne Bench; `test_structured_fields.py` in einer Site: nach Installation und Migrate da, ein zweiter Migrate ändert nichts, ein Feld von Hand bleibt und fehlt in `ping`, der Dienstbenutzer legt über die REST-API einen eingereichten Bankumsatz mit allen Feldern an |
| `ping` nennt die Felder | `test_api.py`, `test_structured_fields.py`; gegen den Connector `ErpNextStatementDocumentsIT` |
| Entfernen | der Job `frappe` in `.github/workflows/app.yml` |

Gegen ein produktives ERPNext und gegen den Connector im Dokument-Modus ist die App noch nicht gelaufen.
