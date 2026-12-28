package com.encircle360.oss.bankbote.qonto;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import com.encircle360.oss.bankbote.qonto.QontoException.Kind;
import com.encircle360.oss.bankbote.secret.Secret;
import com.encircle360.oss.bankbote.testing.FakeHttpServer;
import com.encircle360.oss.bankbote.testing.FakeHttpServer.Request;
import com.encircle360.oss.bankbote.testing.FakeHttpServer.Response;
import com.encircle360.oss.bankbote.testing.FakeQonto;
import com.encircle360.oss.bankbote.testing.FakeQonto.Row;
import com.encircle360.oss.bankbote.testing.TestCertificate;
import com.encircle360.oss.bankbote.tls.TlsContexts;
import java.io.IOException;
import java.io.UncheckedIOException;
import java.net.URI;
import java.net.URLDecoder;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Duration;
import java.time.Instant;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.concurrent.CopyOnWriteArrayList;
import javax.net.ssl.SSLContext;
import org.assertj.core.api.ThrowableAssert.ThrowingCallable;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import tools.jackson.databind.JsonNode;

class QontoClientTest {

  private static final String LOGIN = "example-gmbh-1234";
  private static final String SECRET_KEY = "test-secret-key-Kx42";
  private static final String A1 = "DE17123456780000000001";
  private static final String ACCOUNT = "018f71db-c635-78b5-b90a-ea05de98c2bf";
  private static final String OTHER = "27e7e433-453c-4c32-bd3f-6802ae05940e";
  private static final Instant FROM = Instant.parse("2026-11-13T00:00:00Z");
  private static final Instant TO = Instant.parse("2026-11-27T09:00:00Z");

  @TempDir Path dir;
  private FakeQonto qonto;
  private final List<Duration> waits = new CopyOnWriteArrayList<>();
  private QontoClient client;
  private int ids;

  @BeforeEach
  void start() {
    qonto = new FakeQonto(dir, LOGIN, SECRET_KEY);
    qonto.account(ACCOUNT, A1);
    client = client(qonto.server().uri(), SECRET_KEY);
  }

  @AfterEach
  void stop() {
    qonto.close();
  }

  private QontoClient client(URI uri, String secretKey) {
    return client(
        uri,
        secretKey,
        TlsContexts.trustingAuthorities(qonto.certificate()),
        Duration.ofSeconds(20),
        waits::add,
        1 << 24);
  }

  private QontoClient client(
      URI uri,
      String secretKey,
      SSLContext tls,
      Duration rateLimitWait,
      QontoClient.Sleeper sleeper,
      int maxBytes) {
    return new QontoClient(
        "company-a",
        uri,
        secret("login", LOGIN),
        secret("secret-key-" + secretKey.hashCode(), secretKey),
        tls,
        Duration.ofSeconds(5),
        Duration.ofSeconds(5),
        rateLimitWait,
        sleeper,
        maxBytes);
  }

  private Secret secret(String name, String value) {
    try {
      return Secret.fromFile(Files.writeString(dir.resolve(name), value + "\n"));
    } catch (IOException e) {
      throw new UncheckedIOException(e);
    }
  }

  private String id() {
    return String.format("df346899-3595-421a-8b26-%012d", ++ids);
  }

  private Row row(String settledAt) {
    return qonto.transaction(ACCOUNT, id(), settledAt, 1000, "credit");
  }

  private List<Request> searches() {
    return qonto.server().requests().stream()
        .filter(request -> request.uri().getPath().equals("/v2/transactions"))
        .toList();
  }

  private static List<String> values(Request request, String name) {
    List<String> values = new ArrayList<>();
    for (String pair : request.uri().getRawQuery().split("&")) {
      String[] parts = pair.split("=", 2);
      if (URLDecoder.decode(parts[0], StandardCharsets.UTF_8).equals(name)) {
        values.add(URLDecoder.decode(parts[1], StandardCharsets.UTF_8));
      }
    }
    return values;
  }

  private static List<String> ids(List<JsonNode> rows) {
    return rows.stream().map(row -> row.path("id").asString("")).toList();
  }

  private static void assertFails(ThrowingCallable call, Kind kind, String message) {
    assertThatThrownBy(call)
        .isInstanceOfSatisfying(QontoException.class, e -> assertThat(e.kind()).isEqualTo(kind))
        .hasMessage(message);
  }

  private static String page(int count, int totalCount, int totalPages) {
    StringBuilder rows = new StringBuilder();
    for (int i = 0; i < count; i++) {
      rows.append(i == 0 ? "" : ",").append("{}");
    }
    return "{\"transactions\":["
        + rows
        + "],\"meta\":{\"current_page\":1,\"next_page\":null,\"prev_page\":null,\"total_pages\":"
        + totalPages
        + ",\"total_count\":"
        + totalCount
        + ",\"per_page\":100}}";
  }

  @Test
  void sendsLoginAndSecretKeyAsTheyAreWithoutASchemeAndNamesItself() throws Exception {
    List<QontoAccount> accounts = client.accounts();

    assertThat(accounts).containsExactly(new QontoAccount(ACCOUNT, A1, "EUR", false, false));
    Request request = qonto.server().requests().getFirst();
    assertThat(request.method()).isEqualTo("GET");
    assertThat(request.uri().toString()).isEqualTo("/v2/organization");
    assertThat(request.header("Authorization")).isEqualTo(LOGIN + ":" + SECRET_KEY);
    assertThat(request.header("Accept")).isEqualTo("application/json");
    assertThat(request.header("User-Agent")).isEqualTo("bankbote-connector");
    assertThat(client.organization()).isEqualTo("company-a");
  }

  @Test
  void externalAccountsAreNotAskedFor() throws Exception {
    qonto.account(OTHER, "").field("is_external_account", true);

    assertThat(client.accounts()).hasSize(1);
  }

  @Test
  void aRefusedKeyNamesTheOrganizationAndTheStatusAndNothingElse() {
    assertFails(
        client(qonto.server().uri(), "another-secret-key")::accounts,
        Kind.AUTHENTICATION,
        "Qonto for organization company-a refused the login and secret key (HTTP 401)");
    qonto.answerOnce(
        Response.json(
            403,
            "{\"errors\":[{\"code\":\"forbidden\",\"detail\":\"User does not have sufficient"
                + " permissions for this action.\"}],\"trace_id\":\"6f1a\"}"));
    assertThatThrownBy(client::accounts)
        .isInstanceOfSatisfying(
            QontoException.class,
            e -> {
              assertThat(e.kind()).isEqualTo(Kind.AUTHENTICATION);
              assertThat(e.status()).isEqualTo(403);
            })
        .hasMessage("Qonto for organization company-a refused the request (HTTP 403)");
  }

  @Test
  void anAnswerThatIsNoOrganizationWithBankAccountsIsRefused() {
    qonto.answerOnce(Response.json(200, "{\"organization\":{\"slug\":\"example-gmbh-1234\"}}"));
    assertFails(
        client::accounts,
        Kind.INVALID_ANSWER,
        "Qonto for organization company-a answered without a list of bank accounts");
    qonto.answerOnce(Response.json(200, "[]"));
    assertFails(
        client::accounts,
        Kind.INVALID_ANSWER,
        "Qonto for organization company-a answered with something other than a JSON object");
    qonto.answerOnce(new Response(200, "text/html", "<!doctype html><html>", Map.of()));
    assertFails(
        client::accounts,
        Kind.INVALID_ANSWER,
        "Qonto for organization company-a answered with something other than a JSON object");
  }

  @Test
  void asksForTheCompletedTransactionsSettledInTheRangeOldestFirstAHundredPerPage()
      throws Exception {
    Row second = row("2026-11-20T10:00:00Z");
    Row first = row("2026-11-14T10:00:00Z");

    QontoRows rows = client.settled(ACCOUNT, FROM, TO);

    assertThat(ids(rows.rows())).containsExactly(first.id(), second.id());
    assertThat(rows.outside()).isZero();
    assertThat(rows.pieces()).isEqualTo(1);
    assertThat(rows).hasToString("QontoRows[rows=2, outside=0, pieces=1]");
    Request request = searches().getFirst();
    assertThat(request.uri().getRawQuery())
        .isEqualTo(
            "bank_account_id="
                + ACCOUNT
                + "&status%5B%5D=completed&settled_at_from=2026-11-12T23:59:59Z"
                + "&settled_at_to=2026-11-27T09:00:01Z&sort_by=settled_at:asc&per_page=100&page=1");
    assertThat(request.header("Authorization")).isEqualTo(LOGIN + ":" + SECRET_KEY);
  }

  @Test
  void aRowSettledOutsideTheRangeIsCountedAndNotReturnedWhateverTheBoundsOfTheFilterMean()
      throws Exception {
    row("2026-11-12T23:59:59.500Z");
    Row atStart = row("2026-11-13T00:00:00Z");
    Row beforeEnd = row("2026-11-27T08:59:59.999Z");
    row("2026-11-27T09:00:00Z");
    row("2026-11-27T09:00:00.700Z");

    QontoRows inclusive = client.settled(ACCOUNT, FROM, TO);
    qonto.exclusiveBounds();
    QontoRows exclusive = client.settled(ACCOUNT, FROM, TO);

    for (QontoRows rows : List.of(inclusive, exclusive)) {
      assertThat(ids(rows.rows())).containsExactly(atStart.id(), beforeEnd.id());
      assertThat(rows.outside()).isEqualTo(3);
    }
  }

  @Test
  void aRowWhoseSettledAtCannotBeReadIsHandedOnForTheCallerToRefuse() throws Exception {
    row("2026-11-20T10:00:00Z").field("settled_at", "20.11.2026");
    row("2026-11-21T10:00:00Z").without("settled_at");

    QontoRows rows = client.settled(ACCOUNT, FROM, TO);

    assertThat(rows.rows()).hasSize(2);
    assertThat(rows.outside()).isZero();
  }

  @Test
  void readsEveryPage() throws Exception {
    for (int i = 0; i < 250; i++) {
      row(FROM.plusSeconds(60L * i).toString());
    }

    QontoRows rows = client.settled(ACCOUNT, FROM, TO);

    assertThat(rows.rows()).hasSize(250);
    assertThat(ids(rows.rows())).doesNotHaveDuplicates();
    assertThat(searches()).hasSize(3);
    assertThat(searches().stream().map(request -> values(request, "page").getFirst()))
        .containsExactly("1", "2", "3");
  }

  @Test
  void aRangeWithMoreTransactionsThanQontoListsIsHalvedUntilEveryPieceFits() throws Exception {
    qonto.searchLimit(200);
    Instant from = Instant.parse("2026-11-27T00:00:00Z");
    Instant middle = Instant.parse("2026-11-27T04:00:00Z");
    Instant to = Instant.parse("2026-11-27T08:00:00Z");
    for (int i = 0; i < 120; i++) {
      row(from.plusSeconds(60L * i).toString());
      row(middle.plusSeconds(60L * i).toString());
    }
    Row atTheMiddle = row(middle.toString());

    QontoClient limited =
        new QontoClient(
            "company-a",
            qonto.server().uri(),
            secret("login", LOGIN),
            secret("secret-key", SECRET_KEY),
            TlsContexts.trustingAuthorities(qonto.certificate()),
            Duration.ofSeconds(5),
            Duration.ofSeconds(5),
            Duration.ofSeconds(1));
    QontoRows rows = limited.settled(ACCOUNT, from, to);

    assertThat(rows.rows()).hasSize(241);
    assertThat(ids(rows.rows())).doesNotHaveDuplicates().contains(atTheMiddle.id());
    assertThat(rows.pieces()).isEqualTo(2);
    assertThat(rows.outside()).isEqualTo(2);
    assertThat(searches().stream().map(request -> values(request, "page").getFirst()))
        .containsExactly("1", "2", "3", "1", "2", "1", "2");
    assertThat(values(searches().get(3), "settled_at_to")).containsExactly("2026-11-27T04:00:01Z");
    assertThat(values(searches().get(5), "settled_at_from"))
        .containsExactly("2026-11-27T03:59:59Z");
  }

  @Test
  void neverAsksForAPageBeyondTheLimitOfTenThousandTransactions() throws Exception {
    assertFails(
        () -> {
          qonto.answerOnce(Response.json(200, page(100, 10_001, 101)));
          client.settled(ACCOUNT, TO.minusSeconds(60), TO);
        },
        Kind.RESULT_TOO_LARGE,
        "Qonto for organization company-a holds more than the 10000 transactions it lists, even in"
            + " the shortest range Bankbote asks for");
    assertThat(searches()).hasSize(1);
    assertFails(
        () -> {
          qonto.answerOnce(Response.json(200, page(100, 10_000, 101)));
          client.settled(ACCOUNT, TO.minusSeconds(30), TO);
        },
        Kind.RESULT_TOO_LARGE,
        "Qonto for organization company-a holds more than the 10000 transactions it lists, even in"
            + " the shortest range Bankbote asks for");
    qonto.searchLimit(50);
    assertFails(
        () -> client.settled(ACCOUNT, TO.minusSeconds(60), TO),
        Kind.RESULT_TOO_LARGE,
        "Qonto for organization company-a holds more than the 10000 transactions it lists, even in"
            + " the shortest range Bankbote asks for");
    assertFails(
        () -> {
          qonto.answerOnce(Response.json(200, page(100, 10_001, 101)));
          client.unsettled(ACCOUNT, FROM, TO);
        },
        Kind.RESULT_TOO_LARGE,
        "Qonto for organization company-a holds more than the 10000 transactions it lists, even in"
            + " the shortest range Bankbote asks for");
  }

  @Test
  void aCountThatReachesTheLimitIsHalvedBecauseQontoMayStopCountingAtTenThousand()
      throws Exception {
    Row late = row(TO.minusSeconds(30).toString());
    for (String answer : List.of(page(100, 10_000, 100), page(100, 9_901, 100))) {
      int before = searches().size();
      qonto.answerOnce(Response.json(200, answer));

      QontoRows rows = client.settled(ACCOUNT, TO.minusSeconds(120), TO);

      assertThat(ids(rows.rows())).containsExactly(late.id());
      assertThat(rows.pieces()).isEqualTo(2);
      assertThat(searches()).hasSize(before + 3);
    }
    assertFails(
        () -> {
          qonto.answerOnce(Response.json(200, page(100, 10_000, 100)));
          client.settled(ACCOUNT, TO.minusSeconds(60), TO);
        },
        Kind.RESULT_TOO_LARGE,
        "Qonto for organization company-a holds more than the 10000 transactions it lists, even in"
            + " the shortest range Bankbote asks for");
    assertFails(
        () -> {
          qonto.answerOnce(Response.json(200, page(100, 10_000, 100)));
          client.unsettled(ACCOUNT, FROM, TO);
        },
        Kind.RESULT_TOO_LARGE,
        "Qonto for organization company-a holds more than the 10000 transactions it lists, even in"
            + " the shortest range Bankbote asks for");
  }

  @Test
  void anotherFailureOfAPieceIsNotAnsweredByHalvingIt() {
    qonto.unavailable(true);

    assertFails(
        () -> client.settled(ACCOUNT, FROM, TO),
        Kind.UNAVAILABLE,
        "Qonto for organization company-a answered HTTP 500 internal_error");
    assertThat(searches()).hasSize(1);
  }

  @Test
  void aListThatChangesWhileItIsReadFailsClosed() {
    for (int i = 0; i < 150; i++) {
      row(FROM.plusSeconds(60L * i).toString());
    }
    Row late = row("2026-11-26T10:00:00Z");
    qonto.beforePage(2, () -> late.status("reversed", "2026-11-27T08:59:00Z"));

    assertFails(
        () -> client.settled(ACCOUNT, FROM, TO),
        Kind.INVALID_ANSWER,
        "Qonto for organization company-a answered with a list of transactions that changed while"
            + " it was read");
  }

  @Test
  void aListOfTransactionsThatIsNotAsDocumentedIsRefused() {
    String prefix = "Qonto for organization company-a answered ";
    Map<String, String> answers =
        Map.of(
            "{\"transactions\":[]}",
            "without a readable total_count and total_pages",
            "{\"transactions\":[],\"meta\":{\"total_count\":0,\"total_pages\":\"1\"}}",
            "without a readable total_count and total_pages",
            "{\"transactions\":[],\"meta\":{\"total_count\":-1,\"total_pages\":1}}",
            "without a readable total_count and total_pages",
            "{\"transactions\":[],\"meta\":{\"total_count\":99999999999,\"total_pages\":1}}",
            "without a readable total_count and total_pages",
            "{\"transactions\":{},\"meta\":{\"total_count\":0,\"total_pages\":0}}",
            "with transactions that are no list",
            "{\"meta\":{\"total_count\":0,\"total_pages\":0}}",
            "with transactions that are no list",
            page(101, 101, 1),
            "with more transactions than a page holds",
            page(2, 3, 1),
            "with another number of transactions than it counts");
    answers.forEach((answer, message) -> {
      qonto.answerOnce(Response.json(200, answer));
      assertFails(() -> client.settled(ACCOUNT, FROM, TO), Kind.INVALID_ANSWER, prefix + message);
    });
  }

  @Test
  void asksForThePendingDeclinedAndReversedTransactionsUpdatedInTheRange() throws Exception {
    row("2026-11-20T10:00:00Z");
    Row pending = row("2026-11-20T10:00:00Z").status("pending", "2026-11-25T10:00:00Z");
    Row declined = row("2026-11-20T10:00:00Z").status("declined", "2026-11-21T10:00:00Z");
    Row reversed = row("2026-11-20T10:00:00Z").status("reversed", "2026-11-26T10:00:00Z");
    row("2026-11-01T10:00:00Z").status("pending", "2026-11-02T10:00:00Z");

    List<JsonNode> rows = client.unsettled(ACCOUNT, FROM, TO);

    assertThat(ids(rows)).containsExactly(declined.id(), pending.id(), reversed.id());
    Request request = searches().getFirst();
    assertThat(values(request, "status[]")).containsExactly("pending", "declined", "reversed");
    assertThat(values(request, "updated_at_from")).containsExactly("2026-11-12T23:59:59Z");
    assertThat(values(request, "updated_at_to")).containsExactly("2026-11-27T09:00:01Z");
    assertThat(values(request, "sort_by")).containsExactly("updated_at:asc");
    assertThat(values(request, "settled_at_from")).isEmpty();
  }

  @Test
  void refusesAnIdOfABankAccountThatIsNoUuidAndARangeThatDoesNotBeginBeforeItEnds() {
    for (String id : new String[] {null, "", "1", A1, ACCOUNT + "&iban=" + A1}) {
      assertThatThrownBy(() -> client.settled(id, FROM, TO))
          .isInstanceOf(IllegalArgumentException.class)
          .hasMessage("the id of the bank account is not a UUID");
    }
    assertThatThrownBy(() -> client.unsettled("x", FROM, TO))
        .hasMessage("the id of the bank account is not a UUID");
    for (Instant[] range : new Instant[][] {{null, TO}, {FROM, null}, {TO, TO}, {TO, FROM}}) {
      assertThatThrownBy(() -> client.settled(ACCOUNT, range[0], range[1]))
          .isInstanceOf(IllegalArgumentException.class)
          .hasMessage("the range must begin before it ends");
    }
    assertThat(qonto.server().requests()).isEmpty();
  }

  @Test
  void anUnknownBankAccountIsARefusalThatNamesQontosCode() {
    assertThatThrownBy(() -> client.settled(OTHER, FROM, TO))
        .isInstanceOfSatisfying(
            QontoException.class,
            e -> {
              assertThat(e.kind()).isEqualTo(Kind.REFUSED);
              assertThat(e.status()).isEqualTo(404);
            })
        .hasMessage("Qonto for organization company-a answered HTTP 404 not_found");
  }

  @Test
  void waitsAfterHttp429OneSecondAndThenTwiceAsLongEachTime() throws Exception {
    qonto.rateLimitOnce().rateLimitOnce().rateLimitOnce();

    assertThat(client.accounts()).hasSize(1);

    assertThat(waits)
        .containsExactly(Duration.ofSeconds(1), Duration.ofSeconds(2), Duration.ofSeconds(4));
    waits.clear();
    qonto.rateLimitOnce();
    client.settled(ACCOUNT, FROM, TO);
    assertThat(waits).containsExactly(Duration.ofSeconds(1));
  }

  @Test
  void aRateLimitLongerThanTheWaitOfOneCallFailsTheCall() {
    for (int i = 0; i < 5; i++) {
      qonto.rateLimitOnce();
    }

    assertThatThrownBy(client::accounts)
        .isInstanceOfSatisfying(
            QontoException.class,
            e -> {
              assertThat(e.kind()).isEqualTo(Kind.RATE_LIMITED);
              assertThat(e.status()).isEqualTo(429);
            })
        .hasMessage(
            "Qonto for organization company-a limits the rate of requests (HTTP 429) for longer"
                + " than Bankbote waits");
    assertThat(waits)
        .containsExactly(
            Duration.ofSeconds(1),
            Duration.ofSeconds(2),
            Duration.ofSeconds(4),
            Duration.ofSeconds(8));
  }

  @Test
  void waitsAfterHttp503ForTheSecondsOfRetryAfterAtLeastOneWithinTheSameWait() throws Exception {
    qonto.unavailableOnce("7").unavailableOnce("0");

    assertThat(client.settled(ACCOUNT, FROM, TO).rows()).isEmpty();

    assertThat(waits).containsExactly(Duration.ofSeconds(7), Duration.ofSeconds(1));
    qonto.unavailableOnce("21");
    assertFails(
        () -> client.settled(ACCOUNT, FROM, TO),
        Kind.UNAVAILABLE,
        "Qonto for organization company-a is unavailable (HTTP 503) for longer than Bankbote"
            + " waits");
  }

  @Test
  void anHttp503WithoutReadableRetryAfterIsAFailure() {
    qonto.unavailableOnce(null);
    assertFails(
        client::accounts,
        Kind.UNAVAILABLE,
        "Qonto for organization company-a answered HTTP 503 service_unavailable");
    qonto.unavailableOnce("soon");
    assertFails(
        client::accounts,
        Kind.UNAVAILABLE,
        "Qonto for organization company-a answered HTTP 503 service_unavailable");
    assertThat(waits).isEmpty();
  }

  @Test
  void anInterruptedWaitEndsTheCall() {
    QontoClient interrupted =
        client(
            qonto.server().uri(),
            SECRET_KEY,
            TlsContexts.trustingAuthorities(qonto.certificate()),
            Duration.ofSeconds(20),
            wait -> {
              throw new InterruptedException();
            },
            1 << 24);
    qonto.rateLimitOnce();
    try {
      assertFails(
          interrupted::accounts,
          Kind.UNAVAILABLE,
          "interrupted while waiting for Qonto for organization company-a");
      assertThat(Thread.currentThread().isInterrupted()).isTrue();
    } finally {
      Thread.interrupted();
    }
  }

  @Test
  void anInterruptedRequestEndsTheCall() {
    Thread.currentThread().interrupt();
    try {
      assertFails(
          client::accounts,
          Kind.UNAVAILABLE,
          "interrupted while waiting for Qonto for organization company-a");
    } finally {
      Thread.interrupted();
    }
  }

  @Test
  void otherAnswersAreFailuresThatNameTheStatusAndNeverTheBody() {
    qonto.answerOnce(
        new Response(302, "text/plain", "", Map.of("Location", "https://example.com/v2")));
    assertFails(
        client::accounts,
        Kind.UNAVAILABLE,
        "Qonto for organization company-a answered HTTP 302, a redirect, which Bankbote does not"
            + " follow");
    assertThat(qonto.server().requests()).hasSize(1);
    qonto.answerOnce(Response.json(500, "Example GmbH is down"));
    assertFails(
        client::accounts, Kind.UNAVAILABLE, "Qonto for organization company-a answered HTTP 500");
    qonto.answerOnce(
        Response.json(
            400,
            "{\"errors\":[{\"code\":\"date_invalid\",\"detail\":\"created_at_from is not well"
                + " formatted\"}]}"));
    assertFails(
        client::accounts,
        Kind.REFUSED,
        "Qonto for organization company-a answered HTTP 400 date_invalid");
    qonto.answerOnce(Response.json(422, "{\"errors\":[{\"code\":\"missing\"}]}"));
    assertFails(
        client::accounts,
        Kind.REFUSED,
        "Qonto for organization company-a answered HTTP 422 missing");
  }

  @Test
  void anAnswerLargerThanTheLimitIsNotRead() {
    QontoClient small =
        client(
            qonto.server().uri(),
            SECRET_KEY,
            TlsContexts.trustingAuthorities(qonto.certificate()),
            Duration.ZERO,
            waits::add,
            64);

    assertFails(
        small::accounts,
        Kind.INVALID_ANSWER,
        "Qonto for organization company-a answered with more than 64 bytes");
  }

  @Test
  void aServerThatCannotBeReachedOrHangsUpIsUnavailable() {
    qonto.answerOnce(
        new Response(200, "application/json", "{", Map.of(FakeHttpServer.TRUNCATE, "1")));
    assertThatThrownBy(client::accounts)
        .isInstanceOfSatisfying(
            QontoException.class, e -> assertThat(e.kind()).isEqualTo(Kind.UNAVAILABLE))
        .hasMessageStartingWith("Qonto for organization company-a cannot be reached: ");
    URI closed = qonto.server().uri();
    qonto.close();
    assertThatThrownBy(client(closed, SECRET_KEY)::accounts)
        .isInstanceOfSatisfying(
            QontoException.class, e -> assertThat(e.kind()).isEqualTo(Kind.UNAVAILABLE))
        .hasMessageStartingWith("Qonto for organization company-a cannot be reached: ");
  }

  @Test
  void trustsOnlyTheConfiguredAuthoritiesAndSendsTheKeyToNoOtherCertificate() {
    SSLContext other = TlsContexts.trustingAuthorities(TestCertificate.create(dir, "other").pem());
    QontoClient distrusting =
        client(qonto.server().uri(), SECRET_KEY, other, Duration.ZERO, waits::add, 1 << 24);

    assertThatThrownBy(distrusting::accounts)
        .hasMessageStartingWith(
            "Qonto for organization company-a cannot be reached: SSLHandshakeException");
    assertThat(qonto.server().requests()).isEmpty();
  }

  @Test
  void checksTheHostNameOfTheCertificate() {
    TestCertificate other =
        TestCertificate.create(dir, "other", "CN=other.example.com", "dns:other.example.com");
    try (FakeHttpServer server = FakeHttpServer.https(other.serverContext())) {
      QontoClient misnamed =
          client(
              server.uri(),
              SECRET_KEY,
              TlsContexts.trustingAuthorities(other.pem()),
              Duration.ZERO,
              waits::add,
              1 << 24);

      assertThatThrownBy(misnamed::accounts)
          .isInstanceOfSatisfying(
              QontoException.class, e -> assertThat(e.kind()).isEqualTo(Kind.UNAVAILABLE))
          .hasMessageStartingWith(
              "Qonto for organization company-a cannot be reached: SSLHandshakeException");
      assertThat(server.requests()).isEmpty();
    }
  }

  @Test
  void acceptsOnlyABareHttpsAddress() {
    for (String url :
        new String[] {
          "http://thirdparty.qonto.com", "ftp://thirdparty.qonto.com", "thirdparty.qonto.com"
        }) {
      assertThatThrownBy(() -> client(URI.create(url), SECRET_KEY))
          .hasMessage("the Qonto address must use https");
    }
    assertThatThrownBy(() -> client(null, SECRET_KEY))
        .hasMessage("the Qonto address must use https");
    for (String url :
        new String[] {
          "https:///v2",
          "https://user@thirdparty.qonto.com",
          "https://thirdparty.qonto.com?x=1",
          "https://thirdparty.qonto.com#x",
          "https://thirdparty.qonto.com/v2"
        }) {
      assertThatThrownBy(() -> client(URI.create(url), SECRET_KEY))
          .hasMessage("the Qonto address must be a host without user, path, query or fragment");
    }
    client(URI.create("https://thirdparty.qonto.com/"), SECRET_KEY);
    client(URI.create("HTTPS://thirdparty.qonto.com"), SECRET_KEY);
  }

  @Test
  void knowsQontosProductionHost() {
    assertThat(QontoClient.isQontoHost(QontoClient.PRODUCTION)).isTrue();
    assertThat(QontoClient.isQontoHost(URI.create("https://THIRDPARTY.qonto.com/"))).isTrue();
    assertThat(QontoClient.isQontoHost(null)).isFalse();
    assertThat(QontoClient.isQontoHost(URI.create("http://thirdparty.qonto.com"))).isFalse();
    assertThat(QontoClient.isQontoHost(URI.create("https://thirdparty.qonto.com:8443"))).isFalse();
    assertThat(QontoClient.isQontoHost(URI.create("https://thirdparty.qonto.com.example.com")))
        .isFalse();
    assertThat(QontoClient.isQontoHost(URI.create("https:///v2"))).isFalse();
  }

  @Test
  void aQontoExceptionWithoutAnAnswerHasNoStatus() {
    assertThat(new QontoException(Kind.UNAVAILABLE, "x").status()).isZero();
  }
}
