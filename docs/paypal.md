# PayPal

Diese Seite hält fest, was der Bankbote Connector über die Reporting-API von PayPal weiß, mit der Stelle in PayPals eigenen Unterlagen, und wie ein PayPal-Geschäftskonto als Quelle eingerichtet wird: [Konfiguration](#konfiguration), [Einrichten in ERPNext](#einrichten-in-erpnext), [Felder](#felder-in-erpnext), [Abgleich des Saldos](#abgleich-des-saldos), [Grenzen und Fehler](#grenzen-und-fehler-der-quelle). Den Client beschreibt der Rest der Seite: Paket `paypal/`, `PayPalClient`; die Quelle darauf ist `PayPalSource`, die Beschreibung einer Zeile baut `PayPalDescription` ([Beschreibung einer Zeile](#beschreibung-einer-zeile)).

> **Die PayPal-Quelle ist nie gegen ein echtes PayPal-Konto gelaufen**, auch nicht gegen die Sandbox. Geprüft ist sie nur gegen den nachgebauten Server `testing/FakePayPal`, der PayPals Unterlagen folgt, und mit ihm gegen ein laufendes ERPNext 16. Was erst echte Kontodaten klären können, steht unter [Nicht gegen ein echtes PayPal-Konto geprüft](#nicht-gegen-ein-echtes-paypal-konto-geprüft); bevor die Quelle echte Umsätze liefert, die [Prüfliste](#prüfliste-vor-dem-ersten-echten-lauf) an einer Kopie der Site durchgehen.

## Konfiguration

Jedes Geschäftskonto ist ein Händler unter `bankbote.paypal.merchants` mit Händler-ID und zwei Dateien für Client-ID und Secret seiner REST-App; jede Währung, die geliefert werden soll, ist ein Konto unter `bankbote.accounts` mit `paypal`, `currency` und `target`. Alle Schlüssel und Prüfungen: [Konfiguration](konfiguration.md#paypal).

```yaml
bankbote:
  paypal:
    merchants:
      - merchant-id: AB2CDEFGH3JMN
        client-id-file: /run/secrets/paypal-a/client-id
        client-secret-file: /run/secrets/paypal-a/client-secret
  accounts:
    - paypal: AB2CDEFGH3JMN
      currency: EUR
      target: unternehmen-a
    - paypal: AB2CDEFGH3JMN
      currency: USD
      target: unternehmen-a
```

Die REST-App braucht den Scope der Umsatzsuche; der Scope der Salden ist optional. Ohne ihn prüft Bankbote die Händler-ID an `account_number` der Umsatzsuche statt an den Salden, gleicht den Saldo nicht ab und kennt nur die Währungen, die unter `bankbote.accounts` stehen, siehe [Scopes und die App bei PayPal](#scopes-und-die-app-bei-paypal).

Ohne `bankbote.paypal` ist alles aus. `bankbote.hibiscus` darf fehlen, wenn ein Händler konfiguriert ist. In Berichten, Log und Health-Ausgabe heißt die Quelle eines Händlers `paypal-` und seine maskierte ID, etwa `paypal-AB…MN`; teilen zwei Händler die Maske, bekommt der spätere zusätzlich seine Stelle in der Liste, etwa `paypal-AB…MN-3`. Ein Konto heißt dort `PAYPAL:AB…MN:EUR`.

## Einrichten in ERPNext

1. Eine Bank „PayPal“ anlegen (*Bank*).
2. Je Währung, die geliefert wird, ein **eigenes Sachkonto** vom Typ *Bank* in dieser Währung unter *Bank Accounts* des Unternehmens anlegen (*Account*, *Account Currency* = die Währung). ERPNext nimmt einen Bankumsatz nur in der Währung des Sachkontos seines Bankkontos an (`erpnext/accounts/doctype/bank_transaction/bank_transaction.py`, `validate_currency`, Zweig `version-16`); ein Umsatz in einer anderen Währung wird abgelehnt und als fehlgeschlagen gezählt.
3. Je Währung ein **Bankkonto** (*Bank Account*): Bank „PayPal“, *Is Company Account* an, das Sachkonto aus 2, **keine IBAN**, und in *Bank Account No* `PAYPAL:<HÄNDLER-ID>:<WÄHRUNG>`, etwa `PAYPAL:AB2CDEFGH3JMN:EUR` (24 Zeichen; das Feld fasst 30). Groß- und Kleinschreibung und Leerzeichen spielen beim Vergleich keine Rolle. Genau ein Bankkonto des Unternehmens darf diesen Wert tragen; ERPNext prüft das nicht, Bankbote liefert sonst nichts in dieses Konto.
4. Der Dienstbenutzer braucht nichts Zusätzliches: Read auf Bank Account genügt auch für `bank_account_no`, das Feld hat keine eigene Berechtigungsstufe (`bank_account.json`). Belegt mit der selbst angelegten Rolle in `erpnextTest`.

**Gegenseite zuordnen:** Die PayPal-ID des Zahlers kommt in *Bank Party Account Number*. ERPNext sucht damit beim Einreichen eine Partei, deren Bankkonto diese Nummer trägt, aber nur, wenn in den *Accounts Settings* „Enable Party Matching“ (`enable_party_matching`) an ist (`bank_transaction.py`, `before_submit` und `auto_set_party`; `auto_match_party.py`). Bankbote schaltet das nicht ein und hat es nicht gegen ein echtes ERPNext geprüft.

## Felder in ERPNext

Aus jedem Datensatz mit Status `S` oder `V` wird eine **Bruttozeile** und, wenn PayPal eine Gebühr ungleich 0 nennt, eine **Gebührenzeile**, jede ein eingereichter Bankumsatz:

| Bank Transaction | Bruttozeile | Gebührenzeile |
|---|---|---|
| `date` | Tag von `transaction_initiation_date` in `bankbote.time-zone` | ebenso |
| `deposit` / `withdrawal` | `transaction_amount`, positiv als Eingang, negativ als Ausgang | `fee_amount`: eine berechnete Gebühr (negativ) als Ausgang, eine erstattete (positiv) als Eingang |
| `currency` | die Währung des Kontos; jede Zeile hat sie, denn ein Händler wird nach der Währung des Betrags auf seine Konten verteilt | ebenso |
| `description` | alles, was PayPal zum Datensatz schickt, eine Angabe je Zeile, zuletzt `PayPal <transaction_id>`, siehe [Beschreibung einer Zeile](#beschreibung-einer-zeile) | Name des Ereignisses, Referenz, `PayPal fee <transaction_id>` |
| `reference_number` | immer `transaction_id`, die ID, unter der der Datensatz bei PayPal zu finden ist (Small Text, ungekürzt) | ebenso |
| `transaction_type` | T-Code, etwa `T0006` | T-Code mit `-fee`, etwa `T0006-fee` |
| `bank_party_name` | Name des Zahlers | leer |
| `bank_party_account_number` | PayPal-ID der Gegenseite (`paypal_account_id`, sonst `payer_info.account_id`); nie im Feld der IBAN | leer |
| `transaction_id` | Kennung der Art `p` mit Teil `m`, siehe [Architektur](architektur.md#art-p-der-umsatz-kennzeichnet-sich-selbst) | Kennung der Art `p` mit Teil `f` |

Data-Felder kürzt Bankbote wie bei jeder Quelle auf 140 Zeichen, `transaction_type` auf seine 50; die Kennung hängt an keinem gekürzten Feld. ERPNexts eigenes Feld `included_fee` bleibt ungenutzt.

### Beschreibung einer Zeile

`PayPalDescription` schreibt in `description` alles, was PayPal zu einem Datensatz schickt, eine Angabe je Zeile, immer in dieser Reihenfolge. Oben steht, was ein Mensch zuerst braucht, ganz unten PayPals ID:

| # | Zeile | aus |
|---|---|---|
| 1 | Name des Ereignisses, etwa `Reversal of general account hold` | `transaction_event_code` nach der [Tabelle der T-Codes](#t-codes) |
| 2 | Betreff, ohne Bezeichnung | `transaction_subject` |
| 3 | Notiz, ohne Bezeichnung | `transaction_note` |
| 4 | je Artikel `Item: <Menge> x <Name> (<Code>) - <Beschreibung>, invoice <Nummer>`, höchstens 5, dann `… and n more items` | `cart_info.item_details[]`: `item_name`; `item_quantity` nur, wenn nicht `1`; `item_code` und `item_description` nur, wenn sie anders sind als der Name; `invoice_number` nur, wenn anders als `invoice_id` und `paypal_invoice_id` |
| 5 | `E-mail: …` | `payer_info.email_address` |
| 6 | `Invoice: …` | `invoice_id` |
| 7 | `PayPal invoice: …` | `cart_info.paypal_invoice_id`, wenn anders als `invoice_id` |
| 8 | `Custom: …` | `custom_field` |
| 9 | je Betrag ungleich 0 `Sales tax:`, `Shipping:`, `Shipping discount:`, `Shipping tax:`, `Discount:`, `Insurance:`, `Tip:`, `Other amount:` mit Betrag und Währung, etwa `Sales tax: 19.00 EUR` | `sales_tax_amount`, `shipping_amount`, `shipping_discount_amount`, `shipping_tax_amount`, `discount_amount`, `insurance_amount`, `tip_amount`, `other_amount` |
| 10 | `Payment method: …` | `payment_method_type` |
| 11 | `Instrument: <Typ> / <Untertyp>` | `instrument_type`, `instrument_sub_type` |
| 12 | `Bank reference: …` | `bank_reference_id` |
| 13 | `Address: <Straße>, <Zusatz>, <PLZ> <Ort>, <Region>, <Land>` | `payer_info.address`; ohne Land darin `payer_info.country_code` |
| 14 | `Ship to: <Name>, <Anschrift>, method <Versandart>` | `shipping_info`, nur wenn Name oder Anschrift anders sind als die der Gegenseite, dann nur, was anders ist |
| 15 | `Store: <Laden>, terminal <Kasse>` | `store_info` |
| 16 | `Auction: <Seite>, buyer <Käufer>, closes <Zeitpunkt>` | `auction_info` |
| 17 | `PayPal reference <Typ> <ID>`; ist der Datensatz mit dieser ID in derselben Lesung, dahinter `: <Ereignis>, <Gegenseite>` | `paypal_reference_id`, `paypal_reference_id_type`, nur wenn anders als `transaction_id` |
| 18 | `PayPal <transaction_id>` | immer, als letzte Zeile |

Die **Gebührenzeile** trägt nur den Namen des Ereignisses, die Zeile `PayPal reference …` ohne Zusatz und `PayPal fee <transaction_id>`, nichts Persönliches.

- **Bezeichnungen** sind englisch wie `PayPal <transaction_id>`; Betreff und Notiz stehen ohne, wie bisher. Die Namen der Ereignisse stehen so, wie PayPal sie schreibt.
- **Bereinigt:** Jeder Wert wird eine Zeile: Steuerzeichen, Formatzeichen (Unicode `Cf`) und Zeilen- oder Absatztrenner werden Leerzeichen, Folgen von Leerraum ein Leerzeichen, Anfang und Ende fallen weg. Kein Wert kann so eine eigene Zeile vortäuschen, etwa eine zweite `PayPal …`. Bis 0.5.1 blieb ein Zeilenumbruch in einem Wert stehen.
- **Leeres und Gleiches:** Leere Zeilen fallen weg, gleiche Zeilen erscheinen einmal (etwa eine Notiz, die dem Betreff gleicht, oder zwei gleiche Artikel).
- **Grenzen:** Eine Zeile hat höchstens 200 Zeichen (Unicode-Codepunkte); eine längere endet nach 199 mit `…`. Eine Beschreibung hat höchstens 30 Zeilen, eine je Eintrag der Tabelle, also höchstens 6029 Zeichen; Zeilen fallen deshalb nie wegen der Länge weg. ERPNext speichert `description` als Small Text, in MariaDB eine Spalte `text` mit 65 535 Bytes (`bank_transaction.json`; Frappe `frappe/database/mariadb/database.py`, Typ `Small Text`, Zweig `version-16`).
- **Bereinigt, nicht gefiltert:** Ein Text, der nur in die Beschreibung geht, steht dort, sobald er ein JSON-String ist, mit welchen Zeichen auch immer; kein Muster und keine Länge der Spezifikation lässt ihn wegfallen; einen langen Text kürzt die Grenze der Zeile. Streng gelesen wird nur, was Bankbote als Wert benutzt: Beträge mit Währung, Ländercodes, Zeiten, die Menge eines Artikels und die ID, die es in der Lesung nachschlägt (siehe [Felder eines Umsatzes](#felder-eines-umsatzes)). Kein Wert der Beschreibung macht einen Datensatz unlesbar oder ändert, ob er geliefert wird; ein T-Code, der nicht in der Tabelle steht, ergibt nur keine Zeile 1.
- **Beobachtung:** In einem echten Konto hielten sich die Werte am 29.11.2026 nicht an die Muster der Spezifikation: Namen und Beschreibungen von Artikeln, Empfänger von Lieferungen, Anschriften, Betreff, Rechnungsnummern, eigenes Feld und Namen von Unternehmen enthielten Umlaute, Klammern, Schrägstriche, Sternchen, eckige und geschweifte Klammern und Buchstaben außerhalb des lateinischen Alphabets. Deshalb bereinigt Bankbote solche Texte, filtert sie aber nicht.
- **Die Referenz** verbindet eine Rückzahlung, eine Freigabe, eine Einzahlung oder eine Umrechnung mit der Zeile des Datensatzes, auf den sie sich bezieht und dessen Beschreibung mit `PayPal <transaction_id>` endet. Den Zusatz mit Ereignis und Gegenseite schreibt Bankbote nur, wenn genau ein Datensatz mit dieser ID in derselben Lesung steht (gleiche Kopien zählen als einer, alle Währungen des Händlers); sonst steht nur die Referenz da.
- **Das Instrument** steht, sobald PayPal es schickt, auch wenn es auf jeder Zeile gleich ist: In einem echten Konto war es am 29.11.2026 auf jedem Datensatz dasselbe Paar, bei Karten oder Bankeinzug in anderen Konten kann es anders sein.
- **Nicht in der Kennung:** Keine dieser Zeilen gehört zur `transaction_id` (Art `p`: Kontoschlüssel, UTC-Tag, Betrag, PayPals ID, Teil). Eine Zeile, die eine ältere Version geliefert hat, wird deshalb erkannt und nicht noch einmal geliefert (`BankbotePayPalServiceTest.rowsThatAnEarlierVersionDeliveredWithShorterTextsAreRecognisedAndNeverChanged`, `PayPalSourceTest.theIdentifierOfARowDependsOnNoTextSoRowsDeliveredBefore051AreRecognised`). Sie behält ihren kürzeren Text und als `reference_number` ihre `invoice_id`, denn Bankbote ändert eine vorhandene Zeile nie. Wer die neuen Texte haben will, storniert und löscht die alten Zeilen (etwa auf einem Testsystem); der nächste Lauf im Fenster liefert sie neu.

Anlass: In der ersten echten Einrichtung kamen die Zeilen richtig an, ließen sich in ERPNext aber oft nicht verstehen; einige trugen nur `PayPal <transaction_id>` und den T-Code, und welche Zahlung eine Freigabe oder Einzahlung betraf, war ohne Anmeldung bei PayPal nicht zu sehen.

Beispiele mit erfundenen Werten. Eine Zahlung, die das Konto geleistet hat (`T0003`):

```text
Preapproved payment from a user for a recurring bill
Item: 2 x Example cable - USB cable, 2 m
Item: Example adapter
E-mail: shop@example.com
Invoice: 4711-0815-42
Instrument: PayPal / PayPal Wallet
PayPal reference PAP B-1AB23456CD7890123
PayPal 1AB34567CD890123E
```

Die Einzahlung von der Bank, die diese Zahlung deckt (`T0300`), mit den Artikeln, die PayPal ihr mitgibt:

```text
Bank deposit to PayPal account
Item: 2 x Example cable
Bank reference: 1234567890123
PayPal reference TXN 1AB34567CD890123E: Preapproved payment from a user for a recurring bill, Example Shop GmbH
PayPal 2AB34567CD890123E
```

Die Freigabe eines Einbehalts (`T1105`), dessen Einbehalt (`T1501`, vorgemerkt) in derselben Lesung steht, und ein Bonus (`T0801`), zu dem PayPal nichts weiter schickt:

```text
Reversal of general account hold
PayPal reference TXN 1AB34567CD890123E: Account hold for open authorization
PayPal 2AB34567CD890123E
```

```text
Debit card cash back bonus
Instrument: PayPal / PayPal Wallet
PayPal 1AB34567CD890123E
```

### Persönliche Daten in ERPNext

Mit `fields=all` überträgt die Quelle mehr persönliche Daten der Gegenseite nach ERPNext als bis 0.5.1, und nur dorthin, in das eine Ziel des Kontos: den Namen (`bank_party_name`), PayPals ID ihres Kontos (`bank_party_account_number`) und in der Beschreibung ihre E-Mail-Adresse, ihre Anschrift mit Land, Name und Anschrift eines anderen Empfängers einer Lieferung, die Käufer-ID einer Auktion sowie Betreff, Notiz und Artikel, die sie geschrieben hat. Nicht gelesen werden Telefonnummern, `payer_status`, `address_status`, `secondary_shipping_address`, `payment_tracking_id`, `protection_eligibility`, `incentive_info` und die Salden eines Datensatzes. Nichts davon erscheint in Log, Ausnahmen, `toString()` oder Health-Ausgabe; `BankbotePayPalServiceTest` prüft das mit Namen, E-Mail-Adresse, Anschriften, Artikel und Bankreferenz.

### Referenz und Bankabgleich in ERPNext

`reference_number` ist bei Brutto- und Gebührenzeile immer PayPals `transaction_id`, auch wenn der Datensatz eine `invoice_id` trägt; die steht als `Invoice: …` in der Beschreibung. Bis 0.5.1 war es die `invoice_id`, sonst die `transaction_id`: Bei Zahlungen, die das Konto selbst leistet, ist die `invoice_id` die Bestell- oder Rechnungsnummer der anderen Seite, und die Zeile ließ sich bei PayPal unter ihrer Referenz nicht finden. In Bankbote liest nichts `reference_number`: Ob eine Zeile vorhanden ist, entscheidet nur `transaction_id` (`ErpNextClient.existing`), siehe [Idempotenz](architektur.md#idempotenz).

Was ERPNext mit `reference_number` macht (Quelltext von ERPNext, Zweig `version-16`, Commit `d770a3a`, `erpnext/accounts/doctype/bank_reconciliation_tool/bank_reconciliation_tool.py`):

- **Vorschläge im Bankabgleich:** `check_matching` und die Abfragen `get_pe_matching_query`, `get_je_matching_query` und `get_si_matching_query` geben einem Beleg einen Punkt mehr im Rang, wenn `reference_no` der Payment Entry, `cheque_no` der Journal Entry oder `reference_no` der Zahlung einer Sales Invoice gleich `reference_number` ist; Betrag und Partei geben je einen weiteren. `get_bt_matching_query` macht dasselbe mit `reference_number` anderer Bankumsätze desselben Bankkontos mit umgekehrtem Vorzeichen.
- **Automatischer Abgleich:** `auto_reconcile_vouchers` und `start_auto_reconcile` setzen `frappe.flags.auto_reconcile_vouchers`; dann nehmen dieselben Abfragen nur Belege, deren Referenz gleich `reference_number` ist.
- **Belege aus dem Bankabgleich:** `create_payment_entry_bts` schreibt `reference_number` in `reference_no` der neuen Payment Entry, `create_journal_entry_bts` in `cheque_no`; die Sammelfunktionen (`create_bulk_payment_entry_and_reconcile`, `create_bulk_bank_entry_and_reconcile`, `create_bulk_internal_transfer`) nehmen `reference_number`, sonst `description`, gekürzt auf 140 Zeichen.
- `description` vergleicht keine dieser Abfragen; `bank_transaction.py` nutzt `reference_number` nicht.

Was sich damit ändert: Der automatische Abgleich findet für eine PayPal-Zeile nur noch Belege, die PayPals `transaction_id` als Referenz tragen, und keine mehr, die die Rechnungs- oder Bestellnummer tragen; im Abgleich von Hand zählt eine gleiche Rechnungsnummer nicht mehr für den Rang, Betrag und Partei weiter. Wer Zahlungen automatisch abgleichen will, gibt der Payment Entry PayPals `transaction_id` als Referenz; legt der Bankabgleich die Payment Entry aus der Zeile an, geschieht das von selbst. Brutto- und Gebührenzeile eines Datensatzes tragen dieselbe Referenz und bekommen deshalb gegenseitig den Punkt in `get_bt_matching_query`, wie bis 0.5.1. Gegen ein echtes ERPNext geprüft ist nur, dass die Felder ankommen (`ErpNextPayPalIT`), nicht der Abgleich.

**Gebührenzeilen buchen:** Die Gebühr ist ein eigener Umsatz auf demselben Bankkonto. Im Bankabgleich gegen ein Aufwandskonto für Zahlungsverkehrsgebühren buchen, etwa mit einer *Journal Entry* oder einer Regel des Abgleichs; die Bruttozeile wird wie jeder Zahlungseingang gegen die Rechnung abgeglichen. Brutto und Gebühr zusammen ergeben, was PayPal dem Konto gutschreibt.

**Status:** `S` und `V` werden geliefert. `P` zählt als vorgemerkt und wird nie geliefert; wechselt ein Datensatz später auf `S`, wird er dann geliefert, einmal, denn die Kennung hängt nicht am Status. `D` wird nie geliefert und unter `denied` gezählt. Jeder andere Status ist unlesbar und zählt als fehlgeschlagen.

**Einbehalte, Freigaben, Rückzahlungen, Rückbuchungen, Umrechnungen, Abhebungen:** Jeder Datensatz, der den Saldo ändert, wird eine eigene Zeile mit Vorzeichen; Bankbote filtert nicht nach T-Code. Ein Einbehalt und seine Freigabe erscheinen so als Ausgang und Eingang auf dem PayPal-Konto; eine Abhebung auf das Bankkonto erscheint hier als Ausgang und auf dem Konto bei der Bank als Eingang. Das Original einer vollen Rückzahlung hat den Status `V` und bleibt eine Zeile; die Rückzahlung ist eine weitere.

**Ein Lauf je Händler:** Jeder Lauf prüft zuerst mit `GET /v1/reporting/balances`, dass die Zugangsdaten zum konfigurierten Händler gehören; sonst bekommt dieser Händler nichts. Dann liest Bankbote die Umsätze einmal je Lauf für alle Währungen, vom Beginn des ersten Tags des Fensters in `bankbote.time-zone` bis jetzt, und verteilt sie nach der Währung des Betrags. Eine Währung mit Saldo oder Umsätzen, aber ohne Konto in `bankbote.accounts`, steht als nicht zugeordnet im Bericht.

## Abgleich des Saldos

Je Währung rechnet Bankbote: `total_balance` zu Beginn des gelesenen Zeitraums plus alle gelieferten Zeilen (Brutto und Gebühr) bis zum Zeitpunkt der letzten Aktualisierung, verglichen mit `total_balance` zu diesem Zeitpunkt. Der Zeitpunkt ist der frühere aus `last_refresh_time` der Salden und `last_refreshed_datetime` der Suche; Umsätze danach zählen nicht mit. Das Ergebnis steht je Konto in Bericht, Log und Health-Ausgabe als `balance`:

- `matches`: Die Zeilen erklären den Saldo.
- `differs`: Sie erklären ihn nicht. Mit `bankbote.paypal.balance-check: enforce` (Vorgabe) ist der Lauf dann nicht erfolgreich (Health `DOWN`), hält aber kein Nachholen offen und liefert trotzdem alles; mit `report` steht es nur im Bericht.
- `not checked`: nicht geprüft, weil ein Saldo an einem der beiden Zeitpunkte fehlt oder nicht lesbar ist, weil Umsätze unlesbar waren oder zwei verschiedene dieselbe Kennung hätten, weil ein Zeitpunkt fehlt, mit `off`, oder weil der App der Scope der Salden fehlt. Wie jedes `not checked` lässt das den Lauf auch mit `enforce` erfolgreich; nur `differs` macht ihn nicht erfolgreich.

Ohne den Scope der Salden steht `not checked` bei jedem Konto des Händlers, und die Quelle nennt den Grund als Hinweis in Bericht, Log und Health-Ausgabe:

```text
the balances are not checked: the PayPal app lacks the scope https://uri.paypal.com/services/reporting/balances/read, so the account_number of the transaction search identifies the account
```

Beträge stehen nirgends, nur das Ergebnis.

**Was der Abgleich zeigen kann und was nicht:** Er bemerkt einen Umsatz, den die Suche nicht lieferte oder Bankbote nicht lesen konnte, und einen falsch gelesenen Betrag. Er bemerkt nicht, was in ERPNext fehlt, obwohl es gelesen wurde: Das zeigen die Zähler. Vorgemerkte (`P`) und abgelehnte (`D`) Umsätze zählen nicht mit; rechnet PayPal sie in `total_balance` ein, weicht der Abgleich ab, solange etwas vorgemerkt ist. Ob die Zeilen zu `total_balance` oder zu `available_balance` passen und was `as_of_time` genau meint, ist nicht gegen echte Daten geprüft. **Weicht der Abgleich ab, obwohl in ERPNext nichts fehlt, `balance-check` auf `report` stellen** und die Abweichung im Issue-Tracker melden, ohne Beträge.

## Grenzen und Fehler der Quelle

- **Fenster:** wie bei jeder Quelle `bankbote.lookback-days` (Vorgabe 14) zurück. Ein Datensatz, der länger als das Fenster vorgemerkt bleibt und dann auf `S` wechselt, wird nicht mehr gelesen und nicht geliefert; dann einmal mit `bankbote.backfill-from` nachholen.
- **Verzögerung:** PayPal zeigt Umsätze bis zu drei Stunden später an; der nächste Lauf nach dem Zeitplan holt sie.
- **Drei Jahre:** Ein Nachholen über mehr als drei Jahre wird bei drei Jahren abgeschnitten; die Quelle nennt das als Hinweis im Bericht (`the range was cut to PayPal's history of three years and begins …`). Ein Nachholen über mehr als 31 Tage liest PayPal in Stücken; der Hinweis `read k of n pieces of the range` zeigt, wie viele.
- **Rate:** PayPal veröffentlicht keine Grenzen. Bei HTTP 429 wartet Bankbote höchstens `bankbote.paypal.rate-limit-wait` je Aufruf; danach endet der Abruf dieses Händlers für den Lauf.
- **Ohne Scope der Salden:** Die Konten des Händlers sind nur die Währungen unter `bankbote.accounts`; eine Währung, die dort fehlt, fällt erst an ihren Umsätzen auf. Die Quelle nennt sie dann als Hinweis, etwa `records in GBP have no account in bankbote.accounts and are not delivered`; ohne Umsatz in ihr fällt sie gar nicht auf.
- **Fehler:** Jeder Fehler beim Prüfen der Salden beendet den Lauf dieses Händlers, bevor ein Umsatz gelesen ist: Seine Konten stehen mit `the source paypal-AB…MN could not be read in this run` im Bericht, die anderen Händler und der Hibiscus Server laufen weiter, der Lauf wird einmal wiederholt und hält ein Nachholen offen. Ein Fehler beim Lesen der Umsätze trifft alle Währungen dieses Händlers, ohne PayPal je Währung erneut zu fragen; dazu gehört ohne Scope der Salden auch die Prüfung der Händler-ID an `account_number`. Ein solcher Fehler steht bei jedem Konto des Händlers mit der Meldung, hält ein Nachholen offen und lässt den Lauf nicht wiederholen, denn die Quelle selbst ließ sich lesen. Ein unlesbarer Datensatz zählt bei jedem Konto des Händlers als fehlgeschlagen, denn seine Währung ist nicht bekannt; ebenso steht die Zahl der Datensätze außerhalb des Fensters (`outsideWindow`) bei jedem Konto des Händlers.
- **Nichts wird geändert:** Eine Zeile, die in ERPNext ist, ändert Bankbote nie, auch nicht, wenn PayPal den Datensatz später ändert.

## Prüfliste vor dem ersten echten Lauf

An einer **Kopie** der Site, mit einem echten Geschäftskonto und `bankbote.paypal.balance-check: report`:

1. Händler-ID in den Kontoeinstellungen von PayPal nachsehen und eintragen; der erste Lauf darf nicht mit „another account“ scheitern. Ohne Scope der Salden prüft das `account_number` der Umsatzsuche; nennt die Meldung dann `account_number` mit einer anderen Maske oder Länge als die Händler-ID (13 Zeichen), schreibt PayPal dort eine andere Nummer: nichts wird geliefert, bitte im Issue-Tracker melden, nur mit Maske und Länge.
2. Bankkonten und Sachkonten je Währung wie oben anlegen; der Bericht darf kein `has no company bank account with this account number` zeigen.
3. Einen Lauf über einen Monat mit bekannten Umsätzen machen und in ERPNext prüfen: je Zahlung eine Bruttozeile und eine Gebührenzeile mit richtigem Vorzeichen, Datum, Betrag und Referenz; eine Rückzahlung als eigene Zeile; nichts doppelt.
4. Einen zweiten Lauf machen: `delivered 0`.
5. Einen vorgemerkten Umsatz (etwa eine eCheck-Zahlung) beobachten, bis er gebucht ist: Er kommt genau einmal an.
6. `balance` je Konto ansehen. `matches` bestätigt die Annahme zu `total_balance`; `differs` ohne fehlenden Umsatz widerlegt sie, dann bei `report` bleiben und es melden. Ohne Scope der Salden steht hier immer `not checked`; dann die Umsätze eines Monats von Hand gegen den Saldo bei PayPal prüfen und auf den Hinweis `records in … have no account in bankbote.accounts` achten.
7. Log und Health-Ausgabe durchsehen: keine Namen, E-Mail-Adressen, Anschriften, Artikel, Beträge oder IDs von PayPal, die Händler-ID nur maskiert.
8. Einige Zeilen jeder Art in ERPNext lesen: Sagt die [Beschreibung](#beschreibung-einer-zeile), was die Zeile ist und auf welche Zahlung sie sich bezieht?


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
| **T-codes** | [developer.paypal.com/reports/reference/t-codes](https://developer.paypal.com/reports/reference/t-codes), Quelle der [Tabelle der T-Codes](#t-codes) |

## Hosts und TLS

- Live `https://api-m.paypal.com`, Sandbox `https://api-m.sandbox.paypal.com` (API requests, Anfang; Go live, „Use the PayPal production host“). Die Spezifikation nennt unter `servers` nur die Sandbox (Zeile 243).
- Der Client nimmt nur eine Adresse mit `https` ohne Benutzer, Pfad, Abfrage oder Fragment an; `http` gibt es nicht, auch nicht mit einer Option wie `allow-plain-http` der ERPNext-Ziele, denn PayPal ist nie im eigenen Netz. Er folgt keiner Weiterleitung, prüft den Namen des Zertifikats (der `HttpClient` des JDK mit dem übergebenen TLS-Kontext) und schickt Client-ID, Secret und Token nur an diese Adresse.
- Für PayPal sind die Zertifizierungsstellen des Systems richtig (`TlsContexts.system()`). `PayPalClient.isPayPalHost` erkennt die beiden Hosts von PayPal. Gedacht ist für die Konfiguration: eine andere Adresse als diese beiden nur zusammen mit eigenen Zertifizierungsstellen, wie es die Tests mit dem nachgebauten Server auf `127.0.0.1` brauchen. Die Regel gehört zur Prüfung der Konfiguration, die mit der Anbindung kommt.

## Anmeldung

- OAuth 2 mit Client Credentials: `POST /v1/oauth2/token`, HTTP Basic aus Client-ID und Secret, Inhalt `grant_type=client_credentials` als `application/x-www-form-urlencoded` (Authentication, „cURL“ und „Postman“).
- Die Antwort trägt `scope`, `access_token`, `token_type` (`Bearer`), `app_id`, `expires_in` in Sekunden und `nonce` (Authentication, „Sample response“). `scope` ist eine Liste von URIs, getrennt durch Leerzeichen (ebenda). Danach geht der Token als `Authorization: Bearer <token>` mit (Authentication, „Step result“; API requests, „Authorization“).
- „When your access token expires, call `/v1/oauth2/token` again“ (Authentication, „Step result“). PayPal bittet, Tokens zu speichern und wiederzuverwenden statt für jede Anfrage einen neuen zu holen (Rate limiting, „How to prepare for rate limiting“: „Cache OAuth 2.0 tokens“).
- Bankbote hält je Händler einen Token nur im Speicher und nutzt ihn bis fünf Minuten vor Ablauf von `expires_in`, solange er den Scope der Umsatzsuche trägt; einen Token ohne ihn behält Bankbote nicht (siehe [Scopes und die App bei PayPal](#scopes-und-die-app-bei-paypal)). Antwortet PayPal mit HTTP 401, holt Bankbote genau einmal einen neuen Token und wiederholt die Anfrage; lehnt PayPal auch den ab, endet der Abruf des Händlers. Auch der neue Token muss den Scope der Anfrage tragen. HTTP 401 mit `AUTHENTICATION_FAILURE` bedeutet „Missing or expired access token“ (Handle API responses, Tabelle „HTTP status codes and error handling“; Spezifikation, `error_401`, Zeile 712).
- Eine Antwort ohne lesbaren Token (kein `access_token` aus druckbaren Zeichen, `token_type` nicht `Bearer`, `expires_in` keine positive ganze Zahl, `scope` kein Text) wird abgelehnt.
- Falsche Zugangsdaten: HTTP 401 mit `{"error": "invalid_client", "error_description": "Client Authentication failed"}` (Responses, „Authorization errors“ und dessen Beispiel). Fehler der Anmeldung haben die Form `error`/`error_description`, alle anderen `name`/`message`/`debug_id`/`details` (Responses, „Examples“).

## Scopes und die App bei PayPal

| Scope | für | Bankbote | Beleg |
|---|---|---|---|
| `https://uri.paypal.com/services/reporting/search/read` | `GET /v1/reporting/transactions` | nötig | Spezifikation, Zeile 78 und `securitySchemes` Zeile 255 |
| `https://uri.paypal.com/services/reporting/balances/read` | `GET /v1/reporting/balances` | optional | Spezifikation, Zeile 125 und Zeile 256 |

Fehlt der erste Scope im Token, liest Bankbote keine Umsätze des Händlers und meldet, dass der App der Scope fehlt; die Konten des Händlers stehen als nicht gelesen im Bericht. Fehlt der zweite, liest Bankbote keine Salden, prüft die Händler-ID an `account_number` der Umsatzsuche (siehe [Die Händler-ID ohne Salden](#die-händler-id-ohne-salden)), gleicht den Saldo nicht ab (`not checked`, siehe [Abgleich des Saldos](#abgleich-des-saldos)) und kennt nur die Währungen unter `bankbote.accounts`. Mit beiden Scopes bleibt alles wie in den Abschnitten über Salden beschrieben. HTTP 403 `NOT_AUTHORIZED` bedeutet laut PayPal unter anderem „the client does not have the correct OAuth 2.0 scope“ (Responses, „Authorization errors“).

Bankbote prüft den Scope am Feld `scope` der Antwort auf die Anfrage nach dem Token, bevor es den Endpunkt aufruft; ob die Salden gelesen werden, entscheidet derselbe Token zu Beginn jedes Laufs. Erneuert PayPal den Token während der Prüfung der Salden (HTTP 401) und fehlt dem neuen der Scope der Salden, liest der Lauf über die Umsatzsuche weiter. Die Meldung über einen fehlenden Scope nennt jeden der beiden Scopes, der dem Token fehlt, und sagt, welchen der beiden er hat; andere Scopes des Tokens nennt sie nicht, denn die Liste kann beliebig sein:

```text
the PayPal app of merchant AB…MN lacks the scope https://uri.paypal.com/services/reporting/search/read, which reading the transactions needs (it has https://uri.paypal.com/services/reporting/balances/read)
the PayPal app of merchant AB…MN lacks the scopes https://uri.paypal.com/services/reporting/balances/read, which reading the balances and checking the account id need, and https://uri.paypal.com/services/reporting/search/read, which reading the transactions needs
```

Einen Token ohne den Scope der Umsatzsuche verwirft Bankbote sofort und schickt ihn nicht an den Endpunkt; der nächste Aufruf fragt PayPal nach einem neuen. Wer die App bei PayPal korrigiert hat, muss deshalb weder auf den Ablauf des Tokens warten noch den Dienst neu starten: Schon die einmalige Wiederholung des gescheiterten Laufs oder der nächste Lauf holt einen neuen Token. Eine Schleife gibt es nicht; innerhalb eines Aufrufs fragt Bankbote deswegen nicht erneut, und je Lauf und Händler entsteht deswegen höchstens eine Anfrage nach einem Token. Ein Token mit dem Scope der Umsatzsuche wird wie oben bis fünf Minuten vor Ablauf genutzt, auch wenn ihm der optionale Scope der Salden fehlt: Für einen optionalen Scope fragt Bankbote PayPal nie zusätzlich. Bekommt die App den Scope der Salden später, sieht Bankbote das mit dem nächsten Token, also nach der normalen Erneuerung fünf Minuten vor Ablauf von `expires_in` oder nach einem Neustart des Dienstes; bis dahin prüft es weiter über die Umsatzsuche. `PayPalClient.scopes()` behält einen Token ohne den Scope der Umsatzsuche ebenfalls nicht.

**Nicht bekannt:** Ob PayPal selbst Tokens zwischenspeichert und nach einer Änderung der App bis zum Ablauf des alten Tokens denselben Token oder einen mit den alten Scopes ausgibt, steht in keiner der gelesenen Unterlagen. Tut PayPal das, kann Bankbote die Wartezeit nicht verkürzen; der Lauf scheitert dann weiter mit derselben Meldung, bis PayPal einen Token mit dem Scope ausgibt.

Eine App anlegen (Get started, „1. Get client ID and client secret“; Go live, „Manage REST API apps“):

1. Im Developer Dashboard von PayPal mit dem Geschäftskonto anmelden.
2. **Apps & Credentials** wählen, mit dem Schalter **Sandbox**/**Live** die Umgebung wählen.
3. Unter **REST API apps** mit **Create App** eine eigene App nur für Bankbote anlegen.
4. Client-ID und Secret der App kopieren; Bankbote liest sie später aus Dateien.

**Nicht geprüft:** In welchen Einstellungen der App die Funktion „Transaction Search“ eingeschaltet wird und welche anderen Funktionen sich dort abwählen lassen, steht in keiner der gelesenen Unterlagen; die Seiten sagen nur, dass sich die Einstellungen der App ändern lassen („Modify your app settings“, Go live). Ob der Token einer neuen App die beiden Scopes schon trägt, zeigt Bankbote mit `PayPalClient.scopes()`.

**Beobachtung, keine Regel von PayPal:** In einer ersten echten Einrichtung mit einem Geschäftskonto am 29.11.2026 bot die Liste der Funktionen einer Live-App im Developer Dashboard unter den Zusatzdiensten „Transaction search“ an und nichts für Salden; mit eingeschalteter „Transaction search“ fehlte dem Token weiter der Scope der Salden. Ob und wann eine gewöhnliche App diesen Scope bekommt, sagen PayPals Unterlagen nicht. Deshalb ist er optional.

Die App sollte nichts dürfen, was Bankbote nicht braucht; Bankbote ruft nur die beiden lesenden Endpunkte auf.

## Umsätze lesen

`GET /v1/reporting/transactions` (Spezifikation, Zeilen 19–80) mit diesen Parametern:

| Parameter | Wert | Beleg |
|---|---|---|
| `start_date`, `end_date` | RFC 3339 in UTC mit Sekunden, z. B. `2026-11-09T00:00:00Z`; Pflicht; höchstens 31 Tage auseinander | Zeilen 1870–1896, „The maximum supported range is 31 days“ Zeile 1890 |
| `fields` | `all` | Zeilen 1921–1963, Vorgabe `transaction_info`; „To include all fields in the response, specify `fields=all`“ Zeilen 1927–1928 |
| `page_size` | `500`, das Höchste | Zeilen 1975–1985 |
| `page` | ab `1` | Zeilen 1986–1996, `minimum: 1` |

Bankbote schickt `balance_affecting_records_only` nicht mit; die Vorgabe `Y` liefert nur Umsätze, die den Saldo ändern (Zeilen 1964–1974). Auch `transaction_currency` bleibt weg: Ein Händler wird einmal je Lauf in allen Währungen gelesen. Jede Anfrage trägt `PayPal-Enforce-ISO8601-Format: true` (Zeilen 1798–1809), damit PayPal Zeiten im Format der Spezifikation schreibt.

`fields`: Ohne den Parameter kommt nur `transaction_info` (Zeile 1926). Bankbote fragt `all`, damit eine Zeile so viel sagt, wie PayPal weiß: dazu `payer_info` (Zeilen 1326–1372), `shipping_info` (Zeilen 1457–1479), `cart_info` (Zeilen 476–493), `store_info` (Zeilen 1480–1497), `auction_info` (Zeilen 366–392) und `incentive_info` (Zeilen 1073–1079), alle Teile von `transaction_detail` (Zeilen 1514–1539). `incentive_info` liest Bankbote nicht. Bis 0.5.1 fragte es `transaction_info,payer_info`.

Was `all` laut Spezifikation ändert: Der Parameter sagt nur, welche Teile in der Antwort stehen (Zeilen 1921–1963). `page_size` zählt Einträge von `transaction_details` (Zeilen 1975–1985: „The number of items to return“; höchstens 500 je Seite, Zeilen 1540–1546), nicht ihre Größe; `RESULTSET_TOO_LARGE` spricht von „more items than the maximum limit“ (Zeilen 2061–2065) und nennt `fields` nicht. Dass mehr Teile die Grenze früher erreichen, steht nirgends; Bankbote halbiert wie bisher. Jede Antwort wird größer; Bankbote liest höchstens 32 MiB je Antwort (`PayPalClient.DEFAULT_MAX_BYTES`), eine größere ist ein Fehler dieses Händlers. `ending_balance` ist laut Spezifikation leer, sobald ein optionaler Parameter wie `fields` mitgeht (Zeilen 22–25 und 1704–1708); das galt schon bis 0.5.1, und Bankbote liest es nicht. In einem echten Konto trug am 29.11.2026 jeder Datensatz `ending_balance` und `available_balance`, mit `fields=all` wie mit `fields=transaction_info`; Bankbote nutzt beides weiter nicht.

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

Nur für die [Beschreibung](#beschreibung-einer-zeile) liest Bankbote in `PayPalDetails` und `PayPalItem`. „Text“ heißt: jeder JSON-String, bereinigt wie jede Zeile, ohne Muster und Länge der Spezifikation; was kein String ist, fällt weg. Was nicht passt, macht den Datensatz nie unlesbar:

| Feld bei PayPal | in Bankbote | Prüfung |
|---|---|---|
| `payer_info.email_address` (Zeile 1337, Schema `email_address` Zeilen 671–683) | `email` | Text |
| `payer_info.country_code` (Zeile 1360), `payer_info.address` (Zeile 1370, Schema `address` Zeilen 322–365: `line1`, `line2`, `city`, `state`, `country_code`, `postal_code`) | `payerPlace` | Text; `country_code` streng nach `^([A-Z]{2}\|C2)$` (Schema `country_code`, Zeilen 533–545) |
| `shipping_info.name`, `method`, `address` (Zeilen 1462, 1468, 1474) | `shippingName`, `shippingMethod`, `shippingPlace` | Text; Anschrift wie oben |
| `sales_tax_amount`, `shipping_amount`, `shipping_discount_amount`, `shipping_tax_amount`, `discount_amount`, `insurance_amount`, `tip_amount`, `other_amount` (Zeilen 1630–1657) | `amounts` | Betrag wie unten, mit eigener Währung; 0 fällt weg; nie Teil von `deposit` oder `withdrawal` |
| `payment_method_type` (Zeile 1756) | `paymentMethodType` | Text |
| `instrument_type`, `instrument_sub_type` (Zeilen 1767, 1779) | `instrumentType`, `instrumentSubType` | Text (siehe [Ungereimtheiten](#ungereimtheiten-in-paypals-unterlagen)) |
| `bank_reference_id` (Zeile 1697): „The bank provides this value for an ACH transaction.“ | `bankReferenceId` | Text; in einem echten Konto 23 von 23 Werten nach `^[a-zA-Z0-9_]*$` |
| `cart_info.paypal_invoice_id` (Zeile 488) | `paypalInvoiceId` | Text |
| `cart_info.item_details[]` (Zeile 481, Schema `item_detail` Zeilen 1080–1164): `item_name` (1091), `item_quantity` (1110), `item_code` (1085), `item_description` (1097), `invoice_number` (1156) | `items` | Text; ein Artikel ohne Namen fällt weg. Die Menge steht vor dem Namen nur, wenn sie eine Zahl nach `^[0-9]{1,9}([.][0-9]{1,9})?$` und nicht 1 ist. Beträge eines Artikels liest Bankbote nicht |
| `store_info.store_id`, `terminal_id` (Zeilen 1485, 1491) | `storeId`, `terminalId` | Text |
| `auction_info.auction_site`, `auction_buyer_id`, `auction_closing_date` (Zeilen 371, 383, 390) | `auctionSite`, `auctionBuyerId`, `auctionClosing` | Text; Zeit streng wie unten |

`paypal_reference_id` steht bereinigt in der Beschreibung, wenn sie nicht leer und nicht die eigene `transaction_id` ist. In der Lesung nachgeschlagen wird sie nur, wenn sie dem Muster `^[a-zA-Z0-9_-]*$` mit 1 bis 24 Zeichen folgt (Zeilen 1565–1571); eine andere ID steht ohne Zusatz da. `paypal_reference_id_type` steht nur, wenn er einer von `ODR`, `TXN`, `SUB`, `PAP` ist (Zeilen 1572–1599); sonst bleibt die ID allein.

### T-Codes

`PayPalEventCodes` hält 159 T-Codes mit PayPals englischer Beschreibung, wörtlich von der Seite T-codes übernommen, abgerufen am 29.11.2026 von https://developer.paypal.com/reports/reference/t-codes. Die Seite ordnet die Codes nach Kategorien („Authorizations“, „Chargeback“, „Deposits and credits“ und weiteren), nicht nach den zwei Ziffern der Gruppe („a 2-digit general accounting event group“); einen Namen für eine Gruppe wie `T11nn` nennt sie nicht. Ein Code, der nicht in der Tabelle steht, bekommt deshalb keinen Namen und wird wie jeder andere geliefert. `PayPalEventCodesTest` prüft die Form jedes Eintrags und dass dieser Absatz Quelle, Datum und Größe der Tabelle nennt. Zum Erneuern die Zeilen der Seite neu übernehmen und `PayPalEventCodes.RETRIEVED` und das Datum hier ändern. In einem echten Konto kamen am 29.11.2026 `T0003`, `T0006`, `T0200`, `T0300`, `T0500`, `T0801`, `T1105` und `T1501` vor; alle stehen in der Tabelle.

`ending_balance` und `available_balance` eines Umsatzes liest Bankbote nicht; `ending_balance` ist leer, sobald ein optionaler Parameter wie `fields` mitgeht (Zeilen 22–25 und 1704–1708).

### Werte

- **Beträge** sind ein Objekt `money` aus `currency_code` und `value` (Zeilen 1233–1253). `value` ist Text nach `^((-?[0-9]+)|(-?([0-9]+)?[.][0-9]+))$`, höchstens 32 Zeichen; Bankbote liest ihn als `BigDecimal` genau auf die Nachkommastellen der Währung und lehnt einen Wert mit mehr Stellen ab, statt zu runden. Die Nachkommastellen kommen aus ISO 4217, außer für die drei Währungen, die PayPal ohne Nachkommastellen führt: HUF, JPY und TWD (Currency codes, Tabelle). Eine Währung ohne feste Nachkommastellen oder ohne ISO-Code wird abgelehnt.
- **Zeiten** sind `date_time` nach RFC 3339 mit Sekunden und Versatz (Zeilen 614–624), etwa `2026-11-20T10:15:30Z` oder `2026-11-20T02:15:30-08:00`. Ein Versatz ohne Doppelpunkt wie `+0000`, Zeiten ohne Sekunden oder ohne Versatz und ungültige Tage werden abgelehnt. Welches Format PayPal ohne `PayPal-Enforce-ISO8601-Format: true` schreibt, sagt die Spezifikation nicht („the new date time format“, Zeilen 1801–1806).
- Ein Umsatz, der sich so nicht lesen lässt, wird nie geliefert, sondern als unlesbar mit dem Namen des Felds gezählt, nie mit seinem Inhalt.

## Salden lesen

`GET /v1/reporting/balances` (Zeilen 81–127) mit optional `as_of_time` (Zeilen 1997–2006; ohne ihn „the last refreshed balance“). `currency_code` schickt Bankbote nicht. Die Antwort `balances_response` (Zeilen 457–475) trägt `account_id` (Schema `account_id`, Zeilen 267–276: „The PayPal payer ID“, `^[2-9A-HJ-NP-Z]{13}$`), `as_of_time`, `last_refresh_time` und `balances`, je Währung `balance_detail` (Zeilen 393–421) mit `currency`, `primary`, `total_balance` (Pflicht, „the sum of all the other balances“), `available_balance` und `withheld_balance`. Bankbote lehnt eine Antwort ab, in der ein Saldo eine andere Währung trägt als sein Eintrag oder zwei Einträge dieselbe Währung nennen.

`PayPalClient.verifiedBalances()` vergleicht `account_id` mit der konfigurierten Händler-ID und schlägt bei einem Unterschied geschlossen fehl, damit eine vertauschte Datei mit Zugangsdaten nie das PayPal eines Unternehmens in das ERPNext eines anderen liefert. Das gilt, wenn der Token den Scope der Salden trägt; `account_number` der Umsatzsuche liest Bankbote dann nicht.

### Die Händler-ID ohne Salden

Ohne den Scope der Salden prüft `PayPalClient.verifiedTransactions()` die Händler-ID an `account_number` der Antwort `search_response` der Umsatzsuche („The merchant account number“, Text aus 1 bis 255 Zeichen nach `^[a-zA-Z0-9]*$`, Spezifikation, Zeilen 1423–1428). Die Regel:

- Jede Antwort des ganzen Zeitraums zählt: jede Seite jedes Stücks, auch jede Hälfte eines Stücks nach `RESULTSET_TOO_LARGE` und eine Antwort ohne Umsätze.
- `account_number` jeder Antwort muss genau gleich der konfigurierten Händler-ID sein, wie `account_id` der Salden; alle Antworten müssen dieselbe nennen.
- Erst wenn der ganze Zeitraum gelesen und geprüft ist, gibt der Client die Umsätze heraus; vorher erreicht kein Umsatz des Händlers die Lieferung. Scheitert die Prüfung, liefert Bankbote keinen Umsatz dieses Händlers, in keiner Währung.
- Ein Wert, der nicht der Spezifikation folgt, ist eine unlesbare Antwort (`answered with an account_number that is not as specified`).

Die Meldungen:

```text
PayPal for merchant AB…MN named no account_number in the transaction search, and the app lacks the scope https://uri.paypal.com/services/reporting/balances/read to check the account id through the balances
PayPal for merchant AB…MN answered the transaction search for another account than the configured merchant (account_number CD…MN, 13 characters); the client id and secret belong to another PayPal account, or PayPal writes another number than the merchant id there
PayPal for merchant AB…MN named 2 different account numbers in the transaction search of one range
```

Die erste kommt auch, wenn gar keine Antwort gelesen wurde. Die zweite zeigt vom Wert nur die ersten und letzten zwei Zeichen (wie bei der Händler-ID; unter vier Zeichen nur `…`) und seine Länge, nie den ganzen Wert: So ist zu sehen, ob PayPal dort eine andere Art Nummer schreibt. Beginnt ein Fenster erst jetzt, liest die Quelle nichts und prüft nichts; geliefert wird dann auch nichts.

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

`connector/src/test/java/com/encircle360/oss/bankbote/testing/FakePayPal.java` beantwortet Token, Umsätze und Salden über HTTPS mit eigenem Zertifikat für `127.0.0.1`, mit den Feldnamen und der Verschachtelung der Spezifikation; sein Kommentar nennt je Antwort das Dokument und den Abschnitt. Er lehnt ab, was PayPal dokumentiert ablehnt: einen Zeitraum über 31 Tage, `page_size` außerhalb von 1 bis 500, `page` unter 1, Zeiten außerhalb von RFC 3339, einen Beginn vor drei Jahren, einen fehlenden, unbekannten oder abgelaufenen Token, einen Token ohne den Scope des Endpunkts, eine andere Grant-Art und falsche Zugangsdaten. `account_number` seiner Suchantworten ist die `account_id` seiner Salden oder, auf Wunsch, je Antwort ein anderer Wert oder keiner. Er spielt nach: Seiten, `RESULTSET_TOO_LARGE` ab einer Zahl von Umsätzen je Zeitraum, HTTP 429 mit und ohne `Retry-After`, einen abgelaufenen Token, Umsätze, die sich zwischen zwei Seiten verschieben, einen Statuswechsel zwischen zwei Abrufen, eine fremde `account_id`, fehlende Scopes, mehrere Währungen, Gebühren mit beiden Vorzeichen, Filtern nach Beginn oder nach letzter Änderung und die Grenze von drei Jahren. Gegen die Spezifikation ist er von Hand geprüft, ohne Validator.

## Ungereimtheiten in PayPals Unterlagen

- Die Spezifikation nennt als `tokenUrl` `/api/oauth-proxy` (Zeile 253); die Seite Authentication und alle Beispiele nennen `/v1/oauth2/token`. Bankbote nimmt `/v1/oauth2/token`.
- `page` heißt im Parameter „zero-relative start index“, hat aber `minimum: 1` und das Beispiel `page=1` für die ersten Einträge (Zeilen 1986–1996); in der Antwort heißt `page` „A zero-relative index of transactions“ mit `minimum: 0` (Zeilen 1438–1442). Bankbote beginnt bei 1.
- Die Seite Rate limiting guidelines nennt „429 Unprocessable Entity“, die Seite Responses „429 Too Many Requests“.
- `RESULTSET_TOO_LARGE` rät zu weiteren Parametern, nicht ausdrücklich zu einem kürzeren Zeitraum; welcher HTTP-Status dazu gehört, steht nirgends.
- `instrument_type` hat das Muster `^[a-zA-Z0-9-]*$`, die Beschreibung sagt aber „The pattern is not provided because the value is defined by an external party“ und nennt Beispiele mit Leerzeichen wie „Credit Card“ (Zeilen 1767–1778).
- Die Texte von Artikeln, Versand, Laden, Auktion, Betreff, Notiz und Rechnungsnummer haben das Muster `^[a-zA-Z0-9_'\-., ":;\!?]*$`, das keine Umlaute, Klammern, Schrägstriche und keine Buchstaben außerhalb von ASCII erlaubt. Ein echtes Konto schrieb am 29.11.2026 all das; Bankbote zeigt solche Texte deshalb und prüft für sie kein Muster.
- Das Muster von `date_time` erlaubt als Trenner `T`, `t` oder ein Komma (`[T,t]`, Zeile 624); RFC 3339 kennt nur `T` und `t`. Bankbote nimmt nur diese beiden an.
- Für `ending_balance` steht die Leere bei optionalen Parametern in der Spezifikation (Zeilen 22–25, 1706–1708), für `available_balance` nicht.

## Nicht gegen ein echtes PayPal-Konto geprüft

Jede dieser Annahmen hat einen Test, dessen Name sie nennt (`PayPalClientTest`, für die Quelle `PayPalSourceTest`):

- Ein Umsatz, der von `P` auf `S` wechselt, behält `transaction_id` und `transaction_initiation_date`.
- Eine Rückzahlung, Rückbuchung, Rückforderung, ein Einbehalt, eine Freigabe und jeder Teil einer Währungsumrechnung ist ein eigener Umsatz; das Original einer vollen Rückzahlung wird `V` und war eine echte Bewegung.
- Eine berechnete Gebühr ist in `fee_amount` negativ und in der Währung des Umsatzes; eine erstattete positiv.
- `account_id` der Salden ist die Händler-ID (Payer-ID), die PayPal in den Kontoeinstellungen zeigt.
- `account_number` der Umsatzsuche ist dieselbe Händler-ID, die PayPal in den Kontoeinstellungen zeigt, und steht in jeder Antwort (`PayPalClientTest.theAccountNumberOfTheSearchIsAssumedToBeTheMerchantIdOfTheAccountSettings`). Ohne Scope der Salden hängt die Prüfung der Zugangsdaten daran; schreibt PayPal dort eine andere Nummer, liefert der Händler nichts.
- Nach welchem Datum `start_date` und `end_date` filtern, ist unbekannt; Bankbote fragt einen Tag mehr an beiden Enden ab, filtert selbst nach dem Beginn und zählt den Rest.
- Ob die Summe der Umsätze zu `total_balance` oder `available_balance` passt, ist unbekannt; der [Abgleich](#abgleich-des-saldos) vergleicht mit `total_balance`.
- Welche der Felder der [Beschreibung](#beschreibung-einer-zeile) PayPal bei welcher Art Datensatz füllt, ist nur für die Arten bekannt, die ein echtes Konto am 29.11.2026 zeigte, und nur nach Form und Anzahl, nicht nach Inhalt; dass Texte sich nicht an die Muster der Spezifikation halten, zeigte dasselbe Konto (siehe [Beschreibung einer Zeile](#beschreibung-einer-zeile)). Ob die Beträge von Steuer, Versand und Rabatt das Vorzeichen des Bruttobetrags tragen, ist unbekannt. Nichts davon ändert, was geliefert wird (`PayPalDescriptionTest`, `PayPalSourceTest`).
- `paypal_reference_id` einer Einzahlung (`T0300`), Umrechnung (`T0200`) oder Freigabe (`T1105`) zeigt auf den Datensatz, den sie deckt, umrechnet oder freigibt; so war es in einem echten Konto am 29.11.2026, als Regel steht es in PayPals Unterlagen nicht (`PayPalSourceTest.aBankDepositNamesItsBankReferenceAndThePaymentOfTheSameReadingItFunds`, `PayPalSourceTest.aReleasedHoldNamesTheHoldItReleases`).

Dazu nimmt die Quelle an:

- `GET /v1/reporting/balances` mit `as_of_time` gibt den Saldo zu diesem Zeitpunkt, und jeder Umsatz, der vorher begann, ist darin enthalten; sonst weicht der Abgleich ab (`PayPalSourceTest.theBalanceCheckComparesWithTheTotalBalanceAndMatchesWhenTheBookedRowsExplainIt`).
- Ein vorgemerkter oder abgelehnter Umsatz ist nicht in `total_balance` enthalten.
- Jeder Umsatz trägt eine Währung, die zu genau einem Konto des Händlers gehört; Brutto und Gebühr sind in derselben Währung (der Client lehnt sonst ab).
- Die Händler-ID der Konfiguration ist dieselbe, die PayPal als `account_id` der Salden schreibt (`PayPalSourceTest.theAccountIdOfTheBalancesIsTheMerchantIdAndAnotherFailsTheMerchantClosed`).

Dazu nimmt der Client an:

- Mit `PayPal-Enforce-ISO8601-Format: true` schreibt PayPal jede Zeit als RFC 3339 mit Doppelpunkt im Versatz; sonst wären alle Umsätze unlesbar und würden nicht geliefert.
- 31 Tage heißt 31 × 24 Stunden zwischen `start_date` und `end_date`; ein Zeitraum von genau 31 Tagen wird angenommen.
- Die Grenze von drei Jahren gilt ab jetzt, gerechnet in UTC; ein Tag Abstand fängt Unterschiede ab.
- `RESULTSET_TOO_LARGE` kommt als HTTP 4xx mit dem Namen in `name` oder in `details[].issue`.
- `total_pages` zählt die Seiten zur angefragten `page_size`, und `page` beginnt bei 1.
- HTTP 429 trägt `Retry-After`.
- Ein Token trägt den Scope der Umsatzsuche, wenn die App die Funktion „Transaction search“ hat. Den Scope der Salden trug er in der ersten echten Einrichtung auch dann nicht (siehe [Scopes und die App bei PayPal](#scopes-und-die-app-bei-paypal)); er ist deshalb optional.
