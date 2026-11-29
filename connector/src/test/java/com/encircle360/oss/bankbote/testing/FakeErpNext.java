package com.encircle360.oss.bankbote.testing;

import com.encircle360.oss.bankbote.testing.FakeHttpServer.Request;
import com.encircle360.oss.bankbote.testing.FakeHttpServer.Response;
import java.net.URLDecoder;
import java.nio.ByteBuffer;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.ArrayList;
import java.util.Base64;
import java.util.HashMap;
import java.util.HexFormat;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.CopyOnWriteArrayList;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.function.Function;
import java.util.function.UnaryOperator;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;
import tools.jackson.databind.node.ObjectNode;

/**
 * An ERPNext of one company, as far as Bankbote talks to it: the resources Bank Account, Bank
 * Transaction and File of the REST API with token authentication, the methods that create a folder
 * and attach a file, kept in memory. With {@link #withApp()} it has the Bankbote app too: its
 * methods {@code bankbote.api.ping} and {@code bankbote.api.deliver_statement} and the resource
 * Bank Statement, as the real app answers in the suite erpnextTest; without the app, Frappe answers
 * a method of the app with HTTP 417 and the resource with HTTP 403. Like ERPNext, it keeps of a new
 * Bank Transaction only the fields the DocType has: the custom fields of structured bank data only
 * with an app that names them, and drops every other field without a word.
 */
public final class FakeErpNext implements AutoCloseable {

  private static final JsonMapper JSON = JsonMapper.builder().build();
  private static final java.util.regex.Pattern CONTROL =
      java.util.regex.Pattern.compile("[\\x00-\\x1f\\x7f]");

  /** A bank account of the fake, with an IBAN or an account number, empty when it has none. */
  public record BankAccount(
      String name, String iban, String bankAccountNo, boolean companyAccount) {

    public BankAccount(String name, String iban, boolean companyAccount) {
      this(name, iban, "", companyAccount);
    }
  }

  /** A part of a multipart form, with the file name it came with or null. */
  public record Part(String fileName, byte[] content) {

    public String text() {
      return new String(content, StandardCharsets.UTF_8);
    }
  }

  /** The custom fields of structured bank data the app of this release names in its ping. */
  public static final List<String> APP_FIELDS =
      List.of(
          "bankbote_end_to_end_id",
          "bankbote_mandate_reference",
          "bankbote_creditor_id",
          "bankbote_transaction_code",
          "bankbote_transaction_code_addition",
          "bankbote_purpose_code",
          "bankbote_paypal_bank_reference_id",
          "bankbote_paypal_reference_id",
          "bankbote_original_currency",
          "bankbote_original_amount");

  /** The fields of Bank Transaction that Bankbote sends and ERPNext 16 has, besides its name. */
  private static final Set<String> STOCK_FIELDS =
      Set.of(
          "docstatus",
          "date",
          "bank_account",
          "currency",
          "description",
          "reference_number",
          "transaction_id",
          "deposit",
          "withdrawal",
          "transaction_type",
          "bank_party_name",
          "bank_party_iban",
          "bank_party_account_number");

  /**
   * The message Frappe 16 gives for a method of an app that is not installed: {@code get_attr}
   * raises {@code AppNotInstalledError}, which {@code execute_cmd} turns into a {@code
   * ValidationError}, HTTP 417 (frappe/handler.py and frappe/__init__.py on the branch version-16).
   */
  public static final String APP_NOT_INSTALLED =
      JSON.writeValueAsString(
          Map.of(
              "exc_type",
              "ValidationError",
              "_server_messages",
              JSON.writeValueAsString(
                  List.of(
                      JSON.writeValueAsString(
                          Map.of(
                              "message",
                              "Failed to get method for command bankbote.api.ping with App"
                                  + " bankbote is not installed"))))));

  private final FakeHttpServer server;
  private final String token;
  private final List<BankAccount> bankAccounts = new CopyOnWriteArrayList<>();
  private final List<ObjectNode> transactions = new CopyOnWriteArrayList<>();
  private final AtomicInteger sequence = new AtomicInteger();
  private volatile boolean keepsTransactionId = true;
  private volatile boolean submitsOnInsert = true;
  private volatile Function<Request, Response> override = request -> null;
  private final List<ObjectNode> files = new CopyOnWriteArrayList<>();
  private final Map<String, byte[]> contents = new ConcurrentHashMap<>();
  private final Set<String> refusedBankAccounts = ConcurrentHashMap.newKeySet();
  private volatile boolean refusesFolders;
  private volatile UnaryOperator<ObjectNode> keepFileAs = UnaryOperator.identity();
  private volatile Integer appApi;
  private volatile List<String> appFields;
  private volatile long maxRequestSize = 25L * 1024 * 1024;
  private final List<ObjectNode> bankStatements = new CopyOnWriteArrayList<>();
  private final Map<String, byte[]> statementContents = new ConcurrentHashMap<>();
  private final Set<String> refusedStatementAccounts = ConcurrentHashMap.newKeySet();
  private volatile UnaryOperator<ObjectNode> keepStatementAs = UnaryOperator.identity();

  public FakeErpNext(String apiKey, String apiSecret) {
    this.token = "token " + apiKey + ":" + apiSecret;
    this.server = FakeHttpServer.http().handler(this::handle);
  }

  public FakeHttpServer server() {
    return server;
  }

  public FakeErpNext bankAccount(String name, String iban, boolean companyAccount) {
    bankAccounts.add(new BankAccount(name, iban, companyAccount));
    return this;
  }

  /** A bank account without an IBAN, known by the field {@code bank_account_no}. */
  public FakeErpNext bankAccountNo(String name, String bankAccountNo, boolean companyAccount) {
    bankAccounts.add(new BankAccount(name, "", bankAccountNo, companyAccount));
    return this;
  }

  /** Lets the next answers come from {@code handler} where it returns a response. */
  public FakeErpNext override(Function<Request, Response> handler) {
    this.override = handler;
    return this;
  }

  /** Makes the fake drop {@code transaction_id} on insert, as a read-only field could be. */
  public FakeErpNext dropTransactionId() {
    this.keepsTransactionId = false;
    return this;
  }

  /** Makes the fake keep inserted documents as drafts, whatever their docstatus. */
  public FakeErpNext insertAsDraft() {
    this.submitsOnInsert = false;
    return this;
  }

  /** Adds a folder of the file manager, such as {@code Home/Kontoauszüge}. */
  public FakeErpNext folder(String path) {
    ObjectNode doc = JSON.createObjectNode();
    doc.put("name", path);
    doc.put("file_name", path.substring(path.lastIndexOf('/') + 1));
    doc.put("is_folder", 1);
    doc.put("folder", path.substring(0, path.lastIndexOf('/')));
    files.add(doc);
    return this;
  }

  /** Adds a file that is no folder under the given name, such as a folder would have. */
  public FakeErpNext plainFile(String path) {
    ObjectNode doc = JSON.createObjectNode();
    doc.put("name", path);
    doc.put("is_folder", 0);
    files.add(doc);
    return this;
  }

  /** Lets the service user create no folders, as a role without File create would. */
  public FakeErpNext refuseFolders() {
    this.refusesFolders = true;
    return this;
  }

  /** Refuses to attach files to a bank account, as without write access to it. */
  public FakeErpNext refuseAttachmentsTo(String bankAccount) {
    refusedBankAccounts.add(bankAccount);
    return this;
  }

  /** Changes each attached file before the fake keeps it and answers with it. */
  public FakeErpNext keepFileAs(UnaryOperator<ObjectNode> change) {
    this.keepFileAs = change;
    return this;
  }

  /** Installs the Bankbote app with API 1. */
  public FakeErpNext withApp() {
    return withApp(1);
  }

  /** Installs the Bankbote app with the given version of its API and the fields of this release. */
  public FakeErpNext withApp(int api) {
    return withApp(api, APP_FIELDS);
  }

  /**
   * Installs the Bankbote app with the given version of its API and the fields it names, or with
   * null an app older than the fields, whose ping names none.
   */
  public FakeErpNext withApp(int api, List<String> fields) {
    this.appApi = api;
    this.appFields = fields;
    return this;
  }

  /**
   * Cuts off a request to {@code deliver_statement} above this many bytes with HTTP 413, as Frappe
   * does with {@code max_file_size} of the site configuration (25 MB unless set) before the app
   * sees it.
   */
  public FakeErpNext maxRequestSize(long bytes) {
    this.maxRequestSize = bytes;
    return this;
  }

  /** Refuses statements of a bank account, as without read access to it or the role of the app. */
  public FakeErpNext refuseStatementsFor(String bankAccount) {
    refusedStatementAccounts.add(bankAccount);
    return this;
  }

  /** Changes each new Bank Statement before the fake keeps it and answers with it. */
  public FakeErpNext keepStatementAs(UnaryOperator<ObjectNode> change) {
    this.keepStatementAs = change;
    return this;
  }

  /** The Bank Statements the app holds. */
  public List<ObjectNode> bankStatements() {
    return List.copyOf(bankStatements);
  }

  /** The content of the file of a Bank Statement. */
  public byte[] statementContent(String name) {
    return statementContents.get(name);
  }

  /** Removes a Bank Statement and its file, as a person deleting it in the desk would. */
  public FakeErpNext deleteStatement(String name) {
    bankStatements.removeIf(doc -> doc.get("name").asString().equals(name));
    statementContents.remove(name);
    return this;
  }

  /** The files and folders the fake holds. */
  public List<ObjectNode> files() {
    return List.copyOf(files);
  }

  /** The attached files, which are no folders. */
  public List<ObjectNode> attachments() {
    return files.stream().filter(doc -> doc.path("is_folder").asInt() == 0).toList();
  }

  /** The content of an attached file. */
  public byte[] content(String name) {
    return contents.get(name);
  }

  /** Removes a File document, as a person deleting the attachment would. */
  public FakeErpNext deleteFile(String name) {
    files.removeIf(doc -> doc.get("name").asString().equals(name));
    return this;
  }

  /**
   * Adds a bank transaction as it would stand in the database, with further fields such as the
   * {@code description} an earlier version of Bankbote wrote.
   */
  public FakeErpNext existing(
      String transactionId, String bankAccount, int docstatus, Map<String, String> fields) {
    existing(transactionId, bankAccount, docstatus);
    fields.forEach(transactions.getLast()::put);
    return this;
  }

  /** Adds a bank transaction as it would stand in the database. */
  public FakeErpNext existing(String transactionId, String bankAccount, int docstatus) {
    ObjectNode doc = JSON.createObjectNode();
    doc.put("name", "ACC-BTN-2026-" + String.format("%05d", sequence.incrementAndGet()));
    doc.put("transaction_id", transactionId);
    doc.put("bank_account", bankAccount);
    doc.put("docstatus", docstatus);
    transactions.add(doc);
    return this;
  }

  public List<ObjectNode> transactions() {
    return List.copyOf(transactions);
  }

  public List<Request> requests() {
    return server.requests();
  }

  private Response handle(Request request) throws Exception {
    Response overridden = override.apply(request);
    if (overridden != null) {
      return overridden;
    }
    if (!token.equals(request.header("Authorization"))) {
      return Response.json(401, "{\"exc_type\":\"AuthenticationError\"}");
    }
    String path = request.uri().getRawPath();
    Map<String, String> query = query(request.uri().getRawQuery());
    if (request.method().equals("GET") && path.equals("/api/resource/Bank%20Account")) {
      return list(
          bankAccounts.stream()
              .filter(account -> matches(account, query))
              .map(account -> {
                ObjectNode node = JSON.createObjectNode();
                node.put("name", account.name());
                node.put("iban", account.iban());
                if (requested(query, "bank_account_no")) {
                  node.put("bank_account_no", account.bankAccountNo());
                }
                return node;
              })
              .toList(),
          query);
    }
    if (request.method().equals("GET") && path.equals("/api/resource/Bank%20Transaction")) {
      return list(transactions.stream().filter(doc -> matches(doc, query)).toList(), query);
    }
    if (request.method().equals("POST") && path.equals("/api/resource/Bank%20Transaction")) {
      ObjectNode doc = (ObjectNode) JSON.readTree(request.body());
      doc.put("name", "ACC-BTN-2026-" + String.format("%05d", sequence.incrementAndGet()));
      if (!keepsTransactionId) {
        doc.remove("transaction_id");
      }
      if (!submitsOnInsert) {
        doc.put("docstatus", 0);
      }
      List<String> custom = appApi == null || appFields == null ? List.of() : appFields;
      doc.retain(
          doc.propertyNames().stream()
              .filter(field ->
                  field.equals("name") || STOCK_FIELDS.contains(field) || custom.contains(field))
              .toList());
      transactions.add(doc);
      return Response.json(200, JSON.writeValueAsString(Map.of("data", doc)));
    }
    if (path.equals("/api/method/bankbote.api.ping")) {
      if (appApi == null) {
        return Response.json(417, APP_NOT_INSTALLED);
      }
      if (!request.method().equals("GET")) {
        return Response.json(403, "{\"exc_type\":\"PermissionError\"}");
      }
      Map<String, Object> message = new LinkedHashMap<>();
      message.put("app", "bankbote");
      message.put("version", "0.6.0.dev0");
      message.put("api", appApi);
      if (appFields != null) {
        message.put("bank_transaction_fields", appFields);
      }
      return Response.json(200, JSON.writeValueAsString(Map.of("message", message)));
    }
    if (request.method().equals("GET") && path.equals("/api/resource/Bank%20Statement")) {
      if (appApi == null) {
        return Response.json(403, "{\"exc_type\":\"PermissionError\"}");
      }
      return list(bankStatements.stream().filter(doc -> matches(doc, query)).toList(), query);
    }
    if (path.equals("/api/method/bankbote.api.deliver_statement")) {
      if (appApi == null) {
        return Response.json(417, APP_NOT_INSTALLED);
      }
      if (!request.method().equals("POST")) {
        return Response.json(403, "{\"exc_type\":\"PermissionError\"}");
      }
      if (request.bytes().length > maxRequestSize) {
        return new Response(413, "text/html", "<h1>Request Entity Too Large</h1>", Map.of());
      }
      return deliverStatement(request);
    }
    if (request.method().equals("GET") && path.equals("/api/resource/File")) {
      return list(files.stream().filter(doc -> matches(doc, query)).toList(), query);
    }
    String filePrefix = "/api/resource/File/";
    if (request.method().equals("GET") && path.startsWith(filePrefix)) {
      String name = URLDecoder.decode(path.substring(filePrefix.length()), StandardCharsets.UTF_8);
      for (ObjectNode doc : files) {
        if (doc.get("name").asString().equals(name)) {
          return Response.json(200, JSON.writeValueAsString(Map.of("data", doc)));
        }
      }
      return Response.json(404, "{\"exc_type\":\"DoesNotExistError\"}");
    }
    if (request.method().equals("POST")
        && path.equals("/api/method/frappe.core.api.file.create_new_folder")) {
      if (refusesFolders) {
        return Response.json(403, "{\"exc_type\":\"PermissionError\"}");
      }
      JsonNode body = JSON.readTree(request.body());
      String folder = body.get("folder").asString();
      String name = folder + "/" + body.get("file_name").asString();
      folder(name);
      return Response.json(200, JSON.writeValueAsString(Map.of("message", files.getLast())));
    }
    if (request.method().equals("POST") && path.equals("/api/method/frappe.client.attach_file")) {
      JsonNode body = JSON.readTree(request.body());
      String bankAccount = body.get("docname").asString();
      if (refusedBankAccounts.contains(bankAccount)) {
        return Response.json(403, "{\"exc_type\":\"PermissionError\"}");
      }
      byte[] content = Base64.getDecoder().decode(body.get("filedata").asString());
      boolean isPrivate = body.get("is_private").asInt() == 1;
      ObjectNode doc = JSON.createObjectNode();
      doc.put("name", String.format("file%05d", sequence.incrementAndGet()));
      doc.put("file_name", body.get("filename").asString());
      doc.put("content_hash", md5(content));
      doc.put("is_private", isPrivate ? 1 : 0);
      doc.put(
          "file_url",
          (isPrivate ? "/private/files/" : "/files/") + body.get("filename").asString());
      doc.put("attached_to_doctype", body.get("doctype").asString());
      doc.put("attached_to_name", bankAccount);
      doc.put("folder", body.get("folder").asString());
      doc.put("is_folder", 0);
      ObjectNode kept = keepFileAs.apply(doc);
      contents.put(kept.get("name").asString(), content);
      files.add(kept);
      return Response.json(200, JSON.writeValueAsString(Map.of("message", kept)));
    }
    String prefix = "/api/resource/Bank%20Transaction/";
    if (request.method().equals("PUT") && path.startsWith(prefix)) {
      String name = URLDecoder.decode(path.substring(prefix.length()), StandardCharsets.UTF_8);
      for (ObjectNode doc : transactions) {
        if (doc.get("name").asString().equals(name)) {
          JsonNode update = JSON.readTree(request.body());
          doc.put("docstatus", update.get("docstatus").asInt());
          return Response.json(200, JSON.writeValueAsString(Map.of("data", doc)));
        }
      }
      return Response.json(404, "{\"exc_type\":\"DoesNotExistError\"}");
    }
    return Response.json(404, "{}");
  }

  /**
   * {@code bankbote.api.deliver_statement}: the checks, the identity by bank account and SHA-256,
   * and the answer as the contract of the app gives them.
   */
  private Response deliverStatement(Request request) {
    Map<String, Part> form = multipart(request);
    if (form == null || !form.containsKey("bank_account")) {
      return validationError();
    }
    String bankAccount = form.get("bank_account").text();
    BankAccount account =
        bankAccounts.stream()
            .filter(candidate -> candidate.name().equals(bankAccount))
            .findFirst()
            .orElse(null);
    if (account == null) {
      return Response.json(404, "{\"exc_type\":\"DoesNotExistError\"}");
    }
    if (refusedStatementAccounts.contains(bankAccount)) {
      return Response.json(403, "{\"exc_type\":\"PermissionError\"}");
    }
    Part file = form.get("file");
    Part sourcePath = form.get("source_path");
    if (!account.companyAccount()
        || !inRange(form.get("statement_year"), 1000, 9999)
        || !inRange(form.get("statement_number"), 1, 999_999_999)
        || (sourcePath != null && !validSourcePath(sourcePath.text()))
        || file == null
        || file.content().length == 0
        || !validFileName(file.fileName())) {
      return validationError();
    }
    // The app catches the error of the PDF check of Frappe and refuses the file itself.
    if (file.fileName().toLowerCase(java.util.Locale.ROOT).endsWith(".pdf")
        && !new String(file.content(), StandardCharsets.ISO_8859_1).startsWith("%PDF-")) {
      return validationError();
    }
    String hash = sha256(file.content());
    for (ObjectNode doc : bankStatements) {
      if (doc.get("bank_account").asString().equals(bankAccount)
          && doc.get("content_sha256").asString().equals(hash)) {
        return statementAnswer(doc, false);
      }
    }
    ObjectNode doc = JSON.createObjectNode();
    doc.put("name", documentName());
    doc.put("bank_account", bankAccount);
    doc.put("content_sha256", hash);
    doc.put("file_name", file.fileName());
    doc.put("file_url", "/private/files/" + file.fileName());
    doc.put("is_private", 1);
    doc.put("source_path", sourcePath == null ? "" : sourcePath.text());
    doc.put("statement_year", number(form.get("statement_year")));
    doc.put("statement_number", number(form.get("statement_number")));
    ObjectNode kept = keepStatementAs.apply(doc);
    statementContents.put(kept.get("name").asString(), file.content());
    bankStatements.add(kept);
    return statementAnswer(kept, true);
  }

  private static Response statementAnswer(ObjectNode doc, boolean created) {
    Map<String, Object> message = new LinkedHashMap<>();
    message.put("name", doc.get("name").asString());
    message.put("created", created);
    message.put("bank_account", doc.get("bank_account").asString());
    message.put("content_sha256", doc.get("content_sha256").asString());
    message.put("file_url", doc.get("file_url").asString());
    message.put("is_private", doc.get("is_private").asInt());
    return Response.json(200, JSON.writeValueAsString(Map.of("message", message)));
  }

  private static Response validationError() {
    return Response.json(417, "{\"exc_type\":\"ValidationError\"}");
  }

  /** Absent or empty is unknown; a value that is given must lie in its range, 0 included. */
  private static boolean inRange(Part part, int from, int to) {
    if (part == null || part.text().isBlank()) {
      return true;
    }
    String text = part.text().strip();
    if (!text.matches("[0-9]{1,10}")) {
      return false;
    }
    long value = Long.parseLong(text);
    return value >= from && value <= to;
  }

  private static boolean validFileName(String name) {
    return name != null
        && !name.isBlank()
        && !name.contains("/")
        && !name.contains("\\")
        && !name.equals(".")
        && !name.equals("..")
        && !CONTROL.matcher(name).find()
        && name.length() <= 140;
  }

  private static boolean validSourcePath(String path) {
    if (path.isBlank()) {
      return true;
    }
    List<String> parts = List.of(path.replace('\\', '/').split("/", -1));
    return !path.startsWith("/")
        && !path.startsWith("\\")
        && !parts.contains("..")
        && !parts.contains("")
        && !CONTROL.matcher(path).find()
        && path.length() <= 140;
  }

  /** Like the app, a random name of ten characters. */
  private static String documentName() {
    String letters = "abcdefghijklmnopqrstuvwxyz0123456789";
    StringBuilder name = new StringBuilder();
    for (int i = 0; i < 10; i++) {
      name.append(letters.charAt(java.util.concurrent.ThreadLocalRandom.current().nextInt(36)));
    }
    return name.toString();
  }

  private static int number(Part part) {
    return part == null || part.text().isBlank() ? 0 : Integer.parseInt(part.text().strip());
  }

  /**
   * The parts of a body of {@code multipart/form-data}, by name, or null when the request has none;
   * a file name in {@code filename*} (RFC 5987) takes precedence over {@code filename}.
   */
  public static Map<String, Part> multipart(Request request) {
    String type = request.header("Content-Type");
    String prefix = "multipart/form-data; boundary=";
    if (type == null || !type.startsWith(prefix)) {
      return null;
    }
    String boundary = "--" + type.substring(prefix.length());
    String raw = new String(request.bytes(), StandardCharsets.ISO_8859_1);
    Map<String, Part> parts = new LinkedHashMap<>();
    int at = raw.indexOf(boundary);
    while (at >= 0 && !raw.startsWith("--", at + boundary.length())) {
      int start = at + boundary.length() + 2;
      int end = raw.indexOf("\r\n" + boundary, start);
      String part = raw.substring(start, end);
      int split = part.indexOf("\r\n\r\n");
      String disposition =
          part.substring(0, split)
              .lines()
              .filter(line -> line.startsWith("Content-Disposition: form-data"))
              .findFirst()
              .orElseThrow();
      String name = parameter(disposition, ";\\s*name=\"([^\"]*)\"");
      String encoded = parameter(disposition, ";\\s*filename\\*=UTF-8''([^;\\s]+)");
      String fileName =
          encoded != null
              ? percentDecoded(encoded)
              : utf8(parameter(disposition, ";\\s*filename=\"([^\"]*)\""));
      parts.put(
          utf8(name),
          new Part(fileName, part.substring(split + 4).getBytes(StandardCharsets.ISO_8859_1)));
      at = end + 2;
    }
    return parts;
  }

  private static String parameter(String header, String regex) {
    java.util.regex.Matcher matcher = java.util.regex.Pattern.compile(regex).matcher(header);
    return matcher.find() ? matcher.group(1) : null;
  }

  private static String utf8(String latin1) {
    return latin1 == null
        ? null
        : new String(latin1.getBytes(StandardCharsets.ISO_8859_1), StandardCharsets.UTF_8);
  }

  private static String percentDecoded(String text) {
    ByteBuffer bytes = ByteBuffer.allocate(text.length());
    for (int i = 0; i < text.length(); i++) {
      char c = text.charAt(i);
      if (c == '%') {
        bytes.put((byte) Integer.parseInt(text.substring(i + 1, i + 3), 16));
        i += 2;
      } else {
        bytes.put((byte) c);
      }
    }
    return new String(bytes.array(), 0, bytes.position(), StandardCharsets.UTF_8);
  }

  /** The SHA-256 of a content in lower-case hexadecimal, as the Bankbote app stores it. */
  public static String sha256(byte[] content) {
    try {
      return HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256").digest(content));
    } catch (NoSuchAlgorithmException e) {
      throw new IllegalStateException(e);
    }
  }

  /** The MD5 of a content in hexadecimal, as Frappe stores it in {@code content_hash}. */
  public static String md5(byte[] content) {
    try {
      return HexFormat.of().formatHex(MessageDigest.getInstance("MD5").digest(content));
    } catch (NoSuchAlgorithmException e) {
      throw new IllegalStateException(e);
    }
  }

  private Response list(List<? extends JsonNode> rows, Map<String, String> query) {
    int start = Integer.parseInt(query.getOrDefault("limit_start", "0"));
    int length = Integer.parseInt(query.getOrDefault("limit_page_length", "20"));
    List<JsonNode> page =
        new ArrayList<>(
            rows.subList(Math.min(start, rows.size()), Math.min(start + length, rows.size())));
    return Response.json(200, JSON.writeValueAsString(Map.of("data", page)));
  }

  private static Map<String, String> query(String raw) {
    Map<String, String> query = new HashMap<>();
    if (raw != null) {
      for (String pair : raw.split("&")) {
        String[] parts = pair.split("=", 2);
        query.put(
            URLDecoder.decode(parts[0], StandardCharsets.UTF_8),
            parts.length > 1 ? URLDecoder.decode(parts[1], StandardCharsets.UTF_8) : "");
      }
    }
    return query;
  }

  private static boolean matches(BankAccount account, Map<String, String> query) {
    Map<String, Object> fields = new LinkedHashMap<>();
    fields.put("is_company_account", account.companyAccount() ? 1 : 0);
    fields.put("iban", account.iban());
    fields.put("bank_account_no", account.bankAccountNo());
    fields.put("name", account.name());
    return matches(fields, query);
  }

  /** Frappe answers only the fields a list asks for. */
  private static boolean requested(Map<String, String> query, String field) {
    String fields = query.get("fields");
    if (fields == null) {
      return false;
    }
    for (JsonNode name : JSON.readTree(fields)) {
      if (name.asString().equals(field)) {
        return true;
      }
    }
    return false;
  }

  private static boolean matches(ObjectNode doc, Map<String, String> query) {
    Map<String, Object> fields = new LinkedHashMap<>();
    doc.properties()
        .forEach(entry ->
            fields.put(
                entry.getKey(),
                entry.getValue().isNumber()
                    ? entry.getValue().asInt()
                    : entry.getValue().asString()));
    return matches(fields, query);
  }

  private static boolean matches(Map<String, Object> fields, Map<String, String> query) {
    String filters = query.get("filters");
    if (filters == null) {
      return true;
    }
    for (JsonNode filter : JSON.readTree(filters)) {
      Object value = fields.get(filter.get(0).asString());
      String operator = filter.get(1).asString();
      JsonNode expected = filter.get(2);
      boolean ok =
          switch (operator) {
            case "=" ->
                expected.isNumber()
                    ? value instanceof Integer number && number == expected.asInt()
                    : expected.asString().equals(String.valueOf(value));
            case "in" -> {
              boolean found = false;
              for (JsonNode candidate : expected) {
                found |= candidate.asString().equals(String.valueOf(value));
              }
              yield found;
            }
            default -> throw new IllegalArgumentException("operator " + operator);
          };
      if (!ok) {
        return false;
      }
    }
    return true;
  }

  @Override
  public void close() {
    server.close();
  }
}
