package com.encircle360.oss.bankbote.account;

/**
 * What identifies an account of a source and the one company Bank Account in ERPNext it is
 * delivered to: an {@link Iban} or an {@link AccountNumber}. Both give their masked form in {@code
 * toString()}, so a key that reaches a log message never shows in full.
 */
public sealed interface AccountKey permits Iban, AccountNumber {

  /**
   * The canonical form, for requests to ERPNext and the identifiers of transactions. Never for
   * logs.
   */
  String value();

  /** The form for logs, reports and the health output. */
  String masked();

  /** Which kind of key this is, and so which field of the Bank Account in ERPNext holds it. */
  Kind kind();

  /**
   * The kinds of keys, each with the field of the DocType Bank Account of ERPNext that holds it.
   */
  enum Kind {
    IBAN("iban", "IBAN"),
    ACCOUNT_NUMBER("bank_account_no", "account number");

    private final String field;
    private final String noun;

    Kind(String field, String noun) {
      this.field = field;
      this.noun = noun;
    }

    /** The field of the Bank Account in ERPNext that holds a key of this kind. */
    public String field() {
      return field;
    }

    /** How messages name a key of this kind, such as {@code IBAN}. */
    public String noun() {
      return noun;
    }
  }
}
