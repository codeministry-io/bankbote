package com.encircle360.oss.bankbote.source;

import static org.assertj.core.api.Assertions.assertThat;

import com.encircle360.oss.bankbote.account.AccountKey;
import com.encircle360.oss.bankbote.account.AccountNumber;
import com.encircle360.oss.bankbote.account.Iban;
import java.math.BigDecimal;
import java.time.LocalDate;
import java.util.List;
import java.util.Optional;
import org.junit.jupiter.api.Test;

class SourceAccountTest {

  private static final AccountNumber NUMBER = AccountNumber.parse("WALLET:ABCDEFGHJKLMN:EUR");

  @Test
  void anAccountOfHibiscusIsKnownByItsIbanWhenItIsValid() {
    assertThat(new SourceAccount("3", "DE17 1234 5678 0000 0000 01", "EUR").key())
        .isEqualTo(Optional.of(Iban.parse("DE17123456780000000001")));
    assertThat(new SourceAccount("4", "4711", "EUR").key()).isEmpty();
  }

  @Test
  void anAccountWithANumberIsKnownByItAndShowsItMasked() {
    SourceAccount account = SourceAccount.withNumber("m1", NUMBER, "EUR");

    assertThat(account.key()).isEqualTo(Optional.<AccountKey>of(NUMBER));
    assertThat(account.iban()).isEmpty();
    assertThat(account.validIban()).isEmpty();
    assertThat(account.number()).isEqualTo(NUMBER);
    assertThat(account.currency()).isEqualTo("EUR");
    assertThat(account.toString())
        .isEqualTo("SourceAccount[id=m1, account=WALLET:AB…MN:EUR]")
        .doesNotContain("ABCDEFGHJKLMN");
  }

  @Test
  void aSourceMayHoldEveryKeyUnlessItSaysOtherwise() {
    TransactionSource source =
        new TransactionSource() {
          @Override
          public List<SourceAccount> accounts() {
            return List.of();
          }

          @Override
          public SourceEntries transactions(SourceAccount account, LocalDate from) {
            return new SourceEntries(List.of(), List.of());
          }
        };

    assertThat(source.mayHold(NUMBER)).isTrue();
    assertThat(source.mayHold(Iban.parse("DE17123456780000000001"))).isTrue();
  }

  @Test
  void aTransactionThatIdentifiesItselfShowsNeitherItsIdNorItsContent() {
    SourceIdentity identity = new SourceIdentity(LocalDate.of(2026, 11, 20), "7XY12345AB", "m");
    SourceTransaction transaction =
        new SourceTransaction(
            "1",
            LocalDate.of(2026, 11, 20),
            null,
            new BigDecimal("-4.50"),
            false,
            "Invoice",
            "Example Customer",
            "",
            "",
            "",
            "",
            identity);

    assertThat(transaction.identity()).isEqualTo(identity);
    assertThat(transaction.toString()).isEqualTo("SourceTransaction[id=1]");
    assertThat(identity.toString())
        .isEqualTo("SourceIdentity[day=2026-11-20, part=m]")
        .doesNotContain("7XY12345AB");
    assertThat(
            new SourceTransaction(
                    "2",
                    LocalDate.of(2026, 11, 20),
                    null,
                    BigDecimal.ONE,
                    false,
                    "",
                    "",
                    "",
                    "",
                    "",
                    "")
                .identity())
        .isNull();
  }
}
