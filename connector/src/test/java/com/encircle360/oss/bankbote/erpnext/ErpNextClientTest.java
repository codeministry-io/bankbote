package com.encircle360.oss.bankbote.erpnext;

import static com.encircle360.oss.bankbote.testing.FakeStatements.pdf;
import static java.nio.charset.StandardCharsets.UTF_8;
import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import com.encircle360.oss.bankbote.erpnext.ErpNextException.Kind;
import com.encircle360.oss.bankbote.secret.Secret;
import com.encircle360.oss.bankbote.testing.FakeErpNext;
import com.encircle360.oss.bankbote.testing.FakeHttpServer;
import com.encircle360.oss.bankbote.testing.FakeHttpServer.Response;
import com.encircle360.oss.bankbote.tls.TlsContexts;
import java.io.IOException;
import java.math.BigDecimal;
import java.net.URI;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Duration;
import java.time.LocalDate;
import java.util.List;
import java.util.Map;
import java.util.stream.IntStream;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

class ErpNextClientTest {

  @TempDir Path dir;
  private FakeErpNext erp;
  private ErpNextClient client;

  @BeforeEach
  void start() throws IOException {
    erp = new FakeErpNext("key-a", "secret-a");
    client = client(erp.server().uri(), Duration.ofSeconds(5));
  }

  private ErpNextClient client(URI uri, Duration timeout) throws IOException {
    return client(uri, timeout, ErpNextClient.DEFAULT_PAGE_LENGTH);
  }

  private ErpNextClient client(URI uri, Duration timeout, int pageLength) throws IOException {
    return new ErpNextClient(
        "company-a",
        uri,
        Secret.fromFile(Files.writeString(dir.resolve("key"), "key-a")),
        Secret.fromFile(Files.writeString(dir.resolve("secret"), "secret-a")),
        TlsContexts.system(),
        Duration.ofSeconds(5),
        timeout,
        pageLength);
  }

  @AfterEach
  void stop() {
    erp.close();
  }

  private static BankTransactionDocument document(String transactionId) {
    return new BankTransactionDocument(
        LocalDate.of(2026, 11, 25),
        "Main account - EX",
        "EUR",
        "Invoice 2026-0042",
        "E2E-1",
        transactionId,
        BigDecimal.ZERO.setScale(2),
        new BigDecimal("1234.56"),
        "SEPA transfer",
        "Example Trading GmbH",
        "DE87123456780000000002",
        "");
  }

  @Test
  void listsTheCompanyBankAccountsPageByPageWithTheToken() throws Exception {
    client = client(erp.server().uri(), Duration.ofSeconds(5), 2);
    IntStream.range(0, 5).forEach(i -> erp.bankAccount("Account " + i, "DE17 1234", true));
    erp.bankAccount("Supplier account", "DE87123456780000000002", false);

    List<CompanyBankAccount> accounts = client.companyBankAccounts();

    assertThat(accounts)
        .hasSize(5)
        .first()
        .isEqualTo(new CompanyBankAccount("Account 0", "DE17 1234"));
    assertThat(erp.requests())
        .allSatisfy(request ->
            assertThat(request.header("Authorization")).isEqualTo("token key-a:secret-a"));
    assertThat(erp.requests()).hasSize(3);
    assertThat(erp.requests().getFirst().uri().getQuery())
        .contains("filters=[[\"is_company_account\",\"=\",1]]")
        .contains("fields=[\"name\",\"iban\",\"bank_account_no\"]")
        .contains("limit_start=0");
  }

  @Test
  void findsExistingTransactionsOfTheBankAccountInChunks() throws ErpNextException {
    erp.existing("hibiscus:1", "Main account - EX", 1)
        .existing("hibiscus:2", "Main account - EX", 0)
        .existing("hibiscus:1", "Other account - EX", 1)
        .existing("hibiscus:99", "Main account - EX", 2);
    List<String> ids = IntStream.rangeClosed(1, 120).mapToObj(i -> "hibiscus:" + i).toList();

    List<ExistingTransaction> existing = client.existing("Main account - EX", ids);

    assertThat(existing)
        .extracting(ExistingTransaction::transactionId, ExistingTransaction::docstatus)
        .containsExactly(
            org.assertj.core.groups.Tuple.tuple("hibiscus:1", 1),
            org.assertj.core.groups.Tuple.tuple("hibiscus:2", 0),
            org.assertj.core.groups.Tuple.tuple("hibiscus:99", 2));
    assertThat(erp.requests()).hasSize(3);
    assertThat(client.existing("Main account - EX", List.of())).isEmpty();
  }

  @Test
  void insertsTheTransactionSubmittedAndChecksTheAnswer() throws ErpNextException {
    InsertedTransaction inserted = client.insertSubmitted(document("hibiscus:41"));

    assertThat(inserted.docstatus()).isEqualTo(1);
    assertThat(inserted.name()).startsWith("ACC-BTN-2026-");
    JsonNode body = JsonMapper.builder().build().readTree(erp.requests().getFirst().body());
    assertThat(body.get("docstatus").asInt()).isEqualTo(1);
    assertThat(body.get("date").asString()).isEqualTo("2026-11-25");
    assertThat(body.get("bank_account").asString()).isEqualTo("Main account - EX");
    assertThat(body.get("currency").asString()).isEqualTo("EUR");
    assertThat(body.get("description").asString()).isEqualTo("Invoice 2026-0042");
    assertThat(body.get("reference_number").asString()).isEqualTo("E2E-1");
    assertThat(body.get("transaction_id").asString()).isEqualTo("hibiscus:41");
    assertThat(body.get("deposit").decimalValue()).isEqualByComparingTo("0");
    assertThat(body.get("withdrawal").toString()).isEqualTo("1234.56");
    assertThat(body.get("transaction_type").asString()).isEqualTo("SEPA transfer");
    assertThat(body.get("bank_party_name").asString()).isEqualTo("Example Trading GmbH");
    assertThat(body.get("bank_party_iban").asString()).isEqualTo("DE87123456780000000002");
    assertThat(body.get("bank_party_account_number").asString()).isEmpty();
    assertThat(erp.requests().getFirst().header("Content-Type")).isEqualTo("application/json");
  }

  @Test
  void refusesAnAnswerWithoutTheTransactionId() {
    erp.dropTransactionId();

    assertThatThrownBy(() -> client.insertSubmitted(document("hibiscus:41")))
        .isInstanceOfSatisfying(
            ErpNextException.class, e -> assertThat(e.kind()).isEqualTo(Kind.INCONSISTENT))
        .hasMessage(
            "ERPNext company-a did not keep the transaction_id of the new bank transaction;"
                + " delivering more could create duplicates");
  }

  @Test
  void givesTheDocstatusOfADraftBack() throws ErpNextException {
    erp.insertAsDraft();

    assertThat(client.insertSubmitted(document("hibiscus:41")).docstatus()).isZero();
  }

  @Test
  void classifiesErrorsWithoutRepeatingTheBodyOrTheSecret() {
    erp.override(request ->
        Response.json(
            417, "{\"exc_type\":\"ValidationError\",\"exception\":\"secret-a Example Trading\"}"));
    assertThatThrownBy(() -> client.insertSubmitted(document("hibiscus:41")))
        .isInstanceOfSatisfying(
            ErpNextException.class, e -> assertThat(e.kind()).isEqualTo(Kind.REJECTED))
        .hasMessage("ERPNext company-a rejected the request (HTTP 417, ValidationError)");

    erp.override(request -> Response.json(403, "not json"));
    assertThatThrownBy(() -> client.companyBankAccounts())
        .isInstanceOfSatisfying(
            ErpNextException.class, e -> assertThat(e.kind()).isEqualTo(Kind.AUTHENTICATION))
        .hasMessage("ERPNext company-a rejected the API key (HTTP 403)");

    erp.override(request -> Response.json(502, "{\"exc_type\":\"<script>\"}"));
    assertThatThrownBy(() -> client.companyBankAccounts())
        .isInstanceOfSatisfying(
            ErpNextException.class, e -> assertThat(e.kind()).isEqualTo(Kind.UNAVAILABLE))
        .hasMessage("ERPNext company-a is unavailable (HTTP 502)");

    erp.override(request -> Response.json(200, "{\"data\":\"odd\"}"));
    assertThatThrownBy(() -> client.companyBankAccounts())
        .isInstanceOfSatisfying(
            ErpNextException.class, e -> assertThat(e.kind()).isEqualTo(Kind.UNAVAILABLE))
        .hasMessage("ERPNext company-a answered with something Bankbote cannot read");

    erp.override(request -> Response.json(200, "{ broken"));
    assertThatThrownBy(() -> client.insertSubmitted(document("x")))
        .hasMessage("ERPNext company-a answered with something Bankbote cannot read");
  }

  @Test
  void rejectedKeyIsReportedAsAuthentication() throws IOException {
    ErpNextClient wrong =
        new ErpNextClient(
            "company-a",
            erp.server().uri(),
            Secret.fromFile(Files.writeString(dir.resolve("k2"), "key-b")),
            Secret.fromFile(Files.writeString(dir.resolve("s2"), "secret-b")),
            TlsContexts.system(),
            Duration.ofSeconds(5),
            Duration.ofSeconds(5));

    assertThatThrownBy(wrong::companyBankAccounts)
        .isInstanceOfSatisfying(
            ErpNextException.class, e -> assertThat(e.kind()).isEqualTo(Kind.AUTHENTICATION))
        .hasMessage("ERPNext company-a rejected the API key (HTTP 401)");
  }

  @Test
  void neverFollowsARedirectAndNeverSendsTheTokenElsewhere() {
    try (FakeHttpServer elsewhere = FakeHttpServer.http()) {
      erp.override(request ->
          new Response(
              307,
              "text/plain",
              "",
              Map.of("Location", elsewhere.uri() + request.uri().toString())));

      assertThatThrownBy(() -> client.companyBankAccounts())
          .isInstanceOfSatisfying(
              ErpNextException.class, e -> assertThat(e.kind()).isEqualTo(Kind.UNAVAILABLE))
          .hasMessage(
              "ERPNext company-a answered with a redirect (HTTP 307), which Bankbote does not follow");
      assertThat(elsewhere.requests()).isEmpty();
    }
  }

  @Test
  void reportsAnUnreachableOrSlowTarget() throws IOException {
    erp.override(request -> {
      try {
        Thread.sleep(2000);
      } catch (InterruptedException e) {
        Thread.currentThread().interrupt();
      }
      return Response.json(200, "{\"data\":[]}");
    });
    ErpNextClient impatient = client(erp.server().uri(), Duration.ofMillis(200));

    assertThatThrownBy(impatient::companyBankAccounts)
        .isInstanceOfSatisfying(
            ErpNextException.class, e -> assertThat(e.kind()).isEqualTo(Kind.UNAVAILABLE))
        .hasMessageStartingWith("ERPNext company-a cannot be reached: HttpTimeoutException");

    URI closed = erp.server().uri();
    erp.close();
    ErpNextClient gone = client(closed, Duration.ofSeconds(1));
    assertThatThrownBy(gone::companyBankAccounts)
        .hasMessageStartingWith("ERPNext company-a cannot be reached: ");
  }

  @Test
  void keepsAPathPrefixOfTheBaseUrl() throws Exception {
    ErpNextClient prefixed =
        client(URI.create(erp.server().uri() + "/erp/"), Duration.ofSeconds(5));
    erp.override(request -> Response.json(200, "{\"data\":[]}"));

    prefixed.companyBankAccounts();

    assertThat(erp.requests().getFirst().uri().getRawPath())
        .isEqualTo("/erp/api/resource/Bank%20Account");
  }

  @Test
  void documentHidesPersonalDataInItsText() {
    assertThat(document("hibiscus:41").toString())
        .isEqualTo("BankTransactionDocument[transactionId=hibiscus:41]")
        .doesNotContain("Example");
  }

  @Test
  void refusesAnswersOfTheWrongShape() {
    erp.override(request -> Response.json(200, "[]"));
    assertThatThrownBy(() -> client.companyBankAccounts())
        .hasMessage("ERPNext company-a answered with something Bankbote cannot read");

    erp.override(request -> Response.json(200, "{\"data\":[]}"));
    assertThatThrownBy(() -> client.insertSubmitted(document("x")))
        .hasMessage("ERPNext company-a answered with something Bankbote cannot read");

    erp.override(request -> Response.json(409, "<html>"));
    assertThatThrownBy(() -> client.insertSubmitted(document("x")))
        .hasMessage("ERPNext company-a rejected the request (HTTP 409)");
  }

  @Test
  void readsMissingAndNullFieldsAsEmpty() throws ErpNextException {
    erp.override(request ->
        Response.json(200, "{\"data\":[{\"name\":\"A\",\"iban\":null},{\"name\":\"B\"}]}"));

    assertThat(client.companyBankAccounts())
        .containsExactly(new CompanyBankAccount("A", ""), new CompanyBankAccount("B", ""));
    assertThat(new CompanyBankAccount("A", "DE17123456780000000001").toString())
        .isEqualTo("CompanyBankAccount[name=A]");
  }

  @Test
  void readsTheAccountNumberOfACompanyBankAccountAsErpNextHoldsIt() throws ErpNextException {
    erp.bankAccountNo("Wallet - A", " wallet:abcdefghjklmn:eur", true);

    assertThat(client.companyBankAccounts())
        .containsExactly(new CompanyBankAccount("Wallet - A", "", " wallet:abcdefghjklmn:eur"));
    assertThat(new CompanyBankAccount("A", "", "WALLET:ABCDEFGHJKLMN:EUR").toString())
        .isEqualTo("CompanyBankAccount[name=A]");
    assertThat(new CompanyBankAccount("A", "DE17123456780000000001").bankAccountNo()).isEmpty();
  }

  @Test
  void anInterruptedRequestEndsAsUnavailable() {
    Thread.currentThread().interrupt();
    try {
      assertThatThrownBy(() -> client.companyBankAccounts())
          .isInstanceOfSatisfying(
              ErpNextException.class, e -> assertThat(e.kind()).isEqualTo(Kind.UNAVAILABLE));
    } finally {
      Thread.interrupted();
    }
  }

  @Test
  void onlyAnAuthenticationOrInconsistencyStopsTheTarget() {
    assertThat(new ErpNextException(Kind.AUTHENTICATION, "x").stopsTheTarget()).isTrue();
    assertThat(new ErpNextException(Kind.INCONSISTENT, "x").stopsTheTarget()).isTrue();
    assertThat(new ErpNextException(Kind.REJECTED, "x").stopsTheTarget()).isFalse();
    assertThat(new ErpNextException(Kind.UNAVAILABLE, "x").stopsTheTarget()).isFalse();
  }

  @Test
  void listsTheFilesAttachedToABankAccountPageByPageWithoutTheirContent() throws Exception {
    client = client(erp.server().uri(), Duration.ofSeconds(5), 2);
    for (int i = 1; i <= 3; i++) {
      client.attachPrivate("Main - A", "Home", "f" + i + ".pdf", ("%PDF " + i).getBytes());
    }
    client.attachPrivate("Savings - A", "Home", "g.pdf", "%PDF g".getBytes());

    List<AttachedFile> files = client.attachedFiles("Main - A");

    assertThat(files)
        .extracting(AttachedFile::fileName)
        .containsExactly("f1.pdf", "f2.pdf", "f3.pdf");
    assertThat(files.getFirst())
        .isEqualTo(
            new AttachedFile(
                files.getFirst().name(),
                "f1.pdf",
                FakeErpNext.md5("%PDF 1".getBytes()),
                true,
                "/private/files/f1.pdf",
                "Bank Account",
                "Main - A",
                "Home"));
    assertThat(files.getFirst().toString())
        .isEqualTo("AttachedFile[name=" + files.getFirst().name() + "]");
    FakeHttpServer.Request list = erp.requests().getLast();
    assertThat(list.uri().getQuery())
        .contains(
            "[[\"attached_to_doctype\",\"=\",\"Bank+Account\"],[\"attached_to_name\",\"=\",\"Main+-+A\"]]")
        .contains("content_hash", "is_private", "file_url", "folder")
        .doesNotContain("content\"");
  }

  @Test
  void attachesAPrivateFileToTheBankAccountInTheFolderAsBase64() throws Exception {
    byte[] content = {'%', 'P', 'D', 'F', 0, (byte) 0xff};

    AttachedFile file = client.attachPrivate("Main - A", "Home/Kontoauszüge", "a.pdf", content);

    JsonNode body = JsonMapper.builder().build().readTree(erp.requests().getLast().body());
    assertThat(erp.requests().getLast().uri().getPath())
        .isEqualTo("/api/method/frappe.client.attach_file");
    assertThat(body.get("filedata").asString())
        .isEqualTo(java.util.Base64.getEncoder().encodeToString(content));
    assertThat(body.get("decode_base64").asInt()).isEqualTo(1);
    assertThat(body.get("is_private").asInt()).isEqualTo(1);
    assertThat(body.get("doctype").asString()).isEqualTo("Bank Account");
    assertThat(body.get("docname").asString()).isEqualTo("Main - A");
    assertThat(body.get("folder").asString()).isEqualTo("Home/Kontoauszüge");
    assertThat(body.get("filename").asString()).isEqualTo("a.pdf");
    assertThat(erp.content(file.name())).isEqualTo(content);
    assertThat(file.contentHash()).isEqualTo(FakeErpNext.md5(content));
  }

  @Test
  void anAttachmentWithoutWriteAccessIsRejectedWithItsCauseAndOtherFailuresStayAsTheyAre() {
    erp.refuseAttachmentsTo("Main - A");

    assertThatThrownBy(() -> client.attachPrivate("Main - A", "Home", "a.pdf", new byte[] {1}))
        .isInstanceOfSatisfying(
            ErpNextException.class,
            e -> {
              assertThat(e.kind()).isEqualTo(Kind.REJECTED);
              assertThat(e.status()).isEqualTo(403);
            })
        .hasMessage(
            "ERPNext company-a refused to attach a statement to the bank account (HTTP 403); the"
                + " service user needs write access to this Bank Account");

    erp.override(request -> Response.json(503, "{}"));
    assertThatThrownBy(() -> client.attachPrivate("Main - A", "Home", "a.pdf", new byte[] {1}))
        .isInstanceOfSatisfying(
            ErpNextException.class,
            e -> {
              assertThat(e.kind()).isEqualTo(Kind.UNAVAILABLE);
              assertThat(e.status()).isEqualTo(503);
            });

    erp.override(request -> Response.json(200, "{\"message\":\"ok\"}"));
    assertThatThrownBy(() -> client.attachPrivate("Main - A", "Home", "a.pdf", new byte[] {1}))
        .hasMessage("ERPNext company-a answered with something Bankbote cannot read");
  }

  @Test
  void aPdfFrappeCannotReadIsRejectedAndOtherServerErrorsMakeTheTargetUnavailable() {
    erp.override(request -> Response.json(500, "{\"exc_type\":\"PdfReadError\"}"));
    assertThatThrownBy(() -> client.attachPrivate("Main - A", "Home", "a.pdf", new byte[] {1}))
        .isInstanceOfSatisfying(
            ErpNextException.class, e -> assertThat(e.kind()).isEqualTo(Kind.REJECTED))
        .hasMessage("ERPNext company-a cannot read the file as a PDF (HTTP 500, PdfReadError)");

    erp.override(request -> Response.json(500, "{\"exc_type\":\"ValidationError\"}"));
    assertThatThrownBy(() -> client.attachPrivate("Main - A", "Home", "a.pdf", new byte[] {1}))
        .isInstanceOfSatisfying(
            ErpNextException.class, e -> assertThat(e.kind()).isEqualTo(Kind.UNAVAILABLE));

    erp.override(request -> Response.json(500, "<html>"));
    assertThatThrownBy(() -> client.attachPrivate("Main - A", "Home", "a.pdf", new byte[] {1}))
        .hasMessage("ERPNext company-a is unavailable (HTTP 500)");
  }

  @Test
  void findsAnExistingFolderAndCreatesMissingLevelsBelowHome() throws Exception {
    erp.folder("Home/Bank");

    assertThat(client.ensureFolder("Home")).isFalse();
    assertThat(erp.requests()).isEmpty();
    assertThat(client.ensureFolder("Home/Bank")).isFalse();
    assertThat(client.ensureFolder("Home/Bank/Auszüge 2026")).isTrue();
    assertThat(client.ensureFolder("Home/Neu/Auszüge")).isTrue();

    assertThat(erp.files())
        .extracting(doc -> doc.get("name").asString())
        .containsExactly("Home/Bank", "Home/Bank/Auszüge 2026", "Home/Neu", "Home/Neu/Auszüge");
    assertThat(erp.requests().getFirst().uri().getRawPath())
        .isEqualTo("/api/resource/File/Home%2FBank");
  }

  @Test
  void aFolderThatIsAFileOrCannotBeCreatedOrReadIsAnError() {
    erp.plainFile("Home/Datei");
    assertThatThrownBy(() -> client.ensureFolder("Home/Datei"))
        .isInstanceOfSatisfying(
            ErpNextException.class, e -> assertThat(e.kind()).isEqualTo(Kind.REJECTED))
        .hasMessage("ERPNext company-a holds Home/Datei as a file, not as a folder");

    erp.refuseFolders();
    assertThatThrownBy(() -> client.ensureFolder("Home/Kontoauszüge"))
        .isInstanceOfSatisfying(ErpNextException.class, e -> assertThat(e.status()).isEqualTo(403))
        .hasMessage(
            "ERPNext company-a does not let the service user create the folder Home/Kontoauszüge"
                + " (HTTP 403); create it there");

    erp.override(request -> request.method().equals("POST") ? Response.json(502, "{}") : null);
    assertThatThrownBy(() -> client.ensureFolder("Home/Kontoauszüge"))
        .isInstanceOfSatisfying(
            ErpNextException.class, e -> assertThat(e.kind()).isEqualTo(Kind.UNAVAILABLE));

    erp.override(request ->
        request.method().equals("POST")
            ? Response.json(200, "{\"message\":{\"name\":\"Home/Kontoauszüge\",\"is_folder\":0}}")
            : null);
    assertThatThrownBy(() -> client.ensureFolder("Home/Kontoauszüge"))
        .isInstanceOfSatisfying(
            ErpNextException.class, e -> assertThat(e.kind()).isEqualTo(Kind.INCONSISTENT))
        .hasMessage("ERPNext company-a did not create the folder Home/Kontoauszüge");

    erp.override(request ->
        request.method().equals("POST")
            ? Response.json(200, "{\"message\":{\"name\":\"Home/Andere\",\"is_folder\":1}}")
            : null);
    assertThatThrownBy(() -> client.ensureFolder("Home/Kontoauszüge"))
        .hasMessage("ERPNext company-a did not create the folder Home/Kontoauszüge");

    erp.override(request -> Response.json(503, "{}"));
    assertThatThrownBy(() -> client.ensureFolder("Home/Kontoauszüge"))
        .isInstanceOfSatisfying(ErpNextException.class, e -> assertThat(e.status()).isEqualTo(503));
  }

  @Test
  void anErrorCarriesTheHttpStatusOrNone() {
    assertThat(new ErpNextException(Kind.UNAVAILABLE, "x").status()).isZero();
    erp.override(request -> Response.json(409, "{}"));
    assertThatThrownBy(() -> client.companyBankAccounts())
        .isInstanceOfSatisfying(ErpNextException.class, e -> assertThat(e.status()).isEqualTo(409));
    erp.override(request -> Response.json(302, "{}"));
    assertThatThrownBy(() -> client.companyBankAccounts())
        .isInstanceOfSatisfying(ErpNextException.class, e -> assertThat(e.status()).isEqualTo(302));
  }

  private static final byte[] PDF = {
    '%', 'P', 'D', 'F', '-', '1', '.', '4', 0, (byte) 0xff, '\r', '\n'
  };

  @Test
  void checksThePingOfTheBankboteAppWithTheToken() throws Exception {
    erp.withApp();

    client.requireApp();

    assertThat(erp.requests())
        .singleElement()
        .satisfies(request -> {
          assertThat(request.method()).isEqualTo("GET");
          assertThat(request.uri().getRawPath()).isEqualTo("/api/method/bankbote.api.ping");
          assertThat(request.header("Authorization")).isEqualTo("token key-a:secret-a");
        });
  }

  @Test
  void anErpNextWithoutTheAppAnswersThePingAsFrappeDoesAndIsNamedSo() {
    assertThatThrownBy(client::requireApp)
        .isInstanceOfSatisfying(
            ErpNextException.class,
            e -> {
              assertThat(e.kind()).isEqualTo(Kind.REJECTED);
              assertThat(e.status()).isEqualTo(417);
            })
        .hasMessage(
            "ERPNext company-a has no Bankbote app: its ping answered HTTP 417; install the app"
                + " there or use the statement mode attachment");
  }

  @Test
  void anotherApiOfTheAppOrAnUnreadablePingIsRefused() {
    erp.withApp(2);
    assertThatThrownBy(client::requireApp)
        .isInstanceOfSatisfying(
            ErpNextException.class, e -> assertThat(e.kind()).isEqualTo(Kind.INCONSISTENT))
        .hasMessage(
            "ERPNext company-a has the Bankbote app with API 2, but this connector speaks API 1;"
                + " bring both to the same release");

    for (String answer :
        List.of(
            "{\"message\":\"pong\"}",
            "{\"message\":{\"app\":\"other\",\"api\":1}}",
            "{\"message\":{\"app\":\"bankbote\",\"api\":\"1\"}}",
            "{\"message\":{\"app\":\"bankbote\",\"api\":1.0}}",
            "{\"message\":{\"app\":\"bankbote\"}}")) {
      erp.override(request -> Response.json(200, answer));
      assertThatThrownBy(client::requireApp)
          .as(answer)
          .isInstanceOfSatisfying(
              ErpNextException.class, e -> assertThat(e.kind()).isEqualTo(Kind.INCONSISTENT))
          .hasMessage(
              "ERPNext company-a answered the ping of the Bankbote app with something Bankbote"
                  + " cannot read");
    }

    erp.override(request -> Response.json(403, "{}"));
    assertThatThrownBy(client::requireApp)
        .hasMessage("ERPNext company-a rejected the API key (HTTP 403)");
    erp.override(request -> Response.json(503, "{}"));
    assertThatThrownBy(client::requireApp)
        .isInstanceOfSatisfying(
            ErpNextException.class, e -> assertThat(e.kind()).isEqualTo(Kind.UNAVAILABLE))
        .hasMessage("ERPNext company-a is unavailable (HTTP 503)");
  }

  @Test
  void listsTheBankStatementsOfABankAccountPageByPageWithoutTheirFiles() throws Exception {
    client = client(erp.server().uri(), Duration.ofSeconds(5), 2);
    erp.withApp().bankAccount("Main - A", "DE17123456780000000001", true);
    erp.bankAccount("Savings - A", "DE87123456780000000002", true);
    for (int i = 0; i < 3; i++) {
      client.deliverStatement("Main - A", "2026-00" + i + ".pdf", null, null, pdf("main " + i));
    }
    client.deliverStatement("Savings - A", "2026-001.pdf", null, null, pdf("s"));

    List<StatementDocument> documents = client.statementDocuments("Main - A");

    assertThat(documents)
        .extracting(StatementDocument::contentSha256)
        .containsExactly(
            FakeErpNext.sha256(pdf("main 0")),
            FakeErpNext.sha256(pdf("main 1")),
            FakeErpNext.sha256(pdf("main 2")));
    assertThat(documents).allSatisfy(doc -> assertThat(doc.name()).matches("[a-z0-9]{10}"));
    List<FakeHttpServer.Request> lists =
        erp.requests().stream().filter(r -> r.method().equals("GET")).toList();
    assertThat(lists).hasSize(2);
    assertThat(lists.getFirst().uri().getRawPath()).isEqualTo("/api/resource/Bank%20Statement");
    assertThat(lists.getFirst().uri().getQuery())
        .contains("filters=[[\"bank_account\",\"=\",\"Main+-+A\"]]")
        .contains("fields=[\"name\",\"content_sha256\"]");
  }

  @Test
  void aListOfBankStatementsWithoutReadRightsNamesTheRoleAndOtherFailuresStay() {
    erp.override(request -> Response.json(403, "{\"exc_type\":\"PermissionError\"}"));
    assertThatThrownBy(() -> client.statementDocuments("Main - A"))
        .isInstanceOfSatisfying(
            ErpNextException.class,
            e -> {
              assertThat(e.kind()).isEqualTo(Kind.REJECTED);
              assertThat(e.status()).isEqualTo(403);
            })
        .hasMessage(
            "ERPNext company-a does not let the service user read Bank Statement (HTTP 403); give"
                + " it the role Bankbote of the app");

    erp.override(request -> Response.json(502, "{}"));
    assertThatThrownBy(() -> client.statementDocuments("Main - A"))
        .hasMessage("ERPNext company-a is unavailable (HTTP 502)");
  }

  @Test
  void deliversAStatementAsMultipartFormWithYearAndNumberAndReadsTheAnswer() throws Exception {
    erp.withApp().bankAccount("Main - A", "DE17123456780000000001", true);

    DeliveredStatement delivered =
        client.deliverStatement(
            "Main - A",
            "2026-010.pdf",
            "2026/2026-010.pdf",
            new com.encircle360.oss.bankbote.statements.StatementNumber(2026, 10),
            PDF);

    assertThat(delivered.created()).isTrue();
    assertThat(delivered.name()).matches("[a-z0-9]{10}");
    assertThat(delivered.bankAccount()).isEqualTo("Main - A");
    assertThat(delivered.contentSha256()).isEqualTo(FakeErpNext.sha256(PDF));
    assertThat(delivered.fileUrl()).isEqualTo("/private/files/2026-010.pdf");
    assertThat(delivered.privateFile()).isTrue();
    assertThat(delivered.toString()).isEqualTo("DeliveredStatement[name=" + delivered.name() + "]");
    FakeHttpServer.Request request = erp.requests().getFirst();
    assertThat(request.method()).isEqualTo("POST");
    assertThat(request.uri().getRawPath()).isEqualTo("/api/method/bankbote.api.deliver_statement");
    assertThat(request.header("Authorization")).isEqualTo("token key-a:secret-a");
    assertThat(request.header("Content-Type"))
        .matches("multipart/form-data; boundary=bankbote-[0-9a-f]{32}");
    Map<String, FakeErpNext.Part> form = FakeErpNext.multipart(request);
    assertThat(form.keySet())
        .containsExactly(
            "bank_account", "source_path", "statement_year", "statement_number", "file");
    assertThat(form.get("bank_account").text()).isEqualTo("Main - A");
    assertThat(form.get("source_path").text()).isEqualTo("2026/2026-010.pdf");
    assertThat(form.get("statement_year").text()).isEqualTo("2026");
    assertThat(form.get("statement_number").text()).isEqualTo("10");
    assertThat(form.get("file").fileName()).isEqualTo("2026-010.pdf");
    assertThat(form.get("file").content()).isEqualTo(PDF);
    assertThat(request.body())
        .contains(
            "Content-Disposition: form-data; name=\"file\"; filename=\"2026-010.pdf\"\r\n"
                + "Content-Type: application/octet-stream\r\n\r\n")
        .doesNotContain("filename*");
    assertThat(erp.statementContent(delivered.name())).isEqualTo(PDF);

    DeliveredStatement again =
        client.deliverStatement("Main - A", "copy.pdf", "copy.pdf", null, PDF);

    assertThat(again.created()).isFalse();
    assertThat(again.name()).isEqualTo(delivered.name());
    assertThat(FakeErpNext.multipart(erp.requests().getLast()).keySet())
        .containsExactly("bank_account", "source_path", "file");
    assertThat(erp.bankStatements()).hasSize(1);
  }

  @Test
  void aFileNameBeyondPlainAsciiGoesInFullAsFilenameStarAndPlainAsFilename() throws Exception {
    erp.withApp().bankAccount("Main - A", "DE17123456780000000001", true);
    String name = "Kontoauszug März 2026 ~|^_`!#$&+-.z€Z9=.pdf";

    client.deliverStatement("Main - A", name, name, null, PDF);

    FakeHttpServer.Request request = erp.requests().getFirst();
    assertThat(request.body())
        .contains(
            "filename=\"Kontoauszug M_rz 2026 ~|^_`!#$&+-.z_Z9=.pdf\"; filename*=UTF-8''"
                + "Kontoauszug%20M%C3%A4rz%202026%20~|^_`!#$&+-.z%E2%82%ACZ9%3D.pdf");
    assertThat(FakeErpNext.multipart(request).get("file").fileName()).isEqualTo(name);
    assertThat(erp.bankStatements().getFirst().get("file_name").asString()).isEqualTo(name);
  }

  @Test
  void quotesBackslashesAndControlCharactersNeverReachTheQuotedFileName() {
    erp.withApp().bankAccount("Main - A", "DE17123456780000000001", true);
    String name = "Auszug \"1\"\\\t:.pdf";

    assertThatThrownBy(() -> client.deliverStatement("Main - A", name, "a.pdf", null, PDF))
        .hasMessage("ERPNext company-a rejected the request (HTTP 417, ValidationError)");

    assertThat(erp.requests().getFirst().body())
        .contains("filename=\"Auszug _1___:.pdf\"; filename*=UTF-8''Auszug%20%221%22%5C%09%3A.pdf");
  }

  @Test
  void aStatementTheAppRefusesNamesTheCauseAndOtherFailuresStayAsTheyAre() {
    erp.withApp()
        .bankAccount("Main - A", "DE17123456780000000001", true)
        .bankAccount("Supplier - A", "DE87123456780000000002", false)
        .bankAccount("Refused - A", "DE60123456780000000003", true)
        .refuseStatementsFor("Refused - A");

    assertThatThrownBy(() -> client.deliverStatement("Refused - A", "a.pdf", "a.pdf", null, PDF))
        .isInstanceOfSatisfying(
            ErpNextException.class,
            e -> {
              assertThat(e.kind()).isEqualTo(Kind.REJECTED);
              assertThat(e.status()).isEqualTo(403);
            })
        .hasMessage(
            "ERPNext company-a refused a statement of the bank account (HTTP 403); the service user"
                + " needs the role Bankbote of the app and read access to this Bank Account");
    assertThatThrownBy(() -> client.deliverStatement("Gone - A", "a.pdf", "a.pdf", null, PDF))
        .isInstanceOfSatisfying(
            ErpNextException.class,
            e -> {
              assertThat(e.kind()).isEqualTo(Kind.REJECTED);
              assertThat(e.status()).isEqualTo(404);
            })
        .hasMessage("ERPNext company-a does not find the bank account of a statement (HTTP 404)");
    assertThatThrownBy(() -> client.deliverStatement("Supplier - A", "a.pdf", "a.pdf", null, PDF))
        .isInstanceOfSatisfying(ErpNextException.class, e -> assertThat(e.status()).isEqualTo(417))
        .hasMessage("ERPNext company-a rejected the request (HTTP 417, ValidationError)");
    assertThatThrownBy(
            () -> client.deliverStatement("Main - A", "a.pdf", "a.pdf", null, new byte[0]))
        .hasMessage("ERPNext company-a rejected the request (HTTP 417, ValidationError)");
    assertThatThrownBy(() ->
            client.deliverStatement("Main - A", "a.pdf", "a.pdf", null, "kein PDF".getBytes(UTF_8)))
        .isInstanceOfSatisfying(
            ErpNextException.class,
            e -> {
              assertThat(e.kind()).isEqualTo(Kind.REJECTED);
              assertThat(e.status()).isEqualTo(417);
            })
        .hasMessage("ERPNext company-a rejected the request (HTTP 417, ValidationError)");
    assertThatThrownBy(() ->
            client.deliverStatement(
                "Main - A",
                "2026-001.pdf",
                "2026/2026-001.pdf",
                new com.encircle360.oss.bankbote.statements.StatementNumber(2026, 0),
                PDF))
        .hasMessage("ERPNext company-a rejected the request (HTTP 417, ValidationError)");

    erp.maxRequestSize(100);
    assertThatThrownBy(
            () -> client.deliverStatement("Main - A", "a.pdf", "a.pdf", null, new byte[200]))
        .isInstanceOfSatisfying(
            ErpNextException.class,
            e -> {
              assertThat(e.kind()).isEqualTo(Kind.REJECTED);
              assertThat(e.status()).isEqualTo(413);
            })
        .hasMessage(
            "ERPNext company-a refused a statement as larger than the site accepts (HTTP 413);"
                + " raise max_file_size of the site or lower bankbote.statements.max-size");

    erp.override(request -> Response.json(503, "{}"));
    assertThatThrownBy(() -> client.deliverStatement("Main - A", "a.pdf", "a.pdf", null, PDF))
        .isInstanceOfSatisfying(
            ErpNextException.class, e -> assertThat(e.kind()).isEqualTo(Kind.UNAVAILABLE));
    erp.override(request -> Response.json(401, "{}"));
    assertThatThrownBy(() -> client.deliverStatement("Main - A", "a.pdf", "a.pdf", null, PDF))
        .hasMessage("ERPNext company-a rejected the API key (HTTP 401)");
  }

  @Test
  void anAnswerWithoutCreatedAsABooleanIsUnreadable() {
    for (String answer :
        List.of(
            "{\"message\":{\"name\":\"BST-1\"}}",
            "{\"message\":{\"name\":\"BST-1\",\"created\":1}}",
            "{\"message\":\"ok\"}")) {
      erp.override(request -> Response.json(200, answer));
      assertThatThrownBy(() -> client.deliverStatement("Main - A", "a.pdf", "a.pdf", null, PDF))
          .as(answer)
          .hasMessage("ERPNext company-a answered with something Bankbote cannot read");
    }
    erp.override(request -> Response.json(200, "{\"message\":{\"created\":false}}"));
    assertThat(
            org.assertj.core.api.Assertions.catchThrowable(
                () -> client.deliverStatement("Main - A", "a.pdf", "a.pdf", null, PDF)))
        .isNull();
  }

  @Test
  void aStatementNeverFollowsARedirectAndNeverSendsTheTokenElsewhere() {
    try (FakeHttpServer elsewhere = FakeHttpServer.http()) {
      erp.override(request ->
          new Response(
              308,
              "text/plain",
              "",
              Map.of("Location", elsewhere.uri() + request.uri().toString())));

      assertThatThrownBy(() -> client.deliverStatement("Main - A", "a.pdf", "a.pdf", null, PDF))
          .hasMessage(
              "ERPNext company-a answered with a redirect (HTTP 308), which Bankbote does not follow");
      assertThatThrownBy(client::requireApp)
          .hasMessage(
              "ERPNext company-a answered with a redirect (HTTP 308), which Bankbote does not follow");
      assertThat(elsewhere.requests()).isEmpty();
    }
  }

  @Test
  void sendsTheStructuredFieldsItIsGivenInTheInsertBesideTheFieldsOfErpNext() throws Exception {
    erp.withApp();
    Map<String, String> fields = new java.util.LinkedHashMap<>();
    fields.put(StructuredFields.END_TO_END_ID, "E2E-1");
    fields.put(StructuredFields.TRANSACTION_CODE, "105");
    BankTransactionDocument document = document("b1-c-1");
    BankTransactionDocument structured =
        new BankTransactionDocument(
            document.date(),
            document.bankAccount(),
            document.currency(),
            document.description(),
            document.referenceNumber(),
            document.transactionId(),
            document.deposit(),
            document.withdrawal(),
            document.transactionType(),
            document.bankPartyName(),
            document.bankPartyIban(),
            document.bankPartyAccountNumber(),
            fields);
    fields.clear();

    client.insertSubmitted(structured);

    JsonNode body = JsonMapper.builder().build().readTree(erp.requests().getLast().body());
    assertThat(body.get("bankbote_end_to_end_id").asString()).isEqualTo("E2E-1");
    assertThat(body.get("bankbote_transaction_code").asString()).isEqualTo("105");
    assertThat(body.get("reference_number").asString()).isEqualTo("E2E-1");
    assertThat(erp.transactions().getFirst().get("bankbote_transaction_code").asString())
        .isEqualTo("105");
    assertThat(structured.structuredFields())
        .containsExactly(
            Map.entry(StructuredFields.END_TO_END_ID, "E2E-1"),
            Map.entry(StructuredFields.TRANSACTION_CODE, "105"));
    assertThat(structured.toString()).isEqualTo("BankTransactionDocument[transactionId=b1-c-1]");
    assertThat(document.structuredFields()).isEmpty();
  }

  @Test
  void thePingNamesTheCustomFieldsOfBankTransactionTheAppHolds() throws Exception {
    erp.withApp();

    BankboteApp app = client.ping();

    assertThat(app.refusal()).isNull();
    assertThat(app.withoutFields()).isNull();
    assertThat(app.bankTransactionFields()).isEqualTo(FakeErpNext.APP_FIELDS);
    assertThat(StructuredFields.FILLED).isSubsetOf(FakeErpNext.APP_FIELDS);
    app.require();
  }

  @Test
  void aPingWithoutTheAppNamesNoFieldsAndKeepsTheRefusalForTheStatements() throws Exception {
    BankboteApp app = client.ping();

    assertThat(app.bankTransactionFields()).isEmpty();
    assertThat(app.withoutFields()).isEqualTo("it has no Bankbote app");
    assertThat(app.refusal().kind()).isEqualTo(Kind.REJECTED);
    assertThat(app.refusal().status()).isEqualTo(417);
    assertThatThrownBy(app::require).isSameAs(app.refusal());
  }

  @Test
  void anOlderAppAnotherApiAndAnAnswerBankboteCannotReadNameNoFieldsWithoutAnError()
      throws Exception {
    erp.withApp(1, null);
    BankboteApp older = client.ping();
    assertThat(older.refusal()).isNull();
    assertThat(older.bankTransactionFields()).isEmpty();
    assertThat(older.withoutFields()).isEqualTo("its Bankbote app is older and has none");

    erp.withApp(2);
    BankboteApp other = client.ping();
    assertThat(other.bankTransactionFields()).isEmpty();
    assertThat(other.withoutFields()).isEqualTo("its Bankbote app speaks API 2");
    assertThat(other.refusal().kind()).isEqualTo(Kind.INCONSISTENT);

    for (String answer :
        List.of(
            "<html>pong</html>",
            "[]",
            "{\"message\":\"pong\"}",
            "{\"message\":{\"app\":\"other\",\"api\":1}}",
            "{\"message\":{\"app\":\"bankbote\",\"api\":\"1\"}}")) {
      erp.override(request -> Response.json(200, answer));
      BankboteApp unreadable = client.ping();
      assertThat(unreadable.bankTransactionFields()).as(answer).isEmpty();
      assertThat(unreadable.withoutFields())
          .as(answer)
          .isEqualTo("its Bankbote app answered the ping with something Bankbote cannot read");
      assertThat(unreadable.refusal())
          .as(answer)
          .hasMessage(
              "ERPNext company-a answered the ping of the Bankbote app with something Bankbote"
                  + " cannot read");
    }
    for (String fields : List.of("\"bankbote_end_to_end_id\"", "[\"bankbote_end_to_end_id\",1]")) {
      erp.override(request ->
          Response.json(
              200,
              "{\"message\":{\"app\":\"bankbote\",\"api\":1,\"bank_transaction_fields\":"
                  + fields
                  + "}}"));
      BankboteApp unreadable = client.ping();
      assertThat(unreadable.refusal()).as(fields).isNull();
      assertThat(unreadable.bankTransactionFields()).as(fields).isEmpty();
      assertThat(unreadable.withoutFields())
          .as(fields)
          .isEqualTo("its Bankbote app names them in a way Bankbote cannot read");
    }
  }

  @Test
  void aPingThatCannotBeAnsweredFailsAsAnyOtherRequest() {
    erp.override(request -> Response.json(503, "{}"));
    assertThatThrownBy(client::ping)
        .isInstanceOfSatisfying(
            ErpNextException.class, e -> assertThat(e.kind()).isEqualTo(Kind.UNAVAILABLE));
    erp.override(request -> Response.json(401, "{}"));
    assertThatThrownBy(client::ping)
        .isInstanceOfSatisfying(
            ErpNextException.class, e -> assertThat(e.kind()).isEqualTo(Kind.AUTHENTICATION));
  }
}
