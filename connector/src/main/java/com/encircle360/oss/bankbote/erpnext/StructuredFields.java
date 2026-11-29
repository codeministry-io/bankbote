package com.encircle360.oss.bankbote.erpnext;

import java.util.List;

/**
 * The custom fields of structured bank data that the Bankbote app adds to Bank Transaction and
 * names in its ping ({@code bankbote/bank_transaction_fields.py}), as far as this connector fills
 * them. ERPNext drops a field it does not know from a REST insert without a word, so a field is
 * sent only to a target whose app names it.
 */
public final class StructuredFields {

  public static final String END_TO_END_ID = "bankbote_end_to_end_id";
  public static final String MANDATE_REFERENCE = "bankbote_mandate_reference";
  public static final String CREDITOR_ID = "bankbote_creditor_id";
  public static final String TRANSACTION_CODE = "bankbote_transaction_code";
  public static final String TRANSACTION_CODE_ADDITION = "bankbote_transaction_code_addition";
  public static final String PURPOSE_CODE = "bankbote_purpose_code";
  public static final String PAYPAL_BANK_REFERENCE_ID = "bankbote_paypal_bank_reference_id";
  public static final String PAYPAL_REFERENCE_ID = "bankbote_paypal_reference_id";

  /** Every field this connector fills, in the order of the app. */
  public static final List<String> FILLED =
      List.of(
          END_TO_END_ID,
          MANDATE_REFERENCE,
          CREDITOR_ID,
          TRANSACTION_CODE,
          TRANSACTION_CODE_ADDITION,
          PURPOSE_CODE,
          PAYPAL_BANK_REFERENCE_ID,
          PAYPAL_REFERENCE_ID);

  private StructuredFields() {}
}
