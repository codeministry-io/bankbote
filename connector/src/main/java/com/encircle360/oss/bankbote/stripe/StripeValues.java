package com.encircle360.oss.bankbote.stripe;

import java.math.BigDecimal;
import java.time.Instant;
import java.util.ArrayList;
import java.util.Currency;
import java.util.List;
import java.util.Locale;
import java.util.Set;
import java.util.regex.Pattern;
import tools.jackson.databind.JsonNode;

/**
 * Reads the values of Stripe's answers. What Bankbote uses as a value is read strictly, and a
 * balance transaction that does not hold it is refused with a reason that names the field and never
 * its content; what only goes into a text is cleaned and taken as it is.
 */
final class StripeValues {

  /** An id of Stripe: letters, digits and the underscore after the prefix of the kind. */
  static final Pattern ID = Pattern.compile("[A-Za-z0-9_]{1,255}");

  /** A name of Stripe's enumerations, such as a type or a reporting category. */
  static final Pattern NAME = Pattern.compile("[a-z0-9_]{1,64}");

  /** The balance that payments, refunds, disputes, fees and payouts move. */
  static final String PAYMENTS = "payments";

  /**
   * The currencies whose amounts Stripe gives without decimals, per "Zero-decimal currencies" of
   * "Supported currencies".
   */
  static final Set<String> ZERO_DECIMAL =
      Set.of(
          "BIF", "CLP", "DJF", "GNF", "JPY", "KMF", "KRW", "MGA", "PYG", "RWF", "VND", "VUV", "XAF",
          "XOF", "XPF");

  /**
   * The currencies whose minor unit Bankbote does not take for certain: UGX, which the same page
   * lists without decimals and describes with two, and the currencies with three decimals in ISO
   * 4217, which the page does not mention.
   */
  static final Set<String> UNCERTAIN_UNIT = Set.of("UGX", "BHD", "JOD", "KWD", "OMR", "TND");

  /**
   * The currencies without decimals in ISO 4217 whose amounts Stripe gives with two, per "Special
   * cases" of "Supported currencies".
   */
  static final Set<String> TWO_DECIMAL_AT_STRIPE = Set.of("ISK");

  private static final Pattern CURRENCY = Pattern.compile("[A-Za-z]{3}");
  private static final Set<String> STATUS = Set.of("available", "pending");
  private static final int LONGEST_LINE = 200;

  /** Times beyond the year 3000 are no times of Stripe. */
  private static final long LATEST = 32_503_680_000L;

  private StripeValues() {}

  /** When Stripe created a balance transaction. */
  static Instant created(JsonNode row) {
    Instant created = time(row.path("created"));
    if (created == null) {
      throw new IllegalArgumentException("created is no time in seconds");
    }
    return created;
  }

  /**
   * Whether a balance transaction moves the payments balance; one without a {@code balance_type}
   * does, since the other balances are named.
   */
  static boolean payments(JsonNode row) {
    JsonNode type = row.path("balance_type");
    if (type.isMissingNode() || type.isNull()) {
      return true;
    }
    if (!type.isString() || !NAME.matcher(type.stringValue()).matches()) {
      throw new IllegalArgumentException("balance_type is no name of a balance");
    }
    return type.stringValue().equals(PAYMENTS);
  }

  /** A balance transaction, or the reason why it is not read. */
  static StripeEntry entry(JsonNode row) {
    String id = string(row.path("id"));
    if (!ID.matcher(id).matches()) {
      throw new IllegalArgumentException("id is no id of Stripe");
    }
    Instant created = created(row);
    String currency = string(row.path("currency"));
    if (!CURRENCY.matcher(currency).matches()) {
      throw new IllegalArgumentException("currency is no currency code");
    }
    currency = currency.toUpperCase(Locale.ROOT);
    int decimals = decimals(currency);
    long amount = whole(row, "amount");
    long fee = whole(row, "fee");
    if (amount - fee != whole(row, "net")) {
      throw new IllegalArgumentException("net is not amount minus fee");
    }
    String type = string(row.path("type"));
    if (!NAME.matcher(type).matches()) {
      throw new IllegalArgumentException("type is no name of a type");
    }
    if (!STATUS.contains(string(row.path("status")))) {
      throw new IllegalArgumentException("status is neither available nor pending");
    }
    String category = string(row.path("reporting_category"));
    JsonNode rate = row.path("exchange_rate");
    JsonNode source = row.path("source");
    return new StripeEntry(
        id,
        created,
        time(row.path("available_on")),
        currency,
        BigDecimal.valueOf(amount, decimals),
        BigDecimal.valueOf(-fee, decimals),
        type,
        NAME.matcher(category).matches() ? category : "",
        text(row.path("description")),
        rate.isNumber() ? rate.decimalValue().stripTrailingZeros().toPlainString() : "",
        reference(source),
        fees(row.path("fee_details"), currency),
        source.isObject() ? details(source) : StripeDetails.NONE);
  }

  /** An amount of Stripe's smallest unit in the unit of the currency. */
  static BigDecimal amount(long minor, String currency) {
    return BigDecimal.valueOf(minor, decimals(currency));
  }

  /**
   * The decimals of the amounts of a currency in upper case: none for Stripe's zero-decimal
   * currencies, two for ISK and for every currency with two in ISO 4217. Any other currency is
   * refused, since a wrong guess would deliver amounts off by a power of ten.
   */
  static int decimals(String currency) {
    if (ZERO_DECIMAL.contains(currency)) {
      return 0;
    }
    if (UNCERTAIN_UNIT.contains(currency)) {
      throw new IllegalArgumentException(
          "the minor unit of the currency " + currency + " is not certain");
    }
    if (TWO_DECIMAL_AT_STRIPE.contains(currency) || isoDecimals(currency) == 2) {
      return 2;
    }
    throw new IllegalArgumentException(
        "the minor unit of the currency " + currency + " is not known");
  }

  private static int isoDecimals(String currency) {
    try {
      return Currency.getInstance(currency).getDefaultFractionDigits();
    } catch (IllegalArgumentException e) {
      return -1;
    }
  }

  /** One line per fee, as Stripe states it; a fee in another currency refuses the row. */
  private static List<String> fees(JsonNode details, String currency) {
    List<String> lines = new ArrayList<>();
    for (JsonNode detail : details) {
      String named = string(detail.path("currency"));
      if (!named.isEmpty() && !named.equalsIgnoreCase(currency)) {
        throw new IllegalArgumentException("a fee is in another currency than the amount");
      }
      JsonNode amount = detail.path("amount");
      if (!amount.isIntegralNumber() || !amount.canConvertToLong()) {
        continue;
      }
      String type = string(detail.path("type"));
      String description = text(detail.path("description"));
      lines.add(
          ("Fee " + (NAME.matcher(type).matches() ? type : "")).strip()
              + ": "
              + amount(amount.longValue(), currency).toPlainString()
              + " "
              + currency
              + (description.isEmpty() ? "" : " - " + description));
    }
    return lines;
  }

  /** What an expanded object says, for texts only: nothing here refuses a row. */
  static StripeDetails details(JsonNode source) {
    JsonNode billing = source.path("billing_details");
    return new StripeDetails(
        text(source.path("description")),
        text(billing.path("name")),
        first(text(billing.path("email")), text(source.path("receipt_email"))),
        reference(source.path("customer")),
        reference(source.path("payment_intent")),
        reference(source.path("charge")),
        text(source.path("receipt_number")),
        first(
            text(source.path("statement_descriptor")),
            text(source.path("calculated_statement_descriptor"))),
        time(source.path("arrival_date")),
        text(source.path("trace_id").path("value")));
  }

  private static String first(String value, String otherwise) {
    return value.isEmpty() ? otherwise : value;
  }

  /** The id an expandable field names, as a text or as the id of the expanded object. */
  private static String reference(JsonNode value) {
    String id = string(value.isObject() ? value.path("id") : value);
    return ID.matcher(id).matches() ? id : "";
  }

  private static long whole(JsonNode row, String name) {
    JsonNode value = row.path(name);
    if (!value.isIntegralNumber() || !value.canConvertToLong()) {
      throw new IllegalArgumentException(name + " is no whole number");
    }
    return value.longValue();
  }

  /** A time in seconds since 1970, or null for anything else. */
  private static Instant time(JsonNode value) {
    if (!value.isIntegralNumber()
        || !value.canConvertToLong()
        || value.longValue() < 0
        || value.longValue() > LATEST) {
      return null;
    }
    return Instant.ofEpochSecond(value.longValue());
  }

  private static String string(JsonNode value) {
    return value.isString() ? value.stringValue() : "";
  }

  private static String text(JsonNode value) {
    return clean(string(value));
  }

  /**
   * A text as one line: control and format characters and every kind of white space become a space,
   * runs of spaces one, and a line longer than 200 characters ends with an ellipsis. So no value
   * fakes a line of its own in a description.
   */
  static String clean(String value) {
    StringBuilder line = new StringBuilder(value.length());
    value
        .codePoints()
        .map(point ->
            Character.isWhitespace(point)
                    || Character.isSpaceChar(point)
                    || Character.isISOControl(point)
                    || Character.getType(point) == Character.FORMAT
                ? ' '
                : point)
        .forEach(line::appendCodePoint);
    String text = line.toString().replaceAll(" {2,}", " ").strip();
    return text.codePointCount(0, text.length()) <= LONGEST_LINE
        ? text
        : text.substring(0, text.offsetByCodePoints(0, LONGEST_LINE - 1)) + "…";
  }
}
