package com.encircle360.oss.bankbote.paypal;

import java.util.Locale;
import java.util.regex.Pattern;

/**
 * What identifies the counterparty of a PayPal row in {@code bank_party_account_number}, where a
 * party's bank account in ERPNext can name it exactly (docs/paypal.md, "Fields in ERPNext").
 */
final class PayPalCounterparty {

  /** {@code paypal_account_id} and {@code payer_info.account_id} of the specification. */
  private static final Pattern ACCOUNT_ID = Pattern.compile("[a-zA-Z0-9_]{1,24}");

  /**
   * {@code email_address} of the specification ({@code ^.+@[^"\-].+$}), without white space or
   * control characters, which no address that identifies an account contains.
   */
  private static final Pattern EMAIL =
      Pattern.compile("[^\\s\\p{Cc}]+@[^\"\\-\\s\\p{Cc}][^\\s\\p{Cc}]+");

  /**
   * The length of {@code bank_party_account_number}, a field of type Data: a cut value is another.
   */
  static final int MAX_LENGTH = 140;

  private PayPalCounterparty() {}

  /**
   * PayPal's id of the other account, which stays the same for an account across its records;
   * without one, the payer's email address, but only on a record that names a payer, since a record
   * without one, such as a deposit from the holder's bank, has no other side. An id that PayPal
   * does not write as specified, or that is the merchant's own, names no counterparty, and nothing
   * takes its place.
   */
  static String of(PayPalTransaction record, String merchantId) {
    String id = record.counterpartyAccountId().strip();
    if (!id.isEmpty()) {
      boolean own = id.toUpperCase(Locale.ROOT).equals(merchantId.toUpperCase(Locale.ROOT));
      return ACCOUNT_ID.matcher(id).matches() && !own ? id : "";
    }
    if (PayPalDescription.clean(record.payerName()).isEmpty()) {
      return "";
    }
    String email = record.details().email().strip();
    return email.length() <= MAX_LENGTH && EMAIL.matcher(email).matches() ? email : "";
  }
}
