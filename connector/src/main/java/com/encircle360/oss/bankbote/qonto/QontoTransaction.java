package com.encircle360.oss.bankbote.qonto;

import java.math.BigDecimal;
import java.time.Instant;

/**
 * A completed transaction of a Qonto bank account, read strictly. Every text is cleaned and empty,
 * never null, when Qonto gives none.
 *
 * <p>{@link #toString()} shows nothing: every field is an id of Qonto or personal.
 *
 * @param id Qonto's {@code id} of the transaction, a UUID
 * @param createdAt when Qonto created the transaction
 * @param settledAt when Qonto committed the transaction to the account
 * @param amount the amount in the currency of the account, negative for a debit
 * @param operationType Qonto's {@code operation_type}
 * @param label the name of the counterparty
 * @param reference the reference of the payment
 * @param note the note a person added at Qonto
 * @param humanId Qonto's human readable {@code transaction_id}
 * @param counterpartyIban the account of the counterparty when Qonto marks it as an IBAN
 * @param settledBalance the balance of the account after the transaction, from {@code
 *     settled_balance_cents}; null when Qonto names none that is a whole number
 * @param original the amount and currency of the payment when it is not the currency of the
 *     account, such as {@code 12.34 USD}
 */
record QontoTransaction(
    String id,
    Instant createdAt,
    Instant settledAt,
    BigDecimal amount,
    String operationType,
    String label,
    String reference,
    String note,
    String humanId,
    String counterpartyIban,
    BigDecimal settledBalance,
    String original) {

  @Override
  public String toString() {
    return "QontoTransaction[]";
  }
}
