package com.encircle360.oss.bankbote.source;

import java.util.Objects;

/**
 * What the source states about a transaction in fields of their own, beside purpose and reference:
 * information for people only. None of it is part of the identifier of the transaction, and a
 * target that cannot store it gets the transaction without it. Every value is empty, never null,
 * when the source has none.
 *
 * <p>{@link #toString()} shows nothing: a mandate reference or a creditor identifier can name a
 * person.
 *
 * @param endToEndId the SEPA end-to-end reference
 * @param mandateReference the mandate reference of a SEPA direct debit
 * @param creditorId the creditor identifier of a SEPA direct debit
 * @param transactionCode the business transaction code of the bank (GVC), or the event code
 *     (T-code) of a PayPal record
 * @param transactionCodeAddition what the bank adds to the business transaction code
 * @param purposeCode the ISO 20022 purpose code
 * @param payPalBankReferenceId PayPal's reference of the bank for a deposit or withdrawal
 * @param payPalReferenceId the id of the PayPal transaction the record relates to
 */
public record StructuredData(
    String endToEndId,
    String mandateReference,
    String creditorId,
    String transactionCode,
    String transactionCodeAddition,
    String purposeCode,
    String payPalBankReferenceId,
    String payPalReferenceId) {

  /** Nothing beyond the fields every source fills. */
  public static final StructuredData NONE = new StructuredData("", "", "", "", "", "", "", "");

  public StructuredData {
    Objects.requireNonNull(endToEndId);
    Objects.requireNonNull(mandateReference);
    Objects.requireNonNull(creditorId);
    Objects.requireNonNull(transactionCode);
    Objects.requireNonNull(transactionCodeAddition);
    Objects.requireNonNull(purposeCode);
    Objects.requireNonNull(payPalBankReferenceId);
    Objects.requireNonNull(payPalReferenceId);
  }

  /** SEPA data of a bank, as Hibiscus Server holds it. */
  public static StructuredData sepa(
      String endToEndId,
      String mandateReference,
      String creditorId,
      String transactionCode,
      String transactionCodeAddition,
      String purposeCode) {
    return new StructuredData(
        endToEndId,
        mandateReference,
        creditorId,
        transactionCode,
        transactionCodeAddition,
        purposeCode,
        "",
        "");
  }

  /**
   * The event code and references of a PayPal record. The event code (T-code) stands where a bank
   * puts its business transaction code, so that one field names the kind of a row for both.
   */
  public static StructuredData payPal(
      String eventCode, String bankReferenceId, String referenceId) {
    return new StructuredData("", "", "", eventCode, "", "", bankReferenceId, referenceId);
  }

  @Override
  public String toString() {
    return "StructuredData[]";
  }
}
