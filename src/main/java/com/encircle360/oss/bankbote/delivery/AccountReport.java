package com.encircle360.oss.bankbote.delivery;

/**
 * What a run did with one account. It holds counts and the masked IBAN, never a purpose text or a
 * name.
 *
 * @param iban the masked IBAN
 * @param found the transactions the source holds for the account in the window
 * @param delivered the transactions inserted and submitted in ERPNext in this run
 * @param existing the transactions ERPNext already held, submitted or cancelled
 * @param pending the transactions the bank has not booked yet, never delivered
 * @param failed the transactions that could not be read or delivered
 * @param withBankId the booked transactions found that carry an id the bank gave them
 * @param error the last error, or null
 * @param statements what happened to the electronic statements, or null when they are not delivered
 */
public record AccountReport(
    String iban,
    int found,
    int delivered,
    int existing,
    int pending,
    int failed,
    int withBankId,
    String error,
    StatementReport statements) {

  /** The report of an account without statements. */
  public AccountReport(
      String iban,
      int found,
      int delivered,
      int existing,
      int pending,
      int failed,
      int withBankId,
      String error) {
    this(iban, found, delivered, existing, pending, failed, withBankId, error, null);
  }

  /** Whether the transactions of the account went through without a failure. */
  public boolean transactionsSuccessful() {
    return failed == 0 && error == null;
  }

  /** Whether the transactions and the statements went through without a failure. */
  public boolean successful() {
    return transactionsSuccessful() && (statements == null || statements.successful());
  }

  AccountReport withStatements(StatementReport report) {
    return new AccountReport(
        iban, found, delivered, existing, pending, failed, withBankId, error, report);
  }
}
