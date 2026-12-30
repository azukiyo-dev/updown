"""A market and its order book."""

from __future__ import annotations

from dataclasses import dataclass

from updown import rules

Level = tuple[float, float]  # price, shares


@dataclass(slots=True)
class Market:
    asset: str
    minutes: int
    start: int
    strike: float | None = None  # the price to beat
    close: float | None = None  # the price it is compared to at the end
    winner: str | None = None  # "up" or "down"
    up_token: str = ""
    down_token: str = ""
    condition: str = ""

    @property
    def end(self) -> int:
        return self.start + self.minutes * 60

    @property
    def slug(self) -> str:
        return rules.slug(self.asset, self.minutes, self.start)


def mirror(levels: list[Level]) -> list[Level]:
    return [(round(1 - price, 3), shares) for price, shares in levels]


class Book:
    """The order book of Up. Down is its mirror: buying Down at 30 is selling Up at 70."""

    __slots__ = ("_asks", "_bids", "time")

    def __init__(self, bids: list[Level] = (), asks: list[Level] = (), time: float = 0.0):
        self._bids, self._asks, self.time = bids, asks, time

    def bids(self, side: str) -> list[Level]:
        return self._bids if side == "up" else mirror(self._asks)

    def asks(self, side: str) -> list[Level]:
        return self._asks if side == "up" else mirror(self._bids)

    def bid(self, side: str) -> float | None:
        if side == "up":
            return self._bids[0][0] if self._bids else None
        return round(1 - self._asks[0][0], 3) if self._asks else None

    def ask(self, side: str) -> float | None:
        if side == "up":
            return self._asks[0][0] if self._asks else None
        return round(1 - self._bids[0][0], 3) if self._bids else None

    def middle(self) -> float | None:
        """The price of Up halfway between the buyers and the sellers."""
        if not self._bids or not self._asks:
            return None
        return (self._bids[0][0] + self._asks[0][0]) / 2
