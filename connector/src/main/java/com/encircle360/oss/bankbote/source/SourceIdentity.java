package com.encircle360.oss.bankbote.source;

import java.time.LocalDate;

/**
 * What a transaction that identifies itself hands over for its identifier: a source that gives
 * every record a stable id of its own needs neither complete days nor a stable order, unlike the
 * running numbers of the other kinds. Bankbote derives the identifier of kind {@code p} from it,
 * see {@code docs/architecture.md}.
 *
 * <p>{@link #toString()} leaves out the id: it belongs to the source and stays out of logs.
 *
 * @param day the day of the record that never changes, independent of any time zone of Bankbote
 * @param id the id the source gave the record, stable for as long as the record exists
 * @param part which part of the record the transaction is, one or more lower case letters, such as
 *     {@code m} for the main row; one record may become several transactions
 */
public record SourceIdentity(LocalDate day, String id, String part) {

  @Override
  public String toString() {
    return "SourceIdentity[day=" + day + ", part=" + part + "]";
  }
}
