package com.encircle360.oss.bankbote.config;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import com.encircle360.oss.bankbote.config.BankboteProperties.Account;
import com.encircle360.oss.bankbote.config.BankboteProperties.Hibiscus;
import com.encircle360.oss.bankbote.config.BankboteProperties.Statements;
import com.encircle360.oss.bankbote.config.BankboteProperties.Target;
import com.encircle360.oss.bankbote.delivery.RunCoordinator;
import com.encircle360.oss.bankbote.testing.TestCertificate;
import java.net.URI;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Duration;
import java.util.List;
import java.util.Map;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import org.springframework.boot.context.properties.bind.Binder;
import org.springframework.boot.context.properties.source.ConfigurationPropertySources;
import org.springframework.core.env.StandardEnvironment;
import org.springframework.core.env.SystemEnvironmentPropertySource;
import org.springframework.util.unit.DataSize;

class BankboteConfigurationTest {

  @TempDir Path dir;

  @Test
  void buildsTheCoordinatorWithTargetsOfSystemAndOwnAuthorities() throws Exception {
    Path pem = TestCertificate.create(dir, "hibiscus").pem();
    Path authority = TestCertificate.create(dir, "authority").pem();
    Path file = Files.writeString(dir.resolve("secret"), "x");
    Duration ten = Duration.ofSeconds(10);
    BankboteProperties properties =
        new BankboteProperties(
            14,
            null,
            "Europe/Berlin",
            "-",
            Duration.ZERO,
            new Hibiscus(URI.create("https://127.0.0.1:1"), pem, "admin", file, ten, ten),
            List.of(
                new Target(
                    "company-a",
                    URI.create("https://erp-a.example.com"),
                    file,
                    file,
                    null,
                    false,
                    ten,
                    ten),
                new Target(
                    "company-b",
                    URI.create("https://erp-b.example.com"),
                    file,
                    file,
                    authority,
                    false,
                    ten,
                    ten)),
            List.of(new Account("DE17123456780000000001", "company-a")));

    try (RunCoordinator coordinator = new BankboteConfiguration().runCoordinator(properties)) {
      assertThat(coordinator.running()).isFalse();
    }
  }

  @Test
  void buildsTheCoordinatorWithStatements() throws Exception {
    Path pem = TestCertificate.create(dir, "hibiscus").pem();
    Path file = Files.writeString(dir.resolve("secret"), "x");
    Path statements = Files.createDirectory(dir.resolve("statements"));
    Duration ten = Duration.ofSeconds(10);
    BankboteProperties properties =
        new BankboteProperties(
            14,
            null,
            "Europe/Berlin",
            "-",
            Duration.ZERO,
            new Hibiscus(URI.create("https://127.0.0.1:1"), pem, "admin", file, ten, ten),
            List.of(
                new Target(
                    "company-a",
                    URI.create("https://erp-a.example.com"),
                    file,
                    file,
                    null,
                    false,
                    ten,
                    ten)),
            List.of(new Account("DE17123456780000000001", "company-a")),
            new Statements(
                statements, "Home/Kontoauszüge", DataSize.ofMegabytes(20), List.of("pdf")));

    try (RunCoordinator coordinator = new BankboteConfiguration().runCoordinator(properties)) {
      assertThat(coordinator.running()).isFalse();
    }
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
  void bindsTheStatementsFromEnvironmentVariablesAndLeavesThemOffWithoutAny() {
    BankboteProperties on =
        bind(
            Map.of(
                "BANKBOTE_LOOKBACK_DAYS", "7",
                "BANKBOTE_STATEMENTS_DIRECTORY", "/statements",
                "BANKBOTE_STATEMENTS_MAX_SIZE", "500KB",
                "BANKBOTE_STATEMENTS_EXTENSIONS", "pdf,xml"));
    BankboteProperties defaults = bind(Map.of("BANKBOTE_STATEMENTS_DIRECTORY", "/statements"));
    BankboteProperties folderOnly = bind(Map.of("BANKBOTE_STATEMENTS_FOLDER", "Home/Auszüge"));
    BankboteProperties off = bind(Map.of("BANKBOTE_LOOKBACK_DAYS", "7"));

    assertThat(on.statements())
        .isEqualTo(
            new Statements(
                Path.of("/statements"),
                "Home/Kontoauszüge",
                DataSize.ofKilobytes(500),
                List.of("pdf", "xml")));
    assertThat(defaults.statements())
        .isEqualTo(
            new Statements(
                Path.of("/statements"),
                "Home/Kontoauszüge",
                DataSize.ofMegabytes(20),
                List.of("pdf")));
    assertThat(folderOnly.statements().directory()).isNull();
    assertThat(off.statements()).isNull();
  }

  @Test
  void bindsAnAccountKnownByItsAccountNumberFromEnvironmentVariables() {
    BankboteProperties properties =
        bind(
            Map.of(
                "BANKBOTE_ACCOUNTS_0_IBAN", "DE17123456780000000001",
                "BANKBOTE_ACCOUNTS_0_TARGET", "company-a",
                "BANKBOTE_ACCOUNTS_1_ACCOUNT_NUMBER", "9999123456780001",
                "BANKBOTE_ACCOUNTS_1_TARGET", "company-a"));

    assertThat(properties.accounts())
        .containsExactly(
            new Account("DE17123456780000000001", "company-a"),
            Account.withNumber("9999123456780001", "company-a"));
    assertThat(properties.accounts().get(1).accountNumber()).isEqualTo("9999123456780001");
    assertThat(properties.accounts().get(1).iban()).isNull();
  }

  @Test
  void buildsTheCoordinatorWithAnAccountKnownByItsAccountNumber() throws Exception {
    Path pem = TestCertificate.create(dir, "hibiscus").pem();
    Path file = Files.writeString(dir.resolve("secret"), "x");
    Duration ten = Duration.ofSeconds(10);
    BankboteProperties properties =
        new BankboteProperties(
            14,
            null,
            "Europe/Berlin",
            "-",
            Duration.ZERO,
            new Hibiscus(URI.create("https://127.0.0.1:1"), pem, "admin", file, ten, ten),
            List.of(
                new Target(
                    "company-a",
                    URI.create("https://erp-a.example.com"),
                    file,
                    file,
                    null,
                    false,
                    ten,
                    ten)),
            List.of(
                new Account("DE17123456780000000001", "company-a"),
                Account.withNumber("9999 1234 5678 0001", "company-a")));

    try (RunCoordinator coordinator = new BankboteConfiguration().runCoordinator(properties)) {
      assertThat(coordinator.running()).isFalse();
    }
  }

  @Test
  void refusesAnInvalidConfiguration() {
    BankboteProperties properties =
        new BankboteProperties(14, null, "Europe/Berlin", "-", Duration.ZERO, null, null, null);

    assertThatThrownBy(() -> new BankboteConfiguration().runCoordinator(properties))
        .isInstanceOf(InvalidConfigurationException.class);
  }

  @Test
  void bindsTheStatementModeOfEachTargetFromEnvironmentVariablesWithAttachmentAsDefault() {
    BankboteProperties properties =
        bind(
            Map.of(
                "BANKBOTE_TARGETS_0_NAME", "company-a",
                "BANKBOTE_TARGETS_0_STATEMENT_MODE", "document",
                "BANKBOTE_TARGETS_1_NAME", "company-b",
                "BANKBOTE_TARGETS_2_NAME", "company-c",
                "BANKBOTE_TARGETS_2_STATEMENT_MODE", "Attachment"));

    assertThat(properties.targets())
        .extracting(Target::statementMode)
        .containsExactly("document", "attachment", "Attachment");
  }

  @Test
  void buildsTheCoordinatorWithTargetsInBothStatementModes() throws Exception {
    Path pem = TestCertificate.create(dir, "hibiscus").pem();
    Path file = Files.writeString(dir.resolve("secret"), "x");
    Path statements = Files.createDirectory(dir.resolve("statements"));
    Duration ten = Duration.ofSeconds(10);
    BankboteProperties properties =
        new BankboteProperties(
            14,
            null,
            "Europe/Berlin",
            "-",
            Duration.ZERO,
            new Hibiscus(URI.create("https://127.0.0.1:1"), pem, "admin", file, ten, ten),
            List.of(
                new Target(
                    "company-a",
                    URI.create("https://erp-a.example.com"),
                    file,
                    file,
                    null,
                    false,
                    ten,
                    ten,
                    "DOCUMENT"),
                new Target(
                    "company-b",
                    URI.create("https://erp-b.example.com"),
                    file,
                    file,
                    null,
                    false,
                    ten,
                    ten)),
            List.of(new Account("DE17123456780000000001", "company-a")),
            new Statements(
                statements, "Home/Kontoauszüge", DataSize.ofMegabytes(20), List.of("pdf")));

    try (RunCoordinator coordinator = new BankboteConfiguration().runCoordinator(properties)) {
      assertThat(coordinator.running()).isFalse();
    }
  }
}
