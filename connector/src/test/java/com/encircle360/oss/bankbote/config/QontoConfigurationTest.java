package com.encircle360.oss.bankbote.config;

import static org.assertj.core.api.Assertions.assertThat;

import com.encircle360.oss.bankbote.account.AccountKey;
import com.encircle360.oss.bankbote.config.BankboteProperties.Account;
import com.encircle360.oss.bankbote.config.BankboteProperties.Hibiscus;
import com.encircle360.oss.bankbote.config.BankboteProperties.Merchant;
import com.encircle360.oss.bankbote.config.BankboteProperties.Organization;
import com.encircle360.oss.bankbote.config.BankboteProperties.PayPal;
import com.encircle360.oss.bankbote.config.BankboteProperties.Qonto;
import com.encircle360.oss.bankbote.config.BankboteProperties.Statements;
import com.encircle360.oss.bankbote.config.BankboteProperties.Target;
import com.encircle360.oss.bankbote.delivery.AccountReport;
import com.encircle360.oss.bankbote.delivery.RunCoordinator;
import com.encircle360.oss.bankbote.delivery.RunReport;
import com.encircle360.oss.bankbote.delivery.UnmappedAccount;
import com.encircle360.oss.bankbote.qonto.QontoClient;
import com.encircle360.oss.bankbote.testing.FakeErpNext;
import com.encircle360.oss.bankbote.testing.FakeHibiscus;
import com.encircle360.oss.bankbote.testing.FakeHttpServer.Response;
import com.encircle360.oss.bankbote.testing.FakeQonto;
import com.encircle360.oss.bankbote.testing.TestCertificate;
import java.io.IOException;
import java.net.URI;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Clock;
import java.time.Duration;
import java.time.Instant;
import java.time.LocalDate;
import java.time.ZoneId;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import org.springframework.boot.context.properties.bind.Binder;
import org.springframework.boot.context.properties.source.ConfigurationPropertySources;
import org.springframework.core.env.StandardEnvironment;
import org.springframework.core.env.SystemEnvironmentPropertySource;
import org.springframework.util.unit.DataSize;

/** The configuration of Qonto organizations as sources, its start checks and its binding. */
class QontoConfigurationTest {

  static final String A1 = "DE17123456780000000001";
  static final String A2 = "DE87123456780000000002";
  static final String A3 = "DE60123456780000000003";
  static final String M1 = "AB2CDEFGH3JMN";
  private static final Clock CLOCK =
      Clock.fixed(Instant.parse("2026-11-27T09:00:00Z"), ZoneId.of("Europe/Berlin"));
  private static final Duration TEN = Duration.ofSeconds(10);

  @TempDir Path dir;
  private Path pem;
  private Path file;

  @BeforeEach
  void files() throws IOException {
    pem = TestCertificate.create(dir, "hibiscus").pem();
    file = Files.writeString(dir.resolve("secret"), "x");
  }

  private Hibiscus hibiscus() {
    return new Hibiscus(URI.create("https://127.0.0.1:8080"), pem, "admin", file, TEN, TEN);
  }

  private Organization organization(String name) {
    return new Organization(name, file, file);
  }

  private Qonto qonto(URI url, Path authorities, Organization... organizations) {
    return new Qonto(url, authorities, List.of(organizations), TEN, TEN, TEN, "enforce");
  }

  private Qonto qonto(Organization... organizations) {
    return qonto(QontoClient.PRODUCTION, null, organizations);
  }

  private BankboteProperties properties(
      Hibiscus hibiscus,
      PayPal paypal,
      Qonto qonto,
      List<Account> accounts,
      Statements statements) {
    return new BankboteProperties(
        14,
        null,
        "Europe/Berlin",
        "-",
        Duration.ZERO,
        hibiscus,
        List.of(
            new Target(
                "company-a",
                URI.create("https://erp-a.example.com"),
                file,
                file,
                null,
                false,
                TEN,
                TEN)),
        accounts,
        statements,
        paypal,
        qonto);
  }

  /** Qonto alone with one account at the organization {@code company-a}. */
  private BankboteProperties properties(Qonto qonto) {
    return properties(null, null, qonto, List.of(atQonto(A1, "company-a")), null);
  }

  private static Account atQonto(String iban, String organization) {
    return Account.atQonto(iban, organization, "company-a");
  }

  private List<String> problems(BankboteProperties properties) {
    return ConfigurationCheck.problems(properties, CLOCK);
  }

  @Test
  void acceptsQontoAloneAndBesideHibiscusAndPayPal() {
    Qonto qonto = qonto(organization("company-a"), organization("company-b"));
    PayPal paypal =
        new PayPal(
            URI.create("https://api-m.sandbox.paypal.com"),
            null,
            List.of(new Merchant(M1, file, file)),
            TEN,
            TEN,
            TEN,
            "enforce");
    List<Account> atQonto = List.of(atQonto(A1, "company-a"), atQonto(A2, "company-b"));
    List<Account> all =
        List.of(
            atQonto(A1, "company-a"),
            atQonto(A2, "company-b"),
            new Account(A3, "company-a"),
            new Account(null, M1, "EUR", "company-a"));

    assertThat(problems(properties(null, null, qonto, atQonto, null))).isEmpty();
    assertThat(problems(properties(hibiscus(), null, qonto, all.subList(0, 3), null))).isEmpty();
    assertThat(
            problems(
                properties(null, paypal, qonto, List.of(all.get(0), all.get(1), all.get(3)), null)))
        .isEmpty();
    assertThat(problems(properties(hibiscus(), paypal, qonto, all, null))).isEmpty();
  }

  @Test
  void anAccountWithIbanBelongsToTheOrganizationItNamesOrToHibiscusServer() {
    Qonto qonto = qonto(organization("company-a"));

    assertThat(
            problems(
                properties(
                    null,
                    null,
                    qonto,
                    List.of(atQonto(A1, "company-a"), new Account(A2, "company-a")),
                    null)))
        .containsExactly(
            "bankbote.accounts[1] (DE87…0002) is an account with IBAN and without qonto, which"
                + " needs bankbote.hibiscus");
    assertThat(
            problems(
                properties(
                    hibiscus(),
                    null,
                    qonto,
                    List.of(atQonto(A1, "company-a"), atQonto(A2, "company-b")),
                    null)))
        .containsExactly(
            "bankbote.accounts[1] (DE87…0002) names an organization that"
                + " bankbote.qonto.organizations does not configure");
    assertThat(
            problems(properties(hibiscus(), null, null, List.of(atQonto(A1, "company-a")), null)))
        .containsExactly(
            "bankbote.accounts[0] (DE17…0001) names an organization that"
                + " bankbote.qonto.organizations does not configure");
  }

  @Test
  void refusesAnOrganizationWithoutAnAccountAndAnIbanMappedTwice() {
    assertThat(
            problems(
                properties(
                    hibiscus(),
                    null,
                    qonto(organization("company-a"), organization("company-b")),
                    List.of(atQonto(A1, "company-a"), new Account(A2, "company-a")),
                    null)))
        .containsExactly(
            "bankbote.qonto.organizations[1] (company-b) has no account in" + " bankbote.accounts");
    assertThat(
            problems(
                properties(
                    hibiscus(),
                    null,
                    qonto(organization("company-a"), organization("company-b")),
                    List.of(
                        atQonto(A1, "company-a"),
                        atQonto(A1, "company-b"),
                        new Account(A1, "company-a")),
                    null)))
        .containsExactly("bankbote.accounts: the account DE17…0001 is mapped 3 times");
  }

  @Test
  void refusesQontoOnAPayPalAccountAndACurrencyOnAQontoAccount() {
    PayPal paypal =
        new PayPal(
            URI.create("https://api-m.sandbox.paypal.com"),
            null,
            List.of(new Merchant(M1, file, file)),
            TEN,
            TEN,
            TEN,
            "enforce");

    assertThat(
            problems(
                properties(
                    null,
                    paypal,
                    qonto(organization("company-a")),
                    List.of(
                        atQonto(A1, "company-a"),
                        new Account(null, M1, "EUR", "company-a", "company-a"),
                        new Account(A2, null, "EUR", "company-a", "company-a"),
                        new Account(A3, M1, "EUR", "company-a", "company-a")),
                    null)))
        .containsExactly(
            "bankbote.accounts[1].qonto belongs to an account with IBAN only",
            "bankbote.accounts[2].currency belongs to a PayPal or Stripe account only",
            "bankbote.accounts[3] has both iban and paypal; an account has exactly one");
  }

  @Test
  void anAccountKnownByItsAccountNumberIsNeverOneOfQontoAndNeedsHibiscusServer() {
    Account atQonto =
        new Account(null, "9999123456780001", null, null, "company-a", "company-a", null);
    Account card = Account.withNumber("9999123456780002", "company-a");
    Qonto qonto = qonto(organization("company-a"));

    assertThat(
            problems(
                properties(
                    null, null, qonto, List.of(atQonto(A1, "company-a"), atQonto, card), null)))
        .containsExactly(
            "bankbote.accounts[1].qonto belongs to an account with IBAN only",
            "bankbote.accounts[2] (99…02) is an account with account number, which needs"
                + " bankbote.hibiscus");
    assertThat(
            problems(
                properties(hibiscus(), null, qonto, List.of(atQonto(A1, "company-a"), card), null)))
        .isEmpty();
  }

  @Test
  void theStatementsNeedHibiscusServerAndNoSourceAtAllIsRefused() throws IOException {
    Path statements = Files.createDirectory(dir.resolve("statements"));

    assertThat(
            problems(
                properties(
                    null,
                    null,
                    qonto(organization("company-a")),
                    List.of(atQonto(A1, "company-a")),
                    new Statements(
                        statements,
                        "Home/Kontoauszüge",
                        DataSize.ofMegabytes(20),
                        List.of("pdf")))))
        .containsExactly("bankbote.statements needs bankbote.hibiscus");
    assertThat(problems(properties(null, null, null, List.of(new Account(A1, "company-a")), null)))
        .containsExactly("bankbote.hibiscus is missing");
  }

  @Test
  void acceptsAnotherHostOnlyWithOwnAuthoritiesAndNeverPlainHttpOrAPath() throws IOException {
    Path authority = TestCertificate.create(dir, "authority").pem();
    Organization organization = organization("company-a");

    assertThat(
            problems(
                properties(qonto(URI.create("https://qonto.example.com"), null, organization))))
        .containsExactly(
            "bankbote.qonto.url must be https://thirdparty.qonto.com unless"
                + " bankbote.qonto.certificate-authorities is set");
    assertThat(
            problems(
                properties(
                    qonto(
                        URI.create("https://thirdparty-sandbox.staging.qonto.co"),
                        null,
                        organization))))
        .containsExactly(
            "bankbote.qonto.url must be https://thirdparty.qonto.com unless"
                + " bankbote.qonto.certificate-authorities is set");
    assertThat(
            problems(
                properties(qonto(URI.create("https://127.0.0.1:8443"), authority, organization))))
        .isEmpty();
    assertThat(
            problems(
                properties(qonto(URI.create("https://thirdparty.qonto.com/"), null, organization))))
        .isEmpty();
    assertThat(
            problems(
                properties(
                    qonto(
                        URI.create("http://127.0.0.1:8443/v2?x=1"),
                        dir.resolve("missing.pem"),
                        organization))))
        .containsExactly(
            "bankbote.qonto.url must use https",
            "bankbote.qonto.url must not carry user info, a query or a fragment",
            "bankbote.qonto.url must not carry a path",
            "bankbote.qonto.certificate-authorities: certificate file "
                + dir.resolve("missing.pem")
                + " cannot be read");
    assertThat(problems(properties(qonto((URI) null, null, organization))))
        .containsExactly("bankbote.qonto.url is missing");
  }

  @Test
  void refusesQontoWithoutOrganizationsAndBrokenOrganizations() {
    assertThat(problems(properties(qonto())))
        .containsExactly(
            "bankbote.qonto.organizations is empty",
            "bankbote.accounts[0] (DE17…0001) names an organization that"
                + " bankbote.qonto.organizations does not configure");
    assertThat(
            problems(
                properties(
                    hibiscus(),
                    null,
                    new Qonto(QontoClient.PRODUCTION, null, null, TEN, TEN, null, null),
                    List.of(new Account(A1, "company-a")),
                    null)))
        .containsExactly(
            "bankbote.qonto.organizations is empty",
            "bankbote.qonto.rate-limit-wait must not be negative",
            "bankbote.qonto.balance-check is none of enforce, report and off: null");

    Qonto broken =
        new Qonto(
            QontoClient.PRODUCTION,
            null,
            List.of(
                organization("company-a"),
                organization("company-a"),
                organization("Company B"),
                new Organization(null, dir.resolve("none"), null),
                organization("x".repeat(64)),
                organization("company-b")),
            Duration.ZERO,
            null,
            Duration.ofSeconds(-1),
            "always");

    assertThat(problems(properties(broken)))
        .containsExactly(
            "bankbote.qonto.organizations[2].name must be 1 to 63 lowercase letters, digits or"
                + " dashes",
            "bankbote.qonto.organizations[3].name must be 1 to 63 lowercase letters, digits or"
                + " dashes",
            "bankbote.qonto.organizations[3].login-file: secret file "
                + dir.resolve("none")
                + " cannot be read",
            "bankbote.qonto.organizations[3].secret-key-file: no secret file configured",
            "bankbote.qonto.organizations[4].name must be 1 to 63 lowercase letters, digits or"
                + " dashes",
            "bankbote.qonto.organizations: the name company-a is used 2 times",
            "bankbote.qonto.connect-timeout must be positive",
            "bankbote.qonto.request-timeout must be positive",
            "bankbote.qonto.rate-limit-wait must not be negative",
            "bankbote.qonto.balance-check is none of enforce, report and off: always",
            "bankbote.qonto.organizations[5] (company-b) has no account in bankbote.accounts");
  }

  @Test
  void buildsTheCoordinatorWithQontoAloneAndBesideHibiscus() throws IOException {
    Path authority = TestCertificate.create(dir, "authority").pem();
    BankboteProperties alone =
        properties(qonto(URI.create("https://127.0.0.1:1"), authority, organization("company-a")));
    BankboteProperties beside =
        properties(
            hibiscus(),
            null,
            qonto(organization("company-a"), organization("company-b")),
            List.of(
                atQonto(A1, "company-a"), atQonto(A2, "company-b"), new Account(A3, "company-a")),
            null);

    try (RunCoordinator first = new BankboteConfiguration().runCoordinator(alone);
        RunCoordinator second = new BankboteConfiguration().runCoordinator(beside)) {
      assertThat(first.running()).isFalse();
      assertThat(second.running()).isFalse();
    }
  }

  @Test
  void anIbanGivenToAnOrganizationIsNeverDeliveredFromHibiscusServerNorHeldBackByIt()
      throws Exception {
    String password = "master-password-of-the-test";
    String login = "example-gmbh-1234";
    String secretKey = "test-secret-key-Kx42";
    String account = "018f71db-c635-78b5-b90a-ea05de98c2bf";
    LocalDate today = LocalDate.now(ZoneId.of("Europe/Berlin"));
    String yesterday = today.minusDays(1).toString();
    try (FakeHibiscus hibiscus =
            new FakeHibiscus(dir, password)
                .account("1", A1)
                .account("3", A3)
                .booked("1", "101", yesterday, "-10.00")
                .booked("3", "301", yesterday, "30.00");
        FakeQonto qonto = new FakeQonto(dir, login, secretKey);
        FakeErpNext erp =
            new FakeErpNext("key-a", "secret-a")
                .bankAccount("Qonto - A", A1, true)
                .bankAccount("Main - A", A3, true)) {
      qonto.account(account, A1);
      qonto.transaction(
          account,
          "df346899-3595-421a-8b26-000000000001",
          Instant.now().minus(Duration.ofDays(1)).toString(),
          4321,
          "credit");
      BankboteProperties properties =
          new BankboteProperties(
              14,
              null,
              "Europe/Berlin",
              "-",
              Duration.ofHours(1),
              new Hibiscus(
                  hibiscus.server().uri(),
                  hibiscus.certificate(),
                  "admin",
                  Files.writeString(dir.resolve("master-password"), password),
                  TEN,
                  TEN),
              List.of(
                  new Target(
                      "company-a",
                      erp.server().uri(),
                      Files.writeString(dir.resolve("a.key"), "key-a"),
                      Files.writeString(dir.resolve("a.secret"), "secret-a"),
                      null,
                      true,
                      TEN,
                      TEN)),
              List.of(atQonto(A1, "company-a"), new Account(A3, "company-a")),
              null,
              null,
              qonto(
                  qonto.server().uri(),
                  qonto.certificate(),
                  new Organization(
                      "company-a",
                      Files.writeString(dir.resolve("qonto-login"), login),
                      Files.writeString(dir.resolve("qonto-secret-key"), secretKey))));

      try (RunCoordinator coordinator = new BankboteConfiguration().runCoordinator(properties)) {
        RunReport first = run(coordinator);

        assertThat(erp.transactions())
            .extracting(doc -> doc.get("bank_account").asString())
            .containsExactlyInAnyOrder("Qonto - A", "Main - A");
        assertThat(erp.transactions())
            .extracting(doc -> doc.get("description").asString())
            .doesNotContain("SVWZ+Invoice 101");
        assertThat(first.unmapped())
            .containsExactly(
                new UnmappedAccount("DE17…0001", AccountKey.Kind.IBAN, "hibiscus", "1", 1));
        assertThat(first.successful()).isTrue();

        hibiscus.booked("3", "302", today.toString(), "31.00");
        qonto.answerOnce(
            Response.json(401, "{\"errors\":[{\"code\":\"authorization_token_invalid\"}]}"));
        RunReport refused = run(coordinator);

        assertThat(account(refused, "DE17…0001").error())
            .isEqualTo("the source qonto-company-a could not be read in this run");
        assertThat(account(refused, "DE60…0003").delivered()).isEqualTo(1);
        assertThat(account(refused, "DE60…0003").error()).isNull();
        assertThat(erp.transactions()).hasSize(3);
        assertThat(erp.transactions())
            .extracting(doc -> doc.get("description").asString())
            .doesNotContain("SVWZ+Invoice 101");
        assertThat(refused.successful()).isFalse();
      }
    }
  }

  private static RunReport run(RunCoordinator coordinator) throws InterruptedException {
    Optional<RunReport> before = coordinator.lastReport();
    coordinator.requestRun();
    long deadline = System.nanoTime() + Duration.ofSeconds(20).toNanos();
    while (System.nanoTime() < deadline) {
      Optional<RunReport> report = coordinator.lastReport();
      if (report.isPresent() && !report.equals(before) && !coordinator.running()) {
        return report.get();
      }
      Thread.sleep(20);
    }
    throw new AssertionError("no run ended");
  }

  private static AccountReport account(RunReport report, String masked) {
    return report.targets().stream()
        .flatMap(target -> target.accounts().stream())
        .filter(account -> account.account().equals(masked))
        .findFirst()
        .orElseThrow();
  }

  private static BankboteProperties bind(Map<String, Object> environment) {
    return new Binder(
            ConfigurationPropertySources.from(
                new SystemEnvironmentPropertySource(
                    StandardEnvironment.SYSTEM_ENVIRONMENT_PROPERTY_SOURCE_NAME, environment)))
        .bind("bankbote", BankboteProperties.class)
        .get();
  }

  @Test
  void bindsOrganizationsFromEnvironmentVariablesWithTheirDefaults() {
    BankboteProperties properties =
        bind(
            Map.of(
                "BANKBOTE_QONTO_ORGANIZATIONS_0_NAME", "company-a",
                "BANKBOTE_QONTO_ORGANIZATIONS_0_LOGIN_FILE", "/run/secrets/qonto-a/login",
                "BANKBOTE_QONTO_ORGANIZATIONS_0_SECRET_KEY_FILE", "/run/secrets/qonto-a/secret-key",
                "BANKBOTE_QONTO_ORGANIZATIONS_1_NAME", "company-b",
                "BANKBOTE_QONTO_ORGANIZATIONS_1_LOGIN_FILE", "/run/secrets/qonto-b/login",
                "BANKBOTE_QONTO_ORGANIZATIONS_1_SECRET_KEY_FILE", "/run/secrets/qonto-b/secret-key",
                "BANKBOTE_ACCOUNTS_0_IBAN", A1,
                "BANKBOTE_ACCOUNTS_0_QONTO", "company-a",
                "BANKBOTE_ACCOUNTS_0_TARGET", "company-a"));
    BankboteProperties none = bind(Map.of("BANKBOTE_LOOKBACK_DAYS", "7"));

    assertThat(properties.qonto())
        .isEqualTo(
            new Qonto(
                URI.create("https://thirdparty.qonto.com"),
                null,
                List.of(
                    new Organization(
                        "company-a",
                        Path.of("/run/secrets/qonto-a/login"),
                        Path.of("/run/secrets/qonto-a/secret-key")),
                    new Organization(
                        "company-b",
                        Path.of("/run/secrets/qonto-b/login"),
                        Path.of("/run/secrets/qonto-b/secret-key"))),
                Duration.ofSeconds(10),
                Duration.ofSeconds(60),
                Duration.ofSeconds(60),
                "enforce"));
    assertThat(properties.accounts())
        .containsExactly(new Account(A1, null, null, "company-a", "company-a"));
    assertThat(properties.hibiscus()).isNull();
    assertThat(properties.paypal()).isNull();
    assertThat(none.qonto()).isNull();
  }

  @Test
  void theConfigurationWithoutQontoHasNone() {
    BankboteProperties properties =
        new BankboteProperties(
            14,
            null,
            "Europe/Berlin",
            "-",
            Duration.ZERO,
            hibiscus(),
            List.of(),
            List.of(),
            null,
            null);

    assertThat(properties.qonto()).isNull();
  }
}
