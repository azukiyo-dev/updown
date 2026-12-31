"""Play many settings of one strategy on recorded markets, reading them once.

The same Trader and the same order of events as a backtest, so the numbers are the same.
"""

from __future__ import annotations

import multiprocessing
import signal
from collections.abc import Iterator
from dataclasses import dataclass, field
from math import ceil

from updown.backtest import play
from updown.engine import Trader
from updown.fair import HISTORY, Prices
from updown.search.drop import Diff
from updown.store import Store
from updown.strategies import load
from updown.tape import Tape

NEVER = 1 << 40  # a time after every market


@dataclass(slots=True)
class Part:
    """What one combination did on a part of the markets."""

    markets: int = 0
    played: int = 0
    won: int = 0
    profit: float = 0.0
    spent: float = 0.0
    fees: float = 0.0
    top: float = 0.0  # the highest the profit went
    fall: float = 0.0  # the biggest drop from there
    best: list[float] = field(default_factory=list)  # of the 3 best markets

    def add(self, profit: float, spent: float = 0.0, fees: float = 0.0) -> None:
        """Count a market it played."""
        self.played += 1
        self.won += profit > 0
        self.profit += profit
        self.spent += spent
        self.fees += fees
        self.top = max(self.top, self.profit)
        self.fall = max(self.fall, self.top - self.profit)
        self.best = sorted([*self.best, profit], reverse=True)[:3]

    def merge(self, other: Part) -> None:
        """Add the counts of another look. Falls and best markets are not counted."""
        self.markets += other.markets
        self.played += other.played
        self.won += other.won
        self.profit += other.profit
        self.spent += other.spent
        self.fees += other.fees


@dataclass(slots=True)
class Tally:
    search: Part = field(default_factory=Part)
    check: Part = field(default_factory=Part)
    early: float = 0.0  # profit in the first half of the search part
    diff: Diff = field(default_factory=Diff)
    records: list[tuple] = field(default_factory=list)  # end, profit, spent, fees


@dataclass(frozen=True)
class Job:
    """What one process has to play."""

    path: str
    asset: str
    minutes: int
    strategy: str  # its id
    preset: str | None
    settings: tuple[dict[str, float], ...]  # every value of each combination
    starts: tuple[int, ...]  # the markets to play, the oldest first
    cash: float = 1000.0
    check_from: int = NEVER  # first market of the part kept apart
    middle: int = NEVER  # first market of the second half of the search part
    fixed: bool = False  # every market starts with the same money
    compare: bool = False  # keep the differences with the reference, market by market
    reference: dict[str, float] | None = None  # None: doing nothing
    records: bool = False  # keep every market
    folder: str | None = None  # your own strategies


def measure(job: Job) -> list[Tally]:
    if multiprocessing.parent_process():
        signal.signal(signal.SIGINT, signal.SIG_IGN)  # the main program decides when to stop
    cls = load(job.folder)[job.strategy]
    settings = list(job.settings)
    with_reference = job.compare and job.reference is not None
    if with_reference:
        settings.insert(0, job.reference)
    strategies = [cls(job.preset, **values) for values in settings]
    traders = [Trader(strategy, job.cash) for strategy in strategies]
    tallies = [Tally() for _ in settings]
    fees = [0.0] * len(settings)
    prices = Prices()
    store = Store(job.path, read_only=True)
    try:
        others = any(strategy.all_coins() for strategy in strategies)
        for tape, wanted in _tapes(store, job, others):
            market = tape.market
            play(tape, traders if wanted else [], prices)
            if not wanted:
                for strategy in strategies:
                    strategy.finished(market)
                continue
            profits = []
            for number, (trader, strategy) in enumerate(zip(traders, strategies)):
                tally = tallies[number]
                hand = trader.hands.get(market.slug)
                profit = trader.settle(market, market.end)
                strategy.finished(market)
                profits.append(profit or 0.0)
                spent = fee = 0.0
                part = tally.check if market.start >= job.check_from else tally.search
                part.markets += 1
                if profit is not None:
                    spent, fee = hand.spent + hand.pairs, trader.fees - fees[number]
                    fees[number] = trader.fees
                    part.add(profit, spent, fee)
                    if market.start < job.middle:
                        tally.early += profit
                if job.records:
                    tally.records.append((market.end, profit or 0.0, spent, fee))
                if job.fixed:
                    trader.cash = job.cash
                trader.curve.clear()
            if job.compare:
                base = profits[0] if with_reference else 0.0
                for tally, profit in zip(tallies, profits):
                    tally.diff.add(profit - base)
    finally:
        store.close()
    return tallies[1:] if with_reference else tallies


def _tapes(store: Store, job: Job, others: bool) -> Iterator[tuple[Tape, bool]]:
    """The markets to play, and the ones just before them for the past prices."""
    length = job.minutes * 60
    before = ceil(HISTORY / length) * length
    wanted = set(job.starts)
    for first, last in _stretches(job.starts, before):
        for tape in store.tapes(job.asset, job.minutes, first - before, last, others=others):
            yield tape, tape.market.start in wanted


def _stretches(starts: tuple[int, ...], gap: int) -> Iterator[tuple[int, int]]:
    """Group the markets that are close enough to be read in one go."""
    if not starts:
        return
    first = last = starts[0]
    for start in starts[1:]:
        if start - last > gap:
            yield first, last
            first = start
        last = start
    yield first, last
