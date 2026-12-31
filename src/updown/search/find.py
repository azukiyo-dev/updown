"""Try many settings of one strategy and order them.

The markets are cut in time order: the first 70% to search, the last 30% to check. The
order of the results only ever uses the search part.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable, Iterator
from concurrent.futures import FIRST_COMPLETED, Executor, wait
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from math import ceil, floor

from updown.search import drop, space
from updown.search.measure import NEVER, Job, Part, measure
from updown.store import Store
from updown.strategies import load, make

SEARCH = 0.7  # the share of the markets used to search
FEWEST_TO_SEARCH = 15  # markets, or nothing is kept apart
FEWEST_TO_CHECK = 10  # markets, and markets played on the check part
KEPT = 0.25  # of the edge per market, from the search part to the check part
BEST3 = 0.60  # most of the check part that 3 markets may make
ORDERS = ("profit", "growth", "steady", "calmar", "fall", "mix")
BAR = 50  # the reference of the early drop is one of the best found, this far down
FIRST_WAVE = 128  # combinations taken through all the looks before the next ones
WAVE = 512
CHUNK = 24  # most combinations in one pass of one process


class _Stop(Exception):
    pass


@dataclass(frozen=True)
class Plan:
    """What to search, and where."""

    path: str  # the recording
    asset: str
    minutes: int
    text: str  # the strategy the search starts from
    cash: float = 1000.0
    folder: str | None = None  # your own strategies
    vary: list[str] | None = None  # None: every setting around its value
    tries: int = 1000
    seed: int = 0
    split: float = SEARCH
    by: str = "profit"
    drop_early: bool = True
    days: str | None = None  # "weekday" or "weekend"
    hours: str | None = None  # "6-14", in UTC


@dataclass(slots=True)
class Row:
    """One combination and what it did."""

    number: int  # in the draw, 0 for the current settings
    combo: dict[str, float]  # what it changes
    values: dict[str, float]  # every setting
    search: Part
    check: Part
    early: float = 0.0  # profit in the first half of the search part
    dropped: int = 0  # markets seen when it was dropped, 0 when it saw them all
    checks: dict = field(default_factory=dict)  # what `updown check` says about it


class Search:
    chunk = CHUNK

    def __init__(self, plan: Plan):
        if plan.by not in ORDERS:
            raise ValueError(f"Order the results by one of {', '.join(ORDERS)}")
        if not 0 <= plan.split <= 1:
            raise ValueError("The share of the markets to search is between 0 and 1")
        if not plan.cash > 0:
            raise ValueError("The money must be above 0")
        self.plan = plan
        self.start = make(plan.text, load(plan.folder))
        if plan.minutes not in self.start.minutes:
            raise ValueError(f"{self.start.name} does not play markets of {plan.minutes} minutes")
        self.starts = markets(plan.path, plan.asset, plan.minutes, plan.days, plan.hours)
        if not self.starts:
            raise ValueError("No recorded market of this kind")
        cls, values = type(self.start), self.start.values
        if plan.vary:
            axes = space.parse_vary(plan.vary, cls, values)
        else:
            axes = space.automatic(cls, values)
        self.keys = list(axes)
        self.combos, self.space = space.draw(cls, values, axes, plan.tries, plan.seed)
        self.total = len(self.combos)
        cut = cut_at(len(self.starts), plan.split)
        self.markets_searched, self.markets_checked = cut, len(self.starts) - cut
        self.check_from = self.starts[cut] if self.markets_checked else NEVER
        self.middle = self.starts[cut // 2]
        self.looks = drop.looks(self.starts[:cut])
        self.rows: list[Row] = []  # the ones that saw every market
        self.out: list[Row] = []  # the ones dropped early
        self.stopped = False
        self.began = 0.0
        self.seconds = 0.0
        self._stop = threading.Event()
        self._on_step: Callable[[Search], None] | None = None

    @property
    def cash(self) -> float:
        return self.plan.cash

    @property
    def done(self) -> int:
        return len(self.rows) + len(self.out)

    @property
    def dropped(self) -> int:
        return len(self.out)

    def left(self) -> float | None:
        """A rough count of the seconds still needed."""
        if not self.done or not self.began:
            return None
        return (time.monotonic() - self.began) * (self.total - self.done) / self.done

    def stop(self) -> None:
        self._stop.set()

    def run(
        self,
        pool: Executor | None = None,
        workers: int = 1,
        on_step: Callable[[Search], None] | None = None,
    ) -> None:
        """Play everything. A stop or Ctrl+C keeps what is finished."""
        self.began, self._on_step = time.monotonic(), on_step
        waiting = list(enumerate(self.combos))
        size = FIRST_WAVE
        try:
            while waiting:
                self._wave(waiting[:size], pool, workers)
                del waiting[:size]
                size = min(2 * size, WAVE)
        except (_Stop, KeyboardInterrupt):
            self.stopped = True
        finally:
            self.seconds = time.monotonic() - self.began

    def ranked(self) -> list[Row]:
        return order(list(self.rows), self.plan.by, self.cash)

    def best(self, count: int) -> list[tuple[Row, int]]:
        """The first ones, and how many others gave exactly the same results."""
        found: dict[tuple, list] = {}
        for row in self.ranked():
            s, c = row.search, row.check
            key = (s.profit, s.played, s.fall, c.profit, c.played, c.fall)
            if key in found:
                found[key][1] += 1
            elif len(found) < count:
                found[key] = [row, 0]
        return [(row, others) for row, others in found.values()]

    def text(self, row: Row) -> str:
        """The short text of a row, for `updown backtest` and `updown check`."""
        start = self.start
        plain = type(start)(start.preset).values
        changes = [f"{k}={v:.10g}" for k, v in row.values.items() if v != plain[k]]
        head = f"{start.id}:{start.preset}" if start.preset else start.id
        return ",".join([head, *changes])

    def _row(self, number: int, combo: dict, search: Part, check: Part, **more) -> Row:
        return Row(number, combo, self.start.values | combo, search, check, **more)

    def _told(self) -> None:
        if self._on_step:
            self._on_step(self)

    def _wave(self, wave: list, pool: Executor | None, workers: int) -> None:
        if self.plan.drop_early and self.total > 2 * BAR:
            wave = self._look(wave, pool, workers)
        more = {"check_from": self.check_from, "middle": self.middle}
        for chunk, tallies in self._play(wave, self.starts, pool, workers, **more):
            for (number, combo), tally in zip(chunk, tallies):
                row = self._row(number, combo, tally.search, tally.check, early=tally.early)
                self.rows.append(row)
            self._told()

    def _look(self, alive: list, pool: Executor | None, workers: int) -> list:
        """Show parts of the markets and drop the ones that are clearly bad. See drop.py."""
        reference = self._reference()
        seen = {number: (Part(), drop.Diff()) for number, _ in alive}
        more = {"fixed": True, "compare": True, "reference": reference}
        for markets_of_look in self.looks:
            for chunk, tallies in self._play(alive, markets_of_look, pool, workers, **more):
                for (number, _), tally in zip(chunk, tallies):
                    part, diff = seen[number]
                    part.merge(tally.search)
                    diff.merge(tally.diff)
            keep = []
            for number, combo in alive:
                part, diff = seen[number]
                bad = drop.clearly_worse(diff) or drop.cannot_reach(
                    part.played, part.markets, self.markets_searched
                )
                if number and bad:  # the current settings always stay
                    row = self._row(number, combo, part, Part(), dropped=part.markets)
                    self.out.append(row)
                else:
                    keep.append((number, combo))
            alive = keep
            self._told()
        return alive

    def _reference(self) -> dict[str, float] | None:
        """What the others are compared with: the current settings, then one of the best.
        None, for doing nothing, when the results are not ordered by what they gain."""
        if self.plan.by not in ("profit", "growth"):
            return None
        if len(self.rows) < BAR:
            return self.start.values
        return sorted(self.rows, key=lambda r: (-r.search.profit, r.number))[BAR - 1].values

    def _play(
        self, pairs: list, starts: list[int], pool: Executor | None, workers: int, **more
    ) -> Iterator[tuple[list, list]]:
        """Share the combinations between the processes, a few at a time, so that a stop
        is quick."""
        size = max(1, min(self.chunk, ceil(len(pairs) / workers)))
        chunks = [pairs[i : i + size] for i in range(0, len(pairs), size)]
        job = Job(
            self.plan.path, self.plan.asset, self.plan.minutes, self.start.id, self.start.preset,
            (), tuple(starts), self.cash, folder=self.plan.folder, **more,
        )  # fmt: skip

        def work(chunk: list) -> Job:
            return replace(job, settings=tuple(self.start.values | combo for _, combo in chunk))

        if pool is None:
            for chunk in chunks:
                if self._stop.is_set():
                    raise _Stop
                yield chunk, measure(work(chunk))
            return
        waiting: dict = {}
        chunks.reverse()
        try:
            while chunks or waiting:
                if self._stop.is_set():
                    raise _Stop
                while chunks and len(waiting) < workers:
                    chunk = chunks.pop()
                    waiting[pool.submit(measure, work(chunk))] = chunk
                # A short wait, so that Ctrl+C is heard on every system.
                done, _ = wait(waiting, timeout=0.2, return_when=FIRST_COMPLETED)
                for future in done:
                    yield waiting.pop(future), future.result()
        finally:
            for future in waiting:
                future.cancel()


def markets(
    path: str, asset: str, minutes: int, days: str | None = None, hours: str | None = None
) -> list[int]:
    """The start of the finished markets, the oldest first. `days` and `hours` keep only
    the markets that end then, in UTC."""
    if days not in (None, "weekday", "weekend"):
        raise ValueError("The days are weekday or weekend")
    span = None
    if hours is not None:
        first, dash, last = hours.partition("-")
        if not dash or not first.isdigit() or not last.isdigit():
            raise ValueError("Write the hours like 6-14")
        span = int(first), int(last)
        if not (0 <= span[0] <= 24 and 0 <= span[1] <= 24):
            raise ValueError("The hours go from 0 to 24")
    store = Store(path, read_only=True)
    try:
        found = sorted(m.start for m in store.markets(asset, minutes) if m.winner)
    finally:
        store.close()

    def wanted(start: int) -> bool:
        end = datetime.fromtimestamp(start + minutes * 60, timezone.utc)
        if days is not None and (days == "weekend") != (end.weekday() >= 5):
            return False
        if span is None:
            return True
        first, last = span
        if first <= last:
            return first <= end.hour < last
        return end.hour >= first or end.hour < last  # over midnight

    return [start for start in found if wanted(start)]


def cut_at(count: int, share: float) -> int:
    """How many markets are used to search. All of them when too few would be left on one
    side."""
    if not 0 < share < 1:
        return count
    cut = min(round(count * share), count - FEWEST_TO_CHECK)
    return cut if cut >= FEWEST_TO_SEARCH else count


def growth(part: Part, cash: float) -> float:
    """What each market played adds, in parts of the money, compounded."""
    end = 1 + part.profit / cash
    if end <= 0 or not part.played:
        return -1.0
    return end ** (1 / part.played) - 1


def kept(row: Row, cash: float) -> float:
    """The share of the edge per market that the check part kept."""
    searched = growth(row.search, cash)
    return growth(row.check, cash + row.search.profit) / searched if searched > 0 else 0.0


def holds(row: Row, cash: float) -> str:
    """ "yes" when the check part agrees with the search part, or why it does not."""
    s, c = row.search, row.check
    if not c.markets:
        return "not checked"
    if s.profit <= 0:
        return "loses on the search part"
    if c.profit <= 0:
        return "loses on the last part"
    if s.played < drop.FEWEST:
        return f"only {s.played} markets to search"
    if c.played < FEWEST_TO_CHECK:
        return f"only {c.played} markets to check"
    edge = kept(row, cash)
    if edge < KEPT:
        return f"kept {floor(edge * 100)}% of its edge"
    share = sum(c.best) / c.profit
    if share > 1:
        return "loses without its 3 best markets"
    if share > BEST3:
        return f"3 markets made {ceil(share * 100)}% of the check"
    return "yes"


def order(rows: list[Row], by: str, cash: float) -> list[Row]:
    """The best first, from the search part alone. The ones that played enough markets
    come before the others."""
    scores = {
        "profit": lambda r: r.search.profit,
        "growth": lambda r: growth(r.search, cash),
        "steady": lambda r: min(r.early, r.search.profit - r.early),
        "calmar": lambda r: growth(r.search, cash) / max(r.search.fall / cash, 1e-9),
        "fall": lambda r: -r.search.fall,
    }
    if by == "mix":
        points = dict.fromkeys((r.number for r in rows), 0)
        for name in ("growth", "steady", "calmar", "fall"):
            for place, row in enumerate(sorted(rows, key=lambda r: (-scores[name](r), r.number))):
                points[row.number] += place
        score = lambda r: -points[r.number]  # noqa: E731
    else:
        score = scores[by]
    gain_first = by in ("calmar", "fall", "mix")  # little risk is no use without a gain

    def key(row: Row) -> tuple:
        s = row.search
        enough, gains = s.played >= drop.FEWEST, s.profit > 0 or not gain_first
        return enough, s.played > 0, gains, score(row), s.profit, -row.number

    return sorted(rows, key=key, reverse=True)
