package com.encircle360.oss.bankbote.delivery;

import com.encircle360.oss.bankbote.source.SourceDetails;
import com.encircle360.oss.bankbote.statements.UnmappedDirectory;
import java.time.Duration;
import java.util.stream.Collectors;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * Writes the summary of a run to the log: counts, masked IBANs and account numbers, and the names
 * of sources and targets, nothing else. A line per source only when the run has several.
 */
public final class RunReportLog {

  private static final Logger LOG = LoggerFactory.getLogger(RunReportLog.class);

  private RunReportLog() {}

  public static void log(RunReport report) {
    boolean severalSources = report.sources().size() > 1;
    boolean notes = report.sources().stream().anyMatch(source -> !source.notes().isEmpty());
    if (severalSources || notes) {
      for (SourceReport source : report.sources()) {
        if (source.successful()) {
          LOG.info(
              "source {}: {} account(s){}",
              source.name(),
              source.accounts(),
              source.notes().stream().map(note -> "; " + note).collect(Collectors.joining()));
        } else {
          LOG.error("source {} cannot be read: {}", source.name(), source.error());
        }
      }
    }
    if (report.sourceError() != null
        && report.sources().stream().noneMatch(SourceReport::successful)) {
      LOG.error("run from {} failed: {}", report.from(), report.sourceError());
      return;
    }
    for (TargetReport target : report.targets()) {
      if (target.error() != null) {
        LOG.warn("target {}: {}", target.name(), target.error());
      }
      if (target.note() != null) {
        LOG.info("target {}: {}", target.name(), target.note());
      }
      for (AccountReport account : target.accounts()) {
        String line =
            "target {} account {}: found {}, delivered {}, existing {}, pending {}, failed {},"
                + " with bank id {}{}{}{}{}";
        Object[] values = {
          target.name(),
          account.account(),
          account.found(),
          account.delivered(),
          account.existing(),
          account.pending(),
          account.failed(),
          account.withBankId(),
          account.beforeEarliestDate() == 0
              ? ""
              : ", before earliest date " + account.beforeEarliestDate(),
          details(account.details()),
          account.error() == null ? "" : " (" + account.error() + ")",
          statements(account.statements(), target.statementMode())
        };
        if (!account.successful()) {
          LOG.warn(line, values);
        } else {
          LOG.info(line, values);
        }
      }
    }
    for (UnmappedAccount account : report.unmapped()) {
      LOG.warn(
          "account {} (id {} at the source{}) is mapped to no target; its {} transaction(s) in the"
              + " window go nowhere",
          account.account(),
          account.sourceId(),
          severalSources ? " " + account.source() : "",
          account.found() < 0 ? "unknown number of" : account.found());
    }
    if (report.unmappedStatements() != null) {
      for (UnmappedDirectory directory : report.unmappedStatements()) {
        if (directory.iban().equals("none")) {
          LOG.warn(
              "{} file(s) of the statements directory are not below a directory named by a valid"
                  + " IBAN; they go nowhere",
              directory.files());
        } else {
          LOG.warn(
              "the statements of account {} are mapped to no target; its {} file(s) go nowhere",
              directory.iban(),
              directory.files());
        }
      }
    }
    LOG.info(
        "run from {} {} in {} ms",
        report.from(),
        report.successful() ? "succeeded" : "ended with failures",
        report.startedAt() == null || report.finishedAt() == null
            ? 0
            : Duration.between(report.startedAt(), report.finishedAt()).toMillis());
  }

  private static String details(SourceDetails details) {
    if (details == null) {
      return "";
    }
    return "; denied "
        + details.denied()
        + ", holds "
        + details.holds()
        + ", releases "
        + details.releases()
        + ", unresolved releases "
        + details.unresolvedReleases()
        + ", outside window "
        + details.outsideWindow()
        + ", balance "
        + details.balance().value();
  }

  private static String statements(StatementReport statements, String mode) {
    if (statements == null) {
      return "";
    }
    return (StatementMode.DOCUMENT.value().equals(mode)
            ? "; statements as documents: found "
            : "; statements: found ")
        + statements.found()
        + ", delivered "
        + statements.delivered()
        + ", existing "
        + statements.existing()
        + ", skipped "
        + statements.skipped()
        + ", failed "
        + statements.failed()
        + (statements.beforeEarliestDate() == 0
            ? ""
            : ", before earliest date " + statements.beforeEarliestDate())
        + (statements.withoutYear() == 0 ? "" : ", without a year " + statements.withoutYear())
        + (statements.error() == null ? "" : " (" + statements.error() + ")");
  }
}
