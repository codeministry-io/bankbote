package com.encircle360.oss.bankbote.statements;

import java.util.Locale;
import java.util.Optional;
import java.util.OptionalInt;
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

  /** The folder of the year in which Hibiscus keeps a statement by default. */
  private static final Pattern FOLDER_YEAR = Pattern.compile("([1-9][0-9]{3})/");

  /**
   * A path below the folder of a year whose name does not begin with another year, as it would in
   * {@code 2026/2027-010.pdf}.
   */
  private static final Pattern PATH_OF_YEAR =
      Pattern.compile("([1-9][0-9]{3})/(?!(?!\\1)[1-9][0-9]{3}-).+");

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
   * The year of a statement by the folder its path below the directory of its account begins with,
   * also where the name gives no number, such as {@code 2026/2026-010-00001.pdf}. Empty without
   * such a folder, and when the name begins with another year.
   */
  public static OptionalInt yearOf(String sourcePath) {
    Matcher matcher = PATH_OF_YEAR.matcher(sourcePath);
    return matcher.matches()
        ? OptionalInt.of(Integer.parseInt(matcher.group(1)))
        : OptionalInt.empty();
  }

  /**
   * The year and number to send for a statement with the given path and content. The heading on its
   * first page decides when its year is that of the folder of the path or next to it (a statement
   * of December may come in January); when the name gives a number above 1 as well, both must
   * agree, otherwise neither is sent. Without such a heading, the name decides, but not with the
   * number 1: Hibiscus writes {@code 001} for a statement the bank delivered without a number, so a
   * name cannot tell the first statement of a year from one without a number. A name with the
   * counter of a taken name gives nothing.
   */
  public static Optional<StatementNumber> of(String sourcePath, byte[] content) {
    return of(sourcePath, content, () -> {});
  }

  /** As {@link #of(String, byte[])}, telling {@code conflict} when heading and name disagree. */
  public static Optional<StatementNumber> of(String sourcePath, byte[] content, Runnable conflict) {
    Optional<StatementNumber> named = fromSourcePath(sourcePath).filter(n -> n.number() > 1);
    Matcher folder = FOLDER_YEAR.matcher(sourcePath);
    if (!folder.lookingAt()) {
      return named;
    }
    int year = Integer.parseInt(folder.group(1));
    Optional<StatementNumber> stated =
        StatementText.stated(content).filter(s -> Math.abs(s.year() - year) <= 1);
    if (stated.isEmpty()) {
      return named;
    }
    if (named.isPresent() && !named.equals(stated)) {
      conflict.run();
      return Optional.empty();
    }
    return stated;
  }
}
