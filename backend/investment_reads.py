"""Committed investment views. Bank cash, broker cash and position basis are never added as flows."""

from dataclasses import dataclass, field
from fractions import Fraction

from .investment_math import percent
from .investment_models import (
    CHARGES,
    AcquisitionView,
    AllocationView,
    BrokerDashboard,
    BrokerPage,
    BrokerRow,
    BrokerView,
    InstrumentView,
    Outstanding,
    Performance,
    PositionView,
    ReleaseItem,
    ReportCharges,
)
from .investment_state import FACTS, allocation_rows, fact, position_pool
from .journal import FinanceError, book_today, decimal_text
from .report_flows import broker_flows


def instrument_view(r):
    return InstrumentView.model_validate(dict(r))


@dataclass
class Totals:
    purchases: int = 0
    gross: int = 0
    net: int = 0
    basis: int = 0
    bank_fees: int = 0
    broker_fees: int = 0
    charges: dict = field(default_factory=lambda: dict.fromkeys(CHARGES, 0))

    def add(self, r, fees, sign=1):
        if r["action"] == "buy":
            self.purchases += sign * r["basis"]
        if r["action"] == "sell":
            self.gross += sign * r["gross"]
            self.net += sign * r["net"]
            self.basis += sign * r["basis"]
        if r["action"] == "deposit":
            self.bank_fees += sign * r["fee_minor"]
        elif r["action"] in ("withdrawal", "ras"):
            self.broker_fees += sign * r["fee_minor"]
        for k in CHARGES:
            self.charges[k] += sign * fees.get(k, 0)

    def view(self, s):
        def f(n):
            return decimal_text(n, s)

        return Performance(
            purchase_cost=f(self.purchases),
            gross_sales=f(self.gross),
            net_sales=f(self.net),
            released_basis=f(self.basis),
            realized=f(self.net - self.basis),
            return_percent=percent(self.net - self.basis, self.basis) if self.basis > 0 else None,
            charges=ReportCharges(**{k: f(v) for k, v in self.charges.items()}),
            total_charges=f(sum(self.charges.values())),
            transfer_fees=f(self.bank_fees + self.broker_fees),
            bank_fees=f(self.bank_fees),
            broker_fees=f(self.broker_fees),
        )


def _charges(db, eid):
    row = db.execute("SELECT * FROM trade_charges WHERE event_id=?", (eid,)).fetchone()
    return {k: row[k] for k in CHARGES} if row else {}


def dashboard(db, as_of=None, *, start=None, broker_id=None, instrument_id=None):
    today = book_today(db)
    end = as_of or today
    currency, s = db.execute("SELECT currency,minor_scale FROM book_settings").fetchone()
    brokers = list(
        db.execute(
            "SELECT b.*,e.amount_minor AS opening FROM brokers b JOIN broker_actions a ON a.broker_id=b.id AND a.action='opening_cash' JOIN events e ON e.id=a.event_id ORDER BY b.id"
        )
    )
    instruments = {r["id"]: r for r in db.execute("SELECT * FROM instruments ORDER BY symbol,exchange")}
    totals = Totals()
    account_totals = {b["id"]: Totals() for b in brokers}
    pos_totals = {}
    quantity = {}
    source_cost = {}
    attributable = {}
    balances = {}
    outstanding = {}
    eligible_sales = set()
    selected_positions = (
        {r[0] for r in db.execute("SELECT id FROM positions WHERE instrument_id=?", (instrument_id,))}
        if instrument_id
        else set()
    )
    for code, n in db.execute(
        "SELECT j.code,j.minor FROM journal_lines j JOIN events e ON e.id=j.event_id JOIN ledger_accounts a ON a.code=j.code "
        "WHERE e.sealed=1 AND e.effective_date<=? AND a.role IN ('broker_cash','broker_pending')",
        (end,),
    ):
        balances[code] = balances.get(code, 0) + n
    active = " AND NOT EXISTS(SELECT 1 FROM events rev WHERE rev.kind='reversal' AND rev.linked_id=e.id AND rev.effective_date<=?)"
    for r in db.execute(
        "SELECT e.*,o.reference FROM events e LEFT JOIN source_occurrences o ON o.id=e.occurrence_id WHERE e.sealed=1 AND e.kind='investment' AND e.effective_date<=?"
        + active,
        (end, end),
    ):
        outstanding[r["id"]] = [
            r["effective_date"],
            "match",
            None,
            r["source_id"],
            r["reference"],
            "investment",
            r["amount_minor"],
        ]
    for r in db.execute(
        FACTS
        + " WHERE e.sealed=1 AND a.action!='reverse' AND e.effective_date<=?"
        + active
        + " ORDER BY e.effective_date,e.id",
        (end, end),
    ):
        eid, bid, pid, k = r["event_id"], r["broker_id"], r["position_id"], r["action"]
        fees = _charges(db, eid) if k in ("buy", "sell") else {}
        totals.add(r, fees)
        account_totals[bid].add(r, fees)
        if pid:
            pos_totals.setdefault(pid, Totals()).add(r, fees)
            units = quantity.setdefault(pid, {"buy": 0, "sell": 0, "opening_holding": 0, "ipo_allotment": 0})
            units[k] += r["units"]
        if k in ("opening_holding", "buy", "ipo_allotment"):
            source_cost[eid] = r["basis"]
        if k == "sell":
            if instrument_id and pid in selected_positions and r["delayed"]:
                eligible_sales.add(eid)
            for acq, _, net, basis in allocation_rows(db, eid):
                agg = attributable.setdefault(acq, [0, 0, []])
                agg[0] += net
                agg[1] += basis
                agg[2].append(eid)
        if r["delayed"] and k in ("sell", "deposit", "withdrawal", "ras"):
            outstanding[eid] = [
                r["effective_date"],
                "release" if k == "sell" else "confirmation",
                bid,
                r["bank_id"],
                r["reference"],
                k,
                r["amount_minor"],
            ]
        if k in ("match", "confirmation"):
            outstanding[r["linked_id"]][-1] -= r["amount_minor"]
            if k == "match":
                outstanding[r["linked_id"]][2] = bid
        if k == "release":
            for sid, n in db.execute("SELECT sale_id,minor FROM settlement_items WHERE release_id=?", (eid,)):
                outstanding[sid][-1] -= n
    positions = []
    for p in db.execute("SELECT * FROM positions ORDER BY broker_id,instrument_id"):
        if (broker_id and p["broker_id"] != broker_id) or (
            instrument_id and p["instrument_id"] != instrument_id
        ):
            continue
        pid = p["id"]
        pool = position_pool(db, pid, end=end)
        if not pool.lots:
            continue
        ins = instruments[p["instrument_id"]]
        qs = ins["quantity_scale"]
        digits = max(4, s, ins["price_scale"])
        q = quantity[pid]
        avg = (
            decimal_text(round(Fraction(pool.basis * 10 ** (qs + digits), pool.units * 10**s)), digits)
            if pool.units
            else None
        )
        acquisitions = []
        for eid, lot in pool.lots.items():
            proceeds, basis, sales = attributable.get(eid, (0, 0, []))
            acquisitions.append(
                AcquisitionView(
                    event_id=eid,
                    date=lot.date,
                    kind=lot.kind,
                    quantity=decimal_text(lot.units, qs),
                    remaining=decimal_text(lot.remaining, qs),
                    sold_quantity=decimal_text(lot.units - lot.remaining, qs),
                    original_cost=decimal_text(source_cost[eid], s),
                    allocated_basis=decimal_text(basis, s),
                    net_sales=decimal_text(proceeds, s),
                    realized=decimal_text(proceeds - basis, s),
                    sale_ids=sales,
                    status="Closed"
                    if not lot.remaining
                    else "Open"
                    if lot.remaining == lot.units
                    else "Partially Sold",
                )
            )
        positions.append(
            PositionView(
                broker_id=p["broker_id"],
                instrument=instrument_view(ins),
                opened_quantity=decimal_text(q["opening_holding"], qs),
                ipo_quantity=decimal_text(q["ipo_allotment"], qs),
                purchased_quantity=decimal_text(q["buy"], qs),
                sold_quantity=decimal_text(q["sell"], qs),
                remaining_quantity=decimal_text(pool.units, qs),
                remaining_cost=decimal_text(pool.basis, s),
                average_cost=avg,
                average_purchase_cost=decimal_text(
                    round(Fraction(pos_totals[pid].purchases * 10 ** (qs + digits), q["buy"] * 10**s)), digits
                )
                if q["buy"]
                else None,
                status=pool.status,
                performance=pos_totals[pid].view(s),
                acquisitions=acquisitions,
            )
        )
    brokers = [b for b in brokers if b["opening_date"] <= end and (not broker_id or broker_id == b["id"])]
    if start or broker_id or instrument_id:
        totals = Totals()
        account_totals = {b["id"]: Totals() for b in brokers}
        for row in broker_flows(db, start, end, broker_id, instrument_id):
            fees = {k: row[k] for k in CHARGES}
            sign = -1 if row["reversed"] else 1
            totals.add(row, fees, sign)
            account_totals[row["broker_id"]].add(row, fees, sign)
    return BrokerDashboard(
        today=today,
        as_of=end,
        performance_from=start,
        currency=currency,
        banks_ready=db.execute("SELECT count(*) FROM cash_accounts").fetchone()[0] == 4,
        brokers=[
            BrokerView(
                id=b["id"],
                nickname=b["nickname"],
                broker_name=b["broker_name"],
                bank_id=b["bank_id"],
                opening_date=b["opening_date"],
                opening_funds=decimal_text(b["opening"], s),
                available=decimal_text(balances.get(b["free_code"], 0), s),
                pending=decimal_text(balances.get(b["pending_code"], 0), s),
                performance=account_totals[b["id"]].view(s),
            )
            for b in brokers
        ],
        instruments=[instrument_view(r) for r in instruments.values()],
        positions=positions,
        performance=totals.view(s),
        available_funds=decimal_text(sum(balances.get(b["free_code"], 0) for b in brokers), s),
        pending_proceeds=decimal_text(sum(balances.get(b["pending_code"], 0) for b in brokers), s),
        outstanding=[
            Outstanding(
                event_id=eid,
                date=d,
                kind=k,
                broker_id=bid,
                bank_id=bank,
                reference=ref,
                original_action=action,
                remaining=decimal_text(n, s),
            )
            for eid, (d, k, bid, bank, ref, action, n) in outstanding.items()
            if n > 0 and (not broker_id or bid == broker_id) and (not instrument_id or eid in eligible_sales)
        ],
    )


def row_view(db, r, end=None):
    eid, s = r["event_id"], r["scale"]
    ins = None
    reverse = r["action"] == "reverse"
    economic = fact(db, r["linked_id"]) if reverse else r
    ref_id = economic["event_id"]
    sign = -1 if reverse else 1
    if r["position_id"]:
        ins = db.execute(
            "SELECT i.* FROM positions p JOIN instruments i ON i.id=p.instrument_id WHERE p.id=?",
            (r["position_id"],),
        ).fetchone()

    def f(n):
        return decimal_text(n, s)

    fees = _charges(db, ref_id)
    rev = db.execute(
        "SELECT id FROM events WHERE linked_id=? AND kind='reversal' AND effective_date<=?",
        (eid, end or "9999-12-31"),
    ).fetchone()
    bankref = db.execute(
        "SELECT reference FROM source_occurrences WHERE id=?", (r["occurrence_id"],)
    ).fetchone()
    return BrokerRow(
        event_id=eid,
        date=r["effective_date"],
        recorded_at=r["recorded_at"],
        action=r["action"],
        reverses_action=economic["action"] if reverse else None,
        broker_id=r["broker_id"],
        broker=db.execute("SELECT nickname FROM brokers WHERE id=?", (r["broker_id"],)).fetchone()[0],
        bank_id=r["bank_id"],
        instrument_id=ins["id"] if ins else None,
        symbol=ins["symbol"] if ins else None,
        quantity=decimal_text(sign * economic["units"], ins["quantity_scale"])
        if ins and economic["units"]
        else None,
        price=decimal_text(economic["price"], ins["price_scale"]) if economic["price"] else None,
        currency=r["currency"],
        amount=f(r["amount_minor"]),
        fee=f(sign * r["fee_minor"]),
        gross=f(sign * economic["gross"]),
        net=f(sign * economic["net"]),
        basis=f(sign * economic["basis"]),
        realized=f(sign * economic["gain"]),
        return_percent=percent(economic["gain"], economic["basis"]) if economic["action"] == "sell" else None,
        charges=ReportCharges(**{k: f(sign * v) for k, v in fees.items()}) if fees else None,
        trade_charge_total=f(sign * sum(fees.values())),
        pending=bool(economic["delayed"]),
        linked_id=r["linked_id"],
        reversed_by=rev[0] if rev else None,
        reference=r["reference"],
        bank_reference=bankref[0] if bankref else None,
        description=r["description"],
        allocations=[
            AllocationView(
                event_id=k,
                quantity=decimal_text(sign * q, ins["quantity_scale"]),
                net=f(sign * n),
                basis=f(sign * b),
            )
            for k, q, n, b in allocation_rows(db, ref_id)
        ],
        releases=[
            ReleaseItem(sale_id=sale, amount=f(sign * n))
            for sale, n in db.execute(
                "SELECT sale_id,minor FROM settlement_items WHERE release_id=? ORDER BY sale_id", (ref_id,)
            )
        ],
        lines={
            code: f(n)
            for code, n in db.execute(
                "SELECT code,minor FROM journal_lines WHERE event_id=? ORDER BY code", (eid,)
            )
        },
    )


def history(
    db,
    broker_id=None,
    instrument_id=None,
    start=None,
    end=None,
    trades_only=False,
    cursor=None,
    limit=40,
    asset_class=None,
):
    if start and end and start > end:
        raise FinanceError("Start date must not be after end date.")
    sql = FACTS + " WHERE e.sealed=1"
    args = []
    for condition, value in [
        ("a.broker_id=?", broker_id),
        ("a.position_id IN (SELECT id FROM positions WHERE instrument_id=?)", instrument_id),
        ("e.effective_date>=?", start),
        ("e.effective_date<=?", end),
        (
            "a.position_id IN (SELECT p.id FROM positions p JOIN instruments i ON i.id=p.instrument_id WHERE i.kind=?)",
            asset_class,
        ),
    ]:
        if value is not None:
            sql += " AND " + condition
            args.append(value)
    if trades_only:
        sql += " AND (a.action IN ('buy','sell') OR (a.action='reverse' AND e.linked_id IN (SELECT event_id FROM broker_actions WHERE action IN ('buy','sell'))))"
    if cursor:
        anchor = fact(db, cursor)
        sql += " AND (e.effective_date,e.id)<(?,?)"
        args.extend((anchor["effective_date"], cursor))
    rows = db.execute(
        sql + " ORDER BY e.effective_date DESC,e.id DESC LIMIT ?", (*args, limit + 1)
    ).fetchall()
    return BrokerPage(
        items=[row_view(db, r, end) for r in rows[:limit]],
        next_cursor=rows[limit - 1]["event_id"] if len(rows) > limit else None,
    )
