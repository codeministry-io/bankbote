package com.encircle360.oss.bankbote;

import static org.assertj.core.api.Assertions.assertThat;

import com.encircle360.oss.bankbote.delivery.AccountReport;
import com.encircle360.oss.bankbote.delivery.RunCoordinator;
import com.encircle360.oss.bankbote.delivery.RunReport;
import com.encircle360.oss.bankbote.delivery.StatementReport;
import com.encircle360.oss.bankbote.statements.UnmappedDirectory;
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
 * The whole service with statements switched on: a statements directory laid out as Hibiscus stores
 * it, a fake Hibiscus Server and one fake ERPNext that lets the service user attach files to one
 * bank account and not to the other.
 */
@SpringBootTest(webEnvironment = WebEnvironment.RANDOM_PORT)
@ExtendWith(OutputCaptureExtension.class)
@TestMethodOrder(MethodOrderer.OrderAnnotation.class)
class BankboteStatementsServiceTest {

  static final String A1 = "DE17123456780000000001";
  static final String A2 = "DE87123456780000000002";
  static final String UNMAPPED = "DE06123456780000000005";
  static final String MASTER_PASSWORD = "master-password-of-the-test";

  @TempDir static Path dir;
  static FakeHibiscus hibiscus;
  static FakeErpNext erp;

  @Autowired RunCoordinator coordinator;
  @LocalServerPort int port;

  @DynamicPropertySource
  static void properties(DynamicPropertyRegistry registry) throws IOException {
    String yesterday = LocalDate.now(ZoneId.of("Europe/Berlin")).minusDays(1).toString();
    hibiscus =
        new FakeHibiscus(dir, MASTER_PASSWORD)
            .account("1", A1)
            .account("2", A2)
            .account("5", UNMAPPED)
            .booked("1", "101", yesterday, "-12.0")
            .booked("2", "201", yesterday, "20.0");
    erp =
        new FakeErpNext("key-a", "secret-a")
            .bankAccount("Main - A", A1, true)
            .bankAccount("Savings - A", A2, true)
            .refuseAttachmentsTo("Savings - A");
    Path statements = Files.createDirectory(dir.resolve("kontoauszuege"));
    statement(statements, A1 + "/2026/2026-010.pdf", "%PDF-1.4 Kontoauszug 10");
    statement(statements, A1 + "/2026/2026-011.pdf", "%PDF-1.4 Kontoauszug 11");
    statement(statements, A1 + "/2026/notes.txt", "keine PDF-Datei");
    statement(statements, A2 + "/2026/2026-010.pdf", "%PDF-1.4 Kontoauszug 10 Tagesgeld");
    statement(statements, UNMAPPED + "/2026/2026-001.pdf", "%PDF-1.4 fremd");
    registry.add("bankbote.hibiscus.url", () -> hibiscus.server().uri().toString());
    registry.add("bankbote.hibiscus.certificate", () -> hibiscus.certificate().toString());
    registry.add(
        "bankbote.hibiscus.password-file", () -> write("master-password", MASTER_PASSWORD));
    registry.add("bankbote.schedule", () -> "-");
    registry.add("bankbote.notify-delay", () -> "100ms");
    registry.add("bankbote.targets[0].name", () -> "company-a");
    registry.add("bankbote.targets[0].url", () -> erp.server().uri().toString());
    registry.add("bankbote.targets[0].allow-plain-http", () -> "true");
    registry.add("bankbote.targets[0].api-key-file", () -> write("a.key", "key-a"));
    registry.add("bankbote.targets[0].api-secret-file", () -> write("a.secret", "secret-a"));
    registry.add("bankbote.accounts[0].iban", () -> A1);
    registry.add("bankbote.accounts[0].target", () -> "company-a");
    registry.add("bankbote.accounts[1].iban", () -> A2);
    registry.add("bankbote.accounts[1].target", () -> "company-a");
    registry.add("bankbote.statements.directory", statements::toString);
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
  void theFirstRunDeliversTheTransactionsAndAttachesTheStatementsWhereERPNextLetsIt()
      throws Exception {
    RunReport report = awaitRun(Optional.empty());

    List<AccountReport> accounts = report.targets().getFirst().accounts();
    assertThat(accounts.get(0).delivered()).isEqualTo(1);
    assertThat(accounts.get(0).statements()).isEqualTo(new StatementReport(2, 2, 0, 1, 0, null));
    assertThat(accounts.get(1).delivered()).isEqualTo(1);
    assertThat(accounts.get(1).statements().failed()).isEqualTo(1);
    assertThat(report.unmappedStatements()).containsExactly(new UnmappedDirectory("DE06…0005", 1));
    assertThat(report.successful()).isFalse();
    assertThat(report.transactionsSuccessful()).isTrue();
    assertThat(erp.transactions()).hasSize(2);
    assertThat(erp.attachments())
        .extracting(doc -> doc.get("file_name").asString())
        .containsExactly(A1 + "_2026-010.pdf", A1 + "_2026-011.pdf");
    assertThat(erp.attachments())
        .allSatisfy(doc -> {
          assertThat(doc.get("attached_to_name").asString()).isEqualTo("Main - A");
          assertThat(doc.get("is_private").asInt()).isEqualTo(1);
          assertThat(doc.get("folder").asString()).isEqualTo("Home/Kontoauszüge");
        });
  }

  @Test
  @Order(2)
  void theHealthEndpointShowsTheStatementsWithoutNamesOrContent() throws Exception {
    HttpResponse<String> response = call("GET", "/actuator/health");

    JsonNode run =
        JsonMapper.builder()
            .build()
            .readTree(response.body())
            .at("/components/delivery/details/lastRun");
    assertThat(run.at("/targets/0/accounts/0/statements/delivered").asInt()).isEqualTo(2);
    assertThat(run.at("/targets/0/accounts/0/statements/skipped").asInt()).isEqualTo(1);
    assertThat(run.at("/targets/0/accounts/1/statements/error").asString())
        .contains("needs write access to this Bank Account");
    assertThat(run.at("/unmappedStatements/0/iban").asString()).isEqualTo("DE06…0005");
    assertThat(response.body())
        .doesNotContain(A1, A2, UNMAPPED, "2026-010", "Kontoauszug", "notes", "kontoauszuege");
  }

  @Test
  @Order(3)
  void aSecondRunAttachesNothingTwiceAndTheLogNamesNoFileAndNoFullIban(CapturedOutput output)
      throws Exception {
    Optional<RunReport> before = coordinator.lastReport();

    call("POST", "/run");
    RunReport report = awaitRun(before);

    assertThat(report.targets().getFirst().accounts().getFirst().statements())
        .isEqualTo(new StatementReport(2, 0, 2, 1, 0, null));
    assertThat(erp.attachments()).hasSize(2);
    assertThat(output.getAll())
        .contains("statements: found 2, delivered 0, existing 2, skipped 1, failed 0")
        .contains("the statements of account DE06…0005 are mapped to no target")
        .doesNotContain(
            A1, A2, UNMAPPED, "2026-010", "Kontoauszug", "notes", "kontoauszuege", MASTER_PASSWORD);
  }
}
