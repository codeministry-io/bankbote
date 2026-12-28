package com.encircle360.oss.bankbote.qonto;

/**
 * A request to Qonto failed or Qonto answered with something Bankbote does not deliver from. The
 * message names the organization by its configured name, the HTTP status and Qonto's error code,
 * never the body of an answer, a transaction, an amount, an IBAN or a credential.
 */
public class QontoException extends Exception {

  /** What went wrong. Every kind ends the reading it happened in for the run. */
  public enum Kind {
    /** Qonto cannot be reached, times out, redirects or fails on its side. */
    UNAVAILABLE,
    /** Qonto refuses the login and secret key, or the request made with them. */
    AUTHENTICATION,
    /** Qonto limits the rate longer than the caller lets Bankbote wait. */
    RATE_LIMITED,
    /** Qonto holds more transactions than it lists even in the shortest range Bankbote asks for. */
    RESULT_TOO_LARGE,
    /** Qonto refuses the request with another HTTP 4xx. */
    REFUSED,
    /** Qonto answers with something Bankbote cannot read safely. */
    INVALID_ANSWER
  }

  private final Kind kind;
  private final int status;

  public QontoException(Kind kind, String message) {
    this(kind, message, 0);
  }

  public QontoException(Kind kind, String message, int status) {
    super(message);
    this.kind = kind;
    this.status = status;
  }

  public Kind kind() {
    return kind;
  }

  /** The HTTP status Qonto answered with, or 0 when there was no answer to name. */
  public int status() {
    return status;
  }
}
