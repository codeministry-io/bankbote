package com.encircle360.oss.bankbote.paypal;

import static org.assertj.core.api.Assertions.assertThat;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import org.junit.jupiter.api.Test;
import tools.jackson.databind.json.JsonMapper;

/**
 * The description of the rows of a PayPal record: the order and labels of its lines, what is read
 * and what is left out, the cleaning of values and the caps. All names, addresses and ids are
 * invented.
 */
class PayPalDescriptionTest {

  private static final JsonMapper JSON = JsonMapper.builder().build();
  private static final String ID = "1AB34567CD890123E";

  /** A record built from its parts, as {@code transaction_detail}. */
  private static final class Detail {
    final Map<String, Object> info = new LinkedHashMap<>();
    final Map<String, Object> detail = new LinkedHashMap<>();

    Detail(String id, String event) {
      info.put("transaction_id", id);
      info.put("transaction_event_code", event);
      info.put("transaction_initiation_date", "2026-11-20T10:15:30Z");
      info.put("transaction_amount", money("EUR", "119.00"));
      info.put("transaction_status", "S");
      detail.put("transaction_info", info);
    }

    Detail info(String field, Object value) {
      info.put(field, value);
      return this;
    }

    Detail part(String name, Object value) {
      detail.put(name, value);
      return this;
    }

    Detail items(List<Map<String, Object>> items) {
      return part("cart_info", Map.of("item_details", items));
    }

    PayPalTransaction record() {
      return PayPalValues.transaction(JSON.valueToTree(detail));
    }

    String gross() {
      return PayPalDescription.gross(record(), Map.of());
    }
  }

  private static Detail detail(String event) {
    return new Detail(ID, event);
  }

  /** A payment with a counterparty of its own, which a row needs to carry item lines. */
  private static Detail payment() {
    return detail("T0006").info("paypal_account_id", "PAYERID000001");
  }

  private static Map<String, Object> money(String currency, String value) {
    return Map.of("currency_code", currency, "value", value);
  }

  private static Map<String, Object> item(String name) {
    return Map.of("item_name", name);
  }

  private static Detail everything() {
    return detail("T0006")
        .info("transaction_subject", "Example order 42")
        .info("transaction_note", "Please ship fast")
        .info("invoice_id", "INV-42")
        .info("custom_field", "shop-7")
        .info("paypal_reference_id", "8TY05013RG002845N")
        .info("paypal_reference_id_type", "ODR")
        .info("sales_tax_amount", money("EUR", "19.00"))
        .info("shipping_amount", money("EUR", "4.90"))
        .info("shipping_discount_amount", money("EUR", "-1.00"))
        .info("shipping_tax_amount", money("EUR", "0.00"))
        .info("payment_method_type", "PUI")
        .info("instrument_type", "PayPal")
        .info("instrument_sub_type", "PayPal Wallet")
        .info("bank_reference_id", "1234567890123")
        .info("protection_eligibility", "01")
        .info("payment_tracking_id", "TRACK1")
        .part(
            "payer_info",
            Map.of(
                "account_id",
                "PAYERID000001",
                "email_address",
                "erika@example.com",
                "phone_number",
                Map.of("national_number", "5550100"),
                "payer_status",
                "Y",
                "address_status",
                "Y",
                "payer_name",
                Map.of("full_name", "Erika Example"),
                "country_code",
                "DE",
                "address",
                Map.of(
                    "line1",
                    "Examplestreet 1",
                    "city",
                    "Example City",
                    "postal_code",
                    "12345",
                    "country_code",
                    "DE")))
        .part(
            "shipping_info",
            Map.of(
                "name",
                "Max Example",
                "method",
                "Standard",
                "address",
                Map.of(
                    "line1",
                    "Otherstreet 2",
                    "city",
                    "Example Town",
                    "postal_code",
                    "54321",
                    "country_code",
                    "DE")))
        .part(
            "cart_info",
            Map.of(
                "paypal_invoice_id",
                "INV2-ABCD",
                "item_details",
                List.of(
                    Map.of(
                        "item_name",
                        "Example mug",
                        "item_quantity",
                        "2",
                        "item_code",
                        "MUG-1",
                        "item_description",
                        "Large blue mug",
                        "invoice_number",
                        "INV-42",
                        "item_amount",
                        money("EUR", "20.00")),
                    Map.of(
                        "item_name",
                        "Example tea",
                        "item_quantity",
                        "1",
                        "item_code",
                        "example TEA",
                        "item_description",
                        "Example tea",
                        "invoice_number",
                        "7-3"))))
        .part("store_info", Map.of("store_id", "store-1", "terminal_id", "T-9"))
        .part(
            "auction_info",
            Map.of(
                "auction_site",
                "Example auctions",
                "auction_buyer_id",
                "buyer-7",
                "auction_closing_date",
                "2026-11-19T18:00:00Z"));
  }

  @Test
  void theLinesOfAGrossRowStandInTheirFixedOrderWithTheirLabels() {
    assertThat(everything().gross())
        .isEqualTo(
            String.join(
                "\n",
                "Express Checkout payment (credit, money in)",
                "Example order 42",
                "Please ship fast",
                "Item: 2 x Example mug (MUG-1) - Large blue mug",
                "Item: Example tea, invoice 7-3",
                "E-mail: erika@example.com",
                "Invoice: INV-42",
                "PayPal invoice: INV2-ABCD",
                "Custom: shop-7",
                "Sales tax: 19.00 EUR",
                "Shipping: 4.90 EUR",
                "Shipping discount: -1.00 EUR",
                "Payment method: PUI",
                "Instrument: PayPal / PayPal Wallet",
                "Bank reference: 1234567890123",
                "Address: Examplestreet 1, 12345 Example City, DE",
                "Ship to: Max Example, Otherstreet 2, 54321 Example Town, DE, method Standard",
                "Store: store-1, terminal T-9",
                "Auction: Example auctions, buyer buyer-7, closes 2026-11-19T18:00:00Z",
                "PayPal reference ODR 8TY05013RG002845N",
                "PayPal " + ID));
  }

  @Test
  void theFeeRowCarriesTheEventTheReferenceAndPayPalsIdButNothingPersonal() {
    assertThat(PayPalDescription.fee(everything().record()))
        .isEqualTo(
            "Express Checkout payment\nPayPal reference ODR 8TY05013RG002845N\nPayPal fee " + ID);
    assertThat(PayPalDescription.fee(detail("T9876").record())).isEqualTo("PayPal fee " + ID);
  }

  @Test
  void aRecordWithNothingButItsCodeSaysWhatItIsAndWhichRecordItIs() {
    assertThat(detail("T0801").gross())
        .isEqualTo("Debit card cash back bonus (credit, money in)\nPayPal " + ID);
  }

  @Test
  void theFirstLineSaysWhetherMoneyCameInOrWentOutAsPayPalReportsIt() {
    Detail credit = detail("T0500").info("transaction_amount", money("EUR", "12.00"));
    Detail debit = detail("T0500").info("transaction_amount", money("EUR", "-12.00"));
    Detail zero = detail("T0500").info("transaction_amount", money("EUR", "0.00"));
    Detail unknown = detail("T1199").info("transaction_amount", money("EUR", "-12.00"));
    Detail debitWithFee =
        detail("T0500")
            .info("transaction_amount", money("EUR", "-12.00"))
            .info("fee_amount", money("EUR", "-0.30"));

    assertThat(credit.gross())
        .isEqualTo("General PayPal debit card transaction (credit, money in)\nPayPal " + ID);
    assertThat(debit.gross())
        .isEqualTo("General PayPal debit card transaction (debit, money out)\nPayPal " + ID);
    assertThat(zero.gross()).isEqualTo("General PayPal debit card transaction\nPayPal " + ID);
    assertThat(unknown.gross()).isEqualTo("PayPal " + ID);
    assertThat(PayPalDescription.fee(debitWithFee.record()))
        .isEqualTo("General PayPal debit card transaction\nPayPal fee " + ID);
    assertThat(PayPalEventCodes.name("T0500")).contains("General PayPal debit card transaction");
  }

  @Test
  void aCodeThatPayPalsPageDoesNotListHasNoNameLine() {
    assertThat(detail("T1199").info("transaction_subject", "Example").gross())
        .isEqualTo("Example\nPayPal " + ID);
    assertThat(detail("t0006").gross())
        .isEqualTo("Express Checkout payment (credit, money in)\nPayPal " + ID);
  }

  @Test
  void theAmountsBrokenOutOfTheGrossAmountAreReadStrictlyAndLeftOutWhenZeroOrUnreadable() {
    assertThat(
            detail("T0006")
                .info("discount_amount", money("JPY", "300"))
                .info("insurance_amount", money("EUR", "1.5"))
                .info("tip_amount", money("EUR", "1.234"))
                .info("other_amount", money("EUR", "1,00"))
                .info("sales_tax_amount", null)
                .info("shipping_amount", money("EUR", "0"))
                .info("shipping_tax_amount", "2.00")
                .gross())
        .isEqualTo(
            "Express Checkout payment (credit, money in)\nDiscount: 300 JPY\nInsurance: 1.50 EUR\nPayPal "
                + ID);
    assertThat(
            detail("T0006")
                .info("tip_amount", money("EUR", "2.00"))
                .info("other_amount", money("EUR", "-0.50"))
                .gross())
        .isEqualTo(
            "Express Checkout payment (credit, money in)\nTip: 2.00 EUR\nOther amount: -0.50 EUR\nPayPal "
                + ID);
  }

  @Test
  void anItemWhoseNameIsAStringIsShownAndOnlyWhatIsNoStringIsLeftOut() {
    Map<String, Object> noName = Map.of("item_code", "X-1");
    Map<String, Object> umlaut = item("Kaffeebecher groß");
    Map<String, Object> tooLong = item("a".repeat(201));
    Map<String, Object> notText = Map.of("item_name", 42);
    Map<String, Object> odd =
        Map.of(
            "item_name",
            "Example spoon",
            "item_quantity",
            "two\nthree",
            "item_code",
            "<b>",
            "item_description",
            "d".repeat(2001),
            "invoice_number",
            "");
    List<Object> details = new ArrayList<>(List.of(noName, umlaut, tooLong, notText, odd));
    details.add("not an object");
    details.add(item("a".repeat(200)));

    String description = payment().part("cart_info", Map.of("item_details", details)).gross();

    assertThat(description.split("\n"))
        .containsExactly(
            "Express Checkout payment (credit, money in)",
            "Item: Kaffeebecher groß",
            "Item: " + "a".repeat(193) + "…",
            "Item: Example spoon (<b>) - " + "d".repeat(171) + "…",
            "PayPal " + ID);
    assertThat(payment().part("cart_info", Map.of("item_details", "none")).gross())
        .isEqualTo("Express Checkout payment (credit, money in)\nPayPal " + ID);
    assertThat(payment().part("cart_info", "none").gross())
        .isEqualTo("Express Checkout payment (credit, money in)\nPayPal " + ID);
    assertThat(payment().part("cart_info", Map.of()).gross())
        .isEqualTo("Express Checkout payment (credit, money in)\nPayPal " + ID);
  }

  @Test
  void theQuantityIsShownOnlyWhenItIsANumberOtherThanOne() {
    Detail record = payment();
    record.items(
        List.of(
            Map.of("item_name", "Item a", "item_quantity", "3"),
            Map.of("item_name", "Item b", "item_quantity", "1.00"),
            Map.of("item_name", "Item c", "item_quantity", "2.5"),
            Map.of("item_name", "Item d", "item_quantity", "two"),
            Map.of("item_name", "Item e", "item_quantity", 4)));

    assertThat(record.gross().split("\n"))
        .containsExactly(
            "Express Checkout payment (credit, money in)",
            "Item: 3 x Item a",
            "Item: Item b",
            "Item: 2.5 x Item c",
            "Item: Item d",
            "Item: Item e",
            "PayPal " + ID);
  }

  @Test
  void atMostFiveItemLinesAndThenOneLineThatCountsTheRestWithEqualItemsOnce() {
    Detail six = payment();
    six.items(
        List.of(
            item("Item one"),
            item("Item two"),
            item("Item two"),
            item("Item three"),
            item("Item four"),
            item("Item five"),
            item("Item six")));
    Detail eight = payment();
    eight.items(
        List.of(
            item("Item 1"),
            item("Item 2"),
            item("Item 3"),
            item("Item 4"),
            item("Item 5"),
            item("Item 6"),
            item("Item 7"),
            item("Item 8")));

    assertThat(six.gross().split("\n"))
        .containsExactly(
            "Express Checkout payment (credit, money in)",
            "Item: Item one",
            "Item: Item two",
            "Item: Item three",
            "Item: Item four",
            "Item: Item five",
            "… and 1 more item",
            "PayPal " + ID);
    assertThat(eight.gross().split("\n")).hasSize(8).contains("… and 3 more items");
  }

  @Test
  void anItemNamesItsInvoiceNumberOnlyWhenNoInvoiceOfTheRecordCarriesIt() {
    String description =
        payment()
            .info("invoice_id", "INV-1")
            .part(
                "cart_info",
                Map.of(
                    "paypal_invoice_id",
                    "INV2-1",
                    "item_details",
                    List.of(
                        Map.of("item_name", "Example one", "invoice_number", "INV-1"),
                        Map.of("item_name", "Example two", "invoice_number", "INV2-1"),
                        Map.of("item_name", "Example three", "invoice_number", "INV-3"))))
            .gross();

    assertThat(description)
        .contains("Item: Example one\nItem: Example two\nItem: Example three, invoice INV-3\n");
  }

  @Test
  void equalLinesAppearOnceAndValuesEqualToAnotherLineFallAway() {
    String description =
        detail("T0500")
            .info("transaction_subject", "Example Shop GmbH")
            .info("transaction_note", " Example Shop GmbH ")
            .info("invoice_id", "INV-1")
            .part("cart_info", Map.of("paypal_invoice_id", "INV-1"))
            .part(
                "payer_info",
                Map.of(
                    "payer_name",
                    Map.of("alternate_full_name", "Example Shop GmbH"),
                    "address",
                    Map.of("line1", "Examplestreet 1", "city", "Example City")))
            .part(
                "shipping_info",
                Map.of(
                    "name",
                    "example shop gmbh",
                    "method",
                    "Standard",
                    "address",
                    Map.of("line1", "Examplestreet 1", "city", "Example City")))
            .gross();

    assertThat(description)
        .isEqualTo(
            "General PayPal debit card transaction (credit, money in)\nExample Shop GmbH\nInvoice: INV-1\n"
                + "Address: Examplestreet 1, Example City\nPayPal "
                + ID);
  }

  @Test
  void theShippingLineNamesOnlyWhatDiffersFromTheCounterparty() {
    Map<String, Object> payer =
        Map.of(
            "payer_name",
            Map.of("full_name", "Erika Example"),
            "country_code",
            "DE",
            "address",
            Map.of("line1", "Examplestreet 1", "line2", "c/o Example", "city", "Example City"));

    assertThat(
            detail("T0006")
                .part("payer_info", payer)
                .part(
                    "shipping_info",
                    Map.of(
                        "name",
                        "Erika Example",
                        "address",
                        Map.of("line1", "Otherstreet 2", "city", "Example Town", "state", "BY")))
                .gross())
        .contains(
            "Address: Examplestreet 1, c/o Example, Example City, DE\n"
                + "Ship to: Otherstreet 2, Example Town, BY\n");
    assertThat(
            detail("T0006")
                .part("payer_info", payer)
                .part("shipping_info", Map.of("name", "Max Example"))
                .gross())
        .contains("Ship to: Max Example\n");
    assertThat(
            detail("T0006")
                .part("payer_info", Map.of("country_code", "C2"))
                .part("shipping_info", Map.of("method", "Express"))
                .gross())
        .isEqualTo("Express Checkout payment (credit, money in)\nAddress: C2\nPayPal " + ID);
  }

  @Test
  void textsOutsideTheSpecificationsPatternAreShownAndOnlyStructuralValuesAreStrict() {
    String description =
        detail("T0006")
            .info("transaction_subject", "Bestellung (Größe L) *Eilt*")
            .info("invoice_id", "RE/2026/0042")
            .info("custom_field", "{\"shop\":7}")
            .info("bank_reference_id", "12 34/5")
            .info("payment_method_type", "P U I")
            .info("instrument_type", "Credit Card")
            .info("instrument_sub_type", "x".repeat(65))
            .part(
                "payer_info",
                Map.of(
                    "email_address",
                    "no address",
                    "payer_name",
                    Map.of("alternate_full_name", "Jürgen Ωmega"),
                    "address",
                    Map.of(
                        "line1",
                        "Hauptstraße 5 [Hinterhaus]",
                        "city",
                        "Köln",
                        "country_code",
                        "de")))
            .part(
                "shipping_info",
                Map.of("name", "Jürgen Ωmega (Lager)", "method", "Paket (Standard)"))
            .items(
                List.of(
                    Map.of(
                        "item_name",
                        "Tasse [groß] (rot)",
                        "item_code",
                        "T/1*",
                        "item_description",
                        "Ø 8 cm / 300 ml",
                        "invoice_number",
                        "RE/2026/0042-1")))
            .part("store_info", Map.of("store_id", "storeé", "terminal_id", 7))
            .part(
                "auction_info",
                Map.of(
                    "auction_site",
                    "Auktion (Ω)",
                    "auction_buyer_id",
                    "käufer/1",
                    "auction_closing_date",
                    "tomorrow"))
            .gross();

    assertThat(description.split("\n"))
        .containsExactly(
            "Express Checkout payment (credit, money in)",
            "Bestellung (Größe L) *Eilt*",
            "Item: Tasse [groß] (rot) (T/1*) - Ø 8 cm / 300 ml, invoice RE/2026/0042-1",
            "E-mail: no address",
            "Invoice: RE/2026/0042",
            "Custom: {\"shop\":7}",
            "Payment method: P U I",
            "Instrument: Credit Card / " + "x".repeat(65),
            "Bank reference: 12 34/5",
            "Address: Hauptstraße 5 [Hinterhaus], Köln",
            "Ship to: Jürgen Ωmega (Lager), method Paket (Standard)",
            "Store: storeé",
            "Auction: Auktion (Ω), buyer käufer/1",
            "PayPal " + ID);
    assertThat(
            detail("T0006")
                .info("instrument_sub_type", "Debit Card")
                .part("store_info", Map.of("terminal_id", "T-1"))
                .part("auction_info", Map.of("auction_buyer_id", "buyer-1"))
                .gross())
        .isEqualTo(
            "Express Checkout payment (credit, money in)\nInstrument: Debit Card\nStore: terminal T-1\n"
                + "Auction: buyer buyer-1\nPayPal "
                + ID);
  }

  @Test
  void
      theReferenceNamesTheTypeAsPayPalGivesItAndOnlyAnotherRecordAndAnImplausibleIdIsNotLookedUp() {
    assertThat(
            detail("T1105")
                .info("paypal_reference_id", "2CD34567EF890123G")
                .info("paypal_reference_id_type", "TXN")
                .gross())
        .isEqualTo(
            "Reversal of general account hold (credit, money in)\nPayPal reference TXN 2CD34567EF890123G\nPayPal "
                + ID);
    assertThat(detail("T0003").info("paypal_reference_id", "I-EXAMPLE12345678901").gross())
        .contains("\nPayPal reference I-EXAMPLE12345678901\n");
    assertThat(
            detail("T0003")
                .info("paypal_reference_id", "B-EXAMPLE1")
                .info("paypal_reference_id_type", "XYZ")
                .gross())
        .contains("\nPayPal reference B-EXAMPLE1\n");
    assertThat(detail("T0006").info("paypal_reference_id", ID).gross())
        .isEqualTo("Express Checkout payment (credit, money in)\nPayPal " + ID);
    assertThat(detail("T0006").info("paypal_reference_id", "two words").gross())
        .isEqualTo(
            "Express Checkout payment (credit, money in)\nPayPal reference two words\nPayPal "
                + ID);
  }

  @Test
  void aReferenceToARecordOfTheSameReadingSaysWhatThatRecordIs() {
    PayPalTransaction payment =
        new Detail("2CD34567EF890123G", "T0003")
            .part("payer_info", Map.of("payer_name", Map.of("alternate_full_name", "Example Shop")))
            .record();
    PayPalTransaction unnamed = new Detail("3CD34567EF890123G", "T1199").record();
    PayPalTransaction deposit =
        detail("T0300")
            .info("paypal_reference_id", "2CD34567EF890123G")
            .info("paypal_reference_id_type", "TXN")
            .info("bank_reference_id", "1234567890123")
            .record();
    PayPalTransaction toUnnamed =
        new Detail("4CD34567EF890123G", "T0200")
            .info("paypal_reference_id", "3CD34567EF890123G")
            .record();
    Map<String, PayPalTransaction> related =
        PayPalDescription.related(List.of(payment, deposit, unnamed, toUnnamed, payment));

    assertThat(PayPalDescription.gross(deposit, related))
        .isEqualTo(
            "Bank deposit to PayPal account (credit, money in)\nBank reference: 1234567890123\n"
                + "PayPal reference TXN 2CD34567EF890123G: Preapproved payment from a user for a"
                + " recurring bill\nPayPal "
                + ID);
    assertThat(PayPalDescription.gross(toUnnamed, related))
        .isEqualTo(
            "General currency conversion (credit, money in)\nPayPal reference 3CD34567EF890123G\n"
                + "PayPal 4CD34567EF890123G");
    assertThat(PayPalDescription.fee(deposit))
        .isEqualTo(
            "Bank deposit to PayPal account\nPayPal reference TXN 2CD34567EF890123G\nPayPal fee "
                + ID);
  }

  @Test
  void aRowWithoutACounterpartyOfItsOwnDoesNotNameTheCounterpartyOfTheRecordItRefersTo() {
    PayPalTransaction payment =
        new Detail("2CD34567EF890123G", "T0006")
            .part("payer_info", Map.of("payer_name", Map.of("alternate_full_name", "Example Shop")))
            .record();
    PayPalTransaction deposit =
        detail("T0300")
            .info("paypal_reference_id", "2CD34567EF890123G")
            .info("paypal_reference_id_type", "TXN")
            .record();
    PayPalTransaction blankName =
        new Detail("3CD34567EF890123G", "T0400")
            .info("paypal_reference_id", "2CD34567EF890123G")
            .part("payer_info", Map.of("payer_name", Map.of("alternate_full_name", " \n ")))
            .record();
    PayPalTransaction refundByName =
        new Detail("4CD34567EF890123G", "T1107")
            .info("paypal_reference_id", "2CD34567EF890123G")
            .part(
                "payer_info", Map.of("payer_name", Map.of("alternate_full_name", "Erika Example")))
            .record();
    PayPalTransaction refundById =
        new Detail("5CD34567EF890123G", "T1107")
            .info("paypal_reference_id", "2CD34567EF890123G")
            .info("paypal_account_id", "PAYERID00001")
            .record();
    Map<String, PayPalTransaction> related =
        PayPalDescription.related(List.of(payment, deposit, blankName, refundByName, refundById));

    assertThat(PayPalDescription.gross(deposit, related))
        .isEqualTo(
            "Bank deposit to PayPal account (credit, money in)\n"
                + "PayPal reference TXN 2CD34567EF890123G: Express Checkout payment\nPayPal "
                + ID);
    assertThat(PayPalDescription.gross(blankName, related))
        .contains("\nPayPal reference 2CD34567EF890123G: Express Checkout payment\n")
        .doesNotContain("Example Shop");
    assertThat(PayPalDescription.gross(refundByName, related))
        .contains("\nPayPal reference 2CD34567EF890123G: Express Checkout payment, Example Shop\n");
    assertThat(PayPalDescription.gross(refundById, related))
        .contains("\nPayPal reference 2CD34567EF890123G: Express Checkout payment, Example Shop\n");
  }

  @Test
  void aRowWithoutACounterpartyOfItsOwnCarriesNoItemLinesWhileARowWithOneKeepsThem() {
    List<Map<String, Object>> cart =
        List.of(
            item("Example Shop gift card"),
            item("Item 2"),
            item("Item 3"),
            item("Item 4"),
            item("Item 5"),
            item("Item 6"));
    Detail deposit =
        detail("T0300")
            .info("transaction_subject", "Example subject")
            .info("transaction_note", "Example note")
            .info("invoice_id", "INV-7")
            .info("bank_reference_id", "1234567890123")
            .info("paypal_reference_id", "2CD34567EF890123G")
            .info("paypal_reference_id_type", "TXN")
            .part("payer_info", Map.of("payer_name", Map.of("alternate_full_name", " ")))
            .items(cart);

    assertThat(deposit.gross())
        .isEqualTo(
            String.join(
                "\n",
                "Bank deposit to PayPal account (credit, money in)",
                "Example subject",
                "Example note",
                "Invoice: INV-7",
                "Bank reference: 1234567890123",
                "PayPal reference TXN 2CD34567EF890123G",
                "PayPal " + ID));
    assertThat(
            detail("T0300")
                .part("payer_info", Map.of("payer_name", Map.of("alternate_full_name", "Erika")))
                .items(cart)
                .gross())
        .contains("\nItem: Example Shop gift card\n", "\n… and 1 more item\n");
    assertThat(payment().items(cart).gross()).contains("\nItem: Item 5\n… and 1 more item\n");
  }

  @Test
  void anIdThatTwoDifferentRecordsShareRelatesToNone() {
    PayPalTransaction one = new Detail("2CD34567EF890123G", "T0003").record();
    PayPalTransaction other = new Detail("2CD34567EF890123G", "T0006").record();
    PayPalTransaction hold =
        detail("T1105").info("paypal_reference_id", "2CD34567EF890123G").record();

    Map<String, PayPalTransaction> related = PayPalDescription.related(List.of(one, other, hold));

    assertThat(related).containsOnlyKeys(ID);
    assertThat(PayPalDescription.gross(hold, related))
        .contains("\nPayPal reference 2CD34567EF890123G\n");
  }

  @Test
  void noValueCanForgeALineSinceBreaksAndControlCharactersBecomeSpaces() {
    String description =
        detail("T0006")
            .info("transaction_subject", "Paid\nPayPal 9ZZ99999ZZ999999Z")
            .info("transaction_note", "one\r\ntwo three four\u0000five‮six\t ")
            .info("invoice_id", "\n")
            .info("custom_field", "  ")
            .part(
                "payer_info",
                Map.of("address", Map.of("line1", "Examplestreet\n1", "city", "Example\u0085City")))
            .gross();

    assertThat(description.split("\n"))
        .containsExactly(
            "Express Checkout payment (credit, money in)",
            "Paid PayPal 9ZZ99999ZZ999999Z",
            "one two three four five six",
            "Address: Examplestreet 1, Example City",
            "PayPal " + ID);
    assertThat(PayPalDescription.clean("a    b")).isEqualTo("a b");
  }

  @Test
  void aLineIsCutToItsCapWithoutSplittingACharacter() {
    String emoji = "😀";
    String description =
        detail("T0006")
            .info("transaction_subject", "s".repeat(200))
            .info("transaction_note", "n".repeat(4000))
            .info("custom_field", "x".repeat(190) + emoji.repeat(20))
            .gross();
    String[] lines = description.split("\n");

    assertThat(lines[1]).isEqualTo("s".repeat(200));
    assertThat(lines[2]).isEqualTo("n".repeat(199) + "…");
    assertThat(lines[3]).isEqualTo("Custom: " + "x".repeat(190) + emoji.repeat(1) + "…");
    assertThat(lines[3].codePointCount(0, lines[3].length())).isEqualTo(200);
  }

  @Test
  void theLongestDescriptionStaysWithinItsCap() {
    String text = "x".repeat(4000);
    Detail longest =
        new Detail("A".repeat(24), "T2122")
            .info("paypal_account_id", "PAYERID000001")
            .info("transaction_subject", "s" + text)
            .info("transaction_note", "n" + text)
            .info("invoice_id", "i" + text)
            .info("custom_field", "c" + text)
            .info("paypal_reference_id", "R".repeat(24))
            .info("paypal_reference_id_type", "TXN")
            .info("payment_method_type", "M".repeat(20))
            .info("instrument_type", "t".repeat(64))
            .info("instrument_sub_type", "u".repeat(64))
            .info("bank_reference_id", "B".repeat(127))
            .part(
                "payer_info",
                Map.of(
                    "email_address",
                    "e".repeat(200) + "@example.com",
                    "address",
                    Map.of("line1", text, "city", text)))
            .part(
                "shipping_info",
                Map.of("name", "n".repeat(500), "method", "m".repeat(500), "address", Map.of()))
            .part("store_info", Map.of("store_id", "s".repeat(100), "terminal_id", "t".repeat(60)))
            .part(
                "auction_info",
                Map.of(
                    "auction_site",
                    "a".repeat(200),
                    "auction_buyer_id",
                    "b".repeat(500),
                    "auction_closing_date",
                    "2026-11-19T18:00:00Z"));
    for (String field :
        List.of(
            "sales_tax_amount",
            "shipping_amount",
            "shipping_discount_amount",
            "shipping_tax_amount",
            "discount_amount",
            "insurance_amount",
            "tip_amount",
            "other_amount")) {
      longest.info(field, money("EUR", "-" + "9".repeat(28) + ".99"));
    }
    List<Map<String, Object>> items = new ArrayList<>();
    for (int i = 0; i < 9; i++) {
      items.add(
          Map.of(
              "item_name",
              i + "n".repeat(199),
              "item_quantity",
              i + "q".repeat(3999),
              "item_code",
              "c".repeat(1000),
              "item_description",
              "d".repeat(2000),
              "invoice_number",
              "v".repeat(200)));
    }
    longest.part("cart_info", Map.of("item_details", items, "paypal_invoice_id", "p".repeat(127)));

    String description = longest.gross();

    assertThat(description.split("\n")).hasSize(PayPalDescription.MAX_LINES);
    assertThat(description.lines())
        .allSatisfy(line -> assertThat(line.length()).isLessThanOrEqualTo(200));
    assertThat(description.length()).isLessThanOrEqualTo(PayPalDescription.MAX_LENGTH);
    assertThat(PayPalDescription.MAX_LENGTH).isEqualTo(6029);
  }
}
