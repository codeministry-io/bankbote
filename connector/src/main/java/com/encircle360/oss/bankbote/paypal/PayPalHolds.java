package com.encircle360.oss.bankbote.paypal;

import java.util.ArrayList;
import java.util.HashMap;
import java.util.HashSet;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.Set;
import java.util.stream.Stream;

/**
 * The holds of a reading and their releases. A booked record whose {@code paypal_reference_id} of
 * type {@code TXN} names a pending record and whose amount cancels it exactly, in the same currency
 * and without a fee on either, is the release of that hold: neither is a movement of money, so
 * neither is delivered. A release is paired with one hold only.
 *
 * <p>A booked record that cannot be paired so is unresolved and never delivered: one that
 * references a pending record without cancelling it, and one whose T-code is a release of a hold on
 * PayPal's T-code page but whose hold is named by no transaction or is neither in the reading nor
 * in the records read before it. Every other booked record is a movement, a refund of an earlier
 * payment included.
 */
final class PayPalHolds {

  /**
   * The T-codes PayPal's T-code reference describes as the release, reversal or cancellation of a
   * hold or reserve: sections "Releases" and "Reserves", {@code T1105} of "Deposits and credits"
   * and {@code T1111} of "Chargeback". Only {@code T1105} has been seen in a real account.
   */
  static final Set<String> RELEASE_CODES =
      Set.of(
          "T1105", "T1111", "T2102", "T2104", "T2106", "T2108", "T2110", "T2112", "T2115", "T2121",
          "T2123", "T2125");

  static final String HOLD_ELSEWHERE =
      "the record releases a hold that is neither in the reading nor in the 29 days before it";
  static final String NAMES_NO_HOLD =
      "the record releases a hold but names no transaction as its hold";
  static final String DOES_NOT_CANCEL =
      "the record references a pending record that it does not cancel exactly";

  private final Set<PayPalTransaction> holds = new HashSet<>();
  private final Set<PayPalTransaction> releases = new HashSet<>();
  private final Map<PayPalTransaction, String> unresolved = new HashMap<>();

  /**
   * @param reading the records of the window
   * @param earlier records read before the window only to resolve references, never delivered
   */
  PayPalHolds(List<PayPalTransaction> reading, List<PayPalTransaction> earlier) {
    Map<String, List<PayPalTransaction>> byId = new HashMap<>();
    Stream.concat(reading.stream(), earlier.stream())
        .distinct()
        .forEach(record ->
            byId.computeIfAbsent(record.transactionId(), id -> new ArrayList<>()).add(record));
    Set<PayPalTransaction> inReading = new LinkedHashSet<>(reading);
    Set<PayPalTransaction> released = new HashSet<>();
    for (PayPalTransaction record : inReading) {
      if (!record.deliverable()) {
        continue;
      }
      boolean releaseCode = RELEASE_CODES.contains(record.eventCode());
      if (!referencesTransaction(record)) {
        if (releaseCode) {
          unresolved.put(record, NAMES_NO_HOLD);
        }
        continue;
      }
      List<PayPalTransaction> named = byId.getOrDefault(record.referenceId(), List.of());
      List<PayPalTransaction> pending =
          named.stream().filter(other -> other.status() == PayPalStatus.PENDING).toList();
      if (pending.isEmpty()) {
        if (named.isEmpty() && releaseCode) {
          unresolved.put(record, HOLD_ELSEWHERE);
        }
        continue;
      }
      Optional<PayPalTransaction> hold =
          pending.stream()
              .filter(other -> !released.contains(other) && cancels(other, record))
              .findFirst();
      if (hold.isEmpty()) {
        unresolved.put(record, DOES_NOT_CANCEL);
        continue;
      }
      released.add(hold.get());
      releases.add(record);
      if (inReading.contains(hold.get())) {
        holds.add(hold.get());
      }
    }
  }

  /**
   * Whether a booked record of the reading references a transaction the reading does not hold, so
   * that only the records before the window can resolve it.
   */
  static boolean needsLookBack(List<PayPalTransaction> reading) {
    Set<String> ids = new HashSet<>();
    reading.forEach(record -> ids.add(record.transactionId()));
    return reading.stream()
        .anyMatch(record ->
            record.deliverable()
                && referencesTransaction(record)
                && !ids.contains(record.referenceId()));
  }

  /** Whether the record is a pending hold that a record of the reading releases. */
  boolean isHold(PayPalTransaction record) {
    return holds.contains(record);
  }

  /** Whether the record releases a pending hold. */
  boolean isRelease(PayPalTransaction record) {
    return releases.contains(record);
  }

  /** Why the record cannot be paired with its hold, or null when it can or need not be. */
  String unresolved(PayPalTransaction record) {
    return unresolved.get(record);
  }

  private static boolean referencesTransaction(PayPalTransaction record) {
    return "TXN".equals(record.referenceIdType()) && !record.referenceId().isEmpty();
  }

  private static boolean cancels(PayPalTransaction hold, PayPalTransaction release) {
    return hold.amount().currency().equals(release.amount().currency())
        && hold.amount().value().add(release.amount().value()).signum() == 0
        && !hold.hasFee()
        && !release.hasFee();
  }
}
