package com.encircle360.oss.bankbote.qonto;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import java.math.BigDecimal;
import java.nio.charset.StandardCharsets;
import java.time.Duration;
import java.time.Instant;
import java.util.List;
import org.junit.jupiter.api.Test;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;
import tools.jackson.databind.node.ObjectNode;

class QontoValuesTest {

  private static final JsonMapper JSON = JsonMapper.builder().build();
  private static final String ACCOUNT = "018f71db-c635-78b5-b90a-ea05de98c2bf";
  private static final String ID = "df346899-3595-421a-8b26-f9d9616ce496";

  private static JsonNode json(String text) {
    return JSON.readTree(text);
  }

  /** A completed row as the example of "List transactions", with {@code changed} replacing. */
  private static JsonNode row(String changed) {
    ObjectNode row =
        (ObjectNode)
            json(
                "{\"id\":\""
                    + ID
                    + "\",\"transaction_id\":\"example-gmbh-1234-7468\",\"amount\":0.43,"
                    + "\"amount_cents\":43,\"side\":\"debit\",\"operation_type\":\"transfer\","
                    + "\"currency\":\"EUR\",\"local_currency\":\"EUR\",\"label\":\"Example Supplier\","
                    + "\"settled_at\":\"2026-11-26T08:01:12.000Z\","
                    + "\"emitted_at\":\"2026-11-25T16:22:37.000Z\","
                    + "\"created_at\":\"2026-11-25T16:22:37.418Z\","
                    + "\"updated_at\":\"2026-11-26T08:01:12.000Z\",\"status\":\"completed\","
                    + "\"note\":\"Example note\",\"reference\":\"Example invoice 7\","
                    + "\"bank_account_id\":\""
                    + ACCOUNT
                    + "\",\"transfer\":{\"counterparty_account_number\":\"DE60123456780000000003\","
                    + "\"counterparty_account_number_format\":\"IBAN\"}}");
    row.setAll((ObjectNode) json(changed));
    return row;
  }

  private static QontoTransaction read(String changed) {
    return QontoValues.transaction(row(changed), ACCOUNT, "EUR");
  }

  @Test
  void countsCentsByTheDecimalsOfACurrencyWithFixedDecimals() {
    assertThat(QontoValues.fractionDigits("EUR")).isEqualTo(2);
    assertThat(QontoValues.fractionDigits("JPY")).isZero();
    for (String currency : new String[] {null, "eur", "EURO", "ABC", "XXX"}) {
      assertThatThrownBy(() -> QontoValues.fractionDigits(currency))
          .hasMessage("not an ISO 4217 currency code with fixed decimals");
    }
  }

  @Test
  void readsADateAndTimeOnlyInIso8601WithSecondsAndOffset() {
    assertThat(QontoValues.instant(json("\"2026-11-26T08:01:12.000Z\""), "settled_at"))
        .isEqualTo(Instant.parse("2026-11-26T08:01:12Z"));
    assertThat(QontoValues.instant(json("\"2026-11-26T09:01:12+01:00\""), "settled_at"))
        .isEqualTo(Instant.parse("2026-11-26T08:01:12Z"));
    for (String value :
        new String[] {
          "null",
          "1764144072",
          "\"\"",
          "\"2026-11-26\"",
          "\"2026-11-26 08:01:12.123047\"",
          "\"2026-13-26T08:01:12Z\""
        }) {
      assertThatThrownBy(() -> QontoValues.instant(json(value), "settled_at"))
          .hasMessage("settled_at is no ISO 8601 date and time");
    }
    assertThatThrownBy(() -> QontoValues.instant(null, "created_at"))
        .hasMessage("created_at is no ISO 8601 date and time");
  }

  @Test
  void readsTheBankAccountsOfTheOrganizationWithEmptyTextsForWhatIsMissing() {
    List<QontoAccount> accounts =
        QontoValues.accounts(
            json(
                "{\"organization\":{\"bank_accounts\":[{\"id\":\""
                    + ACCOUNT
                    + "\",\"iban\":\"DE17123456780000000001\",\"currency\":\"EUR\","
                    + "\"is_external_account\":false},{\"iban\":null,\"currency\":7,"
                    + "\"is_external_account\":true,\"status\":\"closed\"},{\"status\":\"Closed\"}]}}"));

    assertThat(accounts)
        .containsExactly(
            new QontoAccount(ACCOUNT, "DE17123456780000000001", "EUR", false, false),
            new QontoAccount("", "", "", true, true),
            new QontoAccount("", "", "", false, false));
    assertThat(accounts.getFirst()).hasToString("QontoAccount[]");
  }

  @Test
  void anAnswerWithoutAListOfBankAccountsIsRefused() {
    for (String answer :
        new String[] {"{}", "{\"organization\":{}}", "{\"organization\":{\"bank_accounts\":{}}}"}) {
      assertThatThrownBy(() -> QontoValues.accounts(json(answer)))
          .hasMessage("without a list of bank accounts");
    }
  }

  @Test
  void readsACompletedTransactionWithItsAmountFromTheCentsAndItsSignFromTheSide() {
    QontoTransaction debit = read("{}");
    QontoTransaction credit = read("{\"side\":\"credit\",\"amount_cents\":123456}");

    assertThat(debit)
        .isEqualTo(
            new QontoTransaction(
                ID,
                Instant.parse("2026-11-25T16:22:37.418Z"),
                Instant.parse("2026-11-26T08:01:12Z"),
                new BigDecimal("-0.43"),
                "transfer",
                "Example Supplier",
                "Example invoice 7",
                "Example note",
                "example-gmbh-1234-7468",
                "DE60123456780000000003",
                null,
                ""));
    assertThat(credit.amount()).isEqualTo(new BigDecimal("1234.56"));
    assertThat(debit).hasToString("QontoTransaction[]");
  }

  @Test
  void theFloatingPointAmountIsNeverReadAndCentsThatAreNoWholeNumberAreRefused() {
    assertThat(read("{\"amount\":999.99,\"amount_cents\":1}").amount())
        .isEqualTo(new BigDecimal("-0.01"));
    assertThat(read("{\"amount_cents\":0}").amount()).isEqualByComparingTo("0");
    for (String cents :
        new String[] {"null", "43.0", "\"43\"", "-43", "99999999999999999999", "4.3e1"}) {
      assertThatThrownBy(() -> read("{\"amount_cents\":" + cents + "}"))
          .hasMessage("amount_cents is no whole number of zero or more");
    }
    ObjectNode without = (ObjectNode) row("{}");
    without.remove("amount_cents");
    assertThatThrownBy(() -> QontoValues.transaction(without, ACCOUNT, "EUR"))
        .hasMessage("amount_cents is no whole number of zero or more");
  }

  @Test
  void whatCannotBeReadSafelyIsRefusedWithAReasonThatNamesNoContent() {
    assertThatThrownBy(() -> QontoValues.transaction(json("[]"), ACCOUNT, "EUR"))
        .hasMessage("is not an object");
    assertThatThrownBy(() -> read("{\"id\":\"example-gmbh-1234-7468\"}"))
        .hasMessage("has no id that is a UUID");
    assertThatThrownBy(() -> read("{\"id\":null}")).hasMessage("has no id that is a UUID");
    assertThatThrownBy(() -> read("{\"bank_account_id\":\"27e7e433-453c-4c32-bd3f-6802ae05940e\"}"))
        .hasMessage("belongs to another bank account");
    assertThatThrownBy(() -> read("{\"bank_account_id\":null}"))
        .hasMessage("belongs to another bank account");
    assertThatThrownBy(() -> read("{\"status\":\"pending\"}"))
        .hasMessage("status is not completed");
    assertThatThrownBy(() -> read("{\"settled_at\":null}"))
        .hasMessage("settled_at is no ISO 8601 date and time");
    assertThatThrownBy(() -> read("{\"created_at\":\"yesterday\"}"))
        .hasMessage("created_at is no ISO 8601 date and time");
    assertThatThrownBy(() -> read("{\"currency\":\"USD\"}"))
        .hasMessage("currency is not the currency of the account");
    assertThatThrownBy(() -> read("{\"side\":\"both\"}"))
        .hasMessage("side is neither credit nor debit");
    assertThatThrownBy(() -> read("{\"side\":null}"))
        .hasMessage("side is neither credit nor debit");
  }

  @Test
  void theIdOfTheBankAccountIsComparedWithoutRegardToCase() {
    assertThat(
            QontoValues.transaction(row("{}"), ACCOUNT.toUpperCase(java.util.Locale.ROOT), "EUR")
                .id())
        .isEqualTo(ID);
  }

  @Test
  void textsAreCleanedOfLineBreaksAndControlCharactersAndMissingOnesAreEmpty() {
    QontoTransaction transaction =
        read(
            "{\"label\":\" Example\\n Supplier\\u0000 \",\"reference\":null,\"note\":7,"
                + "\"operation_type\":\"card\\r\\nforged\",\"transaction_id\":null}");

    assertThat(transaction.label()).isEqualTo("Example Supplier");
    assertThat(transaction.reference()).isEmpty();
    assertThat(transaction.note()).isEmpty();
    assertThat(transaction.operationType()).isEqualTo("card forged");
    assertThat(transaction.humanId()).isEmpty();
  }

  @Test
  void aHumanReadableIdLongerThanAReferenceFieldIsLeftOutRatherThanCut() {
    assertThat(read("{\"transaction_id\":\"" + "x".repeat(140) + "\"}").humanId()).hasSize(140);
    assertThat(read("{\"transaction_id\":\"" + "x".repeat(141) + "\"}").humanId()).isEmpty();
  }

  @Test
  void theCounterpartyAccountIsTakenOnlyFromANestedObjectThatMarksItAsAnIban() {
    assertThat(read("{\"transfer\":null}").counterpartyIban()).isEmpty();
    assertThat(
            read("{\"transfer\":null,\"swift_income\":{\"counterparty_account_number\":\"12345\","
                    + "\"counterparty_account_number_format\":\"unstructured\"}}")
                .counterpartyIban())
        .isEmpty();
    assertThat(
            read("{\"transfer\":null,\"direct_debit\":{\"counterparty_account_number\":"
                    + "\" DE33123456780000000004 \","
                    + "\"counterparty_account_number_format\":\"IBAN\"}}")
                .counterpartyIban())
        .isEqualTo("DE33123456780000000004");
    assertThat(
            read("{\"transfer\":{\"counterparty_account_number_format\":\"IBAN\"}}")
                .counterpartyIban())
        .isEmpty();
  }

  @Test
  void thePurposeIsReferenceNoteAndKindOfOperationOnePerLineWithoutEmptyOrEqualLines() {
    assertThat(QontoValues.purpose(read("{}")))
        .isEqualTo("Example invoice 7\nExample note\ntransfer");
    assertThat(QontoValues.purpose(read("{\"reference\":null,\"note\":\"transfer\"}")))
        .isEqualTo("transfer");
    assertThat(
            QontoValues.purpose(read("{\"reference\":null,\"note\":null,\"operation_type\":null}")))
        .isEmpty();
  }

  @Test
  void aPaymentInAnotherCurrencyThanTheAccountCarriesItsOriginalAmountAsALineOfThePurpose() {
    QontoTransaction card =
        read(
            "{\"operation_type\":\"card\",\"reference\":null,\"note\":null,"
                + "\"local_currency\":\"USD\",\"local_amount\":0.1,\"local_amount_cents\":1234}");

    assertThat(card.original()).isEqualTo("12.34 USD");
    assertThat(QontoValues.purpose(card)).isEqualTo("card\nOriginal amount: 12.34 USD");
    assertThat(read("{\"local_currency\":\"JPY\",\"local_amount_cents\":500}").original())
        .isEqualTo("500 JPY");
    assertThat(read("{\"local_currency\":\"USD\",\"local_amount_cents\":0}").original())
        .isEqualTo("0.00 USD");
  }

  @Test
  void anOriginalAmountThatIsMissingOrCannotBeReadStrictlyIsLeftOutAndNeverRefusesTheRow() {
    assertThat(read("{\"local_currency\":\"EUR\",\"local_amount_cents\":43}").original()).isEmpty();
    for (String changed :
        new String[] {
          "{\"local_currency\":\"USD\"}",
          "{\"local_currency\":\"USD\",\"local_amount_cents\":null}",
          "{\"local_currency\":\"USD\",\"local_amount_cents\":12.5}",
          "{\"local_currency\":\"USD\",\"local_amount_cents\":\"1234\"}",
          "{\"local_currency\":\"USD\",\"local_amount_cents\":-1}",
          "{\"local_currency\":\"USD\",\"local_amount_cents\":99999999999999999999}",
          "{\"local_currency\":null,\"local_amount_cents\":1234}",
          "{\"local_currency\":\"usd\",\"local_amount_cents\":1234}",
          "{\"local_currency\":\"US dollars\",\"local_amount_cents\":1234}"
        }) {
      QontoTransaction transaction = read(changed);
      assertThat(transaction.original()).isEmpty();
      assertThat(QontoValues.purpose(transaction))
          .isEqualTo("Example invoice 7\nExample note\ntransfer");
    }
  }

  @Test
  void readsTheBalanceAfterTheTransactionFromTheCentsAndLeavesItOutWhenItIsNoWholeNumber() {
    assertThat(read("{\"settled_balance_cents\":11110}").settledBalance())
        .isEqualTo(new BigDecimal("111.10"));
    assertThat(read("{\"settled_balance_cents\":-250}").settledBalance())
        .isEqualTo(new BigDecimal("-2.50"));
    for (String changed :
        new String[] {
          "{\"settled_balance_cents\":null}",
          "{\"settled_balance_cents\":111.1}",
          "{\"settled_balance_cents\":\"11110\"}",
          "{\"settled_balance_cents\":99999999999999999999}"
        }) {
      assertThat(read(changed).settledBalance()).isNull();
    }
    assertThat(read("{}").settledBalance()).isNull();
  }

  @Test
  void namesTheCodeOfAnErrorOnlyInTheFormQontoDocuments() {
    assertThat(
            QontoValues.errorCode(
                bytes(
                    "{\"errors\":[{\"code\":\"search_limit_reached\",\"detail\":\"x\"}],"
                        + "\"trace_id\":\"6f1a\"}")))
        .isEqualTo(" search_limit_reached");
    for (String body :
        new String[] {
          "<html>",
          "{}",
          "{\"errors\":[]}",
          "{\"errors\":[{\"code\":7}]}",
          "{\"errors\":[{\"code\":\"Not A Code\"}]}"
        }) {
      assertThat(QontoValues.errorCode(bytes(body))).isEmpty();
    }
  }

  @Test
  void readsRetryAfterOnlyAsSeconds() {
    assertThat(QontoValues.retryAfter(" 60 ")).isEqualTo(Duration.ofSeconds(60));
    assertThat(QontoValues.retryAfter("0")).isEqualTo(Duration.ZERO);
    assertThat(QontoValues.retryAfter(null)).isNull();
    assertThat(QontoValues.retryAfter("soon")).isNull();
    assertThat(QontoValues.retryAfter("Wed, 21 Oct 2026 07:28:00 GMT")).isNull();
  }

  @Test
  void theStatusOfARowIsEmptyWhenItNamesNone() {
    assertThat(QontoValues.status(row("{\"status\":\"reversed\"}"))).isEqualTo("reversed");
    assertThat(QontoValues.status(row("{\"status\":null}"))).isEmpty();
    assertThat(QontoValues.status(json("[]"))).isEmpty();
  }

  private static byte[] bytes(String text) {
    return text.getBytes(StandardCharsets.UTF_8);
  }
}
