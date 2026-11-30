package com.encircle360.oss.bankbote.paypal;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import com.encircle360.oss.bankbote.account.AccountNumber;
import com.encircle360.oss.bankbote.account.Iban;
import com.encircle360.oss.bankbote.secret.Secret;
import com.encircle360.oss.bankbote.source.SourceAccount;
import com.encircle360.oss.bankbote.source.SourceDetails;
import com.encircle360.oss.bankbote.source.SourceDetails.Balance;
import com.encircle360.oss.bankbote.source.SourceEntries;
import com.encircle360.oss.bankbote.source.SourceEntries.Unreadable;
import com.encircle360.oss.bankbote.source.SourceException;
import com.encircle360.oss.bankbote.source.SourceIdentity;
import com.encircle360.oss.bankbote.source.SourceTransaction;
import com.encircle360.oss.bankbote.source.StructuredData;
import com.encircle360.oss.bankbote.testing.FakePayPal;
import com.encircle360.oss.bankbote.testing.FakePayPal.Row;
import com.encircle360.oss.bankbote.tls.TlsContexts;
import java.io.IOException;
import java.io.UncheckedIOException;
import java.math.BigDecimal;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Clock;
import java.time.Duration;
import java.time.Instant;
import java.time.LocalDate;
import java.time.ZoneId;
import java.util.List;
import java.util.Map;
import java.util.Set;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

/**
 * A PayPal business account as a source, against the stand-in PayPal: accounts per currency, rows
 * per record, one reading per run, and the check of the balance.
 */
class PayPalSourceTest {

  private static final String MERCHANT = FakePayPal.MERCHANT;
  private static final String CLIENT_ID = "test-client-id-Zq81";
  private static final String CLIENT_SECRET = "test-client-secret-Kx42";
  private static final Instant NOW = Instant.parse("2026-11-27T09:00:00Z");
  private static final ZoneId BERLIN = ZoneId.of("Europe/Berlin");
  private static final LocalDate FROM = LocalDate.of(2026, 11, 13);
  private static final Clock CLOCK = Clock.fixed(NOW, BERLIN);

  @TempDir Path dir;
  private FakePayPal paypal;

  @BeforeEach
  void start() {
    paypal = new FakePayPal(dir, CLIENT_ID, CLIENT_SECRET).clock(CLOCK);
  }

  @AfterEach
  void stop() {
    paypal.close();
  }

  private Secret secret(String name, String value) {
    try {
      return Secret.fromFile(Files.writeString(dir.resolve(name), value + "\n"));
    } catch (IOException e) {
      throw new UncheckedIOException(e);
    }
  }

  private PayPalSource source(PayPalSource.BalanceCheck check, String... routed) {
    PayPalClient client =
        new PayPalClient(
            MERCHANT,
            paypal.server().uri(),
            secret("client-id", CLIENT_ID),
            secret("client-secret", CLIENT_SECRET),
            TlsContexts.trustingAuthorities(paypal.certificate()),
            Duration.ofSeconds(5),
            Duration.ofSeconds(5),
            Duration.ofSeconds(1),
            CLOCK,
            wait -> {},
            1 << 25);
    return new PayPalSource(client, MERCHANT, Set.of(routed), BERLIN, CLOCK, check);
  }

  private PayPalSource source(String... routed) {
    return source(PayPalSource.BalanceCheck.ENFORCE, routed);
  }

  private static SourceAccount account(String currency) {
    return SourceAccount.withNumber(currency, PayPalSource.key(MERCHANT, currency), currency);
  }

  private long searches() {
    return paypal.server().requests().stream()
        .filter(request -> request.uri().getPath().equals("/v1/reporting/transactions"))
        .count();
  }

  private SourceEntries read(PayPalSource source, String currency) throws SourceException {
    source.accounts();
    return source.transactions(account(currency), FROM);
  }

  private static List<SourceTransaction> booked(SourceEntries entries) {
    return entries.transactions().stream().filter(t -> !t.pending()).toList();
  }

  @Test
  void hasAnAccountForEachCurrencyWithABalanceAndEachRoutedCurrency() throws Exception {
    paypal.balance("EUR", "10.00", "10.00", "0.00").balance("USD", "0.00", "0.00", "0.00");

    List<SourceAccount> accounts = source("GBP", "EUR").accounts();

    assertThat(accounts).containsExactly(account("EUR"), account("GBP"), account("USD"));
    assertThat(accounts.getFirst().key().orElseThrow().value())
        .isEqualTo("PAYPAL:" + MERCHANT + ":EUR");
    assertThat(accounts.getFirst().toString())
        .isEqualTo("SourceAccount[id=EUR, account=PAYPAL:AB…MN:EUR]");
  }

  @Test
  void theAccountIdOfTheBalancesIsTheMerchantIdAndAnotherFailsTheMerchantClosed() {
    paypal.accountId("CD2EFGHJK3LMN");
    PayPalSource source = source("EUR");

    assertThatThrownBy(source::accounts)
        .isInstanceOf(SourceException.class)
        .hasMessageContaining("AB…MN")
        .hasMessageContaining("another account")
        .hasMessageNotContaining(MERCHANT)
        .hasMessageNotContaining("CD2EFGHJK3LMN");
  }

  private static final String WITHOUT_BALANCES =
      "the balances are not checked: PayPal refuses the balances to the app (HTTP 403"
          + " NOT_AUTHORIZED), so the account_number of the transaction search identifies the"
          + " account";

  private long tokenRequests() {
    return paypal.server().requests().stream()
        .filter(request -> request.uri().getPath().equals("/v1/oauth2/token"))
        .count();
  }

  private long balanceRequests() {
    return paypal.server().requests().stream()
        .filter(request -> request.uri().getPath().equals("/v1/reporting/balances"))
        .count();
  }

  @Test
  void whenPayPalRefusesTheBalancesTheSearchChecksTheMerchantAndTheBalanceIsNotChecked()
      throws Exception {
    paypal.scopes(FakePayPal.SEARCH_SCOPE);
    paypal.balance("EUR", "0.00", "0.00", "0.00").balance("USD", "0.00", "0.00", "0.00");
    paypal.transaction("7XY12345AB678901C", "2026-11-20T10:15:30Z", "10.00", "EUR");
    paypal.transaction("8XY12345AB678901C", "2026-11-20T11:15:30Z", "11.00", "GBP");
    paypal.transaction("9XY12345AB678901C", "2026-11-20T12:15:30Z", "12.00", "CHF");
    PayPalSource source = source(PayPalSource.BalanceCheck.ENFORCE, "EUR");

    assertThat(source.accounts()).containsExactly(account("EUR"));
    assertThat(source.notes()).containsExactly(WITHOUT_BALANCES);
    SourceEntries eur = source.transactions(account("EUR"), FROM);
    source.accounts();
    source.transactions(account("EUR"), FROM);

    assertThat(booked(eur)).hasSize(1);
    assertThat(eur.details().balance()).isEqualTo(Balance.NOT_CHECKED);
    assertThat(eur.details().failsTheRun()).isFalse();
    assertThat(source.notes())
        .containsExactly(
            WITHOUT_BALANCES,
            "records in CHF, GBP have no account in bankbote.accounts and are not delivered");
    assertThat(balanceRequests()).isEqualTo(1);
    assertThat(tokenRequests()).isEqualTo(1);
  }

  @Test
  void theBalancesAreReadWhenPayPalAnswersThemAlthoughTheTokenLacksTheirScope() throws Exception {
    paypal.scopes(FakePayPal.SEARCH_SCOPE).balancesWithoutScope().accountNumbers("CD2EFGHJK3LMN");
    paypal.balanceSince(Instant.MIN, "EUR", "100.00", "100.00", "0.00");
    paypal.balanceSince(Instant.parse("2026-11-25T00:00:00Z"), "EUR", "110.00", "110.00", "0.00");
    paypal.balance("USD", "0.00", "0.00", "0.00");
    paypal.transaction("7XY12345AB678901C", "2026-11-20T10:15:30Z", "10.00", "EUR");
    PayPalSource source = source("EUR");

    assertThat(source.accounts()).containsExactly(account("EUR"), account("USD"));
    SourceEntries eur = source.transactions(account("EUR"), FROM);

    assertThat(booked(eur)).hasSize(1);
    assertThat(eur.details().balance()).isEqualTo(Balance.MATCHES);
    assertThat(source.notes()).isEmpty();
  }

  @Test
  void anotherFailureOfTheBalancesFailsTheMerchantAndIsNoRefusal() throws Exception {
    paypal.balance("EUR", "0.00", "0.00", "0.00");
    var real = paypal.handlerForTests();
    paypal
        .server()
        .handler(request ->
            request.uri().getPath().equals("/v1/reporting/balances")
                ? com.encircle360.oss.bankbote.testing.FakeHttpServer.Response.json(
                    403, "{\"name\":\"PERMISSION_DENIED\"}")
                : real.handle(request));
    PayPalSource source = source("EUR");

    assertThatThrownBy(source::accounts)
        .isInstanceOf(SourceException.class)
        .hasMessage("PayPal for merchant AB…MN answered HTTP 403 PERMISSION_DENIED");
    assertThatThrownBy(source::accounts).isInstanceOf(SourceException.class);
    assertThat(balanceRequests()).isEqualTo(2);
    assertThat(source.notes()).isEmpty();
  }

  @Test
  void withoutTheBalancesAnotherAccountNumberFailsEveryCurrencyBeforeAnyRecordIsHandedOn()
      throws Exception {
    paypal.scopes(FakePayPal.SEARCH_SCOPE).accountNumbers("CD2EFGHJK3LMN");
    paypal.transaction("7XY12345AB678901C", "2026-11-20T10:15:30Z", "10.00", "EUR");
    PayPalSource source = source("EUR", "USD");
    source.accounts();

    assertThatThrownBy(() -> source.transactions(account("EUR"), FROM))
        .isInstanceOf(SourceException.class)
        .hasMessage(
            "PayPal for merchant AB…MN answered the transaction search for another account than"
                + " the configured merchant (account_number CD…MN, 13 characters); the client id"
                + " and secret belong to another PayPal account, or PayPal writes another number"
                + " than the merchant id there")
        .hasMessageNotContaining("CD2EFGHJK3LMN");
    long asked = paypal.server().requests().size();
    assertThatThrownBy(() -> source.transactions(account("USD"), FROM))
        .isInstanceOf(SourceException.class);
    assertThat(paypal.server().requests()).hasSize((int) asked);
    assertThat(source.notes()).containsExactly(WITHOUT_BALANCES);
  }

  @Test
  void withoutTheBalancesASearchThatNamesNoAccountFailsClosed() throws Exception {
    paypal.scopes(FakePayPal.SEARCH_SCOPE).accountNumbers((String) null);
    paypal.transaction("7XY12345AB678901C", "2026-11-20T10:15:30Z", "10.00", "EUR");
    PayPalSource source = source("EUR");
    source.accounts();

    assertThatThrownBy(() -> source.transactions(account("EUR"), FROM))
        .isInstanceOf(SourceException.class)
        .hasMessage(
            "PayPal for merchant AB…MN named no account_number in the transaction search, and"
                + " without the balances nothing else identifies the account");
  }

  @Test
  void aTokenRenewedDuringTheCheckWhoseBalancesPayPalRefusesReadsThroughTheSearch()
      throws Exception {
    paypal.balance("EUR", "0.00", "0.00", "0.00");
    paypal.transaction("7XY12345AB678901C", "2026-11-20T10:15:30Z", "10.00", "EUR");
    PayPalSource source = source("EUR");
    source.accounts();
    paypal.scopes(FakePayPal.SEARCH_SCOPE).expireTokenOnce();

    assertThat(source.accounts()).containsExactly(account("EUR"));
    assertThat(booked(source.transactions(account("EUR"), FROM))).hasSize(1);
    assertThat(source.notes()).containsExactly(WITHOUT_BALANCES);
  }

  @Test
  void withTheBalancesTheAccountNumberOfTheSearchIsNotConsulted() throws Exception {
    paypal.balance("EUR", "0.00", "0.00", "0.00").accountNumbers("CD2EFGHJK3LMN");
    paypal.transaction("7XY12345AB678901C", "2026-11-20T10:15:30Z", "10.00", "EUR");

    assertThat(booked(read(source("EUR"), "EUR"))).hasSize(1);
  }

  @Test
  void transactionsBeforeTheAccountsAreCheckedThroughTheSearch() {
    paypal.accountNumbers("CD2EFGHJK3LMN");
    PayPalSource source = source("EUR");

    assertThatThrownBy(() -> source.transactions(account("EUR"), FROM))
        .isInstanceOf(SourceException.class)
        .hasMessageContaining("another account");
    assertThat(source.notes()).isEmpty();
  }

  @Test
  void aMerchantWhoseAppGainsTheSearchScopeIsReadInTheNextRunWithoutWaitingForTheToken()
      throws Exception {
    paypal.balance("EUR", "0.00", "0.00", "0.00");
    paypal.transaction("7XY12345AB678901C", "2026-11-20T10:15:30Z", "10.00", "EUR");
    paypal.scopes(FakePayPal.BALANCES_SCOPE);
    PayPalSource source = source("EUR");

    assertThatThrownBy(source::accounts)
        .isInstanceOf(SourceException.class)
        .hasMessage(
            "the PayPal app of merchant AB…MN lacks the scope"
                + " https://uri.paypal.com/services/reporting/search/read, which reading the"
                + " transactions needs");
    paypal.scopes(FakePayPal.SEARCH_SCOPE, FakePayPal.BALANCES_SCOPE);

    assertThat(read(source, "EUR").transactions()).hasSize(1);
    assertThat(tokenRequests()).isEqualTo(2);
  }

  @Test
  void mayHoldOnlyTheAccountsOfItsMerchant() {
    PayPalSource source = source("EUR");

    assertThat(source.mayHold(PayPalSource.key(MERCHANT, "EUR"))).isTrue();
    assertThat(source.mayHold(PayPalSource.key(MERCHANT, "USD"))).isTrue();
    assertThat(source.mayHold(PayPalSource.key("CD2EFGHJK3LMN", "EUR"))).isFalse();
    assertThat(source.mayHold(AccountNumber.parse("WALLET:" + MERCHANT + ":EUR"))).isFalse();
    assertThat(source.mayHold(Iban.parse("DE17123456780000000001"))).isFalse();
  }

  @Test
  void asksPayPalOncePerRunForEveryCurrencyAndAgainInTheNextRun() throws Exception {
    paypal.balance("EUR", "0.00", "0.00", "0.00");
    paypal.transaction("7XY12345AB678901C", "2026-11-20T10:15:30Z", "10.00", "EUR");
    paypal.transaction("8XY12345AB678901C", "2026-11-21T10:15:30Z", "12.00", "USD");
    PayPalSource source = source("EUR", "USD");

    source.accounts();
    SourceEntries eur = source.transactions(account("EUR"), FROM);
    SourceEntries usd = source.transactions(account("USD"), FROM);
    long firstRun = searches();
    source.accounts();
    source.transactions(account("USD"), FROM);

    assertThat(eur.transactions()).hasSize(1);
    assertThat(usd.transactions()).hasSize(1);
    assertThat(eur.transactions().getFirst().amount()).isEqualByComparingTo("10.00");
    assertThat(usd.transactions().getFirst().amount()).isEqualByComparingTo("12.00");
    assertThat(firstRun).isPositive();
    assertThat(searches()).isEqualTo(2 * firstRun);
  }

  @Test
  void readsFromTheStartOfTheLocalDayOfTheWindowUntilNow() throws Exception {
    paypal.balance("EUR", "0.00", "0.00", "0.00");
    paypal.transaction("7XY12345AB678901C", "2026-11-12T22:59:59Z", "1.00", "EUR");
    paypal.transaction("8XY12345AB678901C", "2026-11-12T23:00:00Z", "2.00", "EUR");

    SourceEntries entries = read(source("EUR"), "EUR");

    assertThat(entries.transactions())
        .extracting(SourceTransaction::bookingDate)
        .containsExactly(FROM);
    assertThat(entries.details().outsideWindow()).isEqualTo(1);
    assertThat(
            paypal.server().requests().stream()
                .filter(r -> r.uri().getPath().equals("/v1/reporting/transactions"))
                .map(r -> r.uri().getQuery())
                .toList())
        .anySatisfy(query -> assertThat(query).contains("start_date=2026-11-11T23:00:00Z"))
        .anySatisfy(query -> assertThat(query).contains("end_date=2026-11-27T09:00:00Z"));
  }

  @Test
  void aReceivedPaymentBecomesAGrossRowAndAFeeRowThatIdentifyThemselves() throws Exception {
    paypal.balance("EUR", "0.00", "0.00", "0.00");
    paypal.transaction("7XY12345AB678901C", "2026-11-20T23:30:00Z", "119.00", "EUR").fee("-3.79");

    List<SourceTransaction> rows = booked(read(source("EUR"), "EUR"));

    assertThat(rows).hasSize(2);
    SourceTransaction gross = rows.get(0);
    SourceTransaction fee = rows.get(1);
    assertThat(gross.bookingDate()).isEqualTo(LocalDate.of(2026, 11, 21));
    assertThat(gross.valueDate()).isNull();
    assertThat(gross.amount()).isEqualTo(new BigDecimal("119.00"));
    assertThat(gross.purpose())
        .isEqualTo(
            String.join(
                "\n",
                "Express Checkout payment (credit, money in)",
                "Example order 7XY12345AB678901C",
                "Example note 7XY12345AB678901C",
                "E-mail: buyer-7xy12345ab678901c@example.com",
                "Invoice: INV-7XY12345AB678901C",
                "Custom: custom-7XY12345AB678901C",
                "PayPal reference TXN REF7XY12345AB678901C",
                "PayPal 7XY12345AB678901C"));
    assertThat(gross.reference()).isEqualTo("7XY12345AB678901C");
    assertThat(gross.type()).isEqualTo("T0006");
    assertThat(gross.counterpartyName()).isEqualTo("Erika Example-7XY12345AB678901C");
    assertThat(gross.counterpartyAccount()).isEqualTo("PAYERB678901C");
    assertThat(gross.bankId()).isEmpty();
    assertThat(gross.identity())
        .isEqualTo(new SourceIdentity(LocalDate.of(2026, 11, 20), "7XY12345AB678901C", "m"));
    assertThat(fee.bookingDate()).isEqualTo(LocalDate.of(2026, 11, 21));
    assertThat(fee.amount()).isEqualTo(new BigDecimal("-3.79"));
    assertThat(fee.purpose())
        .isEqualTo(
            "Express Checkout payment\nPayPal reference TXN REF7XY12345AB678901C\n"
                + "PayPal fee 7XY12345AB678901C");
    assertThat(fee.reference()).isEqualTo("7XY12345AB678901C");
    assertThat(fee.type()).isEqualTo("T0006-fee");
    assertThat(fee.counterpartyName()).isEmpty();
    assertThat(fee.counterpartyAccount()).isEmpty();
    assertThat(fee.identity())
        .isEqualTo(new SourceIdentity(LocalDate.of(2026, 11, 20), "7XY12345AB678901C", "f"));
    assertThat(rows).allSatisfy(row -> assertThat(row.id()).doesNotContain("7XY12345AB678901C"));
    assertThat(gross.id()).isNotEqualTo(fee.id());
  }

  @Test
  void theReferenceIsPayPalsIdWithOrWithoutAnInvoiceAndEqualTextsAppearOnce() throws Exception {
    paypal.balance("EUR", "0.00", "0.00", "0.00");
    paypal
        .transaction("7XY12345AB678901C", "2026-11-20T10:00:00Z", "5.00", "EUR")
        .info("invoice_id", null)
        .info("custom_field", null)
        .info("transaction_note", "Example order 7XY12345AB678901C");

    SourceTransaction gross = booked(read(source("EUR"), "EUR")).getFirst();

    assertThat(gross.reference()).isEqualTo("7XY12345AB678901C");
    assertThat(gross.purpose())
        .isEqualTo(
            "Express Checkout payment (credit, money in)\nExample order 7XY12345AB678901C\n"
                + "E-mail: buyer-7xy12345ab678901c@example.com\n"
                + "PayPal reference TXN REF7XY12345AB678901C\nPayPal 7XY12345AB678901C");
  }

  @Test
  void aChargedFeeIsNegativeAndARefundedFeePositiveInTheCurrencyOfTheTransaction()
      throws Exception {
    paypal.balance("EUR", "0.00", "0.00", "0.00");
    paypal.transaction("7XY12345AB678901C", "2026-11-20T10:00:00Z", "100.00", "EUR").fee("-3.20");
    paypal
        .transaction("8XY12345AB678901C", "2026-11-21T10:00:00Z", "-100.00", "EUR")
        .event("T1107")
        .fee("2.90");

    List<SourceTransaction> rows = booked(read(source("EUR"), "EUR"));

    assertThat(rows)
        .extracting(SourceTransaction::type, SourceTransaction::amount)
        .containsExactly(
            org.assertj.core.groups.Tuple.tuple("T0006", new BigDecimal("100.00")),
            org.assertj.core.groups.Tuple.tuple("T0006-fee", new BigDecimal("-3.20")),
            org.assertj.core.groups.Tuple.tuple("T1107", new BigDecimal("-100.00")),
            org.assertj.core.groups.Tuple.tuple("T1107-fee", new BigDecimal("2.90")));
  }

  @Test
  void aFeeOfZeroOrNoFeeGivesNoFeeRow() throws Exception {
    paypal.balance("EUR", "0.00", "0.00", "0.00");
    paypal.transaction("7XY12345AB678901C", "2026-11-20T10:00:00Z", "100.00", "EUR").fee("0.00");
    paypal.transaction("8XY12345AB678901C", "2026-11-20T11:00:00Z", "100.00", "EUR");

    assertThat(booked(read(source("EUR"), "EUR"))).hasSize(2);
  }

  @Test
  void aRefundIsARecordOfItsOwnAndTheReversedOriginalStaysAMovement() throws Exception {
    paypal.balance("EUR", "0.00", "0.00", "0.00");
    paypal.transaction("7XY12345AB678901C", "2026-11-20T10:00:00Z", "50.00", "EUR").status("V");
    paypal
        .transaction("8XY12345AB678901C", "2026-11-22T10:00:00Z", "-50.00", "EUR")
        .event("T1107")
        .info("paypal_reference_id", "7XY12345AB678901C");

    List<SourceTransaction> rows = booked(read(source("EUR"), "EUR"));

    assertThat(rows)
        .extracting(SourceTransaction::amount)
        .containsExactly(new BigDecimal("50.00"), new BigDecimal("-50.00"));
  }

  @Test
  void aBookedHoldItsReleaseAndConversionLegsAreRowsOfTheirOwnInTheirCurrency() throws Exception {
    paypal.balance("EUR", "0.00", "0.00", "0.00");
    paypal.transaction("1XY12345AB678901C", "2026-11-20T10:00:00Z", "-20.00", "EUR").event("T1110");
    paypal
        .transaction("2XY12345AB678901C", "2026-11-21T10:00:00Z", "20.00", "EUR")
        .event("T1111")
        .info("paypal_reference_id", "1XY12345AB678901C");
    paypal.transaction("3XY12345AB678901C", "2026-11-22T10:00:00Z", "-10.00", "EUR").event("T0200");
    paypal.transaction("4XY12345AB678901C", "2026-11-22T10:00:00Z", "11.50", "USD").event("T0200");

    PayPalSource source = source("EUR", "USD");
    SourceEntries eur = read(source, "EUR");
    SourceEntries usd = source.transactions(account("USD"), FROM);

    assertThat(eur.transactions())
        .extracting(SourceTransaction::type)
        .containsExactly("T1110", "T1111", "T0200");
    assertThat(usd.transactions())
        .extracting(SourceTransaction::amount)
        .containsExactly(new BigDecimal("11.50"));
  }

  // Holds and their releases

  private static final String HOLD_ELSEWHERE =
      "the record releases a hold that is neither in the reading nor in the 29 days before it";
  private static final String NAMES_NO_HOLD =
      "the record releases a hold but names no transaction as its hold";
  private static final String DOES_NOT_CANCEL =
      "the record references a pending record that it does not cancel exactly";

  private static List<String> types(List<SourceTransaction> rows) {
    return rows.stream().map(SourceTransaction::type).toList();
  }

  private List<String> searchStarts() {
    return paypal.server().requests().stream()
        .filter(request -> request.uri().getPath().equals("/v1/reporting/transactions"))
        .map(request -> request.uri().getQuery())
        .map(query -> query.substring(query.indexOf("start_date=") + 11, query.indexOf('&')))
        .toList();
  }

  @Test
  void aReleasedHoldIsAssumedToReferenceItsHoldAndCancelItSoNeitherIsDelivered() throws Exception {
    paypal.balance("EUR", "0.00", "0.00", "0.00");
    Row hold = paypal.hold("1HD12345AB678901C", "2026-11-20T10:00:00Z", "-30.00", "EUR");
    paypal.release("2HD12345AB678901C", "2026-11-21T10:00:00Z", hold);
    paypal.transaction("3HD12345AB678901C", "2026-11-22T10:00:00Z", "-30.00", "EUR").event("T0500");

    SourceEntries entries = read(source("EUR"), "EUR");

    assertThat(types(entries.transactions())).containsExactly("T0500");
    assertThat(entries.transactions().getFirst().amount()).isEqualByComparingTo("-30.00");
    assertThat(entries.unreadable()).isEmpty();
    assertThat(entries.details().holds()).isEqualTo(1);
    assertThat(entries.details().releases()).isEqualTo(1);
    assertThat(entries.details().unresolvedReleases()).isZero();
  }

  @Test
  void anOpenHoldStaysPendingAndIsNeverDelivered() throws Exception {
    paypal.balance("EUR", "0.00", "0.00", "0.00");
    paypal.hold("1HD12345AB678901C", "2026-11-20T10:00:00Z", "-30.00", "EUR");

    SourceEntries entries = read(source("EUR"), "EUR");

    assertThat(entries.transactions()).hasSize(1).allSatisfy(t -> assertThat(t.pending()).isTrue());
    assertThat(entries.details().holds()).isZero();
    assertThat(entries.details().releases()).isZero();
  }

  @Test
  void theRuleIsStructuralAndNotBoundToTheObservedCodes() throws Exception {
    paypal.balance("EUR", "0.00", "0.00", "0.00");
    Row hold =
        paypal
            .transaction("1HD12345AB678901C", "2026-11-20T10:00:00Z", "-5.00", "EUR")
            .event("T2105")
            .status("P");
    paypal.release("2HD12345AB678901C", "2026-11-21T10:00:00Z", hold).event("T9900");
    Row booked =
        paypal
            .transaction("3HD12345AB678901C", "2026-11-20T11:00:00Z", "-7.00", "EUR")
            .event("T2103");
    paypal.release("4HD12345AB678901C", "2026-11-21T11:00:00Z", booked).event("T2104");

    SourceEntries entries = read(source("EUR"), "EUR");

    assertThat(types(booked(entries))).containsExactly("T2103", "T2104");
    assertThat(entries.details().holds()).isEqualTo(1);
    assertThat(entries.details().releases()).isEqualTo(1);
  }

  @Test
  void aReleaseWhoseHoldLiesBeforeTheWindowIsResolvedThroughTheLookBackAndNotDelivered()
      throws Exception {
    paypal.balance("EUR", "0.00", "0.00", "0.00");
    Row hold = paypal.hold("1HD12345AB678901C", "2026-10-20T10:00:00Z", "-30.00", "EUR");
    paypal.release("2HD12345AB678901C", "2026-11-20T10:00:00Z", hold);
    PayPalSource source = source("EUR", "USD");

    SourceEntries eur = read(source, "EUR");
    source.transactions(account("USD"), FROM);

    assertThat(eur.transactions()).isEmpty();
    assertThat(eur.unreadable()).isEmpty();
    assertThat(eur.details().holds()).isZero();
    assertThat(eur.details().releases()).isEqualTo(1);
    assertThat(eur.details().outsideWindow()).isZero();
    assertThat(searchStarts()).containsExactly("2026-11-11T23:00:00Z", "2026-10-13T23:00:00Z");
    assertThat(source.notes()).isEmpty();
  }

  @Test
  void aReleaseWhoseHoldIsNotFoundEvenInTheLookBackIsNotDeliveredAndFailsTheAccount()
      throws Exception {
    paypal.balanceSince(Instant.MIN, "EUR", "0.00", "0.00", "0.00");
    paypal.balanceSince(Instant.parse("2026-11-25T00:00:00Z"), "EUR", "30.00", "0.00", "0.00");
    paypal.hold("1HD12345AB678901C", "2026-10-10T10:00:00Z", "-30.00", "EUR");
    paypal
        .transaction("2HD12345AB678901C", "2026-11-20T10:00:00Z", "30.00", "EUR")
        .event("T1105")
        .info("paypal_reference_id", "1HD12345AB678901C");
    paypal
        .transaction("3HD12345AB678901C", "2026-11-20T11:00:00Z", "5.00", "EUR")
        .event("T1105")
        .info("paypal_reference_id", null)
        .info("paypal_reference_id_type", null);
    paypal
        .transaction("4HD12345AB678901C", "2026-11-20T12:00:00Z", "6.00", "EUR")
        .event("T2102")
        .info("paypal_reference_id_type", "ODR");

    SourceEntries entries = read(source("EUR"), "EUR");

    assertThat(entries.transactions()).isEmpty();
    assertThat(entries.unreadable())
        .containsExactly(
            new Unreadable("1", HOLD_ELSEWHERE),
            new Unreadable("2", NAMES_NO_HOLD),
            new Unreadable("3", NAMES_NO_HOLD));
    assertThat(entries.details().unresolvedReleases()).isEqualTo(3);
    assertThat(entries.details().releases()).isZero();
    assertThat(entries.details().balance()).isEqualTo(Balance.NOT_CHECKED);
  }

  @Test
  void aRecordThatReferencesAPendingRecordWithoutCancellingItExactlyIsNotDelivered()
      throws Exception {
    paypal.balance("EUR", "0.00", "0.00", "0.00");
    Row hold = paypal.hold("1HD12345AB678901C", "2026-11-20T10:00:00Z", "-30.00", "EUR");
    paypal.release("2HD12345AB678901C", "2026-11-21T10:00:00Z", hold);
    paypal.release("3HD12345AB678901C", "2026-11-21T11:00:00Z", hold);
    Row partly = paypal.hold("4HD12345AB678901C", "2026-11-20T11:00:00Z", "-30.00", "EUR");
    paypal
        .release("5HD12345AB678901C", "2026-11-21T12:00:00Z", partly)
        .info("transaction_amount", Map.of("currency_code", "EUR", "value", "20.00"));
    Row other = paypal.hold("6HD12345AB678901C", "2026-11-20T12:00:00Z", "-30.00", "EUR");
    paypal
        .release("7HD12345AB678901C", "2026-11-21T13:00:00Z", other)
        .event("T0006")
        .info("transaction_amount", Map.of("currency_code", "USD", "value", "30.00"));
    Row withFee = paypal.hold("8HD12345AB678901C", "2026-11-20T13:00:00Z", "-30.00", "EUR");
    paypal.release("9HD12345AB678901C", "2026-11-21T14:00:00Z", withFee).fee("-1.00");
    Row heldWithFee =
        paypal.hold("0HE12345AB678901C", "2026-11-20T14:00:00Z", "-30.00", "EUR").fee("-1.00");
    paypal
        .release("0HF12345AB678901C", "2026-11-21T15:00:00Z", heldWithFee)
        .info("fee_amount", null);
    PayPalSource source = source("EUR", "USD");

    SourceEntries eur = read(source, "EUR");
    SourceEntries usd = source.transactions(account("USD"), FROM);

    assertThat(booked(eur)).isEmpty();
    assertThat(eur.transactions()).filteredOn(SourceTransaction::pending).hasSize(4);
    assertThat(eur.unreadable())
        .extracting(Unreadable::reason)
        .containsExactly(DOES_NOT_CANCEL, DOES_NOT_CANCEL, DOES_NOT_CANCEL, DOES_NOT_CANCEL);
    assertThat(eur.details().holds()).isEqualTo(1);
    assertThat(eur.details().releases()).isEqualTo(1);
    assertThat(eur.details().unresolvedReleases()).isEqualTo(4);
    assertThat(usd.transactions()).isEmpty();
    assertThat(usd.unreadable()).containsExactly(new Unreadable("9", DOES_NOT_CANCEL));
    assertThat(usd.details().unresolvedReleases()).isEqualTo(1);
  }

  @Test
  void aRefundOfAPaymentBeforeTheWindowIsDeliveredAsBefore() throws Exception {
    paypal.balance("EUR", "0.00", "0.00", "0.00");
    paypal
        .transaction("1RF12345AB678901C", "2026-11-20T10:00:00Z", "-40.00", "EUR")
        .event("T1107")
        .info("paypal_reference_id", "0RF12345AB678901C");

    SourceEntries entries = read(source("EUR"), "EUR");

    assertThat(types(booked(entries))).containsExactly("T1107");
    assertThat(entries.unreadable()).isEmpty();
    assertThat(searchStarts()).hasSize(2);
  }

  @Test
  void theLookBackIsReadOnlyForAReferenceToATransactionTheReadingDoesNotHold() throws Exception {
    paypal.balance("EUR", "0.00", "0.00", "0.00");
    paypal
        .transaction("1PY12345AB678901C", "2026-11-20T10:00:00Z", "10.00", "EUR")
        .info("paypal_reference_id", null);
    paypal
        .transaction("2PY12345AB678901C", "2026-11-21T10:00:00Z", "-10.00", "EUR")
        .event("T1107")
        .info("paypal_reference_id", "1PY12345AB678901C");
    paypal
        .transaction("3PY12345AB678901C", "2026-11-21T11:00:00Z", "3.00", "EUR")
        .info("paypal_reference_id_type", "ODR");
    paypal.transaction("4PY12345AB678901C", "2026-11-21T12:00:00Z", "4.00", "EUR").status("P");
    paypal.transaction("5PY12345AB678901C", "2026-11-21T13:00:00Z", "5.00", "EUR").status("D");

    SourceEntries entries = read(source("EUR"), "EUR");

    assertThat(booked(entries)).hasSize(3);
    assertThat(searches()).isEqualTo(1);
  }

  @Test
  void aFailedLookBackFailsEveryCurrencyOfTheMerchantWithoutAskingAgain() throws Exception {
    paypal.balance("EUR", "0.00", "0.00", "0.00");
    Row hold = paypal.hold("1HD12345AB678901C", "2026-10-20T10:00:00Z", "-30.00", "EUR");
    paypal.release("2HD12345AB678901C", "2026-11-20T10:00:00Z", hold);
    var real = paypal.handlerForTests();
    paypal
        .server()
        .handler(request ->
            String.valueOf(request.uri().getQuery()).contains("start_date=2026-10-13T23:00:00Z")
                ? com.encircle360.oss.bankbote.testing.FakeHttpServer.Response.json(
                    503, "{\"name\":\"SERVICE_UNAVAILABLE\"}")
                : real.handle(request));
    PayPalSource source = source("EUR", "USD");
    source.accounts();

    assertThatThrownBy(() -> source.transactions(account("EUR"), FROM))
        .isInstanceOf(SourceException.class)
        .hasMessage(
            "PayPal for merchant AB…MN answered HTTP 503 SERVICE_UNAVAILABLE (read 0 of 1 pieces"
                + " of the range)");
    long asked = paypal.server().requests().size();
    assertThatThrownBy(() -> source.transactions(account("USD"), FROM))
        .isInstanceOf(SourceException.class);
    assertThat(paypal.server().requests()).hasSize((int) asked);
  }

  @Test
  void aHoldPendingInOneRunAndReleasedInALaterOneDeliversNothingButTheCardPaymentOnce()
      throws Exception {
    paypal.balance("EUR", "0.00", "0.00", "0.00");
    Row hold = paypal.hold("1HD12345AB678901C", "2026-11-20T10:00:00Z", "-30.00", "EUR");
    PayPalSource source = source("EUR");

    SourceEntries first = read(source, "EUR");
    paypal.release("2HD12345AB678901C", "2026-11-21T10:00:00Z", hold);
    SourceEntries second = read(source, "EUR");
    paypal.transaction("3HD12345AB678901C", "2026-11-22T10:00:00Z", "-30.00", "EUR").event("T0500");
    SourceEntries third = read(source, "EUR");
    SourceEntries fourth = read(source, "EUR");

    assertThat(booked(first)).isEmpty();
    assertThat(first.transactions()).hasSize(1);
    assertThat(second.transactions()).isEmpty();
    assertThat(second.details().holds()).isEqualTo(1);
    assertThat(types(third.transactions())).containsExactly("T0500");
    assertThat(fourth.transactions()).isEqualTo(third.transactions());
    assertThat(third.transactions().getFirst().identity())
        .isEqualTo(new SourceIdentity(LocalDate.of(2026, 11, 22), "3HD12345AB678901C", "m"));
  }

  @Test
  void theBalanceCountsDeliveredRowsPendingRecordsAndReleasesAsPayPalsTotalBalanceWasObservedTo()
      throws Exception {
    paypal.balanceSince(Instant.MIN, "EUR", "100.00", "100.00", "0.00");
    paypal.balanceSince(Instant.parse("2026-11-25T00:00:00Z"), "EUR", "108.00", "78.00", "0.00");
    Row hold = paypal.hold("1HD12345AB678901C", "2026-11-20T10:00:00Z", "-30.00", "EUR");
    paypal.release("2HD12345AB678901C", "2026-11-21T10:00:00Z", hold);
    paypal.transaction("3HD12345AB678901C", "2026-11-22T10:00:00Z", "-30.00", "EUR").event("T0500");
    paypal.hold("4HD12345AB678901C", "2026-11-23T10:00:00Z", "-10.00", "EUR");
    paypal.transaction("5HD12345AB678901C", "2026-11-23T11:00:00Z", "50.00", "EUR").fee("-2.00");
    paypal.transaction("6HD12345AB678901C", "2026-11-23T12:00:00Z", "20.00", "EUR").status("D");

    assertThat(read(source("EUR"), "EUR").details())
        .isEqualTo(new SourceDetails(1, 1, 1, 0, 0, Balance.MATCHES, true));
  }

  @Test
  void theBalanceDiffersWhenPayPalLeavesPendingRecordsOutOfTheTotalBalance() throws Exception {
    paypal.balanceSince(Instant.MIN, "EUR", "100.00", "100.00", "0.00");
    paypal.balanceSince(Instant.parse("2026-11-25T00:00:00Z"), "EUR", "100.00", "100.00", "0.00");
    Row hold = paypal.hold("1HD12345AB678901C", "2026-11-20T10:00:00Z", "-30.00", "EUR");
    paypal.release("2HD12345AB678901C", "2026-11-21T10:00:00Z", hold);
    paypal.hold("3HD12345AB678901C", "2026-11-23T10:00:00Z", "-10.00", "EUR");

    assertThat(read(source("EUR"), "EUR").details().balance()).isEqualTo(Balance.DIFFERS);
  }

  @Test
  void aReleaseOfAHoldBeforeTheWindowCountsInTheBalanceTheHoldAlreadyLowered() throws Exception {
    paypal.balanceSince(Instant.MIN, "EUR", "70.00", "70.00", "0.00");
    paypal.balanceSince(Instant.parse("2026-11-25T00:00:00Z"), "EUR", "100.00", "100.00", "0.00");
    Row hold = paypal.hold("1HD12345AB678901C", "2026-10-20T10:00:00Z", "-30.00", "EUR");
    paypal.release("2HD12345AB678901C", "2026-11-20T10:00:00Z", hold);

    assertThat(read(source("EUR"), "EUR").details())
        .isEqualTo(new SourceDetails(0, 0, 1, 0, 0, Balance.MATCHES, true));
  }

  @Test
  void pendingIsMarkedDeniedIsCountedAndAnUnknownStatusIsUnreadable() throws Exception {
    paypal.balance("EUR", "0.00", "0.00", "0.00");
    paypal.transaction("1XY12345AB678901C", "2026-11-20T10:00:00Z", "1.00", "EUR").status("P");
    paypal.transaction("2XY12345AB678901C", "2026-11-20T11:00:00Z", "2.00", "EUR").status("D");
    paypal.transaction("3XY12345AB678901C", "2026-11-20T12:00:00Z", "3.00", "EUR").status("X");
    paypal.transaction("4XY12345AB678901C", "2026-11-20T13:00:00Z", "4.00", "EUR").fee("-0.40");

    SourceEntries entries = read(source("EUR"), "EUR");

    assertThat(entries.transactions()).filteredOn(SourceTransaction::pending).hasSize(1);
    assertThat(booked(entries))
        .extracting(SourceTransaction::amount)
        .containsExactly(new BigDecimal("4.00"), new BigDecimal("-0.40"));
    assertThat(entries.details().denied()).isEqualTo(1);
    assertThat(entries.unreadable())
        .containsExactly(new Unreadable("3", "transaction_status is none of S, P, D and V"));
    assertThat(entries.details().balance()).isEqualTo(Balance.NOT_CHECKED);
  }

  @Test
  void aRecordThatGoesFromPendingToSuccessKeepsItsIdAndInitiationAndSoItsIdentifier()
      throws Exception {
    paypal.balance("EUR", "0.00", "0.00", "0.00");
    Row row = paypal.transaction("7XY12345AB678901C", "2026-11-20T10:00:00Z", "8.00", "EUR");
    row.status("P");
    PayPalSource source = source("EUR");

    SourceEntries pending = read(source, "EUR");
    row.status("S").updated("2026-11-22T10:00:00Z");
    SourceEntries booked = read(source, "EUR");

    assertThat(pending.transactions().getFirst().pending()).isTrue();
    assertThat(booked.transactions().getFirst().identity())
        .isEqualTo(new SourceIdentity(LocalDate.of(2026, 11, 20), "7XY12345AB678901C", "m"));
  }

  @Test
  void aRecordPayPalCannotDescribeCountsAsUnreadableForEveryAccountOfTheMerchant()
      throws Exception {
    paypal.balance("EUR", "0.00", "0.00", "0.00");
    paypal
        .transaction("7XY12345AB678901C", "2026-11-20T10:00:00Z", "8.00", "EUR")
        .info("transaction_amount", Map.of("currency_code", "EUR", "value", "8.001"));
    PayPalSource source = source("EUR", "USD");

    SourceEntries eur = read(source, "EUR");
    SourceEntries usd = source.transactions(account("USD"), FROM);

    assertThat(eur.unreadable()).hasSize(1);
    assertThat(eur.unreadable().getFirst().id()).isEmpty();
    assertThat(eur.unreadable().getFirst().reason()).contains("transaction_amount");
    assertThat(usd.unreadable()).isEqualTo(eur.unreadable());
    assertThat(eur.details().balance()).isEqualTo(Balance.NOT_CHECKED);
  }

  @Test
  void aFailedReadingFailsEveryCurrencyOfTheMerchantWithoutAskingAgain() throws Exception {
    paypal.balance("EUR", "0.00", "0.00", "0.00");
    PayPalSource source = source("EUR", "USD");
    source.accounts();
    paypal.scopes(FakePayPal.BALANCES_SCOPE);
    paypal.expireTokenOnce();

    assertThatThrownBy(() -> source.transactions(account("EUR"), FROM))
        .isInstanceOf(SourceException.class)
        .hasMessageContaining("AB…MN");
    long asked = paypal.server().requests().size();
    assertThatThrownBy(() -> source.transactions(account("USD"), FROM))
        .isInstanceOf(SourceException.class);
    assertThat(paypal.server().requests()).hasSize((int) asked);
  }

  @Test
  void transactionsBeforeTheAccountsStartARunWithoutABalanceCheck() throws Exception {
    paypal.balance("EUR", "0.00", "0.00", "0.00");
    paypal.transaction("7XY12345AB678901C", "2026-11-20T10:00:00Z", "8.00", "EUR");

    SourceEntries entries = source("EUR").transactions(account("EUR"), FROM);

    assertThat(entries.transactions()).hasSize(1);
    assertThat(entries.details().balance()).isEqualTo(Balance.NOT_CHECKED);
  }

  @Test
  void theBalanceCheckComparesWithTheTotalBalanceAndMatchesWhenRowsAndPendingRecordsExplainIt()
      throws Exception {
    paypal.balanceSince(Instant.MIN, "EUR", "100.00", "90.00", "10.00");
    paypal.balanceSince(Instant.parse("2026-11-25T00:00:00Z"), "EUR", "236.80", "1.00", "0.00");
    paypal.transaction("1XY12345AB678901C", "2026-11-20T10:00:00Z", "100.00", "EUR").fee("-3.20");
    paypal.transaction("2XY12345AB678901C", "2026-11-21T10:00:00Z", "-10.00", "EUR").status("V");
    paypal.transaction("3XY12345AB678901C", "2026-11-22T10:00:00Z", "50.00", "EUR").status("P");
    paypal.transaction("4XY12345AB678901C", "2026-11-22T11:00:00Z", "20.00", "EUR").status("D");
    paypal.transaction("5XY12345AB678901C", "2026-11-22T12:00:00Z", "7.00", "USD");

    SourceEntries entries = read(source("EUR"), "EUR");

    assertThat(entries.details()).isEqualTo(new SourceDetails(1, 0, Balance.MATCHES, true));
    assertThat(
            paypal.server().requests().stream()
                .filter(r -> r.uri().getPath().equals("/v1/reporting/balances"))
                .map(r -> String.valueOf(r.uri().getQuery()))
                .toList())
        .contains("as_of_time=2026-11-12T23:00:00Z", "as_of_time=2026-11-27T08:00:00Z");
  }

  @Test
  void theBalanceCheckDiffersWhenTheRowsDoNotExplainTheBalance() throws Exception {
    paypal.balanceSince(Instant.MIN, "EUR", "100.00", "90.00", "10.00");
    paypal.balanceSince(Instant.parse("2026-11-25T00:00:00Z"), "EUR", "150.00", "1.00", "0.00");
    paypal.transaction("1XY12345AB678901C", "2026-11-20T10:00:00Z", "100.00", "EUR");

    assertThat(read(source("EUR"), "EUR").details())
        .isEqualTo(new SourceDetails(0, 0, Balance.DIFFERS, true));
    assertThat(read(source(PayPalSource.BalanceCheck.REPORT, "EUR"), "EUR").details())
        .isEqualTo(new SourceDetails(0, 0, Balance.DIFFERS, false));
    assertThat(read(source(PayPalSource.BalanceCheck.OFF, "EUR"), "EUR").details())
        .isEqualTo(new SourceDetails(0, 0, Balance.NOT_CHECKED, false));
  }

  @Test
  void rowsAfterTheLastRefreshAreLeftOutOfTheBalanceCheck() throws Exception {
    paypal.lastRefreshed("2026-11-26T00:00:00Z");
    paypal.balanceSince(Instant.MIN, "EUR", "100.00", "90.00", "10.00");
    paypal.balanceSince(Instant.parse("2026-11-25T00:00:00Z"), "EUR", "110.00", "1.00", "0.00");
    paypal.transaction("1XY12345AB678901C", "2026-11-20T10:00:00Z", "10.00", "EUR");
    paypal.transaction("2XY12345AB678901C", "2026-11-26T10:00:00Z", "99.00", "EUR");

    assertThat(read(source("EUR"), "EUR").details().balance()).isEqualTo(Balance.MATCHES);
  }

  @Test
  void aSearchRefreshedAfterTheBalancesLeavesTheBalancesInstantAsTheEnd() throws Exception {
    paypal.lastRefreshed("2026-11-27T08:30:00Z");
    paypal.balanceSince(Instant.MIN, "EUR", "100.00", "90.00", "10.00");
    paypal.balanceSince(Instant.parse("2026-11-25T00:00:00Z"), "EUR", "110.00", "1.00", "0.00");
    paypal.transaction("1XY12345AB678901C", "2026-11-20T10:00:00Z", "10.00", "EUR");
    paypal.transaction("2XY12345AB678901C", "2026-11-27T08:10:00Z", "99.00", "EUR");

    assertThat(read(source("EUR"), "EUR").details().balance()).isEqualTo(Balance.MATCHES);
  }

  @Test
  void withoutTheTimeOfTheLastRefreshTheBalanceIsNotChecked() throws Exception {
    paypal.withoutBalanceRefreshTime().balance("EUR", "0.00", "0.00", "0.00");

    assertThat(read(source("EUR"), "EUR").details().balance()).isEqualTo(Balance.NOT_CHECKED);
  }

  @Test
  void anExactDuplicateCountsOnceInTheBalanceCheck() throws Exception {
    paypal.balanceSince(Instant.MIN, "EUR", "0.00", "0.00", "0.00");
    paypal.balanceSince(Instant.parse("2026-11-25T00:00:00Z"), "EUR", "10.00", "1.00", "0.00");
    paypal.transaction("1XY12345AB678901C", "2026-11-20T10:00:00Z", "10.00", "EUR");
    paypal.transaction("1XY12345AB678901C", "2026-11-20T10:00:00Z", "10.00", "EUR");

    SourceEntries entries = read(source("EUR"), "EUR");

    assertThat(entries.transactions()).hasSize(2);
    assertThat(entries.details().balance()).isEqualTo(Balance.MATCHES);
  }

  @Test
  void twoDifferentRecordsUnderOneIdentifierLeaveTheBalanceUnchecked() throws Exception {
    paypal.balanceSince(Instant.MIN, "EUR", "0.00", "0.00", "0.00");
    paypal.balanceSince(Instant.parse("2026-11-25T00:00:00Z"), "EUR", "10.00", "1.00", "0.00");
    paypal.transaction("1XY12345AB678901C", "2026-11-20T10:00:00Z", "10.00", "EUR");
    paypal
        .transaction("1XY12345AB678901C", "2026-11-20T11:00:00Z", "10.00", "EUR")
        .info("transaction_subject", "another subject");
    paypal.transaction("2XY12345AB678901C", "2026-11-21T11:00:00Z", "1.00", "EUR").fee("-0.10");
    paypal.transaction("2XY12345AB678901C", "2026-11-21T12:00:00Z", "2.00", "EUR").fee("-0.10");

    PayPalSource source = source("EUR");
    assertThat(read(source, "EUR").details().balance()).isEqualTo(Balance.NOT_CHECKED);
  }

  @Test
  void aBalanceMissingAtEitherInstantLeavesTheCheckUndone() throws Exception {
    paypal.balanceSince(Instant.parse("2026-11-20T00:00:00Z"), "EUR", "10.00", "1.00", "0.00");
    paypal.balanceSince(Instant.MIN, "USD", "10.00", "1.00", "0.00");
    PayPalSource source = source("EUR", "GBP");

    assertThat(read(source, "EUR").details().balance()).isEqualTo(Balance.NOT_CHECKED);
    assertThat(source.transactions(account("GBP"), FROM).details().balance())
        .isEqualTo(Balance.NOT_CHECKED);
  }

  @Test
  void balancesThatCannotBeReadAtTheStartLeaveTheCheckUndoneAndDeliverAnyway() throws Exception {
    paypal.balance("EUR", "0.00", "0.00", "0.00");
    paypal
        .transaction("1XY12345AB678901C", "2026-11-20T10:00:00Z", "10.00", "EUR")
        .info("paypal_reference_id", null);
    PayPalSource source = source("EUR");
    source.accounts();
    paypal.beforePage(1, () -> paypal.rateLimitOnce(""));

    SourceEntries entries = source.transactions(account("EUR"), FROM);

    assertThat(entries.transactions()).hasSize(1);
    assertThat(entries.details().balance()).isEqualTo(Balance.NOT_CHECKED);
  }

  @Test
  void notesHowMuchOfALongRangeWasReadAndWhenItWasCutAtThreeYears() throws Exception {
    paypal.balance("EUR", "0.00", "0.00", "0.00");
    PayPalSource source = source("EUR");

    assertThat(source.notes()).isEmpty();
    source.accounts();
    assertThat(source.notes()).isEmpty();
    source.transactions(account("EUR"), LocalDate.of(2026, 11, 26));
    assertThat(source.notes()).isEmpty();
    source.accounts();
    source.transactions(account("EUR"), LocalDate.of(2026, 9, 1));
    assertThat(source.notes()).containsExactly("read 3 of 3 pieces of the range");
    source.accounts();
    source.transactions(account("EUR"), LocalDate.of(2020, 1, 1));
    assertThat(source.notes())
        .hasSize(2)
        .last()
        .asString()
        .startsWith("the range was cut to PayPal's history of three years and begins 2023-11-2");
  }

  @Test
  void aWindowThatBeginsNowReadsNothing() throws Exception {
    paypal.balance("EUR", "0.00", "0.00", "0.00");

    SourceEntries entries = read(source("EUR"), "EUR");
    PayPalSource source = source("EUR");
    source.accounts();
    SourceEntries future = source.transactions(account("EUR"), LocalDate.of(2026, 11, 28));

    assertThat(entries.transactions()).isEmpty();
    assertThat(future.transactions()).isEmpty();
    assertThat(future.details().balance()).isEqualTo(Balance.NOT_CHECKED);
  }

  @Test
  void theSettingIsReadByItsName() {
    assertThat(PayPalSource.BalanceCheck.parse("enforce"))
        .contains(PayPalSource.BalanceCheck.ENFORCE);
    assertThat(PayPalSource.BalanceCheck.parse("report"))
        .contains(PayPalSource.BalanceCheck.REPORT);
    assertThat(PayPalSource.BalanceCheck.parse("off")).contains(PayPalSource.BalanceCheck.OFF);
    assertThat(PayPalSource.BalanceCheck.parse("ENFORCE")).isEmpty();
    assertThat(PayPalSource.BalanceCheck.parse(null)).isEmpty();
    assertThat(PayPalSource.BalanceCheck.REPORT.value()).isEqualTo("report");
  }

  /** A record with nothing but what PayPal sends for every record: id, code, dates, amount. */
  private Row bare(String id, String initiated, String value, String event) {
    return paypal
        .transaction(id, initiated, value, "EUR")
        .event(event)
        .info("paypal_account_id", null)
        .info("paypal_reference_id", null)
        .info("paypal_reference_id_type", null)
        .info("transaction_subject", null)
        .info("transaction_note", null)
        .info("invoice_id", null)
        .info("custom_field", null)
        .payer("account_id", null)
        .payer("email_address", null)
        .payer("payer_name", null);
  }

  private static SourceTransaction ofType(List<SourceTransaction> rows, String type) {
    return rows.stream().filter(row -> row.type().equals(type)).findFirst().orElseThrow();
  }

  @Test
  void aPaymentTheAccountMadeNamesWhatWasBoughtWhileItsReferenceStaysPayPalsId() throws Exception {
    paypal.balance("EUR", "0.00", "0.00", "0.00");
    bare("1AB34567CD890123E", "2026-11-20T10:00:00Z", "-25.00", "T0003")
        .info("paypal_account_id", "SHOPID0000001")
        .info("paypal_reference_id", "B-1AB23456CD7890123")
        .info("paypal_reference_id_type", "PAP")
        .info("invoice_id", "4711-0815-42")
        .info("instrument_type", "PayPal")
        .info("instrument_sub_type", "PayPal Wallet")
        .payer("payer_name", Map.of("alternate_full_name", "Example Shop GmbH"))
        .payer("email_address", "shop@example.com")
        .items(
            List.of(
                Map.of(
                    "item_name",
                    "Example cable",
                    "item_quantity",
                    "2",
                    "item_description",
                    "USB cable, 2 m",
                    "invoice_number",
                    "4711-0815-42"),
                Map.of("item_quantity", "1", "item_name", "Example adapter")));

    SourceTransaction row = booked(read(source("EUR"), "EUR")).getFirst();

    assertThat(row.purpose())
        .isEqualTo(
            String.join(
                "\n",
                "Preapproved payment from a user for a recurring bill (debit, money out)",
                "Item: 2 x Example cable - USB cable, 2 m",
                "Item: Example adapter",
                "E-mail: shop@example.com",
                "Invoice: 4711-0815-42",
                "Instrument: PayPal / PayPal Wallet",
                "PayPal reference PAP B-1AB23456CD7890123",
                "PayPal 1AB34567CD890123E"));
    assertThat(row.reference()).isEqualTo("1AB34567CD890123E");
    assertThat(row.type()).isEqualTo("T0003");
    assertThat(row.counterpartyName()).isEqualTo("Example Shop GmbH");
    assertThat(row.counterpartyAccount()).isEqualTo("SHOPID0000001");
  }

  @Test
  void aBankDepositNamesItsBankReferenceAndThePaymentOfTheSameReadingItFunds() throws Exception {
    paypal.balance("EUR", "0.00", "0.00", "0.00");
    bare("1AB34567CD890123E", "2026-11-20T10:00:00Z", "-25.00", "T0003")
        .payer("payer_name", Map.of("alternate_full_name", "Example Shop GmbH"));
    bare("2AB34567CD890123E", "2026-11-20T10:00:01Z", "25.00", "T0300")
        .info("paypal_reference_id", "1AB34567CD890123E")
        .info("paypal_reference_id_type", "TXN")
        .info("bank_reference_id", "1234567890123")
        .items(List.of(Map.of("item_name", "Example cable", "item_quantity", "2")));
    bare("3AB34567CD890123E", "2026-11-20T10:00:02Z", "5.00", "T0200")
        .info("paypal_reference_id", "9AB34567CD890123E")
        .info("paypal_reference_id_type", "TXN");

    List<SourceTransaction> rows = booked(read(source("EUR"), "EUR"));

    assertThat(ofType(rows, "T0300").purpose())
        .isEqualTo(
            String.join(
                "\n",
                "Bank deposit to PayPal account (credit, money in)",
                "Bank reference: 1234567890123",
                "PayPal reference TXN 1AB34567CD890123E: Preapproved payment from a user for a"
                    + " recurring bill",
                "PayPal 2AB34567CD890123E"));
    assertThat(ofType(rows, "T0300").counterpartyName()).isEmpty();
    assertThat(ofType(rows, "T0200").purpose())
        .isEqualTo(
            "General currency conversion (credit, money in)\nPayPal reference TXN 9AB34567CD890123E\n"
                + "PayPal 3AB34567CD890123E");
  }

  @Test
  void aRowCarriesThePayPalBankReferenceAndTheTransactionItRelatesToInFieldsOfTheirOwn()
      throws Exception {
    paypal.balance("EUR", "0.00", "0.00", "0.00");
    bare("1AB34567CD890123E", "2026-11-20T10:00:00Z", "-25.00", "T0003");
    bare("2AB34567CD890123E", "2026-11-20T10:00:01Z", "25.00", "T0300")
        .info("paypal_reference_id", " 1AB34567CD890123E\n")
        .info("paypal_reference_id_type", "TXN")
        .info("bank_reference_id", "1234567890123")
        .fee("-0.35");
    bare("3AB34567CD890123E", "2026-11-20T10:00:02Z", "-25.00", "T0400")
        .info("bank_reference_id", " 9876543210 ");
    bare("4AB34567CD890123E", "2026-11-20T10:00:03Z", "5.00", "T0006")
        .info("paypal_reference_id", "O-1AB23456CD789012E")
        .info("paypal_reference_id_type", "ODR");
    bare("5AB34567CD890123E", "2026-11-20T10:00:04Z", "6.00", "T0006")
        .info("paypal_reference_id", "5AB34567CD890123E")
        .info("paypal_reference_id_type", "TXN");

    List<SourceTransaction> rows = booked(read(source("EUR"), "EUR"));

    assertThat(ofType(rows, "T0300").structured())
        .isEqualTo(StructuredData.payPal("T0300", "1234567890123", "1AB34567CD890123E"));
    assertThat(ofType(rows, "T0300-fee").structured())
        .isEqualTo(StructuredData.payPal("", "", "1AB34567CD890123E"));
    assertThat(ofType(rows, "T0400").structured())
        .isEqualTo(StructuredData.payPal("T0400", "9876543210", ""));
    assertThat(ofType(rows, "T0003").structured())
        .isEqualTo(StructuredData.payPal("T0003", "", ""));
    assertThat(rows.stream().filter(row -> row.type().equals("T0006")))
        .extracting(SourceTransaction::structured)
        .containsOnly(StructuredData.payPal("T0006", "", ""));
    assertThat(ofType(rows, "T0300").purpose())
        .contains("Bank reference: 1234567890123", "PayPal reference TXN 1AB34567CD890123E");
  }

  @Test
  void theEventCodeIsAlsoTheTransactionCodeOfTheGrossRowAndTheFeeRowCarriesNone() throws Exception {
    paypal.balance("EUR", "0.00", "0.00", "0.00");
    bare("1AB34567CD890123E", "2026-11-20T10:00:00Z", "119.00", "T0006").fee("-3.79");
    bare("2AB34567CD890123E", "2026-11-20T10:00:01Z", "0.42", "T1199");

    List<SourceTransaction> rows = booked(read(source("EUR"), "EUR"));

    assertThat(rows)
        .extracting(SourceTransaction::type, row -> row.structured().transactionCode())
        .containsExactly(
            org.assertj.core.groups.Tuple.tuple("T0006", "T0006"),
            org.assertj.core.groups.Tuple.tuple("T0006-fee", ""),
            org.assertj.core.groups.Tuple.tuple("T1199", "T1199"));
    assertThat(rows)
        .allSatisfy(row -> assertThat(row.structured().transactionCodeAddition()).isEmpty());
  }

  @Test
  void theCounterpartyIsPayPalsIdOfTheOtherAccountOtherwiseThePayerIdOtherwiseThePayersEmail()
      throws Exception {
    paypal.balance("EUR", "0.00", "0.00", "0.00");
    bare("1AB34567CD890123E", "2026-11-20T10:00:00Z", "-25.00", "T0003")
        .info("paypal_account_id", "SHOPID0000001")
        .payer("account_id", "PAYERID000001")
        .payer("email_address", "shop@example.com")
        .payer("payer_name", Map.of("alternate_full_name", "Example Shop GmbH"));
    bare("2AB34567CD890123E", "2026-11-20T10:00:01Z", "-26.00", "T0003")
        .payer("account_id", "PAYERID000002")
        .payer("email_address", "shop@example.com")
        .payer("payer_name", Map.of("alternate_full_name", "Example Shop GmbH"));
    bare("3AB34567CD890123E", "2026-11-20T10:00:02Z", "-27.00", "T0006")
        .payer("email_address", " Shop.Two@Example.com ")
        .payer("payer_name", Map.of("alternate_full_name", "Example Shop Two GmbH"));

    List<SourceTransaction> rows = booked(read(source("EUR"), "EUR"));

    assertThat(rows)
        .extracting(SourceTransaction::counterpartyAccount)
        .containsExactly("SHOPID0000001", "PAYERID000002", "Shop.Two@Example.com");
  }

  @Test
  void theEmailOfThePayerIsAssumedToBelongToTheCounterpartyOnlyOnARowThatNamesAPayer()
      throws Exception {
    paypal.balance("EUR", "0.00", "0.00", "0.00");
    bare("1AB34567CD890123E", "2026-11-20T10:00:00Z", "25.00", "T0300")
        .payer("email_address", "owner@example.com");
    bare("2AB34567CD890123E", "2026-11-20T10:00:01Z", "-25.00", "T0003")
        .payer("email_address", "shop@example.com")
        .payer("payer_name", Map.of("alternate_full_name", "Example Shop GmbH"))
        .fee("-0.35");

    List<SourceTransaction> rows = booked(read(source("EUR"), "EUR"));

    assertThat(rows)
        .extracting(SourceTransaction::type, SourceTransaction::counterpartyAccount)
        .containsExactly(
            org.assertj.core.groups.Tuple.tuple("T0300", ""),
            org.assertj.core.groups.Tuple.tuple("T0003", "shop@example.com"),
            org.assertj.core.groups.Tuple.tuple("T0003-fee", ""));
  }

  @Test
  void aPayPalIdThatIsTheMerchantsOwnIsAssumedToNameTheAccountItselfAndNamesNoCounterparty()
      throws Exception {
    paypal.balance("EUR", "0.00", "0.00", "0.00");
    bare("1AB34567CD890123E", "2026-11-20T10:00:00Z", "-25.00", "T0003")
        .payer("account_id", MERCHANT)
        .payer("email_address", "shop@example.com")
        .payer("payer_name", Map.of("alternate_full_name", "Example Shop GmbH"));
    bare("2AB34567CD890123E", "2026-11-20T10:00:01Z", "-26.00", "T0003")
        .info("paypal_account_id", MERCHANT.toLowerCase(java.util.Locale.ROOT))
        .payer("account_id", "PAYERID000002")
        .payer("payer_name", Map.of("alternate_full_name", "Example Shop GmbH"));

    List<SourceTransaction> rows = booked(read(source("EUR"), "EUR"));

    assertThat(rows).extracting(SourceTransaction::counterpartyAccount).containsExactly("", "");
  }

  @Test
  void aMalformedIdOrEmailOrOneLongerThanTheFieldNamesNoCounterpartyAndNothingInItsPlace()
      throws Exception {
    paypal.balance("EUR", "0.00", "0.00", "0.00");
    String[][] cases = {
      {"SHOP ID 0001", "shop@example.com"},
      {"SHOPID0000001SHOPID000000", "shop@example.com"},
      {"SHOP-ID-0001", "shop@example.com"},
      {null, "shop.example.com"},
      {null, "shop@-example.com"},
      {null, "shop @example.com"},
      {null, "shop@exam\nple.com"},
      {null, "a".repeat(129) + "@example.com"},
    };
    for (int i = 0; i < cases.length; i++) {
      bare((i + 1) + "AB34567CD890123E", "2026-11-20T10:00:0" + i + "Z", "-1.00", "T0003")
          .info("paypal_account_id", cases[i][0])
          .payer("email_address", cases[i][1])
          .payer("payer_name", Map.of("alternate_full_name", "Example Shop GmbH"));
    }

    List<SourceTransaction> rows = booked(read(source("EUR"), "EUR"));

    assertThat(rows).hasSize(cases.length);
    assertThat(rows).allSatisfy(row -> assertThat(row.counterpartyAccount()).isEmpty());
  }

  @Test
  void anEmailOfTheLongestLengthTheFieldHoldsIsTheCounterparty() throws Exception {
    paypal.balance("EUR", "0.00", "0.00", "0.00");
    String email = "a".repeat(128) + "@example.com";
    bare("1AB34567CD890123E", "2026-11-20T10:00:00Z", "-1.00", "T0003")
        .payer("email_address", email)
        .payer("payer_name", Map.of("alternate_full_name", "Example Shop GmbH"));

    assertThat(booked(read(source("EUR"), "EUR")).getFirst().counterpartyAccount())
        .hasSize(140)
        .isEqualTo(email);
  }

  @Test
  void moneyThatComesBackUnderTheDebitCardCodeIsADepositThatSaysSoWithoutClaimingWhy()
      throws Exception {
    paypal.balance("EUR", "0.00", "0.00", "0.00");
    bare("1AB34567CD890123E", "2026-11-20T10:00:00Z", "-8.65", "T0500");
    bare("2AB34567CD890123E", "2026-11-24T10:00:00Z", "8.69", "T0500")
        .info("paypal_reference_id", "9AB34567CD890123E")
        .info("paypal_reference_id_type", "TXN");

    List<SourceTransaction> rows = booked(read(source("EUR"), "EUR"));

    assertThat(rows)
        .extracting(
            SourceTransaction::type,
            SourceTransaction::amount,
            SourceTransaction::reference,
            SourceTransaction::purpose)
        .containsExactly(
            org.assertj.core.groups.Tuple.tuple(
                "T0500",
                new BigDecimal("-8.65"),
                "1AB34567CD890123E",
                "General PayPal debit card transaction (debit, money out)\n"
                    + "PayPal 1AB34567CD890123E"),
            org.assertj.core.groups.Tuple.tuple(
                "T0500",
                new BigDecimal("8.69"),
                "2AB34567CD890123E",
                "General PayPal debit card transaction (credit, money in)\n"
                    + "PayPal reference TXN 9AB34567CD890123E\nPayPal 2AB34567CD890123E"));
    assertThat(rows).noneSatisfy(row -> assertThat(row.purpose()).containsIgnoringCase("refund"));
  }

  @Test
  void aCashBackBonusWithNothingButItsCodeSaysWhatItIs() throws Exception {
    paypal.balance("EUR", "0.00", "0.00", "0.00");
    bare("1AB34567CD890123E", "2026-11-20T10:00:00Z", "0.42", "T0801")
        .info("instrument_type", "PayPal")
        .info("instrument_sub_type", "PayPal Wallet");

    SourceTransaction row = booked(read(source("EUR"), "EUR")).getFirst();

    assertThat(row.purpose())
        .isEqualTo(
            "Debit card cash back bonus (credit, money in)\nInstrument: PayPal / PayPal Wallet\n"
                + "PayPal 1AB34567CD890123E");
    assertThat(row.type()).isEqualTo("T0801");
    assertThat(row.reference()).isEqualTo("1AB34567CD890123E");
  }

  @Test
  void aReleasedHoldStaysNoRowWhileARefundNamesItsPaymentFromTheLookBackOrStandsAlone()
      throws Exception {
    paypal.balance("EUR", "0.00", "0.00", "0.00");
    bare("1AB34567CD890123E", "2026-11-20T10:00:00Z", "-30.00", "T1501")
        .status("P")
        .info("paypal_reference_id", "5AB34567CD890123E")
        .info("paypal_reference_id_type", "TXN");
    bare("2AB34567CD890123E", "2026-11-21T10:00:00Z", "30.00", "T1105")
        .info("paypal_reference_id", "1AB34567CD890123E")
        .info("paypal_reference_id_type", "TXN");
    bare("3AB34567CD890123E", "2026-11-01T10:00:00Z", "40.00", "T0006")
        .payer("payer_name", Map.of("full_name", "Erika Example"));
    bare("4AB34567CD890123E", "2026-11-22T10:00:00Z", "-40.00", "T1107")
        .info("paypal_reference_id", "3AB34567CD890123E")
        .info("paypal_reference_id_type", "TXN")
        .payer("payer_name", Map.of("full_name", "Erika Example"));
    bare("6AB34567CD890123E", "2026-11-23T10:00:00Z", "-5.00", "T1107")
        .info("paypal_reference_id", "7AB34567CD890123E")
        .info("paypal_reference_id_type", "TXN");

    SourceEntries entries = read(source("EUR"), "EUR");

    assertThat(booked(entries))
        .extracting(SourceTransaction::purpose)
        .containsExactly(
            "Payment refund (debit, money out)\nPayPal reference TXN 3AB34567CD890123E: Express Checkout payment,"
                + " Erika Example\nPayPal 4AB34567CD890123E",
            "Payment refund (debit, money out)\nPayPal reference TXN 7AB34567CD890123E\nPayPal 6AB34567CD890123E");
    assertThat(entries.details().holds()).isEqualTo(1);
    assertThat(entries.details().releases()).isEqualTo(1);
    assertThat(entries.unreadable()).isEmpty();
  }

  @Test
  void aCodeThatPayPalsPageDoesNotListIsDeliveredWithoutANameLine() throws Exception {
    paypal.balance("EUR", "0.00", "0.00", "0.00");
    bare("1AB34567CD890123E", "2026-11-20T10:00:00Z", "1.00", "T1199").fee("-0.10");

    List<SourceTransaction> rows = booked(read(source("EUR"), "EUR"));

    assertThat(rows)
        .extracting(SourceTransaction::type, SourceTransaction::purpose)
        .containsExactly(
            org.assertj.core.groups.Tuple.tuple("T1199", "PayPal 1AB34567CD890123E"),
            org.assertj.core.groups.Tuple.tuple("T1199-fee", "PayPal fee 1AB34567CD890123E"));
  }

  @Test
  void theIdentifierOfARowDependsOnNoTextSoRowsDeliveredBefore051AreRecognised() throws Exception {
    paypal.balance("EUR", "0.00", "0.00", "0.00");
    Row record =
        paypal
            .transaction("1AB34567CD890123E", "2026-11-20T10:00:00Z", "119.00", "EUR")
            .fee("-3.79")
            .info("bank_reference_id", "1234567890123")
            .info("sales_tax_amount", Map.of("currency_code", "EUR", "value", "19.00"))
            .items(List.of(Map.of("item_name", "Example mug", "item_quantity", "3")));
    AccountNumber key = PayPalSource.key(MERCHANT, "EUR");

    List<SourceTransaction> rich = booked(read(source("EUR"), "EUR"));
    record
        .info("transaction_subject", null)
        .info("transaction_note", null)
        .info("invoice_id", null)
        .info("custom_field", null)
        .info("bank_reference_id", null)
        .info("sales_tax_amount", null)
        .info("paypal_reference_id", null)
        .event("T9876")
        .part("cart_info", null)
        .payer("email_address", null)
        .payer("payer_name", null);
    List<SourceTransaction> bareRows = booked(read(source("EUR"), "EUR"));

    assertThat(rich.getFirst().purpose()).isNotEqualTo(bareRows.getFirst().purpose());
    for (List<SourceTransaction> rows : List.of(rich, bareRows)) {
      assertThat(
              rows.stream()
                  .map(row ->
                      com.encircle360.oss.bankbote.delivery.TransactionIds.transactionId(
                          key, row, 1))
                  .toList())
          .containsExactly(
              "b1-p-587057dd27568ab7edebbbb36c64f48f-1", "b1-p-602e97d7a39594ed46f70cfd2788f530-1");
    }
  }

  @Test
  void theIdentifierOfARowIsTheSameWhetherItsCounterpartyIsAnIdAnEmailOrNone() throws Exception {
    paypal.balance("EUR", "0.00", "0.00", "0.00");
    Row record =
        paypal
            .transaction("1AB34567CD890123E", "2026-11-20T10:00:00Z", "119.00", "EUR")
            .fee("-3.79")
            .info("bank_reference_id", "1234567890123")
            .info("sales_tax_amount", Map.of("currency_code", "EUR", "value", "19.00"))
            .items(List.of(Map.of("item_name", "Example mug", "item_quantity", "3")));
    AccountNumber key = PayPalSource.key(MERCHANT, "EUR");

    List<SourceTransaction> byId = booked(read(source("EUR"), "EUR"));
    record.info("paypal_account_id", null).payer("account_id", null);
    List<SourceTransaction> byEmail = booked(read(source("EUR"), "EUR"));
    record.payer("email_address", null);
    List<SourceTransaction> none = booked(read(source("EUR"), "EUR"));

    assertThat(byId.getFirst().counterpartyAccount()).isEqualTo("PAYERD890123E");
    assertThat(byEmail.getFirst().counterpartyAccount())
        .isEqualTo("buyer-1ab34567cd890123e@example.com");
    assertThat(none.getFirst().counterpartyAccount()).isEmpty();
    for (List<SourceTransaction> rows : List.of(byId, byEmail, none)) {
      assertThat(
              rows.stream()
                  .map(row ->
                      com.encircle360.oss.bankbote.delivery.TransactionIds.transactionId(
                          key, row, 1))
                  .toList())
          .containsExactly(
              "b1-p-587057dd27568ab7edebbbb36c64f48f-1", "b1-p-602e97d7a39594ed46f70cfd2788f530-1");
    }
  }

  @Test
  void showsNothingOfTheMerchantButItsMask() {
    assertThat(source("EUR").toString()).isEqualTo("PayPalSource[merchant=AB…MN]");
  }
}
