"""One broker fact per event and one IPO fact per application allocation. Never join fills to all legs."""

from .investment_math import gross_value
from .investment_models import CHARGES
from .ipo_ledger import APPS


def broker_flows(db, start, end, broker_id=None, instrument_id=None, asset_class=None, transaction_type=None):
    sql = f"""SELECT e.id,e.effective_date,e.description,e.fee_minor,e.kind='reversal' AS reversed,
     x.action,x.units,x.price,x.gross,x.net,x.basis,x.gain,x.broker_id,b.nickname,i.id AS instrument_id,i.symbol,i.kind AS asset_class,i.quantity_scale,i.price_scale,
     {",".join("coalesce(c." + k + ",0) AS " + k for k in CHARGES)}
     FROM events e JOIN broker_actions x ON x.event_id=CASE WHEN e.kind='reversal' THEN e.linked_id ELSE e.id END
     JOIN brokers b ON b.id=x.broker_id LEFT JOIN positions p ON p.id=x.position_id LEFT JOIN instruments i ON i.id=p.instrument_id
     LEFT JOIN trade_charges c ON c.event_id=x.event_id WHERE e.domain='broker' AND e.sealed=1 AND e.effective_date<=?"""
    args = [end]
    for expr, v in [
        ("e.effective_date>=?", start),
        ("x.broker_id=?", broker_id),
        ("p.instrument_id=?", instrument_id),
        ("i.kind=?", asset_class),
    ]:
        if v is not None:
            sql += " AND " + expr
            args.append(v)
    if transaction_type == "reversal":
        sql += " AND e.kind='reversal'"
    elif transaction_type:
        sql += " AND x.action=?"
        args.append(transaction_type)
    return db.execute(sql, args)


def ipo_applications(db, end, offer_id=None, applicant=None, account=None, instrument_id=None):
    sql = (
        APPS
        + " JOIN events opening ON opening.id=a.opening_event WHERE opening.sealed=1 AND opening.effective_date<=?"
    )
    args = [end]
    for expr, v in [("a.offer_id=?", offer_id), ("o.instrument_id=?", instrument_id)]:
        if v is not None:
            sql += " AND " + expr
            args.append(v)
    if applicant == "owner":
        sql += " AND a.friend_id IS NULL"
    elif applicant:
        sql += " AND a.friend_id=?"
        args.append(int(applicant.split(":")[1]))
    if account:
        domain, key = account.split(":")
        sql += " AND a.broker_id=?" if domain == "demat" else " AND a.bank_id=?"
        args.append(int(key))
    return db.execute(sql + " ORDER BY a.application_date DESC,a.id DESC", args)


def ipo_flow(a, r, original, legs, gain, scale):
    k = original["action"]
    sign = -1 if r["action"] in ("reverse", "owner_undo") else 1
    label = {
        "apply": "Application amount",
        "advance": "Money sent",
        "fund": "Blocked funds" if a["rail"] == "lien" else "Subscription debit",
        "refund": "Unblocked funds" if a["rail"] == "lien" else "Cash refund",
        "receipt": "Principal / profit received",
        "entitle": "Profit agreement",
        "owner_sale": "Owned share sale",
        "external_sale": "External share sale",
        "outcome": original.get("outcome") or "Outcome",
        "listing": "Listing observation",
        "pay": "Allotment debit",
    }[k]
    n = a["ipo_price"] if k == "apply" else original["amount"]
    if k == "outcome" and original["outcome"] == "Allotted":
        n = gross_value(original["units"], original["price"], a["qs"], a["ps"], scale) + original["fees"]
    flows = {
        "applied": sign * n if k == "apply" else 0,
        "advanced": sign * n if k == "advance" else 0,
        "released": sign * n if k == "refund" and a["rail"] == "lien" else 0,
        "cash_refunded": sign * n if k == "refund" and a["rail"] == "predebit" else 0,
        "principal_returned": sign * original["principal"],
        "profit_received": sign * original["profit"],
        "agreed": -legs.get("ipo_friend_income", 0),
        "deal_profit": gain or 0,
        "portfolio_profit": sign * original.get("pooled", 0) if k == "owner_sale" else 0,
    }
    return label, n, sign, flows
