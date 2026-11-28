package com.encircle360.oss.bankbote.statements;

import java.nio.file.Path;

/**
 * A file of electronic account statements found for one account, not read yet.
 *
 * @param path where the file lies below the statements directory
 * @param fileName the name it gets in ERPNext, which names the account and the statement
 */
public record Statement(Path path, String fileName) {

  @Override
  public String toString() {
    return "Statement";
  }
}
