package com.encircle360.oss.bankbote.delivery;

import com.encircle360.oss.bankbote.account.AccountKey;

/**
 * An account of a source that no target is configured for. Its transactions go nowhere.
 *
 * @param account the masked IBAN or account number, or {@code none} when the source holds neither a
 *     valid IBAN nor an account number for it
 * @param kind the kind of key; an account without one counts as one of kind IBAN
 * @param source the name of the source that holds the account
 * @param sourceId the id of the account at the source
 * @param found the transactions the source holds for it in the window, -1 when they cannot be read
 */
public record UnmappedAccount(
    String account, AccountKey.Kind kind, String source, String sourceId, int found) {

  /** An account of Hibiscus Server, the one source of a delivery without names. */
  public UnmappedAccount(String iban, String sourceId, int found) {
    this(iban, AccountKey.Kind.IBAN, Delivery.Source.HIBISCUS, sourceId, found);
  }

  /** The masked IBAN or {@code none}, or null when the account is known by an account number. */
  public String iban() {
    return kind == AccountKey.Kind.IBAN ? account : null;
  }
}
