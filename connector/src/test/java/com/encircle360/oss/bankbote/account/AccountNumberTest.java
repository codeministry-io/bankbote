package com.encircle360.oss.bankbote.account;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.CsvSource;
import org.junit.jupiter.params.provider.NullAndEmptySource;
import org.junit.jupiter.params.provider.ValueSource;

class AccountNumberTest {

  @Test
  void normalisesBlanksAndCase() {
    AccountNumber number = AccountNumber.parse(" wallet:abcd efgh\tjklmn:eur ");

    assertThat(number.value()).isEqualTo("WALLET:ABCDEFGHJKLMN:EUR");
    assertThat(number.kind()).isEqualTo(AccountKey.Kind.ACCOUNT_NUMBER);
    assertThat(number.kind().field()).isEqualTo("bank_account_no");
    assertThat(number.kind().noun()).isEqualTo("account number");
  }

  @ParameterizedTest
  @CsvSource({
    "WALLET:ABCDEFGHJKLMN:EUR, WALLET:AB…MN:EUR",
    "1234567890, 12…90",
    "1234567, …",
    "X:12345678, X:12…78",
    "X:1234:5678:EUR, X:12…78:EUR",
    "X:123:EUR, X:…:EUR"
  })
  void showsTheFirstTwoAndLastTwoCharactersOfTheNumberBetweenKindAndQualifier(
      String key, String masked) {
    AccountNumber number = AccountNumber.parse(key);

    assertThat(number.masked()).isEqualTo(masked);
    assertThat(number.toString()).isEqualTo(masked);
  }

  @ParameterizedTest
  @NullAndEmptySource
  @ValueSource(
      strings = {
        " ",
        "A|B",
        "WALLET::EUR",
        ":ABC",
        "ABC:",
        "ÄBC123",
        "A-B",
        "1234567890123456789012345678901"
      })
  void rejectsWhatCannotBeAKeyWithoutRepeatingIt(String text) {
    assertThatThrownBy(() -> AccountNumber.parse(text))
        .isInstanceOf(IllegalArgumentException.class)
        .hasMessageStartingWith("not a valid account number: ")
        .satisfies(e -> {
          if (text != null && !text.isBlank()) {
            assertThat(e.getMessage()).doesNotContain(text.strip());
          }
        });
  }

  @Test
  void acceptsThirtyCharactersTheLengthOfTheFieldInErpNext() {
    assertThat(AccountNumber.parse("123456789012345678901234567890").value()).hasSize(30);
  }

  @Test
  void normalisesTheFieldOfErpNextTheSameWay() {
    assertThat(AccountNumber.normalise(" wallet: abcdefghjklmn :eur\n"))
        .isEqualTo("WALLET:ABCDEFGHJKLMN:EUR");
    assertThat(AccountNumber.normalise(null)).isEmpty();
  }

  @Test
  void equalsByValue() {
    AccountNumber number = AccountNumber.parse("WALLET:ABCDEFGHJKLMN:EUR");

    assertThat(number)
        .isEqualTo(AccountNumber.parse("wallet:abcdefghjklmn:eur"))
        .hasSameHashCodeAs(AccountNumber.parse("wallet:abcdefghjklmn:eur"))
        .isNotEqualTo(AccountNumber.parse("WALLET:ABCDEFGHJKLMN:USD"))
        .isNotEqualTo("WALLET:ABCDEFGHJKLMN:EUR");
  }

  @Test
  void anIbanIsAKeyOfTheKindIban() {
    AccountKey iban = Iban.parse("DE17123456780000000001");

    assertThat(iban.kind()).isEqualTo(AccountKey.Kind.IBAN);
    assertThat(iban.kind().field()).isEqualTo("iban");
    assertThat(iban.kind().noun()).isEqualTo("IBAN");
    assertThat(iban.masked()).isEqualTo("DE17…0001");
    assertThat(iban).isNotEqualTo(AccountNumber.parse("DE17123456780000000001"));
  }
}
