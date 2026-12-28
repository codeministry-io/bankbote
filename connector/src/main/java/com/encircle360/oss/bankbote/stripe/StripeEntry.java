package com.encircle360.oss.bankbote.stripe;

import java.math.BigDecimal;
import java.time.Instant;
import java.util.List;

/**
 * One balance transaction of Stripe, with what Bankbote delivers from it. Text fields are empty,
 * never null.
 *
 * <p>{@link #toString()} shows only the type: ids, amounts and texts stay out of logs.
 *
 * @param id Stripe's id of the balance transaction
 * @param created when Stripe created it
 * @param availableOn when its net amount becomes available in the balance, or null
 * @param currency the currency of the balance it moves, ISO 4217 in upper case
 * @param amount the gross amount, negative for money leaving the balance
 * @param fee what leaves the balance as fees: zero, or the negated {@code fee} of Stripe
 * @param type Stripe's type of the balance transaction
 * @param category Stripe's reporting category
 * @param description Stripe's description, cleaned
 * @param exchangeRate the exchange rate Stripe names, as it wrote it
 * @param sourceId the id of the object behind the balance transaction
 * @param fees one line per entry of {@code fee_details}
 * @param details what the expanded object says
 */
public record StripeEntry(
    String id,
    Instant created,
    Instant availableOn,
    String currency,
    BigDecimal amount,
    BigDecimal fee,
    String type,
    String category,
    String description,
    String exchangeRate,
    String sourceId,
    List<String> fees,
    StripeDetails details) {

  public StripeEntry {
    fees = List.copyOf(fees);
  }

  /** Whether Stripe charged or refunded a fee with the balance transaction. */
  public boolean hasFee() {
    return fee.signum() != 0;
  }

  @Override
  public String toString() {
    return "StripeEntry[type=" + type + "]";
  }
}
