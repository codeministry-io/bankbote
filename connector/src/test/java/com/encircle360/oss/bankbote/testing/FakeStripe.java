package com.encircle360.oss.bankbote.testing;

import com.encircle360.oss.bankbote.testing.FakeHttpServer.Handler;
import com.encircle360.oss.bankbote.testing.FakeHttpServer.Request;
import com.encircle360.oss.bankbote.testing.FakeHttpServer.Response;
import java.nio.charset.StandardCharsets;
import java.nio.file.Path;
import java.time.Instant;
import java.util.ArrayList;
import java.util.Base64;
import java.util.Comparator;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.concurrent.CopyOnWriteArrayList;
import java.util.function.Function;
import tools.jackson.databind.json.JsonMapper;

/**
 * A stand-in for Stripe's API over HTTPS, built from Stripe's documentation as {@code
 * docs/stripe.md} cites it: the key as the user of HTTP Basic, {@code GET /v1/account}, {@code GET
 * /v1/balance} with {@code livemode}, {@code GET /v1/balance_transactions} with {@code created},
 * {@code limit}, {@code starting_after} and {@code expand[]=data.source}, newest first, and
 * Stripe's error object. All data is invented.
 */
public final class FakeStripe implements AutoCloseable {

  /** An invented account id in the form of Stripe's. */
  public static final String ACCOUNT = "acct_1Ab2Cd3Ef4Gh5Jk6";

  /** The invented amount of the balance, in the smallest unit; it must never reach a log. */
  public static final long BALANCE = 5551237;

  private static final JsonMapper JSON = JsonMapper.builder().build();

  /** One balance transaction; every field can be set, replaced by anything or removed. */
  public static final class Row {
    private final Map<String, Object> fields = new LinkedHashMap<>();
    private Map<String, Object> object;

    private Row(String id, Instant created, long amount, long fee, String currency) {
      fields.put("id", id);
      fields.put("object", "balance_transaction");
      fields.put("amount", amount);
      fields.put("available_on", created.plusSeconds(2 * 86_400L).getEpochSecond());
      fields.put("balance_type", "payments");
      fields.put("created", created.getEpochSecond());
      fields.put("currency", currency);
      fields.put("description", null);
      fields.put("exchange_rate", null);
      fields.put("fee", fee);
      fields.put("fee_details", new ArrayList<Map<String, Object>>());
      fields.put("net", amount - fee);
      fields.put("reporting_category", "charge");
      fields.put("source", null);
      fields.put("status", "available");
      fields.put("type", "charge");
    }

    /** Sets a field to any value, also to one Stripe never sends. */
    public Row set(String name, Object value) {
      fields.put(name, value);
      return this;
    }

    public Row remove(String name) {
      fields.remove(name);
      return this;
    }

    public Row type(String type, String category) {
      return set("type", type).set("reporting_category", category);
    }

    /** The object behind the balance transaction, which Stripe expands only when asked. */
    public Row source(String id, Map<String, Object> object) {
      Map<String, Object> copy = new LinkedHashMap<>(object);
      copy.put("id", id);
      this.object = copy;
      return set("source", id);
    }

    @SuppressWarnings("unchecked")
    public Row feeDetail(long amount, String type, String description) {
      Map<String, Object> detail = new LinkedHashMap<>();
      detail.put("amount", amount);
      detail.put("application", null);
      detail.put("currency", fields.get("currency"));
      detail.put("description", description);
      detail.put("type", type);
      ((List<Map<String, Object>>) fields.get("fee_details")).add(detail);
      return this;
    }

    private long created() {
      return fields.get("created") instanceof Number number ? number.longValue() : Long.MAX_VALUE;
    }

    private Map<String, Object> json(boolean expand) {
      Map<String, Object> copy = new LinkedHashMap<>(fields);
      if (expand && object != null) {
        copy.put("source", object);
      }
      return copy;
    }
  }

  private final String apiKey;
  private final TestCertificate certificate;
  private final FakeHttpServer server;
  private final List<Row> rows = new CopyOnWriteArrayList<>();
  private final Map<String, Function<Request, Response>> overrides = new HashMap<>();
  private volatile String accountId = ACCOUNT;
  private volatile int maxPage = 100;
  private volatile boolean refuseExpand;
  private volatile boolean livemode = true;

  public FakeStripe(Path dir, String apiKey) {
    this.apiKey = apiKey;
    this.certificate = TestCertificate.create(dir, "stripe");
    this.server = FakeHttpServer.https(certificate.serverContext()).handler(this::handle);
  }

  public FakeHttpServer server() {
    return server;
  }

  public Path certificate() {
    return certificate.pem();
  }

  /** The handler of this account, for a front that serves several accounts at one address. */
  public Handler handlerForTests() {
    return this::handle;
  }

  public String apiKey() {
    return apiKey;
  }

  public FakeStripe accountId(String id) {
    this.accountId = id;
    return this;
  }

  /** Returns at most this many balance transactions per page, whatever {@code limit} asks for. */
  public FakeStripe maxPage(int size) {
    this.maxPage = size;
    return this;
  }

  /** Answers {@code GET /v1/balance} with this {@code livemode}: false for a key of test mode. */
  public FakeStripe livemode(boolean value) {
    this.livemode = value;
    return this;
  }

  /** Refuses a request that asks to expand, as for a key that may not read the objects. */
  public FakeStripe refuseExpand(boolean value) {
    this.refuseExpand = value;
    return this;
  }

  /** Answers every request to a path with the handler, until the override is removed. */
  public synchronized FakeStripe override(String path, Function<Request, Response> handler) {
    if (handler == null) {
      overrides.remove(path);
    } else {
      overrides.put(path, handler);
    }
    return this;
  }

  public Row transaction(String id, Instant created, long amount, long fee, String currency) {
    Row row = new Row(id, created, amount, fee, currency);
    rows.add(row);
    return row;
  }

  /** Stripe's error object. */
  public static Response error(int status, String type, String code) {
    Map<String, Object> error = new LinkedHashMap<>();
    error.put("type", type);
    if (code != null) {
      error.put("code", code);
    }
    error.put("message", "An invented message that names sk_example_never_shown.");
    return new Response(
        status,
        "application/json",
        JSON.writeValueAsString(Map.of("error", error)),
        Map.of("Request-Id", "req_Example123"));
  }

  private synchronized Response handle(Request request) {
    String expected =
        "Basic "
            + Base64.getEncoder().encodeToString((apiKey + ":").getBytes(StandardCharsets.UTF_8));
    if (!expected.equals(request.header("Authorization"))) {
      return error(401, "invalid_request_error", null);
    }
    String path = request.uri().getPath();
    Function<Request, Response> override = overrides.get(path);
    if (override != null) {
      return override.apply(request);
    }
    if (!"GET".equals(request.method())) {
      return error(403, "invalid_request_error", "permission_denied");
    }
    if (path.equals("/v1/account")) {
      Map<String, Object> account = new LinkedHashMap<>();
      account.put("id", accountId);
      account.put("object", "account");
      account.put("country", "DE");
      account.put("default_currency", "eur");
      return Response.json(200, JSON.writeValueAsString(account));
    }
    if (path.equals("/v1/balance")) {
      Map<String, Object> balance = new LinkedHashMap<>();
      balance.put("object", "balance");
      balance.put("available", List.of(Map.of("amount", BALANCE, "currency", "eur")));
      balance.put("livemode", livemode);
      balance.put("pending", List.of(Map.of("amount", BALANCE / 7, "currency", "eur")));
      return Response.json(200, JSON.writeValueAsString(balance));
    }
    if (path.equals("/v1/balance_transactions")) {
      return transactions(query(request));
    }
    return error(404, "invalid_request_error", "resource_missing");
  }

  private static Map<String, String> query(Request request) {
    Map<String, String> query = new HashMap<>();
    String text = request.uri().getQuery();
    if (text != null) {
      for (String pair : text.split("&")) {
        int equals = pair.indexOf('=');
        query.put(pair.substring(0, equals), pair.substring(equals + 1));
      }
    }
    return query;
  }

  private Response transactions(Map<String, String> query) {
    boolean expand = "data.source".equals(query.get("expand[]"));
    if (expand && refuseExpand) {
      return error(403, "invalid_request_error", "permission_denied");
    }
    long from = Long.parseLong(query.getOrDefault("created[gte]", "0"));
    long before = Long.parseLong(query.getOrDefault("created[lt]", Long.toString(Long.MAX_VALUE)));
    int limit = Math.min(maxPage, Integer.parseInt(query.getOrDefault("limit", "10")));
    List<Row> matching =
        rows.stream()
            .filter(row -> row.created() >= from && row.created() < before)
            .sorted(Comparator.comparingLong(Row::created).reversed())
            .toList();
    int start = 0;
    String after = query.get("starting_after");
    if (after != null) {
      start = -1;
      for (int i = 0; i < matching.size(); i++) {
        if (after.equals(matching.get(i).fields.get("id"))) {
          start = i + 1;
        }
      }
      if (start < 0) {
        return error(400, "invalid_request_error", "resource_missing");
      }
    }
    int end = Math.min(matching.size(), start + limit);
    Map<String, Object> list = new LinkedHashMap<>();
    list.put("object", "list");
    list.put("data", matching.subList(start, end).stream().map(row -> row.json(expand)).toList());
    list.put("has_more", end < matching.size());
    list.put("url", "/v1/balance_transactions");
    return Response.json(200, JSON.writeValueAsString(list));
  }

  @Override
  public void close() {
    server.close();
  }
}
