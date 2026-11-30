package com.encircle360.oss.bankbote.delivery;

import java.util.List;

/**
 * What a run did for one target.
 *
 * @param name the name of the target
 * @param accounts the accounts mapped to the target
 * @param error the error that stopped deliveries to the target in this run, or null
 * @param statementMode how statements go to the target, {@code attachment} or {@code document}, or
 *     null when statements are not delivered
 * @param note what the target does not store of the structured bank data, or null; never a failure
 */
public record TargetReport(
    String name, List<AccountReport> accounts, String error, String statementMode, String note) {

  public TargetReport {
    accounts = List.copyOf(accounts);
  }

  /** The report of a target that stores everything it was sent. */
  public TargetReport(
      String name, List<AccountReport> accounts, String error, String statementMode) {
    this(name, accounts, error, statementMode, null);
  }

  /** The report of a target without statements. */
  public TargetReport(String name, List<AccountReport> accounts, String error) {
    this(name, accounts, error, null);
  }

  /** Whether every account of the target went through without a failure. */
  public boolean successful() {
    return error == null && accounts.stream().allMatch(AccountReport::successful);
  }

  /** Whether the transactions of every account went through, whatever the statements did. */
  public boolean transactionsSuccessful() {
    return error == null && accounts.stream().allMatch(AccountReport::transactionsSuccessful);
  }
}
