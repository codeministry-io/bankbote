package com.encircle360.oss.bankbote.paypal;

import java.math.BigDecimal;
import java.math.RoundingMode;
import java.time.Duration;
import java.time.Instant;
import java.time.OffsetDateTime;
import java.time.ZonedDateTime;
import java.time.format.DateTimeFormatter;
import java.time.format.DateTimeParseException;
import java.util.ArrayList;
import java.util.Currency;
import java.util.HashSet;
import java.util.List;
import java.util.Locale;
import java.util.Objects;
import java.util.Set;
import java.util.regex.Pattern;
import java.util.stream.Collectors;
import java.util.stream.Stream;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.node.JsonNodeFactory;

/**
 * Reads the values of PayPal's Transaction Search v1 as its OpenAPI document defines them: money as
 * an object of {@code currency_code} and a {@code value} string matching {@code
 * ^((-?[0-9]+)|(-?([0-9]+)?[.][0-9]+))$}, times as RFC 3339 {@code date_time} with seconds and an
 * offset. Anything else is refused rather than guessed, and no reason names the content it refused.
 */
final class PayPalValues {

  /** {@code account_id} of the specification: the payer id of an account. */
  static final Pattern ACCOUNT_ID = Pattern.compile("[2-9A-HJ-NP-Z]{13}");

  private static final Pattern DECIMAL = Pattern.compile("-?[0-9]+|-?[0-9]*\\.[0-9]+");
  private static final int MAX_DECIMAL_LENGTH = 32;
  private static final Pattern DATE_TIME =
      Pattern.compile(
          "[0-9]{4}-[0-9]{2}-[0-9]{2}[Tt][0-9]{2}:[0-9]{2}:[0-9]{2}(\\.[0-9]+)?([Zz]|[+-][0-9]{2}:[0-9]{2})");
  private static final Pattern CURRENCY = Pattern.compile("[A-Z]{3}");
  private static final Pattern TRANSACTION_ID = Pattern.compile("[a-zA-Z0-9_]{1,24}");
  private static final Pattern EVENT_CODE = Pattern.compile("[a-zA-Z0-9]{1,5}");
  private static final Pattern SECONDS = Pattern.compile("[0-9]{1,9}");

  /**
   * The currencies PayPal's list of currency codes marks as zero-digit, although ISO 4217 gives HUF
   * and TWD two decimals.
   */
  private static final Set<String> ZERO_DIGITS = Set.of("HUF", "JPY", "TWD");

  private PayPalValues() {}

  /** The decimals PayPal uses for a currency. */
  static int fractionDigits(String currency) {
    if (currency != null && CURRENCY.matcher(currency).matches()) {
      if (ZERO_DIGITS.contains(currency)) {
        return 0;
      }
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

  /** A money object, exact at the decimals of its currency. */
  static PayPalAmount amount(JsonNode money, String what) {
    if (money == null || !money.isObject()) {
      throw new IllegalArgumentException(what + " is not an object of currency and value");
    }
    JsonNode currencyNode = money.get("currency_code");
    String currency =
        currencyNode != null && currencyNode.isString() ? currencyNode.stringValue() : null;
    int digits;
    try {
      digits = fractionDigits(currency);
    } catch (IllegalArgumentException e) {
      throw new IllegalArgumentException(
          what + " has no ISO 4217 currency code with fixed decimals");
    }
    JsonNode valueNode = money.get("value");
    String value = valueNode != null && valueNode.isString() ? valueNode.stringValue() : "";
    if (value.length() > MAX_DECIMAL_LENGTH || !DECIMAL.matcher(value).matches()) {
      throw new IllegalArgumentException(what + " is not a decimal number as specified");
    }
    try {
      return new PayPalAmount(
          new BigDecimal(value).setScale(digits, RoundingMode.UNNECESSARY), currency);
    } catch (ArithmeticException e) {
      throw new IllegalArgumentException(what + " has more decimals than its currency");
    }
  }

  /** An RFC 3339 date and time with seconds and offset, as an instant. */
  static Instant instant(JsonNode node, String what) {
    String text = node != null && node.isString() ? node.stringValue() : "";
    if (DATE_TIME.matcher(text).matches()) {
      try {
        return OffsetDateTime.parse(text.toUpperCase(Locale.ROOT)).toInstant();
      } catch (DateTimeParseException e) {
        // falls through to the refusal below
      }
    }
    throw new IllegalArgumentException(what + " is not an RFC 3339 date and time");
  }

  /** {@link #instant} for a field that may be left out, null then. */
  static Instant optionalInstant(JsonNode node, String what) {
    return node == null || node.isNull() ? null : instant(node, what);
  }

  /** A string field; empty when left out. */
  static String text(JsonNode parent, String field) {
    JsonNode node = parent.get(field);
    if (node == null || node.isNull()) {
      return "";
    }
    if (!node.isString()) {
      throw new IllegalArgumentException(field + " is not a string");
    }
    return node.stringValue();
  }

  /** The initiation of a record, read first to tell whether it lies in the range. */
  static Instant initiation(JsonNode detail) {
    return instant(info(detail).get("transaction_initiation_date"), "transaction_initiation_date");
  }

  /** A record of {@code transaction_details}. */
  static PayPalTransaction transaction(JsonNode detail) {
    JsonNode info = info(detail);
    JsonNode payer = detail.get("payer_info");
    if (payer == null || payer.isNull()) {
      payer = JsonNodeFactory.instance.objectNode();
    } else if (!payer.isObject()) {
      throw new IllegalArgumentException("payer_info is not an object");
    }
    String id = text(info, "transaction_id");
    if (!TRANSACTION_ID.matcher(id).matches()) {
      throw new IllegalArgumentException("transaction_id is missing or not as specified");
    }
    String eventCode = text(info, "transaction_event_code");
    if (!EVENT_CODE.matcher(eventCode).matches()) {
      throw new IllegalArgumentException("transaction_event_code is missing or not as specified");
    }
    PayPalAmount amount = amount(info.get("transaction_amount"), "transaction_amount");
    JsonNode feeNode = info.get("fee_amount");
    PayPalAmount fee = feeNode == null || feeNode.isNull() ? null : amount(feeNode, "fee_amount");
    if (fee != null && !fee.currency().equals(amount.currency())) {
      throw new IllegalArgumentException("fee_amount is in another currency than the amount");
    }
    String counterparty = text(info, "paypal_account_id");
    return new PayPalTransaction(
        id,
        text(info, "paypal_reference_id"),
        text(info, "paypal_reference_id_type"),
        eventCode,
        PayPalStatus.of(text(info, "transaction_status")),
        initiation(detail),
        optionalInstant(info.get("transaction_updated_date"), "transaction_updated_date"),
        amount,
        fee,
        text(info, "transaction_subject"),
        text(info, "transaction_note"),
        text(info, "invoice_id"),
        text(info, "custom_field"),
        counterparty.isEmpty() ? text(payer, "account_id") : counterparty,
        payerName(payer),
        PayPalDetails.read(detail, info));
  }

  private static JsonNode info(JsonNode detail) {
    JsonNode info = detail == null ? null : detail.get("transaction_info");
    if (info == null || !info.isObject()) {
      throw new IllegalArgumentException("transaction_info is missing");
    }
    return info;
  }

  /**
   * The name of the payer: {@code full_name}, else the business name {@code alternate_full_name},
   * else given, middle and surname.
   */
  static String payerName(JsonNode payer) {
    JsonNode name = payer.get("payer_name");
    if (name == null || name.isNull()) {
      return "";
    }
    if (!name.isObject()) {
      throw new IllegalArgumentException("payer_name is not an object");
    }
    String full = text(name, "full_name").strip();
    if (!full.isEmpty()) {
      return full;
    }
    String business = text(name, "alternate_full_name").strip();
    if (!business.isEmpty()) {
      return business;
    }
    return Stream.of(text(name, "given_name"), text(name, "middle_name"), text(name, "surname"))
        .map(String::strip)
        .filter(part -> !part.isEmpty())
        .collect(Collectors.joining(" "));
  }

  /** The answer of {@code GET /v1/reporting/balances}. */
  static PayPalBalances balances(JsonNode answer) {
    String accountId = text(answer, "account_id");
    if (!ACCOUNT_ID.matcher(accountId).matches()) {
      throw new IllegalArgumentException("account_id is missing or not a PayPal account id");
    }
    JsonNode entries = answer.get("balances");
    List<PayPalBalance> balances = new ArrayList<>();
    if (entries != null && !entries.isNull()) {
      if (!entries.isArray()) {
        throw new IllegalArgumentException("balances is not a list");
      }
      Set<String> currencies = new HashSet<>();
      for (JsonNode entry : entries) {
        PayPalBalance balance = balance(entry);
        if (!currencies.add(balance.currency())) {
          throw new IllegalArgumentException("two balances name the same currency");
        }
        balances.add(balance);
      }
    }
    return new PayPalBalances(
        accountId,
        optionalInstant(answer.get("as_of_time"), "as_of_time"),
        optionalInstant(answer.get("last_refresh_time"), "last_refresh_time"),
        balances);
  }

  private static PayPalBalance balance(JsonNode entry) {
    if (!entry.isObject()) {
      throw new IllegalArgumentException("a balance is not an object");
    }
    String currency = text(entry, "currency");
    try {
      fractionDigits(currency);
    } catch (IllegalArgumentException e) {
      throw new IllegalArgumentException("a balance has no ISO 4217 currency code");
    }
    JsonNode primary = entry.get("primary");
    if (primary != null && !primary.isNull() && !primary.isBoolean()) {
      throw new IllegalArgumentException("primary is not a boolean");
    }
    PayPalAmount total = inCurrency(entry.get("total_balance"), "total_balance", currency);
    if (total == null) {
      throw new IllegalArgumentException("total_balance is missing");
    }
    return new PayPalBalance(
        currency,
        primary != null && primary.isBoolean() && primary.booleanValue(),
        total,
        inCurrency(entry.get("available_balance"), "available_balance", currency),
        inCurrency(entry.get("withheld_balance"), "withheld_balance", currency));
  }

  private static PayPalAmount inCurrency(JsonNode money, String what, String currency) {
    if (money == null || money.isNull()) {
      return null;
    }
    PayPalAmount amount = amount(money, what);
    if (!amount.currency().equals(currency)) {
      throw new IllegalArgumentException(what + " is in another currency than its balance");
    }
    return amount;
  }

  /** The scopes of a token answer, separated by spaces. */
  static Set<String> scopes(String scope) {
    return Stream.of(scope.strip().split("\\s+"))
        .filter(part -> !part.isEmpty())
        .collect(Collectors.toUnmodifiableSet());
  }

  /**
   * The wait a {@code Retry-After} header asks for, as seconds or an HTTP date (RFC 9110), or null
   * when there is none Bankbote can read.
   */
  static Duration retryAfter(String header, Instant now) {
    if (header == null) {
      return null;
    }
    String value = header.strip();
    if (SECONDS.matcher(value).matches()) {
      return Duration.ofSeconds(Long.parseLong(value));
    }
    try {
      Instant at = ZonedDateTime.parse(value, DateTimeFormatter.RFC_1123_DATE_TIME).toInstant();
      return at.isAfter(now) ? Duration.between(now, at) : Duration.ZERO;
    } catch (DateTimeParseException e) {
      return null;
    }
  }

  /** The earlier of two instants, null counting as none. */
  static Instant earlier(Instant a, Instant b) {
    return Stream.of(a, b).filter(Objects::nonNull).min(Instant::compareTo).orElse(null);
  }
}
