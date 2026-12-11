"""IPO commands: one immutable application, many independent, idempotent settlement facts."""

from collections import defaultdict
from fractions import Fraction

from .book import minor_scale
from .investment_math import bounded, gross_value
from .investment_models import Charges, Sell
from .investment_state import get_one, position_pool
from .investments import _position, _reference, add_instrument
from .investments import post as post_broker
from .ipo_ledger import app, codes, reviewed, transition
from .ipo_models import ApplicationInput, ExternalFill, FriendReceipt, IPOCommand, OfferInput
from .journal import FinanceError, amount, append_event, conflict, once
from .personal import _book_day, _occurrence, source
from .personal_models import Receipt

COLS = (
    "action",
    "amount",
    "principal",
    "profit",
    "entitlement",
    "final",
    "lots",
    "units",
    "price",
    "fees",
    "outcome",
    "pay_later",
    "reference",
)


def line(kind, ref, **kw):
    return (
        dict(
            action=kind,
            amount=0,
            principal=0,
            profit=0,
            entitlement=None,
            final=False,
            lots=0,
            units=0,
            price=0,
            fees=0,
            outcome=None,
            pay_later=False,
            reference=ref,
        )
        | kw
    )


def create_offer(db, v: OfferInput):
    if db.execute("SELECT currency FROM book_settings").fetchone()[0] != v.currency:
        raise conflict("Review the current book currency.")
    iid = v.instrument_id or add_instrument(db, v.instrument)
    ins = get_one(db, "instruments", iid, "Stock")
    if ins["kind"] != "Stock":
        raise FinanceError("An IPO requires a stock instrument.")
    lo, hi = (amount(n, ins["price_scale"], "band") for n in (v.band_low, v.band_high))
    if not 0 < lo <= hi:
        raise FinanceError("Enter an ordered, positive price band per share.")
    if db.execute(
        "SELECT 1 FROM ipo_offers WHERE instrument_id=? AND open_date=?", (iid, v.open_date)
    ).fetchone():
        raise conflict("The issue already exists.")
    return db.execute(
        "INSERT INTO ipo_offers(name,instrument_id,open_date,close_date,allotment_date,listing_date,band_low,band_high,lot_size,currency,issue_details,description) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
        (
            v.name,
            iid,
            v.open_date,
            v.close_date,
            v.allotment_date,
            v.listing_date,
            lo,
            hi,
            v.lot_size,
            v.currency,
            v.issue_details,
            v.description,
        ),
    ).lastrowid


def _post_lines(
    db, currency, day, description, ref, work, *, new_app=None, undo=None, broker_ref=None, batch=None
):
    """work: (application, immutable settlement line, expected signed legs, actual bank source)."""
    total = defaultdict(int)
    bank_ids = set()
    broker = None
    scopes = set()
    for a, r, legs, bank in work:
        for c, n in legs.items():
            total[c] += n
        if bank is not None:
            bank_ids.add(bank)
        if a["friend_id"] and r["action"] in ("fund", "pay", "refund", "external_sale"):
            scopes.add(f"external:{a['custody_id'] if r['action'] == 'external_sale' else a['payment_id']}")
        if not a["friend_id"] and (
            r["action"] == "outcome" and r["outcome"] == "Allotted" or undo and undo["domain"] == "broker"
        ):
            if len(work) != 1:
                raise FinanceError("Post owner allotments individually.")
            pos = _position(db, a["broker_id"], a["instrument_id"])
            pool = position_pool(db, pos["id"], posting_day=day)
            b = get_one(db, "brokers", a["broker_id"], "Broker")
            if day < b["opening_date"]:
                raise conflict("Allotment predates broker opening.")
            if undo:
                pool.undo(undo["event_id"])
                broker = ("reverse", pos["id"], 0, 0, 0, 0)
                broker_ref = db.execute(
                    "SELECT reference FROM broker_actions WHERE event_id=?", (undo["event_id"],)
                ).fetchone()[0]
            else:
                broker_ref = broker_ref or ref
                _reference(db, a["broker_id"], broker_ref, day)
                gross = gross_value(r["units"], r["price"], a["qs"], a["ps"], minor_scale(currency))
                basis = bounded(gross + r["fees"])
                bounded(pool.units + r["units"])
                bounded(pool.basis + basis)
                broker = ("ipo_allotment", pos["id"], r["units"], r["price"], gross, basis)
    if len(bank_ids) > 1:
        raise FinanceError("One statement event must use a single actual bank.")
    for scope in scopes:
        if db.execute(
            "SELECT 1 FROM ipo_occurrences o LEFT JOIN events rev ON rev.linked_id=o.event_id AND rev.kind='reversal' WHERE o.scope=? AND o.ref_key=? AND (rev.id IS NULL OR rev.effective_date>?)",
            (scope, ref.casefold(), day),
        ).fetchone():
            raise conflict("This external statement movement already has an effective booking.")
    bank = next(iter(bank_ids), None)
    occ = undo["occurrence_id"] if undo else _occurrence(db, bank, ref, day) if bank else None

    def details(eid):
        if new_app:
            fields = new_app | dict(opening_event=eid)
            db.execute(
                f"INSERT INTO ipo_applications({','.join(fields)}) VALUES({','.join('?' for _ in fields)})",
                tuple(fields.values()),
            )
        if broker:
            a = work[0][0]
            db.execute(
                "INSERT INTO broker_actions(event_id,broker_id,action,bank_id,position_id,units,price,gross,basis,reference) VALUES(?,?,?,?,?,?,?,?,?,?)",
                (eid, a["broker_id"], broker[0], a["bank_id"], *broker[1:], broker_ref),
            )
        if batch:
            db.execute("INSERT INTO ipo_batches VALUES(?,?,?,?,?,?)", (eid, *batch))
        db.executemany(
            "INSERT INTO ipo_occurrences VALUES(?,?,?)", [(eid, scope, ref.casefold()) for scope in scopes]
        )
        db.executemany(
            f"INSERT INTO ipo_lines(event_id,app_id,{','.join(COLS)}) VALUES({','.join('?' for _ in range(len(COLS) + 2))})",
            [(eid, a["id"], *(r[k] for k in COLS)) for a, r, _, _ in work],
        )

    header_amount = (
        -undo["amount_minor"]
        if undo
        else (
            broker[5]
            if broker
            else abs(total[f"bank:{bank}"])
            if bank and total.get(f"bank:{bank}")
            else sum(total[c] for c in total if total[c] > 0)
        )
    )
    return append_event(
        db,
        dict(
            domain="broker" if broker else "ipo",
            kind="reversal" if undo else "broker" if broker else "product",
            effective_date=day,
            currency=currency,
            scale=minor_scale(currency),
            source_id=bank,
            report_source_id=bank,
            amount_minor=bounded(header_amount),
            linked_id=undo["event_id"] if undo else None,
            occurrence_id=occ,
            description=description,
        ),
        dict(total),
        details=details,
    )


def create_application(db, v: ApplicationInput, key):
    scale = minor_scale(v.currency)
    raw = v.model_dump()
    raw.update(
        ipo_price=amount(v.ipo_price, scale, "ipo_price"),
        value=amount(v.value, scale, "value") if v.value is not None else None,
    )

    def apply():
        day = v.correction_date or v.date
        _book_day(db, v.currency, day)
        offer = get_one(db, "ipo_offers", v.offer_id, "IPO")
        source(db, v.bank_id, v.date)
        bank = get_one(db, "cash_accounts", v.bank_id, "Bank")
        friend = custody_id = payment_id = None
        if (
            offer["currency"] != v.currency
            or not offer["open_date"] <= v.date <= offer["close_date"]
            or raw["ipo_price"] <= 0
        ):
            raise FinanceError(
                "Application must be within the offer dates and its actual total must be positive."
            )
        if raw["value"] is not None and raw["value"] < 0:
            raise FinanceError("Original Value cannot be negative.")
        if v.ownership == "self":
            if not v.broker_id or v.friend or v.external_payment_account or v.apply_account:
                raise FinanceError("Choose an owned applying Demat and actual paying bank.")
            broker = get_one(db, "brokers", v.broker_id, "Broker")
            custody = broker["nickname"]
            payment = bank["nickname"]
            if broker["opening_date"] > v.date:
                raise FinanceError("Application predates the applying broker account.")
        else:
            if v.broker_id or not all((v.friend, v.apply_account, v.external_payment_account, raw["value"])):
                raise FinanceError(
                    "Friend receivables require the applicant, external apply/payment accounts and original rounded Value."
                )
            row = next(
                (
                    r
                    for r in db.execute("SELECT id,name FROM ipo_friends")
                    if r[1].casefold() == v.friend.casefold()
                ),
                None,
            )
            friend = (
                row[0]
                if row
                else db.execute("INSERT INTO ipo_friends(name) VALUES(?)", (v.friend,)).lastrowid
            )
            custody = v.apply_account
            payment = v.external_payment_account

            def account_id(kind, label):
                identity = label.casefold()
                db.execute(
                    "INSERT INTO ipo_external_accounts(friend_id,kind,label,identity_key) VALUES(?,?,?,?) ON CONFLICT DO NOTHING",
                    (friend, kind, label, identity),
                )
                return db.execute(
                    "SELECT id FROM ipo_external_accounts WHERE friend_id=? AND kind=? AND identity_key=?",
                    (friend, kind, identity),
                ).fetchone()[0]

            custody_id = account_id("custody", custody)
            payment_id = account_id("payment", payment)
        prior = db.execute(
            "SELECT a.id,rev.effective_date FROM ipo_applications a LEFT JOIN events rev ON rev.linked_id=a.opening_event AND rev.kind='reversal' WHERE offer_id=? AND friend_id IS ? AND broker_id IS ? AND reference=? ORDER BY a.id DESC LIMIT 1",
            (v.offer_id, friend, v.broker_id, v.reference),
        ).fetchone()
        if prior:
            if (
                v.replaces_id != prior[0]
                or not prior[1]
                or not v.correction_date
                or day < max(prior[1], v.date)
            ):
                raise conflict(
                    "Reverse the prior application, then explicitly link its replacement on the correction date."
                )
        elif v.replaces_id or v.correction_date:
            raise FinanceError(
                "A replacement must identify the prior application of the same issue, applicant and reference."
            )
        aid = db.execute("SELECT coalesce(max(id),0)+1 FROM ipo_applications").fetchone()[0]
        a = dict(
            id=aid,
            offer_id=v.offer_id,
            friend_id=friend,
            broker_id=v.broker_id,
            apply_account=custody,
            payment_account=payment,
            bank_id=v.bank_id,
            rail=v.rail,
            application_date=v.date,
            applied_lots=v.applied_lots,
            ipo_price=raw["ipo_price"],
            original_value=raw["value"],
            reference=v.reference,
            description=v.description,
            replaces_id=v.replaces_id,
            custody_id=custody_id,
            payment_id=payment_id,
        )
        for k, c in codes(a).items():
            db.execute(
                "INSERT INTO ledger_accounts VALUES(?,?)",
                (c, "product_payable" if k == "payable" else "product_asset"),
            )
        return _post_lines(
            db,
            v.currency,
            day,
            v.description or offer["name"],
            v.reference,
            [(a, line("apply", v.reference), {}, None)],
            new_app=a,
        )

    return Receipt(event_id=once(db, key, {"ipo_apply": raw}, apply))


def _existing(db, aid, ref):
    return db.execute(
        "SELECT 1 FROM ipo_lines l JOIN events e ON e.id=l.event_id WHERE l.app_id=? AND l.reference=? AND l.action!='reverse' AND NOT EXISTS(SELECT 1 FROM events r WHERE r.kind='reversal' AND r.linked_id=e.id)",
        (aid, ref),
    ).fetchone()


def _work(a, st, r, day, scale, bank=None):
    _, lines, src, _ = transition(a, st, r | dict(day=day, event_id=-1, source_id=bank), scale)
    return a, r, lines, src


def _reverse(db, a, cmd, day, currency):
    _, stack, _, _ = reviewed(db, a, day, cmd.expected_revision)
    target = stack[-1][0]
    if not cmd.description or cmd.linked_id != target["event_id"]:
        raise conflict("Enter a reason and unwind the latest effective application event first.")
    if target["action"] == "owner_sale":
        raise conflict("Reverse this fill in Demat & Investments to preserve the broker sale links.")
    work = []
    for (aid,) in db.execute("SELECT app_id FROM ipo_lines WHERE event_id=?", (target["event_id"],)):
        other = app(db, aid)
        _, active, _, hist = reviewed(db, other, day)
        if active[-1][0]["event_id"] != target["event_id"]:
            raise conflict("A related application has later dependent activity.")
        legs, src, _ = hist[target["event_id"]]
        work.append((other, line("reverse", cmd.reference), {c: -v for c, v in legs.items()}, src))
    return _post_lines(db, currency, day, cmd.description, cmd.reference, work, undo=target)


def post(db, aid, v: IPOCommand, key):
    a = app(db, aid)
    s = minor_scale(v.currency)
    raw = v.model_dump()
    raw.update(
        amount=amount(v.amount, s, "amount"),
        quantity=amount(v.quantity, a["qs"], "quantity"),
        unit_price=amount(v.unit_price, a["ps"], "unit_price"),
        fees=amount(v.fees, s, "fees"),
        entitlement=amount(v.entitlement, s, "entitlement") if v.entitlement is not None else None,
    )
    if min(raw["amount"], raw["quantity"], raw["unit_price"], raw["fees"], raw["entitlement"] or 0) < 0:
        raise FinanceError("Use nonnegative amounts and quantities.")
    k = v.action
    if v.broker_reference and not (k == "outcome" and v.outcome == "Allotted" and not a["friend_id"]):
        raise FinanceError("A separate broker reference is only for an owned allotment.")
    if (
        (raw["amount"] and k not in ("advance", "fund", "pay", "refund"))
        or (v.outcome is not None) != (k == "outcome")
        or (v.lots and k != "outcome")
        or (raw["quantity"] and k not in ("outcome", "sale"))
        or (raw["unit_price"] and k not in ("listing", "outcome", "sale"))
        or (raw["fees"] and k not in ("outcome", "sale"))
        or ((v.entitlement is not None or v.final) and k != "entitle")
        or (v.payment_timing is not None and not (k == "outcome" and v.outcome == "Allotted"))
        or (v.linked_id is not None and k not in ("reverse", "sale"))
        or (v.sale_timing is not None and (k != "sale" or a["friend_id"]))
    ):
        raise FinanceError("Unexpected components for this IPO action.")
    if k == "sale" and not a["friend_id"]:
        if not v.sale_timing or not v.linked_id:
            raise FinanceError("Choose actual proceeds availability and the allotted acquisition.")
        if not db.execute(
            "SELECT 1 FROM ipo_lines WHERE app_id=? AND event_id=? AND outcome='Allotted'", (aid, v.linked_id)
        ).fetchone():
            raise conflict("That acquisition does not belong to this application.")
        return post_broker(
            db,
            Sell(
                kind="sell",
                broker_id=a["broker_id"],
                instrument_id=a["instrument_id"],
                currency=v.currency,
                date=v.date,
                price=v.unit_price,
                quantity=v.quantity,
                charges=Charges(other=v.fees),
                timing=v.sale_timing,
                sources=[{"acquisition_id": v.linked_id, "quantity": v.quantity}],
                reference=v.reference,
                description=v.description,
            ),
            key,
            precondition=lambda: reviewed(db, a, v.date, v.expected_revision),
            origin={"ipo": aid, "revision": v.expected_revision},
        )

    def apply():
        _book_day(db, v.currency, v.date)
        st, _, _, _ = reviewed(db, a, v.date, v.expected_revision)
        if k == "reverse":
            return _reverse(db, a, v, v.date, v.currency)
        if _existing(db, aid, v.reference):
            raise conflict("This settlement reference is already booked on this application.")
        if k == "outcome" and v.outcome == "Allotted" and not v.payment_timing:
            raise FinanceError("Confirm the allotment payment timing.")
        r = line(
            "external_sale" if k == "sale" else k,
            v.reference,
            amount=raw["amount"],
            principal=0,
            entitlement=raw["entitlement"],
            final=v.final,
            lots=v.lots,
            units=raw["quantity"],
            price=raw["unit_price"],
            fees=raw["fees"],
            outcome=v.outcome,
            pay_later=v.payment_timing == "awaiting_debit",
        )
        if k == "sale":
            if v.linked_id:
                raise FinanceError("External sales are not owned broker fills.")
            return _external(
                db,
                ExternalFill(
                    currency=v.currency,
                    date=v.date,
                    reference=v.reference,
                    unit_price=v.unit_price,
                    quantity=v.quantity,
                    fees=v.fees,
                    description=v.description,
                    allocations=[{"app_id": aid, "quantity": v.quantity}],
                ),
            )
        w = _work(a, st, r, v.date, s)
        if w[3]:
            source(db, w[3], v.date, active=k in ("advance", "fund"))
        return _post_lines(
            db, v.currency, v.date, v.description or k, v.reference, [w], broker_ref=v.broker_reference
        )

    return Receipt(event_id=once(db, key, {"ipo": aid, "action": raw}, apply))


def receipt(db, v: FriendReceipt, key):
    s = minor_scale(v.currency)
    n = amount(v.amount, s, "amount")
    splits = sorted(
        [
            (
                x.app_id,
                amount(x.principal, s, "principal"),
                amount(x.profit, s, "profit"),
                amount(x.entitlement, s, "entitlement") if x.entitlement is not None else None,
                x.final,
                x.expected_revision,
            )
            for x in v.splits
        ],
        key=lambda x: x[0],
    )

    def apply():
        _book_day(db, v.currency, v.date)
        source(db, v.bank_id, v.date)
        friends = set()
        work = []
        if (
            len({x[0] for x in splits}) != len(splits)
            or n <= 0
            or sum(p + g for _, p, g, _, _, _ in splits) != n
        ):
            raise FinanceError("Distinct application splits must exhaust the actual bank receipt.")
        for aid, p, g, ent, final, expected in splits:
            a = app(db, aid)
            friends.add(a["friend_id"])
            st, _, _, _ = reviewed(db, a, v.date, expected)
            if _existing(db, aid, v.reference):
                raise conflict("This receipt is already recorded.")
            work.append(
                _work(
                    a,
                    st,
                    line(
                        "receipt",
                        v.reference,
                        amount=p + g,
                        principal=p,
                        profit=g,
                        entitlement=ent,
                        final=final,
                    ),
                    v.date,
                    s,
                    v.bank_id,
                )
            )
        if len(friends) != 1 or None in friends:
            raise FinanceError("A friend receipt can only settle applications of the same person.")
        return _post_lines(
            db,
            v.currency,
            v.date,
            v.description or "Friend settlement",
            v.reference,
            work,
            batch=(0, 0, 0, 0, n),
        )

    return Receipt(
        event_id=once(
            db,
            key,
            {"ipo_receipt": v.model_dump(exclude={"splits", "amount"}) | {"splits": splits, "amount": n}},
            apply,
        )
    )


def _external(db, v: ExternalFill):
    _book_day(db, v.currency, v.date)
    s = minor_scale(v.currency)
    alloc = sorted(v.allocations, key=lambda x: x.app_id)
    first = app(db, alloc[0].app_id)
    q = amount(v.quantity, first["qs"], "quantity")
    px = amount(v.unit_price, first["ps"], "price")
    fee = amount(v.fees, s, "fees")
    gross = gross_value(q, px, first["qs"], first["ps"], s)
    if q <= 0 or px <= 0 or gross <= 0 or fee < 0 or len({x.app_id for x in alloc}) != len(alloc):
        raise FinanceError("Invalid external sale or repeated application allocation.")
    total = prior_g = prior_f = 0
    work = []
    for part in alloc:
        a = app(db, part.app_id)
        units = amount(part.quantity, a["qs"], "quantity")
        st, _, _, _ = reviewed(db, a, v.date, part.expected_revision)
        if _existing(db, a["id"], v.reference):
            raise conflict("This external statement reference is already recorded.")
        if (
            not a["friend_id"]
            or (a["custody_id"], a["instrument_id"]) != (first["custody_id"], first["instrument_id"])
            or units <= 0
        ):
            raise conflict("Allocate a fill only within the same external custody account and instrument.")
        total += units
        g = round(Fraction(gross * total, q))
        f = round(Fraction(fee * total, q))
        work.append(
            _work(
                a,
                st,
                line(
                    "external_sale", v.reference, units=units, price=px, amount=g - prior_g, fees=f - prior_f
                ),
                v.date,
                s,
            )
        )
        prior_g, prior_f = g, f
    if total != q:
        raise FinanceError("External fill allocations must equal its actual quantity.")
    return _post_lines(
        db,
        v.currency,
        v.date,
        v.description or "External custody sale",
        v.reference,
        work,
        batch=(q, px, gross, fee, 0),
    )


def external_sale(db, v: ExternalFill, key):
    a = app(db, v.allocations[0].app_id)
    raw = v.model_dump(exclude={"allocations"})
    raw.update(
        quantity=amount(v.quantity, a["qs"], "quantity"),
        unit_price=amount(v.unit_price, a["ps"], "price"),
        fees=amount(v.fees, minor_scale(v.currency), "fees"),
        allocations=sorted(
            ((p.app_id, amount(p.quantity, a["qs"], "quantity"), p.expected_revision) for p in v.allocations),
            key=lambda row: row[0],
        ),
    )
    return Receipt(event_id=once(db, key, {"external_fill": raw}, lambda: _external(db, v)))
