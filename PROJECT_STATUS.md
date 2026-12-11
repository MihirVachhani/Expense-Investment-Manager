# Project status

**2026-12-10 · Phase 6 — Dashboards, Reports and Analytics delivered for approval.** The four dashboards and six report views read committed records from the existing schema **6**. The final native suite passed **118 tests, zero failures and zero skips**. [Dashboard and reporting guide](docs/reports.md). **Phase 7 has not started.**

## Phase 6 delivery

- **Overview:** financial assets at book cost, outstanding liabilities and net worth with an independent reconciliation to posted equity and earnings. The component breakdown includes bank statement balances (including liens), wallet, available and pending Demat cash, remaining owned investment basis, FD carrying principal and verified unpaid interest, friend principal/agreed profit, pre-debit transit, transfer/funding clearing and recoverable withholding. Component and bank drill-downs show the actual supporting journal lines.
- **Personal Expense:** period income, net expenses and savings, end-date bank/cash, daily spending, category and payment-mode distributions and account-wise spending. Income and expense bars use one signed scale, paired with exact monthly figures, savings and comparable expense changes.
- **Demat & Investments:** both accounts, trading funds, purchases, gross/net sales, charges and realized P&L; separate stock and ETF transaction histories; Open, Partially Sold and Closed positions. Period performance respects dated reversals while inventory retains its full cost history.
- **IPO Manager:** per-issue and per-person applications, outcomes, advances, refunds/releases, outstanding principal and agreed profit, collections and realized deal results. Filters scope the dashboard as well as the list. Split receipts and share sales contribute only the selected application's allocation; the underlying event shows the whole posting.
- **Reports & Analytics:** personal activity, investment activity, owned positions, IPO settlements/sales, FD activity and balance-ledger reconciliation. Supports inclusive range/month/year and applicable account, category, instrument, asset class, IPO, applicant, transaction type and position-status filters. Applied selections can be reopened by URL. Page totals cover all matches; a changed book/filter invalidates old cursors.
- **Refresh:** visible workspaces react to committed edits, tab notifications and a 12-second authenticated check for other writers. Passive reads do not renew an idle session. Empty books display actual zero balances. Financial records are not seeded or modified by reporting; schema-6 books require no migration or new dependency.

## Phase 6 verification

Windows · Python 3.13.5 · SQLite 3.49.1 · Node 24.23.0 · Edge. All numerical acceptance cases used disposable books.

| Check | Actual result |
| --- | --- |
| `python -m unittest discover -s tests -v` | **118 passed in 121.673 seconds**, 0 failed, 0 skipped. Nine additional tests since Phase 5: seven financial/report tests, one real browser journey and one HTTP access/idle-session test. An ambiguous label shared by a dashboard filter and the posting form was corrected before the final full run. |
| Mixed-book reconciliation | **₹303,636.20 assets − ₹200.00 unpaid allotment = ₹303,436.20 net worth.** Checked every component against its ledger report, including ₹321.20 investment basis, ₹10,050 FD assets, ₹9,750 IPO receivables and ₹5 recoverable withholding. External sale profit left owner net worth unchanged; a subsequent ₹30 owned sale gain raised net worth by exactly ₹30. |
| Date and filter correctness | Verified a February sale and its March reversal in separate periods, negative monthly expenses after a refund, cross-bank expense attribution, retained opening basis, closed/partial positions, selected IPO/applicant allocations and totals wider than a SQLite integer. Releasing or paying a lien never counts it twice. |
| Browser, pagination and refresh | Verified empty-book totals, a commit outside the browser detected without clicking refresh, and a real posting in another tab updating an open Overview. Exercised all four dashboards, source events, URL reload, chart rendering and 390-pixel layout. A two-page 31-row selection retained its full expense total on both pages. |
| Recovery | Native HTTP/CLI backup and restore reproduced the same dated Overview (**₹493.87 net worth** in the recovery fixture) and filtered IPO settlement report, alongside the earlier module dashboards and receipts. |
| Build and static checks | `npm --prefix frontend run api:types`, `npm --prefix frontend run api:check` and `npm --prefix frontend run build` passed. `ruff check backend tests` passed; `python -m pip check` found no broken requirements. `python -m doctest -v FINANCIAL_RULES.md`: **45 passed**. |
| Container | `docker-compose --env-file .env.example config --quiet` passed. The container recovery drill now also compares Overview and report results; execution remains unverified on this host because no Docker Engine is available. |

## Phase 6 file manifest

| Action | Files relative to the repository root |
| --- | --- |
| Created — reporting backend | `backend/report_models.py`, `backend/report_book.py`, `backend/report_flows.py`, `backend/reports.py`, `backend/report_routes.py` |
| Created — UI, tests and guide | `frontend/src/bookRefresh.ts`, `frontend/src/bookSignals.ts`, `frontend/src/reports/controls.tsx`, `frontend/src/reports/Overview.tsx`, `frontend/src/reports/Reports.tsx`, `frontend/src/reports/reports.css`, `frontend/scripts/analytics-check.mjs`, `tests/test_reports.py`, `docs/reports.md` |
| Updated — backend integration | Under `backend/`: `web.py`, `owner.py`, `routes.py`, `personal_models.py`, `personal_reads.py`, `personal_routes.py`, `investment_models.py`, `investment_reads.py`, `investment_routes.py`, `ipo_models.py`, `ipo_reads.py`, `ipo_routes.py`, `fd_routes.py` |
| Updated — frontend and verification | `.dockerignore`, `tests/test_service.py`, `tests/compose_recovery.py`; under `frontend/src/`: `api.ts`, `contracts.d.ts`, `Workspace.tsx`, `pages.ts`, `personal/state.tsx`, `personal/FinanceWorkspace.tsx`, `personal/dashboard.tsx`, `investments/InvestmentWorkspace.tsx`, `investments/dashboard.tsx`, `investments/history.tsx`, `products/shared.tsx`, `products/IPOManager.tsx` |
| Updated — documentation | `README.md`, `ARCHITECTURE.md`, `DATABASE_DESIGN.md`, `DEVELOPMENT_ROADMAP.md`, `FINANCIAL_RULES.md`, `PROJECT_STATUS.md`, `docs/architecture.md`, `docs/personal-finance.md`, `docs/investments.md`, `docs/ipos.md` |

**Approval gate:** Phase 6 is complete and awaiting owner approval. Existing schema-6 installations use the updated backend and rebuilt frontend; reporting uses the same dataset. No later phase or publication was started.

<details>
<summary>Historical record: Phases 4 and 5, fixed deposits and IPOs</summary>

**2026-12-10 · Phases 4 and 5 delivery checkpoint.** Both workspaces passed 109 native tests on schema 6 before the owner authorized Phase 6. [Fixed Deposits](docs/fixed-deposits.md) · [IPO Manager](docs/ipos.md).

## Phase 4 — Fixed Deposit Management (schema 5)

Implemented FD contracts, explicit simple/compound/payout/manual conventions, dated projections and quotes, verified interest accruals and allocations, payouts/capitalization, documented withholding, maturity redemption and append-only corrections. FD balances use the shared journal; principal transfers are excluded from personal spending. The dashboard separates original and carrying principal, estimated/confirmed interest, bank distribution, upcoming/overdue maturities and unknown forecasts. No renewals or early exits. See [FD guide](docs/fixed-deposits.md).

**Phase 4 gate before starting Phase 5:** `python -m unittest discover -s tests -v` passed **93/93 in 86.340 s**, including five new financial tests and the real FD browser journey. `npm --prefix frontend run api:types`, `api:check`, `build` and `python -m doctest FINANCIAL_RULES.md` passed. The browser opened ₹10,000, retained its ₹10,800 estimate, redeemed ₹10,780 cash plus ₹10 documented withholding, recognized ₹790 actual interest and reported zero personal income/spending from the FD. A preflight validation failure on SQLite row-to-model conversion was corrected before this gate. Phase 5 is separately authorized in the same request.

**Files:** created `database/migrations/0005_fixed_deposits.sql`, `backend/schema_upgrade.py`, `backend/fd_math.py`, `backend/fd_models.py`, `backend/fixed_deposits.py`, `backend/fd_routes.py`, `frontend/src/products/shared.tsx`, `frontend/src/products/FixedDeposits.tsx`, `frontend/scripts/fd-check.mjs`, `tests/product_fixture.py`, `tests/test_fixed_deposits.py`, `docs/fixed-deposits.md`. Updated `backend/database.py`, `journal.py`, `personal.py`, `personal_reads.py`, `personal_integrity.py`, `web.py` (all under `backend/`), `.dockerignore`, `frontend/src/Workspace.tsx`, `frontend/src/contracts.d.ts`, `tests/test_service.py` and this status record. Historical phase reports follow below.

## Phase 5 — IPO Management (schema 6)

- Issue master with dates, price band, stock identity, lot size, issue details and description. Each application retains applicant, applying custody, actual payment source, date, lots, description and the separate original **IPO Price** and **Value**. Both owned Demat accounts and reusable inline friend names/external accounts are supported. A correction links a new version to the original with its own effective date.
- Confirmed liens, actual subscription debits, unused releases, cash refunds, partial allotments and later bank debits are distinct events. An owned allotment creates one acquisition in the correct broker pool. Friend holdings and sales stay outside the owner's investments. Listing observations are separate from actual partial/final fills and charges.
- Friend advances, cumulative agreed profit and actual bank receipts have separate principal/profit components. One receipt can settle several applications of the same person. Outstanding balances are derived; an unmatched original Value remains visible. The dashboard includes per-issue lots and application totals, outcomes, bank/free/held balances, transit, refunds, friend-wise balances, realized results and settlement history, with dated drill-downs.
- The browser and server use the existing receipt service. The same command key replays its original result; separate statement references prevent double-booking across the relevant bank, broker or external account. Multi-application fills/receipts reverse together, leaving the originals visible.

## Phases 4–5 verification

Final native checks on Windows: Python 3.13.5, SQLite 3.49.1, Node 24.23.0 and installed Edge. All test books were disposable.

| Check | Actual result |
| --- | --- |
| `python -m unittest discover -s tests -v` | **109 passed in 87.413 seconds**, 0 failed, 0 skipped. Relative to Phase 3: 6 FD tests, 12 IPO tests, 2 product migration tests and 2 new browser journeys. The existing HTTP/CLI recovery drill was also extended. |
| FD accounting and calculation | Bank → FD principal is an internal transfer. Tested ACT/365F across leap day, anchored month-end fractional periods, final versus per-period rounding, unsupported conventions, actual quotes, coupon allocations, capitalization net of documented withholding, maturity and signed reversal. Verified confirmed coupons replace the relevant projection and paid coupons do not inflate maturity cash. Renewal and early redemption are unavailable. |
| IPO reference example | ₹14,972 application amount and ₹15,000 original Value stayed intact. A ₹6,500 receipt (₹6,000 principal + ₹500 profit) and a ₹11,500 receipt (₹9,000 + ₹2,500) left **₹0 principal due, ₹0 profit due, ₹3,000 profit received, Completed**. In Edge the first response was deliberately lost after commit; recovering its receipt did not post a second payment. The phone-sized layout also passed. |
| Custody, sales and duplicate protection | Covered both Demats, multiple friends/applications/issues, Pending/Cancelled/Not Allotted/Allotted, confirmed release versus refund, shares before statement debit, original corrections and overpayment/oversale rejection. Two owned IPO units sold at ₹120 with ₹0.10 charges on each fill gave **₹39.80 deal profit** at issue cost and **₹89.80 portfolio gain** in the mixed weighted-average pool. These are separate measures of the same fills. Duplicate/concurrent receipts, stale sales, backdated reference reuse and a corrupted external fill were checked. |
| Upgrade and restore | A populated 4 → 5 → 6 upgrade preserved historical journal rows, broker holdings/sales, FD terms/accruals, references, receipts, a custom index and dataset identity. An unhandled cascading extension rolled back. Native HTTP/CLI backup and restore reproduced the FD dashboard, partially settled friend balances, portfolio and original write receipts after a fresh login. |
| Frontend and static checks | `npm --prefix frontend run api:types`, `npm --prefix frontend run api:check` and `npm --prefix frontend run build` passed. `python -m doctest -v FINANCIAL_RULES.md`: **45 passed**. `ruff check backend tests` and `python -m pip check` passed. No new runtime dependencies. |
| Container | Compose configuration passed. `tests/compose_recovery.py` now includes FD and IPO receipt recovery; container runtime execution remains unverified because this host has no Docker Engine. |

## Phase 5 and integration file manifest

| Action | Files relative to the repository root |
| --- | --- |
| Created — schema and services | `database/migrations/0006_ipo_manager.sql`; `backend/ipo_models.py`, `backend/ipo_ledger.py`, `backend/ipos.py`, `backend/ipo_reads.py`, `backend/ipo_routes.py` |
| Created — UI, acceptance and usage | `frontend/src/products/IPOManager.tsx`, `frontend/src/products/IPOForms.tsx`, `frontend/src/products/IPOReceipts.tsx`, `frontend/src/products/products.css`, `frontend/scripts/ipo-check.mjs`, `tests/test_ipos.py`, `tests/test_product_upgrades.py`, `docs/ipos.md` |
| Integrated — financial book/API | Under `backend/`: `database.py`, `schema_upgrade.py`, `journal.py`, `personal.py`, `personal_models.py`, `personal_reads.py`, `personal_integrity.py`, `investments.py`, `investment_models.py`, `investment_state.py`, `investment_reads.py`, `investment_integrity.py`, `fd_math.py`, `fixed_deposits.py`, `web.py` |
| Integrated — frontend, packaging and recovery | `.dockerignore`; under `frontend/src/`: `Workspace.tsx`, `pages.ts`, `contracts.d.ts`, `personal/accounts.tsx`, `personal/state.tsx`, `investments/dashboard.tsx`, `investments/desk.tsx`, `investments/history.tsx`, `products/shared.tsx`, `products/FixedDeposits.tsx`; `tests/product_fixture.py`, `tests/test_fixed_deposits.py`, `tests/test_service.py`, `tests/compose_recovery.py` |
| Updated — guides and status | `README.md`, `ARCHITECTURE.md`, `DATABASE_DESIGN.md`, `FINANCIAL_RULES.md`, `DEVELOPMENT_ROADMAP.md`, `PROJECT_STATUS.md`, `docs/architecture.md`, `docs/operations.md`, `docs/personal-finance.md`, `docs/fixed-deposits.md` |

**Reference at delivery:** `Managment.xlsx` was not present in the workspace, including ignored project files. The implementation follows the supplied `IPO Managment` labels and examples; private cell formulas and the legacy `Collect` meaning were not verified. `Sheet1` was not opened and no PAN data was imported. Back up an existing book with its current release before migrating.

</details>

<details>
<summary>Historical record: Phase 3 Demat and Stock/ETF Management</summary>

**2026-12-09 · Phase 3 delivery checkpoint.** Schema 4 and the investment workspace passed 87 native tests before the owner authorized Phases 4 and 5. See [Using the investment ledger](docs/investments.md).

## Phase 3 delivery

- Two configurable Demat slots with nicknames, broker names, linked banks, explicit opening funds, available cash and pending proceeds. Manual opening stock/ETF holdings require units and a known total carrying cost. Configuring a broker does not move money out of its linked bank.
- New deposits, withdrawals, Running Account Settlement, signed corrections, delayed transfer confirmations, and per-sale cash releases post atomically. A direct deposit requires its bank reference. Existing Phase 2 funding matches its original clearing entry without a second bank debit; a partial match retains the destination broker across relinking. RAS principal is neither personal income nor realized investment profit.
- Per-instrument unit/quote precision, exact fill preview and posting, all five charge components, multiple partial sales and explicit or automatic acquisition links. Weighted-average basis is isolated per broker/instrument with cumulative half-even rounding. A reversal restores the old interval and source quantities after dependent settlements are unwound. There is no price feed, paid API, market valuation or unrealized P&L calculation.
- Separate as-of Investment Dashboard, per-account performance, Stock and ETF tables, acquisition-level status/history, buy/sell and settlement forms, instrument maintenance, and consolidated trade history with filters and pagination. History shows original and compensating values separately, including signed quantities, charges, basis, proceeds and P&L. Historical drill-downs from the dashboard carry its cutoff date.
- Migration 4 preserves existing dataset, owner, bank/event/receipt IDs and journal amounts while allowing broker-only entries without an invented bank source. Full checks and validated backups reconcile broker cash, position basis, source allocations, dated settlements and reversals. The browser shares the existing receipt service, retains only an opaque unresolved key in tab storage, and keeps private drafts in memory.

## Phase 3 file manifest

| Action | Files (relative to the repository root) |
| --- | --- |
| Created — migration and backend | `database/migrations/0004_broker_ledger.sql`, `backend/investment_models.py`, `backend/investment_math.py`, `backend/investment_state.py`, `backend/investments.py`, `backend/investment_reads.py`, `backend/investment_integrity.py`, `backend/investment_routes.py` |
| Created — investment UI and shared receipt handling | `frontend/src/ledgerActions.ts`; under `frontend/src/investments/`: `InvestmentWorkspace.tsx`, `desk.tsx`, `configuration.tsx`, `trades.tsx`, `cash.tsx`, `dashboard.tsx`, `history.tsx`, `investments.css` |
| Created — tests and guide | `tests/test_investments.py`, `frontend/scripts/investment-check.mjs`, `frontend/scripts/investment-drafts-check.mjs`, `docs/investments.md` |
| Modified — journal, reports and API integration | `backend/book.py`, `backend/database.py`, `backend/journal.py`, `backend/personal.py`, `backend/personal_integrity.py`, `backend/personal_models.py`, `backend/personal_reads.py`, `backend/web.py` |
| Modified — frontend, deployment and acceptance | `frontend/src/Workspace.tsx`, `frontend/src/pages.ts`, `frontend/src/contracts.d.ts`, `frontend/src/personal/FinanceWorkspace.tsx`, `frontend/src/personal/history.tsx`, `.dockerignore`, `tests/test_service.py`, `tests/compose_recovery.py` |
| Modified — documentation | `README.md`, `PROJECT_STATUS.md`, `ARCHITECTURE.md`, `DATABASE_DESIGN.md`, `FINANCIAL_RULES.md`, `docs/architecture.md`, `docs/operations.md`, `docs/personal-finance.md` |

## Phase 3 verification record

Windows, clean Python 3.13.5 environment, SQLite 3.49.1, Node 24 toolchain and installed Edge. All example books were disposable.

| Command / scenario | Actual result |
| --- | --- |
| `python -m venv …`; `python -m pip install --require-hashes -r requirements.txt`; `python -m pip check` | Clean hash-verified Python install passed; no broken requirements. |
| `npm --prefix frontend ci --offline --include=optional --no-audit --no-fund` | Clean install of the unchanged lockfile succeeded from cached packages after the first install timed out. No new runtime dependencies or external broker services. |
| `npm --prefix frontend run api:types`; `npm --prefix frontend run api:check`; `npm --prefix frontend run build` | Generated types matched FastAPI. TypeScript and Vite production build passed, including the separately loaded investment UI. |
| `python -m unittest discover -s tests -v` | **87 passed, 0 failed, 0 skipped in 85.901 s** on the final clean-environment run. Includes 22 new investment backend tests, two new investment browser journeys, and the extended HTTP recovery test. |
| Brief's trade example | Bought 20 at ₹500, sold 10 at ₹600 and 10 at ₹650, zero fees: ₹1,000 then ₹1,500 gain, ₹12,500 proceeds, **₹2,500 realized P&L, 25.00% return, Closed, zero remaining units/basis**. The UI also exercised pending proceeds and their actual release. |
| Multiple purchases and charges | Separate multi-buy case produced ₹151 weighted-average unit cost; a selected acquisition did not determine the basis. Fees on buys and sells, a later acquisition resetting the interval and final liquidation reconciled to **₹265.00** net gain and **₹35.00** trade charges. |
| Other financial/integrity evidence | Tested broker isolation, stock vs fractional ETF, three-decimal currency, half-even ties/final residual, zero basis, negative-net sales, stale or insufficient inventory/funds, concurrent retry/oversale, source allocation splits, restoring a reversal's rounding interval, reopened status, wide lifetime totals, injected failure rollback and refusal to publish a corrupted backup. Tested new vs matched funding, partial/delayed RAS, linked-bank changes, separate bank/broker fees, multi-sale releases and stale settlement preconditions. |
| Installation, HTTP and browser | Upgraded an owned, populated schema-3 book and compared personal event data, lines, references and receipts. Unmigratable custom dependencies rolled back. The HTTP/CLI drill backed up and restored a partially sold ETF with **0.98** realized gain and **10.98** pending cash and replayed its original sale receipt. Real Edge workflows covered broker setup, fills, losing a committed sale reply, settlement, filtered history, separate tables and 390 px layout. Concurrent-browser-state checks prevented silent source substitution, stale settlement posting, and acknowledgement of a new identical draft using an old receipt. |
| `python -m doctest -v FINANCIAL_RULES.md`; `ruff check backend tests` | **45 arithmetic examples passed**; Python lint passed. |
| `docker-compose --env-file .env.example config --quiet` | Configuration passed. The container drill also covers an ETF purchase, partial sale, receipt and restored portfolio, but could not run here without a Docker Engine. |

Independent accounting/design, posting-integrity and browser reviews informed the final handling of existing bank advances, fee attribution, signed reversal history, receipt recovery and stale sale/settlement drafts.

## Phase 3 limits and approval gate

1. Management reporting is at recorded execution prices and historical cost in the book currency. The owner selects instrument precision and actual proceeds availability; there is no inferred tax, margin, short selling, market pricing or broker order execution. Backdated movements cannot silently recost later fills; corrections are linked reversals and rebookings.
2. Native setup, browser and recovery checks passed. The existing container runtime check remains open: run `python tests/compose_recovery.py` on a Linux Docker Engine with Compose v2. Physical-device networking and PWA acceptance remain later deployment gates.
3. Phase 3 was delivered for approval at that time. Proposed MIT licensing still awaits approval before publication. No commit, remote, push or publication was made.

</details>

<details>
<summary>Historical record: Phase 2 personal finance and bank management</summary>

**2026-12-09 · Phase 2 — Personal Expense and Bank Management delivered for approval at that time.** Schema 3 was verified with 63 native tests before the owner authorized Phase 3.

## Phase 2 delivery

- New owner setup leads into the three-bank/one-wallet opening workflow. All four opening amounts (including zero), date, bank metadata and status are explicit. Accounts can be renamed/inactivated, and balances corrected with signed, reasoned adjustment events. No direct edit of posted balances.
- Daily Spend shows all eleven required columns, with server-derived calendar fields, account/date filters, cursor pagination, per-account signed changes, and inspectable journal lines. The ten default categories can be customized; subcategories can be added, renamed and archived. Original labels remain on posted rows.
- Income, expenses, bank transfers, cash withdrawals/deposits/receipts, investment funding references, fees, pending destination credits, partial refunds and linked reversals use one journal. Only personal income/expense legs enter savings. Book currency locks on the first nonzero posting. Backdating cannot create a historical overdraft; balances and reporting aggregates are exact, including beyond JavaScript's safe integer range.
- The Personal Dashboard shows period income, net expenses and savings, as-of bank and cash balances, monthly expense chart with exact tabular values, daily spending, category/mode breakdown and account activity with statement drill-down. Data comes from SQLite. A bank investment debit is held in investment-funding clearing pending a future broker match.
- Balanced entries, command receipts and source references commit atomically. A lost-response retry returns the original ID. Receipt recovery across navigation retains the opaque retry key; inspecting the receipt does not discard a different unsent draft. Checks and backups reconcile the financial facts against posted lines, allocations and historical cash balances.

## Phase 2 file manifest

| Action | Project files |
| --- | --- |
| Created — schema and backend | `database/migrations/0003_personal_journal.sql`, `backend/journal.py`, `backend/personal.py`, `backend/personal_models.py`, `backend/personal_routes.py`, `backend/personal_reads.py`, `backend/personal_integrity.py` |
| Created — personal UI | `frontend/src/personal/FinanceWorkspace.tsx`, `accounts.tsx`, `dashboard.tsx`, `entry.tsx`, `history.tsx`, `state.tsx`, `personal.css` (all in `frontend/src/personal/`) |
| Created — checks and guide | `tests/test_personal.py`, `frontend/scripts/personal-check.mjs`, `docs/personal-finance.md` |
| Updated — owner/API/storage integration | `backend/book.py`, `backend/contracts.py`, `backend/database.py`, `backend/owner.py`, `backend/web.py` |
| Updated — frontend/build | `frontend/src/main.tsx`, `frontend/src/pages.ts`, `frontend/src/Workspace.tsx`, `frontend/src/SettingsPanel.tsx`, `frontend/src/api.ts`, `frontend/src/contracts.d.ts`, `frontend/package.json`, `frontend/package-lock.json`, `frontend/vite.config.ts`, `.dockerignore` |
| Updated — acceptance and recovery | `tests/test_owner.py`, `tests/test_service.py`, `tests/compose_recovery.py`, `frontend/scripts/browser-check.mjs` |
| Updated — documentation | `README.md`, `ARCHITECTURE.md`, `DATABASE_DESIGN.md`, `FINANCIAL_RULES.md`, `docs/architecture.md`, `docs/operations.md`, `PROJECT_STATUS.md` |

## Phase 2 verification record

Windows, Python 3.13.5 / SQLite 3.49.1 / Node 24.23.0 / Edge 158.0.4370.61. Tests used disposable books, including an owned schema-2 book. No real financial data was entered or uploaded.

| Command or check | Actual result |
| --- | --- |
| `python -m venv …`; `python -m pip install --require-hashes -r requirements.txt`; `python -m pip check` | Clean Python environment installed; no broken requirements. |
| `npm --prefix frontend ci`; `npm --prefix frontend run api:types`; `npm --prefix frontend run api:check`; `npm --prefix frontend run build` | Clean npm install, generated contracts, schema comparison, TypeScript and Vite production build passed. Recharts 3.11.3 is bundled in the lazy-loaded financial module. |
| `python -m unittest discover -s tests -v` | **63 passed, 0 failed, 0 skipped in 56.781 s** on the final clean-environment run. Includes 15 new real-SQLite personal tests and two new HTTP/browser integration tests. |
| Financial evidence | Duplicate concurrent transfers yielded one posting. Competing spends could not overdraw. An injected failure on the destination leg left no event, receipt or occurrence. Refund/fee/reversal dimensions, partial confirmations, per-transfer caps, same-amount independent purchases, non-INR scales, currency-change races, wide totals and immutable history were exercised. Backup validation refused a balanced journal whose expense header disagreed with its signed lines. |
| Browser/HTTP evidence | Real owner onboarding and explicit openings; cross-client currency change preserved the unsent draft until acknowledged; categories/subcategories; actual postings, refund, statement and chart; date/mode/account dimensions; currency lock and narrow viewport. A lost transfer reply retried with the same key. A separate reply delayed until after navigation left its receipt recoverable on the next screen. The browser reconciled income **500.00**, expenses **101.00** (including a **1.00** fee), savings **399.00**. |
| Recovery evidence | The native CLI/API drill exported and restored a posted book to a new path, rejected the old session, returned the same receipt on retry and reproduced the complete dated dashboard. Upgrade tests retained owner, preferences and dataset identity. |
| `python -m doctest FINANCIAL_RULES.md`; `ruff check backend tests` | All 45 arithmetic examples and the Python lint check passed. |
| `docker-compose --env-file .env.example config --quiet` | Configuration passed. No local Docker Engine named pipe was available; the extended financial container recovery test was not executed here. |

Accounting design/test review informed the dated-balance, retry, fee, refund and clearing cases. An independent browser lifecycle review identified an in-flight navigation/receipt race; the implementation and real browser regression cover it. An intermediate suite run exposed a stale Vite command lock from a previous test process on Windows. The proxy test now has an isolated temporary cache/lock and reports the actual startup log; both the targeted retest and final full suite passed.

## Phase 2 limits and approval gate

1. The book is single-currency; cash/bank overdrafts and inferred opening liabilities are not modeled. Linked allocations must be dated on or after the latest activity for their original entry. A correction appends history rather than rewriting it.
2. Broker accounts and trades are Phase 3. Funding references already moved out of the bank are recorded once in clearing; a later broker match must use that event. No paid or live market data is used.
3. Docker runtime sign-off remains open from Phase 1. Run `python tests/compose_recovery.py` with a Linux Docker Engine and Compose v2 to verify the non-root image, real posting and volume-loss recovery. Phone-sized layout was tested in Edge; physical Wi-Fi/tailnet/PWA acceptance remains Phase 7.
4. **Awaiting owner approval of Phase 2.** Phase 3 requires separate authorization. The proposed license remains subject to approval before publication; no commit, remote, push or upload was made.

<details>
<summary>Historical record: Phase 1 foundation and refinements</summary>

**2026-12-09 · Phase 1 — Project Foundation implemented and verified natively.** At that gate, the Docker runtime check remained open and Phase 2 had not started.

## Phase 1 refinements — latest verification (2026-12-09)

- Settings trims edited time zones and resolves them through `Intl.DateTimeFormat`. The legacy ICU spelling `Asia/Calcutta` is normalized to `Asia/Kolkata`; a spelling-only edit shows the saved value without sending an empty PATCH. The Book currency hint explains when it will lock. Setup, login and settings forms associate HTTP 422 `Problem.field_errors` with the relevant controls. The redundant mobile dateline hiding rule was removed.
- Both `GET` and `HEAD` on `/app` and `/app/` return a direct 303 to `/app/overview` for a signed-in owner or `/?next=overview` for a guest. The Host check accepts the configured authority with its scheme's default port explicit or omitted; a different host or nonmatching port is still rejected.
- `OwnerStore.session()` validates using a read transaction. At 60 seconds since the last touch it releases that snapshot, acquires the writer and rechecks authorization, expiry and the timestamp before updating. Regression tests cover reads during a reserved writer, the 59/60-second boundary, and expiry or revocation while a refresh waits.

| Command | Result |
| --- | --- |
| `npm --prefix frontend run api:check` | Passed; the generated TypeScript contract matches FastAPI. |
| `npm --prefix frontend run build` | TypeScript and Vite production build passed. |
| `python -m unittest discover -s tests -v` | **46 passed, 0 failed, 0 skipped in 42.925 s**, including live HTTP and desktop/mobile-viewport browser checks. |
| `python -m doctest FINANCIAL_RULES.md` | Passed. |

`ruff check backend tests` also passed. Modified files: `backend/owner.py`, `backend/web.py`, `frontend/src/api.ts`, `frontend/src/AuthForm.tsx`, `frontend/src/SettingsPanel.tsx`, `frontend/src/components.tsx`, `frontend/src/styles.css`, `frontend/scripts/browser-check.mjs`, `tests/test_owner.py`, `tests/test_service.py`, and `PROJECT_STATUS.md`. No schema change or new approval decision was needed for these refinements.

## Phase 1 delivery

- FastAPI/Uvicorn serves the compiled React/TypeScript application and versioned owner API. `/status` and `/api/health` remain public readiness checks. Protected deep links resume after login. The Vite development proxy and generated TypeScript API contract are checked separately.
- A locally issued, expiring, single-use token bootstraps one private owner. Argon2id password verification, throttled sign-in, opaque HttpOnly sessions, idle/absolute expiry, CSRF and origin validation, sign-out and redacted audit events are active. Signing out invalidates the server session and open tabs recheck access.
- Eight destinations, desktop sidebar/header and touch navigation drawer. Settings really save currency (INR default), date format, IANA time zone and light/dark appearance. The three dashboard destinations are separate, explicitly labelled placeholders. No financial posting modules or fabricated balances were added.
- `0002_owner_foundation.sql` extends the original schema in place. A restored copy retains book identity, owner and preferences, and cannot reuse the old session or setup proof. CLI recovery works without valid HTTP-listener configuration. Native and multi-stage Compose setup, upgrade and recovery instructions are documented.

## Phase 1 file manifest

| Action | Files (relative to the repository root) |
| --- | --- |
| Created: backend/storage | `backend/book.py`, `backend/contracts.py`, `backend/owner.py`, `backend/routes.py`, `database/migrations/0002_owner_foundation.sql` |
| Created: frontend build | `frontend/package.json`, `frontend/package-lock.json`, `frontend/tsconfig.json`, `frontend/vite.config.ts`, `frontend/scripts/contracts.mjs` |
| Created: frontend source | `frontend/src/main.tsx`, `frontend/src/Workspace.tsx`, `frontend/src/AuthForm.tsx`, `frontend/src/SettingsPanel.tsx`, `frontend/src/components.tsx`, `frontend/src/api.ts`, `frontend/src/pages.ts`, `frontend/src/contracts.d.ts`, `frontend/src/styles.css` |
| Created: checks/tooling | `frontend/scripts/browser-check.mjs`, `tests/test_owner.py`, `tests/compose_recovery.py`, `requirements.in`, `ruff.toml` |
| Modified: backend/tests | `backend/__main__.py`, `backend/config.py`, `backend/database.py`, `backend/snapshots.py`, `backend/web.py`, `tests/test_database.py`, `tests/test_service.py`, `tests/test_snapshots.py` |
| Modified: build/deploy | `frontend/index.html`, `requirements.txt`, `Dockerfile`, `compose.yaml`, `.dockerignore`, `.env.example`, `.gitignore`, `.github/workflows/verify.yml` |
| Modified: documentation | `README.md`, `ARCHITECTURE.md`, `DATABASE_DESIGN.md`, `docs/architecture.md`, `docs/operations.md`, `PROJECT_STATUS.md` |
| Replaced/retired | `frontend/app.js` and `frontend/styles.css` were replaced by the React entry/components and their stylesheet. Waitress was removed from the runtime dependency list. |

## Phase 1 verification record

Windows / Python 3.13.5 / SQLite 3.49.1 / Node 24.23.0 / Edge 158.0.4370.61. A disposable Python environment and disposable books were used; no owner password or default project database was created for the user.

| Command or check | Observed result |
| --- | --- |
| `python -m venv …`; `python -m pip install --require-hashes -r requirements.txt`; `python -m pip check` | Clean install passed; no broken requirements. FastAPI 0.166.0, Uvicorn 0.56.0, Pydantic 2.14.4 and argon2-cffi 25.1.0. Verified Waitress absent. |
| `npm --prefix frontend ci`; `npm --prefix frontend run api:check`; `npm --prefix frontend run build` | Clean lockfile install, OpenAPI type comparison, TypeScript check and Vite 8.4.2 production build passed on Node 24. The host's default Node 20.18 is too old for this Vite; the supported toolchain was used without changing the global installation. |
| `python -m unittest discover -s tests -v` | **42 passed, 0 failed, 0 skipped in 41.202 s** on the initial foundation's clean-environment run, before the refinements above. Includes the original storage/money checks, owner/expiry/race tests, real subprocess servers, actual HTTP, the dev proxy, HTTPS-origin cookie flags and browser workflows. |
| Browser acceptance | A fresh owner was created at 1280×800. All eight links were present; settings survived reload, and logout removed access in a second tab. A separate 390×844 touch-emulated browser signed in, resumed a protected deep link, navigated the drawer and read the same saved preferences without horizontal overflow. Both public readiness states rendered in Edge. |
| Native persistence and recovery | Served a migrated schema-1 copy with the same dataset ID. An owned schema-2 book retained its preferences/session after server restart. After backup and restore, the old cookie was rejected, setup stayed closed, and the original owner signed in with preserved settings. |
| `python -m doctest FINANCIAL_RULES.md`; `ruff check backend tests` | All 45 arithmetic doctest prompts passed; Python lint passed. These examples do not constitute a financial posting engine. |
| `docker-compose --env-file .env.example config --quiet`; custom published port check | Standalone Compose 2.39.4 validated the configuration. The loopback port and browser-facing origin agreed with an override. |
| `docker-compose -p tracker-phase1-check --env-file .env.example build` | **Blocked before image build:** no Windows `docker_engine` named pipe; Docker Engine and WSL are unavailable on this host. No container launch or hosted CI success is claimed. |

Independent backend/storage and frontend/acceptance reviews led to partial preference updates, explicit upstream bind mode, pre-sanitization FK checks, session-safe recovery, validated dev origin, browser deep-link return and tab synchronization. An initial native-build binding issue was resolved with a clean Node 24 install; a multi-tab browser harness failure was corrected by creating a shared Playwright browser context before the final passing run.

## Phase 1 open gate and decisions

1. Run **`python tests/compose_recovery.py`** on a Linux Docker Engine with Compose v2 before signing off the container path. It uses its own random project/port, builds and starts the image, checks the non-root UID, creates an owner, saves preferences, exports a snapshot, deletes its own disposable volume, and restores into a fresh one. The workflow runs this same command.
2. Mobile **layout** was verified in an emulated touch viewport. Physical-device Wi-Fi, private remote access and PWA installation remain the later Phase 7 gates. The current supported quick start publishes on laptop loopback.
3. Await owner review of Phase 1. Separate authorization is required for **Phase 2 — Personal Expense and Bank Management**. MIT remains proposed pending approval before public distribution. No commit, remote, push or publication was made.

<details>
<summary>Historical record: approved Phase 0 architecture and database planning</summary>

**2026-12-09 · Phase 0 — Architecture and Database Planning: delivered for review at that time.** The complete project package governed phase numbering and requirements. That pass changed documentation only.

## Current delivery and file manifest

| Action | Project file | What to review |
| --- | --- | --- |
| Created | [PROJECT_BRIEF.md](PROJECT_BRIEF.md) | Permanent product requirements, three separate dashboards, all IPO fields and private-reference boundary. |
| Created | [ARCHITECTURE.md](ARCHITECTURE.md) | React/TS + FastAPI transition, SQLite/Compose, API and owner sessions, local/mobile/tailnet access, PWA, recovery, and eight screen wireframes. |
| Created | [DATABASE_DESIGN.md](DATABASE_DESIGN.md) | Logical tables, key relationships and cardinalities, constraints, indexes, migration strategy, audit and cross-module reconciliation. |
| Created | [FINANCIAL_RULES.md](FINANCIAL_RULES.md) | Exact calculations and executable examples: bank/wallet/broker, weighted-average positions, FD, owner/friend IPOs, period flows and net worth. |
| Created | [DEVELOPMENT_ROADMAP.md](DEVELOPMENT_ROADMAP.md) | Tasks, dependencies, tests, decisions and approval gates in the owner's Phase 0–8 order. |
| Updated | `PROJECT_STATUS.md`, [README.md](README.md) | Current gate, verification record, planning entry points and instructions for the existing baseline. |
| Updated | [docs/architecture.md](docs/architecture.md), [docs/financial-calculations.md](docs/financial-calculations.md) | Label earlier baseline work, retire the former FIFO proposal, distinguish fixture totals from personal-dashboard rules. |

## Inspection and verification for this planning pass

- Existing local Git working tree on `main`, no commits or remote; 32 existing project files before planning. Reviewed previous status, architecture, money notes, initialization/migration baseline, CLI, configuration, operating guide and existing tests. No repository-local `AGENTS.md` was found.
- The workspace search and `git ls-files --others --ignored --exclude-standard -- ':(icase,glob)**/Managment.xlsx'` found no reference workbook. No workbook or worksheet was read. The IPO field mapping is based on the owner's package.
- `python -m doctest -v FINANCIAL_RULES.md`: **45 doctest prompts passed, 0 failed** after review. These exercise the documented arithmetic with standard-library exact rational/integer calculations; they include setup statements and are not 45 posting workflows.
- `python -m unittest discover -s tests -v`: **29 existing tests passed, 0 failures, 0 skips in 10.206 s** (Windows, Python 3.13.5, SQLite 3.49.1). This checks the preserved native baseline, including the browser and recovery cutover. No prospective product schema was applied or new API exercised.
- A local Markdown link check across all nine changed project documents resolved **51 of 51 local references**, including both heading anchors and case-sensitive target names.
- `git status --short --branch --untracked-files=all`, `git remote -v` and `git check-ignore -v -- Managment.xlsx private/Managment.xlsx backups/recovery.sqlite3 data/tracker.sqlite3 .env`: identified repository state and confirmed ignore coverage. No commit, remote or publication.
- Independent architecture/coverage and financial-model reviews informed the plan: delayed ASBA debit and transfer clearing, reversible weighted-average rounding, FD accrual settlement links, friend entitlement versus receipts, multi-application fill allocation and offline recovery with session invalidation.

## Approval and remaining evidence

**Current decision:** approve the Phase 0 plans before authorizing **Phase 1 — Project Foundation**. INR default and weighted-average cost are requirements, not open questions. The proposed MIT license still needs owner approval before publication.

Later decisions are recorded by due phase in the roadmap: opening liabilities/overdraft scope, broker cash timing, FD day-count/compounding/withholding conventions, and whether a friend owes principal or holds owner-beneficial shares. Confirm profit/loss sharing and the meaning of worksheet `Profit`, `Total Profit` and `Collect` before Phase 5 posting. Only the permitted `IPO Managment` sheet or a sanitized reference is needed then; no PAN or `Sheet1` data.

Runtime financial flows, authenticated React/FastAPI screens, mobile/tailnet access and PWA are future phase gates. Prior Compose configuration validation is not an image launch: Docker Engine runtime verification remains open. This is completion of **planning**, not release certification.

<details>
<summary>Historical record: repository and storage baseline delivered before the complete project brief</summary>

The following records the earlier foundation delivery. Its use of “Phase 0” predates the owner's formal phase sequence; the current gate is above.

## What works in this phase

- Run a single-owner local instance with a browser status page, manual refresh and a real database readiness endpoint.
- Explicitly initialize, check and migrate a SQLite book. Preserve its identity across upgrades, detect modified or unexpected migration history, and roll back a failed batch of linked writes.
- Snapshot committed data online. Validate integrity and foreign keys, then publish the completed backup or restore exclusively to a new path. A recovery drill starts the service against the restored copy with the original offline.
- Convert decimal strings exactly to/from integer minor units. Check nine synthetic accounting cases spanning transfers, buys/sales, IPO outcomes, refunds and partial loan repayments.
- Install from a hash-locked Python dependency list. The repository includes a non-root Docker image definition, loopback Compose deployment, operating instructions and a read-only-permissions CI workflow.

## Files created or modified

The working directory was empty at inspection. All **32 project files** below are new in Phase 0; no pre-existing project file was modified. Git metadata and the ignored local virtual environment are not deliverables.

| Directory | Files |
| --- | --- |
| Root: documentation | `README.md`, `LICENSE`, `PROJECT_STATUS.md` |
| Root: configuration and deployment | `.dockerignore`, `.env.example`, `.gitattributes`, `.gitignore`, `Dockerfile`, `compose.yaml`, `requirements.txt` |
| `.github/workflows/` | `verify.yml` |
| `backend/` | `__init__.py`, `__main__.py`, `config.py`, `database.py`, `money.py`, `snapshots.py`, `storage.py`, `web.py` |
| `database/migrations/` | `0001_dataset.sql` |
| `frontend/` | `index.html`, `app.js`, `styles.css` |
| `docs/` | `architecture.md`, `financial-calculations.md`, `financial-examples.json`, `operations.md` |
| `tests/` | `test_database.py`, `test_financial_examples.py`, `test_money.py`, `test_service.py`, `test_snapshots.py` |

## Commands and observed results

Windows, Python **3.13.5**, SQLite **3.49.1**, Waitress **3.0.2**, Edge **158.0.4370.61**. `python` below denotes the created virtual environment for installation and tests.

| Command or check | Result |
| --- | --- |
| `git init -b main` | Initialized local Git on `main`. No commit, remote or publication. |
| `python -m venv .venv`; `python -m pip install --require-hashes -r requirements.txt` | Clean environment created; the pinned Waitress distribution installed successfully. |
| `python -m pip check` | No broken requirements. |
| `python -m unittest discover -s tests -v` | **29 passed, 0 failed, 0 skipped in 9.186 s** on the final run. An earlier 26-test run also passed before review-driven coverage was added. |
| `python -m backend --help` | All six data-management/server commands listed. The service tests executed `init`, `check`, `migrate`, `serve`, `backup`, `restore` and `--database` cutover using real subprocesses. |
| `node --check frontend/app.js` | Syntax check passed with Node 20.18.0; Node is not a runtime dependency. |
| `docker-compose --env-file .env.example config --quiet` | Passed with checksum-verified standalone Compose **2.39.4**. A second `config --format json` check confirmed the changed host port, loopback binding, restored filename, read-only root and persistent `/data` mount. |
| `docker-compose ps --quiet` | Could not connect: the Windows `docker_engine` named pipe does not exist. No image build or running-container test is claimed. |
| `git status --short --branch --untracked-files=all`, `git check-ignore -v`, `git remote -v` | Project sources visible; local settings, virtual environment, sample private paths, database files/sidecars and backups excluded. No remote configured. |

### Coverage and review findings

- **10 database tests:** fresh identity, immutable singleton, explicit initialization, foreign-file protection, pending/drifting/unknown history, rollback of DDL/data/history, constrained column addition, concurrent migration and deferred constraint failure at commit.
- **6 recovery tests:** committed WAL data included, an uncommitted write excluded, existing files and orphan sidecars protected, bad sources rejected, foreign keys verified, simultaneous restores publish once, and a restored older schema upgrades independently of its source.
- **5 money and 5 accounting tests:** signed endpoints and overflow, all supported scales, strict parsing, journal balance and report totals, fee and basis treatment, half-even tie allocation, hold release, refundable remainder and principal/interest from both sides of a loan.
- **3 service tests:** normal CLI lifecycle and recovery cutover, actual HTTP responses and asset delivery, and both ready/unavailable states rendered in headless Edge.
- Independent architecture, storage/deployment and financial acceptance reviews led to standalone snapshot publication, bounded lock waits, migration identity protection, a reversible posting-range rule and an explicit half-cent tie example.

## Known limitations and unfinished work

1. **Container runtime verification is open.** The Linux job in [the workflow](.github/workflows/verify.yml) builds the image, checks the non-root service, exports a backup, discards its disposable volume and boots from that exported file in a fresh volume. It has not been executed on this host or on GitHub.
2. **Financial workflows are specified, not shipped.** There are no cash-entry screens, posting commands, persistent financial journal, portfolios or reports yet. The arithmetic examples do not verify workflow idempotency, duplicate settlements or over-repayment handling in a production posting service. Those tests are required when the corresponding workflows are authorized.
3. This deployment assumes one trusted owner on a local filesystem. Shared-user access, remote authentication, FX conversion, price feeds and tax reporting have no approved requirements.

## Decisions at the time of the baseline (historical)

- MIT was proposed and has not yet been approved.
- The requested full phase brief has now been supplied. Its Phase 1 is platform/authentication, Phase 2 is personal finance, and the initial currency default is INR.
- The earlier FIFO proposal is superseded by required moving weighted-average cost. The earlier single-acquisition fixtures remain valid for their narrow arithmetic purpose.

</details>

</details>

</details>

</details>
