package com.encircle360.oss.bankbote.delivery;

import static org.assertj.core.api.Assertions.assertThat;

import com.encircle360.oss.bankbote.erpnext.BankTransactionDocument;
import com.encircle360.oss.bankbote.erpnext.StructuredFields;
import com.encircle360.oss.bankbote.source.SourceTransaction;
import com.encircle360.oss.bankbote.source.StructuredData;
import java.math.BigDecimal;
import java.time.LocalDate;
import java.util.List;
import java.util.Map;
import org.junit.jupiter.api.Test;

class BankTransactionMapperTest {

  private static SourceTransaction transaction(String amount, String counterpartyAccount) {
    return new SourceTransaction(
        "41",
        LocalDate.of(2026, 11, 25),
        LocalDate.of(2026, 11, 26),
        new BigDecimal(amount),
        false,
        "Invoice 2026-0042",
        "Example Trading GmbH",
        counterpartyAccount,
        "SEPA transfer",
        "E2E-1",
        "TX-41");
  }

  private static final String ID = "b1-r-99684f9a4eb07a1404badb1bf21830fd-1";

  @Test
  void mapsAWithdrawal() {
    BankTransactionDocument document =
        BankTransactionMapper.map(
            transaction("-1234.56", "de87 1234 5678 0000 0000 02"), ID, "Main - EX", "EUR");

    assertThat(document)
        .isEqualTo(
            new BankTransactionDocument(
                LocalDate.of(2026, 11, 25),
                "Main - EX",
                "EUR",
                "Invoice 2026-0042",
                "E2E-1",
                ID,
                new BigDecimal("0.00"),
                new BigDecimal("1234.56"),
                "SEPA transfer",
                "Example Trading GmbH",
                "DE87123456780000000002",
                ""));
  }

  @Test
  void mapsADepositAndAnAccountNumberThatIsNoIban() {
    BankTransactionDocument document =
        BankTransactionMapper.map(transaction("99.10", "1234567"), ID, "Main - EX", "EUR");

    assertThat(document.deposit()).isEqualTo(new BigDecimal("99.10"));
    assertThat(document.withdrawal()).isEqualTo(new BigDecimal("0.00"));
    assertThat(document.bankPartyIban()).isEmpty();
    assertThat(document.bankPartyAccountNumber()).isEqualTo("1234567");
  }

  @Test
  void mapsAZeroAmountToNeitherSide() {
    BankTransactionDocument document =
        BankTransactionMapper.map(transaction("0.00", ""), ID, "Main - EX", "EUR");

    assertThat(document.deposit()).isEqualTo(new BigDecimal("0.00"));
    assertThat(document.withdrawal()).isEqualTo(new BigDecimal("0.00"));
  }

  @Test
  void shortensDataFieldsToTheLengthOfERPNext() {
    SourceTransaction transaction =
        new SourceTransaction(
            "1",
            LocalDate.of(2026, 11, 25),
            null,
            BigDecimal.ONE,
            false,
            "p".repeat(500),
            "n".repeat(200),
            "a".repeat(200),
            "t".repeat(200),
            "r".repeat(200),
            "");

    BankTransactionDocument document =
        BankTransactionMapper.map(transaction, ID, "Main - EX", "EUR");

    assertThat(document.description()).hasSize(500);
    assertThat(document.referenceNumber()).hasSize(200);
    assertThat(document.bankPartyName()).hasSize(140);
    assertThat(document.bankPartyAccountNumber()).hasSize(140);
    assertThat(document.transactionType()).hasSize(50);
  }

  /**
   * A row of PayPal: the counterparty's PayPal id is no IBAN and goes to the account number, a long
   * reference and a description of several lines stay whole, as {@code reference_number} and {@code
   * description} are Small Text in ERPNext 16; the type of a fee row fits the 50 characters of
   * {@code transaction_type}, and the identifier comes from the identity, never from a cut field.
   */
  @Test
  void mapsAPayPalRowWithItsCounterpartyIdAsAccountNumberAndKeepsLongTexts() {
    String reference = "INV-" + "9".repeat(123);
    String description =
        "Example order 7XY12345AB678901C\nExample note\nINV-1\ncustom\nPayPal 7XY12345AB678901C";
    SourceTransaction gross =
        new SourceTransaction(
            "3",
            LocalDate.of(2026, 11, 21),
            null,
            new BigDecimal("-50.00"),
            false,
            description,
            "Erika " + "Example".repeat(30),
            "PAYERB678901C",
            "T1107-fee",
            reference,
            "",
            new com.encircle360.oss.bankbote.source.SourceIdentity(
                LocalDate.of(2026, 11, 20), "7XY12345AB678901C", "f"));
    String id =
        TransactionIds.transactionId(
            com.encircle360.oss.bankbote.account.AccountNumber.parse("PAYPAL:AB2CDEFGH3JMN:EUR"),
            gross,
            1);

    BankTransactionDocument document =
        BankTransactionMapper.map(gross, id, "PayPal EUR - A", "EUR");

    assertThat(document.bankPartyIban()).isEmpty();
    assertThat(document.bankPartyAccountNumber()).isEqualTo("PAYERB678901C");
    assertThat(document.referenceNumber()).isEqualTo(reference);
    assertThat(document.description()).isEqualTo(description);
    assertThat(document.transactionType()).isEqualTo("T1107-fee");
    assertThat(document.bankPartyName()).hasSize(BankTransactionMapper.DATA_LENGTH);
    assertThat(document.withdrawal()).isEqualTo(new BigDecimal("50.00"));
    assertThat(document.date()).isEqualTo(LocalDate.of(2026, 11, 21));
    assertThat(document.transactionId()).isEqualTo(id).startsWith("b1-p-").endsWith("-1");
  }

  private static SourceTransaction withStructuredData(StructuredData data) {
    SourceTransaction plain = transaction("-1234.56", "");
    return new SourceTransaction(
        plain.id(),
        plain.bookingDate(),
        plain.valueDate(),
        plain.amount(),
        false,
        plain.purpose(),
        plain.counterpartyName(),
        plain.counterpartyAccount(),
        plain.type(),
        plain.reference(),
        plain.bankId(),
        null,
        data);
  }

  @Test
  void putsEveryValueOfTheStructuredDataInItsFieldInTheOrderOfTheApp() {
    StructuredData data =
        new StructuredData(
            "E2E-1", "MANDATE-1", "DE00ZZZ00000000001", "105", "997", "GDDS", "BANKREF1", "1AB2");

    BankTransactionDocument document =
        BankTransactionMapper.map(
            withStructuredData(data), ID, "Main - EX", "EUR", StructuredFields.FILLED);

    assertThat(document.structuredFields())
        .containsExactly(
            Map.entry("bankbote_end_to_end_id", "E2E-1"),
            Map.entry("bankbote_mandate_reference", "MANDATE-1"),
            Map.entry("bankbote_creditor_id", "DE00ZZZ00000000001"),
            Map.entry("bankbote_transaction_code", "105"),
            Map.entry("bankbote_transaction_code_addition", "997"),
            Map.entry("bankbote_purpose_code", "GDDS"),
            Map.entry("bankbote_paypal_bank_reference_id", "BANKREF1"),
            Map.entry("bankbote_paypal_reference_id", "1AB2"));
    assertThat(document.referenceNumber()).isEqualTo("E2E-1");
  }

  @Test
  void leavesOutWhatTheTargetDoesNotHoldWhatIsEmptyAndWhatIsLongerThanAField() {
    StructuredData data = StructuredData.sepa("E2E-1", "M".repeat(141), "", "105", "", "GDDS");

    BankTransactionDocument held =
        BankTransactionMapper.map(
            withStructuredData(data),
            ID,
            "Main - EX",
            "EUR",
            List.of(
                StructuredFields.END_TO_END_ID,
                StructuredFields.MANDATE_REFERENCE,
                StructuredFields.CREDITOR_ID,
                StructuredFields.PURPOSE_CODE));
    BankTransactionDocument none =
        BankTransactionMapper.map(withStructuredData(data), ID, "Main - EX", "EUR", List.of());
    BankTransactionDocument longest =
        BankTransactionMapper.map(
            withStructuredData(StructuredData.sepa("E".repeat(140), "", "", "", "", "")),
            ID,
            "Main - EX",
            "EUR",
            StructuredFields.FILLED);

    assertThat(held.structuredFields())
        .containsExactly(
            Map.entry("bankbote_end_to_end_id", "E2E-1"),
            Map.entry("bankbote_purpose_code", "GDDS"));
    assertThat(none.structuredFields()).isEmpty();
    assertThat(none)
        .isEqualTo(BankTransactionMapper.map(transaction("-1234.56", ""), ID, "Main - EX", "EUR"));
    assertThat(longest.structuredFields()).containsOnlyKeys("bankbote_end_to_end_id");
  }
}
