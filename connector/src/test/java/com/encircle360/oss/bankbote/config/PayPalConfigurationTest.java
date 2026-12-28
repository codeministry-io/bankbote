package com.encircle360.oss.bankbote.config;

import static org.assertj.core.api.Assertions.assertThat;

import com.encircle360.oss.bankbote.config.BankboteProperties.Account;
import com.encircle360.oss.bankbote.config.BankboteProperties.Hibiscus;
import com.encircle360.oss.bankbote.config.BankboteProperties.Merchant;
import com.encircle360.oss.bankbote.config.BankboteProperties.PayPal;
import com.encircle360.oss.bankbote.config.BankboteProperties.Statements;
import com.encircle360.oss.bankbote.config.BankboteProperties.Target;
import com.encircle360.oss.bankbote.delivery.RunCoordinator;
import com.encircle360.oss.bankbote.testing.TestCertificate;
import java.io.IOException;
import java.net.URI;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Clock;
import java.time.Duration;
import java.time.Instant;
import java.time.ZoneId;
import java.util.List;
import java.util.Map;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import org.springframework.boot.context.properties.bind.Binder;
import org.springframework.boot.context.properties.source.ConfigurationPropertySources;
import org.springframework.core.env.StandardEnvironment;
import org.springframework.core.env.SystemEnvironmentPropertySource;
import org.springframework.util.unit.DataSize;

/** The configuration of PayPal business accounts as sources, its start checks and its binding. */
class PayPalConfigurationTest {

  static final String M1 = "AB2CDEFGH3JMN";
  static final String M2 = "CD2EFGHJK3LMN";
  static final String A1 = "DE17123456780000000001";
  private static final Clock CLOCK =
      Clock.fixed(Instant.parse("2026-11-27T09:00:00Z"), ZoneId.of("Europe/Berlin"));
  private static final Duration TEN = Duration.ofSeconds(10);
  private static final URI SANDBOX = URI.create("https://api-m.sandbox.paypal.com");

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

  private Merchant merchant(String id) {
    return new Merchant(id, file, file);
  }

  private PayPal paypal(URI url, Path authorities, String check, Merchant... merchants) {
    return new PayPal(url, authorities, List.of(merchants), TEN, TEN, TEN, check);
  }

  private PayPal paypal(Merchant... merchants) {
    return paypal(SANDBOX, null, "enforce", merchants);
  }

  private static Account paypalAccount(String merchant, String currency, String target) {
    return new Account(null, merchant, currency, target);
  }

  private BankboteProperties properties(
      Hibiscus hibiscus, PayPal paypal, List<Account> accounts, Statements statements) {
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
                TEN),
            new Target(
                "company-b",
                URI.create("https://erp-b.example.com"),
                file,
                file,
                null,
                false,
                TEN,
                TEN)),
        accounts,
        statements,
        paypal);
  }

  private List<String> problems(BankboteProperties properties) {
    return ConfigurationCheck.problems(properties, CLOCK);
  }

  @Test
  void acceptsPayPalAloneAndBesideHibiscus() {
    PayPal paypal = paypal(merchant(M1), merchant(M2));
    List<Account> accounts =
        List.of(
            paypalAccount(M1, "EUR", "company-a"),
            paypalAccount(M1, "USD", "company-a"),
            paypalAccount(M2, "EUR", "company-b"));

    assertThat(problems(properties(null, paypal, accounts, null))).isEmpty();
    assertThat(
            problems(
                properties(
                    hibiscus(),
                    paypal,
                    List.of(
                        new Account(A1, "company-a"),
                        paypalAccount(M1, "EUR", "company-a"),
                        paypalAccount(M2, "EUR", "company-b")),
                    null)))
        .isEmpty();
    assertThat(
            problems(
                properties(
                    null,
                    paypal(
                        com.encircle360.oss.bankbote.paypal.PayPalClient.LIVE,
                        null,
                        "report",
                        merchant(M1)),
                    List.of(paypalAccount(M1, "JPY", "company-a")),
                    null)))
        .isEmpty();
  }

  @Test
  void acceptsAnotherHostOnlyWithOwnAuthoritiesAndNeverPlainHttpOrAPath() throws IOException {
    Path authority = TestCertificate.create(dir, "authority").pem();
    List<Account> accounts = List.of(paypalAccount(M1, "EUR", "company-a"));

    assertThat(
            problems(
                properties(
                    null,
                    paypal(URI.create("https://paypal.example.com"), null, "off", merchant(M1)),
                    accounts,
                    null)))
        .containsExactly(
            "bankbote.paypal.url must be https://api-m.paypal.com or"
                + " https://api-m.sandbox.paypal.com unless bankbote.paypal.certificate-authorities"
                + " is set");
    assertThat(
            problems(
                properties(
                    null,
                    paypal(
                        URI.create("https://127.0.0.1:8443"), authority, "enforce", merchant(M1)),
                    accounts,
                    null)))
        .isEmpty();
    assertThat(
            problems(
                properties(
                    null,
                    paypal(
                        URI.create("http://127.0.0.1:8443/v1?x=1"),
                        dir.resolve("missing.pem"),
                        "enforce",
                        merchant(M1)),
                    accounts,
                    null)))
        .containsExactly(
            "bankbote.paypal.url must use https",
            "bankbote.paypal.url must not carry user info, a query or a fragment",
            "bankbote.paypal.url must not carry a path",
            "bankbote.paypal.certificate-authorities: certificate file "
                + dir.resolve("missing.pem")
                + " cannot be read");
    assertThat(
            problems(properties(null, paypal(null, null, "enforce", merchant(M1)), accounts, null)))
        .containsExactly("bankbote.paypal.url is missing");
  }

  @Test
  void acceptsATrailingSlashAndRefusesWhatIsLeftOut() {
    List<Account> accounts = List.of(paypalAccount(M1, "EUR", "company-a"));

    assertThat(
            problems(
                properties(
                    null,
                    paypal(
                        URI.create("https://api-m.sandbox.paypal.com/"),
                        null,
                        "enforce",
                        merchant(M1)),
                    accounts,
                    null)))
        .isEmpty();
    assertThat(
            problems(
                properties(
                    null, new PayPal(SANDBOX, null, null, TEN, TEN, null, null), accounts, null)))
        .containsExactly(
            "bankbote.paypal.merchants is empty",
            "bankbote.paypal.rate-limit-wait must not be negative",
            "bankbote.paypal.balance-check is none of enforce, report and off: null",
            "bankbote.accounts[0] (PAYPAL:AB…MN:EUR) names a merchant that"
                + " bankbote.paypal.merchants does not configure");
    assertThat(problems(properties(null, paypal(new Merchant(null, file, file)), accounts, null)))
        .contains(
            "bankbote.paypal.merchants[0].merchant-id is not a PayPal merchant id: 13 characters"
                + " of A to Z without I and O and of 2 to 9");
  }

  @Test
  void refusesBrokenMerchants() {
    PayPal paypal =
        new PayPal(
            SANDBOX,
            null,
            List.of(
                merchant(M1),
                merchant(M1),
                merchant("ab2cdefgh3jmn"),
                new Merchant("IB2CDEFGH3JMN", dir.resolve("none"), null),
                merchant(M2)),
            Duration.ZERO,
            null,
            Duration.ofSeconds(-1),
            "always");

    assertThat(
            problems(
                properties(
                    null,
                    paypal,
                    List.of(
                        paypalAccount(M1, "EUR", "company-a"),
                        paypalAccount(M2, "EUR", "company-b")),
                    null)))
        .containsExactly(
            "bankbote.paypal.merchants[2].merchant-id is not a PayPal merchant id: 13 characters"
                + " of A to Z without I and O and of 2 to 9",
            "bankbote.paypal.merchants[3].merchant-id is not a PayPal merchant id: 13 characters"
                + " of A to Z without I and O and of 2 to 9",
            "bankbote.paypal.merchants[3].client-id-file: secret file "
                + dir.resolve("none")
                + " cannot be read",
            "bankbote.paypal.merchants[3].client-secret-file: no secret file configured",
            "bankbote.paypal.merchants: the merchant AB…MN is configured 2 times",
            "bankbote.paypal.connect-timeout must be positive",
            "bankbote.paypal.request-timeout must be positive",
            "bankbote.paypal.rate-limit-wait must not be negative",
            "bankbote.paypal.balance-check is none of enforce, report and off: always");
  }

  @Test
  void refusesPayPalWithoutMerchantsAndAMerchantWithoutAnAccount() {
    assertThat(
            problems(
                properties(null, paypal(), List.of(paypalAccount(M1, "EUR", "company-a")), null)))
        .containsExactly(
            "bankbote.paypal.merchants is empty",
            "bankbote.accounts[0] (PAYPAL:AB…MN:EUR) names a merchant that"
                + " bankbote.paypal.merchants does not configure");
    assertThat(
            problems(
                properties(
                    null,
                    paypal(merchant(M1), merchant(M2)),
                    List.of(paypalAccount(M1, "EUR", "company-a")),
                    null)))
        .containsExactly(
            "bankbote.paypal.merchants[1] (CD…MN) has no account in bankbote.accounts");
  }

  @Test
  void refusesBrokenPayPalAccounts() {
    assertThat(
            problems(
                properties(
                    hibiscus(),
                    paypal(merchant(M1)),
                    List.of(
                        new Account(A1, M1, "EUR", "company-a"),
                        paypalAccount("NOT-AN-ID", "EUR", "company-a"),
                        paypalAccount(M1, null, "company-a"),
                        paypalAccount(M1, "eur", "company-a"),
                        paypalAccount(M1, "XAU", "company-a"),
                        paypalAccount(M1, "ZZZ", "company-a"),
                        new Account(A1, null, "EUR", "company-a"),
                        paypalAccount(M1, "EUR", "company-a"),
                        paypalAccount(M1, "EUR", "company-b"),
                        paypalAccount(M1, "USD", "company-c"),
                        paypalAccount(M1, "GBP", null)),
                    null)))
        .containsExactly(
            "bankbote.accounts[0] has both iban and paypal; an account has exactly one",
            "bankbote.accounts[1].paypal is not a PayPal merchant id: 13 characters of A to Z"
                + " without I and O and of 2 to 9",
            "bankbote.accounts[2].currency is missing",
            "bankbote.accounts[3].currency is not an ISO 4217 currency code with a fixed number of"
                + " decimals: eur",
            "bankbote.accounts[4].currency is not an ISO 4217 currency code with a fixed number of"
                + " decimals: XAU",
            "bankbote.accounts[5].currency is not an ISO 4217 currency code with a fixed number of"
                + " decimals: ZZZ",
            "bankbote.accounts[6].currency belongs to a PayPal or Stripe account only",
            "bankbote.accounts[9] (PAYPAL:AB…MN:USD) is mapped to the unknown target company-c",
            "bankbote.accounts[10].target is missing",
            "bankbote.accounts: the account PAYPAL:AB…MN:EUR is mapped 2 times");
  }

  @Test
  void anAccountHasEitherAnAccountNumberOrAPayPalMerchant() {
    assertThat(
            problems(
                properties(
                    hibiscus(),
                    paypal(merchant(M1)),
                    List.of(
                        new Account(null, "9999123456780001", M1, "EUR", "company-a", null, null),
                        paypalAccount(M1, "EUR", "company-a")),
                    null)))
        .containsExactly(
            "bankbote.accounts[0] has both account-number and paypal; an account has exactly"
                + " one");
  }

  @Test
  void anAccountWithAccountNumberNeedsHibiscusServer() {
    assertThat(
            problems(
                properties(
                    null,
                    paypal(merchant(M1)),
                    List.of(
                        Account.withNumber("9999123456780001", "company-a"),
                        paypalAccount(M1, "EUR", "company-a")),
                    null)))
        .containsExactly(
            "bankbote.accounts[0] (99…01) is an account with account number, which needs"
                + " bankbote.hibiscus");
  }

  @Test
  void anAccountWithIbanAndTheStatementsNeedHibiscusServer() throws IOException {
    Path statements = Files.createDirectory(dir.resolve("statements"));

    assertThat(
            problems(
                properties(
                    null,
                    paypal(merchant(M1)),
                    List.of(new Account(A1, "company-a"), paypalAccount(M1, "EUR", "company-a")),
                    new Statements(
                        statements,
                        "Home/Kontoauszüge",
                        DataSize.ofMegabytes(20),
                        List.of("pdf")))))
        .containsExactly(
            "bankbote.accounts[0] (DE17…0001) is an account with IBAN, which needs"
                + " bankbote.hibiscus",
            "bankbote.statements needs bankbote.hibiscus");
    assertThat(problems(properties(null, null, List.of(new Account(A1, "company-a")), null)))
        .containsExactly("bankbote.hibiscus is missing");
  }

  @Test
  void buildsTheCoordinatorWithPayPalAloneAndBesideHibiscus() throws IOException {
    Path authority = TestCertificate.create(dir, "authority").pem();
    BankboteProperties alone =
        properties(
            null,
            paypal(URI.create("https://127.0.0.1:1"), authority, "report", merchant(M1)),
            List.of(paypalAccount(M1, "EUR", "company-a")),
            null);
    BankboteProperties beside =
        properties(
            hibiscus(),
            paypal(merchant(M1), merchant("AB3CDEFGH4JMN")),
            List.of(
                new Account(A1, "company-a"),
                paypalAccount(M1, "EUR", "company-a"),
                paypalAccount("AB3CDEFGH4JMN", "EUR", "company-b")),
            null);

    try (RunCoordinator first = new BankboteConfiguration().runCoordinator(alone);
        RunCoordinator second = new BankboteConfiguration().runCoordinator(beside)) {
      assertThat(first.running()).isFalse();
      assertThat(second.running()).isFalse();
    }
  }

  @Test
  void namesEachMerchantByItsMaskAndAMaskThatTwoShareByItsPositionToo() {
    assertThat(BankboteConfiguration.sourceNames(List.of(M1, M2, "AB3CDEFGH4JMN", "AB4CDEFGH5JMN")))
        .containsExactly("paypal-AB…MN", "paypal-CD…MN", "paypal-AB…MN-3", "paypal-AB…MN-4");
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
  void bindsMerchantsAndAccountsFromEnvironmentVariablesWithTheirDefaults() {
    BankboteProperties properties =
        bind(
            Map.of(
                "BANKBOTE_PAYPAL_MERCHANTS_0_MERCHANT_ID", M1,
                "BANKBOTE_PAYPAL_MERCHANTS_0_CLIENT_ID_FILE", "/run/secrets/paypal-a/client-id",
                "BANKBOTE_PAYPAL_MERCHANTS_0_CLIENT_SECRET_FILE",
                    "/run/secrets/paypal-a/client-secret",
                "BANKBOTE_ACCOUNTS_0_IBAN", A1,
                "BANKBOTE_ACCOUNTS_0_TARGET", "company-a",
                "BANKBOTE_ACCOUNTS_1_PAYPAL", M1,
                "BANKBOTE_ACCOUNTS_1_CURRENCY", "EUR",
                "BANKBOTE_ACCOUNTS_1_TARGET", "company-a"));
    BankboteProperties none = bind(Map.of("BANKBOTE_LOOKBACK_DAYS", "7"));

    assertThat(properties.paypal())
        .isEqualTo(
            new PayPal(
                com.encircle360.oss.bankbote.paypal.PayPalClient.LIVE,
                null,
                List.of(
                    new Merchant(
                        M1,
                        Path.of("/run/secrets/paypal-a/client-id"),
                        Path.of("/run/secrets/paypal-a/client-secret"))),
                Duration.ofSeconds(10),
                Duration.ofSeconds(60),
                Duration.ofSeconds(60),
                "enforce"));
    assertThat(properties.accounts())
        .containsExactly(new Account(A1, "company-a"), new Account(null, M1, "EUR", "company-a"));
    assertThat(none.paypal()).isNull();
  }
}
