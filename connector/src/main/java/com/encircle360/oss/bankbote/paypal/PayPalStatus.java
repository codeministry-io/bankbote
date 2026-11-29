package com.encircle360.oss.bankbote.paypal;

/**
 * The {@code transaction_status} of a PayPal record, with the four codes the Transaction Search
 * specification documents.
 */
public enum PayPalStatus {
  /** {@code S}: completed without a denial and after any pending status. */
  SUCCESS("S"),
  /** {@code P}: created, but waiting for another payment process to complete. */
  PENDING("P"),
  /** {@code D}: denied by PayPal or merchant rules. */
  DENIED("D"),
  /** {@code V}: a successful transaction that was fully reversed. */
  REVERSED("V"),
  /** Any other value, or none: never delivered. */
  UNKNOWN("");

  private final String code;

  PayPalStatus(String code) {
    this.code = code;
  }

  /** The code PayPal writes, empty for {@link #UNKNOWN}. */
  public String code() {
    return code;
  }

  /** Whether a record in this status is a booked movement of money. */
  public boolean deliverable() {
    return this == SUCCESS || this == REVERSED;
  }

  /** The status of a code, {@link #UNKNOWN} for anything but the four documented codes. */
  public static PayPalStatus of(String code) {
    for (PayPalStatus status : values()) {
      if (status != UNKNOWN && status.code.equals(code)) {
        return status;
      }
    }
    return UNKNOWN;
  }
}
