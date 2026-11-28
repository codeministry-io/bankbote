package com.encircle360.oss.bankbote;

import static org.assertj.core.api.Assertions.assertThat;

import com.encircle360.oss.bankbote.delivery.RunCoordinator;
import com.encircle360.oss.bankbote.delivery.RunReport;
import com.encircle360.oss.bankbote.delivery.StatementReport;
import com.encircle360.oss.bankbote.delivery.TargetReport;
import com.encircle360.oss.bankbote.testing.FakeErpNext;
import com.encircle360.oss.bankbote.testing.FakeHibiscus;
import java.io.IOException;
import java.io.UncheckedIOException;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.attribute.FileTime;
import java.time.Duration;
import java.time.Instant;
import java.time.LocalDate;
import java.time.ZoneId;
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
 * The whole service with statements in both modes: company A has the Bankbote app and gets Bank
 * Statements, company B attaches them, company C is set to documents but has no app.
 */
@SpringBootTest(webEnvironment = WebEnvironment.RANDOM_PORT)
@ExtendWith(OutputCaptureExtension.class)
@TestMethodOrder(MethodOrderer.OrderAnnotation.class)
class BankboteStatementDocumentsServiceTest {

  static final String A1 = "DE17123456780000000001";
  static final String B1 = "DE60123456780000000003";
  static final String C1 = "DE87123456780000000002";
  static final String MASTER_PASSWORD = "master-password-of-the-test";

  @TempDir static Path dir;
  static FakeHibiscus hibiscus;
  static FakeErpNext a;
  static FakeErpNext b;
  static FakeErpNext c;

  @Autowired RunCoordinator coordinator;
  @LocalServerPort int port;

  @DynamicPropertySource
  static void properties(DynamicPropertyRegistry registry) throws IOException {
    String yesterday = LocalDate.now(ZoneId.of("Europe/Berlin")).minusDays(1).toString();
    hibiscus =
        new FakeHibiscus(dir, MASTER_PASSWORD)
            .account("1", A1)
            .account("2", B1)
            .account("3", C1)
            .booked("1", "101", yesterday, "-12.0")
            .booked("3", "301", yesterday, "30.0");
    a = new FakeErpNext("key-a", "secret-a").withApp().bankAccount("Girokonto - A", A1, true);
    b = new FakeErpNext("key-b", "secret-b").bankAccount("Girokonto - B", B1, true);
    c = new FakeErpNext("key-c", "secret-c").bankAccount("Girokonto - C", C1, true);
    Path statements = Files.createDirectory(dir.resolve("kontoauszuege"));
    statement(statements, A1 + "/2026/2026-010.pdf", "%PDF-1.4 Kontoauszug 10");
    statement(statements, A1 + "/2026/2026-011.pdf", "%PDF-1.4 Kontoauszug 11");
    statement(statements, B1 + "/2026/2026-003.pdf", "%PDF-1.4 Kontoauszug B");
    statement(statements, C1 + "/2026/2026-004.pdf", "%PDF-1.4 Kontoauszug C");
    registry.add("bankbote.hibiscus.url", () -> hibiscus.server().uri().toString());
    registry.add("bankbote.hibiscus.certificate", () -> hibiscus.certificate().toString());
    registry.add(
        "bankbote.hibiscus.password-file", () -> write("master-password", MASTER_PASSWORD));
    registry.add("bankbote.schedule", () -> "-");
    registry.add("bankbote.notify-delay", () -> "100ms");
    target(registry, 0, "company-a", a, "key-a", "secret-a", "document");
    target(registry, 1, "company-b", b, "key-b", "secret-b", null);
    target(registry, 2, "company-c", c, "key-c", "secret-c", "Document");
    registry.add("bankbote.accounts[0].iban", () -> A1);
    registry.add("bankbote.accounts[0].target", () -> "company-a");
    registry.add("bankbote.accounts[1].iban", () -> B1);
    registry.add("bankbote.accounts[1].target", () -> "company-b");
    registry.add("bankbote.accounts[2].iban", () -> C1);
    registry.add("bankbote.accounts[2].target", () -> "company-c");
    registry.add("bankbote.statements.directory", statements::toString);
  }

  private static void target(
      DynamicPropertyRegistry registry,
      int index,
      String name,
      FakeErpNext erp,
      String key,
      String secret,
      String mode) {
    String prefix = "bankbote.targets[" + index + "].";
    registry.add(prefix + "name", () -> name);
    registry.add(prefix + "url", () -> erp.server().uri().toString());
    registry.add(prefix + "allow-plain-http", () -> "true");
    registry.add(prefix + "api-key-file", () -> write(name + ".key", key));
    registry.add(prefix + "api-secret-file", () -> write(name + ".secret", secret));
    if (mode != null) {
      registry.add(prefix + "statement-mode", () -> mode);
    }
  }

  private static void statement(Path root, String path, String content) throws IOException {
    Path file = root.resolve(path);
    Files.createDirectories(file.getParent());
    Files.writeString(file, content);
    Files.setLastModifiedTime(file, FileTime.from(Instant.now().minusSeconds(600)));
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
    a.close();
    b.close();
    c.close();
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

  private static StatementReport statements(RunReport report, int target) {
    return report.targets().get(target).accounts().getFirst().statements();
  }

  @Test
  @Order(1)
  void theFirstRunDeliversDocumentsWhereTheAppIsAttachmentsWhereNotAskedAndNothingElse()
      throws Exception {
    RunReport report = awaitRun(Optional.empty());

    assertThat(report.targets())
        .extracting(TargetReport::statementMode)
        .containsExactly("document", "attachment", "document");
    assertThat(statements(report, 0)).isEqualTo(new StatementReport(2, 2, 0, 0, 0, null));
    assertThat(statements(report, 1)).isEqualTo(new StatementReport(1, 1, 0, 0, 0, null));
    assertThat(statements(report, 2).failed()).isEqualTo(1);
    assertThat(statements(report, 2).error()).contains("has no Bankbote app");
    assertThat(report.transactionsSuccessful()).isTrue();
    assertThat(a.bankStatements())
        .extracting(doc -> doc.get("statement_number").asInt())
        .containsExactly(10, 11);
    assertThat(a.attachments()).isEmpty();
    assertThat(b.attachments()).hasSize(1);
    assertThat(b.bankStatements()).isEmpty();
    assertThat(c.attachments()).isEmpty();
    assertThat(c.transactions()).hasSize(1);
  }

  @Test
  @Order(2)
  void theHealthEndpointShowsTheModeOfEachTargetWithoutNamesOrContent() throws Exception {
    HttpResponse<String> response = call("GET", "/actuator/health");

    JsonNode run =
        JsonMapper.builder()
            .build()
            .readTree(response.body())
            .at("/components/delivery/details/lastRun");
    assertThat(run.at("/targets/0/statementMode").asString()).isEqualTo("document");
    assertThat(run.at("/targets/1/statementMode").asString()).isEqualTo("attachment");
    assertThat(run.at("/targets/2/accounts/0/statements/error").asString())
        .contains("install the app there or use the statement mode attachment");
    assertThat(response.body())
        .doesNotContain(
            A1, B1, C1, "2026-010", "2026/", "Kontoauszug", "kontoauszuege", "Girokonto");
    assertThat(a.bankStatements())
        .allSatisfy(doc -> assertThat(response.body()).doesNotContain(doc.get("name").asString()));
  }

  @Test
  @Order(3)
  void aSecondRunDeliversNothingTwiceAndTheLogNamesNoFileAndNoFullIban(CapturedOutput output)
      throws Exception {
    Optional<RunReport> before = coordinator.lastReport();

    call("POST", "/run");
    RunReport report = awaitRun(before);

    assertThat(statements(report, 0)).isEqualTo(new StatementReport(2, 0, 2, 0, 0, null));
    assertThat(statements(report, 1)).isEqualTo(new StatementReport(1, 0, 1, 0, 0, null));
    assertThat(a.bankStatements()).hasSize(2);
    assertThat(output.getAll())
        .contains("statements as documents: found 2, delivered 0, existing 2, skipped 0, failed 0")
        .contains("statements: found 1, delivered 0, existing 1, skipped 0, failed 0")
        .doesNotContain(
            A1,
            B1,
            C1,
            "2026-010",
            "2026/",
            "Kontoauszug",
            "kontoauszuege",
            "Girokonto",
            "secret-a",
            MASTER_PASSWORD);
    assertThat(a.bankStatements())
        .allSatisfy(doc -> assertThat(output.getAll()).doesNotContain(doc.get("name").asString()));
  }
}
