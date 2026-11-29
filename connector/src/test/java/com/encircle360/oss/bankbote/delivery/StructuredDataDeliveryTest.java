package com.encircle360.oss.bankbote.delivery;

import static org.assertj.core.api.Assertions.assertThat;

import com.encircle360.oss.bankbote.account.Iban;
import com.encircle360.oss.bankbote.erpnext.ErpNextClient;
import com.encircle360.oss.bankbote.erpnext.StructuredFields;
import com.encircle360.oss.bankbote.secret.Secret;
import com.encircle360.oss.bankbote.source.SourceTransaction;
import com.encircle360.oss.bankbote.source.StructuredData;
import com.encircle360.oss.bankbote.testing.FakeErpNext;
import com.encircle360.oss.bankbote.testing.FakeHttpServer.Request;
import com.encircle360.oss.bankbote.testing.FakeHttpServer.Response;
import com.encircle360.oss.bankbote.testing.FakeSource;
import com.encircle360.oss.bankbote.tls.TlsContexts;
import java.io.IOException;
import java.io.UncheckedIOException;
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
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;
import tools.jackson.databind.node.ObjectNode;

/**
 * The structured bank data of a transaction goes to a target only in the custom fields its Bankbote
 * app names; every other target gets its transactions as before, with one note in the report.
 * Neither the identifier nor the check for existing rows depends on the data.
 */
class StructuredDataDeliveryTest {

  static final String A1 = "DE17123456780000000001";
  static final String A2 = "DE87123456780000000002";
  static final LocalDate FROM = LocalDate.of(2026, 11, 13);
  private static final Clock CLOCK =
      Clock.fixed(Instant.parse("2026-11-27T09:00:00Z"), ZoneId.of("Europe/Berlin"));
  private static final JsonMapper JSON = JsonMapper.builder().build();
  private static final StructuredData DATA =
      new StructuredData(
          "E2E-11", "MANDATE-11", "DE00ZZZ00000000001", "105", "997", "GDDS", "", "");

  @TempDir Path dir;
  private final List<AutoCloseable> closeables = new ArrayList<>();
  private final FakeSource source = new FakeSource();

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

  private Delivery delivery(List<Route> routes, ErpNextClient... clients) {
    return new Delivery(source, routes, List.of(clients), CLOCK);
  }

  private static Route route(String iban, String target) {
    return new Route(Iban.parse(iban), target);
  }

  private static SourceTransaction structured(String id, String date, String amount) {
    SourceTransaction plain = FakeSource.transaction(id, date, amount, "Invoice " + id, "");
    return new SourceTransaction(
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
        DATA);
  }

  private static long pings(FakeErpNext erp) {
    return erp.requests().stream()
        .filter(r -> r.uri().getPath().equals("/api/method/bankbote.api.ping"))
        .count();
  }

  private static List<JsonNode> inserts(FakeErpNext erp) {
    return erp.requests().stream()
        .filter(r -> r.method().equals("POST") && r.uri().getRawPath().endsWith("Transaction"))
        .map(Request::body)
        .map(JSON::readTree)
        .toList();
  }

  private static List<String> structuredKeys(JsonNode node) {
    return node.propertyNames().stream().filter(name -> name.startsWith("bankbote_")).toList();
  }

  @Test
  void aTargetWhoseAppNamesTheFieldsStoresTheStructuredDataOfEveryNewTransaction() {
    FakeErpNext a =
        erp("a").withApp().bankAccount("Main - A", A1, true).bankAccount("Savings - A", A2, true);
    source
        .account("1", A1)
        .account("2", A2)
        .booked("1", structured("11", "2026-11-20", "-10.00"))
        .booked("2", structured("21", "2026-11-21", "20.00"));

    RunReport report = delivery(List.of(route(A1, "a"), route(A2, "a")), client("a", a)).run(FROM);

    assertThat(report.successful()).isTrue();
    assertThat(report.targets().getFirst().note()).isNull();
    assertThat(a.transactions()).hasSize(2);
    ObjectNode stored = a.transactions().getFirst();
    assertThat(stored.get(StructuredFields.END_TO_END_ID).asString()).isEqualTo("E2E-11");
    assertThat(stored.get(StructuredFields.MANDATE_REFERENCE).asString()).isEqualTo("MANDATE-11");
    assertThat(stored.get(StructuredFields.CREDITOR_ID).asString()).isEqualTo("DE00ZZZ00000000001");
    assertThat(stored.get(StructuredFields.TRANSACTION_CODE).asString()).isEqualTo("105");
    assertThat(stored.get(StructuredFields.TRANSACTION_CODE_ADDITION).asString()).isEqualTo("997");
    assertThat(stored.get(StructuredFields.PURPOSE_CODE).asString()).isEqualTo("GDDS");
    assertThat(stored.get("reference_number").asString()).isEqualTo("E2E-11");
    assertThat(pings(a)).isEqualTo(1);
  }

  @Test
  void aTargetWithoutTheAppGetsItsTransactionsAsBeforeAndTheReportSaysSoOnce() {
    FakeErpNext a = erp("a").bankAccount("Main - A", A1, true).bankAccount("Savings - A", A2, true);
    source
        .account("1", A1)
        .account("2", A2)
        .booked("1", structured("11", "2026-11-20", "-10.00"))
        .booked("2", structured("21", "2026-11-21", "20.00"));

    RunReport report = delivery(List.of(route(A1, "a"), route(A2, "a")), client("a", a)).run(FROM);

    assertThat(report.successful()).isTrue();
    assertThat(report.targets().getFirst().error()).isNull();
    assertThat(report.targets().getFirst().note())
        .isEqualTo("structured bank data is not stored there: it has no Bankbote app");
    assertThat(report.targets().getFirst().accounts())
        .extracting(AccountReport::delivered)
        .containsExactly(1, 1);
    assertThat(inserts(a))
        .hasSize(2)
        .allSatisfy(body -> assertThat(structuredKeys(body)).isEmpty());
    assertThat(pings(a)).isEqualTo(1);
  }

  @Test
  void anOlderAppOrAnUnreadablePingGivesTheTransactionsWithoutTheFields() {
    FakeErpNext older = erp("a").withApp(1, null).bankAccount("Main - A", A1, true);
    FakeErpNext unreadable =
        erp("b")
            .withApp()
            .bankAccount("Main - B", A2, true)
            .override(request ->
                request.uri().getPath().endsWith("ping")
                    ? Response.json(200, "{\"message\":\"pong\"}")
                    : null);
    source
        .account("1", A1)
        .account("2", A2)
        .booked("1", structured("11", "2026-11-20", "-10.00"))
        .booked("2", structured("21", "2026-11-21", "20.00"));

    RunReport report =
        delivery(
                List.of(route(A1, "a"), route(A2, "b")),
                client("a", older),
                client("b", unreadable))
            .run(FROM);

    assertThat(report.successful()).isTrue();
    assertThat(report.targets())
        .extracting(TargetReport::note)
        .containsExactly(
            "structured bank data is not stored there: its Bankbote app is older and has none",
            "structured bank data is not stored there: its Bankbote app answered the ping with"
                + " something Bankbote cannot read");
    for (FakeErpNext erp : List.of(older, unreadable)) {
      assertThat(inserts(erp))
          .singleElement()
          .satisfies(b -> assertThat(structuredKeys(b)).isEmpty());
      assertThat(erp.transactions()).hasSize(1);
    }
  }

  @Test
  void anAppThatNamesSomeFieldsGetsOnlyThoseAndTheReportNamesTheOthers() {
    FakeErpNext a =
        erp("a")
            .withApp(
                1,
                List.of(
                    StructuredFields.END_TO_END_ID,
                    StructuredFields.TRANSACTION_CODE,
                    "bankbote_original_amount",
                    "bankbote_a_field_of_a_later_release"))
            .bankAccount("Main - A", A1, true);
    source.account("1", A1).booked("1", structured("11", "2026-11-20", "-10.00"));

    RunReport report = delivery(List.of(route(A1, "a")), client("a", a)).run(FROM);

    assertThat(inserts(a))
        .singleElement()
        .satisfies(body ->
            assertThat(structuredKeys(body))
                .containsExactly(
                    StructuredFields.END_TO_END_ID, StructuredFields.TRANSACTION_CODE));
    assertThat(report.targets().getFirst().note())
        .isEqualTo(
            "structured bank data is not stored in bankbote_mandate_reference, bankbote_creditor_id,"
                + " bankbote_transaction_code_addition, bankbote_purpose_code,"
                + " bankbote_paypal_bank_reference_id, bankbote_paypal_reference_id: its Bankbote"
                + " app does not name them");
    assertThat(report.successful()).isTrue();
  }

  @Test
  void aTargetWithNothingNewIsNotAskedAndRowsInItAreNeverChanged() {
    SourceTransaction transaction = structured("11", "2026-11-20", "-10.00");
    String id =
        TransactionIds.transactionId(
            Iban.parse(A1),
            FakeSource.transaction("11", "2026-11-20", "-10.00", "Invoice 11", ""),
            1);
    FakeErpNext a =
        erp("a")
            .withApp()
            .bankAccount("Main - A", A1, true)
            .existing(id, "Main - A", 1, Map.of("description", "Invoice 11"));
    source.account("1", A1).booked("1", transaction);

    RunReport report = delivery(List.of(route(A1, "a")), client("a", a)).run(FROM);

    assertThat(report.targets().getFirst().accounts().getFirst().existing()).isEqualTo(1);
    assertThat(report.targets().getFirst().note()).isNull();
    assertThat(pings(a)).isZero();
    assertThat(a.requests()).allMatch(request -> request.method().equals("GET"));
    assertThat(structuredKeys(a.transactions().getFirst())).isEmpty();
  }

  @Test
  void theFieldsChangeNeitherTheIdentifierNorWhatCountsAsDelivered() {
    FakeErpNext withApp = erp("a").withApp().bankAccount("Main - A", A1, true);
    FakeErpNext withoutApp = erp("b").bankAccount("Main - B", A2, true);
    source
        .account("1", A1)
        .account("2", A2)
        .booked("1", structured("11", "2026-11-20", "-10.00"))
        .booked("2", structured("11", "2026-11-20", "-10.00"));
    Delivery delivery =
        delivery(
            List.of(route(A1, "a"), route(A2, "b")), client("a", withApp), client("b", withoutApp));

    delivery.run(FROM);
    RunReport second = delivery.run(FROM);

    assertThat(withApp.transactions().getFirst().get("transaction_id").asString())
        .isEqualTo(
            TransactionIds.transactionId(
                Iban.parse(A1),
                FakeSource.transaction("11", "2026-11-20", "-10.00", "Invoice 11", ""),
                1));
    assertThat(second.targets())
        .flatExtracting(TargetReport::accounts)
        .extracting(AccountReport::existing, AccountReport::delivered)
        .containsExactly(
            org.assertj.core.groups.Tuple.tuple(1, 0), org.assertj.core.groups.Tuple.tuple(1, 0));
    assertThat(pings(withApp)).isEqualTo(1);
    assertThat(second.targets()).extracting(TargetReport::note).containsOnlyNulls();
  }

  @Test
  void aPingIsAskedOncePerTargetAndRun() {
    FakeErpNext a = erp("a").bankAccount("Main - A", A1, true);
    source.account("1", A1).booked("1", structured("11", "2026-11-20", "-10.00"));
    Delivery delivery = delivery(List.of(route(A1, "a")), client("a", a));

    delivery.run(FROM);
    source.booked("1", structured("12", "2026-11-21", "-11.00"));
    delivery.run(FROM);

    assertThat(pings(a)).isEqualTo(2);
    assertThat(a.transactions()).hasSize(2);
  }
}
