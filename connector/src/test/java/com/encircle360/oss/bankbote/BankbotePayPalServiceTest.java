package com.encircle360.oss.bankbote;

import static org.assertj.core.api.Assertions.assertThat;

import com.encircle360.oss.bankbote.delivery.AccountReport;
import com.encircle360.oss.bankbote.delivery.RunCoordinator;
import com.encircle360.oss.bankbote.delivery.RunReport;
import com.encircle360.oss.bankbote.delivery.SourceReport;
import com.encircle360.oss.bankbote.delivery.UnmappedAccount;
import com.encircle360.oss.bankbote.testing.FakeErpNext;
import com.encircle360.oss.bankbote.testing.FakeHibiscus;
import com.encircle360.oss.bankbote.testing.FakePayPal;
import com.encircle360.oss.bankbote.testing.FakePayPal.Row;
import com.encircle360.oss.bankbote.testing.PayPalFront;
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
 * The whole service with a fake Hibiscus Server, two PayPal business accounts of two companies
 * behind one fake PayPal address and two fake ERPNext: everything goes to its own company, a second
 * run delivers nothing, and log and health show nothing of PayPal but counts and masked keys.
 */
@SpringBootTest(webEnvironment = WebEnvironment.RANDOM_PORT)
@ExtendWith(OutputCaptureExtension.class)
@TestMethodOrder(MethodOrderer.OrderAnnotation.class)
class BankbotePayPalServiceTest {

  static final String A1 = "DE17123456780000000001";
  static final String M1 = FakePayPal.MERCHANT;
  static final String M2 = "CD2EFGHJK3LMN";
  static final String MASTER_PASSWORD = "master-password-of-the-test";
  static final String CLIENT_A = "client-id-of-company-a-Q7";
  static final String SECRET_A = "client-secret-of-company-a-W3";
  static final String CLIENT_B = "client-id-of-company-b-R8";
  static final String SECRET_B = "client-secret-of-company-b-V5";
  static final ZoneId BERLIN = ZoneId.of("Europe/Berlin");

  /**
   * The start of the one clock of the service and of both fake PayPal accounts: how many pieces a
   * range takes depends on the time of day and on a change of summer time inside the range.
   */
  static final Instant START = Instant.parse("2026-12-01T11:00:00Z");

  /** Runs on from {@link #START}, since runs and tokens tell each other apart by their times. */
  static final Clock CLOCK =
      Clock.offset(Clock.system(BERLIN), Duration.between(Instant.now(), START));

  static final LocalDate TODAY = LocalDate.ofInstant(START, BERLIN);
  static final Instant NOW = START;

  /** Every PayPal value of the test that must never reach a log or the health output. */
  static final List<String> PAYPAL_VALUES =
      List.of(
          "1AB34567CD890123E",
          "2AB34567CD890123E",
          "3AB34567CD890123E",
          "4AB34567CD890123E",
          "5AB34567CD890123E",
          "6AB34567CD890123E",
          "7AB34567CD890123E",
          "8AB34567CD890123E",
          "1HD34567CD890123E",
          "2HD34567CD890123E",
          "3HD34567CD890123E",
          "4HD34567CD890123E",
          "5HD34567CD890123E",
          "33.33",
          "44.44",
          "Erika",
          "Example-",
          "buyer-",
          "@example.com",
          "Example order",
          "Example note",
          "Example mug",
          "Examplestreet",
          "Example City",
          "Max Example",
          "Otherstreet",
          "BANKREFQ7Z",
          "store-Q9",
          "1DD34567CD890123E",
          "INV-",
          "custom-",
          "PAYER",
          "119.00",
          "63.79",
          "-50.00",
          "61.45",
          "77.00",
          "4242.42",
          "1717.17",
          CLIENT_A,
          SECRET_A,
          CLIENT_B,
          SECRET_B,
          M1,
          M2);

  @TempDir static Path dir;
  static FakeHibiscus hibiscus;
  static FakePayPal paypalA;
  static FakePayPal paypalB;
  static PayPalFront front;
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

  static String at(long days) {
    return NOW.minus(Duration.ofDays(days)).toString();
  }

  @DynamicPropertySource
  static void properties(DynamicPropertyRegistry registry) throws IOException {
    hibiscus =
        new FakeHibiscus(dir, MASTER_PASSWORD)
            .account("1", A1)
            .booked("1", "101", TODAY.minusDays(1).toString(), "10.0");
    paypalA =
        new FakePayPal(Files.createDirectory(dir.resolve("a")), CLIENT_A, SECRET_A)
            .clock(CLOCK)
            .balance("EUR", "4242.42", "4242.42", "0.00")
            .balance("USD", "1717.17", "1717.17", "0.00")
            .balance("GBP", "5.00", "5.00", "0.00");
    paypalA
        .transaction("1AB34567CD890123E", at(45), "119.00", "EUR")
        .fee("-63.79")
        .info("bank_reference_id", "BANKREFQ7Z")
        .payer(
            "address",
            java.util.Map.of(
                "line1", "Examplestreet 1", "city", "Example City", "country_code", "DE"))
        .part(
            "shipping_info",
            java.util.Map.of(
                "name", "Max Example", "address", java.util.Map.of("line1", "Otherstreet 2")))
        .part("store_info", java.util.Map.of("store_id", "store-Q9"))
        .items(List.of(java.util.Map.of("item_name", "Example mug", "item_quantity", "2")));
    paypalA.transaction("2AB34567CD890123E", at(2), "20.00", "USD").fee("-1.00");
    pendingRow = paypalA.transaction("3AB34567CD890123E", at(1), "30.00", "EUR").status("P");
    paypalA
        .transaction("4AB34567CD890123E", at(3), "-50.00", "EUR")
        .event("T1107")
        .info("paypal_reference_id", "1AB34567CD890123E")
        .fee("61.45");
    paypalA.transaction("5AB34567CD890123E", at(4), "5.00", "GBP");
    paypalB =
        new FakePayPal(Files.createDirectory(dir.resolve("b")), CLIENT_B, SECRET_B)
            .clock(CLOCK)
            .accountId(M2)
            .balance("EUR", "77.00", "77.00", "0.00");
    paypalB.transaction("6AB34567CD890123E", at(5), "77.00", "EUR");
    front = new PayPalFront(dir).account(CLIENT_A, paypalA).account(CLIENT_B, paypalB);
    erpA =
        new FakeErpNext("key-a", "secret-a")
            .bankAccount("Main - A", A1, true)
            .bankAccountNo("PayPal EUR - A", "PAYPAL:" + M1 + ":EUR", true)
            .bankAccountNo("PayPal USD - A", "paypal:" + M1.toLowerCase() + ":usd", true);
    erpB =
        new FakeErpNext("key-b", "secret-b")
            .bankAccountNo("PayPal EUR - B", "PAYPAL:" + M2 + ":EUR", true);
    registry.add("bankbote.hibiscus.url", () -> hibiscus.server().uri().toString());
    registry.add("bankbote.hibiscus.certificate", () -> hibiscus.certificate().toString());
    registry.add(
        "bankbote.hibiscus.password-file", () -> write("master-password", MASTER_PASSWORD));
    registry.add("bankbote.schedule", () -> "-");
    registry.add("bankbote.notify-delay", () -> "100ms");
    registry.add("bankbote.backfill-from", () -> TODAY.minusDays(60).toString());
    registry.add("bankbote.paypal.url", () -> front.uri().toString());
    registry.add("bankbote.paypal.certificate-authorities", () -> front.certificate().toString());
    registry.add("bankbote.paypal.balance-check", () -> "report");
    registry.add("bankbote.paypal.rate-limit-wait", () -> "0s");
    registry.add("bankbote.paypal.merchants[0].merchant-id", () -> M1);
    registry.add("bankbote.paypal.merchants[0].client-id-file", () -> write("a-id", CLIENT_A));
    registry.add(
        "bankbote.paypal.merchants[0].client-secret-file", () -> write("a-secret", SECRET_A));
    registry.add("bankbote.paypal.merchants[1].merchant-id", () -> M2);
    registry.add("bankbote.paypal.merchants[1].client-id-file", () -> write("b-id", CLIENT_B));
    registry.add(
        "bankbote.paypal.merchants[1].client-secret-file", () -> write("b-secret", SECRET_B));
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
    registry.add("bankbote.accounts[1].paypal", () -> M1);
    registry.add("bankbote.accounts[1].currency", () -> "EUR");
    registry.add("bankbote.accounts[1].target", () -> "company-a");
    registry.add("bankbote.accounts[2].paypal", () -> M1);
    registry.add("bankbote.accounts[2].currency", () -> "USD");
    registry.add("bankbote.accounts[2].target", () -> "company-a");
    registry.add("bankbote.accounts[3].paypal", () -> M2);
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
    paypalA.close();
    paypalB.close();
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

  /**
   * The time stamp at the start of a line of the log: at second 44 and millisecond 440, it reads
   * like the amount 44.44.
   */
  private static final Pattern LOG_TIME =
      Pattern.compile("(?m)^\\d{4}-\\d{2}-\\d{2}T\\d{2}:\\d{2}:\\d{2}\\.\\d+(Z|[+-]\\d{2}:\\d{2})");

  private static void assertNothingOfPayPal(String text) {
    assertThat(LOG_TIME.matcher(text).replaceAll(""))
        .doesNotContain(PAYPAL_VALUES)
        .doesNotContain(MASTER_PASSWORD, A1);
  }

  @Test
  @Order(1)
  void theBackfillAtStartDeliversBothSourcesEachToItsOwnCompanyOverMoreThan31Days()
      throws Exception {
    RunReport report = awaitRun(Optional.empty());

    assertThat(report.from()).isEqualTo(TODAY.minusDays(60));
    assertThat(report.sources())
        .extracting(SourceReport::name, SourceReport::accounts, SourceReport::error)
        .containsExactly(
            org.assertj.core.groups.Tuple.tuple("hibiscus", 1, null),
            org.assertj.core.groups.Tuple.tuple("paypal-AB…MN", 3, null),
            org.assertj.core.groups.Tuple.tuple("paypal-CD…MN", 1, null));
    assertThat(report.sources().get(1).notes()).containsExactly("read 2 of 2 pieces of the range");
    assertThat(rows(erpA, "Main - A")).hasSize(1);
    assertThat(rows(erpA, "PayPal EUR - A")).hasSize(4);
    assertThat(rows(erpA, "PayPal USD - A")).hasSize(2);
    assertThat(rows(erpB, "PayPal EUR - B")).hasSize(1);
    assertThat(erpA.transactions()).hasSize(7);
    assertThat(erpB.transactions()).hasSize(1);
    assertThat(account(report, "PAYPAL:AB…MN:EUR").pending()).isEqualTo(1);
    assertThat(account(report, "PAYPAL:AB…MN:EUR").details().balance().value())
        .isEqualTo("differs");
    assertThat(report.unmapped())
        .containsExactly(
            new UnmappedAccount(
                "PAYPAL:AB…MN:GBP",
                com.encircle360.oss.bankbote.account.AccountKey.Kind.ACCOUNT_NUMBER,
                "paypal-AB…MN",
                "GBP",
                1));
    assertThat(report.successful()).isTrue();
  }

  @Test
  @Order(2)
  void grossAndFeeRowsCarryTheirSignsTypesReferencesAndParties() {
    JsonNode gross = row(erpA, "PayPal EUR - A", "T0006");
    JsonNode fee = row(erpA, "PayPal EUR - A", "T0006-fee");
    JsonNode refund = row(erpA, "PayPal EUR - A", "T1107");
    JsonNode refundedFee = row(erpA, "PayPal EUR - A", "T1107-fee");
    JsonNode usd = row(erpA, "PayPal USD - A", "T0006");

    assertThat(gross.get("deposit").decimalValue()).isEqualByComparingTo("119.00");
    assertThat(gross.get("withdrawal").decimalValue()).isZero();
    assertThat(gross.get("currency").asString()).isEqualTo("EUR");
    assertThat(gross.get("reference_number").asString()).isEqualTo("1AB34567CD890123E");
    assertThat(gross.get("bank_party_name").asString())
        .isEqualTo("Erika Example-1AB34567CD890123E");
    assertThat(gross.get("bank_party_account_number").asString()).isEqualTo("PAYERD890123E");
    assertThat(gross.get("bank_party_iban").asString()).isEmpty();
    assertThat(gross.get("description").asString())
        .isEqualTo(
            String.join(
                "\n",
                "Express Checkout payment (credit, money in)",
                "Example order 1AB34567CD890123E",
                "Example note 1AB34567CD890123E",
                "Item: 2 x Example mug",
                "E-mail: buyer-1ab34567cd890123e@example.com",
                "Invoice: INV-1AB34567CD890123E",
                "Custom: custom-1AB34567CD890123E",
                "Bank reference: BANKREFQ7Z",
                "Address: Examplestreet 1, Example City, DE",
                "Ship to: Max Example, Otherstreet 2",
                "Store: store-Q9",
                "PayPal reference TXN REF1AB34567CD890123E",
                "PayPal 1AB34567CD890123E"));
    assertThat(gross.get("date").asString())
        .isEqualTo(LocalDate.ofInstant(Instant.parse(at(45)), BERLIN).toString());
    assertThat(fee.get("withdrawal").decimalValue()).isEqualByComparingTo("63.79");
    assertThat(fee.get("deposit").decimalValue()).isZero();
    assertThat(fee.get("description").asString())
        .isEqualTo(
            "Express Checkout payment\nPayPal reference TXN REF1AB34567CD890123E\n"
                + "PayPal fee 1AB34567CD890123E");
    assertThat(fee.get("reference_number").asString()).isEqualTo("1AB34567CD890123E");
    assertThat(fee.get("bank_party_name").asString()).isEmpty();
    assertThat(refund.get("withdrawal").decimalValue()).isEqualByComparingTo("50.00");
    assertThat(refund.get("reference_number").asString()).isEqualTo("4AB34567CD890123E");
    assertThat(refund.get("description").asString())
        .startsWith("Payment refund (debit, money out)\n")
        .contains(
            "\nPayPal reference TXN 1AB34567CD890123E: Express Checkout payment, Erika"
                + " Example-1AB34567CD890123E\n")
        .endsWith("\nPayPal 4AB34567CD890123E");
    assertThat(refundedFee.get("deposit").decimalValue()).isEqualByComparingTo("61.45");
    assertThat(usd.get("currency").asString()).isEqualTo("USD");
    assertThat(erpA.transactions())
        .allSatisfy(doc ->
            assertThat(doc.get("transaction_id").asString()).matches("b1-[cp]-[0-9a-f]{32}-1"));
  }

  @Test
  @Order(3)
  void healthAndLogShowNothingOfPayPalButCountsAndMaskedKeys(CapturedOutput output)
      throws Exception {
    HttpResponse<String> health = call("GET", "/actuator/health");
    RunReport report = run();

    assertThat(health.statusCode()).isEqualTo(200);
    JsonNode run =
        JsonMapper.builder()
            .build()
            .readTree(health.body())
            .at("/components/delivery/details/lastRun");
    assertThat(run.at("/sources/1/name").asString()).isEqualTo("paypal-AB…MN");
    assertThat(run.at("/targets/0/accounts/1/account").asString()).isEqualTo("PAYPAL:AB…MN:EUR");
    assertThat(run.at("/targets/0/accounts/1/balance").asString()).isEqualTo("differs");
    assertNothingOfPayPal(health.body());
    assertThat(report.targets().stream().flatMap(t -> t.accounts().stream()))
        .allSatisfy(account -> assertThat(account.delivered()).isZero());
    assertThat(output.getAll()).contains("PAYPAL:AB…MN:EUR", "source paypal-CD…MN: 1 account(s)");
    assertNothingOfPayPal(output.getAll());
    assertNothingOfPayPal(report.toString());
  }

  @Test
  @Order(4)
  void aRecordThatGoesFromPendingToSuccessIsDeliveredOnce() throws Exception {
    pendingRow.status("S").updated(NOW.toString());

    RunReport first = run();
    RunReport second = run();

    assertThat(account(first, "PAYPAL:AB…MN:EUR").delivered()).isEqualTo(1);
    assertThat(account(second, "PAYPAL:AB…MN:EUR").delivered()).isZero();
    assertThat(rows(erpA, "PayPal EUR - A")).hasSize(5);
  }

  @Test
  @Order(5)
  void whilePayPalIsDownTheAccountsOfHibiscusServerAreDelivered(CapturedOutput output)
      throws Exception {
    hibiscus.booked("1", "102", TODAY.toString(), "11.0");
    paypalB.transaction("7AB34567CD890123E", at(1), "12.00", "EUR");
    front.unavailable(true);

    RunReport down = run();
    RunReport retried = awaitRun(Optional.of(down));
    front.unavailable(false);
    RunReport back = run();

    assertThat(rows(erpA, "Main - A")).hasSize(2);
    assertThat(down.sourceError()).contains("paypal-AB…MN: ", "paypal-CD…MN: ");
    assertThat(account(down, "DE17…0001").successful()).isTrue();
    assertThat(account(down, "PAYPAL:AB…MN:EUR").error())
        .isEqualTo("the source paypal-AB…MN could not be read in this run");
    assertThat(retried.sourceError()).isNotNull();
    assertThat(back.successful()).isTrue();
    assertThat(rows(erpB, "PayPal EUR - B")).hasSize(2);
    assertNothingOfPayPal(output.getAll());
  }

  @Test
  @Order(6)
  void credentialsOfAnotherAccountDeliverNothingOfThatMerchant(CapturedOutput output)
      throws Exception {
    paypalB.accountId("EF2GHJKLM3NPQ");
    paypalB.transaction("8AB34567CD890123E", at(1), "13.00", "EUR");

    RunReport wrong = run();
    RunReport retried = awaitRun(Optional.of(wrong));

    assertThat(rows(erpB, "PayPal EUR - B")).hasSize(2);
    assertThat(account(wrong, "PAYPAL:CD…MN:EUR").error())
        .isEqualTo("the source paypal-CD…MN could not be read in this run");
    assertThat(wrong.sources().get(2).error()).contains("another account");
    assertThat(wrong.sources().get(1).successful()).isTrue();
    assertThat(retried.sourceError()).isEqualTo(wrong.sourceError());
    assertThat(erpA.transactions())
        .noneSatisfy(
            doc -> assertThat(doc.get("bank_account").asString()).isEqualTo("PayPal EUR - B"));
    assertNothingOfPayPal(output.getAll());
    assertThat(output.getAll()).doesNotContain("EF2GHJKLM3NPQ");
  }

  private static long tokenRequests(String clientId) {
    return front.server().requests().stream()
        .filter(request -> request.uri().getPath().equals("/v1/oauth2/token"))
        .map(request -> request.header("Authorization").substring("Basic ".length()))
        .map(encoded ->
            new String(
                java.util.Base64.getDecoder().decode(encoded),
                java.nio.charset.StandardCharsets.UTF_8))
        .filter(credentials -> credentials.startsWith(clientId + ":"))
        .count();
  }

  @Test
  @Order(7)
  void aTokenWithoutTheSearchScopeIsNotKeptSoTheRetryAndTheNextRunAskPayPalAgain(
      CapturedOutput output) throws Exception {
    paypalB.accountId(M2);
    assertThat(run().sourceError()).isNull();
    long before = tokenRequests(CLIENT_A);
    paypalA.scopes(FakePayPal.BALANCES_SCOPE).expireTokenOnce();

    RunReport reading = run();
    RunReport missing = run();
    RunReport retried = awaitRun(Optional.of(missing));
    long afterRetry = tokenRequests(CLIENT_A);
    paypalA.scopes(FakePayPal.SEARCH_SCOPE, FakePayPal.BALANCES_SCOPE);
    RunReport fixed = run();
    RunReport next = run();

    String lacks =
        "the PayPal app of merchant AB…MN lacks the scope"
            + " https://uri.paypal.com/services/reporting/search/read, which reading the"
            + " transactions needs";
    assertThat(reading.sourceError()).isNull();
    assertThat(account(reading, "PAYPAL:AB…MN:EUR").error()).isEqualTo(lacks);
    assertThat(account(reading, "PAYPAL:AB…MN:USD").error()).isEqualTo(lacks);
    assertThat(missing.sources().get(1).error()).isEqualTo(lacks);
    assertThat(retried.sources().get(1).error()).isEqualTo(lacks);
    assertThat(account(missing, "PAYPAL:AB…MN:EUR").error())
        .isEqualTo("the source paypal-AB…MN could not be read in this run");
    assertThat(missing.sources().get(0).successful()).isTrue();
    assertThat(missing.sources().get(2).successful()).isTrue();
    assertThat(output.getAll()).contains("source paypal-AB…MN cannot be read: " + lacks);
    assertThat(afterRetry - before).isEqualTo(3);
    assertThat(fixed.sourceError()).isNull();
    assertThat(next.sourceError()).isNull();
    assertThat(tokenRequests(CLIENT_A) - before).isEqualTo(4);
    assertNothingOfPayPal(output.getAll());
    assertThat(output.getAll()).doesNotContain("A21AA");
  }

  @Test
  @Order(8)
  void anAppWhoseBalancesPayPalRefusesIsCheckedThroughTheSearchAndItsBalanceIsNotChecked(
      CapturedOutput output) throws Exception {
    int delivered = rows(erpB, "PayPal EUR - B").size();
    paypalB.scopes(FakePayPal.SEARCH_SCOPE).expireTokenOnce();
    paypalB.transaction("9AB34567CD890123E", at(1), "14.00", "EUR");
    paypalB.transaction("9BB34567CD890123E", at(1), "15.00", "USD");

    RunReport read = run();
    HttpResponse<String> health = call("GET", "/actuator/health");
    paypalB.accountNumbers("EF2GHJKLM3NPQ");
    paypalB.transaction("9CB34567CD890123E", at(1), "16.00", "EUR");
    RunReport wrong = run();
    paypalB.accountNumbers();

    String note =
        "the balances are not checked: PayPal refuses the balances to the app (HTTP 403"
            + " NOT_AUTHORIZED), so the account_number of the transaction search identifies the"
            + " account";
    assertThat(read.sourceError()).isNull();
    assertThat(read.sources().get(2).notes())
        .containsExactly(
            note, "records in USD have no account in bankbote.accounts and are not delivered");
    assertThat(account(read, "PAYPAL:CD…MN:EUR").delivered()).isEqualTo(1);
    assertThat(account(read, "PAYPAL:CD…MN:EUR").details().balance().value())
        .isEqualTo("not checked");
    assertThat(health.body()).contains(note);
    assertThat(account(wrong, "PAYPAL:CD…MN:EUR").error())
        .isEqualTo(
            "PayPal for merchant CD…MN answered the transaction search for another account than"
                + " the configured merchant (account_number EF…PQ, 13 characters); the client id"
                + " and secret belong to another PayPal account, or PayPal writes another number"
                + " than the merchant id there");
    assertThat(account(wrong, "PAYPAL:CD…MN:EUR").delivered()).isZero();
    assertThat(rows(erpB, "PayPal EUR - B")).hasSize(delivered + 1);
    for (String text : List.of(output.getAll(), health.body())) {
      assertNothingOfPayPal(text);
      assertThat(text)
          .doesNotContain(
              "9AB34567CD890123E", "9BB34567CD890123E", "9CB34567CD890123E", "EF2GHJKLM3NPQ");
    }
  }

  @Test
  @Order(9)
  void balancesThatPayPalAnswersWithoutTheScopeAreReadWithTheNextToken(CapturedOutput output)
      throws Exception {
    paypalB.balancesWithoutScope().expireTokenOnce();
    long balancesBefore = balanceRequests(paypalB);

    RunReport remembered = run();
    long afterRemembered = balanceRequests(paypalB);
    RunReport read = run();
    HttpResponse<String> health = call("GET", "/actuator/health");

    assertThat(remembered.sources().get(2).notes()).isNotEmpty();
    assertThat(afterRemembered).isEqualTo(balancesBefore);
    assertThat(read.sourceError()).isNull();
    assertThat(read.sources().get(2).notes()).isEmpty();
    assertThat(read.sources().get(2).accounts()).isEqualTo(1);
    assertThat(account(read, "PAYPAL:CD…MN:EUR").details().balance().value())
        .isNotEqualTo("not checked");
    assertThat(balanceRequests(paypalB)).isGreaterThan(afterRemembered);
    assertNothingOfPayPal(output.getAll());
    assertNothingOfPayPal(health.body());
  }

  @Test
  @Order(10)
  void aReleasedHoldBecomesNoRowAndAReleaseWithoutItsHoldFailsTheAccount(CapturedOutput output)
      throws Exception {
    int before = rows(erpA, "PayPal EUR - A").size();
    Row hold = paypalA.hold("1HD34567CD890123E", at(2), "-33.33", "EUR");
    paypalA.release("2HD34567CD890123E", at(1), hold);
    paypalA.transaction("3HD34567CD890123E", at(1), "-33.33", "EUR").event("T0500");
    Row orphan =
        paypalA
            .transaction("4HD34567CD890123E", at(1), "44.44", "EUR")
            .event("T1105")
            .info("paypal_reference_id", "5HD34567CD890123E");

    RunReport withOrphan = run();
    HttpResponse<String> health = call("GET", "/actuator/health");
    paypalA.remove(orphan);
    RunReport next = run();
    RunReport again = run();

    AccountReport eur = account(withOrphan, "PAYPAL:AB…MN:EUR");
    assertThat(eur.delivered()).isEqualTo(1);
    assertThat(eur.failed()).isEqualTo(1);
    assertThat(eur.error()).isEqualTo("1 transaction(s) cannot be read at the source");
    assertThat(eur.details().holds()).isEqualTo(1);
    assertThat(eur.details().releases()).isEqualTo(1);
    assertThat(eur.details().unresolvedReleases()).isEqualTo(1);
    assertThat(eur.successful()).isFalse();
    assertThat(rows(erpA, "PayPal EUR - A")).hasSize(before + 1);
    assertThat(row(erpA, "PayPal EUR - A", "T0500").get("withdrawal").decimalValue())
        .isEqualByComparingTo("33.33");
    assertThat(rows(erpA, "PayPal EUR - A"))
        .noneSatisfy(
            doc -> assertThat(doc.get("transaction_type").asString()).isIn("T1501", "T1105"));
    AccountReport fixed = account(next, "PAYPAL:AB…MN:EUR");
    assertThat(fixed.delivered()).isZero();
    assertThat(fixed.successful()).isTrue();
    assertThat(fixed.details().unresolvedReleases()).isZero();
    assertThat(account(again, "PAYPAL:AB…MN:EUR").delivered()).isZero();
    assertThat(rows(erpA, "PayPal EUR - A")).hasSize(before + 1);
    JsonNode reported =
        JsonMapper.builder()
            .build()
            .readTree(health.body())
            .at("/components/delivery/details/lastRun/targets/0/accounts/1");
    assertThat(reported.at("/holds").asInt()).isEqualTo(1);
    assertThat(reported.at("/releases").asInt()).isEqualTo(1);
    assertThat(reported.at("/unresolvedReleases").asInt()).isEqualTo(1);
    assertThat(output.getAll())
        .contains("holds 1, releases 1, unresolved releases 1, outside window")
        .contains(
            "cannot be read: the record releases a hold that is neither in the reading nor in the"
                + " 29 days before it");
    assertNothingOfPayPal(output.getAll());
    assertNothingOfPayPal(health.body());
  }

  private static long balanceRequests(FakePayPal paypal) {
    return front.server().requests().stream()
        .filter(request -> request.uri().getPath().equals("/v1/reporting/balances"))
        .filter(request -> front.accountOf(request) == paypal)
        .count();
  }

  /** The identifier of kind p from its canonical form, computed apart from the code. */
  private static String identifier(String canonical) throws Exception {
    byte[] hash =
        java.security.MessageDigest.getInstance("SHA-256")
            .digest(canonical.getBytes(java.nio.charset.StandardCharsets.UTF_8));
    return "b1-p-" + java.util.HexFormat.of().formatHex(hash).substring(0, 32) + "-1";
  }

  @Test
  @Order(11)
  void rowsThatAnEarlierVersionDeliveredWithShorterTextsAreRecognisedAndNeverChanged(
      CapturedOutput output) throws Exception {
    String day = LocalDate.ofInstant(Instant.parse(at(2)), java.time.ZoneOffset.UTC).toString();
    String key = "b1|p|PAYPAL:" + M1 + ":EUR|" + day + "|";
    erpA.existing(
            identifier(key + "42|1DD34567CD890123E|m"),
            "PayPal EUR - A",
            1,
            java.util.Map.of(
                "description",
                "Example order 1DD34567CD890123E\nINV-1DD34567CD890123E\nPayPal 1DD34567CD890123E",
                "reference_number",
                "INV-1DD34567CD890123E",
                "transaction_type",
                "T0006"))
        .existing(
            identifier(key + "-1.5|1DD34567CD890123E|f"),
            "PayPal EUR - A",
            1,
            java.util.Map.of(
                "description",
                "PayPal fee 1DD34567CD890123E",
                "reference_number",
                "INV-1DD34567CD890123E",
                "transaction_type",
                "T0006-fee"));
    List<JsonNode> before =
        erpA.transactions().stream().map(doc -> (JsonNode) doc.deepCopy()).toList();
    paypalA
        .transaction("1DD34567CD890123E", at(2), "42.00", "EUR")
        .fee("-1.50")
        .info("bank_reference_id", "BANKREFQ7Z")
        .items(List.of(java.util.Map.of("item_name", "Example mug")));

    RunReport report = run();

    assertThat(account(report, "PAYPAL:AB…MN:EUR").delivered()).isZero();
    assertThat(account(report, "PAYPAL:AB…MN:EUR").failed()).isZero();
    assertThat(erpA.transactions()).isEqualTo(before);
    assertNothingOfPayPal(output.getAll());
  }
}
