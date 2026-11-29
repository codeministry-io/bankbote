package com.encircle360.oss.bankbote.paypal;

import java.time.Instant;
import java.util.ArrayList;
import java.util.List;
import java.util.regex.Pattern;
import java.util.stream.Collectors;
import java.util.stream.Stream;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.node.JsonNodeFactory;

/**
 * What a record of the Transaction Search says beyond what Bankbote delivers in fields of their
 * own: the texts of the description only. Each value is read as the specification defines it (type,
 * length, pattern) and left out when it is not; nothing here can make a record unreadable, and
 * nothing here is part of the identifier of a row. Texts are cleaned ({@link
 * PayPalDescription#clean}) and empty, never null.
 *
 * <p>{@link #toString()} shows nothing: names, addresses, e-mail addresses and amounts are personal
 * or business data and stay out of logs.
 *
 * @param email {@code payer_info.email_address}
 * @param payerPlace {@code payer_info.address} in one line, with {@code payer_info.country_code}
 *     when the address names no country
 * @param shippingName {@code shipping_info.name}
 * @param shippingPlace {@code shipping_info.address} in one line
 * @param shippingMethod {@code shipping_info.method}
 * @param amounts the amounts PayPal breaks out of the gross amount, other than zero
 * @param paymentMethodType {@code payment_method_type}
 * @param instrumentType {@code instrument_type}
 * @param instrumentSubType {@code instrument_sub_type}
 * @param bankReferenceId {@code bank_reference_id}
 * @param paypalInvoiceId {@code cart_info.paypal_invoice_id}
 * @param items the readable entries of {@code cart_info.item_details}
 * @param storeId {@code store_info.store_id}
 * @param terminalId {@code store_info.terminal_id}
 * @param auctionSite {@code auction_info.auction_site}
 * @param auctionBuyerId {@code auction_info.auction_buyer_id}
 * @param auctionClosing {@code auction_info.auction_closing_date}, or null
 */
public record PayPalDetails(
    String email,
    String payerPlace,
    String shippingName,
    String shippingPlace,
    String shippingMethod,
    List<Amount> amounts,
    String paymentMethodType,
    String instrumentType,
    String instrumentSubType,
    String bankReferenceId,
    String paypalInvoiceId,
    List<PayPalItem> items,
    String storeId,
    String terminalId,
    String auctionSite,
    String auctionBuyerId,
    Instant auctionClosing) {

  /**
   * An amount broken out of the gross amount, information only.
   *
   * @param label what it is, such as {@code Sales tax}
   * @param amount the amount in its own currency
   */
  public record Amount(String label, PayPalAmount amount) {
    @Override
    public String toString() {
      return "Amount[" + label + "]";
    }
  }

  /** The free text of the specification, {@code ^[a-zA-Z0-9_'\-., ":;\!?]*$}. */
  static final Pattern TEXT = Pattern.compile("[a-zA-Z0-9_'\\-., \":;!?]+");

  private static final Pattern WORD = Pattern.compile("[a-zA-Z0-9_]+");
  private static final Pattern METHOD = Pattern.compile("[a-zA-Z0-9-]+");
  private static final Pattern EMAIL = Pattern.compile(".+@[^\"\\-].+");
  private static final Pattern COUNTRY = Pattern.compile("[A-Z]{2}|C2");
  private static final int ANY_LENGTH = Integer.MAX_VALUE;
  private static final JsonNode EMPTY = JsonNodeFactory.instance.objectNode();

  /** The amounts of {@code transaction_info} broken out of the gross amount, in this order. */
  private static final List<List<String>> AMOUNTS =
      List.of(
          List.of("sales_tax_amount", "Sales tax"),
          List.of("shipping_amount", "Shipping"),
          List.of("shipping_discount_amount", "Shipping discount"),
          List.of("shipping_tax_amount", "Shipping tax"),
          List.of("discount_amount", "Discount"),
          List.of("insurance_amount", "Insurance"),
          List.of("tip_amount", "Tip"),
          List.of("other_amount", "Other amount"));

  /** Nothing beyond the delivered fields. */
  static final PayPalDetails NONE =
      new PayPalDetails(
          "", "", "", "", "", List.of(), "", "", "", "", "", List.of(), "", "", "", "", null);

  public PayPalDetails {
    amounts = List.copyOf(amounts);
    items = List.copyOf(items);
  }

  /** The details of a record of {@code transaction_details} and its {@code transaction_info}. */
  static PayPalDetails read(JsonNode detail, JsonNode info) {
    JsonNode payer = object(detail, "payer_info");
    JsonNode shipping = object(detail, "shipping_info");
    JsonNode cart = object(detail, "cart_info");
    JsonNode store = object(detail, "store_info");
    JsonNode auction = object(detail, "auction_info");
    return new PayPalDetails(
        value(payer, "email_address", 254, EMAIL),
        place(object(payer, "address"), value(payer, "country_code", 2, COUNTRY)),
        value(shipping, "name", 500, TEXT),
        place(object(shipping, "address"), ""),
        value(shipping, "method", 500, TEXT),
        amounts(info),
        value(info, "payment_method_type", 20, METHOD),
        value(info, "instrument_type", 64, null),
        value(info, "instrument_sub_type", 64, null),
        value(info, "bank_reference_id", 127, WORD),
        value(cart, "paypal_invoice_id", 127, TEXT),
        items(cart.get("item_details")),
        value(store, "store_id", 100, TEXT),
        value(store, "terminal_id", 60, TEXT),
        value(auction, "auction_site", 200, TEXT),
        value(auction, "auction_buyer_id", 500, TEXT),
        closing(auction.get("auction_closing_date")));
  }

  private static JsonNode object(JsonNode parent, String field) {
    JsonNode node = parent.path(field);
    return node.isObject() ? node : EMPTY;
  }

  /**
   * A string of at most {@code max} characters that matches {@code pattern} when there is one,
   * cleaned; empty for anything else.
   */
  static String value(JsonNode parent, String field, int max, Pattern pattern) {
    JsonNode node = parent.get(field);
    if (node == null || !node.isString()) {
      return "";
    }
    String text = node.stringValue();
    if (text.codePointCount(0, text.length()) > max
        || (pattern != null && !pattern.matcher(text).matches())) {
      return "";
    }
    return PayPalDescription.clean(text);
  }

  /** A postal address in one line: street, postal code and city, state, country. */
  private static String place(JsonNode address, String countryOfThePayer) {
    String country = value(address, "country_code", 2, COUNTRY);
    String city =
        Stream.of(
                value(address, "postal_code", ANY_LENGTH, null),
                value(address, "city", ANY_LENGTH, null))
            .filter(part -> !part.isEmpty())
            .collect(Collectors.joining(" "));
    return Stream.of(
            value(address, "line1", ANY_LENGTH, null),
            value(address, "line2", ANY_LENGTH, null),
            city,
            value(address, "state", ANY_LENGTH, null),
            country.isEmpty() ? countryOfThePayer : country)
        .filter(part -> !part.isEmpty())
        .collect(Collectors.joining(", "));
  }

  private static List<Amount> amounts(JsonNode info) {
    List<Amount> amounts = new ArrayList<>();
    for (List<String> field : AMOUNTS) {
      JsonNode money = info.get(field.get(0));
      if (money == null || money.isNull()) {
        continue;
      }
      try {
        PayPalAmount amount = PayPalValues.amount(money, field.get(0));
        if (amount.value().signum() != 0) {
          amounts.add(new Amount(field.get(1), amount));
        }
      } catch (IllegalArgumentException e) {
        // an unreadable amount that is information only is left out
      }
    }
    return amounts;
  }

  /** The entries of {@code item_details} that have a name as specified. */
  private static List<PayPalItem> items(JsonNode details) {
    List<PayPalItem> items = new ArrayList<>();
    if (details == null || !details.isArray()) {
      return items;
    }
    for (JsonNode item : details) {
      String name = value(item, "item_name", 200, TEXT);
      if (!name.isEmpty()) {
        items.add(
            new PayPalItem(
                name,
                value(item, "item_quantity", 4000, TEXT),
                value(item, "item_code", 1000, TEXT),
                value(item, "item_description", 2000, TEXT),
                value(item, "invoice_number", 200, TEXT)));
      }
    }
    return items;
  }

  private static Instant closing(JsonNode node) {
    try {
      return PayPalValues.optionalInstant(node, "auction_closing_date");
    } catch (IllegalArgumentException e) {
      return null;
    }
  }

  @Override
  public String toString() {
    return "PayPalDetails[]";
  }
}
