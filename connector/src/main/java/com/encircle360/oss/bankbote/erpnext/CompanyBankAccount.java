package com.encircle360.oss.bankbote.erpnext;

/**
 * A Bank Account of ERPNext that belongs to the company, with its IBAN and its account number
 * ({@code bank_account_no}) as ERPNext holds them, empty when it has none.
 */
public record CompanyBankAccount(String name, String iban, String bankAccountNo) {

  /** A Bank Account without an account number. */
  public CompanyBankAccount(String name, String iban) {
    this(name, iban, "");
  }

  @Override
  public String toString() {
    return "CompanyBankAccount[name=" + name + "]";
  }
}
