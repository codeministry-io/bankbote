package com.encircle360.oss.bankbote.hibiscus;

import com.encircle360.oss.bankbote.account.AccountKey;
import com.encircle360.oss.bankbote.source.SourceAccount;
import com.encircle360.oss.bankbote.source.SourceEntries;
import com.encircle360.oss.bankbote.source.SourceEntries.Unreadable;
import com.encircle360.oss.bankbote.source.SourceException;
import com.encircle360.oss.bankbote.source.SourceTransaction;
import com.encircle360.oss.bankbote.source.StructuredData;
import com.encircle360.oss.bankbote.source.TransactionSource;
import java.math.BigDecimal;
import java.time.Clock;
import java.time.LocalDate;
import java.time.temporal.ChronoUnit;
import java.util.ArrayList;
import java.util.List;
import java.util.Set;
import java.util.regex.Pattern;
import tools.jackson.databind.JsonNode;

/**
 * Hibiscus Server as the source, through its JSON beans {@code hibiscus/konto/list} and {@code
 * hibiscus/konto/<id>/umsaetze/days/<n>} (hibiscus.server, {@code KontoBean} and {@code
 * UmsatzBean}).
 *
 * <p>The beans hold every column of a transaction, among them {@code flags} with {@code
 * FLAG_NOTBOOKED}, which marks a pending transaction. The XML-RPC service {@code umsatz.list} does
 * not return the flags, which is why Bankbote reads the beans.
 */
public final class HibiscusSource implements TransactionSource {

  /** {@code ([0-9]{1,4})} in the path of {@code UmsatzBean}. */
  private static final Pattern ACCOUNT_ID = Pattern.compile("[0-9]{1,4}");

  /** {@code ([0-9]{1,4})} for the days in the path of {@code UmsatzBean}. */
  static final int MAX_DAYS = 9999;

  /**
   * Days asked for beyond the window. The bean cuts at the start of the day {@code n} times 24
   * hours before now, in the time zone of the server ({@code KontoImpl.getUmsaetze(int)}): the day
   * of the server may be up to two days ahead of the day of Bankbote, and a change from summer time
   * moves the cut one day later during the last hour of a day. With this margin the first day of
   * the window is always complete, which the running numbers of the identifiers need.
   */
  static final int MARGIN_DAYS = 3;

  private final HibiscusClient client;
  private final Clock clock;
  private final Set<AccountKey> elsewhere;

  public HibiscusSource(HibiscusClient client, Clock clock) {
    this(client, clock, Set.of());
  }

  /**
   * @param elsewhere the accounts the configuration gives to another source; Hibiscus Server never
   *     delivers them, and a run that cannot read it does not hold them back
   */
  public HibiscusSource(HibiscusClient client, Clock clock, Set<AccountKey> elsewhere) {
    this.client = client;
    this.clock = clock;
    this.elsewhere = Set.copyOf(elsewhere);
  }

  @Override
  public List<SourceAccount> accounts() throws SourceException {
    List<SourceAccount> accounts = new ArrayList<>();
    for (JsonNode node : client.list("hibiscus/konto/list")) {
      accounts.add(new SourceAccount(text(node, "id"), text(node, "iban"), text(node, "waehrung")));
    }
    return accounts;
  }

  /**
   * Hibiscus Server knows accounts by their IBAN; an account without one is never routed, and one
   * the configuration gives to another source is not its to deliver.
   */
  @Override
  public boolean mayHold(AccountKey key) {
    return key.kind() == AccountKey.Kind.IBAN && !elsewhere.contains(key);
  }

  /**
   * The bean gives the transactions booked since the start of a day about {@code n} days ago, as
   * the clock of the server sees it; {@link #MARGIN_DAYS} more than the window needs make sure
   * every transaction of its first day is there, and the transactions before the window are dropped
   * here.
   */
  @Override
  public SourceEntries transactions(SourceAccount account, LocalDate from) throws SourceException {
    if (!ACCOUNT_ID.matcher(account.id()).matches()) {
      throw new SourceException(
          "Hibiscus Server gives transactions only for account ids of up to four digits");
    }
    try {
      HibiscusValues.fractionDigits(account.currency());
    } catch (IllegalArgumentException e) {
      throw new SourceException(
          "account " + account.id() + " has no valid currency: " + e.getMessage());
    }
    long days = days(from, LocalDate.now(clock));
    if (days > MAX_DAYS) {
      throw new SourceException(
          "Hibiscus Server gives at most "
              + MAX_DAYS
              + " days of transactions, the window needs "
              + days);
    }
    JsonNode list = client.list("hibiscus/konto/" + account.id() + "/umsaetze/days/" + days);
    List<SourceTransaction> transactions = new ArrayList<>();
    List<Unreadable> unreadable = new ArrayList<>();
    for (JsonNode node : list) {
      if (!node.isObject()) {
        unreadable.add(new Unreadable("", "is not an object"));
        continue;
      }
      String id = text(node, "id");
      if (id.isEmpty()) {
        unreadable.add(new Unreadable("", "has no id"));
        continue;
      }
      if (!account.id().equals(text(node, "konto_id"))) {
        unreadable.add(new Unreadable(id, "belongs to another account"));
        continue;
      }
      try {
        SourceTransaction transaction = transaction(id, node, account.currency());
        if (transaction.pending() || !transaction.bookingDate().isBefore(from)) {
          transactions.add(transaction);
        }
      } catch (IllegalArgumentException e) {
        unreadable.add(new Unreadable(id, e.getMessage()));
      }
    }
    return new SourceEntries(transactions, unreadable);
  }

  /** The {@code n} of the bean for a window from {@code from}, with {@link #MARGIN_DAYS}. */
  static long days(LocalDate from, LocalDate today) {
    return Math.max(1, ChronoUnit.DAYS.between(from, today) + MARGIN_DAYS);
  }

  /**
   * A pending transaction is never delivered, so it carries nothing but its id: whatever else it
   * holds may change until the bank books it, under a new id.
   */
  private static SourceTransaction transaction(String id, JsonNode node, String currency) {
    if (HibiscusValues.pending(text(node, "flags"))) {
      return new SourceTransaction(id, null, null, BigDecimal.ZERO, true, "", "", "", "", "", "");
    }
    BigDecimal amount = HibiscusValues.amount(text(node, "betrag"), currency);
    return new SourceTransaction(
        id,
        HibiscusValues.date(text(node, "datum")),
        HibiscusValues.optionalValueDate(text(node, "valuta")),
        amount,
        false,
        HibiscusValues.joinLines(text(node, "zweck"), text(node, "zweck2"), text(node, "zweck3")),
        HibiscusValues.joinWords(text(node, "empfaenger_name"), text(node, "empfaenger_name2")),
        text(node, "empfaenger_konto").strip(),
        text(node, "art").strip(),
        HibiscusValues.reference(text(node, "endtoendid"), text(node, "customerref")),
        text(node, "txid").strip(),
        null,
        structured(node, amount));
  }

  /**
   * The columns of a booking that hold SEPA data of their own (docs/hibiscus.md, "Structured bank
   * data"). Hibiscus fills {@code creditorid} from the creditor of a debit and the debtor of a
   * credit in CAMT, and the JSON does not say which format a booking came in; only a debit, where
   * both formats name the creditor, delivers it.
   */
  private static StructuredData structured(JsonNode node, BigDecimal amount) {
    return StructuredData.sepa(
        HibiscusValues.identifier(text(node, "endtoendid")),
        HibiscusValues.identifier(text(node, "mandateid")),
        amount.signum() < 0 ? HibiscusValues.identifier(text(node, "creditorid")) : "",
        text(node, "gvcode").strip(),
        text(node, "addkey").strip(),
        text(node, "purposecode").strip());
  }

  private static String text(JsonNode node, String field) {
    JsonNode value = node.get(field);
    return value == null || value.isNull() ? "" : value.asString();
  }
}
