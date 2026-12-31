"""Play strategies on recorded markets."""

from __future__ import annotations

import os
import threading
from collections.abc import Callable, Iterable, Iterator
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from heapq import merge
from multiprocessing import parent_process

from updown.engine import Hand, Moment, Trader
from updown.fair import Prices
from updown.rules import ORDER_DELAY
from updown.store import Store
from updown.strategies import load, make
from updown.strategies.base import Setting, Strategy
from updown.tape import Tape

STRIKE_DELAY = 2.0  # the price to beat is published about two seconds after the start
BEFORE = 12  # markets seen before the one that is replayed
CHECK = 0.3  # the last part of the markets, shown apart


@dataclass(slots=True)
class Result:
    """What one strategy did on a list of markets."""

    strategy: Strategy
    trader: Trader
    markets: list[dict] = field(default_factory=list)  # the ones where it traded
    seen: int = 0

    def summary(self) -> dict:
        t = self.trader
        played = t.won + t.lost
        cut = round(self.seen * (1 - CHECK))
        spent = sum(m["spent"] for m in self.markets)
        days: dict[str, list[float]] = {}
        for m in self.markets:
            day = datetime.fromtimestamp(m["start"], timezone.utc).strftime("%Y-%m-%d")
            days.setdefault(day, []).append(m["profit"])
        return {
            "strategy": self.strategy.id,
            "name": self.strategy.name,
            "preset": self.strategy.preset,
            "settings": self.strategy.values,
            "seen": self.seen,
            "played": played,
            "won": t.won,
            "win_rate": t.won / played if played else None,
            "trades": t.trades,
            "profit": round(t.profit, 2),
            "return": t.profit / t.first_cash,
            "per_dollar": t.profit / spent if spent else None,
            "spent": round(spent, 2),
            "fees": round(t.fees, 2),
            "worst_fall": round(worst_fall(t.curve), 2),
            "checked": round(sum(m["profit"] for m in self.markets if m["index"] >= cut), 2),
            "days": [
                {"day": day, "profit": round(sum(p), 2), "markets": len(p)}
                for day, p in sorted(days.items())
            ],
            "curve": thin([[round(at), round(profit, 2)] for at, profit in t.curve]),
            "markets": self.markets,
        }


def worst_fall(curve: list[tuple[float, float]]) -> float:
    """The biggest drop from a top."""
    top = fall = 0.0
    for _, profit in curve:
        top = max(top, profit)
        fall = max(fall, top - profit)
    return fall


def thin(points: list, most: int = 400) -> list:
    if len(points) <= most:
        return points
    step = len(points) / most
    return [points[int(i * step)] for i in range(most)] + [points[-1]]


def events(tape: Tape) -> Iterator[tuple]:
    """Everything on a tape in the order it arrived: 0 oracle, 1 Binance, 2 book."""
    return merge(
        ((arrival, 0, (second, price)) for arrival, second, price in tape.oracle),
        ((at, 1, price) for at, price in tape.binance),
        ((book.time, 2, book) for book in tape.books),
        key=lambda event: event[:2],
    )


def _with_others(tape: Tape) -> Iterator[tuple]:
    """The same with the prices of the other coins: 3 oracle, 4 Binance."""
    names = [other.market.asset for other in tape.others]
    prices = (replace(other, books=[]) for other in tape.others)
    coins = (
        ((now, kind + 3, (name, value)) for now, kind, value in events(coin))
        for name, coin in zip(names, list(prices))
    )
    return merge(events(tape), *coins, key=lambda event: event[:2])


def play(
    tape: Tape,
    traders: list[Trader],
    prices: Prices,
    coins: dict[str, Prices] | None = None,
) -> None:
    """Send everything that happened in one market to the traders, in order. `coins` keeps
    the prices of the other coins from one market to the next."""
    market = replace(tape.market, strike=None, close=None, winner=None)
    coins = {} if coins is None else coins
    coins[market.asset] = prices
    book = None
    for now, kind, value in _with_others(tape) if tape.others else events(tape):
        if kind > 2:
            other = coins.setdefault(value[0], Prices())
            if kind == 3:
                other.add_oracle(*value[1])
            else:
                other.add_binance(now, value[1])
            continue
        if kind == 0:
            prices.add_oracle(*value)
        elif kind == 1:
            prices.add_binance(now, value)
        else:
            book = value
        if market.strike is None and now >= market.start + STRIKE_DELAY:
            market.strike = tape.market.strike
        if book is None or kind == 1 or now >= market.end:
            continue
        moment = Moment(market, now, book, prices, coins)
        for trader in traders:
            trader.tick(moment)


def run(
    tapes: Iterable[Tape],
    strategies: list[Strategy],
    cash: float = 1000.0,
    on_step: Callable[[int], None] | None = None,
    delay: float = ORDER_DELAY,
) -> list[Result]:
    results = [Result(s, Trader(s, cash, delay=delay)) for s in strategies]
    traders = [r.trader for r in results]
    prices, coins = Prices(), {}
    for index, tape in enumerate(tapes):
        play(tape, traders, prices, coins)
        for result in results:
            result.seen += 1
            hand = result.trader.hands.get(tape.market.slug)
            profit = result.trader.settle(tape.market, tape.market.end)
            result.strategy.finished(tape.market)
            if profit is not None:
                result.markets.append(
                    {
                        "index": index,
                        "start": tape.market.start,
                        "winner": tape.market.winner,
                        "side": side_of(hand),
                        "orders": hand.entries,
                        "sold": hand.side is None,
                        "price": round(hand.spent / hand.bought, 4) if hand.bought else None,
                        "spent": round(hand.spent + hand.pairs, 2),
                        "profit": round(profit, 2),
                    }
                )
        if on_step:
            on_step(index + 1)
    return results


def side_of(hand: Hand) -> str:
    """What was played in a market: "up", "down" or "both"."""
    return "both" if hand.pairs or hand.both else hand.last_side


@dataclass(frozen=True, slots=True)
class Job:
    """A backtest that another process can do."""

    path: str
    asset: str
    minutes: int
    first: int
    last: int
    strategies: tuple[str, ...]
    cash: float = 1000.0
    folder: str | None = None


def work(job: Job) -> list[dict]:
    known = load(job.folder)
    store = Store(job.path, read_only=True)
    try:
        strategies = [make(text, known) for text in job.strategies]
        others = any(s.all_coins() for s in strategies)
        tapes = store.tapes(job.asset, job.minutes, job.first, job.last, others=others)
        results = run(tapes, strategies, job.cash)
        return [r.summary() for r in results]
    finally:
        store.close()


def run_many(job: Job, pool: ProcessPoolExecutor) -> list[dict]:
    """Share the strategies between the processes, and give the results in the same order."""
    texts = job.strategies
    size = max(1, -(-len(texts) // workers()))
    parts = [replace(job, strategies=texts[i : i + size]) for i in range(0, len(texts), size)]
    return [summary for part in pool.map(work, parts) for summary in part]


def values_around(setting: Setting, value: float, count: int) -> list[float]:
    """Values of a setting around the current one, a sixth of its range on each side."""
    reach = max((setting.high - setting.low) / 6, setting.step * (count // 2))
    low, high = max(setting.low, value - reach), min(setting.high, value + reach)
    steps = {round((low + (high - low) * i / (count - 1)) / setting.step) for i in range(count)}
    steps.add(round(value / setting.step))
    found = sorted({round(step * setting.step, 6) for step in steps})
    return [v for v in found if setting.low <= v <= setting.high]


def new_pool() -> ProcessPoolExecutor:
    return ProcessPoolExecutor(workers(), initializer=_follow_parent)


def _follow_parent() -> None:
    """End with the main program, even when it was closed the hard way."""

    def wait() -> None:
        parent_process().join()
        os._exit(0)

    threading.Thread(target=wait, daemon=True).start()


def workers() -> int:
    return max(1, min(8, (os.cpu_count() or 2) - 1))


def replay(
    tape: Tape, strategy: Strategy, cash: float = 1000.0, before: Iterable[Tape] = ()
) -> dict:
    """One market in detail: the prices, the fair price and every order.

    `before` are the markets just before, for the strategies that need some history."""
    prices = Prices()
    for earlier in before:
        warm = Trader(strategy, cash)
        play(earlier, [warm], prices)
        strategy.finished(earlier.market)
    notes: list[dict] = []
    trader = Trader(strategy, cash, on_event=notes.append)
    lines: list[dict] = []
    watch = _Watch(lines)
    play(tape, [trader, watch], prices)
    profit = trader.settle(tape.market, tape.market.end)
    m = tape.market
    return {
        "market": {
            "slug": m.slug, "asset": m.asset, "minutes": m.minutes, "start": m.start,
            "end": m.end, "strike": m.strike, "close": m.close, "winner": m.winner,
        },
        "lines": lines,
        "events": notes,
        "profit": None if profit is None else round(profit, 2),
    }  # fmt: skip


def replay_from(
    path: str, asset: str, minutes: int, start: int, text: str, cash: float, folder: str | None
) -> dict | None:
    """The same, reading the recording. Another process can do it."""
    store = Store(path, read_only=True)
    try:
        strategy = make(text, load(folder))
        others = strategy.all_coins()
        tape = store.tape(asset, minutes, start, others)
        if tape is None or tape.market.winner is None:
            return None
        first = start - BEFORE * minutes * 60
        before = list(store.tapes(asset, minutes, first, start - 1, others=others))
        return replay(tape, strategy, cash, before)
    finally:
        store.close()


class _Watch:
    """Writes one line per second during a replay."""

    def __init__(self, lines: list[dict]):
        self.lines = lines

    def tick(self, moment: Moment) -> None:
        second = int(moment.now)
        if self.lines and self.lines[-1]["time"] == second:
            return
        self.lines.append(line_of(moment))


def line_of(moment: Moment) -> dict:
    fair = moment.fair()
    return {
        "time": int(moment.now),
        "bid": moment.bid("up"),
        "ask": moment.ask("up"),
        "price": moment.price,
        "fair": round(fair.up, 4) if fair else None,
    }
