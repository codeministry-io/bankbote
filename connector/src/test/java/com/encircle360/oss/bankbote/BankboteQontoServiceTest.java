package com.encircle360.oss.bankbote;

import static org.assertj.core.api.Assertions.assertThat;

import com.encircle360.oss.bankbote.account.AccountKey;
import com.encircle360.oss.bankbote.delivery.AccountReport;
import com.encircle360.oss.bankbote.delivery.RunCoordinator;
import com.encircle360.oss.bankbote.delivery.RunReport;
import com.encircle360.oss.bankbote.delivery.SourceReport;
import com.encircle360.oss.bankbote.delivery.UnmappedAccount;
import com.encircle360.oss.bankbote.source.SourceDetails;
import com.encircle360.oss.bankbote.testing.FakeErpNext;
import com.encircle360.oss.bankbote.testing.FakeHttpServer.Response;
import com.encircle360.oss.bankbote.testing.FakeQonto;
import com.encircle360.oss.bankbote.testing.FakeQonto.Row;
import com.encircle360.oss.bankbote.testing.QontoFront;
import java.io.IOException;
import java.io.UncheckedIOException;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Duration;
import java.time.Instant;
import java.time.LocalDate;
import java.time.ZoneId;
import java.time.temporal.ChronoUnit;
import java.util.List;
import java.util.Optional;
import java.util.regex.Pattern;
import org.assertj.core.groups.Tuple;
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
 * The whole service without Hibiscus Server: two Qonto organizations of two companies behind one
 * fake Qonto address and two fake ERPNext. Everything goes to its own company, a second run
 * delivers nothing, and log and health show nothing of Qonto but counts, masked IBANs and the names
 * the configuration gives the organizations.
 */
@SpringBootTest(webEnvironment = WebEnvironment.RANDOM_PORT)
@ExtendWith(OutputCaptureExtension.class)
@TestMethodOrder(MethodOrderer.OrderAnnotation.class)
class BankboteQontoServiceTest {

  static final String A1 = "DE17123456780000000001";
  static final String A2 = "DE87123456780000000002";
  static final String A4 = "DE33123456780000000004";
  static final String LOGIN_A = "example-gmbh-1234";
  static final String KEY_A = "secret-key-of-company-a-Q7";
  static final String LOGIN_B = "example-ug-5678";
  static final String KEY_B = "secret-key-of-company-b-W3";
  static final String ACCOUNT_A = "018f71db-c635-78b5-b90a-ea05de98c2bf";
  static final String ACCOUNT_A2 = "6dadba1e-a3a9-40eb-ba99-64532dbe56bc";
  static final String ACCOUNT_B = "27e7e433-453c-4c32-bd3f-6802ae05940e";
  static final String T1 = "df346899-3595-421a-8b26-000000000001";
  static final String T2 = "df346899-3595-421a-8b26-000000000002";
  static final String T3 = "df346899-3595-421a-8b26-000000000003";
  static final String T4 = "df346899-3595-421a-8b26-000000000004";
  static final String T5 = "df346899-3595-421a-8b26-000000000005";
  static final String T6 = "df346899-3595-421a-8b26-000000000006";
  static final String T7 = "df346899-3595-421a-8b26-000000000007";
  static final ZoneId BERLIN = ZoneId.of("Europe/Berlin");
  static final Instant NOW = Instant.now().truncatedTo(ChronoUnit.SECONDS);

  /** Every Qonto value of the test that must never reach a log or the health output. */
  static final List<String> QONTO_VALUES =
      List.of(
          LOGIN_A,
          KEY_A,
          LOGIN_B,
          KEY_B,
          ACCOUNT_A,
          ACCOUNT_A2,
          ACCOUNT_B,
          T1,
          T2,
          T3,
          T4,
          T5,
          T6,
          T7,
          A1,
          A2,
          A4,
          "DE60123456780000000003",
          "Example",
          "example-gmbh",
          "1234.56",
          "43.21",
          "77.00",
          "55.55",
          "66.66");

  @TempDir static Path dir;
  static FakeQonto qontoA;
  static FakeQonto qontoB;
  static QontoFront front;
  static FakeErpNext erpA;
  static FakeErpNext erpB;
  static Row pendingRow;

  @Autowired RunCoordinator coordinator;
  @LocalServerPort int port;

  static String at(long days) {
    return NOW.minus(Duration.ofDays(days)).toString();
  }

  @DynamicPropertySource
  static void properties(DynamicPropertyRegistry registry) throws IOException {
    qontoA = new FakeQonto(Files.createDirectory(dir.resolve("a")), LOGIN_A, KEY_A);
    qontoA.account(ACCOUNT_A, A1);
    qontoA.account(ACCOUNT_A2, A4);
    qontoA.transaction(ACCOUNT_A, T1, at(20), 123456, "credit");
    qontoA.transaction(ACCOUNT_A, T2, at(2), 4321, "debit");
    pendingRow = qontoA.transaction(ACCOUNT_A, T3, at(1), 5555, "debit").status("pending", at(1));
    qontoA.transaction(ACCOUNT_A2, T4, at(3), 6666, "credit");
    qontoB = new FakeQonto(Files.createDirectory(dir.resolve("b")), LOGIN_B, KEY_B);
    qontoB.account(ACCOUNT_B, A2);
    qontoB.transaction(ACCOUNT_B, T5, at(5), 7700, "credit");
    front = new QontoFront(dir).organization(LOGIN_A, qontoA).organization(LOGIN_B, qontoB);
    erpA = new FakeErpNext("key-a", "secret-a").bankAccount("Qonto - A", A1, true);
    erpB = new FakeErpNext("key-b", "secret-b").bankAccount("Qonto - B", A2, true);
    registry.add("bankbote.schedule", () -> "-");
    registry.add("bankbote.notify-delay", () -> "100ms");
    registry.add(
        "bankbote.backfill-from", () -> LocalDate.ofInstant(NOW, BERLIN).minusDays(30).toString());
    registry.add("bankbote.qonto.url", () -> front.uri().toString());
    registry.add("bankbote.qonto.certificate-authorities", () -> front.certificate().toString());
    registry.add("bankbote.qonto.rate-limit-wait", () -> "0s");
    registry.add("bankbote.qonto.organizations[0].name", () -> "company-a");
    registry.add("bankbote.qonto.organizations[0].login-file", () -> write("a-login", LOGIN_A));
    registry.add("bankbote.qonto.organizations[0].secret-key-file", () -> write("a-key", KEY_A));
    registry.add("bankbote.qonto.organizations[1].name", () -> "company-b");
    registry.add("bankbote.qonto.organizations[1].login-file", () -> write("b-login", LOGIN_B));
    registry.add("bankbote.qonto.organizations[1].secret-key-file", () -> write("b-key", KEY_B));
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
    registry.add("bankbote.accounts[0].qonto", () -> "company-a");
    registry.add("bankbote.accounts[0].target", () -> "company-a");
    registry.add("bankbote.accounts[1].iban", () -> A2);
    registry.add("bankbote.accounts[1].qonto", () -> "company-b");
    registry.add("bankbote.accounts[1].target", () -> "company-b");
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
    qontoA.close();
    qontoB.close();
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

  private static AccountReport account(RunReport report, String masked) {
    return report.targets().stream()
        .flatMap(target -> target.accounts().stream())
        .filter(account -> account.account().equals(masked))
        .findFirst()
        .orElseThrow();
  }

  private static JsonNode row(FakeErpNext erp, String type) {
    return erp.transactions().stream()
        .filter(doc -> doc.get("transaction_type").asString().equals(type))
        .findFirst()
        .orElseThrow();
  }

  /** The time stamp at the start of a line of the log, which can read like an amount. */
  private static final Pattern LOG_TIME =
      Pattern.compile("(?m)^\\d{4}-\\d{2}-\\d{2}T\\d{2}:\\d{2}:\\d{2}\\.\\d+(Z|[+-]\\d{2}:\\d{2})");

  private static void assertNothingOfQonto(String text) {
    assertThat(LOG_TIME.matcher(text).replaceAll("")).doesNotContain(QONTO_VALUES);
  }

  @Test
  @Order(1)
  void startsWithoutHibiscusServerAndTheBackfillDeliversEachOrganizationToItsOwnCompany()
      throws Exception {
    RunReport report = awaitRun(Optional.empty());

    assertThat(report.sources())
        .extracting(SourceReport::name, SourceReport::accounts, SourceReport::error)
        .containsExactly(
            Tuple.tuple("qonto-company-a", 2, null), Tuple.tuple("qonto-company-b", 1, null));
    assertThat(erpA.transactions()).hasSize(2);
    assertThat(erpB.transactions()).hasSize(1);
    assertThat(erpA.transactions())
        .allSatisfy(doc -> {
          assertThat(doc.get("bank_account").asString()).isEqualTo("Qonto - A");
          assertThat(doc.get("transaction_id").asString()).matches("b1-p-[0-9a-f]{32}-1");
        });
    assertThat(account(report, "DE17…0001"))
        .extracting(
            AccountReport::found,
            AccountReport::delivered,
            AccountReport::pending,
            AccountReport::failed,
            AccountReport::error)
        .containsExactly(3, 2, 1, 0, null);
    assertThat(account(report, "DE87…0002").delivered()).isEqualTo(1);
    assertThat(report.unmapped())
        .containsExactly(
            new UnmappedAccount("DE33…0004", AccountKey.Kind.IBAN, "qonto-company-a", "2", 1));
    assertThat(report.successful()).isTrue();
  }

  @Test
  @Order(2)
  void creditAndDebitRowsCarryTheirSignsDatesPartiesAndReferences() {
    JsonNode credit = row(erpA, "income");
    JsonNode debit = row(erpA, "transfer");

    assertThat(credit.get("deposit").decimalValue()).isEqualByComparingTo("1234.56");
    assertThat(credit.get("withdrawal").decimalValue()).isZero();
    assertThat(credit.get("currency").asString()).isEqualTo("EUR");
    assertThat(credit.get("date").asString())
        .isEqualTo(LocalDate.ofInstant(Instant.parse(at(20)), BERLIN).toString());
    assertThat(credit.get("description").asString())
        .isEqualTo("Example invoice 0001\nExample note 0001\nincome");
    assertThat(credit.get("reference_number").asString()).isEqualTo("example-gmbh-1234-0001");
    assertThat(credit.get("bank_party_name").asString()).isEqualTo("Example Customer 0001");
    assertThat(credit.get("bank_party_iban").asString()).isEqualTo("DE60123456780000000003");
    assertThat(debit.get("withdrawal").decimalValue()).isEqualByComparingTo("43.21");
    assertThat(debit.get("deposit").decimalValue()).isZero();
    assertThat(row(erpB, "income").get("deposit").decimalValue()).isEqualByComparingTo("77.00");
  }

  @Test
  @Order(3)
  void aSecondRunDeliversNothingAndHealthAndLogShowNothingOfQontoButCountsAndMaskedIbans(
      CapturedOutput output) throws Exception {
    RunReport report = run();
    HttpResponse<String> health = call("GET", "/actuator/health");

    assertThat(report.targets().stream().flatMap(target -> target.accounts().stream()))
        .allSatisfy(account -> assertThat(account.delivered()).isZero());
    assertThat(report.from()).isEqualTo(LocalDate.ofInstant(NOW, BERLIN).minusDays(14));
    assertThat(account(report, "DE17…0001").existing()).isEqualTo(1);
    assertThat(account(report, "DE17…0001").pending()).isEqualTo(1);
    assertThat(erpA.transactions()).hasSize(2);
    assertThat(health.statusCode()).isEqualTo(200);
    JsonNode run =
        JsonMapper.builder()
            .build()
            .readTree(health.body())
            .at("/components/delivery/details/lastRun");
    assertThat(run.at("/sources/0/name").asString()).isEqualTo("qonto-company-a");
    assertThat(run.at("/sources/1/name").asString()).isEqualTo("qonto-company-b");
    assertThat(health.body()).contains("DE17…0001", "DE87…0002");
    assertThat(output.getAll()).contains("DE17…0001", "source qonto-company-b: 1 account(s)");
    assertNothingOfQonto(health.body());
    assertNothingOfQonto(output.getAll());
    assertNothingOfQonto(report.toString());
  }

  @Test
  @Order(4)
  void aPendingTransactionIsDeliveredOnceQontoCompletesIt() throws Exception {
    pendingRow.status("completed", at(0)).time("settled_at", NOW.minusSeconds(60).toString());

    RunReport report = run();

    assertThat(account(report, "DE17…0001").delivered()).isEqualTo(1);
    assertThat(account(report, "DE17…0001").pending()).isZero();
    assertThat(erpA.transactions()).hasSize(3);
  }

  @Test
  @Order(5)
  void anOrganizationThatRefusesItsKeyFailsOnlyItsOwnAccountAndIsReadAgainAfterwards(
      CapturedOutput output) throws Exception {
    qontoB.transaction(ACCOUNT_B, T6, at(1), 100, "credit");
    qontoA.transaction(ACCOUNT_A, T7, at(1), 200, "credit");
    qontoB.answerOnce(
        Response.json(
            403,
            "{\"errors\":[{\"code\":\"forbidden\",\"detail\":\"Example GmbH has insufficient"
                + " permissions\"}]}"));

    RunReport refused = run();
    HttpResponse<String> health = call("GET", "/actuator/health");
    RunReport read = run();

    assertThat(refused.sources())
        .extracting(SourceReport::name, SourceReport::accounts, SourceReport::error)
        .containsExactly(
            Tuple.tuple("qonto-company-a", 2, null),
            Tuple.tuple(
                "qonto-company-b",
                0,
                "Qonto for organization company-b refused the request (HTTP 403)"));
    assertThat(refused.successful()).isFalse();
    assertThat(account(refused, "DE87…0002").error())
        .isEqualTo("the source qonto-company-b could not be read in this run");
    assertThat(account(refused, "DE17…0001").error()).isNull();
    assertThat(account(refused, "DE17…0001").delivered()).isEqualTo(1);
    assertThat(health.body())
        .contains("Qonto for organization company-b refused the request (HTTP 403)");
    assertThat(read.successful()).isTrue();
    assertThat(account(read, "DE87…0002").delivered()).isEqualTo(1);
    assertThat(erpB.transactions()).hasSize(2);
    assertNothingOfQonto(output.getAll());
    assertNothingOfQonto(health.body());
  }

  @Test
  @Order(6)
  void aReversedTransactionIsOnlyCountedAndLeavesItsAccountSuccessful(CapturedOutput output)
      throws Exception {
    qontoB
        .transaction(ACCOUNT_B, "df346899-3595-421a-8b26-00000000000a", at(4), 900, "debit")
        .status("reversed", at(0));

    RunReport report = run();

    assertThat(account(report, "DE87…0002").error()).isNull();
    assertThat(account(report, "DE87…0002").failed()).isZero();
    assertThat(account(report, "DE87…0002").details().releases()).isEqualTo(1);
    assertThat(report.successful()).isTrue();
    assertThat(erpB.transactions()).hasSize(2);
    assertNothingOfQonto(output.getAll());
  }

  @Test
  @Order(7)
  void aBreakInTheBalancesMakesTheRunUnsuccessfulAndTheTransactionsStillArrive(
      CapturedOutput output) throws Exception {
    qontoB
        .transaction(ACCOUNT_B, "df346899-3595-421a-8b26-00000000000b", at(3), 4200, "credit")
        .field("settled_balance_cents", 1L);

    RunReport report = run();
    HttpResponse<String> health = call("GET", "/actuator/health");

    assertThat(account(report, "DE87…0002").error()).isNull();
    assertThat(account(report, "DE87…0002").details().balance())
        .isEqualTo(SourceDetails.Balance.DIFFERS);
    assertThat(account(report, "DE17…0001").successful()).isTrue();
    assertThat(report.successful()).isFalse();
    assertThat(erpB.transactions()).hasSize(3);
    assertThat(output.getAll()).contains("balance differs");
    assertNothingOfQonto(output.getAll());
    assertNothingOfQonto(health.body());
  }
}
