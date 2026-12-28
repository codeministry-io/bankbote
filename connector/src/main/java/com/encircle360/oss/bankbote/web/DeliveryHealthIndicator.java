package com.encircle360.oss.bankbote.web;

import com.encircle360.oss.bankbote.account.AccountKey;
import com.encircle360.oss.bankbote.delivery.AccountReport;
import com.encircle360.oss.bankbote.delivery.RunCoordinator;
import com.encircle360.oss.bankbote.delivery.RunReport;
import com.encircle360.oss.bankbote.delivery.SourceReport;
import com.encircle360.oss.bankbote.delivery.StatementReport;
import com.encircle360.oss.bankbote.delivery.TargetReport;
import com.encircle360.oss.bankbote.delivery.UnmappedAccount;
import com.encircle360.oss.bankbote.source.SourceDetails;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import org.springframework.boot.health.contributor.Health;
import org.springframework.boot.health.contributor.HealthIndicator;
import org.springframework.stereotype.Component;

/**
 * The health component {@code delivery}: the last run per source, target and account, with counts,
 * masked IBANs and account numbers and error messages, which never carry a secret or personal data,
 * and the date of a backfill that no run has completed yet. An account shows its masked key as
 * {@code iban} when it is an IBAN and as {@code account} otherwise. Down after a run with a
 * failure, up otherwise; liveness and readiness do not depend on it.
 */
@Component("delivery")
public class DeliveryHealthIndicator implements HealthIndicator {

  private final RunCoordinator coordinator;

  public DeliveryHealthIndicator(RunCoordinator coordinator) {
    this.coordinator = coordinator;
  }

  @Override
  public Health health() {
    Optional<RunReport> last = coordinator.lastReport();
    Health.Builder health =
        last.map(report -> report.successful() ? Health.up() : Health.down()).orElseGet(Health::up);
    health.withDetail("running", coordinator.running());
    coordinator
        .pendingBackfill()
        .ifPresent(from -> health.withDetail("backfillFrom", from.toString()));
    last.ifPresent(report -> health.withDetail("lastRun", details(report)));
    return health.build();
  }

  static Map<String, Object> details(RunReport report) {
    Map<String, Object> run = new LinkedHashMap<>();
    run.put("startedAt", String.valueOf(report.startedAt()));
    run.put("finishedAt", String.valueOf(report.finishedAt()));
    run.put("from", report.from().toString());
    run.put("successful", report.successful());
    run.put("sourceError", report.sourceError());
    run.put("sources", report.sources().stream().map(DeliveryHealthIndicator::source).toList());
    run.put("targets", report.targets().stream().map(DeliveryHealthIndicator::target).toList());
    run.put("unmapped", report.unmapped().stream().map(DeliveryHealthIndicator::unmapped).toList());
    if (report.unmappedStatements() != null) {
      run.put(
          "unmappedStatements",
          report.unmappedStatements().stream()
              .map(directory -> {
                Map<String, Object> details = new LinkedHashMap<>();
                details.put("iban", directory.iban());
                details.put("files", directory.files());
                return details;
              })
              .toList());
    }
    return run;
  }

  private static Map<String, Object> source(SourceReport source) {
    Map<String, Object> details = new LinkedHashMap<>();
    details.put("name", source.name());
    details.put("accounts", source.accounts());
    details.put("successful", source.successful());
    details.put("error", source.error());
    if (!source.notes().isEmpty()) {
      details.put("notes", source.notes());
    }
    return details;
  }

  /**
   * The masked key under {@code iban} for an IBAN, as ever, and under {@code account} otherwise.
   */
  private static void key(Map<String, Object> details, AccountKey.Kind kind, String masked) {
    details.put(kind == AccountKey.Kind.IBAN ? "iban" : "account", masked);
  }

  private static Map<String, Object> target(TargetReport target) {
    Map<String, Object> details = new LinkedHashMap<>();
    details.put("name", target.name());
    details.put("successful", target.successful());
    details.put("error", target.error());
    if (target.statementMode() != null) {
      details.put("statementMode", target.statementMode());
    }
    if (target.note() != null) {
      details.put("note", target.note());
    }
    List<Map<String, Object>> accounts =
        target.accounts().stream().map(DeliveryHealthIndicator::account).toList();
    details.put("accounts", accounts);
    return details;
  }

  private static Map<String, Object> account(AccountReport account) {
    Map<String, Object> details = new LinkedHashMap<>();
    key(details, account.kind(), account.account());
    details.put("found", account.found());
    details.put("delivered", account.delivered());
    details.put("existing", account.existing());
    details.put("pending", account.pending());
    details.put("failed", account.failed());
    details.put("withBankId", account.withBankId());
    if (account.beforeEarliestDate() > 0) {
      details.put("beforeEarliestDate", account.beforeEarliestDate());
    }
    details.put("error", account.error());
    SourceDetails source = account.details();
    if (source != null) {
      details.put("denied", source.denied());
      details.put("holds", source.holds());
      details.put("releases", source.releases());
      details.put("unresolvedReleases", source.unresolvedReleases());
      details.put("outsideWindow", source.outsideWindow());
      details.put("balance", source.balance().value());
    }
    StatementReport statements = account.statements();
    if (statements != null) {
      Map<String, Object> counts = new LinkedHashMap<>();
      counts.put("found", statements.found());
      counts.put("delivered", statements.delivered());
      counts.put("existing", statements.existing());
      counts.put("skipped", statements.skipped());
      counts.put("failed", statements.failed());
      if (statements.beforeEarliestDate() > 0) {
        counts.put("beforeEarliestDate", statements.beforeEarliestDate());
      }
      if (statements.withoutYear() > 0) {
        counts.put("withoutYear", statements.withoutYear());
      }
      counts.put("error", statements.error());
      details.put("statements", counts);
    }
    return details;
  }

  private static Map<String, Object> unmapped(UnmappedAccount account) {
    Map<String, Object> details = new LinkedHashMap<>();
    key(details, account.kind(), account.account());
    details.put("source", account.source());
    details.put("sourceId", account.sourceId());
    details.put("found", account.found());
    return details;
  }
}
