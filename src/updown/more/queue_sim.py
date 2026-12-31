"""What orders left in the book would have got, on one recorded market.

Two orders are kept, one for Up and one for Down, at the best price and a little late.
A trade that reaches our price gives us a part of its shares, the others are in front of us."""

from __future__ import annotations

import zlib
from collections.abc import Iterator
from dataclasses import dataclass
from statistics import median

from updown.market import Book
from updown.more.reward_rules import DISTANCE, score
from updown.store import Store
from updown.tape import Tape

ENOUGH = 20  # books with a price on each side, or the market is left out
WIDE = 0.10  # a book with a wider spread does not count for the rewards


@dataclass(frozen=True, slots=True)
class Order:
    name: str
    minutes: int  # the length of the markets it plays
    sell: bool  # turn dollars into Up and Down and offer both, instead of bidding for both
    size: float  # shares on each side
    above: float = 0.0  # offers only: this far above the best one


ORDERS = (
    Order("buy-5", 5, False, 100),
    Order("small-5", 5, False, 30),
    Order("buy-15", 15, False, 100),
    Order("double-15", 15, False, 200),
    Order("sell-5", 5, True, 100, 0.01),
    Order("sell-5-large", 5, True, 300),
)


@dataclass(frozen=True, slots=True)
class Options:
    delay: float = 1.0  # seconds before our price follows the book
    share: float = 0.2  # of each trade that reaches us
    max_spread: float = 0.01  # how far from the middle an order still scores
    min_size: float = 50.0  # shares, a smaller order does not score
    pool_5: float = 10_000.0  # dollars a day for all the markets of 5 minutes
    pool_15: float = 7_500.0
    from_5: float = 30.0  # seconds after the start when our orders are placed
    to_5: float = 240.0  # and when they are taken back
    from_15: float = 60.0
    to_15: float = 780.0

    def pool(self, minutes: int) -> float:
        return self.pool_5 if minutes == 5 else self.pool_15

    def window(self, minutes: int) -> tuple[float, float]:
        return (self.from_5, self.to_5) if minutes == 5 else (self.from_15, self.to_15)


class _Quotes:
    """Our two prices: the best ones of the book, as we saw them a little before."""

    def __init__(self, books: list[Book], order: Order, delay: float):
        self.books, self.order, self.delay = books, order, delay
        self.seen = 0
        self.prices: dict[str, float] = {}

    def at(self, time: float) -> dict[str, float]:
        while self.seen < len(self.books) and self.books[self.seen].time <= time - self.delay:
            book = self.books[self.seen]
            self.seen += 1
            for side in ("up", "down"):
                price = book.ask(side) if self.order.sell else book.bid(side)
                if price is not None:
                    above = self.order.above if self.order.sell else 0.0
                    self.prices[side] = round(price + above, 3)
        return self.prices


def _reaches(order: Order, paid: float, price: float) -> bool:
    return paid >= price - 1e-9 if order.sell else paid <= price + 1e-9


def _by_trades(
    tape: Tape, order: Order, options: Options, first: float, last: float
) -> Iterator[tuple[str, float, float]]:
    """(side, price, shares) of each fill, from the trades that happened."""
    quotes = _Quotes(tape.books, order, options.delay)
    filled = {"up": 0.0, "down": 0.0}
    for time, taker, price, shares in sorted(tape.trades, key=lambda trade: trade[0]):
        if not first <= time <= last:
            continue
        prices = quotes.at(time)
        if len(prices) < 2:
            continue
        # Trades are written on the side of Up: selling Up is the same as buying Down.
        side = "up" if (taker == "buy") == order.sell else "down"
        paid = price if side == "up" else 1 - price
        got = min(order.size - filled[side], shares * options.share)
        if got > 0 and _reaches(order, paid, prices[side]):
            filled[side] += got
            yield side, prices[side], got


def _through(
    tape: Tape, order: Order, options: Options, first: float, last: float
) -> Iterator[tuple[str, float, float]]:
    """The same for a recording without trades. An order is only filled when the other
    side of the book comes to its price: then everything waiting there is gone."""
    quotes = _Quotes(tape.books, order, options.delay)
    left = ["up", "down"]
    for book in tape.books:
        if not first <= book.time <= last:
            continue
        prices = quotes.at(book.time)
        if len(prices) < 2:
            continue
        for side in list(left):
            facing = book.bid(side) if order.sell else book.ask(side)
            if facing is not None and _reaches(order, facing, prices[side]):
                left.remove(side)
                yield side, prices[side], order.size


def _competition(books: list[Book], start: int, max_spread: float) -> list[float]:
    """What the orders already there score, one typical value for each minute."""
    minutes: dict[int, list[float]] = {}
    for book in books:
        bids, asks = book.bids("up"), book.asks("up")
        if not bids or not asks or round(asks[0][0] - bids[0][0], 3) > WIDE:
            continue
        mid = (bids[0][0] + asks[0][0]) / 2
        total = sum(score(max_spread, mid - price, size) for price, size in bids)
        total += sum(score(max_spread, price - mid, size) for price, size in asks)
        minutes.setdefault(int((book.time - start) // 60), []).append(total)
    return [median(values) for values in minutes.values()]


def _rewards(order: Order, competition: list[float], options: Options) -> float:
    if order.size < options.min_size:
        return 0.0
    ours = score(options.max_spread, DISTANCE + order.above, order.size)
    if not ours:
        return 0.0
    length = order.minutes * 60
    a_minute = options.pool(order.minutes) * length / 86400 / order.minutes
    first, last = options.window(order.minutes)
    quoted = min(1.0, (last - first) / length)
    return sum(ours / (ours + theirs) * a_minute for theirs in competition) * quoted


def simulate(tape: Tape, orders: list[Order] | tuple[Order, ...], options: Options) -> dict | None:
    """For each order: [result of the trades, rewards, shares filled, shares on both sides].

    Nothing for a market without a winner or that was hardly seen."""
    market = tape.market
    if market.winner not in ("up", "down"):
        return None
    books = [book for book in tape.books if market.start <= book.time < market.end]
    bids = sum(book.bid("up") is not None for book in books)
    asks = sum(book.ask("up") is not None for book in books)
    if min(bids, asks) < ENOUGH:
        return None
    competition = _competition(books, market.start, options.max_spread)
    fills = _by_trades if tape.trades else _through
    results = {}
    for order in orders:
        if order.minutes != market.minutes:
            continue
        first, last = options.window(order.minutes)
        filled = {"up": 0.0, "down": 0.0}
        trading = 0.0
        for side, price, shares in fills(
            tape, order, options, market.start + first, market.start + last
        ):
            filled[side] += shares
            worth = 1.0 if side == market.winner else 0.0
            trading += shares * (price - worth if order.sell else worth - price)
        results[order.name] = [
            trading,
            _rewards(order, competition, options),
            filled["up"] + filled["down"],
            min(filled.values()),
        ]
    return {"trades": bool(tape.trades), "results": results}


def replay(
    path: str,
    asset: str,
    minutes: int,
    starts: list[int],
    orders: list[Order] | tuple[Order, ...],
    options: Options,
) -> list[dict]:
    """Several markets of the recording. Another process can do it."""
    store = Store(path, read_only=True)
    try:
        replayed = []
        for start in starts:
            try:
                tape = store.tape(asset, minutes, start)
            except (zlib.error, ValueError, TypeError, KeyError):
                tape = None  # a market that was not written whole
            told = simulate(tape, orders, options) if tape else None
            row = {"minutes": minutes, "start": start, "results": None, "trades": False}
            row["winner"] = tape.market.winner if tape else None
            replayed.append(row | (told or {}))
        return replayed
    finally:
        store.close()
