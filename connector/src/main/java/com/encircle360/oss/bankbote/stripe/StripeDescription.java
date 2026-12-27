package com.encircle360.oss.bankbote.stripe;

import java.time.LocalDate;
import java.time.ZoneId;
import java.time.ZoneOffset;
import java.util.ArrayList;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Set;

/**
 * The description of a row: what Stripe says about a balance transaction, one entry per line, first
 * what a person reads, last Stripe's id. Every value is one cleaned line; empty lines are left out
 * and equal lines appear once.
 */
final class StripeDescription {

  private StripeDescription() {}

  /** The description of the gross row. */
  static String gross(StripeEntry entry, ZoneId zone) {
    StripeDetails details = entry.details();
    List<String> lines = new ArrayList<>();
    lines.add(entry.description());
    lines.add(details.description());
    lines.add(labelled("E-mail", details.email()));
    lines.add(labelled("Customer", details.customer()));
    lines.add(labelled("Receipt", details.receiptNumber()));
    lines.add(labelled("Payment intent", details.paymentIntent()));
    lines.add(labelled("Charge", details.charge()));
    lines.add(labelled("Statement descriptor", details.statementDescriptor()));
    lines.add(
        labelled(
            "Arrival",
            details.arrival() == null
                ? ""
                : LocalDate.ofInstant(details.arrival(), ZoneOffset.UTC).toString()));
    lines.add(labelled("Trace id", details.traceId()));
    lines.add(labelled("Category", entry.category()));
    lines.add(labelled("Exchange rate", entry.exchangeRate()));
    lines.add(
        labelled(
            "Available",
            entry.availableOn() == null
                ? ""
                : LocalDate.ofInstant(entry.availableOn(), zone).toString()));
    lines.add(labelled("Source", entry.sourceId()));
    lines.add("Stripe " + entry.id());
    return joined(lines);
  }

  /** The description of the fee row: the fees as Stripe lists them, nothing personal. */
  static String fee(StripeEntry entry) {
    List<String> lines = new ArrayList<>(entry.fees());
    lines.add(labelled("Source", entry.sourceId()));
    lines.add("Stripe fee " + entry.id());
    return joined(lines);
  }

  private static String labelled(String label, String value) {
    return value.isEmpty() ? "" : StripeValues.clean(label + ": " + value);
  }

  private static String joined(List<String> lines) {
    Set<String> kept = new LinkedHashSet<>(lines);
    kept.remove("");
    return String.join("\n", kept);
  }
}
