package com.encircle360.oss.bankbote.erpnext;

import java.math.BigDecimal;
import java.time.LocalDate;
import java.util.Collections;
import java.util.LinkedHashMap;
import java.util.Map;

/**
 * The fields of a new Bank Transaction of ERPNext 16 that Bankbote fills. The company follows from
 * the bank account.
 *
 * <p>{@link #toString()} shows only the transaction id: description, party and structured data are
 * personal data and stay out of logs.
 *
 * @param structuredFields the custom fields of structured bank data of the Bankbote app by their
 *     names ({@link StructuredFields}), in the order they are sent; only fields the target holds
 */
public record BankTransactionDocument(
    LocalDate date,
    String bankAccount,
    String currency,
    String description,
    String referenceNumber,
    String transactionId,
    BigDecimal deposit,
    BigDecimal withdrawal,
    String transactionType,
    String bankPartyName,
    String bankPartyIban,
    String bankPartyAccountNumber,
    Map<String, String> structuredFields) {

  public BankTransactionDocument {
    structuredFields = Collections.unmodifiableMap(new LinkedHashMap<>(structuredFields));
  }

  /** A Bank Transaction with the fields of ERPNext only. */
  public BankTransactionDocument(
      LocalDate date,
      String bankAccount,
      String currency,
      String description,
      String referenceNumber,
      String transactionId,
      BigDecimal deposit,
      BigDecimal withdrawal,
      String transactionType,
      String bankPartyName,
      String bankPartyIban,
      String bankPartyAccountNumber) {
    this(
        date,
        bankAccount,
        currency,
        description,
        referenceNumber,
        transactionId,
        deposit,
        withdrawal,
        transactionType,
        bankPartyName,
        bankPartyIban,
        bankPartyAccountNumber,
        Map.of());
  }

  @Override
  public String toString() {
    return "BankTransactionDocument[transactionId=" + transactionId + "]";
  }
}
