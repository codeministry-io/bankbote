package com.encircle360.oss.bankbote.config;

import com.encircle360.oss.bankbote.account.AccountKey;
import com.encircle360.oss.bankbote.account.Iban;
import com.encircle360.oss.bankbote.config.BankboteProperties.Account;
import com.encircle360.oss.bankbote.config.BankboteProperties.Hibiscus;
import com.encircle360.oss.bankbote.config.BankboteProperties.Merchant;
import com.encircle360.oss.bankbote.config.BankboteProperties.PayPal;
import com.encircle360.oss.bankbote.config.BankboteProperties.Statements;
import com.encircle360.oss.bankbote.config.BankboteProperties.Target;
import com.encircle360.oss.bankbote.delivery.StatementMode;
import com.encircle360.oss.bankbote.hibiscus.HibiscusSource;
import com.encircle360.oss.bankbote.paypal.PayPalClient;
import com.encircle360.oss.bankbote.paypal.PayPalSource;
import com.encircle360.oss.bankbote.secret.Secret;
import com.encircle360.oss.bankbote.secret.SecretFileException;
import com.encircle360.oss.bankbote.tls.TlsConfigurationException;
import com.encircle360.oss.bankbote.tls.TlsContexts;
import java.net.InetAddress;
import java.net.URI;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Clock;
import java.time.DateTimeException;
import java.time.Duration;
import java.time.LocalDate;
import java.time.ZoneId;
import java.time.ZoneOffset;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Currency;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Objects;
import java.util.Set;
import java.util.regex.Pattern;
import java.util.stream.Collectors;
import org.springframework.core.env.PropertyResolver;
import org.springframework.scheduling.support.CronExpression;
import org.springframework.util.unit.DataSize;

/**
 * Checks the whole configuration before Bankbote starts and names every problem at once. Secret
 * files and certificates are read here too, so a start never ends with a missing file later.
 */
public final class ConfigurationCheck {

  private static final Pattern TARGET_NAME = Pattern.compile("[a-z0-9][a-z0-9-]{0,62}");

  /**
   * Hibiscus Server gives at most 9999 days, and the source asks for three days beyond the window.
   */
  private static final int MAX_LOOKBACK_DAYS = 9996;

  /** Bankbote holds a statement in memory, and Frappe's own limit is 25 MB unless raised. */
  static final DataSize MAX_STATEMENT_SIZE = DataSize.ofMegabytes(100);

  private static final Pattern EXTENSION = Pattern.compile("[A-Za-z0-9]{1,16}");

  private ConfigurationCheck() {}

  /** Every problem of the configuration, empty when there is none. */
  public static List<String> problems(BankboteProperties properties, Clock clock) {
    List<String> problems = new ArrayList<>();
    general(properties, clock, problems);
    sources(properties, problems);
    Set<String> targetNames = targets(properties.targets(), problems);
    accounts(properties, targetNames, problems);
    if (properties.paypal() != null) {
      merchantsWithoutAccount(properties.paypal(), properties.accounts(), problems);
    }
    if (properties.statements() != null) {
      if (properties.hibiscus() == null) {
        problems.add("bankbote.statements needs bankbote.hibiscus");
      }
      statements(properties.statements(), problems);
    }
    return problems;
  }

  /** Throws when the configuration has a problem. */
  public static void requireValid(BankboteProperties properties, Clock clock) {
    List<String> problems = problems(properties, clock);
    if (!problems.isEmpty()) {
      throw new InvalidConfigurationException(problems);
    }
  }

  /**
   * Every problem of the probe port, empty when there is none. A management server of its own is
   * refused: the native image fixes the management context when it is built, so such a server would
   * either never listen or stop the start with a message that names no cause.
   */
  public static List<String> probeProblems(ProbeProperties probes, PropertyResolver environment) {
    List<String> problems = new ArrayList<>();
    for (String key : List.of("management.server.port", "management.server.address")) {
      if (environment.containsProperty(key)) {
        problems.add(
            key
                + " is not supported: the native image has no separate management server; probes"
                + " from outside use bankbote.probes.port");
      }
    }
    Integer port = probes.port();
    if (port == null) {
      if (probes.address() != null) {
        problems.add("bankbote.probes.address needs bankbote.probes.port");
      }
      return problems;
    }
    if (port < 1 || port > 65535) {
      problems.add("bankbote.probes.port must be between 1 and 65535");
    } else if (port.equals(environment.getProperty("server.port", Integer.class))) {
      problems.add("bankbote.probes.port must differ from server.port");
    }
    if (probes.address() != null) {
      try {
        InetAddress.ofLiteral(probes.address());
      } catch (IllegalArgumentException e) {
        problems.add("bankbote.probes.address is not an IP address: " + probes.address());
      }
    }
    return problems;
  }

  private static void general(BankboteProperties properties, Clock clock, List<String> problems) {
    if (properties.lookbackDays() < 1 || properties.lookbackDays() > MAX_LOOKBACK_DAYS) {
      problems.add("bankbote.lookback-days must be between 1 and " + MAX_LOOKBACK_DAYS);
    }
    ZoneId zone = null;
    try {
      zone = ZoneId.of(properties.timeZone());
    } catch (DateTimeException | NullPointerException e) {
      // reported below, after backfill-from, which is checked against UTC then
    }
    ZoneId today = zone == null ? ZoneOffset.UTC : zone;
    if (properties.backfillFrom() != null
        && properties.backfillFrom().isAfter(LocalDate.now(clock.withZone(today)))) {
      problems.add("bankbote.backfill-from must not lie in the future");
    }
    if (zone == null) {
      problems.add("bankbote.time-zone is not a time zone: " + properties.timeZone());
    }
    String schedule = properties.schedule();
    if (!"-".equals(schedule)
        && (schedule == null || !CronExpression.isValidExpression(schedule))) {
      problems.add("bankbote.schedule is neither a cron expression nor -");
    }
    if (properties.notifyDelay() == null || properties.notifyDelay().isNegative()) {
      problems.add("bankbote.notify-delay must not be negative");
    }
  }

  /**
   * Each configured source by its own rules, and at least one source. Hibiscus Server is the only
   * source of the configuration so far, which is why its absence is named.
   */
  private static void sources(BankboteProperties properties, List<String> problems) {
    int configured = 0;
    if (properties.hibiscus() != null) {
      hibiscus(properties.hibiscus(), problems);
      configured++;
    }
    if (properties.paypal() != null) {
      paypal(properties.paypal(), problems);
      configured++;
    }
    if (configured == 0) {
      problems.add("bankbote.hibiscus is missing");
    }
  }

  private static final String MERCHANT_ID =
      " is not a PayPal merchant id: 13 characters of A to Z without I and O and of 2 to 9";

  private static final Pattern PAYPAL_ID = Pattern.compile("[2-9A-HJ-NP-Z]{13}");

  private static void paypal(PayPal paypal, List<String> problems) {
    String prefix = "bankbote.paypal";
    URI url = paypal.url();
    url(prefix + ".url", url, false, "must use https", problems);
    if (url != null) {
      String path = Objects.toString(url.getRawPath(), "");
      if (!path.isEmpty() && !path.equals("/")) {
        problems.add(prefix + ".url must not carry a path");
      }
      if (paypal.certificateAuthorities() == null && !PayPalClient.isPayPalHost(url)) {
        problems.add(
            prefix
                + ".url must be "
                + PayPalClient.LIVE
                + " or "
                + PayPalClient.SANDBOX
                + " unless "
                + prefix
                + ".certificate-authorities is set");
      }
    }
    if (paypal.certificateAuthorities() != null) {
      check(
          prefix + ".certificate-authorities",
          () -> TlsContexts.trustingAuthorities(paypal.certificateAuthorities()),
          problems);
    }
    if (paypal.merchants().isEmpty()) {
      problems.add(prefix + ".merchants is empty");
    }
    Map<String, Integer> counts = new LinkedHashMap<>();
    for (int i = 0; i < paypal.merchants().size(); i++) {
      Merchant merchant = paypal.merchants().get(i);
      String key = prefix + ".merchants[" + i + "]";
      if (validMerchantId(merchant.merchantId())) {
        counts.merge(merchant.merchantId(), 1, Integer::sum);
      } else {
        problems.add(key + ".merchant-id" + MERCHANT_ID);
      }
      secret(key + ".client-id-file", merchant.clientIdFile(), problems);
      secret(key + ".client-secret-file", merchant.clientSecretFile(), problems);
    }
    counts.forEach((id, count) -> {
      if (count > 1) {
        problems.add(
            prefix
                + ".merchants: the merchant "
                + PayPalClient.mask(id)
                + " is configured "
                + count
                + " times");
      }
    });
    positive(prefix + ".connect-timeout", paypal.connectTimeout(), problems);
    positive(prefix + ".request-timeout", paypal.requestTimeout(), problems);
    if (paypal.rateLimitWait() == null || paypal.rateLimitWait().isNegative()) {
      problems.add(prefix + ".rate-limit-wait must not be negative");
    }
    if (PayPalSource.BalanceCheck.parse(paypal.balanceCheck()).isEmpty()) {
      problems.add(
          prefix + ".balance-check is none of enforce, report and off: " + paypal.balanceCheck());
    }
  }

  private static boolean validMerchantId(String id) {
    return id != null && PAYPAL_ID.matcher(id).matches();
  }

  /** A currency of ISO 4217 with a fixed number of decimals, which PayPal amounts need. */
  private static boolean validCurrency(String code) {
    if (!code.matches("[A-Z]{3}")) {
      return false;
    }
    try {
      return Currency.getInstance(code).getDefaultFractionDigits() >= 0;
    } catch (IllegalArgumentException e) {
      return false;
    }
  }

  private static void merchantsWithoutAccount(
      PayPal paypal, List<Account> accounts, List<String> problems) {
    Set<String> routed = new HashSet<>();
    accounts.forEach(account -> routed.add(account.paypal()));
    for (int i = 0; i < paypal.merchants().size(); i++) {
      String id = paypal.merchants().get(i).merchantId();
      if (validMerchantId(id) && !routed.contains(id)) {
        problems.add(
            "bankbote.paypal.merchants["
                + i
                + "] ("
                + PayPalClient.mask(id)
                + ") has no account in bankbote.accounts");
      }
    }
  }

  private static void hibiscus(Hibiscus hibiscus, List<String> problems) {
    String prefix = "bankbote.hibiscus";
    url(prefix + ".url", hibiscus.url(), false, "must use https", problems);
    if (hibiscus.certificate() == null) {
      problems.add(prefix + ".certificate is missing");
    } else {
      check(prefix + ".certificate", () -> TlsContexts.pinned(hibiscus.certificate()), problems);
    }
    if (hibiscus.username() == null || hibiscus.username().isBlank()) {
      problems.add(
          prefix + ".username must not be empty: Hibiscus Server refuses an empty user name");
    }
    secret(prefix + ".password-file", hibiscus.passwordFile(), problems);
    positive(prefix + ".connect-timeout", hibiscus.connectTimeout(), problems);
    positive(prefix + ".request-timeout", hibiscus.requestTimeout(), problems);
  }

  private static Set<String> targets(List<Target> targets, List<String> problems) {
    if (targets.isEmpty()) {
      problems.add("bankbote.targets is empty");
    }
    Map<String, URI> urls = new LinkedHashMap<>();
    for (int i = 0; i < targets.size(); i++) {
      Target target = targets.get(i);
      String prefix = "bankbote.targets[" + i + "]";
      if (target.name() == null || !TARGET_NAME.matcher(target.name()).matches()) {
        problems.add(prefix + ".name must be 1 to 63 lowercase letters, digits or dashes");
      }
      url(
          prefix + ".url",
          target.url(),
          target.allowPlainHttp(),
          "must use https, or http with allow-plain-http",
          problems);
      secret(prefix + ".api-key-file", target.apiKeyFile(), problems);
      secret(prefix + ".api-secret-file", target.apiSecretFile(), problems);
      if (target.certificateAuthorities() != null) {
        check(
            prefix + ".certificate-authorities",
            () -> TlsContexts.trustingAuthorities(target.certificateAuthorities()),
            problems);
      }
      positive(prefix + ".connect-timeout", target.connectTimeout(), problems);
      positive(prefix + ".request-timeout", target.requestTimeout(), problems);
      if (StatementMode.parse(target.statementMode()).isEmpty()) {
        problems.add(
            prefix
                + ".statement-mode is neither attachment nor document: "
                + target.statementMode());
      }
    }
    Map<String, Long> counts =
        targets.stream()
            .map(Target::name)
            .filter(Objects::nonNull)
            .collect(
                Collectors.groupingBy(name -> name, LinkedHashMap::new, Collectors.counting()));
    counts.forEach((name, count) -> {
      if (count > 1) {
        problems.add("bankbote.targets: the name " + name + " is used " + count + " times");
      }
    });
    for (Target target : targets) {
      if (target.url() == null || target.name() == null) {
        continue;
      }
      String site = site(target.url());
      urls.entrySet().stream()
          .filter(
              entry -> site(entry.getValue()).equals(site) && !entry.getKey().equals(target.name()))
          .findFirst()
          .ifPresent(entry ->
              problems.add(
                  "bankbote.targets: "
                      + entry.getKey()
                      + " and "
                      + target.name()
                      + " point at the same ERPNext"));
      urls.putIfAbsent(target.name(), target.url());
    }
    return counts.keySet();
  }

  /** The address of a site without the case of its host and a trailing slash. */
  private static String site(URI url) {
    String text =
        url.getScheme()
            + "://"
            + Objects.toString(url.getHost(), "").toLowerCase(Locale.ROOT)
            + ":"
            + url.getPort()
            + Objects.toString(url.getRawPath(), "");
    return text.endsWith("/") ? text.substring(0, text.length() - 1) : text;
  }

  private static void accounts(
      BankboteProperties properties, Set<String> targetNames, List<String> problems) {
    List<Account> accounts = properties.accounts();
    if (accounts.isEmpty()) {
      problems.add("bankbote.accounts is empty");
    }
    Set<String> merchants = new HashSet<>();
    if (properties.paypal() != null) {
      properties.paypal().merchants().forEach(merchant -> merchants.add(merchant.merchantId()));
    }
    Map<AccountKey, Integer> counts = new LinkedHashMap<>();
    for (int i = 0; i < accounts.size(); i++) {
      Account account = accounts.get(i);
      String prefix = "bankbote.accounts[" + i + "]";
      AccountKey key;
      if (account.paypal() == null) {
        boolean byNumber = account.accountNumber() != null;
        if (byNumber && account.iban() != null) {
          problems.add(prefix + " has both iban and account-number; an account has exactly one");
          continue;
        }
        try {
          key =
              byNumber
                  ? HibiscusSource.accountNumber(account.accountNumber())
                  : Iban.parse(account.iban());
        } catch (IllegalArgumentException e) {
          problems.add(prefix + (byNumber ? ".account-number: " : ".iban: ") + e.getMessage());
          continue;
        }
        if (account.currency() != null) {
          problems.add(prefix + ".currency belongs to a PayPal account only");
        }
        if (properties.hibiscus() == null && properties.paypal() != null) {
          problems.add(
              prefix
                  + " ("
                  + key.masked()
                  + ") is an account with "
                  + key.kind().noun()
                  + ", which needs bankbote.hibiscus");
        }
      } else {
        if (account.iban() != null) {
          problems.add(prefix + " has both iban and paypal; an account has exactly one");
          continue;
        }
        if (account.accountNumber() != null) {
          problems.add(prefix + " has both account-number and paypal; an account has exactly one");
          continue;
        }
        if (!validMerchantId(account.paypal())) {
          problems.add(prefix + ".paypal" + MERCHANT_ID);
          continue;
        }
        if (account.currency() == null) {
          problems.add(prefix + ".currency is missing");
          continue;
        }
        if (!validCurrency(account.currency())) {
          problems.add(
              prefix
                  + ".currency is not an ISO 4217 currency code with a fixed number of decimals: "
                  + account.currency());
          continue;
        }
        key = PayPalSource.key(account.paypal(), account.currency());
        if (!merchants.contains(account.paypal())) {
          problems.add(
              prefix
                  + " ("
                  + key.masked()
                  + ") names a merchant that bankbote.paypal.merchants does not configure");
        }
      }
      counts.merge(key, 1, Integer::sum);
      if (account.target() == null || account.target().isBlank()) {
        problems.add(prefix + ".target is missing");
      } else if (!targetNames.contains(account.target())) {
        problems.add(
            prefix + " (" + key.masked() + ") is mapped to the unknown target " + account.target());
      }
    }
    counts.forEach((iban, count) -> {
      if (count > 1) {
        problems.add(
            "bankbote.accounts: the account " + iban.masked() + " is mapped " + count + " times");
      }
    });
  }

  private static void statements(Statements statements, List<String> problems) {
    String prefix = "bankbote.statements";
    Path directory = statements.directory();
    if (directory == null) {
      problems.add(prefix + ".directory is missing");
    } else if (!Files.isDirectory(directory) || !Files.isReadable(directory)) {
      problems.add(prefix + ".directory is not a readable directory: " + directory);
    }
    String folder = statements.folder();
    if (folder == null
        || !(folder.equals("Home") || folder.startsWith("Home/"))
        || Arrays.stream(folder.split("/", -1))
            .anyMatch(
                segment -> segment.isBlank() || segment.equals(".") || segment.equals(".."))) {
      problems.add(prefix + ".folder must be Home or a folder below it, such as Home/Kontoauszüge");
    }
    DataSize maxSize = statements.maxSize();
    if (maxSize == null
        || maxSize.toBytes() < 1
        || maxSize.toBytes() > MAX_STATEMENT_SIZE.toBytes()) {
      problems.add(prefix + ".max-size must be between 1B and 100MB");
    }
    if (statements.extensions().isEmpty()
        || statements.extensions().stream()
            .anyMatch(extension -> extension == null || !EXTENSION.matcher(extension).matches())) {
      problems.add(
          prefix
              + ".extensions must name one or more extensions of letters and digits, such as pdf");
    }
  }

  private static void url(
      String key, URI url, boolean allowPlainHttp, String schemeProblem, List<String> problems) {
    if (url == null) {
      problems.add(key + " is missing");
      return;
    }
    boolean https = "https".equalsIgnoreCase(url.getScheme());
    boolean http = "http".equalsIgnoreCase(url.getScheme());
    if (!https && !(http && allowPlainHttp)) {
      problems.add(key + " " + schemeProblem);
    }
    if (url.getRawUserInfo() != null || url.getRawQuery() != null || url.getRawFragment() != null) {
      problems.add(key + " must not carry user info, a query or a fragment");
    }
  }

  private static void secret(String key, Path file, List<String> problems) {
    check(key, () -> Secret.fromFile(file), problems);
  }

  private static void check(String key, Runnable load, List<String> problems) {
    try {
      load.run();
    } catch (SecretFileException | TlsConfigurationException e) {
      problems.add(key + ": " + e.getMessage());
    }
  }

  private static void positive(String key, Duration duration, List<String> problems) {
    if (duration == null || duration.isNegative() || duration.isZero()) {
      problems.add(key + " must be positive");
    }
  }
}
