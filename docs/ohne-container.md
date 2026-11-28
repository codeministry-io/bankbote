# Ohne Container betreiben

Ab 0.4.1 trägt jedes GitHub-Release neben dem [Image](betrieb.md#das-image) den Bankbote Connector als Dateien, die ohne Container laufen: das ausführbare Jar für jedes System mit Java 25 und das native Programm für Linux. Es ist derselbe Dienst mit derselben Konfiguration, denselben Ports, Endpunkten, derselben Health-Ausgabe und demselben Log wie im Image. Das native Programm ist genau die Datei `/bankbote` aus dem Image derselben Version, kein zweiter Build.

## Welche Datei für wen

| | Ausführbares Jar | Natives Programm |
|---|---|---|
| Datei am Release | `bankbote-connector-X.Y.Z.jar` | `bankbote-connector-X.Y.Z-linux-amd64`, `bankbote-connector-X.Y.Z-linux-arm64` |
| läuft auf | jedem System, auf dem Java 25 läuft | Linux auf `amd64` oder `arm64` mit glibc |
| braucht | eine Laufzeitumgebung von Java 25 | glibc in Version **2.34** oder neuer, sonst nichts |
| Start und Speicher, [gemessen](#gemessen) | etwa 2 bis 3 s bis zum Start, etwa 230 bis 300 MiB resident | etwa 0,1 s bis zum Start, etwa 160 MiB (`amd64`) und 200 MiB (`arm64`) resident |
| prüft die CI | unter Linux `amd64` mit der Laufzeitumgebung von Java 25 als systemd-Dienst mit der Unit unten, mit denselben Prüfungen wie das Image | auf einem Runner der eigenen Plattform als systemd-Dienst mit der Unit unten, mit denselben Prüfungen wie das Image; dazu, dass es keine Bibliothek außer glibc und keine neuere glibc als oben braucht |

Wer einen Container betreiben kann, nimmt das [Image](betrieb.md#das-image): Dort grenzt der Netzwerk-Namespace Bankbote vom Rest des Hosts ab, siehe [Auf dem Host](#auf-dem-host).

## Voraussetzungen

- **Jar:** eine Laufzeitumgebung von Java 25 (`java -version` nennt 25); ein JDK ist nicht nötig, die CI startet das Jar mit der JRE.
- **Natives Programm:** Linux auf `amd64` (x86-64) oder `arm64` (aarch64) mit glibc in Version **2.34** oder neuer; `ldd --version` nennt die Version. Alles außer glibc ist in das Programm gelinkt. Systeme mit musl statt glibc, etwa Alpine, gehen nicht. macOS und Windows gehen nicht; dort das Jar nehmen.
- **Beide:** ausgehend HTTPS zum Hibiscus Server und zu jeder ERPNext-Site, beschreibbar ein Verzeichnis für temporäre Dateien (`/tmp` oder `java.io.tmpdir`): Der eingebettete Tomcat legt dort beim Start sein Arbeitsverzeichnis an.

## Auf dem Host

Ohne Container gibt es keinen eigenen Netzwerk-Namespace. Bankbote lauscht weiter auf `127.0.0.1:8089`, aber das ist jetzt die Loopback-Adresse des Hosts: **Jeder Prozess und jeder Benutzer des Hosts** erreicht `POST /notify`, `POST /run` und `GET /actuator/health`. Das Modell in [Sicherheit](sicherheit.md#die-endpunkte) nimmt an, dass dort nur Prozesse laufen, denen man das Master-Passwort ohnehin anvertraut; ohne Container gilt das für den ganzen Host. Ein Aufruf kann einen Lauf auslösen, der nichts doppelt liefert, und den letzten Lauf mit Namen der Ziele, maskierten IBANs, Zählern und Fehlermeldungen lesen, sonst nichts. Ein eingeschalteter [Probe-Port](betrieb.md#proben) lauscht ohne `bankbote.probes.address` auf allen Adressen des Hosts, also auch für andere Rechner im Netz; er beantwortet nur die beiden Proben. Bankbote ohne Container darum nur auf einem Host betreiben, auf dem keine fremden Benutzer und Dienste laufen, am besten auf demselben wie der Hibiscus Server, der Bankbote dann unter `http://127.0.0.1:8089/notify` benachrichtigt.

## Herunterladen und prüfen

Jede Datei steht in `SHA256SUMS` und hat eine Provenienz-Attestierung von GitHub, die belegt, dass sie in GitHub Actions dieses Repositories aus dem Tag gebaut wurde. Das Jar hat eine SBOM (SPDX), `bankbote-connector-vX.Y.Z-jar.spdx.json`. Das native Programm hat keine eigene; es ist aus denselben Bibliotheken gebaut, die diese SBOM nennt, und die SBOMs der Images, `bankbote-connector-vX.Y.Z-amd64.spdx.json` und `bankbote-connector-vX.Y.Z-arm64.spdx.json`, beschreiben die Basis, auf der es im Image läuft.

```bash
version=X.Y.Z
file=bankbote-connector-$version-linux-amd64   # or -linux-arm64, or bankbote-connector-$version.jar
base=https://github.com/encircle360-oss/bankbote/releases/download/v$version
curl --fail --location --remote-name "$base/$file" --remote-name "$base/SHA256SUMS"
sha256sum --check --ignore-missing SHA256SUMS
gh attestation verify "$file" -R encircle360-oss/bankbote
```

`sha256sum --check` muss für die Datei `OK` melden, `gh attestation verify` braucht die GitHub CLI. Ein Download hat keine Dateirechte; das native Programm wird beim Installieren ausführbar (`install -m 0755`, siehe unten).

## Konfiguration

Bankbote liest die Konfiguration wie im Image, siehe [Konfiguration](konfiguration.md): jeder Schlüssel, jede Umgebungsvariable und jedes Argument ist dasselbe, ebenso die Prüfung beim Start. Nur der Ort der Datei folgt aus dem Arbeitsverzeichnis.

Spring Boot sucht, ohne Argument, in dieser Reihenfolge `optional:classpath:/`, `optional:classpath:/config/`, `optional:file:./`, `optional:file:./config/` und `optional:file:./config/*/` (die Vorgabe in `ConfigDataEnvironment` von Spring Boot 4.2); `./` ist das Arbeitsverzeichnis des Prozesses, nicht das Verzeichnis der Datei. Bankbote setzt daran nichts. Eine Datei `./config/application.yaml` des Arbeitsverzeichnisses wird also ohne Argument gelesen; eine spätere Stelle überschreibt einzelne Schlüssel einer früheren. Das Image läuft im Arbeitsverzeichnis `/` und findet so `/config/application.yaml`. Die Unit unten setzt das Arbeitsverzeichnis `/etc/bankbote-connector` und findet so `/etc/bankbote-connector/config/application.yaml`. Fehlt die Datei, startet Bankbote bis zur Prüfung der Konfiguration und nennt, was fehlt.

Die Pfade der Geheimnisse und des Zertifikats in der Datei sind Pfade des Hosts, etwa `password-file: /etc/bankbote-connector/secrets/master-password`.

## Als systemd-Dienst

Ein eigener Systembenutzer `bankbote`, das Programm unter `/opt/bankbote-connector`, Konfiguration und Geheimnisse unter `/etc/bankbote-connector`. Konfiguration und Geheimnisse gehören `root` und der Gruppe `bankbote`, nur diese Gruppe darf sie lesen, und niemand außer `root` darf sie ändern:

```bash
sudo useradd --system --user-group --no-create-home --home-dir / --shell /usr/sbin/nologin bankbote
sudo install -d -m 0755 /opt/bankbote-connector
sudo install -m 0755 bankbote-connector-X.Y.Z-linux-amd64 /opt/bankbote-connector/bankbote-connector
# or the jar: sudo install -m 0644 bankbote-connector-X.Y.Z.jar /opt/bankbote-connector/bankbote-connector.jar
sudo install -d -o root -g bankbote -m 0750 /etc/bankbote-connector /etc/bankbote-connector/config /etc/bankbote-connector/secrets
sudo install -o root -g bankbote -m 0640 application.yaml /etc/bankbote-connector/config/
sudo install -o root -g bankbote -m 0640 master-password hibiscus.pem company-a.key company-a.secret /etc/bankbote-connector/secrets/
```

Die Unit `/etc/systemd/system/bankbote-connector.service`, für das Jar mit der zweiten Zeile `ExecStart` statt der ersten:

```ini
[Unit]
Description=Bankbote Connector
Documentation=https://github.com/encircle360-oss/bankbote/blob/main/docs/ohne-container.md
Wants=network-online.target
After=network-online.target

[Service]
Type=exec
User=bankbote
Group=bankbote
WorkingDirectory=/etc/bankbote-connector
ExecStart=/opt/bankbote-connector/bankbote-connector
# the jar instead, with the path of the java of Java 25:
# ExecStart=/usr/bin/java -jar /opt/bankbote-connector/bankbote-connector.jar
Restart=on-failure
RestartSec=30s
NoNewPrivileges=yes
CapabilityBoundingSet=
PrivateTmp=yes
PrivateDevices=yes
ProtectSystem=strict
ProtectHome=yes
ProtectKernelTunables=yes
ProtectKernelModules=yes
ProtectKernelLogs=yes
ProtectControlGroups=yes
ProtectClock=yes
ProtectHostname=yes
ProtectProc=invisible
RestrictAddressFamilies=AF_UNIX AF_INET AF_INET6 AF_NETLINK
RestrictNamespaces=yes
RestrictRealtime=yes
RestrictSUIDSGID=yes
LockPersonality=yes
RemoveIPC=yes
SystemCallArchitectures=native
SystemCallFilter=@system-service
SystemCallErrorNumber=EPERM
UMask=0077

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now bankbote-connector
journalctl -u bankbote-connector -f
curl -s http://127.0.0.1:8089/actuator/health
```

Was die Härtung erlaubt und warum das genügt:

| Bankbote braucht | so in der Unit |
|---|---|
| ein beschreibbares `/tmp` für das Arbeitsverzeichnis des eingebetteten Tomcat | `PrivateTmp=yes`: ein eigenes, leeres `/tmp`, das mit dem Dienst verschwindet. Sonst ist mit `ProtectSystem=strict` das ganze Dateisystem schreibgeschützt; Bankbote schreibt nichts anderes |
| Konfiguration und Geheimnisse lesen | Lesen erlaubt `ProtectSystem=strict`; `/home`, `/root` und `/run/user` sind mit `ProtectHome=yes` unsichtbar, die Dateien dürfen dort nicht liegen |
| den Ordner der [Kontoauszüge](betrieb.md#elektronische-kontoauszüge) nur lesen | ebenso: lesbar, wenn der Benutzer `bankbote` die Dateien lesen darf, schreibgeschützt durch `ProtectSystem=strict`, nicht unter `/home` |
| auf `127.0.0.1:8089` und auf dem [Probe-Port](betrieb.md#proben) lauschen, HTTPS zu Hibiscus Server und ERPNext | `RestrictAddressFamilies` erlaubt IPv4 und IPv6, `AF_UNIX` und `AF_NETLINK`, über die glibc Namen auflöst und die Adressen des Hosts abfragen kann. Ports ab 1024 brauchen keine Capability; ein Port darunter geht mit `CapabilityBoundingSet=` nicht |
| keine Rechte außer denen des Benutzers | `NoNewPrivileges=yes`, `CapabilityBoundingSet=` (keine Capabilities), `SystemCallFilter=@system-service` mit `EPERM` für jeden anderen Systemaufruf, `RestrictNamespaces=yes`, `UMask=0077` |

`MemoryDenyWriteExecute=yes` fehlt mit Absicht: Die JVM des Jars erzeugt zur Laufzeit Maschinencode und startet damit nicht. `PrivateNetwork=yes` und `IPAddressDeny=` fehlen, weil Bankbote den Hibiscus Server und die ERPNext-Sites erreichen muss; wer den ausgehenden Verkehr auf deren Adressen beschränken will, tut das mit `IPAddressAllow=` oder der Firewall des Hosts.

`Restart=on-failure` startet Bankbote nach einem Absturz neu. Eine fehlerhafte Konfiguration beendet Bankbote beim Start mit der Meldung der Prüfung; die Unit startet es dann alle 30 s neu, bis die Konfiguration stimmt, und das Journal zeigt jedes Mal die Meldung.

### Gemessen

Gemessen vom Rauchtest der CI mit der Konfiguration des Tests, einem Hibiscus Server, der nicht antwortet, und ohne Einstellungen für Heap oder Garbage Collector: die Zeit, die Spring Boot beim Start nennt (`Started BankboteApplication in … seconds`), und `VmRSS` des Prozesses nach dem ersten, fehlgeschlagenen Lauf. Mit echter Konfiguration und echten Läufen sind die Werte andere; der Speicher hängt auch vom Arbeitsspeicher des Rechners ab, nach dem die JVM und das native Programm ihren Heap bemessen.

| Variante | Umgebung | Start | resident |
|---|---|---|---|
| natives Programm `amd64` | GitHub-Runner `ubuntu-latest` (Ubuntu 26.04), 4 CPUs, 15 983 MiB | 0,099 s und 0,111 s | 160 MiB |
| natives Programm `arm64` | GitHub-Runner `ubuntu-26.04-arm`, 4 CPUs, 15 940 MiB | 0,112 s und 0,111 s | 202 MiB |
| Jar, JRE Temurin 25.0.5.1 | GitHub-Runner `ubuntu-latest` (Ubuntu 26.04), 4 CPUs, 15 983 MiB | 2,05 s | 226 MiB |
| Jar, JDK Temurin 25.0.5 | ebenso | 3,10 s | 241 MiB |
| Jar, JVM von GraalVM CE 25.0.2, ohne systemd | Arbeitsplatzrechner mit AMD Ryzen 9 6900HX, 16 Threads, 27 GiB, NixOS, drei Starts | 2,20 s bis 2,21 s | 280 bis 296 MiB, 15 s später 241 bis 256 MiB |

Das native Programm lief in zwei Läufen der CI mit demselben Speicher, das Jar mit JRE und mit JDK in je einem.

## Updates

Die neue Datei herunterladen und prüfen wie oben, an die Stelle der alten legen und den Dienst neu starten:

```bash
sudo install -m 0755 bankbote-connector-X.Y.Z-linux-amd64 /opt/bankbote-connector/bankbote-connector
sudo systemctl restart bankbote-connector
```

Für das Jar ebenso mit `install -m 0644 … /opt/bankbote-connector/bankbote-connector.jar`. Sonst gilt, was unter [Updates](betrieb.md#updates) steht: Bankbote hat keinen Zustand außer dem Bericht des letzten Laufs, und der erste Lauf nach dem Start holt nach, was im Fenster liegt. Vor einem Update den Abschnitt der Version in [CHANGELOG.md](../CHANGELOG.md) lesen.

## Was getestet ist und was nicht

Getestet ist in der CI, in jedem Pull Request, der den Dienst, seinen Build oder diese Seite berührt, und vor jedem Release, bevor etwas veröffentlicht wird:

- das native Programm für `linux/amd64` auf `ubuntu-latest` und für `linux/arm64` auf `ubuntu-26.04-arm`, je auf einem Runner der eigenen Plattform; das Jar mit der JRE Temurin 25 auf `ubuntu-latest` (`amd64`); `ubuntu-latest` und `ubuntu-26.04-arm` sind heute Ubuntu 26.04 mit glibc 2.43;
- beide als systemd-Dienst unter einem Systembenutzer `bankbote` mit genau der Härtung der Unit oben (der Rauchtest vergleicht seine Einstellungen mit dieser Seite), Konfiguration und Geheimnisse wie oben nur für die Gruppe lesbar, mit denselben Prüfungen wie das Image: `config/application.yaml` des Arbeitsverzeichnisses ohne Argument, Health, ein fehlgeschlagener Lauf gegen einen Hibiscus Server, der nicht antwortet, Probe-Port von einer anderen Adresse des Hosts als Loopback, Port 8089 dort nicht erreichbar, Umgebungsvariablen und Argumente, kein Geheimnis im Log, Start ohne Konfiguration und mit falscher Zuordnung; dazu, dass der Dienst als `bankbote` läuft, ohne Capabilities und ohne neue Rechte;
- dass das native Programm dieselbe Datei ist wie `/bankbote` im getesteten Image und, beim Release, im veröffentlichten Image (SHA-256), und dass es keine Bibliothek außer glibc und keine neuere glibc als die oben genannte braucht.

**Nicht getestet:**

- das Jar unter macOS, Windows und auf `arm64`, mit einer anderen Java-Distribution als Temurin und auf einer anderen Linux-Distribution als der des Runners. Es läuft, wo Java 25 läuft, aber die CI startet es nur unter Linux;
- das native Programm auf einer anderen Distribution als der des Runners und mit einer älteren glibc als der des Runners. Dass es mit glibc 2.34 auskommt, folgt aus den Versionen, die es verlangt; gestartet wird es in der CI nur mit der glibc des Runners, heute 2.43;
- die Abschnitte `[Unit]` und `[Install]` der Unit, `Restart=` und das Lesen eines Ordners mit Kontoauszügen unter dieser Härtung. Der Rauchtest startet den Dienst als vorübergehende Unit mit den Einstellungen aus `[Service]`, ohne Kontoauszüge;
- echte Systeme, wie im [README](../README.md#was-getestet-ist-und-was-nicht).
