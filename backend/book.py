"""Persistent Phase 1 settings shared by the owner service and offline integrity check."""

import sqlite3

from pydantic import ValidationError

from .contracts import Preferences
from .storage import StorageError

FOUNDATION_MIGRATION = "0002_owner_foundation.sql"


def currency_locked(db: sqlite3.Connection) -> bool:
    if db.execute("SELECT 1 FROM sqlite_schema WHERE name='denomination_locked' AND type='view'").fetchone():
        return db.execute("SELECT 1 FROM denomination_locked LIMIT 1").fetchone() is not None
    # The owner service can also inspect an older, recognized schema during upgrade tests.
    return bool(
        db.execute("SELECT 1 FROM sqlite_schema WHERE name='journal_lines' AND type='table'").fetchone()
        and db.execute("SELECT 1 FROM journal_lines LIMIT 1").fetchone()
    )


def minor_scale(currency: str) -> int:
    return {"JPY": 0, "KWD": 3}.get(currency, 2)


def preferences(db: sqlite3.Connection) -> Preferences:
    row = db.execute(
        "SELECT currency,date_format,timezone,theme,minor_scale FROM book_settings WHERE id=1"
    ).fetchone()
    if row is None or row[4] != minor_scale(row[0]):
        raise StorageError("Required book settings are missing or inconsistent.")
    try:
        return Preferences(currency=row[0], date_format=row[1], timezone=row[2], theme=row[3])
    except ValidationError as exc:
        raise StorageError("Invalid stored book preferences.") from exc
