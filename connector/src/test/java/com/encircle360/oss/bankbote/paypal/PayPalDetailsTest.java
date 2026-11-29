package com.encircle360.oss.bankbote.paypal;

import static org.assertj.core.api.Assertions.assertThat;

import java.math.BigDecimal;
import java.time.Instant;
import java.util.List;
import org.junit.jupiter.api.Test;
import tools.jackson.databind.json.JsonMapper;

/**
 * What a record says beyond the delivered fields: read as specified, never a reason to refuse the
 * record, and never shown by {@code toString()}.
 */
class PayPalDetailsTest {

  private static final JsonMapper JSON = JsonMapper.builder().build();

  private static PayPalTransaction record(String parts) {
    return PayPalValues.transaction(
        JSON.readTree(
            "{\"transaction_info\":{\"transaction_id\":\"5TY05013RG002845M\","
                + "\"transaction_event_code\":\"T0006\","
                + "\"transaction_initiation_date\":\"2026-11-20T10:15:30Z\","
                + "\"transaction_amount\":{\"currency_code\":\"EUR\",\"value\":\"465.00\"},"
                + "\"sales_tax_amount\":{\"currency_code\":\"USD\",\"value\":\"12.5\"},"
                + "\"tip_amount\":{\"currency_code\":\"EUR\",\"value\":1}"
                + "}"
                + parts
                + "}"));
  }

  @Test
  void readsEveryPartAsSpecified() {
    PayPalDetails details =
        record(
                ",\"payer_info\":{\"email_address\":\"erika@example.com\",\"country_code\":\"AT\","
                    + "\"address\":{\"line1\":\"Examplestreet 1\",\"city\":\"Example City\"}},"
                    + "\"shipping_info\":{\"name\":\"Max Example\",\"method\":\"Express\","
                    + "\"address\":{\"line1\":\"Otherstreet 2\",\"country_code\":\"DE\"}},"
                    + "\"cart_info\":{\"paypal_invoice_id\":\"INV2-1\",\"tax_inclusive\":true,"
                    + "\"item_details\":[{\"item_name\":\"Example mug\",\"item_quantity\":\"3\"}]},"
                    + "\"store_info\":{\"store_id\":\"store-1\",\"terminal_id\":\"T-1\"},"
                    + "\"auction_info\":{\"auction_site\":\"Example\",\"auction_buyer_id\":\"b-1\","
                    + "\"auction_closing_date\":\"2026-11-19T19:00:00+01:00\"},"
                    + "\"incentive_info\":{\"incentive_details\":[]}")
            .details();

    assertThat(details)
        .isEqualTo(
            new PayPalDetails(
                "erika@example.com",
                "Examplestreet 1, Example City, AT",
                "Max Example",
                "Otherstreet 2, DE",
                "Express",
                List.of(
                    new PayPalDetails.Amount(
                        "Sales tax", new PayPalAmount(new BigDecimal("12.50"), "USD"))),
                "",
                "",
                "",
                "",
                "INV2-1",
                List.of(new PayPalItem("Example mug", "3", "", "", "")),
                "store-1",
                "T-1",
                "Example",
                "b-1",
                Instant.parse("2026-11-19T18:00:00Z")));
  }

  @Test
  void aPartThatCannotBeReadIsLeftOutAndNeverMakesTheRecordUnreadable() {
    PayPalTransaction transaction =
        record(
            ",\"payer_info\":{\"email_address\":7,\"address\":[1]},"
                + "\"shipping_info\":\"none\",\"cart_info\":[],\"store_info\":null,"
                + "\"auction_info\":{\"auction_closing_date\":\"2026-11-19\"}");

    assertThat(transaction.details()).isEqualTo(record("").details());
    assertThat(record("").details().amounts()).hasSize(1);
    assertThat(transaction.payerName()).isEmpty();
  }

  @Test
  void showsNothingOfTheDetailsInToString() {
    PayPalDetails details =
        record(
                ",\"payer_info\":{\"email_address\":\"erika@example.com\"},"
                    + "\"cart_info\":{\"item_details\":[{\"item_name\":\"Example mug\"}]}")
            .details();

    assertThat(details.toString()).isEqualTo("PayPalDetails[]");
    assertThat(details.items().getFirst().toString()).isEqualTo("PayPalItem[]");
    assertThat(record("").details().amounts().getFirst().toString()).isEqualTo("Amount[Sales tax]");
    assertThat(record("").toString())
        .startsWith("PayPalTransaction[event=T0006")
        .doesNotContain("12.5");
  }
}
