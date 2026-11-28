package com.encircle360.oss.bankbote.erpnext;

/**
 * A File document of ERPNext as Bankbote reads it, never with its content.
 *
 * @param name the name of the File document
 * @param fileName the name of the file that the desk shows
 * @param contentHash the MD5 of the content in hexadecimal, as Frappe computes it on upload
 * @param privateFile whether Frappe keeps the file private
 * @param fileUrl where Frappe serves the file, {@code /private/files/…} for a private one
 * @param attachedToDoctype the DocType of the document the file is attached to, or empty
 * @param attachedToName the name of that document, or empty
 * @param folder the folder of the file manager the file is in
 */
public record AttachedFile(
    String name,
    String fileName,
    String contentHash,
    boolean privateFile,
    String fileUrl,
    String attachedToDoctype,
    String attachedToName,
    String folder) {

  @Override
  public String toString() {
    return "AttachedFile[name=" + name + "]";
  }
}
