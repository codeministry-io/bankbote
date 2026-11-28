package com.encircle360.oss.bankbote.erpnext;

/**
 * What the Bankbote app answers to a delivered statement, which the caller checks.
 *
 * @param name the name of the Bank Statement
 * @param created whether the app created it now; false when the Bank Account held a statement with
 *     this content already
 * @param bankAccount the Bank Account the statement belongs to
 * @param contentSha256 the SHA-256 of the content the app kept, in lower-case hexadecimal
 * @param fileUrl where Frappe serves the file, {@code /private/files/…} for a private one
 * @param privateFile whether Frappe keeps the file private
 */
public record DeliveredStatement(
    String name,
    boolean created,
    String bankAccount,
    String contentSha256,
    String fileUrl,
    boolean privateFile) {

  @Override
  public String toString() {
    return "DeliveredStatement[name=" + name + "]";
  }
}
