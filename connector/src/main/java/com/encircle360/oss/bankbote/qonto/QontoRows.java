package com.encircle360.oss.bankbote.qonto;

import java.util.List;
import tools.jackson.databind.JsonNode;

/**
 * The completed transactions of a bank account settled in a range, as Qonto lists them.
 *
 * <p>{@link #toString()} shows only counts: the rows are transactions.
 *
 * @param rows the rows settled in the range, oldest first, and those whose {@code settled_at}
 *     cannot be read
 * @param outside the rows Qonto listed for the range that were settled outside it
 * @param pieces in how many pieces the range was read
 */
public record QontoRows(List<JsonNode> rows, int outside, int pieces) {

  public QontoRows {
    rows = List.copyOf(rows);
  }

  @Override
  public String toString() {
    return "QontoRows[rows=" + rows.size() + ", outside=" + outside + ", pieces=" + pieces + "]";
  }
}
