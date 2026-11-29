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
 * own: the texts of the description only. A text is shown whenever it is a JSON string, whatever
 * characters it holds, since PayPal's values do not keep to the patterns of the specification;
 * amounts, country codes and times are read strictly. Nothing here can make a record unreadable,
 * and nothing here is part of the identifier of a row. Texts are cleaned ({@link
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

  private static final Pattern COUNTRY = Pattern.compile("[A-Z]{2}|C2");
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
        text(payer, "email_address"),
        place(object(payer, "address"), country(payer)),
        text(shipping, "name"),
        place(object(shipping, "address"), ""),
        text(shipping, "method"),
        amounts(info),
        text(info, "payment_method_type"),
        text(info, "instrument_type"),
        text(info, "instrument_sub_type"),
        text(info, "bank_reference_id"),
        text(cart, "paypal_invoice_id"),
        items(cart.get("item_details")),
        text(store, "store_id"),
        text(store, "terminal_id"),
        text(auction, "auction_site"),
        text(auction, "auction_buyer_id"),
        closing(auction.get("auction_closing_date")));
  }

  private static JsonNode object(JsonNode parent, String field) {
    JsonNode node = parent.path(field);
    return node.isObject() ? node : EMPTY;
  }

  /** A string, cleaned; empty for anything else. */
  static String text(JsonNode parent, String field) {
    JsonNode node = parent.get(field);
    return node != null && node.isString() ? PayPalDescription.clean(node.stringValue()) : "";
  }

  /** A country code of the specification, {@code ^([A-Z]{2}|C2)$}; empty for anything else. */
  private static String country(JsonNode parent) {
    String code = text(parent, "country_code");
    return COUNTRY.matcher(code).matches() ? code : "";
  }

  /** A postal address in one line: street, postal code and city, state, country. */
  private static String place(JsonNode address, String countryOfThePayer) {
    String country = country(address);
    String city =
        Stream.of(text(address, "postal_code"), text(address, "city"))
            .filter(part -> !part.isEmpty())
            .collect(Collectors.joining(" "));
    return Stream.of(
            text(address, "line1"),
            text(address, "line2"),
            city,
            text(address, "state"),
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
      String name = text(item, "item_name");
      if (!name.isEmpty()) {
        items.add(
            new PayPalItem(
                name,
                text(item, "item_quantity"),
                text(item, "item_code"),
                text(item, "item_description"),
                text(item, "invoice_number")));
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
