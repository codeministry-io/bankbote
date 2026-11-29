package com.encircle360.oss.bankbote.delivery;

import com.encircle360.oss.bankbote.account.AccountKey;
import com.encircle360.oss.bankbote.account.Iban;
import com.encircle360.oss.bankbote.source.SourceEntries.Unreadable;
import com.encircle360.oss.bankbote.source.SourceIdentity;
import com.encircle360.oss.bankbote.source.SourceTransaction;
import java.math.BigDecimal;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.text.Normalizer;
import java.time.LocalDate;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.HashMap;
import java.util.HashSet;
import java.util.HexFormat;
import java.util.IdentityHashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.regex.Pattern;

/**
 * The {@code transaction_id} of a booked transaction, derived from the transaction itself and not
 * from the database of the source, so that a rebuilt source or another source with the same bank
 * data gives the same identifier. The canonical form is specified in {@code docs/architecture.md};
 * whatever changes it changes every identifier and needs a new scheme.
 *
 * <p>An identifier is {@code b1-<kind>-<hash>-<number>}: kind {@code p} when the source identifies
 * the transaction itself ({@link SourceIdentity}), {@code r} when the bank gave the transaction an
 * id of its own, {@code c} otherwise; the first 128 bits of a SHA-256 hash in lower case hex; and
 * for {@code r} and {@code c} the rank of the transaction among the booked transactions of the
 * account with the same key, in the order of the source, starting at 1, for {@code p} always 1.
 */
public final class TransactionIds {

  static final String SCHEME = "b1";

  /** Cannot occur in a field after canonicalisation. */
  private static final String SEPARATOR = "|";

  /** What banks and SEPA put where there is no id, compared after canonicalisation. */
  private static final Set<String> NO_BANK_ID =
      Set.of("NONREF", "NOTPROVIDED", "NOTAVAILABLE", "NOREF");

  private static final String SHA_256 = "SHA-256";

  private static final int HASH_BYTES = 16;

  private static final Pattern PART = Pattern.compile("[a-z]+");

  private static final String SHARED_IDENTIFIER =
      "shares its identifier with a transaction of other content";

  /** Ids of the source as numbers: shorter digits first once leading zeros are dropped. */
  static final Comparator<String> SOURCE_ID_ORDER =
      Comparator.comparingInt((String id) -> withoutLeadingZeros(id).length())
          .thenComparing(TransactionIds::withoutLeadingZeros)
          .thenComparing(Comparator.naturalOrder());

  private TransactionIds() {}

  /**
   * The identifiers of the booked transactions of one account.
   *
   * @param transactions the transactions to deliver, in the order given, without the ones merged or
   *     unreadable
   * @param transactionIds the identifier of each of them, at the same position
   * @param withBankId how many of the transactions carry an id of the bank
   * @param sharedBankIds how many share an id of the bank with a transaction of other content
   * @param merged how many transactions that identify themselves were listed more than once with
   *     the same content and are left out as copies
   * @param unreadable the transactions that cannot be identified, never delivered; for one that
   *     identifies itself, by the identifier it would have had instead of its id at the source
   */
  record Assignment(
      List<SourceTransaction> transactions,
      List<String> transactionIds,
      int withBankId,
      int sharedBankIds,
      int merged,
      List<Unreadable> unreadable) {}

  /**
   * Gives every booked transaction of an account its identifier. The running number needs every
   * booked transaction of the account on the booking dates involved, and no pending one. A
   * transaction that identifies itself needs neither: two of them with the same identifier and the
   * same content are one listed twice, and with other content both are unreadable. An account
   * without an IBAN takes only transactions that identify themselves, since the other kinds are
   * defined by the IBAN.
   */
  static Assignment assign(AccountKey account, List<SourceTransaction> booked) {
    List<SourceTransaction> counted = new ArrayList<>();
    Map<String, List<SourceTransaction>> byOwnKey = new LinkedHashMap<>();
    Map<SourceTransaction, String> ids = new IdentityHashMap<>();
    List<Unreadable> unreadable = new ArrayList<>();
    for (SourceTransaction transaction : booked) {
      if (transaction.identity() != null) {
        try {
          byOwnKey
              .computeIfAbsent(ownKey(account, transaction), key -> new ArrayList<>())
              .add(transaction);
        } catch (IllegalArgumentException e) {
          unreadable.add(new Unreadable(transaction.id(), e.getMessage()));
        }
      } else if (account instanceof Iban) {
        counted.add(transaction);
      } else {
        unreadable.add(
            new Unreadable(
                transaction.id(),
                "does not identify itself, which an account without an IBAN requires"));
      }
    }
    int merged = 0;
    for (Map.Entry<String, List<SourceTransaction>> entry : byOwnKey.entrySet()) {
      List<SourceTransaction> same = entry.getValue();
      String id = entry.getKey() + "-1";
      if (same.stream().map(TransactionIds::content).distinct().count() == 1) {
        ids.put(same.getFirst(), id);
        merged += same.size() - 1;
      } else {
        same.forEach(transaction -> unreadable.add(new Unreadable(id, SHARED_IDENTIFIER)));
      }
    }
    int[] bankIds = numbered(account, counted, ids);
    List<SourceTransaction> delivered = booked.stream().filter(ids::containsKey).toList();
    return new Assignment(
        delivered,
        delivered.stream().map(ids::get).toList(),
        bankIds[0],
        bankIds[1],
        merged,
        unreadable);
  }

  /**
   * Numbers the transactions identified by bank reference or content in the order of the source and
   * gives how many carry an id of the bank and how many share one with other content.
   */
  private static int[] numbered(
      AccountKey account, List<SourceTransaction> counted, Map<SourceTransaction, String> ids) {
    List<SourceTransaction> inSourceOrder = new ArrayList<>(counted);
    inSourceOrder.sort(Comparator.comparing(SourceTransaction::id, SOURCE_ID_ORDER));
    Map<String, Integer> ranks = new HashMap<>();
    Map<String, Set<String>> contentsByBankKey = new HashMap<>();
    Map<String, Integer> sizesByBankKey = new HashMap<>();
    int withBankId = 0;
    for (SourceTransaction transaction : inSourceOrder) {
      String key = key(account, transaction);
      int rank = ranks.merge(key, 1, Integer::sum);
      ids.put(transaction, key + "-" + rank);
      if (key.startsWith(SCHEME + "-r-")) {
        withBankId++;
        contentsByBankKey
            .computeIfAbsent(key, k -> new HashSet<>())
            .add(contentKey(account, transaction));
        sizesByBankKey.merge(key, 1, Integer::sum);
      }
    }
    int shared =
        contentsByBankKey.entrySet().stream()
            .filter(entry -> entry.getValue().size() > 1)
            .mapToInt(entry -> sizesByBankKey.get(entry.getKey()))
            .sum();
    return new int[] {withBankId, shared};
  }

  /** The identifier of a booked transaction that has the given running number. */
  public static String transactionId(
      AccountKey account, SourceTransaction transaction, int number) {
    return key(account, transaction) + "-" + number;
  }

  /**
   * The identifier without its running number: the key the transaction gives itself, else the bank
   * reference key or the content key, which only an account with an IBAN has.
   */
  static String key(AccountKey account, SourceTransaction transaction) {
    if (transaction.identity() != null) {
      return ownKey(account, transaction);
    }
    String bankId = canonicalBankId(transaction.bankId());
    if (bankId.isEmpty()) {
      return contentKey(account, transaction);
    }
    return hashed(
        "r",
        account.value(),
        date(transaction.bookingDate()),
        amount(transaction.amount()),
        bankId);
  }

  private static String contentKey(AccountKey account, SourceTransaction transaction) {
    LocalDate valueDate =
        transaction.valueDate() == null ? transaction.bookingDate() : transaction.valueDate();
    return hashed(
        "c",
        account.value(),
        date(transaction.bookingDate()),
        date(valueDate),
        amount(transaction.amount()),
        text(transaction.counterpartyAccount()),
        text(transaction.purpose()));
  }

  /** The key of kind {@code p}, from what the transaction says about itself. */
  private static String ownKey(AccountKey account, SourceTransaction transaction) {
    SourceIdentity identity = transaction.identity();
    String id = text(identity.id());
    if (id.isEmpty()) {
      throw new IllegalArgumentException("has no id of the source");
    }
    if (identity.day() == null) {
      throw new IllegalArgumentException("has no day of the source");
    }
    if (identity.part() == null || !PART.matcher(identity.part()).matches()) {
      throw new IllegalArgumentException("has no part marker of lower case letters");
    }
    return hashed(
        "p",
        account.value(),
        date(identity.day()),
        amount(transaction.amount()),
        id,
        identity.part());
  }

  /** A transaction without its id at the source, to tell a copy from another transaction. */
  private static SourceTransaction content(SourceTransaction transaction) {
    return new SourceTransaction(
        "",
        transaction.bookingDate(),
        transaction.valueDate(),
        transaction.amount(),
        transaction.pending(),
        transaction.purpose(),
        transaction.counterpartyName(),
        transaction.counterpartyAccount(),
        transaction.type(),
        transaction.reference(),
        transaction.bankId(),
        transaction.identity());
  }

  /** The id of the bank in canonical form, empty when there is none or only a placeholder. */
  static String canonicalBankId(String bankId) {
    String canonical = text(bankId);
    return NO_BANK_ID.contains(canonical) ? "" : canonical;
  }

  /** NFKC, upper case without regard to a locale, and nothing but letters and decimal digits. */
  static String text(String value) {
    if (value == null) {
      return "";
    }
    StringBuilder canonical = new StringBuilder(value.length());
    Normalizer.normalize(value, Normalizer.Form.NFKC)
        .toUpperCase(Locale.ROOT)
        .codePoints()
        .filter(Character::isLetterOrDigit)
        .forEach(canonical::appendCodePoint);
    return canonical.toString();
  }

  /** Signed, without trailing zeros and without exponent, so the scale of the source is lost. */
  static String amount(BigDecimal amount) {
    return amount.stripTrailingZeros().toPlainString();
  }

  private static String date(LocalDate date) {
    return date.toString();
  }

  /** The canonical string that is hashed, as specified in {@code docs/architecture.md}. */
  static String canonical(String kind, String... fields) {
    return SCHEME + SEPARATOR + kind + SEPARATOR + String.join(SEPARATOR, fields);
  }

  private static String hashed(String kind, String... fields) {
    byte[] hash = digest(SHA_256).digest(canonical(kind, fields).getBytes(StandardCharsets.UTF_8));
    return SCHEME + "-" + kind + "-" + HexFormat.of().formatHex(hash, 0, HASH_BYTES);
  }

  static MessageDigest digest(String algorithm) {
    try {
      return MessageDigest.getInstance(algorithm);
    } catch (NoSuchAlgorithmException e) {
      throw new IllegalStateException("the Java runtime has no " + algorithm, e);
    }
  }

  private static String withoutLeadingZeros(String id) {
    int start = 0;
    while (start < id.length() && id.charAt(start) == '0') {
      start++;
    }
    return id.substring(start);
  }
}
