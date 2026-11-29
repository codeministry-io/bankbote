package com.encircle360.oss.bankbote.delivery;

import com.encircle360.oss.bankbote.account.AccountKey;

/**
 * What a run did with one account. It holds counts and the masked key, never a purpose text or a
 * name.
 *
 * @param account the masked IBAN or account number
 * @param kind the kind of key, which tells whether {@code account} is an IBAN
 * @param found the transactions the source holds for the account in the window
 * @param delivered the transactions inserted and submitted in ERPNext in this run
 * @param existing the transactions ERPNext already held, submitted or cancelled
 * @param pending the transactions the bank has not booked yet, never delivered
 * @param failed the transactions that could not be read, identified or delivered
 * @param withBankId the booked transactions found that carry an id the bank gave them
 * @param error the last error, or null
 * @param statements what happened to the electronic statements, or null when they are not delivered
 */
public record AccountReport(
    String account,
    AccountKey.Kind kind,
    int found,
    int delivered,
    int existing,
    int pending,
    int failed,
    int withBankId,
    String error,
    StatementReport statements) {

  /** The report of an account known by its IBAN. */
  public AccountReport(
      String iban,
      int found,
      int delivered,
      int existing,
      int pending,
      int failed,
      int withBankId,
      String error,
      StatementReport statements) {
    this(
        iban,
        AccountKey.Kind.IBAN,
        found,
        delivered,
        existing,
        pending,
        failed,
        withBankId,
        error,
        statements);
  }

  /** The report of an account known by its IBAN, without statements. */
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

  /** The masked IBAN, or null when the account is known by an account number. */
  public String iban() {
    return kind == AccountKey.Kind.IBAN ? account : null;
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
        account, kind, found, delivered, existing, pending, failed, withBankId, error, report);
  }
}
