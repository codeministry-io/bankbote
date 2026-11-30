package com.encircle360.oss.bankbote.delivery;

import static org.assertj.core.api.Assertions.assertThat;

import com.encircle360.oss.bankbote.account.AccountKey;
import com.encircle360.oss.bankbote.statements.UnmappedDirectory;
import java.time.Clock;
import java.time.Duration;
import java.time.Instant;
import java.time.LocalDate;
import java.util.List;
import java.util.concurrent.BlockingQueue;
import java.util.concurrent.LinkedBlockingQueue;
import java.util.concurrent.TimeUnit;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.springframework.boot.test.system.CapturedOutput;
import org.springframework.boot.test.system.OutputCaptureExtension;

@ExtendWith(OutputCaptureExtension.class)
class ReportsTest {

  private static final AccountReport OK = new AccountReport("DE17…0001", 2, 2, 0, 0, 0, 1, null);
  private static final AccountReport FAILED =
      new AccountReport("DE87…0002", 1, 0, 0, 0, 1, 0, "ERPNext a is unavailable (HTTP 503)");
  private static final AccountReport WARNED =
      new AccountReport("DE60…0003", 0, 0, 0, 0, 0, 0, "the source has no account with this IBAN");

  @Test
  void aTargetSucceedsOnlyWithoutAnyErrorOrFailure() {
    assertThat(new TargetReport("a", List.of(OK), null).successful()).isTrue();
    assertThat(new TargetReport("a", List.of(OK), "stopped").successful()).isFalse();
    assertThat(new TargetReport("a", List.of(OK, FAILED), null).successful()).isFalse();
    assertThat(new TargetReport("a", List.of(WARNED), null).successful()).isFalse();
  }

  @Test
  void logsCountsAndMaskedIbansPerTargetAndAccount(CapturedOutput output) {
    RunReport report =
        new RunReport(
            Instant.parse("2026-11-27T09:00:00Z"),
            Instant.parse("2026-11-27T09:00:01.5Z"),
            LocalDate.of(2026, 11, 13),
            null,
            List.of(
                new TargetReport(
                    "company-a",
                    List.of(OK, FAILED, WARNED),
                    "ERPNext company-a is unavailable (HTTP 503)")),
            List.of(
                new UnmappedAccount("DE06…0005", "5", 2), new UnmappedAccount("none", "6", -1)));

    RunReportLog.log(report);

    assertThat(output.getAll())
        .contains("target company-a: ERPNext company-a is unavailable (HTTP 503)")
        .contains(
            "target company-a account DE17…0001: found 2, delivered 2, existing 0, pending 0, failed 0,"
                + " with bank id 1")
        .contains(
            "WARN",
            "target company-a account DE87…0002: found 1, delivered 0, existing 0, pending 0, failed 1,"
                + " with bank id 0 (ERPNext a is unavailable (HTTP 503))")
        .contains(
            "target company-a account DE60…0003: found 0, delivered 0, existing 0, pending 0, failed 0, with bank id 0 (the source has no account with this IBAN)")
        .contains(
            "account DE06…0005 (id 5 at the source) is mapped to no target; its 2 transaction(s)")
        .contains(
            "account none (id 6 at the source) is mapped to no target; its unknown number of transaction(s)")
        .contains("run from 2026-11-13 ended with failures in 1500 ms");
  }

  @Test
  void logsAFailedSourceAndASuccessfulRun(CapturedOutput output) {
    RunReportLog.log(
        new RunReport(
            null,
            null,
            LocalDate.of(2026, 11, 13),
            "Hibiscus Server answered HTTP 500",
            List.of(),
            List.of()));
    RunReportLog.log(
        new RunReport(null, Instant.now(), LocalDate.of(2026, 11, 14), null, List.of(), List.of()));
    RunReportLog.log(
        new RunReport(Instant.now(), null, LocalDate.of(2026, 11, 15), null, List.of(), List.of()));

    assertThat(output.getAll())
        .contains("run from 2026-11-13 failed: Hibiscus Server answered HTTP 500")
        .contains("run from 2026-11-14 succeeded in 0 ms")
        .contains("run from 2026-11-15 succeeded in 0 ms");
  }

  @Test
  void aScheduledRunAndTheRunAfterTheStartAskTheCoordinator() throws InterruptedException {
    BlockingQueue<RunReport> reports = new LinkedBlockingQueue<>();
    try (RunCoordinator coordinator =
        new RunCoordinator(
            from -> new RunReport(null, null, from, null, List.of(), List.of()),
            Clock.systemUTC(),
            14,
            null,
            Duration.ZERO,
            reports::add)) {
      ScheduledRuns scheduled = new ScheduledRuns(coordinator);

      scheduled.afterStart();
      assertThat(reports.poll(5, TimeUnit.SECONDS)).isNotNull();
      scheduled.bySchedule();
      assertThat(reports.poll(5, TimeUnit.SECONDS)).isNotNull();
    }
  }

  private static final AccountReport WITH_STATEMENTS =
      new AccountReport(
          "DE17…0001", 2, 2, 0, 0, 0, 1, null, new StatementReport(3, 1, 2, 1, 0, null));
  private static final AccountReport STATEMENT_FAILED =
      new AccountReport(
          "DE87…0002",
          1,
          1,
          0,
          0,
          0,
          0,
          null,
          new StatementReport(2, 1, 0, 0, 1, "a statement cannot be read: IOException"));

  @Test
  void aFailedStatementMakesTheRunUnsuccessfulButNotItsTransactions() {
    assertThat(new StatementReport(1, 1, 0, 5, 0, null).successful()).isTrue();
    assertThat(new StatementReport(1, 0, 0, 0, 1, null).successful()).isFalse();
    assertThat(new StatementReport(0, 0, 0, 0, 0, "x").successful()).isFalse();
    TargetReport target = new TargetReport("a", List.of(WITH_STATEMENTS, STATEMENT_FAILED), null);
    assertThat(target.successful()).isFalse();
    assertThat(target.transactionsSuccessful()).isTrue();
    assertThat(new TargetReport("a", List.of(WITH_STATEMENTS), null).successful()).isTrue();
    assertThat(new TargetReport("a", List.of(OK), "stopped").transactionsSuccessful()).isFalse();
    assertThat(new TargetReport("a", List.of(FAILED), null).transactionsSuccessful()).isFalse();
    RunReport run =
        new RunReport(null, null, LocalDate.of(2026, 11, 13), null, List.of(target), List.of());
    assertThat(run.successful()).isFalse();
    assertThat(run.transactionsSuccessful()).isTrue();
    assertThat(
            new RunReport(null, null, LocalDate.of(2026, 11, 13), "down", List.of(), List.of())
                .transactionsSuccessful())
        .isFalse();
    assertThat(run.unmappedStatements()).isNull();
  }

  @Test
  void logsTheStatementsOfEachAccountAndTheFilesThatGoNowhere(CapturedOutput output) {
    RunReport report =
        new RunReport(
            Instant.parse("2026-11-27T09:00:00Z"),
            Instant.parse("2026-11-27T09:00:01Z"),
            LocalDate.of(2026, 11, 13),
            null,
            List.of(
                new TargetReport("company-a", List.of(WITH_STATEMENTS, STATEMENT_FAILED), null)),
            List.of(),
            List.of(new UnmappedDirectory("DE06…0005", 2), new UnmappedDirectory("none", 1)));

    RunReportLog.log(report);

    assertThat(output.getAll())
        .contains(
            "INFO",
            "target company-a account DE17…0001: found 2, delivered 2, existing 0, pending 0, failed"
                + " 0, with bank id 1; statements: found 3, delivered 1, existing 2, skipped 1,"
                + " failed 0")
        .contains(
            "WARN",
            "target company-a account DE87…0002: found 1, delivered 1, existing 0, pending 0, failed"
                + " 0, with bank id 0; statements: found 2, delivered 1, existing 0, skipped 0,"
                + " failed 1 (a statement cannot be read: IOException)")
        .contains(
            "the statements of account DE06…0005 are mapped to no target; its 2 file(s) go nowhere")
        .contains(
            "1 file(s) of the statements directory are not below a directory named by a valid IBAN;"
                + " they go nowhere")
        .contains("run from 2026-11-13 ended with failures in 1000 ms");
  }

  @Test
  void withoutStatementsTheLogNamesNone(CapturedOutput output) {
    RunReportLog.log(
        new RunReport(
            null,
            null,
            LocalDate.of(2026, 11, 13),
            null,
            List.of(new TargetReport("company-a", List.of(OK), null)),
            List.of()));

    assertThat(output.getAll()).doesNotContain("; statements:", "statements directory");
  }

  @Test
  void logsTheStatementsOfATargetInDocumentModeAsDocuments(CapturedOutput output) {
    RunReportLog.log(
        new RunReport(
            null,
            null,
            LocalDate.of(2026, 11, 13),
            null,
            List.of(
                new TargetReport("company-a", List.of(WITH_STATEMENTS), null, "attachment"),
                new TargetReport("company-b", List.of(WITH_STATEMENTS), null, "document")),
            List.of(),
            List.of()));

    assertThat(output.getAll())
        .contains(
            "target company-a account DE17…0001: found 2, delivered 2, existing 0, pending 0, failed"
                + " 0, with bank id 1; statements: found 3",
            "target company-b account DE17…0001: found 2, delivered 2, existing 0, pending 0, failed"
                + " 0, with bank id 1; statements as documents: found 3, delivered 1, existing 2,"
                + " skipped 1, failed 0");
    assertThat(new TargetReport("company-a", List.of(), null).statementMode()).isNull();
  }

  @Test
  void logsOnceWhatATargetDoesNotStoreOfTheStructuredBankDataAsInformation(CapturedOutput output) {
    String note = "structured bank data is not stored there: it has no Bankbote app";
    TargetReport noted = new TargetReport("company-b", List.of(OK), null, null, note);
    RunReportLog.log(
        new RunReport(
            null,
            null,
            LocalDate.of(2026, 11, 13),
            null,
            List.of(new TargetReport("company-a", List.of(OK), null), noted),
            List.of(),
            List.of()));

    assertThat(output.getAll())
        .containsOnlyOnce("target company-b: " + note)
        .doesNotContain("target company-a: ");
    assertThat(noted.successful()).isTrue();
    assertThat(new TargetReport("company-a", List.of(), null, "document").note()).isNull();
  }

  private static final AccountReport BY_NUMBER =
      new AccountReport(
          "WALLET:AB…MN:EUR",
          AccountKey.Kind.ACCOUNT_NUMBER,
          0,
          0,
          0,
          0,
          0,
          0,
          "the source wallet could not be read in this run",
          null);

  @Test
  void logsEverySourceOfARunWithSeveralAndNamesTheSourceOfAnUnmappedAccount(CapturedOutput output) {
    RunReport report =
        new RunReport(
            null,
            null,
            LocalDate.of(2026, 11, 13),
            "wallet: the wallet cannot be reached: ConnectException",
            List.of(
                new SourceReport("hibiscus", 3, null),
                new SourceReport("wallet", 0, "the wallet cannot be reached: ConnectException")),
            List.of(new TargetReport("company-a", List.of(OK, BY_NUMBER), null)),
            List.of(
                new UnmappedAccount("DE06…0005", AccountKey.Kind.IBAN, "hibiscus", "5", 2),
                new UnmappedAccount(
                    "WALLET:AB…MN:USD", AccountKey.Kind.ACCOUNT_NUMBER, "wallet", "m2", -1)),
            null);

    RunReportLog.log(report);

    assertThat(output.getAll())
        .contains("source hibiscus: 3 account(s)")
        .contains("source wallet cannot be read: the wallet cannot be reached: ConnectException")
        .contains(
            "target company-a account WALLET:AB…MN:EUR: found 0, delivered 0, existing 0, pending"
                + " 0, failed 0, with bank id 0 (the source wallet could not be read in this run)")
        .contains(
            "account DE06…0005 (id 5 at the source hibiscus) is mapped to no target; its 2"
                + " transaction(s)")
        .contains(
            "account WALLET:AB…MN:USD (id m2 at the source wallet) is mapped to no target; its"
                + " unknown number of transaction(s)")
        .contains("run from 2026-11-13 ended with failures in 0 ms");
    assertThat(report.successful()).isFalse();
    assertThat(report.transactionsSuccessful()).isFalse();
    assertThat(BY_NUMBER.iban()).isNull();
    assertThat(OK.iban()).isEqualTo("DE17…0001");
    assertThat(OK.account()).isEqualTo("DE17…0001");
    assertThat(OK.kind()).isEqualTo(AccountKey.Kind.IBAN);
  }

  @Test
  void aRunWithoutAnySourceReadLogsItsErrorsAndEndsThere(CapturedOutput output) {
    RunReportLog.log(
        new RunReport(
            null,
            null,
            LocalDate.of(2026, 11, 13),
            "hibiscus: Hibiscus Server answered HTTP 500; wallet: cannot be reached",
            List.of(
                new SourceReport("hibiscus", 0, "Hibiscus Server answered HTTP 500"),
                new SourceReport("wallet", 0, "cannot be reached")),
            List.of(),
            List.of(),
            null));

    assertThat(output.getAll())
        .contains("source hibiscus cannot be read: Hibiscus Server answered HTTP 500")
        .contains(
            "run from 2026-11-13 failed: hibiscus: Hibiscus Server answered HTTP 500; wallet:"
                + " cannot be reached")
        .doesNotContain("ended with failures");
  }

  @Test
  void aRunWithOneSourceLogsNoLineForIt(CapturedOutput output) {
    RunReportLog.log(
        new RunReport(
            null,
            null,
            LocalDate.of(2026, 11, 13),
            null,
            List.of(new SourceReport("hibiscus", 3, null)),
            List.of(new TargetReport("company-a", List.of(OK), null)),
            List.of(new UnmappedAccount("DE06…0005", AccountKey.Kind.IBAN, "hibiscus", "5", 2)),
            null));

    assertThat(output.getAll())
        .doesNotContain("source hibiscus")
        .contains("account DE06…0005 (id 5 at the source) is mapped to no target");
    assertThat(new SourceReport("hibiscus", 3, null).successful()).isTrue();
    assertThat(new SourceReport("hibiscus", 0, "x").successful()).isFalse();
  }
}
