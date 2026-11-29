package com.encircle360.oss.bankbote.paypal;

/**
 * The balance of one currency of a PayPal account. {@link #toString()} shows the currency only.
 *
 * @param currency the ISO 4217 code
 * @param primary whether PayPal marks it as the primary currency
 * @param total {@code total_balance}, the sum of all other balances
 * @param available {@code available_balance}, or null when PayPal gives none
 * @param withheld {@code withheld_balance}, or null when PayPal gives none
 */
public record PayPalBalance(
    String currency,
    boolean primary,
    PayPalAmount total,
    PayPalAmount available,
    PayPalAmount withheld) {

  @Override
  public String toString() {
    return "PayPalBalance[" + currency + "]";
  }
}
