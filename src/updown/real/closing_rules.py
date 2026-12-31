"""The rules of the closing bid: when to bid, at what price, and what it would have got."""

from __future__ import annotations

import math
from dataclasses import dataclass

from updown import rules
from updown.fair import Prices

TICK = 0.001
SMALLEST_SHARES = 5  # the exchange refuses a smaller order that waits
KNOWN = 57  # of the 60 prices of the average, to decide before the end
STRIKE_BACK = 2  # seconds the official average may be older than the moment asked
ON_PAPER_AFTER = 240.0  # the public list of trades is a minute or two late


@dataclass(frozen=True)
class Rules:
    capital: float = 100.0  # dollars in each round, shared between the markets
    price: float = 0.991  # ahead of the buyers at 0.990
    highest: float = 0.994  # never above
    margin: float = 1.0  # smallest gap between the averages, in basis points
    hold: float = 95.0  # seconds after the end when the rest is cancelled
    after: float = 0.0  # 0: placed just before the end, else this long after it

    def __post_init__(self):
        if not (math.isfinite(self.capital) and self.capital > 0):
            raise ValueError("The capital must be more than zero")
        if not 0.96 < self.price <= self.highest <= 0.999:
            raise ValueError("Prices go from 0.961 to 0.999, and the highest is not below")
        if not (math.isfinite(self.margin) and self.margin >= 0):
            raise ValueError("The margin cannot be negative")
        if not 0 < self.hold <= ON_PAPER_AFTER:
            raise ValueError(f"The order is cancelled within {ON_PAPER_AFTER:g} s after the end")
        if not 0 <= self.after < self.hold:
            raise ValueError("The order is placed before it is cancelled")


def bid_price(best: float, wanted: Rules) -> float | None:
    """Just above the best buyer, within our two prices. None: buyers wait above them."""
    if best >= wanted.highest + TICK - 1e-9:
        return None
    if best < wanted.price:
        return wanted.price
    return min(round(best + TICK, 3), wanted.highest)


def window(prices: Prices, end: int) -> tuple[float | None, int, int | None]:
    """The average that decides the result, how many of its prices are here, and the last."""
    average, lag = rules.AVERAGE, rules.AVERAGE_LAG
    seconds = [s for s in range(end - average - lag + 1, end - lag + 1) if s in prices.oracle]
    if not seconds:
        return None, 0, None
    return sum(prices.oracle[s] for s in seconds) / len(seconds), len(seconds), seconds[-1]


def would_fill(trades: list, winner: int, price: float, since: float, until: float) -> float:
    """The shares of public trades that would have met a bid at this price on the winner:
    sales of the winner at this price or lower, and purchases of the loser that are matched
    with it."""
    seen, shares = set(), 0.0
    for trade in trades:
        key = tuple(
            trade.get(name)
            for name in (
                "transactionHash", "outcomeIndex", "price", "size", "side", "proxyWallet"
            )
        )  # fmt: skip
        if key in seen or not since <= int(trade.get("timestamp") or 0) <= until:
            continue
        seen.add(key)
        at, size = float(trade["price"]), float(trade["size"])
        if trade.get("outcomeIndex") == winner:
            if trade.get("side") == "SELL" and at <= price + 1e-9:
                shares += size
        elif trade.get("side") == "BUY" and at >= 1 - price - 1e-9:
            shares += size
    return shares
