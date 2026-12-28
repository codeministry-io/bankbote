package com.encircle360.oss.bankbote.delivery;

import static org.assertj.core.api.Assertions.assertThat;

import com.encircle360.oss.bankbote.account.AccountKey;
import com.encircle360.oss.bankbote.account.AccountNumber;
import com.encircle360.oss.bankbote.account.Iban;
import com.encircle360.oss.bankbote.erpnext.ErpNextClient;
import com.encircle360.oss.bankbote.qonto.QontoClient;
import com.encircle360.oss.bankbote.qonto.QontoSource;
import com.encircle360.oss.bankbote.secret.Secret;
import com.encircle360.oss.bankbote.source.SourceDetails.Balance;
import com.encircle360.oss.bankbote.source.SourceIdentity;
import com.encircle360.oss.bankbote.source.SourceTransaction;
import com.encircle360.oss.bankbote.testing.FakeErpNext;
import com.encircle360.oss.bankbote.testing.FakeQonto;
import com.encircle360.oss.bankbote.testing.FakeQonto.Row;
import com.encircle360.oss.bankbote.testing.FakeSource;
import com.encircle360.oss.bankbote.testing.QontoFront;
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
import java.util.Set;
import org.assertj.core.groups.Tuple;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.junit.jupiter.api.io.TempDir;
import org.springframework.boot.test.system.CapturedOutput;
import org.springframework.boot.test.system.OutputCaptureExtension;
import tools.jackson.databind.JsonNode;

/**
 * A run over a source of banks, as Hibiscus Server is one, two Qonto organizations and a source
 * without IBANs. The configuration gives each account with an IBAN to one of them: {@link #A1} to
 * the banks, {@link #A2} to the organization {@code company-b} and {@link #A4} to {@code
 * company-c}, so each source holds back and delivers only its own accounts.
 */
@ExtendWith(OutputCaptureExtension.class)
class QontoBesideHibiscusTest {

  static final String A1 = "DE17123456780000000001";
  static final String A2 = "DE87123456780000000002";
  static final String A4 = "DE33123456780000000004";
  static final String W1 = "WALLET:ABCDEFGHJKLMN:EUR";
  static final String LOGIN_B = "example-gmbh-1234";
  static final String LOGIN_C = "example-ug-5678";
  static final String SECRET_KEY = "test-secret-key-Kx42";
  static final String ACCOUNT_B = "018f71db-c635-78b5-b90a-ea05de98c2bf";
  static final String ACCOUNT_C = "27e7e433-453c-4c32-bd3f-6802ae05940e";
  static final String ACCOUNT_X = "6dadba1e-a3a9-40eb-ba99-64532dbe56bc";
  static final String T1 = "df346899-3595-421a-8b26-000000000001";
  static final String T2 = "df346899-3595-421a-8b26-000000000002";
  static final String T3 = "df346899-3595-421a-8b26-000000000003";
  static final LocalDate FROM = LocalDate.of(2026, 11, 13);
  private static final ZoneId BERLIN = ZoneId.of("Europe/Berlin");
  private static final Clock CLOCK = Clock.fixed(Instant.parse("2026-11-27T09:00:00Z"), BERLIN);

  @TempDir Path dir;
  private final List<AutoCloseable> closeables = new ArrayList<>();
  private final FakeSource banks = new FakeSource().holdingOnly(Iban.parse(A1));
  private final FakeSource wallet = new FakeSource().holdingOnly(AccountKey.Kind.ACCOUNT_NUMBER);
  private FakeQonto qontoB;
  private FakeQonto qontoC;
  private QontoFront front;

  @BeforeEach
  void start() throws IOException {
    qontoB = new FakeQonto(Files.createDirectory(dir.resolve("b")), LOGIN_B, SECRET_KEY);
    qontoC = new FakeQonto(Files.createDirectory(dir.resolve("c")), LOGIN_C, SECRET_KEY);
    front = new QontoFront(dir).organization(LOGIN_B, qontoB).organization(LOGIN_C, qontoC);
    closeables.addAll(List.of(qontoB, qontoC, front));
  }

  @AfterEach
  void close() throws Exception {
    for (AutoCloseable closeable : closeables) {
      closeable.close();
    }
  }

  private Secret secret(String name, String value) {
    try {
      return Secret.fromFile(Files.writeString(dir.resolve(name), value));
    } catch (IOException e) {
      throw new UncheckedIOException(e);
    }
  }

  private FakeErpNext erp(String name) {
    FakeErpNext erp = new FakeErpNext("key-" + name, "secret-" + name);
    closeables.add(erp);
    return erp;
  }

  private ErpNextClient client(String name, FakeErpNext erp) {
    return new ErpNextClient(
        name,
        erp.server().uri(),
        secret(name + ".key", "key-" + name),
        secret(name + ".secret", "secret-" + name),
        TlsContexts.system(),
        Duration.ofSeconds(5),
        Duration.ofSeconds(5));
  }

  private QontoSource organization(String name, String login, String secretKey, String iban) {
    QontoClient client =
        new QontoClient(
            name,
            front.uri(),
            secret(name + ".login", login),
            secret(name + ".secret-key", secretKey),
            TlsContexts.trustingAuthorities(front.certificate()),
            Duration.ofSeconds(5),
            Duration.ofSeconds(5),
            Duration.ZERO);
    return new QontoSource(
        client, BERLIN, CLOCK, Set.of(Iban.parse(iban)), QontoSource.BalanceCheck.ENFORCE);
  }

  /** The run with the secret key of {@code company-b} given, so that a test can break it. */
  private Delivery delivery(String keyOfB, List<Route> routes, ErpNextClient... clients) {
    return new Delivery(
        List.of(
            new Delivery.Source("hibiscus", banks),
            new Delivery.Source("qonto-company-b", organization("company-b", LOGIN_B, keyOfB, A2)),
            new Delivery.Source(
                "qonto-company-c", organization("company-c", LOGIN_C, SECRET_KEY, A4)),
            new Delivery.Source("wallet", wallet)),
        routes,
        List.of(clients),
        CLOCK);
  }

  private static Route iban(String iban, String target) {
    return new Route(Iban.parse(iban), target);
  }

  private static final List<Route> ROUTES = List.of(iban(A1, "a"), iban(A2, "b"), iban(A4, "c"));

  private static AccountReport account(RunReport report, String masked) {
    return report.targets().stream()
        .flatMap(t -> t.accounts().stream())
        .filter(a -> a.account().equals(masked))
        .findFirst()
        .orElseThrow();
  }

  private void threeAccountsWithOneTransactionEach() {
    banks.account("1", A1).booked("1", "11", "2026-11-20", "-10.00");
    qontoB.account(ACCOUNT_B, A2);
    qontoB.transaction(ACCOUNT_B, T1, "2026-11-20T10:00:00Z", 123456, "credit");
    qontoC.account(ACCOUNT_C, A4);
    qontoC.transaction(ACCOUNT_C, T2, "2026-11-21T10:00:00Z", 7700, "debit");
  }

  @Test
  void deliversTheAccountOfEachSourceToItsOwnTargetAndASecondRunDeliversNothing(
      CapturedOutput output) {
    FakeErpNext a = erp("a").bankAccount("Main - A", A1, true);
    FakeErpNext b = erp("b").bankAccount("Qonto - B", A2, true);
    FakeErpNext c = erp("c").bankAccount("Qonto - C", A4, true);
    threeAccountsWithOneTransactionEach();

    RunReport report =
        delivery(SECRET_KEY, ROUTES, client("a", a), client("b", b), client("c", c)).run(FROM);

    assertThat(a.transactions()).hasSize(1);
    assertThat(b.transactions()).hasSize(1);
    assertThat(c.transactions()).hasSize(1);
    JsonNode row = b.transactions().getFirst();
    assertThat(row.get("bank_account").asString()).isEqualTo("Qonto - B");
    assertThat(row.get("date").asString()).isEqualTo("2026-11-20");
    assertThat(row.get("deposit").decimalValue()).isEqualByComparingTo("1234.56");
    assertThat(row.get("withdrawal").decimalValue()).isZero();
    assertThat(row.get("currency").asString()).isEqualTo("EUR");
    assertThat(row.get("description").asString())
        .isEqualTo("Example invoice 0001\nExample note 0001\nincome");
    assertThat(row.get("reference_number").asString()).isEqualTo("example-gmbh-1234-0001");
    assertThat(row.get("transaction_type").asString()).isEqualTo("income");
    assertThat(row.get("bank_party_name").asString()).isEqualTo("Example Customer 0001");
    assertThat(row.get("bank_party_iban").asString()).isEqualTo("DE60123456780000000003");
    assertThat(row.get("transaction_id").asString())
        .isEqualTo(
            TransactionIds.transactionId(
                Iban.parse(A2),
                new SourceTransaction(
                    "1",
                    LocalDate.of(2026, 11, 20),
                    null,
                    new BigDecimal("1234.56"),
                    false,
                    "",
                    "",
                    "",
                    "",
                    "",
                    "",
                    new SourceIdentity(LocalDate.of(2026, 11, 19), T1, "m")),
                1))
        .startsWith("b1-p-");
    assertThat(c.transactions().getFirst().get("withdrawal").decimalValue())
        .isEqualByComparingTo("77.00");
    assertThat(report.successful()).isTrue();
    assertThat(report.sources())
        .extracting(SourceReport::name, SourceReport::accounts, SourceReport::error)
        .containsExactly(
            Tuple.tuple("hibiscus", 1, null),
            Tuple.tuple("qonto-company-b", 1, null),
            Tuple.tuple("qonto-company-c", 1, null),
            Tuple.tuple("wallet", 0, null));
    assertThat(account(report, "DE87…0002").delivered()).isEqualTo(1);

    RunReport second =
        delivery(SECRET_KEY, ROUTES, client("a", a), client("b", b), client("c", c)).run(FROM);

    assertThat(b.transactions()).hasSize(1);
    assertThat(account(second, "DE87…0002").existing()).isEqualTo(1);
    assertThat(output.getAll())
        .doesNotContain(T1, T2, ACCOUNT_B, ACCOUNT_C, SECRET_KEY, LOGIN_B, LOGIN_C)
        .doesNotContain(A1, A2, A4, "Example", "1234.56");
  }

  @Test
  void anOrganizationThatRefusesItsKeyFailsOnlyItsOwnAccountAndTheOthersDeliverInTheSameRun() {
    FakeErpNext a =
        erp("a").bankAccount("Main - A", A1, true).bankAccountNo("Wallet - A", W1, true);
    FakeErpNext b = erp("b").bankAccount("Qonto - B", A2, true);
    FakeErpNext c = erp("c").bankAccount("Qonto - C", A4, true);
    threeAccountsWithOneTransactionEach();
    wallet
        .accountWithNumber("m1", W1, "EUR")
        .identified("m1", "21", "2026-11-21", "-119.00", "7XY12345AB678901C", "m");
    List<Route> routes = new ArrayList<>(ROUTES);
    routes.add(new Route(AccountNumber.parse(W1), "a"));

    RunReport report =
        delivery("another-secret-key", routes, client("a", a), client("b", b), client("c", c))
            .run(FROM);

    assertThat(a.transactions())
        .extracting(doc -> doc.get("bank_account").asString())
        .containsExactlyInAnyOrder("Main - A", "Wallet - A");
    assertThat(c.transactions()).hasSize(1);
    assertThat(b.transactions()).isEmpty();
    assertThat(account(report, "DE17…0001").error()).isNull();
    assertThat(account(report, "DE17…0001").delivered()).isEqualTo(1);
    assertThat(account(report, "DE33…0004").error()).isNull();
    assertThat(account(report, "DE33…0004").delivered()).isEqualTo(1);
    assertThat(account(report, "DE87…0002").error())
        .isEqualTo("the source qonto-company-b could not be read in this run");
    assertThat(report.sources())
        .extracting(SourceReport::name, SourceReport::accounts, SourceReport::error)
        .containsExactly(
            Tuple.tuple("hibiscus", 1, null),
            Tuple.tuple(
                "qonto-company-b",
                0,
                "Qonto for organization company-b refused the login and secret key (HTTP 401)"),
            Tuple.tuple("qonto-company-c", 1, null),
            Tuple.tuple("wallet", 1, null));
    assertThat(report.sourceError())
        .isEqualTo(
            "qonto-company-b: Qonto for organization company-b refused the login and secret key"
                + " (HTTP 401)");
    assertThat(report.successful()).isFalse();
  }

  @Test
  void aSourceOfBanksThatCannotBeReadFailsOnlyItsOwnAccountAndTheOrganizationsDeliver() {
    FakeErpNext a = erp("a").bankAccount("Main - A", A1, true);
    FakeErpNext b = erp("b").bankAccount("Qonto - B", A2, true);
    FakeErpNext c = erp("c").bankAccount("Qonto - C", A4, true);
    threeAccountsWithOneTransactionEach();
    banks.failingAccounts("Hibiscus Server cannot be reached: ConnectException");

    RunReport report =
        delivery(SECRET_KEY, ROUTES, client("a", a), client("b", b), client("c", c)).run(FROM);

    assertThat(a.transactions()).isEmpty();
    assertThat(b.transactions()).hasSize(1);
    assertThat(c.transactions()).hasSize(1);
    assertThat(account(report, "DE17…0001").error())
        .isEqualTo("the source hibiscus could not be read in this run");
    assertThat(account(report, "DE87…0002").error()).isNull();
    assertThat(account(report, "DE33…0004").error()).isNull();
    assertThat(report.successful()).isFalse();
  }

  @Test
  void anIbanOfAnOrganizationThatTheBanksListTooIsDeliveredOnlyFromTheOrganization() {
    FakeErpNext b = erp("b").bankAccount("Qonto - B", A2, true);
    banks.account("7", A2).booked("7", "71", "2026-11-20", "-71.00");
    qontoB.account(ACCOUNT_B, A2);
    qontoB.transaction(ACCOUNT_B, T1, "2026-11-20T10:00:00Z", 1000, "credit");

    RunReport report = delivery(SECRET_KEY, List.of(iban(A2, "b")), client("b", b)).run(FROM);

    assertThat(b.transactions())
        .extracting(doc -> doc.get("transaction_type").asString())
        .containsExactly("income");
    assertThat(account(report, "DE87…0002").delivered()).isEqualTo(1);
    assertThat(account(report, "DE87…0002").error()).isNull();
    assertThat(report.unmapped())
        .containsExactly(
            new UnmappedAccount("DE87…0002", AccountKey.Kind.IBAN, "hibiscus", "7", 1));
  }

  @Test
  void anIbanOfTheBanksOrOfAnotherOrganizationThatAnOrganizationListsIsNeverDeliveredFromIt() {
    FakeErpNext a = erp("a").bankAccount("Main - A", A1, true);
    FakeErpNext c = erp("c").bankAccount("Qonto - C", A4, true);
    qontoB.account(ACCOUNT_B, A1);
    qontoB.transaction(ACCOUNT_B, T1, "2026-11-20T10:00:00Z", 1000, "credit");
    qontoB.account(ACCOUNT_X, A4);
    qontoB.transaction(ACCOUNT_X, T3, "2026-11-20T10:00:00Z", 3000, "credit");

    RunReport report =
        delivery(SECRET_KEY, List.of(iban(A1, "a"), iban(A4, "c")), client("a", a), client("c", c))
            .run(FROM);

    assertThat(a.transactions()).isEmpty();
    assertThat(c.transactions()).isEmpty();
    assertThat(account(report, "DE17…0001").error())
        .isEqualTo("the source hibiscus has no account with this IBAN");
    assertThat(account(report, "DE33…0004").error())
        .isEqualTo("the source qonto-company-c has no account with this IBAN");
    assertThat(report.unmapped())
        .containsExactly(
            new UnmappedAccount("DE17…0001", AccountKey.Kind.IBAN, "qonto-company-b", "1", 1),
            new UnmappedAccount("DE33…0004", AccountKey.Kind.IBAN, "qonto-company-b", "2", 1));
    assertThat(report.successful()).isFalse();
  }

  @Test
  void anAccountOfAnOrganizationThatQontoDoesNotListOrMasksIsUnsuccessfulAndNamesTheOrganization(
      CapturedOutput output) {
    FakeErpNext b = erp("b").bankAccount("Qonto - B", A2, true);
    FakeErpNext c = erp("c").bankAccount("Qonto - C", A4, true);
    qontoB.account(ACCOUNT_B, "DEXXXXXXXXXXXXXXXXXXXX");
    qontoB.transaction(ACCOUNT_B, T1, "2026-11-20T10:00:00Z", 1000, "credit");

    RunReport report =
        delivery(SECRET_KEY, List.of(iban(A2, "b"), iban(A4, "c")), client("b", b), client("c", c))
            .run(FROM);

    assertThat(b.transactions()).isEmpty();
    assertThat(c.transactions()).isEmpty();
    assertThat(account(report, "DE87…0002").error())
        .isEqualTo("the source qonto-company-b has no account with this IBAN");
    assertThat(account(report, "DE33…0004").error())
        .isEqualTo("the source qonto-company-c has no account with this IBAN");
    assertThat(report.successful()).isFalse();
    assertThat(report.unmapped())
        .containsExactly(
            new UnmappedAccount("none", AccountKey.Kind.IBAN, "qonto-company-b", "1", 0));
    assertThat(report.sources().get(1).notes())
        .containsExactly(
            "1 account(s) have no valid IBAN and are not delivered; Qonto masks the IBAN until the"
                + " organization is verified");
    RunReportLog.log(report);
    assertThat(output.getAll())
        .contains("DE87…0002", "the source qonto-company-b has no account with this IBAN");
  }

  @Test
  void anUnmappedQontoAccountIsReportedByItsMaskedIbanAndItsPosition() {
    FakeErpNext b = erp("b").bankAccount("Qonto - B", A2, true);
    qontoB.account(ACCOUNT_B, A2);
    qontoB.account(ACCOUNT_X, "DE06123456780000000005");
    qontoB.transaction(ACCOUNT_X, T1, "2026-11-20T10:00:00Z", 1000, "credit");

    RunReport report = delivery(SECRET_KEY, List.of(iban(A2, "b")), client("b", b)).run(FROM);

    assertThat(report.unmapped())
        .containsExactly(
            new UnmappedAccount("DE06…0005", AccountKey.Kind.IBAN, "qonto-company-b", "2", 1));
  }

  @Test
  void aDeliveredTransactionThatQontoReversesIsABreakIfTheBalancesAfterItStayAsTheyWere() {
    FakeErpNext b = erp("b").bankAccount("Qonto - B", A2, true);
    qontoB.account(ACCOUNT_B, A2);
    qontoB
        .transaction(ACCOUNT_B, T1, "2026-11-20T10:00:00Z", 1000, "credit")
        .field("settled_balance_cents", 11000L);
    Row middle =
        qontoB
            .transaction(ACCOUNT_B, T2, "2026-11-21T10:00:00Z", 500, "credit")
            .field("settled_balance_cents", 11500L);
    qontoB
        .transaction(ACCOUNT_B, T3, "2026-11-22T10:00:00Z", 300, "debit")
        .field("settled_balance_cents", 11200L);
    List<Route> routes = List.of(iban(A2, "b"));

    RunReport first = delivery(SECRET_KEY, routes, client("b", b)).run(FROM);
    String delivered = b.transactions().toString();

    assertThat(account(first, "DE87…0002").delivered()).isEqualTo(3);
    assertThat(account(first, "DE87…0002").details().balance()).isEqualTo(Balance.MATCHES);
    assertThat(first.successful()).isTrue();

    middle.status("reversed", "2026-11-26T10:00:00Z");
    RunReport second = delivery(SECRET_KEY, routes, client("b", b)).run(FROM);

    assertThat(account(second, "DE87…0002"))
        .extracting(AccountReport::delivered, AccountReport::existing, AccountReport::error)
        .containsExactly(0, 2, null);
    assertThat(account(second, "DE87…0002").details().balance()).isEqualTo(Balance.DIFFERS);
    assertThat(account(second, "DE87…0002").details().releases()).isEqualTo(1);
    assertThat(second.successful()).isFalse();
    assertThat(b.transactions().toString()).isEqualTo(delivered);
  }
}
