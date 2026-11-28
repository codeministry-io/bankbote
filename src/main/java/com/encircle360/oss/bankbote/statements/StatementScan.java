package com.encircle360.oss.bankbote.statements;

import java.util.List;

/**
 * What the statements directory holds for one account.
 *
 * @param statements the files to deliver, in the order of their path
 * @param skipped the entries left out because they are no statement: another extension, a symbolic
 *     link or no regular file
 * @param failed the statements that cannot be delivered: larger than the limit or unreadable
 */
public record StatementScan(List<Statement> statements, int skipped, int failed) {

  public StatementScan {
    statements = List.copyOf(statements);
  }
}
