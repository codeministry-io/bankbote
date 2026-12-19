package com.encircle360.oss.bankbote.statements;

import static org.assertj.core.api.Assertions.assertThat;

import com.encircle360.oss.bankbote.testing.FakeStatements;
import com.encircle360.oss.bankbote.testing.StatementPdfs;
import java.nio.charset.StandardCharsets;
import java.util.Arrays;
import java.util.List;
import java.util.Optional;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.ValueSource;
import org.springframework.boot.test.system.CapturedOutput;
import org.springframework.boot.test.system.OutputCaptureExtension;

/**
 * Year and number from the text of the first page of a statement in PDF, only where it states them
 * unambiguously. The statements are invented.
 */
@org.junit.jupiter.api.extension.ExtendWith(OutputCaptureExtension.class)
class StatementTextTest {

  @Test
  void readsNumberAndYearFromTheFirstPage() {
    byte[] pdf =
        StatementPdfs.page("Testbank Nord", "Kontoauszug 13/2026", "Seite 1 von 1", "Kontonummer");

    assertThat(StatementText.stated(pdf)).contains(new StatementNumber(2026, 13));
  }

  @Test
  void readsAStandardFontThatIsNotEmbedded() {
    byte[] pdf = StatementPdfs.standardFont("Kontoauszug Nr. 7/2025");

    assertThat(StatementText.stated(pdf)).contains(new StatementNumber(2025, 7));
  }

  @Test
  void readsOnlyTheFirstPage() {
    byte[] first =
        StatementPdfs.pages(
            List.of(List.of("Kontoauszug 13/2026"), List.of("Kontoauszug 12/2026 alter Saldo")));
    byte[] later = StatementPdfs.pages(List.of(List.of("Umsätze"), List.of("Kontoauszug 13/2026")));

    assertThat(StatementText.stated(first)).contains(new StatementNumber(2026, 13));
    assertThat(StatementText.stated(later)).isEmpty();
  }

  @Test
  void theSameStatementNamedTwiceIsNoAmbiguity() {
    byte[] pdf = StatementPdfs.page("Kontoauszug 13/2026", "Auszug Nr. 013 / 2026");

    assertThat(StatementText.stated(pdf)).contains(new StatementNumber(2026, 13));
  }

  @Test
  void twoDifferentStatementsOnTheFirstPageGiveNeither() {
    byte[] pdf = StatementPdfs.page("Kontoauszug 13/2026", "Übertrag aus Kontoauszug 12/2026");

    assertThat(StatementText.stated(pdf)).isEmpty();
  }

  @Test
  void aFirstPageWithoutTheStatementGivesNeither() {
    assertThat(StatementText.stated(StatementPdfs.page("Umsätze", "13/2026"))).isEmpty();
    assertThat(StatementText.stated(StatementPdfs.page())).isEmpty();
  }

  @Test
  void opensADocumentThatIsEncryptedWithoutAPasswordForReading() {
    byte[] pdf = StatementPdfs.encrypted("", "Kontoauszug 13/2026");

    assertThat(StatementText.stated(pdf)).contains(new StatementNumber(2026, 13));
  }

  @Test
  void aDocumentThatNeedsAPasswordGivesNeitherAndThrowsNothing(CapturedOutput output) {
    byte[] pdf = StatementPdfs.encrypted("user-secret", "Kontoauszug 13/2026");

    assertThat(StatementText.stated(pdf)).isEmpty();
    assertThat(output)
        .contains("A statement in PDF could not be read for its year and number")
        .doesNotContain("user-secret")
        .doesNotContain("13/2026");
  }

  @Test
  void bytesThatOnlyStartLikeAPdfGiveNeitherAndThrowNothing() {
    assertThat(StatementText.stated(FakeStatements.pdf("A1 13/2026"))).isEmpty();
    byte[] pdf = StatementPdfs.page("Kontoauszug 13/2026");
    assertThat(StatementText.stated(Arrays.copyOf(pdf, 40))).isEmpty();
  }

  @Test
  void contentThatIsNoPdfIsNotRead() {
    byte[] mt940 = ":20:STARTUMS\n:28C:13/1\n".getBytes(StandardCharsets.ISO_8859_1);

    assertThat(StatementText.stated(mt940)).isEmpty();
    assertThat(StatementText.stated(new byte[0])).isEmpty();
    assertThat(StatementText.stated("%PD".getBytes(StandardCharsets.ISO_8859_1))).isEmpty();
  }

  @ParameterizedTest(name = "{0}")
  @ValueSource(
      strings = {
        "Kontoauszug 13/2026",
        "Kontoauszug Nr. 13/2026",
        "Kontoauszug Nr 13 / 2026",
        "Kontoauszug Nummer 13/2026",
        "Kontoauszug-Nr. 13/2026",
        "Auszug 13/2026",
        "Auszug Nr. 013/2026",
        "Kontoauszugsnummer 13/2026",
        "Auszugsnummer: 13/2026",
        "KONTOAUSZUG 13/2026",
        "Kontoauszug\u00a013/2026",
        "Kontoauszug\n13/2026",
        "Kontoauszug 13/2026 Seite 1",
        "Kontoauszug 13/2026, erstellt am 01.12.2026",
        "Testbank\nKontoauszug 13/2026\nKontoauszug 13/2026"
      })
  void acceptsTheUsualSpellings(String text) {
    assertThat(StatementText.statedIn(text)).contains(new StatementNumber(2026, 13));
  }

  @ParameterizedTest(name = "{0}")
  @ValueSource(
      strings = {
        "",
        "13/2026",
        "Kontoauszug 13/2026 und Kontoauszug 14/2026",
        "Kontoauszug 13/2026 und Auszug 13/2025",
        "Kontoauszug 0/2026",
        "Kontoauszug 000/2026",
        "Kontoauszug 1000/2026",
        "Kontoauszug 13/26",
        "Kontoauszug 13/0999",
        "Kontoauszug 13/20261",
        "Kontoauszug 13/2026/2",
        "Kontoauszug 2026/13",
        "Kontoauszug vom 13.12.2026",
        "Teilauszug 13/2026",
        "Auszugs 13/2026"
      })
  void givesNeitherForAnythingElse(String text) {
    assertThat(StatementText.statedIn(text)).isEqualTo(Optional.empty());
  }
}
