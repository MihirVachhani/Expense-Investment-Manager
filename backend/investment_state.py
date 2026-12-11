"""Read immutable broker facts and replay position movements in book order."""

from .investment_math import Pool
from .journal import FinanceError, conflict
from .storage import StorageError

FACTS = """SELECT a.*,e.effective_date,e.recorded_at,e.currency,e.scale,e.amount_minor,e.fee_minor,e.description,
    e.linked_id,e.delayed,e.source_id,e.report_source_id,e.occurrence_id,e.kind,e.domain,e.sealed
    FROM broker_actions a JOIN events e ON e.id=a.event_id"""


def get_one(db, table, pk, label):
    row = db.execute(f"SELECT * FROM {table} WHERE id=?", (pk,)).fetchone()
    if not row:
        raise FinanceError(f"{label} not found.", 404, "not_found")
    return row


def fact(db, eid):
    row = db.execute(FACTS + " WHERE a.event_id=? AND e.sealed=1", (eid,)).fetchone()
    if not row:
        raise FinanceError("Broker event not found.", 404, "not_found")
    return row


def allocation_rows(db, eid):
    return [
        tuple(r)
        for r in db.execute(
            "SELECT acquisition_id,units,net,basis FROM sale_sources WHERE sale_id=? ORDER BY acquisition_id",
            (eid,),
        )
    ]


def apply_movement(db, pool, r):
    action = r["action"]
    eid = r["event_id"]
    if action in ("buy", "opening_holding", "ipo_allotment"):
        pool.acquire(eid, r["effective_date"], action, r["units"], r["basis"])
    elif action == "sell":
        rows = allocation_rows(db, eid)
        basis, expected = pool.quote(r["units"], r["net"], [(k, q) for k, q, _, _ in rows])
        if basis != r["basis"] or rows != expected:
            raise StorageError(f"Weighted-average basis or sale allocations disagree at #{eid}.")
        pool.dispose(eid, r["units"], basis, rows)
    elif action == "reverse":
        pool.undo(r["linked_id"])
    else:
        raise StorageError("Unexpected movement in investment position.")


def position_pool(db, position_id, *, end=None, posting_day=None):
    pool = Pool()
    last = ""
    for r in db.execute(
        FACTS
        + " WHERE a.position_id=? AND e.sealed=1 AND e.effective_date<=? ORDER BY e.effective_date,e.id",
        (position_id, end or "9999-12-31"),
    ):
        last = r["effective_date"]
        apply_movement(db, pool, r)
    if posting_day and last > posting_day:
        raise conflict(
            "This position has a later recorded movement. Post a dated correction; historical gains cannot be silently recosted."
        )
    return pool


def releases(db, sale_id):
    return db.execute(
        """SELECT i.minor,e.effective_date,rev.effective_date AS undone FROM settlement_items i
        JOIN events e ON e.id=i.release_id LEFT JOIN events rev ON rev.linked_id=e.id AND rev.kind='reversal'
        WHERE i.sale_id=?""",
        (sale_id,),
    ).fetchall()


def outstanding(total, rows, day=None):
    # Each row is amount, effective date, optional reversal date.
    if day and any(max(r[1], r[2] or "") > day for r in rows):
        raise conflict("Use a date on or after the latest settlement or correction for this entry.")
    return total - sum(r[0] for r in rows if not r[2])


def linked_amounts(db, eid):
    return db.execute(
        """SELECT e.amount_minor,e.effective_date,rev.effective_date FROM events e
        LEFT JOIN events rev ON rev.linked_id=e.id AND rev.kind='reversal'
        WHERE e.linked_id=? AND e.kind!='reversal' """,
        (eid,),
    ).fetchall()
