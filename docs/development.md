# Entwicklung

## Aufbau des Repositories

Der Dienst, Bankbote Connector, ist ein Gradle-Projekt im Verzeichnis `connector/`. Dort liegen Wrapper, Build, Quelltext, Tests und `Containerfile`; Dokumentation, CI und pre-commit liegen im Wurzelverzeichnis des Repositories. Die Frappe-App `bankbote` liegt ebenfalls im Wurzelverzeichnis, mit `pyproject.toml` und dem Paket `bankbote/`, siehe [Die App](#die-app).

| Pfad | Inhalt |
|---|---|
| `connector/build.gradle.kts`, `connector/settings.gradle.kts`, `connector/gradle.properties`, `connector/gradlew` | Build mit dem Gradle-Wrapper; Version des Dienstes in `connector/build.gradle.kts` |
| `connector/src/main/java/com/encircle360/oss/bankbote/` | der Dienst, Pakete wie in [Architektur](architektur.md#bausteine) |
| `connector/src/main/resources/application.yaml` | Vorgaben von Server, Actuator und `bankbote.*` |
| `connector/src/main/resources/META-INF/spring.factories` | meldet die Analyse für eine fehlerhafte Konfiguration an |
| `connector/src/test/java/com/encircle360/oss/bankbote/` | die Tests, je Klasse neben ihrem Paket |
| `connector/src/integrationTest/java/` | Integrationstests gegen echte Server in Containern, siehe [Integrationstests](#integrationstests) |
| `connector/src/integrationTest/images/Dockerfile` | die Images der Integrationstests, je mit Tag und Digest; wird nie gebaut |
| `connector/src/test/java/com/encircle360/oss/bankbote/testing/` | nachgebaute Server: `FakeHttpServer` (HTTP und HTTPS des JDK), `FakeHibiscus` (JSON-Beans mit eigenem Zertifikat und Master-Passwort), `FakeErpNext` (Bankkonten, Bankumsätze, Dateien und Ordner der REST-API mit Token; auf Wunsch die App Bankbote mit `ping`, `deliver_statement` als Multipart und Bank Statement, ohne sie die Antworten von Frappe für eine fehlende App), `FakeSource` (Quelle im Speicher), `FakeStatements` (Kontoauszüge im Speicher), `TestCertificate` (selbst signierte Zertifikate mit `keytool`, nur im temporären Verzeichnis) |
| `connector/Containerfile`, `connector/.dockerignore` | natives Image mit GraalVM, Laufzeit auf distroless; Kontext des Builds ist `connector/` |
| `.github/workflows/` | CI, siehe unten |
| `.github/scripts/smoke-test.sh` | Rauchtest des Images: gehärtet, mit eingehängter `application.yaml` ohne Argumente, Probe-Port von außerhalb des Containers, Start ohne und mit fehlerhafter Konfiguration; mit `--program <datei>` dieselben Prüfungen für das native Programm oder das Jar als gehärteter systemd-Dienst mit der Unit aus [Ohne Container betreiben](ohne-container.md) (braucht systemd und `sudo`, legt den Benutzer `bankbote` an) |
| `.github/scripts/check-glibc.sh` | prüft, dass das native Programm keine Bibliothek außer glibc und keine neuere glibc braucht, als [Ohne Container betreiben](ohne-container.md#voraussetzungen) nennt |
| `pyproject.toml`, `bankbote/` | die Frappe-App, siehe [Die App](#die-app) und [App](app.md) |
| `docs/` | Dokumentation |

## Einrichtung

Nötig ist ein JDK 25. Gradle kommt über den Wrapper (`connector/gradlew`), dessen Verteilung mit SHA-256 gepinnt ist. Eine Toolchain lädt der Build nicht selbst; `JAVA_HOME` oder der `PATH` muss auf ein JDK 25 zeigen. Auf NixOS etwa ein JDK 25 aus nixpkgs in einer `nix shell`. Alle Befehle mit `./gradlew` auf dieser Seite laufen im Verzeichnis `connector/`.

```bash
cd connector
./gradlew check            # tests, format check and the coverage gate
./gradlew spotlessApply    # formats the sources with google-java-format
./gradlew bootRun --args='--spring.config.additional-location=file:./local/'   # runs against a local configuration
```

Das native Image baut nur die CI, im Container. Lokal geht es im Wurzelverzeichnis mit `docker build -f connector/Containerfile -t bankbote-connector connector`, braucht aber mehrere GB Arbeitsspeicher und einige Minuten; danach prüft `.github/scripts/smoke-test.sh bankbote-connector` es wie die CI (braucht `docker`, `curl` und `openssl`).

pre-commit läuft wie in den anderen Projekten, im Wurzelverzeichnis; der Hook für Spotless ruft `connector/gradlew` auf:

```bash
python -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
.venv/bin/pre-commit install
.venv/bin/pre-commit run --all-files
```

## Tests

Jede Regel hat einen Test, und der Test kommt zuerst, als eigener Commit vor dem Code, der ihn grün macht. `./gradlew check` verlangt **100 % Abdeckung von Zeilen und Zweigen** (JaCoCo); ausgenommen ist nur `BankboteApplication`, die `main`-Methode.

Die Tests laufen auf der JVM und nur gegen Server auf `127.0.0.1`, die sie selbst starten. Es gibt keine echten Hosts, Banken, IBANs oder Zugangsdaten: IBANs sind erfunden mit gültiger Prüfziffer und einer Bankleitzahl `12345678`, Adressen enden auf `example.com`, Zertifikate entstehen beim Test mit `keytool` im temporären Verzeichnis, es liegt kein Schlüssel im Repository.

| Test | prüft |
|---|---|
| `IbanTest`, `SecretTest`, `TlsContextsTest` | IBAN, Geheimnisse, gepinntes Zertifikat und Zertifizierungsstellen |
| `HibiscusValuesTest` | Beträge mit Exponent, negativ und auf die Nachkommastellen der Währung; Tausendertrenner und Komma werden abgelehnt; Daten, Flags, Referenzen |
| `HibiscusSourceTest` | die JSON-Beans über HTTPS mit Master-Passwort, vorgemerkte und unlesbare Umsätze, Valuta und Transaktions-ID der Bank, Fenster mit vollständigem ersten Tag in jeder Zeitzone des Servers, Weiterleitungen, fremdes Zertifikat, Zeitlimit, Größengrenze, Zeichensatz |
| `ErpNextClientTest` | Bankkonten seitenweise, vorhandene Umsätze, Anlegen und Einreichen, Anhänge eines Bankkontos, Ordner, Hochladen als private Datei, Fehlerarten, Token nie an eine andere Adresse |
| `StatementDirectoryTest` | das Verzeichnis der Kontoauszüge: je Konto der Ordner mit seiner IBAN, versteckte Einträge, Endungen, symbolische Links beim Suchen und Lesen, Pfade außerhalb, Dateien der letzten Minute, Größengrenze, nicht lesbare Ordner, Dateien ohne Konto |
| `StatementDeliveryTest` | Kontoauszüge nach den Umsätzen: aus ohne Schlüssel, privat am Bankkonto im Ordner, zweiter Lauf, gleicher Auszug für zwei Konten, gelöschte Datei, Ordner anlegen oder nicht, ausgefallenes und angehaltenes Ziel, 403 beim Anhängen, Datei nicht privat oder nicht angehängt, Fehler, die keinen Umsatz aufhalten |
| `BankTransactionMapperTest` | die Felder des Bankumsatzes, auch einer Zeile von PayPal, und die strukturierten Bankdaten nur in den Feldern, die das Ziel hat |
| `StructuredDataDeliveryTest`, `StructuredDataTest` | strukturierte Bankdaten: ein `ping` je Ziel und Lauf, nur bei Bedarf; mit App alle Felder, ohne App, mit älterer App, mit unlesbarer Antwort keine und ein Hinweis, eine App mit einem Teil der Felder; vorhandene Zeilen bleiben, wie sie sind, die Kennung hängt nicht an den Feldern |
| `PayPalValuesTest` | Beträge auf die Nachkommastellen der Währung nach PayPal, Zeiten nach RFC 3339, Felder eines Umsatzes, Name des Zahlers, Salden, Scopes, `Retry-After` |
| `PayPalDetailsTest`, `PayPalDescriptionTest`, `PayPalEventCodesTest` | Angaben nur für die Beschreibung, streng gelesen und nie ein Grund, einen Datensatz abzulehnen; Reihenfolge, Bezeichnungen, Bereinigung und Grenzen der Beschreibung, Artikel, Referenz auf einen Datensatz derselben Lesung; die Tabelle der T-Codes und ihre Quelle in `docs/paypal.md` |
| `PayPalClientTest` | der Client gegen `FakePayPal` über HTTPS mit eigenem Zertifikat: Token und seine Erneuerung, Scopes, Stücke von 31 Tagen, Seiten, `RESULTSET_TOO_LARGE`, HTTP 429, verschobene Seiten, Statuswechsel, fremde `account_id`, drei Jahre, Fehler ohne Inhalt |
| `PayPalSourceTest` | die Quelle eines Händlers: Konten je Währung, Prüfung der `account_id`, ein Abruf je Lauf, Brutto- und Gebührenzeilen, Status, Rückzahlungen, Einbehalte, Abgleich des Saldos, Hinweise zum Zeitraum; jede Annahme über PayPal im Namen eines Tests |
| `PayPalConfigurationTest` | die Regeln der Konfiguration für PayPal, die Namen der Quellen und die Bindung aus Umgebungsvariablen |
| `SeveralSourcesTest`, `SourceDetailsTest` | mehrere Quellen in einem Lauf, ein Konto in zwei Quellen, Kontonummern statt IBAN, was eine Quelle über ein Konto sagt |
| `TransactionIdsTest` | die `transaction_id`: die Beispiele aus [Architektur](architektur.md#beispiele), Normalisierung, Platzhalter, laufende Nummern, eine neu aufgebaute Quelle |
| `DeliveryTest` | Mandantentrennung mit zwei und drei Zielen, ausgefallene, langsame und den Schlüssel ablehnende Ziele, Idempotenz auch nach einer neu aufgebauten Quelle, gleiche Umsätze eines Tages, Entwürfe, Zuordnung der Bankkonten, vorgemerkte und unlesbare Umsätze |
| `RunCoordinatorTest` | ein Lauf zur Zeit, Zusammenfassen von Anfragen, Nachholen bis zu einem Lauf ohne Fehler, Wartezeit der Benachrichtigung |
| `ConfigurationCheckTest`, `StartupFailureTest`, `BankboteConfigurationTest` | jede Regel der Konfiguration und der Start mit falscher Zuordnung |
| `BankboteServiceTest` | der ganze Dienst gegen `FakeHibiscus` und drei `FakeErpNext`, mit Benachrichtigung, Health und Log ohne Geheimnisse und persönliche Daten, ohne Kontoauszüge |
| `BankbotePayPalServiceTest` | der ganze Dienst gegen `FakeHibiscus`, zwei `FakePayPal` hinter einer Adresse (`PayPalFront`) und zwei `FakeErpNext`: Nachholen über mehr als 31 Tage, jede Quelle an ihr Unternehmen, Gebühren mit beiden Vorzeichen, mehrere Währungen, nicht zugeordnete Währung, Wechsel von `P` auf `S`, PayPal nicht erreichbar, fremde `account_id`, Health und Log ohne Werte von PayPal |
| `StatementDocumentDeliveryTest` | Kontoauszüge im Modus `document`: Bank Statements mit Pfad, Jahr und Nummer nur aus der Vorgabe von Hibiscus, `ping` einmal je Lauf und nur bei Bedarf, auch gemeinsam mit den Umsätzen, ein nicht erreichbarer `ping` hält das Ziel an, ohne App, mit API 2, unlesbar oder nicht erreichbar keine Auszüge und kein Anhang, zweiter Lauf, gleicher Auszug für zwei Konten, gelöschtes Dokument, `created: false`, 403, 404, 417 und `PdfReadError`, Antworten mit anderem Bankkonto, anderem SHA-256 oder nicht privat, zwei Ziele in verschiedenen Modi |
| `StatementNumberTest` | Jahr und Nummer nur aus einem Pfad genau in der Vorgabe von Hibiscus, siehe [Hibiscus Server](hibiscus.md#elektronische-kontoauszüge) |
| `BankboteStatementDocumentsServiceTest` | der ganze Dienst mit drei Zielen: Dokumente mit App, Anhänge, Dokumente ohne App; Modus je Ziel in Health und Log, ohne Namen, Pfade, Bankkonten und volle IBANs, zweiter Lauf |
| `BankboteStatementsServiceTest` | der ganze Dienst mit Kontoauszügen aus einem Verzeichnis wie von Hibiscus, Health und Log ohne Namen, Pfade und volle IBANs, zweiter Lauf |
| `ReportsTest`, `DeliveryHealthIndicatorTest`, `TriggerControllerTest` | Zusammenfassung, Log, Health, Endpunkte nur von Loopback |
| `ProbePortTest` | der Probe-Port beantwortet nur `GET` und `HEAD` von Liveness und Readiness mit dem Status allein, auch nach einem gescheiterten Lauf, und alles andere mit 404; der Hauptport behält alles; ein fehlerhafter Probe-Port und ein eigener Management-Server verhindern den Start |

Was nur gegen einen echten Hibiscus Server und ein echtes ERPNext geprüft werden kann, steht im [README](../README.md#was-getestet-ist-und-was-nicht) und in [Betrieb](betrieb.md#der-dienstbenutzer-in-erpnext).

## Die App

Die App braucht Python 3.14 und für ihre Tests mit Frappe eine Bench mit Frappe und ERPNext 16 und einer Site mit ERPNext. Ohne Bench laufen die Module ohne Frappe-Import (`bankbote/rules.py`, `bankbote/about.py`, `bankbote/bank_transaction_fields.py`) und die Tests, die nur Dateien lesen:

```bash
python3.14 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
.venv/bin/pytest           # the tests without bench, testpaths in pyproject.toml
.venv/bin/pytest --cov     # with coverage of the modules without Frappe; fails below 100 %
```

Mit einer Bench:

```bash
cd $PATH_TO_YOUR_BENCH
bench get-app --soft-link ~/src/bankbote
bench --site <site> install-app bankbote
bench --site <site> set-config allow_tests true
bench --site <site> run-tests --app bankbote --coverage
```

Die Tests mit Frappe legen erfundene Unternehmen, Bankkonten und Benutzer an und schreiben sie fest, weil ihre HTTP-Anfragen in eigenen Threads mit eigener Datenbankverbindung laufen (`bankbote/tests/helpers.py`); eine Site nur für Tests nehmen. Lokal ist eine Bench nicht nötig: Der Job `frappe` der CI baut eine.

| Test | prüft |
|---|---|
| `test_rules.py` | Jahr, Nummer, Dateiname, Pfad an der Quelle, Inhalt, SHA-256 und Titel eines gelieferten Auszugs |
| `test_bank_transaction_fields.py` | Namen, Typen, Eigenschaften und Reihenfolge der Felder der strukturierten Bankdaten, welche die App anlegt und in `ping` nennt |
| `test_structured_fields.py` | die Felder in einer Site nach Installation und Migrate, ein zweiter Migrate, ein Feld von Hand, `ping`, ein Bankumsatz mit allen Feldern über die REST-API mit der Rolle Bankbote |
| `test_doctype_files.py`, `test_app_files.py` | Definition des DocTypes nach dem Vertrag mit dem Connector, Paketdaten, Hooks, die Version gegen die des Connectors, keine weiteren Eingriffe in ERPNext |
| `test_menu.py`, `test_about_files.py`, `test_translations.py` | Seitenleiste, Eintrag in der Leiste und Arbeitsbereich mit Symbolen, die der Desk hat (`tests/desk_symbols.txt`); Kasten „Über Bankbote“; jede deutsche Zeile |
| `test_bank_statement.py` | was Accounts User, Accounts Manager und der Dienstbenutzer sehen und dürfen, User Permissions auf Company, Löschen mit der Datei, ein Auszug von Hand über die REST-API, der eindeutige Index |
| `test_api.py` | `ping` und `deliver_statement` über HTTP mit jedem Status der [API](app.md#api), gleichzeitige Anfragen, Rücknahme der Datei |
| `test_role.py` | Rechte der Rolle, Standardrechte der anderen Rollen, Rolle von Hand, zweiter Migrate |
| `test_desk.py` | Arbeitsbereich, Seitenleiste, Leiste von ERPNext, Kasten und Verbindungen am Bankkonto in einer Site |

Der Job `frappe` in `app.yml` legt vor der Installation die Rolle `Bankbote` von Hand an, wie die Anleitung des Connectors es bisher verlangte, installiert die App, führt zweimal `bench migrate` aus und vergleicht die Rechte auf Bank Transaction und Bank Account danach (`bankbote/tests/ci.py`), lässt die Tests mit Abdeckung laufen, entfernt die App und prüft die Site ohne sie.

**Symbole:** `bankbote/tests/desk_symbols.txt` listet die Symbole der Sprites von Frappe 16.61.0 und ERPNext 16.61.0. Für eine neue Version die `<symbol>`-Elemente mit `id` `icon-…` oder `es-…` aus den Dateien unter `app_include_icons` ihrer `hooks.py` neu auflisten.

## Integrationstests

Die Integrationstests unter `connector/src/integrationTest` lassen Bankbote gegen echte Server in Containern laufen. Sie haben ein eigenes Source-Set und eigene Gradle-Tasks, liegen außerhalb der Abdeckungsgrenze der Unit-Tests und laufen nicht mit `./gradlew check`. Sie nutzen die nachgebauten Server der Unit-Tests mit, wo ein echter fehlt.

| Task | Tag | Server | Dauer, Speicher |
|---|---|---|---|
| `./gradlew hibiscusTest` | `hibiscus` | Hibiscus Server 2.12.4 aus dem Image von encircle360-oss/hibiscus-server-image mit MariaDB 11.8 | lokal etwa 40 s nach dem Laden der Images; Hibiscus Server bis etwa 500 MiB, MariaDB etwa 150 MiB, dazu die JVM der Tests |
| `./gradlew erpnextTest` | `erpnext` | ERPNext 16.61 aus dem Image von encircle360-oss/erpnext_germanized mit MariaDB 11.8 und Redis, für `ErpNextStatementDocumentsIT` mit der App Bankbote aus diesem Checkout; dazu für die ganze Kette Hibiscus Server mit MariaDB | lokal etwa 7 min nach dem Laden der Images, davon je Testklasse etwa 1,5 min für eine neue Site; ERPNext (gunicorn mit zwei Workern) etwa 300 MiB, MariaDB etwa 250 MiB, Redis wenige MiB; die ganze Kette mit Hibiscus Server zusammen unter 1,5 GiB |

Nötig ist ein Docker, das Testcontainers erreicht, und ein JDK 25. Jeder Task hat ein Zeitlimit (`hibiscusTest` 10 min, `erpnextTest` 20 min), jedes Warten auf einen Container eine Frist: `LogOrExit` wartet auf eine Zeile der Ausgabe und scheitert sofort mit Exit-Code und Ende der Ausgabe, wenn der Container vorher endet; `Readiness` wartet über abgelehnte Verbindungen, geschlossene Handshakes, Zeitüberschreitungen und 5xx hinweg. Ein gescheiterter Test trägt das Ende der Logs der Server mit maskierten Passwörtern (`ServerLogOnFailure`). Jede Testklasse startet ihre Container selbst und hält sie mit Testcontainers zusammen, die Hilfe `ryuk` von Testcontainers räumt nach einem Abbruch auf. Die Suiten nacheinander laufen lassen, nicht gleichzeitig.

**Hibiscus Server:** Der Test erzeugt Master-Passwort und Passwort der Datenbank bei jedem Lauf, legt sie als Dateien nur lesbar in den Container und startet den Server mit schreibgeschütztem Root-Dateisystem. Der Server legt beim Start das Schema des Herstellers in MariaDB an; `HibiscusServer.start` wartet danach mit `Readiness` bis zu drei Minuten, bis `konto/list` mit 200 antwortet, und nimmt abgelehnte Verbindungen, geschlossene Handshakes, Zeitüberschreitungen und 5xx bis dahin als „noch nicht bereit“; erst am Ende der Frist scheitert der Start mit dem Ende von `/data/jameica.log`. Scheitert ein Test, hängt `ServerLogOnFailure` die letzten Zeilen von `/data/jameica.log` mit maskierten Passwörtern an den Bericht. `HibiscusFixtures` schreibt erfundene Konten und Umsätze über JDBC in die Tabellen `konto` und `umsatz`; der Server sieht sie sofort. Das Zertifikat holt `HibiscusServer.certificateFromKeyStore()` aus `/data/cfg/jameica.keystore`, so wie [Betrieb](betrieb.md#das-zertifikat-des-hibiscus-servers) es beschreibt. Die Ergebnisse stehen unter [Hibiscus Server](hibiscus.md#gegen-einen-laufenden-server-geprüft).

**ERPNext:** Die Site heißt `localhost`, weil Frappe die Site nach dem Host der Anfrage wählt und die Tests sie unter `http://localhost:<Port>` erreichen. Ein Skript im Container schreibt die gemeinsame Konfiguration, legt die Site nur mit ERPNext an, erzeugt ihren Schlüssel zum Verschlüsseln, bevor gunicorn mit mehreren Workern startet (sonst können Worker verschiedene Schlüssel erzeugen, und ein API-Geheimnis lässt sich nicht mehr entschlüsseln), und startet dann gunicorn wie das Image. `ErpNextFixtures` richtet über die REST-API als Administrator den Einrichtungsassistenten, ein zweites Unternehmen, Bank, Sach- und Bankkonten und den Dienstbenutzer ein; seine Rechte setzt sie über den Permission Manager, wie es eine Administratorin täte, und teilt Bankkonten wie mit dem Teilen-Knopf des Desk. `ErpNextStatementsIT` prüft die Kontoauszüge: welche Rechte das Anhängen braucht und was sie sonst erlauben, wer die Dateien sieht, wie Frappe Dateien benennt, gleiche Inhalte ablegt und `content_hash` bildet, und dass eine Lieferung über Konten, Läufe und gelöschte Dateien hinweg nichts doppelt hochlädt. `ErpNextPayPalIT` liefert über den nachgebauten PayPal in Bankkonten ohne IBAN, gefunden über `bank_account_no`, mit eigenem Sachkonto je Währung (EUR und USD), und prüft Brutto- und Gebührenzeilen, die Ablehnung durch ERPNext bei einem Sachkonto in anderer Währung und den zweiten Lauf. `ErpNextStatementDocumentsIT` prüft die Kontoauszüge als Dokumente der App Bankbote auf einer eigenen Site, auf der `ErpNextServer.startWithApp` die App aus diesem Checkout installiert: Gradle nennt das Wurzelverzeichnis in der Systemeigenschaft `bankbote.app`, der Container bekommt `bankbote/` und `pyproject.toml` nur lesend eingehängt, kopiert sie nach `apps/bankbote` und legt wie das Image für seine eigenen Apps eine `.pth`-Datei an, ohne pip und ohne Netz; `bench new-site` installiert dann ERPNext und die App. Frappe liest jede hochgeladene PDF; die Tests schicken deshalb kleine, gültige PDF-Dateien (`Pdfs`). Die Ergebnisse stehen unter [Betrieb](betrieb.md#der-dienstbenutzer-in-erpnext).

**Images:** Jedes Image, auch `testcontainers/ryuk`, steht mit Tag und Digest in `connector/src/integrationTest/images/Dockerfile`, das Dependabot aktuell hält. Die Tests lesen es; `connector/build.gradle.kts` gibt Testcontainers das Image von `ryuk` über `TESTCONTAINERS_RYUK_CONTAINER_IMAGE`. Eine Variable `BANKBOTE_IMAGE_<STAGE>` ersetzt ein Image, etwa ein selbst gebautes:

```bash
(cd ../../hibiscus-server-image && ./build.sh)       # builds hibiscus-server:local
BANKBOTE_IMAGE_HIBISCUS_SERVER=hibiscus-server:local ./gradlew hibiscusTest
```

## Stil

- Java 25, Spring Boot 4, google-java-format über Spotless; `javac` mit `-Xlint:all -Werror`.
- Die App: Python 3.14, `ruff` mit der Konfiguration in `pyproject.toml`, Tabs wie im Frappe-Ökosystem; Englisch als Quellsprache der Oberfläche, Deutsch in `bankbote/translations/de.csv`.
- Code, Kommentare und Commits englisch, Dokumentation, Issues und Pull Requests deutsch.
- Geld ist `BigDecimal`, nie `double`; Beträge werden nie gerundet, sondern genau gelesen oder abgelehnt.
- Was Geheimnisse oder persönliche Daten trägt, hat ein `toString()`, das sie nicht zeigt.
- Kommentare nennen eine Bedingung, die der Code nicht zeigen kann, nie die Geschichte einer Änderung.
- Abhängigkeiten nur, wenn es nicht ohne geht: Heute sind es Spring Boot mit Web MVC, Actuator und Validation; HTTP läuft über `java.net.http`, JSON über das Baummodell von Jackson aus Spring Boot. Was dazukommt, wird exakt gepinnt und begründet.

## CI

| Workflow | Jobs |
|---|---|
| `tests.yml` | `./gradlew check` in `connector/`: Tests, Format, Abdeckung; in Pull Requests nur, wenn sie `connector/` berühren |
| `app.yml` | die App: Tests ohne Bench mit Abdeckung, die Regeln von Frappe für semgrep, und in einer Site mit Frappe und ERPNext `version-16` Installation über eine Rolle von Hand, zwei Migrates, die Tests mit Abdeckung und das Entfernen; nur, wenn eine Änderung die App, `pyproject.toml`, `requirements-dev.txt`, das README, `docs/app.md` oder `connector/build.gradle.kts` (die Version) berührt |
| `integration-erpnext.yml` | `./gradlew erpnextTest` in Pull Requests, die ERPNext-Client, Lieferung, Konfiguration, die Suite oder den Build berühren, auf `main` und wöchentlich, mit 35 min Zeitlimit; ein fehlgeschlagener wöchentlicher Lauf öffnet oder ergänzt ein Issue. Das Image ist groß und eine neue Site braucht Minuten, deshalb nicht in jedem Pull Request |
| `integration.yml` | `./gradlew hibiscusTest` in jedem Pull Request, der `connector/` berührt, auf `main` und wöchentlich: die Suite braucht etwa eine Minute, und der wöchentliche Lauf bemerkt Änderungen an Images oder Runner zwischen den Pull Requests |
| `linters.yml` | pre-commit: Dateihygiene, `shellcheck`, `hadolint`, `zizmor`, Spotless, `ruff` |
| `security.yml` | `gitleaks` über die ganze Historie, `zizmor`, Trivy über die Bibliotheken des ausführbaren Jars, CodeQL für Java und Python |
| `image.yml` | natives Image und Container aus `connector/` für `linux/amd64` und `linux/arm64` auf eigenen Runnern, Rauchtest mit erfundenen Zugangsdaten, gehärtet und mit Probe-Port; dazu die Dateien des Releases: das native Programm, aus dem getesteten Image kopiert, auf einem Runner seiner Plattform mit `check-glibc.sh` und als systemd-Dienst mit dem Rauchtest geprüft, das ausführbare Jar aus `./gradlew bootJar` mit Java 25 ebenso und mit SBOM, beide nach der Version benannt mit `SHA256SUMS` als Artefakt `release-files`. In Pull Requests, die den Dienst, seinen Build, die Skripte oder `docs/ohne-container.md` berühren. Veröffentlicht nur, wenn `release.yml` es aufruft: dann prüft es, dass das gepushte Image dasselbe Programm enthält, und attestiert die Dateien, bevor das Image seine Tags bekommt |
| `release.yml` | bei einem Tag `vX.Y.Z`: prüft Tag gegen `version` in `connector/build.gradle.kts`, `__version__` in `bankbote/__init__.py` und `CHANGELOG.md`, veröffentlicht `ghcr.io/encircle360-oss/bankbote-connector:X.Y.Z` und `:X.Y` mit SBOM und Provenienz und legt das GitHub-Release mit dem Abschnitt aus dem Changelog an, mit den Dateien aus `image.yml`: `bankbote-connector-X.Y.Z.jar`, `bankbote-connector-X.Y.Z-linux-amd64`, `bankbote-connector-X.Y.Z-linux-arm64`, `SHA256SUMS` und den SBOMs `bankbote-connector-vX.Y.Z-amd64.spdx.json`, `-arm64.spdx.json` und `-jar.spdx.json` |

Alle Actions sind per Commit-SHA mit der Version als Kommentar gepinnt, die Basis-Images und die Images der Integrationstests per Digest, Gradle per SHA-256 der Verteilung, die Plugins und Bibliotheken exakt (die Bibliotheken über die BOM von Spring Boot). Dependabot schlägt wöchentlich Updates vor, mit sieben Tagen Wartezeit.

## Ein Release

Connector und App haben eine Version und einen Tag. Die App schreibt sie in der Form von PEP 440: `X.Y.Z` im Connector ist `X.Y.Z` in der App, `X.Y.Z-SNAPSHOT` ist `X.Y.Z.dev0`. `bankbote/tests/test_app_files.py` vergleicht beide in jedem Lauf von `app.yml`, `release.yml` den Tag mit beiden.

1. `version` in `connector/build.gradle.kts` und `__version__` in `bankbote/__init__.py` auf `X.Y.Z` setzen und in `CHANGELOG.md` den Abschnitt `## [X.Y.Z] - JJJJ-MM-TT` anlegen, per Pull Request.
2. Nach dem Merge den Tag `vX.Y.Z` auf den Merge-Commit setzen. `release.yml` baut, prüft und veröffentlicht das Image und hängt an das GitHub-Release das Jar `bankbote-connector-X.Y.Z.jar`, die nativen Programme `bankbote-connector-X.Y.Z-linux-amd64` und `bankbote-connector-X.Y.Z-linux-arm64`, `SHA256SUMS` über diese drei und die SBOMs der beiden Images und des Jars; die drei Dateien sind wie das Image attestiert, siehe [Ohne Container betreiben](ohne-container.md#herunterladen-und-prüfen). Die App installiert eine Site mit `bench get-app … --branch vX.Y.Z`.
3. Danach `version` auf die nächste `-SNAPSHOT` und `__version__` auf die passende `.dev0` setzen.
