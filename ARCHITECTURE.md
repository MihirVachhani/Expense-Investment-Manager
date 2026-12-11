# Architecture and screen plan

**Implemented through Phase 6:** owner foundation, personal finance, broker investments, fixed deposits, IPO management and [dashboards/reporting](docs/reports.md). The [brief](PROJECT_BRIEF.md) is authoritative. [DATABASE_DESIGN.md](DATABASE_DESIGN.md) defines relationships; [FINANCIAL_RULES.md](FINANCIAL_RULES.md) defines numbers; [DEVELOPMENT_ROADMAP.md](DEVELOPMENT_ROADMAP.md) assigns work to phases.

## Starting point and transition

Phase 1 retained the original SQLite identity and CLI, replacing the status-only server with FastAPI/Uvicorn and React/TypeScript. Phase 2 adds `0003_personal_journal.sql`, protected financial commands, ledger read models, and a lazy-loaded React/Recharts personal module. See the [runtime detail](docs/architecture.md), [personal book guide](docs/personal-finance.md) and [operating guide](docs/operations.md).

Run `python -m backend` for lifecycle commands; `/api/health` retains its readiness contract and `/status` its public browser view. In addition to owner setup/session/settings, `/api/v1` now serves `accounts`, `accounts/setup`, category/subcategory management, `transactions`, `transactions/{id}`, `commands/{key}`, `daily-spend`, and `dashboards/personal`. `POST /transactions` is the shared typed endpoint for transfer, funding, refund, confirmation, adjustment and reversal commands as well as income/expense. `api:check` compares frontend types with FastAPI OpenAPI. Later phases append migrations rather than reinitializing a book.

## Runtime layout

Schema 4 generalizes journal headers so a broker-only event has no fictional personal payment source. A bank leg on a broker transfer appears in the existing bank statement with a link to the same event. Broker setup/configuration (`/api/v1/demat/setup`, `/demat/{id}` under `/api/v1`), `/api/v1/instruments`, `/api/v1/investments/commands`, `/api/v1/investments/preview`, `/api/v1/investments/history[/{id}]` and `/api/v1/dashboards/investments` are live. Both workspaces use the same writer, currency, receipt service and restored dataset; their reports filter by economic role. See the [investment guide](docs/investments.md).

```text
Laptop browser / phone browser / installed PWA
            │ same origin, cookie session
            ▼
     FastAPI (built React assets, /api/v1, /api/health)
            │ authenticated command or read query
            ▼
     Domain services → posting rules → SQLite on laptop disk
            │                              │
            └ read models / reports         └ consistent backup → new local file
```

- **Frontend:** Vite builds static assets; no Node service in the deployed image. Organize by feature (`personal`, `accounts`, `investments`, `ipo`, `fd`, `reports`, `settings`), with shared navigation, date/decimal inputs, paginated tables, accessible dialogs and one typed API client. Generate/check TS contracts from FastAPI OpenAPI at build/test time. Use URL query parameters for sharable filter state within the authenticated app. Drafts stay in memory. The server supplies totals; charts do not recompute money with JavaScript floats. Recharts renders server series with exact string labels and a table equivalent.
- **Backend:** thin FastAPI routers and Pydantic request/response schemas → application services → one SQLite unit of work. A common posting service handles balanced lines, receipts, audit links and reversals. Module services handle restrictions such as remaining shares or principal. Read services use the same committed facts for lists, charts and reports. Prefer Python's existing `sqlite3` layer and explicit SQL: no additional ORM/migration tool is needed for one small local database with an established migration ledger.
- **Storage:** one owner's book per installation; one connection per request/command, FK enforcement, `STRICT` tables, explicit `BEGIN IMMEDIATE` for linked writes. Use synchronous service functions in a worker thread so SQLite I/O does not block the ASGI event loop. Read a whole dashboard in one consistent read transaction. A second device shares the same server, not a replica. No shared SQLite file across network machines.
- **Deployment:** native Python process or one Compose app plus a persistent local volume. Multi-stage image builds frontend assets, then ships Python/runtime assets only. Vite dev server proxies `/api` to FastAPI. Production is same-origin; never bundle `.env`, sessions, workbooks, backups or live data. No hosted service, broker account connection, telemetry or market-data dependency.

## API and command contract (planned)

| Area | Representative routes | Boundary |
| --- | --- | --- |
| Health, setup, authentication | `GET /api/health`, `/api/v1/setup`, `/api/v1/session` | Minimal unauthenticated readiness; one-time locally authorized owner creation, login, session lookup and logout. |
| Personal and accounts | `/api/v1/accounts`, `/wallet`, `/categories`, `/daily-spend`, `/transfers`, `/adjustments` | Opening setup, controlled writes, linked refunds. One transfer command creates both sides. |
| Investments | `/api/v1/demat`, `/funding`, `/broker-settlements`, `/instruments`, `/trades`, `/positions` | Place a manual fill with charges, allocate its quantity, or record funding/settlement. No trading/execution API. |
| FDs (live) | `GET/POST /api/v1/fixed-deposits`, `POST /api/v1/fixed-deposits/{id}/events` | Dated dashboard, immutable terms/quotes, interest allocations and actual redemption. [FD guide](docs/fixed-deposits.md). |
| IPOs (live, under `/api/v1`) | `POST /ipos`, `/ipo-applications`, `/ipo-applications/{id}/events`, `/ipo-receipts`, `/ipo-external-sales`; `GET /dashboards/ipo?as_of=…` | Immutable originals, source-scoped occurrences, coordinated split settlements and custody-aware sales. Owned allotments and sales share the broker pool. [IPO guide](docs/ipos.md). |
| Reporting (live, under `/api/v1`) | `/dashboards/{personal,investments,ipo,overview}`, `/reports`, `/reports/options`, `/reports/revision`, `/reports/events/{id}` | Read-only, authenticated period flows, reconciled as-of balances, filter-bound cursors, signed events and passive change detection. |
| Operations | `/settings`; native backup/restore CLI | Interactive backup/restore remains a later phase. |

Routes beginning with `/` in the same row share the `/api/v1` prefix except `/api/health`. Use `GET` for reads, `POST` for posting/reversing, `PATCH` only for mutable metadata/settings. Financial JSON uses decimal **strings** and currency codes, date-only effective dates, UTC recording timestamps and stable IDs. Validate scale, allowed associations, sufficient balances and dated preconditions on the server. Lists use bounded cursor pagination and deterministic sorting. Distinguish period flows (`from`, `to`, inclusive book-local dates) from balances (`as_of`, end of day); never filter away opening history for a balance.

Each financial write takes an `Idempotency-Key`. Under the writer lock check normalized payload digest and existing receipt, then post all facts and return event ID/links. On retry return the prior result; key reuse with changed economics is a conflict. A broker reference is a separate source-scoped identity, not a date/amount heuristic. Return structured errors (`code`, `message`, optional `field_errors`, request ID): 401 unauthenticated, 403 unauthorized/CSRF, 404 missing resource, 409 state/idempotency conflict, 422 invalid input, 503 temporarily unavailable. No SQL details or personal payloads in access logs.

## Identity, local networking and mobile use

1. **First run:** explicit CLI initialization; owner setup is permitted only with a short-lived local bootstrap proof from the laptop, consumed atomically while no owner exists. No default password or open LAN registration. Hash passwords with a maintained Argon2id library, random salts and versioned parameters. Phase 1 implements one private owner, not SaaS tenancy.
2. **Sessions:** high-entropy opaque token in an HttpOnly, SameSite cookie; store only its verifier, expiry, idle timeout and revocation. Rotate at login, revoke at logout/password change; validate Origin and CSRF token on mutations. HTTPS uses `Secure` cookies; allow plain HTTP only on explicitly local loopback development. Authenticate all financial, report, backup and restore routes; throttle login attempts. Protect the database/volume with OS permissions; SQLite is not encrypted by default.
3. **Same Wi-Fi:** finish setup on the laptop. Opt in to a private LAN listener/TLS reverse proxy with a hostname/certificate the phone trusts. Allow only the private interface/subnet in the host firewall. Phone opens the laptop's HTTPS LAN address, logs in and sees the same book. An IP alone provides neither TLS nor authentication. The laptop must be awake. Default Compose host publication remains loopback.
4. **Optional remote:** document private Tailscale device access/ACLs and tailnet-only HTTPS proxying to the loopback service. Still require the app login. No public Funnel, router port forwarding or paid hosting requirement. Forwarded headers are accepted only from the configured local proxy.
5. **PWA:** manifest, icons, responsive touch targets and installability on a secure origin. Cache only versioned public shell assets. Financial/API/auth/backup responses are `no-store`; no offline financial writes, statements in browser storage or silent replay when the phone reconnects. Show connection loss and retain only in-memory unsent form values while the page stays open.

## Backup and restore

Reuse the existing SQLite backup API: pin a committed read snapshot, stage privately, validate identity/known migration history, `integrity_check` and `foreign_key_check`, close as a standalone file, then publish to a new path exclusively. Do not copy a live main file alone. Phase 7 adds timestamp, dataset ID, schema version, digest and a backup history/manifest; a digest detects accidental alteration, not source authenticity. Back up before migrations. Keep an independent private copy off the laptop; backups contain owner verifiers and private records.

Restore flow: authenticate/reconfirm → select a snapshot by managed identifier → validate into a **new** file → show timestamp, lineage and schema → owner confirms cutover → quiesce writes, preserve the previous database, migrate/check the recovered copy, start it and verify balances/counts. A failed cutover keeps the old selection available. Invalidate restored sessions **before** accepting traffic (purge session verifiers in the recovered copy or rotate a server secret outside the snapshot). Never reopen owner setup on a restored owned book. Repeat drills on native and Compose installations, including recovery after volume loss.

If the live database, owner store and backup catalog are all lost, the local operator uses the [existing CLI recovery path](docs/operations.md) with the independent snapshot's **file path** and a new destination. Do not run `init` over that location. Restore identity and owner, invalidate previous sessions, verify the copy locally, select it, then sign in again. This protection is required as soon as sessions are introduced in Phase 1; Phase 7 adds the interactive recovery UI.

## Navigation and wireframes

Desktop: persistent sidebar with the eight destinations below; header with page title, date context, connection state and owner menu. Phone: compact header, labelled navigation drawer, stacked cards and forms, keyboard/touch-accessible row detail; tables can scroll horizontally without hiding the primary amount/action. On each page distinguish loading, no records, filtered-empty, unavailable and validation failure. No sample financial cards on an empty book.

| Screen | From top to bottom; main interaction |
| --- | --- |
| **Overview Dashboard** | As-of date → book-cost assets, liabilities, net worth → exclusive component bridge (bank incl. holds, cash, brokers, remaining basis, FDs, IPO transit/receivables) → drill into corresponding account/event. No sum of dashboard profits. |
| **Personal Expense** | Personal Dashboard: income/expense/net savings → bank/cash → monthly income vs expense, trends, categories, daily spend, payment modes, account-wise activity → Daily Spend grid. Date, derived day/month/year, type, category/subcategory, payment mode, account/wallet, amount, description; row opens its audit trail. Add/edit-draft form, distinct transfer and refund actions. |
| **Bank Accounts & Cash** | Three bank cards plus **one** cash card → opening/current/available/blocked → transfer or withdraw-to-wallet form with from/to preview → chronological statement and linked counterparts. Corrections require amount, reason and preview; no edit-current-balance box. |
| **Demat & Investments** | Investment Dashboard: two broker summaries, available funds, acquisition costs, sales, realized P&L, charges → Stocks/ETFs tabs → remaining units/cost and open/partial/closed filters → buy/sell forms with charge breakdown → consolidated trade history, source quantities, funding/withdrawal/Running Account Settlement drill-down. No price feed or unrealized performance tile. |
| **IPO Manager** | IPO Dashboard: counts/statuses by issue, applied vs advanced, held/refunded, outstanding by friend, actual profit/receipts → offer → applications → detail timeline (apply, hold/refund, allot, fills, split receipts). Show [all 18 required fields](PROJECT_BRIEF.md#i-ipos-and-friends), including distinct immutable IPO Price/Value, Apply Account/Payment Account, and allotment/settlement statuses. Inspect multiple actual fills separately from the listing quote. Add/reuse applicants inline. |
| **Fixed Deposits** | Principal, projected maturity, confirmed earned vs estimated accrued → bank-wise distribution and upcoming maturity list → deposit terms, convention, payout schedule, linked bank and source/quote → interest/maturity confirmation. No renewal or premature-exit action. |
| **Reports & Analytics** | Choose personal, investment, IPO, FD or position report → date range/month/year, account, category, instrument, IPO, applicant and type filters where relevant → totals with definition, chart only for a useful comparison, accessible data table → source event drill-down. Show as-of balances alongside but separate from period activity. |
| **Settings & Backup** | Owner/session, currency (default INR), date/timezone display, light/dark mode → account setup and category maintenance → timestamped backup list/create/validate → restore preview/confirm → deployment and private-access help. Currency changes cannot reinterpret historical money. |

Outside the eight destinations: first-run owner setup → login → preferences → when its phase is available, opening-balance onboarding. Confirmation screens show both sides of linked financial actions; a network retry reuses the command key. Phase 1 delivers responsive navigation and labelled placeholders only; each module gets its own operational dashboard in its own phase, with cross-module reporting polished in Phase 6.
