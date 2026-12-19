package com.encircle360.oss.bankbote.statements;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.util.Arrays;
import java.util.HashSet;
import java.util.Optional;
import java.util.Set;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import org.apache.pdfbox.Loader;
import org.apache.pdfbox.pdmodel.PDDocument;
import org.apache.pdfbox.text.PDFTextStripper;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * The year and number a statement in PDF states on its first page, such as {@code Kontoauszug
 * 13/2026}. A bank that delivers no number over FinTS still prints it on the statement, while
 * Hibiscus then names the file with {@code 001} or a counter; see docs/hibiscus.md.
 */
public final class StatementText {

  private static final Logger LOG = LoggerFactory.getLogger(StatementText.class);

  private static final byte[] PDF_HEADER = "%PDF-".getBytes(StandardCharsets.ISO_8859_1);

  /**
   * {@code Kontoauszug} or {@code Auszug}, as a word of its own, optionally with {@code Nr.},
   * {@code Nummer} or as {@code Kontoauszugsnummer}, then the number in at most three digits, a
   * slash and the year in four; nothing but white space between them, and no digit or slash after
   * the year.
   */
  private static final Pattern STATED =
      Pattern.compile(
          "(?<![\\p{L}\\p{N}])(?:konto)?auszug"
              + "(?:snummer|[\\s\\h]*-?[\\s\\h]*(?:nr\\.?|nummer)(?![\\p{L}]))?"
              + "[\\s\\h]*:?[\\s\\h]*([0-9]{1,3})[\\s\\h]*/[\\s\\h]*([1-9][0-9]{3})(?![0-9/])",
          Pattern.CASE_INSENSITIVE | Pattern.UNICODE_CASE);

  /** The statement the program carries for {@link #selfCheck()}. */
  static final String SELF_CHECK = "/com/encircle360/oss/bankbote/statements/self-check.pdf";

  private StatementText() {}

  /** Whether this program reads the statement it carries. */
  public static boolean selfCheck() {
    return false;
  }

  static boolean selfCheck(byte[] content) {
    return false;
  }

  /**
   * The year and number the first page of a PDF states unambiguously, empty otherwise: for content
   * that is no PDF, a PDF that cannot be read, such as one that needs a password, a first page
   * without them and one that names two different statements. Nothing of the content is logged.
   */
  public static Optional<StatementNumber> stated(byte[] content) {
    if (content.length < PDF_HEADER.length
        || !Arrays.equals(content, 0, PDF_HEADER.length, PDF_HEADER, 0, PDF_HEADER.length)) {
      return Optional.empty();
    }
    String text;
    try (PDDocument document = Loader.loadPDF(content)) {
      PDFTextStripper stripper = new PDFTextStripper();
      stripper.setSortByPosition(true);
      stripper.setStartPage(1);
      stripper.setEndPage(1);
      text = stripper.getText(document);
    } catch (IOException | RuntimeException | LinkageError e) {
      LOG.info(
          "A statement in PDF could not be read for its year and number ({}); its name decides",
          e.getClass().getSimpleName());
      return Optional.empty();
    }
    return statedIn(text);
  }

  /** The year and number a text states unambiguously, empty otherwise. */
  static Optional<StatementNumber> statedIn(String text) {
    Set<StatementNumber> found = new HashSet<>();
    Matcher matcher = STATED.matcher(text);
    while (matcher.find()) {
      int number = Integer.parseInt(matcher.group(1));
      if (number >= 1) {
        found.add(new StatementNumber(Integer.parseInt(matcher.group(2)), number));
      }
    }
    return found.size() == 1 ? Optional.of(found.iterator().next()) : Optional.empty();
  }
}
