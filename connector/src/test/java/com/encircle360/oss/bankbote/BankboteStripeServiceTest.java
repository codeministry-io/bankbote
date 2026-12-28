package com.encircle360.oss.bankbote;

import static org.assertj.core.api.Assertions.assertThat;

import com.encircle360.oss.bankbote.delivery.AccountReport;
import com.encircle360.oss.bankbote.delivery.RunCoordinator;
import com.encircle360.oss.bankbote.delivery.RunReport;
import com.encircle360.oss.bankbote.delivery.SourceReport;
import com.encircle360.oss.bankbote.testing.FakeErpNext;
import com.encircle360.oss.bankbote.testing.FakeHibiscus;
import com.encircle360.oss.bankbote.testing.FakeStripe;
import com.encircle360.oss.bankbote.testing.FakeStripe.Row;
import com.encircle360.oss.bankbote.testing.StripeFront;
import java.io.IOException;
import java.io.UncheckedIOException;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Clock;
import java.time.Duration;
import java.time.Instant;
import java.time.LocalDate;
import java.time.ZoneId;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.regex.Pattern;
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
import org.springframework.boot.test.context.TestConfiguration;
import org.springframework.boot.test.system.CapturedOutput;
import org.springframework.boot.test.system.OutputCaptureExtension;
import org.springframework.boot.test.web.server.LocalServerPort;
import org.springframework.context.annotation.Bean;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

/**
 * The whole service with a fake Hibiscus Server, two Stripe accounts of two companies behind one
 * fake Stripe address and two fake ERPNext: everything goes to its own company, a second run
 * delivers nothing, and log and health show nothing of Stripe but counts and masked keys.
 */
@SpringBootTest(webEnvironment = WebEnvironment.RANDOM_PORT)
@ExtendWith(OutputCaptureExtension.class)
@TestMethodOrder(MethodOrderer.OrderAnnotation.class)
class BankboteStripeServiceTest {

  static final String A1 = "DE17123456780000000001";
  static final String S1 = FakeStripe.ACCOUNT;
  static final String S2 = "acct_9Zy8Xw7Vu6Ts5Rq4";
  static final String MASTER_PASSWORD = "master-password-of-the-test";
  static final String KEY_A = "rk_example_key_of_company_a_Q7";
  static final String KEY_B = "rk_example_key_of_company_b_R8";
  static final ZoneId BERLIN = ZoneId.of("Europe/Berlin");
  static final Instant START = Instant.parse("2026-12-15T11:00:00Z");

  /** Runs on from {@link #START}, since runs tell each other apart by their times. */
  static final Clock CLOCK =
      Clock.offset(Clock.system(BERLIN), Duration.between(Instant.now(), START));

  static final LocalDate TODAY = LocalDate.ofInstant(START, BERLIN);

  /** Every Stripe value of the test that must never reach a log or the health output. */
  static final List<String> STRIPE_VALUES =
      List.of(
          "txn_1ExampleCharge",
          "txn_2ExampleUsd",
          "txn_3ExamplePending",
          "txn_4ExampleRefund",
          "txn_5ExamplePayout",
          "txn_6ExampleOther",
          "txn_7ExampleLater",
          "txn_8ExampleWrong",
          "txn_9ExampleTestMode",
          "ch_3ExampleCharge",
          "po_1ExamplePayout",
          "cus_Example0000001",
          "pi_3ExampleIntent",
          "Erika",
          "@example.com",
          "Example subscription",
          "EXAMPLE PAYOUT",
          "TRACE0001",
          "4242.42",
          "63.79",
          Long.toString(FakeStripe.BALANCE),
          "55512.37",
          KEY_A,
          KEY_B,
          S1,
          S2,
          "1AB2CD3EF4GH5JK6",
          "9ZY8XW7VU6TS5RQ4");

  @TempDir static Path dir;
  static FakeHibiscus hibiscus;
  static FakeStripe stripeA;
  static FakeStripe stripeB;
  static StripeFront front;
  static FakeErpNext erpA;
  static FakeErpNext erpB;
  static Row pendingRow;

  @Autowired RunCoordinator coordinator;
  @LocalServerPort int port;

  @TestConfiguration
  static class StartedClock {
    @Bean
    Clock clock() {
      return CLOCK;
    }
  }

  static Instant at(long days) {
    return START.minus(Duration.ofDays(days));
  }

  @DynamicPropertySource
  static void properties(DynamicPropertyRegistry registry) throws IOException {
    hibiscus =
        new FakeHibiscus(dir, MASTER_PASSWORD)
            .account("1", A1)
            .booked("1", "101", TODAY.minusDays(1).toString(), "10.0");
    stripeA = new FakeStripe(Files.createDirectory(dir.resolve("a")), KEY_A);
    stripeA
        .transaction("txn_1ExampleCharge", at(45), 424242, 6379, "eur")
        .set("description", "Example subscription")
        .feeDetail(6379, "stripe_fee", "Stripe processing fees")
        .source(
            "ch_3ExampleCharge",
            Map.of(
                "object", "charge",
                "billing_details", Map.of("name", "Erika Example", "email", "erika@example.com"),
                "customer", "cus_Example0000001",
                "payment_intent", "pi_3ExampleIntent"));
    stripeA.transaction("txn_2ExampleUsd", at(2), 2000, 100, "usd");
    pendingRow =
        stripeA
            .transaction("txn_3ExamplePending", at(1), 3000, 117, "eur")
            .set("status", "pending");
    stripeA.transaction("txn_4ExampleRefund", at(3), -5000, 0, "eur").type("refund", "refund");
    stripeA
        .transaction("txn_5ExamplePayout", at(4), -412863, 0, "eur")
        .type("payout", "payout")
        .set("description", "STRIPE PAYOUT")
        .source(
            "po_1ExamplePayout",
            Map.of(
                "object", "payout",
                "statement_descriptor", "EXAMPLE PAYOUT",
                "trace_id", Map.of("status", "supported", "value", "TRACE0001")));
    stripeA.transaction("txn_6ExampleOther", at(5), 500, 0, "gbp");
    stripeB = new FakeStripe(Files.createDirectory(dir.resolve("b")), KEY_B).accountId(S2);
    stripeB.transaction("txn_7ExampleLater", at(5), 7700, 0, "eur");
    front = new StripeFront(dir).account(stripeA).account(stripeB);
    erpA =
        new FakeErpNext("key-a", "secret-a")
            .bankAccount("Main - A", A1, true)
            .bankAccountNo("Stripe EUR - A", "STRIPE:1AB2CD3EF4GH5JK6:EUR", true)
            .bankAccountNo("Stripe USD - A", "stripe:1ab2cd3ef4gh5jk6:usd", true);
    erpB =
        new FakeErpNext("key-b", "secret-b")
            .bankAccountNo("Stripe EUR - B", "STRIPE:9ZY8XW7VU6TS5RQ4:EUR", true);
    registry.add("bankbote.hibiscus.url", () -> hibiscus.server().uri().toString());
    registry.add("bankbote.hibiscus.certificate", () -> hibiscus.certificate().toString());
    registry.add(
        "bankbote.hibiscus.password-file", () -> write("master-password", MASTER_PASSWORD));
    registry.add("bankbote.schedule", () -> "-");
    registry.add("bankbote.notify-delay", () -> "100ms");
    registry.add("bankbote.backfill-from", () -> TODAY.minusDays(60).toString());
    registry.add("bankbote.stripe.url", () -> front.uri().toString());
    registry.add("bankbote.stripe.certificate-authorities", () -> front.certificate().toString());
    registry.add("bankbote.stripe.rate-limit-wait", () -> "0s");
    registry.add("bankbote.stripe.source-details", () -> "true");
    registry.add("bankbote.stripe.accounts[0].account-id", () -> S1);
    registry.add("bankbote.stripe.accounts[0].api-key-file", () -> write("a-key", KEY_A));
    registry.add("bankbote.stripe.accounts[1].account-id", () -> S2);
    registry.add("bankbote.stripe.accounts[1].api-key-file", () -> write("b-key", KEY_B));
    List<FakeErpNext> erps = List.of(erpA, erpB);
    List<String> names = List.of("a", "b");
    for (int i = 0; i < 2; i++) {
      String name = names.get(i);
      FakeErpNext erp = erps.get(i);
      registry.add("bankbote.targets[" + i + "].name", () -> "company-" + name);
      registry.add("bankbote.targets[" + i + "].url", () -> erp.server().uri().toString());
      registry.add("bankbote.targets[" + i + "].allow-plain-http", () -> "true");
      registry.add(
          "bankbote.targets[" + i + "].api-key-file", () -> write(name + ".key", "key-" + name));
      registry.add(
          "bankbote.targets[" + i + "].api-secret-file",
          () -> write(name + ".secret", "secret-" + name));
    }
    registry.add("bankbote.accounts[0].iban", () -> A1);
    registry.add("bankbote.accounts[0].target", () -> "company-a");
    registry.add("bankbote.accounts[1].stripe", () -> S1);
    registry.add("bankbote.accounts[1].currency", () -> "EUR");
    registry.add("bankbote.accounts[1].target", () -> "company-a");
    registry.add("bankbote.accounts[2].stripe", () -> S1);
    registry.add("bankbote.accounts[2].currency", () -> "USD");
    registry.add("bankbote.accounts[2].target", () -> "company-a");
    registry.add("bankbote.accounts[3].stripe", () -> S2);
    registry.add("bankbote.accounts[3].currency", () -> "EUR");
    registry.add("bankbote.accounts[3].target", () -> "company-b");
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
    stripeA.close();
    stripeB.close();
    front.close();
    erpA.close();
    erpB.close();
  }

  private RunReport awaitRun(Optional<RunReport> before) throws InterruptedException {
    long deadline = System.nanoTime() + Duration.ofSeconds(30).toNanos();
    while (System.nanoTime() < deadline) {
      Optional<RunReport> report = coordinator.lastReport();
      if (report.isPresent() && !report.equals(before) && !coordinator.running()) {
        return report.get();
      }
      Thread.sleep(20);
    }
    throw new AssertionError("no run ended");
  }

  private RunReport run() throws Exception {
    Optional<RunReport> before = coordinator.lastReport();
    assertThat(call("POST", "/run").statusCode()).isEqualTo(202);
    return awaitRun(before);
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

  private static List<JsonNode> rows(FakeErpNext erp, String bankAccount) {
    return erp.transactions().stream()
        .filter(doc -> doc.get("bank_account").asString().equals(bankAccount))
        .map(JsonNode.class::cast)
        .toList();
  }

  private static JsonNode row(FakeErpNext erp, String bankAccount, String type) {
    return rows(erp, bankAccount).stream()
        .filter(doc -> doc.get("transaction_type").asString().equals(type))
        .findFirst()
        .orElseThrow();
  }

  private static AccountReport account(RunReport report, String masked) {
    return report.targets().stream()
        .flatMap(target -> target.accounts().stream())
        .filter(account -> account.account().equals(masked))
        .findFirst()
        .orElseThrow();
  }

  /** The time stamp at the start of a line of the log, which could read like an amount. */
  private static final Pattern LOG_TIME =
      Pattern.compile("(?m)^\\d{4}-\\d{2}-\\d{2}T\\d{2}:\\d{2}:\\d{2}\\.\\d+(Z|[+-]\\d{2}:\\d{2})");

  private static void assertNothingOfStripe(String text) {
    assertThat(LOG_TIME.matcher(text).replaceAll(""))
        .doesNotContain(STRIPE_VALUES)
        .doesNotContain(MASTER_PASSWORD, A1);
  }

  @Test
  @Order(1)
  void theBackfillAtStartDeliversBothSourcesEachToItsOwnCompany() throws Exception {
    RunReport report = awaitRun(Optional.empty());

    assertThat(report.from()).isEqualTo(TODAY.minusDays(60));
    assertThat(report.sources())
        .extracting(SourceReport::name, SourceReport::accounts, SourceReport::error)
        .containsExactly(
            org.assertj.core.groups.Tuple.tuple("hibiscus", 1, null),
            org.assertj.core.groups.Tuple.tuple("stripe-1A…k6", 2, null),
            org.assertj.core.groups.Tuple.tuple("stripe-9Z…q4", 1, null));
    assertThat(report.sources().get(1).notes())
        .containsExactly(
            "records in GBP have no account in bankbote.accounts and are not delivered");
    assertThat(rows(erpA, "Main - A")).hasSize(1);
    assertThat(rows(erpA, "Stripe EUR - A")).hasSize(6);
    assertThat(rows(erpA, "Stripe USD - A")).hasSize(2);
    assertThat(rows(erpB, "Stripe EUR - B")).hasSize(1);
    assertThat(erpA.transactions()).hasSize(9);
    assertThat(erpB.transactions()).hasSize(1);
    assertThat(account(report, "STRIPE:1A…K6:EUR").pending()).isZero();
    assertThat(account(report, "STRIPE:1A…K6:EUR").details().balance().value())
        .isEqualTo("not checked");
    assertThat(report.unmapped()).isEmpty();
    assertThat(report.successful()).isTrue();
  }

  @Test
  @Order(2)
  void grossAndFeeRowsCarryTheirSignsTypesReferencesAndParties() {
    JsonNode gross = row(erpA, "Stripe EUR - A", "charge");
    JsonNode fee = row(erpA, "Stripe EUR - A", "charge-fee");
    JsonNode refund = row(erpA, "Stripe EUR - A", "refund");
    JsonNode payout = row(erpA, "Stripe EUR - A", "payout");
    JsonNode usd = row(erpA, "Stripe USD - A", "charge");

    assertThat(gross.get("deposit").decimalValue()).isEqualByComparingTo("4242.42");
    assertThat(gross.get("withdrawal").decimalValue()).isZero();
    assertThat(gross.get("currency").asString()).isEqualTo("EUR");
    assertThat(gross.get("reference_number").asString()).isEqualTo("txn_1ExampleCharge");
    assertThat(gross.get("bank_party_name").asString()).isEqualTo("Erika Example");
    assertThat(gross.get("bank_party_account_number").asString()).isEqualTo("cus_Example0000001");
    assertThat(gross.get("bank_party_iban").asString()).isEmpty();
    assertThat(gross.get("description").asString())
        .isEqualTo(
            String.join(
                "\n",
                "Example subscription",
                "E-mail: erika@example.com",
                "Customer: cus_Example0000001",
                "Payment intent: pi_3ExampleIntent",
                "Category: charge",
                "Available: " + LocalDate.ofInstant(at(43), BERLIN),
                "Source: ch_3ExampleCharge",
                "Stripe txn_1ExampleCharge"));
    assertThat(gross.get("date").asString())
        .isEqualTo(LocalDate.ofInstant(at(45), BERLIN).toString());
    assertThat(fee.get("withdrawal").decimalValue()).isEqualByComparingTo("63.79");
    assertThat(fee.get("deposit").decimalValue()).isZero();
    assertThat(fee.get("description").asString())
        .isEqualTo(
            "Fee stripe_fee: 63.79 EUR - Stripe processing fees\nSource: ch_3ExampleCharge\n"
                + "Stripe fee txn_1ExampleCharge");
    assertThat(fee.get("reference_number").asString()).isEqualTo("txn_1ExampleCharge");
    assertThat(fee.get("bank_party_name").asString()).isEmpty();
    assertThat(refund.get("withdrawal").decimalValue()).isEqualByComparingTo("50.00");
    assertThat(payout.get("withdrawal").decimalValue()).isEqualByComparingTo("4128.63");
    assertThat(payout.get("description").asString())
        .startsWith("STRIPE PAYOUT\nStatement descriptor: EXAMPLE PAYOUT\nTrace id: TRACE0001\n")
        .endsWith("\nSource: po_1ExamplePayout\nStripe txn_5ExamplePayout");
    assertThat(usd.get("currency").asString()).isEqualTo("USD");
    assertThat(erpA.transactions())
        .allSatisfy(doc ->
            assertThat(doc.get("transaction_id").asString()).matches("b1-[cp]-[0-9a-f]{32}-1"));
  }

  @Test
  @Order(3)
  void healthAndLogShowNothingOfStripeButCountsAndMaskedKeys(CapturedOutput output)
      throws Exception {
    HttpResponse<String> health = call("GET", "/actuator/health");
    RunReport report = run();

    assertThat(health.statusCode()).isEqualTo(200);
    JsonNode run =
        JsonMapper.builder()
            .build()
            .readTree(health.body())
            .at("/components/delivery/details/lastRun");
    assertThat(run.at("/sources/1/name").asString()).isEqualTo("stripe-1A…k6");
    assertThat(run.at("/targets/0/accounts/1/account").asString()).isEqualTo("STRIPE:1A…K6:EUR");
    assertThat(run.at("/targets/0/accounts/1/balance").asString()).isEqualTo("not checked");
    assertNothingOfStripe(health.body());
    assertThat(report.targets().stream().flatMap(t -> t.accounts().stream()))
        .allSatisfy(account -> assertThat(account.delivered()).isZero());
    assertThat(output.getAll()).contains("STRIPE:1A…K6:EUR", "source stripe-9Z…q4: 1 account(s)");
    assertNothingOfStripe(output.getAll());
    assertNothingOfStripe(report.toString());
  }

  @Test
  @Order(4)
  void aBalanceTransactionThatBecomesAvailableIsNotDeliveredAgain() throws Exception {
    pendingRow.set("status", "available");

    RunReport report = run();

    assertThat(account(report, "STRIPE:1A…K6:EUR").delivered()).isZero();
    assertThat(rows(erpA, "Stripe EUR - A")).hasSize(6);
  }

  @Test
  @Order(5)
  void whileStripeIsDownTheAccountsOfHibiscusServerAreDelivered(CapturedOutput output)
      throws Exception {
    hibiscus.booked("1", "102", TODAY.toString(), "11.0");
    stripeB.transaction("txn_6ExampleOther", at(1), 1200, 0, "eur");
    front.unavailable(true);

    RunReport down = run();
    RunReport retried = awaitRun(Optional.of(down));
    front.unavailable(false);
    RunReport back = run();

    assertThat(rows(erpA, "Main - A")).hasSize(2);
    assertThat(down.sourceError()).contains("stripe-1A…k6: ", "stripe-9Z…q4: ");
    assertThat(account(down, "DE17…0001").successful()).isTrue();
    assertThat(account(down, "STRIPE:1A…K6:EUR").error())
        .isEqualTo("the source stripe-1A…k6 could not be read in this run");
    assertThat(retried.sourceError()).isNotNull();
    assertThat(back.successful()).isTrue();
    assertThat(rows(erpB, "Stripe EUR - B")).hasSize(2);
    assertNothingOfStripe(output.getAll());
  }

  @Test
  @Order(6)
  void theKeyOfAnotherAccountDeliversNothingOfThatAccount(CapturedOutput output) throws Exception {
    stripeB.accountId("acct_5Mn4Lk3Jh2Gf1Dc0");
    stripeB.transaction("txn_8ExampleWrong", at(1), 1300, 0, "eur");

    RunReport wrong = run();
    RunReport retried = awaitRun(Optional.of(wrong));

    assertThat(rows(erpB, "Stripe EUR - B")).hasSize(2);
    assertThat(account(wrong, "STRIPE:9Z…Q4:EUR").error())
        .isEqualTo("the source stripe-9Z…q4 could not be read in this run");
    assertThat(wrong.sources().get(2).error()).contains("another account");
    assertThat(wrong.sources().get(1).successful()).isTrue();
    assertThat(retried.sourceError()).isEqualTo(wrong.sourceError());
    assertThat(erpA.transactions())
        .noneSatisfy(
            doc -> assertThat(doc.get("bank_account").asString()).isEqualTo("Stripe EUR - B"));
    assertNothingOfStripe(output.getAll());
    assertThat(output.getAll()).doesNotContain("acct_5Mn4Lk3Jh2Gf1Dc0");
  }

  @Test
  @Order(7)
  void aKeyOfTestModeDeliversNothingOfThatAccount(CapturedOutput output) throws Exception {
    stripeB.accountId(S2).livemode(false);
    stripeB.transaction("txn_9ExampleTestMode", at(1), 1400, 0, "eur");

    RunReport refused = run();

    assertThat(rows(erpB, "Stripe EUR - B")).hasSize(2);
    assertThat(account(refused, "STRIPE:9Z…Q4:EUR").error())
        .isEqualTo("the source stripe-9Z…q4 could not be read in this run");
    assertThat(refused.sources().get(2).error()).contains("answered in test mode");
    assertThat(refused.sources().get(1).successful()).isTrue();
    assertNothingOfStripe(output.getAll());
  }
}
