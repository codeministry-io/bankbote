package com.encircle360.oss.bankbote.source;

import java.math.BigDecimal;
import java.time.LocalDate;

/**
 * A transaction of the source. Amounts are exact: negative for money leaving the account. Text
 * fields are empty, never null.
 *
 * <p>{@link #toString()} shows only the id: purpose and counterparty are personal data and stay out
 * of logs.
 *
 * @param id the id of the transaction at the source; booked transactions of an account in the order
 *     of their ids, compared as numbers, are in the order the source received them
 * @param bookingDate the booking date
 * @param valueDate the value date, or null when the source has none
 * @param amount the amount in the account currency
 * @param pending whether the bank has not booked the transaction yet
 * @param purpose the purpose text
 * @param counterpartyName the name of the counterparty
 * @param counterpartyAccount the IBAN or account number of the counterparty
 * @param type the kind of transaction as the bank names it
 * @param reference the reference that identifies the payment, such as the SEPA end-to-end id
 * @param bankId the id the bank gave the transaction, as the source holds it
 * @param identity what identifies the transaction when the source identifies it itself, or null for
 *     the identifier from bank reference or content; the {@code id} of such a transaction may
 *     appear in logs and must not be the id of the record at the source
 * @param structured what the source states in fields of their own, never part of the identifier
 */
public record SourceTransaction(
    String id,
    LocalDate bookingDate,
    LocalDate valueDate,
    BigDecimal amount,
    boolean pending,
    String purpose,
    String counterpartyName,
    String counterpartyAccount,
    String type,
    String reference,
    String bankId,
    SourceIdentity identity,
    StructuredData structured) {

  public SourceTransaction {
    structured = structured == null ? StructuredData.NONE : structured;
  }

  /** A transaction without structured data. */
  public SourceTransaction(
      String id,
      LocalDate bookingDate,
      LocalDate valueDate,
      BigDecimal amount,
      boolean pending,
      String purpose,
      String counterpartyName,
      String counterpartyAccount,
      String type,
      String reference,
      String bankId,
      SourceIdentity identity) {
    this(
        id,
        bookingDate,
        valueDate,
        amount,
        pending,
        purpose,
        counterpartyName,
        counterpartyAccount,
        type,
        reference,
        bankId,
        identity,
        StructuredData.NONE);
  }

  /** A transaction whose identifier Bankbote derives from bank reference or content. */
  public SourceTransaction(
      String id,
      LocalDate bookingDate,
      LocalDate valueDate,
      BigDecimal amount,
      boolean pending,
      String purpose,
      String counterpartyName,
      String counterpartyAccount,
      String type,
      String reference,
      String bankId) {
    this(
        id,
        bookingDate,
        valueDate,
        amount,
        pending,
        purpose,
        counterpartyName,
        counterpartyAccount,
        type,
        reference,
        bankId,
        null);
  }

  @Override
  public String toString() {
    return "SourceTransaction[id=" + id + "]";
  }
}
