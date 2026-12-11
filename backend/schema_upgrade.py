"""Transactional SQLite constraint widening, without disabling FKs or editing sqlite_schema."""

import re
import sqlite3

from .storage import StorageError

_CORE = frozenset(
    {
        "ledger_accounts",
        "cash_accounts",
        "source_occurrences",
        "events",
        "journal_lines",
        "command_receipts",
        "brokers",
        "instruments",
        "positions",
        "broker_actions",
        "trade_charges",
        "sale_sources",
        "settlement_items",
    }
)


def rebuild(db: sqlite3.Connection, definitions: str) -> None:
    """Replace named table definitions, rebuilding FK descendants from their actual DDL.

    The versioned SQL supplies the new constraints. Every original column, index,
    trigger and ID is copied; unknown FK descendants require an explicit upgrade.
    Called only under the migration runner's existing writer transaction.
    """
    if not db.in_transaction:
        raise StorageError("A journal rebuild requires an explicit transaction.")
    ddl = dict(
        db.execute("SELECT name,sql FROM sqlite_schema WHERE type='table' AND name NOT LIKE 'sqlite_%'")
    )
    overrides = {}
    for statement in definitions.strip().split(";"):
        if not statement.strip():
            continue
        m = re.match(r"\s*CREATE TABLE ([a-z_]+)\s*\(", statement, re.I)
        if not m or m[1] not in _CORE or m[1] not in ddl:
            raise StorageError("Unknown journal table replacement.")
        overrides[m[1]] = statement
    parents = {
        table: {
            r[0].casefold() for r in db.execute('SELECT "table" FROM pragma_foreign_key_list(?)', (table,))
        }
        - {table.casefold()}
        for table in ddl
    }
    affected = set(overrides)
    while True:
        extra = {t for t, refs in parents.items() if refs & affected} - affected
        if not extra:
            break
        if extra - _CORE:
            raise StorageError(
                "An additional table references this journal; migrate that extension explicitly."
            )
        affected.update(extra)
    order = []
    while len(order) < len(affected):
        pending = affected - set(order)
        ready = sorted(t for t in pending if parents[t].isdisjoint(pending))
        if not ready:
            raise StorageError("Unexpected cyclic journal dependency.")
        order.extend(ready)
    objects = [
        sql
        for table, sql in db.execute(
            "SELECT tbl_name,sql FROM sqlite_schema WHERE type IN ('index','trigger') AND sql IS NOT NULL ORDER BY type,name"
        )
        if table in affected
    ]
    for t in order:
        db.execute(f"CREATE TEMP TABLE stage_{t} AS SELECT * FROM main.{t}")
    for t in reversed(order):
        db.execute(f"DROP TABLE main.{t}")
    for t in order:
        db.execute(overrides.get(t, ddl[t]))
        db.execute(f"INSERT INTO main.{t} SELECT * FROM temp.stage_{t}")
        db.execute(f"DROP TABLE temp.stage_{t}")
    for sql in objects:
        db.execute(sql)
    if db.execute("PRAGMA foreign_key_check").fetchone():
        raise StorageError("Journal references changed during migration.")
