package com.encircle360.oss.bankbote.paypal;

import java.math.BigDecimal;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.HashSet;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.regex.Pattern;
import java.util.stream.Collectors;
import java.util.stream.Stream;

/**
 * The description of the rows of a PayPal record, one value per line in a fixed order: what a
 * person needs first on top, PayPal's id of the record last. Every value is cleaned of control
 * characters and line breaks, so no value can forge a line; empty lines fall away, equal lines
 * appear once, and every line is cut to {@link #LINE_LENGTH} characters. A description has at most
 * {@link #MAX_LINES} lines and so at most {@link #MAX_LENGTH} characters.
 *
 * <p>Nothing here is part of the identifier of a row: the texts may change from one version of
 * Bankbote to the next without a row being delivered again. A new line is one more entry in {@link
 * #gross}.
 */
final class PayPalDescription {

  /** The longest line, in characters; a longer one ends in {@code …}. */
  static final int LINE_LENGTH = 200;

  /** The most lines of items; the rest are counted in one more line. */
  static final int ITEM_LINES = 5;

  /** The most lines a description can have: one per entry of {@link #gross}. */
  static final int MAX_LINES = 30;

  /** The longest description, lines and line breaks. */
  static final int MAX_LENGTH = MAX_LINES * (LINE_LENGTH + 1) - 1;

  private static final Pattern REFERENCE_ID = Pattern.compile("[a-zA-Z0-9_-]{1,24}");
  private static final Pattern QUANTITY = Pattern.compile("[0-9]{1,9}([.][0-9]{1,9})?");
  private static final Set<String> REFERENCE_TYPES = Set.of("ODR", "TXN", "SUB", "PAP");
  private static final Pattern SPACES = Pattern.compile("\\s+", Pattern.UNICODE_CHARACTER_CLASS);

  private PayPalDescription() {}

  /**
   * The description of the gross row. {@code related} holds the records of the same reading by
   * their {@code transaction_id}, to say what the record that a reference points to is.
   */
  static String gross(PayPalTransaction record, Map<String, PayPalTransaction> related) {
    PayPalDetails details = record.details();
    List<String> lines = new ArrayList<>();
    lines.add(nameWithDirection(record));
    lines.add(record.subject());
    lines.add(record.note());
    if (hasCounterparty(record)) {
      lines.addAll(items(record));
    }
    labelled(lines, "E-mail", details.email());
    labelled(lines, "Invoice", record.invoiceId());
    String paypalInvoice = details.paypalInvoiceId();
    labelled(
        lines,
        "PayPal invoice",
        paypalInvoice.equals(clean(record.invoiceId())) ? "" : paypalInvoice);
    labelled(lines, "Custom", record.customField());
    for (PayPalDetails.Amount amount : details.amounts()) {
      labelled(
          lines,
          amount.label(),
          amount.amount().value().toPlainString() + " " + amount.amount().currency());
    }
    labelled(lines, "Payment method", details.paymentMethodType());
    labelled(
        lines, "Instrument", parts(" / ", details.instrumentType(), details.instrumentSubType()));
    labelled(lines, "Bank reference", details.bankReferenceId());
    labelled(lines, "Address", details.payerPlace());
    labelled(lines, "Ship to", shipping(record));
    labelled(
        lines,
        "Store",
        parts(", ", details.storeId(), prefixed("terminal ", details.terminalId())));
    labelled(
        lines,
        "Auction",
        parts(
            ", ",
            details.auctionSite(),
            prefixed("buyer ", details.auctionBuyerId()),
            details.auctionClosing() == null ? "" : "closes " + details.auctionClosing()));
    lines.add(reference(record, related));
    lines.add("PayPal " + record.transactionId());
    return lines(lines);
  }

  /** The description of the fee row: the event, the related record and PayPal's id, no party. */
  static String fee(PayPalTransaction record) {
    return lines(
        List.of(name(record), reference(record, Map.of()), "PayPal fee " + record.transactionId()));
  }

  /**
   * The records of a reading by their {@code transaction_id}; an id that two different records
   * share is left out, since it does not say which one is meant.
   */
  static Map<String, PayPalTransaction> related(List<PayPalTransaction> records) {
    Map<String, PayPalTransaction> byId = new HashMap<>();
    Set<String> ambiguous = new HashSet<>();
    for (PayPalTransaction record : records) {
      PayPalTransaction other = byId.putIfAbsent(record.transactionId(), record);
      if (other != null && !other.equals(record)) {
        ambiguous.add(record.transactionId());
      }
    }
    byId.keySet().removeAll(ambiguous);
    return byId;
  }

  /**
   * A value as one line of text: control characters, format characters and line or paragraph
   * separators become spaces, runs of white space one space, and the ends are stripped.
   */
  static String clean(String value) {
    StringBuilder text = new StringBuilder(value.length());
    value
        .codePoints()
        .forEach(point -> {
          int type = Character.getType(point);
          boolean breaking =
              type == Character.CONTROL
                  || type == Character.FORMAT
                  || type == Character.LINE_SEPARATOR
                  || type == Character.PARAGRAPH_SEPARATOR;
          text.appendCodePoint(breaking ? ' ' : point);
        });
    return SPACES.matcher(text).replaceAll(" ").strip();
  }

  /**
   * PayPal's name of the event of a gross row with the direction of the amount PayPal reports,
   * since PayPal uses most codes for money in and money out alike: a debit card transaction can be
   * a purchase or money coming back. The direction says nothing about why the money moved. Empty
   * for a code PayPal's page does not list; no direction for an amount of zero.
   */
  private static String nameWithDirection(PayPalTransaction record) {
    String name = name(record);
    int sign = record.amount().value().signum();
    if (name.isEmpty() || sign == 0) {
      return name;
    }
    return name + (sign > 0 ? " (credit, money in)" : " (debit, money out)");
  }

  /** PayPal's description of the event code, empty for a code PayPal's page does not list. */
  private static String name(PayPalTransaction record) {
    return PayPalEventCodes.name(record.eventCode()).orElse("");
  }

  /**
   * One line per item, equal ones once, at most {@link #ITEM_LINES} and then one line that counts
   * the rest; only on a row with a counterparty of its own.
   */
  private static List<String> items(PayPalTransaction record) {
    Set<String> distinct = new LinkedHashSet<>();
    String invoice = clean(record.invoiceId());
    for (PayPalItem item : record.details().items()) {
      StringBuilder line = new StringBuilder("Item: ");
      if (QUANTITY.matcher(item.quantity()).matches()
          && new BigDecimal(item.quantity()).compareTo(BigDecimal.ONE) != 0) {
        line.append(item.quantity()).append(" x ");
      }
      line.append(item.name());
      if (!item.code().isEmpty() && !item.code().equalsIgnoreCase(item.name())) {
        line.append(" (").append(item.code()).append(')');
      }
      if (!item.description().isEmpty() && !item.description().equalsIgnoreCase(item.name())) {
        line.append(" - ").append(item.description());
      }
      String number = item.invoiceNumber();
      if (!number.isEmpty()
          && !number.equals(invoice)
          && !number.equals(record.details().paypalInvoiceId())) {
        line.append(", invoice ").append(number);
      }
      distinct.add(line.toString());
    }
    List<String> lines = new ArrayList<>(distinct.stream().limit(ITEM_LINES).toList());
    int more = distinct.size() - ITEM_LINES;
    if (more > 0) {
      lines.add("… and " + more + (more == 1 ? " more item" : " more items"));
    }
    return lines;
  }

  /** The recipient of a shipment and its address where they differ from the counterparty's. */
  private static String shipping(PayPalTransaction record) {
    PayPalDetails details = record.details();
    String name = details.shippingName();
    String place = details.shippingPlace();
    String other =
        parts(
            ", ",
            name.equalsIgnoreCase(clean(record.payerName())) ? "" : name,
            place.equalsIgnoreCase(details.payerPlace()) ? "" : place);
    return other.isEmpty() ? "" : parts(", ", other, prefixed("method ", details.shippingMethod()));
  }

  /**
   * The related record PayPal names, when it is another one: its type as PayPal gives it, its id
   * and, when it is in the same reading, its event and, if the row has a counterparty of its own,
   * the related record's counterparty. An id that does not look like PayPal's is shown as it is but
   * never looked up.
   */
  private static String reference(
      PayPalTransaction record, Map<String, PayPalTransaction> related) {
    String id = clean(record.referenceId());
    if (id.isEmpty() || id.equals(record.transactionId())) {
      return "";
    }
    String type = record.referenceIdType();
    String line = "PayPal reference " + (REFERENCE_TYPES.contains(type) ? type + " " : "") + id;
    PayPalTransaction other = REFERENCE_ID.matcher(id).matches() ? related.get(id) : null;
    String about =
        other == null
            ? ""
            : parts(", ", name(other), hasCounterparty(record) ? clean(other.payerName()) : "");
    return about.isEmpty() ? line : line + ": " + about;
  }

  /**
   * Whether the row has a counterparty of its own. ERPNext's party matching searches the
   * description of a row without a party for the names of parties, so a row without a counterparty,
   * such as a transfer from the holder's own bank account, carries neither the related record's
   * counterparty nor item lines, which on such a record belong to the payment it funds.
   */
  private static boolean hasCounterparty(PayPalTransaction record) {
    return !clean(record.payerName()).isEmpty() || !clean(record.counterpartyAccountId()).isEmpty();
  }

  private static void labelled(List<String> lines, String label, String value) {
    String text = clean(value);
    if (!text.isEmpty()) {
      lines.add(label + ": " + text);
    }
  }

  private static String prefixed(String prefix, String value) {
    return value.isEmpty() ? "" : prefix + value;
  }

  private static String parts(String separator, String... parts) {
    return Stream.of(parts).filter(part -> !part.isEmpty()).collect(Collectors.joining(separator));
  }

  private static String lines(List<String> values) {
    Set<String> lines = new LinkedHashSet<>();
    for (String value : values) {
      String line = cut(clean(value));
      if (!line.isEmpty()) {
        lines.add(line);
      }
    }
    return String.join("\n", lines);
  }

  private static String cut(String line) {
    if (line.codePointCount(0, line.length()) <= LINE_LENGTH) {
      return line;
    }
    return line.substring(0, line.offsetByCodePoints(0, LINE_LENGTH - 1)) + "…";
  }
}
