package com.encircle360.oss.bankbote.delivery;

import static org.assertj.core.api.Assertions.assertThat;

import com.encircle360.oss.bankbote.account.AccountKey;
import com.encircle360.oss.bankbote.account.AccountNumber;
import com.encircle360.oss.bankbote.account.Iban;
import com.encircle360.oss.bankbote.erpnext.ErpNextClient;
import com.encircle360.oss.bankbote.secret.Secret;
import com.encircle360.oss.bankbote.source.SourceDetails;
import com.encircle360.oss.bankbote.source.SourceDetails.Balance;
import com.encircle360.oss.bankbote.source.TransactionSource;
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
 * The earliest date of a delivery: no transaction booked before it reaches ERPNext, from whatever
 * source and whatever the run asks for; it is only counted.
 */
@ExtendWith(OutputCaptureExtension.class)
class EarliestDateTest {

  static final String W1 = "WALLET:ABCDEFGHJKLMN:EUR";
  static final String A1 = "DE17123456780000000001";
  static final LocalDate FROM = LocalDate.of(2026, 11, 13);
  private static final Clock CLOCK =
      Clock.fixed(Instant.parse("2026-11-27T09:00:00Z"), ZoneId.of("Europe/Berlin"));

  @TempDir Path dir;
  private final FakeSource wallet =
      new FakeSource()
          .accountWithNumber("m1", W1, "EUR")
          .identified("m1", "19", "2026-11-19", "-5.00", "5XY12345AB678901C", "m")
          .identified("m1", "20", "2026-11-20", "-7.00", "6XY12345AB678901C", "m")
          .identified("m1", "21", "2026-11-21", "-119.00", "7XY12345AB678901C", "m")
          .identified("m1", "22", "2026-11-22", "12.00", "8XY12345AB678901C", "m")
          .pending("m1", "23");

  private RunReport run(FakeErpNext erp, LocalDate earliestDate) throws Exception {
    return run(erp, earliestDate, wallet, AccountNumber.parse(W1));
  }

  private RunReport run(
      FakeErpNext erp, LocalDate earliestDate, TransactionSource source, AccountKey key)
      throws Exception {
    ErpNextClient client =
        new ErpNextClient(
            "b",
            erp.server().uri(),
            Secret.fromFile(Files.writeString(dir.resolve("key"), "key-b")),
            Secret.fromFile(Files.writeString(dir.resolve("secret"), "secret-b")),
            TlsContexts.system(),
            Duration.ofSeconds(5),
            Duration.ofSeconds(5));
    RunReport report =
        new Delivery(
                List.of(new Delivery.Source("wallet", source)),
                List.of(new Route(key, "b")),
                List.of(client),
                CLOCK,
                null,
                earliestDate)
            .run(FROM);
    RunReportLog.log(report);
    return report;
  }

  private static AccountReport account(RunReport report) {
    return report.targets().getFirst().accounts().getFirst();
  }

  private static FakeErpNext erp() {
    return new FakeErpNext("key-b", "secret-b").bankAccountNo("W - B", W1, true);
  }

  @Test
  void aTransactionBookedBeforeTheEarliestDateIsNeverDeliveredAndOnlyCounted(CapturedOutput output)
      throws Exception {
    try (FakeErpNext erp = erp()) {
      RunReport report = run(erp, LocalDate.of(2026, 11, 21));

      assertThat(erp.transactions())
          .extracting(doc -> doc.get("date").asString())
          .containsExactlyInAnyOrder("2026-11-21", "2026-11-22");
      assertThat(account(report))
          .extracting(
              AccountReport::found,
              AccountReport::delivered,
              AccountReport::existing,
              AccountReport::pending,
              AccountReport::failed,
              AccountReport::beforeEarliestDate,
              AccountReport::error)
          .containsExactly(5, 2, 0, 1, 0, 2, null);
      assertThat(report.successful()).isTrue();
      assertThat(output.getAll())
          .contains(
              "found 5, delivered 2, existing 0, pending 1, failed 0, with bank id 0, before"
                  + " earliest date 2")
          .doesNotContain("2026-11-19", "2026-11-20");

      RunReport second = run(erp, LocalDate.of(2026, 11, 21));

      assertThat(erp.transactions()).hasSize(2);
      assertThat(account(second).existing()).isEqualTo(2);
      assertThat(account(second).beforeEarliestDate()).isEqualTo(2);
    }
  }

  @Test
  void withoutAnEarliestDateEverythingOfTheWindowIsDeliveredAndTheReportSaysNothingOfIt(
      CapturedOutput output) throws Exception {
    try (FakeErpNext erp = erp()) {
      RunReport report = run(erp, null);

      assertThat(erp.transactions()).hasSize(4);
      assertThat(account(report).beforeEarliestDate()).isZero();
      assertThat(output.getAll())
          .contains("pending 1, failed 0, with bank id 0\n")
          .doesNotContain("before earliest date");
    }
  }

  @Test
  void anEarliestDateInTheFutureDeliversNothingAndLeavesTheRunSuccessful() throws Exception {
    try (FakeErpNext erp = erp()) {
      RunReport report = run(erp, LocalDate.of(2027, 1, 1));

      assertThat(erp.transactions()).isEmpty();
      assertThat(account(report).beforeEarliestDate()).isEqualTo(4);
      assertThat(account(report).pending()).isEqualTo(1);
      assertThat(report.successful()).isTrue();
    }
  }

  @Test
  void whatTheSourceSaysAboutTheAccountStaysAsItIs(CapturedOutput output) throws Exception {
    SourceDetails details = new SourceDetails(1, 0, Balance.MATCHES, true);
    wallet.details("m1", details);
    try (FakeErpNext erp = erp()) {
      RunReport report = run(erp, LocalDate.of(2026, 11, 22));

      assertThat(account(report).details()).isEqualTo(details);
      assertThat(account(report).beforeEarliestDate()).isEqualTo(3);
      assertThat(report.successful()).isTrue();
      assertThat(output.getAll())
          .contains("with bank id 0, before earliest date 3; denied 1,")
          .contains("balance matches");
    }
  }

  @Test
  void theRunningNumbersOfAnAccountWithIbanStayTheSameWhenTheEarliestDateIsRemovedLater()
      throws Exception {
    FakeSource bank = new FakeSource().account("1", A1);
    for (String date : List.of("2026-11-20", "2026-11-21")) {
      String day = date.substring(8);
      bank.booked("1", FakeSource.transaction(day + "1", date, "-4.50", "Card", ""))
          .booked("1", FakeSource.transaction(day + "2", date, "-4.50", "Card", ""))
          .bookedWithBankId("1", day + "3", date, "12.00", "BANK-TX-" + day);
    }
    Iban iban = Iban.parse(A1);
    String before =
        TransactionIds.key(iban, FakeSource.transaction("1", "2026-11-20", "-4.50", "Card", ""));
    String on =
        TransactionIds.key(iban, FakeSource.transaction("1", "2026-11-21", "-4.50", "Card", ""));
    try (FakeErpNext erp = new FakeErpNext("key-b", "secret-b").bankAccount("Main - B", A1, true)) {
      RunReport bounded = run(erp, LocalDate.of(2026, 11, 21), bank, iban);
      List<String> deliveredFirst = ids(erp);

      assertThat(erp.transactions())
          .extracting(doc -> doc.get("date").asString())
          .containsOnly("2026-11-21")
          .hasSize(3);
      assertThat(deliveredFirst).contains(on + "-1", on + "-2");
      assertThat(account(bounded).beforeEarliestDate()).isEqualTo(3);

      RunReport unbounded = run(erp, null, bank, iban);

      assertThat(account(unbounded))
          .extracting(
              AccountReport::found,
              AccountReport::delivered,
              AccountReport::existing,
              AccountReport::failed,
              AccountReport::beforeEarliestDate)
          .containsExactly(6, 3, 3, 0, 0);
      assertThat(ids(erp)).hasSize(6).doesNotHaveDuplicates().containsAll(deliveredFirst);
      assertThat(ids(erp)).contains(before + "-1", before + "-2");
      assertThat(ids(erp).stream().filter(id -> id.startsWith("b1-r-"))).hasSize(2);
      assertThat(erp.transactions())
          .extracting(doc -> doc.get("date").asString())
          .containsExactlyInAnyOrder(
              "2026-11-20", "2026-11-20", "2026-11-20", "2026-11-21", "2026-11-21", "2026-11-21");
    }
  }

  @Test
  void theEarliestDateHoldsForAnAccountKnownByItsNumberAndKeepsItsRunningNumbers()
      throws Exception {
    String number = "9999123456780001";
    AccountNumber card = AccountNumber.parse(number);
    FakeSource bank = new FakeSource().accountWithNumber("5", number, "EUR");
    for (String date : List.of("2026-11-20", "2026-11-21")) {
      String day = date.substring(8);
      bank.booked("5", FakeSource.transaction(day + "1", date, "-4.50", "Card", ""))
          .booked("5", FakeSource.transaction(day + "2", date, "-4.50", "Card", ""));
    }
    String before =
        TransactionIds.key(card, FakeSource.transaction("1", "2026-11-20", "-4.50", "Card", ""));
    String on =
        TransactionIds.key(card, FakeSource.transaction("1", "2026-11-21", "-4.50", "Card", ""));
    try (FakeErpNext erp =
        new FakeErpNext("key-b", "secret-b").bankAccountNo("Card - B", number, true)) {
      RunReport bounded = run(erp, LocalDate.of(2026, 11, 21), bank, card);

      assertThat(ids(erp)).containsExactlyInAnyOrder(on + "-1", on + "-2");
      assertThat(account(bounded).account()).isEqualTo("99…01");
      assertThat(account(bounded).beforeEarliestDate()).isEqualTo(2);
      assertThat(bounded.successful()).isTrue();

      RunReport unbounded = run(erp, null, bank, card);

      assertThat(account(unbounded).delivered()).isEqualTo(2);
      assertThat(account(unbounded).existing()).isEqualTo(2);
      assertThat(ids(erp))
          .containsExactlyInAnyOrder(before + "-1", before + "-2", on + "-1", on + "-2");
    }
  }

  @Test
  void aTransactionTheSourceCannotReadCountsAsFailedWhateverItsBookingDate() throws Exception {
    wallet.unreadable("m1", "24");
    try (FakeErpNext erp = erp()) {
      RunReport report = run(erp, LocalDate.of(2027, 1, 1));

      assertThat(erp.transactions()).isEmpty();
      assertThat(account(report))
          .extracting(
              AccountReport::found,
              AccountReport::failed,
              AccountReport::beforeEarliestDate,
              AccountReport::error)
          .containsExactly(6, 1, 4, "1 transaction(s) cannot be read at the source");
      assertThat(report.successful()).isFalse();
      assertThat(report.transactionsSuccessful()).isFalse();
    }
  }

  private static List<String> ids(FakeErpNext erp) {
    return erp.transactions().stream().map(doc -> doc.get("transaction_id").asString()).toList();
  }

  @Test
  void theReportKeepsTheCountWhenStatementsAreAddedAndIsZeroInTheShorterForms() {
    AccountReport report =
        new AccountReport("DE17…0001", AccountKey.Kind.IBAN, 3, 1, 0, 0, 0, 0, null, null, null, 2);

    assertThat(report.withStatements(new StatementReport(0, 0, 0, 0, 0, null)).beforeEarliestDate())
        .isEqualTo(2);
    assertThat(new AccountReport("DE17…0001", 1, 1, 0, 0, 0, 0, null).beforeEarliestDate())
        .isZero();
  }
}
