package com.encircle360.oss.bankbote.statements;

import java.util.Optional;

/** The year and number a statement in PDF states on its first page. */
public final class StatementText {

  private StatementText() {}

  /** The year and number the first page of a PDF states unambiguously, empty otherwise. */
  public static Optional<StatementNumber> stated(byte[] content) {
    return Optional.empty();
  }

  /** The year and number a text states unambiguously, empty otherwise. */
  static Optional<StatementNumber> statedIn(String text) {
    return Optional.empty();
  }
}
