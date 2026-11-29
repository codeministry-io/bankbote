package com.encircle360.oss.bankbote.delivery;

import java.util.List;

/**
 * What a run read from one source, without its content.
 *
 * @param name the name of the source, such as {@code hibiscus}
 * @param accounts the accounts it listed
 * @param error why its accounts could not be listed, or null
 * @param notes what the source says about its reading, counts and dates only
 */
public record SourceReport(String name, int accounts, String error, List<String> notes) {

  public SourceReport {
    notes = List.copyOf(notes);
  }

  /** The report of a source without notes. */
  public SourceReport(String name, int accounts, String error) {
    this(name, accounts, error, List.of());
  }

  /** Whether the source was read. */
  public boolean successful() {
    return error == null;
  }
}
