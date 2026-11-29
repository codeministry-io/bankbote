# Betrieb

> Bankbote ist noch nicht gegen einen echten Hibiscus Server oder ein echtes ERPNext gelaufen. Diese Seite beschreibt den vorgesehenen Betrieb; die Schritte, die nur mit echten Systemen prüfbar sind, sind als solche genannt.

## Das Image

`ghcr.io/encircle360-oss/bankbote-connector:<version>`, das Image des Dienstes Bankbote Connector, enthält nur das native Image `/bankbote` auf einer Basis ohne Shell, die nichts außer glibc, CA-Zertifikaten und Zeitzonen hat. Es läuft als Benutzer `nonroot` (UID 65532), für `linux/amd64` und `linux/arm64`. Ein Release bringt dazu je Plattform eine SBOM (SPDX) und eine Provenienz-Attestierung, prüfbar mit `gh attestation verify oci://ghcr.io/encircle360-oss/bankbote-connector:<version> --owner encircle360-oss`. Bis 0.3.0 hieß das Image `ghcr.io/encircle360-oss/bankbote`, siehe [Von 0.3.x auf 0.4.0](#von-03x-auf-040-neuer-name-des-images). Selbst bauen lässt sich das Image im Wurzelverzeichnis des Repositories mit `docker build -f connector/Containerfile -t bankbote-connector connector`; das native Image braucht beim Bauen mehrere GB Arbeitsspeicher.

Ohne Container läuft Bankbote als ausführbares Jar mit Java 25 oder als dasselbe native Programm, das im Image liegt; beide trägt jedes Release ab 0.4.1, siehe [Ohne Container betreiben](ohne-container.md).

Das native Image startet in Sekundenbruchteilen und braucht wenig Speicher; eine JVM gibt es im Image nicht.

Das Arbeitsverzeichnis des Images ist `/`. Spring liest deshalb `/config/application.yaml` ohne weiteres Argument, siehe [Konfiguration](konfiguration.md).

**Gehärtet betreiben.** Bankbote braucht keine Capabilities, keine neuen Rechte und kein beschreibbares Root-Dateisystem, wohl aber ein **beschreibbares `/tmp`**: Der eingebettete Tomcat legt dort beim Start sein Arbeitsverzeichnis an und startet ohne es nicht (`Unable to create tempDir. java.io.tmpdir is set to /tmp`). Ein kleines tmpfs genügt; Bankbote schreibt sonst nichts:

```bash
docker run --read-only --tmpfs /tmp --cap-drop ALL --security-opt no-new-privileges \
  --network container:hibiscus \
  -v ./config:/config:ro -v ./secrets:/run/secrets:ro \
  ghcr.io/encircle360-oss/bankbote-connector:<version>
```

So startet der Rauchtest der CI das Image auf beiden Plattformen. In Kubernetes ist das ein `emptyDir` auf `/tmp`, siehe [Kubernetes](#kubernetes-neben-dem-hibiscus-server).

## Netzwerk-Namespace

Bankbote lauscht auf `127.0.0.1:8089` und ist dafür gedacht, im **Netzwerk-Namespace des Hibiscus Servers** zu laufen, sodass beide sich über Loopback erreichen und sonst niemand Bankbote:

- **Kubernetes:** Bankbote als zweiter Container im Pod des Hibiscus Servers. Beide teilen den Namespace; `https://127.0.0.1:8080` ist der Hibiscus Server, `http://127.0.0.1:8089` ist Bankbote.
- **docker:** `docker run --network container:<hibiscus>` oder in compose `network_mode: "service:hibiscus"`.

In compose, gehärtet:

```yaml
services:
  hibiscus:
    image: ghcr.io/encircle360-oss/hibiscus-server:<version>
    # Datenbank, Volumes und Master-Passwort wie in der Dokumentation dieses Images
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

Eine Health-Prüfung von docker oder compose (`HEALTHCHECK`, `healthcheck:`) geht nicht: Sie läuft als Befehl im Container, und das Image hat weder Shell noch `curl`.

Ausgehend braucht Bankbote HTTPS zu jeder ERPNext-Site, sonst nichts. Eine Netzwerkrichtlinie kann den ausgehenden Verkehr auf genau diese Adressen beschränken.

## Dateien

| Pfad im Container | Inhalt |
|---|---|
| `/config/application.yaml` | die Konfiguration, siehe [Konfiguration](konfiguration.md); optional, wenn alles aus Umgebungsvariablen oder Argumenten kommt |
| frei wählbar, etwa `/run/secrets/…` | Master-Passwort, Zertifikat des Hibiscus Servers, je Ziel API-Schlüssel und -Geheimnis, je PayPal-Händler Client-ID und Secret, je eine Datei |
| `/tmp` | beschreibbar, etwa als tmpfs: Arbeitsverzeichnis des eingebetteten Tomcat |
| frei wählbar, etwa `/statements` | nur mit [Kontoauszügen](#elektronische-kontoauszüge): der Ordner `hibiscus/kontoauszuege` aus `/data` des Hibiscus Servers, nur lesend, etwa `-v ./hibiscus-data/hibiscus/kontoauszuege:/statements:ro`, wenn `/data` ein Verzeichnis `./hibiscus-data` des Hosts ist. Beide Images laufen als Benutzer 65532; was Hibiscus ablegt, kann Bankbote also lesen |

Die Dateien muss der Benutzer 65532 lesen können; nur lesend einhängen. In Kubernetes passen Secrets als Volume; das Master-Passwort sollte ein eigenes Secret sein, das nur dieser Pod einhängt.

Bankbote liest Geheimnisse nur beim Start. Nach einem Wechsel eines Schlüssels Bankbote neu starten.

## Das Zertifikat des Hibiscus Servers

Bankbote vertraut beim Hibiscus Server genau einem Zertifikat. Jameica erzeugt es beim ersten Start selbst, selbst signiert, mit `CN=<Name>, O=Jameica Certificate` und ohne subjectAlternativeName, und hält es unter dem Eintrag `jameica` im Schlüsselspeicher `/data/cfg/jameica.keystore`, den das Master-Passwort öffnet.

Am sichersten kommt das Zertifikat **aus dem Schlüsselspeicher**, ohne der Verbindung trauen zu müssen. Mit dem Image `ghcr.io/encircle360-oss/hibiscus-server` und dem `keytool` eines JDK:

```bash
docker cp hibiscus:/data/cfg/jameica.keystore ./jameica.keystore
keytool -exportcert -rfc -alias jameica -keystore jameica.keystore \
  -storepass:file /run/secrets/hibiscus/master-password > certificate.pem
rm jameica.keystore
```

Die Kopie des Schlüsselspeichers enthält den privaten Schlüssel des Servers; sie gehört sofort wieder gelöscht.

Wer das Zertifikat über die Verbindung holt, aus dem gemeinsamen Namespace, vergleicht seinen Fingerabdruck mit dem aus dem Schlüsselspeicher (`keytool -list -v -alias jameica -keystore …`), bevor die Datei in Bankbote kommt:

```bash
openssl s_client -connect 127.0.0.1:8080 -showcerts </dev/null 2>/dev/null \
  | openssl x509 -outform PEM > certificate.pem
openssl x509 -in certificate.pem -noout -fingerprint -sha256
# or without openssl: keytool -printcert -sslserver 127.0.0.1:8080 -rfc > certificate.pem
```

Web-Admin zeigt den Fingerabdruck des eigenen Zertifikats nicht: Die Liste der Zertifikate dort (`/webadmin/`, ebenso `/webadmin/rest/certs/list`) enthält nur die Zertifikate, denen Jameica vertraut, nicht das eigene. Die Integrationstests holen das Zertifikat aus dem Schlüsselspeicher und prüfen, dass der Server genau dieses vorlegt.

Erzeugt Jameica ein neues Zertifikat, etwa auf einem neuen Volume, verweigert Bankbote die Verbindung, bis die neue Datei eingehängt und Bankbote neu gestartet ist.

## Der Hibiscus Server

- Das Web-Admin von Jameica muss laufen, mit HTTPS und Anmeldung, wie vorgegeben (`listener.http.ssl=true`, `listener.http.auth=true`). Bankbote liest die JSON-Beans unter `/webadmin/rest/hibiscus/…`.
- `json.indent` größer als 0 lassen (Vorgabe 2), damit der Server `application/json` sendet; er sendet ihn ohne `charset`, schreibt aber UTF-8, und so liest Bankbote ihn. Ohne Inhaltstyp liest Bankbote die Antwort als ISO-8859-1.
- Direkt nach dem Start lehnt der Server für einen Moment Verbindungen ab, schließt den TLS-Handshake oder antwortet mit HTTP 500, weil er die JSON-Beans erst nach dem Webserver registriert. Startet Bankbote zusammen mit ihm, kann der erste Lauf daran scheitern; Bankbote wiederholt einen Lauf, der die Quelle nicht lesen konnte, einmal nach `bankbote.notify-delay`. Ein gesetztes `bankbote.backfill-from` geht dabei nicht verloren, siehe [Nachholen](#nachholen).
- Der Benutzername ist beliebig, darf aber nicht leer sein; mit leerem Namen antwortet der Server 401, und Bankbote startet mit leerem `bankbote.hibiscus.username` gar nicht.
- **Benachrichtigung:** Die Benachrichtigungs-URL des Hibiscus Servers (`notify.url`) auf `http://127.0.0.1:8089/notify` setzen. Mit dem Image [hibiscus-server-image](https://github.com/encircle360-oss/hibiscus-server-image) geschieht das über dessen Umgebungsvariable `HIBISCUS_NOTIFY_URL`: Das Image schreibt die Einstellung bei jedem Start aus ihr neu, ein Eintrag in der Weboberfläche des Servers hält dort nur bis zum nächsten Neustart. Die Benachrichtigung kommt je Konto nach dem Saldenabruf; ist „Saldo abrufen“ für ein Konto aus, kommt sie nicht, und der Zeitplan holt dessen Umsätze. Einzelheiten unter [Hibiscus Server](hibiscus.md#die-benachrichtigung-notifyurl).
- Vorgemerkte Umsätze darf der Server abrufen oder nicht (`umsatz.fetchnotbooked`, beim Payment-Server vorgegeben `false`); Bankbote liefert sie nie.

## Der Dienstbenutzer in ERPNext

In jedem ERPNext einen eigenen Benutzer nur für Bankbote anlegen, als *System User*, mit einer eigenen Rolle, etwa „Bankbote“, und nur dieser Rolle, und für ihn unter *API Access* Schlüssel und Geheimnis erzeugen. Die Rechte der Rolle im *Role Permissions Manager* setzen, nicht in der DocType-Definition:

| DocType | Rechte |
|---|---|
| Bank Transaction | Read, Create, Submit |
| Bank Account | Read |

Die Suite `erpnextTest` legt genau diese Rolle in einem echten ERPNext 16.61 an und belegt (siehe [Entwicklung](entwicklung.md#integrationstests)):

- **Genug:** Mit diesen Rechten liest Bankbote die Bankkonten aller Unternehmen der Site, findet vorhandene Umsätze und legt Umsätze mit `docstatus` 1 an, die ERPNext in derselben Anfrage einreicht. Weitere Rechte, etwa auf Currency oder Company, braucht das nicht; das Unternehmen ergänzt ERPNext selbst aus dem Bankkonto.
- **Einen Entwurf einreichen kann die Rolle nicht:** Das braucht das Recht Write auf Bank Transaction (HTTP 403 mit `PUT … {"docstatus": 1}` wie mit `frappe.client.submit`). Bankbote reicht deshalb keinen Entwurf ein. Hält ERPNext eine `transaction_id` von Bankbote als Entwurf, etwa von Hand angelegt, zählt der Umsatz als fehlgeschlagen mit der Meldung `… holds b1-…-1 as a draft; submit or delete it there`, und Bankbote legt ihn nicht ein zweites Mal an. Den Entwurf reicht ein Mensch ein oder löscht ihn.
- **Nicht mehr:** Der Schlüssel liest keine Ausgangsrechnungen, Buchungen (GL Entry), Kunden, Sachkonten und keine Benutzer im Einzelnen (HTTP 403), legt keine Bankkonten an, ändert und löscht keine (403) und storniert und löscht keine Bankumsätze (403). **Die Namen** aller Benutzer (ihre E-Mail-Adressen) und aller Unternehmen der Site kann er auflisten; das erlaubt Frappe jedem System User.

Für ein ERPNext mit mehreren Unternehmen kann eine User Permission auf *Company* den Benutzer zusätzlich auf die Unternehmen beschränken, deren Konten Bankbote liefert; das ist nicht getestet.

**Mit der App Bankbote** ([App](app.md)) muss die Rolle nicht von Hand angelegt werden: Die App bringt die Rolle „Bankbote“ mit diesen Rechten mit und dazu Read und Create auf ihren DocType Bank Statement. Eine schon von Hand angelegte Rolle gleichen Namens bleibt dabei richtig; das belegt der Workflow App mit einer echten Site ([App](app.md)). Die Suite `erpnextTest` gibt dem Dienstbenutzer nur die Rolle der App und belegt, dass sie für Umsätze und Kontoauszüge genügt.

### Rechte für Kontoauszüge

Nur nötig, wenn Bankbote [Kontoauszüge](#elektronische-kontoauszüge) liefert. Ohne `bankbote.statements.directory` bleibt die Rolle, wie oben.

Dieser Abschnitt gilt für Ziele mit `statement-mode: attachment`, die Vorgabe. Für ein Ziel mit `statement-mode: document` braucht der Dienstbenutzer nur die Rolle „Bankbote“ der App und kein geteiltes Bankkonto, siehe [Anhang oder Dokument](#anhang-oder-dokument).

Eine Datei an ein Dokument hängen erlaubt Frappe 16 nur, wer **dieses Dokument schreiben** darf: `upload_file` und `frappe.client.attach_file` prüfen es vorher (`frappe/handler.py`, `check_write_permission`), und jedes Anlegen eines File-Dokuments mit `attached_to_*` prüft es noch einmal (`frappe/core/doctype/file/file.py`, `validate_attachment_references`). Die Rolle oben mit Read auf Bank Account reicht dafür nicht. Am kleinsten ist:

| Was | Wie | Belegt mit |
|---|---|---|
| Write auf genau die Bankkonten, die Bankbote beliefert | in ERPNext jedes dieser Bankkonten öffnen, *Teilen* (Share) mit dem Dienstbenutzer, „Kann schreiben“ (Can Write); die Rolle bleibt bei Read auf Bank Account | Anhängen an ein geteiltes Bankkonto 200, an ein nicht geteiltes 403 |

Was es dazu nicht braucht, weil Frappe es jedem System User gibt (Rolle „All“ auf File mit Read, Create, Write und Delete):

- **Anhänge eines Bankkontos lesen:** Liste von File mit `attached_to_doctype` und `attached_to_name` mit der Rolle wie oben: 200. Frappe zeigt die Anhänge der DocTypes, die der Benutzer lesen darf.
- **Den Ordner anlegen:** `frappe.core.api.file.create_new_folder` mit der Rolle wie oben: 200. Der Ordner gehört dann dem Dienstbenutzer.

Was die Suite `erpnextTest` (`ErpNextStatementsIT`) dazu in einem echten ERPNext 16.61 belegt hat:

| Versuch | Ohne Write auf das Bankkonto | Folgen |
|---|---|---|
| `frappe.client.attach_file` an das Bankkonto | 403 | – |
| `upload_file` mit `doctype` und `docname` | 403 | – |
| `POST /api/resource/File` mit `attached_to_doctype` und `attached_to_name` | 403 | – |
| Datei ohne Anhang hochladen, privat, im Ordner | 200 | nur der Dienstbenutzer und der Administrator sehen sie; ein Benutzer mit der Rolle Accounts User bekommt 403 auf Dokument und Datei und sieht sie in der Liste des Ordners nicht. Unbrauchbar für die Buchhaltung |
| dieselbe Datei danach mit `attached_to_*` versehen | 403 | – |
| Write auf Bank Account in der **Rolle** | Anhängen 200 | der Schlüssel darf **jedes** Bankkonto der Site ändern, auch die von Lieferanten und Kunden, etwa deren IBAN (`PUT` 200). Nicht empfohlen |
| Write durch **Teilen** einzelner Bankkonten | Anhängen 200, an andere 403 | der Schlüssel darf genau diese Bankkonten ändern (`PUT` 200), andere nicht (403). ERPNext führt Änderungen an Bankkonten in der Versionshistorie mit dem Dienstbenutzer als Urheber |

Ein angehängter privater Auszug ist für jeden lesbar, der das Bankkonto lesen darf (Accounts User: Dokument und Download 200), und für niemanden sonst. Dazu kann jeder System User, also auch der Dienstbenutzer, Dateien, die er selbst hochgeladen hat, öffentlich machen und löschen; Bankbote tut beides nie.

Lehnt ERPNext das Anhängen mit 403 ab, zählt Bankbote die Auszüge dieses Kontos als fehlgeschlagen mit der Meldung `… refused to attach a statement to the bank account (HTTP 403); the service user needs write access to this Bank Account` und macht mit dem nächsten Konto weiter.

Für jedes Konto braucht das ERPNext genau ein Bankkonto mit „Is Company Account“ und der IBAN des Kontos, mit oder ohne Leerzeichen. Gibt es keines oder mehrere, liefert Bankbote für dieses Konto nichts und nennt das in der Zusammenfassung.

**Die Adresse muss die Site nennen.** Frappe wählt die Site nach dem Host der Anfrage. `bankbote.targets[n].url` ist deshalb die Adresse, unter der die Site heißt, etwa `https://erp.unternehmen-a.example.com`; die Adresse eines Containers oder eine IP-Adresse beantwortet ERPNext mit 404, solange kein Reverse Proxy davor den Host der Site setzt.

Zum ersten Prüfen gegen ein echtes ERPNext eignet sich eine Kopie der Site mit einem Konto und `backfill-from` auf wenige Tage:

1. Bankbote starten und das Log des ersten Laufs lesen.
2. In der Kopie die angelegten Bankumsätze ansehen: Unternehmen, Bankkonto, Beträge, Seite, Zweck, Referenz, Gegenkonto, eingereicht.
3. `curl -X POST http://127.0.0.1:8089/run` und prüfen, dass der zweite Lauf alles als vorhanden zählt.

## Elektronische Kontoauszüge

Hibiscus kann die elektronischen Kontoauszüge (PDF) eines Kontos abrufen und legt sie als Dateien ab, als Vorgabe unter `/data/hibiscus/kontoauszuege/<IBAN>/<Jahr>/<Jahr>-<Nummer>.pdf`, siehe [Hibiscus Server](hibiscus.md#elektronische-kontoauszüge). Eine Schnittstelle dafür hat der Server nicht. Ist `bankbote.statements.directory` gesetzt, liest Bankbote dieses Verzeichnis und hängt jeden Auszug als **private Datei an das Bankkonto** (Bank Account) des Kontos in dessen ERPNext, im Ordner `bankbote.statements.folder` des Dateimanagers (vorgegeben `Home/Kontoauszüge`). Ohne den Schlüssel ändert sich nichts.

**In Hibiscus einschalten.** Je Konto in der Web-Konsole „Elektr. Kontoauszüge abrufen“ ankreuzen **und** das Intervall setzen. Das Intervall (`kontoauszug.interval`) steht als Vorgabe auf „nie“, und die Web-Konsole hat kein Feld dafür. Es lässt sich im Desktop-Client von Hibiscus setzen oder in der Datenbank des Servers als Zeile der Tabelle `property` mit dem Namen `meta.konto.<ID des Kontos>.kontoauszug.interval` und einem der Werte `always`, `weekly`, `biweekly` oder `monthly`. Ablageort, Ordner-Vorlage `${iban}/${jahr}` und Namens-Vorlage nicht ändern; Bankbote erwartet als erste Ebene den Ordner mit der IBAN. Aus dem Quelltext von Hibiscus belegt, gegen eine echte Bank nicht geprüft.

**Was Bankbote liest:**

- Unter dem Verzeichnis je Konto den Ordner, dessen Name die IBAN ist, mit allem darunter. Ordner von Konten ohne Zuordnung, Ordner, die keine IBAN sind, und Dateien direkt im Verzeichnis gehen nirgendwohin und stehen in der Zusammenfassung.
- Nur reguläre Dateien mit einer Endung aus `bankbote.statements.extensions` (vorgegeben `pdf`) und höchstens `bankbote.statements.max-size` (vorgegeben 20 MB). Größere zählen als fehlgeschlagen, andere Endungen als übersprungen.
- Symbolische Links folgt Bankbote nie, weder beim Suchen noch beim Lesen; ein Link zählt als übersprungen. Versteckte Dateien und Ordner (Name mit `.` am Anfang) übergeht es. Eine Datei, die sich in der letzten Minute geändert hat, wartet auf den nächsten Lauf, weil Hibiscus sie noch schreiben könnte.
- Das Verzeichnis ist für Bankbote nur lesbar; es schreibt, benennt und löscht dort nie etwas.

**Wann und wie geliefert wird.** Nach den Umsätzen eines Ziels, je Konto, in jedem Lauf alle Auszüge des Kontos, nicht nur die des Fensters. Was ein Auszug kann, hält keinen Umsatz auf. Ein Ziel, das in diesem Lauf für Umsätze angehalten ist, bekommt auch keine Auszüge. Liest der Lauf die Quelle nicht, liefert er auch keine Auszüge.

- **Schon vorhanden** ist ein Auszug, wenn am Bankkonto eine Datei mit demselben Inhalt hängt, verglichen über `content_hash`, den MD5 des Inhalts, den Frappe beim Hochladen selbst berechnet. Bankbote fragt ERPNext vor dem Hochladen danach und hat keinen eigenen Zustand. Ein zweiter Lauf lädt nichts hoch; derselbe Auszug für zwei Konten kommt an beide; ein Auszug, dessen File-Dokument in ERPNext gelöscht wurde, kommt wieder.
- **Der Name** in ERPNext ist `<IBAN>_<Dateiname>`, etwa `DE17123456780000000001_2026-010.pdf`. Der Name dient nur dem Menschen: Frappe benennt eine Datei um, wenn der Name auf der Platte schon vergeben ist, und legt gleiche Inhalte nur einmal ab. Beides belegt `ErpNextStatementsIT`.
- **Geprüft** wird jede Antwort: Die Datei muss privat sein (`is_private`, Adresse unter `/private/files/`), am richtigen Bankkonto hängen, den gesendeten Inhalt tragen und im Ordner liegen. Sonst liefert Bankbote an dieses Ziel in diesem Lauf keine Auszüge mehr.
- **Der Ordner** wird angelegt, wenn er fehlt, auch mehrere Ebenen unter `Home`; das erlaubt Frappe jedem System User. Lässt ein ERPNext es nicht zu, meldet Bankbote `… does not let the service user create the folder … (HTTP 403); create it there`; dann den Ordner in ERPNext anlegen.
- **Rechte:** Anhängen braucht Write auf das Bankkonto, siehe [Rechte für Kontoauszüge](#rechte-für-kontoauszüge).
- Frappe liest jede PDF-Datei beim Hochladen; eine Datei, die keine gültige PDF ist, lehnt es ab (HTTP 500 mit `PdfReadError` oder `PdfStreamError`). Bankbote zählt sie als fehlgeschlagen und liefert die übrigen weiter. Laut Quelltext lehnt Frappe außerdem Dateien über seiner eigenen Grenze ab (System Settings, „Max File Size“, ohne Eintrag 25 MB; `frappe/core/api/file.py`, `get_max_file_size`); `bankbote.statements.max-size` sollte darunter bleiben.

### Strukturierte Bankdaten

Mit der App Bankbote in der Site trägt jeder neue Bankumsatz zusätzlich Ende-zu-Ende-Referenz, Mandatsreferenz, Gläubiger-ID, Geschäftsvorfallcode, Textschlüsselergänzung und Purpose Code vom Hibiscus Server und die Bankreferenz und den zugehörigen Datensatz von PayPal, in eigenen Feldern im zugeklappten Abschnitt „Strukturierte Bankdaten“ ([App](app.md#strukturierte-bankdaten), Quellen in [Architektur](architektur.md#strukturierte-bankdaten)). Die Rolle braucht dafür kein weiteres Recht.

**Ein Ziel ohne die App** bekommt seine Umsätze wie bisher, mit allen Feldern von ERPNext und ohne die strukturierten Bankdaten; die Ende-zu-Ende-Referenz steht dort wie immer in `reference_number`. Das ist kein Fehler. Bankbote fragt die App einmal je Ziel und Lauf, bevor es den ersten neuen Umsatz anlegt, und sendet die Felder nur, wenn sie sie nennt; ERPNext würde sie sonst ohne Fehler übergehen. Im Log steht dann einmal je Lauf eine Zeile wie

```text
target unternehmen-a: structured bank data is not stored there: it has no Bankbote app
```

und in der Health-Ausgabe beim Ziel `"note": "structured bank data is not stored there: it has no Bankbote app"`. Andere Gründe sind eine ältere App (`its Bankbote app is older and has none`), eine andere API (`its Bankbote app speaks API 2`) oder eine Antwort, die Bankbote nicht lesen kann. Ist die App da und nennt sie nur einen Teil der Felder, etwa weil ein Feld gleichen Namens von Hand angelegt war, nennt der Hinweis die fehlenden Felder. Antwortet `ping` gar nicht, mit HTTP 5xx oder einer Weiterleitung, hält das Ziel für diesen Lauf an wie bei jeder anderen Anfrage.

**Umsätze, die schon in ERPNext sind**, bekommen die Felder nicht nachträglich: Bankbote ändert keine vorhandene Zeile, und ob ein Umsatz da ist, entscheidet nur `transaction_id`. Nach dem Installieren der App tragen also nur die Umsätze, die danach neu ankommen, strukturierte Bankdaten. Wer sie auf früher gelieferten Zeilen braucht, etwa auf einem Testsystem, kann diese Bankumsätze in ERPNext stornieren und löschen; der nächste Lauf liefert sie, soweit sie im Fenster liegen (`lookback-days`, sonst einmal mit `backfill-from`), neu mit den Feldern. Abgeglichene Zeilen müssen dafür erst aus dem Abgleich gelöst werden; in einem produktiven System mit Buchungen ist das meist nicht ratsam.

### Anhang oder Dokument

Je Ziel wählt `bankbote.targets[n].statement-mode`, wie die Auszüge ankommen ([Konfiguration](konfiguration.md#ziele)):

| | `attachment` (Vorgabe) | `document` |
|---|---|---|
| in ERPNext | private Datei am Bankkonto, im Ordner `bankbote.statements.folder` | ein Dokument „Bank Statement“ (deutsch „Kontoauszug“) je Auszug mit privater Datei, Bankkonto, Unternehmen und, wo der Pfad es hergibt, Jahr und Nummer |
| braucht | nur ERPNext 16 | die App Bankbote aus diesem Repository in der Site, siehe [App](app.md) |
| Rechte des Dienstbenutzers | die Rolle oben und Write auf die belieferten Bankkonten durch Teilen, siehe [Rechte für Kontoauszüge](#rechte-für-kontoauszüge) | nur die Rolle „Bankbote“, die die App mitbringt; kein Bankkonto muss geteilt werden |
| vorhanden ist ein Auszug, wenn | am Bankkonto eine Datei mit seinem MD5 (`content_hash`) hängt | das Bankkonto ein Bank Statement mit seinem SHA-256 (`content_sha256`) hat |
| Ordner im Dateimanager | wird angelegt, wenn er fehlt | keiner |
| wer ihn sieht | wer das Bankkonto lesen darf | wer Bank Statement lesen darf: Accounts User, Accounts Manager, Auditor, System Manager und die Rolle Bankbote (DocType der App); eine User Permission auf Company beschränkt das |

**Im Modus `document`** fragt Bankbote je Ziel und Lauf vor dem ersten Auszug die App (`bankbote.api.ping`), wenn es sie nicht schon für die Umsätze dieses Laufs gefragt hat. Fehlt sie, hat sie eine andere Version der Schnittstelle als 1 oder antwortet sie unlesbar, bekommt das Ziel in diesem Lauf keine Auszüge, und die Zusammenfassung nennt den Grund, etwa `ERPNext unternehmen-a has no Bankbote app: its ping answered HTTP 417; install the app there or use the statement mode attachment`. Die Umsätze sind dann schon geliefert. Bankbote hängt in diesem Fall nie ersatzweise Dateien an. Dann liest es die Bank Statements des Bankkontos (Name und `content_sha256`) und übergibt jeden fehlenden Auszug mit `bankbote.api.deliver_statement`: Bankkonto, Datei mit ihrem Namen an der Quelle (etwa `2026-010.pdf`), Pfad unter dem Ordner des Kontos (`source_path`, etwa `2026/2026-010.pdf`) und Jahr und Nummer nur, wenn der Pfad der Vorgabe von Hibiscus folgt ([Hibiscus Server](hibiscus.md#elektronische-kontoauszüge)). Jede Antwort wird geprüft: richtiges Bankkonto, der gesendete SHA-256, eine private Datei unter `/private/files/`. Sonst bekommt das Ziel in diesem Lauf keine Auszüge mehr.

| Antwort der App | Folge |
|---|---|
| HTTP 403 | die Auszüge dieses Kontos, mit dem Hinweis auf die Rolle Bankbote und das Leserecht auf das Bankkonto |
| HTTP 404, Bankkonto unbekannt | die Auszüge dieses Kontos |
| HTTP 417: kein Bankkonto des Unternehmens, keine oder leere Datei, keine lesbare PDF, Jahr außerhalb 1000 bis 9999, Endung, die die System Settings nicht erlauben, größer als „Max File Size“ der System Settings | nur diese Datei |
| HTTP 413: die Anfrage ist größer als `max_file_size` der Site (`site_config.json`, ohne Eintrag 25 MB); Frappe bricht sie ab, bevor die App sie sieht | nur diese Datei, mit der Meldung `… refused a statement as larger than the site accepts (HTTP 413); raise max_file_size of the site or lower bankbote.statements.max-size` |
| `created: false`, obwohl die Liste ihn nicht zeigte | zählt als vorhanden: ein anderer Lauf hat ihn inzwischen geliefert |
| anderes Bankkonto, anderer SHA-256, nicht privat | keine Auszüge mehr an dieses Ziel in diesem Lauf |

Ein gelöschtes Bank Statement kommt beim nächsten Lauf wieder, wie eine gelöschte Datei im Modus `attachment`. Im Log steht bei einem Konto eines solchen Ziels `statements as documents: found …` statt `statements: found …`, im Health-Endpunkt beim Ziel `"statementMode": "document"`.

**Was die Suite `erpnextTest` (`ErpNextStatementDocumentsIT`) in einem echten ERPNext 16.61 mit der App aus diesem Repository belegt:**

- Eine Site ohne die App beantwortet `bankbote.api.ping` mit HTTP 417 und `ValidationError` (Frappe 16, `frappe/handler.py`, `execute_cmd`, und `frappe/__init__.py`, `get_attr`) und die Liste `Bank Statement` mit 403, weil Frappe das Recht vor dem DocType prüft; Bankbote fragt sie nur nach einem erfolgreichen `ping` und liefert ohne App keine Auszüge.
- Mit der App antwortet `ping` auf GET mit `app`, der Version der App, `api` 1 und den Feldern der strukturierten Bankdaten (`bank_transaction_fields`), genau denen, die der nachgebaute ERPNext der Unit-Tests nennt, auf POST mit 403.
- Mit der Rolle der App allein legt Bankbote einen eingereichten Bankumsatz mit Ende-zu-Ende-Referenz, Mandatsreferenz, Gläubiger-ID, Geschäftsvorfallcode, Textschlüsselergänzung und Purpose Code an; ein zweiter Lauf findet ihn und ändert ihn nicht. Ohne die App übergeht ERPNext dieselben Felder beim Anlegen mit HTTP 200 (`ErpNextIT`).
- Die Rolle „Bankbote“ der App allein genügt: Bankbote liest die Bankkonten und Bank Statements und legt Auszüge an, ohne dass ein Bankkonto mit dem Dienstbenutzer geteilt ist und ohne Ordner im Dateimanager. Ein Bankkonto ändern kann der Schlüssel nicht (403).
- Ein Bank Statement hat einen zufälligen Namen aus zehn Zeichen, das Unternehmen des Bankkontos, Jahr und Nummer aus dem Pfad oder 0, den Titel `<Bankkonto> <Jahr>/<Nummer>` oder `<Bankkonto> <Dateiname>`, und eine private Datei, die an ihm im Feld `file` hängt. Ein Dateiname mit Umlauten kommt über `filename*` unverändert an.
- Ein Benutzer mit nur der Rolle Accounts User liest Liste, Dokument und Datei und bekommt 403 beim Anlegen, Ändern und Löschen.
- Ein zweiter Lauf liefert nichts. Derselbe Auszug im Ordner zweier Konten wird zwei Bank Statements; wird eines gelöscht, bleibt die Datei des anderen abrufbar, und der nächste Lauf liefert genau das gelöschte neu.
- Die Antworten: `created` als Wahrheitswert, `is_private` als Zahl 1, der SHA-256 in 64 Kleinbuchstaben, die Datei unter `/private/files/`; derselbe Inhalt noch einmal gibt `created: false` und dasselbe Dokument, zwei gleiche Lieferungen zugleich ergeben ein Dokument. 404 für ein unbekanntes Bankkonto, 417 für ein Bankkonto, das keines des Unternehmens ist, eine leere Datei, keine lesbare PDF, ein Jahr außerhalb des Bereichs und eine ausdrücklich gesendete 0, 413 für eine Anfrage über 25 MB.

Nicht in dieser Suite belegt, sondern in den Tests der App ([App](app.md)): 403 für ein Bankkonto, das der Dienstbenutzer wegen einer User Permission nicht lesen darf, die Einschränkung durch User Permissions auf Company, die Endungen und „Max File Size“ der System Settings, PDF-Dateien mit JavaScript.

**Nachholen.** Ein fehlgeschlagener Auszug macht den Lauf nicht erfolgreich (Health `DOWN`), hält aber ein [Nachholen](#nachholen) nicht offen: Das Nachholen betrifft das Fenster der Umsätze, und Auszüge werden in jedem Lauf alle betrachtet.

## PayPal

> **Die PayPal-Quelle ist nie gegen ein echtes PayPal-Konto gelaufen.** Vor dem ersten echten Lauf die [Prüfliste](paypal.md#prüfliste-vor-dem-ersten-echten-lauf) an einer Kopie der Site durchgehen.

1. Bei PayPal im Developer Dashboard mit dem Geschäftskonto eine REST-App nur für Bankbote anlegen und Client-ID und Secret je in eine Datei schreiben, siehe [PayPal](paypal.md#scopes-und-die-app-bei-paypal).
2. Die Händler-ID (Payer-ID) aus den Kontoeinstellungen von PayPal unter `bankbote.paypal.merchants[n].merchant-id` eintragen, dazu je Währung ein Konto unter `bankbote.accounts` mit `paypal`, `currency` und `target`, siehe [Konfiguration](konfiguration.md#paypal).
3. In ERPNext die Bank „PayPal“, je Währung ein Sachkonto in dieser Währung und ein Bankkonto des Unternehmens ohne IBAN mit `PAYPAL:<HÄNDLER-ID>:<WÄHRUNG>` in *Bank Account No* anlegen, siehe [Einrichten in ERPNext](paypal.md#einrichten-in-erpnext).
4. **Netzwerk:** Bankbote braucht ausgehend HTTPS zu `api-m.paypal.com` (Port 443), für die Sandbox zu `api-m.sandbox.paypal.com`, sonst nichts von PayPal; PayPal ruft Bankbote nie auf.

Die Umsätze von PayPal kommen mit jedem Lauf: nach dem Start, nach Zeitplan und nach jeder Benachrichtigung des Hibiscus Servers; einen eigenen Zeitplan für PayPal gibt es nicht. Ohne Hibiscus Server reicht der Zeitplan (`bankbote.schedule`, vorgegeben stündlich).

Im Log steht je Lauf eine Zeile je Quelle und je Konto, etwa:

```text
source paypal-AB…MN: 2 account(s); read 2 of 2 pieces of the range
target unternehmen-a account PAYPAL:AB…MN:EUR: found 6, delivered 5, existing 0, pending 1, failed 0, with bank id 0; denied 0, holds 2, releases 2, unresolved releases 0, outside window 0, balance matches
```

Die Zähler nach dem Semikolon sagt die PayPal-Quelle; keiner von ihnen ist in `found` enthalten, außer den ungeklärten Freigaben, die zugleich unter `found` und `failed` zählen:

| Zähler | Bedeutung |
|---|---|
| `pending` | vorgemerkte Datensätze (`P`), die später noch gebucht werden können, auch ein Einbehalt, dessen Freigabe noch nicht gelesen ist; nie geliefert |
| `denied` | abgelehnte Datensätze (`D`); nie geliefert |
| `holds` | Einbehalte (`P`), deren Freigabe in derselben Lesung steht; nie geliefert und nicht mehr unter `pending` |
| `releases` | Freigaben eines Einbehalts, der in der Lesung oder den 29 Tagen davor steht; nie geliefert |
| `unresolved releases` | Datensätze, die wie eine Freigabe aussehen, aber keinem Einbehalt zuzuordnen sind; nie geliefert, zählen auch als `failed`, das Konto ist nicht erfolgreich |
| `outside window` | Datensätze, die PayPal für das erweiterte Fenster lieferte, die aber außerhalb des Fensters begannen |
| `balance` | Abgleich des Saldos: `matches`, `differs` oder `not checked` |

Was als Einbehalt und Freigabe gilt: [Einbehalte und ihre Freigaben](paypal.md#einbehalte-und-ihre-freigaben).

Im Health-Endpunkt steht bei einem PayPal-Konto `"account": "PAYPAL:AB…MN:EUR"` statt `iban`, dazu `"denied"`, `"holds"`, `"releases"`, `"unresolvedReleases"`, `"outsideWindow"` und `"balance"` (`matches`, `differs` oder `not checked`), bei der Quelle `"notes"` mit den Hinweisen zum Zeitraum. Ein Abgleich mit `differs` macht `delivery` bei `bankbote.paypal.balance-check: enforce` zu `DOWN`, siehe [Abgleich des Saldos](paypal.md#abgleich-des-saldos).

Fällt PayPal aus oder passen die Zugangsdaten nicht zur Händler-ID, bekommt nur dieser Händler nichts, siehe [Eine Quelle fällt aus](#eine-quelle-fällt-aus); die Meldung nennt den Händler maskiert, den HTTP-Status und den Namen des Fehlers bei PayPal.

## Nachholen

Bankbote schaut je Lauf `lookback-days` Tage zurück. Für ältere Umsätze, etwa beim ersten Einrichten, `bankbote.backfill-from` setzen und Bankbote neu starten:

```bash
docker run … ghcr.io/encircle360-oss/bankbote-connector:<version> --bankbote.backfill-from=2026-01-01
```

Jeder Lauf nach dem Start geht bis dorthin zurück, bis einer davon ganz durchgegangen ist: Jede Quelle ließ sich lesen, und jedes Ziel und jedes Konto lief ohne Fehler bei den Umsätzen; [Kontoauszüge](#elektronische-kontoauszüge) zählen dafür nicht. Erst danach gilt wieder `lookback-days`, und das Log meldet einmal `the backfill from 2026-01-01 is complete; runs go back 14 days from now on`. Bis dahin nennt die Zeile am Ende jedes Laufs den Tag (`run from 2026-01-01 …`), und der Health-Endpunkt zeigt `backfillFrom`, siehe [Health und Log](#health-und-log).

Mit mehreren Quellen bleibt das Nachholen offen, bis ein Lauf ab `backfill-from` alle gelesen hat; die Konten einer Quelle, die gelesen wurde, bekommen ihre älteren Umsätze schon vorher, und was dann schon in ERPNext ist, überspringen die späteren Läufe.

Neben einem Hibiscus Server, der noch startet, scheitert der erste Lauf oft, weil der Server noch nicht antwortet (siehe [Der Hibiscus Server](#der-hibiscus-server)). Das Nachholen übernimmt dann der wiederholte Lauf oder der nächste Lauf nach einer Benachrichtigung oder dem Zeitplan. Ebenso bekommt ein Ziel, das beim ersten Lauf nicht erreichbar war, die älteren Umsätze, sobald es wieder antwortet.

Was schon in ERPNext ist, wird übersprungen; das Nachholen lässt sich also gefahrlos wiederholen. Ein bleibender Fehler, etwa ein Umsatz, der sich nicht lesen lässt, oder ein Ziel, das dauerhaft ausfällt, lässt deshalb jeden Lauf den ganzen Zeitraum ab `backfill-from` erneut lesen. Das schadet nicht, dauert aber; dann die Ursache beheben oder `backfill-from` entfernen.

Ist das Nachholen fertig, den Schlüssel aus der Konfiguration entfernen. Sonst holt jeder Neustart den ganzen Zeitraum noch einmal nach, harmlos, aber langsam. Der Hibiscus Server gibt höchstens 9999 Tage zurück, PayPal drei Jahre; einen älteren Beginn schneidet die PayPal-Quelle dort ab und nennt das im Bericht. Ein Abgleich des Saldos mit `differs` hält das Nachholen nicht offen.

## Health und Log

`GET http://127.0.0.1:8089/actuator/health` zeigt unter `components.delivery` den letzten Lauf:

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

`delivery` ist `DOWN`, wenn der letzte Lauf einen Fehler hatte, sonst `UP`; der Gesamtstatus folgt ihm. `sources` nennt jede Quelle des Laufs mit der Zahl ihrer Konten und, wenn sie sich nicht lesen ließ, dem Fehler; `sourceError` fasst ihn zusammen, mit einer Quelle als deren Meldung wie bisher, mit mehreren jede mit ihrem Namen davor. `note` steht bei einem Ziel nur, wenn es nicht alle [strukturierten Bankdaten](#strukturierte-bankdaten) speichert; es macht das Ziel nicht `DOWN`. Ein Konto mit IBAN steht mit `iban`, ein Konto mit Kontonummer statt IBAN mit `account`, etwa `"account": "WALLET:AB…MN:EUR"`, beide maskiert, siehe [Architektur](architektur.md#kontoschlüssel); ein Konto ohne Zuordnung nennt dazu seine Quelle (`source`). Solange ein [Nachholen](#nachholen) aussteht, steht neben `running` noch `"backfillFrom": "2026-01-01"` mit dem Tag aus `bankbote.backfill-from`; ohne Nachholen und sobald es fertig ist, fehlt der Eintrag. Dieser Endpunkt mit allen Einzelheiten ist nur auf `127.0.0.1:8089` erreichbar, also aus dem Namespace, in Kubernetes etwa mit `kubectl port-forward`.

### Proben

`/actuator/health/liveness` und `/actuator/health/readiness` hängen nicht vom letzten Lauf ab und zeigen nur ihren Status, `{"status":"UP"}` mit HTTP 200, sonst `DOWN` mit HTTP 503. Auf `127.0.0.1:8089` antworten sie immer.

Für Proben von außerhalb des Namespaces, etwa eine `httpGet`-Probe des kubelet, hat das Image einen **Probe-Port**, als Vorgabe aus. `bankbote.probes.port` (Umgebungsvariable `BANKBOTE_PROBES_PORT`) schaltet ihn ein; er lauscht auf allen Adressen des Namespaces oder auf `bankbote.probes.address`:

| Adresse | Pfad | Antwort |
|---|---|---|
| `127.0.0.1:8089` | `/notify`, `/run` (POST) | löst einen Lauf aus, siehe [Sicherheit](sicherheit.md#die-endpunkte) |
| `127.0.0.1:8089` | `/actuator/health` | der letzte Lauf mit Namen der Ziele, maskierten IBANs, Zählern und Fehlermeldungen |
| `127.0.0.1:8089` | `/actuator/health/liveness`, `/actuator/health/readiness` | nur der Status |
| Probe-Port, alle Adressen | `GET`/`HEAD` `/actuator/health/liveness`, `/actuator/health/readiness` | nur der Status |
| Probe-Port, alle Adressen | alles andere, auch `/run`, `/notify` und `/actuator/health` | HTTP 404 ohne Inhalt |

Der Probe-Port ist ein zweiter Listener desselben Servers. Er vergleicht Methode und Pfad genau, so wie sie ankommen; eine andere Schreibweise, ein Schrägstrich am Ende oder ein Parameter im Pfad bekommt 404. Der Port 8089 bleibt auf Loopback; `/notify` und `/run` sind von außerhalb des Namespaces nicht erreichbar, auch nicht über den Probe-Port. Der Rauchtest der CI prüft das auf beiden Plattformen von außerhalb des Containers.

**Kein eigener Management-Server.** Spring Boots `management.server.port` und `management.server.address` lehnt Bankbote beim Start ab. Das native Image legt beim Bauen fest, ob der Actuator einen eigenen Server hat; gebaut ist es ohne. Bis 0.1.0 wurde `management.server.port` darum stillschweigend übergangen, und zusammen mit `management.server.address` brach der Start mit `Management-specific server address cannot be configured as the management server is not listening on a separate port` ab. Ein eigener Management-Server hätte außerdem den ganzen Health-Endpunkt mit dem letzten Lauf nach außen gegeben und ihn von Port 8089 genommen; der Probe-Port gibt nur die beiden Proben frei.

### Eine Quelle fällt aus

Mit mehreren Quellen trifft der Ausfall einer Quelle nur die zugeordneten Konten, die sie halten kann; der Hibiscus Server hält nur Konten mit IBAN. Diese Konten stehen mit `the source <Name> could not be read in this run` im Bericht, die Konten der anderen Quellen gehen im selben Lauf durch. Der Lauf ist nicht erfolgreich (Health `DOWN`), wird einmal nach `bankbote.notify-delay` wiederholt und hält ein [Nachholen](#nachholen) offen. Lässt sich keine Quelle lesen, fragt der Lauf kein Ziel, wie mit einer Quelle allein. Bietet mehr als eine Quelle dasselbe Konto an, bekommt es nichts (`the sources … each have an account with this IBAN`); das ist ein Fehler der Einrichtung, den ein Mensch beheben muss.

Das Log hat je Lauf eine Zeile je Konto und Ziel, eine je Konto ohne Zuordnung und eine Schlusszeile; mit mehreren Quellen vorneweg eine je Quelle, `source hibiscus: 5 account(s)` oder `source <Name> cannot be read: …`, und bei einem Konto ohne Zuordnung den Namen der Quelle (`id 5 at the source hibiscus`):

```text
target unternehmen-a account DE17…0001: found 12, delivered 3, existing 8, pending 1, failed 0, with bank id 11
account DE06…0005 (id 5 at the source) is mapped to no target; its 4 transaction(s) in the window go nowhere
run from 2026-11-13 succeeded in 2104 ms
```

Mit [Kontoauszügen](#elektronische-kontoauszüge) hängt an jeder Zeile eines Kontos deren Zusammenfassung, und Dateien ohne Konto bekommen eigene Zeilen:

```text
target unternehmen-a account DE17…0001: found 12, delivered 3, existing 8, pending 1, failed 0, with bank id 11; statements: found 4, delivered 1, existing 3, skipped 0, failed 0
the statements of account DE06…0005 are mapped to no target; its 2 file(s) go nowhere
1 file(s) of the statements directory are not below a directory named by a valid IBAN; they go nowhere
```

Im Health-Endpunkt steht dann je Konto `"statements": {"found": 4, "delivered": 1, "existing": 3, "skipped": 0, "failed": 0, "error": null}` und im Lauf `"unmappedStatements": [{"iban": "DE06…0005", "files": 2}]`, mit `none` für Dateien, die unter keinem Ordner mit gültiger IBAN liegen. `skipped` zählt Einträge, die kein Auszug sind (andere Endung, Link, keine reguläre Datei), und macht den Lauf nicht fehlerhaft; `failed` zählt Auszüge, die nicht geliefert wurden, und macht ihn fehlerhaft. Ohne Kontoauszüge fehlen diese Einträge ganz. Namen von Dateien, Pfade und Inhalte stehen nie im Log oder im Health-Endpunkt.

`with bank id` (im Health-Endpunkt `withBankId`) zählt die gebuchten Umsätze, denen die Bank eine eigene Transaktions-ID gegeben hat; steht dort bei einem Konto immer 0, liefert die Bank keine, und die `transaction_id` folgt aus dem Inhalt, siehe [Architektur](architektur.md#die-kennung-transaction_id). Fehler stehen als `WARN` mit Grund, etwa `ERPNext unternehmen-b is unavailable (HTTP 503)`. Das Log enthält nie Geheimnisse, volle IBANs oder Kontonummern, Beträge, Verwendungszwecke, Namen oder IDs, die eine Quelle einem Umsatz gibt; ein Umsatz, der sich selbst kennzeichnet, steht dort nur mit seiner `transaction_id`.

## Kubernetes: neben dem Hibiscus Server

Bankbote läuft als zweiter Container im Pod des Hibiscus Servers. Die Konfiguration kommt aus einer ConfigMap, die Geheimnisse als Dateien aus Secrets, die Liste der Konten aus Umgebungsvariablen. Ein Beispiel mit erfundenen Namen und zwei Zielen:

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
      # Nur mit PayPal: je Händler ein Secret mit den Dateien client-id und client-secret.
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
          # Nur mit Kontoauszügen und der App Bankbote in dieser Site, siehe "Anhang oder Dokument".
          statement-mode: document
---
apiVersion: apps/v1
kind: Deployment
metadata:
  name: hibiscus
spec:
  replicas: 1                # eine Bankbote-Instanz je Hibiscus Server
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
        # Nur mit Kontoauszügen: legt deren Ordner als Benutzer des Hibiscus Servers an, bevor das
        # kubelet ihn für den subPath von bankbote als root anlegen würde.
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
          # Datenbank, Volumes und Master-Passwort wie in der Dokumentation dieses Images;
          # das Volume hibiscus-data ist sein /data.
        - name: bankbote
          image: ghcr.io/encircle360-oss/bankbote-connector:<version>
          env:
            - name: BANKBOTE_PROBES_PORT
              value: "8090"
            # Nur mit Kontoauszügen: das Verzeichnis, unter dem Hibiscus sie ablegt.
            - name: BANKBOTE_STATEMENTS_DIRECTORY
              value: /statements
            # Die ganze Liste der Konten aus Umgebungsvariablen: IBAN und Ziel eines Kontos
            # müssen aus derselben Quelle kommen.
            - name: BANKBOTE_ACCOUNTS_0_IBAN
              value: DE17123456780000000001
            - name: BANKBOTE_ACCOUNTS_0_TARGET
              value: unternehmen-a
            - name: BANKBOTE_ACCOUNTS_1_IBAN
              value: DE60123456780000000003
            - name: BANKBOTE_ACCOUNTS_1_TARGET
              value: unternehmen-b
            # Nur mit PayPal: die Währung EUR des Händlers aus der ConfigMap.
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
            # Nur der Ordner der Kontoauszüge, nur lesend, nicht das ganze /data des Servers.
            - name: hibiscus-data
              mountPath: /statements
              subPath: hibiscus/kontoauszuege
              readOnly: true
      volumes:
        - name: config
          configMap:
            name: bankbote-config
        - name: hibiscus           # Dateien master-password und certificate.pem
          secret:
            secretName: bankbote-hibiscus
        - name: unternehmen-a      # Dateien api-key und api-secret
          secret:
            secretName: bankbote-unternehmen-a
        - name: unternehmen-b
          secret:
            secretName: bankbote-unternehmen-b
        - name: paypal-a           # Dateien client-id und client-secret
          secret:
            secretName: bankbote-paypal-a
        - name: tmp
          emptyDir:
            medium: Memory
            sizeLimit: 16Mi
        - name: hibiscus-data      # das Volume /data des Hibiscus Servers
          persistentVolumeClaim:
            claimName: hibiscus-data
```

- **Konfigurationsdatei:** Die ConfigMap landet als `/config/application.yaml`, die Bankbote ohne Argument liest. Ein `workingDir` am Container darf nicht gesetzt sein, sonst sucht Spring `./config/` dort.
- **Geheimnisse als Dateien:** Secrets als Volume, nur lesend; die Dateien sind als Vorgabe für alle lesbar (Modus 0644), also auch für den Benutzer 65532. Das Secret mit dem Master-Passwort hängt nur dieser Pod ein.
- **Listen aus einer Quelle:** Spring bindet eine Liste wie `bankbote.accounts` oder `bankbote.targets` ganz aus einer Quelle, der mit dem höchsten Rang, und mischt sie nicht. Stehen die Konten in den Umgebungsvariablen, gehören sie nicht zusätzlich in die Datei; IBAN und Ziel eines Kontos getrennt auf Datei und Umgebung zu verteilen, ergibt ein Konto ohne IBAN oder ohne Ziel, und Bankbote startet nicht.
- **`/tmp`:** das `emptyDir` ist das beschreibbare Verzeichnis, das Tomcat beim Start braucht.
- **Proben:** nur über den Probe-Port, siehe [Proben](#proben). Den letzten Lauf zeigt `kubectl port-forward deploy/hibiscus 8089:8089` und dann `curl -s http://127.0.0.1:8089/actuator/health`; der Port-Forward kommt im Pod über Loopback an. Einen Lauf auslösen geht auf demselben Weg mit `curl -X POST http://127.0.0.1:8089/run`.
- **Netzwerk:** Der Pod braucht ausgehend nur HTTPS zu den ERPNext-Sites und, mit PayPal, zu `api-m.paypal.com`; eingehend für Bankbote nur den Probe-Port vom kubelet. Eine NetworkPolicy für den Ausgang kennt keine Hostnamen; wer den Ausgang beschränkt, braucht dafür einen Egress-Proxy oder eine Regel des Clusters mit Namen, und mit einem Proxy mit eigener Zertifizierungsstelle `bankbote.paypal.certificate-authorities`.
- **PayPal-Konten aus Umgebungsvariablen:** Stehen die Konten als `BANKBOTE_ACCOUNTS_<n>_…` in der Umgebung, stehen die PayPal-Konten dort mit, als `BANKBOTE_ACCOUNTS_<n>_PAYPAL`, `BANKBOTE_ACCOUNTS_<n>_CURRENCY` und `BANKBOTE_ACCOUNTS_<n>_TARGET`, siehe [Konfiguration](konfiguration.md#konten).
- **Kontoauszüge:** Ohne [Kontoauszüge](#elektronische-kontoauszüge) entfallen der Init-Container, die Variable `BANKBOTE_STATEMENTS_DIRECTORY` und das Volume `hibiscus-data` bei bankbote. Mit ihnen hängt bankbote **nur** den Ordner `hibiscus/kontoauszuege` des Volumes ein, als `subPath` und nur lesend. Das ganze `/data` hielte auch Konfiguration und Schlüsselspeicher des Servers, siehe [Sicherheit](sicherheit.md#kontoauszüge).
- **Falle beim `subPath`:** Fehlt der Ordner eines `subPath` im Volume, legt das kubelet ihn beim Start des Containers an, als root und mit dem Modus der Wurzel des Volumes (`pkg/kubelet/kubelet_pods.go`, `makeMounts`, und `pkg/volume/util/subpath/subpath_linux.go`, `doSafeMakeDir`, ohne `chown`; gelesen in Kubernetes v1.37.3). Auf einem neuen Volume gibt es `hibiscus/kontoauszuege` erst, wenn Hibiscus den ersten Auszug ablegt; startet bankbote vorher, gehört der Ordner root, und Hibiscus, das als Benutzer 65532 läuft, kann dort keine Auszüge mehr ablegen („Erstellen des Ordners fehlgeschlagen“ oder „Kein Schreibzugriff“). Der Init-Container oben legt den Ordner deshalb vorher als 65532 an; das kubelet legt einen `subPath` erst beim Start jedes einzelnen Containers an und lässt einen vorhandenen, wie er ist. Ist es schon passiert, den Ordner einmal mit `chown 65532:65532` dem Benutzer des Servers geben. Das ist aus dem Quelltext des kubelet geschlossen und **nicht in einem Cluster geprüft**.

## Updates

Ein neues Image ersetzt das alte; Bankbote hat keinen Zustand außer dem Bericht des letzten Laufs. Nach dem Start holt der erste Lauf nach, was in der Zwischenzeit gebucht wurde, soweit es im Fenster liegt. War Bankbote länger aus als `lookback-days`, einmal mit `backfill-from` starten.

Nur eine Instanz je Hibiscus Server betreiben, siehe [Architektur](architektur.md#idempotenz).

Ohne Container ersetzt die neue Datei die alte, siehe [Ohne Container betreiben](ohne-container.md#updates).

### Strukturierte Bankdaten nach einem Update

Ein Connector mit strukturierten Bankdaten arbeitet auch mit einer älteren App oder ohne App; er sendet die Felder erst, wenn die App sie nennt. Die App zuerst oder danach zu aktualisieren, ist gleich gut. Nach `bench migrate` mit der neuen App haben die Bankumsätze, die von da an kommen, die Felder; ältere Zeilen behalten, was sie haben, siehe [Strukturierte Bankdaten](#strukturierte-bankdaten).

### Von 0.3.x auf 0.4.0: neuer Name des Images

Das Image heißt jetzt `ghcr.io/encircle360-oss/bankbote-connector` statt `ghcr.io/encircle360-oss/bankbote`. Für das Update genügt es, den Namen des Images zu ändern, etwa in compose `image: ghcr.io/encircle360-oss/bankbote-connector:<version>` oder im Pod `image:` des Containers `bankbote`. Sonst ändert sich nichts: Konfiguration unter `bankbote.*`, Umgebungsvariablen `BANKBOTE_*`, Ports, Endpunkte, Health-Ausgabe, Log und das Programm `/bankbote` im Image bleiben, wie sie sind. Unter dem alten Namen `ghcr.io/encircle360-oss/bankbote` erscheinen keine neuen Versionen, und die Versionen bis einschließlich 0.3.0 werden dort nicht dauerhaft vorgehalten.

### Kontoauszüge von Anhängen auf Dokumente umstellen

Eine Installation, die Auszüge als Anhänge liefert, stellt ein Ziel so um:

1. In der Site die App Bankbote installieren, siehe [App](app.md). Sie bringt die Rolle „Bankbote“ mit; eine von Hand angelegte Rolle gleichen Namens übernimmt sie, wie der Workflow App belegt.
2. Beim Ziel `statement-mode: document` setzen (oder `BANKBOTE_TARGETS_<n>_STATEMENT_MODE=document`) und Bankbote neu starten.
3. Nach dem ersten Lauf die Freigaben der Bankkonten für den Dienstbenutzer zurücknehmen (*Teilen*, Dienstbenutzer entfernen); im Modus `document` braucht er sie nicht mehr.

**Was mit den schon angehängten Auszügen geschieht:** nichts. Sie bleiben am Bankkonto hängen. Die beiden Modi wissen nichts voneinander: Im Modus `document` fragt Bankbote nur nach Bank Statements, nicht nach Anhängen. Der erste Lauf nach der Umstellung legt deshalb für **jeden** Auszug im Verzeichnis ein Bank Statement an, auch für die, die schon als Datei am Bankkonto hängen; jeder Auszug steht danach zweimal in ERPNext, einmal als Anhang und einmal als Dokument. Wer die alten Anhänge nicht mehr will, löscht sie in ERPNext von Hand: im Bankkonto unter den Anhängen oder im Dateimanager im Ordner `bankbote.statements.folder` (vorgegeben `Home/Kontoauszüge`). Die Dateien der Bank Statements liegen nicht in diesem Ordner. Zurück auf `attachment` geht ebenso; dann hängt der nächste Lauf jeden Auszug wieder an, der nicht schon als Datei am Bankkonto hängt.

### Von 0.1.x auf 0.2.0

0.2.0 bildet die `transaction_id` neu, aus dem Umsatz statt aus der ID im Hibiscus Server, siehe [Architektur](architektur.md#die-kennung-transaction_id). Kennungen von 0.1.x (`hibiscus:4711`) erkennt 0.2.0 nicht wieder. Der erste Lauf nach dem Update liefert deshalb alle Umsätze im Fenster (`lookback-days`, beim Nachholen ab `backfill-from`) ein zweites Mal.

Vor dem Update entweder in jedem ERPNext die Bankumsätze von Bankbote aus diesem Fenster stornieren und löschen, erkennbar an einer `transaction_id`, die mit `hibiscus:` beginnt, oder die Dubletten nach dem Update stornieren und löschen; sie tragen dann eine `transaction_id`, die mit `b1-` beginnt, und dieselben Daten. Ist ein alter Umsatz schon abgeglichen, die neue Dublette löschen statt des alten. `bankbote.source-key` gibt es nicht mehr; der Schlüssel gehört aus der Konfiguration entfernt.
