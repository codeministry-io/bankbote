package com.encircle360.oss.bankbote.testing;

import com.encircle360.oss.bankbote.account.AccountKey;
import com.encircle360.oss.bankbote.account.AccountNumber;
import com.encircle360.oss.bankbote.source.SourceAccount;
import com.encircle360.oss.bankbote.source.SourceDetails;
import com.encircle360.oss.bankbote.source.SourceEntries;
import com.encircle360.oss.bankbote.source.SourceException;
import com.encircle360.oss.bankbote.source.SourceIdentity;
import com.encircle360.oss.bankbote.source.SourceTransaction;
import com.encircle360.oss.bankbote.source.TransactionSource;
import java.math.BigDecimal;
import java.time.LocalDate;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.CopyOnWriteArrayList;
import java.util.function.Predicate;

/** A transaction source in memory, with invented accounts and transactions. */
public final class FakeSource implements TransactionSource {

  private final List<SourceAccount> accounts = new CopyOnWriteArrayList<>();
  private final Map<String, List<SourceTransaction>> transactions = new ConcurrentHashMap<>();
  private final Map<String, List<SourceEntries.Unreadable>> unreadable = new ConcurrentHashMap<>();
  private final Map<String, String> failures = new ConcurrentHashMap<>();
  private final List<LocalDate> windows = new CopyOnWriteArrayList<>();
  private volatile String accountsFailure;
  private volatile Predicate<AccountKey> holds = key -> true;
  private final Map<String, SourceDetails> details = new ConcurrentHashMap<>();
  private volatile List<String> notes = List.of();

  public FakeSource account(String id, String iban) {
    accounts.add(new SourceAccount(id, iban, "EUR"));
    return this;
  }

  /** An account without an IBAN, known by an account number. */
  public FakeSource accountWithNumber(String id, String number, String currency) {
    accounts.add(SourceAccount.withNumber(id, AccountNumber.parse(number), currency));
    return this;
  }

  /** Says the source may hold only accounts with keys of the kind given. */
  public FakeSource holdingOnly(AccountKey.Kind kind) {
    holds = key -> key.kind() == kind;
    return this;
  }

  /** Says the source may hold only the accounts with the keys given. */
  public FakeSource holdingOnly(AccountKey... keys) {
    java.util.Set<AccountKey> held = java.util.Set.of(keys);
    holds = held::contains;
    return this;
  }

  /** A booked transaction that identifies itself by an invented id of the source and a part. */
  public FakeSource identified(
      String accountId, String id, String date, String amount, String sourceId, String part) {
    return booked(accountId, identifiedTransaction(id, date, amount, sourceId, part));
  }

  /**
   * An invented booked transaction that identifies itself, with the purpose {@code Invoice <id>}.
   */
  public static SourceTransaction identifiedTransaction(
      String id, String date, String amount, String sourceId, String part) {
    return new SourceTransaction(
        id,
        LocalDate.parse(date),
        null,
        new BigDecimal(amount),
        false,
        "Invoice " + id,
        "Example Customer",
        "",
        "T0006",
        "",
        "",
        new SourceIdentity(LocalDate.parse(date), sourceId, part));
  }

  /** A booked transaction whose purpose {@code Invoice <id>} makes its content unique. */
  public FakeSource booked(String accountId, String id, String date, String amount) {
    return booked(accountId, transaction(id, date, amount, "Invoice " + id, ""));
  }

  /** A booked transaction that carries an id of the bank. */
  public FakeSource bookedWithBankId(
      String accountId, String id, String date, String amount, String bankId) {
    return booked(accountId, transaction(id, date, amount, "Invoice " + id, bankId));
  }

  public FakeSource booked(String accountId, SourceTransaction transaction) {
    return add(accountId, transaction);
  }

  /** An invented booked transaction with the given content. */
  public static SourceTransaction transaction(
      String id, String date, String amount, String purpose, String bankId) {
    return new SourceTransaction(
        id,
        LocalDate.parse(date),
        LocalDate.parse(date),
        new BigDecimal(amount),
        false,
        purpose,
        "Example Customer",
        "DE87123456780000000002",
        "SEPA transfer",
        "E2E-" + id,
        bankId);
  }

  public FakeSource pending(String accountId, String id) {
    return add(
        accountId,
        new SourceTransaction(id, null, null, BigDecimal.ZERO, true, "", "", "", "", "", ""));
  }

  /** Forgets the transactions of an account, as a source whose database is rebuilt. */
  public FakeSource clear(String accountId) {
    transactions.remove(accountId);
    return this;
  }

  public FakeSource unreadable(String accountId, String id) {
    unreadable
        .computeIfAbsent(accountId, key -> new CopyOnWriteArrayList<>())
        .add(new SourceEntries.Unreadable(id, "amount is not a decimal number"));
    return this;
  }

  public FakeSource failing(String accountId, String message) {
    failures.put(accountId, message);
    return this;
  }

  /** What the source says about an account beyond its transactions. */
  public FakeSource details(String accountId, SourceDetails value) {
    details.put(accountId, value);
    return this;
  }

  /** What the source says about the last reading, such as how much of a range it read. */
  public FakeSource notes(String... value) {
    notes = List.of(value);
    return this;
  }

  @Override
  public List<String> notes() {
    return notes;
  }

  /** Lets listing the accounts fail with the message, or succeed again with null. */
  public FakeSource failingAccounts(String message) {
    accountsFailure = message;
    return this;
  }

  private FakeSource add(String accountId, SourceTransaction transaction) {
    transactions.computeIfAbsent(accountId, key -> new CopyOnWriteArrayList<>()).add(transaction);
    return this;
  }

  public List<LocalDate> windows() {
    return List.copyOf(windows);
  }

  @Override
  public List<SourceAccount> accounts() throws SourceException {
    if (accountsFailure != null) {
      throw new SourceException(accountsFailure);
    }
    return List.copyOf(accounts);
  }

  @Override
  public boolean mayHold(AccountKey key) {
    return holds.test(key);
  }

  @Override
  public SourceEntries transactions(SourceAccount account, LocalDate from) throws SourceException {
    windows.add(from);
    if (failures.containsKey(account.id())) {
      throw new SourceException(failures.get(account.id()));
    }
    List<SourceTransaction> inWindow = new ArrayList<>();
    for (SourceTransaction transaction : transactions.getOrDefault(account.id(), List.of())) {
      if (transaction.pending() || !transaction.bookingDate().isBefore(from)) {
        inWindow.add(transaction);
      }
    }
    return new SourceEntries(
        inWindow, unreadable.getOrDefault(account.id(), List.of()), details.get(account.id()));
  }
}
