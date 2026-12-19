package com.encircle360.oss.bankbote.statements;

import static org.assertj.core.api.Assertions.assertThat;
import static org.junit.jupiter.api.Assertions.assertTimeoutPreemptively;

import com.encircle360.oss.bankbote.testing.FakeStatements;
import com.encircle360.oss.bankbote.testing.StatementPdfs;
import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.time.Duration;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;
import java.util.Optional;
import org.apache.pdfbox.Loader;
import org.apache.pdfbox.cos.COSName;
import org.apache.pdfbox.pdmodel.PDDocument;
import org.apache.pdfbox.pdmodel.PDResources;
import org.apache.pdfbox.pdmodel.font.PDFont;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.ValueSource;
import org.springframework.boot.test.system.CapturedOutput;
import org.springframework.boot.test.system.OutputCaptureExtension;

/**
 * Year and number from the heading on the first page of a statement in PDF, only where it states
 * them unambiguously. The statements are invented.
 */
@ExtendWith(OutputCaptureExtension.class)
class StatementTextTest {

  private static final String UNREADABLE =
      "A statement in PDF could not be read for its year and number";

  @Test
  void readsNumberAndYearFromTheHeadingOfTheFirstPage() {
    byte[] pdf =
        StatementPdfs.page(
            "Testbank Nord",
            "Kontoauszug 13/2026",
            "Seite 1 von 1",
            "Kontostand am 30.11.2026, Auszug Nr. 12 1.234,56 EUR",
            "Kontostand am 31.12.2026, Auszug Nr. 13 1.300,00 EUR");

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
    byte[] pdf = StatementPdfs.page("Kontoauszug 13/2026", "Kontoauszug Nr. 013 / 2026");

    assertThat(StatementText.stated(pdf)).contains(new StatementNumber(2026, 13));
  }

  @Test
  void twoDifferentStatementsOnTheFirstPageGiveNeither() {
    byte[] pdf = StatementPdfs.page("Kontoauszug 13/2026", "Übertrag aus Kontoauszug 12/2026");

    assertThat(StatementText.stated(pdf)).isEmpty();
  }

  @Test
  void aFirstPageWithoutTheHeadingGivesNeither() {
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
        .containsPattern("WARN .*" + UNREADABLE)
        .doesNotContain("user-secret")
        .doesNotContain("13/2026");
  }

  @Test
  void bytesThatOnlyStartLikeAPdfGiveNeitherAndThrowNothing(CapturedOutput output) {
    assertThat(StatementText.stated(FakeStatements.pdf("A1 13/2026"))).isEmpty();
    byte[] pdf = StatementPdfs.page("Kontoauszug 13/2026");
    assertThat(StatementText.stated(Arrays.copyOf(pdf, 40))).isEmpty();
    assertThat(output).contains(UNREADABLE).doesNotContain("13/2026");
  }

  @Test
  void contentThatIsNoPdfIsNotRead() {
    byte[] mt940 = ":20:STARTUMS\n:28C:13/1\n".getBytes(StandardCharsets.ISO_8859_1);

    assertThat(StatementText.stated(mt940)).isEmpty();
    assertThat(StatementText.stated(new byte[0])).isEmpty();
    assertThat(StatementText.stated("%PD".getBytes(StandardCharsets.ISO_8859_1))).isEmpty();
  }

  /** A page that holds more text than any statement stops being read: memory stays bounded. */
  @Test
  void aFirstPageWithTooMuchTextGivesNeither(CapturedOutput output) {
    byte[] small = StatementPdfs.manyCharacters("Kontoauszug 13/2026", 10_000);
    byte[] huge = StatementPdfs.manyCharacters("Kontoauszug 13/2026", 200_000);

    assertThat(StatementText.stated(small)).contains(new StatementNumber(2026, 13));
    assertThat(StatementText.stated(huge)).isEmpty();
    assertThat(output).containsPattern("WARN .*" + UNREADABLE + " \\(TooMuchText\\)");
  }

  /** Operators that draw nothing are bounded too: a page of them stops being read. */
  @Test
  void aFirstPageWithTooManyOperatorsGivesNeither(CapturedOutput output) {
    byte[] pdf = StatementPdfs.emptyOperators("Kontoauszug 13/2026", 300_000);

    assertThat(StatementText.stated(StatementPdfs.emptyOperators("Kontoauszug 13/2026", 1_000)))
        .contains(new StatementNumber(2026, 13));
    assertThat(StatementText.stated(pdf)).isEmpty();
    assertThat(output).containsPattern("WARN .*" + UNREADABLE + " \\(TooMuchText\\)");
  }

  @Test
  void pathologicalWhiteSpaceIsMatchedInLinearTime() {
    String spaces = " ".repeat(60_000);
    assertTimeoutPreemptively(
        Duration.ofSeconds(2),
        () -> {
          assertThat(StatementText.statedIn("(Auszug" + spaces + "13/2026")).isEmpty();
          assertThat(StatementText.statedIn("Kontoauszug" + spaces + "13/2026")).isEmpty();
          assertThat(StatementText.statedIn("Kontoauszug Nr." + spaces)).isEmpty();
          assertThat(StatementText.statedIn("Kontoauszug 13" + spaces + "/2026")).isEmpty();
          assertThat(StatementText.statedIn("Kontoauszug ".repeat(20_000))).isEmpty();
        });
  }

  @Test
  void theSelfCheckReadsTheStatementThatTheProgramCarries() throws IOException {
    assertThat(StatementText.selfCheck()).isTrue();
    try (InputStream in = StatementText.class.getResourceAsStream(StatementText.SELF_CHECK);
        PDDocument document = Loader.loadPDF(in.readAllBytes())) {
      PDResources resources = document.getPage(0).getResources();
      List<String> fonts = new ArrayList<>();
      for (COSName name : resources.getFontNames()) {
        PDFont font = resources.getFont(name);
        fonts.add(font.getSubType() + " " + font.getName() + " " + font.isEmbedded());
      }
      assertThat(fonts)
          .anyMatch(font -> font.startsWith("Type0 ") && font.endsWith(" true"))
          .contains("Type1 Helvetica-Bold false", "Type1 Courier false", "Type1 Times-Roman false");
    }
  }

  @Test
  void theSelfCheckFailsForAStatementWithoutItsHeading() {
    assertThat(StatementText.selfCheck(StatementPdfs.page("Umsätze"))).isFalse();
    assertThat(StatementText.selfCheck(StatementPdfs.selfCheck())).isTrue();
  }

  @ParameterizedTest(name = "{0}")
  @ValueSource(
      strings = {
        "Kontoauszug 13/2026",
        "Kontoauszug Nr. 13/2026",
        "Kontoauszug Nr 13 / 2026",
        "Kontoauszug Nummer 13/2026",
        "Kontoauszug-Nr. 13/2026",
        "Kontoauszugsnummer 13/2026",
        "Kontoauszug Nr.: 013/2026",
        "KONTOAUSZUG 13/2026",
        "  Kontoauszug 13/2026",
        "Kontoauszug\u00a013/2026",
        "Kontoauszug\t13/2026",
        "Kontoauszug 13/2026 Seite 1",
        "Kontoauszug 13/2026, erstellt am 01.12.2026",
        "Kontoauszug 13/2026\nKontostand am 30.11.2026, Auszug Nr. 12 1.234,56 EUR",
        "Testbank\nKontoauszug 13/2026\nKontoauszug 13/2026"
      })
  void acceptsTheHeading(String text) {
    assertThat(StatementText.statedIn(text)).contains(new StatementNumber(2026, 13));
  }

  @ParameterizedTest(name = "{0}")
  @ValueSource(
      strings = {
        "",
        "13/2026",
        "Auszug 13/2026",
        "Auszug Nr. 13/2026",
        "Auszugsnummer 13/2026",
        "Kontoauszug Nr. 13 vom 30.11.2026, alter Saldo lt. Auszug 12/2026",
        "Rechnungsabschluss siehe Auszug 3/2026",
        "Depot-Kontoauszug 5/2026",
        "Teilkontoauszug 5/2026",
        "Kontoauszug 13/2026 und Kontoauszug 14/2026",
        "Kontoauszug 12/2026 - 13/2026",
        "Kontoauszug 12/2026-13/2026",
        "Kontoauszug 13/2026-01",
        "Kontoauszug 13/2026.1",
        "Kontoauszug 13/2026/2",
        "Kontoauszug 13/20261",
        "Kontoauszug\n13/2026",
        "Kontoauszug 13\n/2026",
        "Kontoauszug 0/2026",
        "Kontoauszug 000/2026",
        "Kontoauszug 1000/2026",
        "Kontoauszug 13/26",
        "Kontoauszug 13/0999",
        "Kontoauszug 2026/13",
        "Kontoauszug vom 13.12.2026",
        "Kontoauszugs 13/2026",
        "Kontoauszug Nr. 13 vom 30.11.2026, alter Saldo lt. Kontoauszug 12/2026",
        "Rechnungsabschluss siehe Kontoauszug 3/2026",
        "Kontoauszug 12/2026 bis 13/2026",
        "Kontoauszug 12/2026 \u2013 13/2026",
        "Kontoauszug 12/2026\u201413/2026",
        "Depot Kontoauszug 5/2026",
        "Depot- Kontoauszug 5/2026",
        "Depot\u2013Kontoauszug 5/2026",
        "Depot\u00adKontoauszug 5/2026",
        "Giro\nkontoauszug 5/2026"
      })
  void givesNeitherForAnythingElse(String text) {
    assertThat(StatementText.statedIn(text)).isEqualTo(Optional.empty());
  }
}
