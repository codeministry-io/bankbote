package com.encircle360.oss.bankbote.delivery;

import static com.encircle360.oss.bankbote.testing.FakeStatements.pdf;
import static org.assertj.core.api.Assertions.assertThat;

import com.encircle360.oss.bankbote.account.Iban;
import com.encircle360.oss.bankbote.erpnext.ErpNextClient;
import com.encircle360.oss.bankbote.secret.Secret;
import com.encircle360.oss.bankbote.testing.FakeErpNext;
import com.encircle360.oss.bankbote.testing.FakeHttpServer.Request;
import com.encircle360.oss.bankbote.testing.FakeHttpServer.Response;
import com.encircle360.oss.bankbote.testing.FakeSource;
import com.encircle360.oss.bankbote.testing.FakeStatements;
import com.encircle360.oss.bankbote.testing.StatementPdfs;
import com.encircle360.oss.bankbote.tls.TlsContexts;
import java.io.IOException;
import java.io.UncheckedIOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Clock;
import java.time.Duration;
import java.time.Instant;
import java.time.LocalDate;
import java.time.ZoneId;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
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

/**
 * The statements of a target in the mode {@code document}: Bank Statements through the API of the
 * Bankbote app, after the transactions, identified by their SHA-256 per Bank Account, and never as
 * attachments.
 */
@ExtendWith(OutputCaptureExtension.class)
class StatementDocumentDeliveryTest {

  static final String A1 = "DE17123456780000000001";
  static final String A2 = "DE87123456780000000002";
  static final String B1 = "DE60123456780000000003";
  static final String FOLDER = "Home/Kontoauszüge";
  static final LocalDate FROM = LocalDate.of(2026, 11, 13);
  private static final Clock CLOCK =
      Clock.fixed(Instant.parse("2026-11-27T09:00:00Z"), ZoneId.of("Europe/Berlin"));
  private static final String NO_APP =
      "ERPNext a has no Bankbote app: its ping answered HTTP 417; install the app there or use the"
          + " statement mode attachment";
  private static final String NOT_KEPT =
      "ERPNext a did not keep a statement private as a Bank Statement of its bank account";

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

  /** Every target in the mode document unless {@code modes} says otherwise. */
  private Delivery delivery(
      List<Route> routes, Map<String, StatementMode> modes, ErpNextClient... clients) {
    return new Delivery(
        source,
        routes,
        List.of(clients),
        CLOCK,
        new Delivery.Statements(statements, FOLDER, modes));
  }

  private Delivery delivery(List<Route> routes, ErpNextClient... clients) {
    Map<String, StatementMode> modes = new java.util.HashMap<>();
    for (ErpNextClient client : clients) {
      modes.put(client.target(), StatementMode.DOCUMENT);
    }
    return delivery(routes, modes, clients);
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

  private static long calls(FakeErpNext erp, String path) {
    return erp.requests().stream().filter(r -> r.uri().getPath().equals(path)).count();
  }

  private static long pings(FakeErpNext erp) {
    return calls(erp, "/api/method/bankbote.api.ping");
  }

  private static long deliveries(FakeErpNext erp) {
    return calls(erp, "/api/method/bankbote.api.deliver_statement");
  }

  private static List<String> statementsOf(FakeErpNext erp) {
    return erp.bankStatements().stream().map(doc -> doc.get("bank_account").asString()).toList();
  }

  /** Nothing of the attachment mode: no folder, no File, no attach_file. */
  private static void assertNoAttachment(FakeErpNext erp) {
    assertThat(erp.requests())
        .noneMatch(r -> r.uri().getPath().contains("File"))
        .noneMatch(r -> r.uri().getPath().contains("attach_file"))
        .noneMatch(r -> r.uri().getPath().contains("create_new_folder"));
    assertThat(erp.files()).isEmpty();
  }

  @Test
  void deliversEachStatementAsABankStatementWithItsPathAndOnlyThenItsYearAndNumber() {
    FakeErpNext a =
        erp("a").withApp().bankAccount("Main - A", A1, true).bankAccount("Savings - A", A2, true);
    source
        .account("1", A1)
        .account("2", A2)
        .booked("1", "11", "2026-11-20", "-10.00")
        .booked("2", "21", "2026-11-21", "20.00");
    statements
        .statement(A1, "2026/2026-010.pdf", pdf("A1 10"))
        .statement(A1, "archiv/Auszug März.pdf", pdf("A1 März"))
        .statement(A2, "2025/2025-012.pdf", pdf("A2 12"));

    RunReport report = delivery(List.of(route(A1, "a"), route(A2, "a")), client("a", a)).run(FROM);

    assertThat(account(report, "a", A1).statements())
        .isEqualTo(new StatementReport(2, 2, 0, 0, 0, null));
    assertThat(account(report, "a", A2).statements())
        .isEqualTo(new StatementReport(1, 1, 0, 0, 0, null));
    assertThat(report.successful()).isTrue();
    assertThat(report.targets().getFirst().statementMode()).isEqualTo("document");
    assertThat(statementsOf(a)).containsExactly("Main - A", "Main - A", "Savings - A");
    List<ObjectNode> docs = a.bankStatements();
    assertThat(docs)
        .extracting(
            doc -> doc.get("file_name").asString(),
            doc -> doc.get("source_path").asString(),
            doc -> doc.get("statement_year").asInt(),
            doc -> doc.get("statement_number").asInt())
        .containsExactly(
            org.assertj.core.groups.Tuple.tuple("2026-010.pdf", "2026/2026-010.pdf", 2026, 10),
            org.assertj.core.groups.Tuple.tuple("Auszug März.pdf", "archiv/Auszug März.pdf", 0, 0),
            org.assertj.core.groups.Tuple.tuple("2025-012.pdf", "2025/2025-012.pdf", 2025, 12));
    assertThat(a.statementContent(docs.getFirst().get("name").asString())).isEqualTo(pdf("A1 10"));
    Request withoutNumber =
        a.requests().stream()
            .filter(r -> r.uri().getPath().endsWith("deliver_statement"))
            .toList()
            .get(1);
    assertThat(FakeErpNext.multipart(withoutNumber).keySet())
        .containsExactly("bank_account", "source_path", "file");
    assertThat(pings(a)).isEqualTo(1);
    assertNoAttachment(a);
    assertThat(a.transactions()).hasSize(2);
    List<String> paths =
        a.requests().stream().map(r -> r.method() + " " + r.uri().getRawPath()).toList();
    assertThat(paths.indexOf("GET /api/method/bankbote.api.ping"))
        .isNotNegative()
        .isLessThan(paths.indexOf("POST /api/resource/Bank%20Transaction"));
    assertThat(paths.lastIndexOf("POST /api/resource/Bank%20Transaction"))
        .isLessThan(paths.indexOf("POST /api/method/bankbote.api.deliver_statement"));
  }

  /**
   * A bank that sends no number: Hibiscus names the first statement {@code 2026-001.pdf} and the
   * next one, with the same name taken, {@code 2026-001-00001.pdf}. The text of each statement
   * names its real number; a statement without it gets no number rather than a wrong one, and every
   * statement is delivered.
   */
  @Test
  void takesYearAndNumberFromTheTextOfAStatementBeforeItsName() {
    FakeErpNext a = erp("a").withApp().bankAccount("Main - A", A1, true);
    source.account("1", A1).booked("1", "11", "2026-11-20", "-10.00");
    statements
        .statement(A1, "2026/2026-001.pdf", StatementPdfs.page("Kontoauszug 13/2026"))
        .statement(A1, "2026/2026-001-00001.pdf", StatementPdfs.page("Kontoauszug 14/2026"))
        .statement(A1, "2026/2026-001-00002.pdf", pdf("A1 without text"))
        .statement(A1, "2027/2027-001.pdf", StatementPdfs.page("Umsätze"))
        .statement(A1, "2027/2027-005.pdf", pdf("A1 5"));

    RunReport report = delivery(List.of(route(A1, "a")), client("a", a)).run(FROM);

    assertThat(account(report, "a", A1).statements())
        .isEqualTo(new StatementReport(5, 5, 0, 0, 0, null));
    assertThat(a.bankStatements())
        .extracting(
            doc -> doc.get("source_path").asString(),
            doc -> doc.get("statement_year").asInt(),
            doc -> doc.get("statement_number").asInt())
        .containsExactly(
            org.assertj.core.groups.Tuple.tuple("2026/2026-001.pdf", 2026, 13),
            org.assertj.core.groups.Tuple.tuple("2026/2026-001-00001.pdf", 2026, 14),
            org.assertj.core.groups.Tuple.tuple("2026/2026-001-00002.pdf", 0, 0),
            org.assertj.core.groups.Tuple.tuple("2027/2027-001.pdf", 0, 0),
            org.assertj.core.groups.Tuple.tuple("2027/2027-005.pdf", 2027, 5));
    List<Request> sent =
        a.requests().stream().filter(r -> r.uri().getPath().endsWith("deliver_statement")).toList();
    assertThat(FakeErpNext.multipart(sent.get(2)).keySet())
        .containsExactly("bank_account", "source_path", "file");
    assertThat(FakeErpNext.multipart(sent.get(3)).keySet())
        .containsExactly("bank_account", "source_path", "file");
  }

  @Test
  void aHeadingThatContradictsTheNameSendsNeitherAndNamesOnlyTheAccount(CapturedOutput output) {
    FakeErpNext a = erp("a").withApp().bankAccount("Main - A", A1, true);
    source.account("1", A1).booked("1", "11", "2026-11-20", "-10.00");
    statements.statement(A1, "2026/2026-099.pdf", StatementPdfs.page("Kontoauszug 13/2026"));

    RunReport report = delivery(List.of(route(A1, "a")), client("a", a)).run(FROM);

    assertThat(account(report, "a", A1).statements())
        .isEqualTo(new StatementReport(1, 1, 0, 0, 0, null));
    assertThat(a.bankStatements())
        .extracting(
            doc -> doc.get("statement_year").asInt(), doc -> doc.get("statement_number").asInt())
        .containsExactly(org.assertj.core.groups.Tuple.tuple(0, 0));
    assertThat(output)
        .containsPattern(
            "WARN .*The heading of a statement of account "
                + java.util.regex.Pattern.quote(Iban.parse(A1).masked())
                + " names another year or number than its file name; neither is sent")
        .doesNotContain("13/2026")
        .doesNotContain("2026-099")
        .doesNotContain(A1);
  }

  @Test
  void anErpNextWithoutTheAppGetsNoStatementsAndNoAttachmentsButItsTransactions(
      CapturedOutput output) {
    FakeErpNext a = erp("a").bankAccount("Main - A", A1, true).bankAccount("Savings - A", A2, true);
    source
        .account("1", A1)
        .account("2", A2)
        .booked("1", "11", "2026-11-20", "-10.00")
        .booked("2", "21", "2026-11-21", "20.00");
    statements
        .statement(A1, "2026/2026-001.pdf", pdf("A1"))
        .statement(A1, "2026/2026-002.pdf", pdf("A1 2"))
        .statement(A2, "2026/2026-001.pdf", pdf("A2"));

    RunReport report = delivery(List.of(route(A1, "a"), route(A2, "a")), client("a", a)).run(FROM);

    assertThat(account(report, "a", A1).statements())
        .isEqualTo(new StatementReport(2, 0, 0, 0, 2, NO_APP));
    assertThat(account(report, "a", A2).statements())
        .isEqualTo(new StatementReport(1, 0, 0, 0, 1, NO_APP));
    assertThat(a.transactions()).hasSize(2);
    assertThat(report.transactionsSuccessful()).isTrue();
    assertThat(report.successful()).isFalse();
    assertThat(report.targets().getFirst().error()).isNull();
    assertThat(pings(a)).isEqualTo(1);
    assertThat(deliveries(a)).isZero();
    assertNoAttachment(a);
    assertThat(output.getAll()).contains("statements to target a stop for this run: " + NO_APP);
  }

  static Stream<Arguments> pingsThatStopTheStatements() {
    return Stream.of(
        Arguments.of(
            "api 2",
            (UnaryOperator<FakeErpNext>) erp -> erp.withApp(2),
            "ERPNext a has the Bankbote app with API 2, but this connector speaks API 1; bring"
                + " both to the same release"),
        Arguments.of(
            "unreadable",
            (UnaryOperator<FakeErpNext>)
                erp ->
                    erp.withApp()
                        .override(request ->
                            request.uri().getPath().endsWith("ping")
                                ? Response.json(200, "{\"message\":\"pong\"}")
                                : null),
            "ERPNext a answered the ping of the Bankbote app with something Bankbote cannot"
                + " read"));
  }

  @ParameterizedTest(name = "{0}")
  @MethodSource("pingsThatStopTheStatements")
  void aPingThatIsNotApiOneStopsTheStatementsOfTheTargetWithoutFallback(
      String name, UnaryOperator<FakeErpNext> setUp, String message) {
    FakeErpNext a = setUp.apply(erp("a").bankAccount("Main - A", A1, true));
    source.account("1", A1).booked("1", "11", "2026-11-20", "-10.00");
    statements.statement(A1, "2026/2026-001.pdf", pdf("A1"));

    RunReport report = delivery(List.of(route(A1, "a")), client("a", a)).run(FROM);

    assertThat(account(report, "a", A1).statements())
        .isEqualTo(new StatementReport(1, 0, 0, 0, 1, message));
    assertThat(account(report, "a", A1).delivered()).isEqualTo(1);
    assertThat(deliveries(a)).isZero();
    assertNoAttachment(a);
  }

  @Test
  void anUnavailablePingStopsTheTargetForTheRunAsAnyOtherRequestWould() {
    FakeErpNext a = erp("a").withApp().bankAccount("Main - A", A1, true);
    a.override(
        request -> request.uri().getPath().endsWith("ping") ? Response.json(503, "{}") : null);
    source.account("1", A1).booked("1", "11", "2026-11-20", "-10.00");
    statements.statement(A1, "2026/2026-001.pdf", pdf("A1"));

    RunReport report = delivery(List.of(route(A1, "a")), client("a", a)).run(FROM);

    String message = "ERPNext a is unavailable (HTTP 503)";
    assertThat(report.targets().getFirst().error()).isEqualTo(message);
    assertThat(account(report, "a", A1).failed()).isEqualTo(1);
    assertThat(account(report, "a", A1).statements())
        .isEqualTo(new StatementReport(1, 0, 0, 0, 1, message));
    assertThat(a.transactions()).isEmpty();
    assertThat(pings(a)).isEqualTo(1);
    assertThat(deliveries(a)).isZero();
    assertNoAttachment(a);
  }

  @Test
  void pingsOncePerRunAndOnlyWhenThereIsAStatementToDeliver() {
    FakeErpNext a =
        erp("a").withApp().bankAccount("Main - A", A1, true).bankAccount("Savings - A", A2, true);
    FakeErpNext b = erp("b").withApp().bankAccount("Main - B", B1, true);
    source.account("1", A1).account("2", A2).account("3", B1);
    statements
        .statement(A1, "2026/2026-001.pdf", pdf("A1"))
        .statement(A2, "2026/2026-001.pdf", pdf("A2"))
        .skipped(B1, 2);
    Delivery delivery =
        delivery(
            List.of(route(A1, "a"), route(A2, "a"), route(B1, "b")),
            client("a", a),
            client("b", b));

    delivery.run(FROM);
    RunReport second = delivery.run(FROM);

    assertThat(pings(a)).isEqualTo(2);
    assertThat(b.requests()).noneMatch(r -> r.uri().getPath().contains("bankbote"));
    assertThat(account(second, "b", B1).statements())
        .isEqualTo(new StatementReport(0, 0, 0, 2, 0, null));
  }

  @Test
  void aSecondRunDeliversNothingAndCountsWhatTheBankAccountHolds() {
    FakeErpNext a = erp("a").withApp().bankAccount("Main - A", A1, true);
    source.account("1", A1);
    statements
        .statement(A1, "2026/2026-001.pdf", pdf("A1 1"))
        .statement(A1, "2026/2026-002.pdf", pdf("A1 2"));
    Delivery delivery = delivery(List.of(route(A1, "a")), client("a", a));

    delivery.run(FROM);
    RunReport second = delivery.run(FROM);

    assertThat(account(second, "a", A1).statements())
        .isEqualTo(new StatementReport(2, 0, 2, 0, 0, null));
    assertThat(deliveries(a)).isEqualTo(2);
    assertThat(a.bankStatements()).hasSize(2);
  }

  @Test
  void theSameStatementForTwoAccountsGoesToBothAndTwiceTheSameContentOnce() {
    FakeErpNext a =
        erp("a").withApp().bankAccount("Main - A", A1, true).bankAccount("Savings - A", A2, true);
    source.account("1", A1).account("2", A2);
    statements
        .statement(A1, "2026/2026-010.pdf", pdf("same"))
        .statement(A1, "copy/2026-010.pdf", pdf("same"))
        .statement(A2, "2026/2026-010.pdf", pdf("same"));

    RunReport report = delivery(List.of(route(A1, "a"), route(A2, "a")), client("a", a)).run(FROM);

    assertThat(account(report, "a", A1).statements())
        .isEqualTo(new StatementReport(2, 1, 1, 0, 0, null));
    assertThat(account(report, "a", A2).statements())
        .isEqualTo(new StatementReport(1, 1, 0, 0, 0, null));
    assertThat(statementsOf(a)).containsExactly("Main - A", "Savings - A");
    assertThat(deliveries(a)).isEqualTo(2);
  }

  @Test
  void aDeletedBankStatementIsDeliveredAgain() {
    FakeErpNext a = erp("a").withApp().bankAccount("Main - A", A1, true);
    source.account("1", A1);
    statements.statement(A1, "2026/2026-001.pdf", pdf("A1 1"));
    Delivery delivery = delivery(List.of(route(A1, "a")), client("a", a));
    delivery.run(FROM);

    a.deleteStatement(a.bankStatements().getFirst().get("name").asString());
    RunReport again = delivery.run(FROM);

    assertThat(account(again, "a", A1).statements())
        .isEqualTo(new StatementReport(1, 1, 0, 0, 0, null));
    assertThat(a.bankStatements()).hasSize(1);
  }

  @Test
  void aStatementTheListDidNotShowButTheAppHeldAlreadyCountsAsExisting(CapturedOutput output) {
    FakeErpNext a = erp("a").withApp().bankAccount("Main - A", A1, true);
    source.account("1", A1);
    statements.statement(A1, "2026/2026-001.pdf", pdf("A1 1"));
    Delivery delivery = delivery(List.of(route(A1, "a")), client("a", a));
    delivery.run(FROM);
    a.override(request ->
        request.uri().getPath().equals("/api/resource/Bank Statement")
            ? Response.json(200, "{\"data\":[]}")
            : null);

    RunReport again = delivery.run(FROM);

    assertThat(account(again, "a", A1).statements())
        .isEqualTo(new StatementReport(1, 0, 1, 0, 0, null));
    assertThat(again.successful()).isTrue();
    assertThat(a.bankStatements()).hasSize(1);
    assertThat(output.getAll())
        .contains("ERPNext a held a statement of account DE17…0001 already, delivered meanwhile");
  }

  @Test
  void aBankAccountTheAppRefusesFailsOnlyThatAccount() {
    FakeErpNext a =
        erp("a")
            .withApp()
            .bankAccount("Main - A", A1, true)
            .bankAccount("Savings - A", A2, true)
            .refuseStatementsFor("Main - A");
    source.account("1", A1).account("2", A2);
    statements
        .statement(A1, "2026/2026-001.pdf", pdf("A1 1"))
        .statement(A1, "2026/2026-002.pdf", pdf("A1 2"))
        .statement(A2, "2026/2026-001.pdf", pdf("A2"));

    RunReport report = delivery(List.of(route(A1, "a"), route(A2, "a")), client("a", a)).run(FROM);

    assertThat(account(report, "a", A1).statements())
        .isEqualTo(
            new StatementReport(
                2,
                0,
                0,
                0,
                2,
                "ERPNext a refused a statement of the bank account (HTTP 403); the service user"
                    + " needs the role Bankbote of the app and read access to this Bank Account"));
    assertThat(account(report, "a", A2).statements())
        .isEqualTo(new StatementReport(1, 1, 0, 0, 0, null));
    assertThat(deliveries(a)).isEqualTo(2);
  }

  @Test
  void aBankAccountTheAppDoesNotFindFailsOnlyThatAccount() {
    FakeErpNext a =
        erp("a").withApp().bankAccount("Main - A", A1, true).bankAccount("Savings - A", A2, true);
    a.override(request ->
        request.uri().getPath().endsWith("deliver_statement")
                && FakeErpNext.multipart(request).get("bank_account").text().equals("Main - A")
            ? Response.json(404, "{\"exc_type\":\"DoesNotExistError\"}")
            : null);
    source.account("1", A1).account("2", A2);
    statements
        .statement(A1, "2026/2026-001.pdf", pdf("A1 1"))
        .statement(A1, "2026/2026-002.pdf", pdf("A1 2"))
        .statement(A2, "2026/2026-001.pdf", pdf("A2"));

    RunReport report = delivery(List.of(route(A1, "a"), route(A2, "a")), client("a", a)).run(FROM);

    assertThat(account(report, "a", A1).statements())
        .isEqualTo(
            new StatementReport(
                2,
                0,
                0,
                0,
                2,
                "ERPNext a does not find the bank account of a statement (HTTP 404)"));
    assertThat(account(report, "a", A2).statements())
        .isEqualTo(new StatementReport(1, 1, 0, 0, 0, null));
    assertThat(deliveries(a)).isEqualTo(2);
  }

  @Test
  void aStatementTheAppRejectsAsInvalidOrAsNoPdfFailsAloneAndTheNextIsDelivered() {
    FakeErpNext a = erp("a").withApp().bankAccount("Main - A", A1, true);
    source.account("1", A1);
    statements
        .statement(A1, "2026/2026-001.pdf", new byte[0])
        .statement(A1, "2026/2026-002.pdf", "kein PDF".getBytes(StandardCharsets.UTF_8))
        .statement(A1, "2026/2026-003.pdf", pdf("A1 3"));

    RunReport report = delivery(List.of(route(A1, "a")), client("a", a)).run(FROM);

    StatementReport statements = account(report, "a", A1).statements();
    assertThat(statements)
        .isEqualTo(
            new StatementReport(
                3, 1, 0, 0, 2, "ERPNext a rejected the request (HTTP 417, ValidationError)"));
    assertThat(a.bankStatements())
        .extracting(doc -> doc.get("file_name").asString())
        .containsExactly("2026-003.pdf");
  }

  @Test
  void anEmptyStatementIsRejectedWithTheExceptionTypeOfFrappe() {
    FakeErpNext a = erp("a").withApp().bankAccount("Main - A", A1, true);
    source.account("1", A1);
    statements.statement(A1, "2026/2026-001.pdf", new byte[0]);

    RunReport report = delivery(List.of(route(A1, "a")), client("a", a)).run(FROM);

    assertThat(account(report, "a", A1).statements())
        .isEqualTo(
            new StatementReport(
                1, 0, 0, 0, 1, "ERPNext a rejected the request (HTTP 417, ValidationError)"));
  }

  @Test
  void aListOfBankStatementsTheServiceUserMayNotReadStopsTheStatementsOfTheTarget() {
    FakeErpNext a =
        erp("a").withApp().bankAccount("Main - A", A1, true).bankAccount("Savings - A", A2, true);
    a.override(request ->
        request.uri().getPath().equals("/api/resource/Bank Statement")
            ? Response.json(403, "{\"exc_type\":\"PermissionError\"}")
            : null);
    source.account("1", A1).account("2", A2);
    statements
        .statement(A1, "2026/2026-001.pdf", pdf("A1"))
        .statement(A2, "2026/2026-001.pdf", pdf("A2"));

    RunReport report = delivery(List.of(route(A1, "a"), route(A2, "a")), client("a", a)).run(FROM);

    String message =
        "ERPNext a does not let the service user read Bank Statement (HTTP 403); give it the role"
            + " Bankbote of the app";
    assertThat(account(report, "a", A1).statements())
        .isEqualTo(new StatementReport(1, 0, 0, 0, 1, message));
    assertThat(account(report, "a", A2).statements())
        .isEqualTo(new StatementReport(1, 0, 0, 0, 1, message));
    assertThat(deliveries(a)).isZero();
  }

  static Stream<Arguments> answersTheConnectorDoesNotAccept() {
    return Stream.of(
        Arguments.of("not private", (UnaryOperator<ObjectNode>) doc -> doc.put("is_private", 0)),
        Arguments.of(
            "served publicly",
            (UnaryOperator<ObjectNode>) doc -> doc.put("file_url", "/files/2026-001.pdf")),
        Arguments.of(
            "other bank account",
            (UnaryOperator<ObjectNode>) doc -> doc.put("bank_account", "Savings - A")),
        Arguments.of(
            "other hash",
            (UnaryOperator<ObjectNode>)
                doc -> doc.put("content_sha256", FakeErpNext.sha256(new byte[] {1}))),
        Arguments.of("no name", (UnaryOperator<ObjectNode>) doc -> doc.put("name", "")));
  }

  @ParameterizedTest(name = "{0}")
  @MethodSource("answersTheConnectorDoesNotAccept")
  void anAnswerThatDoesNotMatchWhatWasSentStopsTheStatementsOfTheTarget(
      String change, UnaryOperator<ObjectNode> keep) {
    FakeErpNext a =
        erp("a").withApp().bankAccount("Main - A", A1, true).bankAccount("Savings - A", A2, true);
    a.keepStatementAs(keep);
    source.account("1", A1).account("2", A2);
    statements
        .statement(A1, "2026/2026-001.pdf", pdf("A1 1"))
        .statement(A1, "2026/2026-002.pdf", pdf("A1 2"))
        .statement(A2, "2026/2026-001.pdf", pdf("A2"));

    RunReport report = delivery(List.of(route(A1, "a"), route(A2, "a")), client("a", a)).run(FROM);

    assertThat(account(report, "a", A1).statements())
        .isEqualTo(new StatementReport(2, 0, 0, 0, 2, NOT_KEPT));
    assertThat(account(report, "a", A2).statements())
        .isEqualTo(new StatementReport(1, 0, 0, 0, 1, NOT_KEPT));
    assertThat(deliveries(a)).isEqualTo(1);
  }

  @Test
  void twoTargetsInDifferentModesInOneRunEachGetTheirsAndNothingOfTheOther() {
    FakeErpNext a = erp("a").bankAccount("Main - A", A1, true);
    FakeErpNext b = erp("b").withApp().bankAccount("Main - B", B1, true);
    source.account("1", A1).account("3", B1);
    statements
        .statement(A1, "2026/2026-001.pdf", pdf("A1"))
        .statement(B1, "2026/2026-001.pdf", pdf("B1"));

    RunReport report =
        delivery(
                List.of(route(A1, "a"), route(B1, "b")),
                Map.of("a", StatementMode.ATTACHMENT, "b", StatementMode.DOCUMENT),
                client("a", a),
                client("b", b))
            .run(FROM);

    assertThat(account(report, "a", A1).statements())
        .isEqualTo(new StatementReport(1, 1, 0, 0, 0, null));
    assertThat(account(report, "b", B1).statements())
        .isEqualTo(new StatementReport(1, 1, 0, 0, 0, null));
    assertThat(report.targets())
        .extracting(TargetReport::statementMode)
        .containsExactly("attachment", "document");
    assertThat(a.attachments()).hasSize(1);
    assertThat(a.bankStatements()).isEmpty();
    assertThat(a.requests()).noneMatch(r -> r.uri().getPath().contains("bankbote"));
    assertThat(b.bankStatements()).hasSize(1);
    assertNoAttachment(b);
    assertThat(a.requests())
        .extracting((Request r) -> r.header("Authorization"))
        .containsOnly("token key-a:secret-a");
    assertThat(b.requests())
        .extracting((Request r) -> r.header("Authorization"))
        .containsOnly("token key-b:secret-b");
  }

  @Test
  void aStoppedTargetPingsNoMoreAndGetsNoStatements() {
    FakeErpNext a = erp("a").withApp().bankAccount("Main - A", A1, true);
    a.override(request ->
        request.method().equals("POST") && request.uri().getRawPath().contains("Bank%20Transaction")
            ? Response.json(503, "{}")
            : null);
    source.account("1", A1).booked("1", "11", "2026-11-20", "-10.00");
    statements.statement(A1, "2026/2026-001.pdf", pdf("A1"));

    RunReport report = delivery(List.of(route(A1, "a")), client("a", a)).run(FROM);

    assertThat(account(report, "a", A1).statements())
        .isEqualTo(new StatementReport(1, 0, 0, 0, 1, "ERPNext a is unavailable (HTTP 503)"));
    assertThat(pings(a)).isEqualTo(1);
  }

  @Test
  void anAccountWithoutItsBankAccountInErpNextGetsNoStatements() {
    FakeErpNext a = erp("a").withApp();
    source.account("1", A1);
    statements.statement(A1, "2026/2026-001.pdf", pdf("A1"));

    RunReport report = delivery(List.of(route(A1, "a")), client("a", a)).run(FROM);

    assertThat(account(report, "a", A1).statements())
        .isEqualTo(
            new StatementReport(
                1, 0, 0, 0, 1, "ERPNext a has no company bank account with this IBAN"));
    assertThat(deliveries(a)).isZero();
  }

  @Test
  void anUnreadableStatementFailsAloneInDocumentModeToo() {
    FakeErpNext a = erp("a").withApp().bankAccount("Main - A", A1, true);
    source.account("1", A1);
    statements
        .statement(A1, "2026/2026-001.pdf", pdf("A1 1"))
        .statement(A1, "2026/2026-002.pdf", pdf("A1 2"))
        .unreadable(A1, "2026/2026-001.pdf");

    RunReport report = delivery(List.of(route(A1, "a")), client("a", a)).run(FROM);

    assertThat(account(report, "a", A1).statements())
        .isEqualTo(new StatementReport(2, 1, 0, 0, 1, "a statement cannot be read: IOException"));
  }

  @Test
  void aTargetWithoutAModeOfItsOwnAttachesItsStatements() {
    assertThat(new Delivery.Statements(statements, FOLDER).mode("a"))
        .isEqualTo(StatementMode.ATTACHMENT);
    assertThat(
            new Delivery.Statements(statements, FOLDER, Map.of("b", StatementMode.DOCUMENT))
                .mode("a"))
        .isEqualTo(StatementMode.ATTACHMENT);
  }

  @Test
  void anAttachmentErpNextAnswersWithHttp404FailsOnlyThatFileAsBefore() {
    FakeErpNext a = erp("a").bankAccount("Main - A", A1, true).folder(FOLDER);
    a.override(request ->
        request.uri().getPath().endsWith("attach_file")
                && request.body().contains(A1 + "_2026/2026-001.pdf")
            ? Response.json(404, "{\"exc_type\":\"DoesNotExistError\"}")
            : null);
    source.account("1", A1);
    statements
        .statement(A1, "2026/2026-001.pdf", pdf("A1 1"))
        .statement(A1, "2026/2026-002.pdf", pdf("A1 2"));

    RunReport report = delivery(List.of(route(A1, "a")), Map.of(), client("a", a)).run(FROM);

    assertThat(account(report, "a", A1).statements())
        .isEqualTo(
            new StatementReport(
                2, 1, 0, 0, 1, "ERPNext a rejected the request (HTTP 404, DoesNotExistError)"));
  }

  @Test
  void aStatementTheSiteCutsOffAsTooLargeFailsAloneAndTheNextIsDelivered() {
    FakeErpNext a = erp("a").withApp().bankAccount("Main - A", A1, true).maxRequestSize(2000);
    source.account("1", A1);
    byte[] large = new byte[3000];
    System.arraycopy(pdf("large"), 0, large, 0, pdf("large").length);
    statements
        .statement(A1, "2026/2026-001.pdf", large)
        .statement(A1, "2026/2026-002.pdf", pdf("A1 2"));

    RunReport report = delivery(List.of(route(A1, "a")), client("a", a)).run(FROM);

    assertThat(account(report, "a", A1).statements())
        .isEqualTo(
            new StatementReport(
                2,
                1,
                0,
                0,
                1,
                "ERPNext a refused a statement as larger than the site accepts (HTTP 413); raise"
                    + " max_file_size of the site or lower bankbote.statements.max-size"));
    assertThat(a.bankStatements())
        .extracting(doc -> doc.get("file_name").asString())
        .containsExactly("2026-002.pdf");
  }
}
