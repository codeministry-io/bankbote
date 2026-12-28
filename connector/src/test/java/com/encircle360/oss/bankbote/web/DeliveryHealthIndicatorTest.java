package com.encircle360.oss.bankbote.web;

import static org.assertj.core.api.Assertions.assertThat;

import com.encircle360.oss.bankbote.account.AccountKey;
import com.encircle360.oss.bankbote.delivery.AccountReport;
import com.encircle360.oss.bankbote.delivery.RunCoordinator;
import com.encircle360.oss.bankbote.delivery.RunReport;
import com.encircle360.oss.bankbote.delivery.SourceReport;
import com.encircle360.oss.bankbote.delivery.StatementReport;
import com.encircle360.oss.bankbote.delivery.TargetReport;
import com.encircle360.oss.bankbote.delivery.UnmappedAccount;
import com.encircle360.oss.bankbote.source.SourceDetails;
import com.encircle360.oss.bankbote.statements.UnmappedDirectory;
import java.time.Clock;
import java.time.Duration;
import java.time.LocalDate;
import java.util.List;
import java.util.Map;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;
import org.junit.jupiter.api.Test;
import org.springframework.boot.health.contributor.Health;
import org.springframework.boot.health.contributor.Status;

class DeliveryHealthIndicatorTest {

  private static Health healthAfter(RunReport report) throws InterruptedException {
    return healthAfter(report, null);
  }

  private static Health healthAfter(RunReport report, LocalDate backfillFrom)
      throws InterruptedException {
    CountDownLatch done = new CountDownLatch(1);
    try (RunCoordinator coordinator =
        new RunCoordinator(
            from -> report,
            Clock.systemUTC(),
            14,
            backfillFrom,
            Duration.ZERO,
            r -> done.countDown())) {
      DeliveryHealthIndicator indicator = new DeliveryHealthIndicator(coordinator);
      if (report == null) {
        return indicator.health();
      }
      coordinator.requestRun();
      assertThat(done.await(5, TimeUnit.SECONDS)).isTrue();
      while (coordinator.running()) {
        Thread.onSpinWait();
      }
      return indicator.health();
    }
  }

  @Test
  void isUpWithoutARunYet() throws InterruptedException {
    Health health = healthAfter(null);

    assertThat(health.getStatus()).isEqualTo(Status.UP);
    assertThat(health.getDetails()).containsEntry("running", false).doesNotContainKey("lastRun");
  }

  @Test
  void isDownAfterARunWithAFailureAndShowsItPerTarget() throws InterruptedException {
    RunReport report =
        new RunReport(
            null,
            null,
            LocalDate.of(2026, 11, 13),
            null,
            List.of(
                new TargetReport(
                    "company-b",
                    List.of(
                        new AccountReport(
                            "DE60…0003",
                            1,
                            0,
                            0,
                            0,
                            1,
                            2,
                            "ERPNext company-b is unavailable (HTTP 503)")),
                    "ERPNext company-b is unavailable (HTTP 503)")),
            List.of());

    Health health = healthAfter(report);

    assertThat(health.getStatus()).isEqualTo(Status.DOWN);
    assertThat(health.getDetails().get("lastRun").toString())
        .contains(
            "name=company-b",
            "iban=DE60…0003",
            "failed=1",
            "withBankId=2",
            "successful=false",
            "from=2026-11-13")
        .doesNotContain("statements");
  }

  @Test
  void showsTheStatementsOfEachAccountAndTheFilesThatGoNowhere() throws InterruptedException {
    RunReport report =
        new RunReport(
            null,
            null,
            LocalDate.of(2026, 11, 13),
            null,
            List.of(
                new TargetReport(
                    "company-a",
                    List.of(
                        new AccountReport(
                            "DE17…0001",
                            1,
                            1,
                            0,
                            0,
                            0,
                            0,
                            null,
                            new StatementReport(
                                3, 1, 1, 1, 1, "a statement cannot be read: IOException"))),
                    null)),
            List.of(),
            List.of(new UnmappedDirectory("DE06…0005", 2)));

    Health health = healthAfter(report);

    assertThat(health.getStatus()).isEqualTo(Status.DOWN);
    assertThat(health.getDetails().get("lastRun").toString())
        .contains(
            "statements={found=3, delivered=1, existing=1, skipped=1, failed=1,"
                + " error=a statement cannot be read: IOException}",
            "unmappedStatements=[{iban=DE06…0005, files=2}]");
  }

  private static RunReport run(String sourceError) {
    return new RunReport(null, null, LocalDate.of(2026, 1, 1), sourceError, List.of(), List.of());
  }

  @Test
  void showsTheStatementsBeforeTheEarliestDateAndWithoutAYearOnlyWhenThereAreAny()
      throws InterruptedException {
    RunReport report =
        new RunReport(
            null,
            null,
            LocalDate.of(2027, 3, 13),
            null,
            List.of(
                new TargetReport(
                    "company-a",
                    List.of(
                        new AccountReport(
                            "DE17…0001",
                            0,
                            0,
                            0,
                            0,
                            0,
                            0,
                            null,
                            new StatementReport(5, 2, 0, 0, 0, 2, 1, null)),
                        new AccountReport(
                            "DE87…0002",
                            0,
                            0,
                            0,
                            0,
                            0,
                            0,
                            null,
                            new StatementReport(1, 1, 0, 0, 0, 0, 0, null))),
                    null)),
            List.of(),
            List.of());

    String lastRun = healthAfter(report).getDetails().get("lastRun").toString();

    assertThat(lastRun)
        .contains(
            "statements={found=5, delivered=2, existing=0, skipped=0, failed=0,"
                + " beforeEarliestDate=2, withoutYear=1, error=null}",
            "statements={found=1, delivered=1, existing=0, skipped=0, failed=0, error=null}");
  }

  @Test
  void showsAPendingBackfillUntilARunFromItSucceeds() throws InterruptedException {
    LocalDate backfill = LocalDate.of(2026, 1, 1);

    assertThat(healthAfter(null, backfill).getDetails())
        .containsEntry("backfillFrom", "2026-01-01");
    assertThat(healthAfter(run("Hibiscus Server answered HTTP 500"), backfill).getDetails())
        .containsEntry("backfillFrom", "2026-01-01");
    assertThat(healthAfter(run(null), backfill).getDetails()).doesNotContainKey("backfillFrom");
    assertThat(healthAfter(run(null)).getDetails()).doesNotContainKey("backfillFrom");
  }

  @Test
  void showsPerTargetInWhichModeStatementsGo() throws InterruptedException {
    AccountReport account =
        new AccountReport(
            "DE17…0001", 0, 0, 0, 0, 0, 0, null, new StatementReport(1, 1, 0, 0, 0, null));
    RunReport report =
        new RunReport(
            null,
            null,
            LocalDate.of(2026, 11, 13),
            null,
            List.of(
                new TargetReport("company-a", List.of(account), null, "attachment"),
                new TargetReport("company-b", List.of(account), null, "document")),
            List.of(),
            List.of());

    Health health = healthAfter(report);

    assertThat(health.getDetails().get("lastRun").toString())
        .contains(
            "name=company-a, successful=true, error=null, statementMode=attachment",
            "name=company-b, successful=true, error=null, statementMode=document");
  }

  @Test
  void showsWhatATargetDoesNotStoreOfTheStructuredBankDataWithoutMakingItDown()
      throws InterruptedException {
    AccountReport account = new AccountReport("DE17…0001", 1, 1, 0, 0, 0, 0, null);
    String note = "structured bank data is not stored there: it has no Bankbote app";
    RunReport report =
        new RunReport(
            null,
            null,
            LocalDate.of(2026, 11, 13),
            null,
            List.of(
                new TargetReport("company-a", List.of(account), null),
                new TargetReport("company-b", List.of(account), null, null, note)),
            List.of(),
            List.of());

    Health health = healthAfter(report);

    assertThat(health.getStatus()).isEqualTo(Status.UP);
    assertThat(health.getDetails().get("lastRun").toString())
        .contains("name=company-b, successful=true, error=null, note=" + note)
        .containsOnlyOnce("note=");
  }

  @Test
  void showsEverySourceAndAnAccountWithoutIbanByItsMaskedAccountNumber()
      throws InterruptedException {
    RunReport report =
        new RunReport(
            null,
            null,
            LocalDate.of(2026, 11, 13),
            "wallet: cannot be reached",
            List.of(
                new SourceReport("hibiscus", 3, null),
                new SourceReport("wallet", 0, "cannot be reached")),
            List.of(
                new TargetReport(
                    "company-a",
                    List.of(
                        new AccountReport("DE17…0001", 1, 1, 0, 0, 0, 0, null),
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
                            null)),
                    null)),
            List.of(
                new UnmappedAccount("DE06…0005", AccountKey.Kind.IBAN, "hibiscus", "5", 2),
                new UnmappedAccount(
                    "WALLET:AB…MN:USD", AccountKey.Kind.ACCOUNT_NUMBER, "wallet", "m2", 0)),
            null);

    Health health = healthAfter(report);

    assertThat(health.getStatus()).isEqualTo(Status.DOWN);
    @SuppressWarnings("unchecked")
    Map<String, Object> run = (Map<String, Object>) health.getDetails().get("lastRun");
    assertThat(run.get("sourceError")).isEqualTo("wallet: cannot be reached");
    assertThat(run.get("sources").toString())
        .isEqualTo(
            "[{name=hibiscus, accounts=3, successful=true, error=null},"
                + " {name=wallet, accounts=0, successful=false, error=cannot be reached}]");
    String text = run.toString();
    assertThat(text)
        .contains("{iban=DE17…0001, found=1")
        .contains("{account=WALLET:AB…MN:EUR, found=0")
        .contains("{iban=DE06…0005, source=hibiscus, sourceId=5, found=2}")
        .contains("{account=WALLET:AB…MN:USD, source=wallet, sourceId=m2, found=0}");
  }

  @Test
  void showsWhatASourceSaysAboutAnAccountAndItsNotes() throws InterruptedException {
    RunReport report =
        new RunReport(
            null,
            null,
            LocalDate.of(2026, 11, 13),
            null,
            List.of(
                new SourceReport("wallet", 1, null, List.of("read 3 of 3 pieces of the range"))),
            List.of(
                new TargetReport(
                    "company-b",
                    List.of(
                        new AccountReport(
                            "WALLET:AB…MN:EUR",
                            AccountKey.Kind.ACCOUNT_NUMBER,
                            3,
                            1,
                            1,
                            1,
                            0,
                            0,
                            null,
                            null,
                            new SourceDetails(2, 3, 4, 5, 1, SourceDetails.Balance.DIFFERS, true))),
                    null)),
            List.of(),
            null);

    Health health = healthAfter(report);

    assertThat(health.getStatus()).isEqualTo(Status.DOWN);
    assertThat(health.getDetails().get("lastRun").toString())
        .contains(
            "{name=wallet, accounts=1, successful=true, error=null, notes=[read 3 of 3 pieces of"
                + " the range]}")
        .contains(
            "withBankId=0, error=null, denied=2, holds=3, releases=4, unresolvedReleases=5,"
                + " outsideWindow=1, balance=differs}");
  }

  @Test
  void anAccountShowsHowManyTransactionsWereBookedBeforeTheEarliestDateOnlyWhenThereAreSome()
      throws InterruptedException {
    AccountReport some =
        new AccountReport("DE17…0001", AccountKey.Kind.IBAN, 3, 1, 0, 0, 0, 0, null, null, null, 2);
    AccountReport none = new AccountReport("DE87…0002", 1, 1, 0, 0, 0, 0, null);
    RunReport report =
        new RunReport(
            null,
            null,
            LocalDate.of(2026, 11, 13),
            null,
            List.of(new TargetReport("company-a", List.of(some, none), null)),
            List.of());

    String lastRun = healthAfter(report).getDetails().get("lastRun").toString();

    assertThat(lastRun)
        .contains(
            "iban=DE17…0001, found=3, delivered=1, existing=0, pending=0, failed=0,"
                + " withBankId=0, beforeEarliestDate=2, error=null")
        .contains(
            "iban=DE87…0002, found=1, delivered=1, existing=0, pending=0, failed=0,"
                + " withBankId=0, error=null");
  }
}
