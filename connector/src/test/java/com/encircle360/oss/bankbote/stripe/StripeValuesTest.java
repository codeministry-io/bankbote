package com.encircle360.oss.bankbote.stripe;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import java.time.Instant;
import java.util.function.Consumer;
import java.util.stream.Stream;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.MethodSource;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;
import tools.jackson.databind.node.ObjectNode;

/** What Bankbote reads from a balance transaction, and what makes it refuse one. */
class StripeValuesTest {

  private static final JsonMapper JSON = JsonMapper.builder().build();

  /** A charge of 119.00 EUR with a fee of 3.79 EUR, as Stripe's reference shows the object. */
  private static ObjectNode row() {
    return (ObjectNode)
        JSON.readTree(
            """
            {
              "id": "txn_1Example0000000000000001",
              "object": "balance_transaction",
              "amount": 11900,
              "available_on": 1798848000,
              "balance_type": "payments",
              "created": 1798675200,
              "currency": "eur",
              "description": "Example subscription",
              "exchange_rate": null,
              "fee": 379,
              "fee_details": [
                {"amount": 379, "application": null, "currency": "eur",
                 "description": "Stripe processing fees", "type": "stripe_fee"}
              ],
              "net": 11521,
              "reporting_category": "charge",
              "source": "ch_3Example000000000000001",
              "status": "available",
              "type": "charge"
            }
            """);
  }

  private static ObjectNode row(Consumer<ObjectNode> change) {
    ObjectNode row = row();
    change.accept(row);
    return row;
  }

  private static void assertRefused(Consumer<ObjectNode> change, String reason) {
    assertThatThrownBy(() -> StripeValues.entry(row(change)))
        .isInstanceOf(IllegalArgumentException.class)
        .hasMessage(reason);
  }

  @Test
  void readsABalanceTransactionWithItsAmountsInTheUnitOfTheCurrency() {
    StripeEntry entry = StripeValues.entry(row());

    assertThat(entry.id()).isEqualTo("txn_1Example0000000000000001");
    assertThat(entry.created()).isEqualTo(Instant.ofEpochSecond(1798675200L));
    assertThat(entry.availableOn()).isEqualTo(Instant.ofEpochSecond(1798848000L));
    assertThat(entry.currency()).isEqualTo("EUR");
    assertThat(entry.amount()).isEqualByComparingTo("119.00");
    assertThat(entry.fee()).isEqualByComparingTo("-3.79");
    assertThat(entry.amount().add(entry.fee())).isEqualByComparingTo("115.21");
    assertThat(entry.hasFee()).isTrue();
    assertThat(entry.type()).isEqualTo("charge");
    assertThat(entry.category()).isEqualTo("charge");
    assertThat(entry.description()).isEqualTo("Example subscription");
    assertThat(entry.exchangeRate()).isEmpty();
    assertThat(entry.sourceId()).isEqualTo("ch_3Example000000000000001");
    assertThat(entry.fees()).containsExactly("Fee stripe_fee: 3.79 EUR - Stripe processing fees");
    assertThat(entry.details()).isSameAs(StripeDetails.NONE);
  }

  @Test
  void aRefundedFeeIsMoneyInAndNoFeeIsNoFee() {
    StripeEntry refunded =
        StripeValues.entry(row(row -> row.put("amount", -5000).put("fee", -150).put("net", -4850)));
    StripeEntry none = StripeValues.entry(row(row -> row.put("fee", 0).put("net", 11900)));

    assertThat(refunded.amount()).isEqualByComparingTo("-50.00");
    assertThat(refunded.fee()).isEqualByComparingTo("1.50");
    assertThat(none.hasFee()).isFalse();
  }

  @Test
  void aCurrencyWithoutDecimalsIsNotDividedAndUpperCaseIsReadToo() {
    StripeEntry yen =
        StripeValues.entry(
            row(row -> {
              row.put("currency", "JPY");
              row.remove("fee_details");
            }));

    assertThat(yen.currency()).isEqualTo("JPY");
    assertThat(yen.amount()).isEqualByComparingTo("11900");
    assertThat(yen.fee()).isEqualByComparingTo("-379");
    assertThat(yen.fees()).isEmpty();
    assertThat(StripeValues.amount(500, "ISK")).isEqualByComparingTo("5.00");
  }

  @Test
  void aCurrencyWhoseMinorUnitIsNotKnownIsRefusedAndOnlyItsCodeIsNamed() {
    assertRefused(
        row -> row.put("currency", "qqq"), "the minor unit of the currency QQQ is not known");
    assertRefused(
        row -> row.put("currency", "lyd"), "the minor unit of the currency LYD is not known");
    assertRefused(
        row -> row.put("currency", "clf"), "the minor unit of the currency CLF is not known");
    assertRefused(
        row -> row.put("currency", "xau"), "the minor unit of the currency XAU is not known");
    assertThatThrownBy(() -> StripeValues.amount(500, "QQQ"))
        .isInstanceOf(IllegalArgumentException.class)
        .hasMessage("the minor unit of the currency QQQ is not known");
  }

  @Test
  void hufTwdAndIskAreReadWithTwoDecimals() {
    for (String currency : new String[] {"huf", "twd", "isk"}) {
      StripeEntry entry =
          StripeValues.entry(
              row(row -> {
                row.put("currency", currency);
                row.remove("fee_details");
              }));

      assertThat(entry.amount()).isEqualByComparingTo("119.00");
      assertThat(entry.amount().scale()).isEqualTo(2);
      assertThat(entry.fee()).isEqualByComparingTo("-3.79");
    }
  }

  static Stream<String> zeroDecimalCurrencies() {
    return StripeValues.ZERO_DECIMAL.stream().sorted();
  }

  @ParameterizedTest
  @MethodSource("zeroDecimalCurrencies")
  void everyZeroDecimalCurrencyIsReadWithoutDecimals(String currency) {
    StripeEntry entry =
        StripeValues.entry(
            row(row -> {
              row.put("currency", currency.toLowerCase(java.util.Locale.ROOT));
              row.remove("fee_details");
            }));

    assertThat(entry.amount()).isEqualByComparingTo("11900");
    assertThat(entry.amount().scale()).isZero();
    assertThat(entry.fee()).isEqualByComparingTo("-379");
  }

  @Test
  void refusesWhatItCannotReadSafelyAndNamesTheFieldOnly() {
    assertRefused(row -> row.remove("id"), "id is no id of Stripe");
    assertRefused(row -> row.put("id", 7), "id is no id of Stripe");
    assertRefused(row -> row.put("id", "txn 1"), "id is no id of Stripe");
    assertRefused(row -> row.put("created", "2026-12-01"), "created is no time in seconds");
    assertRefused(row -> row.put("created", -1), "created is no time in seconds");
    assertRefused(row -> row.put("created", 32_503_680_001L), "created is no time in seconds");
    assertRefused(
        row -> row.put("created", new java.math.BigInteger("99999999999999999999")),
        "created is no time in seconds");
    assertRefused(row -> row.put("currency", "euro"), "currency is no currency code");
    assertRefused(row -> row.remove("currency"), "currency is no currency code");
    assertRefused(
        row -> row.put("currency", "ugx"), "the minor unit of the currency UGX is not certain");
    assertRefused(
        row -> row.put("currency", "kwd"), "the minor unit of the currency KWD is not certain");
    assertRefused(row -> row.put("amount", "119.00"), "amount is no whole number");
    assertRefused(row -> row.put("fee", 3.79), "fee is no whole number");
    assertRefused(
        row -> row.put("net", new java.math.BigInteger("99999999999999999999")),
        "net is no whole number");
    assertRefused(row -> row.put("net", 11900), "net is not amount minus fee");
    assertRefused(row -> row.put("type", "Charge!"), "type is no name of a type");
    assertRefused(row -> row.remove("type"), "type is no name of a type");
    assertRefused(row -> row.put("status", "reversed"), "status is neither available nor pending");
    assertRefused(
        row -> ((ObjectNode) row.get("fee_details").get(0)).put("currency", "usd"),
        "a fee is in another currency than the amount");
  }

  @Test
  void aPendingBalanceTransactionIsReadLikeAnAvailableOne() {
    StripeEntry pending = StripeValues.entry(row(row -> row.put("status", "pending")));

    assertThat(pending.amount()).isEqualByComparingTo("119.00");
  }

  @Test
  void whatOnlyGoesIntoTextsNeverRefusesARow() {
    StripeEntry entry =
        StripeValues.entry(
            row(row -> {
              row.put("available_on", "soon");
              row.put("reporting_category", "Not A Category");
              row.put("description", 5);
              row.put("exchange_rate", 1.08420);
              row.put("source", 5);
              ObjectNode first = (ObjectNode) row.get("fee_details").get(0);
              first.remove("currency");
              first.put("type", "Not A Type");
              first.putNull("description");
              row.withArray("fee_details").addObject().put("amount", "1").put("type", "tax");
              row.withArray("fee_details")
                  .addObject()
                  .put("amount", new java.math.BigInteger("99999999999999999999"))
                  .put("type", "tax");
            }));

    assertThat(entry.availableOn()).isNull();
    assertThat(entry.category()).isEmpty();
    assertThat(entry.description()).isEmpty();
    assertThat(entry.exchangeRate()).isEqualTo("1.0842");
    assertThat(entry.sourceId()).isEmpty();
    assertThat(entry.fees()).containsExactly("Fee: 3.79 EUR");
  }

  @Test
  void onlyThePaymentsBalanceOrNoNamedBalanceIsThePaymentsBalance() {
    assertThat(StripeValues.payments(row())).isTrue();
    assertThat(StripeValues.payments(row(row -> row.remove("balance_type")))).isTrue();
    assertThat(StripeValues.payments(row(row -> row.putNull("balance_type")))).isTrue();
    assertThat(StripeValues.payments(row(row -> row.put("balance_type", "issuing")))).isFalse();
    assertThatThrownBy(() -> StripeValues.payments(row(row -> row.put("balance_type", 1))))
        .hasMessage("balance_type is no name of a balance");
    assertThatThrownBy(() -> StripeValues.payments(row(row -> row.put("balance_type", "A B"))))
        .hasMessage("balance_type is no name of a balance");
  }

  @Test
  void readsTheExpandedObjectOfAChargeForTheTextsOfARow() {
    JsonNode charge =
        JSON.readTree(
            """
            {
              "id": "ch_3Example000000000000001",
              "object": "charge",
              "billing_details": {"email": "erika@example.com", "name": "Erika\\nExample"},
              "calculated_statement_descriptor": "EXAMPLE SHOP",
              "customer": {"id": "cus_Example0000001", "object": "customer"},
              "description": "Subscription creation",
              "payment_intent": "pi_3Example000000000000001",
              "receipt_email": "other@example.com",
              "receipt_number": "1234-5678",
              "statement_descriptor": null
            }
            """);
    StripeEntry entry = StripeValues.entry(row(row -> row.set("source", charge)));
    StripeDetails details = entry.details();

    assertThat(entry.sourceId()).isEqualTo("ch_3Example000000000000001");
    assertThat(details.description()).isEqualTo("Subscription creation");
    assertThat(details.name()).isEqualTo("Erika Example");
    assertThat(details.email()).isEqualTo("erika@example.com");
    assertThat(details.customer()).isEqualTo("cus_Example0000001");
    assertThat(details.paymentIntent()).isEqualTo("pi_3Example000000000000001");
    assertThat(details.charge()).isEmpty();
    assertThat(details.receiptNumber()).isEqualTo("1234-5678");
    assertThat(details.statementDescriptor()).isEqualTo("EXAMPLE SHOP");
    assertThat(details.arrival()).isNull();
    assertThat(details.traceId()).isEmpty();
    assertThat(details).hasToString("StripeDetails[]");
    assertThat(entry).hasToString("StripeEntry[type=charge]");
  }

  @Test
  void readsTheExpandedObjectOfAPayoutAndOfARefund() {
    StripeDetails payout =
        StripeValues.details(
            JSON.readTree(
                """
                {
                  "id": "po_1Example0000000000000001",
                  "object": "payout",
                  "arrival_date": 1798934400,
                  "statement_descriptor": "EXAMPLE PAYOUT",
                  "trace_id": {"status": "supported", "value": "TRACE0001"}
                }
                """));
    StripeDetails refund =
        StripeValues.details(
            JSON.readTree(
                """
                {"id": "re_3Example", "object": "refund", "charge": "ch_3Example000000000000001",
                 "receipt_email": "erika@example.com", "customer": "not an id"}
                """));

    assertThat(payout.arrival()).isEqualTo(Instant.ofEpochSecond(1798934400L));
    assertThat(payout.statementDescriptor()).isEqualTo("EXAMPLE PAYOUT");
    assertThat(payout.traceId()).isEqualTo("TRACE0001");
    assertThat(refund.charge()).isEqualTo("ch_3Example000000000000001");
    assertThat(refund.email()).isEqualTo("erika@example.com");
    assertThat(refund.customer()).isEmpty();
  }

  @Test
  void cleansATextToOneLineOfAtMost200Characters() {
    assertThat(StripeValues.clean("  a\tb\r\nc\u2028d\u200Be\u00A0 f\u0000g  "))
        .isEqualTo("a b c d e f g");
    assertThat(StripeValues.clean("x".repeat(200))).hasSize(200).doesNotContain("…");
    assertThat(StripeValues.clean("😀".repeat(201))).isEqualTo("😀".repeat(199) + "…");
  }
}
