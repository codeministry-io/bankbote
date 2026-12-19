package com.encircle360.oss.bankbote.statements;

import java.util.Locale;
import java.util.Optional;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * The year and number of a statement as Hibiscus names its file by default: the folder template
 * {@code ${iban}/${jahr}} and the name template {@code ${jahr}-${nummer}} with the number in at
 * least three digits and the extension of the format, such as {@code 2026/2026-010.pdf} below the
 * directory of the account. See docs/hibiscus.md for the evidence.
 *
 * @param year the year of the statement
 * @param number the number of the statement within its year, as Hibiscus holds it
 */
public record StatementNumber(int year, int number) {

  /**
   * The year twice, as folder and in the name, and the number as {@code %03d} formats it; the
   * extensions are those of the formats Hibiscus knows. A name with the counter Hibiscus appends to
   * a file whose name was taken, such as {@code 2026-010-00001.pdf}, does not match.
   */
  private static final Pattern DEFAULT_LAYOUT =
      Pattern.compile("([1-9][0-9]{3})/([1-9][0-9]{3})-([0-9]{3,9})\\.(?:pdf|sta|iso)");

  /**
   * The year and number of a statement whose path below the directory of its account follows the
   * default layout of Hibiscus exactly, empty for any other path.
   */
  public static Optional<StatementNumber> fromSourcePath(String sourcePath) {
    Matcher matcher = DEFAULT_LAYOUT.matcher(sourcePath);
    if (!matcher.matches() || !matcher.group(1).equals(matcher.group(2))) {
      return Optional.empty();
    }
    int number = Integer.parseInt(matcher.group(3));
    if (number < 1 || !String.format(Locale.ROOT, "%03d", number).equals(matcher.group(3))) {
      return Optional.empty();
    }
    return Optional.of(new StatementNumber(Integer.parseInt(matcher.group(1)), number));
  }

  /**
   * The year and number to send for a statement with the given path and content: those its first
   * page states unambiguously, otherwise those of a path in the default layout, but not the number
   * 1. Hibiscus writes {@code 001} for a statement the bank delivered without a number, so a name
   * cannot tell the first statement of a year from one without a number; a name with the counter of
   * a taken name gives nothing anyway.
   */
  public static Optional<StatementNumber> of(String sourcePath, byte[] content) {
    Optional<StatementNumber> stated = StatementText.stated(content);
    if (stated.isPresent()) {
      return stated;
    }
    return fromSourcePath(sourcePath).filter(number -> number.number() > 1);
  }
}
