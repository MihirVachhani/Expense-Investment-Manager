"""Filtered activity and dated balances. Totals cover the whole selection, never just the page."""

import hashlib
import heapq
import json
from collections import Counter, defaultdict

from .investment_models import CHARGES
from .investment_state import position_pool
from .ipo_ledger import replay
from .journal import FinanceError, book_today, decimal_text
from .report_book import COMPONENTS, ledger_map, revision
from .report_flows import broker_flows, ipo_applications, ipo_flow
from .report_models import Choice, LedgerChoice, ReportMetric, ReportOptions, ReportPage, ReportRecord, window

TYPES = {
    "personal": {
        "income": "Income",
        "expense": "Expense",
        "refund": "Expense refund",
        "transfer": "Transfer",
        "confirmation": "Transfer confirmation",
        "investment": "Investment funding",
        "bank_fee": "Broker funding bank fee",
        "opening": "Opening",
        "adjustment": "Adjustment",
        "reversal": "Reversals only",
    },
    "investments": {
        "buy": "Buy",
        "sell": "Sell",
        "ipo_allotment": "IPO allotment",
        "opening_holding": "Opening holding",
        "opening_cash": "Opening funds",
        "deposit": "Deposit",
        "withdrawal": "Withdrawal",
        "ras": "Running Account Settlement",
        "match": "Funding match",
        "confirmation": "Confirmation",
        "release": "Cash release",
        "adjustment": "Adjustment",
        "reversal": "Reversals only",
    },
    "ipo": {
        "apply": "Application",
        "advance": "Money sent",
        "fund": "Subscription funding",
        "outcome": "Allotment outcome",
        "pay": "Allotment debit",
        "refund": "Release / refund",
        "entitle": "Profit agreement",
        "receipt": "Settlement receipt",
        "listing": "Listing observation",
        "owner_sale": "Owner share sale",
        "external_sale": "External share sale",
        "reversal": "Reversals only",
    },
    "deposits": {
        "open": "FD opening",
        "quote": "Bank quote",
        "evidence": "Net-only evidence",
        "accrue": "Confirmed accrual",
        "payout": "Interest payout",
        "capitalize": "Capitalization",
        "mature": "Maturity",
        "reversal": "Reversals only",
    },
}
DIMS = {
    "personal": {"account", "category_id", "transaction_type"},
    "investments": {"account", "instrument_id", "asset_class", "transaction_type"},
    "positions": {"account", "instrument_id", "asset_class", "position_status"},
    "ipo": {"account", "offer_id", "applicant", "instrument_id", "transaction_type"},
    "deposits": {"account", "transaction_type"},
    "balances": {"component", "ledger_code", "account"},
}
METRICS = {
    "personal": [("income", "Total income"), ("expense", "Net expenses"), ("savings", "Net savings")],
    "investments": [
        ("purchase", "Purchase cost"),
        ("gross", "Gross sale proceeds"),
        ("net", "Net sale proceeds"),
        ("basis", "Released basis"),
        ("realized", "Realized P&L"),
        ("charges", "Trade charges"),
        ("remittance", "Remittance fees"),
    ],
    "positions": [
        ("basis", "Remaining investment basis"),
        ("open", "Open positions"),
        ("partial", "Partially sold positions"),
        ("closed", "Closed positions"),
    ],
    "ipo": [
        ("applied", "Application amount"),
        ("advanced", "Money advanced"),
        ("released", "Liens released"),
        ("cash_refunded", "Cash refunds"),
        ("principal_returned", "Principal returned"),
        ("profit_received", "Profit received"),
        ("agreed", "Agreed profit change"),
        ("deal_profit", "Realized deal P&L"),
        ("portfolio_profit", "Owned pooled P&L"),
        ("principal_due", "Outstanding principal"),
        ("profit_due", "Agreed profit due"),
    ],
    "deposits": [
        ("opened", "Principal opened"),
        ("redeemed", "Carrying principal redeemed"),
        ("interest", "Interest earned"),
        ("cash", "Actual cash receipts"),
        ("tax", "Documented withholding"),
        ("carrying", "Carrying principal"),
        ("unpaid", "Interest receivable"),
    ],
    "balances": [
        ("opening", "Balance before period"),
        ("movement", "Signed period change"),
        ("closing", "Closing balance"),
    ],
}
COLUMNS = {
    "personal": [
        "Date",
        "Transaction",
        "Attributed account",
        "Category",
        "Mode",
        "Posted amount",
        "Income",
        "Net expense",
        "Net savings",
        "Description",
    ],
    "investments": [
        "Date",
        "Broker",
        "Transaction",
        "Instrument",
        "Class",
        "Units",
        "Execution price",
        "Purchase cost",
        "Position basis change",
        "Gross sale",
        "Net sale",
        "Charges",
        "Realized P&L",
    ],
    "positions": [
        "Last movement",
        "Broker",
        "Instrument",
        "Class",
        "Status",
        "Remaining units",
        "Carrying cost",
    ],
    "ipo": [
        "Date",
        "IPO / application",
        "Applicant",
        "Applying account",
        "Movement",
        "Allocated amount",
        "Principal returned",
        "Profit received",
        "Principal due after event",
        "Profit due after event",
        "Deal P&L",
        "Owned pooled P&L",
    ],
    "deposits": [
        "Date",
        "Deposit / reference",
        "Linked bank",
        "Movement",
        "Principal change",
        "Confirmed interest",
        "Cash received",
        "Withholding",
        "Statement reference",
        "Unposted quote / evidence",
    ],
    "balances": ["Date", "Account / component", "Domain", "Transaction", "Signed change", "Description"],
}


def options(db):
    def choices(sql):
        return [Choice(value=str(k), label=name) for k, name in db.execute(sql)]

    ledgers = defaultdict(list)
    for code, meta in sorted(ledger_map(db).items(), key=lambda kv: kv[1].label):
        ledgers[meta.group].append(LedgerChoice(value=code, label=meta.label, account=meta.account))
    return ReportOptions(
        today=book_today(db),
        currency=db.execute("SELECT currency FROM book_settings").fetchone()[0],
        accounts=choices("SELECT 'cash:'||id,nickname FROM cash_accounts ORDER BY id")
        + choices("SELECT 'demat:'||id,nickname FROM brokers ORDER BY id"),
        categories=choices("SELECT id,name FROM categories ORDER BY name"),
        instruments=choices(
            "SELECT id,symbol||' · '||name||' ('||kind||')' FROM instruments ORDER BY symbol,id"
        ),
        offers=choices("SELECT id,name||' · '||open_date FROM ipo_offers ORDER BY open_date DESC,id"),
        applicants=[Choice(value="owner", label="Owner")]
        + choices("SELECT 'friend:'||id,'Friend · '||name FROM ipo_friends ORDER BY name"),
        components=[Choice(value=k, label=v[0]) for k, v in COMPONENTS.items()],
        ledgers=dict(ledgers),
        types=TYPES,
    )


def validate(q):
    for key in set.union(*DIMS.values()) - DIMS[q.section]:
        if getattr(q, key) is not None:
            raise FinanceError(f"The {key} filter does not apply to this report.")
    if q.transaction_type and q.transaction_type not in TYPES.get(q.section, {}):
        raise FinanceError("Unknown transaction type for this report.")
    if q.component and q.component not in COMPONENTS:
        raise FinanceError("Unknown balance component.")
    if q.section == "balances" and q.account and q.component in ("transfers", "withholding"):
        raise FinanceError("This clearing component is book-wide; choose a component ledger instead.")
    if q.account and (
        (q.section in ("investments", "positions") and not q.account.startswith("demat:"))
        or (q.section in ("personal", "deposits") and not q.account.startswith("cash:"))
        or (q.section in ("deposits", "ipo") and q.account == "cash:4")
    ):
        raise FinanceError("Choose an account appropriate to this report.")


class Page:
    def __init__(self, db, q):
        self.db, self.q = db, q
        validate(q)
        self.start, self.end = window(db, q.start, q.end, q.month, q.year)
        self.currency, self.scale = db.execute("SELECT currency,minor_scale FROM book_settings").fetchone()
        self.account_id = int(q.account.split(":")[1]) if q.account else None
        stamp = json.dumps(
            [
                revision(db),
                self.start,
                self.end,
                q.model_dump(exclude={"cursor", "limit", "start", "end", "month", "year"}),
            ],
            sort_keys=True,
        )
        self.stamp = hashlib.sha256(stamp.encode()).hexdigest()[:24]
        self.anchor = None
        self.heap = []
        self.total = self.offset = 0
        self.sums = Counter()
        if q.cursor:
            stamp, day, eid, tie = q.cursor.split(":")
            if stamp != self.stamp:
                raise FinanceError(
                    "Records or filters changed. Return to the first page.", 409, "stale_report"
                )
            self.anchor = (day, int(eid), int(tie))

    def money(self, n):
        return decimal_text(n, self.scale)

    def row(self, day, eid, tie, cells, drill=None):
        k = (day.replace("-", ""), eid, tie)
        self.total += 1
        if self.anchor and k >= self.anchor:
            self.offset += 1
            return
        size = self.q.limit + 1
        if len(self.heap) < size or k > self.heap[0][0]:
            entry = (k, ReportRecord(event_id=eid, cells=cells, drill=drill))
            if len(self.heap) < size:
                heapq.heappush(self.heap, entry)
            else:
                heapq.heapreplace(self.heap, entry)

    def result(self):
        rows = sorted(self.heap, key=lambda v: v[0], reverse=True)
        limit = self.q.limit
        section = self.q.section
        metrics = []
        for k, label in METRICS[section]:
            count = section == "positions" and k != "basis"
            snapshot = section == "positions" or k in (
                "principal_due",
                "profit_due",
                "carrying",
                "unpaid",
                "closing",
                "opening",
            )
            metrics.append(
                ReportMetric(
                    key=k,
                    label=label,
                    value=str(self.sums[k]) if count else self.money(self.sums[k]),
                    unit="count" if count else "money",
                    basis="as_of" if snapshot else "period",
                )
            )
        cursor = ":".join([self.stamp, *map(str, rows[limit - 1][0])]) if len(rows) > limit else None
        return ReportPage(
            section=section,
            today=book_today(self.db),
            start=self.start,
            end=self.end,
            currency=self.currency,
            metrics=metrics,
            columns=COLUMNS[section],
            rows=[r for _, r in rows[:limit]],
            total_rows=self.total,
            offset=self.offset,
            next_cursor=cursor,
        )


def _personal(p):
    sql = """SELECT e.*,s.nickname,c.name AS cat,coalesce(i.minor,0) AS inc,coalesce(x.minor,0) AS spent,
    CASE WHEN e.domain='broker' THEN 'bank_fee' WHEN e.kind='reversal' THEN base.kind ELSE e.kind END AS economic
    FROM events e JOIN cash_accounts s ON s.id=e.report_source_id LEFT JOIN categories c ON c.id=e.category_id LEFT JOIN events base ON base.id=e.linked_id
    LEFT JOIN journal_lines i ON i.event_id=e.id AND i.code='income' LEFT JOIN journal_lines x ON x.event_id=e.id AND x.code='expense'
    WHERE e.sealed=1 AND (e.domain='personal' OR x.code IS NOT NULL) AND e.effective_date<=?"""
    args = [p.end]
    for clause, v in [
        ("e.effective_date>=?", p.start),
        ("e.report_source_id=?", p.account_id),
        ("e.category_id=?", p.q.category_id),
    ]:
        if v is not None:
            sql += " AND " + clause
            args.append(v)
    for r in p.db.execute(sql, args):
        k = r["economic"]
        rev = r["kind"] == "reversal"
        if (
            p.q.transaction_type
            and p.q.transaction_type != k
            and not (rev and p.q.transaction_type == "reversal")
        ):
            continue
        inc, exp = -r["inc"], r["spent"]
        p.sums.update(income=inc, expense=exp, savings=inc - exp)
        p.row(
            r["effective_date"],
            r["id"],
            0,
            [
                r["effective_date"],
                ("Reverse: " if rev else "") + TYPES["personal"][k],
                r["nickname"],
                r["cat"] or r["category_label"] or "—",
                r["mode"] or "—",
                p.money(exp if k == "bank_fee" else r["amount_minor"]),
                p.money(inc),
                p.money(exp),
                p.money(inc - exp),
                r["description"],
            ],
        )


def _investments(p):
    for r in broker_flows(
        p.db, p.start, p.end, p.account_id, p.q.instrument_id, p.q.asset_class, p.q.transaction_type
    ):
        sign = -1 if r["reversed"] else 1
        k = r["action"]
        buy = sign * r["basis"] if k == "buy" else 0
        sale = k == "sell"
        fees = sign * sum(r[c] for c in CHARGES)
        p.sums.update(
            purchase=buy,
            gross=sign * r["gross"] if sale else 0,
            net=sign * r["net"] if sale else 0,
            basis=sign * r["basis"] if sale else 0,
            realized=sign * r["gain"],
            charges=fees,
            remittance=sign * r["fee_minor"],
        )
        p.row(
            r["effective_date"],
            r["id"],
            0,
            [
                r["effective_date"],
                r["nickname"],
                ("Reverse: " if sign < 0 else "") + TYPES["investments"][k],
                r["symbol"] or "—",
                r["asset_class"] or "—",
                decimal_text(sign * r["units"], r["quantity_scale"]) if r["units"] else "—",
                decimal_text(r["price"], r["price_scale"]) if r["price"] else "—",
                p.money(buy) if k == "buy" else "—",
                p.money(sign * r["basis"] * (-1 if sale else 1)) if r["instrument_id"] is not None else "—",
                p.money(sign * r["gross"]) if sale else "—",
                p.money(sign * r["net"]) if sale else "—",
                p.money(fees),
                p.money(sign * r["gain"]) if sale else "—",
            ],
        )


def _positions(p):
    for r in p.db.execute(
        "SELECT p.*,b.nickname,i.kind,i.symbol,i.quantity_scale FROM positions p JOIN brokers b ON b.id=p.broker_id JOIN instruments i ON i.id=p.instrument_id"
    ):
        if (
            (p.account_id and r["broker_id"] != p.account_id)
            or (p.q.instrument_id and r["instrument_id"] != p.q.instrument_id)
            or (p.q.asset_class and r["kind"] != p.q.asset_class)
        ):
            continue
        pool = position_pool(p.db, r["id"], end=p.end)
        if not pool.lots or (p.q.position_status and pool.status != p.q.position_status):
            continue
        count = {"Open": "open", "Partially Sold": "partial", "Closed": "closed"}[pool.status]
        p.sums[count] += 1
        p.sums["basis"] += pool.basis
        day, eid = p.db.execute(
            "SELECT e.effective_date,e.id FROM broker_actions a JOIN events e ON e.id=a.event_id WHERE a.position_id=? AND e.sealed=1 AND e.effective_date<=? ORDER BY e.effective_date DESC,e.id DESC LIMIT 1",
            (r["id"], p.end),
        ).fetchone()
        p.row(
            day,
            eid,
            r["id"],
            [
                day,
                r["nickname"],
                r["symbol"],
                r["kind"],
                pool.status,
                decimal_text(pool.units, r["quantity_scale"]),
                p.money(pool.basis),
            ],
            {
                "section": "investments",
                "account": f"demat:{r['broker_id']}",
                "instrument_id": str(r["instrument_id"]),
                "end": p.end,
            },
        )


def _ipo(p):
    for a in ipo_applications(p.db, p.end, p.q.offer_id, p.q.applicant, p.q.account, p.q.instrument_id):
        st, _, rows, details = replay(p.db, a, p.end)
        p.sums.update(principal_due=st.advanced - st.returned, profit_due=st.agreed - st.received)
        events = {r["event_id"]: r for r in rows}
        principal = profit = 0
        for r in rows:
            legs, _, gain = details[r["event_id"]]
            if a["friend_id"]:
                principal += legs.get(f"ipo:{a['id']}:principal", 0)
                profit += legs.get(f"ipo:{a['id']}:profit", 0)
            if p.start and r["day"] < p.start:
                continue
            rev = r["action"] in ("reverse", "owner_undo")
            orig = events[r["linked_id"]] if rev else r
            k = orig["action"]
            if (
                p.q.transaction_type
                and p.q.transaction_type != k
                and not (rev and p.q.transaction_type == "reversal")
            ):
                continue
            label, n, sign, flows = ipo_flow(a, r, orig, legs, gain, p.scale)
            p.sums.update(flows)
            p.row(
                r["day"],
                r["event_id"],
                a["id"],
                [
                    r["day"],
                    f"{a['ipo_name']} · #{a['id']}",
                    a["friend"] or "Owner",
                    a["apply_account"],
                    ("Reverse: " if rev else "") + label,
                    p.money(sign * n),
                    p.money(flows["principal_returned"]),
                    p.money(flows["profit_received"]),
                    p.money(principal) if a["friend_id"] else "—",
                    p.money(profit) if a["friend_id"] else "—",
                    p.money(gain) if gain is not None else "—",
                    p.money(flows["portfolio_profit"]) if k == "owner_sale" else "—",
                ],
            )


def _deposits(p):
    sql = """SELECT e.id,e.effective_date,e.kind,a.action AS posted,x.action,x.cash,x.tax,x.quote,x.quote_basis,a.reference,f.name,f.reference AS fd_ref,b.nickname,
        coalesce(pr.minor,0) AS carrying,coalesce(receivable.minor,0) AS unpaid,-coalesce(inc.minor,0) AS earned
        FROM fd_actions a JOIN events e ON e.id=a.event_id JOIN fd_actions x ON x.event_id=CASE WHEN a.action='reverse' THEN e.linked_id ELSE e.id END
        JOIN fixed_deposits f ON f.id=a.fd_id JOIN cash_accounts b ON b.id=f.bank_id LEFT JOIN journal_lines pr ON pr.event_id=e.id AND pr.code=f.principal_code
        LEFT JOIN journal_lines receivable ON receivable.event_id=e.id AND receivable.code=f.interest_code LEFT JOIN journal_lines inc ON inc.event_id=e.id AND inc.code='fd_interest'
        WHERE e.sealed=1 AND e.effective_date<=?"""
    args = [p.end]
    if p.account_id:
        sql += " AND f.bank_id=?"
        args.append(p.account_id)
    for r in p.db.execute(sql, args):
        p.sums.update(carrying=r["carrying"], unpaid=r["unpaid"])
        k = r["action"]
        rev = r["posted"] == "reverse"
        day = r["effective_date"]
        if (p.start and day < p.start) or (
            p.q.transaction_type
            and p.q.transaction_type != k
            and not (rev and p.q.transaction_type == "reversal")
        ):
            continue
        sign = -1 if rev else 1
        cash = sign * r["cash"] if k in ("mature", "payout") else 0
        tax = sign * r["tax"]
        p.sums.update(
            opened=r["carrying"] if k == "open" else 0,
            redeemed=-r["carrying"] if k == "mature" else 0,
            interest=r["earned"],
            cash=cash,
            tax=tax,
        )
        p.row(
            day,
            r["id"],
            0,
            [
                day,
                f"{r['name']} · {r['fd_ref']}",
                r["nickname"],
                ("Reverse: " if rev else "") + TYPES["deposits"][k],
                p.money(r["carrying"]),
                p.money(r["earned"]),
                p.money(cash),
                p.money(tax),
                r["reference"],
                f"{p.money(r['quote'])} ({r['quote_basis']})"
                if r["quote"] is not None
                else f"{p.money(r['cash'])} (unreconciled)"
                if k == "evidence"
                else "—",
            ],
        )


def _balances(p):
    group = p.q.component or "banks"
    codes = {
        c: m
        for c, m in ledger_map(p.db).items()
        if m.group == group and (not p.q.account or m.account == p.q.account)
    }
    code = p.q.ledger_code
    if code and code not in codes:
        raise FinanceError("The selected ledger does not belong to this component.")
    ties = {c: i for i, c in enumerate(sorted(codes))}
    sql = """SELECT e.id,e.effective_date,e.domain,e.description,l.code,l.minor,
     coalesce(b.action,f.action,(SELECT action FROM ipo_lines i WHERE i.event_id=e.id LIMIT 1),e.kind) AS kind
     FROM events e JOIN journal_lines l ON l.event_id=e.id LEFT JOIN broker_actions b ON b.event_id=e.id
     LEFT JOIN fd_actions f ON f.event_id=e.id WHERE e.sealed=1 AND e.effective_date<=?"""
    for r in p.db.execute(sql + (" AND l.code=?" if code else ""), (p.end, code) if code else (p.end,)):
        c = r["code"]
        day = r["effective_date"]
        if c not in codes or (code and code != c):
            continue
        n = -r["minor"] if group == "liabilities" else r["minor"]
        p.sums["closing"] += n
        if p.start and day < p.start:
            p.sums["opening"] += n
            continue
        p.sums["movement"] += n
        p.row(
            day, r["id"], ties[c], [day, codes[c].label, r["domain"], r["kind"], p.money(n), r["description"]]
        )


def report(db, q):
    p = Page(db, q)
    {
        "personal": _personal,
        "investments": _investments,
        "positions": _positions,
        "ipo": _ipo,
        "deposits": _deposits,
        "balances": _balances,
    }[q.section](p)
    return p.result()
