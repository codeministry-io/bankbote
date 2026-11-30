package com.encircle360.oss.bankbote.delivery;

import com.encircle360.oss.bankbote.account.Iban;
import com.encircle360.oss.bankbote.erpnext.BankTransactionDocument;
import com.encircle360.oss.bankbote.erpnext.StructuredFields;
import com.encircle360.oss.bankbote.source.SourceTransaction;
import com.encircle360.oss.bankbote.source.StructuredData;
import java.math.BigDecimal;
import java.util.Collection;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.Optional;
import java.util.Set;

/** Makes the Bank Transaction of ERPNext from a booked transaction of the source. */
final class BankTransactionMapper {

  /** The length of a field of type Data in Frappe. */
  static final int DATA_LENGTH = 140;

  /** The length of {@code transaction_type} in the DocType Bank Transaction of ERPNext 16. */
  static final int TYPE_LENGTH = 50;

  private BankTransactionMapper() {}

  /** The Bank Transaction without structured bank data. */
  static BankTransactionDocument map(
      SourceTransaction transaction, String transactionId, String bankAccount, String currency) {
    return map(transaction, transactionId, bankAccount, currency, Set.of());
  }

  /**
   * The Bank Transaction under the {@code transaction_id} of {@link TransactionIds}, the same for
   * every run, which makes delivery idempotent, with the structured bank data the target holds.
   *
   * @param held the custom fields of structured bank data the target holds
   */
  static BankTransactionDocument map(
      SourceTransaction transaction,
      String transactionId,
      String bankAccount,
      String currency,
      Collection<String> held) {
    BigDecimal amount = transaction.amount();
    BigDecimal zero = BigDecimal.ZERO.setScale(amount.scale());
    Optional<Iban> partyIban = Iban.tryParse(transaction.counterpartyAccount());
    return new BankTransactionDocument(
        transaction.bookingDate(),
        bankAccount,
        currency,
        transaction.purpose(),
        transaction.reference(),
        transactionId,
        amount.signum() > 0 ? amount : zero,
        amount.signum() < 0 ? amount.negate() : zero,
        cut(transaction.type(), TYPE_LENGTH),
        data(transaction.counterpartyName()),
        partyIban.map(Iban::value).orElse(""),
        partyIban.isPresent() ? "" : data(transaction.counterpartyAccount()),
        structured(transaction.structured(), held));
  }

  /**
   * The values of the structured data in the fields the target holds. An empty value is left out,
   * and so is one longer than a field of type Data: an identifier cut short would name another.
   */
  static Map<String, String> structured(StructuredData data, Collection<String> held) {
    Map<String, String> values = new LinkedHashMap<>();
    values.put(StructuredFields.END_TO_END_ID, data.endToEndId());
    values.put(StructuredFields.MANDATE_REFERENCE, data.mandateReference());
    values.put(StructuredFields.CREDITOR_ID, data.creditorId());
    values.put(StructuredFields.TRANSACTION_CODE, data.transactionCode());
    values.put(StructuredFields.TRANSACTION_CODE_ADDITION, data.transactionCodeAddition());
    values.put(StructuredFields.PURPOSE_CODE, data.purposeCode());
    values.put(StructuredFields.PAYPAL_BANK_REFERENCE_ID, data.payPalBankReferenceId());
    values.put(StructuredFields.PAYPAL_REFERENCE_ID, data.payPalReferenceId());
    values
        .entrySet()
        .removeIf(entry ->
            !held.contains(entry.getKey())
                || entry.getValue().isEmpty()
                || entry.getValue().length() > DATA_LENGTH);
    return values;
  }

  private static String data(String value) {
    return cut(value, DATA_LENGTH);
  }

  private static String cut(String value, int length) {
    return value.length() > length ? value.substring(0, length) : value;
  }
}
