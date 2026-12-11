"""Financial read models. All queries for one response share the caller's read snapshot."""

from calendar import monthrange
from collections import defaultdict
from datetime import date

from .journal import FinanceError, book_today, decimal_text
from .personal import children, is_broker_event, original
from .personal_models import (
    AccountBook,
    AccountFlow,
    AccountView,
    Bucket,
    CategoryItem,
    CategoryView,
    EventDetail,
    JournalLine,
    MonthFlow,
    PersonalDashboard,
    SpendPage,
    SpendRow,
)


def categories(db):
    subs = defaultdict(list)
    for r in db.execute("SELECT * FROM subcategories ORDER BY name COLLATE NOCASE,id"):
        subs[r["category_id"]].append(CategoryItem(id=r["id"], name=r["name"], active=bool(r["active"])))
    return [
        CategoryView(id=r["id"], name=r["name"], active=bool(r["active"]), subcategories=subs[r["id"]])
        for r in db.execute("SELECT * FROM categories ORDER BY name COLLATE NOCASE,id")
    ]


def _bank_map(db):
    if db.execute("SELECT 1 FROM sqlite_schema WHERE name='bank_components'").fetchone():
        return "(SELECT bank_id AS id,code AS ledger_code FROM bank_components)"
    return "cash_accounts"


def accounts(db, as_of=None):
    today = book_today(db)
    end = as_of or today
    currency, scale = db.execute("SELECT currency,minor_scale FROM book_settings").fetchone()
    balances = defaultdict(int)
    for code, n in db.execute(
        """SELECT j.code,j.minor FROM journal_lines j JOIN events e ON e.id=j.event_id
        JOIN ledger_accounts a ON a.code=j.code WHERE e.sealed=1 AND e.effective_date<=? AND a.role IN ('cash','clearing')""",
        (end,),
    ):
        balances[code] += n
    rows = db.execute(
        "SELECT a.*,e.amount_minor AS opening FROM cash_accounts a JOIN events e "
        "ON e.source_id=a.id AND e.kind='opening' AND e.sealed=1 AND e.effective_date<=? ORDER BY a.id",
        (end,),
    )
    held = defaultdict(int)
    for bank, n in db.execute(
        f"""SELECT s.id,j.minor FROM {_bank_map(db)} s JOIN cash_accounts a ON a.id=s.id JOIN journal_lines j ON j.code=s.ledger_code JOIN events e ON e.id=j.event_id WHERE e.sealed=1 AND s.ledger_code<>a.ledger_code AND e.effective_date<=?""",
        (end,),
    ):
        held[bank] += n
    return AccountBook(
        today=today,
        as_of=end,
        currency=currency,
        accounts=[
            AccountView(
                id=r["id"],
                kind="wallet" if r["id"] == 4 else "bank",
                name=r["name"],
                nickname=r["nickname"],
                bank_name=r["bank_name"],
                active=bool(r["active"]),
                opening_date=r["opening_date"],
                opening_balance=decimal_text(r["opening"], scale),
                balance=decimal_text(balances[r["ledger_code"]] + held[r["id"]], scale),
                available=decimal_text(balances[r["ledger_code"]], scale),
                blocked=decimal_text(held[r["id"]], scale),
            )
            for r in rows
        ],
        transfer_in_transit=decimal_text(balances["transfer_transit"], scale),
        investment_funding=decimal_text(balances["investment_funding"], scale),
    )


_ROWS = """SELECT e.*,s.nickname AS account,d.nickname AS destination,o.reference,
    rev.id AS reversed_by,p.kind AS parent_kind FROM events e JOIN cash_accounts s ON s.id=e.source_id
    LEFT JOIN cash_accounts d ON d.id=e.destination_id LEFT JOIN source_occurrences o ON o.id=e.occurrence_id
    LEFT JOIN events p ON p.id=e.linked_id LEFT JOIN events rev ON rev.linked_id=e.id AND rev.kind='reversal'
    WHERE e.sealed=1"""


def spend_row(db, r):
    day = date.fromisoformat(r["effective_date"])
    broker = (
        db.execute(
            "SELECT b.nickname,a.action FROM broker_actions a JOIN brokers b ON b.id=a.broker_id WHERE a.event_id=?",
            (r["id"],),
        ).fetchone()
        if is_broker_event(r)
        else None
    )
    kind = r["parent_kind"] if r["kind"] == "reversal" else r["kind"]
    return SpendRow(
        id=r["id"],
        date=day.isoformat(),
        day=day.strftime("%A"),
        month=day.strftime("%B"),
        year=day.year,
        kind=r["kind"],
        transaction_type={
            "income": "Income",
            "expense": "Expense",
            "refund": "Expense",
            "transfer": "Transfer",
            "investment": "Investment",
            "broker": "Transfer",
            "product": "Investment",
        }.get(kind, "Other"),
        category=r["category_label"],
        subcategory=r["subcategory_label"],
        mode=r["mode"],
        source_id=r["source_id"],
        account=r["account"],
        destination_id=r["destination_id"],
        destination=r["destination"],
        amount=decimal_text(r["amount_minor"] * (-1 if kind == "refund" else 1), r["scale"]),
        fee=decimal_text(
            (0 if broker and r["category_label"] != "Bank fees" else r["fee_minor"])
            * (-1 if r["kind"] == "reversal" else 1),
            r["scale"],
        ),
        currency=r["currency"],
        description=r["description"],
        reference=r["reference"],
        linked_id=r["linked_id"],
        reversed_by=r["reversed_by"],
        delayed=bool(r["delayed"]),
        broker_account=broker[0] if broker else None,
        broker_action=broker[1] if broker else None,
    )


def daily_spend(db, *, start=None, end=None, source_id=None, cursor=None, limit=50):
    if start and end and start > end:
        raise FinanceError("Start date must not be after end date.")
    where, params = [], []
    if start:
        where.append("e.effective_date>=?")
        params.append(start)
    if end:
        where.append("e.effective_date<=?")
        params.append(end)
    if source_id:
        where.append(f"""(EXISTS (SELECT 1 FROM journal_lines j JOIN {_bank_map(db)} a ON a.ledger_code=j.code
            WHERE j.event_id=e.id AND a.id=?) OR (e.kind='opening' AND e.source_id=?))""")
        params.extend((source_id, source_id))
    if cursor:
        anchor = original(db, cursor)
        where.append("(e.effective_date,e.id)<(?,?)")
        params.extend((anchor["effective_date"], cursor))
    sql = (
        _ROWS
        + "".join(" AND " + condition for condition in where)
        + " ORDER BY e.effective_date DESC,e.id DESC LIMIT ?"
    )
    rows = db.execute(sql, (*params, limit + 1)).fetchall()
    items = [spend_row(db, r) for r in rows[:limit]]
    if source_id and items:
        ids = [r.id for r in items]
        deltas = dict(
            db.execute(
                f"""SELECT l.event_id,sum(l.minor) FROM journal_lines l JOIN {_bank_map(db)} a
            ON a.ledger_code=l.code WHERE a.id=? AND l.event_id IN ({",".join("?" for _ in ids)}) GROUP BY l.event_id""",
                (source_id, *ids),
            )
        )
        for item, r in zip(items, rows, strict=False):
            item.account_change = decimal_text(deltas.get(item.id, 0), r["scale"])
    return SpendPage(items=items, next_cursor=rows[limit - 1]["id"] if len(rows) > limit else None)


def detail(db, event_id):
    r = db.execute(_ROWS + " AND e.id=?", (event_id,)).fetchone()
    if not r:
        raise FinanceError("Transaction not found.", 404, "not_found")
    related = children(db, event_id)
    live = [c for c in related if not c["undone"]]
    remaining = None
    if not r["reversed_by"] and (r["kind"] == "expense" or (r["kind"] == "transfer" and r["delayed"])):
        remaining = decimal_text(r["amount_minor"] - sum(c["amount_minor"] for c in live), r["scale"])
    lines = db.execute(
        "SELECT l.code,coalesce(a.nickname,l.code),l.minor FROM journal_lines l "
        "LEFT JOIN cash_accounts a ON a.ledger_code=l.code WHERE l.event_id=? ORDER BY l.code",
        (event_id,),
    )
    return EventDetail(
        event=spend_row(db, r),
        recorded_at=r["recorded_at"],
        lines=[
            JournalLine(code=code, account=name, signed_amount=decimal_text(n, r["scale"]))
            for code, name, n in lines
        ],
        related=[c["id"] for c in related],
        remaining=remaining,
        can_reverse=dict(r).get("domain", "personal") == "personal"
        and r["kind"] not in ("opening", "reversal")
        and not r["reversed_by"]
        and not live,
    )


def dashboard(db, start=None, end=None, *, source_id=None, category_id=None, transaction_type=None):
    book = accounts(db, end)
    end = book.as_of
    start = start or end[:4] + "-01-01"
    if start > end:
        raise FinanceError("Start date must not be after end date.")
    scale = db.execute("SELECT minor_scale FROM book_settings").fetchone()[0]
    months = defaultdict(lambda: [0, 0])
    days = defaultdict(int)
    cats = defaultdict(int)
    modes = defaultdict(int)
    activity = {a.id: [0, 0, 0, 0] for a in book.accounts}
    income = expense = 0
    # Grain is one journal line. No joins to collections (refunds, receipts, or other legs).
    where = ""
    params = [start, end]
    if category_id is not None:
        where += " AND e.category_id=?"
        params.append(category_id)
    if transaction_type:
        has_domains = db.execute("SELECT 1 FROM sqlite_schema WHERE name='broker_actions'").fetchone()
        if transaction_type == "bank_fee":
            where += (
                " AND e.domain='broker' AND EXISTS(SELECT 1 FROM journal_lines f WHERE f.event_id=e.id AND f.code='expense')"
                if has_domains
                else " AND 0"
            )
        elif transaction_type == "reversal":
            where += " AND e.kind='reversal'"
        elif transaction_type in (
            "income",
            "expense",
            "transfer",
            "investment",
            "adjustment",
            "refund",
            "confirmation",
        ):
            where += " AND (CASE WHEN e.kind='reversal' THEN parent.kind ELSE e.kind END)=?"
            params.append(transaction_type)
        else:
            raise FinanceError("Choose a personal transaction type.")
    rows = db.execute(
        f"""SELECT e.id,e.effective_date,e.report_source_id,e.mode,e.category_id,c.name,
        e.category_label,a.role,l.minor,s.id FROM events e JOIN journal_lines l ON l.event_id=e.id
        JOIN ledger_accounts a ON a.code=l.code LEFT JOIN {_bank_map(db)} s ON s.ledger_code=l.code
        LEFT JOIN categories c ON c.id=e.category_id LEFT JOIN events parent ON parent.id=e.linked_id WHERE e.sealed=1 AND e.kind!='opening'
        AND e.effective_date BETWEEN ? AND ?"""
        + where,
        params,
    )
    bank_changes = defaultdict(int)
    for eid, day, report_id, mode, cat_id, name, label, role, n, cash_id in rows:
        if source_id is not None and (cash_id if cash_id is not None else report_id) != source_id:
            continue
        if role == "personal_income":
            income -= n
            months[day[:7]][0] -= n
        elif role == "personal_expense":
            expense += n
            months[day[:7]][1] += n
            days[day] += n
            cats[(cat_id, name or label)] += n
            modes[mode or "Transfer fee"] += n
            activity[report_id][3] += n
        elif cash_id is not None:
            bank_changes[eid, cash_id] += n
    for (_, cash_id), n in bank_changes.items():
        if n:
            activity[cash_id][0 if n > 0 else 1] += abs(n)
            activity[cash_id][2] += 1

    def fmt(n):
        return decimal_text(n, scale)

    peak = max((abs(n) for pair in months.values() for n in pair), default=0) or 1

    def change(m, exp):
        y, num = map(int, m.split("-"))
        prior = f"{y - (num == 1):04d}-{(num - 2) % 12 + 1:02d}"
        if prior not in months or start > prior + "-01" or end < f"{m}-{monthrange(y, num)[1]:02d}":
            return None
        return fmt(exp - months[prior][1])

    def buckets(items):
        return [Bucket(label=k, amount=fmt(v)) for k, v in items]

    return PersonalDashboard(
        start=start,
        end=end,
        income=fmt(income),
        expense=fmt(expense),
        net_savings=fmt(income - expense),
        book=book,
        monthly=[
            MonthFlow(
                month=m,
                income=fmt(i),
                expense=fmt(e),
                savings=fmt(i - e),
                expense_change=change(m, e),
                plot_income=(1 if i >= 0 else -1) * (abs(i) * 1000 // peak),
                plot_expense=(1 if e >= 0 else -1) * (abs(e) * 1000 // peak),
            )
            for m, (i, e) in sorted(months.items())
        ],
        daily=buckets(sorted(days.items())),
        categories=buckets((k[1], v) for k, v in sorted(cats.items(), key=lambda x: (-x[1], x[0][1]))),
        payment_modes=buckets(sorted(modes.items())),
        activity=[
            AccountFlow(
                source_id=a.id,
                account=a.nickname,
                received=fmt(activity[a.id][0]),
                paid=fmt(activity[a.id][1]),
                count=activity[a.id][2],
                expense=fmt(activity[a.id][3]),
            )
            for a in book.accounts
            if source_id is None or a.id == source_id
        ],
    )
