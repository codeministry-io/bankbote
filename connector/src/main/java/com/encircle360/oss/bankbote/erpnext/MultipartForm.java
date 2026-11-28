package com.encircle360.oss.bankbote.erpnext;

import java.io.ByteArrayOutputStream;
import java.nio.charset.StandardCharsets;
import java.security.SecureRandom;
import java.util.HexFormat;

/**
 * A body of {@code multipart/form-data} (RFC 7578) with text fields and one file, built in memory.
 * The boundary is random, 128 bits, so it does not occur in the content of a statement.
 */
final class MultipartForm {

  private static final SecureRandom RANDOM = new SecureRandom();
  private static final String ATTR_CHARS = "!#$&+-.^_`|~";

  private final String boundary;
  private final ByteArrayOutputStream body = new ByteArrayOutputStream();

  MultipartForm() {
    byte[] random = new byte[16];
    RANDOM.nextBytes(random);
    this.boundary = "bankbote-" + HexFormat.of().formatHex(random);
  }

  String contentType() {
    return "multipart/form-data; boundary=" + boundary;
  }

  void field(String name, String value) {
    head("form-data; name=\"" + name + "\"", null);
    write(value.getBytes(StandardCharsets.UTF_8));
    write("\r\n");
  }

  /**
   * A file part. Its name goes as {@code filename} in printable ASCII, every other character as
   * {@code _}, and, when that changed it, in full as {@code filename*} in UTF-8 (RFC 5987), which
   * takes precedence for a reader that knows it.
   */
  void file(String name, String fileName, byte[] content) {
    String plain = plain(fileName);
    String disposition = "form-data; name=\"" + name + "\"; filename=\"" + plain + "\"";
    if (!plain.equals(fileName)) {
      disposition += "; filename*=UTF-8''" + encoded(fileName);
    }
    head(disposition, "application/octet-stream");
    write(content);
    write("\r\n");
  }

  byte[] finish() {
    write("--" + boundary + "--\r\n");
    return body.toByteArray();
  }

  private void head(String disposition, String contentType) {
    write("--" + boundary + "\r\nContent-Disposition: " + disposition + "\r\n");
    if (contentType != null) {
      write("Content-Type: " + contentType + "\r\n");
    }
    write("\r\n");
  }

  private void write(String text) {
    write(text.getBytes(StandardCharsets.UTF_8));
  }

  private void write(byte[] bytes) {
    body.writeBytes(bytes);
  }

  private static String plain(String fileName) {
    StringBuilder plain = new StringBuilder();
    fileName
        .codePoints()
        .forEach(
            c -> plain.append(c >= 0x20 && c < 0x7f && c != '"' && c != '\\' ? (char) c : '_'));
    return plain.toString();
  }

  private static String encoded(String fileName) {
    StringBuilder encoded = new StringBuilder();
    for (byte b : fileName.getBytes(StandardCharsets.UTF_8)) {
      int c = b & 0xff;
      if ((c >= 'a' && c <= 'z')
          || (c >= 'A' && c <= 'Z')
          || (c >= '0' && c <= '9')
          || ATTR_CHARS.indexOf(c) >= 0) {
        encoded.append((char) c);
      } else {
        encoded.append('%').append(HexFormat.of().withUpperCase().toHexDigits((byte) c));
      }
    }
    return encoded.toString();
  }
}
