package com.encircle360.oss.bankbote.qonto;

import com.encircle360.oss.bankbote.account.AccountKey;
import com.encircle360.oss.bankbote.account.Iban;
import com.encircle360.oss.bankbote.source.SourceAccount;
import com.encircle360.oss.bankbote.source.SourceDetails;
import com.encircle360.oss.bankbote.source.SourceDetails.Balance;
import com.encircle360.oss.bankbote.source.SourceEntries;
import com.encircle360.oss.bankbote.source.SourceEntries.Unreadable;
import com.encircle360.oss.bankbote.source.SourceException;
import com.encircle360.oss.bankbote.source.SourceIdentity;
import com.encircle360.oss.bankbote.source.SourceTransaction;
import com.encircle360.oss.bankbote.source.TransactionSource;
import java.math.BigDecimal;
import java.time.Clock;
import java.time.Instant;
import java.time.LocalDate;
import java.time.ZoneId;
import java.time.ZoneOffset;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.Set;
import java.util.stream.Stream;
import tools.jackson.databind.JsonNode;

/**
 * One Qonto organization as a source: its bank accounts, each known by its IBAN, which a company
 * Bank Account of ERPNext holds in {@code iban}.
 *
 * <p>Each run begins with {@link #accounts()}, which asks Qonto for the bank accounts of the
 * organization. Only the accounts the configuration gives to the organization are its to deliver.
 * An account whose IBAN Qonto masks has no key and is never delivered; an external account is left
 * out, and so is a closed one that the configuration does not give to the organization. Every
 * account is read on its own: the completed transactions settled since the start of the first day
 * of the window, and the pending, declined and reversed ones updated since then, which are only
 * counted and never fail the account. The balances Qonto gives along the completed transactions of
 * the window are compared as a chain ({@link QontoBalanceChain}), unless the check is off or a
 * completed transaction of the window cannot be read. Every completed transaction identifies itself
 * by Qonto's {@code id}, the UTC day of its {@code created_at} and the part {@code m}, so neither
 * complete days nor a stable order are needed. The id of an account and of a row at the source is
 * its position in the reading, never Qonto's id, since it reaches logs.
 */
public final class QontoSource implements TransactionSource {

  private static final String UNKNOWN_STATUS = "status is none of pending, declined and reversed";

  /** How the check of the balance counts. */
  public enum BalanceCheck {
    /** A balance that differs makes the run unsuccessful. */
    ENFORCE("enforce"),
    /** A balance that differs is only reported. */
    REPORT("report"),
    /** The balance is not checked. */
    OFF("off");

    private final String value;

    BalanceCheck(String value) {
      this.value = value;
    }

    /** The value of {@code bankbote.qonto.balance-check}. */
    public String value() {
      return value;
    }

    /** The setting of a value, empty for anything else. */
    public static Optional<BalanceCheck> parse(String value) {
      return Stream.of(values()).filter(check -> check.value.equals(value)).findFirst();
    }
  }

  private final QontoClient client;
  private final BalanceCheck check;
  private final ZoneId zone;
  private final Clock clock;
  private final Set<AccountKey> accounts;
  private Map<String, QontoAccount> listed = Map.of();
  private int withoutIban;
  private int external;
  private int closed;

  /**
   * @param client the client of the organization
   * @param zone the time zone of {@code bankbote.time-zone}, which decides the booking date
   * @param clock the clock that says when now is
   * @param accounts the accounts the configuration gives to this organization
   * @param check how the check of the balance counts
   */
  public QontoSource(
      QontoClient client, ZoneId zone, Clock clock, Set<Iban> accounts, BalanceCheck check) {
    this.accounts = Set.copyOf(accounts);
    this.check = check;
    this.client = client;
    this.zone = zone;
    this.clock = clock;
  }

  /**
   * Exactly the accounts the configuration gives to this organization. Another account that Qonto
   * lists is never delivered from here, and an organization that cannot be read holds back no
   * account of another source.
   */
  @Override
  public boolean mayHold(AccountKey key) {
    return accounts.contains(key);
  }

  /** Begins a run: the bank accounts of the organization, without the external ones. */
  @Override
  public synchronized List<SourceAccount> accounts() throws SourceException {
    listed = Map.of();
    withoutIban = 0;
    external = 0;
    closed = 0;
    List<QontoAccount> all;
    try {
      all = client.accounts();
    } catch (QontoException e) {
      throw new SourceException(e.getMessage());
    }
    Map<String, QontoAccount> held = new LinkedHashMap<>();
    List<SourceAccount> accounts = new ArrayList<>();
    for (int i = 0; i < all.size(); i++) {
      QontoAccount account = all.get(i);
      if (account.external()) {
        external++;
        continue;
      }
      Optional<Iban> iban = Iban.tryParse(account.iban());
      if (account.closed() && (iban.isEmpty() || !this.accounts.contains(iban.get()))) {
        closed++;
        continue;
      }
      if (iban.isEmpty()) {
        withoutIban++;
      }
      String position = Integer.toString(i + 1);
      held.put(position, account);
      accounts.add(new SourceAccount(position, account.iban(), account.currency()));
    }
    listed = held;
    return accounts;
  }

  @Override
  public synchronized SourceEntries transactions(SourceAccount account, LocalDate from)
      throws SourceException {
    QontoAccount held = listed.get(account.id());
    if (held == null) {
      throw new SourceException(
          "Qonto organization "
              + client.organization()
              + " listed no account "
              + account.id()
              + " in this run");
    }
    if (!QontoValues.UUID.matcher(held.id()).matches()) {
      throw new SourceException(
          "Qonto names no id for account " + account.id() + " that is a UUID");
    }
    try {
      QontoValues.fractionDigits(held.currency());
    } catch (IllegalArgumentException e) {
      throw new SourceException(
          "account " + account.id() + " has no valid currency: " + e.getMessage());
    }
    Instant start = from.atStartOfDay(zone).toInstant();
    Instant now = clock.instant();
    List<SourceTransaction> transactions = new ArrayList<>();
    List<Unreadable> unreadable = new ArrayList<>();
    if (!start.isBefore(now)) {
      return new SourceEntries(transactions, unreadable, details(0, 0, 0, Balance.NOT_CHECKED));
    }
    QontoRows settled;
    List<JsonNode> unsettled;
    try {
      settled = client.settled(held.id(), start, now);
      unsettled = client.unsettled(held.id(), start, now);
    } catch (QontoException e) {
      throw new SourceException(e.getMessage());
    }
    int position = 0;
    List<QontoTransaction> completed = new ArrayList<>();
    for (JsonNode row : settled.rows()) {
      String id = Integer.toString(++position);
      try {
        QontoTransaction transaction = QontoValues.transaction(row, held.id(), held.currency());
        completed.add(transaction);
        transactions.add(booked(id, transaction));
      } catch (IllegalArgumentException e) {
        unreadable.add(new Unreadable(id, e.getMessage()));
      }
    }
    Balance balance =
        check == BalanceCheck.OFF || !unreadable.isEmpty()
            ? Balance.NOT_CHECKED
            : QontoBalanceChain.check(completed);
    int denied = 0;
    int reversed = 0;
    for (JsonNode row : unsettled) {
      String id = Integer.toString(++position);
      switch (QontoValues.status(row)) {
        case QontoValues.PENDING -> transactions.add(pending(id));
        case QontoValues.DECLINED -> denied++;
        case QontoValues.REVERSED -> reversed++;
        default -> unreadable.add(new Unreadable(id, UNKNOWN_STATUS));
      }
    }
    return new SourceEntries(
        transactions, unreadable, details(denied, reversed, settled.outside(), balance));
  }

  /**
   * The reversed transactions are counted as releases: records that take a pending amount back and
   * are never delivered.
   */
  private SourceDetails details(int denied, int reversed, int outside, Balance balance) {
    return new SourceDetails(
        denied, 0, reversed, 0, outside, balance, check == BalanceCheck.ENFORCE);
  }

  /** The accounts of the run that are not read, in counts. */
  @Override
  public synchronized List<String> notes() {
    List<String> notes = new ArrayList<>();
    if (withoutIban > 0) {
      notes.add(
          withoutIban
              + " account(s) have no valid IBAN and are not delivered; Qonto masks the IBAN until"
              + " the organization is verified");
    }
    if (external > 0) {
      notes.add(external + " external account(s) are not read");
    }
    if (closed > 0) {
      notes.add(closed + " closed account(s) that bankbote.accounts does not name are not read");
    }
    return notes;
  }

  /**
   * The row of a completed transaction. Its reference is Qonto's human readable id of the
   * transaction, and it carries no structured bank data: Qonto names none without doubt.
   */
  private SourceTransaction booked(String position, QontoTransaction transaction) {
    return new SourceTransaction(
        position,
        LocalDate.ofInstant(transaction.settledAt(), zone),
        null,
        transaction.amount(),
        false,
        QontoValues.purpose(transaction),
        transaction.label(),
        transaction.counterpartyIban(),
        transaction.operationType(),
        transaction.humanId(),
        "",
        new SourceIdentity(
            LocalDate.ofInstant(transaction.createdAt(), ZoneOffset.UTC), transaction.id(), "m"));
  }

  /** A pending transaction carries nothing but its position: it is never delivered. */
  private static SourceTransaction pending(String position) {
    return new SourceTransaction(
        position, null, null, BigDecimal.ZERO, true, "", "", "", "", "", "");
  }

  @Override
  public String toString() {
    return "QontoSource[organization=" + client.organization() + "]";
  }
}
