"""Dated contract evidence and FD postings share a single writer and command receipt."""

from collections import defaultdict
from copy import deepcopy
from dataclasses import dataclass, field
from datetime import date

from .book import minor_scale
from .fd_math import estimates, outstanding_simple_maturity, projection
from .fd_models import FDActionView, FDCommand, FDDashboard, FDTerms, FDView
from .journal import FinanceError, amount, append_event, book_today, conflict, decimal_text, once
from .personal import _book_day, _occurrence, source
from .personal_models import Receipt
from .storage import StorageError

FD_MIGRATION = "0005_fixed_deposits.sql"
FACTS = """SELECT a.*,e.effective_date,e.recorded_at,e.currency,e.scale,e.source_id,e.amount_minor,e.kind,e.domain,
e.description,e.linked_id,e.occurrence_id,e.sealed FROM fd_actions a JOIN events e ON a.event_id=e.id"""


@dataclass
class State:
    carrying: int = 0
    earned: int = 0
    unpaid: dict = field(default_factory=dict)
    periods: dict = field(default_factory=dict)
    quote: int | None = None
    basis: str | None = None
    settled: int | None = None
    paid_interest: int = 0


def terms_payload(v):
    d = v.model_dump()
    s = minor_scale(v.currency)
    for k in ("principal", "quote", "gross", "cash", "withheld", "new_interest"):
        if d.get(k) is not None:
            d[k] = amount(d[k], s, k)
    if "rate" in d and d["rate"] is not None:
        d["rate"] = amount(d["rate"], 6, "rate")
    if "allocations" in d:
        items = d["allocations"]
        d["allocations"] = {i["accrual_id"]: amount(i["amount"], s, "allocations") for i in items}
        if len(d["allocations"]) != len(items):
            raise FinanceError("Specify an accrual only once.")
    return d


def _step(t, a, prev, eid, cash_code):
    st = deepcopy(prev)
    k = a["action"]
    p = t["principal_code"]
    rec = t["interest_code"]
    day = a["effective_date"]
    gross, cash, tax = a["gross"], a["cash"], a["tax"]
    kind = a["tax_kind"]
    alloc = {}
    lines = {}
    if min(gross, cash, tax) < 0 or (tax == 0) != (kind == "none"):
        raise FinanceError(
            "Enter the actual withholding and its treatment, or explicitly select no withholding."
        )
    if (a["quote"] is None) != (a["quote_basis"] is None) or (
        a["quote"] is not None
        and (
            a["quote"] < 0
            or a["quote_basis"] not in ("gross", "net", "unknown")
            or k not in ("open", "quote")
        )
    ):
        raise FinanceError("Quotes require a nonnegative amount and its gross/net basis.")
    if st.settled is not None and k not in ("quote", "evidence"):
        raise conflict("The deposit has already been settled.")
    if k not in ("mature", "payout", "capitalize", "evidence") and (cash or tax):
        raise FinanceError("This event has no cash or withholding component.")
    fresh = a["new_interest"]
    selected = a.get("allocations", {})
    if (
        fresh < 0
        or (fresh and k not in ("payout", "capitalize"))
        or (selected and k not in ("mature", "payout", "capitalize"))
    ):
        raise FinanceError("Unexpected interest or allocation components.")
    if k not in ("accrue", "mature", "payout", "capitalize") and gross:
        raise FinanceError("Unexpected interest component.")
    if k != "accrue" and (a["period_start"] or a["period_end"]):
        raise FinanceError("Interest periods belong to confirmed accruals.")
    if k == "open":
        st.carrying = t["principal"]
        lines = {p: st.carrying, cash_code: -st.carrying}
    elif k == "quote":
        if a["quote"] is None:
            raise FinanceError("Enter the actual quoted amount and basis.")
    elif k == "evidence":
        if not cash or tax or day < t["maturity_date"]:
            raise FinanceError(
                "Record a net-only maturity receipt on or after maturity; no financial posting is made."
            )
    elif k == "accrue":
        lo, hi = a["period_start"], a["period_end"]
        if not (gross > 0 and lo and hi and t["start_date"] <= lo < hi <= min(day, t["maturity_date"])):
            raise FinanceError("Enter a positive confirmed accrual for a completed contract period.")
        if date.fromisoformat(lo).isoformat() != lo or date.fromisoformat(hi).isoformat() != hi:
            raise FinanceError("Invalid accrual period date.")
        if any(lo < end and start < hi for start, end, _ in st.periods.values()):
            raise conflict("That period overlaps a confirmed accrual.")
        st.periods[eid] = (lo, hi, gross)
        st.unpaid[eid] = gross
        st.earned += gross
        lines = {rec: gross, "fd_interest": -gross}
    elif k in ("payout", "capitalize", "mature"):
        due = sum(st.unpaid.values())
        clear = due if k == "mature" else gross - fresh
        if tax > (gross + due if k == "mature" else gross):
            raise FinanceError("Withholding cannot exceed the interest being settled.")
        if k != "mature" and (gross <= 0 or clear < 0 or clear > due):
            raise conflict("Settlement exceeds the confirmed interest components.")
        if selected and (
            sum(selected.values()) != clear
            or any(not 0 < v <= st.unpaid.get(key, 0) for key, v in selected.items())
        ):
            raise conflict("Accrual allocations must reconcile to the verified settlement.")
        if not selected and 0 < clear < due and sum(v > 0 for v in st.unpaid.values()) > 1:
            raise FinanceError("Identify the accruals cleared by this partial settlement.")
        for key in list(st.unpaid):
            n = selected.get(key, 0) if selected else min(clear, st.unpaid[key])
            clear -= n
            st.unpaid[key] -= n
            if n:
                alloc[key] = n
        if k == "capitalize":
            if t["interest_type"] != "compound" or t["treatment"] != "reinvest":
                raise FinanceError("Capitalization requires a reinvesting compound contract.")
            if cash:
                raise FinanceError("Capitalized interest is not a bank cash receipt.")
            st.carrying += gross - tax
            lines = {p: gross - tax, rec: -sum(alloc.values()), "fd_interest": -fresh}
            st.earned += fresh
            if tax:
                lines["fd_tax_recoverable" if kind == "recoverable" else "fd_tax_expense"] = tax
        else:
            expected = gross if k == "payout" else st.carrying + due + gross
            if cash + tax != expected:
                raise FinanceError(
                    "Net cash plus explicit withholding must reconcile to the gross components."
                )
            lines = {cash_code: cash, rec: -sum(alloc.values())}
            if k == "payout":
                if t["treatment"] not in ("periodic_payout", "unknown") and day < t["maturity_date"]:
                    raise conflict("This contract does not pay interim cash coupons.")
                st.paid_interest += gross
                st.earned += fresh
                lines["fd_interest"] = -fresh
            if tax:
                lines["fd_tax_recoverable" if kind == "recoverable" else "fd_tax_expense"] = tax
            if k == "mature":
                if day < t["maturity_date"]:
                    raise conflict("Redemption is only available on or after maturity.")
                lines.update({p: -st.carrying, "fd_interest": -gross})
                st.carrying = 0
                st.earned += gross
                st.settled = cash
    else:
        raise FinanceError("Unknown FD operation.")
    if a["quote"] is not None:
        st.quote = a["quote"]
        st.basis = a["quote_basis"]
    return st, {code: v for code, v in lines.items() if v}, alloc


def _facts(db, fd, end=None):
    return [
        dict(r)
        for r in db.execute(
            FACTS
            + " WHERE fd_id=?"
            + (" AND e.effective_date<=?" if end else "")
            + " ORDER BY e.effective_date,e.id",
            (fd, end) if end else (fd,),
        )
    ]


def _replay(db, t, rows, verify=False):
    bank = db.execute("SELECT ledger_code FROM cash_accounts WHERE id=?", (t["bank_id"],)).fetchone()[0]
    st = State()
    stack = []
    last = 0
    history = {}
    for a in rows:
        eid = a["event_id"]
        k = a["action"]
        memo = k in ("quote", "evidence")
        day = a["effective_date"]
        if date.fromisoformat(day).isoformat() != day or (not memo and eid <= last) or day < t["start_date"]:
            raise StorageError("FD chronology is inconsistent.")
        if not memo:
            last = eid
        a["allocations"] = dict(
            db.execute("SELECT accrual_id,minor FROM fd_allocations WHERE event_id=?", (eid,))
        )
        if k == "reverse":
            if not stack or stack[-1][0]["event_id"] != a["linked_id"]:
                raise StorageError("Invalid FD reversal sequence.")
            quote, basis = st.quote, st.basis
            orig, st = stack.pop()
            st.quote, st.basis = quote, basis
            lines = {c: -n for c, n in history[orig["event_id"]].items()}
            alloc = {}
            if (
                a["amount_minor"] != -orig["amount_minor"]
                or a["source_id"] != orig["source_id"]
                or a["occurrence_id"] != orig["occurrence_id"]
                or not a["description"].strip()
                or any(a[x] for x in ("gross", "new_interest", "cash", "tax"))
                or any(a[x] is not None for x in ("quote", "quote_basis", "period_start", "period_end"))
            ):
                raise StorageError("Invalid FD reversal dimensions.")
        else:
            if (k == "open") != (eid == t["opening_event"]) or (not stack and k != "open"):
                raise StorageError("Invalid FD opening.")
            if k == "open" and (day != t["start_date"] or a["reference"] != t["reference"]):
                raise StorageError("FD opening does not match contract.")
            before = st
            st, lines, alloc = _step(t, a, st, eid, bank)
            if not memo:
                stack.append((a, before))
        history[eid] = lines
        if verify:
            actual = dict(db.execute("SELECT code,minor FROM journal_lines WHERE event_id=?", (eid,)))
            if k != "reverse" and (
                a["amount_minor"] != _header_amount(k, t, a) or a["linked_id"] is not None
            ):
                raise StorageError("FD journal amount/link differs from statement.")
            denom = db.execute("SELECT currency,minor_scale FROM book_settings").fetchone()
            if (a["currency"], a["scale"]) != tuple(denom) or a["kind"] != (
                "reversal" if k == "reverse" else "product"
            ):
                raise StorageError("FD header denomination or kind differs.")
            if (
                k != "reverse"
                and bank in lines
                and not db.execute(
                    "SELECT 1 FROM source_occurrences WHERE id=? AND source_id=? AND reference=?",
                    (a["occurrence_id"], t["bank_id"], a["reference"]),
                ).fetchone()
            ):
                raise StorageError("FD bank reference differs.")
            if (
                actual != lines
                or dict(db.execute("SELECT accrual_id,minor FROM fd_allocations WHERE event_id=?", (eid,)))
                != alloc
                or a["domain"] != "fd"
                or not a["sealed"]
                or a["source_id"] != (t["bank_id"] if bank in lines else None)
            ):
                raise StorageError(f"FD event #{eid} does not reconcile.")
            if not db.execute("SELECT 1 FROM command_receipts WHERE event_id=?", (eid,)).fetchone():
                raise StorageError("Missing FD receipt.")
    return st, stack, history


def _header_amount(k, t, a):
    return (
        t["principal"]
        if k == "open"
        else a["cash"]
        if k in ("payout", "mature")
        else a["gross"]
        if k in ("accrue", "capitalize")
        else 0
    )


def _record(db, t, a, st, key_currency, *, contract=False, original=None, original_lines=None):
    bank_code = source(db, t["bank_id"], a["effective_date"], active=contract)
    if original:
        lines = {c: -v for c, v in original_lines.items()}
        alloc = {}
        n = -original["amount_minor"]
        occ = original["occurrence_id"]
    else:
        _, lines, alloc = _step(t, a, st, -1, bank_code)
        n = _header_amount(a["action"], t, a)
        occ = (
            _occurrence(db, t["bank_id"], a["reference"], a["effective_date"]) if bank_code in lines else None
        )

    def details(eid):
        if contract:
            fields = {**t, "opening_event": eid}
            db.execute(
                f"INSERT INTO fixed_deposits({','.join(fields)}) VALUES({','.join('?' for _ in fields)})",
                tuple(fields.values()),
            )
        cols = (
            "action",
            "gross",
            "new_interest",
            "cash",
            "tax",
            "tax_kind",
            "quote",
            "quote_basis",
            "period_start",
            "period_end",
            "reference",
        )
        db.execute(
            f"INSERT INTO fd_actions(event_id,fd_id,{','.join(cols)}) VALUES({','.join('?' for _ in range(len(cols) + 2))})",
            (eid, t["id"], *(a[k] for k in cols)),
        )
        db.executemany("INSERT INTO fd_allocations VALUES(?,?,?)", [(eid, k, v) for k, v in alloc.items()])

    bank = t["bank_id"] if bank_code in lines else None
    return append_event(
        db,
        dict(
            domain="fd",
            kind="reversal" if original else "product",
            effective_date=a["effective_date"],
            currency=key_currency,
            scale=minor_scale(key_currency),
            source_id=bank,
            report_source_id=bank,
            amount_minor=n,
            linked_id=original["event_id"] if original else None,
            occurrence_id=occ,
            description=a["description"],
        ),
        lines,
        details=details,
    )


def open_fd(db, data: FDTerms, key):
    raw = terms_payload(data)

    def apply():
        _book_day(db, data.currency, data.start_date)
        source(db, data.bank_id, data.start_date)
        if raw["principal"] <= 0:
            raise FinanceError("FD principal must be positive.")
        if db.execute(
            "SELECT 1 FROM fixed_deposits f WHERE bank_id=? AND reference=? AND NOT EXISTS(SELECT 1 FROM events r WHERE r.linked_id=f.opening_event AND r.kind='reversal' AND r.effective_date<=?)",
            (data.bank_id, data.reference, data.start_date),
        ).fetchone():
            raise conflict("This FD reference already exists at the linked bank.")
        fid = db.execute("SELECT coalesce(max(id),0)+1 FROM fixed_deposits").fetchone()[0]
        t = {k: v for k, v in raw.items() if k not in ("currency", "quote", "quote_basis")}
        t.update(
            id=fid, principal_code=f"fd:{fid}:principal", interest_code=f"fd:{fid}:interest", calc_version=1
        )
        t["original_estimate"] = estimates(t, data.start_date)[2]
        db.executemany(
            "INSERT INTO ledger_accounts VALUES(?,'product_asset')",
            [(t["principal_code"],), (t["interest_code"],)],
        )
        a = dict(
            action="open",
            gross=0,
            new_interest=0,
            cash=0,
            tax=0,
            tax_kind="none",
            quote=raw["quote"],
            quote_basis=data.quote_basis,
            period_start=None,
            period_end=None,
            reference=data.reference,
            effective_date=data.start_date,
            description=data.description or data.name,
        )
        return _record(db, t, a, State(), data.currency, contract=True)

    return Receipt(event_id=once(db, key, {"fd_open": raw}, apply))


def post_fd(db, fid, data: FDCommand, key):
    raw = terms_payload(data)

    def apply():
        _book_day(db, data.currency, data.date)
        r = db.execute("SELECT * FROM fixed_deposits WHERE id=?", (fid,)).fetchone()
        if not r:
            raise FinanceError("FD not found.", 404, "not_found")
        t = dict(r)
        rows = _facts(db, fid)
        st, stack, hist = _replay(db, t, rows)
        if data.expected_last_event is not None and data.expected_last_event != max(
            r["event_id"] for r in rows
        ):
            raise conflict("FD activity changed. Review the latest statement before submitting.")
        floor = (
            t["start_date"]
            if data.action in ("quote", "evidence")
            else max(r["effective_date"] for r in rows if r["action"] not in ("quote", "evidence"))
        )
        if not stack or data.date < floor:
            raise conflict("Choose an active contract and a date on or after its latest monetary event.")
        a = {**raw, "tax": raw["withheld"], "effective_date": data.date}
        orig = None
        if data.action == "reverse":
            orig = stack[-1][0]
            if (
                data.linked_id != orig["event_id"]
                or not data.description
                or any(raw[k] for k in ("gross", "new_interest", "cash", "withheld", "allocations"))
                or any(raw[k] is not None for k in ("quote", "period_start", "period_end", "quote_basis"))
                or data.tax_kind != "none"
            ):
                raise conflict("Reverse only the latest effective event with a reason and no new amounts.")
            if orig["action"] == "open" and data.date < max(r["effective_date"] for r in rows):
                raise conflict("Void the opening no earlier than its last observation.")
        elif data.linked_id or any(
            row["reference"].casefold() == data.reference.casefold()
            for row in rows
            if row["action"] != "reverse" and not any(x["linked_id"] == row["event_id"] for x in rows)
        ):
            raise conflict("Reference already used or unexpected reversal target.")
        return _record(
            db,
            t,
            a,
            st,
            data.currency,
            original=orig,
            original_lines=hist[orig["event_id"]] if orig else None,
        )

    return Receipt(event_id=once(db, key, {"fd": fid, "command": raw}, apply))


def fd_dashboard(db, as_of=None):
    today = book_today(db)
    end = as_of or today
    currency, scale = db.execute("SELECT currency,minor_scale FROM book_settings").fetchone()
    out = []
    by_bank = defaultdict(int)

    def f(n):
        return decimal_text(n, scale) if n is not None else None

    principal = carrying = earned = est = accrued = unknown = unknown_accrual = 0
    upcoming = []
    for row in db.execute(
        "SELECT * FROM fixed_deposits WHERE start_date<=? ORDER BY maturity_date,id", (end,)
    ):
        t = dict(row)
        rows = _facts(db, t["id"], end)
        st, stack, lines = _replay(db, t, rows)
        projected, upto, maturity, scheduled_paid = projection(t, end)
        d = (date.fromisoformat(t["maturity_date"]) - date.fromisoformat(end)).days
        if st.settled is None and t["interest_type"] == "simple":
            maturity = outstanding_simple_maturity(
                t, end, maturity, scheduled_paid, st.periods, st.unpaid, st.paid_interest
            )
        status = (
            "Voided" if not stack else "Settled" if st.settled is not None else "Due" if d <= 0 else "Active"
        )
        earned += st.earned
        if status in ("Due", "Active"):
            principal += t["principal"]
            carrying += st.carrying
            by_bank[t["bank"]] += st.carrying
            est += maturity or 0
            accrued += upto or 0
            unknown += maturity is None
            unknown_accrual += upto is None
            if d <= 90:
                upcoming.append(t["id"])
        opening = rows[0]
        terms = FDTerms(
            **{k: t[k] for k in FDTerms.model_fields if k in t and k not in ("principal", "rate")},
            currency=currency,
            principal=f(t["principal"]),
            rate=decimal_text(t["rate"], 6) if t["rate"] is not None else None,
            quote=f(opening["quote"]),
            quote_basis=opening["quote_basis"],
        )
        indexed = {a["event_id"]: a for a in rows}
        history = []
        for a in rows:
            b = indexed[a["linked_id"]] if a["action"] == "reverse" else a
            sign = -1 if a["action"] == "reverse" else 1
            history.append(
                FDActionView(
                    event_id=a["event_id"],
                    date=a["effective_date"],
                    action=a["action"],
                    reference=a["reference"],
                    description=a["description"],
                    gross=f(sign * b["gross"]),
                    new_interest=f(sign * b["new_interest"]),
                    cash=f(sign * b["cash"]),
                    withheld=f(sign * b["tax"]),
                    tax_kind=b["tax_kind"],
                    period_start=b["period_start"],
                    period_end=b["period_end"],
                    quote=f(a["quote"]),
                    quote_basis=a["quote_basis"],
                    linked_id=a["linked_id"],
                    lines={k: f(v) for k, v in lines[a["event_id"]].items()},
                    allocations={str(k): f(sign * v) for k, v in b["allocations"].items()},
                    can_reverse=bool(stack and a["event_id"] == stack[-1][0]["event_id"]),
                )
            )
        out.append(
            FDView(
                id=t["id"],
                terms=terms,
                status=status,
                revision=max(indexed),
                open_accruals={str(k): f(v) for k, v in st.unpaid.items() if v},
                days_remaining=max(0, d),
                carrying_principal=f(st.carrying),
                earned=f(st.earned),
                unpaid_interest=f(sum(st.unpaid.values())),
                estimated_interest=f(projected),
                estimated_accrued=f(upto),
                estimated_maturity=f(maturity),
                original_estimate=f(t["original_estimate"]),
                quoted_maturity=f(st.quote),
                quote_basis=st.basis,
                actual_maturity=f(st.settled),
                history=history,
            )
        )
    return FDDashboard(
        currency=currency,
        today=today,
        as_of=end,
        deposits=out,
        total_principal=f(principal),
        carrying_principal=f(carrying),
        estimated_maturity=None if unknown else f(est),
        unknown_estimates=unknown,
        earned=f(earned),
        estimated_accrued=None if unknown_accrual else f(accrued),
        bank_distribution={k: f(v) for k, v in by_bank.items()},
        upcoming=upcoming,
    )


def check_fd(db):
    import sqlite3

    old = db.row_factory
    db.row_factory = sqlite3.Row
    try:
        if db.execute(
            "SELECT 1 FROM events e WHERE (e.domain='fd')<>EXISTS(SELECT 1 FROM fd_actions a WHERE a.event_id=e.id)"
        ).fetchone():
            raise StorageError("FD facts and journal headers disagree.")
        for raw_terms in db.execute("SELECT * FROM fixed_deposits"):
            t = dict(raw_terms)
            rows = _facts(db, t["id"])
            if not rows:
                raise StorageError("Missing FD history.")
            s = rows[0]["scale"]
            FDTerms.model_validate(
                {
                    **{k: t[k] for k in FDTerms.model_fields if k in t},
                    "currency": rows[0]["currency"],
                    "principal": decimal_text(t["principal"], s),
                    "rate": decimal_text(t["rate"], 6) if t["rate"] is not None else None,
                }
            )
            if (
                not rows
                or rows[0]["event_id"] != t["opening_event"]
                or estimates(t, t["start_date"])[2] != t["original_estimate"]
                or (t["principal_code"], t["interest_code"])
                != (f"fd:{t['id']}:principal", f"fd:{t['id']}:interest")
            ):
                raise StorageError("FD contract does not reconcile.")
            _replay(db, t, rows, True)
    except (ValueError, OverflowError) as exc:
        raise StorageError("Stored FD contract or date is invalid.") from exc
    finally:
        db.row_factory = old
