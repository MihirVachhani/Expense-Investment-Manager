# Dashboards and reports

Open **Overview Dashboard** for the owner's whole financial position. **Personal Expense**, **Demat & Investments** and **IPO Manager** each have their own operational dashboard. Use **Reports & Analytics** to see the underlying rows for a selection. All amounts come from the authenticated SQLite book, in its currency. A new book displays zero totals and an empty state.

## How to read a date filter

- **Activity** includes both endpoints of a date range. Pick explicit dates, a calendar month or a calendar year. The current month/year stops at today's date in the book's time zone. A blank report start means since opening; Personal Expense initially selects year-to-date.
- **Balances** include every posting on or before the through date, including opening balances. A February sale still uses the basis of a January purchase. A category, transaction type or report start does not erase earlier bank cash, holdings or receivables.
- **Corrections** are signed on their own effective date. For instance, a March reversal of a February sale produces an offset in March, even when filtering for sales. Historical source views hide later reversals until their effective date. Names and instrument/issue catalogues use current metadata.

## Overview at book cost

Financial assets are the sum of distinct asset components. Net worth is **financial assets minus outstanding liabilities** at the same cutoff. Expand a component to see its individual ledgers, or select its link to reconcile opening balance, signed movements and closing balance. The equity-and-earnings check explains the same net worth from the other side of the journal.

| Component | What it includes |
| --- | --- |
| Bank balances and cash | Bank statement cash includes both spendable cash and owned IPO liens. The shared wallet is a separate asset. Selecting a bank statement includes both its free and held legs. |
| Demat funds | Available broker cash and pending net sale proceeds are separate. Releasing a pending amount moves it between these components. |
| Investments | Remaining carrying cost of the owner's stocks, ETFs and owned IPO allotments, separated by broker and instrument. |
| FDs | Current carrying principal plus **confirmed** unpaid interest. Estimated accrual, projected maturity and bank quotes are not additional assets. |
| IPO receivables and transit | Actual outstanding friend principal and explicitly agreed unpaid profit; separately, owner pre-debits still in subscription transit. A friend's external bank cash, blocked funds, shares and gross deal profit do not enter owner assets. |
| Other assets | Ordinary transfer transit, unmatched investment funding, and explicitly recoverable withholding. Withholding classified as an expense is not an asset. |
| Liabilities | Posted allotment payables awaiting the actual debit. A verified payment clears the liability and its funding asset together. |

Allocation indicators compare components only when at least two asset groups have positive balances. The percentages are individually rounded; exact currency amounts determine totals. There are no market quotes or unrealized gains.

## Dashboards

**Personal Expense.** Filter the period, attributed account, category and transaction type. Income minus net expenses gives savings. Refunds keep their original expense account/category/mode even if another bank receives the cash. Account cash movement follows the actual statement instead. Monthly income and expenses share one signed chart scale; the table gives exact amounts, savings and the expense change between consecutive full months with activity. Daily, category, payment-mode and account breakdowns use the same postings.

**Demat & Investments.** Use the period, Demat and instrument controls for purchase outlay, gross/net sales, released basis, fees and realized P&L. Purchase cost includes buy charges. Opening holdings and owned IPO allotments contribute carrying basis without becoming another broker purchase. Available/pending cash is the broker's **whole** balance through the end date, even when selecting an instrument. Position status and remaining cost use full history; Open, Partially Sold and Closed can be inspected separately. Stock and ETF histories link to source events and longer reports.

**IPO Manager.** Issue and applicant filters apply to the dashboard, not just the application list. Outcome counts, person-wise settlement status, receivables and issue summaries are end-date facts. The selected period shows actual advances, lien releases, cash refunds, principal returned, profit agreed/received and realized results. Registered IPOs are catalogue records; the opened-issue count uses the cutoff. IPO deal P&L uses issue cost, while owned portfolio P&L uses its existing weighted-average pool. Neither a listing quote nor a profit collection recognizes a second gain.

## Reports & Analytics

Choose a report, set relevant filters, then **Apply filters**. The URL retains the applied selection for reopening while signed in. Totals cover every matching record, even when only one page is visible.

| Report | Scope and useful filters |
| --- | --- |
| Personal activity | Date/month/year, attributed bank or wallet, category and transaction type. Includes personal banking events and bank-paid broker funding fees. |
| Investment activity | Demat, instrument, stock/ETF and transaction type. Returns are based on actual fills; fees and sale proceeds remain separate. |
| Owned positions | As-of end date, Demat, instrument, asset class and position status. Follow **Position history** for the constituent movements. |
| IPO settlements and sales | Issue, applicant, instrument, application's original funding bank or applying Demat, and event type. A multi-application receipt/fill contributes its allocation to each row. To see the actual receiving bank, open its source event or bank balance ledger. |
| Fixed deposit activity | Linked bank and FD action. Distinguishes booked interest, carrying principal, actual bank cash, withholding and unposted observations. |
| Balance ledger | Component, associated account where applicable, and individual ledger. Asset increases are positive; liabilities are displayed as amounts owed. The two clearing ledgers and recoverable withholding are book-wide. |

Select a source number to inspect the complete event, statement references, signed debit-positive legs and correction links. Thus a filtered application can show only its share of a receipt while its source shows the single full bank credit. A changed book or filter invalidates an old continuation cursor; restart with the first page.

Visible workspaces refresh after local postings, on focus, on another tab's update and when a lightweight revision check detects an external commit (every 12 seconds while visible). Background reads still require a valid owner session and do not extend its idle timeout. The refresh buttons are available for immediate checks. All reporting reads use a consistent committed snapshot and `no-store` responses.
