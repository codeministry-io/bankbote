package com.encircle360.oss.bankbote.delivery;

import static org.assertj.core.api.Assertions.assertThat;

import com.encircle360.oss.bankbote.account.AccountKey;
import com.encircle360.oss.bankbote.account.AccountNumber;
import com.encircle360.oss.bankbote.erpnext.ErpNextClient;
import com.encircle360.oss.bankbote.secret.Secret;
import com.encircle360.oss.bankbote.source.SourceDetails;
import com.encircle360.oss.bankbote.source.SourceDetails.Balance;
import com.encircle360.oss.bankbote.source.SourceEntries;
import com.encircle360.oss.bankbote.testing.FakeErpNext;
import com.encircle360.oss.bankbote.testing.FakeSource;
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
 * What a source reports beyond transactions: per account the records it does not hand over and the
 * check of its balance, per source notes on its reading.
 */
@ExtendWith(OutputCaptureExtension.class)
class SourceDetailsTest {

  static final String W1 = "WALLET:ABCDEFGHJKLMN:EUR";
  static final LocalDate FROM = LocalDate.of(2026, 11, 13);
  private static final Clock CLOCK =
      Clock.fixed(Instant.parse("2026-11-27T09:00:00Z"), ZoneId.of("Europe/Berlin"));

  @TempDir Path dir;
  private final FakeSource wallet =
      new FakeSource()
          .accountWithNumber("m1", W1, "EUR")
          .identified("m1", "21", "2026-11-21", "-119.00", "7XY12345AB678901C", "m");

  private RunReport run(FakeErpNext erp) throws Exception {
    ErpNextClient client =
        new ErpNextClient(
            "b",
            erp.server().uri(),
            Secret.fromFile(Files.writeString(dir.resolve("key"), "key-b")),
            Secret.fromFile(Files.writeString(dir.resolve("secret"), "secret-b")),
            TlsContexts.system(),
            Duration.ofSeconds(5),
            Duration.ofSeconds(5));
    return new Delivery(
            List.of(new Delivery.Source("wallet", wallet)),
            List.of(new Route(AccountNumber.parse(W1), "b")),
            List.of(client),
            CLOCK)
        .run(FROM);
  }

  @Test
  void anAccountCarriesWhatItsSourceSaysAboutIt() throws Exception {
    SourceDetails details = new SourceDetails(2, 1, Balance.MATCHES, true);
    wallet.details("m1", details).notes("read 2 of 2 pieces of the range");
    try (FakeErpNext erp = new FakeErpNext("key-b", "secret-b").bankAccountNo("W - B", W1, true)) {
      RunReport report = run(erp);

      AccountReport account = report.targets().getFirst().accounts().getFirst();
      assertThat(account.details()).isEqualTo(details);
      assertThat(account.delivered()).isEqualTo(1);
      assertThat(report.successful()).isTrue();
      assertThat(report.sources())
          .containsExactly(
              new SourceReport("wallet", 1, null, List.of("read 2 of 2 pieces of the range")));
    }
  }

  @Test
  void aBalanceThatDiffersFailsTheRunWhenEnforcedButNeverKeepsABackfillOwed() throws Exception {
    wallet.details("m1", new SourceDetails(0, 0, Balance.DIFFERS, true));
    try (FakeErpNext erp = new FakeErpNext("key-b", "secret-b").bankAccountNo("W - B", W1, true)) {
      RunReport report = run(erp);

      assertThat(erp.transactions()).hasSize(1);
      assertThat(report.successful()).isFalse();
      assertThat(report.transactionsSuccessful()).isTrue();
    }
  }

  @Test
  void aBalanceThatDiffersOnlyForTheReportLeavesTheRunSuccessful() throws Exception {
    wallet.details("m1", new SourceDetails(0, 0, Balance.DIFFERS, false));
    try (FakeErpNext erp = new FakeErpNext("key-b", "secret-b").bankAccountNo("W - B", W1, true)) {
      assertThat(run(erp).successful()).isTrue();
    }
  }

  @Test
  void detailsAreOptionalAndNamedForReports() {
    assertThat(new SourceEntries(List.of(), List.of()).details()).isNull();
    assertThat(Balance.MATCHES.value()).isEqualTo("matches");
    assertThat(Balance.DIFFERS.value()).isEqualTo("differs");
    assertThat(Balance.NOT_CHECKED.value()).isEqualTo("not checked");
    assertThat(new SourceDetails(0, 0, Balance.DIFFERS, true).failsTheRun()).isTrue();
    assertThat(new SourceDetails(0, 0, Balance.DIFFERS, false).failsTheRun()).isFalse();
    assertThat(new SourceDetails(0, 0, Balance.MATCHES, true).failsTheRun()).isFalse();
    assertThat(new SourceDetails(0, 0, Balance.MATCHES, true))
        .isEqualTo(new SourceDetails(0, 0, 0, 0, 0, Balance.MATCHES, true));
    assertThat(new SourceDetails(1, 2, 3, 4, 5, Balance.MATCHES, true))
        .extracting(
            SourceDetails::denied,
            SourceDetails::holds,
            SourceDetails::releases,
            SourceDetails::unresolvedReleases,
            SourceDetails::outsideWindow)
        .containsExactly(1, 2, 3, 4, 5);
    assertThat(new SourceReport("hibiscus", 1, null).notes()).isEmpty();
    assertThat(new AccountReport("DE17…0001", 1, 1, 0, 0, 0, 0, null).details()).isNull();
  }

  @Test
  void logAndHealthShowTheDetailsAndNotes(CapturedOutput output) {
    AccountReport account =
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
            new SourceDetails(2, 3, 4, 5, 1, Balance.NOT_CHECKED, true));
    RunReport report =
        new RunReport(
            null,
            null,
            FROM,
            null,
            List.of(
                new SourceReport(
                    "wallet",
                    1,
                    null,
                    List.of(
                        "read 3 of 3 pieces of the range",
                        "the range was cut to three years and begins 2023-11-28"))),
            List.of(new TargetReport("b", List.of(account), null)),
            List.of(),
            null);

    RunReportLog.log(report);

    assertThat(output.getAll())
        .contains(
            "source wallet: 1 account(s); read 3 of 3 pieces of the range; the range was cut to"
                + " three years and begins 2023-11-28")
        .contains(
            "target b account WALLET:AB…MN:EUR: found 3, delivered 1, existing 1, pending 1,"
                + " failed 0, with bank id 0; denied 2, holds 3, releases 4, unresolved releases 5,"
                + " outside window 1, balance not checked");
  }
}
