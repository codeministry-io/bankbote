package com.encircle360.oss.bankbote.delivery;

import java.util.Locale;
import java.util.Optional;

/** How the statements of a target reach its ERPNext. */
public enum StatementMode {
  /** A private file attached to the Bank Account, with the REST API of ERPNext alone. */
  ATTACHMENT,
  /** A document of the DocType Bank Statement, through the API of the Bankbote app. */
  DOCUMENT;

  /** The name as the configuration spells it. */
  public String value() {
    return name().toLowerCase(Locale.ROOT);
  }

  /**
   * The mode a configured value names, compared as Spring compares the name of an enum constant:
   * only letters and digits, without case. Empty when the value names none.
   */
  public static Optional<StatementMode> parse(String text) {
    if (text == null) {
      return Optional.empty();
    }
    String canonical = canonical(text);
    for (StatementMode mode : values()) {
      if (canonical(mode.name()).equals(canonical)) {
        return Optional.of(mode);
      }
    }
    return Optional.empty();
  }

  private static String canonical(String text) {
    StringBuilder canonical = new StringBuilder(text.length());
    text.codePoints()
        .filter(Character::isLetterOrDigit)
        .map(Character::toLowerCase)
        .forEach(canonical::appendCodePoint);
    return canonical.toString();
  }
}
