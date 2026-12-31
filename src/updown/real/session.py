"""One run of the real bot: the checks before it starts, then the live markets."""

from __future__ import annotations

import asyncio
import logging
import os
import sys
import time
from collections import deque
from collections.abc import Callable

import aiohttp

from updown import rules, watch
from updown.board import Board
from updown.desk import describe
from updown.engine import SMALLEST_STAKE, Moment
from updown.fair import Prices
from updown.feeds import gamma
from updown.live import Live
from updown.market import Market
from updown.real.detect import makes_pairs
from updown.real.exchange import Polymarket, clean
from updown.real.trader import RealTrader
from updown.runs import Journal

log = logging.getLogger("updown.real")
REGION = "https://polymarket.com/api/geoblock"
PHRASE = "trade real money"
CLOCK_ERROR = 2.0  # seconds
LAST_ANSWER = 10  # seconds given to the last order when the bot stops


async def check_region(session: aiohttp.ClientSession) -> None:
    """Polymarket says from which places it can be used. Without a clear yes, stop."""
    try:
        async with session.get(REGION) as answer:
            found = await answer.json(content_type=None) if answer.status == 200 else None
    except (aiohttp.ClientError, asyncio.TimeoutError, ValueError):
        found = None
    if not isinstance(found, dict) or not isinstance(found.get("blocked"), bool):
        raise ValueError("Could not check that Polymarket accepts orders from here")
    if found["blocked"]:
        raise ValueError("Polymarket does not accept orders from where you are")


async def check_account(
    exchange: Polymarket,
    now: Callable[[], float] = time.time,
    smallest: float = SMALLEST_STAKE,
) -> float:
    """Return the dollars of the wallet, or explain what is wrong."""
    try:
        await exchange.connect()
        gap = abs(await exchange.clock() - now())
        dollars, allowed = await exchange.money()
    except Exception as problem:
        raise ValueError(f"The account could not be read: {clean(problem)}") from None
    if gap > CLOCK_ERROR:
        raise ValueError(f"The clock of this computer is wrong by {gap:.0f} seconds")
    if not allowed:
        raise ValueError("Trade once on the site first: the wallet is not ready to trade")
    if dollars < smallest:
        raise ValueError(f"There is only ${dollars:.2f} in the wallet")
    return dollars


def at_a_terminal() -> bool:
    """Whether a person can type. On Windows the empty input also calls itself a terminal,
    and a question asked there waits for ever."""
    if not sys.stdin.isatty():
        return False
    if os.name != "nt":
        return True
    import ctypes
    import msvcrt

    handle = ctypes.c_void_p(msvcrt.get_osfhandle(sys.stdin.fileno()))
    return bool(ctypes.windll.kernel32.GetConsoleMode(handle, ctypes.byref(ctypes.c_uint32())))


def confirm(ask: Callable[[str], str], lines: list[str]) -> None:
    print("\n".join(lines))
    if ask(f'This sends real orders. Type "{PHRASE}" to start: ').strip() != PHRASE:
        raise ValueError("Not started")


class Seat:
    """Gives the live markets to one trader, where the Board expects a desk."""

    def __init__(self, trader: RealTrader, series: tuple[str, int]):
        self.trader, self.series = trader, series
        self.moment: Moment | None = None
        self._ready: dict[str, asyncio.Task] = {}

    def tick(self, moment: Moment) -> None:
        market = moment.market
        if (market.asset, market.minutes) != self.series:
            return
        if market.slug not in self._ready:
            self._ready = {market.slug: asyncio.create_task(self._prepare(market))}
        if moment.now >= market.start:
            self.moment = moment
        elif not self.trader.strategy.before_opening:
            return
        self.trader.tick(moment)

    async def _prepare(self, market: Market) -> None:
        try:
            await self.trader.exchange.prepare(market)
        except Exception as problem:
            log.warning("%s: %s", market.slug, clean(problem))

    def settle(self, market: Market) -> None:
        self.trader.settle(market, self.trader.clock())
        if market.winner:
            self.trader.strategy.finished(market)


class Session:
    def __init__(self, trader: RealTrader, series: tuple[str, int], journal: Journal, real: bool):
        self.trader, self.series, self.journal, self.real = trader, series, journal, real
        self.seat = Seat(trader, series)
        self.board = Board([series], self.seat)
        if trader.strategy.all_coins():
            self.board.prices |= {a: Prices() for a in rules.ASSETS if a != series[0]}
        self.recent: deque[dict] = deque(maxlen=5000)
        self._asked: dict[str, float] = {}  # when the order of a market was sent
        trader.on_event = self._write

    def _write(self, event: dict) -> None:
        if event["kind"] == "order":
            self._asked[event["market"]] = time.monotonic()
        elif event["kind"] == "fill" and event["market"] in self._asked:
            delay = time.monotonic() - self._asked.pop(event["market"])
            event = event | {"delay": round(delay * 1000)}
        self.recent.append(event)
        self.journal.event(**{**event, "time": round(event["time"] * 1000)})
        log.info("%s", watch.words(event))

    async def recover(self, session: aiohttp.ClientSession) -> None:
        """Read again the markets where an earlier run bought or split something."""
        await recover(self.trader, session)

    def state(self, status: str = "running", reason: str = "") -> dict:
        moment = self.seat.moment
        seen = watch.live(self.trader, moment, self.trader.clock()) if moment else {}
        strategy = describe(self.trader) | seen.get("strategy", {})
        strategy["id"] = self.trader.strategy.key
        strategy["curve"] = [[round(at * 1000), value] for at, value in strategy["curve"]]
        if status == "running" and self.trader.halted:
            status, reason = "halted", self.trader.halted
        return {
            "mode": "real" if self.real else "paper",
            "status": status,
            "reason": reason or None,
            "asset": self.series[0],
            "minutes": self.series[1],
            "market": seen.get("market"),
            "feeds": seen.get("feeds", {}),
            "limits": self.trader.ledger.used(),
            "strategies": [strategy],
        }

    async def run(self) -> None:
        reason = "Stopped from the terminal"
        try:
            timeout = aiohttp.ClientTimeout(total=10)
            async with aiohttp.ClientSession(timeout=timeout) as session:
                await self.recover(session)
            live = asyncio.create_task(Live(self.board).run())
            try:
                reason = await self._watch(live)
            finally:
                live.cancel()
                await self._last_answers()
        finally:
            self.journal.state(**self.state("halted" if self.trader.halted else "stopped", reason))

    async def _watch(self, live: asyncio.Task) -> str:
        while True:
            self.journal.state(**self.state())
            moment = self.seat.moment
            if moment and self.trader.clock() < moment.market.end:
                self.journal.point(**watch.point(moment))
            if self.journal.asked_to_stop():
                return "Stopped from the page"
            if self.trader.halted and not self.trader.busy:
                return self.trader.halted
            done, _ = await asyncio.wait([live], timeout=1)
            if done:
                live.result()
                return "The live data stopped"

    async def _last_answers(self) -> None:
        self.trader.stopping = True  # nothing more is sent, only the answers are awaited
        asking = [task for task in self.trader.asking.values() if not task.done()]
        if not asking:
            return
        _, late = await asyncio.wait(asking, timeout=LAST_ANSWER)
        if late:
            text = "Stopped before every answer came. Start again to look for them."
            log.warning(text)
            self.journal.event(kind="note", time=round(self.trader.clock() * 1000), text=text)


async def recover(trader: RealTrader, session: aiohttp.ClientSession) -> None:
    """Take back the open markets of the ledger, from what the account says."""
    ledger = trader.ledger
    for slug, saved in list(ledger.markets.items()):
        market = Market(
            saved["asset"], saved["minutes"], saved["start"],
            up_token=saved["up_token"], down_token=saved["down_token"],
            condition=saved["condition"],
        )  # fmt: skip
        try:
            rows = await trader.exchange.trades(market)
        except Exception as problem:
            raise ValueError(f"The account could not be read: {clean(problem)}") from None
        if bid := saved.get("bid"):  # it may still wait: cancel it, then count what it bought
            bought = await trader.exchange.leftover(market, bid)
            orders = {row.order for row in bought}
            rows = [row for row in rows if row.order not in orders] + bought
        trader.restore(market, rows, saved.get("pairs", []))
        hand = trader.hands[slug]
        pending = saved.get("pending")
        unsure = pending["pairs"] if pending and pending["action"] == "split" else 0.0
        spent = hand.spent + hand.pairs + unsure
        ledger.correct(slug, saved["spent"], spent, max(0.0, -hand.money) + unsure)
        if pending:
            trader.resume(market, pending)
        if trader.clock() > market.end:
            market.winner = await gamma.result(session, market)
            trader.settle(market, trader.clock())
    trader.first_cash = trader.capital


def summary(trader: RealTrader, series: tuple[str, int], dollars: float) -> list[str]:
    strategy, most = trader.strategy, trader.ledger.limits
    changed = ", ".join(f"{k} {v:g}" for k, v in strategy.values.items())
    name = strategy.name + (f" ({strategy.preset})" if strategy.preset else "")
    pairs = ["Pairs      it splits and merges through the relayer of Polymarket"]
    return [
        f"Strategy   {name} on {rules.ASSETS[series[0]]}, {series[1]} minutes",
        f"Settings   {changed}",
        f"Money      ${dollars:.2f}",
        f"Limits     ${most.order:g} per order, ${most.market:g} per market, "
        f"${most.day:g} per day, ${most.loss:g} lost per day",
        f"Today      ${trader.ledger.spent:.2f} spent, ${trader.ledger.lost:.2f} lost",
        *(pairs if makes_pairs(strategy) else []),
    ]
