package com.encircle360.oss.bankbote.config;

import com.encircle360.oss.bankbote.account.Iban;
import com.encircle360.oss.bankbote.config.BankboteProperties.Hibiscus;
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
import com.encircle360.oss.bankbote.secret.Secret;
import com.encircle360.oss.bankbote.statements.StatementDirectory;
import com.encircle360.oss.bankbote.tls.TlsContexts;
import java.time.Clock;
import java.time.ZoneId;
import java.util.List;
import java.util.stream.Collectors;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.scheduling.annotation.EnableScheduling;

/** Builds Bankbote from its checked configuration. */
@Configuration(proxyBeanMethods = false)
@EnableScheduling
public class BankboteConfiguration {

  @Bean
  RunCoordinator runCoordinator(BankboteProperties properties) {
    ConfigurationCheck.requireValid(properties, Clock.systemUTC());
    Clock clock = Clock.system(ZoneId.of(properties.timeZone()));
    Hibiscus hibiscus = properties.hibiscus();
    HibiscusSource source =
        new HibiscusSource(
            new HibiscusClient(
                hibiscus.url(),
                hibiscus.username(),
                Secret.fromFile(hibiscus.passwordFile()),
                TlsContexts.pinned(hibiscus.certificate()),
                hibiscus.connectTimeout(),
                hibiscus.requestTimeout()),
            clock);
    List<ErpNextClient> targets =
        properties.targets().stream().map(BankboteConfiguration::client).toList();
    List<Route> routes =
        properties.accounts().stream()
            .map(account -> new Route(Iban.parse(account.iban()), account.target()))
            .toList();
    Statements statements = properties.statements();
    Delivery delivery =
        new Delivery(
            source,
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
