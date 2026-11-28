package com.encircle360.oss.bankbote.delivery;

import com.encircle360.oss.bankbote.account.Iban;
import com.encircle360.oss.bankbote.erpnext.AttachedFile;
import com.encircle360.oss.bankbote.erpnext.CompanyBankAccount;
import com.encircle360.oss.bankbote.erpnext.DeliveredStatement;
import com.encircle360.oss.bankbote.erpnext.ErpNextClient;
import com.encircle360.oss.bankbote.erpnext.ErpNextException;
import com.encircle360.oss.bankbote.erpnext.ExistingTransaction;
import com.encircle360.oss.bankbote.erpnext.InsertedTransaction;
import com.encircle360.oss.bankbote.erpnext.StatementDocument;
import com.encircle360.oss.bankbote.source.SourceAccount;
import com.encircle360.oss.bankbote.source.SourceEntries;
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
 * One run: reads the accounts of the source, delivers the booked transactions of each mapped
 * account to its one target and leaves every other account alone.
 *
 * <p>Targets run side by side, each in its own virtual thread with its own client, so a target that
 * is down, slow or refuses its key delays and fails only its own accounts. Within a target the
 * accounts run one after another.
 *
 * <p>With statements, each target delivers the statement files of its accounts after all its
 * transactions, so a failing statement never keeps a transaction back: attached to their Bank
 * Accounts, or as Bank Statements of the Bankbote app in the mode {@link StatementMode#DOCUMENT}.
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

  private final TransactionSource source;
  private final List<Route> routes;
  private final List<ErpNextClient> targets;
  private final Clock clock;
  private final Statements statements;

  public Delivery(
      TransactionSource source, List<Route> routes, List<ErpNextClient> targets, Clock clock) {
    this(source, routes, targets, clock, null);
  }

  /**
   * @param statements where statements come from and go to, or null when they are not delivered
   */
  public Delivery(
      TransactionSource source,
      List<Route> routes,
      List<ErpNextClient> targets,
      Clock clock,
      Statements statements) {
    this.source = source;
    this.routes = List.copyOf(routes);
    this.targets = List.copyOf(targets);
    this.clock = clock;
    this.statements = statements;
  }

  /** Delivers what is missing of the transactions booked on {@code from} or later. */
  public RunReport run(LocalDate from) {
    Instant startedAt = clock.instant();
    List<SourceAccount> accounts;
    try {
      accounts = source.accounts();
    } catch (SourceException e) {
      return new RunReport(startedAt, clock.instant(), from, e.getMessage(), List.of(), List.of());
    }
    Map<Iban, List<SourceAccount>> byIban = new LinkedHashMap<>();
    List<SourceAccount> withoutIban = new ArrayList<>();
    for (SourceAccount account : accounts) {
      account
          .validIban()
          .ifPresentOrElse(
              iban -> byIban.computeIfAbsent(iban, key -> new ArrayList<>()).add(account),
              () -> withoutIban.add(account));
    }
    List<TargetReport> reports = new ArrayList<>();
    try (ExecutorService executor = Executors.newVirtualThreadPerTaskExecutor()) {
      List<Future<TargetReport>> futures = new ArrayList<>();
      for (ErpNextClient target : targets) {
        List<Route> own =
            routes.stream().filter(route -> route.target().equals(target.target())).toList();
        futures.add(executor.submit(() -> new TargetRun(target, own, byIban, from).run()));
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
    List<UnmappedAccount> unmapped = unmapped(byIban, withoutIban, from);
    return new RunReport(
        startedAt,
        clock.instant(),
        from,
        null,
        reports,
        unmapped,
        statements == null ? null : unmappedStatements());
  }

  private List<UnmappedDirectory> unmappedStatements() {
    try {
      return statements
          .source()
          .unmapped(routes.stream().map(Route::iban).collect(Collectors.toSet()));
    } catch (IOException | RuntimeException e) {
      LOG.warn(
          "the statements directory cannot be read for unmapped accounts: {}",
          e.getClass().getSimpleName());
      return List.of();
    }
  }

  private List<UnmappedAccount> unmapped(
      Map<Iban, List<SourceAccount>> byIban, List<SourceAccount> withoutIban, LocalDate from) {
    List<UnmappedAccount> unmapped = new ArrayList<>();
    byIban.forEach((iban, accounts) -> {
      if (routes.stream().noneMatch(route -> route.iban().equals(iban))) {
        accounts.forEach(account ->
            unmapped.add(new UnmappedAccount(iban.masked(), account.id(), found(account, from))));
      }
    });
    withoutIban.forEach(account -> unmapped.add(new UnmappedAccount("none", account.id(), 0)));
    return unmapped;
  }

  private int found(SourceAccount account, LocalDate from) {
    try {
      SourceEntries entries = source.transactions(account, from);
      return entries.transactions().size() + entries.unreadable().size();
    } catch (SourceException e) {
      return -1;
    }
  }

  /** The work of one target in one run, on its own thread. */
  private final class TargetRun {

    private final ErpNextClient target;
    private final List<Route> routes;
    private final Map<Iban, List<SourceAccount>> sourceAccounts;
    private final LocalDate from;
    private List<CompanyBankAccount> companyAccounts;
    private String stopped;
    private String statementsStopped;
    private boolean folderReady;
    private boolean appReady;
    private final StatementMode mode;

    TargetRun(
        ErpNextClient target,
        List<Route> routes,
        Map<Iban, List<SourceAccount>> sourceAccounts,
        LocalDate from) {
      this.target = target;
      this.routes = routes;
      this.sourceAccounts = sourceAccounts;
      this.from = from;
      this.mode = statements == null ? null : statements.mode(target.target());
    }

    TargetReport run() {
      List<AccountReport> accounts = new ArrayList<>();
      for (Route route : routes) {
        accounts.add(account(route.iban()));
      }
      if (statements != null) {
        for (int i = 0; i < routes.size(); i++) {
          accounts.set(i, accounts.get(i).withStatements(statements(routes.get(i).iban())));
        }
      }
      return new TargetReport(
          target.target(), accounts, stopped, mode == null ? null : mode.value());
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
      List<Statement> found = scan.statements();
      tally.found = found.size() + scan.failed();
      tally.skipped = scan.skipped();
      tally.failed = scan.failed();
      if (scan.failed() > 0) {
        tally.error = scan.failed() + " statement(s) are larger than the limit";
      }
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
        if (documents && !appReady) {
          target.requireApp();
          appReady = true;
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
     * Hands a statement to the Bankbote app, with its year and number only where its path follows
     * the default layout of Hibiscus. An answer that it existed already, although the list of the
     * Bank Account did not show it, means another run delivered it meanwhile: it counts as
     * existing.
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
              StatementNumber.fromSourcePath(statement.sourcePath()).orElse(null),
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

    private AccountReport account(Iban iban) {
      Tally tally = new Tally(iban);
      List<SourceAccount> matches = sourceAccounts.getOrDefault(iban, List.of());
      if (matches.size() != 1) {
        return tally.error(
            matches.isEmpty()
                ? "the source has no account with this IBAN"
                : "the source has " + matches.size() + " accounts with this IBAN");
      }
      SourceAccount account = matches.getFirst();
      SourceEntries entries;
      try {
        entries = source.transactions(account, from);
      } catch (SourceException e) {
        return tally.error(e.getMessage());
      }
      tally.found = entries.transactions().size() + entries.unreadable().size();
      tally.failed = entries.unreadable().size();
      entries
          .unreadable()
          .forEach(entry ->
              LOG.warn(
                  "transaction {} of account {} cannot be read: {}",
                  entry.id(),
                  iban,
                  entry.reason()));
      if (!entries.unreadable().isEmpty()) {
        tally.error = entries.unreadable().size() + " transaction(s) cannot be read at the source";
      }
      List<SourceTransaction> booked =
          entries.transactions().stream()
              .filter(transaction -> !transaction.pending())
              .sorted(BOOKING_ORDER)
              .toList();
      tally.pending = entries.transactions().size() - booked.size();
      if (!booked.isEmpty()) {
        TransactionIds.Assignment ids = TransactionIds.assign(iban, booked);
        tally.withBankId = ids.withBankId();
        if (ids.sharedBankIds() > 0) {
          LOG.warn(
              "{} booked transaction(s) of account {} share a bank transaction id with a"
                  + " transaction of other content; each is delivered under its running number",
              ids.sharedBankIds(),
              iban);
        }
        deliver(account, booked, ids.transactionIds(), tally);
      }
      return tally.report();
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
        String bankAccount = bankAccount(tally.iban);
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
                transaction.id(),
                tally.iban,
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
          target.insertSubmitted(BankTransactionMapper.map(transaction, id, bankAccount, currency));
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

    private String bankAccount(Iban iban) throws ErpNextException, Stop {
      if (companyAccounts == null) {
        companyAccounts = target.companyBankAccounts();
      }
      List<String> names =
          companyAccounts.stream()
              .filter(account -> Iban.tryParse(account.iban()).equals(Optional.of(iban)))
              .map(CompanyBankAccount::name)
              .toList();
      if (names.size() != 1) {
        throw new Stop(
            "ERPNext "
                + target.target()
                + (names.isEmpty()
                    ? " has no company bank account with this IBAN"
                    : " has " + names.size() + " company bank accounts with this IBAN"));
      }
      return names.getFirst();
    }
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
    private String error;

    StatementReport report() {
      return new StatementReport(found, delivered, existing, skipped, failed, error);
    }
  }

  private static final class Tally {
    private final Iban iban;
    private int found;
    private int delivered;
    private int existing;
    private int pending;
    private int failed;
    private int withBankId;
    private String error;

    Tally(Iban iban) {
      this.iban = iban;
    }

    AccountReport error(String message) {
      this.error = message;
      return report();
    }

    AccountReport report() {
      return new AccountReport(
          iban.masked(), found, delivered, existing, pending, failed, withBankId, error);
    }
  }
}
