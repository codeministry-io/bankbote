package com.encircle360.oss.bankbote.paypal;

/**
 * A record PayPal returned that cannot be read safely and is therefore never delivered.
 *
 * @param reason why, naming the field but never its content
 */
public record PayPalUnreadable(String reason) {}
