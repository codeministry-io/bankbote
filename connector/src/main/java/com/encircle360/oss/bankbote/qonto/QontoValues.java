package com.encircle360.oss.bankbote.qonto;

import java.math.BigDecimal;
import java.nio.charset.StandardCharsets;
import java.time.Duration;
import java.time.Instant;
import java.time.OffsetDateTime;
import java.time.format.DateTimeParseException;
import java.util.ArrayList;
import java.util.Currency;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Set;
import java.util.regex.Pattern;
import tools.jackson.core.JacksonException;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

/**
 * Reads the values of Qonto's Business API strictly: what is not as Qonto documents it is refused
 * with a reason that names the field and never its content. The documents are named in {@code
 * docs/qonto.md}.
 */
final class QontoValues {

  /** A UUID as Qonto writes the {@code id} of a bank account and of a transaction. */
  static final Pattern UUID = Pattern.compile("[0-9a-fA-F]{8}(-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}");

  /** The length of a field of type Data in Frappe, which takes the reference of a row. */
  static final int REFERENCE_LENGTH = 140;

  static final String COMPLETED = "completed";
  static final String PENDING = "pending";
  static final String DECLINED = "declined";
  static final String REVERSED = "reversed";

  /**
   * The nested objects of a transaction that name the account of the counterparty, in the order
   * they are asked.
   */
  private static final List<String> COUNTERPARTY_PARTS =
      List.of("transfer", "income", "swift_income", "direct_debit", "direct_debit_collection");

  private static final Pattern DATE_TIME =
      Pattern.compile(
          "[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}([.][0-9]{1,9})?(Z|[+-][0-9]{2}:[0-9]{2})");
  private static final Pattern CURRENCY = Pattern.compile("[A-Z]{3}");
  private static final Pattern ERROR_CODE = Pattern.compile("[a-z0-9_]{1,64}");
  private static final Pattern SECONDS = Pattern.compile("[0-9]{1,9}");
  private static final Pattern SPACES =
      Pattern.compile("[\\s\\p{Cntrl}]+", Pattern.UNICODE_CHARACTER_CLASS);
  private static final JsonMapper JSON = JsonMapper.builder().build();

  /** What the purpose line of an amount in another currency begins with. */
  private static final String ORIGINAL = "Original amount: ";

  private QontoValues() {}

  /** The decimals of a currency, by which Qonto's cents are counted. */
  static int fractionDigits(String currency) {
    if (currency != null && CURRENCY.matcher(currency).matches()) {
      try {
        int digits = Currency.getInstance(currency).getDefaultFractionDigits();
        if (digits >= 0) {
          return digits;
        }
      } catch (IllegalArgumentException e) {
        // falls through to the refusal below
      }
    }
    throw new IllegalArgumentException("not an ISO 4217 currency code with fixed decimals");
  }

  /** An ISO 8601 date and time with seconds and offset, as Qonto writes its times in UTC. */
  static Instant instant(JsonNode node, String what) {
    String text = node != null && node.isString() ? node.stringValue() : "";
    if (DATE_TIME.matcher(text).matches()) {
      try {
        return OffsetDateTime.parse(text).toInstant();
      } catch (DateTimeParseException e) {
        // falls through to the refusal below
      }
    }
    throw new IllegalArgumentException(what + " is no ISO 8601 date and time");
  }

  /** The bank accounts of the answer of {@code GET /v2/organization}. */
  static List<QontoAccount> accounts(JsonNode answer) {
    JsonNode list = answer.path("organization").path("bank_accounts");
    if (!list.isArray()) {
      throw new IllegalArgumentException("without a list of bank accounts");
    }
    List<QontoAccount> accounts = new ArrayList<>();
    for (JsonNode node : list) {
      accounts.add(
          new QontoAccount(
              text(node, "id"),
              text(node, "iban"),
              text(node, "currency"),
              node.path("is_external_account").asBoolean(false),
              text(node, "status").equals("closed")));
    }
    return accounts;
  }

  /** The {@code status} of a row, empty when it names none. */
  static String status(JsonNode row) {
    return text(row, "status");
  }

  /**
   * A completed transaction of the bank account. The amount comes from {@code amount_cents}, a
   * whole number, and the decimals of the currency, never from the floating point {@code amount};
   * {@code side} gives its sign.
   *
   * @param accountId the id of the bank account the row was asked for
   * @param currency the currency of that account
   */
  static QontoTransaction transaction(JsonNode row, String accountId, String currency) {
    if (!row.isObject()) {
      throw new IllegalArgumentException("is not an object");
    }
    String id = text(row, "id");
    if (!UUID.matcher(id).matches()) {
      throw new IllegalArgumentException("has no id that is a UUID");
    }
    if (!accountId.equalsIgnoreCase(text(row, "bank_account_id"))) {
      throw new IllegalArgumentException("belongs to another bank account");
    }
    if (!COMPLETED.equals(status(row))) {
      throw new IllegalArgumentException("status is not completed");
    }
    Instant settledAt = instant(row.get("settled_at"), "settled_at");
    Instant createdAt = instant(row.get("created_at"), "created_at");
    if (!currency.equals(text(row, "currency"))) {
      throw new IllegalArgumentException("currency is not the currency of the account");
    }
    JsonNode cents = row.get("amount_cents");
    if (cents == null
        || !cents.isIntegralNumber()
        || !cents.canConvertToLong()
        || cents.longValue() < 0) {
      throw new IllegalArgumentException("amount_cents is no whole number of zero or more");
    }
    BigDecimal amount = BigDecimal.valueOf(cents.longValue(), fractionDigits(currency));
    String side = text(row, "side");
    if (side.equals("debit")) {
      amount = amount.negate();
    } else if (!side.equals("credit")) {
      throw new IllegalArgumentException("side is neither credit nor debit");
    }
    String humanId = clean(text(row, "transaction_id"));
    return new QontoTransaction(
        id,
        createdAt,
        settledAt,
        amount,
        clean(text(row, "operation_type")),
        clean(text(row, "label")),
        clean(text(row, "reference")),
        clean(text(row, "note")),
        humanId.length() > REFERENCE_LENGTH ? "" : humanId,
        counterpartyIban(row),
        settledBalance(row, currency),
        original(row, currency));
  }

  /**
   * The balance of the account after the transaction from {@code settled_balance_cents}, a whole
   * number that may be negative, never from the floating point {@code settled_balance}. Null when
   * the field is missing or anything else: the balance check then leaves the account unchecked, and
   * the row is delivered all the same.
   */
  private static BigDecimal settledBalance(JsonNode row, String currency) {
    JsonNode cents = row.get("settled_balance_cents");
    if (cents == null || !cents.isIntegralNumber() || !cents.canConvertToLong()) {
      return null;
    }
    return BigDecimal.valueOf(cents.longValue(), fractionDigits(currency));
  }

  /**
   * The amount in the currency of the payment when that is not the currency of the account, as
   * {@code 12.34 USD}, from {@code local_amount_cents} and {@code local_currency}. Empty when the
   * currencies are equal, and also when either field is missing or cannot be read strictly: the
   * line is an addition to the purpose and never a reason to refuse the row.
   */
  private static String original(JsonNode row, String currency) {
    String local = text(row, "local_currency");
    JsonNode cents = row.get("local_amount_cents");
    if (local.equals(currency)
        || cents == null
        || !cents.isIntegralNumber()
        || !cents.canConvertToLong()
        || cents.longValue() < 0) {
      return "";
    }
    try {
      return BigDecimal.valueOf(cents.longValue(), fractionDigits(local)).toPlainString()
          + " "
          + local;
    } catch (IllegalArgumentException e) {
      return "";
    }
  }

  /**
   * The account of the counterparty from the first nested object that marks it as an IBAN; an
   * account in another format is left out, since nothing says what it is.
   */
  private static String counterpartyIban(JsonNode row) {
    for (String part : COUNTERPARTY_PARTS) {
      JsonNode nested = row.path(part);
      if (text(nested, "counterparty_account_number_format").equals("IBAN")) {
        return clean(text(nested, "counterparty_account_number"));
      }
    }
    return "";
  }

  /**
   * The purpose of a row, one value per line in a fixed order: the reference of the payment, the
   * note, Qonto's kind of operation and, for a payment in another currency than the account, the
   * original amount. Empty lines fall away and equal lines appear once.
   */
  static String purpose(QontoTransaction transaction) {
    Set<String> lines = new LinkedHashSet<>();
    lines.add(transaction.reference());
    lines.add(transaction.note());
    lines.add(transaction.operationType());
    lines.add(transaction.original().isEmpty() ? "" : ORIGINAL + transaction.original());
    lines.remove("");
    return String.join("\n", lines);
  }

  /** A text without control characters and line breaks, so no value can forge a line. */
  static String clean(String value) {
    return SPACES.matcher(value).replaceAll(" ").strip();
  }

  /**
   * The {@code code} of the first error of an answer, with a leading space; empty when the body
   * names none in the form Qonto documents.
   */
  static String errorCode(byte[] body) {
    JsonNode code;
    try {
      code =
          JSON.readTree(new String(body, StandardCharsets.UTF_8))
              .path("errors")
              .path(0)
              .path("code");
    } catch (JacksonException e) {
      return "";
    }
    return code.isString() && ERROR_CODE.matcher(code.stringValue()).matches()
        ? " " + code.stringValue()
        : "";
  }

  /**
   * The wait a {@code Retry-After} header asks for in seconds, as Qonto documents it for HTTP 503,
   * or null when there is none Bankbote can read.
   */
  static Duration retryAfter(String header) {
    if (header == null || !SECONDS.matcher(header.strip()).matches()) {
      return null;
    }
    return Duration.ofSeconds(Long.parseLong(header.strip()));
  }

  private static String text(JsonNode node, String field) {
    JsonNode value = node.get(field);
    return value != null && value.isString() ? value.stringValue() : "";
  }
}
