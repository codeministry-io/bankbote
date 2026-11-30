# Bankbote

[English](README.md)

Bankbote liefert Kontoumsätze von einem [Hibiscus Server](https://github.com/willuhn/hibiscus.server) an ERPNext 16: Jeder gebuchte Umsatz eines Kontos wird ein eingereichter Bankumsatz (`Bank Transaction`) in der ERPNext-Installation des Unternehmens, dem das Konto gehört. Als zweite Quelle liest Bankbote auf Wunsch PayPal-Geschäftskonten.

Bankbote ist für Unternehmen und Unternehmensgruppen, die ihre Konten mit Hibiscus Server über FinTS/HBCI abrufen und mit ERPNext buchen, eine ERPNext-Installation je Unternehmen.

> **Status: in Entwicklung, noch nicht einsatzfähig.** Gegen eine echte Bank und ein produktives ERPNext ist Bankbote noch nie gelaufen, die PayPal-Quelle bisher nur gegen ein einziges echtes PayPal-Konto mit einer Testinstallation von ERPNext als Ziel. Bitte noch nicht mit echten Konten betreiben, außer zum Ausprobieren mit einer Kopie von ERPNext.

Das Wichtigste:

- **Mandantenfähig:** Ein Hibiscus Server mit den Konten mehrerer Unternehmen beliefert mit einer Bankbote-Instanz beliebig viele ERPNext-Installationen. Jedes Konto geht an genau ein Ziel, jedes Ziel hat seinen eigenen API-Schlüssel.
- **Kein Zugang für ERPNext:** Nur Bankbote kennt das Master-Passwort des Hibiscus Servers. ERPNext braucht für die Umsätze keine App und bekommt nie einen Zugang zum Hibiscus Server.
- **Keine Dubletten, nichts Vorgemerktes:** Jeder Umsatz bekommt eine feste `transaction_id`; was ERPNext schon hat, wird übersprungen. Vorgemerkte Umsätze werden nie geliefert.
- **Zwei Teile, eine Version:** der Dienst Bankbote Connector als Image `ghcr.io/encircle360-oss/bankbote-connector`, als Jar oder natives Programm, und die optionale Frappe-App `bankbote` für Kontoauszüge als eigene Dokumente und strukturierte Bankdaten. Die Oberfläche der App gibt es auf Deutsch und Englisch.

## Dokumentation

Die Dokumentation ist englisch:

- [README](README.md): Überblick, Sicherheitsmodell, Schnellstart, was getestet ist
- [Architecture](docs/architecture.md), [Hibiscus Server](docs/hibiscus.md), [PayPal](docs/paypal.md)
- [Operation](docs/operation.md), [Running without containers](docs/without-containers.md), [Configuration](docs/configuration.md)
- [Security](docs/security.md), [App](docs/app.md), [Reconciliation Workbench](docs/reconciliation.md), [Reconciliation matching](docs/reconciliation-matching.md), [Development](docs/development.md)
- [Contributing](CONTRIBUTING.md), [Security policy](SECURITY.md), [Changelog](CHANGELOG.md)

Fragen auf Deutsch sind in den [Discussions](https://github.com/encircle360-oss/bankbote/discussions) willkommen. Bankbote steht unter der [AGPL-3.0-or-later](LICENSE) und wird ohne Gewähr bereitgestellt, siehe [Disclaimer](README.md#disclaimer).
