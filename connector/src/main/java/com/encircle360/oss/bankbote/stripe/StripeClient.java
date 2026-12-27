package com.encircle360.oss.bankbote.stripe;

import com.encircle360.oss.bankbote.net.Failures;
import com.encircle360.oss.bankbote.secret.Secret;
import com.encircle360.oss.bankbote.stripe.StripeException.Kind;
import java.io.IOException;
import java.io.InputStream;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.nio.charset.StandardCharsets;
import java.time.Duration;
import java.time.Instant;
import java.util.ArrayList;
import java.util.Base64;
import java.util.HashSet;
import java.util.List;
import java.util.Set;
import java.util.regex.Pattern;
import javax.net.ssl.SSLContext;
import tools.jackson.core.JacksonException;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;
import tools.jackson.databind.node.MissingNode;

/**
 * A client of Stripe's API for one account: the account the key belongs to and its balance
 * transactions, read with a key from a file.
 *
 * <p>Every request is a {@code GET} to an address built from the configured base URL and a fixed
 * path, over {@code https} only, and redirects are never followed, so the key reaches no other
 * host. Requests go one after another, each with the version of the API this client was written
 * for. The client reads nothing from the key, not even its prefix; whether the key is one of live
 * mode it learns from Stripe's answer, and it reads only from the mode the configuration expects:
 * live mode, or with {@code testMode} test mode, in which a key of a sandbox reads the sandbox.
 */
public final class StripeClient {

  /** Stripe's host, per "Authentication" of the API reference. */
  public static final URI LIVE = URI.create("https://api.stripe.com");

  /** The version of the API every request names, so the default of the account decides nothing. */
  public static final String VERSION = "2026-12-16.endive";

  /** The largest {@code limit} of a list. */
  static final int PAGE_SIZE = 100;

  /** The largest answer read; 100 balance transactions with their objects fit many times over. */
  static final int DEFAULT_MAX_BYTES = 32 * 1024 * 1024;

  /** The most pages one reading asks for, 100,000 balance transactions. */
  static final int MAX_PAGES = 1_000;

  private static final String ACCOUNT = "v1/account";
  private static final String BALANCE = "v1/balance";
  private static final String TRANSACTIONS = "v1/balance_transactions";
  private static final Pattern ACCOUNT_ID = Pattern.compile("acct_[A-Za-z0-9]{1,19}");
  private static final Pattern REQUEST_ID = Pattern.compile("req_[A-Za-z0-9]{1,64}");
  private static final Pattern SECONDS = Pattern.compile("[0-9]{1,6}");
  private static final JsonMapper JSON = JsonMapper.builder().build();

  /** Waits before the next attempt; replaced in tests. */
  @FunctionalInterface
  interface Sleeper {
    void sleep(Duration duration) throws InterruptedException;
  }

  private record Answer(int status, byte[] body, String requestId) {}

  private final String accountId;
  private final String masked;
  private final URI base;
  private final String authorization;
  private final HttpClient http;
  private final Duration requestTimeout;
  private final Duration rateLimitWait;
  private final boolean sourceDetails;
  private final boolean testMode;
  private final Sleeper sleeper;
  private final int maxBytes;
  private final int maxPages;

  /** A client that expects a key of live mode. */
  public StripeClient(
      String accountId,
      URI url,
      Secret apiKey,
      SSLContext tls,
      Duration connectTimeout,
      Duration requestTimeout,
      Duration rateLimitWait,
      boolean sourceDetails) {
    this(
        accountId,
        url,
        apiKey,
        tls,
        connectTimeout,
        requestTimeout,
        rateLimitWait,
        sourceDetails,
        false);
  }

  /**
   * @param accountId the id of the Stripe account, {@code acct_} and up to 19 letters and digits
   * @param url {@link #LIVE} or another bare {@code https} address
   * @param apiKey the key, a restricted one with the permissions to read the balance and the
   *     account it belongs to
   * @param tls the TLS context, with host name verification; the system's authorities for Stripe
   * @param connectTimeout the limit for a connection
   * @param requestTimeout the limit for one answer
   * @param rateLimitWait the longest time one call waits in total for HTTP 429
   * @param sourceDetails whether Stripe is asked to expand the object behind every balance
   *     transaction, which needs the permission to read every kind of object that occurs
   * @param testMode whether the key is expected to be one of test mode or a sandbox instead of one
   *     of live mode
   */
  public StripeClient(
      String accountId,
      URI url,
      Secret apiKey,
      SSLContext tls,
      Duration connectTimeout,
      Duration requestTimeout,
      Duration rateLimitWait,
      boolean sourceDetails,
      boolean testMode) {
    this(
        accountId,
        url,
        apiKey,
        tls,
        connectTimeout,
        requestTimeout,
        rateLimitWait,
        sourceDetails,
        testMode,
        Thread::sleep,
        DEFAULT_MAX_BYTES,
        MAX_PAGES);
  }

  StripeClient(
      String accountId,
      URI url,
      Secret apiKey,
      SSLContext tls,
      Duration connectTimeout,
      Duration requestTimeout,
      Duration rateLimitWait,
      boolean sourceDetails,
      Sleeper sleeper,
      int maxBytes) {
    this(
        accountId,
        url,
        apiKey,
        tls,
        connectTimeout,
        requestTimeout,
        rateLimitWait,
        sourceDetails,
        false,
        sleeper,
        maxBytes,
        MAX_PAGES);
  }

  StripeClient(
      String accountId,
      URI url,
      Secret apiKey,
      SSLContext tls,
      Duration connectTimeout,
      Duration requestTimeout,
      Duration rateLimitWait,
      boolean sourceDetails,
      boolean testMode,
      Sleeper sleeper,
      int maxBytes,
      int maxPages) {
    if (!validAccountId(accountId)) {
      throw new IllegalArgumentException("the account id is not a Stripe account id");
    }
    this.accountId = accountId;
    this.masked = mask(accountId);
    this.base = base(url);
    this.authorization =
        "Basic "
            + Base64.getEncoder()
                .encodeToString((apiKey.reveal() + ":").getBytes(StandardCharsets.UTF_8));
    this.http =
        HttpClient.newBuilder()
            .sslContext(tls)
            .connectTimeout(connectTimeout)
            .followRedirects(HttpClient.Redirect.NEVER)
            .build();
    this.requestTimeout = requestTimeout;
    this.rateLimitWait = rateLimitWait;
    this.sourceDetails = sourceDetails;
    this.testMode = testMode;
    this.sleeper = sleeper;
    this.maxBytes = maxBytes;
    this.maxPages = maxPages;
  }

  private static URI base(URI url) {
    if (url == null || !"https".equalsIgnoreCase(url.getScheme())) {
      throw new IllegalArgumentException("the Stripe address must use https");
    }
    String path = url.getRawPath();
    if (url.getHost() == null
        || url.getRawUserInfo() != null
        || url.getRawQuery() != null
        || url.getRawFragment() != null
        || !(path.isEmpty() || path.equals("/"))) {
      throw new IllegalArgumentException(
          "the Stripe address must be a host without user, path, query or fragment");
    }
    return URI.create("https://" + url.getRawAuthority() + "/");
  }

  /** Whether an address is Stripe's host. */
  public static boolean isStripeHost(URI url) {
    return url != null
        && "https".equalsIgnoreCase(url.getScheme())
        && url.getPort() == -1
        && LIVE.getHost().equalsIgnoreCase(url.getHost());
  }

  /** Whether a text is the id of a Stripe account that fits an account number of Bankbote. */
  public static boolean validAccountId(String accountId) {
    return accountId != null && ACCOUNT_ID.matcher(accountId).matches();
  }

  /**
   * An account id as logs may show it: the first and last two characters after {@code acct_} when
   * at least eight follow it, as an account number shows its number, otherwise only an ellipsis.
   */
  public static String mask(String accountId) {
    String id = accountId == null || accountId.length() < 13 ? "" : accountId.substring(5);
    return id.isEmpty() ? "…" : id.substring(0, 2) + "…" + id.substring(id.length() - 2);
  }

  /** The configured account id, masked. */
  public String maskedAccountId() {
    return masked;
  }

  /**
   * Checks that the key belongs to the configured account and then that it is of the configured
   * mode; fails closed otherwise, and also when Stripe does not say whose key it is or of which
   * mode, so a swapped key file never delivers one company's Stripe account into another's ERPNext
   * and a key of test mode never delivers test data as bank transactions. Of the balance, only
   * {@code livemode} is read; its amounts are neither kept nor shown.
   */
  public synchronized void verifyAccount() throws StripeException {
    Duration[] budget = {rateLimitWait};
    JsonNode account = get(ACCOUNT, "", budget);
    JsonNode id = account.path("id");
    if (!id.isString() || !validAccountId(id.stringValue())) {
      throw invalid("to " + ACCOUNT + " without the id of an account");
    }
    if (!accountId.equals(id.stringValue())) {
      throw new StripeException(
          Kind.WRONG_ACCOUNT,
          prefix()
              + " answered for another account than the configured one;"
              + " the API key belongs to another Stripe account");
    }
    JsonNode livemode = get(BALANCE, "", budget).path("livemode");
    if (!livemode.isBoolean()) {
      throw invalid("to " + BALANCE + " without livemode as true or false");
    }
    if (livemode.booleanValue() == testMode) {
      throw new StripeException(
          Kind.WRONG_MODE,
          testMode
              ? prefix()
                  + " answered in live mode, while the configuration expects test mode;"
                  + " the API key is one of live mode"
              : prefix()
                  + " answered in test mode, while the configuration expects live mode;"
                  + " the API key is one of test mode or of a sandbox");
    }
  }

  /**
   * The balance transactions of the payments balance created in {@code [from, to)}, page by page
   * with 100 per page, at most 1,000 pages: a range that holds more is refused as a whole, never
   * returned in part. Stripe filters by {@code created}; what it returns outside the range all the
   * same is counted, not returned, and so is what moves another balance.
   */
  public synchronized StripeReading transactions(Instant from, Instant to) throws StripeException {
    if (from == null || to == null || !from.isBefore(to)) {
      throw new IllegalArgumentException("the range must begin before it ends");
    }
    Duration[] budget = {rateLimitWait};
    String query =
        "limit="
            + PAGE_SIZE
            + "&created%5Bgte%5D="
            + from.getEpochSecond()
            + "&created%5Blt%5D="
            + ceilToSeconds(to)
            + (sourceDetails ? "&expand%5B%5D=data.source" : "");
    List<StripeEntry> entries = new ArrayList<>();
    List<String> unreadable = new ArrayList<>();
    Set<String> seen = new HashSet<>();
    Set<String> cursors = new HashSet<>();
    int outside = 0;
    int otherBalances = 0;
    String cursor = "";
    int pages = 0;
    boolean more;
    do {
      JsonNode answer =
          get(TRANSACTIONS, cursor.isEmpty() ? query : query + "&starting_after=" + cursor, budget);
      JsonNode data = answer.path("data");
      JsonNode hasMore = answer.path("has_more");
      if (!data.isArray() || !hasMore.isBoolean() || data.size() > PAGE_SIZE) {
        throw invalid("to " + TRANSACTIONS + " with something other than a page of a list");
      }
      more = hasMore.booleanValue();
      pages++;
      if (more && pages >= maxPages) {
        throw invalid(
            "to "
                + TRANSACTIONS
                + " with more balance transactions than Bankbote reads in one run");
      }
      if (more) {
        JsonNode id = data.path(data.size() - 1).path("id");
        String last = id.isString() ? id.stringValue() : "";
        if (!StripeValues.ID.matcher(last).matches() || !cursors.add(last)) {
          throw invalid("to " + TRANSACTIONS + " with a page that does not lead to the next one");
        }
        cursor = last;
      }
      for (JsonNode row : data) {
        try {
          Instant created = StripeValues.created(row);
          if (created.isBefore(from) || !created.isBefore(to)) {
            outside++;
          } else if (!StripeValues.payments(row)) {
            otherBalances++;
          } else {
            StripeEntry entry = StripeValues.entry(row);
            if (seen.add(entry.id())) {
              entries.add(entry);
            }
          }
        } catch (IllegalArgumentException e) {
          unreadable.add(e.getMessage());
        }
      }
    } while (more);
    return new StripeReading(entries, unreadable, outside, otherBalances);
  }

  private static long ceilToSeconds(Instant instant) {
    return instant.getNano() == 0 ? instant.getEpochSecond() : instant.getEpochSecond() + 1;
  }

  private JsonNode get(String path, String query, Duration[] budget) throws StripeException {
    URI uri = base.resolve(query.isEmpty() ? path : path + "?" + query);
    Answer answer =
        exchange(
            HttpRequest.newBuilder(uri)
                .timeout(requestTimeout)
                .header("Authorization", authorization)
                .header("Accept", "application/json")
                .header("Stripe-Version", VERSION)
                .GET()
                .build(),
            path,
            budget);
    if (answer.status() != 200) {
      throw failure(answer, path);
    }
    try {
      JsonNode node = JSON.readTree(new String(answer.body(), StandardCharsets.UTF_8));
      if (node.isObject()) {
        return node;
      }
    } catch (JacksonException e) {
      // falls through to the refusal below
    }
    throw invalid("to " + path + " with something other than a JSON object");
  }

  /**
   * Sends a request and, on HTTP 429, sends it again: after the time of {@code Retry-After} when
   * Stripe names one in seconds, otherwise after one second, then two, then four, as long as the
   * budget of the call lasts.
   */
  private Answer exchange(HttpRequest request, String path, Duration[] budget)
      throws StripeException {
    Duration backoff = Duration.ofSeconds(1);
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
        throw invalid("to " + path + " with more than " + maxBytes + " bytes");
      }
      if (response.statusCode() != 429) {
        return new Answer(
            response.statusCode(), body, response.headers().firstValue("Request-Id").orElse(""));
      }
      String named = response.headers().firstValue("Retry-After").orElse("");
      Duration wait =
          SECONDS.matcher(named).matches()
              ? Duration.ofSeconds(Math.max(1, Long.parseLong(named)))
              : backoff;
      if (wait.compareTo(budget[0]) > 0) {
        throw new StripeException(
            Kind.RATE_LIMITED,
            prefix() + " limits the rate of requests (HTTP 429) for longer than Bankbote waits",
            429);
      }
      budget[0] = budget[0].minus(wait);
      backoff = backoff.multipliedBy(2);
      try {
        sleeper.sleep(wait);
      } catch (InterruptedException e) {
        Thread.currentThread().interrupt();
        throw interrupted();
      }
    }
  }

  private StripeException failure(Answer answer, String path) {
    int status = answer.status();
    JsonNode error = lenient(answer).path("error");
    String text =
        prefix()
            + " answered HTTP "
            + status
            + name(error.path("type"))
            + name(error.path("code"))
            + " to "
            + path
            + (REQUEST_ID.matcher(answer.requestId()).matches()
                ? ", request " + answer.requestId()
                : "");
    if (status == 401) {
      return new StripeException(Kind.AUTHENTICATION, text + "; Stripe refuses the API key", 401);
    }
    if (status == 403) {
      return new StripeException(
          Kind.NOT_PERMITTED, text + "; the API key lacks the permission to read this", 403);
    }
    if (status / 100 == 3) {
      return new StripeException(
          Kind.UNAVAILABLE, text + ", a redirect, which Bankbote does not follow", status);
    }
    return new StripeException(status / 100 == 4 ? Kind.REFUSED : Kind.UNAVAILABLE, text, status);
  }

  /** A name of Stripe's error with a leading space; empty when it is none. */
  private static String name(JsonNode value) {
    return value.isString() && StripeValues.NAME.matcher(value.stringValue()).matches()
        ? " " + value.stringValue()
        : "";
  }

  private static JsonNode lenient(Answer answer) {
    try {
      return JSON.readTree(new String(answer.body(), StandardCharsets.UTF_8));
    } catch (JacksonException e) {
      return MissingNode.getInstance();
    }
  }

  private String prefix() {
    return "Stripe for account " + masked;
  }

  private StripeException invalid(String what) {
    return new StripeException(Kind.INVALID_ANSWER, prefix() + " answered " + what);
  }

  private StripeException unreachable(IOException e) {
    return new StripeException(
        Kind.UNAVAILABLE, prefix() + " cannot be reached: " + Failures.describe(e));
  }

  private StripeException interrupted() {
    return new StripeException(Kind.UNAVAILABLE, "interrupted while waiting for " + prefix());
  }
}
