# Expense Tracker & Investment Manager

A private, self-hosted workspace for personal finance and investments. Three banks, one cash wallet, two Demat accounts, fixed deposits and IPO settlements share one auditable SQLite book. Open [Personal Finance](docs/personal-finance.md), [Demat & Investments](docs/investments.md), [Fixed Deposits](docs/fixed-deposits.md) or [IPO Manager](docs/ipos.md) for the corresponding workflows.

**[Dashboards and reports](docs/reports.md):** Overview reconciles assets at book cost, liabilities and net worth. Reports & Analytics provides filtered personal, investment, position, FD, IPO and balance-ledger reports with source-event drill-downs. Phase 6 uses schema 6; existing schema-6 installations only need the updated application and rebuilt frontend.

**Planning documents:** [Permanent project brief](PROJECT_BRIEF.md) · [Architecture and wireframes](ARCHITECTURE.md) · [Database relationships](DATABASE_DESIGN.md) · [Financial rules](FINANCIAL_RULES.md) · [Phase roadmap](DEVELOPMENT_ROADMAP.md) · [Current status](PROJECT_STATUS.md).

## Start locally

Use **Python 3.13** with SQLite **3.37+**, **Node.js 24 LTS** with npm, and a local filesystem. Run these commands from the repository root. Node is needed to build or develop the frontend, not to serve the compiled application.

```sh
python -m venv .venv
```

Activate the environment with `.\.venv\Scripts\Activate.ps1` in PowerShell or `. .venv/bin/activate` in a POSIX shell. Alternatively, substitute `.\.venv\Scripts\python.exe` or `.venv/bin/python` for `python` below.

```sh
python -m pip install --require-hashes -r requirements.txt
npm --prefix frontend ci
npm --prefix frontend run build
python -m backend init
python -m backend check
python -m backend setup-token
python -m backend serve
```

Open **<http://127.0.0.1:8000>**. Paste the `setup_token` from your terminal into **Create your owner account**, choose a username and a password of at least 12 characters, then submit. The proof is single-use, valid for 15 minutes, and replaced if you run `setup-token` again. No default credentials are provided. An owned installation goes directly to sign-in on subsequent visits.

In **Settings & Backup**, choose your currency (default INR), date display, IANA time zone and theme. Complete **Bank Accounts & Cash** to use FDs or friend applications. Set up the two brokers in **Demat & Investments** for trading and owned IPO allotments. Book currency locks on the first monetary posting, quantity-bearing holding or priced IPO master. Visit `/status` for readiness, or `/api/health` for JSON (`200`, schema version `6`, or `503`). Stop with `Ctrl+C`; restart with `python -m backend serve`. `init` is only for a **new** book.

**Upgrade an existing schema 1–5 book:** back up with its current release and stop the server. Install the pinned dependencies and rebuild the UI as above, then run `python -m backend migrate`, `python -m backend check` and `python -m backend serve`. Migrations retain the owner, dataset identity, original entries, references and receipts. Schema 5 adds FD contracts and settlements; schema 6 adds IPOs and tags actual owner allotments in the existing broker ledger. See [operations](docs/operations.md) for restoring to a new path.

## Start with Docker Compose

Use Docker Engine with Linux containers and Compose v2 (with `--wait` support). From the repository root:

```sh
docker compose build
docker compose run --rm app init
docker compose run --rm app setup-token
docker compose up -d --wait
```

Open the same loopback URL and enter the setup token. The multi-stage image builds the React assets and serves them from Python. `docker compose stop` stops the service; `docker compose up -d --wait` starts it again. Its database lives in the `tracker-data` named volume. `docker compose down -v` **deletes that volume**. See [current verification status](PROJECT_STATUS.md) for the Engine-based acceptance check.

## Configuration and daily commands

| Setting | Native default | Compose behavior |
| --- | --- | --- |
| `TRACKER_PORT` | `8000` | Host port published on `127.0.0.1`; container port stays `8000`. |
| `TRACKER_HOST` | `127.0.0.1` | Image listens on the container interface; Compose publishes only on loopback. |
| `TRACKER_DATABASE` | `data/tracker.sqlite3` under the repository root | Set to `/data/<TRACKER_DB_NAME>` inside the container. |
| `TRACKER_DB_NAME` | Not used | Filename in the named volume; defaults to `tracker.sqlite3`. |
| `TRACKER_ORIGIN` | `http://127.0.0.1:<port>` | Exact **browser-facing** origin, derived from the published host port by default. Open that hostname, not a different alias. HTTPS origins use Secure cookies. |
| `TRACKER_BIND_MODE` | `local` (loopback listener only) | Image uses `upstream` for its internal interface; Compose publishes on loopback. Configure TLS at a trusted private proxy before enabling network access. |

Compose reads `.env` automatically; copy [`.env.example`](.env.example) to `.env` to override defaults. Native Python reads **shell environment variables**. For one command use `python -m backend --database <path> check`. The status page is public and contains no private book data. Workspace pages, preferences and the session API require a valid owner session.

| Command, after `python -m backend` | Effect |
| --- | --- |
| `init` / `serve` | Create a new book / start the server using an existing, current book. |
| `setup-token` | Print a short-lived local setup token for an **unowned** book only. |
| `openapi` | Print the API schema for tooling, without opening a book. |
| `check` | Verify identity, migrations, SQLite/FKs, personal and broker postings, FD interest and redemptions, IPO custody, lien/transit balances, split repayments, allocations and receipts. |
| `migrate` | Apply pending migrations together. A second run on a current schema is a no-op. |
| `backup backups/first.sqlite3` | Snapshot committed data while the service is running. Owner and preferences survive; session and setup proofs do not. |
| `restore backups/first.sqlite3 data/recovered.sqlite3` | Verify and restore to a **new** path, preserving the original. |

## Development and verification

For hot reload, build once as above, then start the backend with `TRACKER_ORIGIN=http://127.0.0.1:5173` in its environment (PowerShell: `$env:TRACKER_ORIGIN='http://127.0.0.1:5173'`). In a second terminal run `npm --prefix frontend run dev` and open **http://127.0.0.1:5173**. Vite proxies `/api` to `http://127.0.0.1:8000`; override `TRACKER_DEV_API` in the **Vite** environment for a different backend port. Remove the dev origin override when returning to the normal single-process server.

```sh
npm --prefix frontend run api:check
npm --prefix frontend run build
python -m unittest discover -s tests -v
python -m doctest FINANCIAL_RULES.md
```

API schema changes: regenerate the checked-in TypeScript types with `npm --prefix frontend run api:types` (uses `.venv`, `TRACKER_PYTHON`, or `python`). The test suite uses disposable books and actual HTTP servers. Browser checks use installed Chrome/Chromium or Windows Edge via Playwright; set `TRACKER_BROWSER` to its executable if needed. Browser-only checks skip if none is installed. With a Linux Docker Engine, `python tests/compose_recovery.py` builds and tests the image in a **randomly named disposable project** including volume-loss recovery. [CI](.github/workflows/verify.yml) defines both native and container checks.

## Repository guide

- [`backend/`](backend/) — configuration, HTTP service, CLI, storage and exact money conversion.
- [`frontend/`](frontend/) — React/TypeScript app, generated API contracts, Vite build and browser acceptance checks.
- [`database/migrations/`](database/migrations/) — ordered, checksum-verified SQL.
- [`tests/`](tests/) — real database, migration, recovery, HTTP, browser and calculation checks.
- [Existing status/storage implementation](docs/architecture.md) · [Baseline arithmetic fixtures](docs/financial-calculations.md) · [Backup, restore and upgrades](docs/operations.md).
- [Project status, phase gate and verification record](PROJECT_STATUS.md).

**License:** [MIT is proposed](LICENSE), pending the project owner's approval before publication.
