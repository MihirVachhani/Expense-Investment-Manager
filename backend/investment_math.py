"""Exact moving weighted-average arithmetic, independent of HTTP and SQLite."""

from dataclasses import dataclass, field
from fractions import Fraction

from .journal import FinanceError, conflict, decimal_text
from .money import MAX_MINOR


def bounded(value: int) -> int:
    if abs(value) > MAX_MINOR:
        raise FinanceError("Investment amount or quantity exceeds the reversible storage range.")
    return value


def gross_value(units, price, quantity_scale, price_scale, currency_scale):
    return bounded(round(Fraction(units * price * 10**currency_scale, 10 ** (quantity_scale + price_scale))))


def percent(gain: int, basis: int) -> str | None:
    return decimal_text(round(Fraction(gain * 10000, basis)), 2) if basis else None


@dataclass
class Lot:
    date: str
    kind: str
    units: int
    remaining: int


@dataclass
class Pool:
    # (interval opening units, opening basis, cumulative sold, released basis, cycle sold)
    epoch: tuple[int, int, int, int, int] = (0, 0, 0, 0, 0)
    lots: dict[int, Lot] = field(default_factory=dict)
    stack: list = field(default_factory=list)

    @property
    def units(self):
        return self.epoch[0] - self.epoch[2]

    @property
    def basis(self):
        return self.epoch[1] - self.epoch[3]

    @property
    def status(self):
        return "Closed" if not self.units else "Partially Sold" if self.epoch[4] else "Open"

    def acquire(self, event_id, day, kind, units, cost):
        if units <= 0 or cost < 0:
            raise FinanceError("A holding requires positive units and an explicit nonnegative basis.")
        epoch = (
            bounded(self.units + units),
            bounded(self.basis + cost),
            0,
            0,
            self.epoch[4] if self.units else 0,
        )
        self.stack.append((event_id, self.epoch, None))
        self.epoch = epoch
        self.lots[event_id] = Lot(day, kind, units, units)

    def quote(self, units, net, selected):
        if not 0 < units <= self.units:
            raise conflict("Sale exceeds remaining units in this broker and instrument.")
        q, b, s, r, _ = self.epoch
        basis = round(Fraction(b * (s + units), q)) - r
        choices = list(selected)
        if not choices:
            needed = units
            for eid, lot in self.lots.items():
                take = min(needed, lot.remaining)
                if take:
                    choices.append((eid, take))
                    needed -= take
                if not needed:
                    break
        if len({k for k, _ in choices}) != len(choices) or sum(v for _, v in choices) != units:
            raise FinanceError(
                "Source allocations must be distinct and exhaust the sale quantity.", field="sources"
            )
        cumulative = given_net = given_basis = 0
        allocations = []
        for eid, count in sorted(choices):
            if eid not in self.lots or not 0 < count <= self.lots[eid].remaining:
                raise conflict(
                    "Selected acquisition is unavailable or has insufficient units in this position."
                )
            cumulative += count
            net_target = round(Fraction(net * cumulative, units))
            basis_target = round(Fraction(basis * cumulative, units))
            allocations.append((eid, count, net_target - given_net, basis_target - given_basis))
            given_net, given_basis = net_target, basis_target
        return basis, allocations

    def dispose(self, event_id, units, basis, allocations):
        q, b, s, r, cycle = self.epoch
        self.stack.append((event_id, self.epoch, allocations))
        self.epoch = (q, b, s + units, r + basis, cycle + units)
        for eid, count, _, _ in allocations:
            self.lots[eid].remaining -= count

    def undo(self, event_id):
        if not self.stack or self.stack[-1][0] != event_id:
            raise conflict(
                "Reverse later movements of this position first; posted sales cannot be silently recosted."
            )
        _, self.epoch, allocations = self.stack.pop()
        if allocations is None:
            del self.lots[event_id]
        else:
            for eid, count, _, _ in allocations:
                self.lots[eid].remaining += count
