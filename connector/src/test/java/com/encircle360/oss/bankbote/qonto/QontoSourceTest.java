package com.encircle360.oss.bankbote.qonto;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import com.encircle360.oss.bankbote.account.AccountNumber;
import com.encircle360.oss.bankbote.account.Iban;
import com.encircle360.oss.bankbote.qonto.QontoSource.BalanceCheck;
import com.encircle360.oss.bankbote.secret.Secret;
import com.encircle360.oss.bankbote.source.SourceAccount;
import com.encircle360.oss.bankbote.source.SourceDetails;
import com.encircle360.oss.bankbote.source.SourceEntries;
import com.encircle360.oss.bankbote.source.SourceEntries.Unreadable;
import com.encircle360.oss.bankbote.source.SourceException;
import com.encircle360.oss.bankbote.source.SourceIdentity;
import com.encircle360.oss.bankbote.source.SourceTransaction;
import com.encircle360.oss.bankbote.source.StructuredData;
import com.encircle360.oss.bankbote.testing.FakeHttpServer.Request;
import com.encircle360.oss.bankbote.testing.FakeHttpServer.Response;
import com.encircle360.oss.bankbote.testing.FakeQonto;
import com.encircle360.oss.bankbote.testing.FakeQonto.Row;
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
import java.util.Set;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

/**
 * One Qonto organization as a source, against the stand-in Qonto. What only a real account can
 * settle is an assumption named in the test that relies on it and listed in {@code docs/qonto.md}.
 */
class QontoSourceTest {

  private static final String LOGIN = "example-gmbh-1234";
  private static final String SECRET_KEY = "test-secret-key-Kx42";
  private static final String A1 = "DE17123456780000000001";
  private static final String A2 = "DE87123456780000000002";
  private static final String ACCOUNT_1 = "018f71db-c635-78b5-b90a-ea05de98c2bf";
  private static final String ACCOUNT_2 = "27e7e433-453c-4c32-bd3f-6802ae05940e";
  private static final String ACCOUNT_3 = "6dadba1e-a3a9-40eb-ba99-64532dbe56bc";
  private static final String T1 = "df346899-3595-421a-8b26-000000000001";
  private static final String T2 = "df346899-3595-421a-8b26-000000000002";
  private static final String T3 = "df346899-3595-421a-8b26-000000000003";
  private static final String T4 = "df346899-3595-421a-8b26-000000000004";
  private static final ZoneId BERLIN = ZoneId.of("Europe/Berlin");
  private static final Clock CLOCK = Clock.fixed(Instant.parse("2026-11-27T09:00:00Z"), BERLIN);
  private static final LocalDate FROM = LocalDate.of(2026, 11, 13);

  @TempDir Path dir;
  private FakeQonto qonto;
  private QontoSource source;

  @BeforeEach
  void start() {
    qonto = new FakeQonto(dir, LOGIN, SECRET_KEY);
    source = source(SECRET_KEY, CLOCK);
  }

  @AfterEach
  void stop() {
    qonto.close();
  }

  private Secret secret(String name, String value) {
    try {
      return Secret.fromFile(Files.writeString(dir.resolve(name), value + "\n"));
    } catch (IOException e) {
      throw new UncheckedIOException(e);
    }
  }

  private QontoSource source(String secretKey, Clock clock) {
    return source(secretKey, clock, BalanceCheck.ENFORCE);
  }

  private QontoSource source(String secretKey, Clock clock, BalanceCheck check) {
    QontoClient client =
        new QontoClient(
            "company-a",
            qonto.server().uri(),
            secret("login", LOGIN),
            secret("secret-key-" + secretKey.hashCode(), secretKey),
            TlsContexts.trustingAuthorities(qonto.certificate()),
            Duration.ofSeconds(5),
            Duration.ofSeconds(5),
            Duration.ZERO);
    return new QontoSource(client, BERLIN, clock, Set.of(Iban.parse(A1)), check);
  }

  private List<Request> searches() {
    return qonto.server().requests().stream()
        .filter(request -> request.uri().getPath().equals("/v2/transactions"))
        .toList();
  }

  /** The entries of the first account after a fresh listing. */
  private SourceEntries read() throws SourceException {
    return source.transactions(source.accounts().getFirst(), FROM);
  }

  private static List<SourceTransaction> booked(SourceEntries entries) {
    return entries.transactions().stream().filter(t -> !t.pending()).toList();
  }

  @Test
  void listsTheBankAccountsOfTheOrganizationByTheirIbanAndNeverByQontosId() throws Exception {
    qonto.account(ACCOUNT_1, A1);
    qonto.account(ACCOUNT_2, "DE87 1234 5678 0000 0000 02");

    List<SourceAccount> accounts = source.accounts();

    assertThat(accounts)
        .containsExactly(
            new SourceAccount("1", A1, "EUR"),
            new SourceAccount("2", "DE87 1234 5678 0000 0000 02", "EUR"));
    assertThat(accounts.get(1).key()).contains(Iban.parse(A2));
    assertThat(accounts.toString()).doesNotContain(ACCOUNT_1, ACCOUNT_2, A1);
    assertThat(source.notes()).isEmpty();
    assertThat(source).hasToString("QontoSource[organization=company-a]");
  }

  @Test
  void aClosedAccountIsListedLikeAnActiveOneSoThatItsLastTransactionsAreNotLost() throws Exception {
    qonto.account(ACCOUNT_1, A1).field("status", "closed");
    qonto.transaction(ACCOUNT_1, T1, "2026-11-20T10:00:00Z", 1000, "credit");

    assertThat(booked(read())).hasSize(1);
  }

  @Test
  void aClosedAccountThatTheConfigurationDoesNotGiveTheOrganizationIsLeftOutAndCounted()
      throws Exception {
    qonto.account(ACCOUNT_1, A1).field("status", "closed");
    qonto.account(ACCOUNT_2, A2).field("status", "closed");
    qonto.account(ACCOUNT_3, "DEXXXXXXXXXXXXXXXXXXXX").field("status", "closed");
    qonto.transaction(ACCOUNT_2, T1, "2026-11-20T10:00:00Z", 1000, "credit");

    List<SourceAccount> accounts = source.accounts();

    assertThat(accounts).containsExactly(new SourceAccount("1", A1, "EUR"));
    assertThat(source.notes())
        .containsExactly("2 closed account(s) that bankbote.accounts does not name are not read");
    qonto.account("9b2f5a8e-58a0-4d4c-9d7b-3c0f1f1e7a11", A2).without("status");
    qonto.account("0c9a3d57-0f5e-4f3b-8a53-6f1d2b9c4e22", A2).field("status", "frozen");
    assertThat(source.accounts()).hasSize(3);
  }

  @Test
  void anAccountWhoseIbanQontoMasksHasNoKeyAndIsNamedInANote() throws Exception {
    qonto.account(ACCOUNT_1, "DEXXXXXXXXXXXXXXXXXXXX").field("account_number", "XXXXXXXXXXX");
    qonto.account(ACCOUNT_2, A2);

    List<SourceAccount> accounts = source.accounts();

    assertThat(accounts).hasSize(2);
    assertThat(accounts.getFirst().key()).isEmpty();
    assertThat(accounts.get(1).key()).contains(Iban.parse(A2));
    assertThat(source.notes())
        .containsExactly(
            "1 account(s) have no valid IBAN and are not delivered; Qonto masks the IBAN until the"
                + " organization is verified");
  }

  @Test
  void anExternalAccountThatQontoListsUnaskedIsLeftOutAndNamedInANote() throws Exception {
    qonto.answerOnce(
        Response.json(
            200,
            "{\"organization\":{\"bank_accounts\":[{\"id\":\""
                + ACCOUNT_3
                + "\",\"iban\":\""
                + A2
                + "\",\"currency\":\"EUR\",\"is_external_account\":true},{\"id\":\""
                + ACCOUNT_1
                + "\",\"iban\":\""
                + A1
                + "\",\"currency\":\"EUR\",\"is_external_account\":false}]}}"));

    List<SourceAccount> accounts = source.accounts();

    assertThat(accounts).containsExactly(new SourceAccount("2", A1, "EUR"));
    assertThat(source.notes()).containsExactly("1 external account(s) are not read");
    qonto.account(ACCOUNT_1, A1);
    source.accounts();
    assertThat(source.notes()).isEmpty();
  }

  @Test
  void mayHoldExactlyTheAccountsTheConfigurationGivesTheOrganization() {
    assertThat(source.mayHold(Iban.parse(A1))).isTrue();
    assertThat(source.mayHold(Iban.parse("de17 1234 5678 0000 0000 01"))).isTrue();
    assertThat(source.mayHold(Iban.parse(A2))).isFalse();
    assertThat(source.mayHold(AccountNumber.parse("PAYPAL:AB2CDEFGH3JMN:EUR"))).isFalse();
  }

  @Test
  void anOrganizationThatRefusesItsKeyFailsWithItsNameAndTheStatusOnly() {
    qonto.account(ACCOUNT_1, A1);
    QontoSource refused = source("another-secret-key", CLOCK);

    assertThatThrownBy(refused::accounts)
        .isInstanceOf(SourceException.class)
        .hasMessage("Qonto for organization company-a refused the login and secret key (HTTP 401)");
    assertThat(refused.notes()).isEmpty();
    assertThatThrownBy(() -> refused.transactions(new SourceAccount("1", A1, "EUR"), FROM))
        .isInstanceOf(SourceException.class)
        .hasMessage("Qonto organization company-a listed no account 1 in this run");
  }

  @Test
  void aCompletedTransactionBecomesARowThatIdentifiesItselfByQontosIdAndTheDayItWasCreated()
      throws Exception {
    qonto.account(ACCOUNT_1, A1);
    qonto
        .transaction(ACCOUNT_1, T1, "2026-11-20T23:30:00Z", 123456, "credit")
        .time("created_at", "2026-11-19T23:30:00.418Z");

    SourceEntries entries = read();

    assertThat(entries.unreadable()).isEmpty();
    assertThat(entries.transactions())
        .containsExactly(
            new SourceTransaction(
                "1",
                LocalDate.of(2026, 11, 21),
                null,
                new BigDecimal("1234.56"),
                false,
                "Example invoice 0001\nExample note 0001\nincome",
                "Example Customer 0001",
                "DE60123456780000000003",
                "income",
                "example-gmbh-1234-0001",
                "",
                new SourceIdentity(LocalDate.of(2026, 11, 19), T1, "m"),
                StructuredData.NONE));
    assertThat(entries.transactions().toString()).doesNotContain(T1, "Example", "1234");
    assertThat(entries.details())
        .isEqualTo(new SourceDetails(0, 0, SourceDetails.Balance.NOT_CHECKED, true));
  }

  @Test
  void aDebitIsNegativeAndItsCounterpartyComesFromTheTransfer() throws Exception {
    qonto.account(ACCOUNT_1, A1);
    qonto
        .transaction(ACCOUNT_1, T1, "2026-11-20T10:00:00Z", 43, "debit")
        .counterparty("transfer", "DE33123456780000000004", "IBAN");

    SourceTransaction transaction = read().transactions().getFirst();

    assertThat(transaction.amount()).isEqualTo(new BigDecimal("-0.43"));
    assertThat(transaction.counterpartyAccount()).isEqualTo("DE33123456780000000004");
    assertThat(transaction.type()).isEqualTo("transfer");
  }

  @Test
  void readsFromTheStartOfTheLocalDayOfTheWindowUntilNowInBothLists() throws Exception {
    qonto.account(ACCOUNT_1, A1);
    qonto.transaction(ACCOUNT_1, T1, "2026-11-12T22:59:59.999Z", 100, "credit");
    qonto.transaction(ACCOUNT_1, T2, "2026-11-12T23:00:00Z", 200, "credit");

    SourceEntries entries = read();

    assertThat(booked(entries))
        .extracting(SourceTransaction::bookingDate, SourceTransaction::amount)
        .containsExactly(
            org.assertj.core.groups.Tuple.tuple(
                LocalDate.of(2026, 11, 13), new BigDecimal("2.00")));
    assertThat(entries.details().outsideWindow()).isEqualTo(1);
    assertThat(searches()).hasSize(2);
    assertThat(searches().get(0).uri().getRawQuery())
        .contains("bank_account_id=" + ACCOUNT_1)
        .contains("settled_at_from=2026-11-12T22:59:59Z&settled_at_to=2026-11-27T09:00:01Z");
    assertThat(searches().get(1).uri().getRawQuery())
        .contains("updated_at_from=2026-11-12T22:59:59Z&updated_at_to=2026-11-27T09:00:01Z");
  }

  @Test
  void aWindowThatBeginsInTheFutureAsksQontoNothing() throws Exception {
    qonto.account(ACCOUNT_1, A1);

    SourceEntries entries =
        source.transactions(source.accounts().getFirst(), LocalDate.of(2026, 11, 28));

    assertThat(entries.transactions()).isEmpty();
    assertThat(entries.unreadable()).isEmpty();
    assertThat(searches()).isEmpty();
  }

  @Test
  void everyAccountIsReadOnItsOwnWithItsOwnId() throws Exception {
    qonto.account(ACCOUNT_1, A1);
    qonto.account(ACCOUNT_2, A2);
    qonto.transaction(ACCOUNT_1, T1, "2026-11-20T10:00:00Z", 100, "credit");
    qonto.transaction(ACCOUNT_2, T2, "2026-11-21T10:00:00Z", 200, "debit");
    List<SourceAccount> accounts = source.accounts();

    assertThat(booked(source.transactions(accounts.get(1), FROM)))
        .extracting(SourceTransaction::amount)
        .containsExactly(new BigDecimal("-2.00"));
    assertThat(booked(source.transactions(accounts.get(0), FROM)))
        .extracting(SourceTransaction::amount)
        .containsExactly(new BigDecimal("1.00"));
  }

  @Test
  void aPendingTransactionIsCountedAndCarriesNothingADeclinedOneIsCountedAsDenied()
      throws Exception {
    qonto.account(ACCOUNT_1, A1);
    qonto.transaction(ACCOUNT_1, T1, "2026-11-20T10:00:00Z", 100, "credit");
    qonto
        .transaction(ACCOUNT_1, T2, "2026-11-20T10:00:00Z", 200, "debit")
        .status("pending", "2026-11-26T10:00:00Z");
    qonto
        .transaction(ACCOUNT_1, T3, "2026-11-20T10:00:00Z", 300, "debit")
        .status("declined", "2026-11-25T10:00:00Z");

    SourceEntries entries = read();

    assertThat(booked(entries)).hasSize(1);
    assertThat(entries.transactions())
        .contains(
            new SourceTransaction("3", null, null, BigDecimal.ZERO, true, "", "", "", "", "", ""));
    assertThat(entries.transactions()).hasSize(2);
    assertThat(entries.unreadable()).isEmpty();
    assertThat(entries.details().denied()).isEqualTo(1);
  }

  /**
   * Qonto documents {@code reversed} as "reversed after being completed" and no {@code settled_at}
   * for it. It is only counted, like a declined one, and never fails the account, whatever else the
   * row carries.
   */
  @Test
  void aReversedTransactionIsOnlyCountedAndNeverFailsTheAccount() throws Exception {
    qonto.account(ACCOUNT_1, A1);
    qonto
        .transaction(ACCOUNT_1, T1, "2026-11-20T10:00:00Z", 100, "debit")
        .status("reversed", "2026-11-26T10:00:00Z");
    qonto
        .transaction(ACCOUNT_1, T2, "2026-11-21T10:00:00Z", 200, "debit")
        .status("reversed", "2026-11-26T11:00:00Z")
        .field("created_at", null)
        .field("amount_cents", "x");

    SourceEntries entries = read();

    assertThat(entries.transactions()).isEmpty();
    assertThat(entries.unreadable()).isEmpty();
    assertThat(entries.details())
        .isEqualTo(new SourceDetails(0, 0, 2, 0, 0, SourceDetails.Balance.NOT_CHECKED, true));
  }

  @Test
  void comparesTheBalancesAlongTheCompletedTransactionsOfTheWindow() throws Exception {
    qonto.account(ACCOUNT_1, A1);
    qonto.transaction(ACCOUNT_1, T1, "2026-11-20T10:00:00Z", 1000, "credit");
    qonto.transaction(ACCOUNT_1, T2, "2026-11-21T10:00:00Z", 300, "debit");
    Row third = qonto.transaction(ACCOUNT_1, T3, "2026-11-22T10:00:00Z", 50, "credit");

    assertThat(read().details())
        .isEqualTo(new SourceDetails(0, 0, SourceDetails.Balance.MATCHES, true));

    third.field("settled_balance_cents", 99_999L);

    assertThat(read().details())
        .isEqualTo(new SourceDetails(0, 0, SourceDetails.Balance.DIFFERS, true));
    assertThat(booked(read())).hasSize(3);
    source = source(SECRET_KEY, CLOCK, BalanceCheck.REPORT);
    assertThat(read().details())
        .isEqualTo(new SourceDetails(0, 0, SourceDetails.Balance.DIFFERS, false));
    source = source(SECRET_KEY, CLOCK, BalanceCheck.OFF);
    assertThat(read().details())
        .isEqualTo(new SourceDetails(0, 0, SourceDetails.Balance.NOT_CHECKED, false));
  }

  @Test
  void leavesTheBalanceUncheckedWhenACompletedTransactionCannotBeReadOrCarriesNoBalance()
      throws Exception {
    qonto.account(ACCOUNT_1, A1);
    qonto.transaction(ACCOUNT_1, T1, "2026-11-20T10:00:00Z", 1000, "credit");
    Row second = qonto.transaction(ACCOUNT_1, T2, "2026-11-21T10:00:00Z", 300, "debit");
    qonto.transaction(ACCOUNT_1, T3, "2026-11-22T10:00:00Z", 50, "credit");

    second.without("settled_balance_cents");
    SourceEntries withoutBalance = read();
    second.field("settled_balance_cents", 700L).field("side", "sideways");
    SourceEntries unreadable = read();

    assertThat(booked(withoutBalance)).hasSize(3);
    assertThat(withoutBalance.details().balance()).isEqualTo(SourceDetails.Balance.NOT_CHECKED);
    assertThat(unreadable.unreadable()).hasSize(1);
    assertThat(unreadable.details().balance()).isEqualTo(SourceDetails.Balance.NOT_CHECKED);
  }

  @Test
  void theValuesOfTheBalanceCheckAreThoseOfTheConfiguration() {
    assertThat(BalanceCheck.parse("enforce")).contains(BalanceCheck.ENFORCE);
    assertThat(BalanceCheck.parse("report")).contains(BalanceCheck.REPORT);
    assertThat(BalanceCheck.parse("off")).contains(BalanceCheck.OFF);
    assertThat(BalanceCheck.parse("Enforce")).isEmpty();
    assertThat(BalanceCheck.parse(null)).isEmpty();
    assertThat(BalanceCheck.REPORT.value()).isEqualTo("report");
  }

  @Test
  void aRowAmongTheUnsettledOnesWithAnotherStatusIsUnreadable() throws Exception {
    qonto.account(ACCOUNT_1, A1);
    List<SourceAccount> accounts = source.accounts();
    qonto.answerOnce(Response.json(200, page()));
    qonto.answerOnce(
        Response.json(200, page("{\"status\":\"completed\"}", "{\"status\":\"refunded\"}", "{}")));

    SourceEntries entries = source.transactions(accounts.getFirst(), FROM);

    assertThat(entries.transactions()).isEmpty();
    assertThat(entries.unreadable())
        .containsExactly(
            new Unreadable("1", "status is none of pending, declined and reversed"),
            new Unreadable("2", "status is none of pending, declined and reversed"),
            new Unreadable("3", "status is none of pending, declined and reversed"));
  }

  private static String page(String... rows) {
    return "{\"transactions\":["
        + String.join(",", rows)
        + "],\"meta\":{\"current_page\":1,\"next_page\":null,\"prev_page\":null,"
        + "\"total_pages\":1,\"total_count\":"
        + rows.length
        + ",\"per_page\":100}}";
  }

  @Test
  void whatCannotBeReadSafelyIsNeverDeliveredAndNamedByItsPositionOnly() throws Exception {
    qonto.account(ACCOUNT_1, A1);
    qonto.transaction(ACCOUNT_1, T1, "2026-11-20T10:00:00Z", 100, "credit").field("side", "both");
    qonto
        .transaction(ACCOUNT_1, T2, "2026-11-21T10:00:00Z", 100, "credit")
        .field("amount_cents", 100.5);
    qonto
        .transaction(ACCOUNT_1, T3, "2026-11-22T10:00:00Z", 100, "credit")
        .field("currency", "USD");
    qonto
        .transaction(ACCOUNT_1, T4, "2026-11-23T10:00:00Z", 100, "credit")
        .field("settled_at", null);

    SourceEntries entries = read();

    assertThat(entries.transactions()).isEmpty();
    assertThat(entries.unreadable())
        .containsExactly(
            new Unreadable("1", "side is neither credit nor debit"),
            new Unreadable("2", "amount_cents is no whole number of zero or more"),
            new Unreadable("3", "currency is not the currency of the account"),
            new Unreadable("4", "settled_at is no ISO 8601 date and time"));
    assertThat(entries.unreadable().toString()).doesNotContain(T1, T2, T3, T4);
  }

  @Test
  void anAccountWithoutAnIdOrACurrencyBankboteCanUseFailsOnItsOwn() throws Exception {
    qonto.account(ACCOUNT_1, A1).without("id");
    qonto.account(ACCOUNT_2, A2).field("currency", "euros");
    qonto.account(ACCOUNT_3, "DE60123456780000000003");
    qonto.transaction(ACCOUNT_3, T1, "2026-11-20T10:00:00Z", 100, "credit");
    List<SourceAccount> accounts = source.accounts();

    assertThatThrownBy(() -> source.transactions(accounts.get(0), FROM))
        .isInstanceOf(SourceException.class)
        .hasMessage("Qonto names no id for account 1 that is a UUID");
    assertThatThrownBy(() -> source.transactions(accounts.get(1), FROM))
        .isInstanceOf(SourceException.class)
        .hasMessage(
            "account 2 has no valid currency: not an ISO 4217 currency code with fixed decimals");
    assertThat(booked(source.transactions(accounts.get(2), FROM))).hasSize(1);
    assertThat(searches()).hasSize(2);
  }

  @Test
  void aFailureWhileReadingAnAccountFailsThatAccount() throws Exception {
    qonto.account(ACCOUNT_1, A1);
    List<SourceAccount> accounts = source.accounts();
    qonto.unavailable(true);

    assertThatThrownBy(() -> source.transactions(accounts.getFirst(), FROM))
        .isInstanceOf(SourceException.class)
        .hasMessage("Qonto for organization company-a answered HTTP 500 internal_error");
  }

  @Test
  void anAccountOfAnEarlierRunThatQontoNoLongerListsIsNotRead() throws Exception {
    qonto.account(ACCOUNT_1, A1);
    qonto.account(ACCOUNT_2, A2);
    SourceAccount second = source.accounts().get(1);
    qonto.answerOnce(Response.json(200, "{\"organization\":{\"bank_accounts\":[]}}"));
    source.accounts();

    assertThatThrownBy(() -> source.transactions(second, FROM))
        .isInstanceOf(SourceException.class)
        .hasMessage("Qonto organization company-a listed no account 2 in this run");
  }
}
