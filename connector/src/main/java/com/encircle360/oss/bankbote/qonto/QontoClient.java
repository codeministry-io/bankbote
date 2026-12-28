package com.encircle360.oss.bankbote.qonto;

import com.encircle360.oss.bankbote.net.Failures;
import com.encircle360.oss.bankbote.qonto.QontoException.Kind;
import com.encircle360.oss.bankbote.secret.Secret;
import java.io.IOException;
import java.io.InputStream;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.nio.charset.StandardCharsets;
import java.time.Duration;
import java.time.Instant;
import java.time.temporal.ChronoUnit;
import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.Deque;
import java.util.List;
import javax.net.ssl.SSLContext;
import tools.jackson.core.JacksonException;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

/**
 * A client of Qonto's Business API for one organization, with the API key of that organization: its
 * bank accounts and their transactions.
 *
 * <p>Every request goes to an address built from the configured base URL and a fixed path, over
 * {@code https} only, and redirects are never followed, so the login and the secret key reach no
 * other host. Requests go one after another.
 */
public final class QontoClient {

  /** Qonto's production host, per "Base URLs &amp; environments" of the Business API. */
  public static final URI PRODUCTION = URI.create("https://thirdparty.qonto.com");

  /** The largest {@code per_page} of {@code GET /v2/transactions}. */
  static final int PER_PAGE = 100;

  /** {@code page} times {@code per_page} may not exceed this; Qonto answers HTTP 422 beyond. */
  static final int SEARCH_LIMIT = 10_000;

  /** A range this short whose count still reaches {@link #SEARCH_LIMIT} ends the reading. */
  static final Duration SHORTEST_PIECE = Duration.ofMinutes(1);

  /**
   * Queried beyond each end of a range, because the documentation does not say whether the bounds
   * of a date filter belong to it; what lies outside the range is dropped here.
   */
  static final Duration MARGIN = Duration.ofSeconds(1);

  /** The first wait after HTTP 429, doubled with every further one of the same request. */
  static final Duration FIRST_BACKOFF = Duration.ofSeconds(1);

  /** The largest answer read; 100 transactions fit many times over. */
  static final int DEFAULT_MAX_BYTES = 16 * 1024 * 1024;

  /**
   * Named in every request: Qonto documents that it refuses the default name of some HTTP clients
   * with HTTP 403.
   */
  static final String USER_AGENT = "bankbote-connector";

  private static final String ORGANIZATION = "v2/organization";
  private static final String TRANSACTIONS = "v2/transactions";
  private static final String SEARCH_LIMIT_REACHED = " search_limit_reached";
  private static final JsonMapper JSON = JsonMapper.builder().build();

  /** Waits for the time a retry needs; replaced in tests. */
  @FunctionalInterface
  interface Sleeper {
    void sleep(Duration duration) throws InterruptedException;
  }

  private record Answer(int status, byte[] body) {}

  /** The wait for HTTP 429 and 503 that is left for one call. */
  private static final class Budget {
    private Duration left;

    Budget(Duration left) {
      this.left = left;
    }
  }

  private final String organization;
  private final URI base;
  private final String authorization;
  private final HttpClient http;
  private final Duration requestTimeout;
  private final Duration rateLimitWait;
  private final Sleeper sleeper;
  private final int maxBytes;

  /**
   * @param organization the configured name of the organization, for messages
   * @param url {@link #PRODUCTION} or another bare {@code https} address
   * @param login the login of the organization's API key
   * @param secretKey its secret key
   * @param tls the TLS context, with host name verification; the system's authorities for Qonto
   * @param connectTimeout the limit for a connection
   * @param requestTimeout the limit for one answer
   * @param rateLimitWait the longest time one call waits in total for HTTP 429 and 503
   */
  public QontoClient(
      String organization,
      URI url,
      Secret login,
      Secret secretKey,
      SSLContext tls,
      Duration connectTimeout,
      Duration requestTimeout,
      Duration rateLimitWait) {
    this(
        organization,
        url,
        login,
        secretKey,
        tls,
        connectTimeout,
        requestTimeout,
        rateLimitWait,
        Thread::sleep,
        DEFAULT_MAX_BYTES);
  }

  QontoClient(
      String organization,
      URI url,
      Secret login,
      Secret secretKey,
      SSLContext tls,
      Duration connectTimeout,
      Duration requestTimeout,
      Duration rateLimitWait,
      Sleeper sleeper,
      int maxBytes) {
    this.organization = organization;
    this.base = base(url);
    this.authorization = login.reveal() + ":" + secretKey.reveal();
    this.http =
        HttpClient.newBuilder()
            .sslContext(tls)
            .connectTimeout(connectTimeout)
            .followRedirects(HttpClient.Redirect.NEVER)
            .build();
    this.requestTimeout = requestTimeout;
    this.rateLimitWait = rateLimitWait;
    this.sleeper = sleeper;
    this.maxBytes = maxBytes;
  }

  private static URI base(URI url) {
    if (url == null || !"https".equalsIgnoreCase(url.getScheme())) {
      throw new IllegalArgumentException("the Qonto address must use https");
    }
    String path = url.getRawPath();
    if (url.getHost() == null
        || url.getRawUserInfo() != null
        || url.getRawQuery() != null
        || url.getRawFragment() != null
        || !(path.isEmpty() || path.equals("/"))) {
      throw new IllegalArgumentException(
          "the Qonto address must be a host without user, path, query or fragment");
    }
    return URI.create("https://" + url.getRawAuthority() + "/");
  }

  /** Whether an address is Qonto's production host. */
  public static boolean isQontoHost(URI url) {
    return url != null
        && "https".equalsIgnoreCase(url.getScheme())
        && url.getPort() == -1
        && PRODUCTION.getHost().equalsIgnoreCase(url.getHost());
  }

  /** The configured name of the organization. */
  public String organization() {
    return organization;
  }

  /** The bank accounts of the organization, external ones only when Qonto lists them unasked. */
  public synchronized List<QontoAccount> accounts() throws QontoException {
    JsonNode answer = get(ORGANIZATION, new Budget(rateLimitWait));
    try {
      return QontoValues.accounts(answer);
    } catch (IllegalArgumentException e) {
      throw invalid(e.getMessage());
    }
  }

  /**
   * The completed transactions of a bank account whose {@code settled_at} lies in {@code [from,
   * to)}, oldest first.
   *
   * <p>The range is asked for one second beyond each end and paged through with 100 transactions
   * per page; a range whose count reaches the 10,000 transactions Qonto lists is halved, down to
   * one minute. Rows settled outside the range are counted, not returned; a row whose {@code
   * settled_at} cannot be read is returned, for the caller to refuse.
   *
   * @param accountId the {@code id} of the bank account, a UUID
   */
  public synchronized QontoRows settled(String accountId, Instant from, Instant to)
      throws QontoException {
    requireRange(accountId, from, to);
    Budget budget = new Budget(rateLimitWait);
    Deque<Instant[]> pieces = new ArrayDeque<>();
    pieces.add(new Instant[] {from, to});
    List<JsonNode> rows = new ArrayList<>();
    int outside = 0;
    int read = 0;
    while (!pieces.isEmpty()) {
      Instant[] piece = pieces.removeFirst();
      List<JsonNode> listed;
      try {
        listed = list(accountId, "settled_at", piece[0], piece[1], budget, QontoValues.COMPLETED);
      } catch (QontoException e) {
        Duration length = Duration.between(piece[0], piece[1]);
        if (e.kind() != Kind.RESULT_TOO_LARGE || length.compareTo(SHORTEST_PIECE) <= 0) {
          throw e;
        }
        Instant middle = piece[0].plus(length.dividedBy(2)).truncatedTo(ChronoUnit.MILLIS);
        pieces.addFirst(new Instant[] {middle, piece[1]});
        pieces.addFirst(new Instant[] {piece[0], middle});
        continue;
      }
      read++;
      for (JsonNode row : listed) {
        Instant settledAt;
        try {
          settledAt = QontoValues.instant(row.get("settled_at"), "settled_at");
        } catch (IllegalArgumentException e) {
          rows.add(row);
          continue;
        }
        if (settledAt.isBefore(piece[0]) || !settledAt.isBefore(piece[1])) {
          outside++;
        } else {
          rows.add(row);
        }
      }
    }
    return new QontoRows(rows, outside, read);
  }

  /**
   * The pending, declined and reversed transactions of a bank account that Qonto last updated in
   * {@code [from, to]}; none of them has a {@code settled_at}, so the range of {@link #settled}
   * does not find them. They are for counting only, and a count that reaches the 10,000 Qonto lists
   * fails the reading.
   *
   * @param accountId the {@code id} of the bank account, a UUID
   */
  public synchronized List<JsonNode> unsettled(String accountId, Instant from, Instant to)
      throws QontoException {
    requireRange(accountId, from, to);
    return list(
        accountId,
        "updated_at",
        from,
        to,
        new Budget(rateLimitWait),
        QontoValues.PENDING,
        QontoValues.DECLINED,
        QontoValues.REVERSED);
  }

  private static void requireRange(String accountId, Instant from, Instant to) {
    if (accountId == null || !QontoValues.UUID.matcher(accountId).matches()) {
      throw new IllegalArgumentException("the id of the bank account is not a UUID");
    }
    if (from == null || to == null || !from.isBefore(to)) {
      throw new IllegalArgumentException("the range must begin before it ends");
    }
  }

  /**
   * Every page of the transactions with one of the statuses whose {@code field} lies between {@code
   * from} and {@code to}, each a {@link #MARGIN} wider, sorted by that field with the oldest first.
   * Fails closed when the list changes while it is read: every page must count the same
   * transactions in total, and the pages together must hold as many.
   */
  private List<JsonNode> list(
      String accountId, String field, Instant from, Instant to, Budget budget, String... statuses)
      throws QontoException {
    StringBuilder query = new StringBuilder("bank_account_id=").append(accountId);
    for (String status : statuses) {
      query.append("&status%5B%5D=").append(status);
    }
    query
        .append('&')
        .append(field)
        .append("_from=")
        .append(from.minus(MARGIN).truncatedTo(ChronoUnit.MILLIS))
        .append('&')
        .append(field)
        .append("_to=")
        .append(to.plus(MARGIN).truncatedTo(ChronoUnit.MILLIS))
        .append("&sort_by=")
        .append(field)
        .append(":asc&per_page=")
        .append(PER_PAGE)
        .append("&page=");
    List<JsonNode> rows = new ArrayList<>();
    int count = -1;
    int pages;
    int page = 1;
    do {
      JsonNode answer = get(TRANSACTIONS + "?" + query + page, budget);
      JsonNode totalCount = answer.path("meta").path("total_count");
      JsonNode totalPages = answer.path("meta").path("total_pages");
      if (!wholeNumber(totalCount) || !wholeNumber(totalPages)) {
        throw invalid("without a readable total_count and total_pages");
      }
      // Qonto does not document whether total_count stops at the limit for a larger result, so a
      // count that reaches the limit may hide more transactions than it says.
      if (totalCount.intValue() >= SEARCH_LIMIT
          || totalPages.intValue() >= SEARCH_LIMIT / PER_PAGE) {
        throw tooLarge(0);
      }
      if (count >= 0 && count != totalCount.intValue()) {
        throw invalid("with a list of transactions that changed while it was read");
      }
      count = totalCount.intValue();
      pages = totalPages.intValue();
      JsonNode transactions = answer.path("transactions");
      if (!transactions.isArray()) {
        throw invalid("with transactions that are no list");
      }
      if (transactions.size() > PER_PAGE) {
        throw invalid("with more transactions than a page holds");
      }
      transactions.forEach(rows::add);
      page++;
    } while (page <= pages);
    if (rows.size() != count) {
      throw invalid("with another number of transactions than it counts");
    }
    return rows;
  }

  private static boolean wholeNumber(JsonNode node) {
    return node.isIntegralNumber() && node.canConvertToInt() && node.intValue() >= 0;
  }

  private JsonNode get(String pathAndQuery, Budget budget) throws QontoException {
    Answer answer =
        exchange(
            HttpRequest.newBuilder(base.resolve(pathAndQuery))
                .timeout(requestTimeout)
                .header("Authorization", authorization)
                .header("Accept", "application/json")
                .header("User-Agent", USER_AGENT)
                .GET()
                .build(),
            budget);
    int status = answer.status();
    if (status == 200) {
      return object(answer);
    }
    if (status == 401) {
      throw new QontoException(
          Kind.AUTHENTICATION, prefix() + " refused the login and secret key (HTTP 401)", status);
    }
    if (status == 403) {
      throw new QontoException(
          Kind.AUTHENTICATION, prefix() + " refused the request (HTTP 403)", status);
    }
    String code = QontoValues.errorCode(answer.body());
    if (status == 422 && code.equals(SEARCH_LIMIT_REACHED)) {
      throw tooLarge(status);
    }
    String text = prefix() + " answered HTTP " + status + code;
    if (status / 100 == 3) {
      throw new QontoException(
          Kind.UNAVAILABLE, text + ", a redirect, which Bankbote does not follow", status);
    }
    throw new QontoException(status / 100 == 4 ? Kind.REFUSED : Kind.UNAVAILABLE, text, status);
  }

  /**
   * Sends a request and waits when Qonto asks for it, within the budget of the call: after HTTP
   * 429, which carries no {@code Retry-After}, one second and then twice as long each time; after
   * HTTP 503 the seconds of its {@code Retry-After}, at least one. An HTTP 503 without a readable
   * {@code Retry-After} is an answer like any other.
   */
  private Answer exchange(HttpRequest request, Budget budget) throws QontoException {
    Duration backoff = FIRST_BACKOFF;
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
      int status = response.statusCode();
      Duration wait;
      if (status == 429) {
        wait = backoff;
        backoff = backoff.multipliedBy(2);
      } else {
        wait =
            status == 503
                ? QontoValues.retryAfter(response.headers().firstValue("Retry-After").orElse(null))
                : null;
        if (wait == null) {
          return new Answer(status, body);
        }
        wait = wait.compareTo(FIRST_BACKOFF) < 0 ? FIRST_BACKOFF : wait;
      }
      if (wait.compareTo(budget.left) > 0) {
        throw status == 429
            ? new QontoException(
                Kind.RATE_LIMITED,
                prefix() + " limits the rate of requests (HTTP 429) for longer than Bankbote waits",
                status)
            : new QontoException(
                Kind.UNAVAILABLE,
                prefix() + " is unavailable (HTTP 503) for longer than Bankbote waits",
                status);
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

  private JsonNode object(Answer answer) throws QontoException {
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
    return "Qonto for organization " + organization;
  }

  /**
   * More transactions than Qonto lists: a count of a page that reaches the limit, or HTTP 422
   * {@code search_limit_reached} for a page beyond the limit.
   */
  private QontoException tooLarge(int status) {
    return new QontoException(
        Kind.RESULT_TOO_LARGE,
        prefix()
            + " holds more than the "
            + SEARCH_LIMIT
            + " transactions it lists, even in the shortest range Bankbote asks for",
        status);
  }

  private QontoException invalid(String what) {
    return new QontoException(Kind.INVALID_ANSWER, prefix() + " answered " + what);
  }

  private QontoException unreachable(IOException e) {
    return new QontoException(
        Kind.UNAVAILABLE, prefix() + " cannot be reached: " + Failures.describe(e));
  }

  private QontoException interrupted() {
    return new QontoException(Kind.UNAVAILABLE, "interrupted while waiting for " + prefix());
  }
}
