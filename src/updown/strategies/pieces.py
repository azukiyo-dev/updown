"""Small tools shared by the strategies that follow the book."""

from __future__ import annotations

from bisect import bisect_right
from datetime import datetime, timezone

from updown import rules
from updown.engine import Hand

SIDES = (("up", "down"), ("up",), ("down",))  # the choices of the setting `sides`
QUARTER = 900


class History:
    """A price through time, one point per change."""

    __slots__ = ("times", "values")

    def __init__(self):
        self.times: list[float] = []
        self.values: list[float] = []

    def add(self, time: float, value: float | None) -> None:
        if value is not None and (not self.values or value != self.values[-1]):
            self.times.append(time)
            self.values.append(value)

    def ago(self, time: float) -> float | None:
        """The price at that time, or nothing when it was not watched yet."""
        found = bisect_right(self.times, time)
        return self.values[found - 1] if found else None


class LeaderChanges:
    """How many times the lead went from one side to the other. A lead smaller than
    `margin` does not count, so that noise around the middle is ignored."""

    __slots__ = ("count", "leader", "margin")

    def __init__(self, margin: float = 0.0):
        self.margin, self.leader, self.count = margin, 0, 0

    def see(self, lead: float) -> None:
        leader = 1 if lead > self.margin else -1 if lead < -self.margin else self.leader
        if leader != self.leader and self.leader:
            self.count += 1
        self.leader = leader


class Streak:
    """Markets in a row with the same winner: above zero for Up, below for Down."""

    __slots__ = ("length",)

    def __init__(self):
        self.length = 0

    def add(self, winner: str | None) -> None:
        if winner == "up":
            self.length = max(self.length, 0) + 1
        elif winner == "down":
            self.length = min(self.length, 0) - 1


def open_at(now: float, days: float, hour_from: float, hour_to: float) -> bool:
    """Whether trading is allowed at this time, in UTC. `days`: 0 every day, 1 Monday to
    Friday, 2 Saturday and Sunday. The hours can go past midnight."""
    if not days and hour_from <= 0 and hour_to >= 24:
        return True
    time = datetime.fromtimestamp(now, timezone.utc)
    if int(days) and (time.weekday() >= 5) != (int(days) == 2):
        return False
    if hour_from <= hour_to:
        return hour_from <= time.hour < hour_to
    return time.hour >= hour_from or time.hour < hour_to


def price_paid(hand: Hand, side: str) -> float:
    """The average price of the shares held, without the fee."""
    average = hand.average(side)
    return (1 + rules.FEE - ((1 + rules.FEE) ** 2 - 4 * rules.FEE * average) ** 0.5) / (
        2 * rules.FEE
    )


def quarter_hour(oracle: dict[int, float], now: float) -> tuple[int, int]:
    """Since the current quarter hour began: how many times the coin crossed the price it
    had then, and on which side of it the coin is now (1 above, -1 below, 0 unknown)."""
    first, side, crossings = None, 0, 0
    for second in range(int(now) // QUARTER * QUARTER, int(now) + 1):
        price = oracle.get(second)
        if price is None:
            continue
        if first is None:
            first = price
        elif price != first:
            here = 1 if price > first else -1
            crossings += side not in (0, here)
            side = here
    return crossings, side
