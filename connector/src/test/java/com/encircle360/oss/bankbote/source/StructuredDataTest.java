package com.encircle360.oss.bankbote.source;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import java.math.BigDecimal;
import java.time.LocalDate;
import org.junit.jupiter.api.Test;

class StructuredDataTest {

  @Test
  void showsNothingOfItsValues() {
    StructuredData data =
        StructuredData.sepa("E2E-1", "MANDATE-1", "DE00ZZZ00000000001", "105", "997", "GDDS");

    assertThat(data.toString()).isEqualTo("StructuredData[]");
    assertThat(StructuredData.payPal("T0300", "1234567890123", "1AB34567CD890123E").toString())
        .isEqualTo("StructuredData[]");
  }

  @Test
  void holdsNoNull() {
    assertThatThrownBy(() -> StructuredData.sepa(null, "", "", "", "", ""))
        .isInstanceOf(NullPointerException.class);
    assertThatThrownBy(() -> StructuredData.payPal("", "", null))
        .isInstanceOf(NullPointerException.class);
    assertThatThrownBy(() -> StructuredData.payPal(null, "", ""))
        .isInstanceOf(NullPointerException.class);
  }

  @Test
  void aTransactionWithoutStructuredDataHoldsNone() {
    SourceTransaction transaction =
        new SourceTransaction(
            "41",
            LocalDate.of(2026, 11, 25),
            null,
            BigDecimal.ONE,
            false,
            "",
            "",
            "",
            "",
            "",
            "",
            null,
            null);

    assertThat(transaction.structured()).isSameAs(StructuredData.NONE);
    assertThat(transaction.toString()).isEqualTo("SourceTransaction[id=41]");
  }
}
