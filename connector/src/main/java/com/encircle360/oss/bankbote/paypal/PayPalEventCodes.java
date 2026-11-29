package com.encircle360.oss.bankbote.paypal;

import static java.util.Map.entry;

import java.time.LocalDate;
import java.util.Locale;
import java.util.Map;
import java.util.Optional;

/**
 * PayPal's transaction event codes (T-codes) with PayPal's own English description, verbatim from
 * PayPal's page of T-codes as retrieved on {@link #RETRIEVED}. The page groups the codes by
 * category, not by the two digits of the event group, so a code that is not listed has no name. To
 * update the table, copy the rows of the page anew and change {@link #RETRIEVED} and the date in
 * {@code docs/paypal.md}.
 */
final class PayPalEventCodes {

  /** The page the table is copied from. */
  static final String SOURCE = "https://developer.paypal.com/reports/reference/t-codes";

  /** The day the page was read. */
  static final LocalDate RETRIEVED = LocalDate.of(2026, 11, 29);

  private static final Map<String, String> NAMES =
      Map.ofEntries(
          entry("T0000", "General payment"),
          entry("T0001", "Mass payment"),
          entry("T0002", "Subscription payment"),
          entry("T0003", "Preapproved payment from a user for a recurring bill"),
          entry("T0004", "eBay auction payment"),
          entry("T0005", "Credit card payment"),
          entry("T0006", "Express Checkout payment"),
          entry("T0007", "Standard web checkout payment"),
          entry("T0008", "Postage payment"),
          entry("T0009", "Gift certificate payment (purchase)"),
          entry("T0010", "Third-party auction payment"),
          entry("T0011", "Mobile payment"),
          entry("T0012", "Virtual Terminal payment"),
          entry("T0013", "Donation payment"),
          entry("T0014", "Rebate payment or cash back with a payment"),
          entry("T0015", "Third-party payout"),
          entry("T0016", "Third-party recoupment"),
          entry("T0017", "Chained payment or refund"),
          entry("T0018", "PoS payment"),
          entry("T0019", "Generic instrument funded payment"),
          entry("T0020", "Tax collected by partner"),
          entry("T0021", "Cryptocurrency"),
          entry("T0022", "PayPal Seller Profiles"),
          entry("T0023", "Business payment"),
          entry("T0100", "General non-payment-related fee"),
          entry("T0101", "Website Payments Pro account monthly fee"),
          entry("T0102", "Fee for foreign ACH withdrawal"),
          entry("T0103", "Fee for WorldLink check withdrawal"),
          entry("T0104", "Fee for mass pay request"),
          entry("T0105", "Check withdrawal"),
          entry("T0106", "Chargeback fee"),
          entry("T0107", "Payment fee"),
          entry("T0108", "ATM withdrawal"),
          entry("T0109", "Auto-sweep from account"),
          entry("T0110", "International CC withdrawal"),
          entry("T0111", "Warranty fee for warranty purchase"),
          entry("T0112", "Gift certificate expiration fee"),
          entry("T0113", "Partner fee"),
          entry("T0114", "Dispute fee"),
          entry("T0115", "Custody fee"),
          entry("T0116", "Bank return fee"),
          entry("T0117", "Campaign fee"),
          entry("T0118", "Gross billed fees"),
          entry("T0121", "Duty Clear fee"),
          entry("T0200", "General currency conversion"),
          entry("T0201", "User-initiated currency conversion"),
          entry("T0202", "Conversion to cover negative balance"),
          entry("T0300", "Bank deposit to PayPal account"),
          entry("T0301", "PayPal Balance Manager funding of PayPal account"),
          entry("T0302", "ACH funding for funds recovery from account balance"),
          entry("T0303", "Electronic funds transfer funding"),
          entry("T0400", "General withdrawal — bank account"),
          entry("T0401", "Auto-sweep"),
          entry("T0402", "Withdrawal to Hyperwallet"),
          entry("T0403", "Manual withdrawal"),
          entry("T0500", "General PayPal debit card transaction"),
          entry("T0501", "Virtual PayPal debit card transaction"),
          entry("T0502", "PayPal debit card withdrawal to ATM"),
          entry("T0503", "Hidden virtual PayPal debit card transaction"),
          entry("T0504", "PayPal debit card cash advance"),
          entry("T0505", "PayPal debit authorization"),
          entry("T0600", "General credit card withdrawal"),
          entry("T0700", "General credit card deposit"),
          entry("T0701", "Credit card deposit for negative PayPal account balance"),
          entry("T0800", "General bonus"),
          entry("T0801", "Debit card cash back bonus"),
          entry("T0802", "Merchant referral account bonus"),
          entry("T0803", "Balance Manager account bonus"),
          entry("T0804", "PayPal buyer warranty bonus"),
          entry("T0805", "PayPal protection bonus"),
          entry("T0806", "Bonus for first ACH use"),
          entry("T0807", "CC security charge refund"),
          entry("T0808", "Credit card cash back bonus"),
          entry("T0900", "General incentive/certificate redemption"),
          entry("T0901", "Gift certificate redemption"),
          entry("T0902", "Points incentive redemption"),
          entry("T0903", "Coupon redemption"),
          entry("T0904", "Reward voucher redemption"),
          entry("T0905", "MSB redemption"),
          entry("T1000", "BillPay transaction"),
          entry("T1100", "General reversal"),
          entry("T1101", "Reversal of ACH withdrawal transaction"),
          entry("T1102", "Reversal of debit card transaction"),
          entry("T1103", "Reversal of points usage"),
          entry("T1104", "Reversal of ACH deposit"),
          entry("T1105", "Reversal of general account hold"),
          entry("T1106", "Payment reversal"),
          entry("T1107", "Payment refund"),
          entry("T1108", "Fee reversal"),
          entry("T1109", "Fee refund"),
          entry("T1110", "Hold on balance for dispute investigation"),
          entry("T1111", "Cancellation of hold for dispute resolution"),
          entry("T1112", "Cancelled transfer"),
          entry("T1113", "Non-reference credit payment"),
          entry("T1114", "Mass payment reversal"),
          entry("T1115", "Mass payment refund"),
          entry("T1116", "Instant Payment Review (IPR) reversal"),
          entry("T1117", "Rebate/cashback reversal"),
          entry("T1118", "Generic instrument/open wallet reversals (seller side)"),
          entry("T1119", "Generic instrument/open wallet reversals (buyer side)"),
          entry("T1120", "Payment refund referenced to an authorization transaction"),
          entry("T1200", "General account adjustment"),
          entry("T1201", "Chargeback"),
          entry("T1202", "Chargeback reversal"),
          entry("T1203", "Charge-off adjustment"),
          entry("T1204", "Incentive adjustment"),
          entry("T1205", "Reimbursement of chargeback"),
          entry("T1207", "PACMAN representment rejected"),
          entry("T1208", "PACMAN buyer cancellation"),
          entry("T1300", "General authorizations"),
          entry("T1301", "Reauthorization"),
          entry("T1302", "Void of authorizations"),
          entry("T1400", "General dividend"),
          entry("T1500", "General account hold"),
          entry("T1501", "Account hold for open authorization"),
          entry("T1502", "Account hold for ACH deposit"),
          entry("T1503", "Hold on available balance"),
          entry("T1600", "PayPal Buyer Credit payment funding"),
          entry("T1601", "BML credit — transfer from BML"),
          entry("T1602", "Buyer Credit payment"),
          entry("T1603", "Buyer Credit payment withdrawal — transfer to BML"),
          entry("T1700", "General withdrawal to non-bank institution"),
          entry("T1701", "WorldLink withdrawal"),
          entry("T1800", "General Buyer Credit payment"),
          entry("T1801", "BML withdrawal — transfer to BML"),
          entry("T1900", "General account correction"),
          entry("T2000", "General intraaccount transfer"),
          entry("T2001", "Consolidation transfer"),
          entry("T2002", "Withdraw funds to partner account"),
          entry("T2003", "Transfer to external GL entity"),
          entry("T2004", "Receivables financing"),
          entry("T2101", "General hold"),
          entry("T2102", "General hold release"),
          entry("T2103", "Reserve hold"),
          entry("T2104", "Reserve release"),
          entry("T2105", "Payment review hold"),
          entry("T2106", "Payment review release"),
          entry("T2107", "Payment hold"),
          entry("T2108", "Payment release"),
          entry("T2109", "Gift certificate purchase"),
          entry("T2110", "Gift certificate redemption"),
          entry("T2111", "External hold"),
          entry("T2112", "External release"),
          entry("T2113", "Blocked payments"),
          entry("T2114", "Tax hold"),
          entry("T2115", "Release on tax hold"),
          entry("T2120", "Amount put on hold: merchant \"know your customer\" (KYC) is incomplete"),
          entry("T2121", "Amount released: merchant \"know your customer\" (KYC) is complete"),
          entry(
              "T2122",
              "Partner and PayPal fees are on hold: merchant \"know your customer\" (KYC) is incomplete"),
          entry(
              "T2123",
              "Partner and PayPal fees were released: merchant \"know your customer\" (KYC) is complete"),
          entry("T2124", "Duty Clear fee hold"),
          entry("T2125", "Duty Clear fee hold release"),
          entry("T2301", "Tax withholding to IRS"),
          entry("T3000", "General GI/open wallet transaction"),
          entry("T9700", "Payables and receivables"),
          entry("T9701", "Funds payable"),
          entry("T9702", "Funds receivable"),
          entry("T9800", "Display-only transaction row"),
          entry("T9900", "Other"));

  private PayPalEventCodes() {}

  /** PayPal's description of a code, empty for a code the page does not list. */
  static Optional<String> name(String code) {
    return Optional.ofNullable(NAMES.get(code.toUpperCase(Locale.ROOT)));
  }

  /** Every code with its description. */
  static Map<String, String> all() {
    return NAMES;
  }
}
