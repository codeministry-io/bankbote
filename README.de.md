<div align="center">

<img src="docs/bilder/bankbote-bote.svg" alt="Der Bankbote: eine Botenfigur in Blau mit Helm, Maske und Umhang, dem Zeichen von Bankbote auf der Brust und einem Kontoauszug in der Hand" width="200">

# Bankbote

**Kontoumsätze von einem Hibiscus Server in ERPNext 16 und ein Bankabgleich dazu: von Hand oder mit den Regelvorschlägen und automatischen Buchungen von Automatisierungsbote.**

Bestandteil von [ERP-Germany](https://github.com/encircle360-oss/erp-germany), dem freien ERP für deutsche Unternehmen auf Basis von ERPNext.

[![Tests](https://github.com/encircle360-oss/bankbote/actions/workflows/tests.yml/badge.svg)](https://github.com/encircle360-oss/bankbote/actions/workflows/tests.yml)
[![App](https://github.com/encircle360-oss/bankbote/actions/workflows/app.yml/badge.svg)](https://github.com/encircle360-oss/bankbote/actions/workflows/app.yml)
[![Integration](https://github.com/encircle360-oss/bankbote/actions/workflows/integration.yml/badge.svg)](https://github.com/encircle360-oss/bankbote/actions/workflows/integration.yml)
[![Sicherheit](https://github.com/encircle360-oss/bankbote/actions/workflows/security.yml/badge.svg)](https://github.com/encircle360-oss/bankbote/actions/workflows/security.yml)
[![Release](https://img.shields.io/github/v/release/encircle360-oss/bankbote?label=Release&color=blue)](https://github.com/encircle360-oss/bankbote/releases/latest)
[![Letzter Commit](https://img.shields.io/github/last-commit/encircle360-oss/bankbote?label=Letzter%20Commit)](https://github.com/encircle360-oss/bankbote/commits/main)
[![Lizenz](https://img.shields.io/github/license/encircle360-oss/bankbote?label=Lizenz)](LICENSE)
[![Image](https://img.shields.io/badge/ghcr.io-bankbote--connector-blue?logo=docker&logoColor=white)](https://github.com/encircle360-oss/bankbote/pkgs/container/bankbote-connector)
[![ERPNext 16](https://img.shields.io/badge/ERPNext-16-0089FF)](https://github.com/frappe/erpnext)
[![Matrix](https://img.shields.io/badge/Matrix-Chat%20beitreten-0dbd8b?logo=matrix&logoColor=white)](https://matrix.to/#/#oss:encircle360.com)

[Einblick](#einblick) · [Stand](#stand) · [Dokumentation](#dokumentation) · [English](README.md)

</div>

<p align="center">
  <a href="docs/bilder/abgleich-ein-kandidat.png"><img src="docs/bilder/abgleich-ein-kandidat.png" width="820" alt="Der Bankabgleich mit der Liste der Banktransaktionen nach Fundlage gruppiert, ein Zahlungseingang über 1.190,00 € mit markierter Rechnungsnummer im Text und markierter IBAN, ein Kandidat, die Ausgangsrechnung RE-2027-0003 mit bestätigter Nummer, Betrag, IBAN, Frist und Name, daneben der Druck dieser Rechnung"></a>
</p>

<div align="center">

<table width="820">
  <tr>
    <td align="center" valign="top" width="33%">
      <a href="docs/bilder/abgleich-zwei-rechnungen.png"><img src="docs/bilder/abgleich-zwei-rechnungen.png" width="260" alt="Eine Zahlung über 952,00 € an einen Bürobedarfshändler mit zwei Kandidaten, Eingangsrechnungen über 595,00 € und 357,00 €, beide gewählt mit ihren Gründen; die gewählten Rechnungen ergeben den Betrag mit Unterschied 0; daneben die Daten der E-Rechnung der ersten Rechnung"></a>
      <br><sub>Eine Zahlung, zwei Rechnungen</sub>
    </td>
    <td align="center" valign="top" width="33%">
      <a href="docs/bilder/abgleich-beleg-erfassen.png"><img src="docs/bilder/abgleich-beleg-erfassen.png" width="260" alt="Eingangsrechnung aus einem wartenden Beleg erfassen: der Lieferant über die hinterlegte IBAN, mit seinem Namen unter dem Feld, mit dem Hinweis, dass ERPNext einen anderen Lieferanten vorgeschlagen hatte und der stärkere Nachweis vorausgefüllt ist; Rechnungsnummer, Rechnungs- und Buchungsdatum, drei Zeilen mit Beschreibung, Bruttobetrag, Aufwandskonto und Steuersatz 7 % oder 19 %; daneben das PDF des Belegs"></a>
      <br><sub>Eingangsrechnung erfassen</sub>
    </td>
    <td align="center" valign="top" width="33%">
      <a href="docs/bilder/abgleich-e-rechnung.png"><img src="docs/bilder/abgleich-e-rechnung.png" width="260" alt="Die Daten einer E-Rechnung in der großen Ansicht: Verkäufer und Käufer mit USt-IdNr., drei Positionen mit Menge, Einzelpreis, Steuersatz und Nettobetrag, die Aufschlüsselung der Umsatzsteuer zu 19 % und 7 %, die Summen, Zahlungsbedingungen und das Konto für die Zahlung; links die Banktransaktion und der Kandidat im Blick"></a>
      <br><sub>Daten der E-Rechnung</sub>
    </td>
  </tr>
</table>

</div>

<p align="center"><sub>Alle gezeigten Daten sind erfundene Beispielwerte.</sub></p>

> **Status: vor 1.0, der erste produktive Einsatz steht noch bevor.** Konfigurationsschlüssel, die Dokumente der App und ihre Schnittstellen können sich vor 1.0 noch ändern. Siehe [Stand](#stand).

Bankbote liefert Kontoumsätze von einem [Hibiscus Server](https://github.com/willuhn/hibiscus.server) an ERPNext 16: Jeder gebuchte Umsatz eines Kontos wird ein eingereichter Bankumsatz (`Bank Transaction`) in der ERPNext-Installation des Unternehmens, dem das Konto gehört. Als zweite Quelle liest Bankbote auf Wunsch PayPal-Geschäftskonten, als dritte die Konten von Qonto-Organisationen; die Qonto-Quelle ist bisher gegen eine einzige echte Qonto-Organisation gelaufen, siehe [Qonto](docs/qonto.md#observed-in-a-real-organization). Als vierte Quelle liest Bankbote auf Wunsch Stripe-Konten; die Stripe-Quelle hat bisher ein einziges echtes Stripe-Konto gelesen und einmal geliefert, in ein nur für diesen Lauf eingerichtetes ERPNext, siehe [Stripe](docs/stripe.md#observed-in-a-real-account).

**Zusammen mit Automatisierungsbote.** Bankbote allein gleicht nichts von selbst ab; auf seinem Bankabgleich tut das eine Person. Mit [Automatisierungsbote](https://github.com/encircle360-oss/automatisierungsbote) auf derselben Site entscheiden dessen Regeln die eingereichten Banktransaktionen, der Bankabgleich zeigt ihre Vorschläge, die eine Person bestätigt oder ablehnt, und Automatisierungsbote hält fest, was eine Person von Hand bucht ([Rule proposals](docs/reconciliation.md#rule-proposals)). Eine Regel beginnt im Modus Schatten und lässt sich erst nach erreichter Trefferquoten-Schwelle auf Automatisch setzen; dann, und nur wenn das Unternehmen Automatische Ausführung erlauben eingeschaltet hat, bucht Automatisierungsbote einen sicheren Fall, der seine Prüfungen besteht, ohne eine Person und gleicht ihn ab, alles andere bleibt ein Vorschlag für eine Person.

**Zusammen mit ERP-Germany.** Ob ein Unternehmen nach vereinnahmten Entgelten versteuert (Ist-Versteuerung), wofür der Bankabgleich kein Skonto bucht, gehört zur steuerlichen Identität des Unternehmens, die [ERP-Germany](https://github.com/encircle360-oss/erp-germany) je Zeitraum führt; ist ERP-Germany auf der Site, liest der Bankabgleich es dort für jedes Buchungsdatum der Bank. Dafür braucht es das erste Release von ERP-Germany, das die Besteuerung des Unternehmens enthält; sie ist auf dessen main und noch in keinem Release. Mit einem älteren wird kein Skonto gebucht, und der Bankabgleich sagt, warum. Auf einer Site ohne ERP-Germany sagt es stattdessen ein Kästchen in den Abgleich-Einstellungen ([Taxed on payments received](docs/reconciliation.md#taxed-on-payments-received)).

Bankbote ist für Unternehmen und Unternehmensgruppen, die ihre Konten mit Hibiscus Server über FinTS/HBCI abrufen und mit ERPNext buchen, eine ERPNext-Installation je Unternehmen.

Das Wichtigste:

- **Mandantenfähig:** Ein Hibiscus Server mit den Konten mehrerer Unternehmen beliefert mit einer Bankbote-Instanz beliebig viele ERPNext-Installationen. Jedes Konto geht an genau ein Ziel, jedes Ziel hat seinen eigenen API-Schlüssel.
- **Kein Zugang für ERPNext:** Nur Bankbote kennt das Master-Passwort des Hibiscus Servers. ERPNext braucht für die Umsätze keine App und bekommt nie einen Zugang zum Hibiscus Server.
- **Keine Dubletten, nichts Vorgemerktes:** Jeder Umsatz bekommt eine feste `transaction_id`; was ERPNext schon hat, wird übersprungen. Vorgemerkte Umsätze werden nie geliefert.
- **Zwei Teile, eine Version:** der Dienst Bankbote Connector als Image `ghcr.io/encircle360-oss/bankbote-connector`, als Jar oder natives Programm, und die optionale Frappe-App `bankbote` für Kontoauszüge als eigene Dokumente, strukturierte Bankdaten und den Bankabgleich, auf dem eine Person Banktransaktionen mit Rechnungen und Buchungen abgleicht, Zahlungen bucht und fehlende Eingangsrechnungen aus ihrem Beleg erfasst. Die Oberfläche der App gibt es auf Deutsch und Englisch.

## Einblick

Die Bilder stammen aus dem [Schaukasten des Bankabgleichs](bankbote/tests/workbench_harness/README.md) und zeigen die Seite der App mit ihren erfundenen Daten: Unternehmen, Namen, IBANs, Rechnungsnummern und Beträge sind Beispielwerte. Ein Klick auf ein Bild öffnet es in voller Größe.

<table>
  <tr>
    <td align="center" valign="top">
      <a href="docs/bilder/abgleich-ein-kandidat.png"><img src="docs/bilder/abgleich-ein-kandidat.png" width="400" alt="Der Bankabgleich mit der Liste der Banktransaktionen nach Fundlage gruppiert, ein Zahlungseingang über 1.190,00 € mit markierter Rechnungsnummer im Text und markierter IBAN, ein Kandidat, die Ausgangsrechnung RE-2027-0003 mit bestätigter Nummer, Betrag, IBAN, Frist und Name, daneben der Druck dieser Rechnung"></a><br>
      Liste, Buchung und Beleg nebeneinander: ein Kandidat mit allen Belegen seiner Passung, Rechnungsnummer und IBAN in der Banktransaktion markiert, die Rechnung daneben.
    </td>
    <td align="center" valign="top">
      <a href="docs/bilder/abgleich-zwei-rechnungen.png"><img src="docs/bilder/abgleich-zwei-rechnungen.png" width="400" alt="Eine Zahlung über 952,00 € an einen Bürobedarfshändler mit zwei Kandidaten, Eingangsrechnungen über 595,00 € und 357,00 €, beide gewählt mit ihren Gründen; die gewählten Rechnungen ergeben den Betrag mit Unterschied 0; daneben die Daten der E-Rechnung der ersten Rechnung"></a><br>
      Eine Zahlung für zwei Rechnungen: beide gewählt, jede mit den Gründen, warum sie passt, und die Summe, die den Bankbetrag trifft.
    </td>
  </tr>
  <tr>
    <td align="center" valign="top">
      <a href="docs/bilder/abgleich-skonto-nach-frist.png"><img src="docs/bilder/abgleich-skonto-nach-frist.png" width="400" alt="Ein Zahlungseingang über 1.516,06 € für eine Rechnung über 1.547,00 € abzüglich 2 % Skonto, gezahlt nach Ablauf der Skontofrist; die Rechnung als einziger Kandidat gewählt, die Vorschau bucht eine Teilzahlung mit 30,94 € Rest, sagt, dass die Skontofrist am 14.01.2027 endete, und bietet eine Schaltfläche, das Skonto abzuziehen, wenn die andere Seite es anerkennt; daneben der Druck der Rechnung"></a><br>
      Skonto nach Ablauf der Frist: Die Zahlung wird als Teilzahlung gebucht, und das Skonto wird nur abgezogen, wenn die Person bestätigt, dass die andere Seite es anerkennt.
    </td>
    <td align="center" valign="top">
      <a href="docs/bilder/abgleich-ohne-kandidat.png"><img src="docs/bilder/abgleich-ohne-kandidat.png" width="400" alt="Die Gruppe der Banktransaktionen ohne Kandidat, jede mit dem Marken- oder Branchenzeichen ihrer Gegenseite; eine Kontoführungsgebühr der Bank, mit einer Taste als Bankgebühr gewählt, mit dem Buchungssatz, der gebucht würde, und den bestandenen Prüfungen"></a><br>
      Ohne Kandidat: die Gegenseiten an ihren Zeichen, und eine Bankgebühr, mit einer Taste gewählt und vor dem Buchen gezeigt.
    </td>
  </tr>
  <tr>
    <td align="center" valign="top">
      <a href="docs/bilder/abgleich-beleg-erfassen.png"><img src="docs/bilder/abgleich-beleg-erfassen.png" width="400" alt="Eingangsrechnung aus einem wartenden Beleg erfassen: der Lieferant über die hinterlegte IBAN, mit seinem Namen unter dem Feld, mit dem Hinweis, dass ERPNext einen anderen Lieferanten vorgeschlagen hatte und der stärkere Nachweis vorausgefüllt ist; Rechnungsnummer, Rechnungs- und Buchungsdatum, drei Zeilen mit Beschreibung, Bruttobetrag, Aufwandskonto und Steuersatz 7 % oder 19 %; daneben das PDF des Belegs"></a><br>
      Ein wartender Beleg wird neben seinem PDF zur Eingangsrechnung: der Lieferant nach dem stärkeren Nachweis, eine Zeile je Position, jede mit ihrem Steuersatz.
    </td>
    <td align="center" valign="top">
      <a href="docs/bilder/abgleich-e-rechnung.png"><img src="docs/bilder/abgleich-e-rechnung.png" width="400" alt="Die Daten einer E-Rechnung in der großen Ansicht: Verkäufer und Käufer mit USt-IdNr., drei Positionen mit Menge, Einzelpreis, Steuersatz und Nettobetrag, die Aufschlüsselung der Umsatzsteuer zu 19 % und 7 %, die Summen, Zahlungsbedingungen und das Konto für die Zahlung; links die Banktransaktion und der Kandidat im Blick"></a><br>
      Die Daten einer angehängten E-Rechnung, groß: Beteiligte, Positionen, die Umsatzsteuer je Satz und die Summen, neben der Banktransaktion.
    </td>
  </tr>
</table>

## Stand

**Status: vor 1.0, der erste produktive Einsatz steht noch bevor.** Connector und die Module der App ohne Frappe sind durch Unit-Tests mit 100 % Zeilen- und Zweigabdeckung abgedeckt, der Connector auch als ganzer Dienst gegen nachgebildete Server. In der CI laufen außerdem die Tests der App in einer Frappe-Site mit ERPNext 16, und der Connector läuft gegen einen laufenden Hibiscus Server aus dem Image von [hibiscus-server-image](https://github.com/encircle360-oss/hibiscus-server-image) mit Konten und Umsätzen, die der Test selbst in seine Datenbank schreibt, gegen ein laufendes ERPNext 16 mit erfundenen Unternehmen und durch die ganze Kette vom Hibiscus Server über Bankbote bis in ERPNext. Die PayPal-Quelle hat bisher ein echtes PayPal-Geschäftskonto gelesen, die Stripe-Quelle ein echtes Stripe-Konto, und sie hat es einmal in ein nur dafür aufgesetztes ERPNext geliefert. Was nur eine echte Bank und eine echte ERPNext-Installation zeigen können, steht unter [What is tested and what is not](README.md#what-is-tested-and-what-is-not). Konfigurationsschlüssel, die Dokumente der App und ihre Schnittstellen können sich vor 1.0 noch ändern. Bevor Sie sich auf Bankbote verlassen, probieren Sie es mit einer Kopie Ihrer ERPNext-Site aus und gleichen Sie die gelieferten Umsätze weiter mit den Kontoauszügen Ihrer Bank ab.

## Dokumentation

Die Dokumentation ist englisch:

- [README](README.md): Überblick, Sicherheitsmodell, Schnellstart, was getestet ist
- [Architecture](docs/architecture.md), [Hibiscus Server](docs/hibiscus.md), [PayPal](docs/paypal.md), [Qonto](docs/qonto.md), [Stripe](docs/stripe.md)
- [Operation](docs/operation.md), [Running without containers](docs/without-containers.md), [Configuration](docs/configuration.md)
- [Security](docs/security.md), [App](docs/app.md), [Reconciliation Workbench](docs/reconciliation.md), [Reconciliation matching](docs/reconciliation-matching.md), [Development](docs/development.md)
- [Contributing](CONTRIBUTING.md), [Security policy](SECURITY.md), [Changelog](CHANGELOG.md)

Fragen auf Deutsch sind in den [Discussions](https://github.com/encircle360-oss/bankbote/discussions) willkommen. Bankbote steht unter der [AGPL-3.0-or-later](LICENSE) und wird ohne Gewähr bereitgestellt, siehe [Disclaimer](README.md#disclaimer).

Wer die Projekte einsetzt, steht bei ERP-Germany unter [Im Einsatz bei](https://github.com/encircle360-oss/erp-germany/blob/main/ADOPTERS.md).
