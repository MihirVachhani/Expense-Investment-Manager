"""Replay cash, cost, attribution, reference and settlement evidence before publishing a snapshot."""

import sqlite3
from collections import defaultdict
from datetime import date

from .investment_math import Pool, gross_value
from .investment_models import CHARGES
from .investment_state import FACTS, apply_movement
from .storage import StorageError

BROKER_MIGRATION = "0004_broker_ledger.sql"


def check_brokers(db):
    old = db.row_factory
    db.row_factory = sqlite3.Row
    try:
        _replay(db)
    finally:
        db.row_factory = old


def _replay(db):
    brokers = {r["id"]: r for r in db.execute("SELECT * FROM brokers")}
    banks = {r["id"]: r for r in db.execute("SELECT * FROM cash_accounts")}
    positions = {
        r["id"]: r
        for r in db.execute(
            "SELECT p.*,i.quantity_scale,i.price_scale FROM positions p JOIN instruments i ON i.id=p.instrument_id"
        )
    }
    facts = {r["event_id"]: r for r in db.execute(FACTS)}
    receipts = {r[0] for r in db.execute("SELECT event_id FROM command_receipts")}
    curr, scale = db.execute("SELECT currency,minor_scale FROM book_settings").fetchone()
    seen = {}
    void = set()
    used = defaultdict(int)
    last_link = {}
    pools = defaultdict(Pool)
    last_position = {}
    opens = set()
    broker_refs = set()
    bank_refs = set()
    matched_to = {}
    if len(brokers) not in (0, 2):
        raise StorageError("Incomplete broker opening batch.")
    for bid, b in brokers.items():
        if (b["free_code"], b["pending_code"]) != (f"broker:{bid}:free", f"broker:{bid}:pending"):
            raise StorageError("Incorrect broker account mapping.")
    for p in positions.values():
        if p["cost_code"] != f"position:{p['broker_id']}:{p['instrument_id']}":
            raise StorageError("Incorrect position account mapping.")
    for e in db.execute("SELECT * FROM events ORDER BY effective_date,id"):
        eid = e["id"]
        day = e["effective_date"]
        link = e["linked_id"]
        seen[eid] = e

        def require(ok):
            if not ok:
                raise StorageError(f"Investment journal does not reconcile at event #{eid}.")

        def consume(parent, delta):
            require(
                parent in seen
                and parent not in void
                and seen[parent]["effective_date"] <= day
                and eid > last_link.get(parent, parent)
            )
            used[parent] += delta
            require(0 <= used[parent] <= seen[parent]["amount_minor"])
            last_link[parent] = eid

        rev = e["kind"] == "reversal"
        r = facts.get(eid)
        require((r is not None) == (e["domain"] == "broker"))
        occ = e["occurrence_id"]
        if occ is not None:
            require(
                db.execute("SELECT source_id FROM source_occurrences WHERE id=?", (occ,)).fetchone()[0]
                == e["source_id"]
            )
            if rev:
                require(occ in bank_refs)
                bank_refs.remove(occ)
            else:
                require(occ not in bank_refs)
                bank_refs.add(occ)
        if rev:
            require(link in seen and link < eid and link not in void and not used[link])
            void.add(link)
        if not r:
            continue
        bid, k, pid, n, fee = r["broker_id"], r["action"], r["position_id"], e["amount_minor"], e["fee_minor"]
        b = brokers[bid]
        free, pending = b["free_code"], b["pending_code"]
        bank = r["bank_id"]
        cash = banks[bank]["ledger_code"] if bank else None
        try:
            valid_day = date.fromisoformat(day).isoformat() == day
        except ValueError:
            valid_day = False
        require(day >= b["opening_date"] and valid_day and e["sealed"] == 1)
        require((eid in receipts) == (k != "opening_cash" or bid == 1))
        require((k == "reverse") == rev)
        require((link is not None) == (k in ("reverse", "match", "confirmation")))
        require(not e["delayed"] or k in ("sell", "deposit", "withdrawal", "ras"))
        if k not in ("buy", "sell", "ipo_allotment"):
            require(not r["gross"] and not r["price"] and not r["net"] and not r["gain"])
        if k == "buy":
            require(not r["net"] and not r["gain"])
        if k not in ("buy", "sell", "opening_holding", "ipo_allotment"):
            require(not r["units"] and not r["basis"])
        if not rev:
            require(
                (pid is not None) == (k in ("opening_holding", "buy", "sell", "ipo_allotment"))
                and (bank is not None)
                == (k in ("deposit", "withdrawal", "ras", "match", "confirmation", "ipo_allotment"))
            )
        if n or r["units"]:
            require(e["currency"] == curr and e["scale"] == scale)
        ref = (bid, r["reference"].casefold()) if r["reference"] else None
        if ref:
            if rev:
                require(ref in broker_refs)
                broker_refs.remove(ref)
            else:
                require(ref not in broker_refs)
                broker_refs.add(ref)
        charges = db.execute("SELECT * FROM trade_charges WHERE event_id=?", (eid,)).fetchone()
        items = list(db.execute("SELECT sale_id,minor FROM settlement_items WHERE release_id=?", (eid,)))
        require((charges is not None) == (k in ("buy", "sell")) and bool(items) == (k == "release"))
        if k != "sell":
            require(not db.execute("SELECT 1 FROM sale_sources WHERE sale_id=?", (eid,)).fetchone())
        if k not in ("deposit", "withdrawal", "ras", "reverse"):
            require(not fee)
        source = None
        if k == "opening_cash":
            require(n >= 0 and day == b["opening_date"] and bid not in opens)
            opens.add(bid)
            lines = {free: n, "opening_equity": -n}
        elif k in ("deposit", "withdrawal", "ras"):
            require(n > 0 and cash and day >= banks[bank]["opening_date"])
            if k == "deposit":
                require(occ is not None)
                source = bank
                lines = {cash: -(n + fee), "transfer_transit" if e["delayed"] else free: n, "expense": fee}
            else:
                source = None if e["delayed"] else bank
                lines = {
                    free: -(n + fee),
                    "transfer_transit" if e["delayed"] else cash: n,
                    "broker_fees": fee,
                }
        elif k in ("match", "confirmation"):
            require(n > 0)
            consume(link, n)
            if k == "match":
                require(
                    seen[link]["kind"] == "investment"
                    and seen[link]["source_id"] == bank
                    and matched_to.get(link, bid) == bid
                )
                matched_to[link] = bid
                lines = {free: n, "investment_funding": -n}
            else:
                root = facts.get(link)
                require(
                    root
                    and root["action"] in ("deposit", "withdrawal", "ras")
                    and root["delayed"]
                    and root["bank_id"] == bank
                    and root["broker_id"] == bid
                )
                source = None if root["action"] == "deposit" else bank
                lines = {free if source is None else cash: n, "transfer_transit": -n}
        elif k == "adjustment":
            require(n and e["description"].strip())
            lines = {free: n, "adjustment_equity": -n}
        elif k == "ipo_allotment":
            x = db.execute(
                "SELECT l.*,p.rail,p.broker_id,p.bank_id FROM ipo_lines l JOIN ipo_applications p ON p.id=l.app_id WHERE l.event_id=?",
                (eid,),
            ).fetchone()
            require(
                x
                and x["outcome"] == "Allotted"
                and x["broker_id"] == bid
                and x["bank_id"] == bank
                and n == r["basis"] == r["gross"] + x["fees"]
                and not r["gain"]
                and not r["net"]
            )
            counterpart = "payable" if x["pay_later"] else "held" if x["rail"] == "lien" else "transit"
            source = bank if counterpart == "held" else None
            lines = {positions[pid]["cost_code"]: n, f"ipo:{x['app_id']}:{counterpart}": -n}
        elif k in ("opening_holding", "buy", "sell"):
            pos = positions[pid]
            cost = pos["cost_code"]
            require(pos["broker_id"] == bid and r["units"] > 0)
            if k == "opening_holding":
                require(not pools[pid].stack and n == r["basis"])
                lines = {cost: n, "opening_equity": -n}
            else:
                gross = gross_value(r["units"], r["price"], pos["quantity_scale"], pos["price_scale"], scale)
                f = sum(charges[c] for c in CHARGES)
                require(r["price"] > 0 and gross == r["gross"] and gross > 0)
                if k == "buy":
                    require(n == r["basis"] == gross + f)
                    lines = {cost: n, free: -n}
                else:
                    require(
                        n == r["net"] == gross - f
                        and r["gain"] == n - r["basis"]
                        and (not e["delayed"] or n > 0)
                    )
                    lines = {
                        pending if e["delayed"] else free: n,
                        cost: -r["basis"],
                        "realized_gain": -r["gain"],
                    }
        elif k == "release":
            require(n > 0 and n == sum(v for _, v in items))
            for sid, v in items:
                sale = facts.get(sid)
                require(sale and sale["action"] == "sell" and sale["delayed"] and sale["broker_id"] == bid)
                consume(sid, v)
            lines = {free: n, pending: -n}
        else:
            root = facts.get(link)
            require(
                rev
                and root
                and root["broker_id"] == bid
                and root["action"] not in ("opening_cash", "reverse")
            )
            require(
                n == -root["amount_minor"]
                and fee == root["fee_minor"]
                and bank == root["bank_id"]
                and pid == root["position_id"]
                and r["reference"] == root["reference"]
                and occ == root["occurrence_id"]
                and e["currency"] == root["currency"]
                and e["scale"] == root["scale"]
            )
            source = root["source_id"]
            lines = {
                code: -v
                for code, v in db.execute("SELECT code,minor FROM journal_lines WHERE event_id=?", (link,))
            }
            if root["action"] in ("match", "confirmation"):
                consume(root["linked_id"], -root["amount_minor"])
            if root["action"] == "match" and used[root["linked_id"]] == 0:
                matched_to.pop(root["linked_id"])
            if root["action"] == "release":
                for sid, v in db.execute(
                    "SELECT sale_id,minor FROM settlement_items WHERE release_id=?", (link,)
                ):
                    consume(sid, -v)
        require(e["source_id"] == source and e["report_source_id"] == source)
        require(
            e["category_label"] == ("Bank fees" if "expense" in lines and fee else "")
            and e["mode"] is None
            and e["category_id"] is None
            and not e["subcategory_label"]
        )
        require(
            dict(db.execute("SELECT code,minor FROM journal_lines WHERE event_id=?", (eid,)))
            == {k: v for k, v in lines.items() if v}
        )
        if pid is not None:
            require(eid > last_position.get(pid, 0))
            last_position[pid] = eid
            apply_movement(db, pools[pid], r)
    if opens != set(brokers):
        raise StorageError("Missing broker opening evidence.")
    for pid, p in positions.items():
        if pid not in last_position:
            raise StorageError("Position exists without any movement history.")
        balance = sum(
            r[0] for r in db.execute("SELECT minor FROM journal_lines WHERE code=?", (p["cost_code"],))
        )
        if balance != pools[pid].basis:
            raise StorageError("Position carrying value and ledger disagree.")
