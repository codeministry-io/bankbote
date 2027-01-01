# Reconciliation: candidates, reasons and view models

The reconciliation workbench of the app shows, for each open bank transaction of a company, the documents that may settle it, each with the reasons why, and builds the voucher it would post as a preview. This page describes the logic behind it: how candidates are found, which reasons exist, how they are ranked, how a payment is allocated to invoices, and the exact shape of the data the page renders. The logic lives in the package `bankbote/reconciliation/` in modules without a Frappe import, tested without a bench and covered to 100 %:

| Module | What it does |
|---|---|
| `money.py` | amounts as exact `Decimal`, comparison, sums, text for the page |
| `facts.py` | the input: bank row, open invoice, posted voucher, own bank account, bank account of a party, settings |
| `ranking.py` | tokens, invoice numbers, reasons, candidates of invoices and vouchers, the ranking |
| `transfers.py` | the counter leg of a transfer between own accounts, the pair of a payment service |
| `allocation.py` | one payment to one or several invoices of one party |
| `discount.py` | the early payment discount of a payment: offer or refusal per invoice, the split into net part and tax, the deduction lines ([Early payment discount](reconciliation.md#early-payment-discount)) |
| `views.py` | the view models: groups, row, candidates, kinds of voucher, detail, preview |

Reading from the site and posting are not part of these modules. A module with Frappe fills the inputs and passes the view models to the page; the page renders them and decides nothing.

## Facts, known and unknown

Every input is a frozen dataclass. A fact the site does not have, because the field does not exist on the site or the value was never delivered, is **unknown** (`facts.UNKNOWN`). A fact the site has without a value is the **empty text** `""`. The two are never the same: the page shows an unknown fact as "Not known", and no reason is ever built on an unknown or empty fact. Amounts may be given as the floats Frappe delivers.

| Input | Fields |
|---|---|
| `BankRow` | `name`, `bank_account`, `date`, `deposit`, `withdrawal`, `unallocated` (ERPNext's unallocated amount), `currency`; known or unknown: `description`, `reference_number`, `counterparty_name`, `counterparty_iban`, `transaction_id`, `transaction_type`, `party_type`, `party` (the party ERPNext's own matching set); `fields` (the structured bank data of the app the site has, by field name; a field the site does not have is unknown); `reserved_by` (a draft voucher with the row as its reference, or `""`); `reserved_doctype` (its DocType, `""` when not known); `hold_note` (the note of an open assignment, `None` when the row is not on hold) |
| `OpenInvoice` | `doctype` (Sales Invoice or Purchase Invoice), `name`, `party_type`, `party`, `party_name`, `party_account`, `posting_date`, `due_date` (or `None`), `currency`, `outstanding`, `bill_no` (the supplier's number of a Purchase Invoice), `details` (what an early payment discount needs, `None` when not read: then no discount is offered) |
| `InvoiceDetails` | `grand_total`, `company_currency`, `terms` (the payment schedule), `taxes` (the tax rows), `items` (the lines), `credited` (credit notes against the invoice), `rounding_adjustment`, `cash_discount` (a discount on the whole invoice marked as cash or non-trade discount), `withholding_tax`, `cost_center` |
| `PaymentTerm` | `outstanding`, `discount_type` (`Percentage` or `Amount`), `discount`, `discount_date`, `discounted_amount` |
| `InvoiceTax` | `account`, `rate`, `deduct` (`add_deduct_tax` "Deduct" of a Purchase Invoice), `charge_type`, `category` ("Total" for a Sales Invoice) |
| `InvoiceItem` | `account` (income or expense account), `account_number`, `net` (`base_net_amount`, after a discount on the whole invoice), `taxes`: per tax row its position in `taxes`, the `rate` and the `amount` on this line, from the invoice's item-wise tax details |
| `PostedVoucher` | `doctype` (Payment Entry or Journal Entry), `name`, `posting_date`, `direction` of its line on the bank's ledger account, `amount`, `currency`, `reference_no` (`cheque_no` of a Journal Entry), `party_type`, `party`, `party_name` |
| `OwnBankAccount` | `name`, `gl_account`, `iban`, `account_number`; an account whose Bank Account No begins with `PAYPAL:` is the balance at a payment service |
| `PartyBankAccount` | `party_type`, `party`, `party_name`, `iban` of a bank account of an enabled customer or supplier |
| `Settings` | `transfer_window_days` (5), `transit_account`, `fee_account`, `sales_invoice_pattern`, `purchase_invoice_pattern`, `payment_service_ibans`, `discount_accounts` (rows of `DiscountAccount`), `taxation` (a `Taxation`), `vat_transfer_pairs` (rows of `VatTransferPair`, one account in one pair only) |
| `Taxation` | `recorded` (an app records the tax regime, ERP-Germany), `rows` (the rows ERP-Germany gives for the range of a request), `regime_on` (ERP-Germany's rule for the row of a day) and `cash_accounting` (the box of the settings, the source only without the app); `on(day)` is `agreed_consideration`, `received_consideration` or `taxation_unknown` from the row of the day, and without the app `marked_cash_accounting` when the box is ticked, else `no_tax_regime_app` |
| `VatTransferPair` | `not_due` (the account of output tax not yet due), `due` (the account of output tax due), `rate` (the tax rate of both, above 0); see [Cash accounting](reconciliation.md#cash-accounting) |
| `DiscountAccount` | `side` (`Granted to customers` or `Received from suppliers`), `tax_account` or `item_account` (the key), `discount_account`, or instead `use_item_account` (only received, keyed by a tax account); one row per side and key |

A bank row is either a deposit (direction `in`) or a withdrawal (direction `out`). Its amount is the deposit or the withdrawal; its allocated amount is the amount minus the unallocated amount.

## Amounts

Frappe delivers Currency fields as floats. A float becomes the `Decimal` of its shortest decimal representation, which is the number the desk shows: `0.1` is `Decimal("0.1")`, never `0.1000000000000000055…`. From there on, every comparison and every sum is exact, and nothing is rounded. Amounts in view models are plain decimal texts with at least two decimal places: `"1190.00"`, `"0.125"`.

## How candidates are found

All candidates are for the row's company. The texts searched are the row's description and its reference, each on its own: a number never spans the two.

**Tokens.** A text is split into runs of letters and digits; case does not matter. A number or reference is found in a text when its tokens appear in the text's tokens next to each other and in the same order. `RE-2027-0003` is found in `Invoice RE-2027-0003, thank you` and in `RE 2027 0003`, but not in `RE-2027-00031`; `4711` is not found in `47110`. A number without letters or digits is never found. There is no fuzzy comparison of any kind.

**Open invoices.** Submitted Sales Invoices for a deposit, submitted Purchase Invoices for a withdrawal, in the row's currency, with an outstanding amount above zero. The number of a Sales Invoice is its name, the number of a Purchase Invoice is the supplier's `bill_no`; a Purchase Invoice without one has no number. A number is read with its runs of whitespace as one blank (`RE  12` is `RE 12`), as the search of a bank text and **Derive from My Invoices** read it, so a derived pattern finds every number it counts. When the settings hold a pattern for the kind of invoice, a number counts only if it matches the pattern completely, letters without regard to case (the family's safe subset, matched in time linear in the text by `safe_pattern.py`, so that no pattern can stop the page), so short numbers such as `12` can be kept out of the search. An invoice dated after the bank date is a candidate only up to `ranking.LATER_INVOICE_DAYS` (31) days after it, a payment made before the invoice was written; a later one of the same amount is the next invoice of a recurring bill, not this one. An invoice dated before the bank date is a candidate whatever its age.

**Posted vouchers.** Submitted Payment Entries and Journal Entries on the ledger account of the bank account, without a clearance date, in the row's direction and currency.

**The party.** The party of a row is found through the **exact IBAN** and, as weaker evidence, through its **name** (see [Names](#names)): the row's counterparty IBAN, without spaces and in upper case, equal to the IBAN of a bank account of an enabled customer or supplier. The party ERPNext's own matching sets on the row (by name, among others) is shown, but is never a reason. When the IBAN is recorded for several parties, it is evidence for none of them: no candidate gets the reason `party_iban`, and the row gets the note `iban_of_several_parties` instead.

**Counter leg of a transfer.** When the counterparty IBAN of a row is the IBAN of another own bank account, a row of that account in the opposite direction, with the same amount, at most `transfer_window_days` days before or after, is a counter leg.

**Pair of a payment service.** A transfer between a bank account and the balance at a payment service shows on both: on the bank account with the service's IBAN, on the service account as a row with the T-code `T0300` (deposit from the bank), `T0400` or `T0403` (withdrawals to the bank) and the bank's reference in `bankbote_paypal_bank_reference_id`. The pair is the service row whose bank reference appears as whole tokens in the text of the bank row, in the opposite direction; it is searched from either side. A bank row whose counterparty IBAN is one of `payment_service_ibans` and for which no service row is found gets no transfer suggestion, but the note `counterpart_missing`. So does a service row of these T-codes with a bank reference and no bank row.

**The IBANs of a payment service are learnt, not configured.** `transfers.service_ibans` returns the counterparty IBANs (normalised) of bank rows that are paired with a service row as above: a service row of one of the three T-codes whose bank reference appears as whole tokens in a text of a bank row of the opposite direction. The reading on the site passes it the rows of the last 400 days (see [Reconciliation Workbench](reconciliation.md#what-the-workbench-reads)); the result is `payment_service_ibans`. Each text is split into tokens once and the references are looked up by their first token, so the cost grows with the number of rows, not with rows times references.

A candidate appears only with at least one reason of tiers 1 to 6 (see below). A candidate without a reason, or with only a reason of tier 7 or 8, does not appear.

**Evidence against a candidate.** Two kinds of evidence point away from an invoice, and the page shows them as sentences of the candidate:

- **The text names another document.** `ranking.number_shape` gives the form of an invoice's number token by token: each run of digits by its length, each run of letters as written, at least `MIN_NUMBER_DIGITS` (3) digits in all, so `PF41001` and `PF41207` have one form and `240117` and `240141` another. A number of several tokens also counts when its first token has the form and its other tokens differ only in their count of digits (`1612015922/08` and `1691031714/8`); those of exactly the form come first. Dates (`15.10.2027`, `2027-10-15`) and, for a form of one four-digit token, years are no numbers (`numbers_of_shape`). When a text of the row holds a number of the form of the invoice's own number, or a number that matches the pattern of the settings for its kind on its own (`numbers_of_pattern`), and the invoice's own number is not in the text, the invoice gets `other_number_named`. A text the pattern cannot search, one longer than 2,000 characters (`safe_pattern.MAX_SEARCHED`) or one that would take the matcher more steps than it allows (`safe_pattern.WORK`), names no number of the pattern; the row then gets the note `text_not_searched` (`ranking.notes`), so that the person reads the text and a missed number of another invoice is not silent; the list marks such a row with the chip "Text not searched" (`text_not_searched` of the row view), also when it stands among the rows with a strong candidate. Its own invoice number is still found in such a text, as the comparison of tokens has no such bound. The form of a party's numbers is learnt from its open invoices, which is what a supplier with a monthly bill always has: the invoice of last month carries the form of this month's number. The form is the party's: every open invoice of the party that the text does not name gives way, also one without a number or with a number of another form; and when the text names one of the party's invoices, its other numbers of that form are a customer or mandate number and speak against nothing. When no open invoice carries the named number, the row gets the note `named_number_not_open` (`ranking.number_notes`), and for money out the page offers adding the document first. A short number, a number of another form and a number that is the invoice's own are no evidence against it.
- **The IBAN or the name points to another party.** When the row's counterparty IBAN is recorded only for other parties (one or several), an invoice of a party without it gets `iban_of_other_party`. When it is recorded for no party the page offers while the invoice's party has bank accounts on record and none of them has this IBAN, the invoice gets `iban_not_of_party`; not for the IBAN of a payment service, which pays for others. The parties with bank accounts on record come from the same query as the IBANs of the rows. When the counterparty's name fits one other party best (see [Names](#names)) and the invoice's party does not have the row's IBAN, it gets `name_of_other_party`. The party's own IBAN outweighs a name.

**Strong and weak.** A candidate with a reason of tiers 1 or 2 (the row is named, a number or reference is in the text, the own account by its IBAN) is **strong**, whatever speaks against it. A candidate with the amount (tier 3) is strong only when nothing speaks against it: there is evidence of the document itself. A candidate whose only reasons are the party's IBAN, its name and a date, or whose amount meets evidence against it, is **weak**: it says only that the party may be the right one, as for a card or marketplace debit against which every invoice of the party would qualify. By the fixed ranking a weak candidate always comes after every strong one. Only a strong candidate puts a row into "Candidate found"; a row with weak candidates only is in "Nothing found", and the detail shows its weak candidates behind a count (see `shown_count` below).

## Reasons

A reason is a stable code, an English sentence template with named placeholders and the values to fill in. The page translates the template (each has a German row in `bankbote/translations/de.csv`) and then fills it in.

| Code | Tier | Template | When |
|---|---|---|---|
| `voucher_names_row` | 1 | `{voucher} names this bank transaction as its reference.` | the voucher's reference number is the name of the bank transaction |
| `invoice_number_in_text` | 2 | `Invoice number {number} is in the description or reference.` | the invoice's number is found in a text of the row |
| `reference_matches` | 2 | `The reference {reference} is the reference of {voucher}.` | the row's reference, without surrounding spaces, equals the voucher's reference number |
| `service_reference_in_text` | 2 | `The bank reference {reference} of {service_transaction} is in the description of {bank_transaction}.` | the pair of a payment service |
| `own_account_iban` | 2 | `The counterparty IBAN {iban} is the own bank account {bank_account}.` | a counter leg; the IBAN in full, in groups of four |
| `amount_equals_outstanding` | 3 | `The amount equals the outstanding amount of {amount}.` | the row's unallocated amount equals the invoice's outstanding amount |
| `amount_equals_document` | 3 | `The amount equals the amount of {document}.` | the row's unallocated amount equals the voucher's amount; for a counter leg or a service pair, the two rows' amounts are equal |
| `amount_equals_discounted` | 3 | `The amount equals the outstanding amount less the early payment discount until {date}.` | the invoice allows an early payment discount on the bank date (`discount.offer`) and the row's unallocated amount equals its outstanding amount less that discount; `{date}` is the last day of the discount |
| `amount_equals_discounted_after_period` | 3 | `The amount equals the outstanding amount less the early payment discount that ran until {date}; whether it is still granted is for you to decide.` | the bank date is after the last day of the discount, the invoice would allow it otherwise (`discount.offer` with `late=True`), and the row's unallocated amount equals its outstanding amount less that discount; the discount is taken only when the person accepts it ([After its period](reconciliation.md#after-its-period)) |
| `party_iban` | 4 | `The IBAN is a bank account of {party}.` | the party of the invoice or voucher has a bank account with the row's counterparty IBAN; `{party}` is `name (id)` |
| `name_matches` | 5 | `The counterparty's name {name} has the same words as the name of {party}: {words}.` | see [Names](#names); `{words}` are the matched words as the row writes them |
| `party_name_in_counterparty` | 5 | `The counterparty's name {name} contains every word of the name of {party}: {words}.` | |
| `counterparty_name_in_party` | 5 | `Every word of the counterparty's name {name} is in the name of {party}: {words}.` | |
| `name_with_initial` | 6 | `The counterparty's name {name} matches the name of {party} but for an initial: {words}.` | |
| `period_in_text` | 7 | `The text names {period}, the month of {invoice}.` | a text of the row names the month and year of the invoice's invoice date (else its posting date): as a date `31.10.2027`, a month `10.2027` or `10/27`, an ISO month `2027-10`, or a month name in German or English with its year (`Okt. 27`, `Sept.27`, `October 2027`); `ranking.periods` |
| `within_payment_terms` | 8 | `The bank date is on or before the due date {due_date}.` | the bank date is on or before the invoice's due date, and the invoice existed at the bank date (its invoice date, else its posting date, is on or before it) |
| `dated_after_payment` | none | `Invoice {invoice} is dated {date}, after the bank date: it did not exist when the money moved.` | an invoice dated after the bank date, within the window of 31 days; it is no evidence and says why the candidate ranks below the others |
| `within_transfer_window` | 8 | `The two dates are {days} days apart, within the window of {window} days.` | a counter leg |
| `due_closest` | 8 | `Of the open invoices of {party} with the same evidence, {invoice} fell due last before the bank date, on {due_date}.` | added by the ranking to the one invoice of a tie of one party that fell due last before the bank date, when exactly one did (see [Ranking](#ranking)) |
| `other_number_named` | against | `The text names {number}, not {own}, the number of this invoice.` | see [Evidence against a candidate](#how-candidates-are-found); `{own}` is `—` for an invoice without a number |
| `iban_of_other_party` | against | `The IBAN {iban} is a bank account of {parties}, not of {party}.` | |
| `iban_not_of_party` | against | `The IBAN {iban} is no bank account of {party}, which has other bank accounts on record.` | |
| `name_of_other_party` | against | `The counterparty's name {name} fits {other}, not {party}.` | |

A note of a row, not a reason of a candidate:

| Code | Template |
|---|---|
| `counterpart_missing` | `The counterpart of this transfer is missing: no transaction with a matching bank reference was found.` |
| `no_party` | `No customer or supplier has the IBAN {iban} or the name {name}.` |
| `party_without_open_items` | `{party} has no open {kind}.` |
| `party_only_other_direction` | `{party} has open invoices, but no open {kind}, which this bank transaction would pay.` |
| `no_open_item_of_this_amount` | `{party} has {count} open invoices, none of {amount}; the nearest are {nearest}.` |
| `amount_of_other_parties` | `Open invoices of other parties are of {amount}: {invoices}.` |
| `invoices_dated_after_window` | `Invoices of {party} dated more than {days} days after the bank date are not offered: {invoices}.` |
| `name_of_several_parties` | `The name {name} fits several parties ({parties}), so it points to none of them.` |
| `iban_of_several_parties` | `The IBAN {iban} is recorded for several parties ({parties}), so it points to none of them.` |
| `text_not_searched` | `The text of this bank transaction is too long to search for numbers in the form of the pattern of the settings (more than {limit} characters, or too much work for the matcher), so a number of another invoice in it is not noticed. Read the text yourself before you choose.` |
| `named_number_not_open` | `The text names {number}, which no open invoice of {party} carries: the document is not in the books, or it is paid.` |

## Names

A name is evidence of the party, never certainty: it ranks below the party's exact IBAN and above a date, and a candidate whose only evidence is a name is weak. A name together with an exact amount or a number in the text puts that candidate ahead of others with the same amount.

**The names of a party** are its name (Customer Name, Supplier Name) and its **Alias**, the field ERPNext has on Customer and Supplier. They are read for the parties of the open invoices and posted vouchers of a request: one query per kind of party, as the person may read them (`reading.party_names`). `ranking.NameIndex` looks them up by their words, so a row is compared only with the parties that share a word with its counterparty's name.

**The words of a name** (`ranking.name_words`): runs of letters and digits, in lower case; ä, ö, ü and ß are spelled ae, oe, ue and ss, and any other accent is dropped; punctuation and order do not count. These words are dropped, because they say nothing about who it is:

- legal forms: GmbH, mbH, UG, haftungsbeschränkt, AG, KG, KGaA, OHG, GbR, eG, eV, SE, Co, Ltd, Limited, Inc, LLC, LLP, plc, Corp, SARL, SAS, BV, NV, SRL, SpA, and the dotted forms e.K., e.Kfm., e.Kfr., e.V. and e.G.;
- forms of address and titles: Herr, Herrn, Frau, Hr, Fr, Dr, Prof, Dipl, Ing, Mr, Mrs, Ms;
- fillers: Firma, Fa, und, and.

**The stages** (`ranking.match_name`), whole words only:

| Code | When |
|---|---|
| `name_matches` | the counterparty's name and the party's name have the same words |
| `party_name_in_counterparty` | every word of the party's name is in the counterparty's name, which has more |
| `counterparty_name_in_party` | every word of the counterparty's name is in the party's name, which has more |
| `name_with_initial` | the same but for initials: each single letter on one side stands for one word on the other with that first letter |

A match needs at least one matched word of three letters or more, so "AB" alone never points to a party. The best of a party's names counts.

**Several parties.** When the counterparty's name fits several parties equally well at its best stage, it is evidence for none of them: no name reason, and the row gets the note `name_of_several_parties`. When one party fits better than the others (for example all words the same against all words of a shorter name), that one counts.

**No similarity score.** A name either has the words of the other or it has not; there is no edit distance, no partial word and no percentage. A typo therefore finds nothing rather than something wrong, and every match can be read in its reason: which words matched. The party ERPNext's own fuzzy matching sets on the row stays shown only, never a reason.

**Examples** (invented names):

| Counterparty on the row | Party | Result |
|---|---|---|
| `BEISPIELFRAU, JANA` | Jana Beispielfrau | `name_matches`, words BEISPIELFRAU, JANA |
| `Jana Beispielfrau Lohn 11/2027` | Jana Beispielfrau | `party_name_in_counterparty` |
| `Beispiel Bau` | Beispiel Bau und Sanierung GmbH | `counterparty_name_in_party` |
| `BEISPIEL BAU GMBH` | Beispiel Bau | `name_matches`: the legal form is dropped |
| `Beispiel Bau GmbH & Co. KG` | Beispiel Bau e.K. | `name_matches` |
| `MUELLER JUERGEN` | Jürgen Müller | `name_matches`: the umlauts spelled out |
| `J. Beispielfrau` | Jana Beispielfrau | `name_with_initial` |
| `K. Beispielfrau` | Jana Beispielfrau | nothing: the initial stands for another word |
| `Beispielfrauen` | Jana Beispielfrau | nothing: no partial words |
| `BEISPIEL ONLINE` | Example Customer, Alias "Beispiel Online" | `name_matches` through the alias |

**Cost.** Two queries per request for the names; in memory, each row looks up its words in the index and compares only the parties that share one.

## What nothing found looked for

A row without a strong candidate and without another note gets up to three notes that say what was looked for and not found, the most specific first (`ranking.explain`): no party by IBAN or name (`no_party`); the party found by its IBAN or name has no open invoice (`party_without_open_items`), only invoices of the other direction (`party_only_other_direction`), or none of this amount, with the three nearest amounts (`no_open_item_of_this_amount`); open invoices of other parties have the amount (`amount_of_other_parties`); invoices of the party are left out because they are dated more than 31 days after the bank date (`invoices_dated_after_window`). `{kind}` is `sales invoice` or `purchase invoice`, which the page translates as well. They use only what the search computed anyway.

## Ranking

The ranking is fixed and lexicographic. A candidate that something speaks against comes after every candidate nothing speaks against. Then, for each candidate, the tiers are checked in this order: does the candidate have a reason of this tier? A candidate with a reason of an earlier tier always comes before one without it, whatever follows:

1. a voucher names the row;
2. a number or reference in the text, or the own account by its IBAN;
3. the exact amount;
4. the IBAN of the party;
5. the name of the party, by all its words;
6. the name of the party, by all its words but an initial;
7. the month the text names;
8. the date within the payment terms or the transfer window, or the due date that breaks the tie of a recurring bill.

An invoice dated after the bank date (its invoice date, else its posting date) did not exist when the money moved: it gets no `within_payment_terms` and ranks below every candidate that existed at the payment, whatever its tiers; among themselves such candidates follow the same order. Candidates with the same tiers come in the order of how likely they are, without a score: an invoice dated after the bank date last; then by **closeness** in days to the bank date, for an invoice 0 when the bank date lies between its posting date and its due date and otherwise the days to the nearer of the two (a payment falls between invoice and due date, an early one near the invoice, a late one past the due date; either date alone predicts worse), for a voucher or another bank row the days between its date and the bank date; then by the difference between its amount and the row's unallocated amount; then by document type and name. They share their **rank**, and each is **not unique**. Ranks are numbered 1, 2, 3 without gaps.

**The tie of a recurring bill.** Several open invoices of one party with the same amount, such as a monthly fee, are told apart first by the number in the text (tier 2), then by the month the text names (tier 7), then by their due date: when exactly one of them fell due last before the bank date, the ranking adds `due_closest` to it, so it has a rank of its own. Never by its age alone. When nothing tells them apart, they share the rank and the page says "Not unique". Invoices of several parties are never told apart by their due dates.

**Unique.** A candidate is unique when no other candidate shares its rank, nothing speaks against it, and more than its amount speaks for it: a candidate with the amount and nothing of the party or of the document beyond it (no number, no IBAN, no name) is a possible candidate, never a unique one. The page says "Not unique" when the first rank is shared, and shows `closeness` with each candidate, so two candidates of the same evidence that lie far apart in time are not shown as equal. The same input always gives the same candidates in the same order.

Example: a deposit of 1,190.00 with `RE-2027-0003` in the text, from the IBAN of customer 10001, on 14 January:

| Rank | Candidate | Reasons |
|---|---|---|
| 1 | Payment Entry with the row as its reference | `voucher_names_row`, `amount_equals_document`, `party_iban` |
| 2 | RE-2027-0003, outstanding 1,190.00, due 16 January | `invoice_number_in_text`, `amount_equals_outstanding`, `party_iban`, `within_payment_terms` |
| 3 | RE-2027-0001, outstanding 595.00, due 16 January | `party_iban`, `within_payment_terms` |

## Allocation of a payment

The person selects one or several invoices of one party and their order. `allocation.allocate` gives the row's unallocated amount to the invoices in that order, each at most its outstanding amount. What is left stays with the party as unallocated credit, and the preview says so. An invoice that receives less than its outstanding amount keeps the rest open, and the preview says that too. The selection is refused, with a code, a template and the invoice, when:

| Code | Template |
|---|---|
| `no_invoice` | `Select at least one invoice.` |
| `invoice_twice` | `Invoice {invoice} is selected twice.` |
| `wrong_direction` | `Invoice {invoice} does not fit the direction of the bank transaction.` |
| `other_currency` | `Invoice {invoice} is in another currency than the bank transaction.` |
| `nothing_outstanding` | `Invoice {invoice} has no outstanding amount.` |
| `several_parties` | `One payment pays the invoices of one party; invoice {invoice} belongs to another party.` |
| `several_party_accounts` | `Invoice {invoice} is booked on another party account; pay it separately.` |
| `amount_used_up` | `The amount is used up before invoice {invoice}; deselect it.` |

Each share of an invoice can carry adjustments besides the payment (code, amount, account), which settle part of the outstanding amount without being paid. `allocate` takes them per invoice, keyed by doctype and name; an invoice with adjustments receives its outstanding amount less them, and only in full: adjustments never go with a partial payment, and adjustments that leave nothing to pay are refused.

**Early payment discount.** `discount.settle(row, invoices, settings, late)` allocates the payment like `allocate` and, when the row's unallocated amount is exactly the outstanding amounts less the discounts the invoices allow on the bank date, gives each invoice with a discount its adjustments: `early_payment_discount` on the account of the net part and `early_payment_discount_tax` on each tax account, the latter negative for a row that deducts; they add up to the discount of the invoice. It returns the allocation, the discounts with their parts per group, and the refusals of the invoices that stay partly open. `late` names the invoices whose discount the person accepts after its period; without it, an invoice whose period ended gets the refusal `discount_period_ended_offered` instead of `discount_period_ended` when taking the discounts that ended would make the amount exactly the outstanding amounts less all discounts. `discount.deduction_lines(allocation, direction=, cost_center=)` adds the adjustments of all invoices per account into the deduction lines of the Payment Entry (account, signed amount, cost centre, the invoices for the description `Early payment discount on {invoices}`). The rules, the refusals with their codes and the worked examples are in [Early payment discount](reconciliation.md#early-payment-discount).

## An index of open invoices

A list ranks every open row of the range. `ranking.InvoiceIndex` looks the open invoices up by the first token of their number, their outstanding amount, their party and whether they may allow an early payment discount, so that a row is compared only with the invoices that can be its candidates; `ranking.candidates` takes it in place of the invoices and gives the same result. For the group of a row only its strong candidates count, so a list asks the index without the party (`strong_only`) and leaves out the invoices only the party's IBAN would bring.

## The legs on the transit account

Each leg of a transfer is booked on its own bank date against the transit account, so between the two dates the transit account holds the amount. `transfers.Leg` is one line on the transit account: `voucher`, `bank_transaction` (the row its voucher names, `""` when it names none), `bank_account` (that row's bank account), `date`, `direction` (`in` for a debit, money on its way from a bank account; `out` for a credit) and `amount`. `transfers.open_legs(legs, window)` returns the legs no other leg takes out again: two legs close each other when they are of different bank accounts (a leg without a bank account pairs with any), in opposite directions, of the same amount and currency, and at most `window` days apart. The pairs nearest in time are taken first, and each leg closes at most one other; the open legs come in the order of their dates. The lines of one voucher that take each other out are no legs: a voucher cancelled under ERPNext's immutable ledger keeps its line on the transit account and adds the reversal, both uncancelled, and counts for nothing.

**By terms.** `allocation.by_terms(amount, terms)` gives what an invoice receives (its share with the discount) to the terms of its payment schedule, `terms` being (payment term, outstanding amount) in due order: each term at most its outstanding amount, the earliest first; what no term takes comes back with the term `""`, and a term that takes nothing is left out. Posting names these terms in the references of the payment.

## Rows, states and groups

**State.** Where several apply, the first of these:

| State | `state_label` | Recognised by | `actions` |
|---|---|---|---|
| `reconciled` | Fully reconciled | unallocated amount 0 | `undo` |
| `held` | Put on hold | an open assignment on the row | `release` |
| `reserved` | Reserved by draft | a draft voucher with the row as its reference | `open_draft` |
| `proposal` | Proposal of a rule | an open proposal of a rule for the row | `confirm`, `reject`, `post` |
| `partly` | Partly reconciled | allocated amount above 0 | `post`, `undo` |
| `open` | Not reconciled | none of the above | `post`, `hold`, `draft` |

**Possible duplicate.** Rows with the same `transaction_id` on the same bank account are possible duplicates, because ERPNext does not keep the field unique. A possible duplicate that is not reconciled allows only `settle_duplicate`, so neither row is reconciled before the person has settled one as a duplicate. An empty or unknown `transaction_id` is never a duplicate.

**Groups.** The list groups the rows that are not reconciled, in this order, each with its count, also when it is 0: `proposal` "Proposal of a rule" (only when a provider of proposals is installed), `candidate_found` "Candidate found", `nothing_found` "Nothing found", `partly` "Partly reconciled", `reserved` "Reserved by draft", `held` "Put on hold". An open row is in `candidate_found` when it has at least one candidate, otherwise in `nothing_found`; every other row is in the group of its state.

**Kinds of voucher without a candidate.** For a row that allows `post`: `bank_fee` "Bank fee" (only for a withdrawal; suggested for a fee row of a payment service, whose T-code ends in `-fee`), `transfer_leg` "Transfer leg", `counter_account` "Counter account", `draft` "Open as draft". A bank fee without a fee account and a transfer leg without a transit account in the settings are not available and say why: `no_fee_account` "No fee account is set in the Reconciliation Settings.", `no_transit_account` "No transit account is set in the Reconciliation Settings.".

## View models

Every view model is a dict that `json.dumps` accepts. Dates are ISO texts (`"2027-01-14"`), amounts decimal texts (`"1190.00"`). `views.KEYS` lists the keys of every view model in order, and `views.NESTED` names the keys that hold another view model; a contract test can compare the page's components against them. A view model has exactly these keys, no more and no fewer.

**fact**: a fact of the site.

| Key | Value |
|---|---|
| `known` | `false` when the site does not have the fact; the page shows "Not known" |
| `value` | the text, `""` for known and empty, `null` when not known |

**sentence**: a reason, a note or a remark.

| Key | Value |
|---|---|
| `code` | stable code, see the tables above |
| `template` | English template, translated by the page |
| `params` | object of placeholder name to text |

**group**: `code`, `label` (English source text), `count`.

**list**: `groups` (list of group), `rows` (list of row), `total` (the number of open rows that pass the filters, the search included; the counts of the groups add up to it), `selected` (the row view of the row the person has open, with its current `group`, or `null` when it is no open row of the filters any more; a plain object), `notes` (list of sentence: `too_many_rows`, `too_many_invoices`, `too_many_vouchers`, `too_many_discounts`, `proposals_incomplete`, see below).

**field**: `fieldname` (a field of the structured bank data), `label` (its English label, which the page translates), `kind` (`amount` for a plain decimal text the page formats, `text` otherwise), `value` (fact). A row lists every field of the app in the order of the app, also those the site does not have. The original amount is known and empty (`""`) when the row has no original currency: its column holds 0 where nothing was delivered.

**row**:

| Key | Value |
|---|---|
| `name`, `bank_account`, `currency` | texts |
| `date` | bank date |
| `direction` | `in` or `out` |
| `amount`, `unallocated`, `allocated` | amounts, without sign |
| `counterparty` | fact: the counterparty's name |
| `iban` | fact: the counterparty IBAN in full, in upper case and in groups of four characters (`DE60 1234 5678 0000 0000 03`, `facts.group_iban`), as a person reads and checks it |
| `description`, `reference` | facts, as the bank gave them |
| `transaction_id`, `transaction_type` | facts |
| `suggested_party_type`, `suggested_party` | facts: the party ERPNext's own matching set; shown, never a reason |
| `suggested_party_label` | fact: the name of the party with its id behind it, `"Example Supplier (70002)"`, and the id alone where the name is the id or not known (`party_names.label`); the name is read with the image of the party, in the same query for the whole page |
| `fields` | list of field |
| `state`, `state_label` | see the table of states |
| `possible_duplicate` | boolean; the page labels it "Possible duplicate" |
| `held`, `hold_note` | whether the row is on hold, and the note (`""` without) |
| `reserved_by` | the draft voucher that reserves the row, `""` without |
| `reserved_doctype` | its DocType (Journal Entry or Payment Entry), so the page can open it; `""` without a reservation and for a reservation through a field another app may add, which names no DocType |
| `payment_service` | whether the row is on the balance at a payment service |
| `service_fee` | whether it is a fee row of a payment service |
| `actions` | list of action codes, see the table of states |
| `group` | the group of the list the row is in, by its state and whether it has a strong candidate; `null` when it is reconciled |
| `has_proposal` | whether the provider of rule proposals has an open proposal for the row, also when the row is held, reserved or a possible duplicate and so in another group |
| `icon` | an icon, the reference to what the page draws beside the counterparty ([Icons](reconciliation.md#icons)) |

**candidate**:

| Key | Value |
|---|---|
| `rank` | 1, 2, 3 …; equal reasons, equal rank |
| `unique` | `false` when another candidate has the same rank, when something speaks against it, or when only its amount speaks for it; the page labels it "Not unique" |
| `kind` | `invoice`, `voucher`, `transfer_leg` or `service_pair` |
| `doctype`, `name` | the document: Sales Invoice, Purchase Invoice, Payment Entry, Journal Entry or Bank Transaction |
| `date`, `posting_date` | posting date of an invoice or voucher, bank date of a row |
| `invoice_date` | the date printed on the document where it differs from the posting date (the bill date of a Purchase Invoice), `""` without one |
| `due_date` | due date of an invoice, `""` without one |
| `opening` | whether the invoice is an opening item (its posting date is then the opening date, and `invoice_date` the original one where the document holds it) |
| `amount` | outstanding amount of an invoice (the page labels it "Outstanding amount"), amount of anything else |
| `party_type`, `party`, `party_name` | `""` where there is none |
| `party_label` | the name of the party with its id behind it, `"Example Supplier (70002)"`, and the id alone where the name is the id or not known (`party_names.label`) |
| `reasons` | list of sentence, in the order of their tiers |
| `weak` | `true` when the candidate is weak (only the party's IBAN, its name and a date, or its amount against evidence that points elsewhere) |
| `name_words` | the words of the row's counterparty name, as the row writes them, that a name reason matched, for the page to mark; `[]` without a name reason |
| `icon` | an icon for the party of the candidate: its image where it has one, else its initials ([Icons](reconciliation.md#icons)) |
| `closeness` | days between the bank date and the document, as described under [Ranking](#ranking); 0 is as close as can be; a hint for the person, no reason and no score |
| `attachments` | list of attachment for an invoice, Payment Entry or Journal Entry, empty for a bank row |
| `data` | the data of the document of the candidate (`document_data`, see [The data of a document](reconciliation.md#the-data-of-a-document)), or `null` |

**icon**: `kind` (`image`, `icon` or `initials`), `url`, `name`, `text`, `color`; see [Icons](reconciliation.md#icons).

**kind**: `code`, `label`, `available` (boolean), `suggested` (boolean), `reason` (sentence why it is not available, or `null`).

**detail**: `row` (row), `candidates` (list of candidate, ranked, strong before weak, at most 60), `shown_count` (how many of them the page shows at once: the strong ones, at most 10), `more_count` (how many candidates the row has beyond those, also beyond the 60 sent; the page shows a count it can expand), `not_unique` (the first rank among the strong candidates is shared; weak candidates never make a row "not unique"), `kinds` (list of kind, empty when the row does not allow `post`), `notes` (list of sentence, such as `counterpart_missing` and the notes of the list), `vouchers` (list of voucher: the vouchers reconciled with the row, in the order ERPNext keeps them), `group` (the group of the list the row is in, `null` when it is reconciled), `row_version` (the version of the row the detail was built from; a posting presents it again and is refused when the row has changed since), `company` (the company of the row; a page opened on the row by a link switches to it).

**preview**: the voucher the page would post.

| Key | Value |
|---|---|
| `kind` | `payment`, `bank_fee`, `transfer_leg`, `counter_account` or `assign_voucher` |
| `doctype` | Payment Entry or Journal Entry |
| `voucher_name` | the voucher to assign; `""` for a voucher still to be posted |
| `posting_date` | always the bank date; for an assignment, the posting date of the voucher, which does not change |
| `reference_no`, `reference_date` | the name of the bank transaction and the bank date; for an assignment, the voucher's reference number and the bank date |
| `remark` | sentence `remark`: `Bank reconciliation, bank transaction {bank_transaction}` |
| `party_type`, `party` | the party of a payment, `""` for a bank entry |
| `party_label` | the name of the party with its id behind it, `"Example Supplier (70002)"`, and the id alone where the name is the id or not known (`party_names.label`) |
| `lines` | list of line, debit lines first |
| `total_debit`, `total_credit`, `balanced` | sums of the lines and whether they are equal |
| `allocations` | list of allocation, in the order chosen |
| `unallocated` | what stays with the party as credit |
| `discounts` | list of discount, one per invoice settled with an early payment discount; empty without |
| `notes` | list of sentence: `unallocated_credit` (`{amount} stays with {party} as unallocated credit.`), `invoice_stays_open` (`{amount} of invoice {invoice} stays outstanding.`), or, when neither applies, `discount_settles` (`The amount settles the selected invoices with the early payment discount.`) with discounts and `selection_equals_amount` (`The selected invoices add up to the amount.`) without; then the refusals of the invoices that stay partly open (codes and templates of `discount.TEMPLATES`); then, for each discount taken after its period, `discount_after_period` (`The early payment discount of invoice {invoice} ran until {date}; it is taken because you said the other party accepts it.`); then, with discounts, `discount_tax_month` (`The tax on the early payment discount is corrected in {month} (§ 17 (1) sentence 8 UStG).`, `{month}` as `01/2027`); for a transfer leg whose other leg is named, `counter_leg`; for an assignment, `voucher_stays_open` and `row_stays_open`; for a company taxed on payments received, per invoice and rate whose output tax the payment transfers, `vat_transfer`, and then once `vat_transfer_bank_pair`; for a customer's payment of a company marked as taxed on payments received on a site without ERP-Germany, `vat_not_transferred` |
| `user_remark` | what the person adds to the remark of a booking on a counter account, `""` otherwise |
| `checks` | list of check, empty until the reading adds them |
| `preview_digest` | SHA-256 (hex) of the preview without `checks` and `preview_digest`, `""` until the reading adds it; the same voucher gives the same digest |

**line**: `account`, `debit`, `credit` (amounts, `"0.00"` on the other side), `party_type`, `party` (`""` for a line without a party), `party_label` (the name of the party with its id behind it, the id alone where the name is the id or not known).

**allocation**: `doctype`, `invoice`, `outstanding`, `allocated`, `remainder`. For an assignment, the one allocation is the voucher: `invoice` is its name, `outstanding` the amount of it still unallocated on the bank's ledger account, `allocated` what goes to the row (at most the row's unallocated amount, as ERPNext allocates it), `remainder` what stays for other rows.

**voucher**: `doctype`, `name`, `amount` (what it gives the row), `created_here` (whether the workbench created it; see [Undo](reconciliation.md#undo)), `attachments` (list of attachment, as plain objects), `data` (the data of the voucher's document, or `null`).

**attachment**: a file of a document the page shows next to the row (`views.attachments`): `name` (the File, `""` for a print), `file_name`, `url`, `mime_type` (from the file name), `size` (bytes, `null` for a print), `kind` (`original`, or `print` for the document's standard print as PDF, offered when it has no file). At most five per document, newest first. The candidate and voucher view models hold them as plain objects, not as nested view models, so a page that does not show them yet stays within its contract.

**check**: a check of a preview, which a posting repeats under a lock.

| Key | Value |
|---|---|
| `code` | `period`, `row`, `currency` or `vat_transfer` |
| `passed` | boolean |
| `sentence` | sentence of the outcome, see below |

| Check | Outcome when it passes | Outcomes when it fails |
|---|---|---|
| `period` (not for an assignment, which posts nothing) | `period_open` | `accounts_frozen`, `books_closed`, `accounting_period_closed` |
| `row` | `row_free` | `row_duplicate`, `row_held`, `row_reserved` (in this order of precedence), `row_reconciled` |
| `currency` | `currency_matches` | `foreign_currency` |
| `vat_transfer` (only for an assignment, on a bank date taxed on payments received or of unknown taxation, when the voucher settles a sales invoice with tax to transfer or a customer pays with it without an invoice) | `vat_transfer_carried` | `vat_transfer_missing`, `vat_transfer_no_pairs`, `vat_transfer_taxation_unknown`, `vat_transfer_app_too_old`, `vat_transfer_app_failed`, `vat_transfer_unmerged`, `vat_transfer_date_differs` (the voucher's posting date is not the bank date), `vat_transfer_no_bank_date` (only on confirming a rule proposal: the voucher is reconciled with no bank transaction, or with ones of different dates), `vat_transfer_refused` (the rule of the transfer refuses the case, so no voucher can pass), `vat_transfer_no_invoice`, `vat_transfer_journal_customer` and `vat_transfer_unallocated` (a customer pays without a sales invoice, or more than the sales invoices settled) |

**transit**: `account` (the transit account of the settings, `""` without one), `balances` (list of balance, by currency), `open_legs` (list of leg, see [The legs on the transit account](#the-legs-on-the-transit-account)), `notes` (`no_transit_account`, `too_many_legs`).

**balance**: `currency`, `balance` (debit minus credit; positive while money is on its way).

**leg**: `voucher`, `bank_transaction`, `bank_account`, `date`, `direction`, `amount`, `currency`.

**Notes and outcomes** (code and English template):

| Code | Template |
|---|---|
| `row_stays_open` | `{amount} of the bank transaction stays open.` |
| `voucher_stays_open` | `{amount} of {voucher} stays open for other bank transactions.` |
| `counter_leg` | `The other leg of this transfer is bank transaction {bank_transaction}.` |
| `too_many_rows` | `More than {limit} bank transactions are open in this date range; only the first {limit} are shown. Narrow the date range.` |
| `too_many_invoices` | `There are more than {limit} open invoices, so invoices may be missing among the candidates. Set an invoice pattern in the Reconciliation Settings or settle old invoices first.` |
| `too_many_vouchers` | `There are more than {limit} uncleared payments and journal entries around this date, so some may be missing among the candidates. Reconcile the older ones first.` |
| `too_many_discounts` | `More than {limit} open invoices match an amount less an early payment discount; the reason is given only for the first {limit}. Narrow the date range.` |
| `too_many_legs` | `Only the latest {limit} entries on the transit account are checked for open legs.` |
| `period_open` | `The bank date {date} is in an open period.` |
| `accounts_frozen` | `The accounts of {company} are frozen up to {date}. Ask a person who may post in frozen periods, or ask for the date to be moved.` |
| `books_closed` | `The books of {company} are closed up to {date} by a period closing voucher. Nothing can be posted on {posting_date}.` |
| `accounting_period_closed` | `The accounting period {period} is closed for {doctype}. Nothing can be posted on {posting_date}; ask an Accounts Manager.` |
| `row_free` | `The bank transaction is open for posting.` |
| `row_reconciled` | `The bank transaction is already fully reconciled. Reload the list.` |
| `row_reserved` | `Draft {voucher} reserves this bank transaction. Open the draft and submit or delete it.` |
| `row_held` | `The bank transaction is on hold. Release it before posting.` |
| `row_duplicate` | `The bank transaction may be a duplicate. Settle it as a duplicate or as not a duplicate first.` |
| `currency_matches` | `The bank transaction is in the currency of the company, {currency}.` |
| `foreign_currency` | `The bank transaction is in {currency}, the company books in {company_currency}. The workbench posts only in the currency of the company.` |
| `vat_transfer` | `{amount} of the tax of invoice {invoice} at {rate} % is due with this payment and is transferred from {not_due} to {due} (§ 13 (1) no. 1 (b) UStG).` |
| `vat_transfer_bank_pair` | `Each transfer of tax adds a debit and a credit of the same amount on {account}, which cancel out: ERPNext books the counter line of every tax row of a payment on its bank account.` |
| `vat_transfer_carried` | `{voucher} carries the transfer of the output tax of the sales invoices it settles.` |
| `vat_transfer_missing` | `{voucher} settles invoice {invoice} but does not carry the transfer of its output tax from not yet due to due, which a company taxed on payments received books with each payment. Book the payment with the workbench, or correct the voucher, before you assign it.` |
| `vat_transfer_no_pairs` | `{voucher} settles invoice {invoice}, whose output tax a company taxed on payments received transfers from not yet due to due with each payment, but the Reconciliation Settings have no VAT transfer accounts. Enter the VAT transfer accounts in the Reconciliation Settings, or let Propose VAT transfer accounts propose them, before you assign it.` |
| `vat_transfer_taxation_unknown` | `{voucher} settles invoice {invoice}, whose tax stands on an account of the VAT transfer accounts, but ERP-Germany records no tax regime of the company for {date}, so whether the voucher must transfer that tax is not known. Add the period to the Tax Regime of the company (tab Legal and Tax) before you assign it.` |
| `vat_transfer_app_too_old` | `{voucher} settles invoice {invoice}, whose tax stands on an account of the VAT transfer accounts, but the installed ERP-Germany is older than the first release that gives the tax regime of the company and the tax a payment contains. Update ERP-Germany before you assign it.` |
| `vat_transfer_app_failed` | `{voucher} settles invoice {invoice}, whose tax stands on an account of the VAT transfer accounts, but ERP-Germany could not give the tax regime of the company or the tax a payment contains. Try again, and check ERP-Germany if it happens again.` |
| `vat_not_transferred` | `The settings mark the company as taxed on payments received, but the output tax this payment contains is not transferred from not yet due to due: Bankbote transfers it only with ERP-Germany, which records the tax regime of the company and computes the tax. If the invoices book their tax as not yet due, book the transfer yourself.` |
| `vat_transfer_unmerged` | `{voucher} carries the transfer of the output tax, but ERPNext booked the counter lines of its rows on {account} as lines of their own, which the bank reconciliation adds to the payment, so the voucher would stay open for more than it moves. Tick Merge similar Account Heads in the Accounts Settings, then cancel the voucher and book it again before you assign it.` |
| `vat_transfer_date_differs` | `{voucher} carries the transfer of the output tax, but is dated {posting_date} and the bank transaction {bank_date}. The tax is due in the period in which the payment is received, and the workbench books the transfer on the bank date (§ 13 (1) no. 1 (b) UStG). Cancel the voucher and book it again on the bank date, or book the payment with the workbench, before you assign it.` |
| `vat_transfer_no_bank_date` | `{voucher} carries the transfer of the output tax, but is not reconciled with a bank transaction, or with bank transactions of different dates, so the day the payment was received, on which the transfer is booked, is not known. Book the payment with the workbench.` |
| `vat_transfer_refused` | `{voucher} settles invoice {invoice} in a case for which the workbench books no transfer of output tax, so it takes no such voucher either. The preview of a payment of the invoice says why and what to do; a payment the workbench does not book is reconciled in ERPNext's Bank Reconciliation Tool.` |

`views.shown(preview, checks)` adds the checks and the digest; `views.digest` computes the digest, `views.failed` returns the checks that did not pass. `views.duplicate_names` finds possible duplicates from (name, bank account, transaction id) as a query returns them.

**discount**: the early payment discount of one invoice of a payment (`views.KEYS["discount"]`, in this order).

| Key | Value |
|---|---|
| `invoice` | the name of the invoice |
| `amount` | the discount of the invoice, an amount text |
| `until` | the last day of the discount, ISO date |
| `after_period` | boolean: the bank date is after `until` and the person accepted the discount |
| `parts` | list of discount_part, one per group of lines with the same taxes, the higher rate first |

**discount_part**: one group of lines of an invoice (`views.KEYS["discount_part"]`, in this order).

| Key | Value |
|---|---|
| `account` | the account of the net part: the discount account of the row of the settings, or the account of the invoice line for reverse charge |
| `tax_accounts` | list of texts: the tax accounts corrected; empty without tax, two for reverse charge or an intra-community acquisition (the one that adds first) |
| `rate` | the rate in percent as an amount text, `"0.00"` without tax |
| `amount` | the part of the discount on this group |
| `net` | its net part |
| `tax` | its tax, on each of the tax accounts (corrected the other way on the one that deducts) |

A payment received debits the bank's ledger account and credits the party's account; a payment made debits the party's account and credits the bank. With an early payment discount, the party's line carries what the invoices are settled by (the payment plus the discounts) and the deduction lines book the discounts, debit for a payment received and credit for a payment made, except a tax row that deducts, which goes the other way. The transfer of output tax of a company taxed on payments received (`cash_accounting.py`) debits the account not yet due and credits the due account of each pair, one line per account with the transfers of all invoices added, and the bank's ledger account carries per row of the transfer the counter line ERPNext books for it, not netted, so that the preview is the voucher as it is read back. The refusals of the transfer are the codes and templates of `cash_accounting.TEMPLATES` ([What cash accounting refuses](reconciliation.md#what-cash-accounting-refuses)). A bank entry books the unallocated amount between the bank's ledger account and the counter account: the fee account for a bank fee, the transit account for a transfer leg, the account the person chooses for a counter account.
