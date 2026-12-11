"""Role-to-component bridge for the owner's balance sheet, plus its source journal."""

import hashlib
import json
from collections import Counter, defaultdict
from dataclasses import dataclass
from fractions import Fraction

from .ipo_ledger import codes
from .journal import FinanceError, book_today, decimal_text
from .personal_reads import accounts
from .report_models import BalanceAccount, BalanceComponent, Overview, ReportEvent, SourceLine, window
from .storage import StorageError

COMPONENTS = {
    "banks": ("Bank balances", "Statement cash: available plus owned IPO liens."),
    "wallet": ("Cash balance", "The single shared wallet."),
    "demat_available": ("Demat available funds", "Spendable cash at the two owned brokers."),
    "demat_pending": ("Pending broker proceeds", "Net sale cash awaiting confirmed release."),
    "investments": (
        "Investment cost basis",
        "Remaining weighted-average carrying cost of owned stocks, ETFs and IPO shares.",
    ),
    "fd": ("FD assets", "Carrying principal plus confirmed unpaid interest."),
    "ipo_receivables": (
        "IPO receivables",
        "Actual friend principal outstanding plus agreed, uncollected owner profit.",
    ),
    "ipo_transit": (
        "IPO subscription transit",
        "Owned cash already debited but not yet consumed or refunded.",
    ),
    "transfers": (
        "Other funds in transit",
        "Unconfirmed internal transfers and unmatched investment funding.",
    ),
    "withholding": (
        "Recoverable withholding",
        "Only withholding explicitly recorded as a recoverable asset.",
    ),
    "liabilities": ("Outstanding liabilities", "Confirmed owned allotment consideration still payable."),
}
BRIDGE = {
    "equity": "Opening / adjustment equity",
    "personal_income": "Personal savings",
    "personal_expense": "Personal savings",
    "investment_income": "Broker income less broker fees",
    "investment_expense": "Broker income less broker fees",
    "product_income": "FD and agreed IPO income less tax expense",
    "product_tax": "FD and agreed IPO income less tax expense",
}


@dataclass(frozen=True)
class Ledger:
    group: str
    label: str
    account: str | None = None


def ledger_map(db):
    """Each asset/liability code has exactly one reporting home, including held bank cash."""
    result = {
        "transfer_transit": Ledger("transfers", "Internal transfer clearing"),
        "investment_funding": Ledger("transfers", "Unmatched investment funding"),
        "fd_tax_recoverable": Ledger("withholding", "Recoverable FD withholding"),
    }
    for aid, label, code in db.execute("SELECT id,nickname,ledger_code FROM cash_accounts"):
        result[code] = Ledger(
            "wallet" if aid == 4 else "banks", label if aid == 4 else f"{label} · available", f"cash:{aid}"
        )
    for bid, label, free, pending in db.execute("SELECT id,nickname,free_code,pending_code FROM brokers"):
        result[free] = Ledger("demat_available", label, f"demat:{bid}")
        result[pending] = Ledger("demat_pending", label, f"demat:{bid}")
    for code, bid, broker, symbol, exchange in db.execute(
        "SELECT p.cost_code,b.id,b.nickname,i.symbol,i.exchange FROM positions p JOIN brokers b ON b.id=p.broker_id JOIN instruments i ON i.id=p.instrument_id"
    ):
        result[code] = Ledger("investments", f"{broker} · {symbol} {exchange}".strip(), f"demat:{bid}")
    for name, ref, principal, interest, bank in db.execute(
        "SELECT name,reference,principal_code,interest_code,bank_id FROM fixed_deposits"
    ):
        for code, part in [(principal, "carrying principal"), (interest, "interest receivable")]:
            result[code] = Ledger("fd", f"{name} · {ref} · {part}", f"cash:{bank}")
    for a in db.execute(
        """SELECT a.*,o.name AS issue,f.name AS friend,b.nickname AS bank FROM ipo_applications a JOIN ipo_offers o ON o.id=a.offer_id JOIN cash_accounts b ON b.id=a.bank_id LEFT JOIN ipo_friends f ON f.id=a.friend_id"""
    ):
        for part, code in codes(a).items():
            key = {
                "held": "banks",
                "transit": "ipo_transit",
                "principal": "ipo_receivables",
                "profit": "ipo_receivables",
                "payable": "liabilities",
            }[part]
            owner = a["bank"] if part == "held" else a["friend"] or a["apply_account"]
            result[code] = Ledger(
                key,
                f"{owner} · {a['issue']} #{a['id']} · {part}",
                f"cash:{a['bank_id']}",
            )
    return result


def revision(db):
    # Financial records are immutable. Changes to mutable catalogue labels and zero-opening currency
    # also invalidate a display/cursor; session touches and unrelated authentication do not.
    h = hashlib.sha256()
    for query in (
        "SELECT dataset_id FROM dataset",
        "SELECT coalesce(max(id),0) FROM events WHERE sealed=1",
        "SELECT currency,timezone FROM book_settings",
        "SELECT id,name,bank_name,nickname,active FROM cash_accounts ORDER BY id",
        "SELECT id,nickname,broker_name,bank_id FROM brokers ORDER BY id",
        "SELECT id,name,active FROM categories ORDER BY id",
        "SELECT id,name,active FROM subcategories ORDER BY id",
        "SELECT max(id) FROM instruments",
        "SELECT max(id) FROM ipo_offers",
    ):
        for r in db.execute(query):
            h.update(json.dumps(tuple(r), ensure_ascii=True).encode())
            h.update(b"\n")
    h.update(book_today(db).encode())
    return h.hexdigest()[:24]


def overview(db, as_of=None):
    _, end = window(db, end=as_of)
    currency, s = db.execute("SELECT currency,minor_scale FROM book_settings").fetchone()
    labels = ledger_map(db)
    values = Counter()
    grouped = defaultdict(list)
    bridge = dict.fromkeys(BRIDGE.values(), 0)
    roles = dict(db.execute("SELECT code,role FROM ledger_accounts"))
    for code, n in db.execute(
        "SELECT l.code,l.minor FROM events e JOIN journal_lines l ON l.event_id=e.id WHERE e.sealed=1 AND e.effective_date<=?",
        (end,),
    ):
        values[code] += n
    sums = Counter()
    for code, n in values.items():
        if code in labels:
            meta = labels[code]
            value = -n if meta.group == "liabilities" else n
            sums[meta.group] += value
            grouped[meta.group].append(
                BalanceAccount(code=code, label=meta.label, amount=decimal_text(value, s))
            )
        elif roles[code] in BRIDGE:
            bridge[BRIDGE[roles[code]]] -= n
        else:
            raise StorageError("An unclassified balance prevents reconciliation of the Overview.")
    owed = sums["liabilities"]
    assets = sum(v for k, v in sums.items() if k != "liabilities")
    net = assets - owed
    if net != sum(bridge.values()):
        raise StorageError("Overview does not reconcile to equity and posted results.")

    def f(n):
        return decimal_text(n, s)

    shares = (
        {k: round(Fraction(10000 * sums[k], assets)) for k in COMPONENTS if k != "liabilities"}
        if assets and sum(1 for k, v in sums.items() if k != "liabilities" and v > 0) >= 2
        else {}
    )

    return Overview(
        today=book_today(db),
        as_of=end,
        currency=currency,
        financial_assets=f(assets),
        outstanding_liabilities=f(owed),
        net_worth=f(net),
        components=[
            BalanceComponent(
                key=k,
                label=label,
                definition=note,
                amount=f(sums[k]),
                asset_share_bps=shares.get(k),
                asset_share_percent=decimal_text(shares[k], 2) if k in shares else None,
                accounts=sorted(grouped[k], key=lambda a: (a.label, a.code)),
            )
            for k, (label, note) in COMPONENTS.items()
        ],
        banks=[b for b in accounts(db, end).accounts if b.kind == "bank" and b.opening_date <= end],
        equity_bridge={k: f(v) for k, v in bridge.items()},
        posted_events=db.execute(
            "SELECT count(*) FROM events WHERE sealed=1 AND effective_date<=?", (end,)
        ).fetchone()[0],
    )


def event_detail(db, eid, as_of=None):
    _, end = window(db, end=as_of)
    e = db.execute(
        "SELECT e.*,o.reference FROM events e LEFT JOIN source_occurrences o ON o.id=e.occurrence_id WHERE e.id=? AND e.sealed=1 AND e.effective_date<=?",
        (eid, end),
    ).fetchone()
    if not e:
        raise FinanceError("No such posted event through the selected date.", 404, "not_found")
    refs = set()
    subjects = []
    action = e["kind"]
    labels = ledger_map(db)
    if e["reference"]:
        refs.add(e["reference"])
    b = db.execute(
        "SELECT a.action,a.reference,b.nickname,i.symbol FROM broker_actions a JOIN brokers b ON b.id=a.broker_id LEFT JOIN positions p ON p.id=a.position_id LEFT JOIN instruments i ON i.id=p.instrument_id WHERE event_id=?",
        (eid,),
    ).fetchone()
    if b:
        action = b[0]
        subjects.append(" · ".join(v for v in (b[2], b[3]) if v))
        if b[1]:
            refs.add(b[1])
    fd = db.execute(
        "SELECT f.name,f.reference,a.action,a.reference FROM fd_actions a JOIN fixed_deposits f ON f.id=a.fd_id WHERE a.event_id=?",
        (eid,),
    ).fetchone()
    if fd:
        action = fd[2]
        subjects.append(f"{fd[0]} · {fd[1]}")
        refs.add(fd[3])
    for r in db.execute(
        "SELECT l.action,l.reference,o.name,a.id,a.apply_account FROM ipo_lines l JOIN ipo_applications a ON a.id=l.app_id JOIN ipo_offers o ON o.id=a.offer_id WHERE l.event_id=? ORDER BY a.id",
        (eid,),
    ):
        if not b:
            action = r[0]
        refs.add(r[1])
        subjects.append(f"{r[2]} · application #{r[3]} · {r[4]}")
    rev = db.execute(
        "SELECT id FROM events WHERE linked_id=? AND kind='reversal' AND sealed=1 AND effective_date<=?",
        (eid, end),
    ).fetchone()
    return ReportEvent(
        event_id=eid,
        date=e["effective_date"],
        recorded_at=e["recorded_at"],
        domain=e["domain"],
        action=action,
        currency=e["currency"],
        description=e["description"],
        references=sorted(refs),
        original=e["linked_id"],
        reversed_by=rev[0] if rev else None,
        subjects=subjects,
        lines=[
            SourceLine(
                code=code,
                label=labels[code].label if code in labels else code.replace("_", " "),
                signed_amount=decimal_text(n, e["scale"]),
            )
            for code, n in db.execute(
                "SELECT code,minor FROM journal_lines WHERE event_id=? ORDER BY code", (eid,)
            )
        ],
    )
