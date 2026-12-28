package com.encircle360.oss.bankbote.stripe;

/**
 * A request to Stripe failed or Stripe answered with something Bankbote does not deliver from. The
 * message names the account only masked, the HTTP status, the type and code of Stripe's error and
 * the id of the request, never the body of an answer, a transaction, an amount or the key.
 */
public class StripeException extends Exception {

  /** What went wrong. Every kind ends the reading of the account for the run. */
  public enum Kind {
    /** Stripe cannot be reached, times out, redirects or fails on its side. */
    UNAVAILABLE,
    /** Stripe refuses the API key. */
    AUTHENTICATION,
    /** Stripe answers HTTP 403: the key lacks the permission to read this. */
    NOT_PERMITTED,
    /** Stripe limits the rate longer than the caller lets Bankbote wait. */
    RATE_LIMITED,
    /** Stripe refuses the request with another HTTP 4xx. */
    REFUSED,
    /** Stripe answers with something Bankbote cannot read safely. */
    INVALID_ANSWER,
    /** The key belongs to another account than the configured one. */
    WRONG_ACCOUNT,
    /**
     * The key is of another mode than the configured one: of test mode or a sandbox where live mode
     * is expected, or of live mode where test mode is.
     */
    WRONG_MODE
  }

  private final Kind kind;
  private final int status;

  public StripeException(Kind kind, String message) {
    this(kind, message, 0);
  }

  public StripeException(Kind kind, String message, int status) {
    super(message);
    this.kind = kind;
    this.status = status;
  }

  public Kind kind() {
    return kind;
  }

  /** The HTTP status Stripe answered with, or 0 when there was no answer to name. */
  public int status() {
    return status;
  }
}
