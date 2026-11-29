# PayPal

Diese Seite hält fest, was der Bankbote Connector über die Reporting-API von PayPal weiß, mit der Stelle in PayPals eigenen Unterlagen. Sie beschreibt den Client im Paket `paypal/` des Connectors. **Der Client ist noch nicht an den Dienst angeschlossen und lässt sich nicht konfigurieren.** Konfiguration, Zuordnung zu den Bankkonten in ERPNext und Betrieb beschreibt eine eigene Seite, die mit dieser Anbindung kommt.

**Der Client ist nie gegen ein echtes PayPal-Konto gelaufen**, auch nicht gegen die Sandbox. Geprüft ist er nur gegen den nachgebauten Server `testing/FakePayPal`, der PayPals Unterlagen folgt. Was erst echte Kontodaten klären können, steht am Ende unter [Nicht gegen ein echtes PayPal-Konto geprüft](#nicht-gegen-ein-echtes-paypal-konto-geprüft).

Gelesen wurden nur Unterlagen von PayPal, abgerufen am 29.11.2026:

| Kürzel | Dokument |
|---|---|
| **Spezifikation** | OpenAPI-Dokument „Transaction Search“ Version 1.10, [developer.paypal.com/api/transaction-search/v1/schema.yaml](https://developer.paypal.com/api/transaction-search/v1/schema.yaml); Zeilenangaben beziehen sich auf diese Datei |
| **Fehler RESULTSET_TOO_LARGE** | [developer.paypal.com/api/transaction-search/v1/errors/resultset_too_large](https://developer.paypal.com/api/transaction-search/v1/errors/resultset_too_large) |
| **Authentication** | [developer.paypal.com/api/rest/authentication](https://developer.paypal.com/api/rest/authentication/) |
| **Get started** | [developer.paypal.com/api/rest](https://developer.paypal.com/api/rest/), Abschnitt „1. Get client ID and client secret“ |
| **API requests** | [developer.paypal.com/api/rest/requests](https://developer.paypal.com/api/rest/requests/) |
| **Responses** | [developer.paypal.com/api/rest/responses](https://developer.paypal.com/api/rest/responses/) |
| **Handle API responses** | [developer.paypal.com/api/handle-api-responses](https://developer.paypal.com/api/handle-api-responses) |
| **Rate limiting** | [developer.paypal.com/api/rate-limiting](https://developer.paypal.com/api/rate-limiting) und [developer.paypal.com/api/rest/reference/rate-limiting](https://developer.paypal.com/api/rest/reference/rate-limiting/) |
| **Go live** | [developer.paypal.com/api/rest/production](https://developer.paypal.com/api/rest/production/) |
| **Currency codes** | [developer.paypal.com/reference/currency-codes](https://developer.paypal.com/reference/currency-codes/) |
| **T-codes** | [developer.paypal.com/reports/reference/t-codes](https://developer.paypal.com/reports/reference/t-codes) |

## Hosts und TLS

- Live `https://api-m.paypal.com`, Sandbox `https://api-m.sandbox.paypal.com` (API requests, Anfang; Go live, „Use the PayPal production host“). Die Spezifikation nennt unter `servers` nur die Sandbox (Zeile 243).
- Der Client nimmt nur eine Adresse mit `https` ohne Benutzer, Pfad, Abfrage oder Fragment an; `http` gibt es nicht, auch nicht mit einer Option wie `allow-plain-http` der ERPNext-Ziele, denn PayPal ist nie im eigenen Netz. Er folgt keiner Weiterleitung, prüft den Namen des Zertifikats (der `HttpClient` des JDK mit dem übergebenen TLS-Kontext) und schickt Client-ID, Secret und Token nur an diese Adresse.
- Für PayPal sind die Zertifizierungsstellen des Systems richtig (`TlsContexts.system()`). `PayPalClient.isPayPalHost` erkennt die beiden Hosts von PayPal. Gedacht ist für die Konfiguration: eine andere Adresse als diese beiden nur zusammen mit eigenen Zertifizierungsstellen, wie es die Tests mit dem nachgebauten Server auf `127.0.0.1` brauchen. Die Regel gehört zur Prüfung der Konfiguration, die mit der Anbindung kommt.

## Anmeldung

- OAuth 2 mit Client Credentials: `POST /v1/oauth2/token`, HTTP Basic aus Client-ID und Secret, Inhalt `grant_type=client_credentials` als `application/x-www-form-urlencoded` (Authentication, „cURL“ und „Postman“).
- Die Antwort trägt `scope`, `access_token`, `token_type` (`Bearer`), `app_id`, `expires_in` in Sekunden und `nonce` (Authentication, „Sample response“). `scope` ist eine Liste von URIs, getrennt durch Leerzeichen (ebenda). Danach geht der Token als `Authorization: Bearer <token>` mit (Authentication, „Step result“; API requests, „Authorization“).
- „When your access token expires, call `/v1/oauth2/token` again“ (Authentication, „Step result“). PayPal bittet, Tokens zu speichern und wiederzuverwenden statt für jede Anfrage einen neuen zu holen (Rate limiting, „How to prepare for rate limiting“: „Cache OAuth 2.0 tokens“).
- Bankbote hält je Händler einen Token nur im Speicher und nutzt ihn bis fünf Minuten vor Ablauf von `expires_in`. Antwortet PayPal mit HTTP 401, holt Bankbote genau einmal einen neuen Token und wiederholt die Anfrage; lehnt PayPal auch den ab, endet der Abruf des Händlers. HTTP 401 mit `AUTHENTICATION_FAILURE` bedeutet „Missing or expired access token“ (Handle API responses, Tabelle „HTTP status codes and error handling“; Spezifikation, `error_401`, Zeile 712).
- Eine Antwort ohne lesbaren Token (kein `access_token` aus druckbaren Zeichen, `token_type` nicht `Bearer`, `expires_in` keine positive ganze Zahl, `scope` kein Text) wird abgelehnt.
- Falsche Zugangsdaten: HTTP 401 mit `{"error": "invalid_client", "error_description": "Client Authentication failed"}` (Responses, „Authorization errors“ und dessen Beispiel). Fehler der Anmeldung haben die Form `error`/`error_description`, alle anderen `name`/`message`/`debug_id`/`details` (Responses, „Examples“).

## Scopes und die App bei PayPal

| Scope | für | Beleg |
|---|---|---|
| `https://uri.paypal.com/services/reporting/search/read` | `GET /v1/reporting/transactions` | Spezifikation, Zeile 78 und `securitySchemes` Zeile 255 |
| `https://uri.paypal.com/services/reporting/balances/read` | `GET /v1/reporting/balances` | Spezifikation, Zeile 125 und Zeile 256 |

Fehlt der erste Scope im Token, liest Bankbote keine Umsätze des Händlers und meldet, dass der App der Scope fehlt. Fehlt der zweite, kann Bankbote weder Salden lesen noch prüfen, ob die Zugangsdaten zum konfigurierten Händler gehören; auch das endet mit dieser Meldung. HTTP 403 `NOT_AUTHORIZED` bedeutet laut PayPal unter anderem „the client does not have the correct OAuth 2.0 scope“ (Responses, „Authorization errors“).

Eine App anlegen (Get started, „1. Get client ID and client secret“; Go live, „Manage REST API apps“):

1. Im Developer Dashboard von PayPal mit dem Geschäftskonto anmelden.
2. **Apps & Credentials** wählen, mit dem Schalter **Sandbox**/**Live** die Umgebung wählen.
3. Unter **REST API apps** mit **Create App** eine eigene App nur für Bankbote anlegen.
4. Client-ID und Secret der App kopieren; Bankbote liest sie später aus Dateien.

**Nicht geprüft:** In welchen Einstellungen der App die Funktion „Transaction Search“ eingeschaltet wird und welche anderen Funktionen sich dort abwählen lassen, steht in keiner der gelesenen Unterlagen; die Seiten sagen nur, dass sich die Einstellungen der App ändern lassen („Modify your app settings“, Go live). Ob der Token einer neuen App die beiden Scopes schon trägt, zeigt Bankbote mit `PayPalClient.scopes()`. Die App sollte nichts dürfen, was Bankbote nicht braucht; Bankbote ruft nur die beiden lesenden Endpunkte auf.

## Umsätze lesen

`GET /v1/reporting/transactions` (Spezifikation, Zeilen 19–80) mit diesen Parametern:

| Parameter | Wert | Beleg |
|---|---|---|
| `start_date`, `end_date` | RFC 3339 in UTC mit Sekunden, z. B. `2026-11-09T00:00:00Z`; Pflicht; höchstens 31 Tage auseinander | Zeilen 1870–1896, „The maximum supported range is 31 days“ Zeile 1890 |
| `fields` | `transaction_info,payer_info` | Zeilen 1921–1963, Vorgabe `transaction_info` |
| `page_size` | `500`, das Höchste | Zeilen 1975–1985 |
| `page` | ab `1` | Zeilen 1986–1996, `minimum: 1` |

Bankbote schickt `balance_affecting_records_only` nicht mit; die Vorgabe `Y` liefert nur Umsätze, die den Saldo ändern (Zeilen 1964–1974). Auch `transaction_currency` bleibt weg: Ein Händler wird einmal je Lauf in allen Währungen gelesen. Jede Anfrage trägt `PayPal-Enforce-ISO8601-Format: true` (Zeilen 1798–1809), damit PayPal Zeiten im Format der Spezifikation schreibt.

`fields`: Ohne den Parameter kommt nur `transaction_info` (Zeile 1926). Name und Konto-ID des Zahlers stehen in `payer_info` (Zeilen 1326–1372), deshalb genau diese beiden Teile und nicht `all`; Versand, Warenkorb, Laden, Auktion und Anreize braucht Bankbote nicht.

Die Antwort `search_response` (Zeilen 1416–1456) trägt `transaction_details` (je Seite 1 bis 500 Einträge, Zeilen 1540–1546; der Nachbau lässt die Liste bei einer leeren Seite weg), `account_number`, `start_date`, `end_date`, `last_refreshed_datetime`, `page`, `total_items` und `total_pages`. Bankbote liest die Seiten 1 bis `total_pages` nacheinander.

### Zeitraum

- Daten erscheinen „a maximum of three hours“ nach dem Umsatz (Zeilen 26–27), und die Suche reicht drei Jahre zurück (Zeilen 28–29). Die früheste `last_refreshed_datetime` der Antworten gibt der Client mit zurück.
- Die Spezifikation sagt nicht, ob `start_date` und `end_date` nach dem Beginn (`transaction_initiation_date`) oder der letzten Änderung (`transaction_updated_date`) filtern. Bankbote fragt deshalb einen Tag vor und einen Tag nach dem gewünschten Zeitraum mit ab, behält nur Umsätze, deren Beginn im Zeitraum liegt (Beginn eingeschlossen, Ende ausgeschlossen), und zählt die übrigen als „außerhalb“.
- Den erweiterten Zeitraum teilt Bankbote vom Ende her in Stücke von höchstens 31 × 24 Stunden. Das Ende ist höchstens jetzt. Der Anfang ist frühestens drei Jahre vor jetzt plus ein Tag Abstand zur Grenze; ein älterer Zeitraum wird dort abgeschnitten, und das Ergebnis sagt das (`cutAtHistory`, `readFrom`).
- Zwei Stücke teilen sich ihre Grenze, weil nicht dokumentiert ist, ob `end_date` den Zeitpunkt selbst einschließt. Ein Umsatz genau auf der Grenze kann so zweimal kommen, als gleicher Datensatz.
- `RESULTSET_TOO_LARGE`: „The request returned more items than the maximum limit. To reduce the result set, include additional query parameters.“ (Spezifikation, `x-errors` Zeilen 2061–2065; Seite „Fehler RESULTSET_TOO_LARGE“). Bankbote halbiert dann das Stück und liest beide Hälften; ist ein Stück schon einen Tag oder kürzer, endet der Abruf des Händlers. Das Ergebnis nennt, wie viele Stücke gelesen wurden und wie viele es waren.

### Felder eines Umsatzes

Aus `transaction_info` (Zeilen 1547–1796) und `payer_info` liest Bankbote in `PayPalTransaction`:

| Feld bei PayPal | in Bankbote | Prüfung |
|---|---|---|
| `transaction_id` (Zeile 1558) | `transactionId` | Pflicht, `^[a-zA-Z0-9_]*$`, 1 bis 24 Zeichen. „A transaction ID is not unique in the reporting system“ (Zeilen 1816–1819) |
| `paypal_reference_id`, `paypal_reference_id_type` (Zeilen 1565–1599) | `referenceId`, `referenceIdType` | Text, so wie er kommt; Typen laut Spezifikation `ODR`, `TXN`, `SUB`, `PAP` |
| `transaction_event_code` (Zeilen 1600–1608) | `eventCode` | Pflicht, bis 5 Zeichen `^[a-zA-Z0-9]*$`; die Codes erklärt die Seite T-codes |
| `transaction_initiation_date` (Zeilen 1609–1613) | `initiated` | Pflicht, RFC 3339 |
| `transaction_updated_date` (Zeilen 1614–1618) | `updated` | RFC 3339 oder leer |
| `transaction_amount` (Zeilen 1619–1622) | `amount` | Pflicht, Betrag wie unten |
| `fee_amount` (Zeilen 1623–1629) | `fee` | Betrag wie unten in der Währung von `transaction_amount`, oder leer; „contains a value only when a transaction fee is applied“ |
| `transaction_status` (Zeilen 1658–1674) | `status` | `S`, `P`, `D`, `V`; alles andere ist „unbekannt“ und wird nie geliefert |
| `transaction_subject`, `transaction_note`, `invoice_id`, `custom_field` (Zeilen 1675–1730) | gleichnamig | Text |
| `paypal_account_id` (Zeile 1552), sonst `payer_info.account_id` (Zeile 1331) | `counterpartyAccountId` | Text |
| `payer_info.payer_name` (Zeile 1357, Schema `name` Zeilen 1275–1314) | `payerName` | `full_name`, sonst `alternate_full_name` (der Name eines Unternehmens), sonst Vor-, zweiter und Nachname |

`ending_balance` und `available_balance` eines Umsatzes liest Bankbote nicht; `ending_balance` ist leer, sobald ein optionaler Parameter wie `fields` mitgeht (Zeilen 22–25 und 1704–1708).

### Werte

- **Beträge** sind ein Objekt `money` aus `currency_code` und `value` (Zeilen 1233–1253). `value` ist Text nach `^((-?[0-9]+)|(-?([0-9]+)?[.][0-9]+))$`, höchstens 32 Zeichen; Bankbote liest ihn als `BigDecimal` genau auf die Nachkommastellen der Währung und lehnt einen Wert mit mehr Stellen ab, statt zu runden. Die Nachkommastellen kommen aus ISO 4217, außer für die drei Währungen, die PayPal ohne Nachkommastellen führt: HUF, JPY und TWD (Currency codes, Tabelle). Eine Währung ohne feste Nachkommastellen oder ohne ISO-Code wird abgelehnt.
- **Zeiten** sind `date_time` nach RFC 3339 mit Sekunden und Versatz (Zeilen 614–624), etwa `2026-11-20T10:15:30Z` oder `2026-11-20T02:15:30-08:00`. Ein Versatz ohne Doppelpunkt wie `+0000`, Zeiten ohne Sekunden oder ohne Versatz und ungültige Tage werden abgelehnt. Welches Format PayPal ohne `PayPal-Enforce-ISO8601-Format: true` schreibt, sagt die Spezifikation nicht („the new date time format“, Zeilen 1801–1806).
- Ein Umsatz, der sich so nicht lesen lässt, wird nie geliefert, sondern als unlesbar mit dem Namen des Felds gezählt, nie mit seinem Inhalt.

## Salden lesen

`GET /v1/reporting/balances` (Zeilen 81–127) mit optional `as_of_time` (Zeilen 1997–2006; ohne ihn „the last refreshed balance“). `currency_code` schickt Bankbote nicht. Die Antwort `balances_response` (Zeilen 457–475) trägt `account_id` (Schema `account_id`, Zeilen 267–276: „The PayPal payer ID“, `^[2-9A-HJ-NP-Z]{13}$`), `as_of_time`, `last_refresh_time` und `balances`, je Währung `balance_detail` (Zeilen 393–421) mit `currency`, `primary`, `total_balance` (Pflicht, „the sum of all the other balances“), `available_balance` und `withheld_balance`. Bankbote lehnt eine Antwort ab, in der ein Saldo eine andere Währung trägt als sein Eintrag oder zwei Einträge dieselbe Währung nennen.

`PayPalClient.verifiedBalances()` vergleicht `account_id` mit der konfigurierten Händler-ID und schlägt bei einem Unterschied geschlossen fehl, damit eine vertauschte Datei mit Zugangsdaten nie das PayPal eines Unternehmens in das ERPNext eines anderen liefert.

## Fehler und Grenzen

| Antwort | Bankbote |
|---|---|
| HTTP 401 | einmal neuer Token, dann Fehler „Anmeldung“ |
| HTTP 403 `NOT_AUTHORIZED` | Fehler „nicht berechtigt“: Scope oder Funktion der App fehlt, oder das Konto erlaubt es nicht (Responses, „Authorization errors“) |
| HTTP 4xx mit `RESULTSET_TOO_LARGE` als `name` oder als `issue` eines Eintrags in `details` | Stück halbieren, siehe oben |
| andere HTTP 4xx, etwa 400 `INVALID_REQUEST` (Spezifikation `error_400`, Zeile 683) | Fehler „abgelehnt“ |
| HTTP 429 `RATE_LIMIT_REACHED` (Responses, HTTP 4XX status codes) | warten, siehe unten |
| HTTP 3xx | Fehler; Bankbote folgt keiner Weiterleitung |
| HTTP 5xx, keine Verbindung, Zeitlimit | Fehler „nicht erreichbar“ |

Jeder Fehler beendet nur den Abruf dieses Händlers. Die Meldung nennt den Händler maskiert (`AB…MN`), den HTTP-Status, den Namen des Fehlers und die `debug_id`, nie den Inhalt einer Antwort, einen Betrag, eine ID eines Umsatzes oder Zugangsdaten.

**Grenzen der Abfrage:** 31 Tage je Anfrage, 500 Umsätze je Seite, Daten bis zu drei Stunden verspätet, drei Jahre Vergangenheit (alle oben belegt). **Grenzen der Rate** veröffentlicht PayPal nicht: „PayPal doesn't publish exact rate limits“ (Rate limiting, Hinweis); bei Überschreitung kommt HTTP 429. PayPal empfiehlt, Tokens wiederzuverwenden, nicht abzufragen, wo Webhooks gehen, und mit wachsendem Abstand erneut zu versuchen (Rate limiting, „What to do if you hit a rate limit“). Bankbote fragt nacheinander, nie gleichzeitig, und wartet bei HTTP 429 die Zeit aus `Retry-After` (Sekunden oder HTTP-Datum, mindestens eine Sekunde), bis zu einer Gesamtzeit je Aufruf, die der Aufrufer vorgibt; danach oder ohne lesbaren `Retry-After` endet der Abruf des Händlers. `Retry-After` erwähnt PayPal nur im Beispielcode der Seite Rate limiting („Extract retry-after header if available“).

## Der nachgebaute Server

`connector/src/test/java/com/encircle360/oss/bankbote/testing/FakePayPal.java` beantwortet Token, Umsätze und Salden über HTTPS mit eigenem Zertifikat für `127.0.0.1`, mit den Feldnamen und der Verschachtelung der Spezifikation; sein Kommentar nennt je Antwort das Dokument und den Abschnitt. Er lehnt ab, was PayPal dokumentiert ablehnt: einen Zeitraum über 31 Tage, `page_size` außerhalb von 1 bis 500, `page` unter 1, Zeiten außerhalb von RFC 3339, einen Beginn vor drei Jahren, einen fehlenden, unbekannten oder abgelaufenen Token, einen Token ohne den Scope des Endpunkts, eine andere Grant-Art und falsche Zugangsdaten. Er spielt nach: Seiten, `RESULTSET_TOO_LARGE` ab einer Zahl von Umsätzen je Zeitraum, HTTP 429 mit und ohne `Retry-After`, einen abgelaufenen Token, Umsätze, die sich zwischen zwei Seiten verschieben, einen Statuswechsel zwischen zwei Abrufen, eine fremde `account_id`, fehlende Scopes, mehrere Währungen, Gebühren mit beiden Vorzeichen, Filtern nach Beginn oder nach letzter Änderung und die Grenze von drei Jahren. Gegen die Spezifikation ist er von Hand geprüft, ohne Validator.

## Ungereimtheiten in PayPals Unterlagen

- Die Spezifikation nennt als `tokenUrl` `/api/oauth-proxy` (Zeile 253); die Seite Authentication und alle Beispiele nennen `/v1/oauth2/token`. Bankbote nimmt `/v1/oauth2/token`.
- `page` heißt im Parameter „zero-relative start index“, hat aber `minimum: 1` und das Beispiel `page=1` für die ersten Einträge (Zeilen 1986–1996); in der Antwort heißt `page` „A zero-relative index of transactions“ mit `minimum: 0` (Zeilen 1438–1442). Bankbote beginnt bei 1.
- Die Seite Rate limiting guidelines nennt „429 Unprocessable Entity“, die Seite Responses „429 Too Many Requests“.
- `RESULTSET_TOO_LARGE` rät zu weiteren Parametern, nicht ausdrücklich zu einem kürzeren Zeitraum; welcher HTTP-Status dazu gehört, steht nirgends.
- Das Muster von `date_time` erlaubt als Trenner `T`, `t` oder ein Komma (`[T,t]`, Zeile 624); RFC 3339 kennt nur `T` und `t`. Bankbote nimmt nur diese beiden an.
- Für `ending_balance` steht die Leere bei optionalen Parametern in der Spezifikation (Zeilen 22–25, 1706–1708), für `available_balance` nicht.

## Nicht gegen ein echtes PayPal-Konto geprüft

Jede dieser Annahmen hat einen Test, dessen Name sie nennt (`PayPalClientTest`):

- Ein Umsatz, der von `P` auf `S` wechselt, behält `transaction_id` und `transaction_initiation_date`.
- Eine Rückzahlung, Rückbuchung, Rückforderung, ein Einbehalt, eine Freigabe und jeder Teil einer Währungsumrechnung ist ein eigener Umsatz; das Original einer vollen Rückzahlung wird `V` und war eine echte Bewegung.
- Eine berechnete Gebühr ist in `fee_amount` negativ und in der Währung des Umsatzes; eine erstattete positiv.
- `account_id` der Salden ist die Händler-ID (Payer-ID), die PayPal in den Kontoeinstellungen zeigt.
- Nach welchem Datum `start_date` und `end_date` filtern, ist unbekannt; Bankbote fragt einen Tag mehr an beiden Enden ab, filtert selbst nach dem Beginn und zählt den Rest.
- Ob die Summe der Umsätze zu `total_balance` oder `available_balance` passt, ist unbekannt; der Client liefert beide, der Abgleich kommt mit der Anbindung.

Dazu nimmt der Client an:

- Mit `PayPal-Enforce-ISO8601-Format: true` schreibt PayPal jede Zeit als RFC 3339 mit Doppelpunkt im Versatz; sonst wären alle Umsätze unlesbar und würden nicht geliefert.
- 31 Tage heißt 31 × 24 Stunden zwischen `start_date` und `end_date`; ein Zeitraum von genau 31 Tagen wird angenommen.
- Die Grenze von drei Jahren gilt ab jetzt, gerechnet in UTC; ein Tag Abstand fängt Unterschiede ab.
- `RESULTSET_TOO_LARGE` kommt als HTTP 4xx mit dem Namen in `name` oder in `details[].issue`.
- `total_pages` zählt die Seiten zur angefragten `page_size`, und `page` beginnt bei 1.
- HTTP 429 trägt `Retry-After`.
- Ein Token trägt die beiden Scopes, wenn die App die Funktion „Transaction Search“ hat; wo sie im Dashboard eingeschaltet wird, ist nicht geprüft.
