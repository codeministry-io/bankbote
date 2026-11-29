package com.encircle360.oss.bankbote.config;

import java.net.URI;
import java.nio.file.Path;
import java.time.Duration;
import java.time.LocalDate;
import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import org.springframework.boot.context.properties.ConfigurationProperties;
import org.springframework.boot.context.properties.bind.ConstructorBinding;
import org.springframework.boot.context.properties.bind.DefaultValue;
import org.springframework.util.unit.DataSize;

/**
 * The configuration of Bankbote under {@code bankbote.*}. Secrets are never values here, only paths
 * of files; {@link ConfigurationCheck} checks everything at start.
 *
 * @param lookbackDays how many days back a regular run looks
 * @param backfillFrom the first booking date of the first run after the start, or null
 * @param timeZone the time zone that decides which day today is
 * @param schedule the cron expression of the runs by schedule, {@code -} for none
 * @param notifyDelay how long after a notification of Hibiscus Server the run starts
 * @param hibiscus the Hibiscus Server, or null when PayPal is the only source
 * @param targets the ERPNext installations, one per company
 * @param accounts which account goes to which target
 * @param statements the electronic statements, or null when none are delivered
 * @param paypal the PayPal business accounts, or null when there are none
 */
@ConfigurationProperties("bankbote")
public record BankboteProperties(
    @DefaultValue("14") int lookbackDays,
    LocalDate backfillFrom,
    @DefaultValue("Europe/Berlin") String timeZone,
    @DefaultValue("0 0 * * * *") String schedule,
    @DefaultValue("60s") Duration notifyDelay,
    Hibiscus hibiscus,
    List<Target> targets,
    List<Account> accounts,
    Statements statements,
    PayPal paypal) {

  @ConstructorBinding
  public BankboteProperties {
    targets = targets == null ? List.of() : List.copyOf(targets);
    accounts = accounts == null ? List.of() : List.copyOf(accounts);
  }

  /** The configuration without PayPal. */
  public BankboteProperties(
      int lookbackDays,
      LocalDate backfillFrom,
      String timeZone,
      String schedule,
      Duration notifyDelay,
      Hibiscus hibiscus,
      List<Target> targets,
      List<Account> accounts,
      Statements statements) {
    this(
        lookbackDays,
        backfillFrom,
        timeZone,
        schedule,
        notifyDelay,
        hibiscus,
        targets,
        accounts,
        statements,
        null);
  }

  /** The configuration without statements. */
  public BankboteProperties(
      int lookbackDays,
      LocalDate backfillFrom,
      String timeZone,
      String schedule,
      Duration notifyDelay,
      Hibiscus hibiscus,
      List<Target> targets,
      List<Account> accounts) {
    this(
        lookbackDays,
        backfillFrom,
        timeZone,
        schedule,
        notifyDelay,
        hibiscus,
        targets,
        accounts,
        null);
  }

  /**
   * The Hibiscus Server.
   *
   * @param url the base URL, such as {@code https://127.0.0.1:8080}
   * @param certificate the PEM file with the certificate of the server, the only one trusted
   * @param username the user name; Hibiscus Server takes any but an empty one and checks only the
   *     password
   * @param passwordFile the file with the master password
   */
  public record Hibiscus(
      URI url,
      Path certificate,
      @DefaultValue("admin") String username,
      Path passwordFile,
      @DefaultValue("10s") Duration connectTimeout,
      @DefaultValue("120s") Duration requestTimeout) {}

  /**
   * An ERPNext installation of one company.
   *
   * @param name the name the accounts refer to
   * @param url the base URL of the site
   * @param apiKeyFile the file with the API key of the service user
   * @param apiSecretFile the file with the API secret of the service user
   * @param certificateAuthorities a PEM file with the authorities to trust instead of those of the
   *     system, or null
   * @param allowPlainHttp whether {@code http} is accepted, for a site in the same trusted network
   * @param statementMode how statements reach this target, {@code attachment} or {@code document};
   *     a text, so that {@link ConfigurationCheck} names an unknown value
   */
  public record Target(
      String name,
      URI url,
      Path apiKeyFile,
      Path apiSecretFile,
      Path certificateAuthorities,
      @DefaultValue("false") boolean allowPlainHttp,
      @DefaultValue("10s") Duration connectTimeout,
      @DefaultValue("60s") Duration requestTimeout,
      @DefaultValue("attachment") String statementMode) {

    @ConstructorBinding
    public Target {}

    /** A target whose statements are attached to the Bank Account. */
    public Target(
        String name,
        URI url,
        Path apiKeyFile,
        Path apiSecretFile,
        Path certificateAuthorities,
        boolean allowPlainHttp,
        Duration connectTimeout,
        Duration requestTimeout) {
      this(
          name,
          url,
          apiKeyFile,
          apiSecretFile,
          certificateAuthorities,
          allowPlainHttp,
          connectTimeout,
          requestTimeout,
          "attachment");
    }
  }

  /**
   * An account and the one target it goes to: an account at Hibiscus Server, known by its IBAN or,
   * when it has none, by its account number, or one currency of a PayPal business account.
   *
   * @param iban the IBAN of the account, or null
   * @param accountNumber the account number of an account that Hibiscus Server holds without an
   *     IBAN, or null
   * @param paypal the merchant id of the PayPal business account, or null
   * @param currency the currency of the PayPal account, ISO 4217
   * @param target the name of the target
   */
  public record Account(
      String iban, String accountNumber, String paypal, String currency, String target) {

    @ConstructorBinding
    public Account {}

    /** An account with IBAN or a PayPal account. */
    public Account(String iban, String paypal, String currency, String target) {
      this(iban, null, paypal, currency, target);
    }

    /** An account with IBAN. */
    public Account(String iban, String target) {
      this(iban, null, null, null, target);
    }

    /** An account of Hibiscus Server without an IBAN, known by its account number. */
    public static Account withNumber(String accountNumber, String target) {
      return new Account(null, accountNumber, null, null, target);
    }
  }

  /**
   * PayPal business accounts, each a source of its own.
   *
   * @param url PayPal's address, live by default
   * @param certificateAuthorities a PEM file with the authorities to trust instead of those of the
   *     system, or null; only with it another host than PayPal's two is accepted
   * @param merchants the business accounts
   * @param connectTimeout the limit for a connection
   * @param requestTimeout the limit for one answer
   * @param rateLimitWait the longest time one call waits in total for HTTP 429
   * @param balanceCheck {@code enforce}, {@code report} or {@code off}; a text, so that {@link
   *     ConfigurationCheck} names an unknown value
   */
  public record PayPal(
      @DefaultValue("https://api-m.paypal.com") URI url,
      Path certificateAuthorities,
      List<Merchant> merchants,
      @DefaultValue("10s") Duration connectTimeout,
      @DefaultValue("60s") Duration requestTimeout,
      @DefaultValue("60s") Duration rateLimitWait,
      @DefaultValue("enforce") String balanceCheck) {

    public PayPal {
      merchants = merchants == null ? List.of() : List.copyOf(merchants);
    }
  }

  /**
   * A PayPal business account and the credentials of its REST app, as files.
   *
   * @param merchantId the merchant id (payer id) of the account, 13 characters
   * @param clientIdFile the file with the client id
   * @param clientSecretFile the file with the client secret
   */
  public record Merchant(String merchantId, Path clientIdFile, Path clientSecretFile) {}

  /**
   * The electronic statements that Hibiscus stores as files.
   *
   * @param directory the directory to read, one directory per account named by its IBAN
   * @param folder the folder of ERPNext's file manager the files go to
   * @param maxSize the largest file delivered
   * @param extensions the extensions of the files delivered
   */
  public record Statements(
      Path directory,
      @DefaultValue("Home/Kontoauszüge") String folder,
      @DefaultValue("20MB") DataSize maxSize,
      @DefaultValue("pdf") List<String> extensions) {

    public Statements {
      extensions =
          extensions == null
              ? List.of()
              : Collections.unmodifiableList(new ArrayList<>(extensions));
    }
  }
}
