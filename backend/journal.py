"""Exact, append-only posting primitives. Call writes inside a single BEGIN IMMEDIATE."""

import hashlib
import json
import re
import sqlite3
from collections.abc import Callable
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from .money import MAX_MINOR, parse_minor
from .personal_integrity import reconcile
from .storage import StorageError

PERSONAL_MIGRATION = "0003_personal_journal.sql"


class FinanceError(StorageError):
    def __init__(
        self, message: str, status: int = 422, code: str = "invalid_posting", field: str | None = None
    ):
        super().__init__(message)
        self.status, self.code, self.field = status, code, field


def conflict(message: str) -> FinanceError:
    return FinanceError(message, 409, "posting_conflict")


def amount(text: str, scale: int, field: str) -> int:
    try:
        value = parse_minor(text, scale)
    except ValueError as exc:
        raise FinanceError(str(exc), field=field) from exc
    if abs(value) > MAX_MINOR:
        raise FinanceError("Amount must also fit when reversed.", field=field)
    return value


def decimal_text(value: int, scale: int) -> str:
    """Report sums can exceed one SQLite INTEGER; keep Python's exact aggregate."""
    whole, fraction = divmod(abs(value), 10**scale)
    return f"{'-' if value < 0 else ''}{whole}" + (f".{fraction:0{scale}d}" if scale else "")


def book_today(db: sqlite3.Connection) -> str:
    zone = db.execute("SELECT timezone FROM book_settings WHERE id=1").fetchone()[0]
    return datetime.now(ZoneInfo(zone)).date().isoformat()


def canonical_payload(value, scale: int):
    if isinstance(value, list):
        return [canonical_payload(v, scale) for v in value]
    if isinstance(value, dict):
        return {
            key: (
                amount(item, scale, key)
                if key in {"opening_balance", "wallet_opening", "amount", "fee"}
                else canonical_payload(item, scale)
            )
            for key, item in value.items()
        }
    return value


def once(db: sqlite3.Connection, key: str, payload: dict, apply: Callable[[], int]) -> int:
    if not db.in_transaction:
        raise StorageError("Financial commands require an explicit writer transaction.")
    if not re.fullmatch(r"[A-Za-z0-9._:-]{8,128}", key):
        raise FinanceError("Supply a stable Idempotency-Key of 8–128 characters.")
    digest = hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    previous = db.execute(
        "SELECT payload_hash,event_id FROM command_receipts WHERE command_key=?", (key,)
    ).fetchone()
    if previous:
        if previous[0] != digest:
            raise FinanceError("This command key was already used for different details.", 409, "key_reused")
        return previous[1]
    event_id = apply()
    db.execute("INSERT INTO command_receipts VALUES(?,?,?)", (key, digest, event_id))
    return event_id


def check_timeline(db: sqlite3.Connection, code: str) -> None:
    balance = 0
    for (delta,) in db.execute(
        "SELECT j.minor FROM journal_lines j JOIN events e ON e.id=j.event_id "
        "WHERE j.code=? AND e.sealed=1 ORDER BY e.effective_date,e.id",
        (code,),
    ):
        balance += delta
        if not 0 <= balance <= MAX_MINOR:
            raise conflict(
                "This entry would overdraw an account or exceed its storage range on a posted date."
            )


def check_bank_statement(db, bank):
    total = 0
    for (delta,) in db.execute(
        """SELECT sum(j.minor) FROM bank_components b JOIN journal_lines j ON j.code=b.code JOIN events e ON e.id=j.event_id WHERE b.bank_id=? AND e.sealed=1 GROUP BY e.id ORDER BY e.effective_date,e.id""",
        (bank,),
    ):
        total += delta
        if not 0 <= total <= MAX_MINOR:
            raise conflict("The combined available and blocked bank balance exceeds its dated storage range.")


def append_event(
    db: sqlite3.Connection,
    header: dict,
    lines: dict[str, int],
    *,
    details: Callable[[int], None] | None = None,
) -> int:
    lines = {code: n for code, n in lines.items() if n}
    if sum(lines.values()) != 0 or sum(n for n in lines.values() if n > 0) > MAX_MINOR:
        raise FinanceError("The linked posting is unbalanced or exceeds the reversible storage range.")
    fields = {"actor_id": 1, "recorded_at": datetime.now(UTC).isoformat(), **header}
    # Column names are internal constants supplied by posting handlers, never request keys.
    event_id = db.execute(
        f"INSERT INTO events({','.join(fields)}) VALUES({','.join('?' for _ in fields)})",
        tuple(fields.values()),
    ).lastrowid
    db.executemany(
        "INSERT INTO journal_lines VALUES(?,?,?)", [(event_id, code, n) for code, n in lines.items()]
    )
    if details is not None:
        details(event_id)
    db.execute("UPDATE events SET sealed=1 WHERE id=?", (event_id,))
    for code in lines:
        if db.execute("SELECT role FROM ledger_accounts WHERE code=?", (code,)).fetchone()[0] in (
            "cash",
            "clearing",
            "broker_cash",
            "broker_pending",
            "position_cost",
            "product_asset",
        ):
            check_timeline(db, code)
    if lines and db.execute("SELECT 1 FROM sqlite_schema WHERE name='bank_components'").fetchone():
        for (bank,) in db.execute(
            f"SELECT DISTINCT bank_id FROM bank_components WHERE code IN ({','.join('?' for _ in lines)})",
            tuple(lines),
        ):
            check_bank_statement(db, bank)
    return event_id


def check_personal(db: sqlite3.Connection, *, brokers: bool = False) -> None:
    """Offline check (also used before publishing a backup/restore)."""
    count, openings = db.execute(
        "SELECT (SELECT count(*) FROM cash_accounts),count(*) FROM events WHERE kind='opening'"
    ).fetchone()
    if count not in (0, 4) or count != openings:
        raise StorageError("Incomplete account onboarding or opening journal.")
    if db.execute("SELECT 1 FROM sqlite_schema WHERE name='journal_domains'").fetchone():
        allowed = {"personal", "broker", "fd"}
        if db.execute("SELECT 1 FROM sqlite_schema WHERE name='ipo_applications'").fetchone():
            allowed.add("ipo")
        if {r[0] for r in db.execute("SELECT name FROM journal_domains")} != allowed:
            raise StorageError("An unrecognized journal domain requires an explicit reconciliation rule.")
    zero_kind = "(e.kind='opening' OR e.domain<>'personal')" if brokers else "e.kind='opening'"
    invalid = db.execute(f"""SELECT e.id FROM events e LEFT JOIN journal_lines l ON l.event_id=e.id
        CROSS JOIN book_settings b GROUP BY e.id HAVING e.sealed<>1 OR
        (count(l.code)=0 AND NOT ({zero_kind} AND e.amount_minor=0)) OR
        (count(l.code)>0 AND (sum(l.minor)<>0 OR e.currency<>b.currency OR e.scale<>b.minor_scale)) LIMIT 1""").fetchone()
    if invalid:
        raise StorageError("Journal balance, seal or currency check failed.")
    reconcile(db, brokers=brokers)
    for (code,) in db.execute(
        "SELECT code FROM ledger_accounts WHERE role IN ('cash','clearing','broker_cash','broker_pending','position_cost','product_asset')"
    ):
        check_timeline(db, code)
    if db.execute("SELECT 1 FROM sqlite_schema WHERE name='bank_components'").fetchone():
        for (bank,) in db.execute("SELECT id FROM cash_accounts"):
            check_bank_statement(db, bank)
