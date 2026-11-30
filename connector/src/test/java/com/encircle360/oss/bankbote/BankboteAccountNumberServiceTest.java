package com.encircle360.oss.bankbote;

import static org.assertj.core.api.Assertions.assertThat;

import com.encircle360.oss.bankbote.account.AccountKey;
import com.encircle360.oss.bankbote.account.AccountNumber;
import com.encircle360.oss.bankbote.delivery.AccountReport;
import com.encircle360.oss.bankbote.delivery.RunCoordinator;
import com.encircle360.oss.bankbote.delivery.RunReport;
import com.encircle360.oss.bankbote.delivery.TransactionIds;
import com.encircle360.oss.bankbote.delivery.UnmappedAccount;
import com.encircle360.oss.bankbote.source.SourceTransaction;
import com.encircle360.oss.bankbote.testing.FakeErpNext;
import com.encircle360.oss.bankbote.testing.FakeHibiscus;
import java.io.IOException;
import java.io.UncheckedIOException;
import java.math.BigDecimal;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Duration;
import java.time.LocalDate;
import java.time.ZoneId;
import java.util.List;
import java.util.Optional;
import org.junit.jupiter.api.AfterAll;
import org.junit.jupiter.api.MethodOrderer;
import org.junit.jupiter.api.Order;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.TestMethodOrder;
import org.junit.jupiter.api.extension.ExtendWith;
import org.junit.jupiter.api.io.TempDir;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.context.SpringBootTest.WebEnvironment;
import org.springframework.boot.test.system.CapturedOutput;
import org.springframework.boot.test.system.OutputCaptureExtension;
import org.springframework.boot.test.web.server.LocalServerPort;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

/**
 * The whole service against a fake Hibiscus Server that holds, beside an account with IBAN, card
 * accounts without one, known by their account number, and a fake ERPNext that holds the number in
 * {@code bank_account_no}.
 */
@SpringBootTest(webEnvironment = WebEnvironment.RANDOM_PORT)
@ExtendWith(OutputCaptureExtension.class)
@TestMethodOrder(MethodOrderer.OrderAnnotation.class)
class BankboteAccountNumberServiceTest {

  static final String A1 = "DE17123456780000000001";
  static final String CARD = "9999123456780001";
  static final String TWICE = "9999123456780002";
  static final String UNMAPPED = "9999123456780003";
  static final String MASTER_PASSWORD = "master-password-of-the-test";
  static final LocalDate TODAY = LocalDate.now(ZoneId.of("Europe/Berlin"));

  @TempDir static Path dir;
  static FakeHibiscus hibiscus;
  static FakeErpNext erp;

  @Autowired RunCoordinator coordinator;
  @LocalServerPort int port;

  @DynamicPropertySource
  static void properties(DynamicPropertyRegistry registry) {
    String today = TODAY.toString();
    String yesterday = TODAY.minusDays(1).toString();
    hibiscus =
        new FakeHibiscus(dir, MASTER_PASSWORD)
            .account("1", A1)
            .accountWithNumber("2", CARD)
            .accountWithNumber("3", TWICE)
            .accountWithNumber("4", TWICE)
            .accountWithNumber("5", UNMAPPED)
            .booked("1", "101", yesterday, "-1234.56")
            .cardPayment("2", "201", yesterday, today, "-42.9", "Beispielmarkt Musterstadt")
            .cardPayment("2", "202", yesterday, today, "-42.9", "Beispielmarkt Musterstadt")
            .cardPayment("2", "203", today, today, "-7.0", "Beispielcafe Musterstadt")
            .pending("2", "204", today, "-5.0")
            .cardPayment("3", "301", today, today, "-1.0", "Beispielkiosk")
            .cardPayment("5", "501", today, today, "-2.0", "Beispielkiosk");
    erp =
        new FakeErpNext("key-a", "secret-a")
            .bankAccount("Main - A", A1, true)
            .bankAccountNo("Card - A", "9999 1234 5678 0001", true)
            .bankAccountNo("Other card - A", TWICE, true);
    registry.add("bankbote.hibiscus.url", () -> hibiscus.server().uri().toString());
    registry.add("bankbote.hibiscus.certificate", () -> hibiscus.certificate().toString());
    registry.add(
        "bankbote.hibiscus.password-file", () -> write("master-password", MASTER_PASSWORD));
    registry.add("bankbote.lookback-days", () -> "14");
    registry.add("bankbote.schedule", () -> "-");
    registry.add("bankbote.notify-delay", () -> "100ms");
    registry.add("bankbote.targets[0].name", () -> "company-a");
    registry.add("bankbote.targets[0].url", () -> erp.server().uri().toString());
    registry.add("bankbote.targets[0].allow-plain-http", () -> "true");
    registry.add("bankbote.targets[0].api-key-file", () -> write("a.key", "key-a"));
    registry.add("bankbote.targets[0].api-secret-file", () -> write("a.secret", "secret-a"));
    registry.add("bankbote.accounts[0].iban", () -> A1);
    registry.add("bankbote.accounts[0].target", () -> "company-a");
    registry.add("bankbote.accounts[1].account-number", () -> "9999 1234 5678 0001");
    registry.add("bankbote.accounts[1].target", () -> "company-a");
    registry.add("bankbote.accounts[2].account-number", () -> TWICE);
    registry.add("bankbote.accounts[2].target", () -> "company-a");
  }

  private static String write(String name, String content) {
    try {
      return Files.writeString(dir.resolve(name), content + "\n").toString();
    } catch (IOException e) {
      throw new UncheckedIOException(e);
    }
  }

  @AfterAll
  static void stop() {
    hibiscus.close();
    erp.close();
  }

  private RunReport awaitRun(Optional<RunReport> before) throws InterruptedException {
    long deadline = System.nanoTime() + Duration.ofSeconds(20).toNanos();
    while (System.nanoTime() < deadline) {
      Optional<RunReport> report = coordinator.lastReport();
      if (report.isPresent() && !report.equals(before) && !coordinator.running()) {
        return report.get();
      }
      Thread.sleep(20);
    }
    throw new AssertionError("no run ended");
  }

  private static List<JsonNode> of(String bankAccount) {
    return erp.transactions().stream()
        .filter(doc -> doc.get("bank_account").asString().equals(bankAccount))
        .map(JsonNode.class::cast)
        .toList();
  }

  private static SourceTransaction market() {
    return new SourceTransaction(
        "201",
        TODAY.minusDays(1),
        TODAY,
        new BigDecimal("-42.90"),
        false,
        "Beispielmarkt Musterstadt",
        "",
        "",
        "Card payment",
        "",
        "");
  }

  private HttpResponse<String> call(String method, String path) throws Exception {
    try (HttpClient client = HttpClient.newHttpClient()) {
      return client.send(
          HttpRequest.newBuilder(URI.create("http://127.0.0.1:" + port + path))
              .method(method, HttpRequest.BodyPublishers.noBody())
              .build(),
          HttpResponse.BodyHandlers.ofString());
    }
  }

  @Test
  @Order(1)
  void theRunAtStartDeliversTheCardAccountToTheBankAccountThatHoldsItsNumber() throws Exception {
    RunReport report = awaitRun(Optional.empty());

    AccountNumber card = AccountNumber.parse(CARD);
    assertThat(of("Card - A"))
        .extracting(doc -> doc.get("transaction_id").asString())
        .containsExactlyInAnyOrder(
            TransactionIds.transactionId(card, market(), 1),
            TransactionIds.transactionId(card, market(), 2),
            cafeId())
        .allMatch(id -> id.startsWith("b1-c-"));
    assertThat(of("Card - A"))
        .allSatisfy(doc -> {
          assertThat(doc.get("docstatus").asInt()).isEqualTo(1);
          assertThat(doc.get("transaction_type").asString()).isEqualTo("Card payment");
          assertThat(doc.get("withdrawal").decimalValue()).isPositive();
        });
    assertThat(of("Main - A")).hasSize(1);
    assertThat(of("Other card - A")).isEmpty();
    List<AccountReport> accounts = report.targets().getFirst().accounts();
    assertThat(accounts)
        .extracting(AccountReport::account)
        .containsExactly("DE17…0001", "99…01", "99…02");
    assertThat(accounts.get(1).kind()).isEqualTo(AccountKey.Kind.ACCOUNT_NUMBER);
    assertThat(accounts.get(1).delivered()).isEqualTo(3);
    assertThat(accounts.get(1).pending()).isEqualTo(1);
    assertThat(accounts.get(1).error()).isNull();
    assertThat(accounts.get(2).error())
        .isEqualTo("the source has 2 accounts with this account number");
    assertThat(report.unmapped())
        .containsExactly(
            new UnmappedAccount("99…03", AccountKey.Kind.ACCOUNT_NUMBER, "hibiscus", "5", 1));
  }

  private static String cafeId() {
    return TransactionIds.transactionId(
        AccountNumber.parse(CARD),
        new SourceTransaction(
            "203",
            TODAY,
            TODAY,
            new BigDecimal("-7.00"),
            false,
            "Beispielcafe Musterstadt",
            "",
            "",
            "Card payment",
            "",
            ""),
        1);
  }

  @Test
  @Order(2)
  void aSecondRunDeliversNothingAndLogAndHealthShowTheCardNumberOnlyMasked(CapturedOutput output)
      throws Exception {
    Optional<RunReport> before = coordinator.lastReport();

    assertThat(call("POST", "/run").statusCode()).isEqualTo(202);
    RunReport report = awaitRun(before);

    assertThat(report.targets().getFirst().accounts().get(1).existing()).isEqualTo(3);
    assertThat(report.targets().getFirst().accounts().get(1).delivered()).isZero();
    assertThat(erp.transactions()).hasSize(4);
    HttpResponse<String> health = call("GET", "/actuator/health");
    JsonNode run =
        JsonMapper.builder()
            .build()
            .readTree(health.body())
            .at("/components/delivery/details/lastRun");
    assertThat(run.at("/targets/0/accounts/1/account").asString()).isEqualTo("99…01");
    assertThat(run.at("/targets/0/accounts/1/iban").isMissingNode()).isTrue();
    assertThat(output.getAll()).contains("99…01", "99…02", "99…03");
    for (String text : List.of(health.body(), output.getAll())) {
      assertThat(text)
          .doesNotContain(
              CARD,
              "9999 1234 5678 0001",
              TWICE,
              UNMAPPED,
              MASTER_PASSWORD,
              "secret-a",
              "Beispielmarkt",
              "Beispielcafe",
              "Example GmbH");
    }
  }
}
