# Runtime and storage architecture

This describes the runnable single-owner foundation. For the full product design, networking and future screens, use the root [architecture plan](../ARCHITECTURE.md).

## Running system

One FastAPI/Uvicorn process serves a compiled React/TypeScript app and an SQLite book on local disk. Vite/Node are build tools. The public entry, `/status` and `/api/health` expose no private book contents. Named `/app/…` pages require a server-validated session; the SPA also revalidates on navigation/focus. Its typed same-origin API is under `/api/v1`.

| Boundary | Responsibility |
| --- | --- |
| `frontend/src/` | Setup/sign-in, navigation, settings and readiness. `personal/` supplies opening setup, cash statements, entry forms, audit detail and the chart/table dashboard. The tab stores only an opaque retry key for an unresolved command. |
| `backend/web.py`, `routes.py` | Production assets and route guard, readiness, validated owner API, request IDs, sanitized errors, no-store responses and strict browser origin. |
| `backend/owner.py`, `contracts.py`, `book.py` | Argon2id owner proof, opaque sessions, CSRF, throttling, schema validation and atomic preference patches. |
| `backend/__main__.py`, `config.py` | Explicit operational commands. Global `--database` takes precedence over `TRACKER_DATABASE`, then the repository-local default. |
| `backend/storage.py` | One connection per operation, foreign keys on, five-second lock timeout, explicit transactions, private staging and exclusive file publication. |
| `backend/database.py`, `database/migrations/` | Identify a book, validate its version, migrate it, and run consistency checks. |
| `backend/snapshots.py` | Pin one committed read snapshot, copy with SQLite's backup API, and validate the closed output before publication. |
| `backend/money.py` | Strict decimal text ↔ signed 64-bit minor units at an explicit scale. |
| `backend/personal_models.py`, `personal_routes.py`, `personal.py` | Typed commands, session and CSRF validation in the writer transaction, account/label setup, funding, transfers, adjustments, refunds and reversals. |
| `backend/journal.py`, `personal_reads.py`, `personal_integrity.py` | Idempotency, posting/sealing, dated balance constraints, read-only reports and offline reconciliation against the actual subledger. |
| `backend/investments.py`, `investment_math.py`, `investment_state.py` | Manual broker cash and execution commands, exact pooled basis and source allocation, chronological replay and reversal. |
| `backend/investment_models.py`, `investment_routes.py`, `investment_reads.py`, `investment_integrity.py` | Typed same-origin API, read-only preview, as-of investment metrics, signed activity history and offline broker reconciliation. |
| `frontend/src/investments/`, `frontend/src/ledgerActions.ts` | Separate lazy-loaded Demat workspace with stock/ETF tables, manual trade/cash forms and history. Personal and broker forms share a receipt lifecycle; each workspace keeps only its opaque outstanding command key in tab storage. |
| `backend/fixed_deposits.py`, `fd_math.py`, `fd_models.py`, `fd_routes.py` | Immutable FD terms/quotes, exact projections, confirmed accruals, settlement allocations and maturity receipts. |
| `backend/ipos.py`, `ipo_ledger.py`, `ipo_reads.py`, `ipo_models.py`, `ipo_routes.py` | IPO master, original applications, dated custody and settlements, source-scoped identity, deal performance and whole-event reconciliation. |
| `frontend/src/products/` | Lazy-loaded FD and IPO screens using the same session, receipt recovery and exact-string financial API as the existing book. |
| `backend/report_book.py`, `report_flows.py`, `reports.py`, `report_models.py`, `report_routes.py` | Read-only, snapshot-consistent balance-sheet reconciliation, shared signed activity projections, exact aggregates and filter/revision-bound report cursors. Uses schema 6. |
| `frontend/src/reports/`, `bookRefresh.ts`, `bookSignals.ts` | Overview and report screens, shared calendar controls, drill-downs, and visible-workspace refresh from a committed book revision or a same-origin tab notification. Background requests authorize without touching session idle time. |

The frontend has no storage credentials and does not calculate balances. Recharts draws server-scaled values; exact strings are shown in cards and tables. Future commands and import adapters must call the posting service rather than writing financial tables directly.

## File format and migrations

`init` creates one new database with application header `0x4554494D`, a migration ledger, and a single immutable random dataset ID. Two new books receive distinct IDs. Migrations and recovered copies retain the ID. An ID establishes lineage, **not** that two copies contain the same point-in-time data.

Append scripts as `database/migrations/NNNN_name.sql`, starting at `0001`, with no gaps. Never edit an applied script. History must be an exact prefix of the shipped `(version, filename, SHA-256)` manifest; UTF-8 text is hashed after normalizing line endings to LF. A different checksum, absent baseline or unknown future version stops the operation. Use the matching application release to open a newer backup.

`migrate` obtains `BEGIN IMMEDIATE` before reading the ledger. All pending scripts, their history rows, and the final identity check commit together. The runner executes complete SQLite statements under its own transaction, including multi-statement trigger definitions. Scripts may use transactional DDL and DML; connection pragmas and transaction control belong to the runner. Add an upgrade-from-previous-version test with every migration. `serve` validates the schema but never migrates it.

The initial schema contains `schema_migrations` and `dataset`. Migration 2 adds `users`, `sessions`, `setup_proof`, `login_window`, `book_settings` and `audit_events`, all `STRICT`. `check` verifies integrity, FKs and the required settings record. `/api/health` avoids full scans. Snapshots keep ownership/settings and remove session/setup verifiers before publication.

## Authentication and settings

The laptop's `setup-token` command issues a random 15-minute proof; only its SHA-256 verifier is persisted. Setup consumes it and creates exactly one owner plus a fresh session in one immediate transaction. Usernames are normalized ASCII, passwords hashed using Argon2id (64 MiB, three passes, two lanes). Login rotates the presented session and rehashes if parameters change. A 256-bit opaque token is held in a host-only HttpOnly/SameSite=Strict cookie, Secure for HTTPS origins. The database stores its verifier, credential version, revocation, activity and expiry. Idle limit: 30 minutes; absolute limit: 12 hours. Authenticated changes also require a domain-separated CSRF proof and exact browser origin.

Preferences are per book: currency/scale (INR by default), date format, IANA timezone and theme. A partial update merges only submitted fields under the same lock as authorization. The first nonzero money posting or quantity-bearing holding locks denomination. Schema 4 retains the Phase 2 journal and adds broker actions, instrument/position identity, charge components, acquisition links and per-sale releases. Its migration checks the old personal journal before rebuilding, and both ledgers afterward, before commit. Full CLI and backup checks replay the actual financial records. The journal write hook inserts typed broker facts and allocations before the event is sealed.

## Storage and operating boundary

Schema 5 registers ledger domains/roles and adds FD contracts, actions and accrual allocations. Schema 6 adds IPO issues and settlement groups, distinguishes a bank's held/free components, and permits an owned IPO allotment as a source acquisition in the existing position pool. A priced IPO master also locks denomination. Both migrations use `backend/schema_upgrade.py` to widen targeted SQLite constraints transactionally, staging and restoring FK descendants and their indexes/triggers without changing IDs. Unknown referencing extensions require their own migration.

- Default to SQLite's **DELETE rollback journal** and `synchronous=FULL`. For one owner's book this keeps recovery simple and does not depend on WAL-specific fixes in newer SQLite builds. A long backup reader can delay a writer's commit; retry a lock timeout as a whole operation.
- Only `init` can create a fresh identity. Normal opens use SQLite `mode=rw` or `mode=ro`. A missing mount, unrelated database or unapplied migration causes an explicit failure.
- A staged output is a standalone rollback-journal database. The publishing operation requires no remaining sidecars and refuses an existing destination or orphan sidecar. Publication uses same-volume, no-replace rename on Windows and a hard link plus parent-directory sync on POSIX. Use a local filesystem that supports the corresponding operation; network shares and cloud-sync folders are outside the supported live deployment.
- The volume and backups are private, unencrypted SQLite files. OS accounts, filesystem permissions and the owner's backup policy control access. The Compose image runs as UID/GID `10001`, with a read-only root and a writable named data volume. HTTP defaults to loopback on the host.

## Financial design for subsequent phases

The proposed write path is **command → validated amounts → idempotency lookup → balanced journal entry + allocations → commit**. Take the writer lock before checking idempotency, refundable amounts, outstanding principal, positions or holds. A posting service should insert all linked records in one transaction. Historical entries are reversed and rebooked, never overwritten. Reports read the journal once; lots and allocations explain it and are not a second source of cash movements.

Use stable IDs and foreign keys; keep an effective financial date separate from a UTC recording timestamp. Cash currencies and instrument quantity scales must be explicit and preserved historically. The [product financial rules](../FINANCIAL_RULES.md) give the arithmetic, worked cases and required workflow tests. The [status record](../PROJECT_STATUS.md) distinguishes this baseline from work authorized under the full brief.
