package com.encircle360.oss.bankbote.source;

import com.encircle360.oss.bankbote.account.AccountKey;
import java.time.LocalDate;
import java.util.List;

/**
 * Where Bankbote reads accounts and their transactions. A run reads several sources side by side;
 * Bankbote ships one for Hibiscus Server, one for PayPal, one for Qonto and one for Stripe. Another
 * one implements this interface and keeps the rules of {@link SourceTransaction}.
 */
public interface TransactionSource {

  /** All accounts the source holds. */
  List<SourceAccount> accounts() throws SourceException;

  /**
   * The transactions of an account booked on {@code from} or later, pending ones marked as such.
   */
  SourceEntries transactions(SourceAccount account, LocalDate from) throws SourceException;

  /**
   * Whether an account with this key can come from this source. When a run cannot read the source,
   * none of the routed accounts it may hold is delivered: it might hold one of them as well, and an
   * account that two sources hold is never delivered. An account the source lists under a key it
   * may not hold is never delivered from it. The default, every key, is always safe.
   */
  default boolean mayHold(AccountKey key) {
    return true;
  }

  /**
   * Notes on the reading of the current run, such as how much of a long range was read; asked once
   * the run has read every account. Counts and dates only, never content. None by default.
   */
  default List<String> notes() {
    return List.of();
  }
}
