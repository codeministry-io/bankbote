# Changelog

Alle nennenswerten Änderungen an Bankbote stehen in dieser Datei. Das Format folgt [Keep a Changelog](https://keepachangelog.com/de/1.1.0/), die Versionen [Semantic Versioning](https://semver.org/lang/de/). Ein Release bekommt einen Abschnitt `## [X.Y.Z] - JJJJ-MM-TT`; der Workflow Release übernimmt ihn in die Release-Notes.

## [Unreleased]

### Geändert

- **PayPal: Zeilen sagen, was sie sind.** Die Beschreibung jeder Zeile von PayPal beginnt mit PayPals englischem Namen des Ereignisses aus einer Tabelle von 159 T-Codes, wörtlich von PayPals Seite T-codes, etwa `Reversal of general account hold`; ein Code, der nicht in der Tabelle steht, bekommt keinen Namen und wird wie bisher geliefert. Darunter steht in fester Reihenfolge, was PayPal zum Datensatz schickt, eine Angabe je Zeile mit englischer Bezeichnung: Betreff, Notiz, bis zu fünf Artikel des Warenkorbs, E-Mail-Adresse der Gegenseite, Rechnungsnummern, eigenes Feld, die Beträge von Steuer, Versand, Rabatt, Versicherung, Trinkgeld und Sonstigem, Zahlungsart, Instrument, Bankreferenz, Anschrift, ein abweichender Empfänger einer Lieferung, Laden, Auktion, der Datensatz, auf den sich die Zeile bezieht (`PayPal reference TXN …`, mit Ereignis und Gegenseite, wenn er in derselben Lesung steht), und zuletzt wie bisher `PayPal <transaction_id>`. Die Gebührenzeile trägt Ereignis, Referenz und `PayPal fee <transaction_id>`. Jeder Wert wird eine Zeile ohne Steuerzeichen und Umbrüche, jede Zeile höchstens 200 Zeichen, die Beschreibung höchstens 30 Zeilen. Anlass: In einer ersten echten Einrichtung ließen sich mehrere Zeilen ohne Anmeldung bei PayPal nicht verstehen. Siehe [PayPal](docs/paypal.md#beschreibung-einer-zeile).
- **PayPal: `reference_number` ist immer PayPals `transaction_id`**, bei Brutto- und Gebührenzeile, auch wenn der Datensatz eine `invoice_id` trägt; die steht als `Invoice: …` in der Beschreibung. Der automatische Bankabgleich von ERPNext findet damit nur noch Belege, die PayPals ID als Referenz tragen, siehe [Referenz und Bankabgleich](docs/paypal.md#referenz-und-bankabgleich-in-erpnext).
- **PayPal: Die Umsatzsuche fragt `fields=all`** statt `transaction_info,payer_info`. Damit gehen mehr persönliche Daten der Gegenseite in das ERPNext des Kontos, nie in Log oder Health-Ausgabe, siehe [Persönliche Daten in ERPNext](docs/paypal.md#persönliche-daten-in-erpnext).
- Die Kennung `transaction_id` hängt an keinem dieser Texte: Zeilen, die 0.5.1 geliefert hat, werden erkannt und nicht noch einmal geliefert. Sie behalten ihren kürzeren Text und ihre bisherige Referenz, denn Bankbote ändert keine vorhandene Zeile.

## [0.5.1] - 2026-11-29

### Geändert

- **PayPal: Der Scope der Salden ist optional.** Eine REST-App braucht nur noch `https://uri.paypal.com/services/reporting/search/read`. Mit `https://uri.paypal.com/services/reporting/balances/read` bleibt alles, wie es war. Ohne ihn prüft Bankbote die Händler-ID an `account_number` jeder Antwort der Umsatzsuche, über den ganzen Zeitraum und bevor ein Umsatz geliefert wird; fehlt der Wert in einer Antwort, ist er ein anderer oder nennen die Antworten verschiedene, liefert der Händler nichts, und die Meldung zeigt vom fremden Wert nur Maske und Länge. Der Saldo bleibt dann `not checked`, auch mit `enforce` ohne Folgen für den Lauf, mit einem Hinweis bei der Quelle; die Konten des Händlers sind nur die Währungen unter `bankbote.accounts`, und Umsätze in anderen Währungen nennt ein Hinweis. Für den optionalen Scope fragt Bankbote PayPal nicht zusätzlich nach einem Token; eine App, die ihn später bekommt, wird mit dem nächsten Token erkannt. Anlass: In einer ersten echten Einrichtung trug der Token einer Live-App mit „Transaction search“ den Scope der Salden nicht. Dass `account_number` die Händler-ID ist, ist nicht gegen ein echtes Konto geprüft. Siehe [PayPal](docs/paypal.md#die-händler-id-ohne-salden).

### Behoben

- **PayPal: Ein Token ohne nötigen Scope wird nicht mehr bis zu seinem Ablauf behalten.** Fehlte dem Token einer REST-App der Scope, den ein Aufruf braucht, nutzte Bankbote ihn bis kurz vor Ablauf von `expires_in` weiter; nach einer Korrektur der App bei PayPal scheiterte jeder Lauf weiter, bis der Token ablief oder der Dienst neu startete. Jetzt verwirft Bankbote einen solchen Token sofort, und der nächste Aufruf, also auch die einmalige Wiederholung des Laufs, holt einen neuen. Mehr als eine Anfrage nach einem Token je Lauf entsteht dadurch nicht; ein Token mit dem Scope der Umsatzsuche wird weiter bis fünf Minuten vor Ablauf genutzt. Ob PayPal bis zum Ablauf denselben Token erneut ausgibt, sagen PayPals Unterlagen nicht; das kann Bankbote nicht verkürzen. Siehe [PayPal](docs/paypal.md#scopes-und-die-app-bei-paypal).
- **PayPal: Die Meldung über einen fehlenden Scope nennt beide Scopes.** Sie nennt jeden der beiden Scopes, die Bankbote braucht und die dem Token fehlen, und sagt, welchen der beiden er hat, etwa `the PayPal app of merchant AB…MN lacks the scope https://uri.paypal.com/services/reporting/search/read, which reading the transactions needs (it has https://uri.paypal.com/services/reporting/balances/read)`. Andere Scopes des Tokens nennt sie nie.

## [0.5.0] - 2026-11-29

### Hinzugefügt

- **PayPal-Geschäftskonten als Quelle.** `bankbote.paypal.merchants` nennt je Geschäftskonto Händler-ID und Dateien mit Client-ID und Secret seiner REST-App; `bankbote.accounts[n]` mit `paypal`, `currency` und `target` ordnet jede Währung einem Ziel zu, als Umgebungsvariablen `BANKBOTE_ACCOUNTS_<n>_PAYPAL`, `_CURRENCY` und `_TARGET`. In ERPNext gehört dazu je Währung ein Bankkonto des Unternehmens ohne IBAN mit `PAYPAL:<HÄNDLER-ID>:<WÄHRUNG>` in `bank_account_no` und eigenem Sachkonto in dieser Währung. Jeder Lauf prüft, dass die Salden zur Händler-ID gehören, und liest die Umsätze einmal je Händler; jeder gebuchte Datensatz wird eine Bruttozeile und, mit Gebühr, eine Gebührenzeile, vorgemerkte werden nie geliefert, abgelehnte gezählt. Ein Abgleich des Saldos (`bankbote.paypal.balance-check`: `enforce`, `report`, `off`) meldet je Konto `matches`, `differs` oder `not checked`. `bankbote.hibiscus` darf fehlen, wenn ein Händler konfiguriert ist. Log und Health zeigen von PayPal nur Zähler und maskierte Schlüssel. **Nie gegen ein echtes PayPal-Konto gelaufen**; geprüft gegen einen nachgebauten Server und damit gegen ein laufendes ERPNext 16. Siehe [PayPal](docs/paypal.md).
- Log und Health-Ausgabe zeigen je Konto, was eine Quelle darüber sagt (`denied`, `outsideWindow`, `balance`), und je Quelle Hinweise zum gelesenen Zeitraum (`notes`).
- **Mehrere Quellen im Kern.** Ein Lauf liest eine Liste von Quellen, jede unter einem Namen; der Hibiscus Server heißt `hibiscus`, ein PayPal-Geschäftskonto `paypal-<maskierte Händler-ID>`. Eine Quelle, die sich nicht lesen lässt, lässt nur die Konten scheitern, die sie halten kann; die Konten der anderen gehen im selben Lauf durch. Der Lauf wird einmal wiederholt, wenn irgendeine Quelle ausfiel, und ein Nachholen bleibt offen, bis ein Lauf alle Quellen gelesen hat. Ein Konto, das zwei Quellen anbieten, wird von keiner geliefert. Siehe [Architektur](docs/architektur.md#quellen) und [Betrieb](docs/betrieb.md#eine-quelle-fällt-aus).
- **Konten ohne IBAN.** Ein Konto kann statt an seiner IBAN an einer Kontonummer zu erkennen sein; in ERPNext findet Bankbote dann das eine Bankkonto des Unternehmens, dessen `bank_account_no` sie hält, verglichen in Großbuchstaben und ohne Leerraum. Log und Bericht zeigen sie maskiert, etwa `WALLET:AB…MN:EUR`. Die Liste der Bankkonten fragt dafür zusätzlich `bank_account_no` ab; das Recht Read auf Bank Account genügt, belegt gegen ein laufendes ERPNext 16.
- **Kennung der Art `p`** für Umsätze, die eine Quelle selbst kennzeichnet: aus Kontoschlüssel, Tag und ID der Quelle, Betrag und Teil, immer mit der laufenden Nummer 1; zwei verschiedene Umsätze mit demselben Schlüssel werden nicht geliefert, genau gleiche einmal. Die Arten `r` und `c` und jede bisherige Kennung bleiben unverändert. Siehe [Architektur](docs/architektur.md#art-p-der-umsatz-kennzeichnet-sich-selbst).
- Health-Endpunkt: `lastRun.sources` mit jeder Quelle, der Zahl ihrer Konten und ihrem Fehler; bei einem Konto ohne Zuordnung `source`. Mit mehreren Quellen nennt auch das Log jede Quelle. Für Konten mit IBAN bleiben Log und Health-Ausgabe sonst, wie sie waren.

## [0.4.1] - 2026-11-29

### Hinzugefügt

- **Bankbote Connector ohne Container.** Das GitHub-Release trägt neben Image und SBOMs das ausführbare Jar `bankbote-connector-X.Y.Z.jar` für jedes System mit Java 25 und das native Programm für Linux, `bankbote-connector-X.Y.Z-linux-amd64` und `bankbote-connector-X.Y.Z-linux-arm64`, mit `SHA256SUMS`, je einer Provenienz-Attestierung (`gh attestation verify <datei> -R encircle360-oss/bankbote`) und einer SBOM des Jars (`bankbote-connector-vX.Y.Z-jar.spdx.json`). Das native Programm ist genau `/bankbote` aus dem Image derselben Version; die CI prüft das am SHA-256, auch gegen das veröffentlichte Image. Beide Dateien laufen in der CI vor jeder Veröffentlichung als gehärteter systemd-Dienst durch den Rauchtest des Images, das native Programm auf `amd64` und `arm64`, das Jar mit Java 25 unter Linux `amd64`; eine Prüfung hält die genannte Mindestversion von glibc wahr. Konfiguration, Umgebungsvariablen, Ports und Endpunkte sind dieselben wie im Image; Spring Boot liest `config/application.yaml` des Arbeitsverzeichnisses. Anleitung mit Unit für systemd: [Ohne Container betreiben](docs/ohne-container.md). Image, Dienst und App ändern sich nicht.

## [0.4.0] - 2026-11-29

### Hinzugefügt

- **Die Frappe-App `bankbote` für ERPNext 16**, im selben Repository und mit derselben Version wie der Connector: der DocType Bank Statement (Kontoauszug) für elektronische Kontoauszüge als private PDF-Datei an einem Bankkonto des Unternehmens, eindeutig je Bankkonto und SHA-256 des Inhalts; die Rolle `Bankbote`, der die App bei Installation und Migrate die Rechte auf Bank Transaction und Bank Account gibt, ohne die Rechte anderer Rollen zu ändern; die API `bankbote.api.ping` und `bankbote.api.deliver_statement`; die Kontoauszüge in den Verbindungen eines Bankkontos; ein Arbeitsbereich „Bankbote“ mit Seitenleiste und Eintrag in der Leiste von ERPNext. Siehe [App](docs/app.md).
- **Kontoauszüge als Dokumente der App Bankbote.** `bankbote.targets[n].statement-mode` (Umgebungsvariable `BANKBOTE_TARGETS_<n>_STATEMENT_MODE`) wählt je Ziel `attachment`, die Vorgabe und das bisherige Verhalten, oder `document`: Jeder Auszug wird ein Dokument „Bank Statement“ der App Bankbote mit privater Datei, Bankkonto, Pfad an der Quelle und, wenn der Pfad der Vorgabe von Hibiscus folgt, Jahr und Nummer. Erkannt wird ein vorhandener Auszug an seinem SHA-256 je Bankkonto. Der Dienstbenutzer braucht dafür nur die Rolle „Bankbote“ der App und kein geteiltes Bankkonto. Fehlt die App oder spricht sie eine andere Version ihrer Schnittstelle, bekommt das Ziel keine Auszüge und die Zusammenfassung nennt den Grund; einen Rückfall auf Anhänge gibt es nicht. Log und Health-Endpunkt zeigen je Ziel den Modus. Beim Umstellen bleiben angehängte Auszüge, wo sie sind, und jeder Auszug kommt zusätzlich als Dokument an, siehe [Betrieb](docs/betrieb.md#kontoauszüge-von-anhängen-auf-dokumente-umstellen). Belegt gegen ein laufendes ERPNext 16.61 mit der App aus diesem Repository.

### Geändert

- **Das Image heißt jetzt `ghcr.io/encircle360-oss/bankbote-connector`** statt `ghcr.io/encircle360-oss/bankbote`; der Dienst heißt Bankbote Connector. Für das Update genügt der neue Name des Images. Konfiguration (`bankbote.*`), Umgebungsvariablen (`BANKBOTE_*`), Ports, Endpunkte, Health-Ausgabe, Log und das Programm `/bankbote` im Image bleiben gleich, siehe [Betrieb](docs/betrieb.md#von-03x-auf-040-neuer-name-des-images). Unter `ghcr.io/encircle360-oss/bankbote` erscheinen keine neuen Versionen, und die Versionen bis einschließlich 0.3.0 werden dort nicht dauerhaft vorgehalten. Die SBOMs am GitHub-Release heißen entsprechend `bankbote-connector-vX.Y.Z-<arch>.spdx.json`.
- Der Dienst liegt im Repository jetzt im Verzeichnis `connector/`: Gradle-Wrapper, Build, Quelltext, Tests und `Containerfile`. Gradle-Befehle wie `./gradlew check` laufen dort; Dokumentation, CI und pre-commit bleiben im Wurzelverzeichnis, siehe [Entwicklung](docs/entwicklung.md#aufbau-des-repositories).

## [0.3.0] - 2026-11-28

### Hinzugefügt

- **Elektronische Kontoauszüge**, als Vorgabe aus. Mit `bankbote.statements.directory` liest Bankbote die PDF-Dateien, die Hibiscus unter `<IBAN>/<Jahr>/` ablegt, und hängt jede nach den Umsätzen eines Laufs als private Datei an das Bankkonto (Bank Account) ihres Kontos im ERPNext des Kontos, im Ordner `bankbote.statements.folder` (vorgegeben `Home/Kontoauszüge`, wird angelegt, wenn er fehlt). Erkannt wird ein vorhandener Auszug an seinem Inhalt (`content_hash`, MD5), ohne eigenen Zustand. Symbolischen Links folgt Bankbote nie, Dateien der letzten Minute warten auf den nächsten Lauf, `bankbote.statements.max-size` (vorgegeben 20 MB) und `bankbote.statements.extensions` (vorgegeben `pdf`) begrenzen, was geliefert wird. Ordner ohne zugeordnetes Konto gehen nirgendwohin und stehen in der Zusammenfassung. Log und Health-Endpunkt zählen je Konto gefundene, gelieferte, vorhandene, übersprungene und fehlgeschlagene Auszüge; ohne den Schlüssel bleiben sie, wie sie waren. Ein fehlgeschlagener Auszug macht den Lauf nicht erfolgreich, hält aber kein Nachholen offen. Das Anhängen braucht Write auf das Bankkonto; am kleinsten ist, die Bankkonten mit dem Dienstbenutzer zum Schreiben zu teilen, siehe [Betrieb](docs/betrieb.md#rechte-für-kontoauszüge). Belegt gegen ein laufendes ERPNext 16.61.

### Behoben

- Dokumentation: [Betrieb](docs/betrieb.md#der-hibiscus-server) und README sagten, die Benachrichtigungs-URL werde in den Einstellungen des Hibiscus Servers gesetzt. Das Image hibiscus-server-image schreibt sie bei jedem Start aus `HIBISCUS_NOTIFY_URL` neu; die Seiten nennen jetzt diesen Weg. Das Häkchen des Kontos heißt „Saldo abrufen“, nicht „Saldo synchronisieren“.

### Entfernt

- Die Warnung beim Start für ein noch gesetztes `bankbote.source-key`. Den Schlüssel gibt es seit 0.2.0 nicht mehr; Bankbote kennt ihn jetzt gar nicht mehr und erwähnt ihn nicht.

## [0.2.1] - 2026-11-28

### Behoben

- **`bankbote.backfill-from` wirkte neben einem startenden Hibiscus Server nicht.** Seit 0.1.0 (also auch in 0.1.1 und 0.2.0) ging nur der erste Lauf nach dem Start bis `backfill-from` zurück, ob er etwas liefern konnte oder nicht. Läuft Bankbote neben dem Hibiscus Server im selben Pod, wie [Betrieb](docs/betrieb.md#kubernetes-neben-dem-hibiscus-server) es beschreibt, scheitert dieser erste Lauf meist, weil der Server noch startet (`Hibiscus Server cannot be reached` oder HTTP 500 der JSON-Beans); schon der wiederholte Lauf schaute nur noch `lookback-days` zurück. Das Nachholen fand so ohne Hinweis nicht statt. Ebenso bekam ein Ziel, das beim ersten Lauf nicht erreichbar war, die älteren Umsätze nie.
- Jetzt beginnt jeder Lauf bei `backfill-from`, bis einer davon ganz durchgegangen ist: Quelle gelesen, jedes Ziel und jedes Konto ohne Fehler. Ein unerwarteter Fehler im Lauf zählt als nicht durchgegangen. Danach gilt `lookback-days`, und das Log meldet einmal `the backfill from <Tag> is complete; runs go back <n> days from now on`. Solange das Nachholen aussteht, zeigt der Health-Endpunkt `backfillFrom`. Ein bleibender Fehler lässt jeden Lauf den ganzen Zeitraum erneut lesen; das schadet nicht, weil vorhandene Umsätze übersprungen werden. Nach dem Nachholen `backfill-from` aus der Konfiguration entfernen, siehe [Nachholen](docs/betrieb.md#nachholen).

## [0.2.0] - 2026-11-28

### Geändert

- **Neue `transaction_id`, nicht kompatibel mit 0.1.x.** Die Kennung war `<source-key>:<ID im Hibiscus Server>`, ein Zähler der Datenbank des Servers: Eine neu aufgebaute Datenbank oder ein gelöschtes und neu abgerufenes Konto gab denselben Umsätzen neue IDs und damit Dubletten in ERPNext, und weil eine neue Datenbank wieder ab 1 zählt, konnte ein neuer Umsatz die Kennung eines älteren tragen und wurde als vorhanden übersprungen. Jetzt folgt sie aus dem Umsatz: `b1-r-<Hash>-<n>` aus Konto, Buchungstag, Betrag und der Transaktions-ID der Bank (`txid`), wenn die Bank eine liefert, sonst `b1-c-<Hash>-<n>` aus Konto, Buchungstag, Valuta, Betrag, Gegenkonto und Verwendungszweck; `<n>` nummeriert gleiche Umsätze eines Tages. Die genaue Form mit Beispielen steht unter [Architektur](docs/architektur.md#die-kennung-transaction_id).
- **Update von 0.1.x:** 0.2.0 erkennt die Kennungen von 0.1.x nicht wieder. Der erste Lauf nach dem Update liefert die Umsätze im Fenster ein zweites Mal. Wer das nicht will, löscht vor dem Update in ERPNext die Bankumsätze von Bankbote aus dem Fenster oder löscht danach die Dubletten, siehe [Betrieb](docs/betrieb.md#von-01x-auf-020).
- `bankbote.source-key` hat keine Wirkung mehr. Eine Konfiguration, die ihn setzt, startet weiter, mit einer Warnung im Log; der Schlüssel kann entfernt werden.
- Bankbote fragt den Hibiscus Server nach drei Tagen mehr als dem Fenster statt einem: Der Server schneidet nach `n` mal 24 Stunden in seiner eigenen Zeitzone, und nur so ist der erste Tag des Fensters vollständig, was die laufenden Nummern brauchen. Belege unter [Hibiscus Server](docs/hibiscus.md#welche-schnittstelle-bankbote-liest).
- `bankbote.lookback-days` reicht bis 9996 statt 9999, weil der Hibiscus Server höchstens 9999 Tage gibt und Bankbote drei Tage mehr abfragt als das Fenster. Größere Werte lehnt Bankbote jetzt beim Start ab statt erst im Lauf.

### Hinzugefügt

- Valuta (`valuta`) und Transaktions-ID der Bank (`txid`) werden gelesen.
- Die Zusammenfassung je Konto zählt, wie viele gebuchte Umsätze eine Transaktions-ID der Bank tragen (`with bank id` im Log, `withBankId` im Health-Endpunkt). Vergibt eine Bank eine ID für Umsätze verschiedenen Inhalts, liefert Bankbote sie mit laufenden Nummern und nennt ihre Anzahl einmal je Lauf und Konto im Log.

## [0.1.1] - 2026-11-28

### Behoben

- **Die Konfigurationsdatei wurde nicht gelesen.** Das Image von 0.1.0 lief im Arbeitsverzeichnis `/home/nonroot`; ein eingehängtes `/config/application.yaml` übersah Spring deshalb, und die Prüfung der Konfiguration meldete `bankbote.hibiscus is missing`, obwohl die Dokumentation das Laden ohne Argument zusagte. Das Image läuft jetzt im Arbeitsverzeichnis `/` und liest die Datei ohne `--spring.config.additional-location`. Die Datei bleibt optional; Umgebungsvariablen und Argumente überschreiben sie wie zuvor.
- **Ein eigener Port für Proben ließ sich nicht einrichten.** [Betrieb](docs/betrieb.md) empfahl `management.server.port` und `management.server.address` für `httpGet`-Proben. Das native Image legt beim Bauen fest, ob der Actuator einen eigenen Server hat, und 0.1.0 ist ohne gebaut: `management.server.port` allein wurde stillschweigend übergangen, zusammen mit `management.server.address` brach der Start mit `Management-specific server address cannot be configured as the management server is not listening on a separate port` ab. Neu ist der Probe-Port `bankbote.probes.port`, als Vorgabe aus, der nur `GET` und `HEAD` von `/actuator/health/liveness` und `/actuator/health/readiness` beantwortet und alles andere, auch `/notify`, `/run` und den Health-Endpunkt mit dem letzten Lauf, mit 404. `management.server.port` und `management.server.address` verhindern jetzt den Start mit einer Meldung, die den Grund nennt.
- **Mit schreibgeschütztem Root-Dateisystem startete das Image nicht**, und die Dokumentation sagte nicht, warum: Der eingebettete Tomcat legt sein Arbeitsverzeichnis unter `/tmp` an. [Betrieb](docs/betrieb.md#das-image) nennt jetzt das beschreibbare `/tmp` (tmpfs, in Kubernetes ein `emptyDir`); der Rauchtest der CI startet das Image auf beiden Plattformen mit `--read-only`, `--tmpfs /tmp`, `--cap-drop ALL` und `--security-opt no-new-privileges`.
- Dokumentation: README und [Betrieb](docs/betrieb.md) sagten, ein veröffentlichtes Image gebe es erst mit dem ersten Release. Neu ist ein Beispiel für Kubernetes mit Bankbote als Container neben dem Hibiscus Server, mit Konfigurationsdatei, Geheimnissen als Dateien, der Liste der Konten aus Umgebungsvariablen, `/tmp` und Proben, und der Hinweis, dass Spring eine Liste wie `bankbote.accounts` ganz aus einer Quelle bindet, sodass IBAN und Ziel eines Kontos aus derselben Quelle kommen müssen.

## [0.1.0] - 2026-11-28

### Hinzugefügt

- Start-Banner: Bankbote meldet sich beim Start mit seinem Namen, der Adresse des Projekts und der encircle360 GmbH als Herausgeberin; der Smoke-Test prüft, dass der Banner auch im nativen Image steckt.
- Integrationstests gegen ein laufendes ERPNext 16.61 aus dem Image von erpnext_germanized mit MariaDB und Redis (`./gradlew erpnextTest`), mit zwei erfundenen Unternehmen und dem Dienstbenutzer mit genau der dokumentierten Rolle, und ein Test der ganzen Kette vom laufenden Hibiscus Server über Bankbote in das laufende ERPNext. Bestätigt sind `transaction_id` beim Anlegen, Einreichen in einer Anfrage, das Unternehmen aus dem Bankkonto, Filter, Seiten, Beträge von 0, Feldlängen, Umlaute und dass die Rolle für alles genügt außer für Entwürfe. Ergebnisse unter [Betrieb](docs/betrieb.md#der-dienstbenutzer-in-erpnext).
- Integrationstests gegen einen laufenden Hibiscus Server 2.12.4 mit MariaDB 11.8 in Containern (`./gradlew hibiscusTest`), mit erfundenen Konten und Umsätzen in der Datenbank des Servers. Sie bestätigen Anmeldung, Kontenliste, Datum, Beträge auch in Exponentenschreibweise, das Kennzeichen „vorgemerkt“, Umlaute und Eurozeichen, Inhaltstyp, Fenster, Reihenfolge und das Fehlen einer Grenze; der ganze Dienst läuft gegen den Server und zwei nachgebaute ERPNext. Die Suite läuft in jedem Pull Request. Ergebnisse unter [Hibiscus Server](docs/hibiscus.md#gegen-einen-laufenden-server-geprüft).

- Erste Version von Bankbote: ein Dienst, der gebuchte Umsätze von einem Hibiscus Server liest und je Konto als eingereichte Bankumsätze (`Bank Transaction`) an das ERPNext 16 des Unternehmens liefert, dem das Konto gehört.
- Hibiscus Server als Quelle über die JSON-Beans `hibiscus/konto/list` und `hibiscus/konto/<id>/umsaetze/days/<n>`, mit gepinntem Zertifikat und Master-Passwort aus einer Datei. Vorgemerkte Umsätze (`FLAG_NOTBOOKED`) werden erkannt und nie geliefert. Belege im Quelltext unter [Hibiscus Server](docs/hibiscus.md).
- Mandantenfähig: beliebig viele Ziele mit eigener Adresse, eigenem API-Schlüssel und Geheimnis; jedes Konto per IBAN genau einem Ziel zugeordnet; ein Konto ohne Zuordnung geht nirgendwohin. Jedes Ziel läuft für sich; der Schlüssel eines Ziels geht nie an eine andere Adresse.
- Idempotente Lieferung über die `transaction_id` `<source-key>:<id>`, mit Einreichen liegengebliebener Entwürfe und Prüfung, dass ERPNext die Kennung übernimmt.
- Läufe nach einer Benachrichtigung des Hibiscus Servers (`POST /notify`), auf Anfrage (`POST /run`), nach dem Start und nach Zeitplan, nie zwei gleichzeitig; Nachholen ab einem Tag mit `bankbote.backfill-from`.
- Zusammenfassung jedes Laufs je Ziel und Konto im Log und im Health-Endpunkt, mit maskierten IBANs und ohne Geheimnisse oder persönliche Daten.
- Prüfung der ganzen Konfiguration beim Start, mit allen Fehlern auf einmal.
- Natives Image mit GraalVM im Container für `linux/amd64` und `linux/arm64`; vorbereiteter Release-Workflow mit SBOM und Provenienz.

### Geändert

- Das Java-Paket heißt jetzt `com.encircle360.oss.bankbote` statt `com.encircle360.bankbote`, die Gradle-Gruppe `com.encircle360.oss`: Die Open-Source-Projekte der encircle360 GmbH bekommen einen eigenen Namensraum. Image, Präfix `bankbote.` der Konfiguration und Umgebungsvariablen bleiben, wie sie sind.

- Bankbote reicht keine Entwürfe mehr ein. Hält ERPNext eine `transaction_id` von Bankbote als Entwurf, zählt der Umsatz als fehlgeschlagen mit der Meldung, den Entwurf in ERPNext einzureichen oder zu löschen, und wird nicht doppelt angelegt. Ein echtes ERPNext 16 zeigte, dass das Einreichen eines Entwurfs das Recht Write auf Bank Transaction braucht, das die Rolle des Dienstbenutzers nicht hat und nicht bekommen soll.
- Die Art eines Umsatzes (`transaction_type`) wird auf 50 Zeichen gekürzt statt auf 140: So lang ist das Feld in ERPNext 16, ein längerer Wert ließ das Anlegen mit `CharacterLengthExceededError` scheitern. `reference_number` ist ein Feld vom Typ Small Text und wird nicht mehr gekürzt.

- Ein Lauf, der die Quelle nicht lesen konnte, wird einmal nach `bankbote.notify-delay` wiederholt. Hibiscus Server lehnt direkt nach dem Start erst Verbindungen ab, schließt dann den TLS-Handshake und antwortet seine JSON-Beans für einen Moment mit HTTP 500; alle drei gelten als Quelle, die noch nicht lesbar ist; ein gemeinsam gestartetes Bankbote müsste sonst bis zum nächsten Zeitplan warten.
- Bankbote startet nicht mehr mit leerem `bankbote.hibiscus.username`: Hibiscus Server lehnt einen leeren Benutzernamen mit 401 ab, wie ein falsches Passwort.

### Behoben

- Dokumentation: [Betrieb](docs/betrieb.md#das-zertifikat-des-hibiscus-servers) sagte, Web-Admin zeige den Fingerabdruck des Zertifikats. Das tut es nicht; das Zertifikat kommt jetzt aus dem Schlüsselspeicher des Servers, Eintrag `jameica`, mit dem Master-Passwort.

### Bekannte Grenzen

- Noch nie gegen eine echte Bank oder ein produktives ERPNext gelaufen; was davon abhängt, steht im [README](README.md#was-getestet-ist-und-was-nicht).
