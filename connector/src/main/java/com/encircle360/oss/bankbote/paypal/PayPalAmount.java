package com.encircle360.oss.bankbote.paypal;

import java.math.BigDecimal;

/**
 * An amount of money as PayPal states it, exact at the decimals of its currency. {@link
 * #toString()} shows the currency only.
 *
 * @param value the amount, negative for money leaving the account
 * @param currency the ISO 4217 code
 */
public record PayPalAmount(BigDecimal value, String currency) {

  @Override
  public String toString() {
    return "PayPalAmount[" + currency + "]";
  }
}
