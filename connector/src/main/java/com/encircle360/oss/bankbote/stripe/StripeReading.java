package com.encircle360.oss.bankbote.stripe;

import java.util.List;

/**
 * What Stripe holds for a range, in counts beside the entries.
 *
 * @param entries the balance transactions of the payments balance created in the range
 * @param unreadable why a balance transaction could not be read, without its content
 * @param outsideRange balance transactions Stripe returned that were created outside the range
 * @param otherBalances balance transactions of another balance than the payments balance
 */
public record StripeReading(
    List<StripeEntry> entries, List<String> unreadable, int outsideRange, int otherBalances) {

  public StripeReading {
    entries = List.copyOf(entries);
    unreadable = List.copyOf(unreadable);
  }
}
