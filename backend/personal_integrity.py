"""Offline reconciliation of the typed personal subledger to the immutable journal."""

import sqlite3
from collections import defaultdict
from datetime import date

from .storage import StorageError


def reconcile(db: sqlite3.Connection, *, brokers=False) -> None:
    original_factory = db.row_factory
    db.row_factory = sqlite3.Row
    try:
        _replay(db, brokers)
    finally:
        db.row_factory = original_factory


def _replay(db, brokers):
    sources = {r["id"]: r for r in db.execute("SELECT * FROM cash_accounts")}
    roles = dict(db.execute("SELECT code,role FROM ledger_accounts"))
    expected_roles = {
        "income": "personal_income",
        "expense": "personal_expense",
        "opening_equity": "equity",
        "adjustment_equity": "equity",
        "transfer_transit": "clearing",
        "investment_funding": "clearing",
    }
    expected_roles.update({a["ledger_code"]: "cash" for a in sources.values()})
    if db.execute("SELECT 1 FROM sqlite_schema WHERE name='fixed_deposits'").fetchone():
        expected_roles.update(
            fd_interest="product_income", fd_tax_recoverable="product_asset", fd_tax_expense="product_tax"
        )
        for (fd,) in db.execute("SELECT id FROM fixed_deposits"):
            expected_roles.update(
                {f"fd:{fd}:principal": "product_asset", f"fd:{fd}:interest": "product_asset"}
            )
    if brokers:
        if db.execute("SELECT 1 FROM sqlite_schema WHERE name='ipo_applications'").fetchone():
            expected_roles["ipo_friend_income"] = "product_income"
            for aid, friend, rail in db.execute("SELECT id,friend_id,rail FROM ipo_applications"):
                for k in (
                    ("principal", "profit")
                    if friend
                    else (("held" if rail == "lien" else "transit"), "payable")
                ):
                    expected_roles[f"ipo:{aid}:{k}"] = (
                        "product_payable" if k == "payable" else "product_asset"
                    )
        expected_roles.update(realized_gain="investment_income", broker_fees="investment_expense")
        for free, pending in db.execute("SELECT free_code,pending_code FROM brokers"):
            expected_roles.update({free: "broker_cash", pending: "broker_pending"})
        expected_roles.update({r[0]: "position_cost" for r in db.execute("SELECT cost_code FROM positions")})
    if roles != expected_roles:
        raise StorageError("Ledger account roles do not reconcile.")
    receipts = {r[0] for r in db.execute("SELECT event_id FROM command_receipts")}
    seen, reversed_ids, used, occurrences = {}, set(), defaultdict(int), set()
    where = " WHERE domain='personal'" if brokers else ""
    for e in db.execute("SELECT * FROM events" + where + " ORDER BY effective_date,id"):
        event_id, kind, n, fee = e["id"], e["kind"], e["amount_minor"], e["fee_minor"]

        def require(condition):
            if not condition:
                raise StorageError(f"Personal journal does not reconcile at event #{event_id}.")

        src = sources[e["source_id"]]
        cash, day = src["ledger_code"], e["effective_date"]
        try:
            require(date.fromisoformat(day).isoformat() == day)
        except ValueError as exc:
            raise StorageError(f"Invalid effective date at event #{event_id}.") from exc
        require(
            day >= src["opening_date"]
            and ((event_id in receipts) == (kind != "opening" or e["source_id"] == 1))
        )
        linked = e["linked_id"]
        require((linked is not None) == (kind in ("refund", "confirmation", "reversal")))
        if linked is not None:
            require(linked in seen and linked not in reversed_ids)
        parent = seen.get(linked)
        require(kind in ("reversal", "adjustment", "opening") or n > 0)
        require(kind in ("transfer", "reversal") or fee == 0)
        if kind not in ("refund", "reversal"):
            require(e["report_source_id"] == e["source_id"])
        if kind == "opening":
            require(n >= 0 and day == src["opening_date"])
            expected = {cash: n, "opening_equity": -n}
        elif kind in ("income", "expense"):
            require(
                e["category_id"] is not None
                and e["mode"] is not None
                and ((e["source_id"] == 4) == (e["mode"] == "Cash"))
            )
            delta = n if kind == "income" else -n
            expected = {cash: delta, kind: -delta}
        elif kind == "transfer":
            require(e["destination_id"] in sources and day >= sources[e["destination_id"]]["opening_date"])
            dest = "transfer_transit" if e["delayed"] else sources[e["destination_id"]]["ledger_code"]
            expected = {cash: -(n + fee), dest: n, "expense": fee}
        elif kind == "investment":
            require(e["source_id"] != 4 and e["occurrence_id"] is not None)
            expected = {cash: -n, "investment_funding": n}
        elif kind == "adjustment":
            require(n != 0 and e["description"].strip())
            expected = {cash: n, "adjustment_equity": -n}
        elif kind in ("refund", "confirmation"):
            used[linked] += n
            require(used[linked] <= parent["amount_minor"])
            if kind == "refund":
                require(
                    parent["kind"] == "expense"
                    and all(
                        e[k] == parent[k]
                        for k in (
                            "report_source_id",
                            "category_id",
                            "subcategory_id",
                            "category_label",
                            "subcategory_label",
                            "mode",
                        )
                    )
                )
                expected = {cash: n, "expense": -n}
            else:
                require(
                    parent["kind"] == "transfer"
                    and parent["delayed"]
                    and e["source_id"] == parent["destination_id"]
                )
                expected = {cash: n, "transfer_transit": -n}
        else:
            require(kind == "reversal" and parent["kind"] not in ("opening", "reversal") and not used[linked])
            require(
                n == -parent["amount_minor"]
                and all(
                    e[k] == parent[k]
                    for k in (
                        "source_id",
                        "report_source_id",
                        "destination_id",
                        "category_id",
                        "subcategory_id",
                        "category_label",
                        "subcategory_label",
                        "mode",
                        "fee_minor",
                        "occurrence_id",
                    )
                )
            )
            reversed_ids.add(linked)
            if parent["linked_id"] is not None:
                used[parent["linked_id"]] -= parent["amount_minor"]
            expected = {
                code: -v
                for code, v in db.execute("SELECT code,minor FROM journal_lines WHERE event_id=?", (linked,))
            }
        occurrence = e["occurrence_id"]
        if occurrence is not None:
            require(
                db.execute("SELECT source_id FROM source_occurrences WHERE id=?", (occurrence,)).fetchone()[0]
                == e["source_id"]
            )
            if kind == "reversal":
                require(occurrence in occurrences)
                occurrences.remove(occurrence)
            else:
                require(occurrence not in occurrences)
                occurrences.add(occurrence)
        actual = dict(db.execute("SELECT code,minor FROM journal_lines WHERE event_id=?", (event_id,)))
        require(actual == {k: v for k, v in expected.items() if v})
        seen[event_id] = e
