# Sicherheit

## Das Problem

Ein Hibiscus Server hält die Bankzugänge mehrerer Konten, oft mehrerer Unternehmen. Er kennt genau eine Identität, `admin`, und genau einen Zugang, das **Master-Passwort** von Jameica (`JameicaLoginService` in jameica.webadmin, siehe [Hibiscus Server](hibiscus.md#anmeldung-und-tls)). Dasselbe Passwort schützt die gespeicherten PINs. Dienstkonten mit eingeschränkten Rechten oder API-Schlüssel gibt es nicht.

Holte jedes ERPNext seine Umsätze selbst beim Hibiscus Server, läge das Master-Passwort in jedem ERPNext, und jedes ERPNext könnte die Konten aller Unternehmen lesen und über den Hibiscus Server Aufträge an die Bank geben.

## Das Modell

Bankbote dreht die Richtung um:

- **Das Master-Passwort kennen nur der Hibiscus Server und Bankbote.** Bankbote läuft neben dem Hibiscus Server, liest dort und schiebt in die ERPNext-Installationen. Kein ERPNext hält einen Zugang zum Hibiscus Server.
- **Jedes ERPNext bekommt nur seine Konten.** Jedes Konto ist genau einem Ziel zugeordnet; die Zuordnung ist fest in der Konfiguration, wird beim Start geprüft und schlägt geschlossen fehl: Ein Konto ohne Zuordnung geht nirgendwohin, ein Konto mit zwei Zuordnungen oder einem unbekannten Ziel verhindert den Start.
- **Jedes ERPNext hat seinen eigenen, engen Schlüssel.** Der Dienstbenutzer darf Bankumsätze lesen, anlegen und einreichen und Bankkonten lesen, sonst nichts ([Betrieb](betrieb.md#der-dienstbenutzer-in-erpnext)); mit Kontoauszügen dazu die geteilten Bankkonten schreiben ([Kontoauszüge](#kontoauszüge)). Bankbote liest nur Bankkonten des Unternehmens, Bankumsätze mit eigenen Kennungen und die Anhänge der Bankkonten, an die es liefert.
- **Der Schlüssel eines ERPNext geht nur an dessen Adresse.** Jedes Ziel hat einen eigenen Client, der jede Anfrage aus seiner konfigurierten Adresse und einem festen Pfad bildet und Weiterleitungen nie folgt. Eine Weiterleitung, auch eine auf eine andere Site, endet als Fehler dieses Ziels. Getestet mit zwei und drei Zielen, mit Weiterleitungen auf fremde Server und mit Fehlern.
- **Kein Ziel kann ein anderes aufhalten.** Jedes Ziel läuft in einem eigenen Thread mit eigenen Zeitlimits.

## TLS zum Hibiscus Server

Bankbote vertraut beim Hibiscus Server genau dem konfigurierten Zertifikat: Das Zertifikat, das der Server vorlegt, muss Byte für Byte dieses sein. Keiner Zertifizierungsstelle wird vertraut, auch nicht denen des Systems. Weil Jameica sein Zertifikat selbst erzeugt, meist mit einem Namen, unter dem der Server im Pod nicht erreicht wird, prüft Bankbote den Namen nicht; der exakte Vergleich ersetzt diese Prüfung.

Das Master-Passwort geht als HTTP Basic im verschlüsselten Kanal, nur an die konfigurierte Adresse, nie über eine Weiterleitung.

## TLS zu ERPNext

Bankbote prüft das Zertifikat jeder Site mit den Zertifizierungsstellen des Systems oder, wenn `certificate-authorities` gesetzt ist, nur mit diesen, jeweils mit Prüfung des Namens. `allow-plain-http` schaltet TLS für ein Ziel ab; das ist nur für eine Site im selben vertrauenswürdigen Netz gedacht und schickt Schlüssel und Umsätze unverschlüsselt.

## PayPal

- **Was zu PayPal geht:** Client-ID und Secret der REST-App eines Händlers (HTTP Basic, nur an `/v1/oauth2/token` der konfigurierten Adresse), danach nur der Token, Zeiträume und Seitennummern. Kein Umsatz, kein Name und nichts aus ERPNext geht zu PayPal.
- **TLS:** Nur `https` mit den Zertifizierungsstellen des Systems und Prüfung des Namens, keine Weiterleitung. Eine andere Adresse als `api-m.paypal.com` und `api-m.sandbox.paypal.com` lässt die Konfiguration nur mit eigenen `certificate-authorities` zu, für einen Proxy oder den nachgebauten Server der Tests; `http` gibt es für PayPal nicht.
- **Ein Konto, ein Ziel:** Jeder Lauf prüft mit `GET /v1/reporting/balances`, dass `account_id` die konfigurierte Händler-ID ist; sonst liefert dieser Händler nichts. So landen vertauschte Dateien mit Zugangsdaten nie im ERPNext eines anderen Unternehmens. Jedes PayPal-Konto geht nur an das Bankkonto, das `PAYPAL:<HÄNDLER-ID>:<WÄHRUNG>` trägt, im einen konfigurierten Ziel.
- **Was die Quelle lesen kann:** nur die beiden lesenden Endpunkte der Reporting-API, Umsatzsuche und Salden, mit den Scopes `reporting/search/read` und `reporting/balances/read`; PayPal gab die Salden in einem echten Konto auch einem Token ohne den zweiten. Bankbote ruft keinen Endpunkt auf, der Geld bewegt, Zahlungen anlegt oder Einstellungen ändert. Was die App bei PayPal sonst dürfte, bestimmt ihre Einrichtung im Developer Dashboard; dort nur die Funktion für die Umsatzsuche einschalten, siehe [PayPal](paypal.md#scopes-und-die-app-bei-paypal).
- **Was zu ERPNext geht:** in der Beschreibung einer Zeile auch E-Mail-Adresse und Anschrift der Gegenseite, Empfänger und Anschrift einer Lieferung, Artikel und Bankreferenz, siehe [PayPal](paypal.md#persönliche-daten-in-erpnext); nur in das eine Ziel des Kontos.
- **Was nie im Log steht:** IDs, Namen, E-Mail-Adressen, Anschriften, Betreff, Notiz, Artikel, Rechnungsnummer, eigenes Feld, Bankreferenz, Beträge und Salden von PayPal, die PayPal-ID der Gegenseite, Client-ID und Secret. Die Händler-ID erscheint nur maskiert (`AB…MN`), ein Konto als `PAYPAL:AB…MN:EUR`, ein Umsatz nur mit seiner `transaction_id` von Bankbote. Der Test des ganzen Dienstes mit zwei Händlern prüft das.

## Geheimnisse

- Master-Passwort, API-Schlüssel und -Geheimnisse, Client-IDs und Secrets von PayPal kommen aus Dateien, nie aus der Konfiguration selbst, aus Umgebungsvariablen oder von der Kommandozeile.
- Ein Geheimnis zeigt in `toString()` nur `Secret[****]`; Fehlermeldungen nennen den Pfad der Datei, nie ihren Inhalt.
- Der Actuator gibt nur `health` frei; `env` und `configprops` sind nicht erreichbar. Einen eigenen Management-Server lehnt Bankbote beim Start ab.

## Persönliche Daten

Verwendungszwecke, Namen der Gegenseite und Beträge sind persönliche Daten. Bankbote hält sie nur während eines Laufs im Speicher, um sie an das eine ERPNext zu geben, dem das Konto gehört, und schreibt sie nirgends hin:

- Log und Health-Ausgabe enthalten Zähler, Namen der Ziele, IDs von Umsätzen im Hibiscus Server und IBANs nur maskiert (Land, Prüfziffern, letzte vier Zeichen).
- Fehlermeldungen von ERPNext übernimmt Bankbote nur als HTTP-Status und Klassennamen von Frappe (`exc_type`), nie den Text der Antwort.
- Die Records, die Umsätze tragen, zeigen in `toString()` nur ihre ID.

Ein Test des ganzen Dienstes prüft, dass Log und Health-Ausgabe weder Geheimnisse noch volle IBANs, Zwecke oder Namen enthalten; der Rauchtest der CI prüft das Log des nativen Images.

**Strukturierte Bankdaten** ([App](app.md#strukturierte-bankdaten)) gehen nur in das eine ERPNext des Kontos und nur, wenn dessen App die Felder hat: Ende-zu-Ende-Referenz, Mandatsreferenz, Gläubiger-ID, Geschäftsvorfallcode, Textschlüsselergänzung, Purpose Code und zwei Referenzen von PayPal. Für ein Unternehmen sind Mandatsreferenz und Gläubiger-ID Geschäftsdaten. Ist die Gegenseite eine Person, sind sie persönliche Daten: Die Mandatsreferenz verbindet eine Lastschrift mit einem Mandat dieser Person, die Gläubiger-ID kann einer Person gehören, die selbst einzieht, und die Ende-zu-Ende-Referenz kann einen Namen oder eine Kundennummer tragen. Gespeichert wird in ERPNext genau, was der Hibiscus Server in den Spalten hält; dieselben Angaben stehen meist ohnehin im Verwendungszweck. Wer den Bankumsatz lesen darf, sieht sie. In Log, Ausnahmen, `toString()` und Health-Ausgabe erscheinen sie nie; `StructuredData` zeigt in `toString()` nichts, und `BankboteServiceTest` prüft Log und Health mit Mandatsreferenz, Gläubiger-ID und Ende-zu-Ende-Referenz.

## Kontoauszüge

Nur, wenn `bankbote.statements.directory` gesetzt ist ([Betrieb](betrieb.md#elektronische-kontoauszüge)).

**Was Bankbote lesen kann:** alles, was im eingehängten Verzeichnis liegt und für den Benutzer 65532 lesbar ist. Geliefert wird davon nur, was unter dem Ordner einer zugeordneten IBAN liegt, die Regeln zu Endung und Größe erfüllt und eine reguläre Datei ist; jeder Auszug geht an das eine Ziel seines Kontos, wie dessen Umsätze. Symbolischen Links folgt Bankbote nie, auch nicht beim Öffnen, und es verlässt das Verzeichnis nicht. Es schreibt dort nichts.

**Nur den Ordner der Kontoauszüge einhängen, nur lesend.** Das Volume `/data` des Hibiscus Servers hält neben den Auszügen die Konfiguration, den Schlüsselspeicher mit dem privaten Schlüssel des Servers (`/data/cfg/jameica.keystore`) und die verschlüsselten Zugänge zur Bank. Bankbote braucht davon nichts; ein Fehler in Bankbote oder eine falsche Konfiguration soll davon nichts erreichen können. Eingehängt wird deshalb nur `hibiscus/kontoauszuege`, als `subPath` und `readOnly`, siehe das [Beispiel für Kubernetes](betrieb.md#kubernetes-neben-dem-hibiscus-server). Schreibend eingehängt könnte ein fehlerhaftes Bankbote Auszüge verändern, die Hibiscus nicht wieder abruft.

**Was der Dienstbenutzer in ERPNext dazu darf, im Modus `attachment`:** Write auf genau die Bankkonten, die mit ihm geteilt sind ([Rechte für Kontoauszüge](betrieb.md#rechte-für-kontoauszüge)). Damit kann der Schlüssel diese Bankkonten auch ändern, etwa ihre IBAN oder ihr Sachkonto; ERPNext hält das in der Versionshistorie fest. Andere Bankkonten, etwa die von Lieferanten, kann er nicht ändern. Write auf Bank Account in der Rolle gäbe dagegen alle Bankkonten der Site frei; das ist nicht vorgesehen. Wie jeder System User darf der Dienstbenutzer außerdem Ordner anlegen und seine eigenen Dateien ändern, öffentlich machen und löschen. Bankbote lädt nur hoch, immer privat, und prüft jede Antwort: Hält ERPNext eine Datei nicht privat und am richtigen Bankkonto, liefert Bankbote an dieses Ziel keine weiteren Auszüge in diesem Lauf.

**Im Modus `document`** ([Anhang oder Dokument](betrieb.md#anhang-oder-dokument)) gilt der vorige Absatz nicht. Der Dienstbenutzer braucht dann nur die Rolle „Bankbote“ der [App](app.md): Bankumsätze lesen, anlegen und einreichen, Bankkonten lesen und Bank Statements lesen und anlegen. Write auf ein Bankkonto braucht er nicht, kein Bankkonto wird mit ihm geteilt, und er kann keines ändern (HTTP 403, belegt mit `erpnextTest`). Ein Bank Statement kann er weder ändern noch löschen; die Rolle hat auf den DocType kein Write und kein Delete. Die Datei legt die App selbst privat an und hängt sie an das neue Dokument. Hat das Bankkonto schon ein Bank Statement mit demselben Inhalt, legt die App nichts an. Bankbote prüft jede Antwort wie im Modus `attachment`.

**Wer die Auszüge im Modus `document` sieht:** wer Bank Statement lesen darf, laut DocType der App Accounts User, Accounts Manager, Auditor, System Manager und die Rolle Bankbote; die Datei ist privat und nur angemeldet abrufbar. Accounts User liest Liste, Dokument und Datei, legt aber keines an, ändert und löscht keines (HTTP 403, belegt mit `erpnextTest`). Sehen kann ein Bank Statement also auch, wer das Bankkonto selbst nicht lesen darf, aber eine dieser Rollen hat; eine User Permission auf Company beschränkt das auf die Unternehmen des Benutzers, siehe [App](app.md).

**Wer die Auszüge im Modus `attachment` in ERPNext sieht:** jeder Benutzer, der das Bankkonto lesen darf, und sonst niemand; die Datei ist privat und nur angemeldet abrufbar. Log und Health-Ausgabe enthalten nur maskierte IBANs und Zähler, nie Namen, Pfade oder Inhalte von Dateien. Der Name der Datei in ERPNext enthält die volle IBAN; sie steht dort ohnehin im Bankkonto.

## Die Endpunkte

`POST /notify` (für den Hibiscus Server) und `POST /run` lösen einen Lauf aus. Der Hibiscus Server kann bei seiner Benachrichtigung keine Anmeldung mitschicken. Die Endpunkte sind deshalb so gebaut, dass eine Anmeldung nichts schützen müsste:

- **Annahme:** Bankbote läuft im Netzwerk-Namespace des Hibiscus Servers, und in diesem Namespace laufen nur Prozesse, denen man das Master-Passwort ohnehin anvertraut.
- Bankbote lauscht als Vorgabe nur auf `127.0.0.1`. Auch wenn der Server breiter lauscht, antworten `/notify` und `/run` nur Aufrufen von einer Loopback-Adresse und sonst mit 403.
- Für Proben von außerhalb gibt es einen eigenen Probe-Port, als Vorgabe aus. Er beantwortet nur `GET` und `HEAD` von `/actuator/health/liveness` und `/actuator/health/readiness` mit dem Status allein und alles andere, auch `/notify`, `/run` und den Health-Endpunkt mit dem letzten Lauf, mit 404 ([Proben](betrieb.md#proben)).
- Die Endpunkte nehmen keine Eingaben an. Den Rumpf der Benachrichtigung, das Konto als JSON, liest Bankbote nicht; ein Aufruf kann weder ein Konto, ein Ziel noch einen Zeitraum wählen.
- Das Schlimmste, was ein Aufruf bewirken kann, ist ein Lauf, der nichts doppelt liefert. Läufe kommen nie gleichzeitig, und alle Aufrufe während eines Laufs oder einer Wartezeit ergeben zusammen höchstens einen weiteren.

## Was Bankbote nicht schützt

- **Wer den Namespace oder den Hibiscus Server übernimmt**, hat das Master-Passwort und alle Konten; das gilt mit und ohne Bankbote.
- **Wer die Konfiguration oder die Dateien mit Geheimnissen ändern kann**, kann Konten anderen Zielen zuordnen. Sie gehören nur lesend eingehängt und in die Hand derselben Personen, die den Hibiscus Server betreiben.
- **Ein ERPNext, dem ein Konto zugeordnet ist**, sieht dessen Umsätze vollständig. Die Zuordnung ist die Grenze.
- Bankbote prüft nicht, ob die Bank richtig gebucht hat, und gleicht nichts ab.

Sicherheitslücken bitte nicht öffentlich melden, sondern wie in [SECURITY.md](../SECURITY.md) beschrieben.
