package com.encircle360.oss.bankbote.delivery;

import com.encircle360.oss.bankbote.statements.UnmappedDirectory;
import java.time.Instant;
import java.time.LocalDate;
import java.util.List;

/**
 * The summary of a run, per target and account, without secrets or personal data.
 *
 * @param startedAt when the run started
 * @param finishedAt when it ended
 * @param from the first booking date of the window
 * @param sourceError null when every source was read; otherwise why not: the message of the source
 *     when the run has one, else each source that could not be read with its name, such as {@code
 *     wallet: …}
 * @param sources what the run read from each source, in the configured order
 * @param targets the targets in their configured order
 * @param unmapped the accounts of the source without a target
 * @param unmappedStatements the files of the statements directory that belong to no mapped account,
 *     or null when statements are not delivered
 */
public record RunReport(
    Instant startedAt,
    Instant finishedAt,
    LocalDate from,
    String sourceError,
    List<SourceReport> sources,
    List<TargetReport> targets,
    List<UnmappedAccount> unmapped,
    List<UnmappedDirectory> unmappedStatements) {

  public RunReport {
    sources = List.copyOf(sources);
    targets = List.copyOf(targets);
    unmapped = List.copyOf(unmapped);
    unmappedStatements = unmappedStatements == null ? null : List.copyOf(unmappedStatements);
  }

  /** The report of a run that names no sources. */
  public RunReport(
      Instant startedAt,
      Instant finishedAt,
      LocalDate from,
      String sourceError,
      List<TargetReport> targets,
      List<UnmappedAccount> unmapped,
      List<UnmappedDirectory> unmappedStatements) {
    this(
        startedAt, finishedAt, from, sourceError, List.of(), targets, unmapped, unmappedStatements);
  }

  /** The report of a run that names no sources, without statements. */
  public RunReport(
      Instant startedAt,
      Instant finishedAt,
      LocalDate from,
      String sourceError,
      List<TargetReport> targets,
      List<UnmappedAccount> unmapped) {
    this(startedAt, finishedAt, from, sourceError, targets, unmapped, null);
  }

  /** Whether every source was read and every target went through without a failure. */
  public boolean successful() {
    return sourceError == null && targets.stream().allMatch(TargetReport::successful);
  }

  /**
   * Whether every source was read and every transaction went through, whatever the statements did.
   * This decides whether a backfill is done: statements are not bound to the window of a run, every
   * run looks at all of them.
   */
  public boolean transactionsSuccessful() {
    return sourceError == null && targets.stream().allMatch(TargetReport::transactionsSuccessful);
  }
}
