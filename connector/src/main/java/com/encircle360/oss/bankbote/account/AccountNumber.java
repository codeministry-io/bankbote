package com.encircle360.oss.bankbote.account;

import java.util.Arrays;
import java.util.Locale;
import java.util.regex.Pattern;

/**
 * An account known by a number that is not an IBAN, as ERPNext holds it in the field {@code
 * bank_account_no} of a Bank Account: segments of letters and digits separated by colons, in upper
 * case and without blanks, such as {@code WALLET:ABCDEFGHJKLMN:EUR}.
 *
 * <p>{@link #toString()} gives the masked form. The first of several segments names the kind of
 * account and stays; of three or more, the last is a qualifier such as a currency and stays too;
 * what lies between is the number, shown by its first two and last two characters, or not at all
 * when it is shorter than eight. Error messages never repeat the value.
 */
public final class AccountNumber implements AccountKey {

  /** The length of {@code bank_account_no} in the DocType Bank Account of ERPNext 16. */
  static final int MAX_LENGTH = 30;

  private static final Pattern SHAPE = Pattern.compile("[A-Z0-9]+(:[A-Z0-9]+)*");
  private static final int SHOWN_FROM = 8;
  private static final String SEPARATOR = ":";

  private final String value;

  private AccountNumber(String value) {
    this.value = value;
  }

  /** Parses an account number, ignoring blanks and case. */
  public static AccountNumber parse(String text) {
    if (text == null) {
      throw invalid("no value");
    }
    String compact = normalise(text);
    if (compact.isEmpty() || compact.length() > MAX_LENGTH) {
      throw invalid("length must be between 1 and " + MAX_LENGTH + " characters");
    }
    if (!SHAPE.matcher(compact).matches()) {
      throw invalid("only letters A to Z and digits are allowed, in segments separated by colons");
    }
    return new AccountNumber(compact);
  }

  /**
   * A text in upper case without any blanks, the form in which Bankbote compares {@code
   * bank_account_no} of ERPNext with an account number; empty for null.
   */
  public static String normalise(String text) {
    if (text == null) {
      return "";
    }
    StringBuilder compact = new StringBuilder(text.length());
    text.codePoints()
        .filter(codePoint -> !Character.isWhitespace(codePoint))
        .forEach(compact::appendCodePoint);
    return compact.toString().toUpperCase(Locale.ROOT);
  }

  private static IllegalArgumentException invalid(String reason) {
    return new IllegalArgumentException("not a valid account number: " + reason);
  }

  @Override
  public String value() {
    return value;
  }

  @Override
  public String masked() {
    String[] segments = value.split(SEPARATOR);
    int first = segments.length > 1 ? 1 : 0;
    int last = segments.length > 2 ? segments.length - 1 : segments.length;
    String number = String.join(SEPARATOR, Arrays.copyOfRange(segments, first, last));
    String shown =
        number.length() < SHOWN_FROM
            ? "…"
            : number.substring(0, 2) + "…" + number.substring(number.length() - 2);
    StringBuilder masked = new StringBuilder();
    for (int i = 0; i < first; i++) {
      masked.append(segments[i]).append(SEPARATOR);
    }
    masked.append(shown);
    for (int i = last; i < segments.length; i++) {
      masked.append(SEPARATOR).append(segments[i]);
    }
    return masked.toString();
  }

  @Override
  public Kind kind() {
    return Kind.ACCOUNT_NUMBER;
  }

  @Override
  public boolean equals(Object other) {
    return other instanceof AccountNumber number && number.value.equals(value);
  }

  @Override
  public int hashCode() {
    return value.hashCode();
  }

  @Override
  public String toString() {
    return masked();
  }
}
