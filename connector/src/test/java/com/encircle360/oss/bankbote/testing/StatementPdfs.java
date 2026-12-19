package com.encircle360.oss.bankbote.testing;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.UncheckedIOException;
import java.util.List;
import org.apache.pdfbox.pdmodel.PDDocument;
import org.apache.pdfbox.pdmodel.PDPage;
import org.apache.pdfbox.pdmodel.PDPageContentStream;
import org.apache.pdfbox.pdmodel.encryption.AccessPermission;
import org.apache.pdfbox.pdmodel.encryption.StandardProtectionPolicy;
import org.apache.pdfbox.pdmodel.font.PDFont;
import org.apache.pdfbox.pdmodel.font.PDType0Font;
import org.apache.pdfbox.pdmodel.font.PDType1Font;
import org.apache.pdfbox.pdmodel.font.Standard14Fonts;

/**
 * Invented statements as real PDFs with text, written in the test. The font is embedded as a subset
 * with its own encoding and a table back to Unicode, as statements of banks usually carry it,
 * unless a method says otherwise.
 */
public final class StatementPdfs {

  private static final String EMBEDDED_FONT =
      "/org/apache/pdfbox/resources/ttf/LiberationSans-Regular.ttf";

  private StatementPdfs() {}

  /** One page with the given lines. */
  public static byte[] page(String... lines) {
    return pages(List.of(List.of(lines)));
  }

  /** One page per list, each with its lines. */
  public static byte[] pages(List<List<String>> pages) {
    return write(pages, false, null);
  }

  /** One page with the given lines in Helvetica, a standard font that is not embedded. */
  public static byte[] standardFont(String... lines) {
    return write(List.of(List.of(lines)), true, null);
  }

  /**
   * One page with the given lines, encrypted with the given user password; an empty one opens the
   * document to anybody and only restricts what may be done with it.
   */
  public static byte[] encrypted(String userPassword, String... lines) {
    return write(List.of(List.of(lines)), false, userPassword);
  }

  private static byte[] write(List<List<String>> pages, boolean standard, String userPassword) {
    try (PDDocument document = new PDDocument()) {
      PDFont font;
      if (standard) {
        font = new PDType1Font(Standard14Fonts.FontName.HELVETICA);
      } else {
        try (InputStream in = StatementPdfs.class.getResourceAsStream(EMBEDDED_FONT)) {
          font = PDType0Font.load(document, in);
        }
      }
      for (List<String> lines : pages) {
        PDPage page = new PDPage();
        document.addPage(page);
        try (PDPageContentStream content = new PDPageContentStream(document, page)) {
          content.beginText();
          content.setFont(font, 11);
          content.setLeading(14);
          content.newLineAtOffset(50, 750);
          for (String line : lines) {
            content.showText(line);
            content.newLine();
          }
          content.endText();
        }
      }
      if (userPassword != null) {
        StandardProtectionPolicy policy =
            new StandardProtectionPolicy("owner-secret", userPassword, new AccessPermission());
        policy.setEncryptionKeyLength(256);
        document.protect(policy);
      }
      ByteArrayOutputStream out = new ByteArrayOutputStream();
      document.save(out);
      return out.toByteArray();
    } catch (IOException e) {
      throw new UncheckedIOException(e);
    }
  }
}
