package com.encircle360.oss.bankbote.paypal;

import com.encircle360.oss.bankbote.net.Failures;
import com.encircle360.oss.bankbote.paypal.PayPalException.Kind;
import com.encircle360.oss.bankbote.secret.Secret;
import java.io.IOException;
import java.io.InputStream;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.nio.charset.StandardCharsets;
import java.time.Clock;
import java.time.Duration;
import java.time.Instant;
import java.time.ZoneOffset;
import java.time.format.DateTimeFormatter;
import java.time.temporal.ChronoUnit;
import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.Base64;
import java.util.Deque;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Locale;
import java.util.Optional;
import java.util.Set;
import java.util.regex.Pattern;
import javax.net.ssl.SSLContext;
import tools.jackson.core.JacksonException;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;
import tools.jackson.databind.node.MissingNode;

/**
 * A client of PayPal's reporting API for one merchant: an OAuth 2 token from the client id and
 * secret of that merchant's REST app, its balances and its Transaction Search.
 *
 * <p>Every request goes to an address built from the configured base URL and a fixed path, over
 * {@code https} only, and redirects are never followed, so the client secret and the token reach no
 * other host. Requests go one after another; the token lives in memory only.
 */
public final class PayPalClient {

  /** PayPal's live host, per "API requests" of the REST documentation. */
  public static final URI LIVE = URI.create("https://api-m.paypal.com");

  /** PayPal's sandbox host, the server of the Transaction Search specification. */
  public static final URI SANDBOX = URI.create("https://api-m.sandbox.paypal.com");

  /** The scope of {@code GET /v1/reporting/transactions}. */
  public static final String SEARCH_SCOPE = "https://uri.paypal.com/services/reporting/search/read";

  /**
   * The scope the specification names for {@code GET /v1/reporting/balances}. The client does not
   * decide on it: PayPal answered the balances to a token without it in one real account.
   */
  public static final String BALANCES_SCOPE =
      "https://uri.paypal.com/services/reporting/balances/read";

  /** The largest {@code page_size} the specification allows. */
  static final int PAGE_SIZE = 500;

  /** The longest range between {@code start_date} and {@code end_date}. */
  static final Duration LONGEST_RANGE = Duration.ofDays(31);

  /** A range this short that is still too large ends the reading. */
  static final Duration SHORTEST_PIECE = Duration.ofDays(1);

  /**
   * Queried beyond each end of a range, because the specification does not say whether {@code
   * start_date} and {@code end_date} filter on initiation or on the last update.
   */
  static final Duration MARGIN = Duration.ofDays(1);

  /**
   * How far before a range {@link #lookBack} reads: one piece of {@link #LONGEST_RANGE} with the
   * {@link #MARGIN} on both ends.
   */
  public static final Duration LOOK_BACK = LONGEST_RANGE.minus(MARGIN.multipliedBy(2));

  /** How long before its end a token is no longer used. */
  static final Duration TOKEN_RENEWAL = Duration.ofMinutes(5);

  /**
   * Every part of a record, so that a row says as much as PayPal knows: payer, shipping, cart,
   * store and auction beside the transaction itself.
   */
  static final String FIELDS = "all";

  /** The largest answer read; 500 records fit many times over. */
  static final int DEFAULT_MAX_BYTES = 32 * 1024 * 1024;

  private static final String TOKEN = "v1/oauth2/token";
  private static final String TRANSACTIONS = "v1/reporting/transactions";
  private static final String BALANCES = "v1/reporting/balances";
  private static final String RESULTSET_TOO_LARGE = "RESULTSET_TOO_LARGE";
  private static final String NOT_AUTHORIZED = "NOT_AUTHORIZED";
  private static final Pattern ERROR_NAME = Pattern.compile("[A-Za-z_]{1,64}");
  private static final Pattern DEBUG_ID = Pattern.compile("[A-Za-z0-9]{1,64}");
  private static final Pattern TOKEN_VALUE = Pattern.compile("[\\x21-\\x7E]{1,8192}");
  private static final Pattern ACCOUNT_NUMBER = Pattern.compile("[a-zA-Z0-9]{1,255}");
  private static final DateTimeFormatter QUERY_TIME =
      DateTimeFormatter.ofPattern("uuuu-MM-dd'T'HH:mm:ss'Z'").withZone(ZoneOffset.UTC);
  private static final JsonMapper JSON = JsonMapper.builder().build();

  /** Waits for the time PayPal asks for; replaced in tests. */
  @FunctionalInterface
  interface Sleeper {
    void sleep(Duration duration) throws InterruptedException;
  }

  /** A token; a class rather than a record, so that no generated text shows its value. */
  private static final class Token {
    private final String authorization;
    private final Instant reuseUntil;
    private final Set<String> scopes;
    private boolean balancesRefused;

    Token(String authorization, Instant reuseUntil, Set<String> scopes) {
      this.authorization = authorization;
      this.reuseUntil = reuseUntil;
      this.scopes = scopes;
    }

    String authorization() {
      return authorization;
    }

    Instant reuseUntil() {
      return reuseUntil;
    }

    Set<String> scopes() {
      return scopes;
    }
  }

  private record Answer(int status, byte[] body) {}

  /** The wait for HTTP 429 that is left for one call. */
  private static final class Budget {
    private Duration left;

    Budget(Duration left) {
      this.left = left;
    }
  }

  private final String merchantId;
  private final String masked;
  private final URI base;
  private final String basicAuthorization;
  private final HttpClient http;
  private final Duration requestTimeout;
  private final Duration rateLimitWait;
  private final Clock clock;
  private final Sleeper sleeper;
  private final int maxBytes;
  private Token token;

  /**
   * @param merchantId the payer id of the PayPal business account, 13 characters
   * @param url {@link #LIVE}, {@link #SANDBOX} or another bare {@code https} address
   * @param clientId the client id of the merchant's REST app
   * @param clientSecret its secret
   * @param tls the TLS context, with host name verification; the system's authorities for PayPal
   * @param connectTimeout the limit for a connection
   * @param requestTimeout the limit for one answer
   * @param rateLimitWait the longest time one call waits in total for HTTP 429
   * @param clock the clock that says when now is
   */
  public PayPalClient(
      String merchantId,
      URI url,
      Secret clientId,
      Secret clientSecret,
      SSLContext tls,
      Duration connectTimeout,
      Duration requestTimeout,
      Duration rateLimitWait,
      Clock clock) {
    this(
        merchantId,
        url,
        clientId,
        clientSecret,
        tls,
        connectTimeout,
        requestTimeout,
        rateLimitWait,
        clock,
        Thread::sleep,
        DEFAULT_MAX_BYTES);
  }

  PayPalClient(
      String merchantId,
      URI url,
      Secret clientId,
      Secret clientSecret,
      SSLContext tls,
      Duration connectTimeout,
      Duration requestTimeout,
      Duration rateLimitWait,
      Clock clock,
      Sleeper sleeper,
      int maxBytes) {
    if (merchantId == null || !PayPalValues.ACCOUNT_ID.matcher(merchantId).matches()) {
      throw new IllegalArgumentException("the merchant id is not a PayPal account id");
    }
    this.merchantId = merchantId;
    this.masked = mask(merchantId);
    this.base = base(url);
    this.basicAuthorization =
        "Basic "
            + Base64.getEncoder()
                .encodeToString(
                    (clientId.reveal() + ":" + clientSecret.reveal())
                        .getBytes(StandardCharsets.UTF_8));
    this.http =
        HttpClient.newBuilder()
            .sslContext(tls)
            .connectTimeout(connectTimeout)
            .followRedirects(HttpClient.Redirect.NEVER)
            .build();
    this.requestTimeout = requestTimeout;
    this.rateLimitWait = rateLimitWait;
    this.clock = clock;
    this.sleeper = sleeper;
    this.maxBytes = maxBytes;
  }

  private static URI base(URI url) {
    if (url == null || !"https".equalsIgnoreCase(url.getScheme())) {
      throw new IllegalArgumentException("the PayPal address must use https");
    }
    String path = url.getRawPath();
    if (url.getHost() == null
        || url.getRawUserInfo() != null
        || url.getRawQuery() != null
        || url.getRawFragment() != null
        || !(path.isEmpty() || path.equals("/"))) {
      throw new IllegalArgumentException(
          "the PayPal address must be a host without user, path, query or fragment");
    }
    return URI.create("https://" + url.getRawAuthority() + "/");
  }

  /** Whether an address is one of PayPal's two hosts, live or sandbox. */
  public static boolean isPayPalHost(URI url) {
    return url != null
        && "https".equalsIgnoreCase(url.getScheme())
        && url.getPort() == -1
        && url.getHost() != null
        && (url.getHost().equalsIgnoreCase(LIVE.getHost())
            || url.getHost().equalsIgnoreCase(SANDBOX.getHost()));
  }

  /** A merchant id as logs may show it: first and last two characters. */
  public static String mask(String merchantId) {
    return merchantId == null || merchantId.length() < 4
        ? "…"
        : merchantId.substring(0, 2) + "…" + merchantId.substring(merchantId.length() - 2);
  }

  /** The configured merchant id, masked. */
  public String maskedMerchantId() {
    return masked;
  }

  /**
   * The scopes of the token PayPal issues to the merchant's app. A token without {@link
   * #SEARCH_SCOPE}, which every reading needs, is not kept, so the next call asks PayPal again.
   */
  public synchronized Set<String> scopes() throws PayPalException {
    Set<String> scopes = token(new Budget(rateLimitWait)).scopes();
    if (!scopes.contains(SEARCH_SCOPE)) {
      token = null;
    }
    return scopes;
  }

  /**
   * The balances of the account, now or at a time, whatever the token's {@code scope} says about
   * them; the token must carry {@link #SEARCH_SCOPE}, without which no reading works.
   *
   * @param asOfTime the time to list the balances at, or null for the last refreshed balances
   */
  public synchronized PayPalBalances balances(Instant asOfTime) throws PayPalException {
    return balances(asOfTime, new Budget(rateLimitWait));
  }

  private PayPalBalances balances(Instant asOfTime, Budget budget) throws PayPalException {
    requireSearchScope(budget);
    String query = asOfTime == null ? "" : "as_of_time=" + QUERY_TIME.format(asOfTime);
    JsonNode answer = get(BALANCES, query, false, budget);
    try {
      return PayPalValues.balances(answer);
    } catch (IllegalArgumentException e) {
      throw new PayPalException(
          Kind.INVALID_ANSWER,
          prefix() + " answered with balances Bankbote cannot read: " + e.getMessage());
    }
  }

  /**
   * The current balances, after checking that they belong to the configured merchant; fails closed
   * otherwise, so a swapped secret never delivers one company's PayPal into another's ERPNext.
   */
  public synchronized PayPalBalances verifiedBalances() throws PayPalException {
    return verified(balances(null));
  }

  /**
   * The checked current balances, or empty when PayPal refuses them to the app with HTTP 403 {@code
   * NOT_AUTHORIZED}, the error the specification documents for insufficient permissions. A refusal
   * is remembered with the token, so the balances are asked for once per token and not in every run
   * while PayPal refuses them; the next token asks again. Every other failure stays one.
   */
  public synchronized Optional<PayPalBalances> verifiedBalancesUnlessRefused()
      throws PayPalException {
    Budget budget = new Budget(rateLimitWait);
    if (requireSearchScope(budget).balancesRefused) {
      return Optional.empty();
    }
    PayPalBalances balances;
    try {
      balances = balances(null, budget);
    } catch (PayPalException e) {
      if (e.kind() != Kind.NOT_AUTHORIZED) {
        throw e;
      }
      token.balancesRefused = true;
      return Optional.empty();
    }
    return Optional.of(verified(balances));
  }

  private PayPalBalances verified(PayPalBalances balances) throws PayPalException {
    if (!merchantId.equals(balances.accountId())) {
      throw new PayPalException(
          Kind.WRONG_ACCOUNT,
          prefix()
              + " answered for another account than the configured merchant;"
              + " the client id and secret belong to another PayPal account");
    }
    return balances;
  }

  /**
   * The records whose {@code transaction_initiation_date} lies in {@code [from, to)}.
   *
   * <p>The range is queried one day beyond each end, cut at PayPal's history of three years and at
   * now, in pieces of at most 31 days built backwards from the end, each paged through with 500
   * records per page; a piece PayPal finds too large is halved down to one day. Records outside the
   * range are counted, not returned.
   */
  public synchronized PayPalTransactions transactions(Instant from, Instant to)
      throws PayPalException {
    return read(from, to, null);
  }

  /**
   * The records of {@link #transactions}, returned only when every answer of the whole range names
   * the configured merchant as {@code account_number}; the check for an app whose balances PayPal
   * refuses. Fails closed when an answer names no account, when the answers name different
   * accounts, when the one they name is another than the merchant, and when no answer was read.
   */
  public synchronized PayPalTransactions verifiedTransactions(Instant from, Instant to)
      throws PayPalException {
    Set<String> named = new LinkedHashSet<>();
    PayPalTransactions transactions = read(from, to, named);
    if (named.isEmpty() || named.contains("")) {
      throw new PayPalException(
          Kind.UNVERIFIED_ACCOUNT,
          prefix()
              + " named no account_number in the transaction search, and without the balances"
              + " nothing else identifies the account");
    }
    if (named.size() > 1) {
      throw new PayPalException(
          Kind.WRONG_ACCOUNT,
          prefix()
              + " named "
              + named.size()
              + " different account numbers in the transaction search of one range");
    }
    String number = named.iterator().next();
    if (!merchantId.equals(number)) {
      throw new PayPalException(
          Kind.WRONG_ACCOUNT,
          prefix()
              + " answered the transaction search for another account than the configured merchant"
              + " (account_number "
              + mask(number)
              + ", "
              + number.length()
              + " characters); the client id and secret belong to another PayPal account, or"
              + " PayPal writes another number than the merchant id there");
    }
    return transactions;
  }

  /**
   * The records initiated in the {@link #LOOK_BACK} before {@code before}, in one piece, for
   * resolving references of a reading and never for delivery; empty without a request when PayPal's
   * history of three years ends before {@code before}.
   *
   * @param verified whether every answer must name the merchant as {@code account_number}, as with
   *     {@link #verifiedTransactions}
   */
  public synchronized PayPalTransactions lookBack(Instant before, boolean verified)
      throws PayPalException {
    if (!history(clock.instant()).isBefore(before)) {
      return new PayPalTransactions(List.of(), List.of(), 0, 0, 0, before, true, null);
    }
    Instant from = before.minus(LOOK_BACK);
    return verified ? verifiedTransactions(from, before) : read(from, before, null);
  }

  /** The start of PayPal's history of three years, a margin later. */
  private static Instant history(Instant now) {
    return ceilToSeconds(now.atOffset(ZoneOffset.UTC).minusYears(3).toInstant().plus(MARGIN));
  }

  /**
   * @param named collects {@code account_number} of every answer, the empty text for an answer
   *     without one; null leaves the field unread
   */
  private PayPalTransactions read(Instant from, Instant to, Set<String> named)
      throws PayPalException {
    if (from == null || to == null || !from.isBefore(to)) {
      throw new IllegalArgumentException("the range must begin before it ends");
    }
    Budget budget = new Budget(rateLimitWait);
    requireSearchScope(budget);
    Instant now = clock.instant();
    Instant history = history(now);
    boolean cut = from.isBefore(history);
    Instant rangeFrom = cut ? history : from;
    Instant queryFrom = later(rangeFrom.minus(MARGIN), history).truncatedTo(ChronoUnit.SECONDS);
    Instant queryTo = ceilToSeconds(earlier(to.plus(MARGIN), now));

    Deque<Instant[]> pieces = new ArrayDeque<>();
    if (rangeFrom.isBefore(to)) {
      for (Instant end = queryTo; end.isAfter(queryFrom); ) {
        Instant start = later(end.minus(LONGEST_RANGE), queryFrom);
        pieces.addLast(new Instant[] {start, end});
        end = start;
      }
    }
    int total = pieces.size();
    int read = 0;
    List<PayPalTransaction> transactions = new ArrayList<>();
    List<PayPalUnreadable> unreadable = new ArrayList<>();
    int outside = 0;
    Instant refreshed = null;
    while (!pieces.isEmpty()) {
      Instant[] piece = pieces.removeFirst();
      Piece rows;
      try {
        rows = piece(piece[0], piece[1], named, budget);
      } catch (PayPalException e) {
        Duration length = Duration.between(piece[0], piece[1]);
        if (e.kind() == Kind.RESULT_TOO_LARGE && length.compareTo(SHORTEST_PIECE) > 0) {
          Instant middle = piece[0].plus(length.dividedBy(2)).truncatedTo(ChronoUnit.SECONDS);
          pieces.addFirst(new Instant[] {piece[0], middle});
          pieces.addFirst(new Instant[] {middle, piece[1]});
          total++;
          continue;
        }
        throw new PayPalException(
            e.kind(),
            e.getMessage() + " (read " + read + " of " + total + " pieces of the range)",
            e.status());
      }
      read++;
      refreshed = PayPalValues.earlier(refreshed, rows.refreshed());
      for (JsonNode row : rows.rows()) {
        Instant initiated;
        try {
          initiated = PayPalValues.initiation(row);
        } catch (IllegalArgumentException e) {
          unreadable.add(new PayPalUnreadable(e.getMessage()));
          continue;
        }
        if (initiated.isBefore(rangeFrom) || !initiated.isBefore(to)) {
          outside++;
          continue;
        }
        try {
          transactions.add(PayPalValues.transaction(row));
        } catch (IllegalArgumentException e) {
          unreadable.add(new PayPalUnreadable(e.getMessage()));
        }
      }
    }
    return new PayPalTransactions(
        transactions, unreadable, outside, read, total, rangeFrom, cut, refreshed);
  }

  private record Piece(List<JsonNode> rows, Instant refreshed) {}

  private Piece piece(Instant start, Instant end, Set<String> named, Budget budget)
      throws PayPalException {
    List<JsonNode> rows = new ArrayList<>();
    Instant refreshed = null;
    int pages;
    int page = 1;
    do {
      JsonNode answer =
          get(
              TRANSACTIONS,
              "start_date="
                  + QUERY_TIME.format(start)
                  + "&end_date="
                  + QUERY_TIME.format(end)
                  + "&fields="
                  + FIELDS
                  + "&page_size="
                  + PAGE_SIZE
                  + "&page="
                  + page,
              true,
              budget);
      JsonNode totalPages = answer.path("total_pages");
      if (!totalPages.isIntegralNumber()
          || !totalPages.canConvertToInt()
          || totalPages.intValue() < 0) {
        throw invalid("without a readable total_pages");
      }
      pages = totalPages.intValue();
      if (named != null) {
        named.add(accountNumber(answer.get("account_number")));
      }
      JsonNode details = answer.path("transaction_details");
      if (!details.isMissingNode() && !details.isArray()) {
        throw invalid("with transaction_details that are no list");
      }
      if (details.size() > PAGE_SIZE) {
        throw invalid("with more records than the page size");
      }
      details.forEach(rows::add);
      try {
        refreshed =
            PayPalValues.earlier(
                refreshed,
                PayPalValues.optionalInstant(
                    answer.get("last_refreshed_datetime"), "last_refreshed_datetime"));
      } catch (IllegalArgumentException e) {
        throw invalid("with a last_refreshed_datetime that is no RFC 3339 date and time");
      }
      page++;
    } while (page <= pages);
    return new Piece(rows, refreshed);
  }

  /**
   * The token, when it carries {@link #SEARCH_SCOPE}, which every reading needs. A token without it
   * is dropped, so that the next call asks PayPal again instead of failing with it until it
   * expires. The message names only that scope: what else the token lists is not shown, and a
   * missing {@link #BALANCES_SCOPE} means nothing, since PayPal may answer the balances anyway.
   */
  private Token requireSearchScope(Budget budget) throws PayPalException {
    Token current = token(budget);
    if (current.scopes().contains(SEARCH_SCOPE)) {
      return current;
    }
    token = null;
    throw new PayPalException(
        Kind.MISSING_SCOPE,
        "the PayPal app of merchant "
            + masked
            + " lacks the scope "
            + SEARCH_SCOPE
            + ", which reading the transactions needs");
  }

  /** {@code account_number} of a search answer as specified, or the empty text without one. */
  private String accountNumber(JsonNode value) throws PayPalException {
    if (value == null) {
      return "";
    }
    if (!value.isString() || !ACCOUNT_NUMBER.matcher(value.stringValue()).matches()) {
      throw invalid("with an account_number that is not as specified");
    }
    return value.stringValue();
  }

  private Token token(Budget budget) throws PayPalException {
    Token current = token;
    if (current != null && clock.instant().isBefore(current.reuseUntil())) {
      return current;
    }
    token = null;
    Instant asked = clock.instant();
    Answer answer =
        exchange(
            HttpRequest.newBuilder(base.resolve(TOKEN))
                .timeout(requestTimeout)
                .header("Authorization", basicAuthorization)
                .header("Accept", "application/json")
                .header("Content-Type", "application/x-www-form-urlencoded")
                .POST(HttpRequest.BodyPublishers.ofString("grant_type=client_credentials"))
                .build(),
            budget);
    if (answer.status() == 401) {
      throw new PayPalException(
          Kind.AUTHENTICATION,
          prefix() + " refused the client id and secret (HTTP 401" + errorName(answer) + ")",
          401);
    }
    if (answer.status() != 200) {
      throw failure(answer);
    }
    JsonNode node = object(answer);
    JsonNode value = node.path("access_token");
    JsonNode type = node.path("token_type");
    JsonNode expiresIn = node.path("expires_in");
    JsonNode scope = node.path("scope");
    if (!value.isString()
        || !TOKEN_VALUE.matcher(value.stringValue()).matches()
        || !type.isString()
        || !type.stringValue().equalsIgnoreCase("Bearer")
        || !expiresIn.isIntegralNumber()
        || !expiresIn.canConvertToLong()
        || expiresIn.longValue() <= 0
        || !(scope.isMissingNode() || scope.isString())) {
      throw invalid("to the token request with something other than a bearer token");
    }
    token =
        new Token(
            "Bearer " + value.stringValue(),
            asked.plusSeconds(expiresIn.longValue()).minus(TOKEN_RENEWAL),
            PayPalValues.scopes(scope.asString("")));
    return token;
  }

  /**
   * @param searchScope whether a token renewed on the way must carry {@link #SEARCH_SCOPE} too; the
   *     balances take any token PayPal issues, and the next reading checks it
   */
  private JsonNode get(String path, String query, boolean searchScope, Budget budget)
      throws PayPalException {
    URI uri = base.resolve(query.isEmpty() ? path : path + "?" + query);
    boolean renewed = false;
    while (true) {
      Token current = searchScope ? requireSearchScope(budget) : token(budget);
      Answer answer =
          exchange(
              HttpRequest.newBuilder(uri)
                  .timeout(requestTimeout)
                  .header("Authorization", current.authorization())
                  .header("Accept", "application/json")
                  .header("PayPal-Enforce-ISO8601-Format", "true")
                  .GET()
                  .build(),
              budget);
      if (answer.status() == 401 && !renewed) {
        token = null;
        renewed = true;
        continue;
      }
      if (answer.status() == 401) {
        throw new PayPalException(
            Kind.AUTHENTICATION,
            prefix() + " refused a new access token (HTTP 401" + errorName(answer) + ")",
            401);
      }
      if (answer.status() != 200) {
        throw failure(answer);
      }
      return object(answer);
    }
  }

  private Answer exchange(HttpRequest request, Budget budget) throws PayPalException {
    while (true) {
      HttpResponse<InputStream> response;
      try {
        response = http.send(request, HttpResponse.BodyHandlers.ofInputStream());
      } catch (IOException e) {
        throw unreachable(e);
      } catch (InterruptedException e) {
        Thread.currentThread().interrupt();
        throw interrupted();
      }
      byte[] body;
      try (InputStream in = response.body()) {
        body = in.readNBytes(maxBytes + 1);
      } catch (IOException e) {
        throw unreachable(e);
      }
      if (body.length > maxBytes) {
        throw invalid("with more than " + maxBytes + " bytes");
      }
      if (response.statusCode() != 429) {
        return new Answer(response.statusCode(), body);
      }
      Duration wait =
          PayPalValues.retryAfter(
              response.headers().firstValue("Retry-After").orElse(null), clock.instant());
      if (wait == null) {
        throw rateLimited("without a readable Retry-After");
      }
      wait = wait.compareTo(Duration.ofSeconds(1)) < 0 ? Duration.ofSeconds(1) : wait;
      if (wait.compareTo(budget.left) > 0) {
        throw rateLimited("for longer than Bankbote waits");
      }
      budget.left = budget.left.minus(wait);
      try {
        sleeper.sleep(wait);
      } catch (InterruptedException e) {
        Thread.currentThread().interrupt();
        throw interrupted();
      }
    }
  }

  private PayPalException failure(Answer answer) {
    int status = answer.status();
    JsonNode error = lenient(answer);
    String name = errorName(answer);
    String debug = error.path("debug_id").asString("");
    String text =
        prefix()
            + " answered HTTP "
            + status
            + name
            + (DEBUG_ID.matcher(debug).matches() ? ", debug id " + debug : "");
    if (status / 100 == 3) {
      return new PayPalException(
          Kind.UNAVAILABLE, text + ", a redirect, which Bankbote does not follow", status);
    }
    if (status == 403 && name.equals(" " + NOT_AUTHORIZED)) {
      return new PayPalException(
          Kind.NOT_AUTHORIZED,
          text + "; the app may lack the feature or the account may not allow it",
          status);
    }
    if (status / 100 == 4) {
      return new PayPalException(
          tooLarge(error) ? Kind.RESULT_TOO_LARGE : Kind.REFUSED, text, status);
    }
    return new PayPalException(Kind.UNAVAILABLE, text, status);
  }

  /** {@code RESULTSET_TOO_LARGE} as the name of the error or the issue of one of its details. */
  private static boolean tooLarge(JsonNode error) {
    if (RESULTSET_TOO_LARGE.equals(error.path("name").asString(""))) {
      return true;
    }
    for (JsonNode detail : error.path("details")) {
      if (RESULTSET_TOO_LARGE.equals(detail.path("issue").asString(""))) {
        return true;
      }
    }
    return false;
  }

  /**
   * The name of a PayPal error, as {@code name} of the REST errors or {@code error} of the identity
   * errors, with a leading space; empty when the body names none.
   */
  private static String errorName(Answer answer) {
    JsonNode error = lenient(answer);
    String name = error.path("name").asString("");
    if (name.isEmpty()) {
      name = error.path("error").asString("");
    }
    return ERROR_NAME.matcher(name).matches() ? " " + name.toUpperCase(Locale.ROOT) : "";
  }

  private static JsonNode lenient(Answer answer) {
    try {
      return JSON.readTree(new String(answer.body(), StandardCharsets.UTF_8));
    } catch (JacksonException e) {
      return MissingNode.getInstance();
    }
  }

  private JsonNode object(Answer answer) throws PayPalException {
    try {
      JsonNode node = JSON.readTree(new String(answer.body(), StandardCharsets.UTF_8));
      if (node.isObject()) {
        return node;
      }
    } catch (JacksonException e) {
      // falls through to the refusal below
    }
    throw invalid("with something other than a JSON object");
  }

  private String prefix() {
    return "PayPal for merchant " + masked;
  }

  private PayPalException invalid(String what) {
    return new PayPalException(Kind.INVALID_ANSWER, prefix() + " answered " + what);
  }

  private PayPalException rateLimited(String what) {
    return new PayPalException(
        Kind.RATE_LIMITED, prefix() + " limits the rate of requests (HTTP 429) " + what, 429);
  }

  private PayPalException unreachable(IOException e) {
    return new PayPalException(
        Kind.UNAVAILABLE, prefix() + " cannot be reached: " + Failures.describe(e));
  }

  private PayPalException interrupted() {
    return new PayPalException(Kind.UNAVAILABLE, "interrupted while waiting for " + prefix());
  }

  private static Instant later(Instant a, Instant b) {
    return a.isAfter(b) ? a : b;
  }

  private static Instant earlier(Instant a, Instant b) {
    return a.isBefore(b) ? a : b;
  }

  private static Instant ceilToSeconds(Instant instant) {
    Instant seconds = instant.truncatedTo(ChronoUnit.SECONDS);
    return seconds.equals(instant) ? seconds : seconds.plusSeconds(1);
  }
}
