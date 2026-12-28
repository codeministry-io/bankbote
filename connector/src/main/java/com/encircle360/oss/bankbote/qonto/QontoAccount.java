package com.encircle360.oss.bankbote.qonto;

/**
 * A bank account as {@code GET /v2/organization} lists it. Every text is empty, never null, when
 * Qonto gives none.
 *
 * <p>{@link #toString()} shows nothing: the id belongs to Qonto and the IBAN to a company.
 *
 * @param id the UUID of the bank account, which the transactions are asked for with
 * @param iban the IBAN as Qonto gives it, masked with {@code X} until the organization is verified
 * @param currency the currency of the account
 * @param external whether the account is one of another bank that Qonto only shows
 * @param closed whether Qonto gives the account the status {@code closed}; any other status, or
 *     none, is not closed
 */
public record QontoAccount(
    String id, String iban, String currency, boolean external, boolean closed) {

  @Override
  public String toString() {
    return "QontoAccount[]";
  }
}
