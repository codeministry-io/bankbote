package com.encircle360.oss.bankbote.statements;

import static org.assertj.core.api.Assertions.assertThat;

import com.encircle360.oss.bankbote.testing.FakeStatements;
import com.encircle360.oss.bankbote.testing.StatementPdfs;
import java.nio.charset.StandardCharsets;
import java.util.Optional;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.CsvSource;
import org.junit.jupiter.params.provider.ValueSource;

/**
 * Year and number from the heading of a statement in PDF, in or next to the year of its folder and
 * not against the number of its name, otherwise only from a path in the default layout of Hibiscus
 * with a number above 1, see docs/hibiscus.md.
 */
class StatementNumberTest {

  @ParameterizedTest(name = "{0}")
  @CsvSource({
    "2026/2026-010.pdf, 2026, 10",
    "2026/2026-001.pdf, 2026, 1",
    "2025/2025-999.pdf, 2025, 999",
    "2026/2026-1000.pdf, 2026, 1000",
    "2026/2026-123456789.pdf, 2026, 123456789",
    "2026/2026-007.sta, 2026, 7",
    "2026/2026-007.iso, 2026, 7"
  })
  void readsYearAndNumberOfTheDefaultLayout(String path, int year, int number) {
    assertThat(StatementNumber.fromSourcePath(path)).contains(new StatementNumber(year, number));
  }

  @ParameterizedTest(name = "{0}")
  @ValueSource(
      strings = {
        "2026-010.pdf",
        "2026/2025-010.pdf",
        "2026/2026-10.pdf",
        "2026/2026-0010.pdf",
        "2026/2026-000.pdf",
        "2026/2026-010-00001.pdf",
        "2026/2026-010.PDF",
        "2026/2026-010.pdf.pdf",
        "2026/2026-010.xml",
        "2026/2026-010",
        "0999/0999-010.pdf",
        "archiv/2026/2026-010.pdf",
        "2026/12/2026-010.pdf",
        "2026/Kontoauszug 2026-010.pdf",
        "2026/2026-1234567890.pdf",
        ""
      })
  void sendsNeitherForAnyOtherPath(String path) {
    assertThat(StatementNumber.fromSourcePath(path)).isEqualTo(Optional.empty());
  }

  @ParameterizedTest(name = "{0}")
  @CsvSource({
    "2026/2026-010.pdf, 2026",
    "2026/2026-001-00001.pdf, 2026",
    "2026/2026-010-00002.sta, 2026",
    "2026/2026-010.PDF, 2026",
    "2026/12/statement.pdf, 2026",
    "2026/Kontoauszug 2026-010.pdf, 2026"
  })
  void theYearOfAPathIsThatOfItsFolder(String path, int year) {
    assertThat(StatementNumber.yearOf(path)).hasValue(year);
  }

  /** A folder and a name that state two years leave it open which one holds. */
  @ParameterizedTest(name = "{0}")
  @ValueSource(
      strings = {
        "2026/2027-010.pdf",
        "2026/2027-001-00001.pdf",
        "2026-001-00001.pdf",
        "0999/0999-010.pdf",
        "archiv/2026/2026-010.pdf",
        "20261/2026-010.pdf",
        "2026/",
        ""
      })
  void aPathWithoutAYearFolderOrWithAnotherYearInTheNameHasNoYear(String path) {
    assertThat(StatementNumber.yearOf(path)).isEmpty();
  }

  @Test
  void theHeadingOfTheStatementGivesYearAndNumberWhereTheNameGivesNone() {
    byte[] pdf = StatementPdfs.page("Kontoauszug 13/2026");

    assertThat(StatementNumber.of("2026/2026-001.pdf", pdf))
        .contains(new StatementNumber(2026, 13));
    assertThat(StatementNumber.of("2026/2026-001-00001.pdf", pdf))
        .contains(new StatementNumber(2026, 13));
    assertThat(StatementNumber.of("2026/2026-013.pdf", pdf))
        .contains(new StatementNumber(2026, 13));
  }

  /** A statement of December may lie in the folder of the next year, and one of January before. */
  @Test
  void theYearOfTheHeadingIsTheYearOfTheFolderOrNextToIt() {
    byte[] pdf = StatementPdfs.page("Kontoauszug 13/2026");

    assertThat(StatementNumber.of("2027/2027-001.pdf", pdf))
        .contains(new StatementNumber(2026, 13));
    assertThat(StatementNumber.of("2025/2025-001-00001.pdf", pdf))
        .contains(new StatementNumber(2026, 13));
    assertThat(StatementNumber.of("2028/2028-001.pdf", pdf)).isEmpty();
    assertThat(StatementNumber.of("2024/2024-001-00002.pdf", pdf)).isEmpty();
    assertThat(StatementNumber.of("archiv/Auszug.pdf", pdf)).isEmpty();
    assertThat(StatementNumber.of("Auszug.pdf", pdf)).isEmpty();
  }

  @Test
  void aHeadingThatContradictsANumberOfTheNameGivesNeitherAndSaysSo() {
    byte[] pdf = StatementPdfs.page("Kontoauszug 13/2026");
    java.util.concurrent.atomic.AtomicInteger conflicts =
        new java.util.concurrent.atomic.AtomicInteger();

    assertThat(StatementNumber.of("2026/2026-099.pdf", pdf, conflicts::incrementAndGet)).isEmpty();
    assertThat(StatementNumber.of("2027/2027-002.pdf", pdf, conflicts::incrementAndGet)).isEmpty();
    assertThat(conflicts).hasValue(2);
    assertThat(StatementNumber.of("2026/2026-013.pdf", pdf, conflicts::incrementAndGet))
        .contains(new StatementNumber(2026, 13));
    assertThat(StatementNumber.of("2026/2026-001.pdf", pdf, conflicts::incrementAndGet))
        .contains(new StatementNumber(2026, 13));
    assertThat(conflicts).hasValue(2);
    assertThat(StatementNumber.of("2026/2026-099.pdf", pdf)).isEmpty();
  }

  @Test
  void aNameWithTheCounterOfHibiscusAndNoHeadingGivesNeither() {
    assertThat(StatementNumber.of("2026/2026-001-00001.pdf", FakeStatements.pdf("A1"))).isEmpty();
    assertThat(StatementNumber.of("2026/2026-010-00002.pdf", StatementPdfs.page("Umsätze")))
        .isEmpty();
  }

  @Test
  void withoutTheHeadingTheNameCountsFromNumberTwo() {
    byte[] noText = StatementPdfs.page("Umsätze");

    assertThat(StatementNumber.of("2026/2026-010.pdf", noText))
        .contains(new StatementNumber(2026, 10));
    assertThat(StatementNumber.of("2026/2026-002.pdf", FakeStatements.pdf("A1")))
        .contains(new StatementNumber(2026, 2));
    assertThat(
            StatementNumber.of(
                "2026/2026-007.sta", ":20:STARTUMS\n".getBytes(StandardCharsets.ISO_8859_1)))
        .contains(new StatementNumber(2026, 7));
  }

  @Test
  void withoutTheHeadingTheNumberOneOfTheNameIsNotSent() {
    assertThat(StatementNumber.of("2026/2026-001.pdf", StatementPdfs.page("Umsätze"))).isEmpty();
    assertThat(StatementNumber.of("2026/2026-001.pdf", FakeStatements.pdf("A1"))).isEmpty();
    assertThat(
            StatementNumber.of(
                "2026/2026-001.sta", ":20:STARTUMS\n".getBytes(StandardCharsets.ISO_8859_1)))
        .isEmpty();
  }

  @Test
  void anAmbiguousHeadingFallsBackToTheName() {
    byte[] pdf = StatementPdfs.page("Kontoauszug 13/2026", "Kontoauszug 12/2026");

    assertThat(StatementNumber.of("2026/2026-013.pdf", pdf))
        .contains(new StatementNumber(2026, 13));
    assertThat(StatementNumber.of("2026/2026-001.pdf", pdf)).isEmpty();
  }
}
