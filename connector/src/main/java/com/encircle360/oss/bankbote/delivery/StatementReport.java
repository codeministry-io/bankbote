package com.encircle360.oss.bankbote.delivery;

/**
 * What a run did with the electronic statements of one account. It holds counts only, never a name
 * or the content of a file.
 *
 * @param found the statements found for the account
 * @param delivered the statements attached to the Bank Account in this run
 * @param existing the statements the Bank Account already held, by their content
 * @param skipped the entries that are no statement: another extension, a symbolic link or no
 *     regular file
 * @param failed the statements that could not be read or delivered
 * @param beforeEarliestDate the statements found whose year lies before the year of the earliest
 *     date; they are not delivered
 * @param withoutYear the statements found whose path names no year, delivered all the same; only
 *     counted when there is an earliest date
 * @param error the last error, or null
 */
public record StatementReport(
    int found,
    int delivered,
    int existing,
    int skipped,
    int failed,
    int beforeEarliestDate,
    int withoutYear,
    String error) {

  /** The report of a run without an earliest date. */
  public StatementReport(
      int found, int delivered, int existing, int skipped, int failed, String error) {
    this(found, delivered, existing, skipped, failed, 0, 0, error);
  }

  /** Whether every statement went through without a failure. */
  public boolean successful() {
    return failed == 0 && error == null;
  }
}
