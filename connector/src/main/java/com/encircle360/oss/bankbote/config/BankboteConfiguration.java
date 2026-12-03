package com.encircle360.oss.bankbote.config;

import com.encircle360.oss.bankbote.account.AccountKey;
import com.encircle360.oss.bankbote.account.Iban;
import com.encircle360.oss.bankbote.config.BankboteProperties.Account;
import com.encircle360.oss.bankbote.config.BankboteProperties.Hibiscus;
import com.encircle360.oss.bankbote.config.BankboteProperties.Merchant;
import com.encircle360.oss.bankbote.config.BankboteProperties.PayPal;
import com.encircle360.oss.bankbote.config.BankboteProperties.Statements;
import com.encircle360.oss.bankbote.config.BankboteProperties.Target;
import com.encircle360.oss.bankbote.delivery.Delivery;
import com.encircle360.oss.bankbote.delivery.Route;
import com.encircle360.oss.bankbote.delivery.RunCoordinator;
import com.encircle360.oss.bankbote.delivery.RunReportLog;
import com.encircle360.oss.bankbote.delivery.StatementMode;
import com.encircle360.oss.bankbote.erpnext.ErpNextClient;
import com.encircle360.oss.bankbote.hibiscus.HibiscusClient;
import com.encircle360.oss.bankbote.hibiscus.HibiscusSource;
import com.encircle360.oss.bankbote.paypal.PayPalClient;
import com.encircle360.oss.bankbote.paypal.PayPalSource;
import com.encircle360.oss.bankbote.secret.Secret;
import com.encircle360.oss.bankbote.statements.StatementDirectory;
import com.encircle360.oss.bankbote.tls.TlsContexts;
import java.time.Clock;
import java.time.ZoneId;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Set;
import java.util.stream.Collectors;
import org.springframework.beans.factory.ObjectProvider;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.scheduling.annotation.EnableScheduling;

/**
 * Builds Bankbote from its checked configuration: Hibiscus Server as the source {@value
 * Delivery.Source#HIBISCUS}, and after it every further source in the context, each a bean of type
 * {@link Delivery.Source} with a name of its own. Every part reads the time from one clock: the
 * system clock, or a bean of type {@link Clock} in the context.
 */
@Configuration(proxyBeanMethods = false)
@EnableScheduling
public class BankboteConfiguration {

  private final List<Delivery.Source> furtherSources;
  private final Clock clock;

  /** Bankbote with Hibiscus Server as its only source, on the system clock. */
  public BankboteConfiguration() {
    this.furtherSources = List.of();
    this.clock = Clock.systemUTC();
  }

  @Autowired
  public BankboteConfiguration(
      ObjectProvider<Delivery.Source> furtherSources, ObjectProvider<Clock> clock) {
    this.furtherSources = furtherSources.orderedStream().toList();
    this.clock = clock.getIfAvailable(Clock::systemUTC);
  }

  @Bean
  RunCoordinator runCoordinator(BankboteProperties properties) {
    ConfigurationCheck.requireValid(properties, this.clock);
    Clock clock = this.clock.withZone(ZoneId.of(properties.timeZone()));
    List<Delivery.Source> sources = new ArrayList<>();
    Hibiscus hibiscus = properties.hibiscus();
    if (hibiscus != null) {
      sources.add(
          new Delivery.Source(
              Delivery.Source.HIBISCUS,
              new HibiscusSource(
                  new HibiscusClient(
                      hibiscus.url(),
                      hibiscus.username(),
                      Secret.fromFile(hibiscus.passwordFile()),
                      TlsContexts.pinned(hibiscus.certificate()),
                      hibiscus.connectTimeout(),
                      hibiscus.requestTimeout()),
                  clock)));
    }
    if (properties.paypal() != null) {
      sources.addAll(paypal(properties.paypal(), properties.accounts(), clock));
    }
    sources.addAll(furtherSources);
    List<ErpNextClient> targets =
        properties.targets().stream().map(BankboteConfiguration::client).toList();
    List<Route> routes =
        properties.accounts().stream()
            .map(account -> new Route(key(account), account.target()))
            .toList();
    Statements statements = properties.statements();
    Delivery delivery =
        new Delivery(
            sources,
            routes,
            targets,
            clock,
            statements == null
                ? null
                : new Delivery.Statements(
                    new StatementDirectory(
                        statements.directory(),
                        statements.maxSize().toBytes(),
                        statements.extensions(),
                        clock),
                    statements.folder(),
                    properties.targets().stream()
                        .collect(
                            Collectors.toMap(
                                Target::name,
                                target ->
                                    StatementMode.parse(target.statementMode()).orElseThrow()))));
    return new RunCoordinator(
        delivery::run,
        clock,
        properties.lookbackDays(),
        properties.backfillFrom(),
        properties.notifyDelay(),
        RunReportLog::log);
  }

  /** One source per merchant, each with the currencies its accounts route. */
  private static List<Delivery.Source> paypal(PayPal paypal, List<Account> accounts, Clock clock) {
    PayPalSource.BalanceCheck check =
        PayPalSource.BalanceCheck.parse(paypal.balanceCheck()).orElseThrow();
    List<String> ids = paypal.merchants().stream().map(Merchant::merchantId).toList();
    List<String> names = sourceNames(ids);
    List<Delivery.Source> sources = new ArrayList<>();
    for (int i = 0; i < ids.size(); i++) {
      Merchant merchant = paypal.merchants().get(i);
      String id = merchant.merchantId();
      PayPalClient client =
          new PayPalClient(
              id,
              paypal.url(),
              Secret.fromFile(merchant.clientIdFile()),
              Secret.fromFile(merchant.clientSecretFile()),
              paypal.certificateAuthorities() == null
                  ? TlsContexts.system()
                  : TlsContexts.trustingAuthorities(paypal.certificateAuthorities()),
              paypal.connectTimeout(),
              paypal.requestTimeout(),
              paypal.rateLimitWait(),
              clock);
      Set<String> currencies =
          accounts.stream()
              .filter(account -> id.equals(account.paypal()))
              .map(Account::currency)
              .collect(Collectors.toSet());
      sources.add(
          new Delivery.Source(
              names.get(i),
              new PayPalSource(client, id, currencies, clock.getZone(), clock, check)));
    }
    return sources;
  }

  /**
   * The names of the sources of the merchants, in their order: {@code paypal-} and the masked id,
   * stable and without the full id; a mask an earlier merchant has already gets the position of the
   * merchant, from 1, so two sources never share a name.
   */
  static List<String> sourceNames(List<String> merchantIds) {
    Set<String> taken = new HashSet<>();
    List<String> names = new ArrayList<>();
    for (int i = 0; i < merchantIds.size(); i++) {
      String name = "paypal-" + PayPalClient.mask(merchantIds.get(i));
      names.add(taken.add(name) ? name : name + "-" + (i + 1));
    }
    return names;
  }

  /** The key of a configured account, which {@link ConfigurationCheck} has found valid. */
  private static AccountKey key(Account account) {
    if (account.paypal() != null) {
      return PayPalSource.key(account.paypal(), account.currency());
    }
    return account.accountNumber() != null
        ? HibiscusSource.accountNumber(account.accountNumber())
        : Iban.parse(account.iban());
  }

  private static ErpNextClient client(Target target) {
    return new ErpNextClient(
        target.name(),
        target.url(),
        Secret.fromFile(target.apiKeyFile()),
        Secret.fromFile(target.apiSecretFile()),
        target.certificateAuthorities() == null
            ? TlsContexts.system()
            : TlsContexts.trustingAuthorities(target.certificateAuthorities()),
        target.connectTimeout(),
        target.requestTimeout());
  }
}
