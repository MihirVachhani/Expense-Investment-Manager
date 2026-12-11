"""IPO projections and independent reconciliation, including broker fills entered outside IPO Manager."""

import sqlite3
from collections import Counter, defaultdict
from fractions import Fraction

from .investment_math import gross_value
from .ipo_ledger import APPS, codes, replay
from .ipo_models import ApplicationView, IPODashboard, IPOHistory, IssueSummary, OfferView, PersonSummary
from .journal import book_today, decimal_text
from .personal_reads import accounts as bank_accounts
from .report_flows import ipo_applications, ipo_flow
from .storage import StorageError


def offers(db):
    return [
        OfferView(
            **{k: r[k] for k in OfferView.model_fields if k not in ("band_low", "band_high")},
            band_low=decimal_text(r["band_low"], r["ps"]),
            band_high=decimal_text(r["band_high"], r["ps"]),
        )
        for r in db.execute(
            "SELECT o.*,i.symbol,i.price_scale AS ps FROM ipo_offers o JOIN instruments i ON i.id=o.instrument_id ORDER BY o.open_date DESC,o.id DESC"
        )
    ]


def dashboard(db, as_of=None, *, start=None, offer_id=None, applicant=None):
    today = book_today(db)
    end = as_of or today
    currency, scale = db.execute("SELECT currency,minor_scale FROM book_settings").fetchone()
    items = []
    friends = defaultdict(int)
    friend_profits = defaultdict(int)
    issues = Counter()
    counts = Counter()
    totals = Counter(
        {
            k: 0
            for k in (
                "applied",
                "advanced",
                "blocked",
                "owned_blocked",
                "external_blocked",
                "in_transit",
                "refunded",
                "principal_due",
                "profit_due",
                "realized_deal_profit",
                "portfolio_profit",
                "profit_received",
            )
        }
    )

    def f(n):
        return decimal_text(n, scale) if n is not None else None

    grouped = defaultdict(Counter)
    activity = Counter(
        dict.fromkeys(
            (
                "applied",
                "advanced",
                "released",
                "cash_refunded",
                "principal_returned",
                "profit_received",
                "agreed",
                "deal_profit",
                "portfolio_profit",
            ),
            0,
        )
    )
    people = defaultdict(Counter)
    person_names = {}
    for row in ipo_applications(db, end, offer_id, applicant):
        a = dict(row)
        st, stack, rows, detail = replay(db, a, end)
        qs, ps = a["qs"], a["ps"]
        active = bool(stack)
        history = []
        idx = {r["event_id"]: r for r in rows}
        principal_due = profit_due = 0
        accounts = codes(a)

        def units(n):
            return decimal_text(n, qs)

        def price(n):
            return decimal_text(n, ps) if n is not None else None

        for r in rows:
            rev = r["action"] in ("reverse", "owner_undo")
            b = idx[r["linked_id"]] if rev else r
            legs, _, gain = detail[r["event_id"]]
            kind = b["action"]
            effect, n, sign, flows = ipo_flow(a, r, b, legs, gain, scale)
            if not start or r["day"] >= start:
                activity.update(flows)
            components = {}
            if kind in ("apply", "advance", "fund", "refund", "pay") or (kind == "outcome" and n):
                components[effect] = f(sign * n)
            if a["friend_id"]:
                principal_due += legs.get(accounts["principal"], 0)
                profit_due += legs.get(accounts["profit"], 0)
                if b["entitlement"] is not None or b["final"]:
                    components["Confirmed profit agreement (change)"] = f(-legs.get("ipo_friend_income", 0))
                if b["principal"]:
                    components["Principal returned"] = f(sign * b["principal"])
                if b["profit"]:
                    components["Profit received"] = f(sign * b["profit"])
            history.append(
                IPOHistory(
                    event_id=r["event_id"],
                    date=r["day"],
                    action=("Reverse: " if rev else "") + effect,
                    reference=r["reference"],
                    amount=f(sign * n),
                    principal=f(sign * b["principal"]),
                    profit=f(sign * b["profit"]),
                    entitlement=f(b["entitlement"]),
                    final=bool(b["final"]),
                    quantity=units(sign * b["units"]),
                    unit_price=price(b["price"]) if b["price"] else None,
                    fees=f(sign * b["fees"]),
                    deal_profit=f(gain),
                    pooled_profit=f(sign * b["pooled"]) if kind == "owner_sale" else None,
                    description=r["description"],
                    linked_id=r["linked_id"],
                    cash_lines={k: f(v) for k, v in legs.items()},
                    settlement_components=components,
                    principal_due_after=f(principal_due),
                    profit_due_after=f(profit_due),
                )
            )
        principal = st.advanced - st.returned
        profit = st.agreed - st.received
        settled = (bool(a["friend_id"]) or st.status != "Pending") and st.held == 0 and st.payable == 0
        diff = a["original_value"] - st.advanced if a["friend_id"] else None
        blocked = st.held if a["rail"] == "lien" else 0
        transit = st.held - blocked
        if not active:
            status = "Voided"
        elif a["friend_id"]:
            if settled and not principal and not profit and (st.advanced or st.final):
                status = (
                    "Reconcile original Value"
                    if diff
                    else "Completed"
                    if st.final
                    else "Awaiting final agreement"
                )
            else:
                status = "Partially settled" if st.returned or st.received else "Pending"
        else:
            status = "Completed" if settled else "Pending"
        if active:
            who = f"friend:{a['friend_id']}" if a["friend_id"] else "owner"
            person_names[who] = a["friend"] or "Owner"
            people[who].update(
                applications=1,
                allotted=int(st.status == "Allotted"),
                completed=int(status == "Completed"),
                advanced=st.advanced,
                refunded=st.refund,
                principal_due=principal,
                profit_due=profit,
                profit_received=st.received,
            )
            grouped[a["offer_id"]].update(
                count=1, lots=a["applied_lots"], applied=a["ipo_price"], profit=st.gain
            )
            issues[f"#{a['offer_id']} {a['ipo_name']}"] += 1
            counts[st.status] += 1
            totals.update(
                applied=a["ipo_price"],
                advanced=st.advanced,
                blocked=blocked,
                owned_blocked=0 if a["friend_id"] else blocked,
                external_blocked=blocked if a["friend_id"] else 0,
                in_transit=transit,
                refunded=st.refund,
                principal_due=principal,
                profit_due=profit,
                realized_deal_profit=st.gain,
                portfolio_profit=st.portfolio_gain,
                profit_received=st.received,
            )
            if a["friend_id"]:
                friends[a["friend"]] += principal
                friend_profits[a["friend"]] += profit
        items.append(
            ApplicationView(
                id=a["id"],
                offer_id=a["offer_id"],
                ipo_name=a["ipo_name"],
                applicant=a["friend"] or "Owner",
                friend_id=a["friend_id"],
                broker_id=a["broker_id"],
                apply_account=a["apply_account"],
                payment_account=a["payment_account"],
                funding_bank_id=a["bank_id"],
                rail=a["rail"],
                application_date=a["application_date"],
                reference=a["reference"],
                description=a["description"],
                applied_lots=a["applied_lots"],
                ipo_price=f(a["ipo_price"]),
                value=f(a["original_value"]),
                allotted_lots=st.lots,
                allotted_quantity=units(st.units),
                remaining_quantity=units(st.units - st.sold),
                allotment_date=st.outcome_date,
                allotment_status=st.status,
                listing_date=st.listing_date or a["planned_listing"],
                listing_price=price(st.listing_price),
                selling_price=price(round(Fraction(st.price_units, st.sold))) if st.sold else None,
                refund_amount=f(st.refund),
                funded=f(st.funded),
                blocked=f(blocked),
                in_transit=f(transit),
                value_difference=f(diff),
                replaces_id=a["replaces_id"],
                unpaid_allotment=f(st.payable),
                advanced=f(st.advanced),
                principal_returned=f(st.returned),
                outstanding_principal=f(principal),
                profit_received=f(st.received),
                outstanding_profit=f(profit),
                profit=f(st.last_gain),
                total_profit=f(st.gain),
                portfolio_profit=f(st.portfolio_gain),
                settlement_status=status,
                revision=rows[-1]["event_id"],
                reversible_event=stack[-1][0]["event_id"]
                if stack and stack[-1][0]["action"] != "owner_sale"
                else None,
                acquisition_id=st.acquisition,
                history=history,
            )
        )
    master = offers(db)
    counts["applications"] = sum(issues.values())
    scoped = [
        o
        for o in master
        if o.open_date <= end and (not offer_id or o.id == offer_id) and (not applicant or o.id in grouped)
    ]
    counts["opened_ipos"] = len(scoped)
    counts["ipos"] = sum(
        1 for o in master if (not offer_id or o.id == offer_id) and (not applicant or o.id in grouped)
    )
    summaries = [
        IssueSummary(
            offer_id=o.id,
            name=o.name,
            applications=grouped[o.id]["count"],
            lots=grouped[o.id]["lots"],
            applied=f(grouped[o.id]["applied"]),
            profit=f(grouped[o.id]["profit"]),
        )
        for o in scoped
    ]
    return IPODashboard(
        currency=currency,
        today=today,
        as_of=end,
        offers=master,
        friends=[r[0] for r in db.execute("SELECT name FROM ipo_friends ORDER BY name")],
        applications=items,
        counts=dict(counts),
        totals={k: f(v) for k, v in totals.items()},
        by_ipo=dict(issues),
        by_friend={k: f(v) for k, v in friends.items()},
        friend_profit_due={k: f(v) for k, v in friend_profits.items()},
        issue_summaries=summaries,
        payment_banks=[b for b in bank_accounts(db, end).accounts if b.kind == "bank"],
        activity_from=start,
        period_activity={k: f(v) for k, v in activity.items()},
        people=[
            PersonSummary(
                key=k,
                name=person_names[k],
                **{
                    field: (n if field in ("applications", "allotted", "completed") else f(n))
                    for field, n in v.items()
                },
            )
            for k, v in sorted(people.items(), key=lambda pair: (person_names[pair[0]].casefold(), pair[0]))
        ],
    )


def check_ipo(db):
    old = db.row_factory
    db.row_factory = sqlite3.Row
    try:
        _check(db)
    except (ValueError, OverflowError) as exc:
        raise StorageError("Stored IPO dates or financial dimensions are invalid.") from exc
    finally:
        db.row_factory = old


def _check(db):
    batch = defaultdict(lambda: defaultdict(int))
    sources = defaultdict(set)
    currency, scale = db.execute("SELECT currency,minor_scale FROM book_settings").fetchone()
    if db.execute(
        "SELECT 1 FROM events e WHERE (e.domain='ipo' OR EXISTS(SELECT 1 FROM broker_actions a LEFT JOIN broker_actions p ON p.event_id=e.linked_id WHERE a.event_id=e.id AND (a.action='ipo_allotment' OR (a.action='reverse' AND p.action='ipo_allotment'))))<>EXISTS(SELECT 1 FROM ipo_lines l WHERE l.event_id=e.id)"
    ).fetchone():
        raise StorageError("IPO facts and event domains disagree.")
    for o in db.execute("SELECT o.*,i.kind FROM ipo_offers o JOIN instruments i ON i.id=o.instrument_id"):
        if (
            o["currency"] != currency
            or o["kind"] != "Stock"
            or not (
                o["open_date"] <= o["close_date"]
                and (not o["allotment_date"] or o["close_date"] <= o["allotment_date"])
                and (not o["listing_date"] or (o["allotment_date"] or o["close_date"]) <= o["listing_date"])
            )
        ):
            raise StorageError("IPO issue terms do not reconcile.")
    for row in db.execute(APPS):
        a = dict(row)
        st, stack, rows, hist = replay(db, a)
        if (
            not rows
            or rows[0]["action"] != "apply"
            or rows[0]["event_id"] != a["opening_event"]
            or (not a["replaces_id"] and rows[0]["day"] != a["application_date"])
        ):
            raise StorageError("Missing or inconsistent original IPO application.")
        if a["friend_id"]:
            for field, label, kind in [
                ("custody_id", "apply_account", "custody"),
                ("payment_id", "payment_account", "payment"),
            ]:
                ext = db.execute(
                    "SELECT friend_id,kind,identity_key FROM ipo_external_accounts WHERE id=?", (a[field],)
                ).fetchone()
                if not ext or tuple(ext) != (a["friend_id"], kind, a[label].casefold()):
                    raise StorageError("External account owner or label differs.")
        opening = rows[0]
        if a["replaces_id"]:
            prior = db.execute(
                "SELECT p.*,rev.effective_date AS undone FROM ipo_applications p LEFT JOIN events rev ON rev.linked_id=p.opening_event AND rev.kind='reversal' WHERE p.id=?",
                (a["replaces_id"],),
            ).fetchone()
            if (
                not prior
                or not prior["undone"]
                or prior["undone"] > opening["day"]
                or any(prior[k] != a[k] for k in ("offer_id", "friend_id", "broker_id"))
                or prior["reference"].casefold() != a["reference"].casefold()
            ):
                raise StorageError("Invalid application replacement chain.")
        if (
            opening["reference"] != a["reference"]
            or not db.execute(
                "SELECT 1 FROM ipo_offers WHERE id=? AND ? BETWEEN open_date AND close_date",
                (a["offer_id"], a["application_date"]),
            ).fetchone()
        ):
            raise StorageError("Invalid original IPO application date or reference.")
        c = codes(a)
        balances = {
            k: sum(x[0] for x in db.execute("SELECT minor FROM journal_lines WHERE code=?", (v,)))
            for k, v in c.items()
        }
        expected = (
            {"principal": st.advanced - st.returned, "profit": st.agreed - st.received}
            if a["friend_id"]
            else {("held" if a["rail"] == "lien" else "transit"): st.held, "payable": -st.payable}
        )
        if balances != expected:
            raise StorageError("IPO receivable, held funds or allotment payable do not reconcile.")
        for r in rows:
            if r["action"] in ("owner_sale", "owner_undo"):
                continue
            eid = r["event_id"]
            legs, source, _ = hist[eid]
            dest = batch[eid]
            for code, n in legs.items():
                dest[code] += n
            if source:
                sources[eid].add(source)
            if (
                not r["sealed"]
                or r["currency"] != currency
                or r["scale"] != scale
                or (r["action"] == "reverse") != (r["kind"] == "reversal")
            ):
                raise StorageError("Invalid IPO event header.")
            if r["action"] == "outcome" and r["outcome"] == "Allotted" and not a["friend_id"]:
                fact = db.execute(
                    "SELECT a.*,p.instrument_id FROM broker_actions a JOIN positions p ON p.id=a.position_id WHERE event_id=?",
                    (eid,),
                ).fetchone()
                gross = gross_value(r["units"], r["price"], a["qs"], a["ps"], scale)
                if not fact or (
                    fact["action"],
                    fact["broker_id"],
                    fact["instrument_id"],
                    fact["units"],
                    fact["price"],
                    fact["gross"],
                    fact["basis"],
                ) != (
                    "ipo_allotment",
                    a["broker_id"],
                    a["instrument_id"],
                    r["units"],
                    r["price"],
                    gross,
                    gross + r["fees"],
                ):
                    raise StorageError("IPO allotment does not match the owned acquisition.")
    for eid, legs in batch.items():
        e = db.execute("SELECT * FROM events WHERE id=?", (eid,)).fetchone()
        actual = dict(db.execute("SELECT code,minor FROM journal_lines WHERE event_id=?", (eid,)))
        expected_sources = {e["source_id"]} if e["source_id"] else set()
        if (
            actual != {k: v for k, v in legs.items() if v}
            or sources[eid] != expected_sources
            or not db.execute("SELECT 1 FROM command_receipts WHERE event_id=?", (eid,)).fetchone()
        ):
            raise StorageError(f"IPO journal does not reconcile at #{eid}.")
        entries = list(
            db.execute(
                "SELECT l.*,a.friend_id,a.custody_id,a.payment_id,a.offer_id,o.instrument_id,i.quantity_scale,i.price_scale FROM ipo_lines l JOIN ipo_applications a ON a.id=l.app_id JOIN ipo_offers o ON o.id=a.offer_id JOIN instruments i ON i.id=o.instrument_id WHERE event_id=? ORDER BY app_id",
                (eid,),
            )
        )
        first = entries[0]
        kind = first["action"]
        group = db.execute("SELECT * FROM ipo_batches WHERE event_id=?", (eid,)).fetchone()

        def require(ok):
            if not ok:
                raise StorageError(f"IPO settlement group or reference disagrees at #{eid}.")

        require(all(r["action"] == kind and r["reference"] == first["reference"] for r in entries))
        require(bool(group) == (kind in ("receipt", "external_sale")))
        if kind == "reverse":
            orig = db.execute("SELECT * FROM events WHERE id=?", (e["linked_id"],)).fetchone()
            require(
                orig
                and e["source_id"] == orig["source_id"]
                and e["description"].strip()
                and all(
                    not any(
                        r[k]
                        for k in (
                            "amount",
                            "principal",
                            "profit",
                            "final",
                            "lots",
                            "units",
                            "price",
                            "fees",
                            "pay_later",
                        )
                    )
                    and r["entitlement"] is None
                    and r["outcome"] is None
                    for r in entries
                )
                and e["amount_minor"] == -orig["amount_minor"]
                and e["occurrence_id"] == orig["occurrence_id"]
                and {r["app_id"] for r in entries}
                == {
                    r[0]
                    for r in db.execute("SELECT app_id FROM ipo_lines WHERE event_id=?", (e["linked_id"],))
                }
            )
        else:
            bank = e["source_id"]
            expected_amount = (
                abs(legs[f"bank:{bank}"])
                if bank and legs.get(f"bank:{bank}")
                else sum(n for n in legs.values() if n > 0)
            )
            require(e["amount_minor"] == expected_amount and e["linked_id"] is None)
            if bank:
                require(
                    db.execute(
                        "SELECT 1 FROM source_occurrences WHERE id=? AND source_id=? AND reference=?",
                        (e["occurrence_id"], bank, first["reference"]),
                    ).fetchone()
                )
            else:
                require(e["occurrence_id"] is None)
        scopes = {
            f"external:{r['custody_id'] if kind == 'external_sale' else r['payment_id']}"
            for r in entries
            if r["friend_id"] and kind in ("external_sale", "fund", "pay", "refund")
        }
        require(
            {
                (v[0], v[1])
                for v in db.execute("SELECT scope,ref_key FROM ipo_occurrences WHERE event_id=?", (eid,))
            }
            == {(k, first["reference"].casefold()) for k in scopes}
        )
        if kind == "receipt":
            require(
                bank
                and group["receipt_total"]
                == sum(r["principal"] + r["profit"] for r in entries)
                == actual[f"bank:{bank}"]
                and len({r["friend_id"] for r in entries}) == 1
                and all(group[k] == 0 for k in ("units", "price", "gross", "fees"))
            )
        if kind == "external_sale":
            q, px, gross, fee = group["units"], group["price"], group["gross"], group["fees"]
            require(
                q > 0
                and px > 0
                and gross > 0
                and fee >= 0
                and group["receipt_total"] == 0
                and sum(r["units"] for r in entries) == q
                and gross == gross_value(q, px, first["quantity_scale"], first["price_scale"], scale)
                and len({(r["custody_id"], r["instrument_id"]) for r in entries}) == 1
            )
            qty = g = f = 0
            for row in entries:
                qty += row["units"]
                gt = round(Fraction(gross * qty, q))
                ft = round(Fraction(fee * qty, q))
                require(row["price"] == px and row["amount"] == gt - g and row["fees"] == ft - f)
                g, f = gt, ft
    active = set()
    for eid, kind, linked in db.execute("SELECT id,kind,linked_id FROM events ORDER BY effective_date,id"):
        undo = kind == "reversal"
        keys = {
            tuple(x)
            for x in db.execute(
                "SELECT scope,ref_key FROM ipo_occurrences WHERE event_id=?", (linked if undo else eid,)
            )
        }
        if keys - active if undo else keys & active:
            raise StorageError("Duplicate or inconsistent external IPO statement occurrence.")
        if undo:
            active -= keys
        else:
            active |= keys
