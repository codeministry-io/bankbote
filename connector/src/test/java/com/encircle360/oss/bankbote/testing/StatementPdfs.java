package com.encircle360.oss.bankbote.testing;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.io.UncheckedIOException;
import java.nio.charset.StandardCharsets;
import java.util.List;
import org.apache.pdfbox.cos.COSName;
import org.apache.pdfbox.pdmodel.PDDocument;
import org.apache.pdfbox.pdmodel.PDPage;
import org.apache.pdfbox.pdmodel.PDPageContentStream;
import org.apache.pdfbox.pdmodel.PDResources;
import org.apache.pdfbox.pdmodel.common.PDStream;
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

  /**
   * The statement the native program reads for its self-check: the heading {@code Kontoauszug
   * 13/2026} in an embedded font and one line each in Helvetica-Bold, Courier and Times-Roman,
   * three standard fonts that are not embedded and whose metrics come from the resources of PDFBox.
   */
  public static byte[] selfCheck() {
    try (PDDocument document = new PDDocument()) {
      PDFont embedded;
      try (InputStream in = StatementPdfs.class.getResourceAsStream(EMBEDDED_FONT)) {
        embedded = PDType0Font.load(document, in);
      }
      PDPage page = new PDPage();
      document.addPage(page);
      try (PDPageContentStream content = new PDPageContentStream(document, page)) {
        line(content, embedded, 750, "Kontoauszug 13/2026");
        line(content, new PDType1Font(Standard14Fonts.FontName.HELVETICA_BOLD), 720, "Testbank");
        line(content, new PDType1Font(Standard14Fonts.FontName.COURIER), 700, "Konto 0000000001");
        line(content, new PDType1Font(Standard14Fonts.FontName.TIMES_ROMAN), 680, "Seite 1 von 1");
      }
      return save(document);
    } catch (IOException e) {
      throw new UncheckedIOException(e);
    }
  }

  /** One page with the heading and then the given number of further characters in small print. */
  public static byte[] manyCharacters(String heading, int count) {
    try (PDDocument document = new PDDocument()) {
      PDFont font = new PDType1Font(Standard14Fonts.FontName.HELVETICA);
      PDPage page = new PDPage();
      document.addPage(page);
      try (PDPageContentStream content = new PDPageContentStream(document, page)) {
        line(content, font, 760, heading);
        String row = "x".repeat(1000);
        for (int written = 0, y = 740; written < count; written += row.length(), y -= 1) {
          content.beginText();
          content.setFont(font, 1);
          content.newLineAtOffset(20, y);
          content.showText(row);
          content.endText();
        }
      }
      return save(document);
    } catch (IOException e) {
      throw new UncheckedIOException(e);
    }
  }

  /**
   * One page with the heading and then the given number of operators that show an empty string,
   * written straight into the content stream.
   */
  public static byte[] emptyOperators(String heading, int count) {
    try (PDDocument document = new PDDocument()) {
      PDPage page = new PDPage();
      document.addPage(page);
      PDResources resources = new PDResources();
      COSName font = resources.add(new PDType1Font(Standard14Fonts.FontName.HELVETICA));
      page.setResources(resources);
      PDStream stream = new PDStream(document);
      try (OutputStream out = stream.createOutputStream(COSName.FLATE_DECODE)) {
        StringBuilder content = new StringBuilder();
        content.append("BT /").append(font.getName()).append(" 11 Tf 50 750 Td (");
        content.append(heading).append(") Tj ET\nBT\n");
        out.write(content.toString().getBytes(StandardCharsets.ISO_8859_1));
        byte[] empty = "() Tj\n".getBytes(StandardCharsets.ISO_8859_1);
        for (int i = 0; i < count; i++) {
          out.write(empty);
        }
        out.write("ET\n".getBytes(StandardCharsets.ISO_8859_1));
      }
      page.setContents(stream);
      return save(document);
    } catch (IOException e) {
      throw new UncheckedIOException(e);
    }
  }

  private static void line(PDPageContentStream content, PDFont font, float y, String text)
      throws IOException {
    content.beginText();
    content.setFont(font, 11);
    content.newLineAtOffset(50, y);
    content.showText(text);
    content.endText();
  }

  private static byte[] save(PDDocument document) throws IOException {
    ByteArrayOutputStream out = new ByteArrayOutputStream();
    document.save(out);
    return out.toByteArray();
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
