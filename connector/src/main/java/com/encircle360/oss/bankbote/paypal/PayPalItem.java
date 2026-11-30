package com.encircle360.oss.bankbote.paypal;

/**
 * One entry of {@code cart_info.item_details}, as far as it tells a person what was bought or sold.
 * Fields are empty, never null; the name is never empty. Amounts of an item are not read: they play
 * no part in what is delivered.
 *
 * <p>{@link #toString()} shows nothing of the item, which is business data.
 *
 * @param name {@code item_name}
 * @param quantity {@code item_quantity}, a text in the specification
 * @param code {@code item_code}
 * @param description {@code item_description}
 * @param invoiceNumber {@code invoice_number} of the item
 */
public record PayPalItem(
    String name, String quantity, String code, String description, String invoiceNumber) {

  @Override
  public String toString() {
    return "PayPalItem[]";
  }
}
