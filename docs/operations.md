# Operating and recovering an instance

All native commands below use the Python environment installed in the [quick start](../README.md). Data-management commands print JSON containing `dataset_id` and `schema_version` on success and exit nonzero on failure. Keep the deployment configuration and application release with your recovery notes.

**Owner access after recovery:** snapshots from schema 2 onward preserve the owner password verifier, preferences, dataset identity and audit history. Schema 3 also preserves opening facts, signed journals, source references, allocations and idempotency receipts. Full validation checks that the typed financial events reconcile to the journal, including historical cash balances and linked corrections. Compare account balances and a dated Personal Dashboard to your recovery record. The CLI clears all session verifiers and unused setup proofs in the staged **copy** before publication. Sign in again with the original owner's credentials. An unowned book needs a newly issued `setup-token`. Keep snapshots private; they are not encrypted.

## Native backup and restore drill

**FD and IPO books (schemas 5 and 6):** `check`, `backup` and `restore` replay the FD asset and interest allocations, IPO holds/transit/payables, each effective allotment and sale, and friend principal/profit splits. After restoring, compare the same as-of FD and IPO dashboards, unpaid accruals, immutable IPO Price/Value, remaining units and original command receipts. A booked bank lien is included in its statement balance but unavailable to spend. Source occurrences and allocations survive restore; the old browser session does not.

**Broker books (schema 4):** back up the old release before migrating. The migration stages and rebuilds the connected journal tables with their original IDs to allow broker-only events, verifies the financial data, and commits atomically. A nonstandard table referencing the rebuilt graph, or an extra index/trigger that the rebuild would drop, requires an explicit extension migration. On recovery compare the same as-of Investment Dashboard: available/pending funds per broker, remaining units/basis, gross and net sales, realized gains and charge totals. Check a partial sale's acquisition allocations, its releases, and an existing receipt. A restored owner signs in again.

1. Identify the active book and take a snapshot. Use a **new filename** for each backup. The command creates the parent directory if necessary.

   ```sh
   python -m backend check
   python -m backend backup backups/pre-upgrade-01.sqlite3
   ```

2. Copy the completed snapshot to independent, access-controlled storage. The backup is one standalone SQLite file; copying a **live** main file can omit committed data in its journal. A backup on the same drive is useful for rollback but does not protect against drive loss. Snapshots contain all the book's data; encrypt private off-host copies as appropriate.

3. Restore and verify at a new local path. Neither command overwrites an existing file. Compare the reported dataset ID with the backup record.

   ```sh
   python -m backend restore backups/pre-upgrade-01.sqlite3 data/recovered-01.sqlite3
   python -m backend --database data/recovered-01.sqlite3 check
   ```

4. For an actual cutover, stop the current server with `Ctrl+C`, retain the original, then start against the verified restore. For a permanent cutover, set `TRACKER_DATABASE` to this path in your deployment's environment. Confirm the browser is ready and the selected snapshot date is the intended recovery point. Writes after that point are not in the snapshot.

   ```sh
   python -m backend --database data/recovered-01.sqlite3 serve
   ```

For a restored **older** schema, run `--database data/recovered-01.sqlite3 migrate` before `check` and `serve`. Switch back by stopping the server and selecting the original file. Do not merge two diverged copies by swapping individual tables.

## Docker backup and restore drill

With the service running, snapshot inside the named volume, then export the completed file. Create a private host directory named `backups` first (`mkdir backups` if it does not exist).

```sh
docker compose exec -T app python -m backend check
docker compose exec -T app python -m backend backup /data/snapshots/pre-upgrade-01.sqlite3
docker compose cp app:/data/snapshots/pre-upgrade-01.sqlite3 ./backups/pre-upgrade-01.sqlite3
```

To recover from the in-volume copy:

```sh
docker compose stop app
docker compose run --rm app restore /data/snapshots/pre-upgrade-01.sqlite3 /data/recovered-01.sqlite3
docker compose run --rm app --database /data/recovered-01.sqlite3 migrate
docker compose run --rm app --database /data/recovered-01.sqlite3 check
```

If the volume was lost, use the **exported host copy** instead of the first restore command. Create a fresh volume by running the command below from the project; there is no need to run `init`. Supply an absolute host directory (for example `D:/Backups` on Windows), mounted read-only. The container's UID `10001` needs read/traverse permission on that backup and directory.

```sh
docker compose run --rm --volume "/absolute/backup-directory:/import:ro" app restore /import/pre-upgrade-01.sqlite3 /data/recovered-01.sqlite3
```

After verification, set `TRACKER_DB_NAME=recovered-01.sqlite3` in the project `.env`. Run `docker compose up -d --wait`, then `docker compose exec -T app python -m backend check`. Compare the identity and check the browser. Keep the original dataset. For rollback, select its filename in `.env` and recreate the service with `docker compose up -d --wait`.

## Upgrades

1. Back up with the currently running release. Verify the recovery drill periodically, especially before an upgrade. Stop the server for the migration window.
2. Install the new release's pinned dependencies (or `docker compose build`). Use `python -m backend migrate` or `docker compose run --rm app migrate` against the intended book.
3. Run `check`, restart, then verify `/api/health`. A migration failure rolls back the entire pending batch. If reverting a **successful** upgrade, use the old release **and** its pre-upgrade backup at a new path; an old release will reject newer history.

## Diagnosing a failed check

| Symptom | What to inspect |
| --- | --- |
| Cannot open database | Check the configured path, volume name, mount and OS permissions. Only initialize if you actually want a new book. |
| Pending migrations | Back up the recognized book and run `migrate` with the matching release. |
| Unknown or modified history | Check the release and restore provenance. Editing history rows or old scripts defeats the audit trail. |
| Destination or sidecar already exists | Choose a fresh output path; keep the existing book and any journals together. |
| Database locked | Let the current writer or long snapshot finish, then retry the whole command. |
| HTTP 503 | Read the local server log and run the CLI `check` against the same file. |
| Build the frontend first | With Node 24, run `npm --prefix frontend ci` and `npm --prefix frontend run build` from the repository root. The server uses `frontend/dist/`. |
| Setup token invalid/expired | On the server run `python -m backend setup-token` (Compose: `docker compose run --rm app setup-token`); use the latest token within 15 minutes. An owned book requires normal sign-in. |
| Wrong host/origin or login does not persist | Open the exact configured `TRACKER_ORIGIN`. For the Vite dev proxy this normally ends in `:5173`, not `:8000`. Browser mutations require same origin; HTTPS cookies require HTTPS in the browser. |
| Repeated login failures | The single-owner book allows five failed attempts per five-minute window. Retry after the window; restarting the service does not reset it. |
| Integrity or foreign key error | Preserve the original files; verify an independent snapshot at a new path. |
