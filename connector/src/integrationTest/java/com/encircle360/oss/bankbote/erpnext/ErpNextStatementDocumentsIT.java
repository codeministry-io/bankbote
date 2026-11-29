package com.encircle360.oss.bankbote.erpnext;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import com.encircle360.oss.bankbote.account.Iban;
import com.encircle360.oss.bankbote.delivery.Delivery;
import com.encircle360.oss.bankbote.delivery.Route;
import com.encircle360.oss.bankbote.delivery.RunReport;
import com.encircle360.oss.bankbote.delivery.StatementMode;
import com.encircle360.oss.bankbote.delivery.StatementReport;
import com.encircle360.oss.bankbote.erpnext.ErpNextException.Kind;
import com.encircle360.oss.bankbote.integration.ErpNextFixtures;
import com.encircle360.oss.bankbote.integration.ErpNextFixtures.ApiKey;
import com.encircle360.oss.bankbote.integration.ErpNextServer;
import com.encircle360.oss.bankbote.integration.FrappeAdmin;
import com.encircle360.oss.bankbote.integration.Pdfs;
import com.encircle360.oss.bankbote.integration.ServerLogOnFailure;
import com.encircle360.oss.bankbote.secret.Secret;
import com.encircle360.oss.bankbote.source.SourceAccount;
import com.encircle360.oss.bankbote.source.SourceEntries;
import com.encircle360.oss.bankbote.source.SourceTransaction;
import com.encircle360.oss.bankbote.source.StructuredData;
import com.encircle360.oss.bankbote.source.TransactionSource;
import com.encircle360.oss.bankbote.statements.StatementDirectory;
import com.encircle360.oss.bankbote.statements.StatementNumber;
import com.encircle360.oss.bankbote.testing.FakeErpNext;
import com.encircle360.oss.bankbote.testing.FakeSource;
import com.encircle360.oss.bankbote.tls.TlsContexts;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.UncheckedIOException;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.attribute.FileTime;
import java.time.Clock;
import java.time.Duration;
import java.time.Instant;
import java.time.LocalDate;
import java.time.ZoneId;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import java.util.concurrent.Callable;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import org.junit.jupiter.api.AfterAll;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.MethodOrderer;
import org.junit.jupiter.api.Order;
import org.junit.jupiter.api.Tag;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.TestMethodOrder;
import org.junit.jupiter.api.extension.RegisterExtension;
import org.junit.jupiter.api.io.TempDir;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

/**
 * Statements as Bank Statements of the Bankbote app of this checkout in a real ERPNext 16: that the
 * role of the app alone suffices, who reads them, how the API answers, and that a delivery is
 * idempotent by content per Bank Account. The tests build on each other and run in order.
 */
@Tag("erpnext")
@TestMethodOrder(MethodOrderer.OrderAnnotation.class)
class ErpNextStatementDocumentsIT {

  static final String A1 = "DE17123456780000000001";
  static final String A2 = "DE87123456780000000002";
  static final String B1 = "DE60123456780000000003";
  static final String C1 = "DE33123456780000000004";
  static final String SERVICE_USER = "bankbote@example.com";
  static final String ROLE = "Bankbote";
  static final String DOCTYPE = "Bank Statement";
  private static final JsonMapper JSON = JsonMapper.builder().build();
  private static final Clock CLOCK = Clock.system(ZoneId.of("Europe/Berlin"));
  private static final Pattern VERSION = Pattern.compile("__version__ = \"([^\"]+)\"");

  @TempDir static Path dir;
  static ErpNextServer server;
  static FrappeAdmin admin;
  static ErpNextFixtures fixtures;
  static ApiKey key;
  static ApiKey accountant;
  static String accountA1;
  static String accountA2;
  static String accountB1;
  static String supplierAccount;
  static Path root;
  static Delivery delivery;

  @RegisterExtension
  static final ServerLogOnFailure LOG_ON_FAILURE = new ServerLogOnFailure(() -> server);

  @BeforeAll
  static void start() throws IOException {
    server = ErpNextServer.startWithApp(Files.createDirectory(dir.resolve("secrets")));
    admin = server.admin();
    fixtures = new ErpNextFixtures(admin);
    fixtures.setUp("Beispiel GmbH", "BG");
    fixtures.company("Zweite GmbH", "ZG");
    fixtures.bank("Beispielbank");
    accountA1 = fixtures.bankAccount("Beispiel GmbH", "BG", "Girokonto", "Beispielbank", A1, true);
    accountA2 = fixtures.bankAccount("Beispiel GmbH", "BG", "Tagesgeld", "Beispielbank", A2, true);
    accountB1 =
        fixtures.bankAccount("Zweite GmbH", "ZG", "Geschäftskonto", "Beispielbank", B1, true);
    supplierAccount =
        fixtures.bankAccount("Beispiel GmbH", "BG", "Lieferantenkonto", "Beispielbank", C1, false);
    // The role comes with the app; the service user gets it alone and no share of anything.
    key = fixtures.user(SERVICE_USER, "Bankbote", ROLE);
    accountant = fixtures.user("buchhaltung@example.com", "Buchhaltung", "Accounts User");
    root = Files.createDirectory(dir.resolve("kontoauszuege"));
    delivery =
        new Delivery(
            noTransactions(),
            List.of(new Route(Iban.parse(A1), "company-a"), new Route(Iban.parse(A2), "company-a")),
            List.of(client(key)),
            CLOCK,
            new Delivery.Statements(
                new StatementDirectory(root, 20L * 1024 * 1024, List.of("pdf"), CLOCK),
                "Home/Kontoauszüge",
                Map.of("company-a", StatementMode.DOCUMENT)));
  }

  @AfterAll
  static void stop() {
    if (server != null) {
      server.close();
    }
  }

  private static ErpNextClient client(ApiKey as) {
    try {
      Path keyFile = Files.createTempFile(dir, "api-key", "");
      Path secretFile = Files.createTempFile(dir, "api-secret", "");
      return new ErpNextClient(
          "company-a",
          server.url(),
          Secret.fromFile(Files.writeString(keyFile, as.key())),
          Secret.fromFile(Files.writeString(secretFile, as.secret())),
          TlsContexts.system(),
          Duration.ofSeconds(10),
          Duration.ofSeconds(120));
    } catch (IOException e) {
      throw new UncheckedIOException(e);
    }
  }

  private record Answer(int status, JsonNode body, byte[] bytes) {}

  private static Answer send(ApiKey as, String method, String path, String type, byte[] body)
      throws Exception {
    try (HttpClient http = HttpClient.newHttpClient()) {
      HttpRequest.Builder request =
          HttpRequest.newBuilder(server.url().resolve(path))
              .header("Authorization", "token " + as.key() + ":" + as.secret())
              .header("Accept", "application/json");
      if (body == null) {
        request.method(method, HttpRequest.BodyPublishers.noBody());
      } else {
        request
            .header("Content-Type", type)
            .method(method, HttpRequest.BodyPublishers.ofByteArray(body));
      }
      HttpResponse<byte[]> response =
          http.send(request.build(), HttpResponse.BodyHandlers.ofByteArray());
      JsonNode json;
      try {
        json = JSON.readTree(new String(response.body(), StandardCharsets.UTF_8));
      } catch (RuntimeException e) {
        json = JSON.createObjectNode();
      }
      return new Answer(response.statusCode(), json, response.body());
    }
  }

  /** {@code deliver_statement} with the given text parts and, unless null, a file. */
  private static Answer deliver(ApiKey as, Map<String, String> fields, String name, byte[] content)
      throws Exception {
    String boundary = "bankbote" + UUID.randomUUID();
    ByteArrayOutputStream out = new ByteArrayOutputStream();
    for (Map.Entry<String, String> field : fields.entrySet()) {
      out.writeBytes(
          ("--"
                  + boundary
                  + "\r\nContent-Disposition: form-data; name=\""
                  + field.getKey()
                  + "\"\r\n\r\n"
                  + field.getValue()
                  + "\r\n")
              .getBytes(StandardCharsets.UTF_8));
    }
    if (content != null) {
      out.writeBytes(
          ("--"
                  + boundary
                  + "\r\nContent-Disposition: form-data; name=\"file\"; filename=\""
                  + name
                  + "\"\r\nContent-Type: application/octet-stream\r\n\r\n")
              .getBytes(StandardCharsets.UTF_8));
      out.writeBytes(content);
      out.writeBytes("\r\n".getBytes(StandardCharsets.UTF_8));
    }
    out.writeBytes(("--" + boundary + "--\r\n").getBytes(StandardCharsets.UTF_8));
    return send(
        as,
        "POST",
        "/api/method/bankbote.api.deliver_statement",
        "multipart/form-data; boundary=" + boundary,
        out.toByteArray());
  }

  private static List<JsonNode> statementsOf(String bankAccount) {
    List<JsonNode> statements = new ArrayList<>();
    admin
        .call(
            "frappe.client.get_list",
            Map.of(
                "doctype",
                DOCTYPE,
                "filters",
                Map.of("bank_account", bankAccount),
                "fields",
                List.of(
                    "name",
                    "title",
                    "company",
                    "file",
                    "file_name",
                    "source_path",
                    "statement_year",
                    "statement_number",
                    "content_sha256",
                    "owner"),
                "order_by",
                "creation asc",
                "limit_page_length",
                0))
        .forEach(statements::add);
    return statements;
  }

  private static void statement(String path, byte[] content) throws IOException {
    Path file = root.resolve(path);
    Files.createDirectories(file.getParent());
    Files.write(file, content);
    Files.setLastModifiedTime(file, FileTime.from(Instant.now().minusSeconds(600)));
  }

  private static TransactionSource noTransactions() {
    return new TransactionSource() {
      @Override
      public List<SourceAccount> accounts() {
        return List.of(new SourceAccount("1", A1, "EUR"), new SourceAccount("2", A2, "EUR"));
      }

      @Override
      public SourceEntries transactions(SourceAccount account, LocalDate from) {
        return new SourceEntries(List.of(), List.of());
      }
    };
  }

  private static RunReport run() {
    return delivery.run(LocalDate.now(CLOCK).minusDays(14));
  }

  private static List<StatementReport> statements(RunReport report) {
    return report.targets().getFirst().accounts().stream().map(a -> a.statements()).toList();
  }

  @Test
  @Order(1)
  void thePingNamesTheAppItsVersionAndApiOneAndAnsweresOnlyGet() throws Exception {
    client(key).requireApp();

    Answer ping = send(key, "GET", "/api/method/bankbote.api.ping", null, null);
    String source =
        Files.readString(
            Path.of(System.getProperty(ErpNextServer.APP_PROPERTY), "bankbote", "__init__.py"));
    Matcher version = VERSION.matcher(source);
    assertThat(version.find()).isTrue();
    assertThat(ping.status()).isEqualTo(200);
    assertThat(ping.body().path("message").path("app").asString()).isEqualTo("bankbote");
    assertThat(ping.body().path("message").path("version").asString()).isEqualTo(version.group(1));
    assertThat(ping.body().path("message").path("api").isInt()).isTrue();
    assertThat(ping.body().path("message").path("api").asInt()).isEqualTo(1);
    // The fake of the unit tests names the same custom fields of Bank Transaction as the real app.
    List<String> fields = new ArrayList<>();
    ping.body()
        .path("message")
        .path("bank_transaction_fields")
        .forEach(f -> fields.add(f.asString()));
    assertThat(fields).isEqualTo(FakeErpNext.APP_FIELDS);
    assertThat(client(key).ping().bankTransactionFields()).isEqualTo(FakeErpNext.APP_FIELDS);
    assertThat(send(key, "POST", "/api/method/bankbote.api.ping", null, null).status())
        .isEqualTo(403);
  }

  @Test
  @Order(2)
  void theRoleOfTheAppAloneDeliversWithoutAShareAndWithoutAFolder() throws Exception {
    byte[] ten = Pdfs.page("Kontoauszug 2026-010");
    statement(A1 + "/2026/2026-010.pdf", ten);
    statement(A1 + "/2026/2026-011.pdf", Pdfs.page("Kontoauszug 2026-011"));
    statement(A1 + "/archiv/Auszug März.pdf", Pdfs.page("Auszug Maerz"));
    statement(A2 + "/2026/2026-010.pdf", ten);

    RunReport first = run();

    assertThat(statements(first))
        .containsExactly(
            new StatementReport(3, 3, 0, 0, 0, null), new StatementReport(1, 1, 0, 0, 0, null));
    assertThat(first.successful()).isTrue();
    List<JsonNode> inA1 = statementsOf(accountA1);
    assertThat(inA1)
        .extracting(
            s -> s.path("file_name").asString(),
            s -> s.path("source_path").asString(),
            s -> s.path("statement_year").asInt(),
            s -> s.path("statement_number").asInt())
        .containsExactlyInAnyOrder(
            org.assertj.core.groups.Tuple.tuple("2026-010.pdf", "2026/2026-010.pdf", 2026, 10),
            org.assertj.core.groups.Tuple.tuple("2026-011.pdf", "2026/2026-011.pdf", 2026, 11),
            org.assertj.core.groups.Tuple.tuple("Auszug März.pdf", "archiv/Auszug März.pdf", 0, 0));
    for (JsonNode statement : inA1) {
      assertThat(statement.path("name").asString()).matches("[a-z0-9]{10}");
      assertThat(statement.path("company").asString()).isEqualTo("Beispiel GmbH");
      assertThat(statement.path("owner").asString()).isEqualTo(SERVICE_USER);
      assertThat(statement.path("file").asString()).startsWith("/private/files/");
      assertThat(statement.path("content_sha256").asString()).matches("[0-9a-f]{64}");
    }
    assertThat(inA1)
        .filteredOn(s -> s.path("statement_number").asInt() == 10)
        .singleElement()
        .satisfies(s -> {
          assertThat(s.path("title").asString()).isEqualTo(accountA1 + " 2026/10");
          assertThat(s.path("content_sha256").asString()).isEqualTo(FakeErpNext.sha256(ten));
        });
    assertThat(inA1)
        .filteredOn(s -> s.path("statement_number").asInt() == 0)
        .singleElement()
        .satisfies(
            s -> assertThat(s.path("title").asString()).isEqualTo(accountA1 + " Auszug März.pdf"));
    assertThat(statementsOf(accountA2)).hasSize(1);
    // The file of each statement is private and attached to its statement in the field file.
    JsonNode file =
        admin
            .call(
                "frappe.client.get_list",
                Map.of(
                    "doctype",
                    "File",
                    "filters",
                    Map.of(
                        "attached_to_doctype",
                        DOCTYPE,
                        "attached_to_name",
                        inA1.getFirst().path("name").asString()),
                    "fields",
                    List.of("is_private", "attached_to_field", "file_url", "folder")))
            .get(0);
    assertThat(file.path("is_private").asInt()).isEqualTo(1);
    assertThat(file.path("attached_to_field").asString()).isEqualTo("file");
    // No share, no folder of the attachment mode.
    // Frappe shares the User document of every user with that user; nothing else is shared.
    List<String> shared = new ArrayList<>();
    admin
        .call(
            "frappe.client.get_list",
            Map.of(
                "doctype",
                "DocShare",
                "filters",
                Map.of("user", SERVICE_USER),
                "fields",
                List.of("share_doctype"),
                "limit_page_length",
                0))
        .forEach(share -> shared.add(share.path("share_doctype").asString()));
    assertThat(shared).containsExactly("User");
    assertThat(
            send(key, "GET", FrappeAdmin.resource("File", "Home/Kontoauszüge"), null, null)
                .status())
        .isEqualTo(404);
    // The role still cannot change a Bank Account.
    assertThat(
            send(
                    key,
                    "PUT",
                    FrappeAdmin.resource("Bank Account", accountA1),
                    "application/json",
                    JSON.writeValueAsBytes(Map.of("iban", C1)))
                .status())
        .isEqualTo(403);
  }

  @Test
  @Order(3)
  void anAccountsUserReadsTheStatementsAndTheirFilesAndChangesNothing() throws Exception {
    JsonNode statement = statementsOf(accountA1).getFirst();
    String name = statement.path("name").asString();

    assertThat(send(accountant, "GET", FrappeAdmin.resource(DOCTYPE), null, null).status())
        .isEqualTo(200);
    assertThat(send(accountant, "GET", FrappeAdmin.resource(DOCTYPE, name), null, null).status())
        .isEqualTo(200);
    Answer download = send(accountant, "GET", statement.path("file").asString(), null, null);
    assertThat(download.status()).isEqualTo(200);
    assertThat(FakeErpNext.sha256(download.bytes()))
        .isEqualTo(statement.path("content_sha256").asString());
    assertThat(
            deliver(accountant, Map.of("bank_account", accountA1), "2026-099.pdf", Pdfs.page("x"))
                .status())
        .isEqualTo(403);
    assertThat(
            send(
                    accountant,
                    "PUT",
                    FrappeAdmin.resource(DOCTYPE, name),
                    "application/json",
                    JSON.writeValueAsBytes(Map.of("statement_number", 12)))
                .status())
        .isEqualTo(403);
    assertThat(send(accountant, "DELETE", FrappeAdmin.resource(DOCTYPE, name), null, null).status())
        .isEqualTo(403);
    assertThatThrownBy(() ->
            client(accountant)
                .deliverStatement(accountA1, "2026-099.pdf", null, null, Pdfs.page("y")))
        .hasMessage(
            "ERPNext company-a refused a statement of the bank account (HTTP 403); the service user"
                + " needs the role Bankbote of the app and read access to this Bank Account");
  }

  @Test
  @Order(4)
  void aSecondRunDeliversNothing() {
    RunReport second = run();

    assertThat(statements(second))
        .containsExactly(
            new StatementReport(3, 0, 3, 0, 0, null), new StatementReport(1, 0, 1, 0, 0, null));
    assertThat(statementsOf(accountA1)).hasSize(3);
    assertThat(statementsOf(accountA2)).hasSize(1);
  }

  @Test
  @Order(5)
  void theSameFileOfTwoAccountsSurvivesTheDeletionOfOneAndOnlyThatOneComesAgain() throws Exception {
    String sha = FakeErpNext.sha256(Pdfs.page("Kontoauszug 2026-010"));
    JsonNode ofA1 =
        statementsOf(accountA1).stream()
            .filter(s -> s.path("content_sha256").asString().equals(sha))
            .findFirst()
            .orElseThrow();
    JsonNode ofA2 = statementsOf(accountA2).getFirst();
    assertThat(ofA2.path("content_sha256").asString()).isEqualTo(sha);
    assertThat(ofA2.path("name").asString()).isNotEqualTo(ofA1.path("name").asString());

    admin.call(
        "frappe.client.delete", Map.of("doctype", DOCTYPE, "name", ofA2.path("name").asString()));

    Answer download = send(accountant, "GET", ofA1.path("file").asString(), null, null);
    assertThat(download.status()).isEqualTo(200);
    assertThat(FakeErpNext.sha256(download.bytes())).isEqualTo(sha);
    RunReport third = run();
    assertThat(statements(third))
        .containsExactly(
            new StatementReport(3, 0, 3, 0, 0, null), new StatementReport(1, 1, 0, 0, 0, null));
    assertThat(statementsOf(accountA1)).hasSize(3);
    List<JsonNode> again = statementsOf(accountA2);
    assertThat(again).hasSize(1);
    assertThat(
            send(accountant, "GET", again.getFirst().path("file").asString(), null, null).status())
        .isEqualTo(200);
  }

  @Test
  @Order(6)
  void theApiAnswersAsTheConnectorExpects() throws Exception {
    ErpNextClient client = client(key);
    byte[] pdf = Pdfs.page("Kontoauszug 2026-020");

    DeliveredStatement created =
        client.deliverStatement(
            accountA1, "2026-020.pdf", "2026/2026-020.pdf", new StatementNumber(2026, 20), pdf);
    DeliveredStatement again =
        client.deliverStatement(accountA1, "copy.pdf", "copy.pdf", null, pdf);

    assertThat(created.created()).isTrue();
    assertThat(created.bankAccount()).isEqualTo(accountA1);
    assertThat(created.contentSha256()).isEqualTo(FakeErpNext.sha256(pdf));
    assertThat(created.privateFile()).isTrue();
    assertThat(created.fileUrl()).startsWith("/private/files/");
    assertThat(again.created()).isFalse();
    assertThat(again.name()).isEqualTo(created.name());
    assertThat(client.statementDocuments(accountA1))
        .extracting(StatementDocument::contentSha256)
        .contains(FakeErpNext.sha256(pdf));

    Answer raw =
        deliver(
            key,
            Map.of("bank_account", accountA1),
            "2026-021.pdf",
            Pdfs.page("Kontoauszug 2026-021"));
    assertThat(raw.status()).isEqualTo(200);
    assertThat(raw.body().path("message").path("created").isBoolean()).isTrue();
    assertThat(raw.body().path("message").path("is_private").isInt()).isTrue();
    assertThat(raw.body().path("message").path("is_private").asInt()).isEqualTo(1);

    assertThatThrownBy(
            () -> client.deliverStatement("Kein Konto - BG", "a.pdf", "a.pdf", null, pdf))
        .isInstanceOfSatisfying(ErpNextException.class, e -> assertThat(e.status()).isEqualTo(404))
        .hasMessage("ERPNext company-a does not find the bank account of a statement (HTTP 404)");
    for (Callable<DeliveredStatement> refused :
        List.<Callable<DeliveredStatement>>of(
            () -> client.deliverStatement(supplierAccount, "a.pdf", "a.pdf", null, pdf),
            () -> client.deliverStatement(accountA1, "a.pdf", "a.pdf", null, new byte[0]),
            () ->
                client.deliverStatement(
                    accountA1,
                    "a.pdf",
                    "a.pdf",
                    null,
                    "%PDF-1.4\n% kein PDF\n".getBytes(StandardCharsets.UTF_8)),
            () ->
                client.deliverStatement(
                    accountA1, "a.pdf", "a.pdf", new StatementNumber(999, 1), Pdfs.page("z")))) {
      assertThatThrownBy(refused::call)
          .isInstanceOfSatisfying(
              ErpNextException.class,
              e -> {
                assertThat(e.kind()).isEqualTo(Kind.REJECTED);
                assertThat(e.status()).isEqualTo(417);
              })
          .hasMessage("ERPNext company-a rejected the request (HTTP 417, ValidationError)");
    }
    Map<String, String> zero = new LinkedHashMap<>();
    zero.put("bank_account", accountA1);
    zero.put("statement_number", "0");
    assertThat(deliver(key, zero, "2026-022.pdf", Pdfs.page("Kontoauszug 2026-022")).status())
        .isEqualTo(417);
    assertThat(deliver(key, Map.of(), "2026-023.pdf", Pdfs.page("x")).status()).isEqualTo(417);
    assertThat(deliver(key, Map.of("bank_account", accountA1), null, null).status()).isEqualTo(417);
  }

  @Test
  @Order(7)
  void aFileNameBeyondAsciiArrivesFromFilenameStar() throws Exception {
    DeliveredStatement delivered =
        client(key)
            .deliverStatement(
                accountB1,
                "Kontoauszug März €.pdf",
                "Kontoauszug März €.pdf",
                null,
                Pdfs.page("Maerz"));

    assertThat(admin.get(DOCTYPE, delivered.name()).path("file_name").asString())
        .isEqualTo("Kontoauszug März €.pdf");
  }

  @Test
  @Order(8)
  void aRequestAboveTheLimitOfTheSiteFailsAsThatFileAlone() {
    byte[] large = new byte[26 * 1024 * 1024];
    byte[] head = Pdfs.page("gross");
    System.arraycopy(head, 0, large, 0, head.length);

    assertThatThrownBy(
            () -> client(key).deliverStatement(accountA1, "gross.pdf", null, null, large))
        .isInstanceOfSatisfying(
            ErpNextException.class,
            e -> {
              assertThat(e.kind()).isEqualTo(Kind.REJECTED);
              assertThat(e.status()).isEqualTo(413);
            });
  }

  @Test
  @Order(9)
  void twoEqualDeliveriesAtOnceMakeOneStatement() throws Exception {
    byte[] pdf = Pdfs.page("Kontoauszug 2026-030");
    List<DeliveredStatement> answers = new ArrayList<>();
    try (ExecutorService executor = Executors.newFixedThreadPool(2)) {
      List<Future<DeliveredStatement>> futures = new ArrayList<>();
      for (int i = 0; i < 2; i++) {
        futures.add(
            executor.submit(
                () -> client(key).deliverStatement(accountA2, "2026-030.pdf", null, null, pdf)));
      }
      for (Future<DeliveredStatement> future : futures) {
        answers.add(future.get());
      }
    }

    assertThat(answers)
        .extracting(DeliveredStatement::created)
        .containsExactlyInAnyOrder(true, false);
    assertThat(answers.get(0).name()).isEqualTo(answers.get(1).name());
  }

  @Test
  @Order(10)
  void theServiceUserStoresTheStructuredBankDataOfANewRowAndASecondRunChangesNothing()
      throws Exception {
    SourceTransaction plain =
        FakeSource.transaction(
            "1", LocalDate.now(CLOCK).minusDays(1).toString(), "-49.90", "Lastschrift 0001", "");
    SourceTransaction debit =
        new SourceTransaction(
            plain.id(),
            plain.bookingDate(),
            plain.valueDate(),
            plain.amount(),
            false,
            plain.purpose(),
            plain.counterpartyName(),
            plain.counterpartyAccount(),
            plain.type(),
            plain.reference(),
            plain.bankId(),
            null,
            new StructuredData(
                "E2E-0001", "MANDATE-0001", "DE00ZZZ00000000001", "105", "997", "GDDS", "", ""));
    FakeSource source = new FakeSource().account("1", A1).booked("1", debit);
    Delivery transactions =
        new Delivery(
            source, List.of(new Route(Iban.parse(A1), "company-a")), List.of(client(key)), CLOCK);

    RunReport first = transactions.run(LocalDate.now(CLOCK).minusDays(14));

    assertThat(first.successful()).isTrue();
    assertThat(first.targets().getFirst().note()).isNull();
    assertThat(first.targets().getFirst().accounts().getFirst().delivered()).isEqualTo(1);
    JsonNode row =
        admin
            .call(
                "frappe.client.get_list",
                Map.of(
                    "doctype",
                    "Bank Transaction",
                    "filters",
                    Map.of("bank_account", accountA1),
                    "fields",
                    List.of("name", "reference_number", "modified", "creation")))
            .get(0);
    RunReport second = transactions.run(LocalDate.now(CLOCK).minusDays(14));
    assertThat(second.targets().getFirst().accounts().getFirst().existing()).isEqualTo(1);
    JsonNode stored = admin.get("Bank Transaction", row.path("name").asString());
    assertThat(stored.path("docstatus").asInt()).isEqualTo(1);
    assertThat(stored.path("reference_number").asString()).isEqualTo("E2E-0001");
    assertThat(stored.path(StructuredFields.END_TO_END_ID).asString()).isEqualTo("E2E-0001");
    assertThat(stored.path(StructuredFields.MANDATE_REFERENCE).asString())
        .isEqualTo("MANDATE-0001");
    assertThat(stored.path(StructuredFields.CREDITOR_ID).asString())
        .isEqualTo("DE00ZZZ00000000001");
    assertThat(stored.path(StructuredFields.TRANSACTION_CODE).asString()).isEqualTo("105");
    assertThat(stored.path(StructuredFields.TRANSACTION_CODE_ADDITION).asString()).isEqualTo("997");
    assertThat(stored.path(StructuredFields.PURPOSE_CODE).asString()).isEqualTo("GDDS");
    assertThat(stored.path("modified").asString()).isEqualTo(row.path("modified").asString());
  }
}
