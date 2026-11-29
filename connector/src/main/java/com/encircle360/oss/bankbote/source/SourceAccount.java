package com.encircle360.oss.bankbote.source;

import com.encircle360.oss.bankbote.account.AccountKey;
import com.encircle360.oss.bankbote.account.AccountNumber;
import com.encircle360.oss.bankbote.account.Iban;
import java.util.Optional;

/**
 * An account of the source, known by its IBAN or, for an account that has none, by an account
 * number.
 *
 * @param id the id of the account at the source
 * @param iban the IBAN as the source holds it, possibly empty or not an IBAN
 * @param currency the ISO 4217 code of the account currency, possibly empty
 * @param number the account number that identifies an account without an IBAN, or null
 */
public record SourceAccount(String id, String iban, String currency, AccountNumber number) {

  /** An account known by its IBAN, or by nothing when the source holds no valid one. */
  public SourceAccount(String id, String iban, String currency) {
    this(id, iban, currency, null);
  }

  /** An account without an IBAN, known by an account number. */
  public static SourceAccount withNumber(String id, AccountNumber number, String currency) {
    return new SourceAccount(id, "", currency, number);
  }

  /** The IBAN, when the source holds a valid one. */
  public Optional<Iban> validIban() {
    return Iban.tryParse(iban);
  }

  /** What identifies the account: its account number, or else its IBAN when it is valid. */
  public Optional<AccountKey> key() {
    return number != null ? Optional.of(number) : validIban().map(AccountKey.class::cast);
  }

  @Override
  public String toString() {
    if (number != null) {
      return "SourceAccount[id=" + id + ", account=" + number.masked() + "]";
    }
    return "SourceAccount[id="
        + id
        + ", iban="
        + validIban().map(Iban::masked).orElse("none")
        + "]";
  }
}
