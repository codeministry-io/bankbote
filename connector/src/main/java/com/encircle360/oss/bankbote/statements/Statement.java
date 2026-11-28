package com.encircle360.oss.bankbote.statements;

import java.nio.file.Path;

/**
 * A file of electronic account statements found for one account, not read yet.
 *
 * @param path where the file lies below the statements directory
 * @param fileName the name it gets as an attachment in ERPNext, which names the account and the
 *     statement
 * @param sourcePath where the file lies below the directory of its account, with {@code /} between
 *     the levels, such as {@code 2026/2026-010.pdf}
 */
public record Statement(Path path, String fileName, String sourcePath) {

  /** A statement directly in the directory of its account. */
  public Statement(Path path, String fileName) {
    this(path, fileName, path.getFileName().toString());
  }

  /** The name of the file at the source, such as {@code 2026-010.pdf}. */
  public String sourceName() {
    return sourcePath.substring(sourcePath.lastIndexOf('/') + 1);
  }

  @Override
  public String toString() {
    return "Statement";
  }
}
