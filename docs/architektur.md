# Architektur

Bankbote ist ein kleiner Spring-Boot-Dienst in Java 25, gebaut als natives Image mit GraalVM. Er hat keine Datenbank und keinen eigenen Zustand außer dem Bericht des letzten Laufs: Was schon geliefert ist, weiß ERPNext.

## Bausteine

| Paket | Aufgabe |
|---|---|
| `account` | `AccountKey`: was ein Konto kennzeichnet, mit kanonischer und maskierter Form und dem Feld des Bankkontos in ERPNext, das ihn hält; `Iban`: prüft eine IBAN nach ISO 13616 (mod 97), normalisiert sie und zeigt sie in `toString()` nur maskiert, etwa `DE17…0001`; `AccountNumber`: eine Kontonummer, die keine IBAN ist, siehe [Kontoschlüssel](#kontoschlüssel) |
| `secret` | `Secret`: liest ein Geheimnis aus einer Datei mit einer Zeile; `toString()` zeigt nie den Wert |
| `tls` | `TlsContexts`: der Kontext mit genau einem gepinnten Zertifikat für den Hibiscus Server, der mit eigenen Zertifizierungsstellen und der des Systems für ERPNext |
| `net` | `Failures`: beschreibt eine gescheiterte Verbindung mit Klasse und Meldung, ohne Inhalte |
| `source` | die Schnittstelle `TransactionSource` mit `SourceAccount`, `SourceTransaction`, `SourceIdentity` und `SourceEntries`, unabhängig von Hibiscus |
| `paypal` | `PayPalClient` liest Token, Umsatzsuche und Salden der Reporting-API je Händler, `PayPalValues` Beträge, Zeiten und Felder, `PayPalDetails` die Angaben nur für die Beschreibung, `PayPalDescription` die Beschreibung einer Zeile mit den Namen aus `PayPalEventCodes`, `PayPalSource` macht daraus je Händler ein Konto je Währung mit Brutto- und Gebührenzeilen und gleicht den Saldo ab, siehe [PayPal](paypal.md) |
| `hibiscus` | `HibiscusClient` liest die JSON-Beans, `HibiscusSource` macht daraus Konten und Umsätze, `HibiscusValues` liest Beträge, Daten, Flags und Referenzen, siehe [Hibiscus Server](hibiscus.md) |
| `statements` | `StatementSource` mit `StatementDirectory`: liest die Kontoauszüge, die Hibiscus als Dateien ablegt, je Konto aus dem Ordner mit seiner IBAN, ohne symbolischen Links zu folgen; `Statement`, `StatementScan`, `UnmappedDirectory` |
| `erpnext` | `ErpNextClient`: ein Client je Ziel für die REST-API mit dem Schlüssel dieses Ziels, ohne Weiterleitungen; `BankTransactionDocument`, `AttachedFile` und die Antworten |
| `delivery` | `Delivery` führt einen Lauf über alle Quellen aus (`Delivery.Source`: Quelle mit Namen), `BankTransactionMapper` bildet die Felder, `RunCoordinator` sorgt für einen Lauf zur Zeit, `ScheduledRuns` für Start und Zeitplan, `RunReportLog` und die Berichte (`RunReport`, `SourceReport`, `TargetReport`, `AccountReport`, `UnmappedAccount`) für die Zusammenfassung |
| `config` | `BankboteProperties`, `ConfigurationCheck` mit allen Regeln, `BankboteConfiguration` baut daraus den Dienst, `InvalidConfigurationFailureAnalyzer` zeigt die Fehler beim Start |
| `web` | `TriggerController` mit `POST /notify` und `POST /run`, `DeliveryHealthIndicator` für den Health-Endpunkt, `ProbePort` für den optionalen Probe-Port, der nur Liveness und Readiness beantwortet |

## Quellen

Ein Lauf liest eine Liste von Quellen, jede unter einem kurzen Namen für Berichte und Log; der Hibiscus Server heißt `hibiscus`, jeder PayPal-Händler `paypal-` und seine maskierte ID, etwa `paypal-AB…MN`. `BankboteConfiguration` baut den Hibiscus Server, wenn `bankbote.hibiscus` gesetzt ist, und je Händler unter `bankbote.paypal.merchants` eine `PayPalSource`; weitere Quellen nimmt es als Beans vom Typ `Delivery.Source` aus dem Kontext, dahinter.

**Die PayPal-Quelle:** `accounts()` beginnt einen Lauf: Salden lesen und prüfen, dass `account_id` die Händler-ID ist, sonst scheitert der Händler geschlossen; dann ein Konto `PAYPAL:<HÄNDLER-ID>:<WÄHRUNG>` je Währung mit Saldo und je zugeordneter Währung. Die Salden fragt sie an, gleich welche Scopes der Token nennt; verweigert PayPal sie mit HTTP 403 `NOT_AUTHORIZED`, was sich der Client bis zum nächsten Token merkt, gibt es nur die zugeordneten Währungen, und die Lesung des Fensters prüft an `account_number` jeder Antwort der Umsatzsuche, dass sie zur Händler-ID gehört, bevor sie einen Umsatz herausgibt ([PayPal](paypal.md#die-händler-id-ohne-salden)); der Saldo bleibt `not checked`. Das erste Konto, das Umsätze will, liest das ganze Fenster des Händlers in allen Währungen; die anderen nehmen ihren Teil davon, nach der Währung des Betrags. Der nächste Aufruf von `accounts()`, also der nächste Lauf und auch dessen Wiederholung, liest neu. Jeder Datensatz mit `S` oder `V` wird eine Bruttozeile und, mit Gebühr, eine Gebührenzeile, beide mit `SourceIdentity` (UTC-Tag des Beginns, `transaction_id`, Teil `m` oder `f`); `P` wird vorgemerkt, `D` gezählt, ein anderer Status ist unlesbar. `PayPalHolds` paart einen Einbehalt (`P`) mit seiner Freigabe (`S` oder `V`, Verweis über `paypal_reference_id` vom Typ `TXN`, Betrag hebt ihn genau auf); beide werden nicht geliefert, und eine Freigabe, die sich keinem Einbehalt zuordnen lässt, ist unlesbar. Für Verweise, die die Lesung nicht auflöst, liest die Quelle einmal je Lauf die 29 Tage vor dem Fenster, nur dafür ([PayPal](paypal.md#einbehalte-und-ihre-freigaben)). Die `id` einer Zeile ist ihre Stelle in der Lesung, nie PayPals ID. Was die Quelle über ein Konto sagt (`SourceDetails`: abgelehnt, Einbehalte, Freigaben, ungeklärte Freigaben, außerhalb des Fensters, Abgleich des Saldos; Bedeutung der Zähler in [Betrieb](betrieb.md#paypal)), steht in Bericht, Log und Health; Hinweise zum Zeitraum (`TransactionSource.notes`) bei der Quelle. Felder und Abgleich: [PayPal](paypal.md#felder-in-erpnext).

Eine weitere Quelle implementiert `TransactionSource` und hält deren Regeln: Konten mit IBAN oder Kontonummer (`SourceAccount.withNumber`) und Währung; Umsätze mit Buchungstag, Valuta, exaktem Betrag, Verwendungszweck, Gegenkonto, der Transaktions-ID der Bank, wenn es eine gibt, und dem Kennzeichen „vorgemerkt“; was sich nicht sicher lesen lässt, als `Unreadable`. Für die Kennung gibt es zwei Wege:

- **Kennung aus Bankreferenz oder Inhalt** (Arten `r` und `c`), nur für Konten mit IBAN: IDs, die nach ihrem Zahlenwert in der Reihenfolge stehen, in der die Quelle die Umsätze bekam, und jeder gebuchte Umsatz eines Tages vollständig, denn davon hängt die laufende Nummer ab.
- **Der Umsatz kennzeichnet sich selbst** (Art `p`, `SourceIdentity`): Die Quelle gibt jedem Datensatz eine eigene, stabile ID, einen Tag, der sich nie ändert, und eine Markierung für den Teil des Datensatzes. Dann braucht Bankbote weder vollständige Tage noch eine feste Reihenfolge, siehe [Art `p`](#art-p-der-umsatz-kennzeichnet-sich-selbst). Ein Konto ohne IBAN nimmt nur solche Umsätze; die ID der Quelle erscheint nirgends, auch nicht als `id` des Umsatzes, denn die steht im Log.

`TransactionSource.mayHold` sagt, welche Kontoschlüssel von einer Quelle kommen können; der Hibiscus Server hält nur Konten mit IBAN, die Vorgabe ist jeder Schlüssel. Der Rest von Bankbote bleibt, wie er ist; die `transaction_id` hängt nicht von der Quelle ab, siehe [Die Kennung](#die-kennung-transaction_id).

### Fehler einer Quelle

Eine Quelle, die ihre Konten nicht nennen kann, lässt nur die zugeordneten Konten scheitern, die sie halten kann (`mayHold`): Bankbote kann dann nicht ausschließen, dass sie eines davon ebenfalls hält. Die Konten der anderen Quellen gehen im selben Lauf durch. Kann keine Quelle gelesen werden, endet der Lauf, ohne ein Ziel zu fragen. `RunReport.sourceError` ist dann gesetzt, wenn mindestens eine Quelle nicht gelesen werden konnte: mit einer Quelle deren Meldung wie bisher, mit mehreren jede mit ihrem Namen, etwa `wallet: … cannot be reached: ConnectException`. Ein solcher Lauf ist nicht erfolgreich, wird einmal wiederholt und hält ein Nachholen offen, siehe [Ein Lauf](#ein-lauf).

**Ein Konto in zwei Quellen** wird von keiner geliefert: Bietet mehr als eine Quelle ein Konto mit demselben Schlüssel an, scheitert das Konto mit `the sources hibiscus and … each have an account with this IBAN`, und Bankbote liest von keiner seine Umsätze. Welche der beiden recht hat, kann Bankbote nicht entscheiden, und zweimal liefern darf es nicht.

### Kontoschlüssel

Ein Konto ist an seinem Schlüssel (`AccountKey`) zu erkennen, in der Quelle, in der Zuordnung zu einem Ziel (`Route`) und in ERPNext. Jeder Schlüssel hat eine kanonische Form für Anfragen an ERPNext und für die Kennung, eine maskierte Form für Log, Berichte und Health-Ausgabe und eine Art, die das Feld des Bankkontos in ERPNext nennt:

| Art | Schlüssel | kanonisch | maskiert | Feld in ERPNext |
|---|---|---|---|---|
| IBAN | `Iban` | Großbuchstaben, ohne Leerzeichen, Prüfziffer nach ISO 13616 | Land, Prüfziffer und die letzten vier Zeichen: `DE17…0001` | `iban` |
| Kontonummer | `AccountNumber` | Großbuchstaben, ohne Leerraum; Abschnitte aus `A`–`Z` und Ziffern, getrennt durch `:`; höchstens 30 Zeichen, die Länge von `bank_account_no` in ERPNext 16 | siehe unten | `bank_account_no` |

**Maske einer Kontonummer:** Von mehreren Abschnitten bleibt der erste, er nennt die Art des Kontos; von drei und mehr bleibt auch der letzte, etwa eine Währung. Was dazwischen steht, ist die Nummer: Sie zeigt ihre ersten und letzten zwei Zeichen, `WALLET:ABCDEFGHJKLMN:EUR` wird `WALLET:AB…MN:EUR`, eine Nummer unter acht Zeichen nur `…`. Eine Kontonummer aus einem Abschnitt ist ganz Nummer, `1234567890` wird `12…90`.

Gesucht wird in ERPNext das eine Bankkonto des Unternehmens (`is_company_account = 1`), das den Schlüssel in seinem Feld hält: eine IBAN im Feld `iban`, verglichen als IBAN, eine Kontonummer im Feld `bank_account_no`, verglichen in Großbuchstaben und ohne Leerraum. Ein Feld vertritt nie das andere. Gibt es keines oder mehrere, bekommt das Konto nichts, und der Bericht nennt es. `bank_account_no` ist in ERPNext 16 ein Feld vom Typ Data mit 30 Zeichen, nicht eindeutig und ohne eigene Berechtigungsstufe (`erpnext/accounts/doctype/bank_account/bank_account.json` auf dem Zweig `version-16`, Commit `d770a3a`); das Recht Read der Rolle auf Bank Account genügt, und die Suite `erpnextTest` liest es mit dem engen Schlüssel.

## Ein Lauf

1. `RunCoordinator` startet den Lauf auf seinem einzigen Thread. Der erste Tag des Fensters ist heute minus `lookback-days` in der Zeitzone `time-zone`, mit `backfill-from` dessen Tag, und zwar bei jedem Lauf nach dem Start, bis einer davon erfolgreich war (`RunReport.successful()`: jede Quelle gelesen, jedes Ziel und jedes Konto ohne Fehler). Ein Lauf, der daran scheitert, auch an einem unerwarteten Fehler, lässt das Nachholen für den nächsten stehen. Für das Nachholen zählen nur die Umsätze (`RunReport.transactionsSuccessful()`); ein fehlgeschlagener Kontoauszug macht den Lauf nicht erfolgreich, hält das Nachholen aber nicht offen, weil jeder Lauf ohnehin alle Auszüge ansieht.
2. `Delivery` liest die Konten jeder Quelle und ordnet sie nach ihrem Schlüssel, gültiger IBAN oder Kontonummer. Konten ohne Zuordnung werden je Quelle als `UnmappedAccount` gezählt; ihre Umsätze werden nur gezählt, nie geliefert.
3. Für jedes Ziel startet `Delivery` einen virtuellen Thread. Ein Ziel bearbeitet seine Konten nacheinander:
   1. Konnte eine Quelle, die das Konto halten kann, nicht gelesen werden, hat keine Quelle den Schlüssel, eine ihn mehrmals oder haben ihn zwei Quellen, wird das Konto nicht geliefert, siehe [Quellen](#quellen).
   2. Umsätze des Fensters von der Quelle des Kontos lesen; vorgemerkte zählen, unlesbare als fehlgeschlagen zählen. Jeder gebuchte Umsatz bekommt seine `transaction_id`, siehe [Die Kennung](#die-kennung-transaction_id); einer, der sich nicht kennzeichnen lässt, zählt als fehlgeschlagen.
   3. Gibt es etwas zu liefern, beim ersten Mal die Bankkonten des Unternehmens holen (`Bank Account` mit `is_company_account = 1`, die Felder `name`, `iban` und `bank_account_no`) und das eine mit dem Schlüssel wählen, verglichen nach Normalisierung, also auch mit Leerzeichen oder Kleinbuchstaben in ERPNext, siehe [Kontoschlüssel](#kontoschlüssel).
   4. In ERPNext nachsehen, welche `transaction_id` dieser Umsätze das Bankkonto schon hat (je 50 in einer Anfrage).
   5. Je Umsatz, ältester zuerst: schon eingereicht oder storniert → übersprungen; nur als Entwurf vorhanden → fehlgeschlagen mit einer Meldung, weil der Dienstbenutzer keinen Entwurf einreichen darf; sonst angelegt und in derselben Anfrage eingereicht.
4. Mit Kontoauszügen hängt das Ziel danach je Konto mit IBAN die Auszüge an das Bankkonto, siehe [Kontoauszüge](#kontoauszüge). Was dabei scheitert, ändert an den Umsätzen nichts mehr.
5. Jeder Thread gibt einen `TargetReport` zurück; `Delivery` setzt den `RunReport` zusammen, `RunReportLog` schreibt ihn ins Log, `DeliveryHealthIndicator` zeigt ihn.

### Fehler

Ein Fehler betrifft so wenig wie möglich:

| Fehler | Folge |
|---|---|
| keine Quelle erreichbar oder Passwort abgelehnt | der Lauf endet mit `sourceError`, kein Ziel wird gefragt; `RunCoordinator` wiederholt ihn einmal nach `notify-delay`, danach erst wieder nach einem erfolgreichen Lauf |
| eine von mehreren Quellen nicht erreichbar | nur die zugeordneten Konten, die sie halten kann; der Lauf hat `sourceError` und wird wie oben einmal wiederholt |
| zwei Quellen haben ein Konto mit demselben Schlüssel | nur dieses Konto, von keiner Quelle geliefert |
| Umsätze eines Kontos nicht lesbar | nur dieses Konto |
| ein Umsatz unlesbar oder nicht zu kennzeichnen | nur dieser Umsatz, als fehlgeschlagen gezählt |
| kein oder mehr als ein Bankkonto mit der IBAN oder Kontonummer | nur dieses Konto |
| ERPNext lehnt einen Umsatz ab (HTTP 4xx, etwa `ValidationError`) | nur dieser Umsatz |
| ERPNext nicht erreichbar, langsam, HTTP 5xx oder Weiterleitung | dieses Ziel für den Rest des Laufs; seine übrigen Umsätze zählen als fehlgeschlagen |
| ERPNext lehnt den Schlüssel ab (HTTP 401, 403) | dieses Ziel für den Rest des Laufs |
| ERPNext behält die `transaction_id` nicht | dieses Ziel für den Rest des Laufs, weil weitere Lieferungen Dubletten erzeugen könnten |
| ein unerwarteter Fehler im Lauf | der Lauf endet mit Bericht, der nächste läuft normal |

Die anderen Ziele laufen in eigenen Threads mit eigenen Clients und eigenen Zeitlimits weiter; ein Ziel kann sie weder aufhalten noch scheitern lassen.

## Kontoauszüge

Mit `bankbote.statements.directory` liefert jedes Ziel nach seinen Umsätzen die Kontoauszüge seiner Konten mit IBAN, die Hibiscus als Dateien ablegt ([Hibiscus Server](hibiscus.md#elektronische-kontoauszüge), [Betrieb](betrieb.md#elektronische-kontoauszüge)):

1. `StatementDirectory` liest den Ordner mit der IBAN des Kontos und alles darunter: reguläre Dateien mit erlaubter Endung, die sich seit einer Minute nicht geändert haben und nicht zu groß sind. Links, versteckte Einträge und andere Endungen bleiben liegen.
2. Gibt es etwas zu liefern, sucht das Ziel das Bankkonto wie für die Umsätze, legt einmal je Lauf den Ordner des Dateimanagers an, wenn er fehlt, und fragt ERPNext nach den Dateien am Bankkonto (`File` mit `attached_to_doctype` = `Bank Account`).
3. Je Auszug: Inhalt lesen, MD5 bilden; hängt eine Datei mit diesem `content_hash` am Bankkonto, ist er vorhanden. Sonst lädt Bankbote ihn mit `frappe.client.attach_file` als private Datei an das Bankkonto in den Ordner und prüft die Antwort.

**Die Kennung eines Auszugs ist sein Inhalt.** Frappe 16 berechnet `content_hash` beim Hochladen selbst als MD5 der Bytes (`frappe/core/doctype/file/utils.py`, `get_content_hash`), und die Suite `erpnextTest` bestätigt, dass er dem MD5 der Datei entspricht. Der Name taugt nicht: Frappe benennt eine Datei um, wenn auf der Platte schon eine gleichnamige liegt (aus `2026-020.pdf` wird `2026-020` mit den letzten sechs Zeichen des MD5), und für gleichen Inhalt verweist es auf die schon vorhandene Datei, deren Name von einem anderen Konto stammen kann. Frappe verhindert nicht, dass derselbe Inhalt zweimal am selben Dokument hängt; das verhindert die Frage vorher. So gilt ohne eigenen Zustand: Ein zweiter Lauf lädt nichts; derselbe Auszug für zwei Konten kommt an beide, weil die Frage je Bankkonto gestellt wird; ein Auszug, dessen File-Dokument gelöscht ist, kommt wieder. Liefert die Bank denselben Auszug später mit anderen Bytes, kommt er ein zweites Mal an.

| Fehler | Folge |
|---|---|
| Ordner des Kontos nicht lesbar | nur die Auszüge dieses Kontos |
| Datei zu groß oder nicht lesbar, ERPNext lehnt eine Datei ab (etwa keine gültige PDF) | nur diese Datei, als fehlgeschlagen gezählt |
| ERPNext lehnt das Anhängen mit 403 ab | die Auszüge dieses Kontos |
| ERPNext nicht erreichbar, Ordner nicht anlegbar, Datei nicht privat oder nicht am richtigen Bankkonto | die Auszüge dieses Ziels für den Rest des Laufs; die Umsätze sind dann schon geliefert |
| ein unerwarteter Fehler | die Auszüge dieses Kontos |

### Als Dokument der App

Für ein Ziel mit `statement-mode: document` gehen die Auszüge nicht als Anhang, sondern als Dokumente des DocTypes „Bank Statement“ der App Bankbote aus diesem Repository ([App](app.md), [Betrieb](betrieb.md#anhang-oder-dokument)). Die Schritte 1 und 2 bleiben, ohne Ordner; dazu kommt vor dem ersten Auszug je Ziel und Lauf `bankbote.api.ping`, das die App und die Version 1 ihrer Schnittstelle verlangt. Schritt 3 wird:

3. Je Auszug: Inhalt lesen, SHA-256 bilden; hat das Bankkonto ein Bank Statement mit diesem `content_sha256` (Liste über `GET /api/resource/Bank Statement`), ist er vorhanden. Sonst geht er als `multipart/form-data` an `bankbote.api.deliver_statement`, mit Bankkonto, Datei, `source_path` und, nur bei einem Pfad in der Vorgabe von Hibiscus, `statement_year` und `statement_number` (`statements/StatementNumber`, Belege unter [Hibiscus Server](hibiscus.md#elektronische-kontoauszüge)). Die Antwort muss das Bankkonto, den gesendeten SHA-256 und eine private Datei tragen.

Die Kennung ist auch hier der Inhalt, je Bankkonto; die App hält `(bank_account, content_sha256)` eindeutig und legt für einen vorhandenen Inhalt nichts an (`created: false`). Diese Antwort zählt Bankbote als vorhanden: Sie kommt nur, wenn ein anderer Lauf den Auszug zwischen der Liste und der Übergabe geliefert hat. Den SHA-256 bildet Bankbote selbst mit dem JDK; Jahr und Nummer sind nur Angaben für Menschen, keine Kennung. Ohne App, mit einer anderen Version oder einer unlesbaren Antwort auf `ping` bekommt das Ziel in diesem Lauf keine Auszüge; einen Rückfall auf Anhänge gibt es nicht, weil ein Ziel sonst Auszüge an zwei Stellen hielte. Die Fehler folgen der Tabelle oben; dazu beendet eine Antwort 404 (Bankkonto unbekannt) wie 403 nur die Auszüge des Kontos.

## Idempotenz

Die `transaction_id` folgt aus dem Umsatz selbst, nicht aus der Datenbank der Quelle, siehe [Die Kennung](#die-kennung-transaction_id). Sie ist für jeden Lauf gleich. Vor dem Anlegen fragt Bankbote ERPNext nach genau diesen Kennungen am Bankkonto:

- **Zweimal laufen, überlappende Fenster:** Was vorhanden ist, wird übersprungen.
- **Absturz oder Zeitüberschreitung beim Anlegen:** Bankbote legt mit `docstatus` 1 an, ERPNext legt an und reicht ein in einer Anfrage, ohne Entwurf dazwischen. Ist die Antwort verloren gegangen, findet der nächste Lauf den Umsatz und überspringt ihn.
- **Entwurf:** Hält ERPNext einen Umsatz mit dieser Kennung nur als Entwurf, etwa von Hand angelegt, zählt er als fehlgeschlagen mit der Meldung `… holds b1-…-1 as a draft; submit or delete it there`, und Bankbote legt ihn nicht noch einmal an. Einreichen könnte Bankbote ihn nur mit dem Recht Write, das der Dienstbenutzer nicht hat, siehe [Betrieb](betrieb.md#der-dienstbenutzer-in-erpnext). Antwortet ERPNext auf ein Anlegen mit einem Entwurf, gilt dasselbe.
- **Kennung in ERPNext nicht eindeutig:** `transaction_id` ist in der Datenbank nicht eindeutig. Hält ERPNext eine Kennung mehrmals, zählt sie als vorhanden und das Log nennt es.
- **ERPNext übernimmt die Kennung nicht:** Jede Antwort auf ein Anlegen muss die gesendete `transaction_id` tragen. Fehlt sie, hält Bankbote das Ziel an, weil die Prüfung auf Vorhandenes sonst ins Leere ginge.
- **Neu aufgebaute Quelle:** Eine neue Datenbank des Hibiscus Servers oder ein gelöschtes und neu abgerufenes Konto gibt denselben Umsätzen neue IDs. Die Kennungen bleiben dieselben, Bankbote liefert nichts doppelt und überspringt keinen neuen Umsatz.

Die Sperre gegen gleichzeitige Läufe gilt im Prozess. Zwei Instanzen gegen dieselben Ziele zu betreiben, ist nicht vorgesehen.

## Die Kennung `transaction_id`

Die Kennung ist so festgelegt, dass eine andere Umsetzung oder eine andere Quelle mit denselben Daten der Bank sie nachrechnen kann. Ihre Form ist

```text
b1-<Art>-<Hash>-<laufende Nummer>
```

- `b1` ist die Version des Schemas. Wer das Verfahren unten ändert, braucht eine neue Version; mit ihr ändern sich alle Kennungen.
- `<Art>` ist `r`, wenn die Bank dem Umsatz eine eigene Transaktions-ID gegeben hat (**Bankreferenz**), sonst `c` (**Inhalt**); `p`, wenn der Umsatz sich selbst kennzeichnet, siehe [Art `p`](#art-p-der-umsatz-kennzeichnet-sich-selbst).
- `<Hash>` sind die ersten 128 Bit von SHA-256 über die kanonische Form, 32 Zeichen hexadezimal in Kleinbuchstaben.
- `<laufende Nummer>` ist der Rang des Umsatzes unter allen gebuchten Umsätzen desselben Kontos mit demselben Schlüssel (`b1-<Art>-<Hash>`), in der Reihenfolge der Quelle, ab 1.

Eine Kennung besteht nur aus `[a-z0-9-]`, ist bei einstelliger Nummer 39 Zeichen lang, weit unter den 140 eines Felds vom Typ Data, und enthält keinen Doppelpunkt; mit einer Kennung von Bankbote 0.1.x (`hibiscus:4711`) kann sie nicht zusammenfallen.

### Kanonische Form

Die Felder stehen in fester Reihenfolge, getrennt durch `|`, das nach der Normalisierung in keinem Feld vorkommen kann, mit `b1` und der Art vorneweg. Gehasht wird die Zeichenkette als UTF-8.

| Art | kanonische Form |
|---|---|
| Bankreferenz | `b1\|r\|<IBAN>\|<Buchungstag>\|<Betrag>\|<Bank-ID>` |
| Inhalt | `b1\|c\|<IBAN>\|<Buchungstag>\|<Valuta>\|<Betrag>\|<Gegenkonto>\|<Verwendungszweck>` |
| selbst gekennzeichnet | `b1\|p\|<Kontoschlüssel>\|<Tag der Quelle>\|<Betrag>\|<ID der Quelle>\|<Teil>` |

| Feld | Form |
|---|---|
| IBAN | die IBAN des Kontos, in Großbuchstaben, ohne Leerzeichen |
| Buchungstag, Valuta | ISO 8601, `JJJJ-MM-TT`. Hat die Quelle keine Valuta, gilt der Buchungstag |
| Betrag | Dezimalzahl mit Vorzeichen, ohne Nullen am Ende und ohne Exponent: `-119`, `0.5`, `1234.56`, `0`. Die Nachkommastellen der Quelle spielen so keine Rolle |
| Bank-ID, Gegenkonto, Verwendungszweck | Text: Unicode-Normalform NFKC, dann Großbuchstaben ohne Rücksicht auf eine Sprache (`Locale.ROOT`, `ß` wird `SS`), dann bleiben nur Buchstaben (Unicode-Kategorien L) und Dezimalziffern (Nd). Zeilenumbrüche, Leerzeichen und Satzzeichen ändern so nichts |

Eine Bank-ID gilt als fehlend, wenn ihre Normalform leer oder einer der Platzhalter `NONREF`, `NOTPROVIDED`, `NOTAVAILABLE` oder `NOREF` ist; dann gilt der Schlüssel aus dem Inhalt.

**Warum die Bank-ID normalisiert wird statt nur beschnitten:** Eine andere Quelle oder ein anderes Format kann dieselbe ID mit anderen Leerzeichen oder Satzzeichen wiedergeben, was mit bloßem Beschneiden doppelte Lieferungen ergäbe, während zwei IDs, die erst durch die Normalisierung gleich werden, nichts verlieren: Sie bekommen verschiedene laufende Nummern und werden beide geliefert.

Die Art des Umsatzes, der Name der Gegenseite und die Referenzen gehören nicht zum Schlüssel; die Bank schreibt sie je nach Format verschieden.

### Laufende Nummer

Zwei Umsätze, die sich in nichts unterscheiden, etwa dieselbe Kartenzahlung zweimal an einem Tag, haben denselben Schlüssel. Die laufende Nummer macht daraus `…-1` und `…-2`, so wie Hibiscus beim Abruf zählt, wie viele gleiche Umsätze es schon hat (siehe [Hibiscus Server](hibiscus.md#stabile-ids)). Dafür gilt:

- Gezählt werden nur gebuchte Umsätze; ein vorgemerkter zählt nie mit.
- Gezählt wird in der Reihenfolge der Quelle, beim Hibiscus Server nach aufsteigender ID, verglichen als Zahl.
- Der Schlüssel enthält den Buchungstag, gezählt wird also je Tag. Bankbote liest deshalb jeden Tag des Fensters vollständig, auch den ersten, siehe [Hibiscus Server](hibiscus.md#welche-schnittstelle-bankbote-liest).
- Kommt später ein weiterer gleicher Umsatz desselben Tages hinzu, bekommt er die nächste Nummer und wird geliefert; die früheren behalten ihre.
- Haben Umsätze mit derselben Bank-ID verschiedenen Inhalt, weil eine Bank eine ID mehrfach vergibt, werden sie mit laufenden Nummern geliefert, und das Log nennt je Lauf und Konto einmal ihre Anzahl, mit maskierter IBAN und ohne Inhalt.

### Beispiele

Berechnet vom Code, dieselben Werte prüft `TransactionIdsTest`. Konto `DE17123456780000000001`, Gegenkonto `DE87 1234 5678 0000 0000 02`, Zweck `Rechnung 2026-0042` und `für Müller & Söhne` in zwei Zeilen:

| Buchungstag | Valuta | Betrag | Gegenkonto | Zweck | Bank-ID | Nummer | `transaction_id` |
|---|---|---|---|---|---|---|---|
| 2026-11-20 | 2026-11-20 | -119.00 | wie oben | wie oben | – | 1 | `b1-c-e2a692a01368e5b6c192945bb8bcc12c-1` |
| 2026-11-20 | 2026-11-20 | -119.00 | wie oben | wie oben | `NOTPROVIDED` | 1 | `b1-c-e2a692a01368e5b6c192945bb8bcc12c-1` |
| 2026-11-20 | 2026-11-20 | -119.00 | wie oben | wie oben | `TX-2026-0001` | 1 | `b1-r-99684f9a4eb07a1404badb1bf21830fd-1` |
| 2026-11-21 | – | -4.50 | – | `Kartenzahlung Bäckerei` | – | 2 | `b1-c-dabc3fbdda7aa130d25f753ffb4c3807-2` |
| 2026-11-22 | 2026-11-23 | 1234.560 | – | `Gutschrift` | – | 1 | `b1-c-21c5d87925d386bbfb59abd480bc2a32-1` |

Die kanonische Form der ersten Zeile ist `b1|c|DE17123456780000000001|2026-11-20|2026-11-20|-119|DE87123456780000000002|RECHNUNG20260042FÜRMÜLLERSÖHNE`, die der dritten `b1|r|DE17123456780000000001|2026-11-20|-119|TX20260001`.

### Art `p`: der Umsatz kennzeichnet sich selbst

Eine Quelle, die jedem Datensatz eine eigene, stabile ID gibt, übergibt mit dem Umsatz eine `SourceIdentity`: den Tag, der sich für den Datensatz nie ändert, unabhängig von der Zeitzone von Bankbote; die ID; und den Teil, Kleinbuchstaben, etwa `m` für die Hauptzeile, wenn aus einem Datensatz mehrere Umsätze werden. Die kanonische Form steht oben; dazu:

| Feld | Form |
|---|---|
| Kontoschlüssel | die kanonische Form des [Kontoschlüssels](#kontoschlüssel), eine IBAN oder eine Kontonummer |
| Tag der Quelle | ISO 8601, `JJJJ-MM-TT`; nicht der Buchungstag, der von der Zeitzone abhängen kann |
| Betrag | wie oben, der Betrag dieses Umsatzes |
| ID der Quelle | Text wie oben; eine ID, die danach leer ist, macht den Umsatz unlesbar |
| Teil | unverändert, nur Kleinbuchstaben; sonst ist der Umsatz unlesbar |

Status, Zeitpunkt der letzten Änderung und Texte gehören nicht dazu, denn die Quelle kann sie später ändern. Die laufende Nummer ist immer 1:

- **Zwei verschiedene Umsätze mit demselben Schlüssel** werden beide nicht geliefert und als nicht zu kennzeichnen gezählt; das Log nennt sie mit der Kennung, die sie hätten, und ohne Inhalt.
- **Genau gleiche Umsätze**, etwa weil sich die Seiten einer Liste der Quelle während des Lesens verschoben haben, sind einer: Er wird einmal geliefert und einmal gezählt; das Log nennt die Zahl der Kopien. Gleich heißt gleich in allen Feldern außer der `id` des Umsatzes.
- **Ein Konto ohne IBAN** nimmt nur Umsätze, die sich selbst kennzeichnen; jeder andere ist nicht zu kennzeichnen, weil die Arten `r` und `c` über die IBAN festgelegt sind. Ein Konto mit IBAN kann beide haben; die laufenden Nummern von `r` und `c` zählen dann nur ihre eigenen Umsätze.

Diese Art ist bis zur ersten produktiven Lieferung einer Quelle, die sie nutzt, noch offen für Änderungen.

Beispiele, berechnet vom Code und mit `TransactionIdsTest` geprüft; jeder Hash ist zusätzlich unabhängig aus der kanonischen Form gebildet, etwa `printf '%s' 'b1|p|WALLET:ABCDEFGHJKLMN:EUR|2026-11-20|-119|7XY12345AB678901C|m' | sha256sum | cut -c1-32`:

| Kontoschlüssel | Tag | Betrag | ID der Quelle | Teil | `transaction_id` |
|---|---|---|---|---|---|
| `WALLET:ABCDEFGHJKLMN:EUR` | 2026-11-20 | -119.00 | `7XY12345AB678901C` | `m` | `b1-p-ab6f01306a570453af4b360725f81376-1` |
| `WALLET:ABCDEFGHJKLMN:EUR` | 2026-11-20 | -3.79 | `7XY12345AB678901C` | `f` | `b1-p-f0ffa378a28754956ca50f9bfb6e3d25-1` |
| `wallet:abcdefghjklmn:usd` | 2026-11-22 | 1234.560 | `1ab-23cd 45` | `m` | `b1-p-5f2629f11c8c857a5083f9fdc8adf4c7-1` |
| `DE17123456780000000001` | 2026-11-21 | 0.00 | `TX-2026-0001` | `m` | `b1-p-5139bf1ca37ab9d58113fd9b8a73177d-1` |

Mit dem Kontoschlüssel eines PayPal-Kontos, aus `PayPalSource.key` (Händler-ID und Währung erfunden), ebenso geprüft und unabhängig gebildet:

| Kontoschlüssel | Tag | Betrag | ID der Quelle | Teil | `transaction_id` |
|---|---|---|---|---|---|
| `PAYPAL:AB2CDEFGH3JMN:EUR` | 2026-11-20 | 119.00 | `1AB34567CD890123E` | `m` | `b1-p-587057dd27568ab7edebbbb36c64f48f-1` |
| `PAYPAL:AB2CDEFGH3JMN:EUR` | 2026-11-20 | -3.79 | `1AB34567CD890123E` | `f` | `b1-p-602e97d7a39594ed46f70cfd2788f530-1` |

mit den kanonischen Formen `b1|p|PAYPAL:AB2CDEFGH3JMN:EUR|2026-11-20|119|1AB34567CD890123E|m` und `b1|p|PAYPAL:AB2CDEFGH3JMN:EUR|2026-11-20|-3.79|1AB34567CD890123E|f`.

Die kanonischen Formen der neutralen Beispiele sind der Reihe nach `b1|p|WALLET:ABCDEFGHJKLMN:EUR|2026-11-20|-119|7XY12345AB678901C|m`, `b1|p|WALLET:ABCDEFGHJKLMN:EUR|2026-11-20|-3.79|7XY12345AB678901C|f`, `b1|p|WALLET:ABCDEFGHJKLMN:USD|2026-11-22|1234.56|1AB23CD45|m` und `b1|p|DE17123456780000000001|2026-11-21|0|TX20260001|m`.

### Was die Kennung übersteht und was nicht

Sie übersteht eine neu aufgebaute Datenbank des Hibiscus Servers, ein gelöschtes und neu abgerufenes Konto, eine andere Reihenfolge der Zeilen und eine andere Quelle mit denselben Daten der Bank.

Sie übersteht nicht:

- **Die Bank liefert ihre Transaktions-ID neu oder nicht mehr**, etwa nach einem Wechsel von MT940 zu CAMT: Die Umsätze im Fenster bekommen die andere Art von Schlüssel und werden ein zweites Mal geliefert.
- **Die Bank liefert für Umsätze ohne eigene ID einen anderen Text**, etwa einen anders zusammengesetzten Verwendungszweck oder ein anderes Gegenkonto: Die betroffenen Umsätze im Fenster werden ein zweites Mal geliefert.
- **Die Bank ändert einen gebuchten Umsatz nachträglich** in Buchungstag, Valuta, Betrag, Gegenkonto, Zweck oder ID: Er kommt als neuer Umsatz an, der alte bleibt in ERPNext.

Dubletten dieser Art betreffen höchstens das Fenster eines Laufs und stehen in ERPNext nebeneinander; sie lassen sich dort stornieren.

## Felder

| Bank Transaction | aus | Regel |
|---|---|---|
| `date` | Buchungstag (`datum`) | |
| `bank_account` | das eine Bankkonto des Unternehmens mit der IBAN oder Kontonummer | daraus folgt in ERPNext das Unternehmen |
| `currency` | Währung des Kontos in der Quelle | |
| `deposit`, `withdrawal` | Betrag | positiv → `deposit`, negativ → `withdrawal` mit Betrag ohne Vorzeichen, die andere Seite 0; 0 auf beiden Seiten bei 0 |
| `description` | Verwendungszweck | alle Zeilen, ungekürzt |
| `reference_number` | Ende-zu-Ende-Referenz (`endtoendid`), sonst Kundenreferenz (`customerref`) | ohne `NOTPROVIDED` und `NONREF`; Small Text, ungekürzt |
| `transaction_id` | Konto, Buchungstag, Valuta, Betrag, Gegenkonto, Zweck oder Transaktions-ID der Bank (`txid`) | siehe [Die Kennung](#die-kennung-transaction_id) |
| `transaction_type` | Art (`art`) | auf 50 Zeichen gekürzt, die Länge des Felds in ERPNext 16 |
| `bank_party_name` | Name der Gegenseite | |
| `bank_party_iban` | Konto der Gegenseite, wenn es eine gültige IBAN ist | normalisiert |
| `bank_party_account_number` | Konto der Gegenseite, wenn es keine IBAN ist | |

Die Felder einer Zeile von PayPal, auch ihre Beschreibung und `reference_number`, stehen unter [PayPal](paypal.md#felder-in-erpnext).

### Strukturierte Bankdaten

Hat die Site des Ziels die App Bankbote, trägt ein neuer Bankumsatz zusätzlich die Felder der App ([App](app.md#strukturierte-bankdaten)). Sie sind Angaben der Quelle für Menschen: Keines gehört zur `transaction_id`, keines entscheidet, ob ein Umsatz schon in ERPNext ist, und nichts in ERPNext hängt an ihnen.

| Feld der App | Hibiscus Server | PayPal |
|---|---|---|
| `bankbote_end_to_end_id` | `endtoendid`, ohne `NOTPROVIDED` und `NONREF` | leer |
| `bankbote_mandate_reference` | `mandateid`, ebenso | leer |
| `bankbote_creditor_id` | `creditorid`, ebenso, nur bei einer Belastung | leer |
| `bankbote_transaction_code` | `gvcode` | leer |
| `bankbote_transaction_code_addition` | `addkey` | leer |
| `bankbote_purpose_code` | `purposecode` | leer |
| `bankbote_paypal_bank_reference_id` | leer | `bank_reference_id`, nur in der Bruttozeile |
| `bankbote_paypal_reference_id` | leer | `paypal_reference_id` vom Typ `TXN`, wenn nicht die eigene ID; Brutto- und Gebührenzeile |
| `bankbote_original_currency`, `bankbote_original_amount` | leer: keine Spalte, siehe [Hibiscus Server](hibiscus.md#strukturierte-bankdaten) | leer: kein Originalbetrag eines Datensatzes, siehe [PayPal](paypal.md#felder-in-erpnext) |

Jeder Wert ist beschnitten, wie die Quelle ihn hat; ein leerer Wert wird nicht gesendet, und ebenso einer über 140 Zeichen, denn eine gekürzte Kennung wäre eine andere. Die Ende-zu-Ende-Referenz steht weiter auch in `reference_number`. Warum Bankbote den Zweck nicht selbst nach `EREF+` und anderen Kennzeichen durchsucht und die Gläubiger-ID nur bei Belastungen liefert, steht unter [Hibiscus Server](hibiscus.md#strukturierte-bankdaten).

**Nur an Ziele, die die Felder haben.** ERPNext übergeht bei einem Anlegen über die REST-API jedes Feld, das der DocType nicht hat, ohne Fehler und mit HTTP 200 (beobachtet an einem echten ERPNext 16 am 29.11.2026; `ErpNextIT` belegt es gegen ERPNext 16.61). Vor dem ersten neuen Umsatz oder Kontoauszug als Dokument fragt Bankbote deshalb je Ziel und Lauf einmal `bankbote.api.ping` und sendet nur die Felder, die die App unter `bank_transaction_fields` nennt:

| Antwort auf `ping` | Umsätze | Bericht des Ziels |
|---|---|---|
| App mit API 1 und allen Feldern | mit den Feldern | nichts |
| App mit API 1, die nur einen Teil der Felder nennt | mit diesen Feldern | `structured bank data is not stored in <Felder>: its Bankbote app does not name them` |
| keine App (HTTP 417) | wie bisher, ohne die Felder | `structured bank data is not stored there: it has no Bankbote app` |
| App ohne `bank_transaction_fields`, also vor dieser Version | ebenso | `… there: its Bankbote app is older and has none` |
| andere API als 1 | ebenso | `… there: its Bankbote app speaks API 2` |
| unlesbar, auch eine Liste, die keine Liste von Texten ist | ebenso | `… there: its Bankbote app answered the ping with something Bankbote cannot read` bzw. `… names them in a way Bankbote cannot read` |
| nicht erreichbar, HTTP 5xx, Weiterleitung, Schlüssel abgelehnt | keine: das Ziel ist für den Rest des Laufs angehalten, wie bei jeder anderen Anfrage | der Fehler des Ziels |

Der Hinweis ist kein Fehler: Lauf und Ziel bleiben erfolgreich, nichts wird deshalb wiederholt. Die Antwort gilt für den ganzen Lauf, auch für die Kontoauszüge im Modus `document`, die dieselbe Antwort prüfen. Ein Ziel, das in einem Lauf nichts Neues bekommt, wird nicht gefragt. Eine Einstellung je Ziel gibt es dafür nicht: Was die App eines Ziels hat, weiß nur sie, und ein Schalter könnte nur Felder an ein Ziel senden, das sie übergeht, oder Angaben zurückhalten, die nichts in ERPNext verändern.

Felder vom Typ Data werden auf die 140 Zeichen von Frappe gekürzt, `transaction_type` auf seine 50. Ein Betrag von 0 kommt auf beiden Seiten als 0 an; ERPNext nimmt ihn an und setzt den Status „Reconciled“.

**Warum die Ende-zu-Ende-Referenz `reference_number` wird:** Der Bankabgleich von ERPNext vergleicht `reference_number` mit der Referenz von Zahlungen. Die Ende-zu-Ende-Referenz einer SEPA-Zahlung legt der Zahler fest, oft mit der Rechnungsnummer; sie ist für den Abgleich die nützlichste. Die Kundenreferenz ist der Ersatz, wenn die Bank keine Ende-zu-Ende-Referenz liefert. Die Primanota ist eine interne Nummer der Bank, mit der in ERPNext nichts zu vergleichen ist; sie wird nicht übertragen.

## Entscheidungen

- **JSON-Beans statt XML-RPC:** nur sie zeigen vorgemerkte Umsätze, siehe [Hibiscus Server](hibiscus.md#welche-schnittstelle-bankbote-liest).
- **Anlegen mit `docstatus` 1:** kein Entwurf zwischen Anlegen und Einreichen, und die Rechte Create und Submit genügen; Entwürfe, die es trotzdem gibt, meldet Bankbote, statt sie einzureichen.
- **Quellen nebeneinander, nicht nacheinander abhängig:** Jede Quelle wird in jedem Lauf gelesen; ihr Fehler trifft nur die Konten, die sie halten kann. Ein Konto, das zwei Quellen anbieten, geht nirgendwohin, denn ein Konto hat genau ein Ziel und darf nicht zweimal ankommen.
- **Ein Lauf für alle Konten statt je Konto:** Die Benachrichtigung des Hibiscus Servers nennt ein Konto, kommt aber vor dessen Umsätzen und nicht für jede Synchronisierung. Ein Lauf über alle Konten mit Verzögerung ist einfacher und verpasst nichts.
- **Kein eigener Zustand:** Ohne Datenbank kann nichts zwischen Bankbote und ERPNext auseinanderlaufen. Der Preis sind wenige Anfragen je Konto und Lauf.
- **Kontoauszüge aus Dateien:** Hibiscus Server hat für Kontoauszüge weder JSON-Bean noch XML-RPC-Dienst ([Hibiscus Server](hibiscus.md#elektronische-kontoauszüge)); die Dateien auf dem gemeinsamen Volume sind die einzige Schnittstelle. ERPNext 16 hat für Kontoauszüge keinen eigenen DocType; die App Bankbote dieses Repositories bringt einen mit, „Bank Statement“. Mit ihr bekommt ein Ziel die Auszüge als Dokumente (`statement-mode: document`); ohne sie kommen sie als Anhang an das Bankkonto (`attachment`, die Vorgabe), damit der Connector auch mit ERPNext allein auskommt.
- **Virtuelle Threads je Ziel:** Ziele sind voneinander unabhängig; innerhalb eines Ziels bleibt die Reihenfolge der Umsätze erhalten.
- **Keine Abhängigkeiten außer Spring Boot:** HTTP über `java.net.http`, JSON über das Baummodell von Jackson aus Spring Boot. Das hält das native Image frei von Reflexion auf eigene Klassen.

## Die App in ERPNext

Neben dem Connector hält das Repository die Frappe-App `bankbote` ([App](app.md)). Sie läuft in ERPNext, nicht neben dem Hibiscus Server, und kennt den Connector nur über ihre API: `bankbote.api.ping` sagt, ob die App da ist, welche Version der API sie spricht und welche Felder der strukturierten Bankdaten die Site hat, `bankbote.api.deliver_statement` legt einen Kontoauszug als private Datei an einem neuen `Bank Statement` an, in einer Transaktion und je Bankkonto und SHA-256 des Inhalts nur einmal. Was ein Bankkonto schon hält, liest der Connector über die REST-API von Frappe.

| Modul | Aufgabe |
|---|---|
| `bankbote/rules.py` | Jahr, Nummer, Dateiname, Pfad an der Quelle, Inhalt, SHA-256 und Titel eines Auszugs, ohne Frappe |
| `bankbote/api.py` | die beiden Methoden der API |
| `bankbote/bankbote/doctype/bank_statement/` | der DocType mit Controller und eindeutigem Index |
| `bankbote/bank_transaction_fields.py` | die Felder der strukturierten Bankdaten an Bank Transaction und welche davon die App anlegt und nennt, ohne Frappe |
| `bankbote/install.py` | die Rechte der Rolle `Bankbote` und die Felder an Bank Transaction bei Installation und Migrate; beim Entfernen der Kasten „Über Bankbote“ |
| `bankbote/dashboard.py` | die Kontoauszüge in den Verbindungen eines Bankkontos |
| `bankbote/about.py`, `bankbote/about_block.py` | der Kasten „Über Bankbote“ im Arbeitsbereich |
