"""Broker commands. Broker facts, quantities, allocations, cash legs and receipt commit together."""

import sqlite3

from .book import minor_scale
from .investment_math import Pool, bounded, gross_value, percent
from .investment_models import (
    CHARGES,
    BrokerInfo,
    BrokerSetup,
    FillPreview,
    InstrumentInput,
    InvestmentCommand,
)
from .investment_state import (
    allocation_rows,
    fact,
    get_one,
    linked_amounts,
    outstanding,
    position_pool,
    releases,
)
from .ipo_ledger import sale_guard
from .journal import FinanceError, amount, append_event, canonical_payload, conflict, decimal_text, once
from .personal import _book_day, _occurrence, _related, source
from .personal_models import Receipt


def _write(
    db,
    day,
    currency,
    broker,
    action,
    value,
    lines,
    *,
    description="",
    bank=None,
    bank_leg=None,
    linked=None,
    fee=0,
    pending=False,
    occurrence=None,
    reference=None,
    position=None,
    units=0,
    price=0,
    gross=0,
    basis=0,
    net=0,
    gain=0,
    charges=None,
    allocations=(),
    items=(),
):
    def details(eid):
        db.execute(
            "INSERT INTO broker_actions(event_id,broker_id,action,bank_id,position_id,units,price,gross,basis,net,gain,reference) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
            (eid, broker, action, bank, position, units, price, gross, basis, net, gain, reference),
        )
        if charges is not None:
            db.execute("INSERT INTO trade_charges VALUES(?,?,?,?,?,?)", (eid, *(charges[k] for k in CHARGES)))
        db.executemany("INSERT INTO sale_sources VALUES(?,?,?,?,?)", [(eid, *row) for row in allocations])
        db.executemany("INSERT INTO settlement_items VALUES(?,?,?)", [(eid, *row) for row in items])

    return append_event(
        db,
        dict(
            domain="broker",
            kind="reversal" if action == "reverse" else "broker",
            effective_date=day,
            currency=currency,
            scale=minor_scale(currency),
            source_id=bank_leg,
            report_source_id=bank_leg,
            amount_minor=bounded(value),
            fee_minor=fee,
            linked_id=linked,
            delayed=pending,
            occurrence_id=occurrence,
            category_label="Bank fees" if fee and bank_leg and "expense" in lines else "",
            description=description,
        ),
        lines,
        details=details,
    )


def setup_brokers(db, data: BrokerSetup, key):
    payload = canonical_payload(data.model_dump(), minor_scale(data.currency))

    def apply():
        _book_day(db, data.currency, data.date)
        if db.execute("SELECT 1 FROM brokers").fetchone():
            raise conflict("The two broker accounts are already configured.")
        if len({b.nickname.casefold() for b in data.brokers}) != 2:
            raise FinanceError("Use different nicknames for the two brokers.")
        ids = []
        for slot, b in enumerate(payload["brokers"], 1):
            source(db, b["bank_id"], data.date)
            n = b["opening_balance"]
            if n < 0:
                raise FinanceError("Opening funds cannot be negative.")
            free, pending = f"broker:{slot}:free", f"broker:{slot}:pending"
            db.executemany(
                "INSERT INTO ledger_accounts VALUES(?,?)",
                [(free, "broker_cash"), (pending, "broker_pending")],
            )
            db.execute(
                "INSERT INTO brokers VALUES(?,?,?,?,?,?,?)",
                (slot, b["nickname"], b["broker_name"], b["bank_id"], data.date, free, pending),
            )
            ids.append(
                _write(
                    db,
                    data.date,
                    data.currency,
                    slot,
                    "opening_cash",
                    n,
                    {free: n, "opening_equity": -n},
                    description="Opening trading funds",
                )
            )
        return ids[0]

    return Receipt(event_id=once(db, key, {"broker_setup": payload}, apply))


def edit_broker(db, broker_id, value: BrokerInfo):
    get_one(db, "brokers", broker_id, "Broker")
    if not db.execute("SELECT 1 FROM cash_accounts WHERE id=? AND active=1", (value.bank_id,)).fetchone():
        raise conflict("Choose an active linked bank.")
    if any(
        r[0].casefold() == value.nickname.casefold()
        for r in db.execute("SELECT nickname FROM brokers WHERE id<>?", (broker_id,))
    ):
        raise conflict("That broker nickname is in use.")
    db.execute(
        "UPDATE brokers SET nickname=?,broker_name=?,bank_id=? WHERE id=?",
        (value.nickname, value.broker_name, value.bank_id, broker_id),
    )


def add_instrument(db, value: InstrumentInput):
    try:
        return db.execute(
            "INSERT INTO instruments(name,symbol,kind,exchange,quantity_scale,price_scale) VALUES(?,?,?,?,?,?)",
            (
                value.name,
                value.symbol.upper(),
                value.kind,
                value.exchange.upper(),
                value.quantity_scale,
                value.price_scale,
            ),
        ).lastrowid
    except sqlite3.IntegrityError as exc:
        raise conflict("This symbol and exchange already identify an instrument.") from exc


def _position(db, bid, iid):
    row = db.execute("SELECT * FROM positions WHERE broker_id=? AND instrument_id=?", (bid, iid)).fetchone()
    if row:
        return row
    code = f"position:{bid}:{iid}"
    db.execute("INSERT INTO ledger_accounts VALUES(?,'position_cost')", (code,))
    pk = db.execute(
        "INSERT INTO positions(broker_id,instrument_id,cost_code) VALUES(?,?,?)", (bid, iid, code)
    ).lastrowid
    return get_one(db, "positions", pk, "Position")


def _canonical(data, db):
    raw = data.model_dump()
    scale = minor_scale(data.currency)
    for k in ("amount", "fee", "carrying_cost"):
        if k in raw:
            raw[k] = amount(raw[k], scale, k)
    if raw.get("expected_remaining") is not None:
        raw["expected_remaining"] = amount(raw["expected_remaining"], scale, "expected_remaining")
    if "charges" in raw:
        raw["charges"] = {k: amount(v, scale, k) for k, v in raw["charges"].items()}
        if min(raw["charges"].values()) < 0:
            raise FinanceError("Trade charges cannot be negative.")
    instrument = None
    if "instrument_id" in raw:
        instrument = get_one(db, "instruments", data.instrument_id, "Instrument")
        qs = instrument["quantity_scale"]
        raw["quantity"] = amount(raw["quantity"], qs, "quantity")
        if "price" in raw:
            raw["price"] = amount(raw["price"], instrument["price_scale"], "price")
        if "sources" in raw:
            raw["sources"] = sorted(
                (i["acquisition_id"], amount(i["quantity"], qs, "quantity")) for i in raw["sources"]
            )
    if "items" in raw:
        raw["items"] = sorted(
            (
                (
                    i["sale_id"],
                    amount(i["amount"], scale, "amount"),
                    None
                    if i["expected_remaining"] is None
                    else amount(i["expected_remaining"], scale, "expected_remaining"),
                )
                for i in raw["items"]
            ),
            key=lambda item: item[0],
        )
    return raw, instrument


def _reference(db, bid, ref, day):
    if ref and any(
        stored.casefold() == ref.casefold() and (undone is None or undone > day)
        for stored, undone in db.execute(
            """SELECT a.reference,rev.effective_date FROM broker_actions a
        LEFT JOIN events rev ON rev.linked_id=a.event_id AND rev.kind='reversal'
        WHERE a.broker_id=? AND a.reference IS NOT NULL AND a.action!='reverse' """,
            (bid,),
        )
    ):
        raise conflict("This broker statement reference already has an effective booking.")


def _fill_terms(cmd, ins, pool, scale):
    q, px = cmd["quantity"], cmd["price"]
    fees = bounded(sum(cmd["charges"].values()))
    gross = gross_value(q, px, ins["quantity_scale"], ins["price_scale"], scale)
    if q <= 0 or px <= 0 or gross <= 0:
        raise FinanceError("Enter positive units and price that book at least one minor unit.")
    if cmd["kind"] == "buy":
        basis = bounded(gross + fees)
        bounded(pool.units + q)
        bounded(pool.basis + basis)
        return gross, basis, 0, 0, []
    net = gross - fees
    if cmd["timing"] == "pending" and net <= 0:
        raise FinanceError("Only positive net proceeds can be held pending.")
    basis, alloc = pool.quote(q, net, cmd["sources"])
    return gross, basis, net, bounded(net - basis), alloc


def preview(db, data):
    cmd, ins = _canonical(data, db)
    scale = minor_scale(data.currency)
    _book_day(db, data.currency, data.date)
    b = get_one(db, "brokers", data.broker_id, "Broker")
    if data.date < b["opening_date"]:
        raise conflict("Fill predates the broker opening.")
    row = db.execute(
        "SELECT id FROM positions WHERE broker_id=? AND instrument_id=?", (data.broker_id, data.instrument_id)
    ).fetchone()
    pool = position_pool(db, row[0], posting_day=data.date) if row else Pool()
    gross, basis, net, gain, allocations = _fill_terms(cmd, ins, pool, scale)
    buy = data.kind == "buy"
    if not buy:
        sale_guard(db, allocations, data.date)

    def f(n):
        return decimal_text(n, scale)

    return FillPreview(
        gross=f(gross),
        charges=f(sum(cmd["charges"].values())),
        purchase_cost=f(basis) if buy else None,
        net_proceeds=None if buy else f(net),
        released_basis=None if buy else f(basis),
        realized=None if buy else f(gain),
        return_percent=None if buy else percent(gain, basis),
    )


def post(db, data: InvestmentCommand, key: str, *, precondition=None, origin=None):
    cmd, ins = _canonical(data, db)

    def apply():
        if precondition is not None:
            precondition()
        day, bid, kind = data.date, data.broker_id, data.kind
        _book_day(db, data.currency, day)
        broker = get_one(db, "brokers", bid, "Broker")
        free, pending = broker["free_code"], broker["pending_code"]
        if day < broker["opening_date"]:
            raise conflict("Entry predates this broker opening.")
        if kind != "reverse":
            _reference(db, bid, data.reference, day)

        def write(value, lines, **kw):
            return _write(
                db,
                day,
                data.currency,
                bid,
                kind,
                value,
                lines,
                description=data.description,
                reference=kw.pop("reference", data.reference),
                **kw,
            )

        n = cmd.get("amount", 0)
        if kind in ("deposit", "withdrawal", "ras"):
            bank = data.bank_id
            fee = cmd["fee"]
            delayed = data.timing == "pending"
            if kind == "deposit" and not data.bank_reference:
                raise FinanceError(
                    "Identify the new bank debit by its unique statement reference, or match an existing funding debit.",
                    field="bank_reference",
                )
            if bank != broker["bank_id"]:
                raise conflict("The linked bank changed. Review the selected transfer endpoints.")
            cash = source(db, bank, day)
            if n <= 0 or fee < 0:
                raise FinanceError("Enter a positive principal and a nonnegative fee.")
            bounded(n + fee)
            if kind == "deposit":
                lines = {cash: -(n + fee), "transfer_transit" if delayed else free: n, "expense": fee}
            else:
                lines = {free: -(n + fee), "transfer_transit" if delayed else cash: n, "broker_fees": fee}
            bank_leg = bank if kind == "deposit" or not delayed else None
            if data.bank_reference and not bank_leg:
                raise FinanceError("Enter the bank reference when its credit is confirmed.")
            occ = _occurrence(db, bank, data.bank_reference, day)
            return write(n, lines, bank=bank, bank_leg=bank_leg, fee=fee, pending=delayed, occurrence=occ)
        if kind in ("match", "confirmation"):
            parent, _ = _related(db, data.linked_id, day)
            remaining = outstanding(parent["amount_minor"], linked_amounts(db, parent["id"]), day)
            if cmd["expected_remaining"] not in (None, remaining):
                raise conflict("Outstanding principal changed. Refresh and review the settlement.")
            if n <= 0 or n > remaining:
                raise conflict("Amount exceeds this movement’s outstanding principal.")
            bank_leg = None
            if kind == "match":
                bank = parent["source_id"]
                bound = db.execute(
                    "SELECT a.broker_id FROM broker_actions a JOIN events e ON e.id=a.event_id WHERE e.linked_id=? AND a.action='match' AND NOT EXISTS(SELECT 1 FROM events rev WHERE rev.linked_id=e.id AND rev.kind='reversal') LIMIT 1",
                    (parent["id"],),
                ).fetchone()
                if parent["kind"] != "investment" or (
                    bid != bound[0] if bound else bank != broker["bank_id"]
                ):
                    raise conflict(
                        "This funding debit must match its original bank and its first effective destination broker."
                    )
                lines = {free: n, "investment_funding": -n}
            else:
                root = fact(db, parent["id"])
                bank = root["bank_id"]
                if (
                    root["broker_id"] != bid
                    or root["action"] not in ("deposit", "withdrawal", "ras")
                    or not root["delayed"]
                ):
                    raise conflict("Choose a pending transfer for this broker.")
                dest = free if root["action"] == "deposit" else source(db, bank, day, active=False)
                bank_leg = None if root["action"] == "deposit" else bank
                lines = {dest: n, "transfer_transit": -n}
            if data.bank_reference and not bank_leg:
                raise FinanceError("This confirmation has no new bank posting.")
            return write(
                n,
                lines,
                bank=bank,
                bank_leg=bank_leg,
                linked=parent["id"],
                occurrence=_occurrence(db, bank, data.bank_reference, day),
            )
        if kind == "adjustment":
            if not n:
                raise FinanceError("Enter the signed, nonzero statement difference.")
            return write(n, {free: n, "adjustment_equity": -n})
        if kind in ("opening_holding", "buy", "sell"):
            pos = _position(db, bid, data.instrument_id)
            pid = pos["id"]
            cost = pos["cost_code"]
            qty = cmd["quantity"]
            pool = position_pool(db, pid, posting_day=day)
            if qty <= 0:
                raise FinanceError("Quantity must be positive.", field="quantity")
            if kind == "opening_holding":
                basis = cmd["carrying_cost"]
                if pool.stack:
                    raise conflict("An opening holding must precede trading in this position.")
                if basis < 0:
                    raise FinanceError("Supply the known, nonnegative total historical cost.")
                return write(
                    basis, {cost: basis, "opening_equity": -basis}, position=pid, units=qty, basis=basis
                )
            price = cmd["price"]
            charges = cmd["charges"]
            gross, basis, net, gain, alloc = _fill_terms(cmd, ins, pool, minor_scale(data.currency))
            if kind == "buy":
                return write(
                    basis,
                    {free: -basis, cost: basis},
                    position=pid,
                    units=qty,
                    price=price,
                    gross=gross,
                    basis=basis,
                    charges=charges,
                )
            held = data.timing == "pending"
            sale_guard(db, alloc, day)
            return write(
                net,
                {pending if held else free: net, cost: -basis, "realized_gain": -gain},
                position=pid,
                units=qty,
                price=price,
                gross=gross,
                basis=basis,
                net=net,
                gain=gain,
                charges=charges,
                allocations=alloc,
                pending=held,
            )
        if kind == "release":
            items = [(eid, n) for eid, n, _ in cmd["items"]]
            if len({eid for eid, _ in items}) != len(items):
                raise FinanceError("Use each pending sale only once per release.")
            for eid, n, expected in cmd["items"]:
                root = fact(db, eid)
                _related(db, eid, day)
                remaining = outstanding(root["net"], releases(db, eid), day)
                if expected not in (None, remaining):
                    raise conflict("Pending proceeds changed. Refresh and review the sale allocations.")
                if (
                    root["broker_id"] != bid
                    or root["action"] != "sell"
                    or not root["delayed"]
                    or not 0 < n <= remaining
                ):
                    raise conflict(
                        "Release only this broker’s outstanding proceeds, allocated to the correct sale."
                    )
            n = bounded(sum(v for _, v in items))
            if n != cmd["amount"]:
                raise FinanceError(
                    "The sale allocations must equal the statement release total.", field="amount"
                )
            return write(n, {free: n, pending: -n}, items=items)
        root = fact(db, data.linked_id)
        parent, related = _related(db, data.linked_id, day)
        if data.reference:
            raise FinanceError("A reversal retains the original reference.")
        if (
            root["broker_id"] != bid
            or root["action"] in ("opening_cash", "reverse", "ipo_allotment")
            or any(not r["undone"] for r in related)
        ):
            raise conflict(
                "Choose an effective event in this broker and reverse its dependent settlements first."
            )
        if root["linked_id"]:
            _related(db, root["linked_id"], day)
        if (
            root["action"] == "sell"
            and outstanding(root["net"], releases(db, root["event_id"]), day) != root["net"]
        ):
            raise conflict("Reverse the pending-proceeds releases first.")
        for (eid,) in db.execute(
            "SELECT sale_id FROM settlement_items WHERE release_id=?", (root["event_id"],)
        ):
            outstanding(0, releases(db, eid), day)
        if root["position_id"]:
            position_pool(db, root["position_id"], posting_day=day).undo(root["event_id"])
        if root["action"] == "sell":
            sale_guard(db, allocation_rows(db, root["event_id"]), day, undo=root["event_id"])
        lines = {
            code: -v
            for code, v in db.execute(
                "SELECT code,minor FROM journal_lines WHERE event_id=?", (root["event_id"],)
            )
        }
        return write(
            -parent["amount_minor"],
            lines,
            linked=parent["id"],
            position=root["position_id"],
            bank=root["bank_id"],
            bank_leg=parent["source_id"],
            fee=parent["fee_minor"],
            occurrence=parent["occurrence_id"],
            reference=root["reference"],
        )

    payload = {"broker_command": cmd}
    if origin is not None:
        payload["origin"] = origin
    return Receipt(event_id=once(db, key, payload, apply))
