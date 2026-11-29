package com.encircle360.oss.bankbote.paypal;

import java.time.Instant;
import java.util.List;

/**
 * What one reading of a range returned. {@link #toString()} shows counts only.
 *
 * @param transactions the readable records whose initiation lies in the range, in the order PayPal
 *     returned them, exact duplicates included
 * @param unreadable the records that cannot be read safely
 * @param outsideRange records PayPal returned whose initiation lies outside the range
 * @param piecesRead the pieces of the range read
 * @param piecesTotal the pieces the range took, after halving
 * @param readFrom where the range began after the cut at PayPal's history
 * @param cutAtHistory whether the range began before PayPal's history of three years and was cut
 * @param lastRefreshed the earliest {@code last_refreshed_datetime} of the answers, or null when no
 *     answer named one
 */
public record PayPalTransactions(
    List<PayPalTransaction> transactions,
    List<PayPalUnreadable> unreadable,
    int outsideRange,
    int piecesRead,
    int piecesTotal,
    Instant readFrom,
    boolean cutAtHistory,
    Instant lastRefreshed) {

  public PayPalTransactions {
    transactions = List.copyOf(transactions);
    unreadable = List.copyOf(unreadable);
  }

  @Override
  public String toString() {
    return "PayPalTransactions[transactions="
        + transactions.size()
        + ", unreadable="
        + unreadable.size()
        + ", outsideRange="
        + outsideRange
        + ", pieces="
        + piecesRead
        + "/"
        + piecesTotal
        + ", cutAtHistory="
        + cutAtHistory
        + "]";
  }
}
