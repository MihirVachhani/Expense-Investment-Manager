"""Personal finance commands. The caller owns authorization and the database transaction."""

import sqlite3

from .book import minor_scale
from .journal import FinanceError, append_event, book_today, canonical_payload, conflict, once
from .personal_models import AccountSetup, BankInfo, CategoryEdit, FinancialCommand, Receipt


def _book_day(db, currency, day):
    if db.execute("SELECT currency FROM book_settings").fetchone()[0] != currency:
        raise conflict("The book currency changed. Refresh and review the amount before posting.")
    if day > book_today(db):
        raise FinanceError("Use the date of a completed movement, not a future date.", field="date")


def setup_accounts(db: sqlite3.Connection, data: AccountSetup, key: str) -> Receipt:
    scale = minor_scale(data.currency)
    payload = canonical_payload(data.model_dump(), scale)

    def apply():
        _book_day(db, data.currency, data.opening_date)
        if db.execute("SELECT 1 FROM cash_accounts").fetchone():
            raise conflict("The accounts already have opening balances. Use an adjustment for a correction.")
        wallet = dict(
            name="Common cash wallet",
            bank_name="",
            nickname="Cash wallet",
            active=True,
            opening_balance=payload["wallet_opening"],
        )
        accounts = [*payload["banks"], wallet]
        if len({b["nickname"].casefold() for b in accounts}) != 4:
            raise FinanceError("Use a distinct nickname for each bank and the wallet.", field="nickname")
        ids = []
        for slot, bank in enumerate(accounts, 1):
            value = bank["opening_balance"]
            if value < 0:
                raise FinanceError("Opening balances cannot be negative.", field="opening_balance")
            code = f"bank:{slot}" if slot < 4 else "wallet"
            db.execute("INSERT INTO ledger_accounts VALUES(?,'cash')", (code,))
            db.execute(
                "INSERT INTO cash_accounts VALUES(?,?,?,?,?,?,?)",
                (
                    slot,
                    bank["name"],
                    bank["bank_name"],
                    bank["nickname"],
                    bank["active"],
                    data.opening_date,
                    code,
                ),
            )
            ids.append(
                append_event(
                    db,
                    dict(
                        kind="opening",
                        effective_date=data.opening_date,
                        currency=data.currency,
                        scale=scale,
                        source_id=slot,
                        report_source_id=slot,
                        amount_minor=value,
                        description="Opening balance",
                    ),
                    {code: value, "opening_equity": -value},
                )
            )
        return ids[0]

    return Receipt(event_id=once(db, key, {"setup": payload}, apply))


def edit_bank(db, bank_id: int, value: BankInfo):
    if (
        bank_id not in (1, 2, 3)
        or not db.execute("SELECT 1 FROM cash_accounts WHERE id=?", (bank_id,)).fetchone()
    ):
        raise FinanceError("Bank not found.", 404, "not_found")
    if any(
        row[0].casefold() == value.nickname.casefold()
        for row in db.execute("SELECT nickname FROM cash_accounts WHERE id<>?", (bank_id,))
    ):
        raise conflict("That account nickname is already in use.")
    try:
        db.execute(
            "UPDATE cash_accounts SET name=?,bank_name=?,nickname=?,active=? WHERE id=?",
            (value.name, value.bank_name, value.nickname, value.active, bank_id),
        )
    except sqlite3.IntegrityError as exc:
        raise conflict("That account nickname is already in use.") from exc


def edit_category(db, value: CategoryEdit, *, item_id=None, parent_id=None, sub=False):
    table = "subcategories" if sub else "categories"
    try:
        if item_id is not None:
            if not db.execute(
                f"UPDATE {table} SET name=?,active=? WHERE id=?", (value.name, value.active, item_id)
            ).rowcount:
                raise FinanceError("Category not found.", 404, "not_found")
        elif sub:
            if not db.execute("SELECT 1 FROM categories WHERE id=? AND active=1", (parent_id,)).fetchone():
                raise conflict("Choose an active parent category.")
            db.execute(
                "INSERT INTO subcategories(category_id,name,active) VALUES(?,?,?)",
                (parent_id, value.name, value.active),
            )
        else:
            db.execute("INSERT INTO categories(name,active) VALUES(?,?)", (value.name, value.active))
    except sqlite3.IntegrityError as exc:
        raise conflict("That category name already exists in this group.") from exc


def source(db, source_id, day, *, active=True):
    row = db.execute("SELECT * FROM cash_accounts WHERE id=?", (source_id,)).fetchone()
    if not row:
        raise conflict("Complete the three-bank and cash-wallet opening setup first.")
    if active and not row["active"]:
        raise conflict("This account is inactive.")
    if day < row["opening_date"]:
        raise FinanceError("The entry predates the account opening.", field="date")
    return row["ledger_code"]


def original(db, event_id):
    row = db.execute("SELECT * FROM events WHERE id=? AND sealed=1", (event_id,)).fetchone()
    if not row:
        raise FinanceError("Transaction not found.", 404, "not_found")
    return row


def is_broker_event(row: sqlite3.Row) -> bool:
    # Schema-3 books can still be inspected prior to migration. Row iteration
    # yields values rather than column names, so membership must use keys().
    return "domain" in row.keys() and row["domain"] == "broker"  # noqa: SIM118


def reversed_by(db, event_id):
    row = db.execute("SELECT id FROM events WHERE kind='reversal' AND linked_id=?", (event_id,)).fetchone()
    return row[0] if row else None


def children(db, event_id):
    return db.execute(
        """SELECT child.id,child.amount_minor,child.effective_date,rev.effective_date AS undone
        FROM events child LEFT JOIN events rev ON rev.linked_id=child.id AND rev.kind='reversal'
        WHERE child.linked_id=? AND child.kind!='reversal' ORDER BY child.id""",
        (event_id,),
    ).fetchall()


def _related(db, event_id, day):
    parent = original(db, event_id)
    if reversed_by(db, event_id):
        raise conflict("The original transaction is already reversed.")
    related = children(db, event_id)
    latest = max([parent["effective_date"], *(max(r["effective_date"], r["undone"] or "") for r in related)])
    if day < latest:
        raise conflict("Use a date on or after the latest linked activity for this transaction.")
    return parent, related


def _occurrence(db, source_id, reference, day):
    if not reference:
        return None
    record = db.execute(
        "SELECT id FROM source_occurrences WHERE source_id=? AND reference=?", (source_id, reference)
    ).fetchone()
    if record is None:
        return db.execute(
            "INSERT INTO source_occurrences(source_id,reference) VALUES(?,?)", (source_id, reference)
        ).lastrowid
    occurrence = record[0]
    previous = db.execute(
        """SELECT rev.effective_date FROM events e LEFT JOIN events rev
        ON rev.linked_id=e.id AND rev.kind='reversal' WHERE e.occurrence_id=? AND e.kind!='reversal' """,
        (occurrence,),
    )
    if any(r[0] is None or r[0] > day for r in previous):
        raise conflict("This statement reference is already booked for this account.")
    return occurrence


def post(db: sqlite3.Connection, data: FinancialCommand, key: str) -> Receipt:
    scale = minor_scale(data.currency)
    cmd = canonical_payload(data.model_dump(), scale)

    def apply():
        day, kind = data.date, data.kind
        _book_day(db, data.currency, day)
        n = cmd.get("amount", 0)
        if kind != "reversal" and (n == 0 or (kind != "adjustment" and n < 0)):
            raise FinanceError("Enter a positive amount, or a nonzero signed adjustment.", field="amount")
        source_id = cmd.get("source_id")
        header = dict(
            kind=kind,
            effective_date=day,
            currency=data.currency,
            scale=scale,
            amount_minor=n,
            source_id=source_id,
            report_source_id=source_id,
            description=data.description,
        )
        if source_id is not None:
            cash = source(db, source_id, day)
            header["occurrence_id"] = _occurrence(db, source_id, cmd.get("reference"), day)
        if kind in ("income", "expense"):
            if (source_id == 4) != (data.mode == "Cash"):
                raise FinanceError(
                    "Use Cash with the wallet and UPI or Debit Card with a bank.", field="mode"
                )
            cat = db.execute(
                "SELECT name FROM categories WHERE id=? AND active=1", (data.category_id,)
            ).fetchone()
            if not cat:
                raise FinanceError("Choose an active category.", field="category_id")
            sub = None
            if data.subcategory_id is not None:
                sub = db.execute(
                    "SELECT name FROM subcategories WHERE id=? AND category_id=? AND active=1",
                    (data.subcategory_id, data.category_id),
                ).fetchone()
                if not sub:
                    raise FinanceError(
                        "Choose an active subcategory belonging to this category.", field="subcategory_id"
                    )
            header.update(
                category_id=data.category_id,
                category_label=cat[0],
                subcategory_id=data.subcategory_id,
                subcategory_label=sub[0] if sub else "",
                mode=data.mode,
            )
            delta = n if kind == "income" else -n
            lines = {cash: delta, kind: -delta}
        elif kind == "transfer":
            if data.destination_id == source_id or cmd["fee"] < 0:
                raise FinanceError("Choose distinct accounts and a nonnegative transfer fee.")
            dest = source(db, data.destination_id, day)
            header.update(
                destination_id=data.destination_id,
                fee_minor=cmd["fee"],
                delayed=data.delayed,
                category_label="Bank fees" if cmd["fee"] else "",
            )
            lines = {
                cash: -(n + cmd["fee"]),
                "transfer_transit" if data.delayed else dest: n,
                "expense": cmd["fee"],
            }
        elif kind == "investment":
            if source_id == 4:
                raise FinanceError("Choose the bank that funded the investment.", field="source_id")
            lines = {cash: -n, "investment_funding": n}
        elif kind == "adjustment":
            lines = {cash: n, "adjustment_equity": -n}
        else:
            parent, related = _related(db, data.linked_id, day)
            if "domain" in dict(parent) and parent["domain"] != "personal":
                raise conflict("Use the originating module to settle or reverse this transaction.")
            header["linked_id"] = parent["id"]
            live = [r for r in related if not r["undone"]]
            if kind == "reversal":
                if parent["kind"] in ("opening", "reversal") or live:
                    raise conflict("Use an opening adjustment or reverse dependent transactions first.")
                if parent["linked_id"] is not None:
                    _related(db, parent["linked_id"], day)
                for field in (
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
                ):
                    header[field] = parent[field]
                header["amount_minor"] = -parent["amount_minor"]
                lines = {
                    code: -delta
                    for code, delta in db.execute(
                        "SELECT code,minor FROM journal_lines WHERE event_id=?", (parent["id"],)
                    )
                }
            else:
                if n > parent["amount_minor"] - sum(r["amount_minor"] for r in live):
                    raise conflict("Amount exceeds the remaining amount on the original transaction.")
                if kind == "refund":
                    if parent["kind"] != "expense":
                        raise conflict("Select an original personal expense to refund.")
                    for field in (
                        "category_id",
                        "subcategory_id",
                        "category_label",
                        "subcategory_label",
                        "mode",
                        "report_source_id",
                    ):
                        header[field] = parent[field]
                    lines = {cash: n, "expense": -n}
                else:
                    if parent["kind"] != "transfer" or not parent["delayed"]:
                        raise conflict("Only a pending transfer can be confirmed.")
                    dest_id = parent["destination_id"]
                    dest = source(db, dest_id, day)
                    header.update(source_id=dest_id, report_source_id=dest_id)
                    header["occurrence_id"] = _occurrence(db, dest_id, data.reference, day)
                    lines = {dest: n, "transfer_transit": -n}
        return append_event(db, header, lines)

    return Receipt(event_id=once(db, key, cmd, apply))
