# Konfiguration

Bankbote liest seine Konfiguration wie jede Spring-Boot-Anwendung, aus drei Quellen, von der niedrigsten zur höchsten:

1. aus `/config/application.yaml` im Container. Das Image läuft im Arbeitsverzeichnis `/`, und Spring lädt `./config/application.yaml` des Arbeitsverzeichnisses von selbst, ohne Argument. Die Datei ist optional; fehlt sie, startet Bankbote bis zur Prüfung der Konfiguration und nennt, was fehlt;
2. aus Umgebungsvariablen wie `BANKBOTE_LOOKBACK_DAYS=30`;
3. aus `--bankbote.…=…` beim Start.

Eine höhere Quelle überschreibt einen einzelnen Schlüssel einer niedrigeren. **Listen** wie `bankbote.targets` und `bankbote.accounts` überschreibt sie dagegen ganz: Spring bindet eine Liste vollständig aus der höchsten Quelle, die einen ihrer Einträge nennt, und mischt nicht. IBAN oder Kontonummer und Ziel eines Kontos müssen deshalb aus derselben Quelle kommen; am einfachsten steht jede Liste ganz in der Datei oder ganz in Umgebungsvariablen:

```bash
BANKBOTE_ACCOUNTS_0_IBAN=DE17123456780000000001
BANKBOTE_ACCOUNTS_0_TARGET=unternehmen-a
BANKBOTE_ACCOUNTS_1_IBAN=DE60123456780000000003
BANKBOTE_ACCOUNTS_1_TARGET=unternehmen-b
```

Geheimnisse gehören nie in die Konfiguration, in Umgebungsvariablen oder auf die Kommandozeile, sondern in Dateien, deren Pfade die Konfiguration nennt.

## Prüfung beim Start

`ConfigurationCheck` prüft die ganze Konfiguration, bevor Bankbote startet, liest jede Datei mit einem Geheimnis und jedes Zertifikat und nennt jeden Fehler auf einmal:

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

Correct the configuration under bankbote.*; every key is described in docs/konfiguration.md.
```

Die Meldungen nennen Schlüssel, Pfade und maskierte IBANs und Kontonummern, nie den Inhalt einer Datei. Fehler am Probe-Port und ein gesetzter `management.server.*` werden schon geprüft, bevor der Server angelegt wird, und erscheinen deshalb für sich, vor den übrigen.

## Allgemein

| Schlüssel | Vorgabe | Bedeutung und Prüfung |
|---|---|---|
| `bankbote.lookback-days` | `14` | wie viele Tage ein Lauf zurückschaut, 1 bis 9996. Ein Fenster, das länger ist als die längste Pause des Hibiscus Servers, verpasst nichts |
| `bankbote.backfill-from` | – | erster Buchungstag jedes Laufs nach dem Start, bis einer davon ganz durchgegangen ist (jede Quelle gelesen, jedes Ziel und jedes Konto ohne Fehler bei den Umsätzen; Kontoauszüge zählen nicht), `JJJJ-MM-TT`, nicht in der Zukunft. Danach gilt wieder `lookback-days`. Nach dem Nachholen wieder entfernen, sonst wiederholt jeder Neustart es. Siehe [Nachholen](betrieb.md#nachholen) |
| `bankbote.time-zone` | `Europe/Berlin` | Zeitzone, die bestimmt, welcher Tag heute ist, für Fenster und Zeitplan |
| `bankbote.schedule` | `0 0 * * * *` | Zeitplan als Cron-Ausdruck von Spring (Sekunde, Minute, Stunde, Tag, Monat, Wochentag), `-` für keinen |
| `bankbote.notify-delay` | `60s` | Wartezeit nach einer Benachrichtigung des Hibiscus Servers und vor der einmaligen Wiederholung eines Laufs, der eine Quelle nicht lesen konnte; nicht negativ |

## Hibiscus Server

Ohne `bankbote.hibiscus` startet Bankbote nur, wenn [PayPal](#paypal) konfiguriert ist; dann gibt es keine Konten mit `iban` oder `account-number` und keine Kontoauszüge.

| Schlüssel | Vorgabe | Bedeutung und Prüfung |
|---|---|---|
| `bankbote.hibiscus.url` | – | Basisadresse, etwa `https://127.0.0.1:8080`. Nur `https`, ohne Benutzer, Abfrage oder Fragment. Ein Pfad bleibt erhalten |
| `bankbote.hibiscus.certificate` | – | PEM-Datei mit genau einem Zertifikat, dem des Servers. Bankbote vertraut nur ihm und prüft den Namen darin nicht |
| `bankbote.hibiscus.username` | `admin` | Benutzername; der Hibiscus Server nimmt jeden außer einem leeren und prüft nur das Passwort. Nicht leer |
| `bankbote.hibiscus.password-file` | – | Datei mit dem Master-Passwort in einer Zeile; ein Zeilenende am Schluss wird ignoriert |
| `bankbote.hibiscus.connect-timeout` | `10s` | Zeitlimit für den Verbindungsaufbau, positiv |
| `bankbote.hibiscus.request-timeout` | `120s` | Zeitlimit für eine Antwort, positiv |

## PayPal

Je Geschäftskonto bei PayPal ein Händler (`merchants[n]`); jeder ist eine Quelle für sich. Was PayPal liefert und wie es in ERPNext ankommt: [PayPal](paypal.md). **Die Quelle ist nie gegen ein echtes PayPal-Konto gelaufen.**

| Schlüssel | Vorgabe | Bedeutung und Prüfung |
|---|---|---|
| `bankbote.paypal.url` | `https://api-m.paypal.com` | Adresse von PayPal; `https://api-m.sandbox.paypal.com` für die Sandbox. Nur `https`, ohne Benutzer, Pfad, Abfrage oder Fragment. Eine andere Adresse als diese beiden nur mit `certificate-authorities` |
| `bankbote.paypal.certificate-authorities` | – | PEM-Datei mit Zertifizierungsstellen statt denen des Systems, etwa für einen Proxy mit eigener Stelle. Für PayPal selbst nicht nötig |
| `bankbote.paypal.merchants[n].merchant-id` | – | Händler-ID (Payer-ID) des Geschäftskontos, 13 Zeichen aus `A`–`Z` ohne `I` und `O` und `2`–`9`, wie PayPal sie in den Kontoeinstellungen zeigt; eindeutig. Jeder Lauf prüft, dass die Salden zu ihr gehören |
| `bankbote.paypal.merchants[n].client-id-file` | – | Datei mit der Client-ID der REST-App des Kontos, eine Zeile |
| `bankbote.paypal.merchants[n].client-secret-file` | – | Datei mit dem Secret dieser App, eine Zeile |
| `bankbote.paypal.connect-timeout` | `10s` | Zeitlimit für den Verbindungsaufbau, positiv |
| `bankbote.paypal.request-timeout` | `60s` | Zeitlimit für eine Antwort, positiv |
| `bankbote.paypal.rate-limit-wait` | `60s` | wie lange ein Aufruf bei HTTP 429 insgesamt auf PayPal wartet, nicht negativ; danach endet der Abruf des Händlers für diesen Lauf |
| `bankbote.paypal.balance-check` | `enforce` | Abgleich des Saldos, siehe [PayPal](paypal.md#abgleich-des-saldos): `enforce` (ein Unterschied macht den Lauf nicht erfolgreich), `report` (nur im Bericht) oder `off` |

Ein Händler ohne Konto unter `bankbote.accounts` verhindert den Start (`bankbote.paypal.merchants[0] (AB…MN) has no account in bankbote.accounts`). Die Händler sind eine Liste wie die Ziele und kommen ganz aus einer Quelle der Konfiguration, als Umgebungsvariablen etwa:

```bash
BANKBOTE_PAYPAL_MERCHANTS_0_MERCHANT_ID=AB2CDEFGH3JMN
BANKBOTE_PAYPAL_MERCHANTS_0_CLIENT_ID_FILE=/run/secrets/paypal-a/client-id
BANKBOTE_PAYPAL_MERCHANTS_0_CLIENT_SECRET_FILE=/run/secrets/paypal-a/client-secret
```

## Ziele

Ein Ziel ist eine ERPNext-Installation eines Unternehmens, ein Mandant.

| Schlüssel | Vorgabe | Bedeutung und Prüfung |
|---|---|---|
| `bankbote.targets[n].name` | – | Name, auf den sich die Konten beziehen. 1 bis 63 Kleinbuchstaben, Ziffern oder Bindestriche, eindeutig |
| `bankbote.targets[n].url` | – | Adresse der Site, etwa `https://erp.unternehmen-a.example.com`. `https`, ohne Benutzer, Abfrage oder Fragment. Zwei Ziele dürfen nicht dieselbe Adresse haben: Ein ERPNext mit mehreren Unternehmen ist ein Ziel, dem die Konten aller seiner Unternehmen zugeordnet sind |
| `bankbote.targets[n].api-key-file` | – | Datei mit dem API-Schlüssel des Dienstbenutzers |
| `bankbote.targets[n].api-secret-file` | – | Datei mit dem API-Geheimnis des Dienstbenutzers |
| `bankbote.targets[n].certificate-authorities` | – | PEM-Datei mit Zertifizierungsstellen, denen Bankbote für dieses Ziel statt denen des Systems vertraut, etwa einer eigenen. Der Name im Zertifikat wird geprüft |
| `bankbote.targets[n].allow-plain-http` | `false` | `http` statt `https` zulassen, für eine Site im selben vertrauenswürdigen Netz. Schlüssel und Umsätze gehen dann unverschlüsselt |
| `bankbote.targets[n].connect-timeout` | `10s` | Zeitlimit für den Verbindungsaufbau, positiv |
| `bankbote.targets[n].request-timeout` | `60s` | Zeitlimit für eine Antwort, positiv. Ein langsames Ziel hält nur sich selbst auf |
| `bankbote.targets[n].statement-mode` | `attachment` | wie [Kontoauszüge](#kontoauszüge) zu diesem Ziel kommen: `attachment` als private Datei am Bankkonto, `document` als Dokument „Bank Statement“ der App Bankbote, siehe [Betrieb](betrieb.md#anhang-oder-dokument). Groß- und Kleinschreibung zählen nicht, ebenso wenig wie bei Spring, das nur Buchstaben und Ziffern vergleicht. Ein anderer Wert verhindert den Start (`bankbote.targets[0].statement-mode is neither attachment nor document: …`). Ohne `bankbote.statements.directory` ohne Wirkung und ohne Meldung. Als Umgebungsvariable `BANKBOTE_TARGETS_0_STATEMENT_MODE=document`; die Liste der Ziele kommt dann ganz aus Umgebungsvariablen, siehe oben |

Mindestens ein Ziel ist nötig.

## Konten

Ein Konto ist ein Konto beim Hibiscus Server, mit seiner IBAN oder, wenn es keine hat, mit seiner Kontonummer, oder eine Währung eines PayPal-Geschäftskontos. Es hat genau eines von `iban`, `account-number` und `paypal`.

| Schlüssel | Bedeutung und Prüfung |
|---|---|
| `bankbote.accounts[n].iban` | IBAN des Kontos, mit oder ohne Leerzeichen; muss gültig sein. Braucht `bankbote.hibiscus` |
| `bankbote.accounts[n].account-number` | statt `iban`, für ein Konto, das der Hibiscus Server ohne IBAN hält, etwa ein Kartenkonto: seine Kontonummer, wie der Server sie nennt (`kontonummer`), mit oder ohne Leerzeichen. Höchstens 30 Zeichen aus `A`–`Z` und Ziffern, ohne Doppelpunkt, keine IBAN. Braucht `bankbote.hibiscus`. In ERPNext steht dieselbe Nummer im Feld *Bank Account No* (`bank_account_no`) des Bankkontos, siehe [Betrieb](betrieb.md#ein-konto-ohne-iban) |
| `bankbote.accounts[n].paypal` | statt `iban` und `account-number`: die Händler-ID eines unter `bankbote.paypal.merchants` konfigurierten Geschäftskontos |
| `bankbote.accounts[n].currency` | nur mit `paypal`: die Währung, ISO 4217 in Großbuchstaben mit fester Zahl von Nachkommastellen, etwa `EUR` |
| `bankbote.accounts[n].target` | Name eines konfigurierten Ziels |

Jede IBAN, jede Kontonummer und jedes Paar aus Händler und Währung darf nur einmal vorkommen, auch nicht einmal je Ziel. Eine Kontonummer ist für Bankbote ein Geheimnis wie eine IBAN: Meldungen beim Start, Log und Health-Endpunkt zeigen sie nur maskiert, eine Kartennummer etwa als `99…01`. Mindestens ein Konto ist nötig. Konten des Hibiscus Servers und Währungen eines Händlers, die hier fehlen, liefert Bankbote nirgendwohin; sie stehen als nicht zugeordnet im Bericht. In ERPNext gehört zu einem PayPal-Konto ein Bankkonto des Unternehmens ohne IBAN mit `PAYPAL:<HÄNDLER-ID>:<WÄHRUNG>` im Feld *Bank Account No* (`bank_account_no`), siehe [PayPal](paypal.md#einrichten-in-erpnext).

Als Umgebungsvariablen kommt die ganze Liste aus ihnen, Konten mit IBAN, Konten mit Kontonummer und PayPal-Konten zusammen:

```bash
BANKBOTE_ACCOUNTS_0_IBAN=DE17123456780000000001
BANKBOTE_ACCOUNTS_0_TARGET=unternehmen-a
BANKBOTE_ACCOUNTS_1_PAYPAL=AB2CDEFGH3JMN
BANKBOTE_ACCOUNTS_1_CURRENCY=EUR
BANKBOTE_ACCOUNTS_1_TARGET=unternehmen-a
BANKBOTE_ACCOUNTS_2_ACCOUNT_NUMBER=9999123456780001
BANKBOTE_ACCOUNTS_2_TARGET=unternehmen-a
```

In der Datei:

```yaml
bankbote:
  accounts:
    - account-number: 9999 1234 5678 0001   # Kartenkonto von A, ohne IBAN
      target: unternehmen-a
```

## Kontoauszüge

Ohne `bankbote.statements.directory` liefert Bankbote keine Kontoauszüge, und Log und Health-Ausgabe bleiben, wie sie sind. Was geliefert wird und welche Rechte es in ERPNext braucht: [Betrieb](betrieb.md#elektronische-kontoauszüge).

| Schlüssel | Umgebungsvariable | Vorgabe | Bedeutung und Prüfung |
|---|---|---|---|
| `bankbote.statements.directory` | `BANKBOTE_STATEMENTS_DIRECTORY` | – | das Verzeichnis, unter dem Hibiscus die Kontoauszüge ablegt, je Konto ein Ordner mit der IBAN als Name, etwa der eingehängte Ordner `/data/hibiscus/kontoauszuege` des Servers. Muss ein lesbares Verzeichnis sein. Schaltet die Kontoauszüge ein |
| `bankbote.statements.folder` | `BANKBOTE_STATEMENTS_FOLDER` | `Home/Kontoauszüge` | der Ordner im Dateimanager von ERPNext, in den die Dateien kommen. `Home` oder ein Ordner darunter, ohne leere Ebenen, `.` oder `..`. Fehlt er, legt Bankbote ihn an. Gilt nur für Ziele mit `statement-mode: attachment`; zu einem Ziel mit `document` legt Bankbote keinen Ordner an und fragt nach keinem |
| `bankbote.statements.max-size` | `BANKBOTE_STATEMENTS_MAX_SIZE` | `20MB` | die größte Datei, die Bankbote liefert, etwa `20MB` oder `500KB`; 1 B bis 100 MB. Größere zählen als fehlgeschlagen. Die Grenze von ERPNext selbst liegt ohne eigene Einstellung bei 25 MB |
| `bankbote.statements.extensions` | `BANKBOTE_STATEMENTS_EXTENSIONS` | `pdf` | die Endungen der Dateien, die Bankbote liefert, ohne Punkt, als Liste oder durch Komma getrennt, etwa `pdf,xml`; Buchstaben und Ziffern, ohne Rücksicht auf Groß- und Kleinschreibung. Andere zählen als übersprungen |

```yaml
bankbote:
  statements:
    directory: /statements
    folder: Home/Kontoauszüge
    max-size: 20MB
    extensions: [pdf]
```

Sind nur `folder`, `max-size` oder `extensions` gesetzt, aber nicht `directory`, startet Bankbote nicht (`bankbote.statements.directory is missing`).

## Beispiel mit zwei Zielen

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

Unternehmen A bekommt die Umsätze der ersten beiden Konten, Unternehmen B die des dritten. Hätte der Hibiscus Server ein viertes Konto, ginge es nirgendwohin und stünde in der Zusammenfassung jedes Laufs.

## Server und Health

Die ersten drei Schlüssel sind die von Spring Boot; die Vorgaben stehen in `connector/src/main/resources/application.yaml`.

| Schlüssel | Vorgabe | Bedeutung und Prüfung |
|---|---|---|
| `server.address` | `127.0.0.1` | Bankbote lauscht nur auf Loopback, siehe [Sicherheit](sicherheit.md#die-endpunkte) |
| `server.port` | `8089` | Port für `/notify`, `/run` und `/actuator/health` |
| `management.endpoint.health.show-details` | `always` | der letzte Lauf im Health-Endpunkt; enthält keine Geheimnisse und keine persönlichen Daten. Die Proben `liveness` und `readiness` zeigen davon nichts, nur ihren Status |
| `bankbote.probes.port` | – | schaltet den Probe-Port ein, der nur `GET` und `HEAD` von `/actuator/health/liveness` und `/actuator/health/readiness` beantwortet, siehe [Proben](betrieb.md#proben). 1 bis 65535, nicht gleich `server.port` |
| `bankbote.probes.address` | alle Adressen | IP-Adresse, auf der der Probe-Port lauscht, etwa `0.0.0.0` oder `::`. Nur eine IP-Adresse, kein Name; nur zusammen mit `bankbote.probes.port` |
| `management.server.port`, `management.server.address` | – | **nicht unterstützt**; Bankbote startet damit nicht. Das native Image ist ohne eigenen Management-Server gebaut, siehe [Proben](betrieb.md#proben) |
