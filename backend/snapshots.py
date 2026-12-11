"""Consistent SQLite snapshots; both backup and restore require a new destination."""

import sqlite3
import time
from pathlib import Path

from .book import FOUNDATION_MIGRATION
from .database import Dataset, Migration, dataset, inspect_database
from .storage import StorageError, atomic, connect, new_database_file, standalone_journal


def copy_dataset(source: Path, destination: Path, migrations: tuple[Migration, ...]) -> Dataset:
    with connect(source) as origin, new_database_file(destination) as staged:
        with connect(staged, writable=True) as target:
            origin.execute("BEGIN")
            expected = dataset(origin, migrations, current=False)  # Pin one read snapshot.
            last_progress = time.monotonic()

            def progress(status: int, _remaining: int, _total: int) -> None:
                nonlocal last_progress
                if status in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
                    if time.monotonic() - last_progress >= 5:
                        raise StorageError("Snapshot timed out waiting for a database lock.")
                else:
                    last_progress = time.monotonic()

            origin.backup(target, pages=256, progress=progress, sleep=0.05)
            origin.execute("ROLLBACK")  # Release the source reader before verifying the copy.
            standalone_journal(target)
            if expected.schema_version >= 2 and migrations[1].filename == FOUNDATION_MIGRATION:
                # Both a portable backup and a restored book require a fresh login/proof.
                # Never alter the live source, owner verifier, settings or audit history.
                with atomic(target):
                    if target.execute('PRAGMA foreign_key_check').fetchone() is not None:
                        raise StorageError('SQLite foreign key check failed before snapshot sanitization.')
                    owner = target.execute('SELECT * FROM users').fetchall()
                    target.execute("DELETE FROM sessions")
                    target.execute("DELETE FROM setup_proof")
                    if (target.execute('SELECT * FROM users').fetchall() != owner or
                            target.execute('SELECT 1 FROM sessions UNION ALL SELECT 1 FROM setup_proof').fetchone()):
                        raise StorageError('Could not preserve ownership and clear transient authentication state.')
        # Accept recognized older schemas so backup can precede an upgrade.
        state = inspect_database(staged, migrations, full=True, current=False)
        if state != expected:
            raise StorageError("Snapshot identity or schema version changed during the copy.")
    return state
