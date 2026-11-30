package com.encircle360.oss.bankbote.paypal;

/**
 * A request to PayPal failed or PayPal answered with something Bankbote does not deliver from. The
 * message names the merchant only masked, the HTTP status and PayPal's error name, never the body
 * of an answer, a transaction, an amount or a credential.
 */
public class PayPalException extends Exception {

  /** What went wrong. Every kind ends the reading of the merchant for the run. */
  public enum Kind {
    /** PayPal cannot be reached, times out, redirects or fails on its side. */
    UNAVAILABLE,
    /** PayPal refuses the client id and secret, or a token it has just issued. */
    AUTHENTICATION,
    /** The token lacks the scope of the transaction search: the app is missing the feature. */
    MISSING_SCOPE,
    /** PayPal answers HTTP 403 {@code NOT_AUTHORIZED}: the app or the account may not read this. */
    NOT_AUTHORIZED,
    /** PayPal limits the rate longer than the caller lets Bankbote wait. */
    RATE_LIMITED,
    /** PayPal finds too many transactions even in the shortest range Bankbote asks for. */
    RESULT_TOO_LARGE,
    /** PayPal refuses the request with another HTTP 4xx, a 403 under another name included. */
    REFUSED,
    /** PayPal answers with something Bankbote cannot read safely. */
    INVALID_ANSWER,
    /** The balances or the transaction search belong to another account than the merchant. */
    WRONG_ACCOUNT,
    /** Without the balances, the transaction search names no account to check. */
    UNVERIFIED_ACCOUNT
  }

  private final Kind kind;
  private final int status;

  public PayPalException(Kind kind, String message) {
    this(kind, message, 0);
  }

  public PayPalException(Kind kind, String message, int status) {
    super(message);
    this.kind = kind;
    this.status = status;
  }

  public Kind kind() {
    return kind;
  }

  /** The HTTP status PayPal answered with, or 0 when there was no answer to name. */
  public int status() {
    return status;
  }
}
