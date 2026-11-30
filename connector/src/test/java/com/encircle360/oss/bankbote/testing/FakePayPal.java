package com.encircle360.oss.bankbote.testing;

import com.encircle360.oss.bankbote.testing.FakeHttpServer.Request;
import com.encircle360.oss.bankbote.testing.FakeHttpServer.Response;
import java.net.URLDecoder;
import java.nio.charset.StandardCharsets;
import java.nio.file.Path;
import java.time.Clock;
import java.time.Duration;
import java.time.Instant;
import java.time.OffsetDateTime;
import java.time.ZoneOffset;
import java.time.format.DateTimeParseException;
import java.util.ArrayList;
import java.util.Base64;
import java.util.Comparator;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.ConcurrentLinkedQueue;
import java.util.concurrent.CopyOnWriteArrayList;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.regex.Pattern;
import tools.jackson.databind.json.JsonMapper;

/**
 * PayPal's reporting API as far as Bankbote reads it, over HTTPS with its own certificate for
 * {@code 127.0.0.1}. Every answer follows the field names and nesting of PayPal's documents:
 *
 * <ul>
 *   <li>{@code POST /v1/oauth2/token}: HTTP Basic with client id and secret, the form {@code
 *       grant_type=client_credentials}, the answer with {@code scope}, {@code access_token}, {@code
 *       token_type}, {@code app_id}, {@code expires_in} and {@code nonce} ("Authentication" of the
 *       REST documentation, sample response); refusals as identity errors {@code error} and {@code
 *       error_description} ("Responses", authorization errors and their example).
 *   <li>{@code GET /v1/reporting/transactions}: the parameters and {@code search_response} of the
 *       Transaction Search v1 OpenAPI document ({@code paths./v1/reporting/transactions}, {@code
 *       components.parameters}, {@code components.schemas.search_response}, {@code
 *       transaction_detail}, {@code transaction_info}, {@code payer_info}, {@code shipping_info},
 *       {@code cart_info}, {@code store_info}, {@code auction_info}, {@code money}); each part
 *       other than {@code transaction_info} only when {@code fields} names it or is {@code all}
 *       ({@code components.parameters.fields}, default {@code transaction_info}); {@code
 *       transaction_details} is left out when a page is empty, as the list has {@code minItems: 1};
 *       {@code RESULTSET_TOO_LARGE} with the message of {@code x-errors}.
 *   <li>{@code GET /v1/reporting/balances}: {@code balances_response} and {@code balance_detail} of
 *       the same document.
 *   <li>REST errors with {@code name}, {@code message}, {@code debug_id} and {@code details} as
 *       {@code error_400}, {@code error_401} and {@code error_403} of the document; HTTP 429 {@code
 *       RATE_LIMIT_REACHED} ("Responses", HTTP 4XX status codes).
 * </ul>
 *
 * <p>It refuses what a real PayPal is documented to refuse: a range over 31 days, a page size
 * outside 1 to 500, a page below 1, times that are no RFC 3339 date and time, a start older than
 * three years, a missing, unknown or expired token, a token without the scope of the endpoint, and
 * a token request with another grant type or other credentials. A token without the scope of the
 * balances gets HTTP 403 {@code NOT_AUTHORIZED} from the balances, as documented, or, with {@link
 * #balancesWithoutScope}, the balances, as observed in one real account. Which date the range
 * filters on is not documented; it filters on the initiation and, with {@link #filterOnUpdate}, on
 * the last update. Its answers are checked against the specification by hand; no schema validator
 * is used.
 */
public final class FakePayPal implements AutoCloseable {

  /** An invented merchant id that matches {@code account_id} of the specification. */
  public static final String MERCHANT = "AB2CDEFGH3JMN";

  public static final String SEARCH_SCOPE = "https://uri.paypal.com/services/reporting/search/read";
  public static final String BALANCES_SCOPE =
      "https://uri.paypal.com/services/reporting/balances/read";

  private static final JsonMapper JSON = JsonMapper.builder().build();
  private static final Pattern DATE_TIME =
      Pattern.compile(
          "[0-9]{4}-(0[1-9]|1[0-2])-(0[1-9]|[1-2][0-9]|3[0-1])[T,t]([0-1][0-9]|2[0-3]):[0-5][0-9]:([0-5][0-9]|60)([.][0-9]+)?([Zz]|[+-][0-9]{2}:[0-9]{2})");

  /** A record as {@code transaction_detail}, changeable while the test runs. */
  public static final class Row {
    private final Map<String, Object> info = new LinkedHashMap<>();
    private final Map<String, Object> payer = new LinkedHashMap<>();
    private final Map<String, Object> parts = new LinkedHashMap<>();
    private final Instant initiated;
    private volatile Instant updated;

    private Row(Instant initiated) {
      this.initiated = initiated;
      this.updated = initiated;
    }

    /** Sets a field of {@code transaction_info}; null removes it. */
    public synchronized Row info(String field, Object value) {
      if (value == null) {
        info.remove(field);
      } else {
        info.put(field, value);
      }
      return this;
    }

    /** Sets a field of {@code payer_info}; null removes it. */
    public synchronized Row payer(String field, Object value) {
      if (value == null) {
        payer.remove(field);
      } else {
        payer.put(field, value);
      }
      return this;
    }

    /**
     * Sets a part of {@code transaction_detail} other than {@code transaction_info} and {@code
     * payer_info}, such as {@code cart_info}, which the server sends only when {@code fields} asks
     * for it; null removes it.
     */
    public synchronized Row part(String name, Object value) {
      if (value == null) {
        parts.remove(name);
      } else {
        parts.put(name, value);
      }
      return this;
    }

    /** Sets {@code cart_info.item_details}, one map of fields per item. */
    public Row items(List<Map<String, Object>> items) {
      return part("cart_info", Map.of("item_details", items));
    }

    public Row status(String code) {
      return info("transaction_status", code);
    }

    public Row event(String code) {
      return info("transaction_event_code", code);
    }

    /** Sets {@code transaction_updated_date}, which {@link #filterOnUpdate} filters on. */
    public Row updated(String time) {
      this.updated = Instant.parse(time);
      return info("transaction_updated_date", time);
    }

    public Row fee(String value) {
      return fee(value, String.valueOf(money("transaction_amount").get("currency_code")));
    }

    public Row fee(String value, String currency) {
      return info("fee_amount", Map.of("currency_code", currency, "value", value));
    }

    @SuppressWarnings("unchecked")
    private synchronized Map<String, Object> money(String field) {
      return (Map<String, Object>) info.get(field);
    }

    /**
     * The initiation the server filters and sorts by, kept apart from the JSON field so that a test
     * can make that field unreadable.
     */
    Instant initiated() {
      return initiated;
    }

    Instant updatedOrInitiated() {
      return updated;
    }

    synchronized String id() {
      return String.valueOf(info.get("transaction_id"));
    }

    /** The record with the parts {@code fields} names; {@code all} names every part. */
    synchronized Map<String, Object> json(Set<String> fields) {
      Map<String, Object> detail = new LinkedHashMap<>();
      detail.put("transaction_info", new LinkedHashMap<>(info));
      if (asked(fields, "payer_info") && !payer.isEmpty()) {
        detail.put("payer_info", new LinkedHashMap<>(payer));
      }
      parts.forEach((name, value) -> {
        if (asked(fields, name)) {
          detail.put(name, value);
        }
      });
      return detail;
    }

    private static boolean asked(Set<String> fields, String part) {
      return fields.contains(part) || fields.contains("all");
    }
  }

  private final TestCertificate certificate;
  private final FakeHttpServer server;
  private final String clientId;
  private final String clientSecret;
  private final List<Row> rows = new CopyOnWriteArrayList<>();
  private final List<Map<String, Object>> balances = new CopyOnWriteArrayList<>();
  private final Map<Map<String, Object>, Instant> balanceSince = new java.util.IdentityHashMap<>();
  private final Map<String, Set<String>> tokens = new ConcurrentHashMap<>();
  private final ConcurrentLinkedQueue<String> rateLimits = new ConcurrentLinkedQueue<>();
  private final Map<Integer, Runnable> beforePage = new ConcurrentHashMap<>();
  private final AtomicInteger expireTokens = new AtomicInteger();
  private final List<java.util.Optional<String>> accountNumbers = new CopyOnWriteArrayList<>();
  private final AtomicInteger searchAnswers = new AtomicInteger();
  private volatile Clock clock = Clock.systemUTC();
  private volatile String accountId = MERCHANT;
  private volatile Set<String> scopes = Set.of(SEARCH_SCOPE, BALANCES_SCOPE);
  private volatile long tokenLifetime = 32400;
  private volatile int resultSetLimit = Integer.MAX_VALUE;
  private volatile boolean filterOnUpdate;
  private volatile String lastRefreshed;
  private volatile boolean balancesRefreshed = true;
  private volatile boolean balancesWithoutScope;

  public FakePayPal(Path dir, String clientId, String clientSecret) {
    this.certificate = TestCertificate.create(dir, "paypal");
    this.clientId = clientId;
    this.clientSecret = clientSecret;
    this.server = FakeHttpServer.https(certificate.serverContext()).handler(this::handle);
  }

  /** The certificate in PEM, for a TLS context that trusts it as an authority. */
  public Path certificate() {
    return certificate.pem();
  }

  public FakeHttpServer server() {
    return server;
  }

  /** The handler that answers as PayPal, for a test that puts another one in front. */
  public FakeHttpServer.Handler handlerForTests() {
    return this::handle;
  }

  /** The clock of the server: token lifetime, three years of history, {@code as_of_time}. */
  public FakePayPal clock(Clock newClock) {
    this.clock = newClock;
    return this;
  }

  /** The {@code account_id} the balances answer with. */
  public FakePayPal accountId(String id) {
    this.accountId = id;
    return this;
  }

  /**
   * The {@code account_number} of the search answers from now on, one value per answer in turn, the
   * last one repeating; null leaves the field out. Without this, it is the {@code account_id} of
   * the balances.
   */
  public FakePayPal accountNumbers(String... values) {
    accountNumbers.clear();
    searchAnswers.set(0);
    for (String value : values) {
      accountNumbers.add(java.util.Optional.ofNullable(value));
    }
    return this;
  }

  private String accountNumber() {
    if (accountNumbers.isEmpty()) {
      return accountId;
    }
    int answer = Math.min(searchAnswers.getAndIncrement(), accountNumbers.size() - 1);
    return accountNumbers.get(answer).orElse(null);
  }

  /** The scopes of every token issued from now on. */
  public FakePayPal scopes(String... granted) {
    this.scopes = Set.of(granted);
    return this;
  }

  /** {@code expires_in} of every token issued from now on. */
  public FakePayPal tokenLifetime(long seconds) {
    this.tokenLifetime = seconds;
    return this;
  }

  /** Answers {@code RESULTSET_TOO_LARGE} when a range holds more records than this. */
  public FakePayPal resultSetLimit(int limit) {
    this.resultSetLimit = limit;
    return this;
  }

  /** Filters {@code start_date} and {@code end_date} on the last update instead of initiation. */
  public FakePayPal filterOnUpdate() {
    this.filterOnUpdate = true;
    return this;
  }

  /** {@code last_refreshed_datetime} of the search answers. */
  public FakePayPal lastRefreshed(String time) {
    this.lastRefreshed = time;
    return this;
  }

  /** Leaves {@code last_refresh_time} out of the answers for the balances. */
  public FakePayPal withoutBalanceRefreshTime() {
    this.balancesRefreshed = false;
    return this;
  }

  /**
   * Answers the balances to a token whose {@code scope} lacks theirs, as one real business account
   * did for a live app with "Transaction search" on 2026-11-29.
   */
  public FakePayPal balancesWithoutScope() {
    this.balancesWithoutScope = true;
    return this;
  }

  /** The next request, whatever its path, is answered with HTTP 429 and this Retry-After. */
  public FakePayPal rateLimitOnce(String retryAfter) {
    rateLimits.add(retryAfter == null ? "" : retryAfter);
    return this;
  }

  /** The next request with a valid token finds it expired, as after a revocation. */
  public FakePayPal expireTokenOnce() {
    expireTokens.incrementAndGet();
    return this;
  }

  /** Runs before page {@code page} of a search is answered, to let records shift. */
  public FakePayPal beforePage(int page, Runnable action) {
    beforePage.put(page, action);
    return this;
  }

  /**
   * A record with an invented payer, as PayPal writes a received payment ({@code T0006}, status
   * {@code S}), initiated and last updated at {@code initiated}.
   */
  public Row transaction(String id, String initiated, String value, String currency) {
    Row row = new Row(Instant.parse(initiated));
    row.info("paypal_account_id", "PAYER" + id.substring(Math.max(0, id.length() - 8)))
        .info("transaction_id", id)
        .info("paypal_reference_id", "REF" + id)
        .info("paypal_reference_id_type", "TXN")
        .info("transaction_event_code", "T0006")
        .info("transaction_initiation_date", initiated)
        .info("transaction_updated_date", initiated)
        .info("transaction_amount", Map.of("currency_code", currency, "value", value))
        .info("transaction_status", "S")
        .info("transaction_subject", "Example order " + id)
        .info("transaction_note", "Example note " + id)
        .info("invoice_id", "INV-" + id)
        .info("custom_field", "custom-" + id)
        .payer("account_id", "PAYER" + id.substring(Math.max(0, id.length() - 8)))
        .payer("email_address", "buyer-" + id.toLowerCase() + "@example.com")
        .payer("payer_name", Map.of("given_name", "Erika", "surname", "Example-" + id));
    rows.add(row);
    return row;
  }

  /**
   * A hold for an open authorization as one real account showed it: {@code T1501}, status {@code
   * P}, a negative amount and no fee.
   */
  public Row hold(String id, String initiated, String value, String currency) {
    return transaction(id, initiated, value, currency).event("T1501").status("P");
  }

  /**
   * The release of {@code hold} as one real account showed it: {@code T1105}, status {@code S}, the
   * opposite amount in the same currency, and {@code paypal_reference_id} the id of the hold with
   * type {@code TXN}.
   */
  public Row release(String id, String initiated, Row hold) {
    Map<String, Object> amount = hold.money("transaction_amount");
    String value = String.valueOf(amount.get("value"));
    return transaction(
            id,
            initiated,
            value.startsWith("-") ? value.substring(1) : "-" + value,
            String.valueOf(amount.get("currency_code")))
        .event("T1105")
        .info("paypal_reference_id", hold.id())
        .info("paypal_reference_id_type", "TXN");
  }

  public FakePayPal remove(Row row) {
    rows.remove(row);
    return this;
  }

  /** A balance as {@code balance_detail}. */
  public FakePayPal balance(String currency, String total, String available, String withheld) {
    return balanceSince(Instant.MIN, currency, total, available, withheld);
  }

  /**
   * A balance as {@code balance_detail} from {@code since} on: an answer for {@code as_of_time}
   * carries per currency the balance of the latest such entry at or before that time, and leaves a
   * currency out that has none yet.
   */
  public FakePayPal balanceSince(
      Instant since, String currency, String total, String available, String withheld) {
    Map<String, Object> balance = new LinkedHashMap<>();
    synchronized (balanceSince) {
      balanceSince.put(balance, since);
    }
    balance.put("currency", currency);
    balance.put("primary", balances.isEmpty());
    balance.put("total_balance", Map.of("currency_code", currency, "value", total));
    balance.put("available_balance", Map.of("currency_code", currency, "value", available));
    balance.put("withheld_balance", Map.of("currency_code", currency, "value", withheld));
    balances.add(balance);
    return this;
  }

  private Response handle(Request request) {
    String retryAfter = rateLimits.poll();
    if (retryAfter != null) {
      Map<String, String> headers =
          retryAfter.isEmpty() ? Map.of() : Map.of("Retry-After", retryAfter);
      return new Response(
          429,
          "application/json",
          error("RATE_LIMIT_REACHED", "Too many requests. Blocked due to rate limiting.", null),
          headers);
    }
    String path = request.uri().getPath();
    if (path.equals("/v1/oauth2/token")) {
      return token(request);
    }
    if (path.equals("/v1/reporting/transactions") || path.equals("/v1/reporting/balances")) {
      if (!request.method().equals("GET")) {
        return Response.json(405, error("METHOD_NOT_SUPPORTED", "Method not supported.", null));
      }
      String authorization = request.header("Authorization");
      Set<String> granted =
          authorization != null && authorization.startsWith("Bearer ")
              ? tokens.get(authorization.substring(7))
              : null;
      if (granted == null || expireTokens.getAndUpdate(n -> Math.max(0, n - 1)) > 0) {
        if (granted != null) {
          tokens.remove(authorization.substring(7));
        }
        return Response.json(
            401,
            error(
                "AUTHENTICATION_FAILURE",
                "Authentication failed due to missing authorization header, or invalid"
                    + " authentication credentials.",
                null));
      }
      boolean search = path.endsWith("transactions");
      boolean permitted =
          search
              ? granted.contains(SEARCH_SCOPE)
              : granted.contains(BALANCES_SCOPE) || balancesWithoutScope;
      if (!permitted) {
        return Response.json(
            403,
            error("NOT_AUTHORIZED", "Authorization failed due to insufficient permissions.", null));
      }
      Map<String, String> query = query(request.uri().getRawQuery());
      return search ? search(query) : balances(query);
    }
    return Response.json(404, error("INVALID_RESOURCE_ID", "The resource was not found.", null));
  }

  private Response token(Request request) {
    if (!request.method().equals("POST")) {
      return Response.json(405, error("METHOD_NOT_SUPPORTED", "Method not supported.", null));
    }
    String expected =
        "Basic "
            + Base64.getEncoder()
                .encodeToString((clientId + ":" + clientSecret).getBytes(StandardCharsets.UTF_8));
    if (!expected.equals(request.header("Authorization"))) {
      return Response.json(
          401,
          "{\"error\":\"invalid_client\",\"error_description\":\"Client Authentication failed\"}");
    }
    String contentType = request.header("Content-Type");
    if (contentType == null
        || !contentType.startsWith("application/x-www-form-urlencoded")
        || !query(request.body()).getOrDefault("grant_type", "").equals("client_credentials")) {
      return Response.json(
          400,
          "{\"error\":\"unsupported_grant_type\",\"error_description\":\"Grant Type is NULL\"}");
    }
    String value = "A21AA" + UUID.randomUUID().toString().replace("-", "");
    Set<String> granted = scopes;
    tokens.put(value, granted);
    Map<String, Object> answer = new LinkedHashMap<>();
    answer.put("scope", String.join(" ", granted));
    answer.put("access_token", value);
    answer.put("token_type", "Bearer");
    answer.put("app_id", "APP-80W284485P519543T");
    answer.put("expires_in", tokenLifetime);
    answer.put("nonce", clock.instant() + "nonce");
    return Response.json(200, JSON.writeValueAsString(answer));
  }

  private Response search(Map<String, String> query) {
    Instant start;
    Instant end;
    try {
      start = time(query.get("start_date"));
      end = time(query.get("end_date"));
    } catch (IllegalArgumentException e) {
      return invalid("start_date", "INVALID_PARAMETER_SYNTAX");
    }
    if (Duration.between(start, end).compareTo(Duration.ofDays(31)) > 0 || end.isBefore(start)) {
      return invalid("end_date", "INVALID_DATE_RANGE");
    }
    if (start.isBefore(clock.instant().atOffset(ZoneOffset.UTC).minusYears(3).toInstant())) {
      return invalid("start_date", "INVALID_START_DATE");
    }
    int pageSize;
    int page;
    try {
      pageSize = Integer.parseInt(query.getOrDefault("page_size", "100"));
      page = Integer.parseInt(query.getOrDefault("page", "1"));
    } catch (NumberFormatException e) {
      return invalid("page_size", "INVALID_PARAMETER_SYNTAX");
    }
    if (pageSize < 1 || pageSize > 500) {
      return invalid("page_size", "INVALID_PARAMETER_VALUE");
    }
    if (page < 1) {
      return invalid("page", "INVALID_PARAMETER_VALUE");
    }
    Runnable hook = beforePage.remove(page);
    if (hook != null) {
      hook.run();
    }
    Set<String> fields = Set.of(query.getOrDefault("fields", "transaction_info").split(","));
    List<Row> selected = new ArrayList<>();
    for (Row row : rows) {
      Instant at = filterOnUpdate ? row.updatedOrInitiated() : row.initiated();
      if (!at.isBefore(start) && !at.isAfter(end)) {
        selected.add(row);
      }
    }
    if (selected.size() > resultSetLimit) {
      return Response.json(
          400,
          error(
              "RESULTSET_TOO_LARGE",
              "Result set size is greater than the maximum limit. Change the filter criteria and"
                  + " try again.",
              null));
    }
    selected.sort(Comparator.comparing(Row::initiated).thenComparing(Row::id));
    int from = Math.min(selected.size(), (page - 1) * pageSize);
    int to = Math.min(selected.size(), from + pageSize);
    Map<String, Object> answer = new LinkedHashMap<>();
    List<Map<String, Object>> details = new ArrayList<>();
    for (Row row : selected.subList(from, to)) {
      details.add(row.json(fields));
    }
    if (!details.isEmpty()) {
      answer.put("transaction_details", details);
    }
    String accountNumber = accountNumber();
    if (accountNumber != null) {
      answer.put("account_number", accountNumber);
    }
    answer.put("start_date", query.get("start_date"));
    answer.put("end_date", query.get("end_date"));
    if (lastRefreshed != null) {
      answer.put("last_refreshed_datetime", lastRefreshed);
    }
    answer.put("page", page);
    answer.put("total_items", selected.size());
    answer.put("total_pages", (selected.size() + pageSize - 1) / pageSize);
    answer.put("links", List.of());
    return Response.json(200, JSON.writeValueAsString(answer));
  }

  private Response balances(Map<String, String> query) {
    Instant asOf;
    try {
      asOf = query.containsKey("as_of_time") ? time(query.get("as_of_time")) : clock.instant();
    } catch (IllegalArgumentException e) {
      return invalid("as_of_time", "INVALID_PARAMETER_SYNTAX");
    }
    Map<String, Map<String, Object>> latest = new LinkedHashMap<>();
    synchronized (balanceSince) {
      for (Map<String, Object> balance : balances) {
        Instant since = balanceSince.get(balance);
        String currency = String.valueOf(balance.get("currency"));
        Map<String, Object> before = latest.get(currency);
        if (!since.isAfter(asOf) && (before == null || !balanceSince.get(before).isAfter(since))) {
          latest.put(currency, balance);
        }
      }
    }
    Map<String, Object> answer = new LinkedHashMap<>();
    if (!latest.isEmpty()) {
      answer.put("balances", new ArrayList<>(latest.values()));
    }
    answer.put("account_id", accountId);
    answer.put("as_of_time", asOf.toString());
    if (balancesRefreshed) {
      answer.put("last_refresh_time", clock.instant().minus(Duration.ofHours(1)).toString());
    }
    return Response.json(200, JSON.writeValueAsString(answer));
  }

  private static Instant time(String value) {
    if (value == null || !DATE_TIME.matcher(value).matches()) {
      throw new IllegalArgumentException("not a date_time");
    }
    try {
      return OffsetDateTime.parse(value.toUpperCase()).toInstant();
    } catch (DateTimeParseException e) {
      throw new IllegalArgumentException("not a date_time");
    }
  }

  private static Response invalid(String field, String issue) {
    return Response.json(
        400,
        error(
            "INVALID_REQUEST",
            "Request is not well-formed, syntactically incorrect, or violates schema.",
            Map.of("field", field, "location", "query", "issue", issue)));
  }

  private static String error(String name, String message, Map<String, String> detail) {
    Map<String, Object> error = new LinkedHashMap<>();
    error.put("name", name);
    error.put("message", message);
    error.put("debug_id", "f1a2b3c4d5e6f");
    if (detail != null) {
      error.put("details", List.of(detail));
    }
    error.put("links", List.of());
    return JSON.writeValueAsString(error);
  }

  private static Map<String, String> query(String raw) {
    Map<String, String> values = new HashMap<>();
    if (raw == null || raw.isEmpty()) {
      return values;
    }
    for (String pair : raw.split("&")) {
      String[] parts = pair.split("=", 2);
      values.put(
          URLDecoder.decode(parts[0], StandardCharsets.UTF_8),
          parts.length == 2 ? URLDecoder.decode(parts[1], StandardCharsets.UTF_8) : "");
    }
    return values;
  }

  @Override
  public void close() {
    server.close();
  }
}
