package com.encircle360.oss.bankbote.paypal;

import java.time.Instant;
import java.util.List;

/**
 * The answer of {@code GET /v1/reporting/balances}. {@link #toString()} shows the account only
 * masked and no amount.
 *
 * @param accountId {@code account_id}, the payer id of the account PayPal answered for
 * @param asOfTime {@code as_of_time}, or null when PayPal gives none
 * @param lastRefreshTime {@code last_refresh_time}, or null when PayPal gives none
 * @param balances one entry per currency
 */
public record PayPalBalances(
    String accountId, Instant asOfTime, Instant lastRefreshTime, List<PayPalBalance> balances) {

  public PayPalBalances {
    balances = List.copyOf(balances);
  }

  @Override
  public String toString() {
    return "PayPalBalances[account="
        + PayPalClient.mask(accountId)
        + ", currencies="
        + balances.size()
        + "]";
  }
}
