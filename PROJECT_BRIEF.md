# Personal Finance & Investment Manager — permanent project brief

Preserved product requirements from the owner's development package. Use these throughout development. The binding phase sequence and acceptance gates are in [DEVELOPMENT_ROADMAP.md](DEVELOPMENT_ROADMAP.md); [PROJECT_STATUS.md](PROJECT_STATUS.md) identifies the current authorization. A design proposal does not change a requirement.

## A. What to build

1. Personal Expense Management.
2. Three Bank Accounts.
3. One Common Cash Wallet.
4. Two Demat/Broker Accounts.
5. Stock and ETF Transaction Tracking.
6. Fixed Deposit Management.
7. IPO Management.
8. Friend-based IPO Investment Tracking.
9. Separate Financial Dashboards.
10. Financial Reports and Analytics.

## B. How it runs

The owner's laptop is the local server. A mobile browser accesses the same application on the same Wi-Fi; secure remote access is optional. Each GitHub user can clone the repository and create an independent installation with its own local database and financial records. No paid broker or market APIs are required.

## C. Technology preferences

React, TypeScript, Python FastAPI, SQLite, Recharts, Docker Compose, PWA support. Justify any alternatives.

## D–E. Navigation and separate dashboards

1. Overview Dashboard
2. Personal Expense
3. Bank Accounts & Cash
4. Demat & Investments
5. IPO Manager
6. Fixed Deposits
7. Reports & Analytics
8. Settings & Backup

Personal Expense, Demat & Investment, and IPO each have their **own dashboard**. The optional Overview shows the combined financial position.

## F. Personal expense

Daily Spend columns: Date; Day, Month and Year (automatic); Transaction Type; Category; Sub-Category; Payment Mode; Account/Wallet; Amount; Description. Types: Income, Expense, Transfer, Investment, Other. Payment modes: Cash, UPI, Debit Card. Maintain exactly one shared cash wallet for the three banks. Enter opening balances; make later balance corrections through controlled adjustments. Default customizable categories: Food, Transport, Bills, Shopping, Medical, Education, Entertainment, Investment, Personal, Other.

## G. Investments

Two configurable Demat/Broker accounts, linked banks, opening available funds and manually entered existing holdings. Track deposits, withdrawals, Running Account Settlement, stocks, ETFs, purchases, multiple partial sales and history. Include brokerage, STT, GST, stamp duty and other charges on buys and sells. Use weighted average cost for remaining basis and realized P&L. No live prices, current market values, paid feeds or unrealized P&L.

## H. Fixed deposits

Track bank, principal, interest rate, start date, maturity date, maturity amount, interest earned and linked bank account. Record interest type, actual maturity amount where available, and estimated/accrued amounts with explicit assumptions. No renewal or premature withdrawal in v1.

## I. IPOs and friends

The workbook reference is `Managment.xlsx`, **`IPO Managment` sheet only**. Ignore `Sheet1` entirely. Do not collect or copy PAN information. The workbook is a private reference, not a file to distribute.

Planning provenance: `Managment.xlsx` was unavailable and was not inspected in Phase 0. The field list below comes from the owner's package.

Required fields: IPO Name, IPO Price, Value, Apply Account, Payment Account, Application Date, Allotment Date, Allotment Status, Listing Date, Applied Lots, Allotted Lots, Allotted Quantity, Refund Amount, Listing Price, Selling Price, Profit, Total Profit, Settlement Status. **IPO Price = actual application amount; Value = rounded amount advanced to the applicant.** Keep both original amounts permanently. Example: ₹14,972 and ₹15,000.

Maintain a separate settlement ledger: money sent, application amount, blocks, unblocks, refunds, principal returned, profit received and outstanding amounts. Support multiple friends, reusable names, multiple applications per person/IPO, partial repayments and multiple settlements. Allotment statuses: Pending, Allotted, Not Allotted, Cancelled. Track shares received and held, partial/multiple/final sales and charges. Listing price is not a sale. Example: ₹15,000 advanced, ₹15,000 principal returned and ₹3,000 profit received leaves zero principal outstanding.

## J. Financial accuracy

Internal transfers, Demat deposits and stock purchases are not expenses. Stock sales are not personal income. Running Account Settlement is a transfer; IPO refunds are not income. Money advanced to friends is a receivable. Settlement preserves original principal and profit. Use decimal-safe calculations, avoid double-counting and maintain auditable history.

## K. Development rules

Deliver one authorized phase at a time. At each gate, report implementation, files, commands/tests and actual results, limitations and decisions; update `PROJECT_STATUS.md` and await approval. Read the status, architecture and financial rules before continuing. Retain working code and historical financial records; explain schema changes, migrate forward and test compatibility. Write tests for financial calculations. No fake production data, unrelated features, paid APIs or live market integration. Do not publish without explicit permission.
