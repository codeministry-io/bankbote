# The Reconciliation Workbench

The Frappe app `bankbote` brings a desk page on which a person works through the bank transactions of a company that are not reconciled yet: for each transaction the candidates with the reasons why they fit, the voucher as a preview with debit and credit, posting and reconciling in one step, and undoing by cancelling. The page is called **Reconciliation Workbench** (*Bankabgleich* in the German user interface). It posts only through ERPNext's own functions and always as the person who is logged in.

How the candidates are found and ranked, and what the page will render, is in [Reconciliation: candidates, reasons and view models](reconciliation-matching.md).

The page renders what the server sends and decides nothing itself: which group a transaction is in, its state, what may be done with it, the candidates and their order, and the voucher with its lines all come from the server's view models ([Reconciliation: candidates, reasons and view models](reconciliation-matching.md#view-models)). How a person works with it is in [Working with the page](#working-with-the-page).

## What it is not

- **No automation of bookings.** No rules, no scheduled posting. It posts only when a person confirms. The only background job is the one that caches brand logos, and it does nothing unless an operator switched a [logo provider](#logos-from-an-outside-service) on.
- **No import.** The bank transactions come from the Bankbote Connector or from ERPNext's own import.
- **No replacement for ERPNext's Payment Reconciliation**, which matches payments and invoices without a bank transaction.
- **No tax logic, apart from the tax correction of an [early payment discount](#early-payment-discount) and, for a company taxed on payments received, the transfer of the output tax a payment contains ([Cash accounting](#cash-accounting)).** Both are lines of the voucher a person confirms. An expense with input tax is entered in ERPNext as a paid purchase invoice and reconciled afterwards as an existing voucher.

## Opening it

In the sidebar *Bankbote* (the Bankbote entry in the ERPNext dock), or on the workspace *Bankbote*: **Reconciliation Workbench**. The address is `/app/reconciliation-workbench`. The page is open to the roles Accounts User and Accounts Manager.

The header offers:

| Field | What it holds |
|---|---|
| Company | the companies whose [settings](#settings) are enabled and that the person may use under their User Permissions on Company; the person's default company is selected when it is among them |
| Bank Account | "All bank accounts" or one company bank account of that company that is not disabled, with its name and the IBAN in full in groups of four, such as `DE33 1234 5678 0000 0001 01` |
| Date range | the first and the last bank date; at the start, the first day of the last month to today |
| Search | text, party or amount |

Below the header are the three panes: the bank transactions that are not reconciled, the selected transaction with its candidates, and the preview of the voucher. From a window width of 1,280 pixels they stand side by side; below that they are stacked.

**No company set up yet:** the page says so instead of showing empty panes. An Accounts Manager gets a button that opens new [settings](#settings); everyone else is asked to turn to an Accounts Manager.

## Working with the page

The header holds the company, the bank account ("All bank accounts" or one, with the icon of the account beside it), the first and last bank date and the search, all as fields of the desk that name themselves, as in the desk's lists, without a label above them (the name is the placeholder and the tooltip), so that the filters and the transit account stand in one row in a window of 1,280 pixels; changing one loads the list again. The page remembers the company, bank account and dates per person in the browser and offers them again the next time, as long as the company is still offered; without the browser's storage it starts with the default company and the last month. The row wraps only in a narrower window. At its end it shows the balance of the transit account per currency and the number of open transfer legs (a voucher cancelled under ERPNext's immutable ledger is none), and, in a row of its own only when there is one, a notice when the provider of rule proposals cannot be used or failed during the request (then the group "Proposal of a rule" counts 0 and the rows can be posted by hand), and the notes of the transit account. Balance and legs are read again after every posting, undo, hold, release, settling of a duplicate and bulk confirm.

**The list** on the left shows the bank transactions that are not reconciled, in groups, each with its count, also when it is 0. One group is open at a time; a click on another group opens it. Every row is the same two lines beside the tile of its [icon](#icons), so the list is calm to read down: the counterparty and, at the right, the amount with its direction (+ received, − paid) and its colour; below them the bank date, the text and at the end what the row says about its state. A counterparty or a text longer than its line is cut with an ellipsis, and the whole counterparty is in its tooltip; an unknown counterparty reads "Not known". The list shows 50 rows at a time, and "Show the next 50" or moving past the last row with the keyboard loads the next ones.

| Group | What is in it |
|---|---|
| Proposal of a rule | rows for which the provider of rule proposals has an open proposal; only when one is installed |
| Candidate found | open rows with at least one candidate |
| Nothing found | open rows without a candidate |
| Partly reconciled | rows of which a part is reconciled |
| Reserved by draft | rows that a draft voucher names as its reference |
| Put on hold | rows with an open assignment and its note |

The symbols: ● proposal, ◐ partly reconciled, ✎ reserved, ⏸ on hold, ⚠ possible duplicate.

**The middle** shows the whole transaction: bank date, amount, counterparty, state, description, reference, IBAN (in full, in groups of four), bank account, for a partly reconciled row what is reconciled and what is open, the party ERPNext's own matching suggested (shown, never a reason), by its name with its id behind it (a party is shown so wherever there is room; in the line of a candidate its name stands alone, with the name and the id as the tooltip and for a screen reader), the note of a row on hold, the draft that reserves it, the vouchers already reconciled with it (amount, and whether the workbench created them), and under "Bank data" the transaction ID, the transaction type and every field of the structured bank data. A fact the site does not have reads "Not known", a fact the site has without a value "Not given". Below come the notes of the server, such as a missing counterpart of a transfer, the actions the row allows, the proposal of a rule, and the candidates with their rank and their reasons as sentences; "Not unique" marks candidates that share their rank, and a candidate that only its amount speaks for. A candidate shows what speaks against it as a sentence: the text names another invoice number, or the IBAN or the name belongs to another party; such a candidate never stands first among the strong ones. When the text names a number of a supplier's form that no open invoice carries, the transaction says so, and for money out **Add Document…** is the first button: the document is missing in the books, and capturing it comes before any older invoice of the same amount. Invoices of one party can be chosen together; the page shows the sum of the chosen invoices beside the amount, and the preview shows what each invoice receives and what is left. Below the candidates are the kinds of voucher that need no candidate: Bank fee, Transfer leg, Counter account (with a field for an account of the company and an optional remark; a tax account only when no tax template of the company uses it, such as the account of a payment of VAT or wage tax to the tax office) and Open as draft; a kind that the settings do not allow says why.

**At a glance.** The head of the transaction is the tile of its icon beside the counterparty's name and, at the right, the amount, large, with sign and colour; the one line below holds the direction in words ("Money in", "Money out"), the bank date, the state, the bank transaction as a link and **Copy row**. IBANs are shown in full, in blocks of four. In the description and reference the numbers the candidate in view was found by are marked, and the IBAN when it is the IBAN of the candidate's party. Each candidate is the same two lines. The first holds its number key, the document as a link, the button that shows its document, the icon and the name of the party (its number in the tooltip and behind its link) and, at the right, the amount. The second holds the marks of its evidence in a fixed order (number in the text, exact amount, IBAN of the party, term, name; a legend opens from "Evidence" in the heading of the candidates), lit with a tick and bold when the server gave such a reason, with a tilde and a dashed border when only weaker evidence lit it (a name that matches but for an initial), and pale and dashed otherwise, then its dates (the first without its label, which the tooltip gives, and the date it is due), a warning ("Dated after the payment", or "Not unique" for a tie below the first rank, since the heading of the candidates already says it for the first), cut down to its sign before it adds a line, and then, each whole or not at all as the width allows, its distance in days to the bank date, "E-invoice" and the kind of document. The evidence and the dates are never cut. The name of the counterparty in the head marks the words the server says matched for the candidate in view; the full sentences show for the candidate chosen or pointed at, and all of them in the marks' tooltip. Candidates of the first rank that the server does not call weak stand out; weak ones are paler; the server decides how many show at once, and "More" shows the rest. Once a candidate is chosen, only the chosen ones stay in the list, so the preview and its button stand right below them without scrolling past the others; "Show all candidates" in place of "More" brings every candidate back with the choice kept. A candidate keeps its number, and its key, from its place in the whole list. When invoices are chosen, the amount of the transaction, the sum of the chosen invoices and the difference stand side by side, green when they meet. The bank data format amounts as amounts.

**One height for every row.** Moving through the list, the page does not jump: the head never wraps, and the facts below it take the same room for every row of the same kind. The labels stand in a narrow column ("Suggested party" for the party ERPNext's own matching suggested; its tooltip says that it is shown only and never a reason). The reference, the IBAN and the bank account stay on one line each; the description shows its first two lines and takes the room of two also when it is shorter, and **more** shows the rest (**less** returns). The highlighting works in both states; when a marked fragment is in the part that is not shown, the control says so ("more (match)") in the colour of the marks. Every row starts with the description closed and "Bank data" closed. Adding a document and setting the row aside share one row, and a file is still taken anywhere on the open transaction. So the candidates start at the same height for every row of the same kind; a partly reconciled, held or reserved row and a row with notes add their own lines. What does not fit a line is cut, never wrapped, in a fixed order: in the head first the words of **Copy row** (its symbol and key stay), then the name of the bank transaction from its start (its end tells it from the next; the link stays), then the state, last a possible duplicate or the payment service; the direction and the date are never cut. In a candidate the party gives way before the document, the kind of document shows whole or not at all, a date is never cut, and the days give way before a chip beside the dates is cut. Every cut text is whole in its tooltip.

**While a row loads.** The server answers with the detail of a row a moment after it is selected. Until then the head and the facts are drawn from the row as the list already has it, and "Loading the bank transaction…" stands where the candidates will be; nothing of the row before is shown or can be acted on.

**The widths of the panes.** Between the list and the booking, and between the booking and the document where it has a column, stands a separator. Dragging it with the mouse changes the widths, also across the frame of a document; a double-click returns to the default. It takes the keyboard focus (`role="separator"`, with its position as `aria-valuenow` in percent of the page): `←` and `→` move it by 2 %, `Home` and `End` go to its limits, `Enter` returns to the default; these keys are then the separator's and not the page's. No pane gets narrower than it can be read (the list 260, the booking 420 and the document 340 pixels): a separator stops there, and a window that got smaller since takes from the document first and from the list last. The page remembers the widths per person in the browser, together with the view of a document, and works the same when the browser keeps nothing. From 1,600 pixels the document stands beside the booking, by default on 37 % of the page with the list on 23 % (in a window of 1,600 pixels about 300 pixels for the list, 490 for the booking and 480 for the document); below that the list (32 %) and the booking share the page, the preview and the capture form stand below the booking, the document opens large with `v` or the button above the preview, and the two arrangements remember their widths apart. Below 1,280 pixels the panes stack and have no separators. Whatever the header holds, the panes end at the foot of the window and scroll on their own.

**Where a row belongs.** The list is asked with the open row; while the person works on it, the row keeps its place in the list, also after a write moved it to another group, and says where it is now ("Now in: …"). When the server answers that it is no open row of the filters any more, the page forgets it and moves on. A row held or reserved while a proposal of a rule waits for it says "Proposal waiting".

**Dates and nothing found.** Each candidate names its dates in one line: "invoice of …", "due …", or "posted …", and "Opening item" for an opening item. A candidate dated after the bank date is marked "Dated after the payment" and lights no mark. Where no candidate fits, the server's sentences say what was looked for and not found: no party by IBAN or name, the party's open items only of the other kind, none of this amount with the nearest, the amount on invoices of other parties, invoices dated too long after the bank date.

**The document.** The page shows the document of the candidate in view: the one chosen, else the one pointed at, else the first strong one on screen (or a voucher already reconciled with the row that the person asked to see). The preview speaks of the same candidate: until it is chosen, the preview names it and the key that chooses it, and nothing is posted. The document is a PDF in the browser's own viewer, an image as an image, several files switchable, the document's print marked as not the original when nothing is attached. Which print depends on the document. A Sales Invoice prints in the site's default print format, because that is the invoice as the customer received it, which is what the bookkeeper compares with the customer's payment. A Purchase Invoice, Payment Entry or Journal Entry prints in Frappe's generic format `Standard`, without letterhead: an internal view of the voucher with the fields ERPNext marks as printable (for a Purchase Invoice the supplier's name, due date, lines, taxes and totals; ERPNext hides the supplier's invoice number and date from print). It never uses the site's default format for these documents, because a default meant for sending can be a format that refuses the document, such as a format for self-billing invoices that prints only a purchase invoice marked as self-billing. For a Purchase Invoice the page adds that no original is attached. Above every print, the page lists the key facts of the document, whole and in the person's language, because the generic print leaves out what ERPNext marks as not printed: for a Purchase Invoice the supplier, the supplier's invoice number, invoice date, posting date, due date, gross amount and outstanding amount; for a Sales Invoice the customer, invoice date, due date, the customer's purchase order, gross amount and outstanding amount; for a Payment Entry the party, posting date, reference, reference date and amount; for a Journal Entry the posting date, reference, reference date, total and remark. None of ERPNext's own formats is a better internal view: "Purchase Invoice Classic", "Modern" and "Bordered" print the posting date, but neither the supplier's invoice number nor its date, and they render through the Chromium-based generator; "Purchase Auditing Voucher", "Bank and Cash Payment Voucher" and "Journal Auditing Voucher" print the creation date as the date, or the posting date, without the supplier's number, with fixed English labels and unformatted amounts. The print of an own Sales Invoice is labelled as such ("Print of the sales invoice"). A file whose name does not carry the document's number shows the number beside it. From 1,600 pixels the document has a column of its own beside the booking, with the preview under the transaction; a divider between them sets the document's width (26 to 62 %, also with the arrow keys), and the browser remembers it per person. A PDF opens fitted to the width, without the viewer's toolbar where the viewer allows it. `v` shows the document large over most of the window with the row's amount, date, counterparty, IBAN, reference and description and the candidate in view beside it, at every width; `+` and `-` zoom in steps of 25 % between 50 and 300 %, `0` returns to 100 %, `v` or `Esc` return to where the keys were. The same buttons are in the head of the document beside the booking, as − and + with "Smaller" and "Larger" as their names, and the percentage, which resets; the head is one line, whose name of the document gives way from its start, and the line that says where the data comes from is one line too. A PDF is zoomed by the width of its frame, not by its address: the box of the document scrolls in both directions, the frame is as wide as the zoom says (narrower than the box and centred below 100 %), and the browser's viewer stays fitted to the width of its frame, so a wider frame is a larger page and the page the person is on stays. A viewer reads its open parameters from the address only when it loads a document, so a zoom in the address would change nothing. A zoom returns to 100 % when the large view opens or closes and when another file is shown. The keys act on the page: after a click into the PDF the keys go to the viewer, and a click beside the document gives them back; the buttons work in every case. There is no zoom in the data view. Below 1,600 pixels a button above the preview opens the large document. A document loads only when it shows and stops loading when the person moves on. Each document also has its data as a second view, which the toggle "Data | Image" and the key `m` switch ([The data of a document](#the-data-of-a-document)); a candidate or voucher whose attached file is an e-invoice carries the chip "E-invoice".

**The preview** on the right shows the voucher the server would post: its type, posting date (always the bank date) and party, the lines with debit and credit and their totals, the allocations to invoices with what remains of each, what stays unallocated, for a payment with an early payment discount a block of its own per invoice with the discount, the date it runs until and its deduction lines (discount account with the tax accounts corrected, tax rate, net and tax), the notes, the checks, the reference and the remark. **Post and reconcile** posts exactly this preview: the server builds it again and posts only when it is the same and the row has not changed since it was loaded. After posting, the list moves to the next row, and the bar "Posted last" above the preview offers to undo the voucher. A refusal of the server stays in the preview pane with its message and "Reload the bank transaction", which loads the list again and selects the row when it is still open, otherwise the row after it.

| Action | Where | What happens |
|---|---|---|
| Post and reconcile | preview | posts the shown voucher and reconciles the row |
| Put on hold | middle | asks for a note in the preview pane; the row moves to "Put on hold" |
| Take up again | middle, row on hold | ends the hold |
| Undo | middle, partly or fully reconciled row, or "Posted last" | offers the vouchers reconciled with the row and asks for one when there are several, shows the date of the reversal, asks whether to cancel the voucher or only unlink it when both are possible (a voucher the workbench created can only be cancelled; cancelling needs the right to cancel it), and for a reason; the row is open again |
| Open as draft | middle, kinds without a candidate | creates a draft voucher with the row as its reference from the current choice, or without a choice a Bank Entry with only the bank line, and opens its form in a new tab; when the person returns, the row shows that the draft reserves it |
| Open the draft | middle, reserved row | opens the reserving draft in a new tab; not offered for a reservation through a field another app may add, which names no DocType |
| This is a duplicate… / Not a duplicate | middle, possible duplicate | "This is a duplicate…" asks first in the preview pane: it says that the row will be cancelled, that a cancelled row cannot be restored on this page and which row of the same account it duplicates, and asks for a reason; then it cancels the row (this needs the right to cancel bank transactions; without it the desk's sentence is shown and nothing changes) and the list moves on. "Not a duplicate" tags the row at once. Until then nothing else is offered for the row |
| Confirm / Reject | middle, proposal of a rule | confirms the proposal through its provider, or rejects it with a reason; without the provider's role the buttons are locked and show the provider's sentence |
| Bulk confirm | bar over the foot of the panes, while rows are marked | see below |

Hold, undo and reject ask for their note or reason in the preview pane, so the transaction and its candidates stay in view.

**Bulk confirm:** mark rows with their checkbox or the space bar; the bar that floats over the foot of the panes while rows are marked, so that marking moves nothing, offers Bank fee, Transfer leg and Counter account (which first asks for the account). The dialog shows the lines of all vouchers summed per account, the rows that will be posted and those that cannot be posted this way with the reason, and posts them with one confirmation. Each row is checked and posted on its own; the result names every row as posted with its voucher, or as skipped with the reason. At most 100 rows at once.

### Keys

The keys work when no input field has the focus, only on this page, and act on the state of the page: after a click on a button, checkbox or link of the panes the keys belong to the list or the transaction again, so Enter posts the preview and does not press the button clicked last. When no group is open, `↓`/`j` opens the first group that has rows; after a write the list never ends up without an open group, and a row taken up again stays selected. They and leave the desk's own shortcuts (Ctrl+S, Ctrl+K, Ctrl+G, Shift+/, Shift+T, Shift+Ctrl+R) alone. `?` opens the desk's table of shortcuts, which lists these as the shortcuts of the page.

| Key | What it does |
|---|---|
| `↓` or `j`, `↑` or `k` | next or previous bank transaction |
| `→`, or `Enter` in the list | open the bank transaction |
| `1` to `9` | choose the candidate with this number; for invoices, add or remove it |
| `Space` | mark the bank transaction for bulk confirm |
| `Enter` in the transaction | post the preview |
| `a` | confirm the proposal of a rule |
| `x` | reject the proposal (with a reason) |
| `g`, `t`, `c`, `d` | bank fee, transfer leg, counter account, open as draft |
| `z` | put on hold (with a note) |
| `u` | undo (with a reason) |
| `v` | show the document large beside the facts of the row, or return |
| `+`, `-` | zoom the large document in or out |
| `0` | return the large document to 100 % |
| `f` | next file of the document (in the image view) |
| `m` | show the document as its data or as its image |
| `y` | copy the bank transaction (see [Copying and links](#copying-and-links)) |
| `i` | show or hide the checks of a proposal of a rule |
| `/` | search |
| `?` | the table of shortcuts |
| `Esc` | close the capture form or the form in the preview pane, or go back from the transaction to the list |

The counter account has `c`, not the `k` of the German *Gegenkonto*, because `k` moves up in the list.

### Copying and links

**Copying.** In the head of the open transaction every identifying value has a small copy control that shows on hover and on keyboard focus (always, where there is no pointer) and copies the value exactly as the server gave it: the name of the counterparty, the IBAN without the blanks of its groups of four, the amount as the plain decimal number with the decimal separator of the site and without currency, the bank date in the date format the person has set in the desk, the Bank Account, the transaction ID and the reference numbers of the structured bank data the row carries (end-to-end reference, mandate reference, creditor identifier, the two PayPal references), the reference and the full description. A value the site does not have has no control. **Copy row** copies the whole row as a few labelled lines for a mail or a ticket (date in the person's format, amount with currency and sign, counterparty, IBAN, bank account, the references, description); the key `y` does the same for the selected row, from the list or from the transaction. The list has no controls of its own. The values come from the data of the row, never from what is drawn, so a text with marked fragments is copied as plain text. A short message says "Copied"; where the browser gives no Clipboard API (a page that is not served over HTTPS) the value is selected in a field out of the way and the message says to press Ctrl+C.

**Opening in a new tab.** Every document is a real link (`target="_blank"`, `rel="noopener"`) to its form, so middle click, Ctrl-click and the context menu work: the bank transaction, the Bank Account (in the header beside the selector and in the head of the transaction), the party ERPNext suggested and the party of a candidate, every candidate and every voucher reconciled with the row, the document in view, the invoices of a preview, the voucher posted last, and the file of a document ("Open in a new tab"). A click on a candidate still chooses it; its links, marked with a small icon, do not. The route is made by the desk's own `frappe.utils.get_form_link` from the DocType and the name the server gave (`links.js`): a DocType name with anything but letters, digits, blanks, hyphens and underscores, an empty name or an answer that is not a route of the site gives no link, and the text stays. A file is linked only by an address of the site that the server gave. The server already shows only what the person may read; a link to a document the person may not open ends on the desk's own permission message.

A form can open the page on one bank transaction with the route option `bank_transaction`, also on one that is already reconciled, so that its voucher can be undone. When the transaction belongs to another company than the one in the header, the page switches to that company, with all its bank accounts, and opens the transaction there, so the list, the accounts the forms offer and the transaction are always of one company. A company the page does not offer the person is refused with a sentence.

## Settings

These settings are the bank-side settings of the whole app family: a sister app that books bank rows by rule reads them through `bankbote.interface.bank_settings` and keeps no copy ([Interfaces for the sister apps](interfaces.md)).

Each company that is reconciled on the page needs one document **Reconciliation Settings** (*Abgleich-Einstellungen*), named after the company. It is in the sidebar and on the workspace as **Reconciliation Setup** (*Abgleich einrichten*). Every field explains itself in the form; this is what they mean:

| Field | Type | Required | What for |
|---|---|---|---|
| `company` Company | Link to Company | yes, unique, cannot change later | the company the settings are for; the document carries its name |
| `enabled` Use in the workbench | Check, ticked for new settings | | the page offers only companies whose settings are enabled; unticking hides the company without losing the settings |
| `transit_account` Transit account | Link to Account | no | the account through which a transfer between two of the company's own accounts is booked, each side on its own bank date, so that its balance shows what is still on the way. Without it, the page offers no transfers |
| `fee_account` Bank fee account | Link to Account | no | the expense account for bank fees and fees of payment services, booked without tax. Without it, the page offers no booking of fees |
| `transfer_window_days` Transfer window in days | Int, 5 | yes | how many days apart the two sides of a transfer between own accounts may be booked and still be shown as a pair |
| `sales_invoice_pattern` Pattern for sales invoice numbers | Data | no | in the collapsed section "Advanced: invoice numbers": a pattern of the family's safe subset (written like a regular expression, see below) that the number of a sales invoice must match completely before it is looked for in a text, such as `RE-\d{4}-\d{4}` |
| `purchase_invoice_pattern` Pattern for purchase invoice numbers | Data | no | the same for the supplier invoice number of a purchase invoice, such as `\d{5,}` |
| `logo_provider` Logo Provider (*Logo-Anbieter*) | Select, empty | no | the outside service that supplies logos, [off by default](#logos-from-an-outside-service); with the empty choice the app makes no request to anybody |
| `logo_provider_key` Logo Provider Key (*Schlüssel des Logo-Anbieters*) | Password | with a provider | the provider's secret key, stored encrypted, read only by the background job |
| `vat_transfer_accounts` VAT transfer accounts | Table of Reconciliation VAT Transfer Account (*Umbuchungskonto des Abgleichs*) | while ERP-Germany records received consideration for today | in the section "VAT transfer accounts", shown where ERP-Germany records received consideration for the company today or within a year, or where it has rows already, with the button "Propose VAT transfer accounts": per rate, the account of output tax not yet due and the account of output tax due, see [Setting up the VAT transfer accounts](#setting-up-the-vat-transfer-accounts) |
| `discount_accounts` Discount accounts | Table of Reconciliation Discount Account (*Skonto-Konto*) | no | in the section "Early payment discount", with the button "Propose discount accounts": the account of the net part of a discount per side and tax account, see [Early payment discount](#setting-up-the-discount-accounts) |
| `cash_accounting` Taxed on payments received (cash accounting) | Check | | only on a site without ERP-Germany: no discount is offered for the company, and each payment from a customer says that no output tax is transferred ([Which bank dates it applies to](#which-bank-dates-it-applies-to)); with ERP-Germany the box is neither shown nor read ([Taxed on payments received](#taxed-on-payments-received)) |

Below each pattern, **Derive from My Invoices** (*Aus meinen Rechnungen ableiten*) proposes one from the numbers the company has: the names of its submitted sales invoices, or the suppliers' numbers of its submitted purchase invoices, the latest 2,000 at most that the person may read. Each number is read with its runs of whitespace reduced to one blank, as the search of a bank text reads it, so `RE  12` gives `RE \d{2}`, and then as its shape: a run of letters is kept and compared without regard to case, so `RE-1` and `re-2` have one shape, a run of digits becomes `\d{n}` or `\d{n,m}` with the lengths seen, other characters are kept, escaped where a regular expression needs it. The most common shapes are joined with `|` until 95 % of the numbers match completely or the pattern would grow beyond 200 characters. The dialog shows the pattern, how many of the numbers it matches as the matcher of the family matches them (ignoring case, `safe_pattern.py`) and an example of each shape; **Use This Pattern** writes it into the field, and saving checks it as always. Such a pattern uses only what Automatisierungsbote's safe subset of patterns reads, so the accounting pack of Automatisierungsbote, which reads these settings, takes it too. The logic is `reconciliation/number_patterns.py`; the method `derive_invoice_pattern(company, kind)` of the settings answers only a person who may write them.

Without a pattern, the page looks for the number of every open invoice in the text of a bank transaction (the name of a sales invoice, the supplier invoice number of a purchase invoice). A pattern narrows this to numbers of one form: an invoice whose number does not match it is not looked for by its number. How numbers are found in a text is in [Reconciliation: candidates, reasons and view models](reconciliation-matching.md).

The server checks every rule when the settings are saved, also when they come through the REST API, and says what is wrong and what to do:

| Rule | Why |
|---|---|
| Transit and fee account belong to the company of the settings, are no group accounts and are not disabled | a voucher of one company cannot book on an account of another, and a group account takes no entries |
| The transit account is not of the account type Bank or Cash | ERPNext counts every line on such an account into the clearance of a voucher, so a transfer leg booked against it would look like a bank movement of its own |
| The transit account is an asset account of no special kind: not a receivable, payable, tax, stock, fixed-asset, depreciation, valuation, opening (Temporary), equity, round-off or chargeable account | money in transit is an asset of the company; these kinds belong to other bookings, as for the counter account of a bank entry. ERPNext gives accounts for prepayments or deferred tax no kind, so the rule cannot keep them out. Settings saved with such an account before this rule keep it: saving them again shows a warning instead of refusing, until another account is chosen |
| The fee account is an expense account (root type Expense) | fees are an expense |
| The fee account is no tax account | bank fees carry no tax |
| The transfer window is a whole number from 1 to 31 | |
| A pattern, if given, is in the safe subset of the app family: characters, the dot, `\d \w \s \D \W \S`, classes, the repetitions `* + ? {n} {n,} {n,m}` up to 50, `^` at the start and `$` at the end of an alternative, `\|` between alternatives; no groups, no flags, at most 200 characters (`safe_pattern.py`) | Automatisierungsbote's rules read the same pattern with an engine that understands only this subset; the message says what is allowed. The matcher refuses a pattern with a code and its parameters (`safe_pattern.MESSAGES`, such as `pattern_group`), which the form words in the person's language, so the message is in one language; the shared file of cases (`tests/safe_pattern_cases.json`, also in Automatisierungsbote) lists the code of every refused case |

The form offers in its account fields only accounts that pass these rules: accounts of the company that are no groups and not disabled; for the transit account only asset accounts of no special kind (`NOT_A_TRANSIT_ACCOUNT` in `settings.py`), for the fee account only expense accounts. Changing the company of new settings empties both account fields. Every change is kept in the history of the document (`track_changes`).

### A company without settings

A company of the site without Reconciliation Settings, or with settings that are not enabled, is not reconciled: the page does not offer it in its choice of companies (`context` lists only companies with enabled settings), and every method of the workbench for it, such as `rows`, `row`, `preview` or `transit`, refuses with the sentence `not_set_up` ("The Reconciliation Workbench is not set up for {0}. Ask an Accounts Manager to enable its Reconciliation Settings."). `bankbote.interface.bank_settings` gives `None` for a company without settings and the settings with `enabled: False` for one whose settings are not enabled, and the scheduled logo job runs only for companies with enabled settings and a provider, so it never touches such a company. Nothing else of the company changes: its bank transactions and statements arrive as before.

## Early payment discount

When a customer pays a sales invoice early and deducts the discount of its payment terms, or the company does so with a purchase invoice, the workbench settles the invoice with the payment and the discount together. It books the net part of the discount on the **discount account of the tax rate** from the settings, not on the one Default Payment Discount Account of the company, and the tax part on the tax account of the invoice. An invoice with 19 % and 7 % has its discount split between the two rates.

**State of this version:** complete on the server: the settings hold the discount accounts, a candidate gives the reason, the preview shows the deduction lines and the refusals, and posting books them on the Payment Entry and reads them back ([What is booked](#what-is-booked)).

**Legal basis.** A discount taken reduces the taxable amount, and supplier and recipient correct the output tax or the input tax for the period in which the reduction occurs (§ 17 (1) sentences 1, 2 and 8 UStG). The administrative guidance requires no corrective document for this (UStAE 17.1 (3) and (3a)), splits the deduction into net amount and tax (UStAE 10.3 (1)) and records the reductions separately by tax rate (§ 22 (2) no. 1 UStG, UStAE 22.2 (2)).

This page describes what the workbench does; it is no tax advice. Whether its treatment fits a company is for the company and its tax adviser to decide, and the cases below that it refuses are refused because their treatment is not settled.

### When a discount is offered

A discount is offered for an invoice only in the plain case, and only when **the amount of the bank transaction is exactly the outstanding amounts of the selected invoices less their discounts**, to the cent. Otherwise the payment is allocated without any discount, and an invoice that stays partly open says why it got none.

- The payment schedule of the invoice has exactly one term with a discount, and no discount was taken on it yet.
- The **bank date** is on or before the last day of the discount (`discount_date` of the term, which ERPNext computes from the invoice date and the validity of the payment term). The bank date is the date the money left or reached the company's account.
- Nothing of the invoice is paid, credited or settled yet: its outstanding amount is its total and the outstanding amount of the term.
- The invoice is in the company currency, its total is not rounded, it carries no cash or non-trade discount and no tax withheld, and each of its tax rows is calculated on the net total and does not count towards the valuation.
- The settings have a discount account for every tax account (or account without tax) of the invoice.
- The company is not taxed on payments received on the bank date: with ERP-Germany its tax regime records agreed consideration for that day, without it the box "Taxed on payments received" of the settings is clear ([Taxed on payments received](#taxed-on-payments-received)).

A shortfall that is no agreed discount is never booked as a discount: the payment is a partial payment, the rest stays open on the invoice, and the person decides what to do with it, as with any other payment of less than the invoice.

### After its period

After the last day of the discount the supplier or customer may still accept it, or may not. The workbench leaves this to the person and never takes such a discount on its own. When the amount is exactly the outstanding amounts less the discounts, counting those whose period ended, the candidate gets the reason `amount_equals_discounted_after_period` and the preview shows the partial payment with the sentence `discount_period_ended_offered` and the button **The other party accepts it: take the discount**. Pressing it builds the preview again with the invoice in `late_discounts` of the choice: the invoice is settled in full with its discount, booked exactly as within the period, the discount block says **Taken after its period** with **Do not take it** beside it, and the note `discount_after_period` says that the person decided it. Choosing or removing an invoice forgets the decision. All other conditions of [When a discount is offered](#when-a-discount-is-offered) stay; an invoice whose discount could not be booked anyway, for example for want of a discount account, keeps `discount_period_ended`.

### How the discount is computed

1. **Discount *D* of an invoice:** a percentage of the grand total, rounded half up to the cent, or the amount of the term.
2. **Groups:** the lines of the invoice that carry the same tax rows form a group, keyed by the tax account of their tax row. Lines with two tax rows that cancel each other out (reverse charge, intra-community acquisition: one row adds, the other deducts or has a negative rate) are keyed by the row that deducts. Lines without tax are keyed by their own income or expense account. The gross amount of a group is the net amount of its lines (after any discount on the whole invoice) plus their taxes; the groups add up to the grand total, or the invoice gets no discount.
3. ***D* is spread over the groups** in proportion to their gross amounts: each part rounded down to the cent, the cents left over to the parts with the largest remainders, on equal remainders to the higher rate and then to the smaller account.
4. **The parts of all invoices of the payment are added per group**, and only then split: net part *N* = *D* / (1 + rate), rounded to the cent, tax *T* = *D* − *N*. For two rows that cancel out, *N* = *D* and *T* = *N* × rate on each of the two rows. Adding first keeps the tax of the voucher within one cent of its net part times the rate, however many invoices it pays, which is what a VAT return checks per voucher.
5. **Deduction lines:** the net part on the discount account of the group (or, for reverse charge, on the account of the invoice line), the tax on the tax account of the invoice, the tax of a row that deducts the other way round. One line per account; positive (debit) for a payment received, negative (credit) for a payment made. `discount.deduction_lines` builds them with the company's cost centre for the module that posts the payment.

The workbench builds these lines itself and does not use ERPNext's own split (Accounts Settings "Book tax loss on early payment discount"), which books the net part of every rate on one account, takes the net amount before a discount on the whole invoice (`base_total`), ignores whether a tax row deducts, and takes the original grand total also after a credit note (`erpnext/accounts/doctype/payment_entry/payment_entry.py:3754`, `:3766`, `:3665` and `:1094` at v16.61.0). It works the same whether that setting is ticked or not, and does not change it. On a German chart whose tax rows carry the rate 0 and whose Item Tax Templates give the rates, ERPNext's split takes the tax part right, since it scales the tax amount of each row (`base_tax_amount_after_discount_amount`), but it books the net part on one account, the company's *Default Payment Discount Account*, whatever the rate and whether the discount was granted or received; the workbench reads the rate of each line from the item-wise tax details and books per rate.

### What it refuses

The preview names the invoice and says why; each sentence ends with what to do, usually to book the discount with a manual voucher.

| Code | When |
|---|---|
| `discount_cash_accounting` | on a site without ERP-Germany, the box "Taxed on payments received (cash accounting)" of the settings is ticked |
| `discount_received_consideration` | with ERP-Germany, its tax regime of the company records taxation on payments received for the bank date |
| `discount_taxation_unknown` | ERP-Germany is installed and no period of the tax regime of the company covers the bank date |
| `discount_tax_regime_app_too_old` | the installed ERP-Germany is older than the first release that contains the company's tax regime |
| `discount_tax_regime_app_failed` | ERP-Germany raised an error when asked for the tax regime of the company |
| `discount_foreign_currency` | the invoice is in another currency than the company |
| `discount_several_terms` | the payment schedule has more than one term with a discount, such as a staggered discount |
| `discount_already_taken` | a discount was already taken on the term |
| `discount_without_date` | the discount term has no last day |
| `discount_period_ended` | the bank date is after the last day of the discount; the payment is then a partial payment and the rest stays open |
| `discount_period_ended_offered` | the same, but the amount is exactly the outstanding amounts less the discount: the person may take it ([After its period](#after-its-period)) |
| `discount_after_credit_note` | a credit note was issued against the invoice |
| `discount_after_payment` | part of the invoice is already paid or settled, such as by an advance or an earlier partial payment |
| `discount_instalments` | the invoice is payable in instalments |
| `discount_rounded_total` | the total of the invoice is rounded |
| `discount_on_cash_discount` | the invoice carries a discount marked as cash or non-trade discount |
| `discount_withholding_tax` | tax is withheld on the invoice |
| `discount_tax_row_kind` | a tax row is not calculated on the net total, or counts towards the valuation |
| `discount_mixed_taxes` | a line carries tax rows that cannot be split: more than two, two that do not cancel out, one that only deducts, or two rates on one tax account |
| `discount_lines_do_not_add_up` | the lines and taxes do not add up to the grand total |
| `discount_too_high` | the discount of the term is not less than the outstanding amount |
| `discount_no_account` | the settings have no discount account for a tax account (or account without tax) of the invoice |
| `discount_not_reverse_charge` | a reverse charge discount is to be booked on the account of the invoice line, but that account is none of the accounts for services whose tax the recipient owes (SKR03 3110–3146, SKR04 5910–5946) |
| `discount_partial_payment` | the amount is less than the outstanding amounts less the discounts |
| `discount_amount_mismatch` | the amount is more than that but less than the outstanding amounts, or more than them |

Not settled, and therefore refused or not offered: a discount after the period unless the person takes it, on a partial payment, after a credit note, under cash accounting, and on a bank date whose tax regime is unknown. Whether a payment order on the last day keeps the period when the money arrives a day later is not settled either; the workbench compares the bank date with the last day, without a tolerance. A payment by a third party (a central settlement office) is not handled yet.

### Setting up the discount accounts

The settings have a section **Early payment discount** (*Skonto*) with the table **Discount accounts** (*Skonto-Konten*). Each row says, for one side, which account the net part of the discount goes to:

| Field | What for |
|---|---|
| Side | *Granted to customers* (sales invoices) or *Received from suppliers* (purchase invoices) |
| Applies to | *Tax Account*: invoices whose tax rows book on the tax account of the row; *Account Without Tax*: invoice lines without tax, by their income or expense account |
| Tax account | the tax account of the invoices, such as output tax 19 %; for reverse charge and intra-community acquisitions the tax the company owes as recipient (the row that deducts) |
| Rate of the tax account | the rate stored on the tax account, shown to check the row |
| Account without tax | the income account (granted) or expense account (received) of lines without tax |
| Book on the account of the invoice line | only for discounts received keyed by the tax owed as recipient: the net part goes back to the expense account of the invoice line |
| Discount account | the account of the net part; it needs its account number |
| Note | a note for the bookkeeping |

**Propose discount accounts** fills the table from the company's chart of accounts. It recognises SKR03 and SKR04 by the chart the company was set up with, or else by its tax account 1776 (SKR03) or 3806 (SKR04). It shows the rows it would add before adding them and adds nothing the person has not confirmed; it never changes or replaces a row already in the table. A row is proposed only when both its key account and its discount account exist in the company. The discount accounts the chart lacks are listed with number, name and the group they belong in (next to the discount accounts the chart already has, or else in the group of the revenue or purchase accounts), each with a button that opens a new Account form filled in with them; the workbench creates no account itself. ERPNext's own SKR03 chart has no discount account at all, its SKR04 chart all but 4734 and 5744.

| Side | SKR03: key → discount account | SKR04: key → discount account |
|---|---|---|
| Granted | tax 1776 → 8736; 1771 → 8731 | 3806 → 4736; 3801 → 4731 |
| Granted | tax 1778 → 8748; 1777 → 8746 (taxable EU supplies) | 3808 → 4748; 3807 → 4746 |
| Granted | without tax 8125 → 8743 (intra-community supply) | 4125 → 4743 |
| Granted | without tax 8336 → 8742 (service taxable in another EU country) | 4336 → 4742 |
| Granted | without tax 8337 → 8741; 8335 → 8738 (recipient owes the tax) | 4337 → 4741; 4335 → 4738 |
| Granted | without tax 8290 → 8734 (0 %) | 4290 → 4734 |
| Received | tax 1576 → 3736; 1571 → 3731 | 1406 → 5736; 1401 → 5731 |
| Received | tax 1774 → 3748; 1772 → 3746 (intra-community acquisition) | 3804 → 5748; 3802 → 5746 |
| Received | tax 1787 → the account of the invoice line (reverse charge) | 3837 → the account of the invoice line |

A company that keeps discounts on raw materials apart from those on goods changes the discount account of the row rather than adding a second one: the table tells discounts apart by tax account only. In other charts, the table is filled in by hand.

The server checks the table when the settings are saved and says what is wrong and what to do:

| Rule | Why |
|---|---|
| Every account belongs to the company, is no group and is not disabled | as for the other accounts of the settings |
| A tax account is a balance sheet account (Asset or Liability) and no bank, cash, receivable or payable account | it is the account a tax row of an invoice books on; ERPNext's SKR04 chart gives some of them (3802, 3807, 3808, 3837, 1407) no account type Tax |
| An account without tax is an income account for discounts granted and an expense account for discounts received | |
| A discount account is an income or expense account and no tax, bank, cash, receivable or payable account | |
| A discount account carries its account number | a VAT return that assigns accounts to its boxes by number cannot see an account without one |
| A discount account is kept in the company currency | a Payment Entry books its deductions only in the company currency (`payment_entry.py:1908`) |
| Booking on the account of the invoice line is only for discounts received, keyed by a tax account | it serves reverse charge purchases only |
| One row per side and account | |

A discount account whose number stands for no single tax rate (8730, 4730, 8745, 4745, 3744, 3745, 3151, 3154, 5951, 5954) is saved with a warning: a VAT return that assigns accounts by number may hold the return until the amount is on an account for one rate.

### Taxed on payments received

Whether a company pays VAT on the payments it receives (cash accounting, section 20 UStG) rather than on its invoices is part of its tax identity, which [ERP-Germany](https://github.com/encircle360-oss/erp-germany) keeps in one place: the table Tax Regime (`tax_regimes`, DocType Company Tax Regime) on the tab Legal and Tax of the company, one row per period with `vat_taxation` (Agreed Consideration or Received Consideration), `from_date` and `to_date` (empty: open-ended), both days included. Each site has exactly one source for it:

- **With ERP-Germany**, its tax regime decides. For each request the workbench asks ERP-Germany once for the rows that cover the range of its bank dates and takes the row of each bank date by ERP-Germany's own rule ([Interfaces](interfaces.md#what-bankbote-reads-from-erp-germany)). The box of the settings is neither shown nor read; the form says where the tax regime is recorded.
- **Without ERP-Germany**, the box **Taxed on payments received (cash accounting)** of the settings decides: tick it for a company that pays VAT on the payments it receives.

| Source | On the bank date | Early payment discount |
|---|---|---|
| ERP-Germany | Agreed Consideration | offered as described here |
| ERP-Germany | Received Consideration | not booked (`discount_received_consideration`, with the date), since its treatment under cash accounting is not settled; book it with a manual voucher |
| ERP-Germany | no row covers the day | not booked (`discount_taxation_unknown`): the regime of that day is unknown, not "agreed"; record the period in ERP-Germany, or book the discount with a manual voucher |
| ERP-Germany, too old or failing | unknown | not booked (`discount_tax_regime_app_too_old`, or `discount_tax_regime_app_failed` with the date); nothing in Bankbote raises because of it |
| the box | ticked | not booked (`discount_cash_accounting`) on any day |
| the box | clear | offered as described here |

**Which ERP-Germany.** Bankbote needs the first release of ERP-Germany that contains the company's tax regime, with the functions `erp_germany.identity.tax_regimes` and `erp_germany.identity_rules.regime_on`. The first release is the image 16.64.1-5 (the app `erp_germany` 16.64.1.5). An installed ERP-Germany without them is treated as too old, one whose function raises as failed: the day is unknown, no discount is booked, and the refusal, the settings form and the patch say which of the two it is.

**The settings form on a site with ERP-Germany** shows a note whenever a discount cannot be booked today: when ERP-Germany records no tax regime for today (with where to record it), whether the box is ticked or not; when the installed ERP-Germany is too old or failed; and when the box is still ticked, for instance because ERP-Germany was installed later, but ERP-Germany records agreed consideration for today (a conflict). The box itself is not read. For a ticked box the note carries the button **Remove the mark**; it stays until ERP-Germany records taxation on payments received for today or the mark is removed. Meanwhile a day ERP-Germany does not know gets no discount, so nothing is booked on a guess.

**On migrate**, the patch `bankbote.patches.report_cash_accounting_mark` says for each company with a ticked box what ERP-Germany records for that day (confirmed, conflict, nothing recorded, too old or failed) in the output of migrate, and every case but "confirmed" also in the Error Log. It copies nothing: the box has no period, and a row of the tax regime would also state whether the company is a small business and has a permanent extension, which the box never said. On a site without ERP-Germany it reports nothing.

**In the list**, a candidate whose amount is the outstanding amount less a discount that the taxation of the bank date refuses keeps the reason, as `discount_not_booked_cash_accounting`, `discount_not_booked_taxation_unknown` or `discount_not_booked_tax_regime_app`, which says why no discount is booked. The reason counts as no evidence for the candidate, since choosing it books a partial payment.

The refusal applies to both sides, as before: to a discount the company grants on a sales invoice and to one it takes on a purchase invoice.

The bank date of the payment decides, so a company that changes from one regime to the other gets the discount on the payments before the change and none after it, or the other way round. This also holds for an invoice issued under one regime and paid under the other, and for one payment that covers invoices of both periods: the whole payment follows the regime of its bank date. Whether that is the right treatment for such a case is a question for the company's tax adviser; Bankbote does not decide it.

### Worked examples

SKR03, the discount accounts as proposed, the bank date within the period. Bank 1200, receivables 1400, payables 1600.

| Example | Invoice | Bank | Deduction lines |
|---|---|---|---|
| 1 | sales, 1,000.00 + 19 % = 1,190.00, 2 % | 1,166.20 received | 8736 debit 20.00, 1776 debit 3.80 |
| 2 | purchase, 1,190.00 at 19 %, 3 % | 1,154.30 paid | 3736 credit 30.00, 1576 credit 5.70 |
| 3 | sales, 595.00 at 19 % and 321.00 at 7 % = 916.00, 2 % (*D* 18.32: 11.90 and 6.42) | 897.68 received | 8736 debit 10.00, 1776 debit 1.90, 8731 debit 6.00, 1771 debit 0.42 |
| 4 | purchase of construction work, reverse charge, line on 3120, 1,000.00, rows 1577 adds and 1787 deducts 190.00, 2 % | 980.00 paid | 3120 credit 20.00, 1577 credit 3.80, 1787 debit 3.80 |
| 5 | two sales invoices, 1,190.00 with 2 % and 595.00 without a discount | 1,761.20 received | 8736 debit 20.00, 1776 debit 3.80 |
| 6 | sales, 10.23 at 19 % and 10.24 at 7 % = 20.47, 2 % (*D* 0.41: 0.20 and 0.21, the cent to the larger remainder) | 20.06 received | 8736 debit 0.17, 1776 debit 0.03, 8731 debit 0.20, 1771 debit 0.01 |

In each, the party's account is credited (received) or debited (paid) with the full outstanding amount, the invoice is fully paid, and the tax of each rate is within a cent of its net part times the rate. Paid after the period, example 1 is a partial payment of 1,166.20 with 23.80 left open; paid with 583.10, it is a partial payment without discount; with a credit note of 119.00 against the invoice and 1,047.20 paid, it gets no discount.

### What ERPNext shows afterwards

The invoice is paid: its outstanding amount is 0 and its status *Paid*, the General Ledger and the tax are as in the examples. The **payment schedule** of the invoice is settled too: the references of the payment name the terms of the schedule ([What is booked](#what-is-booked)), so ERPNext updates each term on submit and puts it back on cancel. ERPNext splits what a term receives into *Paid Amount* and *Discounted Amount* by its own rule: it counts as discounted only deduction lines on the tax accounts of the invoice, its round-off account and the company's *Default Payment Discount Account* (`payment_entry.py:1062-1121`). The workbench books the net part of the discount on the discount account of the rate, so ERPNext counts only the tax correction as discounted and the net part as paid. In example 1 the term shows *Paid Amount* 1,186.20 and *Discounted Amount* 3.80 instead of 1,166.20 and 23.80; paid and discounted add up to the term, its *Outstanding* is 0, and every report that reads the payment schedule, such as Accounts Receivable based on payment terms, shows the invoice as paid. Only the split between the two columns in the payment schedule of the invoice is off; the discount itself is in the General Ledger as shown above. ERPNext offers no way to count a deduction on another account as discounted, so the workbench leaves that split to ERPNext. A discount taken [after its period](#after-its-period) counts as paid in full there, since ERPNext counts a discount only up to the last day of the term (`payment_entry.py:1091`).

## Cash accounting

A company taxed on the payments it receives (cash accounting, section 20 UStG) books the tax of its sales invoices on an account of **output tax not yet due** and owes it only once the customer pays. The workbench then books every payment to a sales invoice with the **transfer of the output tax the payment contains** from the account not yet due to the account of output tax due, in the payment itself, on the bank date. The switch is the tax regime of the company in ERP-Germany on the bank date ([Which bank dates it applies to](#which-bank-dates-it-applies-to)); there is no other, and without ERP-Germany nothing is transferred. The settings then need the [VAT transfer accounts](#setting-up-the-vat-transfer-accounts).

**State of this version:** complete on the server for payments the workbench books: the settings hold the pairs of accounts and propose them, the preview of `pay_invoices` shows the transfer as lines of the voucher and as sentences, posting books it in the Payment Entry and reads it back, `undo` reverses it with the payment, a voucher another app describes carries it as well ([Interfaces](interfaces.md#book_voucherspec)), and what the first version does not cover is refused with a sentence ([What it refuses](#what-cash-accounting-refuses)).

**Legal basis.** Under cash accounting the tax of a supply arises at the end of the advance return period in which the consideration is received (section 13 (1) no. 1 (b) UStG, section 20 UStG); with a transfer to a bank account, the consideration is received when the amount is credited to the account (UStAE 13.6 (1)). A payment therefore makes the tax it contains due in the period of its bank date.

This page describes what the workbench does; it is no tax advice. Whether its treatment fits a company is for the company and its tax adviser to decide, and the cases it refuses are refused because their treatment is not settled.

### What is booked under cash accounting

For each sales invoice a payment settles, and for each pair whose account not yet due carries tax of that invoice, the Payment Entry gets two rows in its taxes (*Advance Taxes and Charges*): charge type *Actual*, one that **deducts** the share from the account not yet due and one that **adds** it to the due account of the same pair, both with the amount of the transfer. The description of both is `VAT transfer <invoice> <rate> %` in the language of the person who posts (German: `USt-Umbuchung <invoice> <rate> %`), with the name of the invoice as a word of its own; the cost centre is the company's; neither is included in the paid amount, so the amount paid, the allocation of the invoices and the amount the row receives stay as without cash accounting, and the taxes of the payment add up to 0. ERPNext books the counter line of every tax row of a payment on its bank account, so the bank account gets a debit and a credit of the same amount per row, which cancel out; the preview shows them as they are booked.

The transfer needs **Merge similar Account Heads** ticked in ERPNext's Accounts Settings. ERPNext's bank reconciliation expects one General Ledger line of a Payment Entry on the bank account and adds up every line there on its own, as the amount without its sign; it clears a payment only when the bank transactions hold all of that. With the setting, the counter lines of the rows are one line with the line of the payment (debit 1,380.00 and credit 190.00 for a payment of 1,190.00), which it counts as 1,190.00. Without it, they stay lines of their own, it counts 1,570.00, never clears the payment and leaves 380.00 of it open for another bank transaction. So a payment with a transfer is refused while the setting is off (`vat_transfer_unmerged`), and posting checks that the payment is counted as what it moves and cleared ([Exactly what was shown](#exactly-what-was-shown)). A payment to an invoice with nothing to transfer has no such rows and is booked with the setting on or off. The setting applies to the whole site and to every Journal Entry and Payment Entry booked after it is ticked; it merges only lines of one voucher with the same account, cost centre, party, project and dimensions ([assumptions](app.md#what-the-reconciliation-workbench-assumes-about-erpnext)).

| Payment, SKR03, invoice 1,000.00 + 19 % = 1,190.00 | General Ledger of the Payment Entry |
|---|---|
| in full, 1,190.00 | bank 1200 debit 1,190.00, receivables 1400 credit 1,190.00; 1766 debit 190.00, 1776 credit 190.00; 1200 credit 190.00 and debit 190.00, merged with the line of the payment into one line of debit 1,380.00 and credit 190.00 |
| partly, 595.00 | bank 1200 debit 595.00, receivables 1400 credit 595.00; 1766 debit 95.00, 1776 credit 95.00; 1200 credit 95.00 and debit 95.00, merged into one line of debit 690.00 and credit 95.00 |

- **A payment in full** transfers what is left of the tax of the invoice on each pair: all of it, or what earlier payments have not transferred yet. An invoice with 19 % and 7 % gets one transfer per rate; a payment of several invoices one per invoice and rate.
- **A partial payment** of an invoice with one rate contains the tax amount paid × rate / (100 + rate), such as 95.00 of 595.00 at 19 %. A share that is not a whole number of cents is rounded commercially to the cent, half a cent away from zero: 100.00 of an invoice at 19 % contains 15.966…, the payment transfers 15.97; 100.00 at 7 % transfers 6.54. The share is computed by ERP-Germany (`erp_germany.vat_share`, [Interfaces](interfaces.md#what-bankbote-reads-from-erp-germany)), so that every app that needs it gives the same cents. The payment that settles the invoice transfers the rest of its tax, so the transfers of an invoice add up to its tax to the cent: 100.00, 500.00 and 590.00 of 1,190.00 transfer 15.97, 79.83 and 94.20. No statute sets this rounding: the tax due follows the consideration received (section 13 (1) no. 1 (b) and section 10 (1) UStG) and adds up to the tax the invoice shows. The rule is an assumption of the operator, provisional until a tax advisor confirms it; at 19 % and 7 % an amount in whole cents never contains exactly half a cent of tax, so rounding half up or half to even gives the same.
- **Earlier transfers** of an invoice are the rows on the accounts of the pairs of submitted Payment Entries that settle the invoice and whose description names it as a word of its own (split at white space, so `RE-1` is not found in `RE-1-1`). A row that names none or several of the invoices its payment settles is refused (`vat_transfer_unclear`). Cancelled vouchers count in no rule, with or without ERPNext's immutable ledger, so an invoice can be paid again after an [undo](#undo).
- **An invoice with nothing to transfer** is paid exactly as without cash accounting, with the same preview, digest and General Ledger lines and no row in the taxes: an invoice that is no opening invoice, whose total taxes are 0 and that has no tax row with an amount and none on an account not yet due of a pair, such as an export or an intra-community supply whose tax the recipient owes. In a payment together with an invoice with tax, only that invoice gets its rows.
- **Discounts:** under cash accounting no early payment discount is booked (`discount_received_consideration`); a payment of an invoice less its discount is a partial payment with the transfer of the tax it contains.

The preview of `pay_invoices` shows the rows as lines of the voucher, the lines of each account of a pair added up, debit on the account not yet due and credit on the due account, and the counter lines on the bank account per row; per invoice and rate the sentence `vat_transfer` ("95.00 of the tax of invoice … at 19 % is due with this payment and is transferred from … to …") and once the sentence `vat_transfer_bank_pair` about the lines on the bank account. The `preview_digest` covers them, and posting reads the taxes back exactly ([Exactly what was shown](#exactly-what-was-shown)).

### Setting up the VAT transfer accounts

The section **VAT transfer accounts** (*Umbuchungskonten*) of the settings is shown where ERP-Germany records received consideration for the company today or on a day within the next year, so that the pairs can be entered before the change, and where the company has rows already. Each row of its table is a pair of one rate:

| Field | What for |
|---|---|
| Output tax not yet due | the account the sales invoices book their tax of the rate on, such as SKR03 1766 |
| Rate not yet due | the rate stored on that account (`tax_rate`), shown to check the row |
| Output tax due | the account the tax goes to when a payment is received, such as SKR03 1776 |
| Rate due | the rate stored on that account |
| Note | a note for the bookkeeping |

**Propose VAT transfer accounts** fills the table from the company's chart of accounts, recognised as for the [discount accounts](#setting-up-the-discount-accounts). It shows the rows it would add before adding them, adds nothing the person has not confirmed and never changes or replaces a row already in the table, nor proposes a pair one of whose accounts the table already names. A pair is proposed only when both its accounts exist in the company; the accounts the chart lacks are listed with number, name and the group they belong in, each with a button that opens a new Account form filled in with them, and the workbench creates no account itself. ERPNext's own SKR03 chart has no account of output tax not yet due; its SKR04 chart has them without an account type and without a tax rate. ERPNext's Account form shows the field Tax Rate on a saved account only when its Account Type is Tax, so such an account first gets the Account Type Tax and then its rate; a missing account opens as a new Account of type Tax.

| Rate | SKR03: not yet due → due | SKR04: not yet due → due |
|---|---|---|
| 19 % | 1766 → 1776 | 3816 → 3806 |
| 7 % | 1761 → 1771 | 3811 → 3801 |

No pair is proposed for the accounts not yet due of other rates or of tax not owed under section 13 (1) no. 1 (b) UStG (SKR03 1760, 1762, 1764, SKR04 3810, 3812, 3814): their due account is not settled. An invoice whose tax is on such an account is refused (`vat_transfer_account_without_pair`); a company that knows the pair enters it by hand. In other charts, the table is filled in by hand.

With ERP-Germany installed, the server checks the table when the settings are saved, also through the REST API, and says what is wrong and what to do:

| Rule | Why |
|---|---|
| While the company is taxed on payments received today, the table has at least one pair | without a pair the workbench cannot transfer the tax of any payment |
| A row names both accounts, two different ones | |
| Every account belongs to the company, is no group and is not disabled | as for the other accounts of the settings |
| Every account is a balance sheet account (Asset or Liability) and no bank, cash, receivable or payable account | it is an account of output tax; ERPNext's SKR04 chart gives these accounts no account type Tax |
| Every account has a tax rate, and both accounts of a pair the same | the rate of the pair is the rate whose share a partial payment contains, and a tax row of an invoice on the account not yet due is checked against it; the sentence says to set the Account Type of the account to Tax first, since ERPNext shows the field Tax Rate only then |
| An account is in one row only, in either column | a transfer must not go from one pair into another |

Without ERP-Germany the hidden table is not checked and its rows stay. When the workbench reads a row that no longer fits these rules, for example an account disabled since, it leaves it out, as it does with a discount account; a company left without a pair counts as one without VAT transfer accounts.

### Which bank dates it applies to

The [tax regime of the bank date](#taxed-on-payments-received) decides, for the preview, for posting, for assigning a voucher and for a confirmed rule proposal alike:

| Source | On the bank date | A payment to a sales invoice |
|---|---|---|
| ERP-Germany | Received Consideration | booked with the transfer, or refused with a sentence ([What cash accounting refuses](#what-cash-accounting-refuses)); without VAT transfer accounts refused as `vat_transfer_no_pairs` when it has tax to transfer |
| ERP-Germany | Agreed Consideration | booked as for every other company, with no transfer, whether the settings hold pairs or not |
| ERP-Germany | no row covers the day | refused as `vat_transfer_taxation_unknown` when the tax of the invoice stands on an account of a pair, since whether the payment makes it due is not known; otherwise booked as for every other company |
| ERP-Germany, too old or failing | unknown | the same, as `vat_transfer_app_too_old` or `vat_transfer_app_failed` |
| ERP-Germany that records the regime but cannot give the share of tax | Received Consideration | a payment with tax to transfer is refused as `vat_transfer_app_too_old` (it has no `erp_germany.vat_share`) or `vat_transfer_app_failed` |
| the box | ticked | booked as for every other company, with no transfer; the preview shows the note `vat_not_transferred` |
| the box | clear | booked as for every other company |

**Without ERP-Germany nothing is transferred.** The share of tax in a payment is computed in ERP-Germany, once for all apps that need it, and Bankbote has no rule of its own for it. A company taxed on payments received whose site has no ERP-Germany transfers the tax by hand, as before; the box steers the early payment discount only, and each payment from a customer says that the tax is not transferred.

**An invoice from a time taxed on agreed consideration** that is paid under received consideration has its tax on the due account already. The workbench refuses such a payment (`vat_transfer_due_account`); it is booked by hand.

**Before the first bank date taxed on payments received**, record the period in ERP-Germany, open the Reconciliation Settings of the company, press **Propose VAT transfer accounts** or enter the pairs by hand, check that the sales tax templates book on the accounts not yet due, and save; tick **Merge similar Account Heads** in ERPNext's Accounts Settings. `bench migrate` creates no account and no pair.

### What cash accounting refuses

The preview names the invoice and says why; each sentence ends with what to do. `post`, `post_many` and `draft` refuse the same and book nothing. Where the case is one the workbench does not book at all, the sentence says to book the payment with the transfer of its tax by hand in ERPNext and to reconcile it there in the **Bank Reconciliation Tool**: the workbench does not assign such a voucher either, its check `vat_transfer` fails with `vat_transfer_refused` ([Vouchers the workbench did not book](#vouchers-the-workbench-did-not-book)). How such a payment is booked is the company's decision with its tax advisor.

| Code | When |
|---|---|
| `vat_transfer_no_pairs` | the company is taxed on payments received and its settings have no VAT transfer accounts |
| `vat_transfer_taxation_unknown` | ERP-Germany records no tax regime for the bank date, and the tax of the invoice stands on an account of a pair |
| `vat_transfer_app_too_old`, `vat_transfer_app_failed` | the installed ERP-Germany has no tax regime or no share of tax, or raised an error when asked, and the tax of the invoice stands on an account of a pair |
| `vat_transfer_no_invoice`, `vat_transfer_payout`, `vat_transfer_journal_customer` | for a voucher another app describes: a customer's payment without an invoice, a payment to a customer, a line of a Journal Entry with a customer on a receivable account; the workbench offers no way to book them ([Interfaces](interfaces.md#book_voucherspec)). The first and the third also fail the check of a voucher booked elsewhere ([Vouchers the workbench did not book](#vouchers-the-workbench-did-not-book)) |
| `vat_transfer_unmerged` | the payment carries a transfer and **Merge similar Account Heads** is not ticked in the Accounts Settings, so ERPNext's bank reconciliation would never clear it ([What is booked under cash accounting](#what-is-booked-under-cash-accounting)) |
| `vat_transfer_unallocated` | the amount is more than the selected invoices: a payment that leaves credit with the customer (an overpayment, an advance) |
| `vat_transfer_account_without_pair` | a tax row of the invoice books on an account that is in no pair |
| `vat_transfer_due_account` | a tax row of the invoice books on a due account of a pair, such as an invoice from a time taxed on agreed amounts |
| `vat_transfer_row_kind` | a tax row of the invoice is not calculated on the net total |
| `vat_transfer_rate_differs` | the tax on an account not yet due, or on a line of the invoice, is not charged at the rate of its pair |
| `vat_transfer_credit_note` | a submitted credit note names the invoice, also one that keeps its own outstanding amount |
| `vat_transfer_several_rates_partial` | a partial payment of an invoice with tax at more than one rate |
| `vat_transfer_partly_taxed` | a partial payment of an invoice part of which is not taxed at the rate of its pair |
| `vat_transfer_beyond_tax` | the transfer would be more than the tax of the invoice not transferred yet, such as after many small part payments whose shares, rounded up, add up to the whole tax before the invoice is paid |
| `vat_transfer_earlier_without_transfer` | an earlier payment of the invoice does not carry the two rows of the transfer of its tax |
| `vat_transfer_earlier_not_exact` | an earlier payment of the invoice carries the two rows of a transfer, but not of its share of tax rounded to the cent, nor once of the rest of the tax of the invoice (the tax less the shares of the other payments, this one among them, rounded one by one, or less the share of what was left to pay, rounded; only when what is open now was reopened since by a cancelled payment, or is the voucher an assignment checks, since otherwise it was still open when that payment was booked; the workbench knows no order of the vouchers, so a cancellation before the earlier payments counts as well, and a cent can then stand with another payment while the transfers still add up to the tax), such as a part payment booked by hand with its share a cent off, or the payment that settled the invoice after several part payments of which more than one was cancelled since and only part of them is paid again. The workbench builds the rest of the tax only on such transfers; the sentence names the amount, says to correct a wrong transfer, and sends this payment, too, to a booking by hand and ERPNext's Bank Reconciliation Tool |
| `vat_transfer_unreconciled` | a submitted voucher's Payment Ledger Entry of the invoice is delinked, as after ERPNext's Unreconcile Payment |
| `vat_transfer_orphan_row` | a submitted payment carries a transfer row that names the invoice but does not settle it, as after Unreconcile Payment |
| `vat_transfer_unclear` | a transfer row of a payment that settles the invoice names none or several of its invoices |
| `vat_transfer_open_draft` | a draft payment carries a transfer row that names the invoice |
| `vat_transfer_opening` | the invoice is an opening invoice |
| `vat_transfer_rounding_adjustment` | the total of the invoice is rounded (`rounding_adjustment` is not 0); the sentence says to tick **Disable Rounded Total** on such invoices. ERPNext rounds a total to the smallest fraction of its currency, which is 0.01 for the euro as Frappe sets it up, so this happens only when the currency EUR of the site has another smallest fraction |
| `vat_transfer_write_off` | part of the invoice is written off |
| `vat_transfer_pos` | the invoice is a point-of-sale invoice |
| `vat_transfer_earlier_settlement` | a submitted voucher that is no Payment Entry settles the invoice in part, such as a Journal Entry |
| `vat_transfer_deductions` | the payment settles more of the invoice than it receives: a share settled in part by an adjustment, or a Payment Entry booked beside the workbench with deductions, such as an early payment discount or a fee kept back. The share of tax is taken from what is received, and whether a deduction lowers the consideration (section 17 (1) UStG) or is a cost of the company is not settled; the workbench books no deduction on a sales invoice under cash accounting |
| `vat_transfer_earlier_deductions` | an earlier Payment Entry of the invoice has deductions, so what it settled is not what it received, and the share of tax it transferred cannot be checked |
| `vat_transfer_foreign_currency` | the invoice is in another currency than the company. ERPNext books such an invoice on a party account in the company currency when **Allow multi-currency invoices against single party account** is ticked in its Accounts Settings; its outstanding amount is then in the company currency and the payment passes the currency checks of the allocation. Its amounts in the company currency stand at the exchange rate of the invoice, and which rate converts a consideration in another currency for the tax due on its receipt (section 16 (6) UStG) is not settled |

A row in another currency, or an invoice on a party account in another currency, is refused as before (`other_currency`).

Not settled, and therefore refused: a partial payment of an invoice with several rates or with a part not taxed at its rate; an overpayment, an advance, a credit note before or after the payment, a refund and a bad debt; a payment with deductions; an invoice in another currency; the due account of 1760, 1762 and 1764 (SKR04 3810, 3812, 3814); invoices from a time taxed on agreed amounts after a change to cash accounting; opening invoices; rounded totals; and the discount. Whether the day the amount is credited is the bank date of the row or its value date is not settled either; the workbench books on the bank date, as every voucher.

### Vouchers the workbench did not book

The workbench books the transfer only in the payments it books itself. It never adds a row to a voucher that someone else booked:

- **Assigning a voucher.** The preview of `assign_voucher` has the check `vat_transfer` for a Payment Entry or Journal Entry that settles a sales invoice with tax to transfer: `vat_transfer_carried` when the voucher carries the transfers the workbench would book for it, `vat_transfer_missing` when it does not, `vat_transfer_no_pairs` without VAT transfer accounts, `vat_transfer_refused` for a case the workbench books no transfer for ([What cash accounting refuses](#what-cash-accounting-refuses)), such as a Payment Entry with deductions, which settles more of the invoice than it receives: no voucher can pass the check then, so the sentence sends the person to ERPNext's **Bank Reconciliation Tool**, where such a payment is reconciled; `vat_transfer_date_differs` when it carries them but its posting date is not the bank date of the row, and `vat_transfer_unmerged` when it carries them but was booked without **Merge similar Account Heads**, so that the counter lines of its rows stand on the bank account apart from its own line: ERPNext's bank reconciliation would count it as more than it moves and leave the rest open for another bank transaction. Such a voucher is cancelled and booked again with the setting ticked. The date counts because the tax is due in the advance return period in which the payment is received (section 13 (1) no. 1 (b) UStG) and the workbench books the transfer on the bank date: a voucher with the right amounts on another day, such as a draft of the workbench whose Posting Date was changed before it was submitted, would move the tax into another period; it is cancelled and booked again on the bank date. A failed check stays in the preview with its sentence, and posting refuses it.
- **Assigning what a customer pays without an invoice.** On a bank date taxed on payments received, the check also fails for a voucher with which a customer pays something no sales invoice covers, for the reasons a voucher another app describes is refused: `vat_transfer_no_invoice` for a Payment Entry received from a customer that settles no sales invoice (an advance, also one allocated to a sales order), `vat_transfer_journal_customer` for a Journal Entry that credits a customer on a receivable account without a sales invoice, and `vat_transfer_unallocated` for a Payment Entry that settles a sales invoice with tax to transfer with only part of its amount. The workbench does not assign such a voucher, and there is no way to assign it there all the same: who has settled its tax reconciles it in ERPNext's **Bank Reconciliation Tool**. A payment to a supplier, a payout to a customer, a voucher without a customer and a payment of an invoice with nothing to transfer that leaves a rest pass as before, and so does every such voucher on a bank date taxed on agreed consideration or of unknown taxation.
- **Confirming a rule proposal.** Before it calls the provider's `confirm`, the workbench takes a savepoint; when the voucher the provider booked settles a sales invoice without its transfer, everything is rolled back to it, the provider's record of the decision included, and the answer is `vat_transfer_confirmed_without_transfer` (or `vat_transfer_no_pairs`, `vat_transfer_refused` for a case the workbench books no transfer for, `vat_transfer_no_invoice`, `vat_transfer_journal_customer` or `vat_transfer_unallocated` for what a customer pays without an invoice, or `vat_transfer_unmerged` for a voucher with its transfer booked without merged account heads) with the name of the voucher. The bank date is that of the bank transaction the provider reconciled the voucher with, as interface 1 says `confirm` does: a voucher with its transfer dated on another day is rolled back with `vat_transfer_date_differs`, one reconciled with no bank transaction, or with bank transactions of different dates, with `vat_transfer_no_bank_date`.
- **Payments booked elsewhere**, by hand, through the REST API or by ERPNext's Payment Reconciliation, are not checked when they are made. When the invoice is paid further in the workbench, an earlier payment without its transfer is refused (`vat_transfer_earlier_without_transfer`), and so is one whose transfer is not its share rounded to the cent, such as a part payment booked by hand with its share a cent off (`vat_transfer_earlier_not_exact`): every further payment of that invoice is then booked by hand as well.

**Undo** with `cancel` cancels the payment with its transfer, in the same savepoint: ERPNext reverses the tax rows of the Payment Entry with it, on the posting date or, with the immutable ledger, on the day of the undo. The account not yet due then holds the tax of the invoice again, and the invoice is open. The workbench reverses the booking as it was made; in which period a payment taken back reduces the tax due is not settled. `unlink` changes no voucher, as before.

**ERPNext's Unreconcile Payment** of a payment with a transfer leaves the Payment Entry and its transfer rows booked and takes away its allocation to the invoice. Whether the transfer is then to be reversed is not settled; the workbench refuses every further payment of the invoice (`vat_transfer_unreconciled`, `vat_transfer_orphan_row`) until that payment and its transfer are settled.

## Permissions

| Role | Settings | Page and its methods |
|---|---|---|
| Accounts Manager | read, create, change, delete, export | yes |
| Accounts User | read | yes |
| `Bankbote` (the service user of the connector) | none | refused |
| any other role | none | refused |

User Permissions on Company apply: a person restricted to one company sees only its settings, and the page offers only that company.

Every method of the page starts with one check, `bankbote.reconciliation.api.check_access(right, company)`: the person holds Accounts User or Accounts Manager; they have the right on Bank Transaction that the method needs (read to look, write to reconcile); and, if a company is named, they may read that company under their User Permissions. The role `Bankbote` holds read, create and submit on Bank Transaction, so the right on the DocType alone would let the service user in; the role check refuses it. The role `Bankbote` keeps exactly the permissions in [The role Bankbote](app.md#the-role-bankbote) and gets nothing to post with: ERPNext's posting functions require write on Bank Transaction, which it does not have.

### `GET /api/method/bankbote.reconciliation.api.context`

The header of the page. No parameters.

```json
{
  "message": {
    "companies": [
      {
        "name": "Bankbote Nord GmbH",
        "bank_accounts": [
          {
            "name": "Giro Nord - Bankbote Testbank",
            "label": "Giro Nord",
            "iban": "DE33 1234 5678 0000 0001 01",
            "icon": {"kind": "icon", "url": "", "name": "landmark", "text": "GN", "color": "pink"}
          }
        ]
      }
    ],
    "can_set_up": false
  }
}
```

`companies` is sorted by name, `bank_accounts` by label; `iban` is `null` for an account without one; `icon` is the reference to the icon beside the account ([Icons](#icons)). `can_set_up` is true when the person may create settings. A person without a role of the page gets 403 with the message that says which roles it is open to.

## What the workbench reads

The methods of the page are in `bankbote.reconciliation.api`; reading from the site is `bankbote/reconciliation/reading.py`. Every method starts with `check_access("read", company)`: a person without Accounts User or Accounts Manager, such as the service user with the role `Bankbote`, gets 403. A method that names a bank transaction looks it up with the person's permissions first and then checks its company; a transaction the person may not read is "not found". All read methods answer only `GET`.

Every query is limited to the company and runs through `frappe.get_list`, so the person's permissions and User Permissions apply: a person restricted to one company never sees a row, invoice, voucher or account of another. Three queries deliberately read without the person's permissions, because they only decide whether a row may be posted and hiding one of them would let the person book a row twice: the draft vouchers that reserve a row, the open assignments that hold it, and the rows that share its transaction id. They return names and notes, nothing else. A fourth decides whether a tax account may be a counter account: the tax templates of the company that name it (`reading.tax_template_of`), since a template hidden from the person would let the tax line of invoices be booked from the bank. It returns a template's name, nothing else.

A company is read only when its settings are enabled; otherwise the methods refuse with "The Reconciliation Workbench is not set up for …".

### What is read

| Fact | From the site |
|---|---|
| bank rows | submitted Bank Transactions of the company with an unallocated amount above 0, between the dates widened by the transfer window (so the counter leg of every listed row is there), at most 5,000; beyond that the note `too_many_rows` says how many rows the range has (a count query) and that the list counts and shows the first 5,000 by bank date |
| known and unknown | a field the site does not have, such as a field of the structured bank data on a site without it, is unknown ("Not known"); a field the site has without a value is known and empty |
| own bank accounts | Bank Accounts of the company marked as company account, disabled ones included; an account whose Bank Account No begins with `PAYPAL:` is the balance at a payment service |
| parties | Bank Accounts of enabled customers and suppliers whose IBAN is exactly a counterparty IBAN of the rows; one that names a company counts only for that company |
| open invoices | submitted Sales and Purchase Invoices of the company with an outstanding amount above 0, no credit notes, oldest first, at most 2,000 of each (note `too_many_invoices`) |
| posted vouchers | submitted Payment Entries and Journal Entries of the company without a clearance date that book on the ledger account of an own bank account, posted up to 60 days before or after, at most 200 of each (note `too_many_vouchers`) |
| data of the documents | for the documents of a detail only: e-invoices among their files (at most 15 files of the first 12 documents), the answers of a provider of document data, and the fields, lines and tax rows of the invoices ([The data of a document](#the-data-of-a-document)) |
| icons | per page, in a few queries and with the person's permissions: the `image` and the kind of person (`customer_type`, `supplier_type`) of the parties that appear on the page, the first image file attached to each bank of an own account, and the logo of the company; see [Icons](#icons) |
| IBANs of the payment service | learnt from the data: the counterparty IBANs of bank rows of the last 400 days paired with a service row by its bank reference, at most 2,000 rows; no query when the company has no account at a payment service ([details](reconciliation-matching.md#how-candidates-are-found)) |
| reserved | a draft Journal Entry whose reference number (`cheque_no`) or a draft Payment Entry whose `reference_no` is the name of the row; or, where the site has it, a field `reserved_voucher` another app may add to Bank Transaction |
| on hold | an open ToDo (Frappe's own assignment) on the row; its description is the note |
| possible duplicate | another submitted row of the same bank account with the same transaction id, except rows a person has settled as "not a duplicate" (tag `Not a duplicate`) |
| proposal | rows for which the optional provider of rule proposals has an open proposal; without a provider, none and no group |
| discount accounts | the table of the settings; a row that no longer fits its rules, or a second row for the same side and account, is left out |
| tax regime | with ERP-Germany, the rows of the table Tax Regime of the company that cover the range, from `erp_germany.identity.tax_regimes` once per request, whatever the number of rows and days; without ERP-Germany, the box "Taxed on payments received" of the settings ([Taxed on payments received](#taxed-on-payments-received)) |
| VAT transfer accounts | only for a bank date taxed on payments received or of unknown taxation, in one query with the accounts they name; a row that no longer fits its rules, or whose account is in an earlier row, is left out |
| transfer of output tax | for the preview of `pay_invoices` on such a bank date, for the chosen sales invoices: their totals with what puts them out of the first version (opening, point of sale, write-off, rounding, credit notes against them), their tax rows with the item-wise tax details, the Payment Ledger Entries of other vouchers against them with the state of their voucher, and the transfer rows of submitted and draft Payment Entries of the company on the accounts of the pairs that settle or name them; the same for the vouchers of an `assign_voucher` |
| early payment discount of an invoice | only for the invoices that need it: for the list and the detail, the invoices with one discount term whose outstanding amount less that discount is exactly the unallocated amount of a row in the range (at most 100 per request, note `too_many_discounts`); for the preview of `pay_invoices`, every chosen invoice with a discount term. Nothing is read when the settings have no discount account, except for a preview, which says why it books no discount. Read: the discount terms of the payment schedule with the grand total and the currency of the invoice; the tax rows (account, rate, whether the row deducts, charge type, category, withholding); the item-wise tax details (rate and amount per line and tax row); the lines with their income or expense account and its account number; the base rounding adjustment, a cash or non-trade discount, tax withheld, the cost centre; the credit notes against the invoice. The payment schedule, the tables and the credit notes of an invoice the person has read are read with the invoice's rights |

### `GET /api/method/bankbote.reconciliation.api.rows`

Parameters: `company`, `from_date`, `to_date` (bank dates), optional `bank_account`, `search`, `group`, `start`, `selected`. Returns the list view model (`groups`, `rows`, `notes`, `total`, `selected`): every group with its count and the number of open rows (`total`), all following the same filters (company, bank account, date range and search), so the counts add up to the total; the row view of the row named by `selected` with its current group, wherever it is listed, or `null` when it is no open row of the filters any more (the page then drops a remembered selection); and 50 rows of `group` from `start`, by default of the first group that has rows, ordered by bank date and then by name, oldest first; `start` pages through all of them. The counts cover every open row of the range: every row is ranked, through an index of the open invoices by number, amount, party and discount, so that a row is compared only with the invoices that can be its candidates, and for the group only the strong candidates are looked for. A reconciled row is never in the list. `search` matches a row whose amount equals it exactly, however it is written: with a sign, with the currency after it, with a decimal comma or point and with points or commas between thousands (`money.searched_amounts`; `1.234` can mean either and matches both), or whose description, reference, counterparty, party or name contains it, ignoring case. The counts follow the filters.

### `GET /api/method/bankbote.reconciliation.api.row`

Parameter: `bank_transaction`. Returns the detail view model with the ranked candidates and their reasons, the kinds of voucher without a candidate, the notes, the vouchers already reconciled with it (`vouchers`, each with `created_here`), the group of the list the row is in now (`group`, `null` once it is reconciled, so the page drops it from the list), and `row_version`. Each candidate that is an invoice, Payment Entry or Journal Entry, and each reconciled voucher the person may read, carries its `attachments`: the files attached to it, newest first, at most five, each with file name, URL as Frappe serves it, mime type, size and the kind `original`; a document without a file gets its print as PDF through Frappe's `download_pdf`, of the kind `print`, which is not the original: a Sales Invoice with `doctype` and `name` only, so in the site's default print format; a Purchase Invoice, Payment Entry or Journal Entry with `format=Standard` and `no_letterhead=1` as well, so in Frappe's generic format without letterhead, whatever default the site has set. Frappe 16 resolves `format=Standard` to its generic print and passes `no_letterhead` on to the print view, which leaves out the letterhead; without `language` the print is in the language of the person reading. A print also carries `facts`, the key facts of its document as fields (`fieldname`, `label`, `kind` of `text`, `date` or `amount`, `value`), with `currency` for the amounts; the fields are read with one query per kind of document among those without a file, and an original carries none. Frappe serves a private file only to a person who may read the document. The files of all documents of a detail cost one query. Each also carries `data`, the data of its document as [The data of a document](#the-data-of-a-document) describes it, or `null`.

### `GET /api/method/bankbote.reconciliation.api.preview`

Parameters: `bank_transaction`, `kind`, `choice` (JSON). Returns the preview view model with `checks` and `preview_digest`, and writes nothing. A choice that cannot be shown is a normal answer `{"ok": false, "reason": "<code>", "message": "<translated sentence>"}`.

| `kind` | `choice` | Preview |
|---|---|---|
| `assign_voucher` | `{"doctype", "name"}`: a submitted Payment Entry or Journal Entry of the company | the voucher, what of it is still unallocated on the bank's ledger account (as ERPNext computes it) and what goes to the row |
| `pay_invoices` | `{"invoices": [{"doctype", "name"}, …]}` in the chosen order, and optionally `"late_discounts": [name, …]`, chosen invoices whose discount the person takes [after its period](#after-its-period), each once | a Payment Entry: each invoice at most its outstanding amount, the rest as unallocated credit of the party; when the amount is exactly the outstanding amounts less the [early payment discounts](#early-payment-discount) the invoices allow on the bank date, the invoices are settled in full with the deduction lines of the discounts (`discounts` of the preview), and an invoice that stays partly open says in a note why it gets none; for a company taxed on payments received, the transfer of the output tax of each sales invoice as lines and sentences ([Cash accounting](#what-is-booked-under-cash-accounting)), or the refusal of the transfer |
| `bank_entry` | `{"account", "remark"?}` | a Journal Entry (Bank Entry) of the unallocated amount against the account; the kind of the preview is `counter_account` |
| `bank_fee` | `{}` | the same against the fee account of the settings |
| `transfer_leg` | `{"counter_row"?}` | the same against the transit account, naming the other leg when given |

| `reason` | When |
|---|---|
| `unknown_kind`, `invalid_choice` | a kind the page does not offer, a choice without what the kind needs |
| `no_invoice`, `invoice_twice`, `wrong_direction`, `other_currency`, `nothing_outstanding`, `several_parties`, `several_party_accounts`, `amount_used_up` | the selection of invoices, see [Allocation](reconciliation-matching.md#allocation-of-a-payment) |
| `invoice_not_open` | an invoice that is not submitted, paid, a credit note, of another company or not readable |
| `voucher_not_found`, `voucher_not_on_account`, `voucher_wrong_direction`, `voucher_used_up`, `voucher_already_assigned` | the voucher to assign |
| `no_fee_account`, `no_transit_account` | the settings lack the account |
| `account_not_found`, `account_not_postable`, `account_not_a_counter_account`, `account_in_another_currency` | the account of a bank entry: not of the company or not readable; a group or disabled; a receivable, payable, bank, cash or stock account; another currency |
| `tax_account_of_a_template` | the account of a bank entry is a tax account that a tax template of the company names: the workbench books no tax of its own, an expense with input tax is entered as a paid purchase invoice. A tax account no template uses, such as SKR03 1780 or 1741 for a payment to the tax office, is a counter account |
| `counter_row_not_found` | the other leg is not a submitted row of the company the person may read |
| `row_reconciled` | nothing is left to reconcile |

The checks of a preview: the **period** (not for an assignment, which posts nothing) is open by ERPNext's three locks, the **row** is free (not a possible duplicate, not on hold, not reserved), and the **currency** of the row is that of the company. A check that fails stays in the preview with its sentence; posting refuses it.

### `GET /api/method/bankbote.reconciliation.api.transit`

Parameter: `company`. Returns the transit view model: the balance of the transit account per currency from the General Ledger, and the legs still open on it among its latest 500 lines (note `too_many_legs`), paired with the transfer window of the settings. Without a transit account, an empty view with the note `no_transit_account`. The person needs read on GL Entry.

### Cost

Each method costs a fixed number of database queries, whatever the number of rows, invoices or vouchers; the limits above keep every query bounded. Measured on a site (`test_reconciliation_reading.py` checks that the list costs the same for 3 and for 33 rows):

| Method | Queries |
|---|---|
| `rows` | 17, one more (a count) when the range has more than 5,000 open rows (one fewer per party type no row's IBAN belongs to; one more with a payment service account); with discount accounts in the settings, up to two more for the discount terms (one per kind of open invoice), and up to five more per kind of invoice with an invoice whose amount less its discount a row pays |
| `row` | 19 to 20, one of them for the attachments of every document, plus two for each voucher already reconciled with the row; the same additions for discounts as `rows`; for the data of the documents three more per kind of invoice among them (fields, lines, tax rows), and one for each file read as an e-invoice candidate, at most 15, whatever the number of candidates. The reading of the files from disk and the calls of a provider are no queries |
| `preview` | 12 to 13; for `pay_invoices`, one more per kind of invoice chosen, and five more per kind with a chosen invoice with a discount term; for a bank entry on a tax account, up to three more (the tax templates that name it) |
| `transit` | 5 |

The table of discount accounts costs one query in every method (the settings are read with it). The details of any number of invoices cost the same five queries per kind of invoice (`test_reconciliation_discount_site.py` checks that the list costs the same for 2 and for 12 rows paying an invoice less its discount). With ERP-Germany, the tax regime of the company costs one call to ERP-Germany for the range, whatever the number of bank dates (`test_reconciliation_tax_regime_site.py` checks it for 2 and for 12 days).

The candidates are compared in memory, each row only with the invoices the index gives it. On a test site with 1,500 open rows and 1,500 open invoices, the list took about 0.15 s for two months (226 rows) and 0.36 s for 400 days (1,500 rows), and a detail about 0.05 s; before the index, the same list for 400 days took about 4.2 s.

## Icons

A small icon stands beside every bank transaction and every own bank account, so that a long list can be scanned: in the list, in the head of the open transaction, beside the party of a candidate and in the large view of a document, and beside the bank account in the header. The server decides what it is and sends it as the key `icon` of a row, of a candidate and of an account of the header; the page draws it and decides nothing. An icon is decoration: the name stays in the text beside it, so it is hidden from screen readers and is no stop of the keyboard, and it is 16 pixels (24 in the head of a transaction) so that a row keeps its height.

### The reference

| Key | Value |
|---|---|
| `kind` | `image`, `icon` or `initials` |
| `url` | for an image, a file of the site (`/files/…` or `/private/files/…`); `""` otherwise. Nothing else is ever sent, so the page makes no request to any other address |
| `name` | for an icon, the symbol of the desk's own icon set, drawn like any desk icon; `""` otherwise |
| `text` | up to two letters, the first letters of the first two words of the name; `""` without a name. An image carries them too, for the page to fall back to when the file does not load |
| `color` | a stable key from the name: `blue`, `green`, `yellow`, `orange`, `red`, `purple`, `pink` or `cyan`; the page gives the initials the desk's colour of that name |

### Where it comes from

For the counterparty of a row, the first hit wins:

1. **The image of the party.** The party ERPNext's own matching set on the row (`party_type`, `party`) or, without one, the one customer or supplier whose Bank Account carries the counterparty IBAN: its `image`. Without an image, and only for a party that is a company, the logo cached for the domain of its `website` (provider switched on). For a transfer between own accounts (the counterparty IBAN is that of an own account), the logo of the company.
2. **A brand.** The text of the counterparty is normalised and looked up in the table of brand aliases ([below](#the-table-of-brand-aliases)). A brand shows the logo that the provider job cached for its domain, if the operator switched a provider on and the job has found one ([Logos from an outside service](#logos-from-an-outside-service)); else the icon of its category, or, for a brand without one, the initials and colour of its display name. A party that is a natural person (customer or supplier of the type Individual) is never looked up.
3. **The category of the row**, where it has a kind without a brand:

| Category | Icon | Recognised by |
|---|---|---|
| `transfer` | `arrow-left-right` | the counterparty IBAN is that of an own account |
| `fee` | `receipt-cent` | the fee row of a payment service; business transaction code 806 to 811; or the word Entgelt, Gebühr, Gebühren, fee or fees in the transaction type |
| `payroll` | `banknote` | purpose code `SALA`; business transaction code 153, 157 or 819 |
| `tax` | `landmark` | purpose code `TAXS`; business transaction code 156 or 837 |
| `authority` | `landmark` | the counterparty's name has a word such as Finanzamt, Hauptzollamt, Stadtkasse or Amtsgericht (`AUTHORITY_WORDS` in `icons.py`); a public authority is never a brand |
| `interest` | `percent` | purpose code `INTE`; business transaction code 812, 814, 815 or 817; or the word Zins, Zinsen or interest in the transaction type |
| `debit_return` | `undo-2` | business transaction code 108 or 109; or the word Rücklastschrift, or "return" and "debit", in the transaction type |
| `card` | `credit-card` | business transaction code 006, 106, 107 or 182; or the word Kartenzahlung, girocard, Debitkarte or Kreditkarte in the transaction type |
| `payment_service` | `wallet` | any other row on the balance at a payment service |

   The first signal in this order decides: a transfer between own accounts, the fee of a payment service, the purpose code, the business transaction code, the name of an authority, then the words of the transaction type. The words are those a bank writes in its own name for the kind of transaction (`transaction_type`); they are compared whole, in lower case with umlauts spelled out.

   **Business transaction codes (GVC).** `bankbote_transaction_code` holds the bank's three-digit code. Only a code of exactly three digits counts (a PayPal T-code never does), and only the codes that name one of the kinds above (`TRANSACTION_CODES` in `icons.py`); the codes of ordinary transfers, direct debits and standing orders say nothing about the kind and are not used. The codes and their names are those of the banking industry's list: Die Deutsche Kreditwirtschaft, *Anlage 3 der Schnittstellenspezifikation für die Datenfernübertragung zwischen Kunde und Kreditinstitut gemäß DFÜ-Abkommen – Spezifikation der Datenformate*, version 26.11 of 9 April 2026, valid from 15 November 2026, *Anhang 1 – Mappingtabelle DK-Geschäftsvorfallcodes GVC auf ISO BTC*, sheet "GVC ► ISO BTC" (published on <https://www.ebics.de/de/datenformate>). The names there: 153 and 157 "SEPA Credit Transfer (Instant) (Einzelbuchung-Haben, Lohn-, Gehalts-, Rentengutschrift)", 819 "Bezüge", 806 "Porto/Zustellgebühren", 807 "Preise/Spesen", 808 "Gebühren", 809 "Provisionen", 810 "Mahngebühren", 811 "Kreditkosten" (and their refunds, "Erstattung von …"), 812 "Stundungszinsen", 814 "Zinsen", 815 "kapitalisierte Zinsen", 817 "Zinsberichtigung", 108 and 109 "SEPA Direct Debit (Soll, Rückbelastung, B2B / Core)", 006 "Kreditkartenabrechnung", 106 and 107 and 182 "SEPA Cards Clearing" and the direct debit generated by a card at the point of sale, 156 "Überweisung öffentlicher Kassen", 837 "Umsatzsteuer". A new version of the list can add codes; check a code there before it goes into `icons.py`.
4. **Initials** of the counterparty's name (of the party's name when the bank gave none), on a colour that is the same for the same name. A row without any name shows the neutral icon `building-2`.

A candidate shows the image of its party, else the initials of its name. The brand and the category are not looked up for candidates.

For an own bank account: the first image file attached to the account's ERPNext `Bank` (a File with `attached_to_doctype` Bank, in the order they were attached, no new field), else the logo cached for the domain of the bank's `website` (provider switched on), else the generic bank icon `landmark` when the account names a bank, else the initials of the account.

All of it is read once per page and not per row: two queries (customers and suppliers) when a party appears, one for the files of the banks, the logo of the company and, only when a provider is switched on, one for the cached logos of the company. The number of queries does not depend on the number of rows (`test_reconciliation_reading.py`, `test_reconciliation_logo_site.py`). Every read goes through `frappe.get_list`: a person who may not read a party gets its initials and never its image. An image the page cannot load is replaced by the initials.

The images are the operator's own: the logo of a customer or supplier and a file attached to a Bank are what the operator uploaded, and the operator is responsible for the right to use them. The app ships no artwork. It makes no request to any outside service unless the operator chose a logo provider.

### The table of brand aliases

The step 2 above needs a table of aliases, which the app reads from the data file `bankbote/reconciliation/brand_aliases.json`. It holds about 230 brands that a German business meets in its bank texts: food retailers and discounters, drugstores, DIY and electronics chains, online shops and marketplaces, payment services, parcel, rail, telecom and energy companies, fuel stations, insurers, the large banks and the savings-bank and cooperative groups, and software and cloud subscriptions. It is **data only**: real brand names, the text patterns under which they appear in a bank text, and the brand's official domain. The repository ships no logo and no other artwork of any brand. Public authorities are not in it; they get a category icon. A table that is not valid is refused as a whole by `brands.parse`, and the tests load the shipped file.

```json
{
  "aliases": [
    {"brand": "examplemarkt", "name": "Examplemarkt", "category": "retail", "names": ["Examplemarkt", "Example Markt"], "domain": "examplemarkt.example"}
  ]
}
```

- `brand`: a unique key of lower-case letters, digits and single hyphens; it also fixes the colour of the initials, so that the spellings of one brand look alike.
- `name`: the display name, whose initials are drawn for a brand without category.
- `category`: `null`, a category of the table above, or the kind of business of the brand: `retail` (`shopping-cart`), `online` (`shopping-bag`), `delivery` (`truck`), `utility` (`zap`), `fuel` (`fuel`), `insurance` (`shield`), `bank` (`landmark`), `rail` (`train-front`), `telecom` (`smartphone`), `software` (`cloud`); a payment service has the category `payment_service`.
- `names`: one to four words each, as the brand appears in a bank text, including terminal spellings such as "Lidl sagt danke". A name matches where its words follow each other in the counterparty text after normalising; the longest name wins, and two brands whose names of the same length both match give no match at all.
- `domain` (optional): the official host name of the brand, from its own website. It is the only thing that is ever sent to a logo provider. The tests check its syntax and that no two brands share one.
- `overlaps` (optional): the keys of brands whose names contain a name of this brand or the other way round. The tests refuse a name that lies inside the name of another brand unless the pair is declared.

Normalising lower-cases the text, spells umlauts out, removes accents and punctuation, and drops every word with a digit (store, terminal and reference numbers) and the words of the noise list in `brands.py` (such as Kartenzahlung, Lastschrift, "sagt danke" and Filiale). **Names with digits or an ampersand.** A name that an entry declares with a word that mixes letters and digits (`N26`, `Check24`, `1Password`) or has an ampersand (`1&1`, `H&M`) is matched exactly as declared, against the words of the text with their digits kept (`literal_words` in `brands.py`) and only as a whole word: `N26` is found in `N26 Bank` and `KARTENZAHLUNG N26 4711`, not in `RE2026N26001`, `N2600` or an IBAN, and `1&1` not in `11&1`, `1 1` or an amount. A pure number in a name is still dropped, as before. Both kinds of names compete by length like any other.

Keep names short and specific: a name of one common word matches every text that contains it; the tests refuse a single-word name of fewer than three letters (two for a name with a digit or an ampersand) or one of a list of common words.

**A payment service and its merchant.** A row paid through a payment service names the service, often followed by the merchant, such as `PAYPAL *LIEFERANDO`. Brands of the category `payment_service` count only when no other brand is found in the text: the merchant's brand wins over the service's. Two merchants in one text are still ambiguous and match nothing.

**Data from the brand's own site.** Each domain was checked against the brand's own website on 1 December 2026: the domain answers over HTTPS and its page, after redirects, carries the brand's name (a brand whose domain now redirects to another company's site was left out). Nobody should add a domain from memory; look at the site. The statement texts of a few vendors come from their own help pages (Google Pay and Workspace help for `GOOGLE *GSUITE_…`, `GOOGLE *CLOUD_…` and `GOOGLE *ADS…`, the Dropbox, GoDaddy, Shopify and Proton help pages); most vendors publish none, and their entries then carry the company name only, which is what a card text starts with. A brand renames, merges or sells its domain over time, so the list needs a look now and then.

### Logos from an outside service

By default the workbench shows no logo of a brand and **makes no request to anybody**. An operator can switch on one outside service, Logo.dev (`logo_provider` in the Reconciliation Settings of the company, with the secret key in `logo_provider_key`), so that brands, companies and banks show their logo. What happens then:

- **What is sent.** Only a domain, such as `example.com`: in the address of one request per domain, to `api.logo.dev`, with the secret key in the `Authorization` header (and the address of the file that the answer names, without the key, to the host in that address). Never a counterparty name, account number, IBAN, amount, purpose text or description. The domain comes from the alias table (the brand recognised in the name of a recent transaction), from the `website` of a customer or supplier that appears on a recent transaction and is a company, and from the `website` of a Bank linked to a company bank account. The website of a person (a customer or supplier of the type Individual) is never used, and a person's name is never looked up as a brand.
- **When.** Never in a page request. The scheduled job `bankbote.reconciliation.logo_job.run` (every hour, long queue) works per company with a provider and a key. It collects the domains of the last 90 days that have no cached logo and no recent miss, asks for at most 50 of them per run, one at a time with at least 1.5 seconds between two requests (40 a minute, below the provider's published 100 API requests per minute) and a timeout of 15 seconds, and never raises: an error is counted, a refusal of the provider (key refused, credits used up, rate limit) ends the run, and a log line names the kind of error, never the text of it and never the key.
- **Where it is kept.** As a private File attached to the company's Reconciliation Settings, named `bankbote-logo-<domain>.<png|jpg|webp>`. A domain for which the provider has no logo is kept as a File `bankbote-logo-miss-<domain>.txt` and not asked again for 30 days. Both are ordinary files of the site: they are in its backups, and a person can read them only if they may read the settings. The page shows them with the same `/private/files/…` reference as any image, so it still makes no request to anybody else. Only a PNG, JPEG or WebP file of at most 256 KiB is stored.
- **The key.** It is read from the Password field with `get_password`, put in the header of the lookup only, and never logged or sent to a browser.
- **The form** shows how many logos are cached, how many domains had no logo and when the job last ran.

**The provider's terms are the operator's responsibility.** The free plan ("Community") of Logo.dev requires a visible link back to Logo.dev, such as "Logos provided by Logo.dev", on the production site of a commercial project, on a public page that needs no login; a paid plan needs none. The app cannot show such a link on a page behind a login and does not try to; the operator decides whether the terms apply to them and keeps to them. Logos remain the property of their owners and identify a brand; they are not an endorsement.

**What the app relies on, from the provider's own pages** (read on 1 December 2026):

| Fact | Source |
|---|---|
| The secret key `sk_` goes with `Authorization: Bearer` to `GET https://api.logo.dev/v2/brands/logo?domain=<domain>`, server side only; a publishable key `pk_` is refused with 401. The answer is JSON with `data.url` (a temporary signed download address, valid about 24 hours), `data.etag` and `data.source.format`; 202 means the brand is still being indexed (try again later, not billed), 404 that there is no brand or no logo, 402 no credits, 429 too many requests | <https://www.logo.dev/docs/api-reference/logos/get-a-logo.md> |
| Every plan may store what the API returns and serve it from its own storage; to keep a logo file, use the API, **not the CDN**: "Don't download from the CDN to build your own copy" | <https://www.logo.dev/docs/platform/self-hosting.md>, <https://www.logo.dev/pricing> (FAQ) |
| The download address accepts `format` (`png`, `jpg`, `webp`) and `size` (default 128, at most 800); the app asks for a 128-pixel PNG. Downloads do not count as CDN requests | <https://www.logo.dev/docs/brand/introduction.md> |
| 100 API requests per minute on the free plan, 5 open at once; a 429 names the seconds to wait. A client timeout of at least 15 seconds | <https://www.logo.dev/pricing>, <https://www.logo.dev/docs/platform/rate-limits>, <https://www.logo.dev/docs/brand/introduction.md> |
| The logo route costs 2 API credits, once per brand domain per 24 hours; a 404 or 202 is not billed. The free plan includes a monthly credit allowance (see the pricing page) | <https://www.logo.dev/docs/platform/credits.md> |
| Attribution: a commercial project on the free plan keeps a link to logo.dev on its production site, on a public page; any link to `logo.dev` counts | <https://www.logo.dev/docs/platform/attribution> |
| Fair use: showing logos in an application next to customer records is fair use; a service that fetches CDN images and passes them on, bulk scraping for redistribution and reselling are not. Logos remain the property of the trademark owners and are used to identify a brand, not to imply endorsement | <https://www.logo.dev/docs/platform/fair-use.md> |
| Terms of service: the company "merely provides access" to third-party IP "without granting of a license thereto"; a data processing agreement is available | <https://www.logo.dev/terms> |

What the pages do not say, and the app therefore does not assume: which host serves the download addresses (the app accepts any HTTPS host name, never an IP address, a port or a user name, and sends no key to it), and how many credits the free plan includes per month.

## Rule proposals

The workbench works completely on its own. Another app may add **rule proposals**: an app that keeps rules that propose a voucher for a bank transaction, such as [Automatisierungsbote](https://github.com/encircle360-oss/automatisierungsbote), and a person confirms or rejects such a proposal on the page. Bankbote imports nothing of such an app and decides only by a hook; it speaks to the provider through **interface 1**. The authoritative definition of interface 1, with every function, every key of its answers, the refusal codes, the transaction semantics and a fake provider for tests, is [Interface for the Bankbote reconciliation workbench](https://github.com/encircle360-oss/automatisierungsbote/blob/main/docs/en/bankbote-interface.md) in the Automatisierungsbote repository. This section describes what Bankbote does with it.

**State of this version:** the server side is complete (`bankbote/reconciliation/providers.py`, `provider_api.py`, `provider_contract.py`) and wired into the methods of the page: the list, the detail and the preview show the state and the group "Proposal of a rule" when a usable provider is installed, a posting by hand is recorded with `record_manual`, and an undo with `record_undo`. Without a provider nothing changes. The page shows the proposals with Confirm and Reject ([Working with the page](#working-with-the-page)).

### The hook

A provider app names one object in its `hooks.py`, as Automatisierungsbote does:

```python
bankbote_reconciliation_providers = ["automatisierungsbote.integrations.bankbote.PROVIDER"]
```

Bankbote reads `frappe.get_hooks("bankbote_reconciliation_providers")` on every call and resolves the entry with `frappe.get_attr`. Without Bankbote nobody reads the hook, so the entry costs the provider app nothing. The object has the functions of [interface 1](#interface-1-in-short). They are Python calls in the same process and the same request, not methods of the desk or of REST.

### When one row fails

The list and the detail ask the provider for proposals with the same function. When a call fails, the workbench asks again in halves, so that a row the provider cannot answer for costs only itself: every other row keeps its proposal in the list and the detail alike, and the list says how many rows went without (`proposals_incomplete`). A row's group and the chip of a proposal on it come from the same answer: `row.state` and `row.group` say where it is, `row.has_proposal` whether a proposal waits for it.

### When the workbench uses a provider

| Situation | What the workbench does |
|---|---|
| No app names an entry | Manual operation, no notice. The group "Proposal of a rule" is not shown. |
| More than one distinct entry | Manual operation with a notice that asks the administrator to keep one of the apps. A row has at most one proposal of one provider, so the workbench does not merge two. |
| The entry cannot be resolved, `describe()` raises or does not answer `app` (a non-empty text) and `interface` (an integer) | Manual operation with a notice that the app does not say which interface it speaks. |
| `interface` is not one this Bankbote supports (today only `1`) | Manual operation with the notice "The app *app* speaks interface *n* for rule proposals, this Bankbote knows 1: update one of the two apps." No half proposals. |
| A call raises, or its answer does not have the shape of interface 1 (a key missing, a value of another type, a row that was not asked for) | A notice and manual operation for this request; booking by hand stays possible. The answer is never passed on. What the call wrote is rolled back to a savepoint taken before it. The failure goes to the Error Log with the title "Bankbote: the provider of rule proposals failed". |
| `record_manual` raises or does not answer in its shape | The booking by hand is not made: the caller rolls it back (see below). |

The workbench checks `describe()` on every call, so updating either app takes effect with the next request. Keys of an answer that interface 1 does not name are dropped before the page sees it.

### What the workbench calls, and when

| Call | When |
|---|---|
| `describe()` | before every use of the provider |
| `proposals(bank_transactions)` | when the page lists or shows rows, with the names of the rows, in calls of at most 200 names |
| `confirm(decision, preview_digest)` | when a person confirms a proposal on the page |
| `reject(decision, reason)` | when a person rejects a proposal with a reason |
| `record_manual(bank_transaction, result, shown)` | after a person posted or assigned a voucher by hand and reconciled it, in the same transaction |
| `rule_draft(decision)` | when a person asks for a rule made from a decision |
| `record_undo(bank_transaction, result, reason)` | after a person undid a voucher of a row, in the same transaction, only if the provider offers this optional function (see below) |

### Interface 1 in short

The [definition of interface 1](https://github.com/encircle360-oss/automatisierungsbote/blob/main/docs/en/bankbote-interface.md) is authoritative; this is a summary.

| Function | What it does | Answer |
|---|---|---|
| `describe()` | names the app, its version and the interface it speaks; may add `functions`, the names of the functions it offers | `{app, version, interface}` |
| `proposals(bank_transactions)` | reads the open proposals of at most 200 rows | `{ok, rows: {name: proposal or None}}`; a proposal has its decision, rule, preview digest, headline, voucher as debit and credit, reasons, notes, checks and what the person may do |
| `confirm(decision, preview_digest)` | posts the voucher of a proposal exactly as it was shown | `{ok, decision, voucher: {doctype, name}}` |
| `reject(decision, reason)` | rejects a proposal; nothing is posted | `{ok, decision}` |
| `record_manual(bank_transaction, result, shown)` | records a booking by hand with what the person was shown | `{ok, decision, created}`; raises when it cannot record |
| `rule_draft(decision)` | saves a draft of a rule made from a decision | `{ok, rule, notes}` |
| `record_undo(bank_transaction, result, reason)` | optional: records that the person undid a voucher, with the reason | `{ok, decision}`; raises when it cannot record |

Every function runs in the person's request and transaction, checks the person's rights itself and never commits or rolls back the transaction. A refusal is `{"ok": False, "reason", "message"}` and has changed nothing; `record_manual` and `record_undo` raise instead.

### What Bankbote does with the answers

- **Shapes.** Every answer is checked against the shapes of interface 1 before it is handed on (`provider_contract.py`). Keys the interface does not name are dropped, so the page gets only the keys of interface 1; a refusal with a code Bankbote does not know is passed on with its message. Within interface 1 an answer may gain keys; anything else needs interface 2.
- **Optional functions.** `record_undo` is called when the provider names it in the `functions` of `describe()`, or, when it names no functions, when the provider object has the method. A `functions` that is not a list of names is ignored like any unknown key.
- **What the person was shown.** For `record_manual`, Bankbote builds `shown` from the candidates of the detail view within the limits of the interface: at most 50 candidates in the order of the page, where chosen candidates further down take the last places (of more than 50 chosen ones, the first 50 are kept); at most 20 reasons each, as the person read them, a longer sentence shortened to 500 characters with "…"; `chosen` is the index of the one candidate chosen (the voucher assigned), the list of the indexes in the order of the page when several were chosen (invoices paid together), or None for a posting to an account; and the digest of the preview the person saw.
- **Fail closed.** When `record_manual` or `record_undo` raises or answers without its shape, or the provider names `record_undo` but does not have it, Bankbote raises `NotRecorded`: a `frappe.ValidationError` with `reason` `not_recorded` and a message that starts "Nothing was booked, because the app that provides rule proposals could not record the booking" and ends with the provider's sentence when it gave one. The code that posted or undid rolls its change back, for example to the savepoint it took before, so that no voucher stands, and no undo happens, without its entry in the provider's log. The one exception: `record_undo` refusing with `not_recorded_by_hand` (no booking by hand of that voucher was recorded) is nothing to tell; `after_undo` then returns None and the undo goes on.
- **Cash accounting.** For a company taxed on payments received, a confirmed proposal whose voucher settles a sales invoice without the transfer of its output tax is rolled back with the provider's record and refused as `vat_transfer_confirmed_without_transfer` (or `vat_transfer_no_pairs`, `vat_transfer_refused`, `vat_transfer_unmerged`, `vat_transfer_date_differs`, `vat_transfer_no_bank_date`, `vat_transfer_no_invoice`, `vat_transfer_journal_customer` or `vat_transfer_unallocated`); Bankbote never adds a row to the provider's voucher ([Vouchers the workbench did not book](#vouchers-the-workbench-did-not-book)).

### The methods of the page

Each starts with `check_access` (read to look; write to confirm and reject). The provider then checks the person's rights itself; a person without the role the provider requires gets its refusal, whose sentence the page shows. A provider the workbench cannot use answers `{"ok": false, "reason": "provider_unavailable", "message": …}` with the notice of the table above, or "No app that provides rule proposals is installed …" when there is none; a failed call answers `provider_failed`.

| Method | HTTP | Right | Answer |
|---|---|---|---|
| `bankbote.reconciliation.provider_api.status()` | GET | read | `{"available": bool, "interface": int or null, "message": str or null}`: `available` is true only for a provider of interface 1; `interface` is the one the provider said; `message` is the notice when there is a provider the workbench cannot use |
| `…provider_api.proposals(bank_transactions)` | GET | read | `bank_transactions` as a JSON list of names, any number of them; the answer of `proposals` above, merged from calls of 200 names. Anything but a list of names is refused with `invalid_input` |
| `…provider_api.confirm(decision, preview_digest)` | POST | write | the answer of `confirm` above |
| `…provider_api.reject(decision, reason)` | POST | write | the answer of `reject` above |
| `…provider_api.rule_draft(decision)` | POST | read | the answer of `rule_draft` above; it changes no bank transaction, and the provider decides who may write rules |

Every method of the page (`rows`, `row`, `preview` and every write) takes the provider once per request as `providers.proposal_lookup()`, a `reading.Proposals`: `reading.NO_PROPOSALS` without a provider the workbench uses (no group "Proposal of a rule"), otherwise available with a look-up that gives the names of the rows with an open proposal, asked in calls of at most 200 names. When a call fails or is refused, the look-up gives no row, so every row is reconciled by hand in this request; the page learns why from `provider_api.proposals`, which then answers `provider_failed` with the notice.
## The data of a document

A document shown beside the booking has two views, which the person switches: its **data**, laid out like an invoice sheet, and its **image**, the original file or the print as before. The toggle "Data | Image" (*Daten | Belegbild*) is in the head of the document pane, in the large view too; the key `m` switches, and the choice is remembered per person in the browser, like the width of the document. The data is first when the document has the data of an e-invoice; for every other document the image is first, and the person turns to the data when it helps. A document without data has the image only, and the Data button says why it is off.

The sheet shows what the source gives, and leaves out what it does not give: the head (type, number, dates, references, the invoices it refers to), the seller, the buyer and, when there is one, the payee with their identifiers, the lines as a table (position, item, quantity and unit, unit price, VAT, net amount), the allowances and charges, the VAT breakdown per rate beside the totals (net, VAT, gross, prepaid, amount due), the payment (means, reference, terms, due date, early payment discounts, the account to pay to with IBAN in groups of four, BIC and holder, or the mandate, creditor identifier and debited account of a direct debit) and the notes. Amounts are right-aligned in the currency of the document, long item descriptions wrap, and no number or IBAN is cut. A line above the sheet says where the data comes from, and for the data of an e-invoice also where the posted document says something else.

### Words, not codes

The sheet shows the country by its name in the person's language ("Deutschland"), resolved once per request with one query on the site's `Country` documents (a Country is named by its English name and carries its `code` in lower case, `frappe/geo/doctype/country/country.json`; the name is translated like any desk text), with the code as the tooltip. The VAT category is shown by its word only where it is not the standard rate (reverse charge, exempt, intra-community supply, zero rate, not subject …), never for the standard rate; in the VAT breakdown the row says "Standard rate" and no letter. An identifier given as "scheme: value" (`legal_id`, `identifiers`) is shown without its scheme prefix, which stays in the data and is the tooltip; the schemes `0088` (GLN), `0060` (DUNS) and `0204` (Leitweg-ID), whose names need no translation, label the value with that name instead of "Identifier". The endpoint of an electronic address is not shown. Long item descriptions, notes and payment terms show three lines with "Show all"; numbers are never shortened. The breakdown of the VAT stands beside the totals where both fit whole and the totals stand below it otherwise, so no amount is cut; in a narrow pane the tables leave out the number of the line, put the unit below its figure and set their headings smaller, so that the description keeps room. The head of the sheet names the number and the date of issue beside the type, which for a purchase invoice are the supplier's own invoice number and date, and the totals of a posted document end with the outstanding amount. Switching from the data of an e-invoice to the image opens the file the data was read from.

### Where the data comes from

| Source | When | Label on the page |
|---|---|---|
| `e_invoice` | a file attached to the document is an e-invoice of EN 16931 | "E-invoice", with the file, its syntax and whether the XML is a file or inside a PDF |
| `provider` | an app named under the hook `bankbote_document_data_providers` has data for the document, and it has no e-invoice | "Read by an app", with the app's own label and its note on confidence |
| `posted_document` | a Sales Invoice or Purchase Invoice with neither of the two | "Posted document": what ERPNext holds, not what the document says |

The first that exists wins, in this order. A Payment Entry or Journal Entry has data only from an e-invoice or a provider; otherwise it keeps the key facts above its print, and the Data button is off. Nothing of this is read for the list: only the detail of the row that is open reads it, once per request.

### E-invoices

A file attached to the document is read as an e-invoice when it is one of

- a UN/CEFACT Cross Industry Invoice (root `rsm:CrossIndustryInvoice`, namespace `urn:un:unece:uncefact:data:standard:CrossIndustryInvoice:100`),
- an OASIS UBL 2.1 `Invoice` or `CreditNote`,
- a PDF with such an XML embedded, as the hybrid formats carry it. The XML is looked for under the names `factur-x.xml`, `zugferd-invoice.xml` (any case), `xrechnung.xml` and `ubl-invoice.xml` first, then in any other embedded file whose name ends in `.xml` (by its key in the PDF, its `/F` or its `/UF`); at most 20 embedded files are looked at. The first that reads completely gives the data, and so does the first whose shortcomings concern details only (a date, a country, a reduced profile, many lines); one whose number and amount are missing or with an amount that cannot be read is kept while the later files are tried, and gives its reason when none reads better. When none of them is an e-invoice, the reason is that of the first.

Only files with the extension `.xml` or `.pdf` are looked at, newest first; the first that is an e-invoice gives the data. No file above 10 MiB (`einvoice.MAX_BYTES`) is read, nor an XML inside a PDF above it.

The reading itself is done by [einvoice-parser](https://github.com/encircle360-oss/einvoice-parser), the e-invoice library of the app family, a plain Python library without Frappe, which the app declares as its dependency (`pyproject.toml`, at one commit until the library has a release); what it reads, every reason and every finding are described in its [interface](https://github.com/encircle360-oss/einvoice-parser/blob/main/docs/en/interface.md). `bankbote/reconciliation/einvoice.py`, a module without Frappe, takes the bytes of a file, hands them to the library and shapes what it reads into the data of a document below, or answers none and the reason (`too_large`, `not_xml`, `doctype`, `not_an_einvoice`, `incomplete`, `unreadable_amount`, `too_many_lines`, `unreadable_pdf`, `encrypted_pdf`, `no_embedded_xml`, and `internal_error` for a failure of the library, which it does not foresee). It never raises. XML nested deeper than 256 elements is `not_xml`, a value that is no bytes `too_large` and ZUGFeRD 1.0, which the library recognises but does not read, `not_an_einvoice`. The workbench is strict: amounts that cannot be read as exact decimals (as XML Schema writes a decimal: no exponent, no digit separator, no other digits), a document with neither a number nor a gross amount and one with more than 1,000 lines have no data, with that reason, instead of showing a wrong or partial number; a date that is none and a country that is no code of two letters are left out.

**Safe against hostile XML and PDFs.** An XML document is parsed with Python's expat and refused when it has a DOCTYPE at all, also in UTF-16, so no entity (internal, external or a bomb that expands) is ever declared, expanded or fetched; XML in a declared encoding the parser cannot read is refused as `not_xml`. The payment terms are split in linear time, whatever they hold. From a PDF, the library decodes an embedded file itself and bounds the size of every step before it runs: Flate (with the PNG and TIFF predictors), RunLength, ASCIIHex, ASCII85 and an identity Crypt filter; LZW only when the file declares its size within the limit. Every other filter, the image filters among them, and LZW without a declared size are `unreadable_pdf`, so that no decoder runs that could start a program or write a file. A PDF that only restricts printing or copying has an empty user password and is read; one that needs a password to be opened is `encrypted_pdf`. The library opens a PDF with `pypdf`, which Frappe 16 pins (`pyproject.toml` of v16.61.0, line 27, `pypdf==6.21.4`), and decrypts an AES-encrypted one with `cryptography`, which Frappe 16 installs as well; it asks for both as ranges that hold Frappe's pins.

**Business terms.** The names BT-n and BG-n are those of EN 16931-1:2017; the paths are those of its syntax bindings. Taken over: document number BT-1, issue date BT-2, type code BT-3 (380 invoice, 381 credit note, 383 debit note, 384 corrected invoice, 386 prepayment invoice, 389 self-billed invoice, 326 partial invoice, 261 self-billed credit note; another code is shown as a number), currency BT-5, buyer reference BT-10, project BT-11, contract BT-12, order BT-13, sales order BT-14, preceding invoices BG-3, delivery date BT-72, invoicing period BG-14, seller BG-4, buyer BG-7 and payee BG-10 with their names, trading names, identifiers, VAT identifier BT-31, tax number BT-32, registration BT-30, address and contact, the payment instructions BG-16 with the credit transfers BG-17 and the direct debit BG-19 (mandate BT-89, creditor identifier BT-90, debited account BT-91) kept apart, the payment terms BT-20 and the due date BT-9 (in a UBL credit note from `PaymentMeans/PaymentDueDate`, as the standard binds it), allowances and charges BG-20, BG-21 and of the lines BG-27, BG-28, the totals BG-22, the VAT breakdown BG-23 with category, rate, exemption reason and code, and the lines BG-25 with quantity and unit code, net price, line net amount and VAT category and rate. The creditor identifier of a UBL invoice is the first identifier with the scheme `SEPA` of the payee, else of the seller; it is shown only for a direct debit. A VAT row of another tax type than VAT is left out, and of two VAT totals the one in the currency of the document is the VAT total. The unit codes of UN/ECE Recommendation 20 that Bankbote has a word for are `C62` unit, `H87` piece, `HUR` hour, `MIN` minute, `DAY` day, `WEE` week, `MON` month, `ANN` year, `KGM` kilogram, `GRM` gram, `TNE` tonne, `LTR` litre, `MTR` metre, `KMT` kilometre, `MTK` square metre, `MTQ` cubic metre, `KWH` kilowatt hour, `SET` set, `PR` pair, `LS` lump sum, `BX` box and `PA` packet; any other code is shown as it is. The payment means (UNTDID 4461) and VAT categories (UNTDID 5305) have words in the same way. The words are translated.

An early payment discount comes from the structured lines of the German CIUS in the payment terms (`#SKONTO#TAGE=14#PROZENT=2.00#BASISBETRAG=100.00#`), which then do not appear a second time in the terms, and from the discount terms of the Cross Industry Invoice (`ApplicableTradePaymentDiscountTerms`).

**Evidence.** Frappe: a file is read from disk the way Frappe itself resolves it, through `File.get_full_path` (`frappe/core/doctype/file/file.py`, line 829, which refuses a path outside the files directories) and only when it is not remote (`is_remote_file`, line 89); `File.get_content` (line 791) is not used, because it decodes text and an XML with its own encoding must reach the parser as bytes. The permission is that of the candidate or voucher the file is attached to, which the person has read ([What is read](#what-is-read)). The bindings were checked against the validation artefacts of CEN/TC 434 ([eInvoicing-EN16931](https://github.com/ConnectingEurope/eInvoicing-EN16931), commit `b17b2695e5e3e021945c38658326b78a76f80f84`): the rule `CII-SR-497` of `cii/schematron/preprocessed/EN16931-CII-validation-preprocessed.sch` (line 826, the mandate under `SpecifiedTradePaymentTerms`), the rules `UBL-CR-412` and `UBL-CR-440` of `ubl/schematron/preprocessed/EN16931-UBL-validation-preprocessed.sch` (lines 800 and 827, the due date of a credit note and the payer's account of a mandate), the scheme `SEPA` in the same file, and the element `CreditorReferenceID` of the Cross Industry Invoice schema D16B (`CrossIndustryInvoice_ReusableAggregateBusinessInformationEntity_100pD16B.xsd`, line 367). The invented invoices of the tests (`bankbote/tests/einvoice_samples.py`) validate against the Cross Industry Invoice schema D16B of that repository and against the OASIS UBL 2.1 schemas for `Invoice` and `CreditNote`, which was checked once with an XML Schema validator outside the repository and is not part of the tests.

### Line discounts and charges

A line with an allowance or a charge shows it in a row of its own under the line, with its kind, its reason, its amount and, when it can be computed exactly, its percentage of the amount it applies to; a line without one is one row, and the table has no column for it. The percentage is the one the document gives; where it gives none, it is the amount as a share of the base the document gives, else of the unit price times the quantity (for the quantity the price is for), and only when that is exact to four decimal places. The totals add a row "Included line discounts" and one "Included line charges" with the sums, in a muted style: the net amount already includes them (an e-invoice's allowance total BT-107 covers the document level only), so nothing is subtracted again; the allowances and charges of the document stay their own table and rows. For the posted document, an item's `price_list_rate`, `discount_percentage` and `discount_amount` (a discount per unit on the list price) become the same: the unit price shown is the list price, or the rate plus the discount where the item has none, and the discount is a line allowance of the discount times the quantity.

### The posted document

For a Sales Invoice or Purchase Invoice with no e-invoice and no provider's data, the data is what ERPNext holds, read with eight queries at most for all the invoices of a detail (four per kind: the fields, the lines, the tax rows and ERPNext's item-wise tax details): the party and the company, the number (the name of a sales invoice; the supplier's own number `bill_no` of a purchase invoice, which Frappe's print leaves out), the issue date (the supplier's `bill_date`; the posting date of a sales invoice), the posting date, the due date, the customer's purchase order, the items with quantity, unit, rate and amount, the tax rows with their rates and amounts (where ERPNext computed a row per item, as on a chart that keeps its rates in Item Tax Templates and leaves the rate of every row 0, the rate is the one its item-wise tax details give the row, empty where the items differ, and the taxable amount is theirs, converted to the currency of the invoice; otherwise the row's own rate on the net total), the totals (net, taxes, grand total, advance, rounding, outstanding) and a discount on the document; an item's discount is a [line discount](#line-discounts-and-charges). A return is a credit note. The fields are those of ERPNext 16's DocTypes `Sales Invoice`, `Purchase Invoice`, their item tables and `Sales Taxes and Charges` / `Purchase Taxes and Charges` (`erpnext/accounts/doctype/*/…json`, tag v16.0.0). A document with more than 1,000 items has no data of this kind, and neither has one whose tables were cut by the limit of 20,000 rows for the whole detail.

### Where the posted document says something else

When the data is an e-invoice and the posted document is a Sales Invoice or Purchase Invoice, the data carries `differences`: the invoice number (the sales invoice's name, the purchase invoice's `bill_no`) and the gross amount of the posted document, each only when both sides give it, the amounts only when both are in one currency. The page says it in one line with both values and compares nothing else.

### What is read, and when

The detail of a row reads the data of the documents it shows: first its reconciled vouchers, then its candidates in the order of the page. Files and providers are looked at for the first 12 documents only (`document_sources.MAX_DOCUMENTS`), and at most 15 files are read in one request (`MAX_FILES`); every other invoice has the data of its posted document, which costs four queries per kind however many invoices there are. A file is read and parsed once per request, a provider is asked once per document and request. Reading the files costs one query for the File each, which the table of [costs](#cost) names. Nothing is written.

### The structure of the data

The data of a document is one tree of the models below, in the answers of `row` as `data` of every candidate and every voucher (`null` when there is none). Texts are plain texts of at most 2,000 characters. An **amount** is an exact decimal text with two places at least (`"1190.00"`, `"0.125"`), a **decimal** a quantity or rate as an exact text with the places it was given (`"2.500"`, `"19"`), a **date** an ISO text (`"2027-01-15"`), an **iban** an IBAN in groups of four or another account number as it is, a **country** a two-letter ISO code, an **account** the same for an account that may be either. What a source does not give is `""`, `[]` or `null`, and the page leaves it out. `lines` has at most 1,000 entries, every other list at most 100. The page declares every key in `view_keys.js` and reads it; `views.KEYS` and `views.NESTED` list them, and the contract tests keep the three in step.

**`DocumentData`**

| Key | Type | From a provider | Meaning |
|---|---|---|---|
| `source` | text | no, Bankbote sets it | `e_invoice`, `provider` or `posted_document` |
| `label` | text | yes, as `source` | the provider's `source`: where its data comes from |
| `confidence` | text | yes, as `confidence` | the provider's note on how far to trust it |
| `file` | text | no, Bankbote sets it | the File an e-invoice was read from |
| `file_name` | text | no, Bankbote sets it | its file name |
| `syntax` | text | no, Bankbote sets it | `cii` or `ubl` |
| `container` | text | no, Bankbote sets it | `xml`, or `pdf` when the XML is embedded in a PDF |
| `type_code` | text | yes | the code of the document type (BT-3, UNTDID 1001) |
| `type` | text | no, Bankbote sets it | the word for the code, when Bankbote knows it |
| `number` | text | yes | the invoice number (BT-1) |
| `issue_date` | date | yes | the date of issue (BT-2) |
| `posting_date` | date | yes | the posting date in ERPNext (posted document and providers only) |
| `currency` | text | yes | the currency code of the amounts (BT-5) |
| `buyer_reference` | text | yes | BT-10 |
| `order_reference` | text | yes | the purchase order (BT-13) |
| `sales_order_reference` | text | yes | the sales order (BT-14) |
| `contract_reference` | text | yes | BT-12 |
| `project_reference` | text | yes | BT-11 |
| `preceding` | list of PrecedingData | yes | the invoices this one refers to (BG-3) |
| `delivery_date` | date | yes | the actual delivery date (BT-72) |
| `period_start` | date | yes | the start of the invoicing period (BT-73) |
| `period_end` | date | yes | its end (BT-74) |
| `seller` | PartyData or null | yes | BG-4 |
| `buyer` | PartyData or null | yes | BG-7 |
| `payee` | PartyData or null | yes | BG-10, only when it is not the seller |
| `lines` | list of LineData | yes | the lines (BG-25), at most 1,000 |
| `adjustments` | list of AdjustmentData | yes | the allowances and charges of the document (BG-20, BG-21) |
| `vat` | list of VatData | yes | the VAT breakdown (BG-23) |
| `totals` | TotalsData or null | yes | the totals (BG-22) |
| `payment` | PaymentData or null | yes | the payment instructions (BG-16) |
| `notes` | list of text | yes | the notes of the invoice (BT-22) |
| `differences` | list of DifferenceData | no, Bankbote sets it | where the posted document says something else; only on e-invoice data, see below |

**`PartyData`**

| Key | Type | From a provider | Meaning |
|---|---|---|---|
| `name` | text | yes | the name (BT-27, BT-44) |
| `trade_name` | text | yes | the trading name (BT-28, BT-45) |
| `vat_id` | text | yes | the VAT identifier (BT-31, BT-48) |
| `tax_number` | text | yes | the tax registration identifier (BT-32) |
| `legal_id` | text | yes | the legal registration identifier (BT-30, BT-47), with its scheme as `scheme: value` |
| `identifiers` | list of text | yes | other identifiers (BT-29, BT-46, BT-60) as `scheme: value` |
| `address` | list of text | yes | the lines of the address, without the country |
| `country` | country | yes | the ISO 3166 alpha-2 code of the country (two letters, upper case; a provider's lower case is converted) |
| `country_name` | text | no, Bankbote sets it | the name of the country in the person's language, from the site's `Country` documents by `code`; empty when the site has none |
| `contact_name` | text | yes | the contact (BT-41, BT-56) |
| `phone` | text | yes | BT-42, BT-57 |
| `email` | text | yes | BT-43, BT-58 |

**`AdjustmentData`**

| Key | Type | From a provider | Meaning |
|---|---|---|---|
| `charge` | flag | yes | true for a charge, false for an allowance |
| `amount` | amount | yes | BT-92, BT-99, BT-136, BT-141 |
| `base_amount` | amount | yes | the amount the percentage is of |
| `percent` | decimal | yes | the percentage |
| `reason` | text | yes | the reason in words |
| `reason_code` | text | yes | the reason code |
| `vat_category` | text | yes | the VAT category code of the document-level adjustment |
| `vat_category_word` | text | no, Bankbote sets it | the word for the code |
| `vat_rate` | decimal | yes | its rate |

**`LineData`**

| Key | Type | From a provider | Meaning |
|---|---|---|---|
| `position` | text | yes | the line identifier (BT-126) |
| `item` | text | yes | the item name (BT-153) |
| `description` | text | yes | BT-154 |
| `seller_item_id` | text | yes | BT-155 |
| `buyer_item_id` | text | yes | BT-156 |
| `quantity` | decimal | yes | BT-129, with the decimal places it has |
| `unit` | text | yes | the unit code (BT-130, UN/ECE Recommendation 20) |
| `unit_word` | text | no, Bankbote sets it | the word for the code, when Bankbote knows it |
| `unit_price` | amount | yes | the net price (BT-146) |
| `price_base_quantity` | decimal | yes | the quantity the price is for (BT-149), when it is not one |
| `line_net` | amount | yes | BT-131 |
| `vat_category` | text | yes | BT-151 |
| `vat_category_word` | text | no, Bankbote sets it | the word for the code |
| `vat_rate` | decimal | yes | BT-152 |
| `note` | text | yes | BT-127 |
| `adjustments` | list of AdjustmentData | yes | the allowances and charges of the line (BG-27, BG-28) |

**`VatData`**

| Key | Type | From a provider | Meaning |
|---|---|---|---|
| `category` | text | yes | the category code (BT-118) |
| `category_word` | text | no, Bankbote sets it | the word for the code |
| `rate` | decimal | yes | BT-119 |
| `taxable_amount` | amount | yes | BT-116 |
| `tax_amount` | amount | yes | BT-117 |
| `exemption_reason` | text | yes | BT-120 |
| `exemption_code` | text | yes | BT-121 |
| `description` | text | yes | the tax row of a posted document, which has no category |

**`TotalsData`**

| Key | Type | From a provider | Meaning |
|---|---|---|---|
| `lines_net` | amount | yes | BT-106 |
| `allowances` | amount | yes | BT-107 |
| `charges` | amount | yes | BT-108 |
| `net` | amount | yes | the amount without VAT (BT-109) |
| `vat` | amount | yes | BT-110 |
| `gross` | amount | yes | the amount with VAT (BT-112) |
| `prepaid` | amount | yes | BT-113 |
| `rounding` | amount | yes | BT-114 |
| `due` | amount | yes | the amount due for payment (BT-115) |
| `line_allowances` | text | no, Bankbote sets it | the sum of the allowances of the lines, which the net amount already includes; empty when no line has one |
| `line_charges` | text | no, Bankbote sets it | the sum of the charges of the lines, which the net amount already includes |

**`AccountData`**

| Key | Type | From a provider | Meaning |
|---|---|---|---|
| `iban` | iban | yes | the IBAN in groups of four (BT-84), when the account is one |
| `account` | text | yes | any other account number |
| `bic` | text | yes | BT-86 |
| `holder` | text | yes | BT-85 |
| `bank` | text | yes | the name of the bank |

**`DirectDebitData`**

| Key | Type | From a provider | Meaning |
|---|---|---|---|
| `mandate` | text | yes | BT-89 |
| `creditor_id` | text | yes | BT-90 |
| `debited_account` | account | yes | BT-91, an IBAN in groups of four |

**`DiscountTermData`**

| Key | Type | From a provider | Meaning |
|---|---|---|---|
| `days` | decimal | yes | pay within so many days |
| `percent` | decimal | yes | the discount in percent |
| `base_amount` | amount | yes | the amount it is of |
| `amount` | amount | yes | the discount as an amount |
| `until` | date | yes | pay until this date |

**`PaymentData`**

| Key | Type | From a provider | Meaning |
|---|---|---|---|
| `means_code` | text | yes | BT-81, UNTDID 4461 |
| `means` | text | no, Bankbote sets it | the word for the code |
| `means_text` | text | yes | BT-82 |
| `reference` | text | yes | the remittance information (BT-83) |
| `terms` | text | yes | BT-20, without the structured discount lines |
| `due_date` | date | yes | BT-9 |
| `credit_transfers` | list of AccountData | yes | the accounts to pay to (BG-17) |
| `direct_debit` | DirectDebitData or null | yes | BG-19, kept apart from the credit transfer |
| `discounts` | list of DiscountTermData | yes | the early payment discounts the terms give |

**`PrecedingData`**

| Key | Type | From a provider | Meaning |
|---|---|---|---|
| `number` | text | yes | BT-25 |
| `date` | date | yes | BT-26 |

**`DifferenceData`**

| Key | Type | From a provider | Meaning |
|---|---|---|---|
| `subject` | text | no, Bankbote sets it | `number` or `gross` |
| `posted` | text | no, Bankbote sets it | what the posted document says |
| `document` | text | no, Bankbote sets it | what the e-invoice says |

A provider cannot set a key marked "no, Bankbote sets it": the word of a code is Bankbote's, the source and the file are known to Bankbote, and the differences are computed from the posted document.

### Providers of document data

Another app can supply structured data for a document, for example data read from a scanned invoice. It names one object under the hook `bankbote_document_data_providers` in its `hooks.py`, the way a provider of rule proposals does under `bankbote_reconciliation_providers`:

```python
bankbote_document_data_providers = ["scan_reader.integrations.bankbote.DOCUMENT_DATA"]
```

Bankbote reads `frappe.get_hooks("bankbote_document_data_providers")` when it needs the data of a document, resolves each entry with `frappe.get_attr` and imports nothing of the provider app. Several providers are asked in the order of the hook, and the first that has data for a document gives it; a document with an e-invoice is not asked at all, because its data wins. The object has two methods, called in the person's request and transaction, which must not write, commit or roll back:

- `describe()` answers `{"app": "<name>", "interface": 1}` (a non-empty text and the integer 1; other keys such as `version` are ignored). Bankbote asks once per request. A provider that does not answer so, or speaks another interface, is not used.
- `document_data(doctype, name)` is asked for a Sales Invoice, Purchase Invoice, Payment Entry or Journal Entry the person may read, and answers `None` when it has no data for the document, or a mapping with the keys of `DocumentData` above marked "yes" in the column "From a provider" and two more: `source`, a non-empty text of at most 80 characters that says where the data comes from ("Scan reader, page 1"), which the page shows, and `confidence`, an optional text of at most 300 characters that says how far to trust it. Keys the interface does not name are dropped. Every key is optional; an answer that has a `source` and nothing else is no data.

An answer is refused as a whole, never repaired, when it is not a mapping, has no `source`, has a text, a list or a `lines` beyond the limits above, a text where a flag is expected, an amount or quantity that is no exact decimal (`"12,50"`, a float), or a date that is not `YYYY-MM-DD` or does not exist. A provider that raises, answers something else or does not describe itself is ignored for that document and logged once per request in the Error Log with the title "Bankbote: a provider of document data failed"; the page shows the data of the next source and never breaks, and no message of the provider reaches the person. The data of a provider is shown with its label and its note on confidence, and never passes for the e-invoice of the supplier.

An answer, as the contract test checks it:

```json
{
	"source": "Scan reader, page 1",
	"confidence": "Read from a scan; check the amounts.",
	"type_code": "380",
	"number": "S-77",
	"issue_date": "2027-01-20",
	"currency": "EUR",
	"seller": {"name": "Muster Software GmbH", "vat_id": "DE123456789", "address": ["Beispielweg 1", "10115 Berlin"]},
	"buyer": {"name": "Beispiel Handel AG"},
	"lines": [
		{"position": "1", "item": "Consulting", "quantity": "2.5", "unit": "HUR", "unit_price": "80.00", "line_net": "200.00", "vat_category": "S", "vat_rate": "19"}
	],
	"vat": [{"category": "S", "rate": "19", "taxable_amount": "200.00", "tax_amount": "38.00"}],
	"totals": {"net": "200.00", "vat": "38.00", "gross": "238.00", "due": "238.00"},
	"payment": {"means_code": "58", "due_date": "2027-02-19", "credit_transfers": [{"iban": "DE33123456780000000004", "bic": "EXAMPLEXXX"}]}
}
```

### What the data of a document does not check against a real site

The e-invoice reader is tested with invented invoices in both syntaxes, a credit note, a direct debit and the same in a PDF, and the invented invoices validate against the schemas of the standard; no real invoice of a supplier was read, so profiles of the hybrid formats that fill other fields than these are not known to show them all. The posted document is read with the field names of ERPNext 16 as its DocTypes define them; the queries and the files run in the tests with a site (`test_reconciliation_document_data_site.py`), which need a bench and run in the CI's site. How the sheet looks in a browser has been looked at only with the stubbed desk of the harness (`bankbote.tests.workbench_samples`), not in a real desk.

## Capturing a document at the bank transaction

A bank transaction that is paid without a document, or whose party has none, is worked on by dropping the document on it: the file is stored as an ERPNext File that waits in a folder of the bank transaction (see [Where a dropped file waits](#where-a-dropped-file-waits)), a form opens beside the document with everything filled in that is known without a model, and one confirmation creates and submits the purchase invoice with the original attached, books the payment against it and reconciles the row. Nothing is created before that confirmation, and nothing needs a model: the values come from the row, from an e-invoice among the files, and from the last invoice of the supplier. The setting, the DocTypes and the fields are the ones of the rest of the workbench; the capture adds none.

### What a person does

1. **Drop** one or several files on a row of the list or on the open transaction, or press **Add Document…** (the button is for the keyboard and for touch). The row opens, the files are uploaded as private files of Frappe into the folder of the row, and the server takes them as documents to capture. A drop elsewhere on the page is ignored, so the browser does not leave the page for the file.
2. The **form** takes the place of the candidates and the kinds of voucher, below the facts of the row, which stay, and beside the document: the file as the page shows any attached document, and, when the files carry an e-invoice, its data as the sheet. It opens in view, with the keys in the first value still missing. Its fields have short labels ("Invoice no.", "Invoice date"), the full name as their tooltip. A value the page filled in is tinted, and says where it came from in one muted line below it: *From the bank transaction*, *From the e-invoice*, *By the IBAN on record*, *Suggested by ERPNext*, *Like the last invoice of this supplier*, or *Typed in* once the person changes it; a value nobody knows is empty and has no line. Directly under the supplier field, one muted line names the supplier by its name with its id behind it, "Kontorhaus Probe Bürobedarf GmbH (70006)", also on a site that shows a Link to Supplier by its id alone: for the supplier the form is pre-filled with, the name the server sent with the form; for a supplier the person chooses or changes, the name the server reads as the person may read it. The line is left out where the name is the id, where the person may not read the supplier, and while the field is empty. Each line of the invoice is a block: its description, amount and removal; its expense account; its tax template and, on a chart that keeps its rates in Item Tax Templates, the rate. Where the pane is wide enough the account and the tax share a row; nothing is cut at any width. Under each line one muted line names the rate of the e-invoice and where the values came from, or says that the rate is still to be chosen. Closing the form brings the candidates back.
3. The page asks the server what would be booked as soon as the form is complete and again a moment after each change. The **preview** shows the invoice as ERPNext computes it (net, tax per account, total) and the payment against it with its checks, exactly as for any other posting; right above the button that books it, net, tax per rate and gross stand beside the amount of the bank transaction, green when they meet.
4. **Post Invoice and Reconcile** creates the invoice, attaches the original to it and books the payment, in one step.

A person who has the whole picture needs two actions for a supplier who has an earlier invoice and no e-invoice (drop, confirm; the invoice number and the date are typed), two for an e-invoice from a known supplier (drop, confirm; nothing is typed), and about five for a new supplier without an e-invoice (drop, choose the supplier, the expense account and the tax template, confirm; the number and date are typed). The first invoice of a supplier needs one more choice, the expense account; the account chosen for one line fills the other lines that have none.

### What the form is filled with

| Value | Source |
|---|---|
| Amount | the open amount of the row, as the one line with tax included; with an e-invoice, a line per rate of its VAT breakdown with its net amount, and the document's total as the figure the invoice must reach |
| Supplier | chosen by evidence (`capture.choose_supplier`), never a guess among several: the seller of the e-invoice (the one supplier whose VAT id is the seller's, else the one named like the seller); else the one enabled supplier whose bank account carries the counterparty's IBAN; else the supplier ERPNext's own matching wrote on the row, only where no other supplier's bank account carries the IBAN, and then the form says that it is ERPNext's suggestion and not established; else, for a row without such a party, the one supplier named like the counterparty. ERPNext's party may come from a comparison of names and of the purpose text and is shown as a suggestion everywhere else too. Where the sources disagree, the form names the supplier each source gives and pre-fills the strongest; several suppliers with the IBAN and a party among them leave the supplier to be chosen |
| Invoice number, invoice date, due date | the e-invoice |
| Expense account, cost center, tax template | the last submitted purchase invoice of the supplier pre-filled; for an e-invoice line, the tax template of that invoice when its rate is the line's, else the only enabled template of the company with that rate |

Each value of the form is `{"value", "origin"}`; the form also carries `supplier_label`, the supplier it is pre-filled with as `Name (id)`, or the id alone where its name is not known. The origins are `row`, `e_invoice`, `bank_account` (the supplier whose bank account carries the IBAN), `party_suggested` (the party ERPNext suggested), `last_invoice` and `typed`; the form carries the origin as a text and shows one without a label as it is, so an app that pre-captures can add origins of its own, with the values it fills and a word for each, without a change to the form.

### Several files in one drop

The files that come together are a bundle, read by the app's e-invoice reader (`einvoice.py`, on einvoice-parser), the XML alone included.

| What arrives | What it is |
|---|---|
| A PDF with an e-invoice embedded | one document: the XML is the data, the PDF the view |
| A PDF and a separate XML of the same invoice | one document: the XML is the data and the original, the PDF the view; both are attached. How the PDF is paired with the XML is below; the form says which evidence paired them, or why files were not paired |
| An XML alone | one document whose data is the XML |
| A PDF or an image without an e-invoice | one document, captured by hand |
| An XML that is no readable e-invoice | never hidden: it is attached to the PDF it came with, when there is exactly one, and named with its reason; the PDF is captured by hand. Without a PDF it is a document of its own, with the reason |
| The same invoice as a PDF with the XML inside and as a separate XML | one document; the form says that the separate XML is the one the PDF carries inside, and both are attached |
| The same file twice, in one drop or while it waits at the row | it waits once; the second is deleted again with a sentence that names the first |
| Several invoices | one document, and one tab of the form, for each |

A PDF and an XML are paired by what they are, never by the name the site stored a file under (Frappe stores a file under its name with six characters before the extension when that name is already on disk, `frappe/core/doctype/file/utils.py`, `get_file_name`). The evidence, strongest first:

1. **The XML names the PDF.** An e-invoice can name the document it is sent with (BG-24, the file name of BT-125: `AdditionalReferencedDocument/AttachmentBinaryObject/@filename` in CII, `AdditionalDocumentReference/Attachment/EmbeddedDocumentBinaryObject/@filename` in UBL); the PDF dropped under that name belongs to it, compared without case and folder.
2. **The text of the PDF names the invoice number** (of at least four characters). Where that leaves it open, a PDF that names two invoices or two PDFs that name one, the PDF whose text also names the gross total of one of them (as `1178.00`, `1178,00`, `1.178,00` or `1,178.00`) belongs to that one.
3. **The names the files were dropped with**, for PDFs without text: a PDF and an XML of the same name without the extension, only where every PDF without text and every XML left has exactly one partner of its name. The page sends the name of each file on the person's computer with the upload, and the file waits under that name when Frappe stored it under its name with six hexadecimal characters added; a file that waits under the name Frappe gave it is read back by the end of its own content hash, which Frappe takes for those characters.

Nothing pairs against the evidence: a PDF whose text names another invoice of the drop is not paired by a name or a reference, and files of one name with different invoice numbers stay apart. Every pairing and every refusal is a sentence on the form: which evidence paired a file, that it was unclear which file belongs to which, that the PDF an e-invoice names speaks of another invoice, that a file of the same name holds another invoice. A file dropped again after the invoice it was captured with was cancelled waits and pairs like any other.

A PDF that holds several invoices cannot be told apart without reading it; it is captured as one document, and the person opens it in the full form.

Several documents on one row are confirmed together: their invoices are created and **one** payment is booked against all of them, as for invoices chosen together in the candidates, and the rest of the amount stays unallocated in the preview.

### Where a dropped file waits

A file that is not captured yet hangs on **no document**. It is a private File of ERPNext, attached to nothing, in the folder `Home/Bankbote Capture/<bank transaction>` (`capture_reading.folder_of`; the folders are made when the first file is dropped on a row, `prepare_drop`), owned by the person who dropped it. It survives a reload, only that person sees it wait (Frappe serves an unattached private file to its owner), and it can be moved and deleted at any time. No DocType, field or setting is added; the folder is ERPNext's own File with `is_folder`.

The reason is **Protect Attached Files**, a property of a DocType that sites keep unchangeable accounting evidence with. Where Bank Transaction, Purchase Invoice, Sales Invoice, Payment Entry and Journal Entry have it, Frappe refuses to move or delete a file that hangs on one of them once it is submitted (`File.validate_protected_file`, called from `validate_attachment_change` for a file that moves away and from `on_trash` for a file that is deleted; a draft allows it, a cancelled document with the right to delete it too). It checks only the document a file **leaves**, never the one it comes to (`frappe/core/doctype/file/file.py`, `validate_attachment_change`), and adding a file to a submitted document needs only write on it (`validate_attachment_references`, `frappe.handler.check_write_permission`). So:

- **Capturing an invoice:** the invoice is inserted as a draft, the waiting files are moved onto the draft, and only then is it submitted.
- **Attach to Invoice, Attach to Voucher:** the waiting file moves onto the submitted document; nothing of the protected document is touched.
- **Remove Document:** the file hangs on nothing, so it is deleted.
- **Undo:** cancelling the payment and the invoice touches no file. The original stays attached to the cancelled invoice as evidence, and the row can be captured again with a new drop; the undo form says so.

**Files dropped by an earlier version** (up to 0.9.0) hang on the submitted bank transaction itself. They still wait and can be captured: the file gets a copy attached to the draft invoice or the document, and the original is deleted where the site allows it. Where the site protects the bank transaction the original cannot be deleted and the app does not work around it; it stops waiting as soon as a file of the same content hangs on an invoice or voucher. **Remove Document** on such a file is refused with a sentence that says so. It can be removed by capturing it, or by a person who may change the property Protect Attached Files, or in the File list by a person with the right to delete it once the property is off.

### Where the tax rates live: two kinds of chart

A purchase tax template either carries the **rates** in its rows (ERPNext's default charts), or only the tax **accounts**, with the rate 0 on each row, and the rate comes from an **Item Tax Template** of the company on each item row (the German standard chart as the common localisation sets it up: "Domestic" with the accounts of 19 % and 7 % input tax, and Item Tax Templates "19 %", "7 %", "0 %" that map those accounts to their rates; ERPNext then derives the item tax rate from the template of the row, `_get_item_tax_map`). The capture reads which one a template is from the data of the company, never from names: a template is *item mode* when every row is calculated on the net total with rate 0 and an enabled Item Tax Template of the company names one of its tax accounts (`capture_reading.tax_templates`).

| | Template carries the rates | Template takes the rates from Item Tax Templates |
|---|---|---|
| What the form asks per line | the tax template, as before | the tax template (the tax case: domestic, EU, third country …) and, beside it, the **tax rate**: a select of the company's Item Tax Templates, each named by its rate first; while a line has none, the form says "Choose the tax rate of each line." |
| Default | the template of the supplier's last invoice when it has the line's rate, else the only template with that rate | the template of the last invoice; the rate of the last invoice's first line, or, for an e-invoice, the only Item Tax Template with the rate of the XML line; under a template that adds and deducts, the rate the last invoice posted on the line's account under that template, never a rate of 0 and never the rate the document prints (see below); else **nothing chosen** |
| What is booked | the rows of the template as they are, or, for several templates, fixed tax amounts per account | the rows of the template as they are and `item_tax_template` on each item row, so ERPNext computes the tax |

A line of an item-mode template without a chosen rate is never booked: the form lists it as missing, and the server refuses it (`item_tax_template_missing`), since without a rate no tax would be booked. A **zero rate on purpose** is the Item Tax Template of rate 0, or a template without tax rows. Item-mode templates cannot be combined with another tax template in one invoice (`item_mode_one_template`); the lines of such an invoice share the tax template and differ in their rate. An Item Tax Template that the company does not offer is refused (`item_tax_template_not_offered`).

**A template that adds and deducts.** For an intra-community acquisition and every case where the buyer owes the tax (§ 13b UStG), the German set-up's template adds the input tax and deducts the tax owed, both with rate 0 on the rows, and the Item Tax Template of each line carries the **German rate of the supply**, 19 % or 7 %; the pair then nets to zero. The document of such a supply prints rate 0 and no tax, because the buyer owes it, so its printed rate says nothing about the Item Tax Template. The form therefore proposes for such a line the Item Tax Template the supplier's last invoice posted on the line's expense account under the same template (`capture_reading.last_invoice`, `item_tax_templates`), never one of rate 0, and otherwise chooses nothing and leaves the choice to the person, without stopping the form. Whatever was chosen, the preview stops with `reverse_charge_zero_rate` when a line of such a template has an Item Tax Template of rate 0, and with `reverse_charge_without_tax` when its pair computes 0.00, each with the sentence that says to choose the German rate of the supply; the booking refuses the same. There is no way to confirm a pair of 0.00: none of ERPNext's German templates is meant to book one, and a supply that is really taxed at 0 % or exempt is not booked through a template that owes and deducts.

When the template has tax rows and the tax ERPNext computes is **0.00 on every row**, the preview stops with `tax_is_zero` and says which choice is missing, unless the person chose a zero-rate Item Tax Template for every item-mode line. With an e-invoice, each XML line's rate is mapped to the company's Item Tax Template with that rate (no such template stops the form with the rate named and sends the person to the full form), and, where the computed gross equals the document's, the computed tax amounts must equal the amounts of the document's own VAT breakdown (`tax_breakdown_differs`); under a template that adds and deducts, the tax of the pair together, deducted rows counting negative, must equal the tax the document prints, which for such a supply is none. The preview shows net, tax per account with the rate ERPNext computed for it (the rate its item-wise tax details give the row, empty where the lines differ), and gross, next to the comparison with the row.

### The posting date of a captured invoice

The supplier's date of a document is the invoice's `bill_date`; the posting date is the bookkeeper's. The form proposes the document's date as the posting date only where nothing speaks against it, and otherwise leaves the posting date empty with the reason among the notes of the form (`capture.posting_reason`):

| Reason | Code |
|---|---|
| The date lies in a period ERPNext does not let a Purchase Invoice be posted in: the company's freezing date, the last Period Closing Voucher or a closed Accounting Period (`reading.period_check`, the same three locks as for the payment) | `posting_period_closed` |
| The document is dated after the payment of the row | `posting_after_payment` |
| The document's date lies in another fiscal year than the payment (ERPNext's `get_fiscal_year` of the bank date) | `posting_other_fiscal_year` |

The person then chooses the posting date, typically the bank date or the document's date. With the posting date left empty the server takes the document's date only where none of these reasons applies, and refuses the preview with the reason otherwise; a posting date in a closed period is always refused. A posting date the person chose after the payment is allowed, as for a prepayment: ERPNext books the payment entry on the bank date with a reference to the invoice (`erpnext/accounts/doctype/payment_entry/payment_entry.py`; with the company's "book advance payments in separate party account" the reconciliation takes effect on the date the company's setting `reconciliation_takes_effect_on` gives, `erpnext/accounts/utils.py`, `get_reconciliation_effect_date`), so until the invoice's posting date the payment stands as a prepayment on the supplier's account; the preview of the payment says so in its notes (`paid_before_posting`), and the booking is the preview the person saw. A due date before the posting date is left to ERPNext's payment terms.

### When the amount is not the amount of the row

A document that totals less or more than the open amount of the row is not refused. The preview names the difference in a sentence (the invoices total X less than the bank transaction: X stays unallocated on the payment; or X more: a partial payment, X stays outstanding on the invoices), and the page asks for an explicit decision, **This is right: go on with this difference**. The person's other ways out are to remove the document (a wrong document) or to confirm it for this row and let the invoice, with its outstanding rest, be a candidate of the next row (a document for several rows). The server posts only when the difference it computes is the one the person accepted, as the signed amount shown.

### Refusals, always with a sentence

| When | What happens |
|---|---|
| The same file (by content) is already attached to an invoice or voucher the person may read that is not cancelled (a cancelled document keeps its attachment, and the file can be captured again, as its own File) | the file is deleted again, and the capture form stays open with the sentence that names that document |
| The supplier's invoice number is already booked for that supplier | refused `supplier_invoice_exists`, naming the invoice; the document can be attached to it |
| The e-invoice is in another currency than the company's, or is a credit note | the form says so and offers **Open in the Full Form**; the file keeps waiting until it is attached to the invoice |
| The person may not create and submit purchase invoices | the file is deleted again with the sentence |
| The total ERPNext computes is not the one the document states | the preview names both; nothing is booked |
| The tax templates of several lines cannot be combined (a row that is not calculated on the net total), or amounts with tax included have several templates | refused with the sentence; use one template, enter net amounts, or use the full form |

### Money in, and rows booked without an invoice

For **money in**, the workbench does not create a sales invoice. The document is attached to an existing sales invoice, chosen among the candidates or by its name (**Attach to Invoice**); afterwards the invoice is chosen and the payment shown in the preview, as for any candidate. For a row that is **booked without an invoice**, such as a fee, an account or a transfer, and for rows already reconciled, the document is attached as evidence to the voucher that books the row (**Attach to Voucher**). A document can also be attached to an existing purchase invoice, from the form.

### Removing a document, and undoing

A file dropped by mistake is removed with **Remove Document** before anything is confirmed: the file is deleted and nothing was created. The form keeps its state only in the browser; a file left at a row keeps waiting and the row says "1 document to capture" until the form is opened and confirmed, or the file removed. Every waiting file counts as a waiting document.

After confirming, the existing **Undo** cancels the payment and offers to cancel the invoice the capture made as well (the invoices whose remark is the capture's and that the payment pays); the original stays attached to the cancelled invoice.

### The server

| Method | What it does |
|---|---|
| `GET capture_options(bank_transaction)` | the documents waiting at the row, each with its files and their parts, its attachments and e-invoice data as the document pane takes them, its notes, and for money out the form, pre-filled; `mode` is `invoice`, `attach_invoice` or `voucher`; `can_create` says whether the person may create and submit purchase invoices |
| `GET supplier_label(supplier)` | the supplier the person chose in the form, as `Name (id)` for the line under the supplier field; the id alone where the supplier does not exist or the person may not read it |
| `POST prepare_drop(bank_transaction)` | makes the folder of the row and answers its name, the `folder` the page uploads into |
| `POST drop_file(bank_transaction, files)` | takes the files the page uploaded into the folder; a file that cannot be captured is deleted again, each with `{file_name, reason, message}` under `refused` |
| `POST remove_file(bank_transaction, files)` | deletes files that wait at the row |
| `POST capture_preview(bank_transaction, documents)` | creates the invoices for real, reads what ERPNext made of them, builds the payment against them and rolls everything back; answers the invoices, the payment preview, the `difference`, the `problems` and the `capture_digest`. A `POST` because it writes inside its savepoint |
| `POST capture_post(bank_transaction, documents, capture_digest, row_version, accept_difference)` | in one savepoint: creates and submits the invoices, refuses `preview_changed` when the digest differs from the one shown, refuses `difference_not_accepted`, moves the files to their invoices and books the payment with the workbench's own path (`posting.book`: built, submitted, reconciled, read back, recorded with the provider of rule proposals) |
| `POST attach_document(bank_transaction, files, doctype, name)` | attaches the files to a sales invoice, a purchase invoice, a payment entry or a journal entry of the company that the person may change |

The kinds of booking are named `capture_invoice` and `attach_document` in the answers. The form's values for a document are `supplier`, `bill_no`, `bill_date`, `posting_date`, `due_date`, `cost_center`, `tax_included`, `expected_gross`, `expected_taxes`, `files` and `lines` (`description`, `account`, `amount`, `tax_template`, `item_tax_template`); the supplier's date of the document is always the invoice's `bill_date`, and the invoice is posted on the posting date (see [The posting date](#the-posting-date-of-a-captured-invoice)); its remark is `Captured in the Reconciliation Workbench from bank transaction <row>` (in the person's language), and every amount is an exact decimal. With one tax template for every line the invoice takes the template's rows as they are, and amounts with tax included are given to ERPNext as such (the tax rows are marked as included in the rate). With several templates, or a line without one, ERPNext cannot give each line its own rate through one template (it recomputes the item tax rate of every line from the item's own template on each calculation), so the tax rows become `Actual` rows: for each tax account the tax of the lines that use a template naming it, rounded to the cent once per account. So a document with 19 % and 7 % is one invoice with the right tax on each account. That needs net amounts and templates whose rows are all calculated on the net total; otherwise the form says so.

The rules are in `capture.py`, `capture_bundle.py` and `capture_names.py`, which import no Frappe and are covered to 100 %; `capture_reading.py` reads the site and `capture_posting.py` writes. Every name of the capture, the booking kinds, the labels of the origins and every sentence the server gives, is in `capture_names.py`, and the words of the page are in `capture_names.js`.

## What the workbench books and how

Every write is a `POST` to `bankbote.reconciliation.api`, runs as the person who is logged in and starts with `check_access("write", company)`: a person who has only the role `Bankbote` is refused everywhere. Beyond that, the rights of the voucher's DocType apply to the person, because the voucher is inserted, submitted and cancelled as the person (create, submit and cancel on Payment Entry or Journal Entry, cancel on Bank Transaction to settle a duplicate). A permission Frappe or ERPNext refuses is an exception (403); every other refusal is a normal answer `{"ok": false, "reason": "<code>", "message": "<translated sentence>"}`. Posting is `bankbote/reconciliation/posting.py`.

### What is booked

| `kind` | Voucher | Built and reconciled with |
|---|---|---|
| `assign_voucher` | none; the posted voucher is linked | ERPNext's `reconcile_vouchers`, which checks write on the row and the voucher |
| `pay_invoices` | Payment Entry, Receive or Pay, of one party | built by the workbench: bank against the party's account, each invoice at most its outstanding amount, the rest unallocated credit of the party; an invoice whose payment schedule names its terms gets one reference per term in due order, each at most the term's outstanding amount and the earliest first, as ERPNext's own payment by terms, so that ERPNext updates the schedule on submit and puts it back on cancel; an invoice whose schedule names no term (one made without a payment terms template) gets one reference without a term, and ERPNext leaves its schedule as its own payment would; with an early payment discount, the reference of an invoice is its full outstanding amount and the deductions are the lines of the discount; `insert`, `submit`, then `reconcile_vouchers` |
| `bank_entry`, `bank_fee`, `transfer_leg` | Journal Entry, type Bank Entry, over the unallocated amount of the row | built by the workbench from the lines of the preview: bank against the chosen account, the fee account or the transit account; a line on an income or expense account gets the company's cost center; `insert`, `submit`, then `reconcile_vouchers` |

Every voucher the workbench creates:

- is posted on the **bank date** of the row, never another date; each leg of a transfer on its own bank date;
- names the row as its reference (`reference_no` of a Payment Entry, `cheque_no` of a Journal Entry) and the bank date as reference date (`reference_date`, `cheque_date`);
- has the remark `Bank reconciliation, bank transaction <row>` in the language of the person who posts (German: `Bankabgleich, Banktransaktion <row>`), followed by `: <remark>` when the person adds one to a bank entry; the remark is kept as written (`custom_remarks` of a Payment Entry, `custom_remark` of a Journal Entry);
- has no tax line, apart from the rows that transfer the output tax of a payment to a sales invoice for a company taxed on payments received ([What is booked under cash accounting](#what-is-booked-under-cash-accounting)): an expense with input tax is entered in ERPNext as a paid purchase invoice and assigned. A payment has deductions only for an [early payment discount](#early-payment-discount): `discount.deduction_lines` gives one row per account (the discount account of each rate, the tax accounts of the invoices, the line's account for reverse charge), the amount positive for a payment received and negative for a payment made, the description `Early payment discount on <invoices>` in the language of the person, and the cost centre of the invoices when they share one, otherwise the company's;
- never sets `created_from_bank_transaction`, a field another app may add.

The workbench does not use ERPNext's `get_payment_entry`, which posts on today, allocates the outstanding amount of an invoice even when the payment is smaller or larger, and deducts an early payment discount on its own when the reference date lies in the discount period. Nor does it use `create_bank_entry_and_reconcile`, which writes the bank transaction's description as the remark and builds its lines from the caller's entries.

### Exactly what was shown

`post(bank_transaction, kind, choice, preview_digest, row_version)`:

1. locks the row with `SELECT … FOR UPDATE` and reads it again;
2. refuses `row_changed` when its `modified` is not `row_version`, the version the detail showed;
3. builds the preview anew under the lock and refuses `preview_changed` when its digest is not `preview_digest`, and with the reason of the first failed check (`row_held`, `accounts_frozen`, …) when a check fails;
4. creates, submits and reconciles the voucher;
5. reads back the voucher and the row and compares them exactly with the preview: date, reference, reference date, remark, the General Ledger lines of the voucher by account and party (with the discount accounts and the tax corrections), the references and the unallocated amount of a payment, no taxes or, under cash accounting, exactly the rows of the transfer (account, deduct or add, amount, description) with total taxes of 0, exactly the deductions of the discount (account and amount), and the amount the row received, and, for a voucher it booked, that ERPNext's bank reconciliation counts the voucher on the bank account as exactly that amount and cleared it on the bank date, so that it is left open for no other bank transaction; any difference is refused as `readback_mismatch`;
6. calls `posting.after_post(bank_transaction, result, shown)`, which records the booking by hand with the provider of rule proposals, if one is used ([Rule proposals](#rule-proposals)): `result` is the voucher `{doctype, name}`, `shown` what the person saw, that is the candidates of the detail in the order of the page, the chosen ones (`provider_contract.chosen_references`) and the digest of the preview. When the provider cannot record it, the posting is rolled back and refused as `not_recorded` with the provider's sentence; in `post_many` only that row is skipped. Any other failure there is refused as `after_post_failed`.

Steps 4 to 6 run in a savepoint: a refusal or an error rolls back the voucher and everything ERPNext changed, and drops the callbacks and messages ERPNext queued meanwhile. A validation error of ERPNext is refused as `erpnext_refused` with ERPNext's message. Answer: `{"ok": true, "voucher": {"doctype", "name"}, "row": <detail after>}`.

**Two people on one row:** the second posting presents a `row_version` that no longer matches and is refused; nothing is posted twice. ERPNext's own check that a row is "already fully reconciled" (`bank_transaction.py:161-162`) stays as the last lock and is refused as `erpnext_refused`, with everything rolled back.

**Periods:** the posting date is always the bank date. A date in a frozen or closed period is refused with the reason, by the same three locks ERPNext applies: the company's freezing date, the last Period Closing Voucher and a closed Accounting Period ([assumptions](app.md#what-the-reconciliation-workbench-assumes-about-erpnext)).

Every answer of `post`, `post_many` and `undo` carries `transit_changed`: true when a voucher posted or cancelled has a line on the transit account, so the page fetches `transit` again for its header.

`post_many(items)` takes at most 100 items of the same shape as `post` and answers `{"ok": true, "results": [{bank_transaction, ok, voucher | reason + message}, …]}`; each item is checked and posted on its own, in its own savepoint, and an item the person may not post is `not_permitted`.

| `reason` of a write | When |
|---|---|
| `row_changed`, `preview_changed` | see above |
| `row_held`, `row_reserved`, `row_duplicate`, `row_reconciled`, `accounts_frozen`, `books_closed`, `accounting_period_closed`, `foreign_currency` | a failed check |
| every refusal of the preview | the choice cannot be shown any more |
| `readback_mismatch`, `after_post_failed`, `erpnext_refused`, `not_recorded` | see above |
| `too_many`, `not_permitted` | `post_many` |
| `not_linked`, `reason_missing`, `mode_not_possible` | undo |
| `no_draft_of_an_assignment` | draft |
| `note_missing`, `already_held`, `not_held` | hold and release |
| `invalid_decision`, `not_a_possible_duplicate`, `duplicate_reconciled` | settle a duplicate |

### Undo

`GET undo_options(bank_transaction, voucher_doctype, voucher_name)` → `{"ok": true, "modes", "reversal_date", "created_here", "invoices"}`; `POST undo(bank_transaction, voucher_doctype, voucher_name, mode, reason, cancel_invoices)` → `{"ok": true, "row", "reversal_date"}`. `invoices` are the purchase invoices a [capture](#capturing-a-document-at-the-bank-transaction) made that the payment pays and the person may cancel; with `cancel_invoices` they are cancelled after the payment, in the same savepoint, with the same reason.

- **Created here** means: the voucher names the row as its reference and its remark begins with the workbench's remark in English or in a language the app translates. ERPNext's reconciliation type of the link ("Voucher Created" or "Matched") is never relied on, because another app may store every link as "Matched".
- A voucher created here offers only `cancel`: it is cancelled explicitly with `Document.cancel()`, and ERPNext removes it from the row when it is cancelled (`accounts_controller.py:2301`). A payment with the transfer of output tax is cancelled with its transfer ([Cash accounting](#vouchers-the-workbench-did-not-book)).
- A voucher reconciled outside the workbench, or assigned in it, offers `cancel` and `unlink`, and the person chooses: unlinking removes the link from the row and keeps the voucher, with its clearance date removed.
- `cancel` is offered only to a person who may cancel the voucher. The **reversal date** is the posting date of the voucher, or today when ERPNext's immutable ledger is enabled; a reversal date in a frozen or closed period is refused with the reason.
- The reason is required and stays as a comment on the voucher. Afterwards the row is open again.
- After the cancel or unlink, inside the same savepoint, the provider of rule proposals is told with `record_undo` when it offers that function. When it cannot record the undo, the undo is rolled back and refused as `not_recorded`. When it answers that no booking by hand of that voucher was recorded (`not_recorded_by_hand`), there is nothing to tell, and the undo goes through.

### Drafts, holds and duplicates

- `draft(bank_transaction, kind, choice)` → `{"ok": true, "doctype", "name"}`: the voucher of the kind as a draft, with the row as its reference, the bank date and the remark; the page opens it in the full form. The draft **reserves** the row until it is submitted (then it is the first candidate, "names this bank transaction") or deleted. `bank_entry` with an empty choice drafts a Bank Entry with only the line on the bank's ledger account over the unallocated amount, for the person to complete; ERPNext checks the balance of a Journal Entry only on submit. A draft is made also in a closed period, because the person can change the date in the form; a held, reserved or duplicate row is refused. `assign_voucher` cannot be drafted.
- `hold(bank_transaction, note)` assigns the row to the person with Frappe's own assignment (a ToDo) with the note; `release(bank_transaction)` closes every open assignment on it. No field of the app.
- `GET duplicate_options(bank_transaction)` → `{"ok": true, "twins", "reason_required": true, "is_duplicate", "not_a_duplicate"}`: the other rows with its transaction id and, in the person's language, what each decision will do, for the page to ask before it settles ("Bank transaction … will be cancelled as a duplicate of … It disappears from every list and cannot be restored from the workbench; … stays.").
- `settle_duplicate(bank_transaction, decision, reason)`: `is_duplicate` needs a reason (`reason_missing` otherwise), which the comment on the cancelled row keeps; it cancels the row, which ERPNext offers for a Bank Transaction and which takes it out of every list, with a comment that names its twins; it needs the right to cancel bank transactions (Accounts Manager; Accounts User has none) and a row without any voucher. The answer is `{"ok": true, "row": null}`, because a cancelled row has no detail. `not_a_duplicate` tags the row `Not a duplicate`, Frappe's own mark that anyone sees in the desk and can remove to flag the row again, with a comment that names the twins; a tagged row no longer counts as a duplicate of anything.

## How it is built

| Part | Where |
|---|---|
| Frappe module "Bankbote Reconciliation" (*Abgleich*) | `bankbote/bankbote_reconciliation/`: only the DocType and the page |
| DocType Reconciliation Settings | `bankbote/bankbote_reconciliation/doctype/reconciliation_settings/`, with the form script that filters the account fields and shows the proposals of discount accounts and VAT transfer accounts, and the methods `propose_discount_accounts` and `propose_vat_transfer_accounts` (POST, write on the settings) and `vat_transfer_shown` (GET, whether the form shows the VAT transfer accounts of a company chosen in a new document) |
| Child DocType Reconciliation Discount Account | `bankbote/bankbote_reconciliation/doctype/reconciliation_discount_account/`: the rows of the discount accounts |
| Child DocType Reconciliation VAT Transfer Account | `bankbote/bankbote_reconciliation/doctype/reconciliation_vat_transfer_account/`: the pairs of accounts of the transfer of output tax |
| Page `reconciliation-workbench` | `bankbote/bankbote_reconciliation/page/reconciliation_workbench/`; it loads the bundle with `frappe.require` |
| Rule proposals | `provider_contract.py` without a Frappe import (which provider, the shapes of interface 1, `shown`), `providers.py` (the hook, the calls, `after_post`, `proposal_lookup`) and `provider_api.py` (the methods of the page), see [Rule proposals](#rule-proposals) |
| Logic | the Python package `bankbote/reconciliation/`: `settings.py` (the rules, the discount accounts, the VAT transfer accounts and their proposals), `discount.py` (the early payment discount), `cash_accounting.py` (the transfer of output tax under cash accounting) and `header.py` (the header, with the IBAN grouping of `facts.py`), `icons.py` and `brands.py` (the icon of a row, a party and an account, and the brand aliases) and the matching modules without a Frappe import and covered to 100% by the tests without a bench; `reading.py` reads the site (the icons' lookups in `icon_reading.py`), `posting.py` books; `api.py` with `check_access` and the methods of the page |
| Capture of a document | `capture.py`, `capture_bundle.py`, `capture_names.py` (no Frappe), `capture_reading.py` and `capture_posting.py`; in the page `CaptureForm.vue`, `DropTarget.vue`, `form_rules.js`, `capture_drop.js` and `capture_names.js`, see [Capturing a document](#capturing-a-document-at-the-bank-transaction) |
| Vue components | `bankbote/public/js/reconciliation_workbench/`: `reconciliation_workbench.bundle.js` mounts `Workbench.vue`; the header, the list (`RowList.vue`), the detail (`RowDetail.vue` with `RowFacts.vue`, `RowActions.vue` and `ProposalView.vue`) and the preview (`VoucherPreview.vue` with `ActionForm.vue`) are components of their own that read one store (`store.js`), which alone calls the server. `PaneSeparator.vue` is the separator between two panes, with the rules of the widths in `layout.js`; `description_clamp.js` says what the control of a long description shows, and `detail_in_view.js` what the middle shows while a row loads. `DeskControl.vue` puts the desk's own controls into a component, `keyboard.js` binds the keys as page shortcuts of the desk, `BrandIcon.vue` draws an icon reference (the rules in `icon_view.js`), `bulk.js` holds bulk confirm, `format.js` the formatting of sentences, amounts and dates, and `view_keys.js` every key the page reads from what the server sends |

The components are Vue 3 single-file components that Frappe's own build compiles into an app bundle, as it does for its form and workflow builders: `bench build --app bankbote` writes `sites/assets/bankbote/dist/js/reconciliation_workbench.bundle.<hash>.js` with the styles of the components in front. Vue comes with Frappe; the app has no `package.json` and adds no dependency. After updating the app, `bench build --app bankbote` (which `bench update` runs) brings the new bundle; `bench migrate` alone does not.

The module adds no field to an ERPNext document, no hook on ERPNext documents, no form script on ERPNext's DocTypes and one scheduled job, the [logo job](#logos-from-an-outside-service), which does nothing unless an operator switched a logo provider on. Nothing of the connector's API (`bankbote.api`) imports the workbench, and `settings.py` and `header.py` import no Frappe; `bankbote/tests/test_reconciliation_boundary.py` checks both.

## Removal

`bench --site <site> uninstall-app bankbote` removes the module "Bankbote Reconciliation" with the DocTypes Reconciliation Settings, Reconciliation Discount Account and Reconciliation VAT Transfer Account, their tables with the settings of every company, and the page; the entries in the sidebar and on the workspace go with them. Vouchers and reconciliations made on the page belong to ERPNext and stay. The CI checks this after removing the app (`bankbote/tests/ci.py`, `check_the_site_without_the_app`).

## What is tested

| Statement | Evidence |
|---|---|
| Rules of the settings with their messages | `test_reconciliation_settings_rules.py` without a bench; `test_reconciliation_settings.py` in a site, also with the German message |
| Discount accounts: rules, warning, proposal per chart, permission of the proposal | `test_reconciliation_settings_rules.py` without a bench; `test_reconciliation_settings.py` in a site |
| Early payment discount: the six worked examples, the cases of each refusal, rounding, one cent per voucher, deduction lines | `test_reconciliation_discount.py` without a bench; reason and preview in `test_reconciliation_ranking.py` and `test_reconciliation_views.py` |
| One settings per company, named by it; the company cannot change; changes tracked | `test_reconciliation_settings.py` |
| Fields, descriptions, collapsed section, permissions, filters of the account fields | `test_reconciliation_files.py` without a bench |
| Accounts Manager, Accounts User, User Permission on Company, service user | `test_reconciliation_settings.py`, `test_reconciliation_api.py` over HTTP, `test_role.py` |
| Header: companies, bank accounts, IBAN in groups of four, disabled settings and bank accounts | `test_reconciliation_header.py` without a bench; `test_reconciliation_api.py` in a site |
| Page and DocType installed with their roles; the bundle builds; removal | the job `frappe` in `.github/workflows/app.yml` (`ci.py`, `check_the_workbench`), `test_desk.py` |
| Sidebar, workspace, German texts of the form, the messages and the components | `test_menu.py`, `test_translations.py` |
| List with groups, counts, paging, search, provider of proposals, notes; reserved, held, partly reconciled and duplicate rows; known and unknown facts; candidates of every kind; IBANs of the payment service learnt from pairs; every kind of preview, its refusals and checks, the three period locks; a preview writes nothing; transit balance and open legs; a person restricted to one company; the service user; queries per list | `test_reconciliation_reading.py` in a site, with a company with a full chart of accounts (`tests/reconciliation_site.py`) |
| Rule proposals: which provider is used, the notices, every shape of interface 1, the limits of `shown`, calls of 200 names | `test_reconciliation_provider_contract.py` without a bench (`provider_contract.py`, covered to 100%) |
| Rule proposals in a site: no provider, interface 1, an older and a newer interface, two providers, `describe` failing, a call failing or answering without its shape, refusals passed on, a failed write rolled back, `record_manual` rolling the booking back, `record_undo` with the reason, only when the provider offers it and rolling the undo back, several invoices paid sent as the list of their indexes, calls of 200 names, the service user refused | `test_reconciliation_providers.py` with a fake provider (`reconciliation_fake_provider.py`) registered under the hook through `patch_hooks` |
| The early payment discount in a site: the six worked examples read, shown, booked and read back with their General Ledger lines, invoices fully paid; the payment schedule settled by terms; after the period; after a credit note; a discount on the whole invoice; the same voucher whatever "Book tax loss on early payment discount" says; a discount account changed after the preview; undo restoring invoice and schedule; a discount as an amount on a line without tax; cash accounting; reverse charge on an ordinary expense account; the reason of a candidate; the cost of the details | `test_reconciliation_discount_site.py` |
| The one source of the taxation per site: without ERP-Germany the box refuses the discount or not, the form shows it and the patch reports nothing; with ERP-Germany a discount on a bank date taxed on agreed consideration, none on one taxed on payments received or on one no period covers, the box not read, the note of the form for a conflict or a missing record and its end once ERP-Germany confirms the box, the periods read for a list at a fixed cost, and the report of the patch | `test_reconciliation_tax_regime_site.py`, on the site without ERP-Germany and, in the CI, again after installing ERP-Germany at one commit |
| Cash accounting without a bench: the transfer of a payment in full, at 19 % and 7 % and of several invoices; partial payments to the cent, the payment that settles the invoice and three payments to one invoice; every refusal with its code, parameters and sentence; invoices with nothing to transfer; earlier transfers named as a word of their own; cancelled vouchers in both forms of the ledger; every taxation of a bank date, with and without VAT transfer accounts; the share of tax against the cases of ERP-Germany; the preview lines and sentences; the rules and the proposal of the VAT transfer accounts; the German sentence keeps the invoice a word of its own | `test_reconciliation_cash_accounting.py` (`cash_accounting.py`, covered to 100%), `test_vat_share.py`, `test_reconciliation_views.py`, `test_reconciliation_settings_rules.py`, `test_reconciliation_facts.py` without a bench |
| Cash accounting in a site: payments in full at 19 %, at 19 % and 7 % and of two invoices on SKR03 and SKR04 numbers with the General Ledger and the balances of both accounts; three payments to one invoice; the preview against the booking, a tax changed after the preview, a row changed in the taxes or the ledger, one bank line with similar account heads merged and the payment cleared with nothing left for another row, a payment refused without merged account heads and one the bank reconciliation would not clear rolled back, an accounting dimension and a project; every refusal in preview, `post`, `post_many` and `draft`, among them Unreconcile Payment with and without a separate advance account, a transfer row naming another invoice, an open draft, an opening invoice and a rounded total; `post_many`; undo after a payment in full and in part, with and without the immutable ledger, a failing reversal, and a new payment afterwards; drafts; the three period locks; invoices with nothing to transfer against the golden previews; assigning vouchers with and without the transfer, and one whose counter lines stand apart on the bank account; a synthetic month whose accounts not yet due equal the tax of the open invoices; a company taxed on payments received without VAT transfer accounts; purchases, fees, transfer legs, bank entries and captures unchanged | `test_reconciliation_posting.py` (`CashAccounting…Test`), `test_reconciliation_capture_site.py` (`CaptureWithCashAccountingTest`); most of them again with the real ERP-Germany in `test_reconciliation_vat_share_site.py` |
| The transfer in a voucher another app describes: the same voucher as by hand for a payment in full, in part and the rest at 19 % and 7 %; the refusals; an unknown, too old or failing ERP-Germany; agreed consideration; the box without ERP-Germany with its notice; a cancelled voucher | `test_interface_vat_transfer.py` in a site, and again with the real ERP-Germany in `test_reconciliation_vat_share_site.py` |
| Cash accounting with rule proposals and discounts: a confirmed proposal whose payment lacks the transfer rolled back with the provider's record, also without VAT transfer accounts; `record_manual` and `record_undo` with the transfer; no discount, a payment less its discount as a partial payment with its transfer | `test_reconciliation_providers.py`, `test_reconciliation_discount_site.py` |
| The settings of cash accounting in a site: the default, settings saved before the tax regime was recorded, the German refusal through REST also for them, every rule of the pairs, the hidden table without ERP-Germany, when the section is shown, the proposal at ERPNext's SKR03 and SKR04 charts creating no account | `test_reconciliation_settings.py` |
| A company without cash accounting sees nothing new: the previews of every kind and their digests and the queries of every reading method equal those recorded on the version before (`reconciliation_golden_previews.json`, see [Golden previews](development.md#golden-previews)); with cash accounting and its pairs, the tests of every function that stays unchanged run again (`…WithCashAccountingTest`), at one query more per method | `test_reconciliation_posting.py` (`GoldenPreviewTest`), `test_reconciliation_reading.py` (`GoldenQueriesTest`, `CashAccountingQueriesTest`), `test_reconciliation_api.py`, `test_reconciliation_capture_site.py` |
| Every kind of voucher with date, reference, remark (also in German), lines and allocations; capping and unallocated credit; partial payment; an invoice with a discount term but no discount account paid without a discount; transfer legs on their own dates; a partly reconciled row; every refusal; two people on one row; ERPNext's own guard; a voucher other than the preview rolled back; the hook after posting; the rights of the voucher's DocType; `post_many`; undo by cancelling and unlinking, with an immutable ledger, in a closed period, with a link stored as "Matched"; the vouchers of a row; drafts, holds and duplicates | `test_reconciliation_posting.py` in a site |
| Capture: the pre-fill of the form from the row, from an invented e-invoice in both syntaxes and from the last invoice, with the origin of every value; tax plans for one and several templates; the difference and its acceptance; the digest; the pairing of files in every bundle form | `test_reconciliation_capture.py` and `test_reconciliation_capture_bundle.py` without a bench (covered to 100 %) |
| Capture on a chart that keeps its rates in Item Tax Templates, next to the ordinary one: one rate, two rates in one invoice, tax in and not in the amount, an e-invoice with two rates, a zero rate on purpose, no rate chosen | `test_reconciliation_capture_site.py` (`ItemRateTest`, also on the protected site); the rules without a bench in `test_reconciliation_capture.py` |
| Capture in a site, run twice, on a site without and on a site with **Protect Attached Files** on the five DocTypes (a Property Setter set up and rolled back by the test): the options for each bundle form, a preview that creates nothing, the invoice with its original and its payment booked in one step, the refusals, a difference that needs the decision, two documents on one row, removing a file, attaching, undoing with the invoice | `test_reconciliation_capture_site.py` |
| Capture on the page: what an edit does to a value and its origin, what the form must hold, what is sent, when the person may confirm, what a drag of files carries | `test_reconciliation_capture_form.py` (the rules run with Node) |
| Every key the page reads is a key of its view model in `views.KEYS`, is declared in `view_keys.js` and is read; the page calls only whitelisted methods | `test_reconciliation_page_contract.py` without a bench |
| The keys of the page, and that they leave the desk's shortcuts free | `test_reconciliation_files.py` without a bench |
| Icons: the shape of the reference, the chain of a row, of a candidate and of an account (with and without a cached logo), the categories and their desk icons, the business transaction codes, the names of authorities, the files of the site as the only images, the brand normaliser and matcher (with invented brands), the merchant behind a payment service | `test_reconciliation_icons.py`, `test_reconciliation_brands.py`, `test_reconciliation_header.py` without a bench (`icons.py`, `brands.py`, covered to 100%) |
| The shipped table of brand aliases: 150 to 250 brands, a valid and unique domain each, no name that is a common word or lies inside another brand's name unless declared, no name that loses a word when it is normalised, terminal texts that find their brand, ordinary texts that find none, no authority | `test_reconciliation_brands.py` (`ShippedTableTest`) without a bench |
| The logo provider: the requests it builds (only a domain, the key only in the header of the lookup, none without a provider and a key), the answers it accepts and refuses, the rate it keeps, the batch and its refusals | `test_reconciliation_logos.py` with a fake HTTP client, without a bench (`logos.py`, covered to 100%) |
| The logo job and the cached logos in a site: nothing requested without a provider or a key, only the domains of companies, each once, private files of the settings, a miss that is asked again after 30 days, the logo in the list and in the header, the number of queries with a provider | `test_reconciliation_logo_site.py` with a fake HTTP client |
| Icons in a site: party images of the row and of its candidates, the party of an IBAN, an image that is no file of the site, a transfer between own accounts, the image attached to a bank, the number of queries for few and for many rows | `test_reconciliation_reading.py`, `test_reconciliation_api.py` |
| The component: what is drawn for each kind, the fallback of a broken image, the palette; lazy loading and fixed size of the image; hidden from assistive technology; where it is used | `test_reconciliation_icon_view.py` (runs `icon_view.js` with Node), `test_reconciliation_page_contract.py` |
| Copying, the clipboard with its fallback, the links of the page and the unchanged markup of the highlighted texts of the detail head | `test_reconciliation_copy_and_links.py` without a bench; the modules `copy.js`, `clipboard.js` and `links.js` run with Node |
| The data of a document: the structure, what a provider's answer may be and what is refused of it, the posted document, the differences, the order of the sources; the table of this page equals the structure | `test_reconciliation_document_data.py`, `test_reconciliation_document_data_contract.py` without a bench (`document_data.py`, covered to 100%) |
| Reading e-invoices: both syntaxes, a credit note, a direct debit, an allowance, two VAT rates, XML in a PDF, every input that is none, and hostile XML (entities, DOCTYPE) | `test_reconciliation_einvoice.py` with invented invoices (`einvoice_samples.py`) without a bench (`einvoice.py`, covered to 100%); the reading itself is tested in einvoice-parser |
| The data of the documents of a detail in a site: e-invoice, provider, posted document, their order, a file that is gone, a provider that fails, the budgets, the queries | `test_reconciliation_document_data_site.py` with a fake provider (`document_data_fake_provider.py`) |
| The widths of the panes: defaults, limits, least widths, what a drag and each key do, what the browser remembers; the separator as a focusable `role="separator"` whose keys are not the page's; rows of the list, head, facts and candidates that do not wrap; the description that shows two lines and says when a match is hidden; the row that stands in while its detail loads | `test_reconciliation_layout.py` (runs `layout.js`, `description_clamp.js`, `detail_in_view.js` and the store with Node) |
| How the page looks: the workbench in a browser with invented data, without a bench, for looking at it and for screenshots | the harness `bankbote/tests/workbench_harness/` ([Development](development.md#the-harness-of-the-workbench)); its fixtures in `test_workbench_harness.py` |
| Which view the page shows and what it remembers; the toggle, the key, the sheet's tables and colours | `test_reconciliation_data_view.py` (runs `data_view.js` with Node), `test_reconciliation_page_contract.py` |

What no test checks yet: how the page, the icons and the proposals of discount accounts and VAT transfer accounts look and behave in a browser; there is no browser test in the CI, and adding one would be a new dependency. The VAT return of a company is not checked against the discounts and transfers of output tax booked: that needs the app that makes it. `python -m bankbote.tests.workbench_samples` writes sample view models of every state, built by `views.py` from the invented test data, for looking at the built bundle without a bench.
