"""Small helpers shared by several strategies."""

from collections import deque

from updown.engine import View
from updown.fair import LastDay, fat_chance
from updown.strategies.base import Setting

CALM = Setting(
    "calm",
    "Calm markets only",
    1,
    0,
    1,
    0.05,
    "of the last day",
    "0.5 wants the last 5 minutes calmer than half of the last day. 1 for any market.",
)
WILD = Setting(
    "wild",
    "Wild markets only",
    0,
    0,
    1,
    0.05,
    "of the last day",
    "0.5 wants the last 5 minutes wilder than half of the last day. 0 for any market.",
)
TAILS = "1 counts on big surprises more often, 0 uses the usual bell curve."
DOLLARS = "In dollars of the coin, made for Bitcoin."


def yes_no(key: str, label: str, value: int = 0, help: str = "1 for yes, 0 for no.") -> Setting:
    return Setting(key, label, value, 0, 1, 1, "", help)


def shares_setting(value: float, label: str = "Shares per order") -> Setting:
    help = "For each 1000 dollars of capital."
    return Setting("shares", label, value, 1, 2000, 1, "per 1000 $", help)


def sized(view: View, shares: float) -> float:
    return shares * view.capital / 1000


def one_cent_more(ask: float) -> float:
    """A limit that still buys if the price moved by one cent."""
    return round(min(ask + 0.01, 0.999), 3)


def up_chance(fair, tails: float) -> float:
    return fat_chance(fair.z) if tails else fair.up


class UsualNoise:
    """Is the coin calm or wild now, compared with the last day?"""

    def __init__(self):
        self._day = LastDay()

    def watch(self, view: View) -> None:
        if self._day.due(view.now):
            self._day.add(view.now, view.prices.noise(view.now, 300))

    def allows(self, view: View, calm: float, wild: float) -> bool:
        if calm >= 1 and wild <= 0:
            return True
        noise = view.prices.noise(view.now, 300)
        top, bottom = self._day.level(calm), self._day.level(wild)
        if noise is None or top is None:
            return False
        return (calm >= 1 or noise <= top) and (wild <= 0 or noise >= bottom)


class Trail:
    """How a price moved lately."""

    def __init__(self, keep: float = 60.0):
        self.keep = keep
        self._points: deque[tuple[float, float]] = deque()

    def add(self, now: float, value: float | None) -> None:
        points = self._points
        if value is None or (points and points[-1][1] == value):
            return
        points.append((now, value))
        while len(points) > 1 and now - points[1][0] > self.keep:
            points.popleft()

    def change(self, now: float, seconds: float) -> float | None:
        """The value now minus the value `seconds` ago, unknown without that much past."""
        for at, value in reversed(self._points):
            if at <= now - seconds:
                return self._points[-1][1] - value
        return None

    def still(self, now: float) -> float:
        """For how long the value has been the same."""
        return now - self._points[-1][0] if self._points else 0.0

    def highest(self, now: float, seconds: float, under: float = 1.0) -> float | None:
        """The highest value of the last seconds, among those below `under`."""
        best, until = None, now
        for at, value in reversed(self._points):
            if until <= now - seconds:
                break
            if at < now and value < under:
                best = value if best is None else max(best, value)
            until = at
        return best
