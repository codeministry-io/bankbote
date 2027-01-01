package com.encircle360.oss.bankbote.delivery;

import static com.encircle360.oss.bankbote.testing.FakeStatements.pdf;
import static org.assertj.core.api.Assertions.assertThat;

import com.encircle360.oss.bankbote.account.Iban;
import com.encircle360.oss.bankbote.erpnext.ErpNextClient;
import com.encircle360.oss.bankbote.secret.Secret;
import com.encircle360.oss.bankbote.statements.StatementSource;
import com.encircle360.oss.bankbote.testing.FakeErpNext;
import com.encircle360.oss.bankbote.testing.FakeHttpServer.Response;
import com.encircle360.oss.bankbote.testing.FakeSource;
import com.encircle360.oss.bankbote.testing.FakeStatements;
import com.encircle360.oss.bankbote.tls.TlsContexts;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Clock;
import java.time.Duration;
import java.time.Instant;
import java.time.LocalDate;
import java.time.ZoneId;
import java.util.List;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.junit.jupiter.api.io.TempDir;
import org.springframework.boot.test.system.CapturedOutput;
import org.springframework.boot.test.system.OutputCaptureExtension;

/**
 * The earliest date for statements: a statement whose year, read from the default layout of its
 * path, lies before the year of the earliest date is not delivered and only counted; a statement
 * whose path names no year is delivered and counted as such.
 */
@ExtendWith(OutputCaptureExtension.class)
class StatementEarliestDateTest {

  static final String A1 = "DE17123456780000000001";
  static final String FOLDER = "Home/Kontoauszüge";
  static final LocalDate FROM = LocalDate.of(2027, 3, 13);
  private static final Clock CLOCK =
      Clock.fixed(Instant.parse("2027-03-27T09:00:00Z"), ZoneId.of("Europe/Berlin"));

  @TempDir Path dir;
  private final FakeSource source = new FakeSource().account("1", A1);
  private final FakeStatements statements =
      new FakeStatements()
          .statement(A1, "2026/2026-011.pdf", pdf("2026 11"))
          .statement(A1, "2026/2026-012.pdf", pdf("2026 12"))
          .statement(A1, "2027/2027-001.pdf", pdf("2027 1"))
          .statement(A1, "2027/2027-002.pdf", pdf("2027 2"))
          .statement(A1, "export/statement.pdf", pdf("no year"));

  private RunReport run(FakeErpNext erp, LocalDate earliestDate) throws Exception {
    return run(erp, earliestDate, statements);
  }

  private RunReport run(FakeErpNext erp, LocalDate earliestDate, StatementSource from)
      throws Exception {
    ErpNextClient client =
        new ErpNextClient(
            "a",
            erp.server().uri(),
            Secret.fromFile(Files.writeString(dir.resolve("key"), "key-a")),
            Secret.fromFile(Files.writeString(dir.resolve("secret"), "secret-a")),
            TlsContexts.system(),
            Duration.ofSeconds(5),
            Duration.ofSeconds(5));
    RunReport report =
        new Delivery(
                List.of(new Delivery.Source(Delivery.Source.HIBISCUS, source)),
                List.of(new Route(Iban.parse(A1), "a")),
                List.of(client),
                CLOCK,
                new Delivery.Statements(from, FOLDER),
                earliestDate)
            .run(FROM);
    RunReportLog.log(report);
    return report;
  }

  private static StatementReport statements(RunReport report) {
    return report.targets().getFirst().accounts().getFirst().statements();
  }

  private static FakeErpNext erp() {
    return new FakeErpNext("key-a", "secret-a").bankAccount("Main - A", A1, true);
  }

  private static List<String> attached(FakeErpNext erp) {
    return erp.attachments().stream().map(doc -> doc.get("file_name").asString()).toList();
  }

  @Test
  void aStatementOfAYearBeforeTheEarliestDateIsNeverDeliveredAndOnlyCounted(CapturedOutput output)
      throws Exception {
    try (FakeErpNext erp = erp()) {
      RunReport report = run(erp, LocalDate.of(2027, 3, 1));

      assertThat(attached(erp))
          .containsExactly(
              A1 + "_2027/2027-001.pdf", A1 + "_2027/2027-002.pdf", A1 + "_export/statement.pdf");
      assertThat(statements(report)).isEqualTo(new StatementReport(5, 3, 0, 0, 0, 2, 1, null));
      assertThat(report.successful()).isTrue();
      assertThat(output.getAll())
          .contains(
              "; statements: found 5, delivered 3, existing 0, skipped 0, failed 0, before earliest"
                  + " date 2, without a year 1");

      RunReport second = run(erp, LocalDate.of(2027, 3, 1));

      assertThat(erp.attachments()).hasSize(3);
      assertThat(statements(second)).isEqualTo(new StatementReport(5, 0, 3, 0, 0, 2, 1, null));
    }
  }

  @Test
  void theStatementsOfTheYearOfTheEarliestDateAreDeliveredWholeEvenBeforeTheDay() throws Exception {
    try (FakeErpNext erp = erp()) {
      RunReport report = run(erp, LocalDate.of(2027, 12, 31));

      assertThat(attached(erp)).contains(A1 + "_2027/2027-001.pdf", A1 + "_2027/2027-002.pdf");
      assertThat(statements(report).beforeEarliestDate()).isEqualTo(2);
    }
  }

  @Test
  void movingTheEarliestDateBackToAnEarlierYearDeliversTheStatementsLeftOutBefore()
      throws Exception {
    try (FakeErpNext erp = erp()) {
      run(erp, LocalDate.of(2027, 1, 1));
      RunReport earlier = run(erp, LocalDate.of(2026, 12, 31));

      assertThat(statements(earlier)).isEqualTo(new StatementReport(5, 2, 3, 0, 0, 0, 1, null));
      assertThat(erp.attachments()).hasSize(5);
    }
  }

  @Test
  void removingTheEarliestDateDeliversTheStatementsLeftOutBeforeAndCountsNothingOfIt(
      CapturedOutput output) throws Exception {
    try (FakeErpNext erp = erp()) {
      run(erp, LocalDate.of(2028, 1, 1));
      assertThat(attached(erp)).containsExactly(A1 + "_export/statement.pdf");

      RunReport unbounded = run(erp, null);

      assertThat(statements(unbounded)).isEqualTo(new StatementReport(5, 4, 1, 0, 0, null));
      assertThat(erp.attachments()).hasSize(5);
      assertThat(output.getAll())
          .contains("; statements: found 5, delivered 4, existing 1, skipped 0, failed 0\n");
    }
  }

  @Test
  void withoutAnEarliestDateEveryStatementIsDeliveredAndTheReportSaysNothingOfIt(
      CapturedOutput output) throws Exception {
    try (FakeErpNext erp = erp()) {
      RunReport report = run(erp, null);

      assertThat(erp.attachments()).hasSize(5);
      assertThat(statements(report)).isEqualTo(new StatementReport(5, 5, 0, 0, 0, null));
      assertThat(statements(report).beforeEarliestDate()).isZero();
      assertThat(statements(report).withoutYear()).isZero();
      assertThat(output.getAll())
          .contains("; statements: found 5, delivered 5, existing 0, skipped 0, failed 0\n")
          .doesNotContain("before earliest date", "without a year");
    }
  }

  /**
   * A bank that sends no number: Hibiscus names every statement of a year {@code 001}, from the
   * second one on with a counter. The folder still names the year.
   */
  @Test
  void aNameWithTheCounterOfHibiscusIsBoundedByTheYearOfItsFolder() throws Exception {
    FakeStatements counted =
        new FakeStatements()
            .statement(A1, "2026/2026-001.pdf", pdf("2026 a"))
            .statement(A1, "2026/2026-001-00001.pdf", pdf("2026 b"))
            .statement(A1, "2026/2026-001-00002.pdf", pdf("2026 c"))
            .statement(A1, "2027/2027-001.pdf", pdf("2027 a"))
            .statement(A1, "2027/2027-001-00001.pdf", pdf("2027 b"))
            .statement(A1, "2026/2027-001-00001.pdf", pdf("two years"));
    try (FakeErpNext erp = erp()) {
      RunReport report = run(erp, LocalDate.of(2027, 1, 1), counted);

      assertThat(statements(report)).isEqualTo(new StatementReport(6, 3, 0, 0, 0, 3, 1, null));
      assertThat(attached(erp))
          .containsExactlyInAnyOrder(
              A1 + "_2027/2027-001.pdf",
              A1 + "_2027/2027-001-00001.pdf",
              A1 + "_2026/2027-001-00001.pdf");
    }
  }

  @Test
  void whenEveryStatementIsTooEarlyErpNextIsNotAskedForAFile() throws Exception {
    FakeStatements old =
        new FakeStatements()
            .statement(A1, "2025/2025-001.pdf", pdf("2025 1"))
            .statement(A1, "2026/2026-001.pdf", pdf("2026 1"));
    try (FakeErpNext erp = erp()) {
      RunReport report = run(erp, LocalDate.of(2027, 1, 1), old);

      assertThat(statements(report)).isEqualTo(new StatementReport(2, 0, 0, 0, 0, 2, 0, null));
      assertThat(report.successful()).isTrue();
      assertThat(erp.requests()).noneMatch(r -> r.uri().getPath().contains("File"));
    }
  }

  @Test
  void aStoppedTargetCountsOnlyTheStatementsItWouldHaveDeliveredAsFailed() throws Exception {
    source.booked("1", "11", "2027-03-20", "-10.00");
    try (FakeErpNext erp = erp()) {
      erp.override(request ->
          request.method().equals("POST")
                  && request.uri().getRawPath().contains("Bank%20Transaction")
              ? Response.json(503, "{}")
              : null);

      RunReport report = run(erp, LocalDate.of(2027, 1, 1));

      assertThat(statements(report))
          .isEqualTo(
              new StatementReport(5, 0, 0, 0, 3, 2, 1, "ERPNext a is unavailable (HTTP 503)"));
      assertThat(erp.attachments()).isEmpty();
    }
  }
}
