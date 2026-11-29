package com.encircle360.oss.bankbote.paypal;

import static org.assertj.core.api.Assertions.assertThat;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.format.DateTimeFormatter;
import java.util.List;
import org.junit.jupiter.api.Test;

/** The table of PayPal's T-codes: its form, a few rows of PayPal's page, and its source. */
class PayPalEventCodesTest {

  @Test
  void everyEntryHasTheFormOfPayPalsPage() {
    assertThat(PayPalEventCodes.all()).hasSize(159);
    PayPalEventCodes.all()
        .forEach((code, name) -> {
          assertThat(code).matches("T[0-9]{4}");
          assertThat(name)
              .as(code)
              .isNotBlank()
              .isEqualTo(PayPalDescription.clean(name))
              .hasSizeLessThanOrEqualTo(PayPalDescription.LINE_LENGTH);
        });
  }

  @Test
  void namesACodeAsPayPalWritesItAndNothingForACodeThePageDoesNotList() {
    assertThat(PayPalEventCodes.name("T0003"))
        .contains("Preapproved payment from a user for a recurring bill");
    assertThat(PayPalEventCodes.name("T0006")).contains("Express Checkout payment");
    assertThat(PayPalEventCodes.name("T0200")).contains("General currency conversion");
    assertThat(PayPalEventCodes.name("T0300")).contains("Bank deposit to PayPal account");
    assertThat(PayPalEventCodes.name("T0400")).contains("General withdrawal — bank account");
    assertThat(PayPalEventCodes.name("T0500")).contains("General PayPal debit card transaction");
    assertThat(PayPalEventCodes.name("T0801")).contains("Debit card cash back bonus");
    assertThat(PayPalEventCodes.name("T1105")).contains("Reversal of general account hold");
    assertThat(PayPalEventCodes.name("T1501")).contains("Account hold for open authorization");
    assertThat(PayPalEventCodes.name("T2120"))
        .contains("Amount put on hold: merchant \"know your customer\" (KYC) is incomplete");
    assertThat(PayPalEventCodes.name("t1105")).contains("Reversal of general account hold");
    assertThat(PayPalEventCodes.name("T1199")).isEmpty();
    assertThat(PayPalEventCodes.name("T0122")).isEmpty();
  }

  @Test
  void theDocumentationStatesTheSourceTheDateAndTheSizeOfTheTable() throws IOException {
    List<String> lines =
        Files.readAllLines(Path.of(System.getProperty("bankbote.docs"), "paypal.md"));
    String date = PayPalEventCodes.RETRIEVED.format(DateTimeFormatter.ofPattern("dd.MM.yyyy"));

    assertThat(lines)
        .filteredOn(line -> line.contains("`PayPalEventCodes`"))
        .anySatisfy(line ->
            assertThat(line)
                .contains(PayPalEventCodes.all().size() + " T-Codes")
                .contains("abgerufen am " + date)
                .contains(PayPalEventCodes.SOURCE));
  }
}
