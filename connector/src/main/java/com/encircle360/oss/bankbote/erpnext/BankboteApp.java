package com.encircle360.oss.bankbote.erpnext;

import java.util.List;

/**
 * What the ping of the Bankbote app of a target said, read once per target and run.
 *
 * @param refusal why the target cannot take statements as documents of the app, or null when its
 *     app speaks the API of this connector
 * @param bankTransactionFields the custom fields of Bank Transaction the app names, empty without
 *     an app, with an older one or with an answer Bankbote cannot read
 * @param withoutFields why the app names no fields, or null when it named its list
 */
public record BankboteApp(
    ErpNextException refusal, List<String> bankTransactionFields, String withoutFields) {

  public BankboteApp {
    bankTransactionFields = List.copyOf(bankTransactionFields);
  }

  /** Throws the refusal, when there is one. */
  public void require() throws ErpNextException {
    if (refusal != null) {
      throw refusal;
    }
  }
}
