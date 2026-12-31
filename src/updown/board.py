"""The markets being watched right now, whether they are live or replayed."""

from __future__ import annotations

import time
from collections.abc import Callable

from updown.backtest import line_of
from updown.desk import Desk
from updown.engine import Moment
from updown.fair import Prices
from updown.feeds.books import LiveBook
from updown.market import Book, Market
from updown.store import Store
from updown.tape import Tape

BEAT = 0.2  # seconds between two looks at the markets
PAST = 24  # finished markets kept for the page
STILL = 1.0  # a book that does not change is written again after this time


def trace(market: Market, prices: list[tuple[int, float | None]]) -> dict:
    """A finished market, small enough to be drawn as a thumbnail."""
    step = market.minutes * 60 / 60
    path, wanted = [], market.start
    for second, price in prices:
        if second >= wanted and price is not None:
            path.append([second - market.start, round((price / market.strike - 1) * 1e4, 2)])
            wanted = second + step
    return {
        "start": market.start,
        "winner": market.winner,
        "distance": round((market.close / market.strike - 1) * 1e4, 2) if market.close else None,
        "path": path,
    }


class Round:
    """One market, from a few seconds before it opens until its result."""

    def __init__(self, market: Market, source: LiveBook, complete: bool = True):
        self.market, self.source = market, source
        self.tape = Tape(market)
        self.complete = complete  # False when we arrived after the start
        self.lines: list[dict] = []
        self.moment: Moment | None = None
        self._shape: tuple | None = None

    def look(self, now: float, prices: Prices, coins: dict[str, Prices]) -> Moment:
        book = self.source.book()
        self._write(book)
        self.moment = Moment(self.market, now, book, prices, coins)
        second = int(now)
        if now >= self.market.start and (not self.lines or self.lines[-1]["time"] != second):
            self.lines.append(line_of(self.moment))
        return self.moment

    def _write(self, book: Book) -> None:
        """Keep the book when it changed, or to show that the feed is alive."""
        last = self.tape.books[-1].time if self.tape.books else 0
        shape = (tuple(book.bids("up")), tuple(book.asks("up")))
        if book.time > last and (shape != self._shape or book.time - last >= STILL):
            self.tape.books.append(book)
            self._shape = shape


class Board:
    def __init__(
        self,
        series: list[tuple[str, int]],
        desk: Desk,
        store: Store | None = None,
        clock: Callable[[], float] = time.time,
    ):
        self.series, self.desk, self.store, self.clock = series, desk, store, clock
        self.prices = {asset: Prices() for asset, _ in series}
        self.rounds: dict[str, Round] = {}
        self.results: dict[tuple[str, int], list[dict]] = {s: [] for s in series}
        self.recording = store is not None
        self.problem = ""  # shown on the page when the data does not arrive

    def remember(self, tapes: list[Tape]) -> None:
        """Show markets that were recorded earlier."""
        for tape in tapes[-PAST:]:
            m = tape.market
            prices = [(second, price) for _, second, price in tape.oracle if second >= m.start]
            if m.strike:
                self.results[(m.asset, m.minutes)].append(trace(m, prices))
            self.desk.finished(m)

    def open(self, market: Market, source: LiveBook) -> Round:
        complete = self.clock() < market.start + 1
        self.rounds[market.slug] = Round(market, source, complete)
        return self.rounds[market.slug]

    def beat(self) -> None:
        now = self.clock()
        for r in list(self.rounds.values()):
            m = r.market
            if now >= m.end:
                continue
            prices = self.prices[m.asset]
            if m.strike is None and now >= m.start + 1:
                m.strike = prices.average_at(m.start)
            self.desk.tick(r.look(now, prices, self.prices))

    def result_of(self, market: Market) -> str | None:
        """The winner, from the average published at the end of the market."""
        if market.strike is None:
            return None
        market.close = self.prices[market.asset].average_at(market.end)
        if market.close is None:
            return None
        return "up" if market.close >= market.strike else "down"

    def finish(self, r: Round, winner: str | None) -> None:
        market = r.market
        market.winner = winner
        self.rounds.pop(market.slug, None)
        self.desk.settle(market)
        if winner and market.strike:
            shown = self.results[(market.asset, market.minutes)]
            shown.append(trace(market, [(line["time"], line["price"]) for line in r.lines]))
            del shown[:-PAST]
        if self.recording and r.complete and len(r.tape.books) > 30:
            self.store.save(r.tape)

    def current(self, asset: str, minutes: int) -> Round | None:
        """The open market of a series, or the last one while its result is awaited."""
        now = self.clock()
        mine = [
            r for r in self.rounds.values()
            if (r.market.asset, r.market.minutes) == (asset, minutes) and r.market.start <= now
        ]  # fmt: skip
        return max(mine, key=lambda r: r.market.start, default=None)
