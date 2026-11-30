# PayPal

This page records what the Bankbote connector knows about PayPal's Reporting API, with the place in PayPal's own documentation, and how a PayPal business account is set up as a source: [Configuration](#configuration), [Setting up in ERPNext](#setting-up-in-erpnext), [Fields](#fields-in-erpnext), [Balance check](#balance-check), [Limits and errors](#limits-and-errors-of-the-source). The rest of the page describes the client: package `paypal/`, `PayPalClient`; the source built on it is `PayPalSource`, and `PayPalDescription` builds the description of a row ([The description of a row](#the-description-of-a-row)).

> **The PayPal source has run against one real business account so far**, on 2026-11-29, with a test installation of ERPNext as its target, and never against the sandbox. In the CI it is checked against the fake server `testing/FakePayPal`, which follows PayPal's documentation, and, with it, against a running ERPNext 16. What the real account showed, only by counts and yes/no, without contents, confirmed some assumptions and refuted others; it is kept apart from PayPal's documentation under [Observed in a real account](#observed-in-a-real-account). What remains open is listed under [Not checked against a real PayPal account](#not-checked-against-a-real-paypal-account); before the source delivers the transactions of another account, go through the [checklist](#checklist-before-the-first-real-run) on a copy of the site.

## Configuration

Every business account is a merchant under `bankbote.paypal.merchants`, with a merchant id and two files for the client id and secret of its REST app; every currency that is to be delivered is an account under `bankbote.accounts` with `paypal`, `currency` and `target`. All keys and checks: [Configuration](configuration.md#paypal).

```yaml
bankbote:
  paypal:
    merchants:
      - merchant-id: AB2CDEFGH3JMN
        client-id-file: /run/secrets/paypal-a/client-id
        client-secret-file: /run/secrets/paypal-a/client-secret
  accounts:
    - paypal: AB2CDEFGH3JMN
      currency: EUR
      target: unternehmen-a
    - paypal: AB2CDEFGH3JMN
      currency: USD
      target: unternehmen-a
```

The REST app needs the scope of the transaction search. Bankbote asks for the balances in every run, whatever scopes the token names. If PayPal refuses them, Bankbote checks the merchant id against `account_number` of the transaction search instead of against the balances, does not check the balance, and knows only the currencies listed under `bankbote.accounts`; see [Scopes and the app at PayPal](#scopes-and-the-app-at-paypal).

Without `bankbote.paypal`, everything is off. `bankbote.hibiscus` may be missing when a merchant is configured. In reports, the log and the health output, the source of a merchant is named `paypal-` followed by its masked id, for example `paypal-AB…MN`; if two merchants share the mask, the later one also gets its position in the list, for example `paypal-AB…MN-3`. An account is named `PAYPAL:AB…MN:EUR` there.

## Setting up in ERPNext

1. Create a bank "PayPal" (*Bank*).
2. For each currency that is delivered, create a **separate ledger account** of type *Bank* in that currency under the company's *Bank Accounts* (*Account*, *Account Currency* = the currency). ERPNext accepts a Bank Transaction only in the currency of the ledger account of its bank account (`erpnext/accounts/doctype/bank_transaction/bank_transaction.py`, `validate_currency`, branch `version-16`); a transaction in another currency is rejected and counted as failed.
3. For each currency, a **bank account** (*Bank Account*): bank "PayPal", *Is Company Account* on, the ledger account from step 2, **no IBAN**, and in *Bank Account No* `PAYPAL:<MERCHANT-ID>:<CURRENCY>`, for example `PAYPAL:AB2CDEFGH3JMN:EUR` (24 characters; the field holds 30). Case and spaces do not matter in the comparison. Exactly one bank account of the company may carry this value; ERPNext does not check this, and otherwise Bankbote delivers nothing to this account.
4. The service user needs nothing extra: Read on Bank Account is enough for `bank_account_no` as well, because the field has no permission level of its own (`bank_account.json`). Shown by the role that `erpnextTest` creates itself.

**Mapping the counterparty:** What identifies the counterparty goes into *Bank Party Account Number* (`bank_party_account_number`): PayPal's id of the other account, otherwise the payer's email address (see [The counterparty of a row](#the-counterparty-of-a-row)). To have a party recognised exactly, give it a *Bank Account* (not a company account) with this value in *Bank Account No*; that field holds 30 characters, enough for an id (13) but not for every email address. On submit, ERPNext uses it to look for a party whose bank account carries this number, but only when "Enable Party Matching" (`enable_party_matching`) is on in the *Accounts Settings* (`bank_transaction.py`, `before_submit` and `auto_set_party`; `auto_match_party.py`). Bankbote does not switch this on and has not checked it against a real ERPNext.

**Names in the description:** If the PayPal id finds no party and "Enable Fuzzy Matching" (`enable_fuzzy_matching`) is on as well, ERPNext compares `bank_party_name` and then the whole `description` fuzzily with the names of the active customers, suppliers and employees (ERPNext source, branch `version-16`, commit `d770a3a`, `erpnext/accounts/doctype/bank_transaction/auto_match_party.py`: `AutoMatchParty.match`, `AutoMatchbyPartyNameDescription.match_party_name_desc_in_party`, `fuzzy_search_and_return_result` with the measure `token_set_ratio`, and `process_fuzzy_result` with the threshold 80; `get_parties_in_order` sets the order of the parties). The description counts as one text, not line by line: if all words of a name appear anywhere in it, the score is 100, and most of them are often enough for more than 80. In a real ERPNext 16, this set a supplier as the party of deposits from the bank (`T0300`), because their line `PayPal reference …` carried the name of the counterparty of the payment they funded; a deposit, however, is a transfer from the company's own bank account, not a payment to that supplier. That is why Bankbote names the counterparty of another record only on a row that has a counterparty itself (see [The reference](#the-description-of-a-row)), and writes items only there: the cart of a row without a counterparty, such as a deposit from the bank, is the cart of the payment it funds and appears on that payment's own row; otherwise an item whose name contains most words of a party's name would lead to that party just the same. This remains possible only through texts that PayPal gives such a row as its own, such as the subject or the note. `auto_set_party` leaves a row that already has a party unchanged (`bank_transaction.py`).

## Fields in ERPNext

Every record with status `S` or `V` that is not the release of a hold (see [Holds and their releases](#holds-and-their-releases)) becomes a **gross row** and, if PayPal names a fee other than 0, a **fee row**, each a submitted Bank Transaction:

| Bank Transaction | Gross row | Fee row |
|---|---|---|
| `date` | day of `transaction_initiation_date` in `bankbote.time-zone` | the same |
| `deposit` / `withdrawal` | `transaction_amount`, positive as an inflow, negative as an outflow | `fee_amount`: a charged fee (negative) as an outflow, a refunded one (positive) as an inflow |
| `currency` | the currency of the account; every row has it, because a merchant is split across its accounts by the currency of the amount | the same |
| `description` | everything PayPal sends about the record, one entry per line, last `PayPal <transaction_id>`; see [The description of a row](#the-description-of-a-row) | name of the event, reference, `PayPal fee <transaction_id>` |
| `reference_number` | always `transaction_id`, the id under which the record can be found at PayPal (Small Text, not shortened) | the same |
| `transaction_type` | T-code, for example `T0006` | T-code with `-fee`, for example `T0006-fee` |
| `bank_party_name` | name of the payer | empty |
| `bank_party_account_number` | what identifies the counterparty: `paypal_account_id`, otherwise `payer_info.account_id`, otherwise `payer_info.email_address`; see [The counterparty of a row](#the-counterparty-of-a-row); never in the IBAN field | empty |
| `transaction_id` | identifier of kind `p` with part `m`; see [Architecture](architecture.md#kind-p-the-transaction-identifies-itself) | identifier of kind `p` with part `f` |

As for every source, Bankbote shortens Data fields to 140 characters and `transaction_type` to its 50; the identifier depends on no shortened field. ERPNext's own field `included_fee` stays unused.

**With the Bankbote app** in the site, three fields of the [structured bank data](app.md#structured-bank-data) are added; without the app they are missing, see [Operation](operation.md#structured-bank-data):

| App field | Gross row | Fee row |
|---|---|---|
| `bankbote_transaction_code` | the T-code, as in `transaction_type`, for example `T0006` | empty |
| `bankbote_paypal_bank_reference_id` | `bank_reference_id` (line 1697), cleaned as in the description: the value the bank gives a deposit to or a withdrawal from the PayPal balance, which also appears in this form in the text of the matching row at the bank account | empty |
| `bankbote_paypal_reference_id` | `paypal_reference_id` (lines 1565–1571), cleaned, only with `paypal_reference_id_type` `TXN` (lines 1572–1599) and only when it is not the record's own `transaction_id`: the id of the record the row refers to | the same |

**The T-code as transaction code:** a bank names the kind of a transaction with its business transaction code in `bankbote_transaction_code`; for a PayPal row, the T-code stands there, so that a rule that looks at the kind of a row reads one field for banks and PayPal. A T-code has a letter and four digits (`^[a-zA-Z0-9]*$`, up to 5 characters, lines 1600–1608), a business transaction code three digits, so the two cannot be mistaken for each other. `transaction_type` keeps the T-code, and `T0006-fee` on the fee row, as before. The fee row leaves the field empty: it is not the event that the T-code names, and a rule that books payments of a T-code would otherwise book the fee as one; the fee row is recognised by `-fee` in `transaction_type`. Rows that are already in ERPNext do not get the field, see [Operation](operation.md#structured-bank-data).

The description lines `Bank reference: …` and `PayPal reference …` stay as they are. A reference of type `ODR`, `SUB` or `PAP` is not a transaction and does not fill the field. PayPal's specification does not say that `bank_reference_id` appears in the text of the row at the bank account ("The bank provides this value for an ACH transaction."); this is not checked against a real account, see below.

**Original currency and original amount stay empty.** `transaction_info` in the specification (lines 1547–1809) names, besides `transaction_amount` and `fee_amount`, only itemised amounts (tax, shipping, discount, insurance, tip, other), balances (`ending_balance`, `available_balance`) and fees of a financing (`credit_transactional_fee`, `credit_promotional_fee`); none of them is the amount of the record in another currency. A currency conversion appears as separate records (`T0200`), one in each currency; that is not an original amount of a row.

### The counterparty of a row

`PayPalCounterparty` chooses the value of `bank_party_account_number` of the gross row, so that a party's bank account in ERPNext with the same *Bank Account No* identifies the counterparty exactly:

1. **`paypal_account_id`** of `transaction_info` (line 1552): "The ID of the PayPal account of the counterparty." It names the other side of the record, whichever direction the money went, and is therefore preferred.
2. Otherwise **`payer_info.account_id`** (line 1331): "The PayPal customer account ID."
3. Otherwise, only on a record that names a payer (`payer_info.payer_name`), **`payer_info.email_address`** (line 1337, schema `email_address` lines 671–683).

Why an id first: the specification describes PayPal's account id (schema `account_id`, lines 267–276, the form of the merchant id) as "a masked version of the PayPal account number intended for use with third parties", "reversibly encrypted"; it therefore stays the same for an account across all its records, while the holder of an account can change or add email addresses. The specification gives the two ids of a transaction the same pattern but does not say in so many words that they are this payer ID; this is an assumption (see [below](#not-checked-against-a-real-paypal-account)). An email address is taken only when PayPal sends no id: it names exactly one account at a time but may change, and an id and an address cannot be confused (an id has no `@`). A record without a payer name, such as a deposit from the holder's own bank (`T0300`), has no other side; an email address there could be the holder's own and is not taken.

Strict, because the value is meant to identify: an id must match `^[a-zA-Z0-9_]{1,24}$` (the patterns of lines 1552–1557 and 1331–1336), an email address `^.+@[^"\-].+$` without white space and control characters and with at most 140 characters, the length of the field; a longer one is not shortened, because a shortened address names another. Surrounding white space is removed. An id that does not match, or that is the merchant's own id (in any case), names no counterparty, and neither the other id nor the email address takes its place: a record whose "counterparty" is the account itself, or whose id PayPal does not write as specified, is not one to be guessed. The fee row never has a counterparty.

The value is not part of the identifier: a row delivered by an earlier version is recognised and not delivered again (`PayPalSourceTest.theIdentifierOfARowIsTheSameWhetherItsCounterpartyIsAnIdAnEmailOrNone`). It keeps what it had, because Bankbote never changes an existing row; only rows delivered after the update carry the new value. To give rows already delivered the value, cancel and delete them in ERPNext and let the next run deliver them again, as far as they lie in the window (`lookback-days`, otherwise once with `backfill-from`, see [Operation](operation.md#backfill)); reconciled rows must first be released from the reconciliation, which in a production system with postings is usually not advisable.

Up to 0.7.1, `bank_party_account_number` took `paypal_account_id`, otherwise `payer_info.account_id`, as PayPal wrote it, and never the email address. On the rows that one real account delivered with it into a test installation of ERPNext, the field was empty on every row: PayPal sent neither id for these records (see [Observed in a real account](#observed-in-a-real-account)).

### The description of a row

`PayPalDescription` writes into `description` everything PayPal sends about a record, one entry per line, always in this order. At the top is what a person needs first; at the very bottom is PayPal's id:

| # | Line | from |
|---|---|---|
| 1 | name of the event and the direction of the amount, for example `Bank deposit to PayPal account (credit, money in)` | `transaction_event_code`, looked up in the [table of T-codes](#t-codes); the direction from the sign of `transaction_amount`, see [Money in or out under one code](#money-in-or-out-under-one-code) |
| 2 | subject, without a label | `transaction_subject` |
| 3 | note, without a label | `transaction_note` |
| 4 | per item `Item: <quantity> x <name> (<code>) - <description>, invoice <number>`, at most 5, then `… and n more items`; only on a row that has a counterparty itself | `cart_info.item_details[]`: `item_name`; `item_quantity` only when it is not `1`; `item_code` and `item_description` only when they differ from the name; `invoice_number` only when it differs from `invoice_id` and `paypal_invoice_id` |
| 5 | `E-mail: …` | `payer_info.email_address` |
| 6 | `Invoice: …` | `invoice_id` |
| 7 | `PayPal invoice: …` | `cart_info.paypal_invoice_id`, when it differs from `invoice_id` |
| 8 | `Custom: …` | `custom_field` |
| 9 | for each amount other than 0, `Sales tax:`, `Shipping:`, `Shipping discount:`, `Shipping tax:`, `Discount:`, `Insurance:`, `Tip:`, `Other amount:` with amount and currency, for example `Sales tax: 19.00 EUR` | `sales_tax_amount`, `shipping_amount`, `shipping_discount_amount`, `shipping_tax_amount`, `discount_amount`, `insurance_amount`, `tip_amount`, `other_amount` |
| 10 | `Payment method: …` | `payment_method_type` |
| 11 | `Instrument: <type> / <subtype>` | `instrument_type`, `instrument_sub_type` |
| 12 | `Bank reference: …` | `bank_reference_id` |
| 13 | `Address: <street>, <addition>, <postcode> <city>, <region>, <country>` | `payer_info.address`; if it contains no country, `payer_info.country_code` |
| 14 | `Ship to: <name>, <address>, method <shipping method>` | `shipping_info`, only when the name or address differs from the counterparty's, and then only what differs |
| 15 | `Store: <store>, terminal <terminal>` | `store_info` |
| 16 | `Auction: <site>, buyer <buyer>, closes <time>` | `auction_info` |
| 17 | `PayPal reference <type> <ID>`; if the record with this id is in the same reading, followed by `: <event>, <counterparty>`, the counterparty only when the row has one itself | `paypal_reference_id`, `paypal_reference_id_type`, only when it differs from `transaction_id` |
| 18 | `PayPal <transaction_id>` | always, as the last line |

The **fee row** carries only the name of the event, without a direction, the line `PayPal reference …` without the addition, and `PayPal fee <transaction_id>`, nothing personal; its own sign shows whether PayPal charged or refunded the fee.

- **Labels** are in English, like `PayPal <transaction_id>`; subject and note have none, as before. The names of the events appear as PayPal writes them.
- **Cleaned:** Every value becomes one line: control characters, format characters (Unicode `Cf`) and line or paragraph separators become spaces, runs of white space become one space, and leading and trailing white space is removed. So no value can fake a line of its own, such as a second `PayPal …`. Up to 0.5.1, a line break in a value was kept.
- **Empty and duplicate lines:** Empty lines are dropped; identical lines appear once (for example a note that equals the subject, or two identical items).
- **Limits:** A line has at most 200 characters (Unicode code points); a longer one ends after 199 with `…`. A description has at most 30 lines, one per entry of the table, so at most 6029 characters; lines are therefore never dropped because of length. ERPNext stores `description` as Small Text, in MariaDB a `text` column of 65,535 bytes (`bank_transaction.json`; Frappe `frappe/database/mariadb/database.py`, type `Small Text`, branch `version-16`).
- **Cleaned, not filtered:** A text that goes only into the description appears there as soon as it is a JSON string, whatever its characters; no pattern and no length from the specification makes it drop out, and the line limit shortens a long text. Only what Bankbote uses as a value is read strictly: amounts with currency, country codes, times, the quantity of an item and the id it looks up in the reading (see [Fields of a transaction](#fields-of-a-transaction)). No value of the description makes a record unreadable or changes whether it is delivered; a T-code that is not in the table only yields no line 1.
- **Observation:** In a real account on 2026-11-29, the values did not keep to the patterns of the specification: names and descriptions of items, recipients of shipments, addresses, subject, invoice numbers, custom field and company names contained umlauts, parentheses, slashes, asterisks, square and curly brackets, and letters outside the Latin alphabet. That is why Bankbote cleans such texts but does not filter them.
- **The reference** connects a refund, a deposit or a currency conversion with the row of the record it refers to, whose description ends with `PayPal <transaction_id>`. Bankbote writes the addition with event and counterparty only when exactly one record with this id is in the same reading (identical copies count as one, across all currencies of the merchant); otherwise only the reference appears. The counterparty of the other record appears only on a row that has a counterparty itself, that is, a payer name or a PayPal id of the counterparty; to a row without one, such as a deposit from the bank (`T0300`), a currency conversion (`T0200`) or a withdrawal to the bank, Bankbote adds only the event and no items, because ERPNext searches the description for parties (see [Names in the description](#setting-up-in-erpnext)). From 0.6.0 to 0.7.0, the counterparty appeared on every row. The lookup uses the records the run reads anyway: the reading of the window and, when a reference from PayPal calls for it, the [look-back](#holds-and-their-releases). A record that is only looked up, such as a hold, a release or a record of the look-back, does not become a row because of this; if it is missing, only the reference appears. Holds and their releases are not rows themselves and therefore have no description.
- **The instrument** appears whenever PayPal sends it, even when it is the same on every row: in a real account on 2026-11-29 it was the same pair on every record; with cards or bank debits in other accounts it can differ.
- **Not in the identifier:** None of these lines is part of the `transaction_id` (kind `p`: account key, UTC day, amount, PayPal's id, part). A row that an older version delivered is therefore recognised and not delivered again (`BankbotePayPalServiceTest.rowsThatAnEarlierVersionDeliveredWithShorterTextsAreRecognisedAndNeverChanged`, `PayPalSourceTest.theIdentifierOfARowDependsOnNoTextSoRowsDeliveredBefore051AreRecognised`). It keeps its shorter text and its `invoice_id` as `reference_number`, because Bankbote never changes an existing row. Anyone who wants the new texts cancels and deletes the old rows (for example on a test system); the next run in the window delivers them again.

Reason: In the first real setup, the rows arrived correctly but often could not be understood in ERPNext; some carried only `PayPal <transaction_id>` and the T-code, and which payment a release or a deposit concerned could not be seen without logging in to PayPal.

Examples with invented values. A payment the account made (`T0003`):

```text
Preapproved payment from a user for a recurring bill (debit, money out)
Item: 2 x Example cable - USB cable, 2 m
Item: Example adapter
E-mail: shop@example.com
Invoice: 4711-0815-42
Instrument: PayPal / PayPal Wallet
PayPal reference PAP B-1AB23456CD7890123
PayPal 1AB34567CD890123E
```

The deposit from the bank that funds this payment (`T0300`); it has no counterparty and therefore names only the event of the payment, neither its counterparty nor the items PayPal gives it:

```text
Bank deposit to PayPal account (credit, money in)
Bank reference: 1234567890123
PayPal reference TXN 1AB34567CD890123E: Preapproved payment from a user for a recurring bill
PayPal 2AB34567CD890123E
```

A refund (`T1107`) to its counterparty, whose payment began before the window and is in the look-back, and a bonus (`T0801`) for which PayPal sends nothing more:

```text
Payment refund (debit, money out)
PayPal reference TXN 3AB34567CD890123E: Express Checkout payment, Erika Example
PayPal 4AB34567CD890123E
```

```text
Debit card cash back bonus (credit, money in)
Instrument: PayPal / PayPal Wallet
PayPal 1AB34567CD890123E
```

### Money in or out under one code

PayPal's page of T-codes marks almost every code `CR`/`DR`: the same code stands for money coming in and money going out, relative to the account ("A T-code can be either credit (`CR`) or debit (`DR`), based on the direction of the payment (relative to the subject)", T-codes). `T0500` "General PayPal debit card transaction" is such a code. A purchase with the PayPal debit card arrives as `T0500` with a negative amount; money that comes back to the card can arrive as `T0500` with a positive amount and a `paypal_reference_id` of type `TXN`. Why it came back, PayPal's documents do not say; a refund by the merchant is the likely case. A refund of a checkout payment arrives under its own code, `T1107` "Payment refund", negative when the account pays the money back and positive when it receives it. In a real account, a few rows under `T0500` were money in; one followed a card purchase of almost the same amount from the same counterparty a few days earlier.

So that a bookkeeper does not read every debit card transaction as a purchase, line 1 of a gross row carries the direction of the amount PayPal reports: ` (credit, money in)` for a positive amount, ` (debit, money out)` for a negative one, nothing for an amount of 0 and nothing for a code that is not in the table, which has no line 1. The direction is what the sign says and nothing more: it does not claim a refund, a reversal or any other reason, which PayPal does not state; the reference line names the record PayPal relates the row to. The name of the event stays verbatim; the direction stands after it. The fee row has no direction. Neither the direction nor any other text is part of the identifier, so this does not deliver a row again; rows that were delivered before keep their first line without the direction, because Bankbote never changes an existing row, and get it only when they are cancelled, deleted and delivered again in the window (for example on a test system).

### Personal data in ERPNext

With `fields=all`, the source transfers more personal data of the counterparty to ERPNext than up to 0.5.1, and only there, into the one target of the account: the name (`bank_party_name`), PayPal's id of the counterparty's account or, without one, their email address (`bank_party_account_number`) and, in the description, the counterparty's email address, their address with country, the name and address of another recipient of a shipment, the buyer id of an auction, and the subject, note and items they wrote. Not read are phone numbers, `payer_status`, `address_status`, `secondary_shipping_address`, `payment_tracking_id`, `protection_eligibility`, `incentive_info` and the balances of a record. None of this appears in the log, in exceptions, in `toString()` or in the health output; `BankbotePayPalServiceTest` checks this with name, email address, addresses, items and bank reference.

### Reference and bank reconciliation in ERPNext

`reference_number` is always PayPal's `transaction_id` on both the gross row and the fee row, even when the record carries an `invoice_id`; that appears as `Invoice: …` in the description. Up to 0.5.1 it was the `invoice_id`, otherwise the `transaction_id`: for payments the account makes itself, the `invoice_id` is the other side's order or invoice number, and the row could not be found at PayPal under its reference. Nothing in Bankbote reads `reference_number`: only `transaction_id` decides whether a row exists (`ErpNextClient.existing`), see [Idempotency](architecture.md#idempotency).

What ERPNext does with `reference_number` (ERPNext source, branch `version-16`, commit `d770a3a`, `erpnext/accounts/doctype/bank_reconciliation_tool/bank_reconciliation_tool.py`):

- **Suggestions in bank reconciliation:** `check_matching` and the queries `get_pe_matching_query`, `get_je_matching_query` and `get_si_matching_query` give a voucher one more point in the rank when `reference_no` of the Payment Entry, `cheque_no` of the Journal Entry or `reference_no` of the payment of a Sales Invoice equals `reference_number`; amount and party give one more each. `get_bt_matching_query` does the same with `reference_number` of other Bank Transactions of the same bank account with the opposite sign.
- **Automatic reconciliation:** `auto_reconcile_vouchers` and `start_auto_reconcile` set `frappe.flags.auto_reconcile_vouchers`; the same queries then take only vouchers whose reference equals `reference_number`.
- **Vouchers from bank reconciliation:** `create_payment_entry_bts` writes `reference_number` into `reference_no` of the new Payment Entry, `create_journal_entry_bts` into `cheque_no`; the bulk functions (`create_bulk_payment_entry_and_reconcile`, `create_bulk_bank_entry_and_reconcile`, `create_bulk_internal_transfer`) take `reference_number`, otherwise `description`, shortened to 140 characters.
- None of these queries compares `description`; `bank_transaction.py` does not use `reference_number`.

What this changes: for a PayPal row, automatic reconciliation now finds only vouchers that carry PayPal's `transaction_id` as their reference, and no longer those that carry the invoice or order number; in manual reconciliation, a matching invoice number no longer counts towards the rank, while amount and party still do. Anyone who wants to reconcile payments automatically gives the Payment Entry PayPal's `transaction_id` as its reference; when bank reconciliation creates the Payment Entry from the row, this happens by itself. The gross row and the fee row of a record carry the same reference and therefore give each other the point in `get_bt_matching_query`, as up to 0.5.1. Against a real ERPNext, only the arrival of the fields is checked (`ErpNextPayPalIT`), not the reconciliation.

**Booking fee rows:** The fee is a transaction of its own on the same bank account. In bank reconciliation, book it against an expense account for payment fees, for example with a *Journal Entry* or a reconciliation rule; the gross row is reconciled against the invoice like any incoming payment. Gross and fee together make up what PayPal credits to the account.

**Status:** `S` and `V` are delivered, except the release of a hold. `P` is never delivered: if the record is a hold whose release is in the same reading, it counts under `holds`, otherwise under `pending`; if a record later changes to `S`, it is delivered then, once, because the identifier does not depend on the status. `D` is never delivered and is counted under `denied`. Every other status is unreadable and counts as failed.

**Refunds, chargebacks, currency conversions, withdrawals:** Every other record that changes the balance becomes a row of its own, with its sign. A withdrawal to the bank account appears here as an outflow and on the account at the bank as an inflow. The original of a full refund has the status `V` and remains a row; the refund is another row, even when the original lies before the window. A hold with status `S` and its release are both rows, because both are booked.

### Holds and their releases

The rows in ERPNext are meant to be the real movements of the account. In a real account, a payment with PayPal's debit card appeared as three records (see [Observed in a real account](#observed-in-a-real-account)): a hold for the open authorisation (`T1501`, negative, status `P`), later its release (`T1105`, positive, status `S`), and the payment itself (`T0500`, negative, status `S`). Bankbote 0.5.1 delivered the release without the hold and so booked, for every card payment, an inflow that never existed. The rule now:

1. A record with status `P` is never delivered, as before.
2. A record with status `S` or `V` whose `paypal_reference_id` of type `TXN` names a record with status `P` and whose amount cancels it exactly (same currency, opposite sign, sum 0, no fee on either of them) is the **release** of this hold and is not delivered either. A release belongs to exactly one hold; a second release of the same hold is unresolved (point 4).
3. Report, log and health count the hold under `holds` (instead of `pending`) and the release under `releases`, neither of them in `found` and never as failed. A hold without a release in the reading stays under `pending`, because it cannot be told apart from another pending record.
4. **Unresolved** (`unresolved releases`) is a record with `S` or `V` that names a record with `P` but does not cancel it exactly, or whose T-code is a release according to the page T-codes (list below) and that names no record of type `TXN`, or names one that is neither in the reading nor in the look-back. It is not delivered, also counts as unreadable (`failed`), the account is not successful, a backfill stays open, and the balance is `not checked`. That way nobody books, unnoticed, an inflow that did not exist. The messages in the log, per record with its position in the reading:

```text
the record releases a hold that is neither in the reading nor in the 29 days before it
the record releases a hold but names no transaction as its hold
the record references a pending record that it does not cancel exactly
```

5. Every other record with `S` or `V` is delivered, including a refund whose original is not in the reading.

**Look-back:** If a record with `S` or `V` names, through `TXN`, a record that is not in the reading, for example because the hold began before the window, Bankbote additionally reads, once per run and merchant, the 29 days before the start of the window (`PayPalClient.lookBack`, `LOOK_BACK`): one piece that, with the one-day margin at both ends, queries exactly 31 days, with pages of 500 and, on `RESULTSET_TOO_LARGE`, halved like every piece. The look-back serves only to resolve references; nothing from it is ever delivered or counted. It does not reach back beyond PayPal's three years; without balances, `account_number` is checked on it too; and if it fails, the reading of the merchant fails as with any error of the transaction search. Bankbote reads no further back than these 29 days: if a hold began earlier, its release is unresolved (point 4); a one-time backfill with `bankbote.backfill-from` from before the start of the hold resolves it. The look-back costs at most one more piece per run when a refund names an older original, even when it does not concern a hold.

**T-codes:** The rule in point 2 does not depend on the T-code; it has been seen only for `T1501` ("Account hold for open authorization") and `T1105` ("Reversal of general account hold"). As releases, point 4 counts the T-codes that PayPal's page T-codes describes as the release, reversal or cancellation of a hold or a reserve; apart from `T1105`, none of them has been seen in a real account: `T1105`, `T1111` (Cancellation of hold for dispute resolution, section "Chargeback"), `T2102` (General hold release), `T2104` (Reserve release, section "Reserves"), `T2106` (Payment review release), `T2108` (Payment release), `T2110` (Gift certificate redemption), `T2112` (External release), `T2115` (Release on tax hold), `T2121` (Amount released: KYC complete), `T2123` (Partner and PayPal fees were released) and `T2125` (Duty Clear fee hold release), all in section "Releases" unless stated otherwise. The corresponding holds (`T1500`–`T1503`, `T1110`, `T2101`, `T2103`, `T2105`, `T2107`, `T2109`, `T2111`, `T2113`, `T2114`, `T2120`, `T2122`, `T2124`) have not been seen either. Whether their holds carry the status `P` like `T1501` is not known: if a hold carries `S`, the hold and its release are both delivered, as before.

**Idempotency:** Neither a hold nor its release is ever delivered, so nothing is delivered twice and nothing is delivered that would later have to be taken back. A hold that has no release in one run counts there under `pending`; if the release arrives in a later run, both count under `holds` and `releases`, and nothing is delivered. The payment `T0500`, which comes later, is delivered once and recognised as existing in every further run. Runs over the same window deliver the same. If a hold with `P` later changed to `S`, which has not been observed, the hold and its release would both be delivered from then on, with a sum of 0.

**Removing rows from 0.5.1:** Bankbote never changes a row in ERPNext, not even one that 0.5.1 delivered wrongly. A release that 0.5.1 delivered therefore stays and must be removed by hand: in ERPNext, under *Bank Transaction*, filter by the bank account of the PayPal account and by *Transaction Type* (`transaction_type`) equal to `T1105`; each of these rows is an inflow (`deposit`) in the amount of a hold, and its description ends with `PayPal <transaction_id>`. Cancel (*Cancel*) and delete such a row if it is not yet reconciled; if it is already reconciled, undo the reconciliation first. Bankbote does not deliver it again afterwards, because it is now a release; if its hold lies more than 29 days before the window, it is unresolved and is not delivered either.

**One run per merchant:** Every run first checks with `GET /v1/reporting/balances` that the credentials belong to the configured merchant or, if PayPal refuses the balances, checks this against `account_number` of every answer of the transaction search; otherwise this merchant gets nothing. Bankbote then reads the transactions once per run for all currencies, from the start of the first day of the window in `bankbote.time-zone` until now, with the [look-back](#holds-and-their-releases) if needed, and distributes them by the currency of the amount. A currency with a balance or transactions but without an account in `bankbote.accounts` is listed as unmapped in the report.

## Balance check

For each currency, Bankbote computes:

```text
total_balance at the start of the period read
  + delivered records (amount and fee)
  + undelivered records with status P, holds included (amount and, if named, fee)
  + undelivered releases of holds (amount)
  = total_balance at the time of the last refresh ?
```

Every record of this currency from the reading of the window that began before the time of the last refresh counts, exactly identical copies once. The time is the earlier of `last_refresh_time` of the balances and `last_refreshed_datetime` of the search; transactions after it do not count. Denied records (`D`) do not count. A hold from before the start is already contained in `total_balance` at the start; its release in the window counts. Records of the look-back never count. The pending records and the releases count because `total_balance` moved with them in a real account (see [Observed in a real account](#observed-in-a-real-account)); PayPal describes `total_balance` as "the sum of all the other balances" and calls some holds "part of the total balance" (T-codes, `T2103` and `T2107`). The result appears per account in the report, the log and the health output as `balance`:

- `matches`: The records explain the balance, also with open and released holds.
- `differs`: They do not explain it. With `bankbote.paypal.balance-check: enforce` (the default), the run is then not successful (health `DOWN`), but keeps no backfill open and still delivers everything; with `report`, it only appears in the report.
- `not checked`: not checked, because a balance at one of the two times is missing or unreadable, because transactions were unreadable or releases unresolved, or two different ones would have the same identifier, because a time is missing, with `off`, or because PayPal refuses the balances to the app. Like every `not checked`, this leaves the run successful even with `enforce`; only `differs` makes it unsuccessful.

If PayPal refuses the balances, every account of the merchant shows `not checked`, and the source states the reason as a note in the report, the log and the health output:

```text
the balances are not checked: PayPal refuses the balances to the app (HTTP 403 NOT_AUTHORIZED), so the account_number of the transaction search identifies the account
```

Amounts appear nowhere, only the result.

**What the check can show and what it cannot:** It notices a transaction that the search did not return or that Bankbote could not read, and a misread amount. It does not notice what is missing in ERPNext although it was read: the counters show that. That `total_balance` moves with holds (`T1501`, `P`) and their releases has been observed in one account; whether it does so with other pending records too, such as a payment that is waiting for a bank (eCheck), is **not checked**. If it does not, the check differs as long as such a record is pending. Bankbote does not compare `available_balance` and `withheld_balance`; in the observed account, `withheld_balance` did not change. **If the check differs although nothing is missing in ERPNext, set `balance-check` to `report`** and report the difference in the issue tracker, without amounts.

## Limits and errors of the source

- **Window:** as for every source, `bankbote.lookback-days` (default 14) back. A record that stays pending longer than the window and then changes to `S` is no longer read and is not delivered; in that case, backfill once with `bankbote.backfill-from`.
- **Look-back:** at most 29 days before the window, and only to resolve references; a release whose hold began earlier is unresolved, see [Holds and their releases](#holds-and-their-releases).
- **Delay:** PayPal shows transactions up to three hours late; the next scheduled run fetches them.
- **Three years:** A backfill over more than three years is cut at three years; the source states this as a note in the report (`the range was cut to PayPal's history of three years and begins …`). A backfill over more than 31 days reads from PayPal in pieces; the note `read k of n pieces of the range` shows how many.
- **Rate:** PayPal publishes no limits. On HTTP 429, Bankbote waits at most `bankbote.paypal.rate-limit-wait` per call; after that, the fetch for this merchant ends for the run.
- **Without balances:** If PayPal refuses the balances, the merchant's accounts are only the currencies under `bankbote.accounts`; a currency that is missing there is noticed only through its transactions. The source then names it in a note, for example `records in GBP have no account in bankbote.accounts and are not delivered`; without a transaction in that currency, it is not noticed at all.
- **Errors:** Any error while checking the balances ends this merchant's run before any transaction is read: its accounts appear in the report with `the source paypal-AB…MN could not be read in this run`, the other merchants and the Hibiscus Server carry on, and the run is retried once and keeps a backfill open. An error while reading the transactions affects all currencies of this merchant, without asking PayPal again per currency; without balances, this includes the check of the merchant id against `account_number`. Such an error appears for every account of the merchant with the message, keeps a backfill open and does not let the run be retried, because the source itself could be read. An unreadable record counts as failed for every account of the merchant, because its currency is not known; an unresolved release only for the account of its currency; likewise, the number of records outside the window (`outsideWindow`) appears for every account of the merchant.
- **Nothing is changed:** Bankbote never changes a row that is in ERPNext, not even when PayPal later changes the record.

## Checklist before the first real run

On a **copy** of the site, with a real business account and `bankbote.paypal.balance-check: report`:

1. Look up the merchant id in PayPal's account settings and enter it; the first run must not fail with "another account". If PayPal refuses the balances (note `the balances are not checked: PayPal refuses the balances …`), `account_number` of the transaction search checks it; if the message then names an `account_number` with a different mask or length than the merchant id (13 characters), PayPal writes a different number there: nothing is delivered; please report it in the issue tracker, with mask and length only.
2. Create bank accounts and ledger accounts per currency as described above; the report must not show `has no company bank account with this account number`.
3. Do a run over a month with known transactions and check in ERPNext: per payment a gross row and a fee row with the right sign, date, amount and reference; a refund as a row of its own; nothing twice.
4. Do a second run: `delivered 0`.
5. Watch a pending transaction (for example an eCheck payment) until it is booked: it arrives exactly once.
6. Watch a payment with PayPal's debit card: first a hold appears under `pending`; after the release, both appear under `holds` and `releases`; in ERPNext only the payment (`T0500`) appears, as an outflow, never an inflow `T1105`. Delete beforehand any `T1105` rows that 0.5.1 delivered, as described under [Removing rows from 0.5.1](#holds-and-their-releases). If `unresolved releases` is above 0, read the message in the log.
7. Look at `balance` for each account. `matches` confirms the assumption about `total_balance`; `differs` without a missing transaction refutes it: then stay with `report` and report it. If PayPal refuses the balances, this always shows `not checked`; then check one month's transactions by hand against the balance at PayPal, and watch for the note `records in … have no account in bankbote.accounts`.
8. Go through the log and the health output: no names, email addresses, addresses, items, amounts or ids from PayPal, and the merchant id only masked.
9. Read some rows of each kind in ERPNext: does the [description](#the-description-of-a-row) say what the row is and which payment it refers to?


Only PayPal's documentation was read, retrieved on 2026-11-29:

| Short name | Document |
|---|---|
| **Specification** | OpenAPI document "Transaction Search" version 1.10, [developer.paypal.com/api/transaction-search/v1/schema.yaml](https://developer.paypal.com/api/transaction-search/v1/schema.yaml); line numbers refer to this file |
| **Error RESULTSET_TOO_LARGE** | [developer.paypal.com/api/transaction-search/v1/errors/resultset_too_large](https://developer.paypal.com/api/transaction-search/v1/errors/resultset_too_large) |
| **Authentication** | [developer.paypal.com/api/rest/authentication](https://developer.paypal.com/api/rest/authentication/) |
| **Get started** | [developer.paypal.com/api/rest](https://developer.paypal.com/api/rest/), section "1. Get client ID and client secret" |
| **API requests** | [developer.paypal.com/api/rest/requests](https://developer.paypal.com/api/rest/requests/) |
| **Responses** | [developer.paypal.com/api/rest/responses](https://developer.paypal.com/api/rest/responses/) |
| **Handle API responses** | [developer.paypal.com/api/handle-api-responses](https://developer.paypal.com/api/handle-api-responses) |
| **Rate limiting** | [developer.paypal.com/api/rate-limiting](https://developer.paypal.com/api/rate-limiting) and [developer.paypal.com/api/rest/reference/rate-limiting](https://developer.paypal.com/api/rest/reference/rate-limiting/) |
| **Go live** | [developer.paypal.com/api/rest/production](https://developer.paypal.com/api/rest/production/) |
| **Currency codes** | [developer.paypal.com/reference/currency-codes](https://developer.paypal.com/reference/currency-codes/) |
| **T-codes** | [developer.paypal.com/reports/reference/t-codes](https://developer.paypal.com/reports/reference/t-codes), source of the [table of T-codes](#t-codes) |

## Hosts and TLS

- Live `https://api-m.paypal.com`, sandbox `https://api-m.sandbox.paypal.com` (API requests, beginning; Go live, "Use the PayPal production host"). The specification names only the sandbox under `servers` (line 243).
- The client accepts only an address with `https` and without user, path, query or fragment; there is no `http`, not even with an option like `allow-plain-http` of the ERPNext targets, because PayPal is never in the operator's own network. It follows no redirect, checks the name in the certificate (the JDK's `HttpClient` with the given TLS context), and sends client id, secret and token only to this address.
- For PayPal, the system's certificate authorities are the right ones (`TlsContexts.system()`). `PayPalClient.isPayPalHost` recognises PayPal's two hosts. The intended rule for the configuration: an address other than these two only together with custom certificate authorities, as the tests with the fake server on `127.0.0.1` need. The rule belongs to the configuration check that comes with the integration.

## Authentication

- OAuth 2 with client credentials: `POST /v1/oauth2/token`, HTTP Basic from client id and secret, body `grant_type=client_credentials` as `application/x-www-form-urlencoded` (Authentication, "cURL" and "Postman").
- The answer carries `scope`, `access_token`, `token_type` (`Bearer`), `app_id`, `expires_in` in seconds, and `nonce` (Authentication, "Sample response"). `scope` is a list of URIs separated by spaces (ibid.). After that, the token is sent as `Authorization: Bearer <token>` (Authentication, "Step result"; API requests, "Authorization").
- "When your access token expires, call `/v1/oauth2/token` again" (Authentication, "Step result"). PayPal asks clients to store and reuse tokens instead of fetching a new one for every request (Rate limiting, "How to prepare for rate limiting": "Cache OAuth 2.0 tokens").
- Bankbote keeps one token per merchant, in memory only, and uses it until five minutes before `expires_in` runs out, as long as it carries the scope of the transaction search; Bankbote does not keep a token without that scope (see [Scopes and the app at PayPal](#scopes-and-the-app-at-paypal)). If PayPal answers with HTTP 401, Bankbote fetches a new token exactly once and repeats the request; if PayPal rejects that one too, the fetch for the merchant ends. For the transaction search, the new token must carry its scope as well; for the balances, only the next call of the transaction search checks this. HTTP 401 with `AUTHENTICATION_FAILURE` means "Missing or expired access token" (Handle API responses, table "HTTP status codes and error handling"; Specification, `error_401`, line 712).
- An answer without a readable token (no `access_token` of printable characters, `token_type` not `Bearer`, `expires_in` not a positive integer, `scope` not a text) is rejected.
- Wrong credentials: HTTP 401 with `{"error": "invalid_client", "error_description": "Client Authentication failed"}` (Responses, "Authorization errors" and its example). Authentication errors have the form `error`/`error_description`, all others `name`/`message`/`debug_id`/`details` (Responses, "Examples").

## Scopes and the app at PayPal

| Scope | for | Bankbote | Evidence |
|---|---|---|---|
| `https://uri.paypal.com/services/reporting/search/read` | `GET /v1/reporting/transactions` | required, checked in the token | Specification, line 78 and `securitySchemes` line 255 |
| `https://uri.paypal.com/services/reporting/balances/read` | `GET /v1/reporting/balances` | not checked; the answer shows whether PayPal gives the balances | Specification, line 125 and line 256 |

**Transaction search:** If its scope is missing from the field `scope` of the answer to the token request, Bankbote reads nothing from this merchant, not even the balances, and reports this; the merchant's accounts appear as not read in the report. The message names only this scope, never other scopes of the token, because the list can be anything, and not the scope of the balances, because its absence from the list says nothing (see below):

```text
the PayPal app of merchant AB…MN lacks the scope https://uri.paypal.com/services/reporting/search/read, which reading the transactions needs
```

**Balances:** The specification names the scope of the balances for `GET /v1/reporting/balances`. In a real business account, however, PayPal answered the endpoint with HTTP 200, although the `scope` of the token of a live app with "Transaction search" named only the scope of the transaction search (see [Observed in a real account](#observed-in-a-real-account)). Bankbote therefore decides not by the list but by PayPal's answer. At the start of every run, it asks for the balances once:

- **HTTP 200:** check the merchant id against `account_id`, accounts per currency with a balance, balance check as configured ([Reading balances](#reading-balances)).
- **HTTP 403 with `NOT_AUTHORIZED`:** PayPal refuses the balances. According to PayPal, this means "Authorization failed due to insufficient permissions" (Specification, `error_403`, lines 742–770, the only name of the error; for the endpoint, the answer `403`, lines 105–110), for example because "the client does not have the correct OAuth 2.0 scope" (Responses, "Authorization errors"; Handle API responses: "No permission for this action"). Bankbote then checks the merchant id against `account_number` of the transaction search ([The merchant id without balances](#the-merchant-id-without-balances)), does not check the balance (`not checked` with a note, see [Balance check](#balance-check)), and knows only the currencies under `bankbote.accounts`.
- **Everything else**, including HTTP 403 with another name or none, HTTP 5xx, no connection, an unreadable answer or a foreign `account_id`: an error of the source as before; the merchant gets nothing in this run ([Limits and errors of the source](#limits-and-errors-of-the-source)). Bankbote never turns a failure into a refusal.

**Requests per run:** With readable balances, every run asks for the balances at most three times per merchant: once without `as_of_time` to check the merchant id and, only for the balance check (not with `off`), once each for the start of the period and for the time of the last refresh, for all currencies together. After a refusal, it stays at that one request, and even that one is dropped as long as the token is valid. Bankbote remembers a refusal together with the token: as long as the same token is valid, no run asks for the balances again, and no run sends a request to a forbidden endpoint; an hourly run thus asks once per token. The next token, that is, after the renewal five minutes before `expires_in` runs out, after a restart, or after PayPal has rejected a token with HTTP 401, asks once again. If PayPal does give the balances later, for example after a change to the app, Bankbote sees this with that token at the latest. A refusal is never retried, neither in the same call nor in the retry of the run. The memory is kept per token, not per service, so that a change to the app takes effect without a restart, and not per run, so that a merchant without balances does not burden PayPal with a forbidden request every hour.

Bankbote discards a token without the scope of the transaction search immediately and does not send it to any endpoint; the next call asks PayPal for a new one. Anyone who has corrected the app at PayPal therefore needs neither to wait for the token to expire nor to restart the service: the one-time retry of the failed run, or the next run, already fetches a new token. There is no loop; within one call, Bankbote does not ask again for this reason, and per run and merchant this causes at most one token request. A token with the scope of the transaction search is used until five minutes before it expires; Bankbote never asks for an extra token because of the balances. If PayPal renews the token during the balance request (HTTP 401), Bankbote accepts the balances with the new token; if that token lacks the scope of the transaction search, the following transaction search fails with the message above. `PayPalClient.scopes()` shows the scopes of a token and likewise does not keep a token without the scope of the transaction search.

**Not known:** None of the documents read says whether PayPal itself caches tokens and, after a change to the app, keeps issuing the same token, or one with the old scopes, until the old token expires. If PayPal does this, Bankbote cannot shorten the wait; the run then keeps failing with the same message until PayPal issues a token with the scope. Nor do the documents say why PayPal answers the balances without their scope, and whether it does so for every app; that is why Bankbote relies on neither and simply asks.

Creating an app (Get started, "1. Get client ID and client secret"; Go live, "Manage REST API apps"):

1. Log in to PayPal's Developer Dashboard with the business account.
2. Choose **Apps & Credentials**, and choose the environment with the **Sandbox**/**Live** toggle.
3. Under **REST API apps**, use **Create App** to create a separate app only for Bankbote.
4. Copy the app's client id and secret; Bankbote later reads them from files.

**Not checked:** None of the documents read says in which settings of the app the feature "Transaction Search" is switched on, or which other features can be deselected there; the pages only say that the app's settings can be changed ("Modify your app settings", Go live). `PayPalClient.scopes()` shows which scopes the token of a new app carries.

**Observation, not a PayPal rule:** In a first real setup with a business account on 2026-11-29, the list of features of a live app in the Developer Dashboard offered "Transaction search" among the additional services, and nothing for balances; with "Transaction search" switched on, the token still lacked the scope of the balances, and PayPal handed out the balances anyway. PayPal's documentation does not say whether and when an ordinary app gets this scope.

The app should not be allowed anything that Bankbote does not need; Bankbote calls only the two read endpoints.

## Reading transactions

`GET /v1/reporting/transactions` (Specification, lines 19–80) with these parameters:

| Parameter | Value | Evidence |
|---|---|---|
| `start_date`, `end_date` | RFC 3339 in UTC with seconds, e.g. `2026-11-09T00:00:00Z`; required; at most 31 days apart | lines 1870–1896, "The maximum supported range is 31 days" line 1890 |
| `fields` | `all` | lines 1921–1963, default `transaction_info`; "To include all fields in the response, specify `fields=all`" lines 1927–1928 |
| `page_size` | `500`, the maximum | lines 1975–1985 |
| `page` | from `1` | lines 1986–1996, `minimum: 1` |

Bankbote does not send `balance_affecting_records_only`; the default `Y` returns only transactions that change the balance (lines 1964–1974). `transaction_currency` is left out as well: a merchant is read once per run in all currencies. Every request carries `PayPal-Enforce-ISO8601-Format: true` (lines 1798–1809), so that PayPal writes times in the format of the specification.

`fields`: Without the parameter, only `transaction_info` is returned (line 1926). Bankbote asks for `all` so that a row says as much as PayPal knows: this adds `payer_info` (lines 1326–1372), `shipping_info` (lines 1457–1479), `cart_info` (lines 476–493), `store_info` (lines 1480–1497), `auction_info` (lines 366–392) and `incentive_info` (lines 1073–1079), all parts of `transaction_detail` (lines 1514–1539). Bankbote does not read `incentive_info`. Up to 0.5.1, it asked for `transaction_info,payer_info`.

What `all` changes according to the specification: the parameter only says which parts appear in the answer (lines 1921–1963). `page_size` counts entries of `transaction_details` (lines 1975–1985: "The number of items to return"; at most 500 per page, lines 1540–1546), not their size; `RESULTSET_TOO_LARGE` speaks of "more items than the maximum limit" (lines 2061–2065) and does not mention `fields`. Nothing says that more parts reach the limit sooner; Bankbote halves as before. Every answer gets larger; Bankbote reads at most 32 MiB per answer (`PayPalClient.DEFAULT_MAX_BYTES`), and a larger one is an error of this merchant. According to the specification, `ending_balance` is empty as soon as an optional parameter like `fields` is sent (lines 22–25 and 1704–1708); this already applied up to 0.5.1, and Bankbote does not read it. In a real account on 2026-11-29, every record carried `ending_balance` and `available_balance`, with `fields=all` as with `fields=transaction_info`; Bankbote still uses neither.

The answer `search_response` (lines 1416–1456) carries `transaction_details` (1 to 500 entries per page, lines 1540–1546; the fake server leaves out the list on an empty page), `account_number`, `start_date`, `end_date`, `last_refreshed_datetime`, `page`, `total_items` and `total_pages`. Bankbote reads pages 1 to `total_pages` one after another.

### Period

- Data appears "a maximum of three hours" after the transaction (lines 26–27), and the search reaches back three years (lines 28–29). The client also returns the earliest `last_refreshed_datetime` of the answers.
- The specification does not say whether `start_date` and `end_date` filter by the start (`transaction_initiation_date`) or by the last change (`transaction_updated_date`). Bankbote therefore also queries one day before and one day after the requested period, keeps only transactions whose start lies within the period (start included, end excluded), and counts the rest as "outside".
- Bankbote splits the extended period, starting from the end, into pieces of at most 31 × 24 hours. The end is now at the latest. The start is at the earliest three years before now plus one day of margin to the limit; an older period is cut there, and the result says so (`cutAtHistory`, `readFrom`).
- Two pieces share their boundary, because it is not documented whether `end_date` includes the instant itself. A transaction exactly on the boundary can therefore arrive twice, as an identical record.
- `RESULTSET_TOO_LARGE`: "The request returned more items than the maximum limit. To reduce the result set, include additional query parameters." (Specification, `x-errors` lines 2061–2065; page "Error RESULTSET_TOO_LARGE"). Bankbote then halves the piece and reads both halves; if a piece is already one day or shorter, the fetch for the merchant ends. The result states how many pieces were read and how many there were.

### Fields of a transaction

From `transaction_info` (lines 1547–1796) and `payer_info`, Bankbote reads into `PayPalTransaction`:

| PayPal field | in Bankbote | Check |
|---|---|---|
| `transaction_id` (line 1558) | `transactionId` | required, `^[a-zA-Z0-9_]*$`, 1 to 24 characters. "A transaction ID is not unique in the reporting system" (lines 1816–1819) |
| `paypal_reference_id`, `paypal_reference_id_type` (lines 1565–1599) | `referenceId`, `referenceIdType` | text, as it comes; types according to the specification `ODR`, `TXN`, `SUB`, `PAP` |
| `transaction_event_code` (lines 1600–1608) | `eventCode` | required, up to 5 characters `^[a-zA-Z0-9]*$`; the page T-codes explains the codes |
| `transaction_initiation_date` (lines 1609–1613) | `initiated` | required, RFC 3339 |
| `transaction_updated_date` (lines 1614–1618) | `updated` | RFC 3339 or empty |
| `transaction_amount` (lines 1619–1622) | `amount` | required, amount as below |
| `fee_amount` (lines 1623–1629) | `fee` | amount as below in the currency of `transaction_amount`, or empty; "contains a value only when a transaction fee is applied" |
| `transaction_status` (lines 1658–1674) | `status` | `S`, `P`, `D`, `V`; anything else is "unknown" and is never delivered |
| `transaction_subject`, `transaction_note`, `invoice_id`, `custom_field` (lines 1675–1730) | same name | text |
| `paypal_account_id` (line 1552), otherwise `payer_info.account_id` (line 1331) | `counterpartyAccountId` | text; `PayPalCounterparty` checks it before it becomes `bank_party_account_number` |
| `payer_info.payer_name` (line 1357, schema `name` lines 1275–1314) | `payerName` | `full_name`, otherwise `alternate_full_name` (the name of a company), otherwise given, middle and surname |

For the [description](#the-description-of-a-row) only, Bankbote reads into `PayPalDetails` and `PayPalItem`. "Text" means: any JSON string, cleaned like every line, without the pattern and length from the specification; anything that is not a string is dropped. Whatever does not fit never makes the record unreadable:

| PayPal field | in Bankbote | Check |
|---|---|---|
| `payer_info.email_address` (line 1337, schema `email_address` lines 671–683) | `email` | text |
| `payer_info.country_code` (line 1360), `payer_info.address` (line 1370, schema `address` lines 322–365: `line1`, `line2`, `city`, `state`, `country_code`, `postal_code`) | `payerPlace` | text; `country_code` strictly by `^([A-Z]{2}\|C2)$` (schema `country_code`, lines 533–545) |
| `shipping_info.name`, `method`, `address` (lines 1462, 1468, 1474) | `shippingName`, `shippingMethod`, `shippingPlace` | text; address as above |
| `sales_tax_amount`, `shipping_amount`, `shipping_discount_amount`, `shipping_tax_amount`, `discount_amount`, `insurance_amount`, `tip_amount`, `other_amount` (lines 1630–1657) | `amounts` | amount as below, with its own currency; 0 is dropped; never part of `deposit` or `withdrawal` |
| `payment_method_type` (line 1756) | `paymentMethodType` | text |
| `instrument_type`, `instrument_sub_type` (lines 1767, 1779) | `instrumentType`, `instrumentSubType` | text (see [Inconsistencies](#inconsistencies-in-paypals-documentation)) |
| `bank_reference_id` (line 1697): "The bank provides this value for an ACH transaction." | `bankReferenceId` | text; in a real account, 23 of 23 values matched `^[a-zA-Z0-9_]*$` |
| `cart_info.paypal_invoice_id` (line 488) | `paypalInvoiceId` | text |
| `cart_info.item_details[]` (line 481, schema `item_detail` lines 1080–1164): `item_name` (1091), `item_quantity` (1110), `item_code` (1085), `item_description` (1097), `invoice_number` (1156) | `items` | text; an item without a name is dropped. The quantity appears before the name only when it is a number matching `^[0-9]{1,9}([.][0-9]{1,9})?$` and is not 1. Bankbote does not read the amounts of an item |
| `store_info.store_id`, `terminal_id` (lines 1485, 1491) | `storeId`, `terminalId` | text |
| `auction_info.auction_site`, `auction_buyer_id`, `auction_closing_date` (lines 371, 383, 390) | `auctionSite`, `auctionBuyerId`, `auctionClosing` | text; time strictly as below |

`paypal_reference_id` appears cleaned in the description when it is not empty and is not the record's own `transaction_id`. It is looked up in the reading only when it follows the pattern `^[a-zA-Z0-9_-]*$` with 1 to 24 characters (lines 1565–1571); any other id appears without the addition. `paypal_reference_id_type` appears only when it is one of `ODR`, `TXN`, `SUB`, `PAP` (lines 1572–1599); otherwise the id appears alone.

Bankbote does not read `ending_balance` and `available_balance` of a transaction, and nothing depends on them. According to the specification, `ending_balance` is empty as soon as an optional parameter like `fields` is sent (lines 22–25 and 1704–1708); in the observed account, every record nonetheless carried both, and from record to record they moved by exactly the record's amount (see [Observed in a real account](#observed-in-a-real-account)). They are therefore no good as a second check per record: the specification allows them to be missing, the order in which they are carried forward is not documented, and the check against `total_balance` already checks completeness per window and currency.

### T-codes

`PayPalEventCodes` holds 159 T-codes with PayPal's English description, copied verbatim from the page T-codes, retrieved on 2026-11-29 from https://developer.paypal.com/reports/reference/t-codes. The page orders the codes by categories ("Authorizations", "Chargeback", "Deposits and credits" and others), not by the two digits of the group ("a 2-digit general accounting event group"); it gives no name for a group such as `T11nn`. A code that is not in the table therefore gets no name and is delivered like any other. `PayPalEventCodesTest` checks the form of every entry and that this paragraph states the source, the date and the size of the table. To renew the table, copy the rows of the page again and change `PayPalEventCodes.RETRIEVED` and the date here. In a real account on 2026-11-29, `T0003`, `T0006`, `T0200`, `T0300`, `T0500`, `T0801`, `T1105` and `T1501` occurred; all of them are in the table.

### Values

- **Amounts** are a `money` object of `currency_code` and `value` (lines 1233–1253). `value` is text matching `^((-?[0-9]+)|(-?([0-9]+)?[.][0-9]+))$`, at most 32 characters; Bankbote reads it as a `BigDecimal` with exactly the decimal places of the currency, and rejects a value with more places instead of rounding it. The decimal places come from ISO 4217, except for the three currencies that PayPal handles without decimal places: HUF, JPY and TWD (Currency codes, table). A currency without fixed decimal places or without an ISO code is rejected.
- **Times** are `date_time` per RFC 3339 with seconds and offset (lines 614–624), for example `2026-11-20T10:15:30Z` or `2026-11-20T02:15:30-08:00`. An offset without a colon such as `+0000`, times without seconds or without an offset, and invalid days are rejected. The specification does not say which format PayPal writes without `PayPal-Enforce-ISO8601-Format: true` ("the new date time format", lines 1801–1806).
- A transaction that cannot be read this way is never delivered; it is counted as unreadable with the name of the field, never with its content.

## Reading balances

`GET /v1/reporting/balances` (lines 81–127) with an optional `as_of_time` (lines 1997–2006; without it, "the last refreshed balance"). Bankbote does not send `currency_code`. The answer `balances_response` (lines 457–475) carries `account_id` (schema `account_id`, lines 267–276: "The PayPal payer ID", `^[2-9A-HJ-NP-Z]{13}$`), `as_of_time`, `last_refresh_time` and `balances`, per currency a `balance_detail` (lines 393–421) with `currency`, `primary`, `total_balance` (required, "the sum of all the other balances"), `available_balance` and `withheld_balance`. Bankbote rejects an answer in which a balance carries a different currency than its entry, or in which two entries name the same currency.

`PayPalClient.verifiedBalancesUnlessRefused()` asks for the balances whatever scopes the token names, compares `account_id` with the configured merchant id, and fails closed on a difference, so that a swapped credentials file never delivers the PayPal of one company into the ERPNext of another. If PayPal refuses the balances with HTTP 403 `NOT_AUTHORIZED`, it returns nothing and remembers this together with the token (see [Scopes and the app at PayPal](#scopes-and-the-app-at-paypal)); `verifiedBalances()` is the same check without this exception. With balances, Bankbote does not read `account_number` of the transaction search.

### The merchant id without balances

If PayPal refuses the balances, `PayPalClient.verifiedTransactions()` checks the merchant id against `account_number` of the answer `search_response` of the transaction search ("The merchant account number", text of 1 to 255 characters matching `^[a-zA-Z0-9]*$`, Specification, lines 1423–1428). The rule:

- Every answer of the whole period counts: every page of every piece, including every half of a piece after `RESULTSET_TOO_LARGE`, and an answer without transactions.
- `account_number` of every answer must be exactly equal to the configured merchant id, like `account_id` of the balances; all answers must name the same one.
- Only when the whole period has been read and checked does the client hand out the transactions; before that, no transaction of the merchant reaches the delivery. If the check fails, Bankbote delivers no transaction of this merchant, in any currency.
- A value that does not follow the specification is an unreadable answer (`answered with an account_number that is not as specified`).

The messages:

```text
PayPal for merchant AB…MN named no account_number in the transaction search, and without the balances nothing else identifies the account
PayPal for merchant AB…MN answered the transaction search for another account than the configured merchant (account_number CD…MN, 13 characters); the client id and secret belong to another PayPal account, or PayPal writes another number than the merchant id there
PayPal for merchant AB…MN named 2 different account numbers in the transaction search of one range
```

The first one also appears when no answer was read at all. The second shows only the first and last two characters of the value (as with the merchant id; below four characters only `…`) and its length, never the whole value: this shows whether PayPal writes a different kind of number there. If a window begins only now, the source reads nothing and checks nothing; then nothing is delivered either.

## Errors and limits

| Answer | Bankbote |
|---|---|
| HTTP 401 | a new token once, then error "authentication" |
| HTTP 403 `NOT_AUTHORIZED` | in the balance check at the start of a run: PayPal refuses the balances; continue through the transaction search (see [Scopes and the app at PayPal](#scopes-and-the-app-at-paypal)); otherwise error "not authorised": the app lacks a scope or a feature, or the account does not allow it (Responses, "Authorization errors") |
| HTTP 403 with another name or none | error "refused"; PayPal documents only `NOT_AUTHORIZED` for 403 |
| HTTP 4xx with `RESULTSET_TOO_LARGE` as `name` or as `issue` of an entry in `details` | halve the piece, see above |
| other HTTP 4xx, for example 400 `INVALID_REQUEST` (Specification `error_400`, line 683) | error "refused" |
| HTTP 429 `RATE_LIMIT_REACHED` (Responses, HTTP 4XX status codes) | wait, see below |
| HTTP 3xx | error; Bankbote follows no redirect |
| HTTP 5xx, no connection, timeout | error "unavailable" |

Every error ends only the fetch for this merchant. The message names the merchant masked (`AB…MN`), the HTTP status, the name of the error and the `debug_id`, never the content of an answer, an amount, an id of a transaction or credentials.

**Limits of the query:** 31 days per request, 500 transactions per page, data up to three hours late, three years of history (all with evidence above). PayPal does not publish **rate limits**: "PayPal doesn't publish exact rate limits" (Rate limiting, note); when they are exceeded, HTTP 429 is returned. PayPal recommends reusing tokens, not polling where webhooks are available, and retrying with increasing intervals (Rate limiting, "What to do if you hit a rate limit"). Bankbote sends requests one after another, never in parallel, and on HTTP 429 waits for the time from `Retry-After` (seconds or an HTTP date, at least one second), up to a total time per call that the caller sets; after that, or without a readable `Retry-After`, the fetch for the merchant ends. PayPal mentions `Retry-After` only in the sample code of the page Rate limiting ("Extract retry-after header if available").

## The fake server

`connector/src/test/java/com/encircle360/oss/bankbote/testing/FakePayPal.java` answers token, transactions and balances over HTTPS with its own certificate for `127.0.0.1`, with the field names and nesting of the specification; its comment names the document and section for each answer. It rejects what PayPal documents as rejected: a period over 31 days, `page_size` outside 1 to 500, `page` below 1, times outside RFC 3339, a start more than three years ago, a missing, unknown or expired token, a token without the scope of the endpoint (HTTP 403 `NOT_AUTHORIZED`), another grant type, and wrong credentials. With `balancesWithoutScope()`, it answers the balances even to a token without their scope, like the observed real account. The `account_number` of its search answers is the `account_id` of its balances or, on request, a different value or none, per answer. It replays: hold and release as observed (`hold`, `release`: `T1501` with `P`, `T1105` with `S` and a reference), pages, `RESULTSET_TOO_LARGE` above a number of transactions per period, HTTP 429 with and without `Retry-After`, an expired token, transactions that shift between two pages, a status change between two fetches, a foreign `account_id`, missing scopes, several currencies, fees with both signs, filtering by start or by last change, and the three-year limit. It is checked against the specification by hand, without a validator.

## Inconsistencies in PayPal's documentation

- The specification names `/api/oauth-proxy` as `tokenUrl` (line 253); the page Authentication and all examples name `/v1/oauth2/token`. Bankbote uses `/v1/oauth2/token`.
- The parameter `page` is called a "zero-relative start index", but has `minimum: 1` and the example `page=1` for the first entries (lines 1986–1996); in the answer, `page` is called "A zero-relative index of transactions", with `minimum: 0` (lines 1438–1442). Bankbote starts at 1.
- The page Rate limiting guidelines says "429 Unprocessable Entity", the page Responses "429 Too Many Requests".
- `RESULTSET_TOO_LARGE` advises additional parameters, not explicitly a shorter period; which HTTP status goes with it is stated nowhere.
- `instrument_type` has the pattern `^[a-zA-Z0-9-]*$`, but the description says "The pattern is not provided because the value is defined by an external party" and gives examples with spaces, such as "Credit Card" (lines 1767–1778).
- The texts of items, shipping, store, auction, subject, note and invoice number have the pattern `^[a-zA-Z0-9_'\-., ":;\!?]*$`, which allows no umlauts, parentheses or slashes, and no letters outside ASCII. A real account wrote all of these on 2026-11-29; Bankbote therefore shows such texts and checks no pattern for them.
- The pattern of `date_time` allows `T`, `t` or a comma as the separator (`[T,t]`, line 624); RFC 3339 knows only `T` and `t`. Bankbote accepts only these two.
- For `ending_balance`, the specification states that it is empty with optional parameters (lines 22–25, 1706–1708); for `available_balance`, it does not.
- The specification names the scope of the balances for `GET /v1/reporting/balances` (lines 123–125); in a real account, PayPal answered the endpoint for a token without this scope (see [Observed in a real account](#observed-in-a-real-account)).

## Observed in a real account

A read-only look at the answers of the Reporting API for a real business account on 2026-11-29, over 93 days, only counts and yes/no, no contents. These are observations in one account on one day, not PayPal rules; where they differ from PayPal's documentation, Bankbote follows what the answers showed, and stays closed where they showed nothing:

- The token of a live app with the feature "Transaction search" named in `scope` the scope of the transaction search and not that of the balances. `GET /v1/reporting/balances` nonetheless answered with HTTP 200, with and without `as_of_time`, with `account_id`, `as_of_time`, `last_refresh_time` and `balances[]` (`currency`, `primary`, `total_balance`, `available_balance`, `withheld_balance`). `account_id` was the configured merchant id; `as_of_time` returned the requested time. This is why Bankbote asks for the balances without looking at `scope` (`PayPalClientTest.theBalancesAreAskedForWhateverTheScopeOfTheTokenSaysAsObservedInOneRealAccount`).
- `account_number` of every answer of the transaction search was the merchant id.
- The account held balances in several currencies.
- Every record carried `ending_balance` and `available_balance`, with `fields=all` as with `fields=transaction_info`, although the specification says that `ending_balance` is empty with an optional parameter.
- The only T-codes that occurred were `T0003`, `T0006`, `T0200`, `T0300`, `T0500`, `T0801` and `T1105`, all with status `S`, and `T1501` ("Account hold for open authorization"), each with status `P`. No record carried `fee_amount`; every `transaction_id` occurred once.
- Ordered by `transaction_initiation_date`, and likewise by `transaction_updated_date`, `ending_balance` and `available_balance` of every record differed from those of the previous record by exactly its `transaction_amount`, also for the holds with `P` and their releases.
- Every release `T1105` named, with `paypal_reference_id` (type `TXN`), a hold `T1501` of the same reading; the amounts cancelled each other exactly, and the hold kept the status `P`. One hold had no release yet. A payment with the debit card thus appeared as `T1501` (negative, `P`), later `T1105` (positive, `S`) and `T0500` (negative, `S`). The rule under [Holds and their releases](#holds-and-their-releases) is based on this (`PayPalSourceTest.aReleasedHoldIsAssumedToReferenceItsHoldAndCancelItSoNeitherIsDelivered`).
- Texts did not keep to the patterns of the specification: names and descriptions of items, recipients of shipments, addresses, subject, invoice numbers, custom field and company names contained umlauts, parentheses, slashes, asterisks, square and curly brackets, and letters outside the Latin alphabet; `bank_reference_id` matched its pattern in every case. This is why Bankbote cleans the texts of the description but does not filter them (`PayPalDescriptionTest.textsOutsideTheSpecificationsPatternAreShownAndOnlyStructuralValuesAreStrict`).
- `paypal_reference_id` of a deposit `T0300` or a currency conversion `T0200` named the payment it funded or converted, in the same reading; the account's payments (`T0003`, `T0006`) named records outside the reading.
- The change in `total_balance` and in `available_balance` between two times 30 days apart was equal to the sum of **all** records with `S` or `P` begun in between, and to none of the other sums (only `S`; `S` without `T1105`; `S` and `P` without holds and releases; `S` and the open holds). `withheld_balance` did not change. The formula of the [balance check](#balance-check) is based on this (`PayPalSourceTest.theBalanceCountsDeliveredRowsPendingRecordsAndReleasesAsPayPalsTotalBalanceWasObservedTo`).
- On the rows of this account that Bankbote up to 0.7.1 delivered into a test installation of ERPNext, `bank_party_account_number` was empty on every row, although Bankbote filled it from `paypal_account_id` or `payer_info.account_id` whenever PayPal sent one: the records carried neither id. Bankbote therefore takes the payer's email address when there is no id ([The counterparty of a row](#the-counterparty-of-a-row)).
- A run of Bankbote over this account into a test installation of ERPNext delivered every record of its window with status `S` that is no release as one submitted Bank Transaction, delivered neither the holds nor their releases, counted one record as pending, delivered nothing in a second run, and reported for the account `balance matches`.

## Not checked against a real PayPal account

- `bank_reference_id` of a deposit or a withdrawal appears in the text of the matching row at the bank account in such a way that the two can be found through the field `bankbote_paypal_bank_reference_id`; PayPal's documentation says nothing about this (`PayPalSourceTest.aRowCarriesThePayPalBankReferenceAndTheTransactionItRelatesToInFieldsOfTheirOwn`).

Each of these assumptions has a test whose name states it (`PayPalClientTest`, and for the source `PayPalSourceTest`):

- A transaction that changes from `P` to `S` keeps `transaction_id` and `transaction_initiation_date`.
- A refund, a chargeback, a claim and every part of a currency conversion is a transaction of its own; the original of a full refund becomes `V` and was a real movement.
- A release names its hold with `paypal_reference_id` of type `TXN` and cancels its amount exactly; observed only for `T1501` and `T1105`, not for the other holds and releases of the page T-codes (`PayPalSourceTest.aReleasedHoldIsAssumedToReferenceItsHoldAndCancelItSoNeitherIsDelivered`). A hold begins at most 29 days before the window; otherwise its release is unresolved.
- A charged fee is negative in `fee_amount` and in the currency of the transaction; a refunded fee is positive.
- `account_id` of the balances is the merchant id (payer ID) that PayPal shows in the account settings; in a real account it was (see above), but this is not shown for every account.
- `account_number` of the transaction search is the same merchant id and appears in every answer (`PayPalClientTest.theAccountNumberOfTheSearchIsAssumedToBeTheMerchantIdOfTheAccountSettings`); in a real account it was (see above). Without balances, the check of the credentials depends on it; if PayPal writes a different number there, the merchant delivers nothing.
- If PayPal refuses the balances, it answers with HTTP 403 `NOT_AUTHORIZED`, as the specification states for missing permissions; Bankbote has never seen a refusal. If it comes in another form, it is an error of the source and the merchant gets nothing (`PayPalClientTest.onlyTheDocumentedRefusalCountsAsRefusedAndEveryOtherFailureOfTheBalancesStaysOne`).
- It is unknown by which date `start_date` and `end_date` filter; Bankbote queries one extra day at both ends, filters by the start itself and counts the rest.
- It is unknown whether the sum of the transactions matches `total_balance` or `available_balance`; the [balance check](#balance-check) compares with `total_balance`.
- Which fields of the [description](#the-description-of-a-row) PayPal fills for which kind of record is known only for the kinds that a real account showed on 2026-11-29, and only by form and count, not by content; the same account showed that texts do not keep to the patterns of the specification (see [The description of a row](#the-description-of-a-row)). It is unknown whether the amounts of tax, shipping and discount carry the sign of the gross amount. None of this changes what is delivered (`PayPalDescriptionTest`, `PayPalSourceTest`).
- `paypal_account_id` and `payer_info.account_id` stay the same for the same counterparty across its records, like the payer ID of schema `account_id` (`PayPalSourceTest.theCounterpartyIsPayPalsIdOfTheOtherAccountOtherwiseThePayerIdOtherwiseThePayersEmail`). Which records carry an id at all is open: the records of the one real account carried none.
- The email address in `payer_info` of a record that names a payer is the counterparty's; on a record without a payer name, it is not taken (`PayPalSourceTest.theEmailOfThePayerIsAssumedToBelongToTheCounterpartyOnlyOnARowThatNamesAPayer`).
- An id that is the merchant's own names the account itself, not a counterparty (`PayPalSourceTest.aPayPalIdThatIsTheMerchantsOwnIsAssumedToNameTheAccountItselfAndNamesNoCounterparty`).
- `paypal_reference_id` of a deposit (`T0300`), a currency conversion (`T0200`) or a release (`T1105`) points to the record that it funds, converts or releases; this was so in a real account on 2026-11-29, but PayPal's documentation does not state it as a rule (`PayPalSourceTest.aBankDepositNamesItsBankReferenceAndThePaymentOfTheSameReadingItFunds`; for holds and releases, see above).

In addition, the source assumes:

- `GET /v1/reporting/balances` with `as_of_time` gives the balance at that time, and every transaction that began before it is contained in it; otherwise the balance check differs (`PayPalSourceTest.theBalanceCheckComparesWithTheTotalBalanceAndMatchesWhenRowsAndPendingRecordsExplainIt`).
- Every pending record is contained in `total_balance`, as the holds `T1501` were; for other pending records, such as a payment that is waiting for a bank, this has not been observed (`PayPalSourceTest.theBalanceDiffersWhenPayPalLeavesPendingRecordsOutOfTheTotalBalance`). A denied record is not contained.
- Every transaction carries a currency that belongs to exactly one account of the merchant; gross and fee are in the same currency (otherwise the client rejects the transaction).
- The merchant id in the configuration is the same one that PayPal writes as `account_id` of the balances (`PayPalSourceTest.theAccountIdOfTheBalancesIsTheMerchantIdAndAnotherFailsTheMerchantClosed`).

In addition, the client assumes:

- With `PayPal-Enforce-ISO8601-Format: true`, PayPal writes every time as RFC 3339 with a colon in the offset; otherwise all transactions would be unreadable and would not be delivered.
- 31 days means 31 × 24 hours between `start_date` and `end_date`; a period of exactly 31 days is accepted.
- The three-year limit applies from now, counted in UTC; one day of margin absorbs differences.
- `RESULTSET_TOO_LARGE` comes as HTTP 4xx with the name in `name` or in `details[].issue`.
- `total_pages` counts the pages for the requested `page_size`, and `page` starts at 1.
- HTTP 429 carries `Retry-After`.
- A token carries the scope of the transaction search when the app has the feature "Transaction search". In the first real setup, it did not carry the scope of the balances even then, and PayPal gave the balances anyway (see [Observed in a real account](#observed-in-a-real-account)); Bankbote therefore asks for them regardless of `scope`.
