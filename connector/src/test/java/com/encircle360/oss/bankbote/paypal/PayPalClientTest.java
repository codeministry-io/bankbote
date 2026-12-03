package com.encircle360.oss.bankbote.paypal;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import com.encircle360.oss.bankbote.paypal.PayPalException.Kind;
import com.encircle360.oss.bankbote.secret.Secret;
import com.encircle360.oss.bankbote.testing.FakeHttpServer;
import com.encircle360.oss.bankbote.testing.FakeHttpServer.Request;
import com.encircle360.oss.bankbote.testing.FakeHttpServer.Response;
import com.encircle360.oss.bankbote.testing.FakePayPal;
import com.encircle360.oss.bankbote.testing.FakePayPal.Row;
import com.encircle360.oss.bankbote.testing.TestCertificate;
import com.encircle360.oss.bankbote.tls.TlsContexts;
import java.math.BigDecimal;
import java.net.URI;
import java.net.URLDecoder;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Clock;
import java.time.Duration;
import java.time.Instant;
import java.time.ZoneId;
import java.time.ZoneOffset;
import java.util.ArrayList;
import java.util.Base64;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.concurrent.CopyOnWriteArrayList;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicReference;
import java.util.function.Function;
import javax.net.ssl.SSLContext;
import org.assertj.core.api.ThrowableAssert.ThrowingCallable;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

class PayPalClientTest {

  private static final String MERCHANT = FakePayPal.MERCHANT;
  private static final String CLIENT_ID = "test-client-id-Zq81";
  private static final String CLIENT_SECRET = "test-client-secret-Kx42";
  private static final Instant NOW = Instant.parse("2026-11-27T09:00:00Z");

  /** A clock the test moves. */
  static final class MovingClock extends Clock {
    private final AtomicReference<Instant> now;

    MovingClock(Instant start) {
      this.now = new AtomicReference<>(start);
    }

    void advance(Duration duration) {
      now.updateAndGet(instant -> instant.plus(duration));
    }

    @Override
    public ZoneId getZone() {
      return ZoneOffset.UTC;
    }

    @Override
    public Clock withZone(ZoneId zone) {
      return this;
    }

    @Override
    public Instant instant() {
      return now.get();
    }
  }

  @TempDir Path dir;
  private MovingClock clock;
  private FakePayPal paypal;
  private final List<Duration> waits = new CopyOnWriteArrayList<>();
  private PayPalClient client;

  @BeforeEach
  void start() {
    clock = new MovingClock(NOW);
    paypal = new FakePayPal(dir, CLIENT_ID, CLIENT_SECRET).clock(clock);
    client = client(paypal.server().uri(), CLIENT_SECRET);
  }

  @AfterEach
  void stop() {
    paypal.close();
  }

  private PayPalClient client(URI uri, String secret) {
    return client(uri, secret, TlsContexts.trustingAuthorities(paypal.certificate()), 1 << 25);
  }

  private PayPalClient client(URI uri, String secret, SSLContext tls, int maxBytes) {
    return new PayPalClient(
        MERCHANT,
        uri,
        secret("client-id", CLIENT_ID),
        secret("client-secret-" + secret.hashCode(), secret),
        tls,
        Duration.ofSeconds(5),
        Duration.ofSeconds(5),
        Duration.ofMinutes(2),
        clock,
        waits::add,
        maxBytes);
  }

  private Secret secret(String name, String value) {
    try {
      return Secret.fromFile(Files.writeString(dir.resolve(name), value + "\n"));
    } catch (java.io.IOException e) {
      throw new java.io.UncheckedIOException(e);
    }
  }

  private List<Request> requests(String path) {
    return paypal.server().requests().stream()
        .filter(request -> request.uri().getPath().equals(path))
        .toList();
  }

  private List<Request> searches() {
    return requests("/v1/reporting/transactions");
  }

  private static Map<String, String> query(Request request) {
    Map<String, String> values = new HashMap<>();
    for (String pair : request.uri().getRawQuery().split("&")) {
      String[] parts = pair.split("=", 2);
      values.put(parts[0], URLDecoder.decode(parts[1], StandardCharsets.UTF_8));
    }
    return values;
  }

  /** Answers {@code path} with {@code answer} and everything else as the stand-in PayPal. */
  private void intercept(String path, Function<Request, Response> answer) {
    FakeHttpServer.Handler real = paypal.handlerForTests();
    paypal
        .server()
        .handler(request ->
            request.uri().getPath().equals(path) ? answer.apply(request) : real.handle(request));
  }

  private static void assertFails(ThrowingCallable call, Kind kind, String message) {
    assertThatThrownBy(call)
        .isInstanceOfSatisfying(PayPalException.class, e -> assertThat(e.kind()).isEqualTo(kind))
        .hasMessage(message);
  }

  private static Instant at(String text) {
    return Instant.parse(text);
  }

  // The token

  @Test
  void getsATokenWithTheClientCredentialsOfTheMerchantAndReusesIt() throws Exception {
    assertThat(client.scopes())
        .containsExactlyInAnyOrder(PayPalClient.SEARCH_SCOPE, PayPalClient.BALANCES_SCOPE);
    client.balances(null);
    client.transactions(at("2026-11-20T00:00:00Z"), at("2026-11-21T00:00:00Z"));

    List<Request> tokens = requests("/v1/oauth2/token");
    assertThat(tokens).hasSize(1);
    Request token = tokens.getFirst();
    assertThat(token.method()).isEqualTo("POST");
    assertThat(token.header("Authorization"))
        .isEqualTo(
            "Basic "
                + Base64.getEncoder()
                    .encodeToString(
                        (CLIENT_ID + ":" + CLIENT_SECRET).getBytes(StandardCharsets.UTF_8)));
    assertThat(token.header("Content-Type")).isEqualTo("application/x-www-form-urlencoded");
    assertThat(token.body()).isEqualTo("grant_type=client_credentials");
    for (Request request : paypal.server().requests()) {
      if (!request.uri().getPath().equals("/v1/oauth2/token")) {
        assertThat(request.header("Authorization")).startsWith("Bearer A21AA");
        assertThat(request.header("PayPal-Enforce-ISO8601-Format")).isEqualTo("true");
        assertThat(request.header("Accept")).isEqualTo("application/json");
      }
    }
  }

  @Test
  void renewsTheTokenFiveMinutesBeforeItExpires() throws Exception {
    paypal.tokenLifetime(3600);
    client.scopes();
    clock.advance(Duration.ofSeconds(3600 - 301));
    client.scopes();
    assertThat(requests("/v1/oauth2/token")).hasSize(1);

    clock.advance(Duration.ofSeconds(1));
    client.scopes();
    assertThat(requests("/v1/oauth2/token")).hasSize(2);
  }

  @Test
  void neverReusesATokenThatLivesFiveMinutesOrLess() throws Exception {
    paypal.tokenLifetime(300);
    client.scopes();
    client.scopes();
    assertThat(requests("/v1/oauth2/token")).hasSize(2);
  }

  @Test
  void renewsTheTokenOnceWhenPayPalRefusesIt() throws Exception {
    client.scopes();
    paypal.expireTokenOnce();

    assertThat(client.balances(null).accountId()).isEqualTo(MERCHANT);
    assertThat(requests("/v1/oauth2/token")).hasSize(2);
    assertThat(requests("/v1/reporting/balances")).hasSize(2);
  }

  @Test
  void failsWhenPayPalRefusesTheRenewedTokenToo() {
    paypal.expireTokenOnce().expireTokenOnce();

    assertFails(
        () -> client.balances(null),
        Kind.AUTHENTICATION,
        "PayPal for merchant AB…MN refused a new access token (HTTP 401 AUTHENTICATION_FAILURE)");
    assertThat(requests("/v1/oauth2/token")).hasSize(2);
  }

  @Test
  void failsWhenPayPalRefusesTheClientIdAndSecret() {
    PayPalClient wrong = client(paypal.server().uri(), "another-secret-Wq19");

    assertFails(
        wrong::scopes,
        Kind.AUTHENTICATION,
        "PayPal for merchant AB…MN refused the client id and secret (HTTP 401 INVALID_CLIENT)");
  }

  @Test
  void refusesATokenAnswerThatIsNoBearerToken() {
    for (String answer :
        new String[] {
          "{\"token_type\":\"Bearer\",\"expires_in\":3600}",
          "{\"access_token\":\"A21 AA\",\"token_type\":\"Bearer\",\"expires_in\":3600}",
          "{\"access_token\":7,\"token_type\":\"Bearer\",\"expires_in\":3600}",
          "{\"access_token\":\"A21AA\",\"token_type\":\"Basic\",\"expires_in\":3600}",
          "{\"access_token\":\"A21AA\",\"token_type\":1,\"expires_in\":3600}",
          "{\"access_token\":\"A21AA\",\"token_type\":\"Bearer\",\"expires_in\":\"3600\"}",
          "{\"access_token\":\"A21AA\",\"token_type\":\"Bearer\",\"expires_in\":100000000000000000000}",
          "{\"access_token\":\"A21AA\",\"token_type\":\"Bearer\",\"expires_in\":1.5}",
          "{\"access_token\":\"A21AA\",\"token_type\":\"Bearer\",\"expires_in\":0}",
          "{\"access_token\":\"A21AA\",\"token_type\":\"Bearer\",\"expires_in\":3600,\"scope\":[]}",
        }) {
      intercept("/v1/oauth2/token", request -> Response.json(200, answer));
      assertFails(
          client::scopes,
          Kind.INVALID_ANSWER,
          "PayPal for merchant AB…MN answered to the token request with something other than a"
              + " bearer token");
    }
    for (String answer : new String[] {"[]", "not json"}) {
      intercept("/v1/oauth2/token", request -> Response.json(200, answer));
      assertFails(
          client::scopes,
          Kind.INVALID_ANSWER,
          "PayPal for merchant AB…MN answered with something other than a JSON object");
    }
  }

  @Test
  void aTokenWithoutScopeHasNone() throws Exception {
    intercept(
        "/v1/oauth2/token",
        request ->
            Response.json(
                200, "{\"access_token\":\"A21AA\",\"token_type\":\"bearer\",\"expires_in\":9}"));

    assertThat(client.scopes()).isEmpty();
  }

  @Test
  void namesTheErrorOfAFailedTokenRequest() {
    intercept(
        "/v1/oauth2/token",
        request ->
            Response.json(
                400,
                "{\"error\":\"unsupported_grant_type\",\"error_description\":\"Grant Type is NULL\"}"));
    assertFails(
        client::scopes,
        Kind.REFUSED,
        "PayPal for merchant AB…MN answered HTTP 400 UNSUPPORTED_GRANT_TYPE");

    intercept("/v1/oauth2/token", request -> new Response(500, "text/html", "<html>", Map.of()));
    assertFails(client::scopes, Kind.UNAVAILABLE, "PayPal for merchant AB…MN answered HTTP 500");
  }

  private static final String LACKS_SEARCH =
      "the PayPal app of merchant AB…MN lacks the scope"
          + " https://uri.paypal.com/services/reporting/search/read, which reading the"
          + " transactions needs";

  /** The message must never carry the token, which the stand-in begins with {@code A21AA}. */
  private static void assertFailsWithoutToken(ThrowingCallable call, String message) {
    assertThatThrownBy(call)
        .isInstanceOfSatisfying(
            PayPalException.class, e -> assertThat(e.kind()).isEqualTo(Kind.MISSING_SCOPE))
        .hasMessage(message)
        .satisfies(e -> assertThat(e.toString()).doesNotContain("A21AA"));
  }

  @Test
  void failsWithAClearMessageWhenTheAppLacksTheSearchScope() {
    paypal.scopes(FakePayPal.BALANCES_SCOPE);

    assertFailsWithoutToken(
        () -> client.transactions(at("2026-11-20T00:00:00Z"), at("2026-11-21T00:00:00Z")),
        LACKS_SEARCH);
    assertThat(searches()).isEmpty();
  }

  @Test
  void theBalancesAreAskedForWhateverTheScopeOfTheTokenSaysAsObservedInOneRealAccount()
      throws Exception {
    paypal.scopes(FakePayPal.SEARCH_SCOPE).balancesWithoutScope();

    assertThat(client.verifiedBalances().accountId()).isEqualTo(MERCHANT);
    assertThat(client.verifiedBalancesUnlessRefused()).isPresent();
    assertThat(client.balances(at("2026-11-01T00:00:00Z")).asOfTime())
        .isEqualTo(at("2026-11-01T00:00:00Z"));
    assertThat(requests("/v1/reporting/balances")).hasSize(3);
    assertThat(requests("/v1/oauth2/token")).hasSize(1);
  }

  @Test
  void namesOnlyTheSearchScopeAndNoOtherScopeOfTheToken() {
    paypal.scopes("https://uri.paypal.com/services/invoicing", "openid");

    assertFailsWithoutToken(client::verifiedBalances, LACKS_SEARCH);
    assertFailsWithoutToken(client::verifiedBalancesUnlessRefused, LACKS_SEARCH);
    assertFailsWithoutToken(
        () -> client.transactions(at("2026-11-20T00:00:00Z"), at("2026-11-21T00:00:00Z")),
        LACKS_SEARCH);
    assertThat(requests("/v1/oauth2/token")).hasSize(3);
    assertThat(requests("/v1/reporting/balances")).isEmpty();
    assertThat(searches()).isEmpty();
  }

  @Test
  void aRefusalOfTheBalancesIsRememberedForTheLifeOfTheToken() throws Exception {
    paypal.tokenLifetime(3600).scopes(FakePayPal.SEARCH_SCOPE);

    assertThat(client.verifiedBalancesUnlessRefused()).isEmpty();
    assertThat(client.verifiedBalancesUnlessRefused()).isEmpty();
    assertThat(requests("/v1/reporting/balances")).hasSize(1);
    paypal.balancesWithoutScope();
    assertThat(client.verifiedBalancesUnlessRefused()).isEmpty();
    assertThat(requests("/v1/reporting/balances")).hasSize(1);
    assertThat(requests("/v1/oauth2/token")).hasSize(1);

    clock.advance(Duration.ofSeconds(3600 - 300));
    assertThat(client.verifiedBalancesUnlessRefused().orElseThrow().accountId())
        .isEqualTo(MERCHANT);
    assertThat(requests("/v1/reporting/balances")).hasSize(2);
    assertThat(requests("/v1/oauth2/token")).hasSize(2);
  }

  @Test
  void onlyTheDocumentedRefusalCountsAsRefusedAndEveryOtherFailureOfTheBalancesStaysOne()
      throws Exception {
    paypal.balance("EUR", "1.00", "1.00", "0.00");
    List<Failure> failures =
        List.of(
            new Failure(
                Response.json(403, "{\"name\":\"PERMISSION_DENIED\",\"debug_id\":\"a1b2c3\"}"),
                Kind.REFUSED,
                "answered HTTP 403 PERMISSION_DENIED, debug id a1b2c3"),
            new Failure(Response.json(403, "not json"), Kind.REFUSED, "answered HTTP 403"),
            new Failure(
                new Response(503, "text/plain", "down", Map.of()),
                Kind.UNAVAILABLE,
                "answered HTTP 503"),
            new Failure(
                Response.json(400, "{\"name\":\"INVALID_REQUEST\"}"),
                Kind.REFUSED,
                "answered HTTP 400 INVALID_REQUEST"),
            new Failure(
                Response.json(200, "[]"),
                Kind.INVALID_ANSWER,
                "answered with something other than a JSON object"));
    for (Failure failure : failures) {
      intercept("/v1/reporting/balances", request -> failure.answer());
      assertFails(
          client::verifiedBalancesUnlessRefused,
          failure.kind(),
          "PayPal for merchant AB…MN " + failure.message());
    }
    paypal.server().handler(paypal.handlerForTests());
    paypal.accountId("ZZ9YXWVUTSRQP");
    assertFails(
        client::verifiedBalancesUnlessRefused,
        Kind.WRONG_ACCOUNT,
        "PayPal for merchant AB…MN answered for another account than the configured merchant;"
            + " the client id and secret belong to another PayPal account");
    paypal.accountId(MERCHANT);
    assertThat(client.verifiedBalancesUnlessRefused()).isPresent();
    assertThat(requests("/v1/oauth2/token")).hasSize(1);
  }

  @Test
  void aTokenWithoutTheSearchScopeIsNotKeptSoTheNextCallAsksPayPalAgain() throws Exception {
    paypal.scopes(FakePayPal.BALANCES_SCOPE);
    assertFailsWithoutToken(
        () -> client.transactions(at("2026-11-20T00:00:00Z"), at("2026-11-21T00:00:00Z")),
        LACKS_SEARCH);
    assertThat(requests("/v1/oauth2/token")).hasSize(1);

    paypal.scopes(FakePayPal.SEARCH_SCOPE, FakePayPal.BALANCES_SCOPE);
    client.transactions(at("2026-11-20T00:00:00Z"), at("2026-11-21T00:00:00Z"));
    client.verifiedBalances();

    assertThat(requests("/v1/oauth2/token")).hasSize(2);
    assertThat(searches()).hasSize(1);
  }

  @Test
  void aRenewedTokenWithoutTheScopeIsNeitherUsedNorKept() throws Exception {
    client.transactions(at("2026-11-20T00:00:00Z"), at("2026-11-21T00:00:00Z"));
    paypal.scopes(FakePayPal.BALANCES_SCOPE).expireTokenOnce();

    assertFailsWithoutToken(
        () -> client.transactions(at("2026-11-20T00:00:00Z"), at("2026-11-21T00:00:00Z")),
        LACKS_SEARCH + " (read 0 of 1 pieces of the range)");
    assertThat(requests("/v1/oauth2/token")).hasSize(2);
    assertThat(searches()).hasSize(2);

    paypal.scopes(FakePayPal.SEARCH_SCOPE, FakePayPal.BALANCES_SCOPE);
    client.transactions(at("2026-11-20T00:00:00Z"), at("2026-11-21T00:00:00Z"));
    assertThat(requests("/v1/oauth2/token")).hasSize(3);
  }

  @Test
  void theScopesOfATokenWithoutTheSearchScopeAreShownButTheTokenIsNotKept() throws Exception {
    paypal.scopes(FakePayPal.BALANCES_SCOPE);
    assertThat(client.scopes()).containsExactly(PayPalClient.BALANCES_SCOPE);

    paypal.scopes(FakePayPal.SEARCH_SCOPE);
    assertThat(client.scopes()).containsExactly(PayPalClient.SEARCH_SCOPE);
    paypal.scopes(FakePayPal.SEARCH_SCOPE, FakePayPal.BALANCES_SCOPE);
    assertThat(client.scopes()).containsExactly(PayPalClient.SEARCH_SCOPE);

    assertThat(requests("/v1/oauth2/token")).hasSize(2);
  }

  @Test
  void theSearchScopeIsRequiredBeforeTheBalancesAreAskedFor() throws Exception {
    paypal.scopes(FakePayPal.BALANCES_SCOPE);
    assertFailsWithoutToken(client::verifiedBalancesUnlessRefused, LACKS_SEARCH);
    assertFailsWithoutToken(() -> client.balances(null), LACKS_SEARCH);
    assertThat(requests("/v1/oauth2/token")).hasSize(2);
    assertThat(requests("/v1/reporting/balances")).isEmpty();
  }

  // The account without the balances

  private static final String NO_ACCOUNT =
      "PayPal for merchant AB…MN named no account_number in the transaction search, and without"
          + " the balances nothing else identifies the account";

  private static String another(String masked, int length) {
    return "PayPal for merchant AB…MN answered the transaction search for another account than"
        + " the configured merchant (account_number "
        + masked
        + ", "
        + length
        + " characters); the client id and secret belong to another PayPal account, or PayPal"
        + " writes another number than the merchant id there";
  }

  private static final String DIFFERENT =
      "PayPal for merchant AB…MN named 2 different account numbers in the transaction search of"
          + " one range";

  @Test
  void theAccountNumberOfTheSearchIsAssumedToBeTheMerchantIdOfTheAccountSettings()
      throws Exception {
    paypal.scopes(FakePayPal.SEARCH_SCOPE);
    paypal.transaction("1DD00000000000001", "2026-11-20T10:00:00Z", "10.00", "EUR");

    PayPalTransactions result =
        client.verifiedTransactions(at("2026-11-20T00:00:00Z"), at("2026-11-21T00:00:00Z"));

    assertThat(result.transactions()).hasSize(1);
    assertThat(requests("/v1/reporting/balances")).isEmpty();
  }

  @Test
  void failsClosedWhenAnyPageOfTheSearchNamesNoAccount() {
    for (int i = 0; i < 501; i++) {
      paypal.transaction(
          String.format("4AA%014d", i),
          Instant.parse("2026-11-15T00:00:00Z").plusSeconds(i).toString(),
          "1.00",
          "EUR");
    }
    paypal.accountNumbers(MERCHANT, null);

    assertFails(
        () -> client.verifiedTransactions(at("2026-11-14T00:00:00Z"), at("2026-11-16T00:00:00Z")),
        Kind.UNVERIFIED_ACCOUNT,
        NO_ACCOUNT);
    assertThat(searches())
        .extracting(request -> query(request).get("page"))
        .containsExactly("1", "2");
  }

  @Test
  void failsClosedWhenTheSearchNamesAnotherAccountAndShowsOnlyItsMaskAndLength() {
    for (String[] other :
        new String[][] {{"ZZ9YXWVUTSRQP", "ZZ…QP"}, {"1234567890123456", "12…56"}, {"AB2", "…"}}) {
      paypal.accountNumbers(other[0]);
      assertThatThrownBy(() ->
              client.verifiedTransactions(at("2026-11-20T00:00:00Z"), at("2026-11-21T00:00:00Z")))
          .isInstanceOfSatisfying(
              PayPalException.class, e -> assertThat(e.kind()).isEqualTo(Kind.WRONG_ACCOUNT))
          .hasMessage(another(other[1], other[0].length()))
          .satisfies(e -> assertThat(e.getMessage()).doesNotContain(other[0]));
    }
  }

  @Test
  void failsClosedWhenThePiecesOfARangeNameDifferentAccounts() {
    paypal.accountNumbers(MERCHANT, "ZZ9YXWVUTSRQP");

    assertFails(
        () -> client.verifiedTransactions(at("2026-10-10T00:00:00Z"), at("2026-11-20T00:00:00Z")),
        Kind.WRONG_ACCOUNT,
        DIFFERENT);
    assertThat(searches()).hasSize(2);
  }

  @Test
  void verifiesTheHalvesOfAPieceThatPayPalFindsTooLarge() throws Exception {
    paypal.resultSetLimit(1);
    paypal.transaction("5AA00000000000001", "2026-11-10T12:00:00Z", "1.00", "EUR");
    paypal.transaction("5AA00000000000002", "2026-11-20T12:00:00Z", "1.00", "EUR");

    assertThat(
            client
                .verifiedTransactions(at("2026-11-09T00:00:00Z"), at("2026-11-21T00:00:00Z"))
                .transactions())
        .hasSize(2);

    paypal.accountNumbers(MERCHANT, "ZZ9YXWVUTSRQP");
    assertFails(
        () -> client.verifiedTransactions(at("2026-11-09T00:00:00Z"), at("2026-11-21T00:00:00Z")),
        Kind.WRONG_ACCOUNT,
        DIFFERENT);
  }

  @Test
  void anAnswerWithoutTransactionsIsVerifiedToo() throws Exception {
    paypal.accountNumbers((String) null);
    assertFails(
        () -> client.verifiedTransactions(at("2026-11-20T00:00:00Z"), at("2026-11-21T00:00:00Z")),
        Kind.UNVERIFIED_ACCOUNT,
        NO_ACCOUNT);

    paypal.accountNumbers(MERCHANT);
    assertThat(
            client
                .verifiedTransactions(at("2026-11-20T00:00:00Z"), at("2026-11-21T00:00:00Z"))
                .transactions())
        .isEmpty();
  }

  @Test
  void aRangeWithoutAnyAnswerCannotBeVerified() {
    assertFails(
        () -> client.verifiedTransactions(at("2026-12-01T00:00:00Z"), at("2026-12-02T00:00:00Z")),
        Kind.UNVERIFIED_ACCOUNT,
        NO_ACCOUNT);
    assertThat(searches()).isEmpty();
  }

  @Test
  void refusesAnAccountNumberThatIsNotAsSpecified() {
    for (String answer :
        new String[] {
          "{\"account_number\":\"AB-2CDEFGH3JMN\",\"total_pages\":0}",
          "{\"account_number\":\"\",\"total_pages\":0}",
          "{\"account_number\":7,\"total_pages\":0}",
          "{\"account_number\":\"" + "A".repeat(256) + "\",\"total_pages\":0}",
        }) {
      intercept("/v1/reporting/transactions", request -> Response.json(200, answer));
      assertFails(
          () -> client.verifiedTransactions(at("2026-11-20T00:00:00Z"), at("2026-11-21T00:00:00Z")),
          Kind.INVALID_ANSWER,
          "PayPal for merchant AB…MN answered with an account_number that is not as specified"
              + " (read 0 of 1 pieces of the range)");
    }
    intercept(
        "/v1/reporting/transactions",
        request ->
            Response.json(
                200, "{\"account_number\":\"" + "A".repeat(255) + "\",\"total_pages\":0}"));
    assertFails(
        () -> client.verifiedTransactions(at("2026-11-20T00:00:00Z"), at("2026-11-21T00:00:00Z")),
        Kind.WRONG_ACCOUNT,
        another("AA…AA", 255));
  }

  @Test
  void withTheBalancesTheSearchIsReadAsBeforeWithoutItsAccountNumber() throws Exception {
    paypal.transaction("1DD00000000000001", "2026-11-20T10:00:00Z", "10.00", "EUR");
    for (String value : new String[] {"ZZ9YXWVUTSRQP", null}) {
      paypal.accountNumbers(value);
      assertThat(
              client
                  .transactions(at("2026-11-20T00:00:00Z"), at("2026-11-21T00:00:00Z"))
                  .transactions())
          .hasSize(1);
    }
    intercept(
        "/v1/reporting/transactions",
        request -> Response.json(200, "{\"account_number\":\"AB-2\",\"total_pages\":0}"));
    assertThat(
            client
                .transactions(at("2026-11-20T00:00:00Z"), at("2026-11-21T00:00:00Z"))
                .transactions())
        .isEmpty();
  }

  @Test
  void reportsAForbiddenRequestAsNotAuthorized() {
    intercept(
        "/v1/reporting/balances",
        request ->
            Response.json(
                403,
                "{\"name\":\"NOT_AUTHORIZED\",\"message\":\"Authorization failed due to"
                    + " insufficient permissions.\",\"debug_id\":\"a1b2c3\"}"));

    assertFails(
        () -> client.balances(null),
        Kind.NOT_AUTHORIZED,
        "PayPal for merchant AB…MN answered HTTP 403 NOT_AUTHORIZED, debug id a1b2c3; the app may"
            + " lack the feature or the account may not allow it");
  }

  // Address and TLS

  @Test
  void acceptsOnlyABareHttpsAddress() {
    for (String url :
        new String[] {
          "http://127.0.0.1:8443",
          "ftp://api-m.paypal.com",
          "https:api-m.paypal.com",
          "https://user@api-m.paypal.com",
          "https://api-m.paypal.com/v1",
          "https://api-m.paypal.com?a=b",
          "https://api-m.paypal.com#top",
          "//api-m.paypal.com"
        }) {
      assertThatThrownBy(() -> client(URI.create(url), CLIENT_SECRET))
          .as(url)
          .isInstanceOf(IllegalArgumentException.class)
          .hasMessageStartingWith("the PayPal address must");
    }
    assertThatThrownBy(() -> client(null, CLIENT_SECRET))
        .hasMessage("the PayPal address must use https");
    assertThat(client(URI.create("HTTPS://api-m.paypal.com/"), CLIENT_SECRET)).isNotNull();
  }

  @Test
  void refusesAMerchantIdThatIsNoPayPalAccountId() {
    for (String id :
        new String[] {"ab2cdefgh3jmn", "AB2CDEFGH3JM", "AB2CDEFGH3JMO", "AB1CDEFGH3JMN"}) {
      assertThatThrownBy(() ->
              new PayPalClient(
                  id,
                  PayPalClient.LIVE,
                  secret("a", "a"),
                  secret("b", "b"),
                  TlsContexts.system(),
                  Duration.ofSeconds(1),
                  Duration.ofSeconds(1),
                  Duration.ZERO,
                  clock))
          .as(id)
          .hasMessage("the merchant id is not a PayPal account id");
    }
    assertThatThrownBy(() ->
            new PayPalClient(
                null,
                PayPalClient.LIVE,
                secret("a", "a"),
                secret("b", "b"),
                TlsContexts.system(),
                Duration.ofSeconds(1),
                Duration.ofSeconds(1),
                Duration.ZERO,
                clock))
        .isInstanceOf(IllegalArgumentException.class);
  }

  @Test
  void knowsPayPalsTwoHosts() {
    assertThat(PayPalClient.isPayPalHost(PayPalClient.LIVE)).isTrue();
    assertThat(PayPalClient.isPayPalHost(PayPalClient.SANDBOX)).isTrue();
    assertThat(PayPalClient.isPayPalHost(URI.create("https://API-M.PayPal.com/"))).isTrue();
    assertThat(PayPalClient.isPayPalHost(URI.create("http://api-m.paypal.com"))).isFalse();
    assertThat(PayPalClient.isPayPalHost(URI.create("https://api-m.paypal.com:8443"))).isFalse();
    assertThat(PayPalClient.isPayPalHost(URI.create("https://api-m.paypal.com.example.com")))
        .isFalse();
    assertThat(PayPalClient.isPayPalHost(URI.create("https:api-m.paypal.com"))).isFalse();
    assertThat(PayPalClient.isPayPalHost(paypal.server().uri())).isFalse();
    assertThat(PayPalClient.isPayPalHost(null)).isFalse();
  }

  @Test
  void masksAMerchantId() {
    assertThat(PayPalClient.mask(MERCHANT)).isEqualTo("AB…MN");
    assertThat(PayPalClient.mask("ABC")).isEqualTo("…");
    assertThat(PayPalClient.mask(null)).isEqualTo("…");
    assertThat(client.maskedMerchantId()).isEqualTo("AB…MN");
  }

  @Test
  void checksTheHostNameOfTheCertificate() throws Exception {
    TestCertificate other =
        TestCertificate.create(dir, "other", "CN=other.example.com", "dns:other.example.com");
    try (FakeHttpServer server = FakeHttpServer.https(other.serverContext())) {
      PayPalClient misnamed =
          client(
              server.uri(), CLIENT_SECRET, TlsContexts.trustingAuthorities(other.pem()), 1 << 20);

      assertThatThrownBy(misnamed::scopes)
          .isInstanceOfSatisfying(
              PayPalException.class, e -> assertThat(e.kind()).isEqualTo(Kind.UNAVAILABLE))
          .hasMessageStartingWith(
              "PayPal for merchant AB…MN cannot be reached: SSLHandshakeException");
      assertThat(server.requests()).isEmpty();
    }
  }

  @Test
  void trustsOnlyTheConfiguredAuthorities() {
    PayPalClient system =
        client(paypal.server().uri(), CLIENT_SECRET, TlsContexts.system(), 1 << 20);

    assertThatThrownBy(system::scopes)
        .isInstanceOfSatisfying(
            PayPalException.class, e -> assertThat(e.kind()).isEqualTo(Kind.UNAVAILABLE));
    assertThat(paypal.server().requests()).isEmpty();
  }

  @Test
  void neverFollowsARedirectWithTheSecret() {
    try (FakeHttpServer elsewhere = FakeHttpServer.http()) {
      intercept(
          "/v1/oauth2/token",
          request ->
              new Response(
                  307,
                  "application/json",
                  "",
                  Map.of("Location", elsewhere.uri() + "/v1/oauth2/token")));

      assertFails(
          client::scopes,
          Kind.UNAVAILABLE,
          "PayPal for merchant AB…MN answered HTTP 307, a redirect, which Bankbote does not follow");
      assertThat(elsewhere.requests()).isEmpty();
    }
  }

  @Test
  void reportsAnUnreachablePayPal() {
    URI closed = paypal.server().uri();
    paypal.close();

    assertThatThrownBy(() -> client(closed, CLIENT_SECRET).scopes())
        .isInstanceOfSatisfying(
            PayPalException.class, e -> assertThat(e.kind()).isEqualTo(Kind.UNAVAILABLE))
        .hasMessageStartingWith("PayPal for merchant AB…MN cannot be reached: ");
  }

  @Test
  void reportsAnAnswerThatBreaksOff() {
    intercept(
        "/v1/oauth2/token",
        request ->
            new Response(200, "application/json", "{", Map.of(FakeHttpServer.TRUNCATE, "1")));

    assertThatThrownBy(client::scopes)
        .isInstanceOfSatisfying(
            PayPalException.class, e -> assertThat(e.kind()).isEqualTo(Kind.UNAVAILABLE))
        .hasMessageStartingWith("PayPal for merchant AB…MN cannot be reached: ");
  }

  @Test
  void anInterruptedRequestEndsAsUnavailable() {
    Thread.currentThread().interrupt();
    try {
      assertFails(
          client::scopes,
          Kind.UNAVAILABLE,
          "interrupted while waiting for PayPal for merchant AB…MN");
    } finally {
      Thread.interrupted();
    }
  }

  @Test
  void refusesAnAnswerAboveTheSizeLimit() {
    PayPalClient small =
        client(
            paypal.server().uri(),
            CLIENT_SECRET,
            TlsContexts.trustingAuthorities(paypal.certificate()),
            100);

    assertFails(
        small::scopes,
        Kind.INVALID_ANSWER,
        "PayPal for merchant AB…MN answered with more than 100 bytes");
  }

  // Balances

  @Test
  void readsTheBalancesOfEveryCurrency() throws Exception {
    paypal.balance("EUR", "1200.50", "1000.50", "200.00").balance("USD", "-3.1", "-3.1", "0");

    PayPalBalances balances = client.balances(null);

    assertThat(balances.accountId()).isEqualTo(MERCHANT);
    assertThat(balances.asOfTime()).isEqualTo(NOW);
    assertThat(balances.lastRefreshTime()).isEqualTo(NOW.minus(Duration.ofHours(1)));
    assertThat(balances.balances())
        .containsExactly(
            new PayPalBalance(
                "EUR",
                true,
                new PayPalAmount(new BigDecimal("1200.50"), "EUR"),
                new PayPalAmount(new BigDecimal("1000.50"), "EUR"),
                new PayPalAmount(new BigDecimal("200.00"), "EUR")),
            new PayPalBalance(
                "USD",
                false,
                new PayPalAmount(new BigDecimal("-3.10"), "USD"),
                new PayPalAmount(new BigDecimal("-3.10"), "USD"),
                new PayPalAmount(new BigDecimal("0.00"), "USD")));
    assertThat(requests("/v1/reporting/balances").getFirst().uri().getRawQuery()).isNull();
  }

  @Test
  void readsTheBalancesAtATime() throws Exception {
    PayPalBalances balances = client.balances(at("2026-11-01T00:00:00.500Z"));

    assertThat(balances.asOfTime()).isEqualTo(at("2026-11-01T00:00:00Z"));
    assertThat(requests("/v1/reporting/balances").getFirst().uri().getRawQuery())
        .isEqualTo("as_of_time=2026-11-01T00:00:00Z");
  }

  @Test
  void theAccountIdOfTheBalancesIsAssumedToBeTheMerchantIdOfTheAccountSettings() throws Exception {
    assertThat(client.verifiedBalances().accountId()).isEqualTo(MERCHANT);
  }

  @Test
  void failsClosedWhenTheBalancesBelongToAnotherAccount() {
    paypal.accountId("ZZ9YXWVUTSRQP");

    assertFails(
        client::verifiedBalances,
        Kind.WRONG_ACCOUNT,
        "PayPal for merchant AB…MN answered for another account than the configured merchant;"
            + " the client id and secret belong to another PayPal account");
  }

  @Test
  void refusesBalancesItCannotRead() {
    paypal.accountId("not-an-id");
    assertFails(
        () -> client.balances(null),
        Kind.INVALID_ANSWER,
        "PayPal for merchant AB…MN answered with balances Bankbote cannot read: account_id is"
            + " missing or not a PayPal account id");

    intercept("/v1/reporting/balances", request -> Response.json(200, "[]"));
    assertFails(
        () -> client.balances(null),
        Kind.INVALID_ANSWER,
        "PayPal for merchant AB…MN answered with something other than a JSON object");
  }

  // Transactions

  @Test
  void queriesTheRangeWithOneDayMoreOnBothEndsAndEveryPartOfARecord() throws Exception {
    PayPalTransactions result =
        client.transactions(at("2026-11-10T00:00:00Z"), at("2026-11-20T00:00:00Z"));

    assertThat(searches()).hasSize(1);
    Request search = searches().getFirst();
    assertThat(query(search))
        .containsExactlyInAnyOrderEntriesOf(
            Map.of(
                "start_date", "2026-11-09T00:00:00Z",
                "end_date", "2026-11-21T00:00:00Z",
                "fields", "all",
                "page_size", "500",
                "page", "1"));
    assertThat(result.transactions()).isEmpty();
    assertThat(result.piecesRead()).isEqualTo(1);
    assertThat(result.piecesTotal()).isEqualTo(1);
    assertThat(result.readFrom()).isEqualTo(at("2026-11-10T00:00:00Z"));
    assertThat(result.cutAtHistory()).isFalse();
    assertThat(result.lastRefreshed()).isNull();
  }

  @Test
  void readsThePartsOfARecordThatPayPalSendsForAllAndOnlyThose() throws Exception {
    paypal
        .transaction("5TY05013RG002845M", "2026-11-15T10:00:00Z", "119.00", "EUR")
        .info("bank_reference_id", "1234567890123")
        .part(
            "cart_info",
            Map.of(
                "paypal_invoice_id",
                "INV2-1",
                "item_details",
                List.of(Map.of("item_name", "Example mug", "item_quantity", "2"))))
        .part("shipping_info", Map.of("name", "Max Example"))
        .part("store_info", Map.of("store_id", "store-1"))
        .part("auction_info", Map.of("auction_site", "Example auctions"))
        .part("incentive_info", Map.of("incentive_details", List.of()));

    PayPalDetails details =
        client
            .transactions(at("2026-11-10T00:00:00Z"), at("2026-11-20T00:00:00Z"))
            .transactions()
            .getFirst()
            .details();

    assertThat(details.email()).isEqualTo("buyer-5ty05013rg002845m@example.com");
    assertThat(details.bankReferenceId()).isEqualTo("1234567890123");
    assertThat(details.paypalInvoiceId()).isEqualTo("INV2-1");
    assertThat(details.items()).containsExactly(new PayPalItem("Example mug", "2", "", "", ""));
    assertThat(details.shippingName()).isEqualTo("Max Example");
    assertThat(details.storeId()).isEqualTo("store-1");
    assertThat(details.auctionSite()).isEqualTo("Example auctions");
  }

  @Test
  void theStandInSendsAPartOnlyWhenFieldsAsksForIt() throws Exception {
    paypal
        .transaction("5TY05013RG002845M", "2026-11-15T10:00:00Z", "119.00", "EUR")
        .items(List.of(Map.of("item_name", "Example mug")));
    FakeHttpServer.Handler real = paypal.handlerForTests();
    paypal
        .server()
        .handler(request ->
            real.handle(
                new FakeHttpServer.Request(
                    request.method(),
                    URI.create(
                        request.uri().toString().replace("fields=all", "fields=transaction_info")),
                    request.headers(),
                    request.body(),
                    request.bytes())));

    PayPalTransaction record =
        client
            .transactions(at("2026-11-10T00:00:00Z"), at("2026-11-20T00:00:00Z"))
            .transactions()
            .getFirst();

    assertThat(record.details()).isEqualTo(PayPalDetails.NONE);
    assertThat(record.payerName()).isEmpty();
  }

  @Test
  void rowsOutsideTheRangeAreCountedNotReturnedBecauseTheDatePayPalFiltersOnIsUnknown()
      throws Exception {
    paypal.filterOnUpdate();
    paypal
        .transaction("1AA00000000000001", "2026-11-05T10:00:00Z", "10.00", "EUR")
        .updated("2026-11-12T10:00:00Z");
    paypal.transaction("1AA00000000000002", "2026-11-09T12:00:00Z", "11.00", "EUR");
    paypal.transaction("1AA00000000000003", "2026-11-10T00:00:00Z", "12.00", "EUR");
    paypal.transaction("1AA00000000000004", "2026-11-19T23:59:59Z", "13.00", "EUR");
    paypal.transaction("1AA00000000000005", "2026-11-20T00:00:00Z", "14.00", "EUR");

    PayPalTransactions result =
        client.transactions(at("2026-11-10T00:00:00Z"), at("2026-11-20T00:00:00Z"));

    assertThat(result.transactions())
        .extracting(PayPalTransaction::transactionId)
        .containsExactly("1AA00000000000003", "1AA00000000000004");
    assertThat(result.outsideRange()).isEqualTo(3);
  }

  @Test
  void theLookBackReadsOnePieceOf29DaysBeforeARangeWithOneDayMoreOnBothEnds() throws Exception {
    paypal.transaction("1AA00000000000001", "2026-10-13T22:59:59Z", "1.00", "EUR");
    paypal.transaction("1AA00000000000002", "2026-10-14T23:00:00Z", "2.00", "EUR");
    paypal.transaction("1AA00000000000003", "2026-11-12T22:59:59Z", "3.00", "EUR");
    paypal.transaction("1AA00000000000004", "2026-11-12T23:00:00Z", "4.00", "EUR");

    PayPalTransactions result = client.lookBack(at("2026-11-12T23:00:00Z"), false);

    assertThat(PayPalClient.LOOK_BACK).isEqualTo(Duration.ofDays(29));
    assertThat(searches()).hasSize(1);
    assertThat(query(searches().getFirst()))
        .containsEntry("start_date", "2026-10-13T23:00:00Z")
        .containsEntry("end_date", "2026-11-13T23:00:00Z");
    assertThat(result.transactions())
        .extracting(PayPalTransaction::transactionId)
        .containsExactly("1AA00000000000002", "1AA00000000000003");
    assertThat(result.piecesTotal()).isEqualTo(1);
  }

  @Test
  void theLookBackChecksTheAccountNumberWhenAskedTo() throws Exception {
    paypal.accountNumbers("ZZ9YXWVUTSRQP");

    assertThat(client.lookBack(at("2026-11-12T23:00:00Z"), false).transactions()).isEmpty();
    assertFails(
        () -> client.lookBack(at("2026-11-12T23:00:00Z"), true),
        Kind.WRONG_ACCOUNT,
        another("ZZ…QP", 13));
  }

  @Test
  void aLookBackBeforePayPalsHistoryReadsNothing() throws Exception {
    Instant history = at("2023-11-28T09:00:00Z");

    PayPalTransactions result = client.lookBack(history, true);

    assertThat(result.transactions()).isEmpty();
    assertThat(result.piecesTotal()).isZero();
    assertThat(searches()).isEmpty();
    assertThat(client.lookBack(history.plusSeconds(1), false).piecesTotal()).isEqualTo(1);
  }

  @Test
  void splitsALongRangeBackwardsIntoPiecesOfAtMost31Days() throws Exception {
    paypal.transaction("2AA00000000000001", "2026-08-01T00:00:00Z", "1.00", "EUR");
    paypal.transaction("2AA00000000000002", "2026-09-15T00:00:00Z", "2.00", "EUR");
    paypal.transaction("2AA00000000000003", "2026-11-19T00:00:00Z", "3.00", "EUR");

    PayPalTransactions result =
        client.transactions(at("2026-08-01T00:00:00Z"), at("2026-11-20T00:00:00Z"));

    assertThat(searches())
        .extracting(
            request -> query(request).get("start_date") + "/" + query(request).get("end_date"))
        .containsExactly(
            "2026-10-21T00:00:00Z/2026-11-21T00:00:00Z",
            "2026-09-20T00:00:00Z/2026-10-21T00:00:00Z",
            "2026-08-20T00:00:00Z/2026-09-20T00:00:00Z",
            "2026-07-31T00:00:00Z/2026-08-20T00:00:00Z");
    assertThat(result.transactions())
        .extracting(PayPalTransaction::transactionId)
        .containsExactly("2AA00000000000003", "2AA00000000000002", "2AA00000000000001");
    assertThat(result.piecesRead()).isEqualTo(4);
    assertThat(result.piecesTotal()).isEqualTo(4);
  }

  @Test
  void neverQueriesBeyondNow() throws Exception {
    clock.advance(Duration.ofMillis(250));
    client.transactions(at("2026-11-20T00:00:00Z"), NOW.plus(Duration.ofDays(10)));

    assertThat(query(searches().getFirst()).get("end_date")).isEqualTo("2026-11-27T09:00:01Z");
  }

  @Test
  void aRangeInTheFutureReadsNothing() throws Exception {
    PayPalTransactions result =
        client.transactions(NOW.plus(Duration.ofDays(2)), NOW.plus(Duration.ofDays(3)));

    assertThat(searches()).isEmpty();
    assertThat(result.piecesTotal()).isZero();
  }

  @Test
  void refusesARangeThatDoesNotBeginBeforeItEnds() {
    for (Instant[] range :
        new Instant[][] {{null, NOW}, {NOW, null}, {NOW, NOW}, {NOW, NOW.minusSeconds(1)}}) {
      assertThatThrownBy(() -> client.transactions(range[0], range[1]))
          .isInstanceOf(IllegalArgumentException.class)
          .hasMessage("the range must begin before it ends");
    }
  }

  @Test
  void cutsARangeOlderThanPayPalsThreeYearsAndSaysSo() throws Exception {
    paypal.transaction("3AA00000000000001", "2023-12-30T00:00:00Z", "1.00", "EUR");

    PayPalTransactions result =
        client.transactions(at("2022-01-01T00:00:00Z"), at("2024-01-01T00:00:00Z"));

    Instant history = at("2023-11-28T09:00:00Z");
    assertThat(result.cutAtHistory()).isTrue();
    assertThat(result.readFrom()).isEqualTo(history);
    assertThat(searches())
        .allSatisfy(
            request -> assertThat(at(query(request).get("start_date"))).isAfterOrEqualTo(history));
    assertThat(query(searches().getLast()).get("start_date")).isEqualTo("2023-11-28T09:00:00Z");
    assertThat(result.transactions()).hasSize(1);
    assertThat(result.piecesRead()).isEqualTo(result.piecesTotal());

    PayPalTransactions gone =
        client.transactions(at("2020-01-01T00:00:00Z"), at("2023-11-01T00:00:00Z"));
    assertThat(gone.cutAtHistory()).isTrue();
    assertThat(gone.piecesTotal()).isZero();
  }

  @Test
  void pagesThroughEveryPageOf500Records() throws Exception {
    for (int i = 0; i < 1201; i++) {
      paypal.transaction(
          String.format("4AA%014d", i),
          Instant.parse("2026-11-15T00:00:00Z").plusSeconds(i).toString(),
          "1.00",
          "EUR");
    }

    PayPalTransactions result =
        client.transactions(at("2026-11-14T00:00:00Z"), at("2026-11-16T00:00:00Z"));

    assertThat(result.transactions()).hasSize(1201);
    assertThat(searches())
        .extracting(request -> query(request).get("page"))
        .containsExactly("1", "2", "3");
  }

  @Test
  void halvesAPieceThatPayPalFindsTooLarge() throws Exception {
    paypal.resultSetLimit(10);
    for (int i = 0; i < 30; i++) {
      paypal.transaction(
          String.format("5AA%014d", i),
          Instant.parse("2026-10-27T12:00:00Z").plus(Duration.ofDays(i)).toString(),
          "1.00",
          "EUR");
    }

    PayPalTransactions result =
        client.transactions(at("2026-10-27T00:00:00Z"), at("2026-11-26T00:00:00Z"));

    // A record exactly on the border of two pieces comes twice, as equal records: whether
    // end_date includes its instant is not documented, so the pieces share their borders.
    assertThat(result.transactions().stream().distinct()).hasSize(30);
    assertThat(result.piecesTotal()).isGreaterThan(2).isEqualTo(result.piecesRead());
    assertThat(searches())
        .allSatisfy(request ->
            assertThat(
                    Duration.between(
                        at(query(request).get("start_date")), at(query(request).get("end_date"))))
                .isLessThanOrEqualTo(Duration.ofDays(31)));
  }

  @Test
  void failsWhenEvenOneDayIsTooLarge() {
    paypal.resultSetLimit(2);
    for (int i = 0; i < 5; i++) {
      paypal.transaction(
          String.format("6AA%014d", i), "2026-11-20T12:0" + i + ":00Z", "1.00", "EUR");
    }

    assertThatThrownBy(
            () -> client.transactions(at("2026-11-20T00:00:00Z"), at("2026-11-21T00:00:00Z")))
        .isInstanceOfSatisfying(
            PayPalException.class, e -> assertThat(e.kind()).isEqualTo(Kind.RESULT_TOO_LARGE))
        .hasMessageStartingWith(
            "PayPal for merchant AB…MN answered HTTP 400 RESULTSET_TOO_LARGE, debug id"
                + " f1a2b3c4d5e6f (read ")
        .hasMessageEndingWith(" pieces of the range)");
  }

  @Test
  void recognisesResultSetTooLargeAsTheIssueOfADetail() throws Exception {
    AtomicInteger calls = new AtomicInteger();
    FakeHttpServer.Handler real = paypal.handlerForTests();
    paypal
        .server()
        .handler(request -> {
          if (request.uri().getPath().equals("/v1/reporting/transactions")
              && calls.getAndIncrement() == 0) {
            return Response.json(
                400,
                "{\"name\":\"INVALID_REQUEST\",\"details\":[{\"issue\":\"OTHER\"},"
                    + "{\"issue\":\"RESULTSET_TOO_LARGE\"}]}");
          }
          return real.handle(request);
        });

    PayPalTransactions result =
        client.transactions(at("2026-11-10T00:00:00Z"), at("2026-11-20T00:00:00Z"));

    assertThat(result.piecesTotal()).isEqualTo(2);
    assertThat(searches()).hasSize(3);
  }

  @Test
  void waitsForTheTimeRetryAfterAsksFor() throws Exception {
    paypal.rateLimitOnce("3").rateLimitOnce("0").rateLimitOnce("Fri, 27 Nov 2026 09:00:20 GMT");

    client.transactions(at("2026-11-20T00:00:00Z"), at("2026-11-21T00:00:00Z"));

    assertThat(waits)
        .containsExactly(Duration.ofSeconds(3), Duration.ofSeconds(1), Duration.ofSeconds(20));
  }

  @Test
  void failsWhenPayPalLimitsTheRateLongerThanTheCap() {
    paypal.rateLimitOnce("600");
    assertFails(
        client::scopes,
        Kind.RATE_LIMITED,
        "PayPal for merchant AB…MN limits the rate of requests (HTTP 429) for longer than Bankbote"
            + " waits");

    paypal.rateLimitOnce("90").rateLimitOnce("90");
    assertFails(
        () -> client.balances(null),
        Kind.RATE_LIMITED,
        "PayPal for merchant AB…MN limits the rate of requests (HTTP 429) for longer than Bankbote"
            + " waits");
    assertThat(waits).containsExactly(Duration.ofSeconds(90));
  }

  @Test
  void failsWhenPayPalLimitsTheRateWithoutSayingHowLong() {
    paypal.rateLimitOnce(null);

    assertFails(
        client::scopes,
        Kind.RATE_LIMITED,
        "PayPal for merchant AB…MN limits the rate of requests (HTTP 429) without a readable"
            + " Retry-After");
    assertThat(waits).isEmpty();
  }

  @Test
  void anInterruptedWaitEndsAsUnavailable() {
    paypal.rateLimitOnce("5");
    PayPalClient interrupted =
        new PayPalClient(
            MERCHANT,
            paypal.server().uri(),
            secret("id", CLIENT_ID),
            secret("secret", CLIENT_SECRET),
            TlsContexts.trustingAuthorities(paypal.certificate()),
            Duration.ofSeconds(5),
            Duration.ofSeconds(5),
            Duration.ofMinutes(2),
            clock,
            duration -> {
              throw new InterruptedException();
            },
            1 << 20);
    try {
      assertFails(
          interrupted::scopes,
          Kind.UNAVAILABLE,
          "interrupted while waiting for PayPal for merchant AB…MN");
      assertThat(Thread.currentThread().isInterrupted()).isTrue();
    } finally {
      Thread.interrupted();
    }
  }

  @Test
  void waitsForRealWithThePublicConstructor() throws Exception {
    paypal.rateLimitOnce("1").clock(Clock.systemUTC());
    PayPalClient real =
        new PayPalClient(
            MERCHANT,
            paypal.server().uri(),
            secret("id", CLIENT_ID),
            secret("secret", CLIENT_SECRET),
            TlsContexts.trustingAuthorities(paypal.certificate()),
            Duration.ofSeconds(5),
            Duration.ofSeconds(5),
            Duration.ofSeconds(5),
            Clock.systemUTC());
    long started = System.nanoTime();

    assertThat(real.balances(null).accountId()).isEqualTo(MERCHANT);
    assertThat(Duration.ofNanos(System.nanoTime() - started))
        .isGreaterThanOrEqualTo(Duration.ofSeconds(1));
  }

  @Test
  void aRecordThatTurnsFromPendingToSuccessIsAssumedToKeepItsIdAndInitiation() throws Exception {
    Row row =
        paypal.transaction("7AA00000000000001", "2026-11-20T10:00:00Z", "50.00", "EUR").status("P");

    PayPalTransaction pending =
        client
            .transactions(at("2026-11-20T00:00:00Z"), at("2026-11-21T00:00:00Z"))
            .transactions()
            .getFirst();
    row.status("S").updated("2026-11-22T10:00:00Z");
    PayPalTransaction booked =
        client
            .transactions(at("2026-11-20T00:00:00Z"), at("2026-11-21T00:00:00Z"))
            .transactions()
            .getFirst();

    assertThat(pending.status()).isEqualTo(PayPalStatus.PENDING);
    assertThat(pending.deliverable()).isFalse();
    assertThat(booked.status()).isEqualTo(PayPalStatus.SUCCESS);
    assertThat(booked.deliverable()).isTrue();
    assertThat(booked.transactionId()).isEqualTo(pending.transactionId());
    assertThat(booked.initiated()).isEqualTo(pending.initiated());
    assertThat(booked).isNotEqualTo(pending);
  }

  @Test
  void
      refundsHoldsReleasesAndConversionLegsAreAssumedRecordsOfTheirOwnAndARefundedOriginalReversed()
          throws Exception {
    paypal
        .transaction("8AA00000000000001", "2026-11-20T10:00:00Z", "50.00", "EUR")
        .status("V")
        .fee("-1.75");
    paypal
        .transaction("8AA00000000000002", "2026-11-20T15:00:00Z", "-50.00", "EUR")
        .event("T1107")
        .fee("1.75")
        .info("paypal_reference_id", "8AA00000000000001");
    paypal.transaction("8AA00000000000003", "2026-11-20T16:00:00Z", "-30.00", "EUR").event("T1110");
    paypal.transaction("8AA00000000000004", "2026-11-20T17:00:00Z", "30.00", "EUR").event("T1111");
    paypal.transaction("8AA00000000000005", "2026-11-20T18:00:00Z", "-20.00", "EUR").event("T0200");
    paypal.transaction("8AA00000000000006", "2026-11-20T18:00:00Z", "21.70", "USD").event("T0200");

    List<PayPalTransaction> records =
        client.transactions(at("2026-11-20T00:00:00Z"), at("2026-11-21T00:00:00Z")).transactions();

    assertThat(records)
        .extracting(PayPalTransaction::eventCode)
        .containsExactly("T0006", "T1107", "T1110", "T1111", "T0200", "T0200");
    assertThat(records).allSatisfy(record -> assertThat(record.deliverable()).isTrue());
    assertThat(records.get(0).status()).isEqualTo(PayPalStatus.REVERSED);
    assertThat(records.get(1).amount().value()).isEqualTo("-50.00");
    assertThat(records.get(1).referenceId()).isEqualTo("8AA00000000000001");
    assertThat(records.get(5).amount()).isEqualTo(new PayPalAmount(new BigDecimal("21.70"), "USD"));
  }

  @Test
  void aChargedFeeIsAssumedNegativeInTheCurrencyOfTheTransactionAndARefundedOnePositive()
      throws Exception {
    paypal.transaction("9AA00000000000001", "2026-11-20T10:00:00Z", "465.00", "EUR").fee("-16.11");
    paypal
        .transaction("9AA00000000000002", "2026-11-20T11:00:00Z", "-20.00", "EUR")
        .event("T1107")
        .fee("0.35");
    paypal
        .transaction("9AA00000000000003", "2026-11-20T12:00:00Z", "10.00", "EUR")
        .fee("-0.50", "USD");

    PayPalTransactions result =
        client.transactions(at("2026-11-20T00:00:00Z"), at("2026-11-21T00:00:00Z"));

    assertThat(result.transactions())
        .extracting(transaction -> transaction.fee().value())
        .containsExactly(new BigDecimal("-16.11"), new BigDecimal("0.35"));
    assertThat(result.unreadable())
        .containsExactly(new PayPalUnreadable("fee_amount is in another currency than the amount"));
  }

  @Test
  void readsRecordsInSeveralCurrenciesOfOneMerchant() throws Exception {
    paypal.transaction("0AA00000000000001", "2026-11-20T10:00:00Z", "10.00", "EUR");
    paypal.transaction("0AA00000000000002", "2026-11-20T11:00:00Z", "12.5", "USD");
    paypal.transaction("0AA00000000000003", "2026-11-20T12:00:00Z", "1500", "JPY");

    PayPalTransactions result =
        client.transactions(at("2026-11-20T00:00:00Z"), at("2026-11-21T00:00:00Z"));

    assertThat(result.transactions())
        .extracting(PayPalTransaction::amount)
        .containsExactly(
            new PayPalAmount(new BigDecimal("10.00"), "EUR"),
            new PayPalAmount(new BigDecimal("12.50"), "USD"),
            new PayPalAmount(new BigDecimal("1500"), "JPY"));
  }

  @Test
  void aRecordThatShiftsBetweenPagesComesTwiceAndComparesEqual() throws Exception {
    for (int i = 0; i < 600; i++) {
      paypal.transaction(
          String.format("1BB%014d", i),
          Instant.parse("2026-11-20T01:00:00Z").plusSeconds(i).toString(),
          "1.00",
          "EUR");
    }
    paypal.beforePage(
        2, () -> paypal.transaction("1BB99999999999999", "2026-11-20T00:30:00Z", "2.00", "EUR"));

    PayPalTransactions result =
        client.transactions(at("2026-11-20T00:00:00Z"), at("2026-11-21T00:00:00Z"));

    List<PayPalTransaction> records = result.transactions();
    assertThat(records).hasSize(601);
    assertThat(records.get(500)).isEqualTo(records.get(499)).isNotSameAs(records.get(499));
    assertThat(records)
        .extracting(PayPalTransaction::transactionId)
        .doesNotContain("1BB99999999999999");
  }

  @Test
  void countsUnreadableRecordsWithoutTheirContent() throws Exception {
    paypal.transaction("1CC00000000000001", "2026-11-20T10:00:00Z", "10,00", "EUR");
    paypal
        .transaction("1CC00000000000002", "2026-11-20T10:00:00Z", "10.00", "EUR")
        .info("transaction_initiation_date", "20.11.2026 10:00");
    paypal.transaction("1CC00000000000003", "2026-11-20T11:00:00Z", "10.00", "EUR");

    PayPalTransactions result =
        client.transactions(at("2026-11-20T00:00:00Z"), at("2026-11-21T00:00:00Z"));

    assertThat(result.transactions()).hasSize(1);
    assertThat(result.unreadable())
        .containsExactlyInAnyOrder(
            new PayPalUnreadable("transaction_amount is not a decimal number as specified"),
            new PayPalUnreadable("transaction_initiation_date is not an RFC 3339 date and time"));
  }

  @Test
  void reportsTheEarliestRefreshOfTheData() throws Exception {
    paypal.lastRefreshed("2026-11-27T06:00:00Z");
    AtomicInteger calls = new AtomicInteger();
    FakeHttpServer.Handler real = paypal.handlerForTests();
    paypal
        .server()
        .handler(request -> {
          if (request.uri().getPath().equals("/v1/reporting/transactions")
              && calls.getAndIncrement() == 1) {
            paypal.lastRefreshed("2026-11-27T05:00:00Z");
          }
          return real.handle(request);
        });

    PayPalTransactions result =
        client.transactions(at("2026-09-01T00:00:00Z"), at("2026-11-20T00:00:00Z"));

    assertThat(result.lastRefreshed()).isEqualTo(at("2026-11-27T05:00:00Z"));
  }

  @Test
  void refusesSearchAnswersItCannotRead() {
    Map<String, String> answers = new java.util.LinkedHashMap<>();
    answers.put("{}", "without a readable total_pages");
    answers.put("{\"total_pages\":\"1\"}", "without a readable total_pages");
    answers.put("{\"total_pages\":-1}", "without a readable total_pages");
    answers.put("{\"total_pages\":1e12}", "without a readable total_pages");
    answers.put("{\"total_pages\":10000000000}", "without a readable total_pages");
    answers.put(
        "{\"total_pages\":1,\"transaction_details\":{}}",
        "with transaction_details that are no list");
    answers.put(
        "{\"total_pages\":1,\"transaction_details\":[" + "{},".repeat(500) + "{}]}",
        "with more records than the page size");
    answers.put(
        "{\"total_pages\":1,\"last_refreshed_datetime\":\"today\"}",
        "with a last_refreshed_datetime that is no RFC 3339 date and time");
    answers.put("[]", "with something other than a JSON object");
    answers.forEach((answer, message) -> {
      intercept("/v1/reporting/transactions", request -> Response.json(200, answer));
      assertFails(
          () -> client.transactions(at("2026-11-20T00:00:00Z"), at("2026-11-21T00:00:00Z")),
          Kind.INVALID_ANSWER,
          "PayPal for merchant AB…MN answered " + message + " (read 0 of 1 pieces of the range)");
    });
  }

  private record Failure(Response answer, Kind kind, String message) {}

  @Test
  void namesTheErrorOfARefusedOrFailedSearch() {
    List<Failure> failures =
        List.of(
            new Failure(
                Response.json(
                    400,
                    "{\"name\":\"INVALID_REQUEST\",\"debug_id\":\"8a1b2c3d4e5f6\",\"details\":"
                        + "[{\"issue\":\"INVALID_DATE_RANGE\"}]}"),
                Kind.REFUSED,
                "answered HTTP 400 INVALID_REQUEST, debug id 8a1b2c3d4e5f6"),
            new Failure(
                Response.json(422, "{\"name\":\"UNPROCESSABLE ENTITY\",\"debug_id\":\"a b\"}"),
                Kind.REFUSED,
                "answered HTTP 422"),
            new Failure(Response.json(404, "{\"name\":7}"), Kind.REFUSED, "answered HTTP 404"),
            new Failure(
                new Response(503, "text/plain", "down", Map.of()),
                Kind.UNAVAILABLE,
                "answered HTTP 503"),
            new Failure(
                new Response(302, "text/plain", "", Map.of("Location", "https://example.com/")),
                Kind.UNAVAILABLE,
                "answered HTTP 302, a redirect, which Bankbote does not follow"));
    for (Failure failure : failures) {
      intercept("/v1/reporting/transactions", request -> failure.answer());
      assertThatThrownBy(
              () -> client.transactions(at("2026-11-20T00:00:00Z"), at("2026-11-21T00:00:00Z")))
          .isInstanceOfSatisfying(
              PayPalException.class,
              e -> {
                assertThat(e.kind()).isEqualTo(failure.kind());
                assertThat(e.status()).isEqualTo(failure.answer().status());
              })
          .hasMessage(
              "PayPal for merchant AB…MN "
                  + failure.message()
                  + " (read 0 of 1 pieces of the range)");
    }
  }

  private int raw(String method, String path, String authorization, String form) {
    java.net.http.HttpRequest.Builder request =
        java.net.http.HttpRequest.newBuilder(paypal.server().uri().resolve(path));
    if (authorization != null) {
      request.header("Authorization", authorization);
    }
    if (form != null) {
      request
          .header("Content-Type", "application/x-www-form-urlencoded")
          .POST(java.net.http.HttpRequest.BodyPublishers.ofString(form));
    } else {
      request.method(method, java.net.http.HttpRequest.BodyPublishers.noBody());
    }
    try {
      return java.net.http.HttpClient.newBuilder()
          .sslContext(TlsContexts.trustingAuthorities(paypal.certificate()))
          .build()
          .send(request.build(), java.net.http.HttpResponse.BodyHandlers.discarding())
          .statusCode();
    } catch (Exception e) {
      throw new IllegalStateException(e);
    }
  }

  private String issuedToken(String basic) throws Exception {
    return tools.jackson.databind.json.JsonMapper.builder()
        .build()
        .readTree(
            java.net.http.HttpClient.newBuilder()
                .sslContext(TlsContexts.trustingAuthorities(paypal.certificate()))
                .build()
                .send(
                    java.net.http.HttpRequest.newBuilder(
                            paypal.server().uri().resolve("/v1/oauth2/token"))
                        .header("Authorization", basic)
                        .header("Content-Type", "application/x-www-form-urlencoded")
                        .POST(
                            java.net.http.HttpRequest.BodyPublishers.ofString(
                                "grant_type=client_credentials"))
                        .build(),
                    java.net.http.HttpResponse.BodyHandlers.ofString())
                .body())
        .path("access_token")
        .stringValue();
  }

  private String tokenWith(String basic, String... scopes) throws Exception {
    paypal.scopes(scopes);
    return issuedToken(basic);
  }

  @Test
  void theStandInRefusesWhatPayPalDocumentsAsRefused() throws Exception {
    String basic =
        "Basic "
            + Base64.getEncoder()
                .encodeToString((CLIENT_ID + ":" + CLIENT_SECRET).getBytes(StandardCharsets.UTF_8));
    assertThat(raw("POST", "/v1/oauth2/token", basic, "grant_type=password")).isEqualTo(400);
    assertThat(raw("POST", "/v1/oauth2/token", "Basic eA==", "grant_type=client_credentials"))
        .isEqualTo(401);
    assertThat(raw("GET", "/v1/oauth2/token", basic, null)).isEqualTo(405);
    assertThat(raw("GET", "/v1/reporting/balances", "Bearer unknown", null)).isEqualTo(401);
    assertThat(raw("GET", "/v1/reporting/balances", null, null)).isEqualTo(401);
    assertThat(raw("GET", "/v1/other", null, null)).isEqualTo(404);

    String token = issuedToken(basic);
    String bearer = "Bearer " + token;
    String search = "/v1/reporting/transactions?";
    assertThat(
            raw(
                "GET",
                search + "start_date=2026-10-01T00:00:00Z&end_date=2026-11-01T00:00:00Z",
                bearer,
                null))
        .isEqualTo(200);
    assertThat(
            raw(
                "GET",
                search + "start_date=2026-10-01T00:00:00Z&end_date=2026-11-01T00:00:01Z",
                bearer,
                null))
        .isEqualTo(400);
    assertThat(
            raw(
                "GET",
                search
                    + "start_date=2026-10-01T00:00:00Z&end_date=2026-10-02T00:00:00Z&page_size=501",
                bearer,
                null))
        .isEqualTo(400);
    assertThat(
            raw(
                "GET",
                search + "start_date=2026-10-01T00:00:00Z&end_date=2026-10-02T00:00:00Z&page=0",
                bearer,
                null))
        .isEqualTo(400);
    assertThat(
            raw(
                "GET",
                search + "start_date=2026-10-01&end_date=2026-10-02T00:00:00Z",
                bearer,
                null))
        .isEqualTo(400);
    assertThat(
            raw(
                "GET",
                search + "start_date=2023-11-01T00:00:00Z&end_date=2023-11-20T00:00:00Z",
                bearer,
                null))
        .isEqualTo(400);
    assertThat(raw("POST", "/v1/reporting/balances", bearer, "x=y")).isEqualTo(405);
    paypal.scopes(FakePayPal.SEARCH_SCOPE);
    assertThat(raw("GET", "/v1/reporting/balances", bearer, null)).isEqualTo(200);
    String searchOnly = "Bearer " + issuedToken(basic);
    assertThat(raw("GET", "/v1/reporting/balances", searchOnly, null)).isEqualTo(403);
    paypal.balancesWithoutScope();
    assertThat(raw("GET", "/v1/reporting/balances", searchOnly, null)).isEqualTo(200);
    assertThat(
            raw(
                "GET",
                search + "start_date=2026-10-01T00:00:00Z&end_date=2026-10-02T00:00:00Z",
                "Bearer " + tokenWith(basic, FakePayPal.BALANCES_SCOPE),
                null))
        .isEqualTo(403);
  }

  // Privacy

  @Test
  void keepsNamesIdsAmountsAndCredentialsOutOfEveryTextOfThePackage() throws Exception {
    Row row =
        paypal
            .transaction("1DD00000000000001", "2026-11-20T10:00:00Z", "4711.23", "EUR")
            .fee("-98.76");
    paypal.balance("EUR", "8642.10", "7531.90", "1110.20");
    List<String> texts = new ArrayList<>();
    PayPalTransactions result =
        client.transactions(at("2026-11-20T00:00:00Z"), at("2026-11-21T00:00:00Z"));
    PayPalTransaction transaction = result.transactions().getFirst();
    PayPalBalances balances = client.verifiedBalances();
    texts.add(result.toString());
    texts.add(transaction.toString());
    texts.add(transaction.amount().toString());
    texts.add(transaction.fee().toString());
    texts.add(balances.toString());
    texts.add(balances.balances().getFirst().toString());
    texts.add(
        new PayPalUnreadable("transaction_amount is not a decimal number as specified").toString());

    row.info("transaction_amount", Map.of("currency_code", "EUR", "value", "4711,23"));
    texts.addAll(
        client
            .transactions(at("2026-11-20T00:00:00Z"), at("2026-11-21T00:00:00Z"))
            .unreadable()
            .stream()
            .map(PayPalUnreadable::toString)
            .toList());
    for (ThrowingCallable failing :
        List.<ThrowingCallable>of(
            () -> client(paypal.server().uri(), "wrong-" + CLIENT_SECRET).scopes(),
            () -> {
              paypal.accountId("ZZ9YXWVUTSRQP");
              client.verifiedBalances();
            },
            () -> {
              paypal.accountId("not an id 4711.23");
              client.balances(null);
            },
            () -> {
              paypal.scopes();
              client(paypal.server().uri(), CLIENT_SECRET).balances(null);
            })) {
      try {
        failing.call();
      } catch (Throwable e) {
        texts.add(e.getMessage());
        texts.add(e.toString());
      }
    }
    assertThat(texts).hasSizeGreaterThan(12);

    for (String text : texts) {
      assertThat(text)
          .as(text)
          .doesNotContain(
              MERCHANT,
              CLIENT_ID,
              CLIENT_SECRET,
              "1DD00000000000001",
              "PAYER",
              "Erika",
              "Example",
              "example.com",
              "INV-",
              "custom-",
              "4711",
              "98.76",
              "8642",
              "7531",
              "1110",
              "ZZ9YXWVUTSRQP",
              "A21AA");
    }
  }

  @Test
  void theExceptionKeepsItsKindAndStatus() {
    PayPalException plain = new PayPalException(Kind.REFUSED, "refused");
    assertThat(plain.kind()).isEqualTo(Kind.REFUSED);
    assertThat(plain.status()).isZero();
    assertThat(new PayPalException(Kind.UNAVAILABLE, "down", 503).status()).isEqualTo(503);
  }
}
