package com.encircle360.oss.bankbote.paypal;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import java.math.BigDecimal;
import java.time.Duration;
import java.time.Instant;
import org.junit.jupiter.api.Test;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

class PayPalValuesTest {

  private static final JsonMapper JSON = JsonMapper.builder().build();

  private static JsonNode json(String text) {
    return JSON.readTree(text);
  }

  private static JsonNode money(String currency, String value) {
    return json("{\"currency_code\":\"" + currency + "\",\"value\":\"" + value + "\"}");
  }

  private static String row(String info) {
    return row(info, "");
  }

  private static String row(String info, String payer) {
    return "{\"transaction_info\":{\"transaction_id\":\"5TY05013RG002845M\","
        + "\"transaction_event_code\":\"T0006\","
        + "\"transaction_initiation_date\":\"2026-11-20T10:15:30Z\","
        + "\"transaction_amount\":{\"currency_code\":\"EUR\",\"value\":\"465.00\"}"
        + info
        + "}"
        + payer
        + "}";
  }

  @Test
  void readsAnAmountExactlyAtTheDecimalsOfItsCurrency() {
    assertThat(PayPalValues.amount(money("EUR", "465.5"), "x"))
        .isEqualTo(new PayPalAmount(new BigDecimal("465.50"), "EUR"));
    assertThat(PayPalValues.amount(money("EUR", "-0.35"), "x").value())
        .isEqualByComparingTo("-0.35");
    assertThat(PayPalValues.amount(money("USD", ".5"), "x").value()).isEqualTo("0.50");
    assertThat(PayPalValues.amount(money("TND", "1.125"), "x").value()).isEqualTo("1.125");
    assertThat(PayPalValues.amount(money("EUR", "12"), "x").value()).isEqualTo("12.00");
  }

  @Test
  void treatsTheZeroDigitCurrenciesOfPayPalsListWithoutDecimals() {
    assertThat(PayPalValues.amount(money("JPY", "1200"), "x").value()).isEqualTo("1200");
    assertThat(PayPalValues.amount(money("HUF", "1200.00"), "x").value()).isEqualTo("1200");
    assertThat(PayPalValues.fractionDigits("TWD")).isZero();
    assertThatThrownBy(() -> PayPalValues.amount(money("HUF", "1200.50"), "fee_amount"))
        .hasMessage("fee_amount has more decimals than its currency");
  }

  @Test
  void refusesAmountsTheSpecificationDoesNotAllow() {
    for (String value : new String[] {"1,00", "1.000,00", "1e3", "+1.00", "", " 1.00", "1.", "-"}) {
      assertThatThrownBy(() -> PayPalValues.amount(money("EUR", value), "transaction_amount"))
          .as(value)
          .hasMessage("transaction_amount is not a decimal number as specified");
    }
    assertThatThrownBy(() -> PayPalValues.amount(money("EUR", "1".repeat(33)), "x"))
        .hasMessage("x is not a decimal number as specified");
    assertThatThrownBy(() -> PayPalValues.amount(money("EUR", "1.001"), "x"))
        .hasMessage("x has more decimals than its currency");
    assertThatThrownBy(
            () -> PayPalValues.amount(json("{\"currency_code\":\"EUR\",\"value\":1.5}"), "x"))
        .hasMessage("x is not a decimal number as specified");
    assertThatThrownBy(() -> PayPalValues.amount(json("{\"currency_code\":\"EUR\"}"), "x"))
        .hasMessage("x is not a decimal number as specified");
  }

  @Test
  void refusesMoneyWithoutAKnownCurrency() {
    for (String currency : new String[] {"eur", "EURO", "QQQ", "XAU"}) {
      assertThatThrownBy(() -> PayPalValues.amount(money(currency, "1.00"), "x"))
          .as(currency)
          .hasMessage("x has no ISO 4217 currency code with fixed decimals");
    }
    assertThatThrownBy(() -> PayPalValues.amount(json("{\"value\":\"1.00\"}"), "x"))
        .hasMessage("x has no ISO 4217 currency code with fixed decimals");
    assertThatThrownBy(
            () -> PayPalValues.amount(json("{\"currency_code\":7,\"value\":\"1\"}"), "x"))
        .hasMessage("x has no ISO 4217 currency code with fixed decimals");
    assertThatThrownBy(() -> PayPalValues.amount(json("\"1.00\""), "x"))
        .hasMessage("x is not an object of currency and value");
    assertThatThrownBy(() -> PayPalValues.amount(null, "x"))
        .hasMessage("x is not an object of currency and value");
    assertThatThrownBy(() -> PayPalValues.fractionDigits(null))
        .isInstanceOf(IllegalArgumentException.class);
  }

  @Test
  void readsRfc3339TimesWithSecondsAndOffsetAsInstants() {
    assertThat(PayPalValues.instant(json("\"2026-11-20T10:15:30Z\""), "x"))
        .isEqualTo(Instant.parse("2026-11-20T10:15:30Z"));
    assertThat(PayPalValues.instant(json("\"2026-11-20T02:15:30-08:00\""), "x"))
        .isEqualTo(Instant.parse("2026-11-20T10:15:30Z"));
    assertThat(PayPalValues.instant(json("\"2026-11-20t10:15:30.250z\""), "x"))
        .isEqualTo(Instant.parse("2026-11-20T10:15:30.250Z"));
  }

  @Test
  void refusesTimesOutsideRfc3339() {
    for (String time :
        new String[] {
          "2026-11-20T10:15Z",
          "2026-11-20T10:15:30+0000",
          "2026-11-20T10:15:30",
          "2026-11-20 10:15:30Z",
          "2026-02-31T10:15:30Z",
          "2026-11-20T10:15:60Z",
          "20.11.2026"
        }) {
      assertThatThrownBy(() -> PayPalValues.instant(json("\"" + time + "\""), "as_of_time"))
          .as(time)
          .hasMessage("as_of_time is not an RFC 3339 date and time");
    }
    assertThatThrownBy(() -> PayPalValues.instant(json("1700000000"), "x"))
        .isInstanceOf(IllegalArgumentException.class);
    assertThatThrownBy(() -> PayPalValues.instant(null, "x"))
        .isInstanceOf(IllegalArgumentException.class);
    assertThat(PayPalValues.optionalInstant(null, "x")).isNull();
    assertThat(PayPalValues.optionalInstant(json("null"), "x")).isNull();
  }

  @Test
  void knowsTheFourDocumentedStatusesAndNothingElse() {
    assertThat(PayPalStatus.of("S")).isEqualTo(PayPalStatus.SUCCESS);
    assertThat(PayPalStatus.of("P")).isEqualTo(PayPalStatus.PENDING);
    assertThat(PayPalStatus.of("D")).isEqualTo(PayPalStatus.DENIED);
    assertThat(PayPalStatus.of("V")).isEqualTo(PayPalStatus.REVERSED);
    assertThat(PayPalStatus.of("s")).isEqualTo(PayPalStatus.UNKNOWN);
    assertThat(PayPalStatus.of("")).isEqualTo(PayPalStatus.UNKNOWN);
    assertThat(PayPalStatus.of(null)).isEqualTo(PayPalStatus.UNKNOWN);
    assertThat(PayPalStatus.SUCCESS.deliverable()).isTrue();
    assertThat(PayPalStatus.REVERSED.deliverable()).isTrue();
    assertThat(PayPalStatus.PENDING.deliverable()).isFalse();
    assertThat(PayPalStatus.DENIED.deliverable()).isFalse();
    assertThat(PayPalStatus.UNKNOWN.deliverable()).isFalse();
    assertThat(PayPalStatus.REVERSED.code()).isEqualTo("V");
    assertThat(PayPalStatus.UNKNOWN.code()).isEmpty();
  }

  @Test
  void readsEveryFieldOfARecordThatBankboteDelivers() {
    PayPalTransaction transaction =
        PayPalValues.transaction(
            json(
                row(
                    ",\"paypal_reference_id\":\"8TY05013RG002845N\","
                        + "\"paypal_reference_id_type\":\"TXN\",\"transaction_status\":\"V\","
                        + "\"transaction_updated_date\":\"2026-11-21T08:00:00+01:00\","
                        + "\"fee_amount\":{\"currency_code\":\"EUR\",\"value\":\"-16.11\"},"
                        + "\"transaction_subject\":\"Example order\","
                        + "\"transaction_note\":\"Example note\",\"invoice_id\":\"INV-7\","
                        + "\"custom_field\":\"custom|7\",\"paypal_account_id\":\"COUNTERPARTY1\"",
                    ",\"payer_info\":{\"account_id\":\"PAYERID000001\","
                        + "\"email_address\":\"erika@example.com\","
                        + "\"payer_name\":{\"given_name\":\"Erika\",\"surname\":\"Example\"}}")));

    assertThat(transaction)
        .isEqualTo(
            new PayPalTransaction(
                "5TY05013RG002845M",
                "8TY05013RG002845N",
                "TXN",
                "T0006",
                PayPalStatus.REVERSED,
                Instant.parse("2026-11-20T10:15:30Z"),
                Instant.parse("2026-11-21T07:00:00Z"),
                new PayPalAmount(new BigDecimal("465.00"), "EUR"),
                new PayPalAmount(new BigDecimal("-16.11"), "EUR"),
                "Example order",
                "Example note",
                "INV-7",
                "custom|7",
                "COUNTERPARTY1",
                "Erika Example",
                new PayPalDetails(
                    "erika@example.com",
                    "",
                    "",
                    "",
                    "",
                    java.util.List.of(),
                    "",
                    "",
                    "",
                    "",
                    "",
                    java.util.List.of(),
                    "",
                    "",
                    "",
                    "",
                    null)));
    assertThat(transaction.deliverable()).isTrue();
    assertThat(transaction.hasFee()).isTrue();
  }

  @Test
  void leavesOutFieldsPayPalOmitsAsEmptyOrNull() {
    PayPalTransaction transaction = PayPalValues.transaction(json(row("")));

    assertThat(transaction.referenceId()).isEmpty();
    assertThat(transaction.referenceIdType()).isEmpty();
    assertThat(transaction.status()).isEqualTo(PayPalStatus.UNKNOWN);
    assertThat(transaction.deliverable()).isFalse();
    assertThat(transaction.updated()).isNull();
    assertThat(transaction.fee()).isNull();
    assertThat(transaction.hasFee()).isFalse();
    assertThat(transaction.subject()).isEmpty();
    assertThat(transaction.details()).isEqualTo(PayPalDetails.NONE);
    assertThat(transaction.counterpartyAccountId()).isEmpty();
    assertThat(transaction.payerName()).isEmpty();
    assertThat(
            PayPalValues.transaction(
                    json(
                        row(
                            ",\"fee_amount\":null,\"transaction_note\":null",
                            ",\"payer_info\":null")))
                .fee())
        .isNull();
    assertThat(
            PayPalValues.transaction(
                    json(row(",\"fee_amount\":{\"currency_code\":\"EUR\",\"value\":\"0.00\"}")))
                .hasFee())
        .isFalse();
  }

  @Test
  void takesTheCounterpartyFromThePayerWhenTheRecordNamesNone() {
    assertThat(
            PayPalValues.transaction(
                    json(row("", ",\"payer_info\":{\"account_id\":\"PAYERID000001\"}")))
                .counterpartyAccountId())
        .isEqualTo("PAYERID000001");
  }

  @Test
  void namesThePayerByFullNameThenBusinessNameThenItsParts() {
    assertThat(name("{\"full_name\":\" Erika Example \",\"alternate_full_name\":\"Shop\"}"))
        .isEqualTo("Erika Example");
    assertThat(name("{\"full_name\":\" \",\"alternate_full_name\":\"Example Shop GmbH\"}"))
        .isEqualTo("Example Shop GmbH");
    assertThat(
            name(
                "{\"given_name\":\"Erika\",\"middle_name\":\" \",\"surname\":\"Example\","
                    + "\"alternate_full_name\":\"\"}"))
        .isEqualTo("Erika Example");
    assertThat(name("{}")).isEmpty();
    assertThat(name("null")).isEmpty();
  }

  private static String name(String name) {
    return PayPalValues.transaction(json(row("", ",\"payer_info\":{\"payer_name\":" + name + "}")))
        .payerName();
  }

  @Test
  void refusesARecordThatCannotBeReadSafelyWithAReasonWithoutItsContent() {
    assertUnreadable("[]", "transaction_info is missing");
    assertUnreadable("{\"transaction_info\":\"x\"}", "transaction_info is missing");
    assertUnreadable(
        row("").replace("\"transaction_id\":\"5TY05013RG002845M\",", ""),
        "transaction_id is missing or not as specified");
    assertUnreadable(
        row("").replace("5TY05013RG002845M", "5TY0-5013"),
        "transaction_id is missing or not as specified");
    assertUnreadable(
        row("").replace("\"transaction_event_code\":\"T0006\",", ""),
        "transaction_event_code is missing or not as specified");
    assertUnreadable(
        row("").replace("2026-11-20T10:15:30Z", "2026-11-20T10:15:30+0000"),
        "transaction_initiation_date is not an RFC 3339 date and time");
    assertUnreadable(
        row(",\"transaction_updated_date\":\"yesterday\""),
        "transaction_updated_date is not an RFC 3339 date and time");
    assertUnreadable(
        row("").replace("465.00", "465,00"),
        "transaction_amount is not a decimal number as specified");
    assertUnreadable(
        row(",\"fee_amount\":{\"currency_code\":\"USD\",\"value\":\"-1.00\"}"),
        "fee_amount is in another currency than the amount");
    assertUnreadable(
        row(",\"fee_amount\":{\"currency_code\":\"EUR\",\"value\":\"-1.005\"}"),
        "fee_amount has more decimals than its currency");
    assertUnreadable(row(",\"transaction_subject\":42"), "transaction_subject is not a string");
    assertUnreadable(row("", ",\"payer_info\":[]"), "payer_info is not an object");
    assertUnreadable(
        row("", ",\"payer_info\":{\"payer_name\":\"Erika\"}"), "payer_name is not an object");
    assertThatThrownBy(() -> PayPalValues.initiation(null))
        .hasMessage("transaction_info is missing");
  }

  private static void assertUnreadable(String row, String reason) {
    assertThatThrownBy(() -> PayPalValues.transaction(json(row)))
        .isInstanceOf(IllegalArgumentException.class)
        .hasMessage(reason);
  }

  @Test
  void readsTheBalancesOfEveryCurrency() {
    PayPalBalances balances =
        PayPalValues.balances(
            json(
                "{\"balances\":[{\"currency\":\"EUR\",\"primary\":true,"
                    + "\"total_balance\":{\"currency_code\":\"EUR\",\"value\":\"1200.50\"},"
                    + "\"available_balance\":{\"currency_code\":\"EUR\",\"value\":\"1000.50\"},"
                    + "\"withheld_balance\":{\"currency_code\":\"EUR\",\"value\":\"200.00\"}},"
                    + "{\"currency\":\"USD\",\"primary\":false,"
                    + "\"total_balance\":{\"currency_code\":\"USD\",\"value\":\"-3.10\"}},"
                    + "{\"currency\":\"JPY\",\"primary\":null,"
                    + "\"total_balance\":{\"currency_code\":\"JPY\",\"value\":\"900\"},"
                    + "\"available_balance\":null}],"
                    + "\"account_id\":\"AB2CDEFGH3JMN\",\"as_of_time\":\"2026-11-27T09:00:00Z\","
                    + "\"last_refresh_time\":\"2026-11-27T08:00:00Z\"}"));

    assertThat(balances.accountId()).isEqualTo("AB2CDEFGH3JMN");
    assertThat(balances.asOfTime()).isEqualTo(Instant.parse("2026-11-27T09:00:00Z"));
    assertThat(balances.lastRefreshTime()).isEqualTo(Instant.parse("2026-11-27T08:00:00Z"));
    assertThat(balances.balances())
        .containsExactly(
            new PayPalBalance(
                "EUR",
                true,
                new PayPalAmount(new BigDecimal("1200.50"), "EUR"),
                new PayPalAmount(new BigDecimal("1000.50"), "EUR"),
                new PayPalAmount(new BigDecimal("200.00"), "EUR")),
            new PayPalBalance(
                "USD", false, new PayPalAmount(new BigDecimal("-3.10"), "USD"), null, null),
            new PayPalBalance(
                "JPY", false, new PayPalAmount(new BigDecimal("900"), "JPY"), null, null));
    assertThat(PayPalValues.balances(json("{\"account_id\":\"AB2CDEFGH3JMN\",\"balances\":null}")))
        .isEqualTo(new PayPalBalances("AB2CDEFGH3JMN", null, null, java.util.List.of()));
  }

  @Test
  void refusesBalancesThatCannotBeReadSafely() {
    assertBalancesRefused("{}", "account_id is missing or not a PayPal account id");
    assertBalancesRefused(
        "{\"account_id\":\"ab2cdefgh3jmn\"}", "account_id is missing or not a PayPal account id");
    assertBalancesRefused(
        "{\"account_id\":\"AB2CDEFGH3JMN\",\"balances\":{}}", "balances is not a list");
    assertBalancesRefused(
        "{\"account_id\":\"AB2CDEFGH3JMN\",\"balances\":[1]}", "a balance is not an object");
    assertBalancesRefused(
        "{\"account_id\":\"AB2CDEFGH3JMN\",\"balances\":[{\"currency\":\"EURO\"}]}",
        "a balance has no ISO 4217 currency code");
    assertBalancesRefused(
        "{\"account_id\":\"AB2CDEFGH3JMN\",\"balances\":[{\"currency\":\"EUR\",\"primary\":\"Y\"}]}",
        "primary is not a boolean");
    assertBalancesRefused(
        "{\"account_id\":\"AB2CDEFGH3JMN\",\"balances\":[{\"currency\":\"EUR\"}]}",
        "total_balance is missing");
    assertBalancesRefused(
        "{\"account_id\":\"AB2CDEFGH3JMN\",\"balances\":[{\"currency\":\"EUR\","
            + "\"total_balance\":{\"currency_code\":\"USD\",\"value\":\"1.00\"}}]}",
        "total_balance is in another currency than its balance");
    assertBalancesRefused(
        "{\"account_id\":\"AB2CDEFGH3JMN\",\"balances\":["
            + "{\"currency\":\"EUR\",\"total_balance\":{\"currency_code\":\"EUR\",\"value\":\"1\"}},"
            + "{\"currency\":\"EUR\",\"total_balance\":{\"currency_code\":\"EUR\",\"value\":\"2\"}}]}",
        "two balances name the same currency");
    assertBalancesRefused(
        "{\"account_id\":\"AB2CDEFGH3JMN\",\"as_of_time\":\"now\"}",
        "as_of_time is not an RFC 3339 date and time");
  }

  private static void assertBalancesRefused(String answer, String reason) {
    assertThatThrownBy(() -> PayPalValues.balances(json(answer))).hasMessage(reason);
  }

  @Test
  void splitsTheScopesOfATokenAtSpaces() {
    assertThat(PayPalValues.scopes(" a  b\tc ")).containsExactlyInAnyOrder("a", "b", "c");
    assertThat(PayPalValues.scopes("")).isEmpty();
  }

  @Test
  void readsRetryAfterAsSecondsOrHttpDate() {
    Instant now = Instant.parse("2026-11-27T09:00:00Z");
    assertThat(PayPalValues.retryAfter(" 30 ", now)).isEqualTo(Duration.ofSeconds(30));
    assertThat(PayPalValues.retryAfter("Fri, 27 Nov 2026 09:01:00 GMT", now))
        .isEqualTo(Duration.ofMinutes(1));
    assertThat(PayPalValues.retryAfter("Fri, 27 Nov 2026 08:00:00 GMT", now))
        .isEqualTo(Duration.ZERO);
    assertThat(PayPalValues.retryAfter("soon", now)).isNull();
    assertThat(PayPalValues.retryAfter("-5", now)).isNull();
    assertThat(PayPalValues.retryAfter(null, now)).isNull();
  }

  @Test
  void picksTheEarlierOfTwoInstants() {
    Instant a = Instant.parse("2026-11-27T09:00:00Z");
    Instant b = a.plusSeconds(1);
    assertThat(PayPalValues.earlier(null, null)).isNull();
    assertThat(PayPalValues.earlier(a, null)).isEqualTo(a);
    assertThat(PayPalValues.earlier(null, b)).isEqualTo(b);
    assertThat(PayPalValues.earlier(b, a)).isEqualTo(a);
  }
}
