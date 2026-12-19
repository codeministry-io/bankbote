package com.encircle360.oss.bankbote.statements;

import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.util.Arrays;
import java.util.HashSet;
import java.util.List;
import java.util.Optional;
import java.util.Set;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import org.apache.pdfbox.Loader;
import org.apache.pdfbox.contentstream.operator.Operator;
import org.apache.pdfbox.cos.COSBase;
import org.apache.pdfbox.pdmodel.PDDocument;
import org.apache.pdfbox.text.PDFTextStripper;
import org.apache.pdfbox.text.TextPosition;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * The year and number a statement in PDF states in its heading on the first page, such as {@code
 * Kontoauszug 13/2026}. A bank that delivers no number over FinTS still prints it on the statement,
 * while Hibiscus then names the file with {@code 001} or a counter; see docs/hibiscus.md.
 */
public final class StatementText {

  private static final Logger LOG = LoggerFactory.getLogger(StatementText.class);

  /** The statement the program carries for {@link #selfCheck()}. */
  static final String SELF_CHECK = "/com/encircle360/oss/bankbote/statements/self-check.pdf";

  private static final StatementNumber SELF_CHECK_NUMBER = new StatementNumber(2026, 13);

  /** More characters than the first page of any statement holds; reading stops there. */
  private static final int MAX_CHARACTERS = 65_536;

  /** More operators than the first page of any statement holds, drawing included; reading stops. */
  private static final int MAX_OPERATORS = 200_000;

  private static final byte[] PDF_HEADER = "%PDF-".getBytes(StandardCharsets.ISO_8859_1);

  /**
   * The heading: at the start of its line, with nothing but white space before it, the word {@code
   * Kontoauszug} (capitalised or in capitals, so not the end of a word broken over two lines),
   * optionally with {@code Nr.} or {@code Nummer} or as {@code Kontoauszugsnummer}, then the number
   * in at most three digits, a slash and the year in four; between them only a few horizontal white
   * space characters, and after the year no digit, slash, nor a further part such as {@code -01},
   * {@code .1}, {@code - 13/2026}, {@code – 13/2026} or {@code bis 13/2026}. A bare {@code Auszug}
   * or a {@code Kontoauszug} within a line does not count: statements name their predecessor that
   * way. Every quantifier is bounded, so matching takes linear time.
   */
  private static final Pattern HEADING =
      Pattern.compile(
          "(?m)^\\h{0,40}(?:Kontoauszug|KONTOAUSZUG)(?iu)"
              + "(?:snummer|\\h{0,3}-?\\h{0,3}(?:nr\\.?|nummer)(?!\\p{L}))?"
              + "\\h{0,3}:?\\h{0,3}([0-9]{1,3})\\h{0,3}/\\h{0,3}([1-9][0-9]{3})"
              + "(?![0-9/]|[-./\u2013\u2014][0-9]|\\h{0,3}(?:[-\u2013\u2014]|bis)\\h{0,3}[0-9])");

  /**
   * Any mention of a statement in the same form, also within a line, such as {@code Übertrag aus
   * Kontoauszug 12/2026}: one that names another statement than the heading makes the page
   * ambiguous.
   */
  private static final Pattern MENTION =
      Pattern.compile(
          "(?iu)(?<![\\p{L}\\p{N}])kontoauszug"
              + "(?:snummer|\\h{0,3}-?\\h{0,3}(?:nr\\.?|nummer)(?!\\p{L}))?"
              + "\\h{0,3}:?\\h{0,3}([0-9]{1,3})\\h{0,3}/\\h{0,3}([1-9][0-9]{3})(?![0-9])");

  private StatementText() {}

  /**
   * Whether this program reads the statement it carries: an invented one with its heading in an
   * embedded font and lines in three standard fonts that are not embedded. A native program that
   * lacks a resource of PDFBox fails here instead of silently reading no statement.
   */
  public static boolean selfCheck() throws IOException {
    try (InputStream in = StatementText.class.getResourceAsStream(SELF_CHECK)) {
      return selfCheck(in.readAllBytes());
    }
  }

  static boolean selfCheck(byte[] content) {
    return stated(content).equals(Optional.of(SELF_CHECK_NUMBER));
  }

  /**
   * The year and number the heading on the first page of a PDF states unambiguously, empty
   * otherwise: for content that is no PDF, a PDF that cannot be read, such as one that needs a
   * password or holds more text than a statement, a first page without the heading and one that
   * names two different statements. A PDF that cannot be read gives one warning that names the kind
   * of failure only, nothing of the content.
   */
  public static Optional<StatementNumber> stated(byte[] content) {
    if (content.length < PDF_HEADER.length
        || !Arrays.equals(content, 0, PDF_HEADER.length, PDF_HEADER, 0, PDF_HEADER.length)) {
      return Optional.empty();
    }
    String text;
    try (PDDocument document = Loader.loadPDF(content)) {
      PDFTextStripper stripper = new BoundedStripper();
      stripper.setSortByPosition(true);
      stripper.setStartPage(1);
      stripper.setEndPage(1);
      text = stripper.getText(document);
    } catch (IOException
        | RuntimeException
        | LinkageError
        | OutOfMemoryError
        | StackOverflowError e) {
      LOG.warn(
          "A statement in PDF could not be read for its year and number ({}); it is delivered"
              + " without them unless its name gives them",
          e.getClass().getSimpleName());
      return Optional.empty();
    }
    return statedIn(text);
  }

  /** The year and number the headings in a text state unambiguously, empty otherwise. */
  static Optional<StatementNumber> statedIn(String text) {
    Set<StatementNumber> headings = found(HEADING, text);
    if (headings.size() != 1 || !headings.containsAll(found(MENTION, text))) {
      return Optional.empty();
    }
    return Optional.of(headings.iterator().next());
  }

  private static Set<StatementNumber> found(Pattern pattern, String text) {
    Set<StatementNumber> found = new HashSet<>();
    Matcher matcher = pattern.matcher(text);
    while (matcher.find()) {
      int number = Integer.parseInt(matcher.group(1));
      if (number >= 1) {
        found.add(new StatementNumber(Integer.parseInt(matcher.group(2)), number));
      }
    }
    return found;
  }

  /** Stops reading once the page holds more characters or operators than any statement. */
  private static final class BoundedStripper extends PDFTextStripper {

    private int characters;
    private int operators;

    @Override
    protected void processOperator(Operator operator, List<COSBase> operands) throws IOException {
      if (++operators > MAX_OPERATORS) {
        throw new TooMuchText();
      }
      super.processOperator(operator, operands);
    }

    @Override
    protected void processTextPosition(TextPosition text) {
      if (++characters > MAX_CHARACTERS) {
        throw new TooMuchText();
      }
      super.processTextPosition(text);
    }
  }

  /** The first page holds more characters or operators than any statement. */
  private static final class TooMuchText extends RuntimeException {
    private static final long serialVersionUID = 1L;

    TooMuchText() {
      super(null, null, false, false);
    }
  }
}
