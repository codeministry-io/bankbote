package com.encircle360.oss.bankbote.delivery;

import static com.encircle360.oss.bankbote.testing.FakeStatements.pdf;
import static org.assertj.core.api.Assertions.assertThat;

import com.encircle360.oss.bankbote.account.Iban;
import com.encircle360.oss.bankbote.erpnext.ErpNextClient;
import com.encircle360.oss.bankbote.secret.Secret;
import com.encircle360.oss.bankbote.statements.UnmappedDirectory;
import com.encircle360.oss.bankbote.testing.FakeErpNext;
import com.encircle360.oss.bankbote.testing.FakeHttpServer.Request;
import com.encircle360.oss.bankbote.testing.FakeHttpServer.Response;
import com.encircle360.oss.bankbote.testing.FakeSource;
import com.encircle360.oss.bankbote.testing.FakeStatements;
import com.encircle360.oss.bankbote.tls.TlsContexts;
import java.io.IOException;
import java.io.UncheckedIOException;
import java.nio.file.AccessDeniedException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Clock;
import java.time.Duration;
import java.time.Instant;
import java.time.LocalDate;
import java.time.ZoneId;
import java.util.ArrayList;
import java.util.List;
import java.util.function.UnaryOperator;
import java.util.stream.Stream;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.junit.jupiter.api.io.TempDir;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.Arguments;
import org.junit.jupiter.params.provider.MethodSource;
import org.springframework.boot.test.system.CapturedOutput;
import org.springframework.boot.test.system.OutputCaptureExtension;
import tools.jackson.databind.node.ObjectNode;

/** The statements of a run: after the transactions, per target and account, idempotent. */
@ExtendWith(OutputCaptureExtension.class)
class StatementDeliveryTest {

  static final String A1 = "DE17123456780000000001";
  static final String A2 = "DE87123456780000000002";
  static final String B1 = "DE60123456780000000003";
  static final String FOLDER = "Home/Kontoauszüge";
  static final LocalDate FROM = LocalDate.of(2026, 11, 13);
  private static final Clock CLOCK =
      Clock.fixed(Instant.parse("2026-11-27T09:00:00Z"), ZoneId.of("Europe/Berlin"));

  @TempDir Path dir;
  private final List<AutoCloseable> closeables = new ArrayList<>();
  private final FakeSource source = new FakeSource();
  private final FakeStatements statements = new FakeStatements();

  @AfterEach
  void close() throws Exception {
    for (AutoCloseable closeable : closeables) {
      closeable.close();
    }
  }

  private FakeErpNext erp(String name) {
    FakeErpNext erp = new FakeErpNext("key-" + name, "secret-" + name);
    closeables.add(erp);
    return erp;
  }

  private ErpNextClient client(String name, FakeErpNext erp) {
    try {
      return new ErpNextClient(
          name,
          erp.server().uri(),
          Secret.fromFile(Files.writeString(dir.resolve(name + ".key"), "key-" + name)),
          Secret.fromFile(Files.writeString(dir.resolve(name + ".secret"), "secret-" + name)),
          TlsContexts.system(),
          Duration.ofSeconds(5),
          Duration.ofSeconds(5));
    } catch (IOException e) {
      throw new UncheckedIOException(e);
    }
  }

  private Delivery delivery(List<Route> routes, String folder, ErpNextClient... clients) {
    return new Delivery(
        source, routes, List.of(clients), CLOCK, new Delivery.Statements(statements, folder));
  }

  private Delivery delivery(List<Route> routes, ErpNextClient... clients) {
    return delivery(routes, FOLDER, clients);
  }

  private static Route route(String iban, String target) {
    return new Route(Iban.parse(iban), target);
  }

  private static AccountReport account(RunReport report, String target, String iban) {
    return report.targets().stream()
        .filter(t -> t.name().equals(target))
        .flatMap(t -> t.accounts().stream())
        .filter(a -> a.iban().equals(Iban.parse(iban).masked()))
        .findFirst()
        .orElseThrow();
  }

  private static List<String> attachedTo(FakeErpNext erp) {
    return erp.attachments().stream().map(doc -> doc.get("attached_to_name").asString()).toList();
  }

  private static long uploads(FakeErpNext erp) {
    return erp.requests().stream()
        .filter(r -> r.uri().getPath().equals("/api/method/frappe.client.attach_file"))
        .count();
  }

  @Test
  void withoutStatementsARunReportsNoneAndAsksErpNextForNoFile() {
    FakeErpNext a = erp("a").bankAccount("Main - A", A1, true);
    source.account("1", A1).booked("1", "11", "2026-11-20", "-10.00");
    statements.statement(A1, "2026-001.pdf", pdf("A1 1"));

    RunReport report =
        new Delivery(source, List.of(route(A1, "a")), List.of(client("a", a)), CLOCK).run(FROM);

    assertThat(account(report, "a", A1).statements()).isNull();
    assertThat(report.unmappedStatements()).isNull();
    assertThat(report.successful()).isTrue();
    assertThat(statements.scanned()).isEmpty();
    assertThat(a.requests()).noneMatch(r -> r.uri().getPath().contains("File"));
  }

  @Test
  void attachesTheStatementsOfEachAccountPrivatelyToItsBankAccountAfterAllTransactions() {
    FakeErpNext a = erp("a").bankAccount("Main - A", A1, true).bankAccount("Savings - A", A2, true);
    FakeErpNext b = erp("b").bankAccount("Main - B", B1, true);
    source
        .account("1", A1)
        .account("2", A2)
        .account("3", B1)
        .booked("1", "11", "2026-11-20", "-10.00")
        .booked("2", "21", "2026-11-21", "20.00")
        .booked("3", "31", "2026-11-22", "30.00");
    statements
        .statement(A1, "2026-001.pdf", pdf("A1 1"))
        .statement(A1, "2026-002.pdf", pdf("A1 2"))
        .statement(A2, "2026-001.pdf", pdf("A2 1"))
        .statement(B1, "2026-001.pdf", pdf("B1 1"));

    RunReport report =
        delivery(
                List.of(route(A1, "a"), route(A2, "a"), route(B1, "b")),
                client("a", a),
                client("b", b))
            .run(FROM);

    assertThat(account(report, "a", A1).statements())
        .isEqualTo(new StatementReport(2, 2, 0, 0, 0, null));
    assertThat(account(report, "a", A2).statements())
        .isEqualTo(new StatementReport(1, 1, 0, 0, 0, null));
    assertThat(account(report, "b", B1).statements())
        .isEqualTo(new StatementReport(1, 1, 0, 0, 0, null));
    assertThat(report.successful()).isTrue();
    assertThat(attachedTo(a)).containsExactly("Main - A", "Main - A", "Savings - A");
    assertThat(attachedTo(b)).containsExactly("Main - B");
    assertThat(a.attachments())
        .extracting(doc -> doc.get("file_name").asString())
        .containsExactly(A1 + "_2026-001.pdf", A1 + "_2026-002.pdf", A2 + "_2026-001.pdf");
    assertThat(a.attachments())
        .allSatisfy(doc -> {
          assertThat(doc.get("is_private").asInt()).isEqualTo(1);
          assertThat(doc.get("folder").asString()).isEqualTo(FOLDER);
          assertThat(doc.get("attached_to_doctype").asString()).isEqualTo("Bank Account");
        });
    assertThat(b.content(b.attachments().getFirst().get("name").asString())).isEqualTo(pdf("B1 1"));
    assertThat(a.files())
        .anySatisfy(doc -> assertThat(doc.get("name").asString()).isEqualTo(FOLDER));
    List<String> paths =
        a.requests().stream().map(r -> r.method() + " " + r.uri().getPath()).toList();
    assertThat(paths.lastIndexOf("POST /api/resource/Bank%20Transaction"))
        .isLessThan(paths.indexOf("GET /api/resource/File/Home/Kontoauszüge"));
    assertThat(paths.stream().filter(p -> p.contains("create_new_folder"))).hasSize(1);
  }

  @Test
  void aSecondRunUploadsNothingAndCountsWhatTheBankAccountHolds() {
    FakeErpNext a = erp("a").bankAccount("Main - A", A1, true).folder(FOLDER);
    source.account("1", A1);
    statements
        .statement(A1, "2026-001.pdf", pdf("A1 1"))
        .statement(A1, "2026-002.pdf", pdf("A1 2"));
    Delivery delivery = delivery(List.of(route(A1, "a")), client("a", a));

    delivery.run(FROM);
    RunReport second = delivery.run(FROM);

    assertThat(account(second, "a", A1).statements())
        .isEqualTo(new StatementReport(2, 0, 2, 0, 0, null));
    assertThat(uploads(a)).isEqualTo(2);
    assertThat(a.attachments()).hasSize(2);
    assertThat(a.requests()).noneMatch(r -> r.uri().getPath().contains("create_new_folder"));
  }

  @Test
  void theSameStatementForTwoAccountsGoesToBothAndTwiceTheSameContentOnce() {
    FakeErpNext a = erp("a").bankAccount("Main - A", A1, true).bankAccount("Savings - A", A2, true);
    source.account("1", A1).account("2", A2);
    statements
        .statement(A1, "2026-010.pdf", pdf("same"))
        .statement(A1, "copy/2026-010.pdf", pdf("same"))
        .statement(A2, "2026-010.pdf", pdf("same"));

    RunReport report = delivery(List.of(route(A1, "a"), route(A2, "a")), client("a", a)).run(FROM);

    assertThat(account(report, "a", A1).statements())
        .isEqualTo(new StatementReport(2, 1, 1, 0, 0, null));
    assertThat(account(report, "a", A2).statements())
        .isEqualTo(new StatementReport(1, 1, 0, 0, 0, null));
    assertThat(attachedTo(a)).containsExactly("Main - A", "Savings - A");
  }

  @Test
  void aStatementWhoseFileDocumentWasDeletedIsUploadedAgain() {
    FakeErpNext a = erp("a").bankAccount("Main - A", A1, true);
    source.account("1", A1);
    statements.statement(A1, "2026-001.pdf", pdf("A1 1"));
    Delivery delivery = delivery(List.of(route(A1, "a")), client("a", a));
    delivery.run(FROM);

    a.deleteFile(a.attachments().getFirst().get("name").asString());
    RunReport again = delivery.run(FROM);

    assertThat(account(again, "a", A1).statements())
        .isEqualTo(new StatementReport(1, 1, 0, 0, 0, null));
    assertThat(a.attachments()).hasSize(1);
  }

  @Test
  void createsEveryMissingLevelOfANestedFolderAndUsesHomeAsItIs() {
    FakeErpNext a = erp("a").bankAccount("Main - A", A1, true);
    FakeErpNext b = erp("b").bankAccount("Main - B", B1, true);
    source.account("1", A1).account("3", B1);
    statements.statement(A1, "2026-001.pdf", pdf("A1")).statement(B1, "2026-001.pdf", pdf("B1"));

    delivery(List.of(route(A1, "a")), "Home/Bank/Auszüge", client("a", a)).run(FROM);
    delivery(List.of(route(B1, "b")), "Home", client("b", b)).run(FROM);

    assertThat(a.files())
        .filteredOn(doc -> doc.get("is_folder").asInt() == 1)
        .extracting(doc -> doc.get("name").asString())
        .containsExactly("Home/Bank", "Home/Bank/Auszüge");
    assertThat(a.attachments().getFirst().get("folder").asString()).isEqualTo("Home/Bank/Auszüge");
    assertThat(b.attachments().getFirst().get("folder").asString()).isEqualTo("Home");
    assertThat(b.requests()).noneMatch(r -> r.uri().getPath().contains("Home"));
  }

  @Test
  void aFolderThatCannotBeCreatedStopsTheStatementsOfTheTargetButNoTransaction() {
    FakeErpNext a = erp("a").bankAccount("Main - A", A1, true).bankAccount("Savings - A", A2, true);
    a.refuseFolders();
    source.account("1", A1).account("2", A2).booked("2", "21", "2026-11-21", "20.00");
    statements.statement(A1, "2026-001.pdf", pdf("A1")).statement(A2, "2026-001.pdf", pdf("A2"));

    RunReport report = delivery(List.of(route(A1, "a"), route(A2, "a")), client("a", a)).run(FROM);

    String message =
        "ERPNext a does not let the service user create the folder "
            + FOLDER
            + " (HTTP 403);"
            + " create it there";
    assertThat(account(report, "a", A1).statements())
        .isEqualTo(new StatementReport(1, 0, 0, 0, 1, message));
    assertThat(account(report, "a", A2).statements())
        .isEqualTo(new StatementReport(1, 0, 0, 0, 1, message));
    assertThat(account(report, "a", A2).delivered()).isEqualTo(1);
    assertThat(report.successful()).isFalse();
    assertThat(report.transactionsSuccessful()).isTrue();
    assertThat(uploads(a)).isZero();
  }

  @Test
  void aFileInPlaceOfTheFolderStopsTheStatementsOfTheTarget() {
    FakeErpNext a = erp("a").bankAccount("Main - A", A1, true).plainFile(FOLDER);
    source.account("1", A1);
    statements.statement(A1, "2026-001.pdf", pdf("A1"));

    RunReport report = delivery(List.of(route(A1, "a")), client("a", a)).run(FROM);

    assertThat(account(report, "a", A1).statements().error())
        .isEqualTo("ERPNext a holds " + FOLDER + " as a file, not as a folder");
    assertThat(uploads(a)).isZero();
  }

  @Test
  void statementsOfUnmappedAndUnknownDirectoriesAreReportedAndNeverDelivered() {
    FakeErpNext a = erp("a").bankAccount("Main - A", A1, true);
    source.account("1", A1);
    statements.unmapped("DE06…0005", 2).unmapped("none", 1);

    RunReport report = delivery(List.of(route(A1, "a")), client("a", a)).run(FROM);

    assertThat(report.unmappedStatements())
        .containsExactly(new UnmappedDirectory("DE06…0005", 2), new UnmappedDirectory("none", 1));
    assertThat(account(report, "a", A1).statements())
        .isEqualTo(new StatementReport(0, 0, 0, 0, 0, null));
    assertThat(report.successful()).isTrue();
    assertThat(a.requests()).noneMatch(r -> r.uri().getPath().contains("File"));
  }

  @Test
  void anUnreadableStatementsDirectoryLeavesTheUnmappedListEmpty(CapturedOutput output) {
    FakeErpNext a = erp("a").bankAccount("Main - A", A1, true);
    source.account("1", A1);
    statements.failUnmapped(new AccessDeniedException("/statements"));

    RunReport report = delivery(List.of(route(A1, "a")), client("a", a)).run(FROM);

    assertThat(report.unmappedStatements()).isEmpty();
    assertThat(output.getAll())
        .contains(
            "the statements directory cannot be read for unmapped accounts:"
                + " AccessDeniedException");
  }

  @Test
  void aStoppedTargetGetsNoStatementsInThisRun() {
    FakeErpNext a = erp("a").bankAccount("Main - A", A1, true);
    a.override(request ->
        request.method().equals("POST") && request.uri().getRawPath().contains("Bank%20Transaction")
            ? Response.json(503, "{}")
            : null);
    source.account("1", A1).booked("1", "11", "2026-11-20", "-10.00");
    statements.statement(A1, "2026-001.pdf", pdf("A1"));

    RunReport report = delivery(List.of(route(A1, "a")), client("a", a)).run(FROM);

    assertThat(account(report, "a", A1).statements())
        .isEqualTo(new StatementReport(1, 0, 0, 0, 1, "ERPNext a is unavailable (HTTP 503)"));
    assertThat(a.requests()).noneMatch(r -> r.uri().getPath().contains("File"));
  }

  @Test
  void anUnavailableErpNextStopsTheStatementsOfTheTargetAndKeepsTheTransactions(
      CapturedOutput output) {
    FakeErpNext a = erp("a").bankAccount("Main - A", A1, true).bankAccount("Savings - A", A2, true);
    a.folder(FOLDER)
        .override(request ->
            request.uri().getPath().equals("/api/resource/File") ? Response.json(502, "{}") : null);
    source
        .account("1", A1)
        .account("2", A2)
        .booked("1", "11", "2026-11-20", "-10.00")
        .booked("2", "21", "2026-11-21", "20.00");
    statements.statement(A1, "2026-001.pdf", pdf("A1")).statement(A2, "2026-001.pdf", pdf("A2"));

    RunReport report = delivery(List.of(route(A1, "a"), route(A2, "a")), client("a", a)).run(FROM);

    String message = "ERPNext a is unavailable (HTTP 502)";
    assertThat(account(report, "a", A1).statements())
        .isEqualTo(new StatementReport(1, 0, 0, 0, 1, message));
    assertThat(account(report, "a", A2).statements())
        .isEqualTo(new StatementReport(1, 0, 0, 0, 1, message));
    assertThat(a.transactions()).hasSize(2);
    assertThat(report.transactionsSuccessful()).isTrue();
    assertThat(report.targets().getFirst().error()).isNull();
    assertThat(output.getAll()).contains("statements to target a stop for this run: " + message);
  }

  @Test
  void anAttachmentErpNextRefusesFailsOnlyThatAccount() {
    FakeErpNext a = erp("a").bankAccount("Main - A", A1, true).bankAccount("Savings - A", A2, true);
    a.refuseAttachmentsTo("Main - A");
    source.account("1", A1).account("2", A2);
    statements
        .statement(A1, "2026-001.pdf", pdf("A1 1"))
        .statement(A1, "2026-002.pdf", pdf("A1 2"))
        .statement(A2, "2026-001.pdf", pdf("A2"));

    RunReport report = delivery(List.of(route(A1, "a"), route(A2, "a")), client("a", a)).run(FROM);

    assertThat(account(report, "a", A1).statements())
        .isEqualTo(
            new StatementReport(
                2,
                0,
                0,
                0,
                2,
                "ERPNext a refused to attach a statement to the bank account (HTTP 403); the"
                    + " service user needs write access to this Bank Account"));
    assertThat(account(report, "a", A2).statements())
        .isEqualTo(new StatementReport(1, 1, 0, 0, 0, null));
    assertThat(uploads(a)).isEqualTo(2);
  }

  @Test
  void aStatementErpNextRejectsFailsAloneAndTheNextIsDelivered() {
    FakeErpNext a = erp("a").bankAccount("Main - A", A1, true).folder(FOLDER);
    a.override(request ->
        request.uri().getPath().equals("/api/method/frappe.client.attach_file")
                && request.body().contains(A1 + "_2026-001.pdf")
            ? Response.json(500, "{\"exc_type\":\"PdfReadError\"}")
            : null);
    source.account("1", A1);
    statements
        .statement(A1, "2026-001.pdf", pdf("broken"))
        .statement(A1, "2026-002.pdf", pdf("A1 2"));

    RunReport report = delivery(List.of(route(A1, "a")), client("a", a)).run(FROM);

    assertThat(account(report, "a", A1).statements())
        .isEqualTo(
            new StatementReport(
                2, 1, 0, 0, 1, "ERPNext a cannot read the file as a PDF (HTTP 500, PdfReadError)"));
  }

  static Stream<Arguments> filesErpNextDidNotKeepAsSent() {
    return Stream.of(
        Arguments.of("public", (UnaryOperator<ObjectNode>) doc -> doc.put("is_private", 0)),
        Arguments.of(
            "served publicly",
            (UnaryOperator<ObjectNode>) doc -> doc.put("file_url", "/files/2026-001.pdf")),
        Arguments.of(
            "attached to nothing",
            (UnaryOperator<ObjectNode>) doc -> doc.put("attached_to_doctype", "")),
        Arguments.of(
            "attached elsewhere",
            (UnaryOperator<ObjectNode>) doc -> doc.put("attached_to_name", "Savings - A")),
        Arguments.of(
            "other content", (UnaryOperator<ObjectNode>) doc -> doc.put("content_hash", "0")),
        Arguments.of("other folder", (UnaryOperator<ObjectNode>) doc -> doc.put("folder", "Home")));
  }

  @ParameterizedTest(name = "{0}")
  @MethodSource("filesErpNextDidNotKeepAsSent")
  void aFileErpNextDidNotKeepPrivateAndAttachedStopsTheStatementsOfTheTarget(
      String change, UnaryOperator<ObjectNode> keep) {
    FakeErpNext a = erp("a").bankAccount("Main - A", A1, true).bankAccount("Savings - A", A2, true);
    a.folder(FOLDER).keepFileAs(keep);
    source.account("1", A1).account("2", A2);
    statements
        .statement(A1, "2026-001.pdf", pdf("A1 1"))
        .statement(A1, "2026-002.pdf", pdf("A1 2"))
        .statement(A2, "2026-001.pdf", pdf("A2"));

    RunReport report = delivery(List.of(route(A1, "a"), route(A2, "a")), client("a", a)).run(FROM);

    String message =
        "ERPNext a did not keep a statement private, attached to its bank account and in the"
            + " folder "
            + FOLDER;
    assertThat(account(report, "a", A1).statements())
        .isEqualTo(new StatementReport(2, 0, 0, 0, 2, message));
    assertThat(account(report, "a", A2).statements())
        .isEqualTo(new StatementReport(1, 0, 0, 0, 1, message));
    assertThat(uploads(a)).isEqualTo(1);
  }

  @Test
  void anAccountWithoutItsBankAccountInErpNextGetsNoStatements() {
    FakeErpNext a = erp("a");
    source.account("1", A1);
    statements.statement(A1, "2026-001.pdf", pdf("A1"));

    RunReport report = delivery(List.of(route(A1, "a")), client("a", a)).run(FROM);

    assertThat(account(report, "a", A1).statements())
        .isEqualTo(
            new StatementReport(
                1, 0, 0, 0, 1, "ERPNext a has no company bank account with this IBAN"));
    assertThat(uploads(a)).isZero();
  }

  @Test
  void statementsAreDeliveredForAnAccountTheSourceDoesNotHold() {
    FakeErpNext a = erp("a").bankAccount("Main - A", A1, true);
    statements.statement(A1, "2026-001.pdf", pdf("A1"));

    RunReport report = delivery(List.of(route(A1, "a")), client("a", a)).run(FROM);

    assertThat(account(report, "a", A1).error())
        .isEqualTo("the source has no account with this IBAN");
    assertThat(account(report, "a", A1).statements())
        .isEqualTo(new StatementReport(1, 1, 0, 0, 0, null));
  }

  @Test
  void anUnreadableStatementFailsAloneAndTooLargeOnesAndSkippedOnesAreCounted() {
    FakeErpNext a = erp("a").bankAccount("Main - A", A1, true);
    source.account("1", A1);
    statements
        .statement(A1, "2026-001.pdf", pdf("A1 1"))
        .statement(A1, "2026-002.pdf", pdf("A1 2"))
        .unreadable(A1, "2026-001.pdf")
        .skipped(A1, 3)
        .tooLarge(A1, 1);

    RunReport report = delivery(List.of(route(A1, "a")), client("a", a)).run(FROM);

    assertThat(account(report, "a", A1).statements())
        .isEqualTo(new StatementReport(3, 1, 0, 3, 2, "a statement cannot be read: IOException"));
  }

  @Test
  void onlySkippedEntriesOrTooLargeOnesNeedNoErpNext() {
    FakeErpNext a = erp("a").bankAccount("Main - A", A1, true).bankAccount("Savings - A", A2, true);
    source.account("1", A1).account("2", A2);
    statements.skipped(A1, 2).tooLarge(A2, 1);

    RunReport report = delivery(List.of(route(A1, "a"), route(A2, "a")), client("a", a)).run(FROM);

    assertThat(account(report, "a", A1).statements())
        .isEqualTo(new StatementReport(0, 0, 0, 2, 0, null));
    assertThat(account(report, "a", A2).statements())
        .isEqualTo(new StatementReport(1, 0, 0, 0, 1, "1 statement(s) are larger than the limit"));
    assertThat(account(report, "a", A1).successful()).isTrue();
    assertThat(a.requests()).noneMatch(r -> r.uri().getPath().contains("File"));
  }

  @Test
  void aDirectoryThatCannotBeReadOrAnUnexpectedErrorNeverKeepsTheTransactionsBack(
      CapturedOutput output) {
    FakeErpNext a = erp("a").bankAccount("Main - A", A1, true).bankAccount("Savings - A", A2, true);
    source
        .account("1", A1)
        .account("2", A2)
        .booked("1", "11", "2026-11-20", "-10.00")
        .booked("2", "21", "2026-11-21", "20.00");
    statements
        .failScan(A1, new AccessDeniedException("/statements/" + A1))
        .failScan(A2, new IllegalStateException("in the test"));

    RunReport report = delivery(List.of(route(A1, "a"), route(A2, "a")), client("a", a)).run(FROM);

    assertThat(account(report, "a", A1).statements().error())
        .isEqualTo("the statements directory cannot be read: AccessDeniedException");
    assertThat(account(report, "a", A2).statements().error())
        .isEqualTo("the statements failed unexpectedly: IllegalStateException");
    assertThat(a.transactions()).hasSize(2);
    assertThat(report.transactionsSuccessful()).isTrue();
    assertThat(report.successful()).isFalse();
    assertThat(output.getAll()).doesNotContain(A1, A2);
  }

  @Test
  void theKeyOfATargetGoesOnlyToItsOwnAddressForFilesToo() {
    FakeErpNext a = erp("a").bankAccount("Main - A", A1, true);
    FakeErpNext b = erp("b").bankAccount("Main - B", B1, true);
    source.account("1", A1).account("3", B1);
    statements.statement(A1, "2026-001.pdf", pdf("A1")).statement(B1, "2026-001.pdf", pdf("B1"));

    delivery(List.of(route(A1, "a"), route(B1, "b")), client("a", a), client("b", b)).run(FROM);

    assertThat(a.requests())
        .extracting((Request r) -> r.header("Authorization"))
        .containsOnly("token key-a:secret-a");
    assertThat(b.requests())
        .extracting((Request r) -> r.header("Authorization"))
        .containsOnly("token key-b:secret-b");
    assertThat(a.attachments())
        .extracting(doc -> doc.get("file_name").asString())
        .containsExactly(A1 + "_2026-001.pdf");
    assertThat(b.attachments())
        .extracting(doc -> doc.get("file_name").asString())
        .containsExactly(B1 + "_2026-001.pdf");
  }
}
