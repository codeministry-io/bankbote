package com.encircle360.oss.bankbote;

import static org.assertj.core.api.Assertions.assertThat;

import com.encircle360.oss.bankbote.account.Iban;
import com.encircle360.oss.bankbote.delivery.Delivery;
import com.encircle360.oss.bankbote.delivery.RunCoordinator;
import com.encircle360.oss.bankbote.delivery.RunReport;
import com.encircle360.oss.bankbote.delivery.SourceReport;
import com.encircle360.oss.bankbote.testing.FakeErpNext;
import com.encircle360.oss.bankbote.testing.FakeHibiscus;
import com.encircle360.oss.bankbote.testing.FakeSource;
import java.io.IOException;
import java.io.UncheckedIOException;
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
 * The whole service with two sources, a fake Hibiscus Server and a second source in memory, each
 * with an account of its own company: both are delivered, and a second source that cannot be read
 * fails only its own account, without anything secret or personal in log or health.
 */
@SpringBootTest(webEnvironment = WebEnvironment.RANDOM_PORT)
@ExtendWith(OutputCaptureExtension.class)
@TestMethodOrder(MethodOrderer.OrderAnnotation.class)
class BankboteSeveralSourcesServiceTest {

  static final String A1 = "DE17123456780000000001";
  static final String D1 = "DE76123456780000000006";
  static final String MASTER_PASSWORD = "master-password-of-the-test";
  static final String TODAY = LocalDate.now(ZoneId.of("Europe/Berlin")).toString();

  @TempDir static Path dir;
  static FakeHibiscus hibiscus;
  static final FakeSource SECOND =
      new FakeSource()
          .holdingOnly(Iban.parse(D1))
          .account("9", D1)
          .booked("9", "901", TODAY, "-90.00");
  static FakeErpNext erpA;
  static FakeErpNext erpB;

  @Autowired RunCoordinator coordinator;
  @LocalServerPort int port;

  @TestConfiguration
  static class SecondSource {
    @Bean
    Delivery.Source second() {
      return new Delivery.Source("second", SECOND);
    }
  }

  @DynamicPropertySource
  static void properties(DynamicPropertyRegistry registry) throws IOException {
    hibiscus =
        new FakeHibiscus(dir, MASTER_PASSWORD).account("1", A1).booked("1", "101", TODAY, "10.0");
    erpA = new FakeErpNext("key-a", "secret-a").bankAccount("Main - A", A1, true);
    erpB = new FakeErpNext("key-b", "secret-b").bankAccount("Main - B", D1, true);
    registry.add("bankbote.hibiscus.url", () -> hibiscus.server().uri().toString());
    registry.add("bankbote.hibiscus.certificate", () -> hibiscus.certificate().toString());
    registry.add(
        "bankbote.hibiscus.password-file", () -> write("master-password", MASTER_PASSWORD));
    registry.add("bankbote.schedule", () -> "-");
    registry.add("bankbote.notify-delay", () -> "100ms");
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
    registry.add("bankbote.accounts[1].iban", () -> D1);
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
    hibiscus.close();
    erpA.close();
    erpB.close();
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

  private HttpResponse<String> call(String method, String path) throws Exception {
    try (HttpClient client = HttpClient.newHttpClient()) {
      return client.send(
          HttpRequest.newBuilder(URI.create("http://127.0.0.1:" + port + path))
              .method(method, HttpRequest.BodyPublishers.noBody())
              .build(),
          HttpResponse.BodyHandlers.ofString());
    }
  }

  private static List<String> purposes(FakeErpNext erp) {
    return erp.transactions().stream().map(doc -> doc.get("description").asString()).toList();
  }

  @Test
  @Order(1)
  void theRunAtStartDeliversTheAccountsOfBothSourcesEachToItsOwnCompany() throws Exception {
    RunReport report = awaitRun(Optional.empty());

    assertThat(purposes(erpA)).containsExactly("SVWZ+Invoice 101");
    assertThat(purposes(erpB)).containsExactly("Invoice 901");
    assertThat(report.sources())
        .containsExactly(
            new SourceReport("hibiscus", 1, null), new SourceReport("second", 1, null));
    assertThat(report.successful()).isTrue();
  }

  @Test
  @Order(2)
  void aSecondSourceThatCannotBeReadFailsOnlyItsAccountWithoutSecretsInLogOrHealth(
      CapturedOutput output) throws Exception {
    hibiscus.booked("1", "102", TODAY, "11.0");
    SECOND.booked("9", "902", TODAY, "-91.00");
    SECOND.failingAccounts("the second source cannot be reached: ConnectException");
    Optional<RunReport> before = coordinator.lastReport();

    assertThat(call("POST", "/run").statusCode()).isEqualTo(202);
    RunReport report = awaitRun(before);
    RunReport retried = awaitRun(Optional.of(report));
    HttpResponse<String> health = call("GET", "/actuator/health");

    assertThat(purposes(erpA)).containsExactlyInAnyOrder("SVWZ+Invoice 101", "SVWZ+Invoice 102");
    assertThat(purposes(erpB)).containsExactly("Invoice 901");
    assertThat(report.sourceError())
        .isEqualTo("second: the second source cannot be reached: ConnectException");
    assertThat(retried.sourceError()).isEqualTo(report.sourceError());
    assertThat(health.statusCode()).isEqualTo(503);
    JsonNode run =
        JsonMapper.builder()
            .build()
            .readTree(health.body())
            .at("/components/delivery/details/lastRun");
    assertThat(run.at("/sources/0/name").asString()).isEqualTo("hibiscus");
    assertThat(run.at("/sources/0/successful").asBoolean()).isTrue();
    assertThat(run.at("/sources/1/name").asString()).isEqualTo("second");
    assertThat(run.at("/sources/1/error").asString())
        .isEqualTo("the second source cannot be reached: ConnectException");
    assertThat(run.at("/targets/0/accounts/0/iban").asString()).isEqualTo("DE17…0001");
    assertThat(report.targets().getFirst().accounts().getFirst().delivered()).isEqualTo(1);
    assertThat(run.at("/targets/0/accounts/0/existing").asInt()).isEqualTo(2);
    assertThat(run.at("/targets/1/accounts/0/iban").asString()).isEqualTo("DE76…0006");
    assertThat(run.at("/targets/1/accounts/0/error").asString())
        .isEqualTo("the source second could not be read in this run");
    assertThat(output.getAll())
        .contains("source hibiscus: 1 account(s)")
        .contains("source second cannot be read: the second source cannot be reached")
        .contains("target company-b account DE76…0006")
        .doesNotContain(
            MASTER_PASSWORD, "secret-a", "secret-b", A1, D1, "Invoice", "Example Customer");
    assertThat(health.body())
        .doesNotContain(
            MASTER_PASSWORD,
            "secret-a",
            "secret-b",
            "key-a",
            A1,
            D1,
            "Invoice",
            "Example Customer");

    SECOND.failingAccounts(null);
    assertThat(call("POST", "/run").statusCode()).isEqualTo(202);
    RunReport repeated = awaitRun(Optional.of(retried));

    assertThat(repeated.successful()).isTrue();
    assertThat(purposes(erpB)).containsExactlyInAnyOrder("Invoice 901", "Invoice 902");
  }
}
