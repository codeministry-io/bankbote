package com.encircle360.oss.bankbote.paypal;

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
import com.encircle360.oss.bankbote.source.StructuredData;
import com.encircle360.oss.bankbote.source.TransactionSource;
import java.math.BigDecimal;
import java.time.Clock;
import java.time.Instant;
import java.time.LocalDate;
import java.time.ZoneId;
import java.time.ZoneOffset;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.HashSet;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Optional;
import java.util.Set;
import java.util.TreeSet;
import java.util.stream.Stream;

/**
 * One PayPal business account as a source: one account per currency, known by the account number
 * {@code PAYPAL:<MERCHANTID>:<CUR>}, which a company Bank Account of ERPNext holds in {@code
 * bank_account_no}.
 *
 * <p>Each run begins with {@link #accounts()}, which asks for the balances, whatever the token's
 * scopes say, checks that they belong to the configured merchant and fails closed otherwise. When
 * PayPal refuses the balances to the app, the merchant is checked instead through {@code
 * account_number} of every answer of the transaction search, before the reading is handed on; its
 * accounts are then only the routed currencies, and the balance is not checked. The first account
 * that asks for transactions reads the whole window of the merchant in all currencies, once per
 * run; the others take their share of the same reading. Every record identifies itself by PayPal's
 * {@code transaction_id}, the UTC day of its initiation and the part, {@code m} for the gross row
 * and {@code f} for the fee row, so neither complete days nor a stable order are needed. The id of
 * a row at the source is its position in the reading, never PayPal's id, since it reaches logs.
 */
public final class PayPalSource implements TransactionSource {

  /** The first segment of the account number of every PayPal account. */
  public static final String KEY_PREFIX = "PAYPAL";

  private static final String UNKNOWN_STATUS = "transaction_status is none of S, P, D and V";
  private static final String WITHOUT_BALANCES =
      "the balances are not checked: PayPal refuses the balances to the app (HTTP 403"
          + " NOT_AUTHORIZED), so the account_number of the transaction search identifies the"
          + " account";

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

    /** The value of {@code bankbote.paypal.balance-check}. */
    public String value() {
      return value;
    }

    /** The setting of a value, empty for anything else. */
    public static Optional<BalanceCheck> parse(String value) {
      return Stream.of(values()).filter(check -> check.value.equals(value)).findFirst();
    }
  }

  private final PayPalClient client;
  private final String merchantId;
  private final Set<String> routedCurrencies;
  private final ZoneId zone;
  private final Clock clock;
  private final BalanceCheck check;
  private Run run;

  /**
   * @param client the client of the merchant
   * @param merchantId the merchant id the client checks the balances against
   * @param routedCurrencies the currencies the configuration routes for the merchant, accounts even
   *     when PayPal shows no balance in them
   * @param zone the time zone of {@code bankbote.time-zone}, which decides the booking date
   * @param clock the clock that says when now is
   * @param check how the check of the balance counts
   */
  public PayPalSource(
      PayPalClient client,
      String merchantId,
      Set<String> routedCurrencies,
      ZoneId zone,
      Clock clock,
      BalanceCheck check) {
    this.client = client;
    this.merchantId = merchantId;
    this.routedCurrencies = Set.copyOf(routedCurrencies);
    this.zone = zone;
    this.clock = clock;
    this.check = check;
  }

  /** The account number of a currency of a merchant, {@code PAYPAL:<MERCHANTID>:<CUR>}. */
  public static AccountNumber key(String merchantId, String currency) {
    return AccountNumber.parse(KEY_PREFIX + ":" + merchantId + ":" + currency);
  }

  @Override
  public boolean mayHold(AccountKey key) {
    return key instanceof AccountNumber
        && key.value().startsWith(KEY_PREFIX + ":" + merchantId + ":");
  }

  /**
   * Begins a run: the balances of the merchant, checked, and one account per currency; without
   * them, when PayPal refuses them, the routed currencies.
   */
  @Override
  public synchronized List<SourceAccount> accounts() throws SourceException {
    run = null;
    PayPalBalances balances;
    try {
      balances = client.verifiedBalancesUnlessRefused().orElse(null);
    } catch (PayPalException e) {
      throw new SourceException(e.getMessage());
    }
    run = new Run(balances, balances == null);
    Set<String> currencies = new TreeSet<>(routedCurrencies);
    if (balances != null) {
      balances.balances().forEach(balance -> currencies.add(balance.currency()));
    }
    return currencies.stream()
        .map(currency -> SourceAccount.withNumber(currency, key(merchantId, currency), currency))
        .toList();
  }

  @Override
  public synchronized SourceEntries transactions(SourceAccount account, LocalDate from)
      throws SourceException {
    if (run == null) {
      run = new Run(null, false);
    }
    PayPalTransactions reading = run.reading(from);
    PayPalHolds pairs = run.holds;
    String currency = account.currency();
    List<SourceTransaction> transactions = new ArrayList<>();
    List<Unreadable> unreadable = new ArrayList<>();
    reading.unreadable().forEach(entry -> unreadable.add(new Unreadable("", entry.reason())));
    int denied = 0;
    boolean unknown = false;
    Set<PayPalTransaction> holds = new HashSet<>();
    Set<PayPalTransaction> releases = new HashSet<>();
    Set<PayPalTransaction> unresolved = new HashSet<>();
    List<PayPalTransaction> records = reading.transactions();
    for (int i = 0; i < records.size(); i++) {
      PayPalTransaction record = records.get(i);
      if (!record.amount().currency().equals(currency)) {
        continue;
      }
      String position = Integer.toString(i + 1);
      PayPalStatus status = record.status();
      String why = pairs.unresolved(record);
      if (pairs.isRelease(record)) {
        releases.add(record);
      } else if (why != null) {
        unresolved.add(record);
        unreadable.add(new Unreadable(position, why));
      } else if (status.deliverable()) {
        rows(record, position, run.related, transactions);
      } else if (pairs.isHold(record)) {
        holds.add(record);
      } else if (status == PayPalStatus.PENDING) {
        transactions.add(pending(position));
      } else if (status == PayPalStatus.DENIED) {
        denied++;
      } else {
        unknown = true;
        unreadable.add(new Unreadable(position, UNKNOWN_STATUS));
      }
    }
    Balance balance =
        unknown || !reading.unreadable().isEmpty() || !unresolved.isEmpty()
            ? Balance.NOT_CHECKED
            : balance(reading, currency, pairs);
    return new SourceEntries(
        transactions,
        unreadable,
        new SourceDetails(
            denied,
            holds.size(),
            releases.size(),
            unresolved.size(),
            reading.outsideRange(),
            balance,
            check == BalanceCheck.ENFORCE));
  }

  /** How much of the range the run read, and whether PayPal's history cut it. */
  @Override
  public synchronized List<String> notes() {
    if (run == null) {
      return List.of();
    }
    List<String> notes = new ArrayList<>();
    if (run.balancesRefused) {
      notes.add(WITHOUT_BALANCES);
    }
    PayPalTransactions reading = run.reading;
    if (reading == null) {
      return notes;
    }
    if (reading.piecesTotal() > 1) {
      notes.add(
          "read " + reading.piecesRead() + " of " + reading.piecesTotal() + " pieces of the range");
    }
    if (reading.cutAtHistory()) {
      notes.add(
          "the range was cut to PayPal's history of three years and begins "
              + LocalDate.ofInstant(reading.readFrom(), zone));
    }
    if (run.balancesRefused) {
      Set<String> unrouted = new TreeSet<>();
      reading.transactions().stream()
          .map(record -> record.amount().currency())
          .filter(currency -> !routedCurrencies.contains(currency))
          .forEach(unrouted::add);
      if (!unrouted.isEmpty()) {
        notes.add(
            "records in "
                + String.join(", ", unrouted)
                + " have no account in bankbote.accounts and are not delivered");
      }
    }
    return notes;
  }

  /**
   * The gross row and, when PayPal charged or refunded a fee, the fee row of a booked record. The
   * reference of both is PayPal's id of the record, the id a person searches for at PayPal. Only
   * the gross row carries the event code as its transaction code: the fee is not the event the code
   * names, and a rule keyed on the code must not book the fee as the payment.
   */
  private void rows(
      PayPalTransaction record,
      String position,
      Map<String, PayPalTransaction> related,
      List<SourceTransaction> rows) {
    LocalDate booked = LocalDate.ofInstant(record.initiated(), zone);
    LocalDate day = LocalDate.ofInstant(record.initiated(), ZoneOffset.UTC);
    String id = record.transactionId();
    rows.add(
        new SourceTransaction(
            position,
            booked,
            null,
            record.amount().value(),
            false,
            PayPalDescription.gross(record, related),
            record.payerName(),
            PayPalCounterparty.of(record, merchantId),
            record.eventCode(),
            id,
            "",
            new SourceIdentity(day, id, "m"),
            StructuredData.payPal(
                record.eventCode(),
                PayPalDescription.clean(record.details().bankReferenceId()),
                related(record))));
    if (record.hasFee()) {
      rows.add(
          new SourceTransaction(
              position + "f",
              booked,
              null,
              record.fee().value(),
              false,
              PayPalDescription.fee(record),
              "",
              "",
              record.eventCode() + "-fee",
              id,
              "",
              new SourceIdentity(day, id, "f"),
              StructuredData.payPal("", "", related(record))));
    }
  }

  /**
   * The id of the transaction a record relates to: its {@code paypal_reference_id} of type {@code
   * TXN}, cleaned like the description, unless it is the record's own id.
   */
  private static String related(PayPalTransaction record) {
    String id = PayPalDescription.clean(record.referenceId());
    return "TXN".equals(record.referenceIdType()) && !id.equals(record.transactionId()) ? id : "";
  }

  /** A pending record carries nothing but its position: it is never delivered. */
  private static SourceTransaction pending(String position) {
    return new SourceTransaction(
        position, null, null, BigDecimal.ZERO, true, "", "", "", "", "", "");
  }

  /**
   * Whether the total balance at the start of the range plus every record of the currency that
   * moves it, up to the last refresh, gives the total balance at the last refresh. A record moves
   * it with its amount and fee when it is delivered, pending (holds included) or the release of a
   * hold, as the total balance of one real account moved; denied records do not. Copies of a record
   * count once; two different delivered records under one identifier leave the balance unchecked,
   * since the core delivers neither.
   */
  private Balance balance(PayPalTransactions reading, String currency, PayPalHolds pairs) {
    if (check == BalanceCheck.OFF || run.current == null) {
      return Balance.NOT_CHECKED;
    }
    Instant start = reading.readFrom();
    Instant end = run.current.lastRefreshTime();
    if (end != null && reading.lastRefreshed() != null && reading.lastRefreshed().isBefore(end)) {
      end = reading.lastRefreshed();
    }
    if (end == null || !start.isBefore(end)) {
      return Balance.NOT_CHECKED;
    }
    Set<PayPalTransaction> booked = new LinkedHashSet<>();
    Set<PayPalTransaction> moving = new LinkedHashSet<>();
    for (PayPalTransaction record : reading.transactions()) {
      if (!record.amount().currency().equals(currency)) {
        continue;
      }
      if (pairs.isRelease(record) || record.status() == PayPalStatus.PENDING) {
        moving.add(record);
      } else if (record.deliverable()) {
        booked.add(record);
      }
    }
    if (conflicting(booked)) {
      return Balance.NOT_CHECKED;
    }
    Optional<BigDecimal> before = run.total(start, currency);
    Optional<BigDecimal> after = before.isEmpty() ? before : run.total(end, currency);
    if (after.isEmpty()) {
      return Balance.NOT_CHECKED;
    }
    Instant until = end;
    moving.addAll(booked);
    BigDecimal sum =
        moving.stream()
            .filter(record -> record.initiated().isBefore(until))
            .map(record ->
                record.hasFee()
                    ? record.amount().value().add(record.fee().value())
                    : record.amount().value())
            .reduce(before.get(), BigDecimal::add);
    return sum.compareTo(after.get()) == 0 ? Balance.MATCHES : Balance.DIFFERS;
  }

  /**
   * Whether two different records give the same identifier to a gross or a fee row, after the
   * canonical form of the identifier ({@code docs/architecture.md}): PayPal's id in upper case
   * without the underscore, the amount without trailing zeros.
   */
  private static boolean conflicting(Set<PayPalTransaction> records) {
    Map<String, PayPalTransaction> byKey = new HashMap<>();
    boolean conflict = false;
    for (PayPalTransaction record : records) {
      String id = record.transactionId().replace("_", "").toUpperCase(Locale.ROOT);
      String day = LocalDate.ofInstant(record.initiated(), ZoneOffset.UTC).toString();
      List<String> keys = new ArrayList<>();
      keys.add(day + "|" + plain(record.amount().value()) + "|" + id + "|m");
      if (record.hasFee()) {
        keys.add(day + "|" + plain(record.fee().value()) + "|" + id + "|f");
      }
      for (String key : keys) {
        PayPalTransaction other = byKey.putIfAbsent(key, record);
        conflict |= other != null;
      }
    }
    return conflict;
  }

  private static String plain(BigDecimal amount) {
    return amount.stripTrailingZeros().toPlainString();
  }

  @Override
  public String toString() {
    return "PayPalSource[merchant=" + client.maskedMerchantId() + "]";
  }

  /**
   * What one run read: the checked balances, the reading of the window, balances at instants.
   * Without checked balances the reading checks the merchant through the transaction search.
   */
  private final class Run {
    private final PayPalBalances current;
    private final boolean balancesRefused;
    private LocalDate from;
    private PayPalTransactions reading;
    private PayPalHolds holds;
    private Map<String, PayPalTransaction> related = Map.of();
    private SourceException failure;
    private final Map<Instant, Optional<PayPalBalances>> balancesAt = new HashMap<>();

    Run(PayPalBalances current, boolean balancesRefused) {
      this.current = current;
      this.balancesRefused = balancesRefused;
    }

    /**
     * The records from the start of the local day {@code from} until now, read once per run with
     * their holds and releases; when a record references a transaction the reading does not hold,
     * the {@link PayPalClient#LOOK_BACK} before it is read as well, only to resolve references,
     * which also name the records the descriptions refer to. A failure is kept as well, so the
     * other currencies of the merchant do not ask PayPal again.
     */
    PayPalTransactions reading(LocalDate from) throws SourceException {
      if (!from.equals(this.from)) {
        this.from = from;
        this.reading = null;
        this.holds = null;
        this.related = Map.of();
        this.failure = null;
        Instant start = from.atStartOfDay(zone).toInstant();
        Instant now = clock.instant();
        if (!start.isBefore(now)) {
          reading = new PayPalTransactions(List.of(), List.of(), 0, 0, 0, start, false, null);
          holds = new PayPalHolds(List.of(), List.of());
        } else {
          try {
            PayPalTransactions read =
                current == null
                    ? client.verifiedTransactions(start, now)
                    : client.transactions(start, now);
            List<PayPalTransaction> earlier =
                PayPalHolds.needsLookBack(read.transactions())
                    ? client.lookBack(read.readFrom(), current == null).transactions()
                    : List.of();
            holds = new PayPalHolds(read.transactions(), earlier);
            List<PayPalTransaction> known = new ArrayList<>(read.transactions());
            known.addAll(earlier);
            related = PayPalDescription.related(known);
            reading = read;
          } catch (PayPalException e) {
            failure = new SourceException(e.getMessage());
          }
        }
      }
      if (failure != null) {
        throw failure;
      }
      return reading;
    }

    /** The total balance of a currency at an instant, empty when PayPal gives none. */
    Optional<BigDecimal> total(Instant at, String currency) {
      Optional<PayPalBalances> balances =
          balancesAt.computeIfAbsent(
              at,
              instant -> {
                try {
                  return Optional.of(client.balances(instant));
                } catch (PayPalException e) {
                  return Optional.empty();
                }
              });
      return balances.flatMap(found ->
          found.balances().stream()
              .filter(balance -> balance.currency().equals(currency))
              .map(balance -> balance.total().value())
              .findFirst());
    }
  }
}
