"""IPO settlement subledger. External custody never posts a second owner position."""

from copy import deepcopy
from dataclasses import dataclass
from datetime import date
from fractions import Fraction

from .investment_math import bounded, gross_value
from .journal import FinanceError, conflict
from .storage import StorageError

IPO_MIGRATION = "0006_ipo_manager.sql"
APPS = """SELECT a.*,o.name AS ipo_name,o.instrument_id,o.lot_size,o.listing_date AS planned_listing,o.close_date,
 i.quantity_scale AS qs,i.price_scale AS ps,f.name AS friend,b.ledger_code AS bank_code
 FROM ipo_applications a JOIN ipo_offers o ON o.id=a.offer_id JOIN instruments i ON i.id=o.instrument_id
 JOIN cash_accounts b ON b.id=a.bank_id LEFT JOIN ipo_friends f ON f.id=a.friend_id"""
LINES = """SELECT l.*,e.effective_date AS day,e.recorded_at,e.source_id,e.description,e.linked_id,e.domain,e.kind,e.amount_minor,
 e.sealed,e.currency,e.scale,e.occurrence_id FROM ipo_lines l JOIN events e ON e.id=l.event_id"""


def app(db, aid):
    r = db.execute(APPS + " WHERE a.id=?", (aid,)).fetchone()
    if not r:
        raise FinanceError("Application not found.", 404, "not_found")
    return dict(r)


def codes(a):
    prefix = f"ipo:{a['id']}:"
    return {
        k: prefix + k
        for k in (
            ("principal", "profit")
            if a["friend_id"]
            else (("held" if a["rail"] == "lien" else "transit"), "payable")
        )
    }


@dataclass
class Position:
    status: str = "Pending"
    outcome_date: str | None = None
    acquisition: int | None = None
    lots: int = 0
    units: int = 0
    cost: int = 0
    funded: int = 0
    held: int = 0
    payable: int = 0
    refund: int = 0
    advanced: int = 0
    returned: int = 0
    agreed: int = 0
    received: int = 0
    final: bool = False
    listing_date: str | None = None
    listing_price: int | None = None
    sold: int = 0
    basis_out: int = 0
    gain: int = 0
    portfolio_gain: int = 0
    price_units: int = 0
    last_gain: int | None = None
    first_sale: str | None = None


def sale_effect(a, st, q, price, net, day, pooled=0):
    listing = st.listing_date or a["planned_listing"]
    if not listing or day < listing or st.status != "Allotted" or not 0 < q <= st.units - st.sold:
        raise conflict("Sale requires listed, allotted, remaining shares in this application.")
    target = round(Fraction(st.cost * (st.sold + q), st.units))
    gain = net - (target - st.basis_out)
    st.first_sale = st.first_sale or day
    st.sold += q
    st.basis_out = target
    st.gain += gain
    st.last_gain = gain
    st.portfolio_gain += pooled
    st.price_units += q * price
    return gain


def transition(a, before, r, scale):
    st = deepcopy(before)
    k = r["action"]
    n = r["amount"]
    day = r["day"]
    c = codes(a)
    friend = bool(a["friend_id"])
    bank = a["bank_code"]
    lines = {}
    gain = None
    clearing = c.get("held", c.get("transit"))
    source = None
    if k != "owner_sale":
        if date.fromisoformat(day).isoformat() != day:
            raise StorageError("Invalid IPO effective date.")
        allowed = {
            "amount": {"advance", "fund", "pay", "refund", "receipt", "external_sale"},
            "principal": {"receipt"},
            "profit": {"receipt"},
            "lots": {"outcome"},
            "units": {"outcome", "external_sale"},
            "price": {"outcome", "listing", "external_sale"},
            "fees": {"outcome", "external_sale"},
            "pay_later": {"outcome"},
            "final": {"entitle", "receipt"},
        }
        if (
            any(r[field] and k not in kinds for field, kinds in allowed.items())
            or ((r["outcome"] is not None) != (k == "outcome"))
            or (r["entitlement"] is not None and k not in ("entitle", "receipt"))
        ):
            raise FinanceError("Unexpected components on this IPO settlement line.")
    if k == "apply":
        pass
    elif k == "advance":
        if not friend or st.final or not 0 < n <= a["original_value"] - st.advanced:
            raise conflict("Advance must be within the original friend Value.")
        st.advanced += n
        lines = {c["principal"]: n, bank: -n}
        source = a["bank_id"]
    elif k == "fund":
        if st.status != "Pending" or st.final or not 0 < n <= a["ipo_price"] - st.funded:
            raise conflict("Funding exceeds the unapplied amount or the allotment is terminal.")
        if friend and st.held + n > st.advanced - st.returned:
            raise conflict("Record the actual owner advance before the friend uses it.")
        st.funded += n
        st.held += n
        if not friend:
            lines = {clearing: n, bank: -n}
            source = a["bank_id"]
    elif k == "outcome":
        if (
            st.status != "Pending"
            or day < a["application_date"]
            or (r["outcome"] != "Cancelled" and day < a["close_date"])
        ):
            raise conflict("Record one outcome after issue close, or an actual cancellation.")
        status = r["outcome"]
        st.status = status
        st.outcome_date = day
        if status == "Allotted":
            q = r["units"]
            lots = r["lots"]
            px = r["price"]
            cost = bounded(gross_value(q, px, a["qs"], a["ps"], scale) + r["fees"])
            if not (
                0 < lots <= a["applied_lots"]
                and 0 < q <= lots * a["lot_size"] * 10 ** a["qs"]
                and q % 10 ** a["qs"] == 0
                and px > 0
                and 0 < cost <= st.held
            ):
                raise conflict(
                    "Allotment lots, actual whole shares and consideration must fit the confirmed reservation."
                )
            if r["pay_later"] and a["rail"] != "lien":
                raise FinanceError("A pre-debited subscription cannot have an unpaid bank debit.")
            st.lots = lots
            st.units = q
            st.cost = cost
            st.acquisition = r["event_id"]
            if r["pay_later"]:
                st.payable = cost
            else:
                st.held -= cost
            if not friend:
                lines = {
                    f"position:{a['broker_id']}:{a['instrument_id']}": cost,
                    c["payable"] if r["pay_later"] else clearing: -cost,
                }
                if a["rail"] == "lien" and not r["pay_later"]:
                    source = a["bank_id"]
        elif status not in ("Not Allotted", "Cancelled") or any(
            r[x] for x in ("lots", "units", "price", "fees", "pay_later")
        ):
            raise FinanceError("Non-allotment and cancellation have no shares or costs.")
    elif k == "pay":
        if not 0 < n <= st.payable:
            raise conflict("No such unpaid allotment balance.")
        st.payable -= n
        st.held -= n
        if not friend:
            lines = {c["payable"]: n, clearing: -n}
            source = a["bank_id"]
    elif k == "refund":
        if st.status == "Pending" or not 0 < n <= st.held - st.payable:
            raise conflict("Release/refund only the unused confirmed funds after the outcome.")
        st.held -= n
        st.refund += n
        if not friend:
            lines = {bank: n, clearing: -n}
            source = a["bank_id"]
    elif k == "listing":
        if (
            r["price"] <= 0
            or st.listing_date
            or day < a["close_date"]
            or (st.first_sale and day > st.first_sale)
        ):
            raise conflict("Record one listing observation consistent with issue close and actual fills.")
        st.listing_date = day
        st.listing_price = r["price"]
    elif k in ("entitle", "receipt"):
        if not friend:
            raise FinanceError("Receivable settlements require a friend application.")
        target = r["entitlement"]
        p = r["principal"]
        profit = r["profit"]
        if target is not None:
            if st.final and target != st.agreed or target < st.agreed:
                raise conflict(
                    "An entitlement cannot reduce prior confirmed profit; correct the original agreement first."
                )
            delta = target - st.agreed
            st.agreed = target
            lines = {c["profit"]: delta, "ipo_friend_income": -delta}
        if r["final"]:
            if st.held or st.payable:
                raise conflict(
                    "Reconcile confirmed blocks, subscription debits and allotment payments before a final profit agreement."
                )
            st.final = True
        if k == "receipt":
            if (
                min(p, profit) < 0
                or n != p + profit
                or p + profit <= 0
                or p > st.advanced - st.returned
                or profit > st.agreed - st.received
            ):
                raise conflict("Receipt split exceeds the outstanding principal or confirmed profit.")
            st.returned += p
            st.received += profit
            lines[c["principal"]] = -p
            lines[c["profit"]] = lines.get(c["profit"], 0) - profit
            source = r["source_id"]
            lines[f"bank:{source}"] = p + profit
        elif target is None or (target == before.agreed and st.final == before.final):
            raise FinanceError("Enter a changed cumulative entitlement or a final statement.")
    elif k in ("external_sale", "owner_sale"):
        if (k == "external_sale") != friend:
            raise conflict("Wrong custody for this sale.")
        gain = sale_effect(
            a, st, r["units"], r["price"], n - r["fees"] if friend else r["net"], day, r.get("pooled", 0)
        )
    else:
        raise StorageError("Unrecognized IPO action.")
    return st, {code: v for code, v in lines.items() if v}, source, gain


def owner_sales(db, aid, end):
    records = []
    for r in db.execute(
        """SELECT e.id AS event_id,e.effective_date AS day,e.recorded_at,e.description,e.currency,e.scale,
         a.price,a.units AS fill_units,a.reference,s.units,s.net,s.basis,s.acquisition_id,
         rev.id AS undo,rev.effective_date AS undo_day,rev.description AS undo_reason FROM sale_sources s JOIN ipo_lines tag ON tag.event_id=s.acquisition_id
         JOIN broker_actions a ON a.event_id=s.sale_id JOIN events e ON e.id=s.sale_id LEFT JOIN events rev ON rev.kind='reversal' AND rev.linked_id=e.id
         WHERE tag.app_id=? AND tag.action='outcome' AND e.effective_date<=? ORDER BY e.effective_date,e.id""",
        (aid, end),
    ):
        item = dict(r)
        fees = db.execute(
            "SELECT brokerage+stt+gst+stamp+other FROM trade_charges WHERE event_id=?", (r["event_id"],)
        ).fetchone()[0]
        before = sum(
            v[0]
            for v in db.execute(
                "SELECT units FROM sale_sources WHERE sale_id=? AND acquisition_id<?",
                (r["event_id"], r["acquisition_id"]),
            )
        )
        part = round(Fraction(fees * (before + r["units"]), r["fill_units"])) - round(
            Fraction(fees * before, r["fill_units"])
        )
        item.update(
            action="owner_sale",
            amount=r["net"] + part,
            principal=0,
            profit=0,
            entitlement=None,
            final=0,
            fees=part,
            pooled=r["net"] - r["basis"],
            linked_id=r["acquisition_id"],
            reference=r["reference"] or f"broker-{r['event_id']}",
        )
        records.append(item)
        if r["undo"] and r["undo_day"] <= end:
            records.append(
                item
                | dict(
                    action="owner_undo",
                    event_id=r["undo"],
                    day=r["undo_day"],
                    description=r["undo_reason"],
                    linked_id=r["event_id"],
                )
            )
    return records


def replay(db, a, end="9999-12-31"):
    native = [
        dict(r) for r in db.execute(LINES + " WHERE l.app_id=? AND e.effective_date<=?", (a["id"], end))
    ]
    rows = sorted(native + owner_sales(db, a["id"], end), key=lambda r: (r["day"], r["event_id"]))
    st = Position()
    stack = []
    details = {}
    last = 0
    for r in rows:
        eid = r["event_id"]
        k = r["action"]
        if eid <= last or r["day"] < a["application_date"]:
            raise StorageError("IPO activity is out of chronological order.")
        last = eid
        if k in ("reverse", "owner_undo"):
            if not stack or stack[-1][0]["event_id"] != r["linked_id"]:
                raise StorageError("IPO reversal must unwind the latest effective action.")
            orig, st = stack.pop()
            old, src, gain = details[orig["event_id"]]
            details[eid] = ({c: -v for c, v in old.items()}, src, -gain if gain is not None else None)
        else:
            if (k == "apply") != (eid == a["opening_event"]) or (not stack and k != "apply"):
                raise StorageError("IPO application evidence is incomplete.")
            before = st
            st, lines, src, gain = transition(a, st, r, r["scale"])
            stack.append((r, before))
            details[eid] = (lines, src, gain)
    return st, stack, rows, details


def reviewed(db, a, day, revision=None):
    st, stack, rows, details = replay(db, a)
    if not stack or day < rows[-1]["day"]:
        raise conflict("Application is void or the date precedes later activity.")
    if revision is not None and revision != rows[-1]["event_id"]:
        raise conflict("Application changed; review its latest settlement before posting.")
    return st, stack, rows, details


def sale_guard(db, allocations, day, undo=None):
    if not db.execute("SELECT 1 FROM sqlite_schema WHERE name='ipo_lines'").fetchone():
        return
    for acq, q, _, _ in allocations:
        tag = db.execute(
            "SELECT app_id FROM ipo_lines WHERE event_id=? AND action='outcome'", (acq,)
        ).fetchone()
        if tag:
            a = app(db, tag[0])
            st, stack, _, _ = reviewed(db, a, day)
            if undo:
                if stack[-1][0]["event_id"] != undo:
                    raise conflict("Reverse later IPO application activity before this sale.")
            else:
                sale_effect(a, deepcopy(st), q, 0, 0, day)
