package com.encircle360.oss.bankbote.stripe;

import java.time.Instant;

/**
 * What the object behind a balance transaction says, when Stripe expands it: a charge, a refund, a
 * dispute, a payout. For the texts of a row only; every text is cleaned and empty, never null.
 *
 * <p>{@link #toString()} shows nothing: names, e-mail addresses and ids are personal.
 *
 * @param description the description of the object
 * @param name the name of the billing details of a charge
 * @param email the e-mail address of the billing details of a charge, or the one of its receipt
 * @param customer the id of the customer
 * @param paymentIntent the id of the payment intent
 * @param charge the id of the charge a refund or a dispute belongs to
 * @param receiptNumber the number of the receipt
 * @param statementDescriptor the text on the statement of the customer, or of the bank for a payout
 * @param arrival when a payout is expected at the bank, or null
 * @param traceId the reference the bank of the recipient gives a payout
 */
public record StripeDetails(
    String description,
    String name,
    String email,
    String customer,
    String paymentIntent,
    String charge,
    String receiptNumber,
    String statementDescriptor,
    Instant arrival,
    String traceId) {

  /** Nothing: the object is not expanded. */
  public static final StripeDetails NONE =
      new StripeDetails("", "", "", "", "", "", "", "", null, "");

  @Override
  public String toString() {
    return "StripeDetails[]";
  }
}
