package com.encircle360.oss.bankbote.stripe;

import com.encircle360.oss.bankbote.account.AccountKey;
import com.encircle360.oss.bankbote.account.AccountNumber;
import com.encircle360.oss.bankbote.source.SourceAccount;
import com.encircle360.oss.bankbote.source.SourceDetails;
import com.encircle360.oss.bankbote.source.SourceDetails.Balance;
import com.encircle360.oss.bankbote.source.SourceEntries;
import com.encircle360.oss.bankbote.source.SourceEntries.Unreadable;
import com.encircle360.oss.bankbote.source.SourceException;
import com.encircle360.oss.bankbote.source.SourceIdentity;
import com.encircle360.oss.bankbote.source.SourceTransaction;
import com.encircle360.oss.bankbote.source.TransactionSource;
import java.time.Clock;
import java.time.Instant;
import java.time.LocalDate;
import java.time.ZoneId;
import java.time.ZoneOffset;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import java.util.Set;
import java.util.TreeSet;

/**
 * One Stripe account as a source: one account per currency, known by the account number {@code
 * STRIPE:<ACCOUNTID>:<CUR>}, which a company Bank Account of ERPNext holds in {@code
 * bank_account_no}. The account id stands there without its prefix {@code acct_} and in upper case,
 * since an account number holds only letters and digits and at most 30 characters.
 *
 * <p>Each run begins with {@link #accounts()}, which checks that the key belongs to the configured
 * account and fails closed otherwise. Its accounts are the routed currencies: Stripe is not asked
 * for the balance, which it gives only as of now and which therefore proves nothing about a window.
 * The first account that asks for transactions reads the whole window of the Stripe account in all
 * currencies, once per run; the others take their share of the same reading. Every balance
 * transaction becomes a gross row and, when it carries a fee, a fee row, whether its funds are
 * available yet or not: Stripe takes a balance transaction back with another one, never by removing
 * it. A row identifies itself by Stripe's id, the UTC day of its creation and the part, {@code m}
 * for the gross row and {@code f} for the fee row. The id of a row at the source is its position in
 * the reading, never Stripe's id, since it reaches logs.
 */
public final class StripeSource implements TransactionSource {

  /** The first segment of the account number of every Stripe account. */
  public static final String KEY_PREFIX = "STRIPE";

  private final StripeClient client;
  private final String keyStart;
  private final Set<String> routedCurrencies;
  private final ZoneId zone;
  private final Clock clock;
  private Run run;

  /**
   * @param client the client of the account
   * @param accountId the account id the client checks the key against
   * @param routedCurrencies the currencies the configuration routes for the account
   * @param zone the time zone of {@code bankbote.time-zone}, which decides the booking date
   * @param clock the clock that says when now is
   */
  public StripeSource(
      StripeClient client,
      String accountId,
      Set<String> routedCurrencies,
      ZoneId zone,
      Clock clock) {
    this.client = client;
    this.keyStart = start(accountId);
    this.routedCurrencies = Set.copyOf(routedCurrencies);
    this.zone = zone;
    this.clock = clock;
  }

  /** The account number of a currency of an account, {@code STRIPE:<ACCOUNTID>:<CUR>}. */
  public static AccountNumber key(String accountId, String currency) {
    return AccountNumber.parse(start(accountId) + currency);
  }

  /**
   * Whether Bankbote knows the minor unit in which Stripe gives the amounts of a currency, ISO 4217
   * in upper case; the balance transactions of any other currency are unreadable.
   */
  public static boolean knowsMinorUnit(String currency) {
    try {
      StripeValues.decimals(currency);
      return true;
    } catch (IllegalArgumentException e) {
      return false;
    }
  }

  private static String start(String accountId) {
    return KEY_PREFIX + ":" + accountId.substring(5).toUpperCase(Locale.ROOT) + ":";
  }

  @Override
  public boolean mayHold(AccountKey key) {
    return key instanceof AccountNumber && key.value().startsWith(keyStart);
  }

  /** Begins a run: the key is checked against the account, then one account per currency. */
  @Override
  public synchronized List<SourceAccount> accounts() throws SourceException {
    run = null;
    try {
      client.verifyAccount();
    } catch (StripeException e) {
      throw new SourceException(e.getMessage());
    }
    run = new Run();
    return new TreeSet<>(routedCurrencies)
        .stream()
            .map(currency ->
                SourceAccount.withNumber(
                    currency, AccountNumber.parse(keyStart + currency), currency))
            .toList();
  }

  @Override
  public synchronized SourceEntries transactions(SourceAccount account, LocalDate from)
      throws SourceException {
    if (run == null) {
      accounts();
    }
    StripeReading reading = run.reading(from);
    List<SourceTransaction> transactions = new ArrayList<>();
    List<StripeEntry> entries = reading.entries();
    for (int i = 0; i < entries.size(); i++) {
      StripeEntry entry = entries.get(i);
      if (entry.currency().equals(account.currency())) {
        rows(entry, Integer.toString(i + 1), transactions);
      }
    }
    return new SourceEntries(
        transactions,
        reading.unreadable().stream().map(reason -> new Unreadable("", reason)).toList(),
        new SourceDetails(0, reading.outsideRange(), Balance.NOT_CHECKED, false));
  }

  /** What the run left out, in counts and currencies. */
  @Override
  public synchronized List<String> notes() {
    if (run == null || run.reading == null) {
      return List.of();
    }
    List<String> notes = new ArrayList<>();
    StripeReading reading = run.reading;
    if (reading.otherBalances() > 0) {
      notes.add(
          reading.otherBalances()
              + " record(s) of another balance than the payments balance are not delivered");
    }
    Set<String> unrouted = new TreeSet<>();
    reading.entries().stream()
        .map(StripeEntry::currency)
        .filter(currency -> !routedCurrencies.contains(currency))
        .forEach(unrouted::add);
    if (!unrouted.isEmpty()) {
      notes.add(
          "records in "
              + String.join(", ", unrouted)
              + " have no account in bankbote.accounts and are not delivered");
    }
    return notes;
  }

  /**
   * The gross row and, when Stripe charged or refunded a fee, the fee row of a balance transaction;
   * together they are its {@code net}. The reference of both is Stripe's id of the balance
   * transaction. Only the gross row carries the type as it is: the fee is not the event the type
   * names, and a rule keyed on the type must not book the fee as the payment.
   */
  private void rows(StripeEntry entry, String position, List<SourceTransaction> rows) {
    LocalDate booked = LocalDate.ofInstant(entry.created(), zone);
    LocalDate day = LocalDate.ofInstant(entry.created(), ZoneOffset.UTC);
    rows.add(
        new SourceTransaction(
            position,
            booked,
            null,
            entry.amount(),
            false,
            StripeDescription.gross(entry, zone),
            entry.details().name(),
            entry.details().customer(),
            entry.type(),
            entry.id(),
            "",
            new SourceIdentity(day, entry.id(), "m")));
    if (entry.hasFee()) {
      rows.add(
          new SourceTransaction(
              position + "f",
              booked,
              null,
              entry.fee(),
              false,
              StripeDescription.fee(entry),
              "",
              "",
              entry.type() + "-fee",
              entry.id(),
              "",
              new SourceIdentity(day, entry.id(), "f")));
    }
  }

  @Override
  public String toString() {
    return "StripeSource[account=" + client.maskedAccountId() + "]";
  }

  /** What one run read: the reading of the window, or why it failed. */
  private final class Run {
    private LocalDate from;
    private StripeReading reading;
    private SourceException failure;

    /**
     * The balance transactions from the start of the local day {@code from} until now, read once
     * per run. A failure is kept as well, so the other currencies do not ask Stripe again.
     */
    StripeReading reading(LocalDate from) throws SourceException {
      if (!from.equals(this.from)) {
        this.from = from;
        this.reading = null;
        this.failure = null;
        Instant start = from.atStartOfDay(zone).toInstant();
        Instant now = clock.instant();
        if (!start.isBefore(now)) {
          reading = new StripeReading(List.of(), List.of(), 0, 0);
        } else {
          try {
            reading = client.transactions(start, now);
          } catch (StripeException e) {
            failure = new SourceException(e.getMessage());
          }
        }
      }
      if (failure != null) {
        throw failure;
      }
      return reading;
    }
  }
}
