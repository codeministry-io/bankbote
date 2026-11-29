package com.encircle360.oss.bankbote.delivery;

/**
 * What a run read from one source, without its content.
 *
 * @param name the name of the source, such as {@code hibiscus}
 * @param accounts the accounts it listed
 * @param error why its accounts could not be listed, or null
 */
public record SourceReport(String name, int accounts, String error) {

  /** Whether the source was read. */
  public boolean successful() {
    return error == null;
  }
}
