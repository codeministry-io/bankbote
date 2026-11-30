package com.encircle360.oss.bankbote.source;

/**
 * What a source says about an account beyond its transactions, in counts only: the records it does
 * not hand over and whether the balance it holds fits the transactions.
 *
 * @param denied records the source holds as denied, never delivered
 * @param holds pending records whose release the source holds too, never delivered and no longer
 *     pending
 * @param releases records that release a pending hold, never delivered
 * @param unresolvedReleases records that look like the release of a hold the source cannot pair
 *     with it, never delivered and also reported as unreadable
 * @param outsideWindow records the source returned for the window that lie outside it
 * @param balance whether the balance fits the transactions read
 * @param balanceEnforced whether a balance that differs makes the run unsuccessful
 */
public record SourceDetails(
    int denied,
    int holds,
    int releases,
    int unresolvedReleases,
    int outsideWindow,
    Balance balance,
    boolean balanceEnforced) {

  /** The details of a source that knows no holds. */
  public SourceDetails(int denied, int outsideWindow, Balance balance, boolean balanceEnforced) {
    this(denied, 0, 0, 0, outsideWindow, balance, balanceEnforced);
  }

  /** The outcome of comparing the balance of an account with its transactions. */
  public enum Balance {
    MATCHES("matches"),
    DIFFERS("differs"),
    NOT_CHECKED("not checked");

    private final String value;

    Balance(String value) {
      this.value = value;
    }

    /** The word reports and the health output give. */
    public String value() {
      return value;
    }
  }

  /** Whether the account makes the run unsuccessful: its balance differs and that counts. */
  public boolean failsTheRun() {
    return balanceEnforced && balance == Balance.DIFFERS;
  }
}
