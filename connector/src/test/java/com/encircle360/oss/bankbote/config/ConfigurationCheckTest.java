package com.encircle360.oss.bankbote.config;

import static org.assertj.core.api.Assertions.assertThat;

import com.encircle360.oss.bankbote.config.BankboteProperties.Account;
import com.encircle360.oss.bankbote.config.BankboteProperties.Hibiscus;
import com.encircle360.oss.bankbote.config.BankboteProperties.Statements;
import com.encircle360.oss.bankbote.config.BankboteProperties.Target;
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
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import org.springframework.mock.env.MockEnvironment;
import org.springframework.util.unit.DataSize;

class ConfigurationCheckTest {

  static final String A1 = "DE17123456780000000001";
  static final String B1 = "DE60123456780000000003";
  private static final Clock CLOCK =
      Clock.fixed(Instant.parse("2026-11-27T09:00:00Z"), ZoneId.of("Europe/Berlin"));
  private static final Duration TEN = Duration.ofSeconds(10);

  @TempDir Path dir;
  private Path pem;
  private Path password;
  private Path key;
  private Path secret;

  @BeforeEach
  void files() throws IOException {
    pem = TestCertificate.create(dir, "hibiscus").pem();
    password = Files.writeString(dir.resolve("master-password"), "m");
    key = Files.writeString(dir.resolve("key"), "k");
    secret = Files.writeString(dir.resolve("secret"), "s");
  }

  private Hibiscus hibiscus() {
    return new Hibiscus(URI.create("https://127.0.0.1:8080"), pem, "admin", password, TEN, TEN);
  }

  private Target target(String name, String url) {
    return new Target(name, URI.create(url), key, secret, null, false, TEN, TEN);
  }

  private BankboteProperties properties(List<Target> targets, List<Account> accounts) {
    return new BankboteProperties(
        14,
        null,
        "Europe/Berlin",
        "0 0 * * * *",
        Duration.ofSeconds(60),
        hibiscus(),
        targets,
        accounts);
  }

  private List<String> problems(BankboteProperties properties) {
    return ConfigurationCheck.problems(properties, CLOCK);
  }

  @Test
  void acceptsAValidConfigurationWithTwoTargets() {
    assertThat(
            problems(
                properties(
                    List.of(
                        target("company-a", "https://erp-a.example.com"),
                        target("company-b", "https://erp-b.example.com")),
                    List.of(
                        new Account(A1, "company-a"),
                        new Account("de60 1234 5678 0000 0000 03", "company-b")))))
        .isEmpty();
  }

  @Test
  void accountsWithIbanStartAtAQontoOrganizationWithoutHibiscusServerAndWithNoSourceNot() {
    List<Target> targets = List.of(target("company-a", "https://erp-a.example.com"));
    List<Account> accounts = List.of(Account.atQonto(A1, "company-a", "company-a"));
    BankboteProperties.Qonto qonto =
        new BankboteProperties.Qonto(
            URI.create("https://thirdparty.qonto.com"),
            null,
            List.of(new BankboteProperties.Organization("company-a", key, secret)),
            TEN,
            TEN,
            Duration.ZERO,
            "report");

    assertThat(problems(withSources(null, qonto, targets, accounts))).isEmpty();
    assertThat(problems(withSources(hibiscus(), qonto, targets, accounts))).isEmpty();
    assertThat(problems(withSources(null, null, targets, List.of(new Account(A1, "company-a")))))
        .containsExactly("bankbote.hibiscus is missing");
    assertThat(problems(withSources(null, qonto, targets, List.of(new Account(A1, "company-a")))))
        .containsExactly(
            "bankbote.accounts[0] (DE17…0001) is an account with IBAN and without qonto, which"
                + " needs bankbote.hibiscus",
            "bankbote.qonto.organizations[0] (company-a) has no account in bankbote.accounts");
    assertThat(
            problems(
                withSources(
                    null,
                    new BankboteProperties.Qonto(null, null, List.of(), null, null, null, "off"),
                    targets,
                    accounts)))
        .containsExactly(
            "bankbote.qonto.url is missing",
            "bankbote.qonto.organizations is empty",
            "bankbote.qonto.connect-timeout must be positive",
            "bankbote.qonto.request-timeout must be positive",
            "bankbote.qonto.rate-limit-wait must not be negative",
            "bankbote.accounts[0] (DE17…0001) names an organization that"
                + " bankbote.qonto.organizations does not configure");
  }

  private BankboteProperties withSources(
      Hibiscus hibiscus,
      BankboteProperties.Qonto qonto,
      List<Target> targets,
      List<Account> accounts) {
    return new BankboteProperties(
        14,
        null,
        "Europe/Berlin",
        "0 0 * * * *",
        Duration.ofSeconds(60),
        hibiscus,
        targets,
        accounts,
        null,
        null,
        qonto);
  }

  @Test
  void refusesTwoTargetsWithTheSameName() {
    assertThat(
            problems(
                properties(
                    List.of(
                        target("company-a", "https://erp-a.example.com"),
                        target("company-a", "https://erp-b.example.com")),
                    List.of(new Account(A1, "company-a")))))
        .containsExactly("bankbote.targets: the name company-a is used 2 times");
  }

  @Test
  void refusesTwoTargetsAtTheSameErpNext() {
    assertThat(
            problems(
                properties(
                    List.of(
                        target("company-a", "https://ERP.example.com/"),
                        target("company-b", "https://erp.example.com")),
                    List.of(new Account(A1, "company-a")))))
        .containsExactly("bankbote.targets: company-a and company-b point at the same ERPNext");
  }

  @Test
  void refusesAnAccountMappedToAnUnknownTarget() {
    assertThat(
            problems(
                properties(
                    List.of(target("company-a", "https://erp-a.example.com")),
                    List.of(new Account(A1, "company-x")))))
        .containsExactly(
            "bankbote.accounts[0] (DE17…0001) is mapped to the unknown target company-x");
  }

  @Test
  void refusesTheSameAccountMappedTwiceEvenToTwoTargets() {
    assertThat(
            problems(
                properties(
                    List.of(
                        target("company-a", "https://erp-a.example.com"),
                        target("company-b", "https://erp-b.example.com")),
                    List.of(
                        new Account(A1, "company-a"),
                        new Account("DE17 1234 5678 0000 0000 01", "company-b")))))
        .containsExactly("bankbote.accounts: the account DE17…0001 is mapped 2 times");
  }

  @Test
  void acceptsAnAccountOfHibiscusServerKnownByItsAccountNumber() {
    assertThat(
            problems(
                properties(
                    List.of(target("company-a", "https://erp-a.example.com")),
                    List.of(
                        new Account(A1, "company-a"),
                        Account.withNumber("9999 1234 5678 0001", "company-a"),
                        Account.withNumber("ab12", "company-a")))))
        .isEmpty();
  }

  @Test
  void refusesMalformedAccountNumbersWithoutRepeatingThem() {
    List<String> problems =
        problems(
            properties(
                List.of(target("company-a", "https://erp-a.example.com")),
                List.of(
                    new Account(A1, "9999123456780001", null, null, "company-a", null, null),
                    Account.withNumber("9999-1234-5678-0001", "company-a"),
                    Account.withNumber("PAYPAL:AB2CDEFGH3JMN:EUR", "company-a"),
                    Account.withNumber("de17 1234 5678 0000 0000 01", "company-a"),
                    Account.withNumber(" ", "company-a"),
                    new Account(null, "9999123456780002", null, "EUR", "company-a", null, null),
                    Account.withNumber("9999123456780003", null),
                    Account.withNumber("9999123456780004", "company-x"),
                    Account.withNumber("9999123456780005", "company-a"),
                    Account.withNumber("9999 1234 5678 0005", "company-a"))));

    assertThat(problems)
        .containsExactly(
            "bankbote.accounts[0] has both iban and account-number; an account has exactly one",
            "bankbote.accounts[1].account-number: not a valid account number: only letters A to Z"
                + " and digits are allowed, in segments separated by colons",
            "bankbote.accounts[2].account-number: not an account number of Hibiscus Server: only"
                + " letters A to Z and digits are allowed, without colons",
            "bankbote.accounts[3].account-number: not an account number of Hibiscus Server: it is"
                + " an IBAN",
            "bankbote.accounts[4].account-number: not a valid account number: length must be"
                + " between 1 and 30 characters",
            "bankbote.accounts[5].currency belongs to a PayPal or Stripe account only",
            "bankbote.accounts[6].target is missing",
            "bankbote.accounts[7] (99…04) is mapped to the unknown target company-x",
            "bankbote.accounts: the account 99…05 is mapped 2 times");
    assertThat(String.join("\n", problems))
        .doesNotContain("99991234", "9999-1234", "AB2CDEFGH3JMN");
  }

  @Test
  void refusesMalformedAccounts() {
    assertThat(
            problems(
                properties(
                    List.of(target("company-a", "https://erp-a.example.com")),
                    List.of(
                        new Account("DE18123456780000000001", "company-a"),
                        new Account(B1, null),
                        new Account(null, "company-a")))))
        .containsExactly(
            "bankbote.accounts[0].iban: not a valid IBAN: check digits do not match",
            "bankbote.accounts[1].target is missing",
            "bankbote.accounts[2].iban: not a valid IBAN: no value");
  }

  @Test
  void refusesAnEmptyConfiguration() {
    assertThat(
            problems(
                new BankboteProperties(
                    14, null, "Europe/Berlin", "0 0 * * * *", Duration.ZERO, null, null, null)))
        .containsExactly(
            "bankbote.hibiscus is missing",
            "bankbote.targets is empty",
            "bankbote.accounts is empty");
  }

  @Test
  void refusesBrokenGeneralSettings() {
    BankboteProperties properties =
        new BankboteProperties(
            0,
            LocalDate.of(2026, 11, 28),
            "Mars/Olympus",
            "every hour",
            Duration.ofSeconds(-1),
            hibiscus(),
            List.of(target("company-a", "https://erp-a.example.com")),
            List.of(new Account(A1, "company-a")));

    assertThat(problems(properties))
        .containsExactly(
            "bankbote.lookback-days must be between 1 and 9996",
            "bankbote.backfill-from must not lie in the future",
            "bankbote.time-zone is not a time zone: Mars/Olympus",
            "bankbote.schedule is neither a cron expression nor -",
            "bankbote.notify-delay must not be negative");
  }

  @Test
  void acceptsAScheduleOfNone() {
    BankboteProperties properties =
        new BankboteProperties(
            9996,
            LocalDate.of(2026, 11, 27),
            "UTC",
            "-",
            Duration.ZERO,
            hibiscus(),
            List.of(target("company-a", "https://erp-a.example.com")),
            List.of(new Account(A1, "company-a")));

    assertThat(problems(properties)).isEmpty();
  }

  @Test
  void refusesABrokenHibiscusSection() throws IOException {
    Path empty = Files.writeString(dir.resolve("empty"), "");
    Hibiscus plain =
        new Hibiscus(
            URI.create("http://user@127.0.0.1:8080?x=1"),
            dir.resolve("none.pem"),
            "admin",
            empty,
            Duration.ZERO,
            TEN);
    Hibiscus missing = new Hibiscus(null, null, "admin", null, TEN, TEN);

    assertThat(
            problems(
                new BankboteProperties(
                    14,
                    null,
                    "Europe/Berlin",
                    "-",
                    Duration.ZERO,
                    plain,
                    List.of(target("company-a", "https://erp-a.example.com")),
                    List.of(new Account(A1, "company-a")))))
        .containsExactly(
            "bankbote.hibiscus.url must use https",
            "bankbote.hibiscus.url must not carry user info, a query or a fragment",
            "bankbote.hibiscus.certificate: certificate file "
                + dir.resolve("none.pem")
                + " cannot be read",
            "bankbote.hibiscus.password-file: secret file " + empty + " is empty",
            "bankbote.hibiscus.connect-timeout must be positive");
    assertThat(
            problems(
                new BankboteProperties(
                    14,
                    null,
                    "Europe/Berlin",
                    "-",
                    Duration.ZERO,
                    missing,
                    List.of(target("company-a", "https://erp-a.example.com")),
                    List.of(new Account(A1, "company-a")))))
        .containsExactly(
            "bankbote.hibiscus.url is missing",
            "bankbote.hibiscus.certificate is missing",
            "bankbote.hibiscus.password-file: no secret file configured");
  }

  @Test
  void refusesBrokenTargets() throws IOException {
    Path garbage = Files.writeString(dir.resolve("garbage.pem"), "");
    List<Target> targets =
        List.of(
            new Target(
                "Company A",
                URI.create("http://erp-a.example.com"),
                null,
                dir.resolve("missing"),
                garbage,
                false,
                TEN,
                Duration.ZERO),
            new Target(
                "company-b",
                URI.create("ftp://erp-b.example.com#x"),
                key,
                secret,
                null,
                false,
                TEN,
                TEN),
            new Target(null, null, key, secret, null, false, TEN, TEN),
            new Target(
                "company-d",
                URI.create("http://erp-d.example.com"),
                key,
                secret,
                null,
                true,
                TEN,
                TEN));

    assertThat(problems(properties(targets, List.of(new Account(A1, "company-d")))))
        .containsExactly(
            "bankbote.targets[0].name must be 1 to 63 lowercase letters, digits or dashes",
            "bankbote.targets[0].url must use https, or http with allow-plain-http",
            "bankbote.targets[0].api-key-file: no secret file configured",
            "bankbote.targets[0].api-secret-file: secret file "
                + dir.resolve("missing")
                + " cannot be read",
            "bankbote.targets[0].certificate-authorities: certificate file "
                + garbage
                + " holds no certificate",
            "bankbote.targets[0].request-timeout must be positive",
            "bankbote.targets[1].url must use https, or http with allow-plain-http",
            "bankbote.targets[1].url must not carry user info, a query or a fragment",
            "bankbote.targets[2].name must be 1 to 63 lowercase letters, digits or dashes",
            "bankbote.targets[2].url is missing");
  }

  @Test
  void theExceptionListsEveryProblem() {
    InvalidConfigurationException exception =
        new InvalidConfigurationException(List.of("first", "second"));

    assertThat(exception.problems()).containsExactly("first", "second");
    assertThat(exception)
        .hasMessage("the configuration of Bankbote has 2 problem(s):\n  - first\n  - second");
  }

  @Test
  void refusesMissingGeneralSettings() {
    BankboteProperties properties =
        new BankboteProperties(
            9997,
            null,
            null,
            null,
            null,
            hibiscus(),
            List.of(target("company-a", "https://erp-a.example.com")),
            List.of(new Account(A1, "company-a")));

    assertThat(problems(properties))
        .containsExactly(
            "bankbote.lookback-days must be between 1 and 9996",
            "bankbote.time-zone is not a time zone: null",
            "bankbote.schedule is neither a cron expression nor -",
            "bankbote.notify-delay must not be negative");
  }

  @Test
  void checksUrlsTimeoutsTargetsAndAuthoritiesInEveryCombination() {
    Hibiscus queried =
        new Hibiscus(
            URI.create("https://127.0.0.1:8080/?q"),
            pem,
            "admin",
            password,
            null,
            Duration.ofSeconds(-1));
    List<Target> targets =
        List.of(
            new Target(
                null,
                URI.create("https://erp-x.example.com/#f"),
                key,
                secret,
                pem,
                false,
                TEN,
                TEN),
            new Target(
                "company-a",
                URI.create("https://erp-a.example.com"),
                key,
                secret,
                pem,
                false,
                TEN,
                TEN),
            new Target(
                "company-a",
                URI.create("https://erp-a.example.com"),
                key,
                secret,
                null,
                false,
                TEN,
                TEN));

    assertThat(
            problems(
                new BankboteProperties(
                    14,
                    null,
                    "Europe/Berlin",
                    "-",
                    Duration.ZERO,
                    queried,
                    targets,
                    List.of(new Account(A1, " ")))))
        .containsExactly(
            "bankbote.hibiscus.url must not carry user info, a query or a fragment",
            "bankbote.hibiscus.connect-timeout must be positive",
            "bankbote.hibiscus.request-timeout must be positive",
            "bankbote.targets[0].name must be 1 to 63 lowercase letters, digits or dashes",
            "bankbote.targets[0].url must not carry user info, a query or a fragment",
            "bankbote.targets: the name company-a is used 2 times",
            "bankbote.accounts[0].target is missing");
  }

  @Test
  void refusesAnEmptyUserNameWhichHibiscusServerRejects() {
    for (String username : new String[] {"", " ", null}) {
      Hibiscus hibiscus =
          new Hibiscus(URI.create("https://127.0.0.1:8080"), pem, username, password, TEN, TEN);

      assertThat(
              problems(
                  new BankboteProperties(
                      14,
                      null,
                      "Europe/Berlin",
                      "-",
                      Duration.ZERO,
                      hibiscus,
                      List.of(target("company-a", "https://erp-a.example.com")),
                      List.of(new Account(A1, "company-a")))))
          .as(String.valueOf(username))
          .containsExactly(
              "bankbote.hibiscus.username must not be empty: Hibiscus Server refuses an empty user"
                  + " name");
    }
  }

  @Test
  void acceptsNoProbePortAndAProbePortWithOrWithoutAnAddress() {
    MockEnvironment environment = new MockEnvironment().withProperty("server.port", "8089");

    assertThat(ConfigurationCheck.probeProblems(new ProbeProperties(null, null), environment))
        .isEmpty();
    assertThat(ConfigurationCheck.probeProblems(new ProbeProperties(8090, null), environment))
        .isEmpty();
    assertThat(ConfigurationCheck.probeProblems(new ProbeProperties(8090, "0.0.0.0"), environment))
        .isEmpty();
    assertThat(
            ConfigurationCheck.probeProblems(new ProbeProperties(1, "::"), new MockEnvironment()))
        .isEmpty();
    assertThat(
            ConfigurationCheck.probeProblems(
                new ProbeProperties(65535, "10.0.0.7"), new MockEnvironment()))
        .isEmpty();
  }

  @Test
  void refusesABrokenProbePort() {
    MockEnvironment environment = new MockEnvironment().withProperty("server.port", "8089");

    assertThat(ConfigurationCheck.probeProblems(new ProbeProperties(0, null), environment))
        .containsExactly("bankbote.probes.port must be between 1 and 65535");
    assertThat(ConfigurationCheck.probeProblems(new ProbeProperties(65536, null), environment))
        .containsExactly("bankbote.probes.port must be between 1 and 65535");
    assertThat(ConfigurationCheck.probeProblems(new ProbeProperties(8089, null), environment))
        .containsExactly("bankbote.probes.port must differ from server.port");
    assertThat(
            ConfigurationCheck.probeProblems(
                new ProbeProperties(8090, "probes.example.com"), environment))
        .containsExactly("bankbote.probes.address is not an IP address: probes.example.com");
    assertThat(ConfigurationCheck.probeProblems(new ProbeProperties(null, "0.0.0.0"), environment))
        .containsExactly("bankbote.probes.address needs bankbote.probes.port");
  }

  @Test
  void refusesAManagementServerWhichTheNativeImageCannotStart() {
    MockEnvironment environment =
        new MockEnvironment()
            .withProperty("management.server.port", "8090")
            .withProperty("management.server.address", "0.0.0.0");

    assertThat(ConfigurationCheck.probeProblems(new ProbeProperties(null, null), environment))
        .containsExactly(
            "management.server.port is not supported: the native image has no separate"
                + " management server; probes from outside use bankbote.probes.port",
            "management.server.address is not supported: the native image has no separate"
                + " management server; probes from outside use bankbote.probes.port");
  }

  private List<String> statementProblems(Statements statements) {
    return problems(
        new BankboteProperties(
            14,
            null,
            "Europe/Berlin",
            "0 0 * * * *",
            Duration.ofSeconds(60),
            hibiscus(),
            List.of(target("company-a", "https://erp-a.example.com")),
            List.of(new Account(A1, "company-a")),
            statements));
  }

  private Statements statements(Path directory, String folder, DataSize size, List<String> ext) {
    return new Statements(directory, folder, size, ext);
  }

  @Test
  void acceptsStatementsFromAReadableDirectoryIntoAFolderBelowHome() throws IOException {
    Path statements = Files.createDirectory(dir.resolve("statements"));
    DataSize twenty = DataSize.ofMegabytes(20);

    assertThat(
            statementProblems(statements(statements, "Home/Kontoauszüge", twenty, List.of("pdf"))))
        .isEmpty();
    assertThat(
            statementProblems(
                statements(
                    statements, "Home", DataSize.ofMegabytes(100), List.of("pdf", "PDF", "xml"))))
        .isEmpty();
    assertThat(
            statementProblems(
                statements(
                    statements, "Home/Bank/Auszüge 2026", DataSize.ofBytes(1), List.of("pdf"))))
        .isEmpty();
  }

  @Test
  void refusesStatementsWithoutADirectoryToReadOrWithAFolderOutsideHome() throws IOException {
    Path file = Files.writeString(dir.resolve("not-a-directory"), "x");
    DataSize twenty = DataSize.ofMegabytes(20);
    Path statements = Files.createDirectory(dir.resolve("statements"));

    assertThat(statementProblems(statements(null, "Home/Kontoauszüge", twenty, List.of("pdf"))))
        .containsExactly("bankbote.statements.directory is missing");
    assertThat(statementProblems(statements(file, "Home/Kontoauszüge", twenty, List.of("pdf"))))
        .containsExactly("bankbote.statements.directory is not a readable directory: " + file);
    assertThat(
            statementProblems(
                statements(dir.resolve("missing"), "Home/Kontoauszüge", twenty, List.of("pdf"))))
        .containsExactly(
            "bankbote.statements.directory is not a readable directory: " + dir.resolve("missing"));
    for (String folder :
        new String[] {
          null,
          "",
          "Kontoauszüge",
          "Homes/Kontoauszüge",
          "Home/",
          "Home//Auszüge",
          "Home/ ",
          "Home/../Attachments",
          "Home/./Auszüge"
        }) {
      assertThat(statementProblems(statements(statements, folder, twenty, List.of("pdf"))))
          .as(String.valueOf(folder))
          .containsExactly(
              "bankbote.statements.folder must be Home or a folder below it, such as"
                  + " Home/Kontoauszüge");
    }
  }

  @Test
  void refusesASizeLimitOutsideOneByteToOneHundredMegabytesAndInvalidExtensions()
      throws IOException {
    Path statements = Files.createDirectory(dir.resolve("statements"));
    String folder = "Home/Kontoauszüge";
    String size = "bankbote.statements.max-size must be between 1B and 100MB";
    String extensions =
        "bankbote.statements.extensions must name one or more extensions of letters and digits,"
            + " such as pdf";

    assertThat(statementProblems(statements(statements, folder, null, List.of("pdf"))))
        .containsExactly(size);
    assertThat(
            statementProblems(statements(statements, folder, DataSize.ofBytes(0), List.of("pdf"))))
        .containsExactly(size);
    assertThat(
            statementProblems(
                statements(
                    statements, folder, DataSize.ofBytes(100 * 1024 * 1024 + 1), List.of("pdf"))))
        .containsExactly(size);
    assertThat(
            statementProblems(statements(statements, folder, DataSize.ofMegabytes(20), List.of())))
        .containsExactly(extensions);
    assertThat(statementProblems(statements(statements, folder, DataSize.ofMegabytes(20), null)))
        .containsExactly(extensions);
    assertThat(
            statementProblems(
                statements(statements, folder, DataSize.ofMegabytes(20), List.of("pdf", ".pdf"))))
        .containsExactly(extensions);
    assertThat(
            statementProblems(
                statements(
                    statements,
                    folder,
                    DataSize.ofMegabytes(20),
                    java.util.Arrays.asList("pdf", null))))
        .containsExactly(extensions);
  }

  @Test
  void anUnreadableStatementsDirectoryIsRefused() throws IOException {
    Path statements = Files.createDirectory(dir.resolve("statements"));
    Files.setPosixFilePermissions(
        statements, java.nio.file.attribute.PosixFilePermissions.fromString("-wx------"));
    try {
      org.junit.jupiter.api.Assumptions.assumeTrue(
          !Files.isReadable(statements), "the tests run as a user who can read anything");
      assertThat(
              statementProblems(
                  statements(
                      statements, "Home/Kontoauszüge", DataSize.ofMegabytes(20), List.of("pdf"))))
          .containsExactly(
              "bankbote.statements.directory is not a readable directory: " + statements);
    } finally {
      Files.setPosixFilePermissions(
          statements, java.nio.file.attribute.PosixFilePermissions.fromString("rwx------"));
    }
  }

  private Target target(String name, String url, String statementMode) {
    return new Target(name, URI.create(url), key, secret, null, false, TEN, TEN, statementMode);
  }

  @Test
  void acceptsBothStatementModesWithoutCaseAndRefusesAnyOtherValue() {
    for (String mode : List.of("attachment", "document", "DOCUMENT", "Document", " document ")) {
      assertThat(
              problems(
                  properties(
                      List.of(target("company-a", "https://erp-a.example.com", mode)),
                      List.of(new Account(A1, "company-a")))))
          .as(mode)
          .isEmpty();
    }
    assertThat(
            problems(
                properties(
                    List.of(
                        target("company-a", "https://erp-a.example.com", "documents"),
                        target("company-b", "https://erp-b.example.com", ""),
                        target("company-c", "https://erp-c.example.com", null)),
                    List.of(new Account(A1, "company-a")))))
        .containsExactly(
            "bankbote.targets[0].statement-mode is neither attachment nor document: documents",
            "bankbote.targets[1].statement-mode is neither attachment nor document: ",
            "bankbote.targets[2].statement-mode is neither attachment nor document: null");
  }

  @Test
  void aTargetWithoutAStatementModeAttachesItsStatements() {
    assertThat(target("company-a", "https://erp-a.example.com").statementMode())
        .isEqualTo("attachment");
  }
}
