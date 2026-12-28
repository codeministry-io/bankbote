package com.encircle360.oss.bankbote.qonto;

import static org.assertj.core.api.Assertions.assertThat;

import com.encircle360.oss.bankbote.source.SourceDetails.Balance;
import java.math.BigDecimal;
import java.time.Instant;
import java.util.List;
import org.junit.jupiter.api.Test;

class QontoBalanceChainTest {

  private static final Instant T0 = Instant.parse("2026-11-20T10:00:00Z");

  /** A transaction settled {@code minute} minutes after the start, with the balance after it. */
  private static QontoTransaction row(int minute, String amount, String balance) {
    return new QontoTransaction(
        "df346899-3595-421a-8b26-000000000001",
        T0,
        T0.plusSeconds(60L * minute),
        new BigDecimal(amount),
        "transfer",
        "",
        "",
        "",
        "",
        "",
        balance == null ? null : new BigDecimal(balance),
        "");
  }

  @Test
  void theBalanceAfterEachTransactionIsTheOneBeforePlusItsAmountInTheOrderOfSettledAt() {
    List<QontoTransaction> listedOutOfOrder =
        List.of(row(3, "0.00", "95.00"), row(1, "10.00", "110.00"), row(2, "-15.00", "95.00"));

    assertThat(QontoBalanceChain.check(listedOutOfOrder)).isEqualTo(Balance.MATCHES);
  }

  @Test
  void aTransactionThatIsMissingOrChangedBreaksTheChain() {
    assertThat(
            QontoBalanceChain.check(List.of(row(1, "10.00", "110.00"), row(3, "5.00", "100.00"))))
        .isEqualTo(Balance.DIFFERS);
    assertThat(
            QontoBalanceChain.check(
                List.of(
                    row(1, "10.00", "110.00"),
                    row(2, "5.00", "100.00"),
                    row(3, "1.00", "101.00"),
                    row(4, "1.00", "102.00"))))
        .isEqualTo(Balance.DIFFERS);
  }

  @Test
  void withoutAnythingToCompareTheBalanceIsNotChecked() {
    assertThat(QontoBalanceChain.check(List.of())).isEqualTo(Balance.NOT_CHECKED);
    assertThat(QontoBalanceChain.check(List.of(row(1, "10.00", "110.00"))))
        .isEqualTo(Balance.NOT_CHECKED);
  }

  @Test
  void aTransactionWithoutABalanceLeavesTheWholeAccountUnchecked() {
    assertThat(
            QontoBalanceChain.check(
                List.of(row(1, "10.00", "110.00"), row(2, "5.00", null), row(3, "5.00", "0.00"))))
        .isEqualTo(Balance.NOT_CHECKED);
  }

  @Test
  void transactionsSettledAtTheSameInstantHoldInAnyOrderThatFormsOneChain() {
    assertThat(
            QontoBalanceChain.check(
                List.of(
                    row(1, "10.00", "110.00"),
                    row(2, "-20.00", "95.00"),
                    row(2, "5.00", "115.00"),
                    row(2, "7.00", "102.00"),
                    row(3, "1.00", "103.00"))))
        .isEqualTo(Balance.MATCHES);
    assertThat(
            QontoBalanceChain.check(
                List.of(
                    row(1, "10.00", "110.00"),
                    row(2, "5.00", "115.00"),
                    row(2, "-5.00", "110.00"),
                    row(2, "5.00", "115.00"))))
        .isEqualTo(Balance.MATCHES);
  }

  @Test
  void aGroupAtTheStartOfTheWindowIsComparedWithinItselfAndStartsTheChain() {
    assertThat(
            QontoBalanceChain.check(
                List.of(
                    row(1, "-20.00", "95.00"), row(1, "5.00", "115.00"), row(2, "1.00", "96.00"))))
        .isEqualTo(Balance.MATCHES);
    assertThat(
            QontoBalanceChain.check(
                List.of(
                    row(1, "-20.00", "95.00"), row(1, "5.00", "115.00"), row(2, "1.00", "99.00"))))
        .isEqualTo(Balance.DIFFERS);
    assertThat(
            QontoBalanceChain.check(List.of(row(1, "-20.00", "95.00"), row(1, "5.00", "300.00"))))
        .isEqualTo(Balance.DIFFERS);
  }

  @Test
  void aGroupThatReturnsToItsOwnStartSaysNothingAboutTheBalanceAfterIt() {
    assertThat(
            QontoBalanceChain.check(
                List.of(
                    row(1, "5.00", "105.00"), row(1, "-5.00", "100.00"), row(2, "1.00", "7.00"))))
        .isEqualTo(Balance.MATCHES);
  }

  @Test
  void aGroupThatFormsNoChainIsABreakAndTheChainStartsAgainAfterIt() {
    assertThat(
            QontoBalanceChain.check(
                List.of(
                    row(1, "10.00", "110.00"),
                    row(2, "5.00", "200.00"),
                    row(2, "5.00", "300.00"),
                    row(3, "1.00", "7.00"),
                    row(4, "1.00", "8.00"))))
        .isEqualTo(Balance.DIFFERS);
  }

  @Test
  void aTransactionWithoutAnAmountWhoseBalanceIsNotTheOneBeforeItIsABreak() {
    assertThat(
            QontoBalanceChain.check(List.of(row(1, "10.00", "110.00"), row(2, "0.00", "120.00"))))
        .isEqualTo(Balance.DIFFERS);
    assertThat(
            QontoBalanceChain.check(List.of(row(1, "10.00", "110.00"), row(2, "0.00", "110.00"))))
        .isEqualTo(Balance.MATCHES);
  }

  @Test
  void transactionsOfAGroupThatOnlyCancelEachOtherOutWithoutJoiningTheChainAreABreak() {
    assertThat(
            QontoBalanceChain.check(
                List.of(
                    row(1, "10.00", "110.00"),
                    row(2, "5.00", "205.00"),
                    row(2, "-5.00", "200.00"))))
        .isEqualTo(Balance.DIFFERS);
    assertThat(
            QontoBalanceChain.check(
                List.of(
                    row(1, "10.00", "110.00"),
                    row(2, "1.00", "111.00"),
                    row(2, "5.00", "205.00"),
                    row(2, "-5.00", "200.00"),
                    row(3, "1.00", "112.00"))))
        .isEqualTo(Balance.DIFFERS);
    assertThat(
            QontoBalanceChain.check(
                List.of(
                    row(1, "1.00", "101.00"),
                    row(1, "5.00", "205.00"),
                    row(1, "-5.00", "200.00"),
                    row(2, "1.00", "102.00"))))
        .isEqualTo(Balance.DIFFERS);
  }
}
