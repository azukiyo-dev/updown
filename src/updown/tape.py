"""Everything that happened in one market, in the order it reached us."""

from __future__ import annotations

import json
import zlib
from dataclasses import dataclass, field

from updown.market import Book, Level, Market

LEVELS = 8  # price levels kept on each side of a recorded book


@dataclass(slots=True)
class Tape:
    market: Market
    books: list[Book] = field(default_factory=list)
    oracle: list[tuple[float, int, float]] = field(default_factory=list)  # arrival, second, price
    binance: list[tuple[float, float]] = field(default_factory=list)  # time, price
    trades: list[tuple[float, str, float, float]] = field(default_factory=list)  # Up side
    others: list[Tape] = field(default_factory=list)  # the other coins at the same time

    def pack(self) -> bytes:
        """Small integers and differences compress much better than times and prices."""
        zero = self.market.start * 1000
        data = {
            "book": [
                _steps([ms(book.time) - zero for book in self.books]),
                [_flat(book.bids("up")) for book in self.books],
                [_flat(book.asks("up")) for book in self.books],
            ],
            "oracle": [
                _steps([ms(arrival) - zero for arrival, _, _ in self.oracle]),
                _steps([second - self.market.start for _, second, _ in self.oracle]),
                [price for _, _, price in self.oracle],
            ],
            "binance": [
                _steps([ms(time) - zero for time, _ in self.binance]),
                [price for _, price in self.binance],
            ],
            "trades": [
                [ms(time) - zero, int(side == "buy"), round(price * 1000), round(shares, 2)]
                for time, side, price, shares in self.trades
            ],
        }
        return zlib.compress(json.dumps(data, separators=(",", ":")).encode(), 9)

    @classmethod
    def unpack(cls, market: Market, packed: bytes) -> Tape:
        data = json.loads(zlib.decompress(packed))
        start = market.start
        times, bids, asks = data["book"]
        arrivals, seconds, prices = data["oracle"]
        moments, coin = data["binance"]
        return cls(
            market,
            [
                Book(_levels(b), _levels(a), start + t / 1000)
                for t, b, a in zip(_sums(times), bids, asks)
            ],
            [
                (start + t / 1000, start + s, price)
                for t, s, price in zip(_sums(arrivals), _sums(seconds), prices)
            ],
            [(start + t / 1000, price) for t, price in zip(_sums(moments), coin)],
            [
                (start + t / 1000, "buy" if buy else "sell", price / 1000, shares)
                for t, buy, price, shares in data["trades"]
            ],
        )


def ms(time: float) -> int:
    return round(time * 1000)


def _steps(values: list[int]) -> list[int]:
    return [b - a for a, b in zip([0, *values], values)]


def _sums(steps: list[int]) -> list[int]:
    total, values = 0, []
    for step in steps:
        total += step
        values.append(total)
    return values


def _flat(levels: list[Level]) -> list[int]:
    return [n for price, shares in levels[:LEVELS] for n in (round(price * 1000), int(shares))]


def _levels(flat: list[int]) -> list[Level]:
    return [(flat[i] / 1000, flat[i + 1]) for i in range(0, len(flat), 2)]
