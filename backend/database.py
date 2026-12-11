"""Versioned SQLite datasets. Only explicit initialization can create a book."""

import hashlib
import re
import sqlite3
from dataclasses import dataclass
from pathlib import Path

from .book import FOUNDATION_MIGRATION, preferences
from .config import MIGRATIONS
from .fixed_deposits import FD_MIGRATION, check_fd
from .investment_integrity import BROKER_MIGRATION, check_brokers
from .ipo_ledger import IPO_MIGRATION
from .ipo_reads import check_ipo
from .journal import PERSONAL_MIGRATION, check_personal
from .schema_upgrade import rebuild
from .storage import StorageError, atomic, connect, new_database_file, standalone_journal

APPLICATION_ID = 0x4554494D  # ASCII 'ETIM', SQLite application file header.
_HISTORY_SQL = """CREATE TABLE schema_migrations (
    version INTEGER PRIMARY KEY CHECK (version > 0),
    filename TEXT NOT NULL UNIQUE,
    sha256 TEXT NOT NULL CHECK (length(sha256) = 64),
    applied_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
) STRICT"""


@dataclass(frozen=True)
class Migration:
    version: int
    filename: str
    sha256: str
    sql: str


@dataclass(frozen=True)
class Dataset:
    dataset_id: str
    schema_version: int


def load_migrations(directory: Path = MIGRATIONS) -> tuple[Migration, ...]:
    migrations = []
    for version, path in enumerate(sorted(directory.glob("*.sql")), start=1):
        if not re.fullmatch(rf"{version:04d}_[a-z][a-z0-9_]*\.sql", path.name):
            raise StorageError(f"Expected a contiguous migration numbered {version:04d}: {path.name}")
        # read_text normalizes CRLF to LF, so Windows and Linux share a manifest.
        sql = path.read_text(encoding="utf-8")
        digest = hashlib.sha256(sql.encode("utf-8")).hexdigest()
        migrations.append(Migration(version, path.name, digest, sql))
    if not migrations:
        raise StorageError("No schema migrations were found.")
    return tuple(migrations)


def dataset(db: sqlite3.Connection, migrations: tuple[Migration, ...], *, current: bool) -> Dataset:
    if db.execute("PRAGMA application_id").fetchone()[0] != APPLICATION_ID:
        raise StorageError("Not a Tracker dataset.")
    history = db.execute(
        "SELECT version, filename, sha256 FROM schema_migrations ORDER BY version"
    ).fetchall()
    expected = [(m.version, m.filename, m.sha256) for m in migrations]
    if not history or history != expected[: len(history)]:
        raise StorageError("Unknown or modified migration history; use the matching application release.")
    if current and len(history) != len(expected):
        raise StorageError("Migrations are pending. Back up the dataset, then run migrate.")
    rows = db.execute("SELECT singleton, dataset_id FROM dataset").fetchall()
    if (
        len(rows) != 1
        or rows[0][0] != 1
        or not isinstance(rows[0][1], str)
        or not re.fullmatch(r"[0-9a-f]{32}", rows[0][1])
    ):
        raise StorageError("Dataset identity is missing or invalid.")
    return Dataset(rows[0][1], len(history))


def inspect_database(
    path: Path, migrations: tuple[Migration, ...], *, full: bool = False, current: bool = True
) -> Dataset:
    with connect(path) as db:
        db.execute("BEGIN")  # All checks see one committed snapshot.
        state = dataset(db, migrations, current=current)
        if full:
            if db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
                raise StorageError("SQLite integrity check failed.")
            if db.execute("PRAGMA foreign_key_check").fetchone() is not None:
                raise StorageError("SQLite foreign key check failed.")
            if state.schema_version >= 2 and migrations[1].filename == FOUNDATION_MIGRATION:
                preferences(db)
            if state.schema_version >= 3 and migrations[2].filename == PERSONAL_MIGRATION:
                brokers = state.schema_version >= 4 and migrations[3].filename == BROKER_MIGRATION
                check_personal(db, brokers=brokers)
                if brokers:
                    check_brokers(db)
                if state.schema_version >= 5 and migrations[4].filename == FD_MIGRATION:
                    check_fd(db)
                if state.schema_version >= 6 and migrations[5].filename == IPO_MIGRATION:
                    check_ipo(db)
        return state


_DISALLOWED = {
    sqlite3.SQLITE_TRANSACTION,
    sqlite3.SQLITE_SAVEPOINT,
    sqlite3.SQLITE_PRAGMA,
    sqlite3.SQLITE_ATTACH,
    sqlite3.SQLITE_DETACH,
}


def _migration_authorizer(action: int, name: str | None, *_args: object) -> int:
    # Migrations contain DDL/DML only. The runner alone owns transaction boundaries.
    if action == sqlite3.SQLITE_PRAGMA and name == "quick_check":
        return sqlite3.SQLITE_OK  # SQLite uses this to validate ADD COLUMN constraints.
    return sqlite3.SQLITE_DENY if action in _DISALLOWED else sqlite3.SQLITE_OK


def _statements(db: sqlite3.Connection, sql: str) -> None:
    # executescript() may implicitly COMMIT. complete_statement handles quoted
    # semicolons and trigger bodies; each complete statement runs in our transaction.
    start = 0
    db.set_authorizer(_migration_authorizer)
    try:
        for end, char in enumerate(sql, start=1):
            if char == ";" and sqlite3.complete_statement(sql[start:end]):
                db.execute(sql[start:end])
                start = end
        if sql[start:].strip():
            db.execute(sql[start:])
    finally:
        db.set_authorizer(None)


def _apply(db: sqlite3.Connection, migration: Migration) -> None:
    before, marker, rest = migration.sql.partition("-- @rebuild-begin\n")
    _statements(db, before)
    if marker:
        definitions, end, after = rest.partition("-- @rebuild-end\n")
        if not end:
            raise StorageError("Incomplete table-rebuild migration.")
        rebuild(db, definitions)
        _statements(db, after)
    db.execute(
        "INSERT INTO schema_migrations (version, filename, sha256) VALUES (?, ?, ?)",
        (migration.version, migration.filename, migration.sha256),
    )


def initialize(path: Path, migrations: tuple[Migration, ...]) -> Dataset:
    with new_database_file(path) as staged, connect(staged, writable=True) as db:
        standalone_journal(db)
        with atomic(db):
            db.execute(f"PRAGMA application_id = {APPLICATION_ID}")
            db.execute(_HISTORY_SQL)
            for migration in migrations:
                _apply(db, migration)
            state = dataset(db, migrations, current=True)
    return state


def migrate(path: Path, migrations: tuple[Migration, ...]) -> Dataset:
    with connect(path, writable=True) as db, atomic(db):
        previous = dataset(db, migrations, current=False)
        for migration in migrations[previous.schema_version :]:
            if migration.filename == BROKER_MIGRATION:
                # A custom table with cascading FKs could otherwise lose data during the rebuild.
                rebuilt = {
                    "events",
                    "journal_lines",
                    "command_receipts",
                    "cash_accounts",
                    "ledger_accounts",
                    "source_occurrences",
                }
                for (table,) in db.execute("SELECT name FROM sqlite_schema WHERE type='table'"):
                    if table.casefold() not in rebuilt and any(
                        r[0].casefold() in rebuilt
                        for r in db.execute('SELECT "table" FROM pragma_foreign_key_list(?)', (table,))
                    ):
                        raise StorageError(
                            "An additional table references the journal being upgraded. Preserve the book and migrate the extension explicitly."
                        )
                if db.execute("PRAGMA foreign_key_check").fetchone() or db.execute(
                    "PRAGMA integrity_check"
                ).fetchall() != [("ok",)]:
                    raise StorageError("Source book did not pass integrity checks before broker migration.")
                check_personal(db)
                original_objects = {
                    (kind, name)
                    for kind, name, table in db.execute(
                        "SELECT type,name,tbl_name FROM sqlite_schema WHERE type IN ('index','trigger') AND sql IS NOT NULL"
                    )
                    if table.casefold() in rebuilt
                }
            if migration.filename == FD_MIGRATION:
                check_personal(db, brokers=True)
                check_brokers(db)
            if migration.filename == IPO_MIGRATION:
                check_personal(db, brokers=True)
                check_brokers(db)
                check_fd(db)
            _apply(db, migration)
            if migration.filename == FD_MIGRATION:
                check_personal(db, brokers=True)
                check_brokers(db)
                check_fd(db)
            if migration.filename == IPO_MIGRATION:
                check_personal(db, brokers=True)
                check_brokers(db)
                check_fd(db)
                check_ipo(db)
            if migration.filename == BROKER_MIGRATION:
                if original_objects - set(
                    db.execute("SELECT type,name FROM sqlite_schema WHERE type IN ('index','trigger')")
                ):
                    raise StorageError(
                        "Custom journal indexes or triggers require an explicit extension migration; the original schema was preserved."
                    )
                check_personal(db, brokers=True)
                check_brokers(db)
                if db.execute("PRAGMA foreign_key_check").fetchone():
                    raise StorageError("Broker migration foreign-key check failed.")
        updated = dataset(db, migrations, current=True)
        if updated.dataset_id != previous.dataset_id:
            raise StorageError("Migration changed the dataset identity.")
        return updated
