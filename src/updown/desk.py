"""The paper bots: strategies that play the live markets with pretend money."""

from __future__ import annotations

import json
import logging
import os
import time
from collections import deque
from collections.abc import Callable
from pathlib import Path

from updown import rules
from updown.backtest import thin
from updown.engine import Moment, Trader
from updown.market import Market
from updown.strategies import make
from updown.strategies.base import Strategy

log = logging.getLogger("updown.desk")
EVENTS = 200
PAST = 50  # finished markets a new bot hears about


def describe(t: Trader) -> dict:
    """A trader, as the Bots page shows it."""
    holds = [
        {
            "market": slug,
            "side": side,
            "shares": round(shares, 2),
            "price": round(hand.paid[side] / shares, 4),
        }
        for slug, hand in t.hands.items()
        for side, shares in hand.shares.items()
        if shares
    ]
    return {
        "id": t.strategy.id,
        "name": t.strategy.name,
        "about": t.strategy.about,
        "preset": t.strategy.preset,
        "kind": "price",
        "settings": t.strategy.values,
        "first_cash": t.first_cash,
        "cash": round(t.cash, 2),
        "profit": round(t.profit, 2),
        "fees": round(t.fees, 2),
        "trades": t.trades,
        "won": t.won,
        "lost": t.lost,
        "open": holds,
        "orders": [],
        "curve": [[at, round(profit, 2)] for at, profit in thin(t.curve, 300)],
    }


class Bot:
    def __init__(self, number: int, text: str, asset: str, minutes: int, trader: Trader):
        self.number, self.text, self.asset, self.minutes = number, text, asset, minutes
        self.trader = trader
        self.started = time.time()
        self.paused = False
        self.events: deque[dict] = deque(maxlen=EVENTS)
        trader.on_event = self.events.append

    def state(self) -> dict:
        return {
            "id": f"paper-{self.number}",
            "bot": "paper",
            "mode": "paper",
            "status": "paused" if self.paused else "running",
            "asset": self.asset,
            "minutes": self.minutes,
            "started": self.started,
            "strategy": describe(self.trader),
        }


class Desk:
    """Starts, stops and remembers the paper bots."""

    def __init__(
        self, path: Path, known: dict[str, type[Strategy]], clock: Callable[[], float] = time.time
    ):
        self.path, self.known, self.clock = path, known, clock
        self.bots: list[Bot] = []
        self._past: dict[tuple[str, int], deque[Market]] = {}
        self._load()

    def add(self, text: str, asset: str, minutes: int, cash: float = 1000.0) -> Bot:
        if asset not in rules.ASSETS or minutes not in rules.MINUTES:
            raise ValueError(f"No market for {asset} {minutes} minutes")
        if not 10 <= cash <= 1_000_000:
            raise ValueError("The money must be between 10 and 1000000 dollars")
        strategy = make(text, self.known)
        if minutes not in strategy.minutes:
            raise ValueError(f"{strategy.name} does not play markets of {minutes} minutes")
        number = max((b.number for b in self.bots), default=0) + 1
        bot = Bot(number, text, asset, minutes, Trader(strategy, cash))
        bot.started = self.clock()
        for market in self._past.get((asset, minutes), []):
            strategy.finished(market)
        self.bots.append(bot)
        self.save()
        return bot

    def get(self, number: int) -> Bot | None:
        return next((b for b in self.bots if b.number == number), None)

    def remove(self, number: int) -> bool:
        bot = self.get(number)
        if bot:
            self.bots.remove(bot)
            self.save()
        return bot is not None

    def tick(self, moment: Moment) -> None:
        market = moment.market
        for bot in self.bots:
            if bot.asset != market.asset or bot.minutes != market.minutes:
                continue
            if moment.now < market.start and not bot.trader.strategy.before_opening:
                continue
            if bot.paused and market.slug not in bot.trader.hands:
                continue
            try:
                bot.trader.tick(moment)
            except Exception:
                log.exception("%s stopped", bot.trader.strategy.name)
                bot.paused = True

    def settle(self, market: Market) -> None:
        changed = False
        for bot in self.bots:
            if market.slug in bot.trader.hands:
                changed |= bot.trader.settle(market, self.clock()) is not None
        self.finished(market)
        if changed:
            self.save()

    def finished(self, market: Market) -> None:
        """Tell the strategies how a market ended. A bot added later hears about it too."""
        if market.winner is None:
            return
        series = (market.asset, market.minutes)
        self._past.setdefault(series, deque(maxlen=PAST)).append(market)
        for bot in self.bots:
            if (bot.asset, bot.minutes) == series:
                bot.trader.strategy.finished(market)

    def save(self) -> None:
        """Money in an open market counts for what it cost."""
        rows = []
        for b in self.bots:
            t = b.trader
            rows.append(
                {
                    "number": b.number, "text": b.text, "asset": b.asset, "minutes": b.minutes,
                    "started": b.started, "paused": b.paused, "cash": t.capital,
                    "first_cash": t.first_cash, "fees": t.fees, "trades": t.trades, "won": t.won,
                    "lost": t.lost, "curve": thin(t.curve, 1000), "events": list(b.events),
                }
            )  # fmt: skip
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fresh = self.path.with_suffix(".tmp")
        fresh.write_text(json.dumps(rows), encoding="utf-8")
        os.replace(fresh, self.path)

    def _load(self) -> None:
        if not self.path.exists():
            return
        for row in json.loads(self.path.read_text(encoding="utf-8")):
            try:
                trader = Trader(make(row["text"], self.known), row["first_cash"])
            except ValueError as error:
                log.warning("A paper bot was left out: %s", error)
                continue
            for key in ("cash", "fees", "trades", "won", "lost"):
                setattr(trader, key, row[key])
            trader.curve = [tuple(point) for point in row["curve"]]
            bot = Bot(row["number"], row["text"], row["asset"], row["minutes"], trader)
            bot.started, bot.paused = row["started"], row["paused"]
            bot.events.extend(row["events"])
            self.bots.append(bot)
