package com.encircle360.oss.bankbote.qonto;

import com.encircle360.oss.bankbote.source.SourceDetails.Balance;
import java.math.BigDecimal;
import java.time.Instant;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.TreeMap;
import java.util.stream.Collectors;

/**
 * Compares the balances Qonto gives along the completed transactions of a window: in the order of
 * {@code settled_at}, the balance after each transaction must be the balance after the one before
 * plus its amount. A break means that a completed transaction is missing from the list or was
 * changed, for example one that Qonto reversed after it was completed.
 *
 * <p>The first transaction of the window has none before it and is the start of the chain, not a
 * comparison. Transactions settled at the same instant have no order among themselves; they are
 * compared as a group, which holds when all of its transactions, in some order, form one connected
 * chain that starts at the balance before the group. Transactions that only cancel each other out
 * without joining that chain are a break, and so is a transaction of amount zero whose balance is
 * not the one before it. A group is never a break only because of the order in which Qonto listed
 * it. A group at the very start of the window is compared within itself. After a break, the chain
 * starts again at the next single transaction.
 */
final class QontoBalanceChain {

  /** Whether the transactions of a group form one chain, and the balance at its end if known. */
  private record Link(boolean holds, BigDecimal end) {}

  private QontoBalanceChain() {}

  /**
   * Whether the balances of the transactions form a chain: {@code MATCHES} when every comparison
   * held, {@code DIFFERS} when one did not, and {@code NOT_CHECKED} when a transaction carries no
   * balance or there was nothing to compare.
   */
  static Balance check(List<QontoTransaction> transactions) {
    if (transactions.stream().anyMatch(transaction -> transaction.settledBalance() == null)) {
      return Balance.NOT_CHECKED;
    }
    Map<Instant, List<QontoTransaction>> groups =
        transactions.stream()
            .collect(
                Collectors.groupingBy(
                    QontoTransaction::settledAt, TreeMap::new, Collectors.toList()));
    BigDecimal balance = null;
    boolean compared = false;
    boolean broken = false;
    for (List<QontoTransaction> group : groups.values()) {
      BigDecimal single = group.size() == 1 ? group.getFirst().settledBalance() : null;
      if (balance == null && single != null) {
        balance = single;
        continue;
      }
      Link link = link(group, balance);
      compared = true;
      broken |= !link.holds();
      balance = link.holds() ? link.end() : single;
    }
    if (broken) {
      return Balance.DIFFERS;
    }
    return compared ? Balance.MATCHES : Balance.NOT_CHECKED;
  }

  /**
   * Each transaction leads from the balance before it to the balance after it. They form one chain
   * from {@code before}, or from an unknown start when it is null, when every balance is left as
   * often as it is reached, except the start, left once more, and the end, reached once more, and
   * when the transactions and {@code before} are all connected. The end is unknown when a chain
   * from an unknown start returns to it.
   */
  private static Link link(List<QontoTransaction> group, BigDecimal before) {
    Map<BigDecimal, Integer> surplus = new HashMap<>();
    Map<BigDecimal, BigDecimal> connected = new HashMap<>();
    if (before != null) {
      root(connected, before);
    }
    for (QontoTransaction transaction : group) {
      BigDecimal after = transaction.settledBalance();
      BigDecimal from = after.subtract(transaction.amount());
      surplus.merge(from, 1, Integer::sum);
      surplus.merge(after, -1, Integer::sum);
      connected.put(root(connected, from), root(connected, after));
    }
    BigDecimal start = null;
    BigDecimal end = null;
    boolean holds = true;
    for (Map.Entry<BigDecimal, Integer> entry : surplus.entrySet()) {
      int value = entry.getValue();
      if (value == 1 && start == null) {
        start = entry.getKey();
      } else if (value == -1 && end == null) {
        end = entry.getKey();
      } else if (value != 0) {
        holds = false;
      }
    }
    if (before != null && start != null && !start.equals(before)) {
      holds = false;
    }
    long parts =
        List.copyOf(connected.keySet()).stream()
            .map(balance -> root(connected, balance))
            .distinct()
            .count();
    if (parts > 1) {
      holds = false;
    }
    return new Link(holds, end == null ? before : end);
  }

  /** The balance that stands for all balances connected so far with this one. */
  private static BigDecimal root(Map<BigDecimal, BigDecimal> connected, BigDecimal balance) {
    BigDecimal root = balance;
    while (!connected.computeIfAbsent(root, key -> key).equals(root)) {
      root = connected.get(root);
    }
    return root;
  }
}
