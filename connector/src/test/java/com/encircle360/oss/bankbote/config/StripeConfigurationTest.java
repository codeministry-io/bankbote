package com.encircle360.oss.bankbote.config;

import static org.assertj.core.api.Assertions.assertThat;

import com.encircle360.oss.bankbote.config.BankboteProperties.Account;
import com.encircle360.oss.bankbote.config.BankboteProperties.Hibiscus;
import com.encircle360.oss.bankbote.config.BankboteProperties.Merchant;
import com.encircle360.oss.bankbote.config.BankboteProperties.PayPal;
import com.encircle360.oss.bankbote.config.BankboteProperties.Stripe;
import com.encircle360.oss.bankbote.config.BankboteProperties.StripeAccount;
import com.encircle360.oss.bankbote.config.BankboteProperties.Target;
import com.encircle360.oss.bankbote.delivery.RunCoordinator;
import com.encircle360.oss.bankbote.stripe.StripeClient;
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

/** The configuration of Stripe accounts as sources, its start checks and its binding. */
class StripeConfigurationTest {

  static final String S1 = "acct_1Ab2Cd3Ef4Gh5Jk6";
  static final String S2 = "acct_9Zy8Xw7Vu6Ts5Rq4";
  static final String M1 = "AB2CDEFGH3JMN";
  static final String A1 = "DE17123456780000000001";
  private static final Clock CLOCK =
      Clock.fixed(Instant.parse("2026-12-15T09:00:00Z"), ZoneId.of("Europe/Berlin"));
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

  private StripeAccount account(String id) {
    return new StripeAccount(id, file);
  }

  private Stripe stripe(URI url, Path authorities, StripeAccount... accounts) {
    return new Stripe(url, authorities, List.of(accounts), TEN, TEN, TEN, false);
  }

  private Stripe stripe(StripeAccount... accounts) {
    return stripe(StripeClient.LIVE, null, accounts);
  }

  private static Account stripeAccount(String id, String currency, String target) {
    return Account.atStripe(id, currency, target);
  }

  private BankboteProperties properties(
      Hibiscus hibiscus, PayPal paypal, Stripe stripe, List<Account> accounts) {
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
        null,
        paypal,
        null,
        null,
        stripe);
  }

  private List<String> problems(BankboteProperties properties) {
    return ConfigurationCheck.problems(properties, CLOCK);
  }

  @Test
  void acceptsStripeAloneAndBesideTheOtherSources() {
    Stripe stripe = stripe(account(S1), account(S2));
    PayPal paypal =
        new PayPal(
            com.encircle360.oss.bankbote.paypal.PayPalClient.LIVE,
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
                    null,
                    stripe,
                    List.of(
                        stripeAccount(S1, "EUR", "company-a"),
                        stripeAccount(S1, "JPY", "company-a"),
                        stripeAccount(S2, "EUR", "company-b")))))
        .isEmpty();
    assertThat(
            problems(
                properties(
                    hibiscus(),
                    paypal,
                    stripe,
                    List.of(
                        new Account(A1, "company-a"),
                        new Account(null, M1, "EUR", "company-a"),
                        stripeAccount(S1, "EUR", "company-a"),
                        stripeAccount(S2, "EUR", "company-b")))))
        .isEmpty();
  }

  @Test
  void acceptsAnotherHostOnlyWithOwnAuthoritiesAndNeverPlainHttpOrAPath() throws IOException {
    Path authority = TestCertificate.create(dir, "authority").pem();
    List<Account> accounts = List.of(stripeAccount(S1, "EUR", "company-a"));

    assertThat(
            problems(
                properties(
                    null,
                    null,
                    stripe(URI.create("https://stripe.example.com"), null, account(S1)),
                    accounts)))
        .containsExactly(
            "bankbote.stripe.url must be https://api.stripe.com unless"
                + " bankbote.stripe.certificate-authorities is set");
    assertThat(
            problems(
                properties(
                    null,
                    null,
                    stripe(URI.create("https://127.0.0.1:8443/"), authority, account(S1)),
                    accounts)))
        .isEmpty();
    assertThat(
            problems(
                properties(
                    null,
                    null,
                    stripe(
                        URI.create("http://127.0.0.1:8443/v1?x=1"),
                        dir.resolve("missing.pem"),
                        account(S1)),
                    accounts)))
        .containsExactly(
            "bankbote.stripe.url must use https",
            "bankbote.stripe.url must not carry user info, a query or a fragment",
            "bankbote.stripe.url must not carry a path",
            "bankbote.stripe.certificate-authorities: certificate file "
                + dir.resolve("missing.pem")
                + " cannot be read");
    assertThat(problems(properties(null, null, stripe((URI) null, null, account(S1)), accounts)))
        .containsExactly("bankbote.stripe.url is missing");
  }

  @Test
  void refusesWhatIsLeftOutOrMakesNoSense() {
    List<Account> accounts = List.of(stripeAccount(S1, "EUR", "company-a"));

    assertThat(problems(properties(null, null, stripe(), accounts)))
        .containsExactly(
            "bankbote.stripe.accounts is empty",
            "bankbote.accounts[0] (STRIPE:1A…K6:EUR) names an account that"
                + " bankbote.stripe.accounts does not configure");
    assertThat(
            problems(
                properties(
                    null,
                    null,
                    new Stripe(
                        StripeClient.LIVE,
                        null,
                        List.of(
                            account(S1),
                            account("1Ab2Cd3Ef4Gh5Jk6"),
                            account(S1),
                            new StripeAccount(S2, dir.resolve("missing"))),
                        Duration.ZERO,
                        null,
                        Duration.ofSeconds(-1),
                        true),
                    List.of(
                        stripeAccount(S1, "EUR", "company-a"),
                        stripeAccount(S2, "EUR", "company-b")))))
        .containsExactly(
            "bankbote.stripe.accounts[1].account-id is not a Stripe account id: acct_ and 1 to 19"
                + " letters and digits",
            "bankbote.stripe.accounts[3].api-key-file: secret file "
                + dir.resolve("missing")
                + " cannot be read",
            "bankbote.stripe.accounts: the account 1A…k6 is configured 2 times",
            "bankbote.stripe.connect-timeout must be positive",
            "bankbote.stripe.request-timeout must be positive",
            "bankbote.stripe.rate-limit-wait must not be negative");
    assertThat(
            problems(
                properties(
                    null,
                    null,
                    new Stripe(StripeClient.LIVE, null, null, TEN, TEN, null, false),
                    accounts)))
        .contains("bankbote.stripe.rate-limit-wait must not be negative");
  }

  @Test
  void everyStripeAccountNeedsAnAccountAndEveryAccountItsStripeAccountAndCurrency() {
    assertThat(
            problems(
                properties(
                    hibiscus(),
                    null,
                    stripe(account(S1), account(S2), account("acct_")),
                    List.of(
                        stripeAccount(S1, "EUR", "company-a"),
                        stripeAccount(S1, "EUR", "company-b"),
                        new Account(A1, null, "EUR", "company-a", null, S1),
                        new Account(null, M1, "EUR", "company-a", null, S1),
                        stripeAccount("acct_", "EUR", "company-a"),
                        stripeAccount(S1, null, "company-a"),
                        stripeAccount(S1, "EURO", "company-a"),
                        stripeAccount(S1, "XXX", "company-a"),
                        stripeAccount("acct_1Unknown", "EUR", "company-a"),
                        new Account(A1, null, "EUR", "company-a"),
                        stripeAccount(S1, "USD", "company-c"),
                        stripeAccount(S1, "GBP", null)))))
        .containsExactly(
            "bankbote.stripe.accounts[2].account-id is not a Stripe account id: acct_ and 1 to 19"
                + " letters and digits",
            "bankbote.accounts[2] has more than one of iban, paypal and stripe; an account has"
                + " exactly one",
            "bankbote.accounts[3] has more than one of iban, paypal and stripe; an account has"
                + " exactly one",
            "bankbote.accounts[4].stripe is not a Stripe account id: acct_ and 1 to 19 letters and"
                + " digits",
            "bankbote.accounts[5].currency is missing",
            "bankbote.accounts[6].currency is not an ISO 4217 currency code with a fixed number of"
                + " decimals: EURO",
            "bankbote.accounts[7].currency is not an ISO 4217 currency code with a fixed number of"
                + " decimals: XXX",
            "bankbote.accounts[8] (STRIPE:1U…WN:EUR) names an account that"
                + " bankbote.stripe.accounts does not configure",
            "bankbote.accounts[9].currency belongs to a PayPal or Stripe account only",
            "bankbote.accounts[10] (STRIPE:1A…K6:USD) is mapped to the unknown target company-c",
            "bankbote.accounts[11].target is missing",
            "bankbote.accounts: the account STRIPE:1A…K6:EUR is mapped 2 times",
            "bankbote.stripe.accounts[1] (9Z…q4) has no account in bankbote.accounts");
  }

  @Test
  void anAccountHasEitherAnAccountNumberOrAStripeAccount() {
    assertThat(
            problems(
                properties(
                    hibiscus(),
                    null,
                    stripe(account(S1)),
                    List.of(
                        new Account(null, "9999123456780001", null, "EUR", "company-a", null, S1),
                        stripeAccount(S1, "EUR", "company-a")))))
        .containsExactly(
            "bankbote.accounts[0] has both account-number and stripe; an account has exactly"
                + " one");
  }

  @Test
  void anAccountWithAccountNumberBesideStripeNeedsHibiscusServer() {
    List<Account> accounts =
        List.of(
            Account.withNumber("9999123456780001", "company-a"),
            stripeAccount(S1, "EUR", "company-a"));

    assertThat(problems(properties(null, null, stripe(account(S1)), accounts)))
        .containsExactly(
            "bankbote.accounts[0] (99…01) is an account with account number, which needs"
                + " bankbote.hibiscus");
    assertThat(problems(properties(hibiscus(), null, stripe(account(S1)), accounts))).isEmpty();
  }

  @Test
  void aStripeAccountNamesNoQontoOrganization() {
    assertThat(
            problems(
                properties(
                    null,
                    null,
                    stripe(account(S1)),
                    List.of(new Account(null, null, "EUR", "company-a", "company-a", S1)))))
        .containsExactly("bankbote.accounts[0].qonto belongs to an account with IBAN only");
  }

  @Test
  void anAccountWithIbanNeedsHibiscusServerBesideStripeToo() {
    assertThat(
            problems(
                properties(
                    null,
                    null,
                    stripe(account(S1)),
                    List.of(new Account(A1, "company-a"), stripeAccount(S1, "EUR", "company-a")))))
        .containsExactly(
            "bankbote.accounts[0] (DE17…0001) is an account with IBAN, which needs"
                + " bankbote.hibiscus");
  }

  @Test
  void buildsTheCoordinatorWithStripeAloneAndBesideHibiscus() throws IOException {
    Path authority = TestCertificate.create(dir, "authority").pem();
    BankboteProperties alone =
        properties(
            null,
            null,
            stripe(URI.create("https://127.0.0.1:1"), authority, account(S1)),
            List.of(stripeAccount(S1, "EUR", "company-a")));
    BankboteProperties beside =
        properties(
            hibiscus(),
            null,
            stripe(account(S1), account(S2)),
            List.of(
                new Account(A1, "company-a"),
                stripeAccount(S1, "EUR", "company-a"),
                stripeAccount(S2, "EUR", "company-b")));

    try (RunCoordinator first = new BankboteConfiguration().runCoordinator(alone);
        RunCoordinator second = new BankboteConfiguration().runCoordinator(beside)) {
      assertThat(first.running()).isFalse();
      assertThat(second.running()).isFalse();
    }
  }

  @Test
  void namesEachAccountByItsMaskAndAMaskThatTwoShareByItsPositionToo() {
    assertThat(
            BankboteConfiguration.sourceNames(
                "stripe-",
                List.of(
                    StripeClient.mask(S1),
                    StripeClient.mask(S2),
                    StripeClient.mask("acct_1AxxxxxxxxxxxXk6"))))
        .containsExactly("stripe-1A…k6", "stripe-9Z…q4", "stripe-1A…k6-3");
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
  void bindsAccountsFromEnvironmentVariablesWithTheirDefaults() {
    BankboteProperties properties =
        bind(
            Map.of(
                "BANKBOTE_STRIPE_ACCOUNTS_0_ACCOUNT_ID", S1,
                "BANKBOTE_STRIPE_ACCOUNTS_0_API_KEY_FILE", "/run/secrets/stripe-a/api-key",
                "BANKBOTE_ACCOUNTS_0_STRIPE", S1,
                "BANKBOTE_ACCOUNTS_0_CURRENCY", "EUR",
                "BANKBOTE_ACCOUNTS_0_TARGET", "company-a"));
    BankboteProperties detailed =
        bind(
            Map.of(
                "BANKBOTE_STRIPE_SOURCE_DETAILS", "true",
                "BANKBOTE_STRIPE_RATE_LIMIT_WAIT", "5s"));
    BankboteProperties none = bind(Map.of("BANKBOTE_LOOKBACK_DAYS", "7"));

    assertThat(properties.stripe())
        .isEqualTo(
            new Stripe(
                StripeClient.LIVE,
                null,
                List.of(new StripeAccount(S1, Path.of("/run/secrets/stripe-a/api-key"))),
                Duration.ofSeconds(10),
                Duration.ofSeconds(60),
                Duration.ofSeconds(60),
                false));
    assertThat(properties.accounts()).containsExactly(Account.atStripe(S1, "EUR", "company-a"));
    assertThat(detailed.stripe().sourceDetails()).isTrue();
    assertThat(detailed.stripe().rateLimitWait()).isEqualTo(Duration.ofSeconds(5));
    assertThat(detailed.stripe().accounts()).isEmpty();
    assertThat(none.stripe()).isNull();
  }

  @Test
  void bindsTheModeOfEachAccountAndExpectsLiveModeByDefault() {
    BankboteProperties properties =
        bind(
            Map.of(
                "BANKBOTE_STRIPE_ACCOUNTS_0_ACCOUNT_ID", S1,
                "BANKBOTE_STRIPE_ACCOUNTS_0_API_KEY_FILE", "/run/secrets/stripe-a/api-key",
                "BANKBOTE_STRIPE_ACCOUNTS_1_ACCOUNT_ID", S2,
                "BANKBOTE_STRIPE_ACCOUNTS_1_API_KEY_FILE", "/run/secrets/stripe-b/api-key",
                "BANKBOTE_STRIPE_ACCOUNTS_1_TEST_MODE", "true"));

    assertThat(properties.stripe().accounts())
        .containsExactly(
            new StripeAccount(S1, Path.of("/run/secrets/stripe-a/api-key"), false),
            new StripeAccount(S2, Path.of("/run/secrets/stripe-b/api-key"), true));
    assertThat(new StripeAccount(S1, file).testMode()).isFalse();
  }

  @Test
  void aCurrencyWhoseMinorUnitAtStripeIsNotKnownIsRefusedForAStripeAccountOnly() {
    PayPal paypal =
        new PayPal(
            com.encircle360.oss.bankbote.paypal.PayPalClient.LIVE,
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
                    stripe(account(S1)),
                    List.of(
                        stripeAccount(S1, "EUR", "company-a"),
                        stripeAccount(S1, "HUF", "company-a"),
                        stripeAccount(S1, "TWD", "company-a"),
                        stripeAccount(S1, "ISK", "company-a"),
                        stripeAccount(S1, "JPY", "company-a"),
                        stripeAccount(S1, "LYD", "company-a"),
                        stripeAccount(S1, "UGX", "company-a"),
                        stripeAccount(S1, "KWD", "company-a"),
                        stripeAccount(S1, "QQQ", "company-a"),
                        new Account(null, M1, "LYD", "company-a"),
                        new Account(null, M1, "EUR", "company-a")))))
        .containsExactly(
            "bankbote.accounts[5].currency names a currency whose minor unit Bankbote does not"
                + " know for Stripe: LYD",
            "bankbote.accounts[6].currency names a currency whose minor unit Bankbote does not"
                + " know for Stripe: UGX",
            "bankbote.accounts[7].currency names a currency whose minor unit Bankbote does not"
                + " know for Stripe: KWD",
            "bankbote.accounts[8].currency is not an ISO 4217 currency code with a fixed number of"
                + " decimals: QQQ");
  }

  @Test
  void twoAccountIdsThatDifferOnlyInCaseAreConfiguredTwice() {
    String upper = "acct_1AB2CD3EF4GH5JK6";

    assertThat(
            problems(
                properties(
                    null,
                    null,
                    stripe(account(S1), account(upper)),
                    List.of(
                        stripeAccount(S1, "EUR", "company-a"),
                        stripeAccount(upper, "USD", "company-b")))))
        .containsExactly("bankbote.stripe.accounts: the account 1A…k6 is configured 2 times");
  }
}
