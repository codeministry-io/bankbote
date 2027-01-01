package com.encircle360.oss.bankbote.delivery;

import com.encircle360.oss.bankbote.account.AccountKey;
import com.encircle360.oss.bankbote.account.AccountNumber;
import com.encircle360.oss.bankbote.account.Iban;
import com.encircle360.oss.bankbote.erpnext.AttachedFile;
import com.encircle360.oss.bankbote.erpnext.BankboteApp;
import com.encircle360.oss.bankbote.erpnext.CompanyBankAccount;
import com.encircle360.oss.bankbote.erpnext.DeliveredStatement;
import com.encircle360.oss.bankbote.erpnext.ErpNextClient;
import com.encircle360.oss.bankbote.erpnext.ErpNextException;
import com.encircle360.oss.bankbote.erpnext.ExistingTransaction;
import com.encircle360.oss.bankbote.erpnext.InsertedTransaction;
import com.encircle360.oss.bankbote.erpnext.StatementDocument;
import com.encircle360.oss.bankbote.erpnext.StructuredFields;
import com.encircle360.oss.bankbote.source.SourceAccount;
import com.encircle360.oss.bankbote.source.SourceDetails;
import com.encircle360.oss.bankbote.source.SourceEntries;
import com.encircle360.oss.bankbote.source.SourceEntries.Unreadable;
import com.encircle360.oss.bankbote.source.SourceException;
import com.encircle360.oss.bankbote.source.SourceTransaction;
import com.encircle360.oss.bankbote.source.TransactionSource;
import com.encircle360.oss.bankbote.statements.Statement;
import com.encircle360.oss.bankbote.statements.StatementNumber;
import com.encircle360.oss.bankbote.statements.StatementScan;
import com.encircle360.oss.bankbote.statements.StatementSource;
import com.encircle360.oss.bankbote.statements.UnmappedDirectory;
import java.io.IOException;
import java.time.Clock;
import java.time.Instant;
import java.time.LocalDate;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.HashSet;
import java.util.HexFormat;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.Set;
import java.util.concurrent.ExecutionException;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import java.util.stream.Collectors;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * One run: reads the accounts of every source, delivers the booked transactions of each mapped
 * account to its one target and leaves every other account alone.
 *
 * <p>Sources are independent: one that cannot be read fails only the routed accounts it may hold
 * ({@link TransactionSource#mayHold}), and the run delivers the others. An account that a source
 * lists but may not hold is never delivered from that source and is reported as unmapped there. An
 * account that two sources hold is delivered by neither. When no source can be read, no target is
 * asked.
 *
 * <p>Targets run side by side, each in its own virtual thread with its own client, so a target that
 * is down, slow or refuses its key delays and fails only its own accounts. Within a target the
 * accounts run one after another.
 *
 * <p>With statements, each target delivers the statement files of its accounts after all its
 * transactions, so a failing statement never keeps a transaction back: attached to their Bank
 * Accounts, or as Bank Statements of the Bankbote app in the mode {@link StatementMode#DOCUMENT}.
 * With an earliest date, a statement whose path names a year before the year of that date is not
 * delivered, only counted.
 *
 * <p>A target is asked once per run, before its first new transaction or statement document, what
 * its Bankbote app holds ({@link ErpNextClient#ping()}). Its transactions carry the structured bank
 * data only in the fields the app names; without an app, with an older one or with an answer that
 * cannot be read they go as they always did, and the report of the target says so.
 */
public final class Delivery {

  private static final Logger LOG = LoggerFactory.getLogger(Delivery.class);

  /** Oldest first, and in the order of the source within a day. */
  private static final Comparator<SourceTransaction> BOOKING_ORDER =
      Comparator.comparing(SourceTransaction::bookingDate)
          .thenComparing(SourceTransaction::id, TransactionIds.SOURCE_ID_ORDER);

  private static final String PRIVATE_FILES = "/private/files/";
  private static final String BANK_ACCOUNT = "Bank Account";

  /**
   * Where the electronic statements come from, the folder of ERPNext's file manager attachments go
   * to, and the mode of each target by its name; a target without one attaches them.
   */
  public record Statements(
      StatementSource source, String folder, Map<String, StatementMode> modes) {

    public Statements {
      modes = Map.copyOf(modes);
    }

    /** Statements attached to the Bank Accounts of every target. */
    public Statements(StatementSource source, String folder) {
      this(source, folder, Map.of());
    }

    StatementMode mode(String target) {
      return modes.getOrDefault(target, StatementMode.ATTACHMENT);
    }
  }

  /**
   * A source of a run under the name that reports and logs give it.
   *
   * @param name a short name, such as {@value #HIBISCUS}
   * @param source the source
   */
  public record Source(String name, TransactionSource source) {

    /** The name of Hibiscus Server, also of the one source of a delivery built without names. */
    public static final String HIBISCUS = "hibiscus";
  }

  /** A source account and the source that holds it. */
  private record Held(Source source, SourceAccount account) {}

  private final List<Source> sources;
  private final List<Route> routes;
  private final List<ErpNextClient> targets;
  private final Clock clock;
  private final Statements statements;
  private final LocalDate earliestDate;

  /** A delivery from Hibiscus Server alone, without statements. */
  public Delivery(
      TransactionSource source, List<Route> routes, List<ErpNextClient> targets, Clock clock) {
    this(source, routes, targets, clock, null);
  }

  /**
   * A delivery from Hibiscus Server alone.
   *
   * @param statements where statements come from and go to, or null when they are not delivered
   */
  public Delivery(
      TransactionSource source,
      List<Route> routes,
      List<ErpNextClient> targets,
      Clock clock,
      Statements statements) {
    this(List.of(new Source(Source.HIBISCUS, source)), routes, targets, clock, statements);
  }

  /** A delivery from several sources, without statements. */
  public Delivery(
      List<Source> sources, List<Route> routes, List<ErpNextClient> targets, Clock clock) {
    this(sources, routes, targets, clock, null);
  }

  /**
   * @param sources the sources in the order the reports give them, each with its own name
   * @param statements where statements come from and go to, or null when they are not delivered
   */
  public Delivery(
      List<Source> sources,
      List<Route> routes,
      List<ErpNextClient> targets,
      Clock clock,
      Statements statements) {
    this(sources, routes, targets, clock, statements, null);
  }

  /**
   * @param sources the sources in the order the reports give them, each with its own name
   * @param statements where statements come from and go to, or null when they are not delivered
   * @param earliestDate the first booking date that is delivered at all, whatever a run asks for
   *     and whatever a source returns, or null when every booking date is delivered; its year is
   *     also the first year of the statements delivered
   */
  public Delivery(
      List<Source> sources,
      List<Route> routes,
      List<ErpNextClient> targets,
      Clock clock,
      Statements statements,
      LocalDate earliestDate) {
    if (sources.isEmpty()) {
      throw new IllegalArgumentException("a delivery needs at least one source");
    }
    Set<String> names = new HashSet<>();
    for (Source source : sources) {
      if (!names.add(source.name())) {
        throw new IllegalArgumentException("two sources are named " + source.name());
      }
    }
    this.sources = List.copyOf(sources);
    this.routes = List.copyOf(routes);
    this.targets = List.copyOf(targets);
    this.clock = clock;
    this.statements = statements;
    this.earliestDate = earliestDate;
  }

  /**
   * Delivers what is missing of the transactions booked on {@code from} or later, and none booked
   * before the earliest date of this delivery.
   */
  public RunReport run(LocalDate from) {
    Instant startedAt = clock.instant();
    List<SourceReport> read = new ArrayList<>();
    Map<Source, List<SourceAccount>> listed = new LinkedHashMap<>();
    for (Source source : sources) {
      try {
        List<SourceAccount> accounts = source.source().accounts();
        listed.put(source, accounts);
        read.add(new SourceReport(source.name(), accounts.size(), null));
      } catch (SourceException e) {
        read.add(new SourceReport(source.name(), 0, e.getMessage()));
      }
    }
    String sourceError = sourceError(read);
    if (listed.isEmpty()) {
      return new RunReport(
          startedAt, clock.instant(), from, sourceError, read, List.of(), List.of(), null);
    }
    Map<AccountKey, List<Held>> byKey = new LinkedHashMap<>();
    List<Held> withoutKey = new ArrayList<>();
    listed.forEach((source, accounts) -> {
      for (SourceAccount account : accounts) {
        account
            .key()
            .ifPresentOrElse(
                key ->
                    byKey
                        .computeIfAbsent(key, k -> new ArrayList<>())
                        .add(new Held(source, account)),
                () -> withoutKey.add(new Held(source, account)));
      }
    });
    List<String> unread =
        read.stream().filter(report -> !report.successful()).map(SourceReport::name).toList();
    List<TargetReport> reports = new ArrayList<>();
    try (ExecutorService executor = Executors.newVirtualThreadPerTaskExecutor()) {
      List<Future<TargetReport>> futures = new ArrayList<>();
      for (ErpNextClient target : targets) {
        List<Route> own =
            routes.stream().filter(route -> route.target().equals(target.target())).toList();
        futures.add(executor.submit(() -> new TargetRun(target, own, byKey, unread, from).run()));
      }
      for (Future<TargetReport> future : futures) {
        reports.add(future.get());
      }
    } catch (InterruptedException e) {
      Thread.currentThread().interrupt();
      throw new IllegalStateException("interrupted during a run", e);
    } catch (ExecutionException e) {
      throw new IllegalStateException("a target run failed unexpectedly", e.getCause());
    }
    List<UnmappedAccount> unmapped = unmapped(listed.keySet(), byKey, withoutKey, from);
    return new RunReport(
        startedAt,
        clock.instant(),
        from,
        sourceError,
        withNotes(read, listed.keySet()),
        reports,
        unmapped,
        statements == null ? null : unmappedStatements());
  }

  /** The reports of the sources, each read one with the notes it has on this run. */
  private static List<SourceReport> withNotes(List<SourceReport> read, Set<Source> listed) {
    List<SourceReport> reports = new ArrayList<>();
    for (SourceReport report : read) {
      List<String> notes =
          listed.stream()
              .filter(source -> source.name().equals(report.name()))
              .findFirst()
              .map(source -> source.source().notes())
              .orElse(List.of());
      reports.add(new SourceReport(report.name(), report.accounts(), report.error(), notes));
    }
    return reports;
  }

  /**
   * The error of the sources that could not be read: with one source its message as it is, with
   * several each by its name.
   */
  private String sourceError(List<SourceReport> read) {
    List<SourceReport> failed = read.stream().filter(report -> !report.successful()).toList();
    if (failed.isEmpty()) {
      return null;
    }
    if (sources.size() == 1) {
      return failed.getFirst().error();
    }
    return failed.stream()
        .map(report -> report.name() + ": " + report.error())
        .collect(Collectors.joining("; "));
  }

  private List<UnmappedDirectory> unmappedStatements() {
    try {
      return statements
          .source()
          .unmapped(
              routes.stream()
                  .map(Route::account)
                  .filter(Iban.class::isInstance)
                  .map(Iban.class::cast)
                  .collect(Collectors.toSet()));
    } catch (IOException | RuntimeException e) {
      LOG.warn(
          "the statements directory cannot be read for unmapped accounts: {}",
          e.getClass().getSimpleName());
      return List.of();
    }
  }

  private List<UnmappedAccount> unmapped(
      Set<Source> read, Map<AccountKey, List<Held>> byKey, List<Held> withoutKey, LocalDate from) {
    List<UnmappedAccount> unmapped = new ArrayList<>();
    for (Source source : read) {
      byKey.forEach((key, held) -> {
        boolean routed = routes.stream().anyMatch(route -> route.account().equals(key));
        if (!routed || !source.source().mayHold(key)) {
          held.stream()
              .filter(entry -> entry.source().equals(source))
              .forEach(entry ->
                  unmapped.add(
                      new UnmappedAccount(
                          key.masked(),
                          key.kind(),
                          source.name(),
                          entry.account().id(),
                          found(entry, from))));
        }
      });
      withoutKey.stream()
          .filter(entry -> entry.source().equals(source))
          .forEach(entry ->
              unmapped.add(
                  new UnmappedAccount(
                      "none", AccountKey.Kind.IBAN, source.name(), entry.account().id(), 0)));
    }
    return unmapped;
  }

  private static int found(Held held, LocalDate from) {
    try {
      SourceEntries entries = held.source().source().transactions(held.account(), from);
      return entries.transactions().size() + entries.unreadable().size();
    } catch (SourceException e) {
      return -1;
    }
  }

  /** The work of one target in one run, on its own thread. */
  private final class TargetRun {

    private final ErpNextClient target;
    private final List<Route> routes;
    private final Map<AccountKey, List<Held>> sourceAccounts;
    private final List<String> unread;
    private final LocalDate from;
    private List<CompanyBankAccount> companyAccounts;
    private String stopped;
    private String statementsStopped;
    private boolean folderReady;
    private BankboteApp app;
    private final StatementMode mode;

    TargetRun(
        ErpNextClient target,
        List<Route> routes,
        Map<AccountKey, List<Held>> sourceAccounts,
        List<String> unread,
        LocalDate from) {
      this.target = target;
      this.routes = routes;
      this.sourceAccounts = sourceAccounts;
      this.unread = unread;
      this.from = from;
      this.mode = statements == null ? null : statements.mode(target.target());
    }

    TargetReport run() {
      List<AccountReport> accounts = new ArrayList<>();
      for (Route route : routes) {
        accounts.add(account(route.account()));
      }
      if (statements != null) {
        for (int i = 0; i < routes.size(); i++) {
          if (routes.get(i).account() instanceof Iban iban) {
            accounts.set(i, accounts.get(i).withStatements(statements(iban)));
          }
        }
      }
      return new TargetReport(
          target.target(), accounts, stopped, mode == null ? null : mode.value(), fieldsNote());
    }

    /** The ping of the run, asked for the first time it is needed. */
    private BankboteApp app() throws ErpNextException {
      if (app == null) {
        app = target.ping();
      }
      return app;
    }

    /**
     * What the report says when the target holds not every field of structured bank data this
     * connector fills; nothing when it was not asked, since nothing new went to it.
     */
    private String fieldsNote() {
      if (app == null) {
        return null;
      }
      if (app.withoutFields() != null) {
        return "structured bank data is not stored there: " + app.withoutFields();
      }
      List<String> missing =
          StructuredFields.FILLED.stream()
              .filter(name -> !app.bankTransactionFields().contains(name))
              .toList();
      return missing.isEmpty()
          ? null
          : "structured bank data is not stored in "
              + String.join(", ", missing)
              + ": its Bankbote app does not name them";
    }

    /**
     * Delivers the statements of one account after all transactions of the target; nothing that
     * happens here can undo or hold up a transaction.
     */
    private StatementReport statements(Iban iban) {
      StatementTally tally = new StatementTally();
      try {
        deliverStatements(iban, tally);
      } catch (RuntimeException e) {
        tally.error = "the statements failed unexpectedly: " + e.getClass().getSimpleName();
        LOG.error("the statements of account {} failed unexpectedly: {}", iban, tally.error);
      }
      return tally.report();
    }

    private void deliverStatements(Iban iban, StatementTally tally) {
      StatementScan scan;
      try {
        scan = statements.source().scan(iban);
      } catch (IOException e) {
        tally.error = "the statements directory cannot be read: " + e.getClass().getSimpleName();
        LOG.warn("the statements of account {} cannot be read: {}", iban, tally.error);
        return;
      }
      tally.found = scan.statements().size() + scan.failed();
      tally.skipped = scan.skipped();
      tally.failed = scan.failed();
      if (scan.failed() > 0) {
        tally.error = scan.failed() + " statement(s) are larger than the limit";
      }
      List<Statement> found = fromEarliestYear(scan.statements(), tally);
      if (found.isEmpty()) {
        return;
      }
      int done = 0;
      try {
        if (stopped != null) {
          throw new Stop(stopped);
        }
        if (statementsStopped != null) {
          throw new Stop(statementsStopped);
        }
        boolean documents = mode == StatementMode.DOCUMENT;
        if (documents) {
          app().require();
        }
        String bankAccount = bankAccount(iban);
        Set<String> held = documents ? heldDocuments(bankAccount) : heldAttachments(bankAccount);
        for (Statement statement : found) {
          try {
            deliver(iban, statement, bankAccount, held, tally);
          } catch (ErpNextException e) {
            if (e.kind() != ErpNextException.Kind.REJECTED) {
              throw e;
            }
            if (e.status() == 403 || (documents && e.status() == 404)) {
              throw new Stop(e.getMessage());
            }
            LOG.warn("a statement of account {} was not delivered: {}", iban, e.getMessage());
            tally.failed++;
            tally.error = e.getMessage();
          }
          done++;
        }
      } catch (ErpNextException e) {
        statementsStopped = e.getMessage();
        tally.failed += found.size() - done;
        tally.error = e.getMessage();
        LOG.warn("statements to target {} stop for this run: {}", target.target(), e.getMessage());
      } catch (Stop e) {
        tally.failed += found.size() - done;
        tally.error = e.getMessage();
      }
    }

    /**
     * The statements of the year of the earliest date or later, by the year the path names in the
     * default layout of Hibiscus; a statement whose path names no year is kept and counted. What is
     * left out is not delivered, so it goes when the earliest date is removed or moved back.
     */
    private List<Statement> fromEarliestYear(List<Statement> all, StatementTally tally) {
      if (earliestDate == null) {
        return all;
      }
      List<Statement> kept = new ArrayList<>();
      for (Statement statement : all) {
        Optional<StatementNumber> number = StatementNumber.fromSourcePath(statement.sourcePath());
        if (number.isEmpty()) {
          tally.withoutYear++;
          kept.add(statement);
        } else if (number.get().year() < earliestDate.getYear()) {
          tally.beforeEarliestDate++;
        } else {
          kept.add(statement);
        }
      }
      return kept;
    }

    /**
     * A statement is held when a file with its content is attached to the Bank Account: Frappe
     * renames an upload whose name is taken and keeps one file on disk for equal content, but the
     * MD5 it stores as {@code content_hash} is always that of the content.
     */
    private Set<String> heldAttachments(String bankAccount) throws ErpNextException {
      if (!folderReady) {
        if (target.ensureFolder(statements.folder())) {
          LOG.info("created the folder {} in ERPNext {}", statements.folder(), target.target());
        }
        folderReady = true;
      }
      return target.attachedFiles(bankAccount).stream()
          .map(AttachedFile::contentHash)
          .collect(Collectors.toCollection(HashSet::new));
    }

    /** A statement is held when the Bank Account has a Bank Statement with the SHA-256 of it. */
    private Set<String> heldDocuments(String bankAccount) throws ErpNextException {
      return target.statementDocuments(bankAccount).stream()
          .map(StatementDocument::contentSha256)
          .collect(Collectors.toCollection(HashSet::new));
    }

    private void deliver(
        Iban iban, Statement statement, String bankAccount, Set<String> held, StatementTally tally)
        throws ErpNextException {
      byte[] content;
      try {
        content = statements.source().read(statement);
      } catch (IOException e) {
        tally.failed++;
        tally.error = "a statement cannot be read: " + e.getClass().getSimpleName();
        LOG.warn("a statement of account {} cannot be read: {}", iban, tally.error);
        return;
      }
      if (mode == StatementMode.DOCUMENT) {
        deliverDocument(iban, statement, content, bankAccount, held, tally);
      } else {
        attach(statement, content, bankAccount, held, tally);
      }
    }

    private void attach(
        Statement statement,
        byte[] content,
        String bankAccount,
        Set<String> held,
        StatementTally tally)
        throws ErpNextException {
      String hash = HexFormat.of().formatHex(TransactionIds.digest("MD5").digest(content));
      if (held.contains(hash)) {
        tally.existing++;
        return;
      }
      AttachedFile kept =
          target.attachPrivate(bankAccount, statements.folder(), statement.fileName(), content);
      if (!kept.privateFile()
          || !kept.fileUrl().startsWith(PRIVATE_FILES)
          || !kept.attachedToDoctype().equals(BANK_ACCOUNT)
          || !kept.attachedToName().equals(bankAccount)
          || !kept.contentHash().equals(hash)
          || !kept.folder().equals(statements.folder())) {
        throw new ErpNextException(
            ErpNextException.Kind.INCONSISTENT,
            "ERPNext "
                + target.target()
                + " did not keep a statement private, attached to its bank account and in the"
                + " folder "
                + statements.folder());
      }
      held.add(hash);
      tally.delivered++;
    }

    /**
     * Hands a statement to the Bankbote app, with its year and number only where its first page
     * states them or, failing that, its path follows the default layout of Hibiscus with a number
     * above 1 (see {@link StatementNumber#of}). An answer that it existed already, although the
     * list of the Bank Account did not show it, means another run delivered it meanwhile: it counts
     * as existing.
     */
    private void deliverDocument(
        Iban iban,
        Statement statement,
        byte[] content,
        String bankAccount,
        Set<String> held,
        StatementTally tally)
        throws ErpNextException {
      String hash = HexFormat.of().formatHex(TransactionIds.digest("SHA-256").digest(content));
      if (held.contains(hash)) {
        tally.existing++;
        return;
      }
      DeliveredStatement kept =
          target.deliverStatement(
              bankAccount,
              statement.sourceName(),
              statement.sourcePath(),
              StatementNumber.of(
                      statement.sourcePath(),
                      content,
                      () ->
                          LOG.warn(
                              "The heading of statement {} of account {} names another year or"
                                  + " number than its file name; neither is sent",
                              statement.sourceName(),
                              iban))
                  .orElse(null),
              content);
      if (!kept.privateFile()
          || !kept.fileUrl().startsWith(PRIVATE_FILES)
          || !kept.bankAccount().equals(bankAccount)
          || !kept.contentSha256().equals(hash)
          || kept.name().isEmpty()) {
        throw new ErpNextException(
            ErpNextException.Kind.INCONSISTENT,
            "ERPNext "
                + target.target()
                + " did not keep a statement private as a Bank Statement of its bank account");
      }
      held.add(hash);
      if (kept.created()) {
        tally.delivered++;
      } else {
        tally.existing++;
        LOG.info(
            "ERPNext {} held a statement of account {} already, delivered meanwhile",
            target.target(),
            iban);
      }
    }

    private AccountReport account(AccountKey key) {
      Tally tally = new Tally(key);
      List<String> missing =
          sources.stream()
              .filter(source -> unread.contains(source.name()) && source.source().mayHold(key))
              .map(Source::name)
              .toList();
      if (!missing.isEmpty()) {
        return tally.error(
            (missing.size() == 1 ? "the source " : "the sources ")
                + names(missing)
                + " could not be read in this run");
      }
      List<Held> matches =
          sourceAccounts.getOrDefault(key, List.of()).stream()
              .filter(held -> held.source().source().mayHold(key))
              .toList();
      List<String> holders = matches.stream().map(held -> held.source().name()).distinct().toList();
      if (holders.size() > 1) {
        return tally.error(
            "the sources "
                + names(holders)
                + " each have an account with this "
                + key.kind().noun());
      }
      String noun = key.kind().noun();
      boolean single = sources.size() == 1;
      if (matches.isEmpty()) {
        List<String> able =
            sources.stream()
                .filter(source -> source.source().mayHold(key))
                .map(Source::name)
                .toList();
        String who =
            single
                ? "the source has no"
                : able.size() == 1
                    ? "the source " + able.getFirst() + " has no"
                    : "no source has an";
        return tally.error(who + " account with this " + noun);
      }
      if (matches.size() > 1) {
        return tally.error(
            (single ? "the source" : "the source " + holders.getFirst())
                + " has "
                + matches.size()
                + " accounts with this "
                + noun);
      }
      Held held = matches.getFirst();
      SourceAccount account = held.account();
      SourceEntries entries;
      try {
        entries = held.source().source().transactions(account, from);
      } catch (SourceException e) {
        return tally.error(e.getMessage());
      }
      tally.details = entries.details();
      tally.found = entries.transactions().size() + entries.unreadable().size();
      tally.failed = entries.unreadable().size();
      entries
          .unreadable()
          .forEach(entry ->
              LOG.warn(
                  "transaction {} of account {} cannot be read: {}",
                  entry.id(),
                  key,
                  entry.reason()));
      if (!entries.unreadable().isEmpty()) {
        tally.error = entries.unreadable().size() + " transaction(s) cannot be read at the source";
      }
      List<SourceTransaction> all =
          entries.transactions().stream()
              .filter(transaction -> !transaction.pending())
              .sorted(BOOKING_ORDER)
              .toList();
      tally.pending = entries.transactions().size() - all.size();
      // The one place every booked transaction of every source passes before it is identified and
      // delivered: what was booked before the earliest date goes no further, only its count does.
      List<SourceTransaction> booked =
          all.stream()
              .filter(transaction ->
                  earliestDate == null || !transaction.bookingDate().isBefore(earliestDate))
              .toList();
      tally.beforeEarliestDate = all.size() - booked.size();
      if (!booked.isEmpty()) {
        TransactionIds.Assignment ids = TransactionIds.assign(key, booked);
        tally.withBankId = ids.withBankId();
        if (ids.sharedBankIds() > 0) {
          LOG.warn(
              "{} booked transaction(s) of account {} share a bank transaction id with a"
                  + " transaction of other content; each is delivered under its running number",
              ids.sharedBankIds(),
              key);
        }
        identification(key, ids, tally);
        deliver(account, ids.transactions(), ids.transactionIds(), tally);
      }
      return tally.report();
    }

    /**
     * Counts what could not be identified as failed and copies of a transaction that identifies
     * itself as found only once.
     */
    private void identification(AccountKey key, TransactionIds.Assignment ids, Tally tally) {
      if (ids.merged() > 0) {
        tally.found -= ids.merged();
        LOG.info(
            "{} transaction(s) of account {} were listed more than once by the source and are"
                + " delivered once",
            ids.merged(),
            key);
      }
      for (Unreadable entry : ids.unreadable()) {
        LOG.warn(
            "transaction {} of account {} cannot be identified: {}",
            entry.id(),
            key,
            entry.reason());
      }
      if (!ids.unreadable().isEmpty()) {
        tally.failed += ids.unreadable().size();
        tally.error = ids.unreadable().size() + " transaction(s) cannot be identified";
      }
    }

    private void deliver(
        SourceAccount account,
        List<SourceTransaction> booked,
        List<String> transactionIds,
        Tally tally) {
      int done = 0;
      try {
        if (stopped != null) {
          throw new Stop(stopped);
        }
        String bankAccount = bankAccount(tally.key);
        Map<String, List<ExistingTransaction>> existing =
            target.existing(bankAccount, transactionIds).stream()
                .collect(Collectors.groupingBy(ExistingTransaction::transactionId));
        for (int i = 0; i < booked.size(); i++) {
          SourceTransaction transaction = booked.get(i);
          try {
            deliver(
                transaction,
                transactionIds.get(i),
                bankAccount,
                account.currency(),
                existing,
                tally);
          } catch (ErpNextException e) {
            if (e.stopsTheTarget() || e.kind() == ErpNextException.Kind.UNAVAILABLE) {
              throw e;
            }
            LOG.warn(
                "transaction {} of account {} was not delivered: {}",
                transaction.identity() == null ? transaction.id() : transactionIds.get(i),
                tally.key,
                e.getMessage());
            tally.failed++;
            tally.error = e.getMessage();
          }
          done++;
        }
      } catch (ErpNextException e) {
        stopped = e.getMessage();
        tally.failed += booked.size() - done;
        tally.error = e.getMessage();
        LOG.warn("deliveries to target {} stop for this run: {}", target.target(), e.getMessage());
      } catch (Stop e) {
        tally.failed += booked.size() - done;
        tally.error = e.getMessage();
      }
    }

    private void deliver(
        SourceTransaction transaction,
        String id,
        String bankAccount,
        String currency,
        Map<String, List<ExistingTransaction>> existing,
        Tally tally)
        throws ErpNextException {
      List<ExistingTransaction> held = existing.getOrDefault(id, List.of());
      if (held.stream().anyMatch(doc -> doc.docstatus() != 0)) {
        if (held.size() > 1) {
          LOG.warn(
              "transaction id {} is held {} times by target {}", id, held.size(), target.target());
        }
        tally.existing++;
        return;
      }
      if (!held.isEmpty()) {
        throw draft("holds", id);
      }
      InsertedTransaction inserted =
          target.insertSubmitted(
              BankTransactionMapper.map(
                  transaction, id, bankAccount, currency, app().bankTransactionFields()));
      if (inserted.docstatus() == 0) {
        throw draft("kept", id);
      }
      if (inserted.docstatus() != 1) {
        throw new ErpNextException(
            ErpNextException.Kind.REJECTED,
            "ERPNext "
                + target.target()
                + " answered docstatus "
                + inserted.docstatus()
                + " for a new bank transaction");
      }
      tally.delivered++;
    }

    /**
     * Submitting a draft needs the right to write bank transactions, which the service user does
     * not have; a draft is therefore left to a person and reported, and never inserted again.
     */
    private ErpNextException draft(String verb, String id) {
      return new ErpNextException(
          ErpNextException.Kind.REJECTED,
          "ERPNext "
              + target.target()
              + " "
              + verb
              + " "
              + id
              + " as a draft; submit or delete it there");
    }

    private String bankAccount(AccountKey key) throws ErpNextException, Stop {
      if (companyAccounts == null) {
        companyAccounts = target.companyBankAccounts();
      }
      List<String> names =
          companyAccounts.stream()
              .filter(account -> holds(account, key))
              .map(CompanyBankAccount::name)
              .toList();
      if (names.size() != 1) {
        String noun = key.kind().noun();
        throw new Stop(
            "ERPNext "
                + target.target()
                + (names.isEmpty()
                    ? " has no company bank account with this " + noun
                    : " has " + names.size() + " company bank accounts with this " + noun));
      }
      return names.getFirst();
    }
  }

  /**
   * Whether a company Bank Account holds the key in its field: an IBAN compared as an IBAN, an
   * account number in upper case and without blanks.
   */
  private static boolean holds(CompanyBankAccount account, AccountKey key) {
    return switch (key) {
      case Iban iban -> Iban.tryParse(account.iban()).equals(Optional.of(iban));
      case AccountNumber number ->
          AccountNumber.normalise(account.bankAccountNo()).equals(number.value());
    };
  }

  /** Names in a sentence: {@code a}, {@code a and b}, {@code a, b and c}. */
  private static String names(List<String> names) {
    if (names.size() == 1) {
      return names.getFirst();
    }
    return String.join(", ", names.subList(0, names.size() - 1)) + " and " + names.getLast();
  }

  /** Ends the delivery of one account without stopping the target. */
  private static final class Stop extends Exception {
    Stop(String message) {
      super(message, null, false, false);
    }
  }

  private static final class StatementTally {
    private int found;
    private int delivered;
    private int existing;
    private int skipped;
    private int failed;
    private int beforeEarliestDate;
    private int withoutYear;
    private String error;

    StatementReport report() {
      return new StatementReport(
          found, delivered, existing, skipped, failed, beforeEarliestDate, withoutYear, error);
    }
  }

  private static final class Tally {
    private final AccountKey key;
    private int found;
    private int delivered;
    private int existing;
    private int pending;
    private int failed;
    private int withBankId;
    private String error;
    private SourceDetails details;
    private int beforeEarliestDate;

    Tally(AccountKey key) {
      this.key = key;
    }

    AccountReport error(String message) {
      this.error = message;
      return report();
    }

    AccountReport report() {
      return new AccountReport(
          key.masked(),
          key.kind(),
          found,
          delivered,
          existing,
          pending,
          failed,
          withBankId,
          error,
          null,
          details,
          beforeEarliestDate);
    }
  }
}
