package com.encircle360.oss.bankbote.statements;

import static org.assertj.core.api.Assertions.assertThat;

import java.util.Optional;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.CsvSource;
import org.junit.jupiter.params.provider.ValueSource;

/** Year and number only from a path in the default layout of Hibiscus, see docs/hibiscus.md. */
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
}
