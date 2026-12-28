package com.encircle360.oss.bankbote.testing;

import com.encircle360.oss.bankbote.testing.FakeHttpServer.Request;
import com.encircle360.oss.bankbote.testing.FakeHttpServer.Response;
import java.net.URLDecoder;
import java.nio.charset.StandardCharsets;
import java.nio.file.Path;
import java.time.Instant;
import java.time.OffsetDateTime;
import java.time.format.DateTimeParseException;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.IdentityHashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.ConcurrentLinkedQueue;
import java.util.concurrent.CopyOnWriteArrayList;
import java.util.regex.Pattern;
import tools.jackson.databind.json.JsonMapper;

/**
 * Qonto's Business API as far as Bankbote reads it, over HTTPS with its own certificate for {@code
 * 127.0.0.1}. Every answer follows the field names and nesting of Qonto's documents, which {@code
 * docs/qonto.md} names:
 *
 * <ul>
 *   <li>The API key: the header {@code Authorization: <login>:<secret-key>}, without a scheme and
 *       without Base64 ("API key"); without the header HTTP 401 {@code
 *       authorization_header_missing}, with another value HTTP 401 {@code
 *       authorization_token_invalid} ({@code components.responses.401-Unauthorized}).
 *   <li>{@code GET /v2/organization}: {@code organization} with {@code bank_accounts}; external
 *       accounts only with {@code include_external_accounts=true} ("Retrieve the authenticated
 *       organization and list bank accounts").
 *   <li>{@code GET /v2/transactions}: the parameters, {@code transactions} and {@code meta} of
 *       "List transactions" and "Pagination": {@code bank_account_id} or {@code iban}, of which the
 *       id takes precedence, {@code status[]} with the default {@code completed}, the date filters
 *       {@code settled_at}, {@code updated_at}, {@code emitted_at} and {@code created_at}, {@code
 *       side}, {@code sort_by} with the default {@code settled_at:desc}, {@code page} from 1 and
 *       {@code per_page} clamped to 1 to 100.
 *   <li>Errors as {@code errors} with {@code code}, {@code detail} and {@code source}, and {@code
 *       trace_id} ("Errors"); HTTP 429 {@code too_many_requests} without {@code Retry-After} ("Rate
 *       limits"); HTTP 503 {@code service_unavailable} with {@code Retry-After} in seconds.
 * </ul>
 *
 * <p>It refuses what a real Qonto is documented to refuse: a request without a bank account (422
 * {@code missing}), an unknown bank account (404 {@code not_found}), an unknown status (400 {@code
 * status_invalid}), a date that is no ISO 8601 date and time (400 {@code date_invalid}), a range
 * that ends before it begins (400 {@code invalid_date_range}), another sort (400 {@code
 * sort_invalid}), a page that is no integer of 1 or more (422 {@code invalid}) and a page beyond
 * 10,000 transactions (422 {@code search_limit_reached}). Whether the bounds of a date filter
 * belong to it is not documented; they do here and, with {@link #exclusiveBounds}, they do not. Its
 * answers are checked against the documentation by hand; no schema validator is used.
 */
public final class FakeQonto implements AutoCloseable {

  private static final JsonMapper JSON = JsonMapper.builder().build();
  private static final String TRACE_ID = "6f1a2b3c4d5e6f7a8b9c0d1e2f3a4b5c";
  private static final Set<String> STATUSES =
      Set.of("pending", "declined", "completed", "reversed");
  private static final List<String> DATE_FIELDS =
      List.of("settled_at", "updated_at", "emitted_at", "created_at");
  private static final Pattern SORT =
      Pattern.compile("(created_at|updated_at|settled_at|emitted_at)?(:(asc|desc)?)?");

  /** A bank account as an entry of {@code bank_accounts}, changeable while the test runs. */
  public static final class Account {
    private final Map<String, Object> fields = new LinkedHashMap<>();

    /** Sets a field; null writes the JSON value {@code null}. */
    public synchronized Account field(String name, Object value) {
      fields.put(name, value);
      return this;
    }

    /** Leaves a field out of the answer. */
    public synchronized Account without(String name) {
      fields.remove(name);
      return this;
    }

    synchronized Object get(String name) {
      return fields.get(name);
    }

    synchronized Map<String, Object> json() {
      return new LinkedHashMap<>(fields);
    }
  }

  /** A transaction as an entry of {@code transactions}, changeable while the test runs. */
  public static final class Row {
    private final Map<String, Object> fields = new LinkedHashMap<>();
    private final Map<String, Instant> times = new ConcurrentHashMap<>();
    private final Set<String> removed = ConcurrentHashMap.newKeySet();

    /**
     * Sets a field of the JSON; null writes the JSON value {@code null}. The times the server
     * filters and sorts by are kept apart ({@link #time}), so that a test can make a field
     * unreadable.
     */
    public synchronized Row field(String name, Object value) {
      fields.put(name, value);
      return this;
    }

    /** The id of the transaction. */
    public synchronized String id() {
      return String.valueOf(fields.get("id"));
    }

    /** Leaves a field out of the answer. */
    public synchronized Row without(String name) {
      removed.add(name);
      fields.remove(name);
      return this;
    }

    /** Sets one of the times, in the JSON and for the filters; null removes it from both. */
    public synchronized Row time(String name, String value) {
      fields.put(name, value);
      if (value == null) {
        times.remove(name);
      } else {
        times.put(name, Instant.parse(value));
      }
      return this;
    }

    /**
     * Changes the status as Qonto documents it: only a completed transaction has a {@code
     * settled_at}, and every change sets {@code updated_at}.
     */
    public Row status(String status, String updatedAt) {
      field("status", status);
      if (!status.equals("completed")) {
        time("settled_at", null);
      }
      return time("updated_at", updatedAt);
    }

    /** The nested object of the kind of the transaction, such as {@code transfer}. */
    public Row counterparty(String part, String accountNumber, String format) {
      Map<String, Object> nested = new LinkedHashMap<>();
      nested.put("counterparty_account_number", accountNumber);
      nested.put("counterparty_account_number_format", format);
      nested.put("counterparty_bank_identifier", "EXAMPLEXXXX");
      nested.put("counterparty_bank_identifier_format", "SWIFT_BIC");
      return field(part, nested);
    }

    Instant at(String name) {
      return times.get(name);
    }

    synchronized Object get(String name) {
      return fields.get(name);
    }

    synchronized Map<String, Object> json() {
      return new LinkedHashMap<>(fields);
    }

    /** The JSON with the balance after the transaction, unless the test set or removed it. */
    synchronized Map<String, Object> json(Long settledBalanceCents) {
      Map<String, Object> json = json();
      if (settledBalanceCents != null && !removed.contains("settled_balance_cents")) {
        json.putIfAbsent("settled_balance", settledBalanceCents / 100.0);
        json.putIfAbsent("settled_balance_cents", settledBalanceCents);
      }
      return json;
    }
  }

  private final TestCertificate certificate;
  private final FakeHttpServer server;
  private final String authorization;
  private final List<Account> accounts = new CopyOnWriteArrayList<>();
  private final List<Row> rows = new CopyOnWriteArrayList<>();
  private final ConcurrentLinkedQueue<Response> next = new ConcurrentLinkedQueue<>();
  private final Map<Integer, Runnable> beforePage = new ConcurrentHashMap<>();
  private volatile int searchLimit = 10_000;
  private volatile boolean exclusiveBounds;
  private volatile boolean unavailable;

  public FakeQonto(Path dir, String login, String secretKey) {
    this.certificate = TestCertificate.create(dir, "qonto");
    this.authorization = login + ":" + secretKey;
    this.server = FakeHttpServer.https(certificate.serverContext()).handler(this::handle);
  }

  /** The certificate in PEM, for a TLS context that trusts it as an authority. */
  public Path certificate() {
    return certificate.pem();
  }

  public FakeHttpServer server() {
    return server;
  }

  /** The handler that answers as Qonto, for a test that puts another one in front. */
  public FakeHttpServer.Handler handlerForTests() {
    return this::handle;
  }

  /** The most transactions a search lists, 10,000 at Qonto. */
  public FakeQonto searchLimit(int limit) {
    this.searchLimit = limit;
    return this;
  }

  /** Leaves the bounds of a date filter out of it. */
  public FakeQonto exclusiveBounds() {
    this.exclusiveBounds = true;
    return this;
  }

  /** Answers every request with HTTP 500 while set. */
  public FakeQonto unavailable(boolean value) {
    this.unavailable = value;
    return this;
  }

  /** The next request, whatever its path, is answered with HTTP 429, without Retry-After. */
  public FakeQonto rateLimitOnce() {
    next.add(
        Response.json(
            429,
            error(
                "too_many_requests",
                "Too many requests for this organization. Retry later.",
                null,
                null)));
    return this;
  }

  /**
   * The next request, whatever its path, is answered with HTTP 503 and this Retry-After; null
   * leaves the header out.
   */
  public FakeQonto unavailableOnce(String retryAfter) {
    next.add(
        new Response(
            503,
            "application/json",
            error(
                "service_unavailable",
                "The transaction search backend is unavailable, please retry.",
                null,
                null),
            retryAfter == null ? Map.of() : Map.of("Retry-After", retryAfter)));
    return this;
  }

  /** The next request, whatever its path, gets this answer. */
  public FakeQonto answerOnce(Response response) {
    next.add(response);
    return this;
  }

  /** Runs before page {@code page} of a list of transactions is answered. */
  public FakeQonto beforePage(int page, Runnable action) {
    beforePage.put(page, action);
    return this;
  }

  /** An active Qonto account in euros, as the example "Only Qonto bank accounts" shows one. */
  public Account account(String id, String iban) {
    Account account = new Account();
    account
        .field("id", id)
        .field("slug", "example-gmbh-1234-bank-account-" + (accounts.size() + 1))
        .field("iban", iban)
        .field("bic", "EXAMPLEXXXX")
        .field("currency", "EUR")
        .field("balance", 1234.56)
        .field("balance_cents", 123456)
        .field("authorized_balance", 1234.56)
        .field("authorized_balance_cents", 123456)
        .field("name", "Example account " + (accounts.size() + 1))
        .field("updated_at", "2026-11-01T08:25:11.155Z")
        .field("status", "active")
        .field("main", accounts.isEmpty())
        .field("is_external_account", false)
        .field("account_number", "");
    accounts.add(account);
    return account;
  }

  /**
   * A completed transaction with an invented counterparty, as the example of "List transactions"
   * shows one: an incoming transfer for {@code credit}, an outgoing one for {@code debit}, created
   * and emitted a day before it was settled.
   */
  public Row transaction(String accountId, String id, String settledAt, long cents, String side) {
    Instant settled = Instant.parse(settledAt);
    String before = settled.minusSeconds(86_400).toString();
    boolean credit = side.equals("credit");
    String tail = id.substring(Math.max(0, id.length() - 4));
    Row row = new Row();
    row.field("id", id)
        .field("transaction_id", "example-gmbh-1234-" + tail)
        .field("amount", cents / 100.0)
        .field("amount_cents", cents)
        .field("attachment_ids", List.of())
        .field("logo", Map.of())
        .field("local_amount", cents / 100.0)
        .field("local_amount_cents", cents)
        .field("side", side)
        .field("operation_type", credit ? "income" : "transfer")
        .field("currency", "EUR")
        .field("local_currency", "EUR")
        .field("label", "Example Customer " + tail)
        .time("settled_at", settledAt)
        .time("emitted_at", before)
        .time("created_at", before)
        .time("updated_at", settledAt)
        .field("status", "completed")
        .field("note", "Example note " + tail)
        .field("reference", "Example invoice " + tail)
        .field("vat_amount", null)
        .field("vat_amount_cents", null)
        .field("vat_rate", null)
        .field("initiator_id", "ccdcef78-1aa1-4d44-b991-b10005a4ad1a")
        .field("label_ids", List.of())
        .field("attachment_lost", false)
        .field("attachment_required", true)
        .field("card_last_digits", null)
        .field("category", "other_income")
        .field("cashflow_category", null)
        .field("cashflow_subcategory", null)
        .field("card_id", null)
        .field("transfer_id", null)
        .field("subject_type", credit ? "Income" : "Transfer")
        .field("bank_account_id", accountId)
        .field("is_external_transaction", false)
        .field("clean_counterparty_name", "Example Customer")
        .counterparty(credit ? "income" : "transfer", "DE60123456780000000003", "IBAN");
    rows.add(row);
    return row;
  }

  public FakeQonto remove(Row row) {
    rows.remove(row);
    return this;
  }

  private Response handle(Request request) {
    Response queued = next.poll();
    if (queued != null) {
      return queued;
    }
    if (unavailable) {
      return Response.json(500, error("internal_error", "Internal server error", null, null));
    }
    String given = request.header("Authorization");
    if (given == null) {
      return Response.json(
          401, error("authorization_header_missing", "authorization header missing", null, null));
    }
    if (!given.equals(authorization)) {
      return Response.json(
          401, error("authorization_token_invalid", "authorization token invalid", null, null));
    }
    Map<String, List<String>> query = query(request.uri().getRawQuery());
    String path = request.uri().getPath();
    if (request.method().equals("GET") && path.equals("/v2/organization")) {
      return organization(query);
    }
    if (request.method().equals("GET") && path.equals("/v2/transactions")) {
      return transactions(query);
    }
    return Response.json(404, error("not_found", "Not found", null, null));
  }

  private Response organization(Map<String, List<String>> query) {
    boolean external = "true".equals(first(query, "include_external_accounts"));
    Map<String, Object> organization = new LinkedHashMap<>();
    organization.put("id", "cb47875a-9b12-416e-aa9a-265b9dfaeee7");
    organization.put("name", "Example GmbH");
    organization.put("slug", "example-gmbh-1234");
    organization.put("legal_name", "Example GmbH");
    organization.put("locale", "de");
    organization.put("legal_share_capital", 25000);
    organization.put("legal_country", "DE");
    organization.put("legal_registration_date", "2022-11-27");
    organization.put("legal_form", "GmbH");
    organization.put("legal_address", "Examplestreet 1 12345 Example City GERMANY");
    organization.put("legal_sector", "6200Z");
    organization.put("contract_signed_at", "2022-12-01T08:57:00.123Z");
    organization.put("legal_number", "12A34FC5");
    organization.put(
        "bank_accounts",
        accounts.stream()
            .filter(account -> external || !Boolean.TRUE.equals(account.get("is_external_account")))
            .map(Account::json)
            .toList());
    return Response.json(200, JSON.writeValueAsString(Map.of("organization", organization)));
  }

  private Response transactions(Map<String, List<String>> query) {
    String accountId = first(query, "bank_account_id");
    String iban = first(query, "iban");
    if (accountId == null && iban == null) {
      return Response.json(422, error("missing", "bank_account_id or iban is missing", null, null));
    }
    Account account =
        accounts.stream()
            .filter(candidate ->
                accountId != null
                    ? accountId.equals(candidate.get("id"))
                    : iban.equals(candidate.get("iban")))
            .findFirst()
            .orElse(null);
    if (account == null) {
      return Response.json(
          404, error("not_found", "Bank account not found", null, "bank_account_id"));
    }
    List<String> statuses = query.getOrDefault("status[]", List.of("completed"));
    if (!STATUSES.containsAll(statuses)) {
      return Response.json(
          400, error("status_invalid", "status At least one status isn't valid", "/status", null));
    }
    Map<String, Instant[]> ranges = new LinkedHashMap<>();
    for (String field : DATE_FIELDS) {
      Instant[] range = new Instant[2];
      String[] names = {field + "_from", field + "_to"};
      for (int i = 0; i < 2; i++) {
        String value = first(query, names[i]);
        if (value != null) {
          try {
            range[i] = OffsetDateTime.parse(value).toInstant();
          } catch (DateTimeParseException e) {
            return Response.json(
                400,
                error(
                    "date_invalid",
                    names[i]
                        + " The datetime in %s param isn't well formatted (ISO 8601) or year is"
                        + " out of range",
                    "/" + names[i],
                    null));
          }
        }
      }
      if (range[0] != null && range[1] != null && range[0].isAfter(range[1])) {
        return Response.json(
            400,
            error(
                "invalid_date_range",
                names[0] + " " + names[0] + " cannot be greater than " + names[1],
                "/" + names[0],
                null));
      }
      ranges.put(field, range);
    }
    String sortBy = query.containsKey("sort_by") ? first(query, "sort_by") : "settled_at:desc";
    if (!SORT.matcher(sortBy).matches()) {
      return Response.json(
          400, error("sort_invalid", "sort_by Sort field is invalid", "/sort_by", null));
    }
    String[] sort = sortBy.split(":", -1);
    String sortField = sort[0].isEmpty() ? "settled_at" : sort[0];
    boolean ascending = sort.length > 1 && sort[1].equals("asc");
    int page;
    try {
      page = Integer.parseInt(query.containsKey("page") ? first(query, "page") : "1");
    } catch (NumberFormatException e) {
      return Response.json(
          422, error("invalid", "page must be an integer", "/pagination/page", null));
    }
    if (page < 1) {
      return Response.json(
          422, error("invalid", "page must be greater than 0", "/pagination/page", null));
    }
    int perPage;
    try {
      perPage =
          Math.clamp(
              Integer.parseInt(query.containsKey("per_page") ? first(query, "per_page") : "100"),
              1,
              100);
    } catch (NumberFormatException e) {
      perPage = 1;
    }
    if ((long) page * perPage > searchLimit) {
      return Response.json(
          422,
          error(
              "search_limit_reached",
              "pagination is invalid. Search limit of 10000 transactions reached. Please use a"
                  + " smaller filter set.",
              "/pagination",
              null));
    }
    Runnable hook = beforePage.remove(page);
    if (hook != null) {
      hook.run();
    }
    String side = first(query, "side");
    List<Row> selected = new ArrayList<>();
    for (Row row : rows) {
      if (!account.get("id").equals(row.get("bank_account_id"))
          || !statuses.contains(String.valueOf(row.get("status")))
          || (side != null && !side.equals(row.get("side")))) {
        continue;
      }
      boolean inside = true;
      for (Map.Entry<String, Instant[]> range : ranges.entrySet()) {
        inside &= within(row.at(range.getKey()), range.getValue());
      }
      if (inside) {
        selected.add(row);
      }
    }
    Comparator<Row> order =
        Comparator.comparing(
            (Row row) -> row.at(sortField), Comparator.nullsLast(Comparator.naturalOrder()));
    selected.sort(
        (ascending ? order : order.reversed()).thenComparing(row -> String.valueOf(row.get("id"))));
    int pages = (selected.size() + perPage - 1) / perPage;
    int from = Math.min(selected.size(), (page - 1) * perPage);
    int to = Math.min(selected.size(), from + perPage);
    Map<String, Object> meta = new LinkedHashMap<>();
    meta.put("current_page", page);
    meta.put("next_page", page < pages ? page + 1 : null);
    meta.put("prev_page", page > 1 ? page - 1 : null);
    meta.put("total_pages", pages);
    meta.put("total_count", selected.size());
    meta.put("per_page", perPage);
    Map<String, Object> answer = new LinkedHashMap<>();
    Map<Row, Long> balances = settledBalances(String.valueOf(account.get("id")));
    answer.put(
        "transactions",
        selected.subList(from, to).stream().map(row -> row.json(balances.get(row))).toList());
    answer.put("meta", meta);
    return Response.json(200, JSON.writeValueAsString(answer));
  }

  /**
   * The balance of the account after each of its completed transactions, in the order of {@code
   * settled_at}, from a balance of zero: what Qonto gives as {@code settled_balance_cents}.
   */
  private Map<Row, Long> settledBalances(String accountId) {
    List<Row> completed = new ArrayList<>();
    for (Row row : rows) {
      if (accountId.equals(row.get("bank_account_id"))
          && "completed".equals(row.get("status"))
          && row.at("settled_at") != null
          && row.get("amount_cents") instanceof Long) {
        completed.add(row);
      }
    }
    completed.sort(
        Comparator.comparing((Row row) -> row.at("settled_at"))
            .thenComparing(row -> String.valueOf(row.get("id"))));
    Map<Row, Long> balances = new IdentityHashMap<>();
    long balance = 0;
    for (Row row : completed) {
      long cents = (Long) row.get("amount_cents");
      balance += "debit".equals(row.get("side")) ? -cents : cents;
      balances.put(row, balance);
    }
    return balances;
  }

  /** Whether a time passes a date filter; a transaction without the time passes none. */
  private boolean within(Instant at, Instant[] range) {
    if (range[0] == null && range[1] == null) {
      return true;
    }
    if (at == null) {
      return false;
    }
    boolean afterStart =
        range[0] == null || (exclusiveBounds ? at.isAfter(range[0]) : !at.isBefore(range[0]));
    boolean beforeEnd =
        range[1] == null || (exclusiveBounds ? at.isBefore(range[1]) : !at.isAfter(range[1]));
    return afterStart && beforeEnd;
  }

  private static String error(String code, String detail, String pointer, String parameter) {
    Map<String, Object> error = new LinkedHashMap<>();
    error.put("code", code);
    error.put("detail", detail);
    if (pointer != null) {
      error.put("source", Map.of("pointer", pointer));
    }
    if (parameter != null) {
      error.put("source", Map.of("parameter", parameter));
    }
    Map<String, Object> body = new LinkedHashMap<>();
    body.put("errors", List.of(error));
    body.put("trace_id", TRACE_ID);
    return JSON.writeValueAsString(body);
  }

  private static String first(Map<String, List<String>> query, String name) {
    List<String> values = query.get(name);
    return values == null ? null : values.getFirst();
  }

  private static Map<String, List<String>> query(String raw) {
    Map<String, List<String>> values = new LinkedHashMap<>();
    if (raw == null || raw.isEmpty()) {
      return values;
    }
    for (String pair : raw.split("&")) {
      String[] parts = pair.split("=", 2);
      values
          .computeIfAbsent(
              URLDecoder.decode(parts[0], StandardCharsets.UTF_8), name -> new ArrayList<>())
          .add(parts.length == 2 ? URLDecoder.decode(parts[1], StandardCharsets.UTF_8) : "");
    }
    return values;
  }

  @Override
  public void close() {
    server.close();
  }
}
