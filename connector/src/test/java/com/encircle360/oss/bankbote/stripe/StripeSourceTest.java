package com.encircle360.oss.bankbote.stripe;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import com.encircle360.oss.bankbote.account.AccountNumber;
import com.encircle360.oss.bankbote.account.Iban;
import com.encircle360.oss.bankbote.secret.Secret;
import com.encircle360.oss.bankbote.source.SourceAccount;
import com.encircle360.oss.bankbote.source.SourceDetails.Balance;
import com.encircle360.oss.bankbote.source.SourceEntries;
import com.encircle360.oss.bankbote.source.SourceException;
import com.encircle360.oss.bankbote.source.SourceIdentity;
import com.encircle360.oss.bankbote.source.SourceTransaction;
import com.encircle360.oss.bankbote.testing.FakeHttpServer.Request;
import com.encircle360.oss.bankbote.testing.FakeStripe;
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
 * A Stripe account as a source, against the stand-in Stripe: accounts per currency, rows per
 * balance transaction, one reading per run, and what the source says it left out.
 */
class StripeSourceTest {

  private static final String ACCOUNT = FakeStripe.ACCOUNT;
  private static final String KEY = "rk_example_key_Zq81Kx42";
  private static final Instant NOW = Instant.parse("2026-12-15T09:00:00Z");
  private static final ZoneId BERLIN = ZoneId.of("Europe/Berlin");
  private static final LocalDate FROM = LocalDate.of(2026, 12, 1);
  private static final Clock CLOCK = Clock.fixed(NOW, BERLIN);
  private static final String LIST = "/v1/balance_transactions";

  @TempDir Path dir;
  private FakeStripe stripe;

  @BeforeEach
  void start() {
    stripe = new FakeStripe(dir, KEY);
  }

  @AfterEach
  void stop() {
    stripe.close();
  }

  private StripeSource source(boolean details, String... currencies) {
    Secret key;
    try {
      key = Secret.fromFile(Files.writeString(dir.resolve("key"), KEY + "\n"));
    } catch (IOException e) {
      throw new UncheckedIOException(e);
    }
    StripeClient client =
        new StripeClient(
            ACCOUNT,
            stripe.server().uri(),
            key,
            TlsContexts.trustingAuthorities(stripe.certificate()),
            Duration.ofSeconds(5),
            Duration.ofSeconds(5),
            Duration.ZERO,
            details);
    return new StripeSource(client, ACCOUNT, Set.of(currencies), BERLIN, CLOCK);
  }

  private static Instant at(String text) {
    return Instant.parse(text);
  }

  private static SourceAccount account(List<SourceAccount> accounts, String currency) {
    return accounts.stream()
        .filter(account -> account.currency().equals(currency))
        .findFirst()
        .orElseThrow();
  }

  private List<Request> requests(String path) {
    return stripe.server().requests().stream()
        .filter(request -> request.uri().getPath().equals(path))
        .toList();
  }

  @Test
  void theAccountsAreTheRoutedCurrenciesUnderTheKeyOfTheAccount() throws Exception {
    StripeSource source = source(false, "USD", "EUR");

    List<SourceAccount> accounts = source.accounts();

    assertThat(accounts)
        .extracting(SourceAccount::id, SourceAccount::currency, a -> a.key().orElseThrow().value())
        .containsExactly(
            org.assertj.core.groups.Tuple.tuple("EUR", "EUR", "STRIPE:1AB2CD3EF4GH5JK6:EUR"),
            org.assertj.core.groups.Tuple.tuple("USD", "USD", "STRIPE:1AB2CD3EF4GH5JK6:USD"));
    assertThat(StripeSource.key(ACCOUNT, "EUR"))
        .isEqualTo(AccountNumber.parse("STRIPE:1AB2CD3EF4GH5JK6:EUR"));
    assertThat(StripeSource.key(ACCOUNT, "EUR").masked()).isEqualTo("STRIPE:1A…K6:EUR");
    assertThat(requests("/v1/account")).hasSize(1);
    assertThat(requests(LIST)).isEmpty();
    assertThat(source.notes()).isEmpty();
    assertThat(source).hasToString("StripeSource[account=1A…k6]");
  }

  @Test
  void mayHoldOnlyTheAccountNumbersOfItsOwnAccount() {
    StripeSource source = source(false, "EUR");

    assertThat(source.mayHold(AccountNumber.parse("STRIPE:1AB2CD3EF4GH5JK6:EUR"))).isTrue();
    assertThat(source.mayHold(AccountNumber.parse("STRIPE:1AB2CD3EF4GH5JK6:GBP"))).isTrue();
    assertThat(source.mayHold(AccountNumber.parse("STRIPE:1AB2CD3EF4GH5JK67:EUR"))).isFalse();
    assertThat(source.mayHold(AccountNumber.parse("PAYPAL:AB2CDEFGH3JMN:EUR"))).isFalse();
    assertThat(source.mayHold(Iban.parse("DE17123456780000000001"))).isFalse();
  }

  @Test
  void aRunFailsClosedWhenTheKeyBelongsToAnotherAccount() {
    stripe.accountId("acct_9Zy8Xw7Vu6Ts5Rq4");
    StripeSource source = source(false, "EUR");

    assertThatThrownBy(source::accounts)
        .isInstanceOf(SourceException.class)
        .hasMessage(
            "Stripe for account 1A…k6 answered for another account than the configured one;"
                + " the API key belongs to another Stripe account");
    assertThatThrownBy(
            () -> source.transactions(SourceAccount.withNumber("EUR", null, "EUR"), FROM))
        .isInstanceOf(SourceException.class);
    assertThat(requests(LIST)).isEmpty();
    assertThat(source.notes()).isEmpty();
  }

  @Test
  void aRunFailsClosedWhenTheKeyIsOfAnotherModeAndReadsNoTransactions() {
    stripe.livemode(false);
    stripe.transaction("txn_1", at("2026-12-02T10:00:00Z"), 1000, 0, "eur");
    StripeSource source = source(false, "EUR");

    assertThatThrownBy(source::accounts)
        .isInstanceOf(SourceException.class)
        .hasMessage(
            "Stripe for account 1A…k6 answered in test mode, while the configuration expects live"
                + " mode; the API key is one of test mode or of a sandbox");
    assertThatThrownBy(
            () -> source.transactions(SourceAccount.withNumber("EUR", null, "EUR"), FROM))
        .isInstanceOf(SourceException.class);
    assertThat(requests("/v1/balance")).hasSize(2);
    assertThat(requests(LIST)).isEmpty();
    assertThat(source.notes()).isEmpty();
  }

  @Test
  void aBalanceTransactionBecomesAGrossRowAndAFeeRowThatTogetherAreItsNet() throws Exception {
    stripe
        .transaction("txn_1Charge", at("2026-12-02T23:30:00Z"), 11900, 379, "eur")
        .set("description", "Example subscription")
        .feeDetail(379, "stripe_fee", "Stripe processing fees")
        .source("ch_3Example", Map.of("object", "charge"));
    StripeSource source = source(false, "EUR");

    SourceEntries entries = source.transactions(account(source.accounts(), "EUR"), FROM);

    assertThat(entries.unreadable()).isEmpty();
    assertThat(entries.transactions()).hasSize(2);
    SourceTransaction gross = entries.transactions().get(0);
    SourceTransaction fee = entries.transactions().get(1);
    assertThat(gross.id()).isEqualTo("1");
    assertThat(gross.bookingDate()).isEqualTo(LocalDate.of(2026, 12, 3));
    assertThat(gross.valueDate()).isNull();
    assertThat(gross.amount()).isEqualByComparingTo("119.00");
    assertThat(gross.pending()).isFalse();
    assertThat(gross.type()).isEqualTo("charge");
    assertThat(gross.reference()).isEqualTo("txn_1Charge");
    assertThat(gross.bankId()).isEmpty();
    assertThat(gross.counterpartyName()).isEmpty();
    assertThat(gross.counterpartyAccount()).isEmpty();
    assertThat(gross.identity())
        .isEqualTo(new SourceIdentity(LocalDate.of(2026, 12, 2), "txn_1Charge", "m"));
    assertThat(gross.purpose())
        .isEqualTo(
            String.join(
                "\n",
                "Example subscription",
                "Category: charge",
                "Available: 2026-12-05",
                "Source: ch_3Example",
                "Stripe txn_1Charge"));
    assertThat(fee.id()).isEqualTo("1f");
    assertThat(fee.bookingDate()).isEqualTo(LocalDate.of(2026, 12, 3));
    assertThat(fee.amount()).isEqualByComparingTo("-3.79");
    assertThat(fee.type()).isEqualTo("charge-fee");
    assertThat(fee.reference()).isEqualTo("txn_1Charge");
    assertThat(fee.counterpartyName()).isEmpty();
    assertThat(fee.identity())
        .isEqualTo(new SourceIdentity(LocalDate.of(2026, 12, 2), "txn_1Charge", "f"));
    assertThat(fee.purpose())
        .isEqualTo(
            "Fee stripe_fee: 3.79 EUR - Stripe processing fees\nSource: ch_3Example\n"
                + "Stripe fee txn_1Charge");
    assertThat(gross.amount().add(fee.amount())).isEqualByComparingTo(new BigDecimal("115.21"));
    assertThat(entries.details().balance()).isEqualTo(Balance.NOT_CHECKED);
    assertThat(entries.details().balanceEnforced()).isFalse();
    assertThat(entries.details().failsTheRun()).isFalse();
    assertThat(entries.details().denied()).isZero();
    assertThat(entries.details().outsideWindow()).isZero();
  }

  @Test
  void everyKindOfBalanceTransactionIsDeliveredPendingOnesToo() throws Exception {
    stripe
        .transaction("txn_1", at("2026-12-02T10:00:00Z"), 5000, 175, "eur")
        .set("status", "pending");
    stripe
        .transaction("txn_2", at("2026-12-03T10:00:00Z"), -5000, 0, "eur")
        .type("refund", "refund");
    stripe
        .transaction("txn_3", at("2026-12-04T10:00:00Z"), -11900, 2000, "eur")
        .type("adjustment", "dispute");
    stripe
        .transaction("txn_4", at("2026-12-05T10:00:00Z"), -4825, 0, "eur")
        .type("payout", "payout")
        .set("description", "STRIPE PAYOUT");
    stripe
        .transaction("txn_5", at("2026-12-06T10:00:00Z"), 4825, 0, "eur")
        .type("payout_failure", "payout_reversal");
    stripe
        .transaction("txn_6", at("2026-12-07T10:00:00Z"), -200, 0, "eur")
        .type("stripe_fee", "fee");
    StripeSource source = source(false, "EUR");

    SourceEntries entries = source.transactions(account(source.accounts(), "EUR"), FROM);

    assertThat(entries.transactions())
        .extracting(
            SourceTransaction::type, t -> t.amount().toPlainString(), SourceTransaction::pending)
        .containsExactlyInAnyOrder(
            org.assertj.core.groups.Tuple.tuple("charge", "50.00", false),
            org.assertj.core.groups.Tuple.tuple("charge-fee", "-1.75", false),
            org.assertj.core.groups.Tuple.tuple("refund", "-50.00", false),
            org.assertj.core.groups.Tuple.tuple("adjustment", "-119.00", false),
            org.assertj.core.groups.Tuple.tuple("adjustment-fee", "-20.00", false),
            org.assertj.core.groups.Tuple.tuple("payout", "-48.25", false),
            org.assertj.core.groups.Tuple.tuple("payout_failure", "48.25", false),
            org.assertj.core.groups.Tuple.tuple("stripe_fee", "-2.00", false));
  }

  @Test
  void withTheObjectsARowNamesItsCustomerAndAPayoutItsArrival() throws Exception {
    stripe
        .transaction("txn_1", at("2026-12-02T10:00:00Z"), 11900, 379, "eur")
        .set("description", "Subscription creation")
        .set("exchange_rate", 1.0842)
        .source(
            "ch_3Example",
            Map.of(
                "object", "charge",
                "description", "Subscription creation",
                "billing_details", Map.of("name", "Erika Example", "email", "erika@example.com"),
                "customer", "cus_Example0000001",
                "payment_intent", "pi_3Example",
                "receipt_number", "1234-5678",
                "calculated_statement_descriptor", "EXAMPLE SHOP"));
    stripe
        .transaction("txn_2", at("2026-12-05T10:00:00Z"), -11521, 0, "eur")
        .type("payout", "payout")
        .set("description", "STRIPE PAYOUT")
        .set("available_on", null)
        .source(
            "po_1Example",
            Map.of(
                "object",
                "payout",
                "arrival_date",
                at("2026-12-07T00:00:00Z").getEpochSecond(),
                "statement_descriptor",
                "EXAMPLE PAYOUT",
                "trace_id",
                Map.of("status", "supported", "value", "TRACE0001")));
    StripeSource source = source(true, "EUR");

    SourceEntries entries = source.transactions(account(source.accounts(), "EUR"), FROM);

    SourceTransaction payout = entries.transactions().get(0);
    SourceTransaction charge = entries.transactions().get(1);
    SourceTransaction fee = entries.transactions().get(2);
    assertThat(charge.counterpartyName()).isEqualTo("Erika Example");
    assertThat(charge.counterpartyAccount()).isEqualTo("cus_Example0000001");
    assertThat(charge.purpose())
        .isEqualTo(
            String.join(
                "\n",
                "Subscription creation",
                "E-mail: erika@example.com",
                "Customer: cus_Example0000001",
                "Receipt: 1234-5678",
                "Payment intent: pi_3Example",
                "Statement descriptor: EXAMPLE SHOP",
                "Category: charge",
                "Exchange rate: 1.0842",
                "Available: 2026-12-04",
                "Source: ch_3Example",
                "Stripe txn_1"));
    assertThat(fee.purpose()).isEqualTo("Source: ch_3Example\nStripe fee txn_1");
    assertThat(fee.counterpartyName()).isEmpty();
    assertThat(fee.counterpartyAccount()).isEmpty();
    assertThat(payout.purpose())
        .isEqualTo(
            String.join(
                "\n",
                "STRIPE PAYOUT",
                "Statement descriptor: EXAMPLE PAYOUT",
                "Arrival: 2026-12-07",
                "Trace id: TRACE0001",
                "Category: payout",
                "Source: po_1Example",
                "Stripe txn_2"));
  }

  @Test
  void theIdentifierOfARowDependsOnNoTextSoObjectsChangeNothing() throws Exception {
    stripe
        .transaction("txn_1", at("2026-12-02T10:00:00Z"), 11900, 379, "eur")
        .source("ch_3Example", Map.of("object", "charge", "description", "Example order"));
    StripeSource plain = source(false, "EUR");
    StripeSource detailed = source(true, "EUR");

    List<SourceTransaction> without =
        plain.transactions(account(plain.accounts(), "EUR"), FROM).transactions();
    List<SourceTransaction> with =
        detailed.transactions(account(detailed.accounts(), "EUR"), FROM).transactions();

    assertThat(with)
        .extracting(SourceTransaction::identity)
        .isEqualTo(without.stream().map(SourceTransaction::identity).toList());
    assertThat(with)
        .extracting(SourceTransaction::amount)
        .isEqualTo(without.stream().map(SourceTransaction::amount).toList());
    assertThat(with.getFirst().purpose()).isNotEqualTo(without.getFirst().purpose());
  }

  @Test
  void oneReadingServesEveryCurrencyOfARunAndTheNextRunReadsAgain() throws Exception {
    stripe.transaction("txn_1", at("2026-12-02T10:00:00Z"), 1000, 59, "eur");
    stripe.transaction("txn_2", at("2026-12-03T10:00:00Z"), 2000, 88, "usd");
    stripe.transaction("txn_3", at("2026-12-04T10:00:00Z"), 3000, 0, "gbp");
    stripe.transaction("txn_4", at("2026-12-04T11:00:00Z"), 400, 0, "chf");
    stripe
        .transaction("txn_5", at("2026-12-04T12:00:00Z"), 500, 0, "eur")
        .set("balance_type", "issuing");
    stripe.transaction("txn_6", at("2026-12-04T13:00:00Z"), 600, 0, "eur").set("net", 1);
    StripeSource source = source(false, "EUR", "USD");

    List<SourceAccount> accounts = source.accounts();
    SourceEntries eur = source.transactions(account(accounts, "EUR"), FROM);
    SourceEntries usd = source.transactions(account(accounts, "USD"), FROM);

    assertThat(eur.transactions()).extracting(SourceTransaction::id).containsExactly("4", "4f");
    assertThat(usd.transactions()).extracting(SourceTransaction::id).containsExactly("3", "3f");
    assertThat(eur.unreadable())
        .containsExactly(new SourceEntries.Unreadable("", "net is not amount minus fee"));
    assertThat(usd.unreadable()).isEqualTo(eur.unreadable());
    assertThat(requests(LIST)).hasSize(1);
    assertThat(requests(LIST).getFirst().uri().getQuery())
        .isEqualTo(
            "limit=100&created[gte]="
                + at("2026-11-30T23:00:00Z").getEpochSecond()
                + "&created[lt]="
                + NOW.getEpochSecond());
    assertThat(source.notes())
        .containsExactly(
            "1 record(s) of another balance than the payments balance are not delivered",
            "records in CHF, GBP have no account in bankbote.accounts and are not delivered");

    source.transactions(account(accounts, "EUR"), FROM.plusDays(1));
    assertThat(requests(LIST)).hasSize(2);
    source.accounts();
    assertThat(source.notes()).isEmpty();
    source.transactions(account(accounts, "EUR"), FROM.plusDays(1));
    assertThat(requests(LIST)).hasSize(3);
    assertThat(requests("/v1/account")).hasSize(2);
  }

  @Test
  void aFailedReadingFailsEveryCurrencyOfTheRunWithoutAskingStripeAgain() throws Exception {
    stripe.override(LIST, request -> FakeStripe.error(500, "api_error", null));
    StripeSource source = source(false, "EUR", "USD");
    List<SourceAccount> accounts = source.accounts();

    for (String currency : List.of("EUR", "USD")) {
      assertThatThrownBy(() -> source.transactions(account(accounts, currency), FROM))
          .isInstanceOf(SourceException.class)
          .hasMessage(
              "Stripe for account 1A…k6 answered HTTP 500 api_error to v1/balance_transactions,"
                  + " request req_Example123");
    }
    assertThat(requests(LIST)).hasSize(1);
    assertThat(source.notes()).isEmpty();
  }

  @Test
  void transactionsWithoutARunBeginOneAndAWindowInTheFutureAsksForNothing() throws Exception {
    stripe.transaction("txn_1", at("2026-12-02T10:00:00Z"), 1000, 0, "eur");
    StripeSource source = source(false, "EUR");
    SourceAccount account =
        SourceAccount.withNumber("EUR", StripeSource.key(ACCOUNT, "EUR"), "EUR");

    SourceEntries future = source.transactions(account, LocalDate.of(2026, 12, 16));

    assertThat(requests("/v1/account")).hasSize(1);
    assertThat(requests(LIST)).isEmpty();
    assertThat(future.transactions()).isEmpty();
    assertThat(source.notes()).isEmpty();
    assertThat(source.transactions(account, FROM).transactions()).hasSize(1);
  }
}
