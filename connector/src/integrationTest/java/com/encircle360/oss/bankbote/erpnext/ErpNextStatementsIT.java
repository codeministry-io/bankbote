package com.encircle360.oss.bankbote.erpnext;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import com.encircle360.oss.bankbote.account.Iban;
import com.encircle360.oss.bankbote.delivery.Delivery;
import com.encircle360.oss.bankbote.delivery.Route;
import com.encircle360.oss.bankbote.delivery.RunReport;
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
import com.encircle360.oss.bankbote.source.TransactionSource;
import com.encircle360.oss.bankbote.statements.StatementDirectory;
import com.encircle360.oss.bankbote.testing.FakeErpNext;
import com.encircle360.oss.bankbote.tls.TlsContexts;
import java.io.IOException;
import java.io.UncheckedIOException;
import java.net.URLEncoder;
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
import java.util.List;
import java.util.Map;
import java.util.UUID;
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
 * Statements as private files on Bank Accounts of a real ERPNext 16: which rights the service user
 * needs and which it gets with them, how Frappe names, hashes and shares the files, and that a
 * delivery is idempotent by content. The tests build on each other and run in order.
 */
@Tag("erpnext")
@TestMethodOrder(MethodOrderer.OrderAnnotation.class)
class ErpNextStatementsIT {

  static final String A1 = "DE17123456780000000001";
  static final String A2 = "DE87123456780000000002";
  static final String B1 = "DE60123456780000000003";
  static final String C1 = "DE33123456780000000004";
  static final String SERVICE_USER = "bankbote@example.com";
  static final String FOLDER = "Home/Kontoauszüge";
  private static final JsonMapper JSON = JsonMapper.builder().build();
  private static final Clock CLOCK = Clock.system(ZoneId.of("Europe/Berlin"));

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

  @RegisterExtension
  static final ServerLogOnFailure LOG_ON_FAILURE = new ServerLogOnFailure(() -> server);

  @BeforeAll
  static void start() throws IOException {
    server = ErpNextServer.start(Files.createDirectory(dir.resolve("secrets")));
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
    key = fixtures.serviceUser(SERVICE_USER);
    accountant = fixtures.user("buchhaltung@example.com", "Buchhaltung", "Accounts User");
  }

  @AfterAll
  static void stop() {
    if (server != null) {
      server.close();
    }
  }

  private static ErpNextClient client() {
    try {
      return new ErpNextClient(
          "company-a",
          server.url(),
          Secret.fromFile(Files.writeString(dir.resolve("api-key"), key.key())),
          Secret.fromFile(Files.writeString(dir.resolve("api-secret"), key.secret())),
          TlsContexts.system(),
          Duration.ofSeconds(10),
          Duration.ofSeconds(120));
    } catch (IOException e) {
      throw new UncheckedIOException(e);
    }
  }

  private record Answer(int status, JsonNode body) {}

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
      HttpResponse<String> response =
          http.send(request.build(), HttpResponse.BodyHandlers.ofString());
      JsonNode json;
      try {
        json = JSON.readTree(response.body());
      } catch (RuntimeException e) {
        json = JSON.createObjectNode();
      }
      return new Answer(response.statusCode(), json);
    }
  }

  private static Answer json(ApiKey as, String method, String path, Map<String, ?> body)
      throws Exception {
    return send(
        as, method, path, "application/json", body == null ? null : JSON.writeValueAsBytes(body));
  }

  /** The upload of the desk, {@code upload_file}, as multipart form data. */
  private static Answer upload(ApiKey as, Map<String, String> fields, String name, byte[] content)
      throws Exception {
    String boundary = "bankbote" + UUID.randomUUID();
    java.io.ByteArrayOutputStream out = new java.io.ByteArrayOutputStream();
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
    out.writeBytes(
        ("--"
                + boundary
                + "\r\nContent-Disposition: form-data; name=\"file\"; filename=\""
                + name
                + "\"\r\nContent-Type: application/pdf\r\n\r\n")
            .getBytes(StandardCharsets.UTF_8));
    out.writeBytes(content);
    out.writeBytes(("\r\n--" + boundary + "--\r\n").getBytes(StandardCharsets.UTF_8));
    return send(
        as,
        "POST",
        "/api/method/upload_file",
        "multipart/form-data; boundary=" + boundary,
        out.toByteArray());
  }

  private static List<JsonNode> filesOf(String bankAccount) {
    List<JsonNode> files = new ArrayList<>();
    admin
        .call(
            "frappe.client.get_list",
            Map.of(
                "doctype",
                "File",
                "filters",
                Map.of("attached_to_doctype", "Bank Account", "attached_to_name", bankAccount),
                "fields",
                List.of(
                    "name",
                    "file_name",
                    "file_url",
                    "is_private",
                    "content_hash",
                    "folder",
                    "owner"),
                "order_by",
                "creation asc",
                "limit_page_length",
                0))
        .forEach(files::add);
    return files;
  }

  private static String query(String filters) {
    return "?filters=" + URLEncoder.encode(filters, StandardCharsets.UTF_8);
  }

  @Test
  @Order(1)
  void theRoleOfTheServiceUserListsFilesAndCreatesFoldersButCannotAttachToABankAccount()
      throws Exception {
    ErpNextClient client = client();

    assertThat(client.attachedFiles(accountA1)).isEmpty();
    assertThat(client.ensureFolder(FOLDER)).isTrue();
    assertThat(client.ensureFolder(FOLDER)).isFalse();
    assertThat(admin.get("File", FOLDER).path("owner").asString()).isEqualTo(SERVICE_USER);
    assertThatThrownBy(() -> client.attachPrivate(accountA1, FOLDER, "a.pdf", Pdfs.page("a")))
        .isInstanceOfSatisfying(
            ErpNextException.class,
            e -> {
              assertThat(e.kind()).isEqualTo(Kind.REJECTED);
              assertThat(e.status()).isEqualTo(403);
            });
    assertThat(
            upload(
                    key,
                    Map.of(
                        "is_private",
                        "1",
                        "folder",
                        FOLDER,
                        "doctype",
                        "Bank Account",
                        "docname",
                        accountA1),
                    "b.pdf",
                    Pdfs.page("b"))
                .status())
        .isEqualTo(403);
    assertThat(
            json(
                    key,
                    "POST",
                    FrappeAdmin.resource("File"),
                    Map.of(
                        "file_name",
                        "c.pdf",
                        "content",
                        java.util.Base64.getEncoder().encodeToString(Pdfs.page("c")),
                        "decode",
                        1,
                        "is_private",
                        1,
                        "folder",
                        FOLDER,
                        "attached_to_doctype",
                        "Bank Account",
                        "attached_to_name",
                        accountA1))
                .status())
        .isEqualTo(403);
    assertThat(filesOf(accountA1)).isEmpty();
  }

  @Test
  @Order(2)
  void anUnattachedPrivateFileNeedsNoMoreRightsButOnlyTheServiceUserSeesIt() throws Exception {
    Answer uploaded =
        upload(key, Map.of("is_private", "1", "folder", FOLDER), "d.pdf", Pdfs.page("d"));
    assertThat(uploaded.status()).isEqualTo(200);
    JsonNode file = uploaded.body().path("message");
    String name = file.path("name").asString();
    assertThat(file.path("is_private").asInt()).isEqualTo(1);
    assertThat(file.hasNonNull("attached_to_doctype")).isFalse();

    assertThat(json(accountant, "GET", FrappeAdmin.resource("File", name), null).status())
        .isEqualTo(403);
    assertThat(
            json(
                    accountant,
                    "GET",
                    FrappeAdmin.resource("File") + query("[[\"folder\",\"=\",\"" + FOLDER + "\"]]"),
                    null)
                .body()
                .path("data"))
        .isEmpty();
    assertThat(send(accountant, "GET", file.path("file_url").asString(), null, null).status())
        .isEqualTo(403);
    assertThat(
            json(
                    key,
                    "PUT",
                    FrappeAdmin.resource("File", name),
                    Map.of("attached_to_doctype", "Bank Account", "attached_to_name", accountA1))
                .status())
        .isEqualTo(403);
    // Frappe lets every user make public and delete the files they own.
    assertThat(
            json(key, "PUT", FrappeAdmin.resource("File", name), Map.of("is_private", 0))
                .body()
                .path("data")
                .path("file_url")
                .asString())
        .startsWith("/files/");
    assertThat(json(key, "DELETE", FrappeAdmin.resource("File", name), null).status())
        .isEqualTo(202);
  }

  @Test
  @Order(3)
  void writeOnBankAccountForTheRoleAttachesButLetsTheKeyChangeEveryBankAccount() throws Exception {
    fixtures.rights("Bank Account", List.of("read", "write"));
    try {
      AttachedFile file = client().attachPrivate(accountA1, FOLDER, "e.pdf", Pdfs.page("e"));
      assertThat(file.attachedToName()).isEqualTo(accountA1);
      assertThat(
              json(
                      key,
                      "PUT",
                      FrappeAdmin.resource("Bank Account", supplierAccount),
                      Map.of("iban", "DE06123456780000000005"))
                  .status())
          .isEqualTo(200);
    } finally {
      fixtures.rights("Bank Account", List.of("read"));
      admin.update("Bank Account", supplierAccount, Map.of("iban", C1));
    }
    assertThatThrownBy(() -> client().attachPrivate(accountA1, FOLDER, "f.pdf", Pdfs.page("f")))
        .isInstanceOfSatisfying(ErpNextException.class, e -> assertThat(e.status()).isEqualTo(403));
  }

  @Test
  @Order(4)
  void aBankAccountSharedWithWriteAcceptsFilesAndOnlyItIsOpenToTheKey() throws Exception {
    fixtures.share("Bank Account", accountA1, SERVICE_USER, true);
    fixtures.share("Bank Account", accountA2, SERVICE_USER, true);

    AttachedFile file = client().attachPrivate(accountA1, FOLDER, "g.pdf", Pdfs.page("g"));

    assertThat(file.privateFile()).isTrue();
    assertThat(file.fileUrl()).startsWith("/private/files/");
    assertThat(file.folder()).isEqualTo(FOLDER);
    assertThat(file.contentHash()).isEqualTo(FakeErpNext.md5(Pdfs.page("g")));
    assertThatThrownBy(() -> client().attachPrivate(accountB1, FOLDER, "h.pdf", Pdfs.page("h")))
        .isInstanceOfSatisfying(ErpNextException.class, e -> assertThat(e.status()).isEqualTo(403));
    assertThat(
            json(
                    key,
                    "PUT",
                    FrappeAdmin.resource("Bank Account", supplierAccount),
                    Map.of("bank_account_no", "4711"))
                .status())
        .isEqualTo(403);
    assertThat(
            json(
                    key,
                    "PUT",
                    FrappeAdmin.resource("Bank Account", accountA1),
                    Map.of("bank_account_no", "4711"))
                .status())
        .isEqualTo(200);
    JsonNode versions =
        admin.call(
            "frappe.client.get_list",
            Map.of(
                "doctype",
                "Version",
                "filters",
                Map.of("ref_doctype", "Bank Account", "docname", accountA1),
                "fields",
                List.of("owner")));
    assertThat(versions)
        .anySatisfy(v -> assertThat(v.path("owner").asString()).isEqualTo(SERVICE_USER));
    assertThat(json(accountant, "GET", FrappeAdmin.resource("File", file.name()), null).status())
        .isEqualTo(200);
    assertThat(send(accountant, "GET", file.fileUrl(), null, null).status()).isEqualTo(200);
  }

  private static void statement(Path root, String path, byte[] content) throws IOException {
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

  @Test
  @Order(5)
  void aDeliveryIsIdempotentByContentAcrossAccountsRunsAndDeletedFiles() throws Exception {
    Path root = Files.createDirectory(dir.resolve("kontoauszuege"));
    byte[] ten = Pdfs.page("Kontoauszug 2026-010");
    statement(root, A1 + "/2026/2026-010.pdf", ten);
    statement(root, A1 + "/2026/2026-011.pdf", Pdfs.page("Kontoauszug 2026-011"));
    statement(root, A2 + "/2026/2026-010.pdf", ten);
    Delivery delivery =
        new Delivery(
            noTransactions(),
            List.of(new Route(Iban.parse(A1), "company-a"), new Route(Iban.parse(A2), "company-a")),
            List.of(client()),
            CLOCK,
            new Delivery.Statements(
                new StatementDirectory(root, 20L * 1024 * 1024, List.of("pdf"), CLOCK), FOLDER));
    int heldBefore = filesOf(accountA1).size();

    RunReport first = delivery.run(LocalDate.now(CLOCK).minusDays(14));

    assertThat(first.targets().getFirst().accounts())
        .extracting(account -> account.statements())
        .containsExactly(
            new StatementReport(2, 2, 0, 0, 0, null), new StatementReport(1, 1, 0, 0, 0, null));
    List<JsonNode> inA1 = filesOf(accountA1).subList(heldBefore, heldBefore + 2);
    List<JsonNode> inA2 = filesOf(accountA2);
    assertThat(inA1)
        .extracting(f -> f.path("file_name").asString())
        .containsExactly(A1 + "_2026-010.pdf", A1 + "_2026-011.pdf");
    assertThat(inA2)
        .extracting(f -> f.path("file_name").asString())
        .containsExactly(A2 + "_2026-010.pdf");
    assertThat(inA1.getFirst().path("content_hash").asString()).isEqualTo(FakeErpNext.md5(ten));
    // Equal content shares one file on disk, which carries the name of the first upload.
    assertThat(inA2.getFirst().path("file_url").asString())
        .isEqualTo(inA1.getFirst().path("file_url").asString())
        .isEqualTo("/private/files/" + A1 + "_2026-010.pdf");
    for (JsonNode file : List.of(inA1.get(0), inA1.get(1), inA2.get(0))) {
      assertThat(file.path("is_private").asInt()).isEqualTo(1);
      assertThat(file.path("folder").asString()).isEqualTo(FOLDER);
      assertThat(file.path("owner").asString()).isEqualTo(SERVICE_USER);
    }

    RunReport second = delivery.run(LocalDate.now(CLOCK).minusDays(14));

    assertThat(second.targets().getFirst().accounts())
        .extracting(account -> account.statements())
        .containsExactly(
            new StatementReport(2, 0, 2, 0, 0, null), new StatementReport(1, 0, 1, 0, 0, null));
    assertThat(filesOf(accountA1)).hasSize(heldBefore + 2);

    admin.call(
        "frappe.client.delete",
        Map.of("doctype", "File", "name", inA1.getFirst().path("name").asString()));
    RunReport third = delivery.run(LocalDate.now(CLOCK).minusDays(14));

    assertThat(third.targets().getFirst().accounts().getFirst().statements())
        .isEqualTo(new StatementReport(2, 1, 1, 0, 0, null));
    assertThat(filesOf(accountA1)).hasSize(heldBefore + 2);
  }

  @Test
  @Order(6)
  void frappeRenamesATakenNameAndKeepsEqualContentTwiceOnOneDocument() throws Exception {
    ErpNextClient client = client();

    AttachedFile first = client.attachPrivate(accountA2, FOLDER, "2026-020.pdf", Pdfs.page("one"));
    AttachedFile other = client.attachPrivate(accountA2, FOLDER, "2026-020.pdf", Pdfs.page("two"));
    AttachedFile again = client.attachPrivate(accountA2, FOLDER, "2026-021.pdf", Pdfs.page("one"));

    assertThat(first.fileName()).isEqualTo("2026-020.pdf");
    assertThat(other.fileName())
        .isEqualTo("2026-020" + FakeErpNext.md5(Pdfs.page("two")).substring(26) + ".pdf");
    assertThat(again.name()).isNotEqualTo(first.name());
    assertThat(again.fileUrl()).isEqualTo(first.fileUrl());
  }

  @Test
  @Order(7)
  void bytesThatOnlyStartLikeAPdfAreRejected() {
    byte[] notAPdf = "%PDF-1.4\n% kein PDF\n".getBytes(StandardCharsets.UTF_8);

    assertThatThrownBy(() -> client().attachPrivate(accountA1, FOLDER, "x.pdf", notAPdf))
        .isInstanceOfSatisfying(
            ErpNextException.class,
            e -> {
              assertThat(e.kind()).isEqualTo(Kind.REJECTED);
              assertThat(e.status()).isEqualTo(500);
            })
        .hasMessageMatching(
            "ERPNext company-a cannot read the file as a PDF \\(HTTP 500, Pdf(Read|Stream)Error\\)");
  }

  @Test
  @Order(8)
  void aSiteWithoutTheAppAnswersItsMethodsWith417AndItsDocTypeWith403() throws Exception {
    Answer ping = send(key, "GET", "/api/method/bankbote.api.ping", null, null);

    assertThat(ping.status()).isEqualTo(417);
    assertThat(ping.body().path("exc_type").asString()).isEqualTo("ValidationError");
    assertThatThrownBy(() -> client().requireApp())
        .isInstanceOfSatisfying(
            ErpNextException.class,
            e -> {
              assertThat(e.kind()).isEqualTo(Kind.REJECTED);
              assertThat(e.status()).isEqualTo(417);
            })
        .hasMessage(
            "ERPNext company-a has no Bankbote app: its ping answered HTTP 417; install the app"
                + " there or use the statement mode attachment");
    // Frappe checks the permission on an unknown DocType before its existence.
    assertThat(send(key, "GET", FrappeAdmin.resource("Bank Statement"), null, null).status())
        .isEqualTo(403);
  }
}
