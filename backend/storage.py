"""Connection, transaction and no-clobber file boundaries shared by all commands."""

import os
import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory


class StorageError(Exception):
    """The configured dataset cannot be safely used for the requested operation."""


@contextmanager
def connect(path: Path, *, writable: bool = False) -> Iterator[sqlite3.Connection]:
    if sqlite3.sqlite_version_info < (3, 37, 0):
        raise StorageError("SQLite 3.37 or newer is required for STRICT tables.")
    # Neither mode creates a missing dataset. as_uri also escapes '?' and '#'.
    uri = f"{path.resolve().as_uri()}?mode={'rw' if writable else 'ro'}"
    with closing(sqlite3.connect(uri, uri=True, isolation_level=None, timeout=5)) as db:
        db.execute("PRAGMA foreign_keys = ON")
        db.execute("PRAGMA trusted_schema = OFF")
        if writable:
            db.execute("PRAGMA synchronous = FULL")
        yield db


@contextmanager
def atomic(db: sqlite3.Connection) -> Iterator[None]:
    """Acquire the single writer before reading preconditions for a linked write."""
    db.execute("BEGIN IMMEDIATE")
    try:
        yield
        db.execute("COMMIT")
    except BaseException:
        if db.in_transaction:
            db.execute("ROLLBACK")
        raise


def standalone_journal(db: sqlite3.Connection) -> None:
    # Switching from WAL requires a successful checkpoint before SQLite returns
    # 'delete'. A private staged file must be complete without any sidecar.
    if db.execute("PRAGMA journal_mode = DELETE").fetchone()[0] != "delete":
        raise StorageError("Could not finalize the standalone database file.")


@contextmanager
def new_database_file(destination: Path) -> Iterator[Path]:
    """Build privately, then publish one closed, complete SQLite file without replacement."""
    if destination.suffix.lower() not in {".sqlite3", ".sqlite", ".db"}:
        raise StorageError("Use a database filename ending in .sqlite3, .sqlite or .db.")
    destination.parent.mkdir(mode=0o700, parents=True, exist_ok=True)

    def require_unused() -> None:
        for suffix in ("", "-wal", "-shm", "-journal"):
            if os.path.lexists(str(destination) + suffix):
                raise StorageError(f"Destination or SQLite sidecar already exists: {destination}")

    require_unused()
    published = False
    try:
        with TemporaryDirectory(dir=destination.parent, prefix=".tracker-stage-") as directory:
            staged = Path(directory) / "staged.sqlite3"
            staged.touch(mode=0o600, exist_ok=False)
            yield staged
            if any(Path(str(staged) + ext).exists() for ext in ("-journal", "-wal", "-shm")):
                raise StorageError("Staged database still has a sidecar; nothing was published.")
            require_unused()
            if os.name == "nt":
                os.rename(staged, destination)  # Windows rename never replaces a file.
                published = True
            else:
                fd = os.open(destination.parent, os.O_RDONLY | os.O_DIRECTORY)
                try:
                    os.link(staged, destination)  # Atomic, fails if a concurrent creator won.
                    published = True
                    os.fsync(fd)
                finally:
                    os.close(fd)
    except OSError as exc:
        if published:
            raise StorageError(f"Published {destination}, but directory sync or cleanup failed. "
                               f"Verify that file with check: {exc}") from exc
        raise
