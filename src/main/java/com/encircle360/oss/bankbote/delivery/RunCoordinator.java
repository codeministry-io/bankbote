package com.encircle360.oss.bankbote.delivery;

import java.time.Clock;
import java.time.Duration;
import java.time.LocalDate;
import java.util.List;
import java.util.Optional;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.ScheduledExecutorService;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.function.Consumer;
import java.util.function.Function;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * Starts runs, one at a time. Runs execute on a single thread, so two never overlap; while one
 * runs, at most one more waits, and every further request until it starts joins that one.
 *
 * <p>A run that cannot read the source is repeated once after the notification delay.
 *
 * <p>With a backfill, every run starts from its date until the transactions of one of them have
 * gone through, meaning the source was read and every target and account delivered its transactions
 * without a failure; only then do runs look back the configured days. Statements do not count for
 * this: they are not bound to the window, every run looks at all of them.
 *
 * <p>Hibiscus Server notifies once per account and before it has stored the transactions of that
 * synchronisation, so a notification starts a run only after a delay, and all notifications within
 * the delay start the same run.
 */
public final class RunCoordinator implements AutoCloseable {

  private static final Logger LOG = LoggerFactory.getLogger(RunCoordinator.class);

  private final Function<LocalDate, RunReport> run;
  private final Clock clock;
  private final int lookbackDays;
  private final LocalDate backfillFrom;
  private final Duration notifyDelay;
  private final Consumer<RunReport> listener;
  private final ExecutorService worker =
      Executors.newSingleThreadExecutor(
          Thread.ofPlatform().name("bankbote-run").daemon().factory());
  private final ScheduledExecutorService timer =
      Executors.newSingleThreadScheduledExecutor(
          Thread.ofPlatform().name("bankbote-notify").daemon().factory());
  private final AtomicBoolean queued = new AtomicBoolean();
  private final AtomicBoolean notifyPending = new AtomicBoolean();
  private final AtomicBoolean closed = new AtomicBoolean();
  private final AtomicBoolean retried = new AtomicBoolean();
  private volatile boolean running;
  private volatile boolean backfillPending;
  private volatile RunReport last;

  /**
   * @param run delivers what is missing from the given first booking date on
   * @param clock the clock whose zone decides which day today is
   * @param lookbackDays how many days back a regular run looks
   * @param backfillFrom the first booking date of every run until one from it has succeeded, or
   *     null
   * @param notifyDelay how long after a notification the run starts
   * @param listener receives every report, on the thread of the run
   */
  public RunCoordinator(
      Function<LocalDate, RunReport> run,
      Clock clock,
      int lookbackDays,
      LocalDate backfillFrom,
      Duration notifyDelay,
      Consumer<RunReport> listener) {
    this.run = run;
    this.clock = clock;
    this.lookbackDays = lookbackDays;
    this.backfillFrom = backfillFrom;
    this.backfillPending = backfillFrom != null;
    this.notifyDelay = notifyDelay;
    this.listener = listener;
  }

  /**
   * Asks for a run as soon as possible.
   *
   * @return whether a new run was queued; false when one is already waiting
   */
  public boolean requestRun() {
    if (closed.get() || !queued.compareAndSet(false, true)) {
      return false;
    }
    worker.execute(this::runOnce);
    return true;
  }

  /** Asks for a run after the delay of a notification of Hibiscus Server. */
  public void notified() {
    if (closed.get() || !notifyPending.compareAndSet(false, true)) {
      return;
    }
    timer.schedule(
        () -> {
          notifyPending.set(false);
          requestRun();
        },
        notifyDelay.toMillis(),
        TimeUnit.MILLISECONDS);
  }

  /** The report of the last run that ended. */
  public Optional<RunReport> lastReport() {
    return Optional.ofNullable(last);
  }

  /** The first booking date of a backfill that no run has completed yet. */
  public Optional<LocalDate> pendingBackfill() {
    return backfillPending ? Optional.of(backfillFrom) : Optional.empty();
  }

  /** Whether a run is in progress. */
  public boolean running() {
    return running;
  }

  private void runOnce() {
    queued.set(false);
    running = true;
    boolean backfill = backfillPending;
    LocalDate from = backfill ? backfillFrom : LocalDate.now(clock).minusDays(lookbackDays);
    RunReport report;
    try {
      report = run.apply(from);
    } catch (RuntimeException e) {
      LOG.error("the run from {} failed unexpectedly", from, e);
      report =
          new RunReport(
              clock.instant(),
              clock.instant(),
              from,
              "the run failed unexpectedly: " + e.getClass().getSimpleName(),
              List.of(),
              List.of());
    }
    boolean backfillCompleted = backfill && report.transactionsSuccessful();
    if (backfillCompleted) {
      backfillPending = false;
    }
    last = report;
    try {
      listener.accept(report);
    } finally {
      running = false;
    }
    if (backfillCompleted) {
      LOG.info(
          "the backfill from {} is complete; runs go back {} days from now on",
          backfillFrom,
          lookbackDays);
    }
    if (report.sourceError() == null) {
      retried.set(false);
    } else if (!retried.getAndSet(true)) {
      retryLater();
    }
  }

  /**
   * Hibiscus Server answers its JSON beans with HTTP 500 for a moment after its start, before it
   * has registered them; a run that could not read the source is therefore repeated once after the
   * notification delay, and again only after a run has succeeded.
   */
  private void retryLater() {
    if (closed.get()) {
      return;
    }
    timer.schedule(this::requestRun, notifyDelay.toMillis(), TimeUnit.MILLISECONDS);
  }

  @Override
  public void close() {
    closed.set(true);
    worker.shutdownNow();
    timer.shutdownNow();
  }
}
