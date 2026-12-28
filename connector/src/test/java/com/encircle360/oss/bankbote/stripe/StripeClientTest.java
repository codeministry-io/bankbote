package com.encircle360.oss.bankbote.stripe;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import com.encircle360.oss.bankbote.secret.Secret;
import com.encircle360.oss.bankbote.stripe.StripeException.Kind;
import com.encircle360.oss.bankbote.testing.FakeHttpServer;
import com.encircle360.oss.bankbote.testing.FakeHttpServer.Request;
import com.encircle360.oss.bankbote.testing.FakeHttpServer.Response;
import com.encircle360.oss.bankbote.testing.FakeStripe;
import com.encircle360.oss.bankbote.tls.TlsContexts;
import java.io.IOException;
import java.io.UncheckedIOException;
import java.net.URI;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Duration;
import java.time.Instant;
import java.util.Base64;
import java.util.List;
import java.util.Map;
import java.util.concurrent.CopyOnWriteArrayList;
import java.util.concurrent.atomic.AtomicInteger;
import org.assertj.core.api.ThrowableAssert.ThrowingCallable;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

/** The client against the stand-in Stripe: the account of the key, the list and every failure. */
class StripeClientTest {

  private static final String ACCOUNT = FakeStripe.ACCOUNT;
  private static final String KEY = "rk_example_key_Zq81Kx42";
  private static final Instant FROM = Instant.parse("2026-12-01T00:00:00Z");
  private static final Instant TO = Instant.parse("2026-12-15T09:00:00Z");
  private static final String LIST = "/v1/balance_transactions";
  private static final String BALANCE = "/v1/balance";

  @TempDir Path dir;
  private FakeStripe stripe;
  private final List<Duration> waits = new CopyOnWriteArrayList<>();
  private StripeClient client;

  @BeforeEach
  void start() {
    stripe = new FakeStripe(dir, KEY);
    client = client(stripe.server().uri(), KEY, false, Duration.ofSeconds(60));
  }

  @AfterEach
  void stop() {
    stripe.close();
  }

  private Secret secret(String value) {
    try {
      return Secret.fromFile(
          Files.writeString(dir.resolve("key-" + Math.abs(value.hashCode())), value + "\n"));
    } catch (IOException e) {
      throw new UncheckedIOException(e);
    }
  }

  private StripeClient client(URI uri, String key, boolean details, Duration rateLimitWait) {
    return client(uri, key, details, rateLimitWait, waits::add, 1 << 20);
  }

  private StripeClient client(
      URI uri,
      String key,
      boolean details,
      Duration rateLimitWait,
      StripeClient.Sleeper sleeper,
      int maxBytes) {
    return new StripeClient(
        ACCOUNT,
        uri,
        secret(key),
        TlsContexts.trustingAuthorities(stripe.certificate()),
        Duration.ofSeconds(5),
        Duration.ofSeconds(5),
        rateLimitWait,
        details,
        sleeper,
        maxBytes);
  }

  private StripeClient withMaxPages(int maxPages) {
    return new StripeClient(
        ACCOUNT,
        stripe.server().uri(),
        secret(KEY),
        TlsContexts.trustingAuthorities(stripe.certificate()),
        Duration.ofSeconds(5),
        Duration.ofSeconds(5),
        Duration.ZERO,
        false,
        false,
        waits::add,
        1 << 20,
        maxPages);
  }

  private StripeClient inTestMode() {
    return new StripeClient(
        ACCOUNT,
        stripe.server().uri(),
        secret(KEY),
        TlsContexts.trustingAuthorities(stripe.certificate()),
        Duration.ofSeconds(5),
        Duration.ofSeconds(5),
        Duration.ZERO,
        false,
        true);
  }

  private static Instant at(String text) {
    return Instant.parse(text);
  }

  private static void assertFails(ThrowingCallable call, Kind kind, int status, String message) {
    assertThatThrownBy(call)
        .isInstanceOfSatisfying(
            StripeException.class,
            e -> {
              assertThat(e.kind()).isEqualTo(kind);
              assertThat(e.status()).isEqualTo(status);
            })
        .hasMessage(message)
        .satisfies(e -> assertThat(e.toString()).doesNotContain(KEY, ACCOUNT, "sk_example"));
  }

  private List<Request> requests(String path) {
    return stripe.server().requests().stream()
        .filter(request -> request.uri().getPath().equals(path))
        .toList();
  }

  // The account of the key

  @Test
  void theKeyGoesAsTheUserOfHttpBasicWithThePinnedVersionAndNothingElse() throws Exception {
    client.verifyAccount();

    Request request = requests("/v1/account").getFirst();
    assertThat(request.method()).isEqualTo("GET");
    assertThat(request.header("Authorization"))
        .isEqualTo(
            "Basic "
                + Base64.getEncoder().encodeToString((KEY + ":").getBytes(StandardCharsets.UTF_8)));
    assertThat(request.header("Stripe-Version")).isEqualTo("2026-12-16.endive");
    assertThat(request.header("Stripe-Account")).isNull();
    assertThat(request.uri().getRawQuery()).isNull();
    assertThat(client.maskedAccountId()).isEqualTo("1A…k6");
  }

  @Test
  void failsClosedWhenTheKeyBelongsToAnotherAccount() {
    stripe.accountId("acct_9Zy8Xw7Vu6Ts5Rq4");

    assertFails(
        client::verifyAccount,
        Kind.WRONG_ACCOUNT,
        0,
        "Stripe for account 1A…k6 answered for another account than the configured one;"
            + " the API key belongs to another Stripe account");
  }

  @Test
  void failsClosedWhenTheAnswerNamesNoAccount() {
    for (String body : List.of("{}", "{\"id\":7}", "{\"id\":\"cus_Example0000001\"}")) {
      stripe.override("/v1/account", request -> Response.json(200, body));

      assertFails(
          client::verifyAccount,
          Kind.INVALID_ANSWER,
          0,
          "Stripe for account 1A…k6 answered to v1/account without the id of an account");
    }
  }

  @Test
  void failsClosedWhenStripeRefusesTheAccountToTheKey() {
    stripe.override("/v1/account", request -> FakeStripe.error(403, "invalid_request_error", null));

    assertFails(
        client::verifyAccount,
        Kind.NOT_PERMITTED,
        403,
        "Stripe for account 1A…k6 answered HTTP 403 invalid_request_error to v1/account, request"
            + " req_Example123; the API key lacks the permission to read this");
  }

  @Test
  void aKeyStripeDoesNotKnowIsRefusedWithoutShowingIt() {
    StripeClient wrong = client(stripe.server().uri(), "rk_example_other", false, Duration.ZERO);

    assertFails(
        wrong::verifyAccount,
        Kind.AUTHENTICATION,
        401,
        "Stripe for account 1A…k6 answered HTTP 401 invalid_request_error to v1/account, request"
            + " req_Example123; Stripe refuses the API key");
  }

  // The mode of the key

  @Test
  void aKeyOfLiveModeIsReadUnderTheDefaultAndOnlyAfterTheAccountMatches() throws Exception {
    client.verifyAccount();

    Request request = requests(BALANCE).getFirst();
    assertThat(request.method()).isEqualTo("GET");
    assertThat(request.header("Stripe-Version")).isEqualTo(StripeClient.VERSION);
    assertThat(request.uri().getRawQuery()).isNull();
    assertThat(stripe.server().requests())
        .extracting(r -> r.uri().getPath())
        .containsExactly("/v1/account", BALANCE);

    stripe.accountId("acct_9Zy8Xw7Vu6Ts5Rq4");
    assertThatThrownBy(client::verifyAccount).isInstanceOf(StripeException.class);
    assertThat(requests(BALANCE)).hasSize(1);
  }

  @Test
  void aKeyOfTestModeIsRefusedUnlessTheAccountIsConfiguredForTestMode() throws Exception {
    stripe.livemode(false);

    assertFails(
        client::verifyAccount,
        Kind.WRONG_MODE,
        0,
        "Stripe for account 1A…k6 answered in test mode, while the configuration expects live"
            + " mode; the API key is one of test mode or of a sandbox");
    assertThat(requests(LIST)).isEmpty();

    inTestMode().verifyAccount();
  }

  @Test
  void aKeyOfLiveModeIsRefusedWhenTheAccountIsConfiguredForTestMode() {
    assertFails(
        inTestMode()::verifyAccount,
        Kind.WRONG_MODE,
        0,
        "Stripe for account 1A…k6 answered in live mode, while the configuration expects test"
            + " mode; the API key is one of live mode");
    assertThat(requests(LIST)).isEmpty();
  }

  @Test
  void aBalanceWithoutTheModeIsAnInvalidAnswerAndNothingOfItIsShown() {
    for (String body :
        List.of(
            "{\"object\":\"balance\",\"available\":[{\"amount\":5551237,\"currency\":\"eur\"}]}",
            "{\"livemode\":\"true\"}",
            "{\"livemode\":null}",
            "{\"livemode\":1}")) {
      stripe.override(BALANCE, request -> Response.json(200, body));

      assertFails(
          client::verifyAccount,
          Kind.INVALID_ANSWER,
          0,
          "Stripe for account 1A…k6 answered to v1/balance without livemode as true or false");
    }
  }

  @Test
  void aKeyThatMayNotReadTheBalanceIsRefusedWithThePermissionError() {
    stripe.override(
        BALANCE, request -> FakeStripe.error(403, "invalid_request_error", "permission_denied"));

    assertFails(
        client::verifyAccount,
        Kind.NOT_PERMITTED,
        403,
        "Stripe for account 1A…k6 answered HTTP 403 invalid_request_error permission_denied to"
            + " v1/balance, request req_Example123; the API key lacks the permission to read this");
  }

  @Test
  void theAccountAndTheModeShareOneBudgetForHttp429() {
    stripe.override(
        "/v1/account",
        request -> {
          stripe.override("/v1/account", null);
          return new Response(429, "application/json", "{}", Map.of("Retry-After", "5"));
        });
    stripe.override(
        BALANCE,
        request -> new Response(429, "application/json", "{}", Map.of("Retry-After", "2")));
    StripeClient patient = client(stripe.server().uri(), KEY, false, Duration.ofSeconds(6));

    assertFails(
        patient::verifyAccount,
        Kind.RATE_LIMITED,
        429,
        "Stripe for account 1A…k6 limits the rate of requests (HTTP 429) for longer than Bankbote"
            + " waits");
    assertThat(waits).containsExactly(Duration.ofSeconds(5));
    assertThat(requests("/v1/account")).hasSize(2);
    assertThat(requests(BALANCE)).hasSize(1);
  }

  // The list of balance transactions

  @Test
  void readsEveryPageOfTheRangeNewestFirstAndAsksForNoExpansion() throws Exception {
    stripe.maxPage(2);
    stripe.transaction("txn_1", at("2026-12-02T10:00:00Z"), 1000, 59, "eur");
    stripe.transaction("txn_2", at("2026-12-03T10:00:00Z"), 2000, 88, "eur");
    stripe.transaction("txn_3", at("2026-12-04T10:00:00Z"), 3000, 117, "usd");
    stripe.transaction("txn_4", at("2026-12-05T10:00:00Z"), -500, 0, "eur");
    stripe.transaction("txn_5", at("2026-12-06T10:00:00Z"), 700, 0, "eur");
    stripe.transaction("txn_before", at("2026-11-30T23:59:59Z"), 1, 0, "eur");
    stripe.transaction("txn_at_the_end", TO, 1, 0, "eur");

    StripeReading reading = client.transactions(FROM, TO);

    assertThat(reading.entries())
        .extracting(StripeEntry::id)
        .containsExactly("txn_5", "txn_4", "txn_3", "txn_2", "txn_1");
    assertThat(reading.unreadable()).isEmpty();
    assertThat(reading.outsideRange()).isZero();
    assertThat(reading.otherBalances()).isZero();
    assertThat(requests(LIST))
        .extracting(request -> request.uri().getQuery())
        .containsExactly(
            "limit=100&created[gte]=1796083200&created[lt]=1797325200",
            "limit=100&created[gte]=1796083200&created[lt]=1797325200&starting_after=txn_4",
            "limit=100&created[gte]=1796083200&created[lt]=1797325200&starting_after=txn_2");
    assertThat(requests(LIST))
        .allSatisfy(request -> {
          assertThat(request.method()).isEqualTo("GET");
          assertThat(request.header("Stripe-Version")).isEqualTo(StripeClient.VERSION);
        });
  }

  @Test
  void theEndOfARangeWithinASecondIsRoundedUpSoNothingOfItIsLeftOut() throws Exception {
    client.transactions(FROM, TO.plusMillis(1));

    assertThat(requests(LIST).getFirst().uri().getQuery()).endsWith("created[lt]=1797325201");
  }

  @Test
  void asksForTheObjectsOnlyWhenTheyAreWanted() throws Exception {
    stripe
        .transaction("txn_1", at("2026-12-02T10:00:00Z"), 1000, 59, "eur")
        .source("ch_1", Map.of("object", "charge", "description", "Example order"));
    StripeClient detailed = client(stripe.server().uri(), KEY, true, Duration.ZERO);

    StripeEntry plain = client.transactions(FROM, TO).entries().getFirst();
    StripeEntry expanded = detailed.transactions(FROM, TO).entries().getFirst();

    assertThat(plain.sourceId()).isEqualTo("ch_1");
    assertThat(plain.details()).isSameAs(StripeDetails.NONE);
    assertThat(expanded.sourceId()).isEqualTo("ch_1");
    assertThat(expanded.details().description()).isEqualTo("Example order");
    assertThat(requests(LIST).getLast().uri().getQuery()).endsWith("&expand[]=data.source");
  }

  @Test
  void aKeyThatMayNotReadTheObjectsFailsTheReadingAndNamesThePermission() {
    stripe.refuseExpand(true);
    StripeClient detailed = client(stripe.server().uri(), KEY, true, Duration.ZERO);

    assertFails(
        () -> detailed.transactions(FROM, TO),
        Kind.NOT_PERMITTED,
        403,
        "Stripe for account 1A…k6 answered HTTP 403 invalid_request_error permission_denied to"
            + " v1/balance_transactions, request req_Example123; the API key lacks the permission"
            + " to read this");
  }

  @Test
  void countsWhatLiesOutsideTheRangeOrMovesAnotherBalanceAndNamesWhatItCannotRead()
      throws Exception {
    String page =
        "{\"object\":\"list\",\"has_more\":false,\"data\":["
            + String.join(
                ",",
                row("txn_1", FROM.getEpochSecond(), "\"payments\"", "charge"),
                row("txn_1", FROM.getEpochSecond() + 5, "\"payments\"", "charge"),
                row("txn_2", FROM.getEpochSecond() - 1, "\"payments\"", "charge"),
                row("txn_3", TO.getEpochSecond(), "\"payments\"", "charge"),
                row("txn_4", FROM.getEpochSecond() + 9, "\"issuing\"", "charge"),
                row("txn_5", null, "\"payments\"", "charge"),
                row("txn_6", FROM.getEpochSecond() + 9, "\"payments\"", "Charge!"))
            + "]}";
    stripe.override(LIST, request -> Response.json(200, page));

    StripeReading reading = client.transactions(FROM, TO);

    assertThat(reading.entries()).extracting(StripeEntry::id).containsExactly("txn_1");
    assertThat(reading.outsideRange()).isEqualTo(2);
    assertThat(reading.otherBalances()).isEqualTo(1);
    assertThat(reading.unreadable())
        .containsExactly("created is no time in seconds", "type is no name of a type");
  }

  private static String row(String id, Long created, String balance, String type) {
    return "{\"id\":\""
        + id
        + "\",\"amount\":1000,\"fee\":0,\"net\":1000,\"currency\":\"eur\",\"created\":"
        + created
        + ",\"status\":\"available\",\"balance_type\":"
        + balance
        + ",\"type\":\""
        + type
        + "\"}";
  }

  @Test
  void refusesAnAnswerThatIsNoPageOfAList() {
    for (String body :
        List.of(
            "{\"data\":{},\"has_more\":false}",
            "{\"data\":[],\"has_more\":\"no\"}",
            "{\"has_more\":false}",
            "{\"data\":[" + "{},".repeat(100) + "{}],\"has_more\":false}")) {
      stripe.override(LIST, request -> Response.json(200, body));

      assertFails(
          () -> client.transactions(FROM, TO),
          Kind.INVALID_ANSWER,
          0,
          "Stripe for account 1A…k6 answered to v1/balance_transactions with something other"
              + " than a page of a list");
    }
  }

  @Test
  void refusesAPageThatPromisesMoreButDoesNotLeadThere() {
    for (String body :
        List.of(
            "{\"data\":[],\"has_more\":true}",
            "{\"data\":[{\"id\":7}],\"has_more\":true}",
            "{\"data\":[{\"id\":\"txn_1\"}],\"has_more\":true}")) {
      stripe.override(LIST, request -> Response.json(200, body));

      assertFails(
          () -> client.transactions(FROM, TO),
          Kind.INVALID_ANSWER,
          0,
          "Stripe for account 1A…k6 answered to v1/balance_transactions with a page that does"
              + " not lead to the next one");
    }
    assertThat(requests(LIST)).hasSize(4);
  }

  @Test
  void aReadingThatNeedsMorePagesThanTheBoundIsRefusedWholeNeverReturnedInPart() {
    stripe.maxPage(1);
    stripe.transaction("txn_1", at("2026-12-02T10:00:00Z"), 1000, 0, "eur");
    stripe.transaction("txn_2", at("2026-12-03T10:00:00Z"), 2000, 0, "eur");
    stripe.transaction("txn_3", at("2026-12-04T10:00:00Z"), 3000, 0, "eur");

    assertFails(
        () -> withMaxPages(2).transactions(FROM, TO),
        Kind.INVALID_ANSWER,
        0,
        "Stripe for account 1A…k6 answered to v1/balance_transactions with more balance"
            + " transactions than Bankbote reads in one run");
    assertThat(requests(LIST)).hasSize(2);
    assertThat(StripeClient.MAX_PAGES).isEqualTo(1_000);
  }

  @Test
  void exactlyTheBoundNumberOfPagesIsReadWhole() throws Exception {
    stripe.maxPage(1);
    stripe.transaction("txn_1", at("2026-12-02T10:00:00Z"), 1000, 0, "eur");
    stripe.transaction("txn_2", at("2026-12-03T10:00:00Z"), 2000, 0, "eur");

    StripeReading reading = withMaxPages(2).transactions(FROM, TO);

    assertThat(reading.entries()).extracting(StripeEntry::id).containsExactly("txn_2", "txn_1");
    assertThat(requests(LIST)).hasSize(2);
  }

  @Test
  void refusesAnAnswerThatIsNoJsonObjectOrTooLarge() {
    for (String body : List.of("[]", "{", "")) {
      stripe.override(LIST, request -> Response.json(200, body));

      assertFails(
          () -> client.transactions(FROM, TO),
          Kind.INVALID_ANSWER,
          0,
          "Stripe for account 1A…k6 answered to v1/balance_transactions with something other"
              + " than a JSON object");
    }
    stripe.override(LIST, null);
    stripe.transaction("txn_1", at("2026-12-02T10:00:00Z"), 1000, 59, "eur");
    StripeClient small = client(stripe.server().uri(), KEY, false, Duration.ZERO, waits::add, 100);

    assertFails(
        () -> small.transactions(FROM, TO),
        Kind.INVALID_ANSWER,
        0,
        "Stripe for account 1A…k6 answered to v1/balance_transactions with more than 100 bytes");
  }

  @Test
  void aRangeMustBeginBeforeItEnds() {
    assertThatThrownBy(() -> client.transactions(TO, TO))
        .isInstanceOf(IllegalArgumentException.class);
    assertThatThrownBy(() -> client.transactions(null, TO))
        .isInstanceOf(IllegalArgumentException.class);
    assertThatThrownBy(() -> client.transactions(FROM, null))
        .isInstanceOf(IllegalArgumentException.class);
    assertThat(stripe.server().requests()).isEmpty();
  }

  // Failures

  @Test
  void namesStatusTypeCodeAndRequestOfAFailureAndNeverItsMessage() {
    stripe.override(LIST, request -> FakeStripe.error(400, "invalid_request_error", "bad_code"));
    assertFails(
        () -> client.transactions(FROM, TO),
        Kind.REFUSED,
        400,
        "Stripe for account 1A…k6 answered HTTP 400 invalid_request_error bad_code to"
            + " v1/balance_transactions, request req_Example123");

    stripe.override(LIST, request -> Response.json(500, "<html>sk_example_never_shown</html>"));
    assertFails(
        () -> client.transactions(FROM, TO),
        Kind.UNAVAILABLE,
        500,
        "Stripe for account 1A…k6 answered HTTP 500 to v1/balance_transactions");

    stripe.override(
        LIST,
        request ->
            new Response(
                404,
                "application/json",
                "{\"error\":{\"type\":\"Not A Type\",\"code\":7}}",
                Map.of("Request-Id", "not an id")));
    assertFails(
        () -> client.transactions(FROM, TO),
        Kind.REFUSED,
        404,
        "Stripe for account 1A…k6 answered HTTP 404 to v1/balance_transactions");
  }

  @Test
  void neverFollowsARedirect() {
    stripe.override(
        LIST,
        request ->
            new Response(
                302, "text/plain", "", Map.of("Location", "https://example.com/elsewhere")));

    assertFails(
        () -> client.transactions(FROM, TO),
        Kind.UNAVAILABLE,
        302,
        "Stripe for account 1A…k6 answered HTTP 302 to v1/balance_transactions, a redirect,"
            + " which Bankbote does not follow");
    assertThat(requests(LIST)).hasSize(1);
  }

  @Test
  void waitsForTheTimeStripeNamesOrDoublesItsOwnAndThenReadsOn() throws Exception {
    stripe.transaction("txn_1", at("2026-12-02T10:00:00Z"), 1000, 59, "eur");
    AtomicInteger calls = new AtomicInteger();
    List<String> retryAfter = List.of("7", "", "soon", "0");
    stripe.override(
        LIST,
        request -> {
          int call = calls.getAndIncrement();
          if (call >= retryAfter.size()) {
            stripe.override(LIST, null);
          }
          String named = retryAfter.get(Math.min(call, retryAfter.size() - 1));
          return new Response(
              429,
              "application/json",
              "{\"error\":{\"type\":\"rate_limit_error\"}}",
              named.isEmpty() ? Map.of() : Map.of("Retry-After", named));
        });

    StripeReading reading = client.transactions(FROM, TO);

    assertThat(reading.entries()).hasSize(1);
    assertThat(waits)
        .containsExactly(
            Duration.ofSeconds(7),
            Duration.ofSeconds(2),
            Duration.ofSeconds(4),
            Duration.ofSeconds(1),
            Duration.ofSeconds(1));
  }

  @Test
  void givesUpWhenStripeLimitsTheRateForLongerThanTheCallMayWait() {
    stripe.override(LIST, request -> new Response(429, "application/json", "{}", Map.of()));
    StripeClient patient = client(stripe.server().uri(), KEY, false, Duration.ofSeconds(6));

    assertFails(
        () -> patient.transactions(FROM, TO),
        Kind.RATE_LIMITED,
        429,
        "Stripe for account 1A…k6 limits the rate of requests (HTTP 429) for longer than Bankbote"
            + " waits");
    assertThat(waits).containsExactly(Duration.ofSeconds(1), Duration.ofSeconds(2));
    assertThat(requests(LIST)).hasSize(3);
  }

  @Test
  void anInterruptedWaitAndAnInterruptedRequestEndAsUnavailable() {
    stripe.override(LIST, request -> new Response(429, "application/json", "{}", Map.of()));
    StripeClient interrupted =
        client(
            stripe.server().uri(),
            KEY,
            false,
            Duration.ofSeconds(60),
            duration -> {
              throw new InterruptedException();
            },
            1 << 20);
    try {
      assertFails(
          () -> interrupted.transactions(FROM, TO),
          Kind.UNAVAILABLE,
          0,
          "interrupted while waiting for Stripe for account 1A…k6");
      assertThat(Thread.currentThread().isInterrupted()).isTrue();
      assertFails(
          client::verifyAccount,
          Kind.UNAVAILABLE,
          0,
          "interrupted while waiting for Stripe for account 1A…k6");
    } finally {
      Thread.interrupted();
    }
  }

  @Test
  void aServerThatIsGoneOrHangsUpEndsAsUnavailable() {
    stripe.override(
        "/v1/account",
        request ->
            new Response(200, "application/json", "{", Map.of(FakeHttpServer.TRUNCATE, "1")));
    assertThatThrownBy(client::verifyAccount)
        .isInstanceOfSatisfying(
            StripeException.class, e -> assertThat(e.kind()).isEqualTo(Kind.UNAVAILABLE))
        .hasMessageStartingWith("Stripe for account 1A…k6 cannot be reached: ");

    URI closed = stripe.server().uri();
    stripe.close();
    assertThatThrownBy(() -> client(closed, KEY, false, Duration.ZERO).verifyAccount())
        .isInstanceOfSatisfying(
            StripeException.class, e -> assertThat(e.kind()).isEqualTo(Kind.UNAVAILABLE))
        .hasMessageStartingWith("Stripe for account 1A…k6 cannot be reached: ");
  }

  // The address and the account id

  @Test
  void takesOnlyABareHttpsAddress() {
    for (String url :
        List.of(
            "http://api.stripe.com",
            "https://user@api.stripe.com",
            "https://api.stripe.com/v1",
            "https://api.stripe.com?x=1",
            "https://api.stripe.com#x",
            "https:api.stripe.com")) {
      assertThatThrownBy(() -> client(URI.create(url), KEY, false, Duration.ZERO))
          .isInstanceOf(IllegalArgumentException.class)
          .hasMessageStartingWith("the Stripe address must ");
    }
    assertThatThrownBy(() -> client(null, KEY, false, Duration.ZERO))
        .isInstanceOf(IllegalArgumentException.class)
        .hasMessage("the Stripe address must use https");
    assertThat(client(URI.create("https://api.stripe.com/"), KEY, false, Duration.ZERO))
        .isNotNull();
    assertThat(
            new StripeClient(
                ACCOUNT,
                StripeClient.LIVE,
                secret(KEY),
                TlsContexts.system(),
                Duration.ofSeconds(1),
                Duration.ofSeconds(1),
                Duration.ZERO,
                false))
        .isNotNull();
  }

  @Test
  void knowsStripesHostAndNoOther() {
    assertThat(StripeClient.isStripeHost(URI.create("https://api.stripe.com"))).isTrue();
    assertThat(StripeClient.isStripeHost(URI.create("https://API.stripe.com/"))).isTrue();
    assertThat(StripeClient.isStripeHost(URI.create("http://api.stripe.com"))).isFalse();
    assertThat(StripeClient.isStripeHost(URI.create("https://api.stripe.com:8443"))).isFalse();
    assertThat(StripeClient.isStripeHost(URI.create("https://api.stripe.com.example.com")))
        .isFalse();
    assertThat(StripeClient.isStripeHost(URI.create("https:api"))).isFalse();
    assertThat(StripeClient.isStripeHost(null)).isFalse();
  }

  @Test
  void takesOnlyAnAccountIdThatFitsAnAccountNumberAndMasksIt() {
    assertThat(StripeClient.validAccountId(ACCOUNT)).isTrue();
    assertThat(StripeClient.validAccountId("acct_" + "a".repeat(19))).isTrue();
    assertThat(StripeClient.validAccountId("acct_" + "a".repeat(20))).isFalse();
    assertThat(StripeClient.validAccountId("acct_")).isFalse();
    assertThat(StripeClient.validAccountId("1Ab2Cd3Ef4Gh5Jk6")).isFalse();
    assertThat(StripeClient.validAccountId(null)).isFalse();
    assertThat(StripeClient.mask(ACCOUNT)).isEqualTo("1A…k6");
    assertThat(StripeClient.mask("acct_abc")).isEqualTo("…");
    assertThat(StripeClient.mask(null)).isEqualTo("…");
    assertThatThrownBy(() ->
            new StripeClient(
                "acct_",
                StripeClient.LIVE,
                secret(KEY),
                TlsContexts.system(),
                Duration.ofSeconds(1),
                Duration.ofSeconds(1),
                Duration.ZERO,
                false))
        .isInstanceOf(IllegalArgumentException.class)
        .hasMessage("the account id is not a Stripe account id");
  }

  @Test
  void masksOnlyAnIdWithAtLeastEightCharactersAfterThePrefix() {
    assertThat(StripeClient.mask("acct_1234567")).isEqualTo("…");
    assertThat(StripeClient.mask("acct_1Ab2")).isEqualTo("…");
    assertThat(StripeClient.mask("acct_12345678")).isEqualTo("12…78");
    assertThat(StripeClient.mask("acct_1Unknown")).isEqualTo("1U…wn");
  }
}
