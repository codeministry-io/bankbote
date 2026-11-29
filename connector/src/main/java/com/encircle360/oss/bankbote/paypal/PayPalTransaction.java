package com.encircle360.oss.bankbote.paypal;

import java.time.Instant;

/**
 * One record of PayPal's Transaction Search, with what Bankbote delivers from it. Text fields are
 * empty, never null. Two records are equal when every field is: exact duplicates that PayPal
 * returns twice while pages shift compare equal.
 *
 * <p>{@link #toString()} shows only event code and status: ids, amounts, names, addresses and texts
 * are personal or business data and stay out of logs.
 *
 * @param transactionId PayPal's {@code transaction_id}; not unique in the reporting system
 * @param referenceId {@code paypal_reference_id}, the related earlier transaction or event
 * @param referenceIdType {@code paypal_reference_id_type}, such as {@code TXN} or {@code ODR}
 * @param eventCode {@code transaction_event_code}, the T-code such as {@code T0006}
 * @param status {@code transaction_status}
 * @param initiated {@code transaction_initiation_date}
 * @param updated {@code transaction_updated_date}, or null when PayPal gives none
 * @param amount {@code transaction_amount}, the gross amount
 * @param fee {@code fee_amount} in the currency of the amount, or null when PayPal gives none
 * @param subject {@code transaction_subject}
 * @param note {@code transaction_note}
 * @param invoiceId {@code invoice_id}
 * @param customField {@code custom_field}
 * @param counterpartyAccountId {@code paypal_account_id}, else {@code payer_info.account_id}
 * @param payerName the name in {@code payer_info.payer_name}
 * @param details what else PayPal says about the record, for the description only
 */
public record PayPalTransaction(
    String transactionId,
    String referenceId,
    String referenceIdType,
    String eventCode,
    PayPalStatus status,
    Instant initiated,
    Instant updated,
    PayPalAmount amount,
    PayPalAmount fee,
    String subject,
    String note,
    String invoiceId,
    String customField,
    String counterpartyAccountId,
    String payerName,
    PayPalDetails details) {

  /** Whether the record is a booked movement: status {@code S} or {@code V}. */
  public boolean deliverable() {
    return status.deliverable();
  }

  /** Whether the record carries a fee other than zero. */
  public boolean hasFee() {
    return fee != null && fee.value().signum() != 0;
  }

  @Override
  public String toString() {
    return "PayPalTransaction[event=" + eventCode + ", status=" + status + "]";
  }
}
