"""FD estimates use contractual periods and exact rational arithmetic, never postings."""

from calendar import monthrange
from datetime import date
from fractions import Fraction

from .journal import FinanceError
from .money import MAX_MINOR


def _anniversary(start, months, anchor):
    y, m = divmod(start.year * 12 + start.month - 1 + months, 12)
    if y > 9999:
        raise FinanceError("The reference schedule exceeds the supported calendar.")
    last = monthrange(y, m + 1)[1]
    return date(y, m + 1, last if anchor == "month_end" else min(start.day, last))


def projection(t, as_of):
    """Return lifetime interest, accrued gross, contractual maturity cash and coupons scheduled by cutoff."""
    start, end = date.fromisoformat(t["start_date"]), date.fromisoformat(t["maturity_date"])
    cut = min(max(date.fromisoformat(as_of), start), end)
    p = t["principal"]
    typ = t["interest_type"]
    if end <= start or (end - start).days > 36600:
        raise FinanceError("Use a positive term of at most 100 years.")
    if t["rate"] is not None and not 0 <= t["rate"] <= 100_000_000:
        raise FinanceError("Annual rate must be between 0 and 100 percent.")
    if typ == "manual" or t["rate"] is None or t["rounding"] == "unknown":
        return None, None, None, 0
    paid_to_date = 0
    r = Fraction(t["rate"], 100_000_000)
    if typ == "simple" and t["treatment"] == "at_maturity":
        if t["rounding"] != "final":
            return None, None, None, 0
        total = round(p * r * (end - start).days / 365)
        accrued = round(p * r * (cut - start).days / 365)
        final = p + total
    else:
        freq = t["frequency"]
        anchor = t["anchor"]
        if freq not in (1, 2, 4, 12) or anchor == "unknown":
            return None, None, None, 0
        if anchor == "month_end" and start.day != monthrange(start.year, start.month)[1]:
            raise FinanceError("Month-end schedules require a month-end start date.")

        def project(until):
            balance = Fraction(p)
            interest = Fraction(0)
            paid = 0
            prev = start
            period = 0
            while prev < until:
                period += 1
                next_day = _anniversary(start, period * (12 // freq), anchor)
                actual = min(until, next_day)
                # Accrual at an interim cutoff uses the explicit proportional convention.
                if actual < next_day and t["stub"] != "proportional" and (typ == "compound" or actual == end):
                    return None
                earned = (
                    balance * r / freq * Fraction((actual - prev).days, (next_day - prev).days)
                    if typ == "compound"
                    else p * r * (actual - prev).days / 365
                )
                if t["rounding"] == "each_period":
                    earned = round(earned)
                interest += earned
                if typ == "compound":
                    balance += earned
                elif actual == next_day and actual < end:
                    paid = round(interest)
                prev = actual
            return (round(balance) - p if typ == "compound" else round(interest)), paid

        maturity = project(end)
        so_far = project(cut)
        total = maturity[0] if maturity else None
        accrued = so_far[0] if so_far else None
        final = p + total - maturity[1] if maturity else None
        paid_to_date = so_far[1] if so_far else 0
    if any(n is not None and n > MAX_MINOR for n in (total, accrued, final)):
        raise FinanceError("FD projection exceeds the supported amount range.")
    return total, accrued, final, paid_to_date


def estimates(t, as_of):
    return projection(t, as_of)[:3]


def outstanding_simple_maturity(t, as_of, contractual, scheduled, periods, unpaid, paid):
    """Replace the forecast for a verified date interval with the amount still owed for it.

    Future interim coupons are expected on their contract date. Overdue unpaid coupons
    remain collectible. A direct, undated-in-period interest payment or an accrual
    crossing different coupon dates cannot be allocated to a maturity forecast safely.
    """
    if contractual is None or paid != sum(gross - unpaid[eid] for eid, (_, _, gross) in periods.items()):
        return None
    start = date.fromisoformat(t["start_date"])
    end = date.fromisoformat(t["maturity_date"])
    cut = date.fromisoformat(as_of)
    period = 0
    lo = start
    due = start
    value = contractual + scheduled
    daily = Fraction(t["principal"] * t["rate"], 100_000_000 * 365)
    for left, right, eid in sorted(
        (date.fromisoformat(period_start), date.fromisoformat(period_end), key)
        for key, (period_start, period_end, _) in periods.items()
    ):
        while right > due:
            lo = due
            period += 1
            due = (
                min(end, _anniversary(start, period * (12 // t["frequency"]), t["anchor"]))
                if t["treatment"] == "periodic_payout"
                else end
            )
        if left < lo:
            return None
        if due <= cut or due == end:
            base = lo if t["rounding"] == "each_period" else start
            covered = round(daily * (right - base).days) - round(daily * (left - base).days)
            value += unpaid[eid] - covered
    return value if 0 <= value <= MAX_MINOR else None
