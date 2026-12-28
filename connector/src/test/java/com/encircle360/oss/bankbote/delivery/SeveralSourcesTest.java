package com.encircle360.oss.bankbote.delivery;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import com.encircle360.oss.bankbote.account.AccountKey;
import com.encircle360.oss.bankbote.account.AccountNumber;
import com.encircle360.oss.bankbote.account.Iban;
import com.encircle360.oss.bankbote.erpnext.ErpNextClient;
import com.encircle360.oss.bankbote.secret.Secret;
import com.encircle360.oss.bankbote.source.SourceIdentity;
import com.encircle360.oss.bankbote.source.SourceTransaction;
import com.encircle360.oss.bankbote.testing.FakeErpNext;
import com.encircle360.oss.bankbote.testing.FakeHttpServer.Response;
import com.encircle360.oss.bankbote.testing.FakeSource;
import com.encircle360.oss.bankbote.testing.FakeStatements;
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
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.BlockingQueue;
import java.util.concurrent.LinkedBlockingQueue;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicInteger;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.junit.jupiter.api.io.TempDir;
import org.springframework.boot.test.system.CapturedOutput;
import org.springframework.boot.test.system.OutputCaptureExtension;

/**
 * A run over several sources: an account is read from the one source that holds it, an error of a
 * source fails only the accounts it may hold, and an account that two sources hold goes nowhere.
 */
@ExtendWith(OutputCaptureExtension.class)
class SeveralSourcesTest {

  static final String A1 = "DE17123456780000000001";
  static final String A2 = "DE87123456780000000002";
  static final String W1 = "WALLET:ABCDEFGHJKLMN:EUR";
  static final String W2 = "WALLET:ABCDEFGHJKLMN:USD";
  static final LocalDate FROM = LocalDate.of(2026, 11, 13);
  private static final Clock CLOCK =
      Clock.fixed(Instant.parse("2026-11-27T09:00:00Z"), ZoneId.of("Europe/Berlin"));

  @TempDir Path dir;
  private final List<AutoCloseable> closeables = new ArrayList<>();
  private final FakeSource banks = new FakeSource().holdingOnly(AccountKey.Kind.IBAN);
  private final FakeSource wallet = new FakeSource().holdingOnly(AccountKey.Kind.ACCOUNT_NUMBER);

  @AfterEach
  void close() throws Exception {
    for (AutoCloseable closeable : closeables) {
      closeable.close();
    }
  }

  private FakeErpNext erp(String name) {
    FakeErpNext erp = new FakeErpNext("key-" + name, "secret-" + name);
    closeables.add(erp);
    return erp;
  }

  private ErpNextClient client(String name, FakeErpNext erp) {
    try {
      return new ErpNextClient(
          name,
          erp.server().uri(),
          Secret.fromFile(Files.writeString(dir.resolve(name + ".key"), "key-" + name)),
          Secret.fromFile(Files.writeString(dir.resolve(name + ".secret"), "secret-" + name)),
          TlsContexts.system(),
          Duration.ofSeconds(5),
          Duration.ofSeconds(5));
    } catch (IOException e) {
      throw new UncheckedIOException(e);
    }
  }

  private List<Delivery.Source> sources() {
    return List.of(new Delivery.Source("hibiscus", banks), new Delivery.Source("wallet", wallet));
  }

  private Delivery delivery(List<Route> routes, ErpNextClient... clients) {
    return new Delivery(sources(), routes, List.of(clients), CLOCK);
  }

  private static Route iban(String iban, String target) {
    return new Route(Iban.parse(iban), target);
  }

  private static Route number(String number, String target) {
    return new Route(AccountNumber.parse(number), target);
  }

  private static AccountReport account(RunReport report, String masked) {
    return report.targets().stream()
        .flatMap(t -> t.accounts().stream())
        .filter(a -> a.account().equals(masked))
        .findFirst()
        .orElseThrow();
  }

  private static List<String> purposes(FakeErpNext erp) {
    return erp.transactions().stream().map(doc -> doc.get("description").asString()).toList();
  }

  private static String walletId(String day, String amount, String sourceId, String part) {
    return TransactionIds.transactionId(
        AccountNumber.parse(W1),
        FakeSource.identifiedTransaction("x", day, amount, sourceId, part),
        1);
  }

  @Test
  void deliversTheAccountsOfEverySourceInOneRunEachToItsOwnTarget() {
    FakeErpNext a = erp("a").bankAccount("Main - A", A1, true);
    FakeErpNext b =
        erp("b")
            .bankAccount("Main - B", A2, true)
            .bankAccountNo("Wallet - B", " wallet:abcdefghjklmn:eur", true);
    banks.account("1", A1).booked("1", "11", "2026-11-20", "-10.00");
    wallet
        .accountWithNumber("m1", W1, "EUR")
        .identified("m1", "21", "2026-11-21", "-119.00", "7XY12345AB678901C", "m")
        .identified("m1", "22", "2026-11-21", "-3.79", "7XY12345AB678901C", "f");

    RunReport report =
        delivery(List.of(iban(A1, "a"), number(W1, "b")), client("a", a), client("b", b)).run(FROM);

    assertThat(purposes(a)).containsExactly("Invoice 11");
    assertThat(purposes(b)).containsExactlyInAnyOrder("Invoice 21", "Invoice 22");
    assertThat(b.transactions())
        .allSatisfy(doc -> assertThat(doc.get("bank_account").asString()).isEqualTo("Wallet - B"));
    assertThat(b.transactions())
        .extracting(doc -> doc.get("transaction_id").asString())
        .containsExactlyInAnyOrder(
            walletId("2026-11-21", "-119.00", "7XY12345AB678901C", "m"),
            walletId("2026-11-21", "-3.79", "7XY12345AB678901C", "f"));
    assertThat(report.successful()).isTrue();
    assertThat(report.sourceError()).isNull();
    assertThat(report.sources())
        .containsExactly(
            new SourceReport("hibiscus", 1, null), new SourceReport("wallet", 1, null));
    assertThat(account(report, "WALLET:AB…MN:EUR"))
        .isEqualTo(
            new AccountReport(
                "WALLET:AB…MN:EUR", AccountKey.Kind.ACCOUNT_NUMBER, 2, 2, 0, 0, 0, 0, null, null));
    assertThat(account(report, "WALLET:AB…MN:EUR").iban()).isNull();
    assertThat(account(report, "DE17…0001"))
        .isEqualTo(new AccountReport("DE17…0001", 1, 1, 0, 0, 0, 0, null));

    RunReport second =
        delivery(List.of(iban(A1, "a"), number(W1, "b")), client("a", a), client("b", b)).run(FROM);

    assertThat(b.transactions()).hasSize(2);
    assertThat(account(second, "WALLET:AB…MN:EUR").existing()).isEqualTo(2);
  }

  @Test
  void aSourceThatCannotListItsAccountsFailsOnlyTheAccountsItMayHold(CapturedOutput output) {
    FakeErpNext a = erp("a").bankAccount("Main - A", A1, true);
    FakeErpNext b = erp("b").bankAccountNo("Wallet - B", W1, true);
    banks.account("1", A1).booked("1", "11", "2026-11-20", "-10.00");
    wallet.failingAccounts("the wallet cannot be reached: ConnectException");

    RunReport report =
        delivery(List.of(iban(A1, "a"), number(W1, "b")), client("a", a), client("b", b)).run(FROM);

    assertThat(purposes(a)).containsExactly("Invoice 11");
    assertThat(b.requests()).isEmpty();
    assertThat(account(report, "WALLET:AB…MN:EUR").error())
        .isEqualTo("the source wallet could not be read in this run");
    assertThat(account(report, "DE17…0001").successful()).isTrue();
    assertThat(report.sources())
        .containsExactly(
            new SourceReport("hibiscus", 1, null),
            new SourceReport("wallet", 0, "the wallet cannot be reached: ConnectException"));
    assertThat(report.sourceError())
        .isEqualTo("wallet: the wallet cannot be reached: ConnectException");
    assertThat(report.successful()).isFalse();
    assertThat(report.transactionsSuccessful()).isFalse();
  }

  @Test
  void aSourceThatMayHoldEveryKeyFailsEveryAccountWhenItCannotBeRead() {
    FakeErpNext a = erp("a").bankAccount("Main - A", A1, true);
    FakeSource anything = new FakeSource().failingAccounts("cannot be reached");
    banks.account("1", A1).booked("1", "11", "2026-11-20", "-10.00");

    RunReport report =
        new Delivery(
                List.of(
                    new Delivery.Source("hibiscus", banks),
                    new Delivery.Source("anything", anything)),
                List.of(iban(A1, "a")),
                List.of(client("a", a)),
                CLOCK)
            .run(FROM);

    assertThat(a.transactions()).isEmpty();
    assertThat(account(report, "DE17…0001").error())
        .isEqualTo("the source anything could not be read in this run");
  }

  @Test
  void namesEverySourceThatMayHoldTheAccountAndCouldNotBeRead() {
    FakeErpNext a = erp("a").bankAccountNo("Wallet - A", W1, true);
    wallet.accountWithNumber("m1", W1, "EUR");
    FakeSource first = new FakeSource().failingAccounts("cannot be reached");
    FakeSource second = new FakeSource().failingAccounts("cannot be reached either");

    RunReport report =
        new Delivery(
                List.of(
                    new Delivery.Source("wallet", wallet),
                    new Delivery.Source("first", first),
                    new Delivery.Source("second", second)),
                List.of(number(W1, "a")),
                List.of(client("a", a)),
                CLOCK)
            .run(FROM);

    assertThat(account(report, "WALLET:AB…MN:EUR").error())
        .isEqualTo("the sources first and second could not be read in this run");
    assertThat(report.sourceError())
        .isEqualTo("first: cannot be reached; second: cannot be reached either");
  }

  @Test
  void whenNoSourceCanBeReadNoTargetIsAskedAndEveryErrorIsNamed() {
    FakeErpNext a = erp("a").bankAccount("Main - A", A1, true);
    banks.failingAccounts("Hibiscus Server answered HTTP 500");
    wallet.failingAccounts("the wallet cannot be reached: ConnectException");

    RunReport report = delivery(List.of(iban(A1, "a"), number(W1, "a")), client("a", a)).run(FROM);

    assertThat(report.targets()).isEmpty();
    assertThat(report.unmapped()).isEmpty();
    assertThat(a.requests()).isEmpty();
    assertThat(report.sourceError())
        .isEqualTo(
            "hibiscus: Hibiscus Server answered HTTP 500; wallet: the wallet cannot be reached:"
                + " ConnectException");
    assertThat(report.sources()).extracting(SourceReport::successful).containsExactly(false, false);
  }

  @Test
  void theOneSourceOfADeliveryWithoutNamesIsHibiscusAndItsErrorReadsAsBefore() {
    FakeSource only = new FakeSource().failingAccounts("Hibiscus Server answered HTTP 500");

    RunReport report = new Delivery(only, List.of(iban(A1, "a")), List.of(), CLOCK).run(FROM);

    assertThat(report.sourceError()).isEqualTo("Hibiscus Server answered HTTP 500");
    assertThat(report.sources())
        .containsExactly(new SourceReport("hibiscus", 0, "Hibiscus Server answered HTTP 500"));
    assertThat(Delivery.Source.HIBISCUS).isEqualTo("hibiscus");
  }

  @Test
  void anAccountASourceListsButMayNotHoldIsNeverDeliveredFromItAndReportedAsUnmappedThere() {
    FakeErpNext a = erp("a").bankAccount("Main - A", A1, true).bankAccount("Other - A", A2, true);
    FakeSource first = new FakeSource().holdingOnly(Iban.parse(A1));
    FakeSource second = new FakeSource().holdingOnly(Iban.parse(A2));
    first
        .account("1", A1)
        .booked("1", "11", "2026-11-20", "-10.00")
        .account("2", A2)
        .booked("2", "12", "2026-11-20", "-12.00");
    second.account("9", A1).booked("9", "91", "2026-11-20", "-91.00");

    RunReport report =
        new Delivery(
                List.of(new Delivery.Source("first", first), new Delivery.Source("second", second)),
                List.of(iban(A1, "a"), iban(A2, "a")),
                List.of(client("a", a)),
                CLOCK)
            .run(FROM);

    assertThat(purposes(a)).containsExactly("Invoice 11");
    assertThat(account(report, "DE17…0001").delivered()).isEqualTo(1);
    assertThat(account(report, "DE17…0001").error()).isNull();
    assertThat(account(report, "DE87…0002"))
        .isEqualTo(
            new AccountReport(
                "DE87…0002", 0, 0, 0, 0, 0, 0, "the source second has no account with this IBAN"));
    assertThat(report.unmapped())
        .containsExactly(
            new UnmappedAccount("DE87…0002", AccountKey.Kind.IBAN, "first", "2", 1),
            new UnmappedAccount("DE17…0001", AccountKey.Kind.IBAN, "second", "9", 1));
  }

  @Test
  void aSourceThatCannotBeReadHoldsBackOnlyTheAccountsThatAreItsToHold() {
    FakeErpNext a = erp("a").bankAccount("Main - A", A1, true).bankAccount("Other - A", A2, true);
    FakeSource first = new FakeSource().holdingOnly(Iban.parse(A1));
    FakeSource second =
        new FakeSource().holdingOnly(Iban.parse(A2)).failingAccounts("cannot be reached");
    first.account("1", A1).booked("1", "11", "2026-11-20", "-10.00");

    RunReport report =
        new Delivery(
                List.of(new Delivery.Source("first", first), new Delivery.Source("second", second)),
                List.of(iban(A1, "a"), iban(A2, "a")),
                List.of(client("a", a)),
                CLOCK)
            .run(FROM);

    assertThat(purposes(a)).containsExactly("Invoice 11");
    assertThat(account(report, "DE17…0001").error()).isNull();
    assertThat(account(report, "DE87…0002").error())
        .isEqualTo("the source second could not be read in this run");
  }

  @Test
  void anAccountThatSeveralSourcesMayHoldAndNoneListsNamesNoSource() {
    FakeErpNext a = erp("a").bankAccount("Main - A", A1, true);

    RunReport report =
        new Delivery(
                List.of(
                    new Delivery.Source("first", new FakeSource()),
                    new Delivery.Source("second", new FakeSource())),
                List.of(iban(A1, "a")),
                List.of(client("a", a)),
                CLOCK)
            .run(FROM);

    assertThat(account(report, "DE17…0001").error())
        .isEqualTo("no source has an account with this IBAN");
  }

  @Test
  void anAccountThatTwoSourcesHoldIsDeliveredByNeither() {
    FakeErpNext a = erp("a").bankAccount("Main - A", A1, true).bankAccount("Other - A", A2, true);
    FakeSource second = new FakeSource();
    banks
        .account("1", A1)
        .booked("1", "11", "2026-11-20", "-10.00")
        .account("2", A2)
        .booked("2", "21", "2026-11-20", "-20.00");
    second.account("9", A1).booked("9", "91", "2026-11-20", "-10.00");

    RunReport report =
        new Delivery(
                List.of(
                    new Delivery.Source("hibiscus", banks), new Delivery.Source("second", second)),
                List.of(iban(A1, "a"), iban(A2, "a")),
                List.of(client("a", a)),
                CLOCK)
            .run(FROM);

    assertThat(purposes(a)).containsExactly("Invoice 21");
    assertThat(account(report, "DE17…0001"))
        .isEqualTo(
            new AccountReport(
                "DE17…0001",
                0,
                0,
                0,
                0,
                0,
                0,
                "the sources hibiscus and second each have an account with this IBAN"));
    assertThat(report.unmapped()).isEmpty();
    assertThat(second.windows()).isEmpty();
  }

  @Test
  void namesTheSourceWhenNoneOrOneHoldsAnAccountAnotherWay() {
    FakeErpNext a = erp("a");
    banks.account("1", A1).account("2", A1);

    RunReport report =
        delivery(List.of(iban(A1, "a"), iban(A2, "a"), number(W2, "a")), client("a", a)).run(FROM);

    assertThat(account(report, "DE17…0001").error())
        .isEqualTo("the source hibiscus has 2 accounts with this IBAN");
    assertThat(account(report, "DE87…0002").error())
        .isEqualTo("the source hibiscus has no account with this IBAN");
    assertThat(account(report, "WALLET:AB…MN:USD").error())
        .isEqualTo("the source wallet has no account with this account number");
  }

  @Test
  void findsTheBankAccountByItsAccountNumberAndNeverByAnotherField() {
    FakeErpNext none =
        erp("none").bankAccount("By IBAN field - N", W1, true).bankAccountNo("Supplier", W1, false);
    FakeErpNext twice =
        erp("twice")
            .bankAccountNo("One - T", W1, true)
            .bankAccountNo("Two - T", "wallet: abcdefghjklmn:eur", true);
    wallet
        .accountWithNumber("m1", W1, "EUR")
        .identified("m1", "21", "2026-11-21", "-119.00", "7XY12345AB678901C", "m");

    RunReport report = delivery(List.of(number(W1, "none")), client("none", none)).run(FROM);
    RunReport twiceReport =
        delivery(List.of(number(W1, "twice")), client("twice", twice)).run(FROM);

    assertThat(none.transactions()).isEmpty();
    assertThat(twice.transactions()).isEmpty();
    assertThat(account(report, "WALLET:AB…MN:EUR").error())
        .isEqualTo("ERPNext none has no company bank account with this account number");
    assertThat(account(twiceReport, "WALLET:AB…MN:EUR").error())
        .isEqualTo("ERPNext twice has 2 company bank accounts with this account number");
  }

  @Test
  void anIbanIsNeverFoundInTheFieldOfAnAccountNumber() {
    FakeErpNext a = erp("a").bankAccountNo("Number field - A", A1, true);
    banks.account("1", A1).booked("1", "11", "2026-11-20", "-10.00");

    RunReport report = delivery(List.of(iban(A1, "a")), client("a", a)).run(FROM);

    assertThat(a.transactions()).isEmpty();
    assertThat(account(report, "DE17…0001").error())
        .isEqualTo("ERPNext a has no company bank account with this IBAN");
  }

  @Test
  void anAccountWithoutIbanMergesDuplicatesAndIdentifiesOtherTransactionsByTheirContent(
      CapturedOutput output) {
    FakeErpNext b = erp("b").bankAccountNo("Wallet - B", W1, true);
    SourceTransaction main =
        FakeSource.identifiedTransaction("21", "2026-11-21", "-119.00", "7XY12345AB678901C", "m");
    SourceTransaction conflicting =
        new SourceTransaction(
            "24",
            main.bookingDate(),
            null,
            main.amount(),
            false,
            "another purpose",
            "",
            "",
            "",
            "",
            "",
            new SourceIdentity(main.bookingDate(), "8XY12345AB678901C", "m"));
    wallet
        .accountWithNumber("m1", W1, "EUR")
        .booked("m1", main)
        .booked(
            "m1",
            new SourceTransaction(
                "22",
                main.bookingDate(),
                main.valueDate(),
                main.amount(),
                false,
                main.purpose(),
                main.counterpartyName(),
                main.counterpartyAccount(),
                main.type(),
                main.reference(),
                main.bankId(),
                main.identity()))
        .identified("m1", "23", "2026-11-21", "-119.00", "8XY12345AB678901C", "m")
        .booked("m1", conflicting)
        .booked("m1", "25", "2026-11-22", "5.00")
        .pending("m1", "26");

    RunReport report = delivery(List.of(number(W1, "b")), client("b", b)).run(FROM);

    assertThat(purposes(b)).containsExactly("Invoice 21", "Invoice 25");
    assertThat(b.transactions().getLast().get("transaction_id").asString())
        .isEqualTo(
            TransactionIds.transactionId(
                AccountNumber.parse(W1),
                FakeSource.transaction("25", "2026-11-22", "5.00", "Invoice 25", ""),
                1));
    AccountReport account = account(report, "WALLET:AB…MN:EUR");
    assertThat(account.found()).isEqualTo(5);
    assertThat(account.delivered()).isEqualTo(2);
    assertThat(account.pending()).isEqualTo(1);
    assertThat(account.failed()).isEqualTo(2);
    assertThat(account.error()).isEqualTo("2 transaction(s) cannot be identified");
    String conflict = TransactionIds.transactionId(AccountNumber.parse(W1), conflicting, 1);
    assertThat(output.getAll())
        .contains(
            "transaction "
                + conflict
                + " of account WALLET:AB…MN:EUR cannot be identified: shares its identifier with a"
                + " transaction of other content")
        .contains(
            "1 transaction(s) of account WALLET:AB…MN:EUR were listed more than once by the"
                + " source and are delivered once")
        .doesNotContain("transaction 25 of account", "7XY12345AB678901C", "8XY12345AB678901C", W1);
  }

  @Test
  void aRejectedTransactionThatIdentifiesItselfIsLoggedByItsIdentifier(CapturedOutput output) {
    FakeErpNext b = erp("b").bankAccountNo("Wallet - B", W1, true);
    b.override(request ->
        request.method().equals("POST")
            ? Response.json(417, "{\"exc_type\":\"ValidationError\"}")
            : null);
    wallet
        .accountWithNumber("m1", W1, "EUR")
        .identified("m1", "secret-looking-21", "2026-11-21", "-119.00", "7XY12345AB678901C", "m");

    RunReport report = delivery(List.of(number(W1, "b")), client("b", b)).run(FROM);

    assertThat(account(report, "WALLET:AB…MN:EUR").failed()).isEqualTo(1);
    assertThat(output.getAll())
        .contains(
            "transaction "
                + walletId("2026-11-21", "-119.00", "7XY12345AB678901C", "m")
                + " of account WALLET:AB…MN:EUR was not delivered")
        .doesNotContain("secret-looking-21");
  }

  @Test
  void reportsTheUnmappedAccountsOfEverySourceByTheirSource() {
    FakeErpNext a = erp("a").bankAccount("Main - A", A1, true);
    banks.account("1", A1).account("2", A2).booked("2", "21", "2026-11-20", "1.00");
    wallet.accountWithNumber("m1", W1, "EUR").account("m2", "");

    RunReport report = delivery(List.of(iban(A1, "a")), client("a", a)).run(FROM);

    assertThat(report.unmapped())
        .containsExactly(
            new UnmappedAccount("DE87…0002", AccountKey.Kind.IBAN, "hibiscus", "2", 1),
            new UnmappedAccount(
                "WALLET:AB…MN:EUR", AccountKey.Kind.ACCOUNT_NUMBER, "wallet", "m1", 0),
            new UnmappedAccount("none", AccountKey.Kind.IBAN, "wallet", "m2", 0));
    assertThat(report.unmapped().get(1).iban()).isNull();
    assertThat(new UnmappedAccount("DE87…0002", "2", 1)).isEqualTo(report.unmapped().getFirst());
  }

  @Test
  void statementsStayWithTheAccountsKnownByTheirIban() {
    FakeErpNext a =
        erp("a").bankAccount("Main - A", A1, true).bankAccountNo("Wallet - A", W1, true);
    FakeStatements statements =
        new FakeStatements().statement(A1, "2026-001.pdf", FakeStatements.pdf("one"));
    banks.account("1", A1);
    wallet.accountWithNumber("m1", W1, "EUR");

    RunReport report =
        new Delivery(
                sources(),
                List.of(iban(A1, "a"), number(W1, "a")),
                List.of(client("a", a)),
                CLOCK,
                new Delivery.Statements(statements, "Home/Kontoauszüge"))
            .run(FROM);

    assertThat(account(report, "DE17…0001").statements().delivered()).isEqualTo(1);
    assertThat(account(report, "WALLET:AB…MN:EUR").statements()).isNull();
    assertThat(statements.scanned()).containsExactly(Iban.parse(A1));
  }

  @Test
  void refusesADeliveryWithoutASource() {
    assertThatThrownBy(() -> new Delivery(List.of(), List.of(), List.of(), CLOCK))
        .isInstanceOf(IllegalArgumentException.class)
        .hasMessage("a delivery needs at least one source");
  }

  @Test
  void refusesTwoSourcesOfTheSameName() {
    assertThatThrownBy(() ->
            new Delivery(
                List.of(new Delivery.Source("same", banks), new Delivery.Source("same", wallet)),
                List.of(),
                List.of(),
                CLOCK))
        .isInstanceOf(IllegalArgumentException.class)
        .hasMessage("two sources are named same");
  }

  @Test
  void aRunIsRepeatedOnceWhenAnySourceFailedAndTheBackfillWaitsForEverySource()
      throws InterruptedException {
    FakeErpNext a = erp("a").bankAccount("Main - A", A1, true);
    FakeErpNext b = erp("b").bankAccountNo("Wallet - B", W1, true);
    banks.account("1", A1).booked("1", "11", "2026-11-01", "-10.00");
    wallet
        .accountWithNumber("m1", W1, "EUR")
        .identified("m1", "21", "2026-11-02", "-119.00", "7XY12345AB678901C", "m")
        .failingAccounts("the wallet cannot be reached: ConnectException");
    Delivery delivery =
        delivery(List.of(iban(A1, "a"), number(W1, "b")), client("a", a), client("b", b));
    AtomicInteger runs = new AtomicInteger();
    BlockingQueue<RunReport> reports = new LinkedBlockingQueue<>();
    LocalDate backfill = LocalDate.of(2026, 10, 1);
    try (RunCoordinator coordinator =
        new RunCoordinator(
            from -> {
              RunReport report = delivery.run(from);
              if (runs.incrementAndGet() == 2) {
                wallet.failingAccounts(null);
              }
              return report;
            },
            CLOCK,
            14,
            backfill,
            Duration.ofMillis(100),
            reports::add)) {
      coordinator.requestRun();
      RunReport first = reports.poll(5, TimeUnit.SECONDS);
      RunReport repeated = reports.poll(5, TimeUnit.SECONDS);

      assertThat(first.from()).isEqualTo(backfill);
      assertThat(first.sourceError()).startsWith("wallet: ");
      assertThat(purposes(a)).containsExactly("Invoice 11");
      assertThat(repeated.from()).isEqualTo(backfill);
      assertThat(repeated.sourceError()).startsWith("wallet: ");
      assertThat(reports.poll(500, TimeUnit.MILLISECONDS)).isNull();
      assertThat(coordinator.pendingBackfill()).contains(backfill);

      coordinator.requestRun();
      RunReport third = reports.poll(5, TimeUnit.SECONDS);

      assertThat(third.from()).isEqualTo(backfill);
      assertThat(third.successful()).isTrue();
      assertThat(purposes(b)).containsExactly("Invoice 21");
      assertThat(coordinator.pendingBackfill()).isEmpty();
    }
  }

  @Test
  void anAmountIsDeliveredExactly() {
    FakeErpNext b = erp("b").bankAccountNo("Wallet - B", W1, true);
    wallet
        .accountWithNumber("m1", W1, "EUR")
        .identified("m1", "21", "2026-11-21", "-0.01", "7XY12345AB678901C", "f");

    delivery(List.of(number(W1, "b")), client("b", b)).run(FROM);

    assertThat(b.transactions().getFirst().get("withdrawal").decimalValue())
        .isEqualTo(new BigDecimal("0.01"));
  }
}
