"""One run of the real bot: the checks before it starts, then the live markets."""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Callable

import aiohttp

from updown import rules
from updown.board import Board
from updown.desk import describe
from updown.engine import SMALLEST_STAKE, Moment
from updown.feeds import gamma
from updown.live import Live
from updown.market import Market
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


async def check_account(exchange: Polymarket, now: Callable[[], float] = time.time) -> float:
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
    if dollars < SMALLEST_STAKE:
        raise ValueError(f"There is only ${dollars:.2f} in the wallet")
    return dollars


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


class Session:
    def __init__(self, trader: RealTrader, series: tuple[str, int], journal: Journal, real: bool):
        self.trader, self.series, self.journal, self.real = trader, series, journal, real
        self.seat = Seat(trader, series)
        self.board = Board([series], self.seat)
        trader.on_event = self._write

    def _write(self, event: dict) -> None:
        self.journal.event(**{**event, "time": round(event["time"] * 1000)})
        words = [event["kind"], event.get("action"), event.get("side"), event.get("text")]
        log.info("%s", " ".join(str(word) for word in words if word))

    async def recover(self, session: aiohttp.ClientSession) -> None:
        """Read again the markets where an earlier run bought something."""
        trader, ledger = self.trader, self.trader.ledger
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
            trader.restore(market, rows)
            hand = trader.hands[slug]
            ledger.correct(slug, saved["spent"], hand.spent, max(0.0, -hand.money))
            if trader.clock() > market.end:
                market.winner = await gamma.result(session, market)
                trader.settle(market, trader.clock())
        trader.first_cash = trader.capital

    def state(self, status: str = "running", reason: str = "") -> dict:
        moment, now = self.seat.moment, self.trader.clock()
        market, feeds = None, {}
        if moment:
            m, prices = moment.market, moment.prices
            market = {
                "slug": m.slug, "asset": m.asset, "minutes": m.minutes,
                "start": m.start * 1000, "end": m.end * 1000,
            }  # fmt: skip
            feeds["book"] = round((now - moment.book.time) * 1000)
            if prices.oracle:
                feeds["oracle"] = round((now - max(prices.oracle)) * 1000)
        strategy = describe(self.trader)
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
            "market": market,
            "feeds": feeds,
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
            if self.journal.asked_to_stop():
                return "Stopped from the page"
            if self.trader.halted and not self.trader.busy:
                return self.trader.halted
            done, _ = await asyncio.wait([live], timeout=1)
            if done:
                live.result()
                return "The live data stopped"

    async def _last_answers(self) -> None:
        asking = [task for task in self.trader.asking.values() if not task.done()]
        if asking:
            await asyncio.wait(asking, timeout=LAST_ANSWER)


def summary(trader: RealTrader, series: tuple[str, int], dollars: float) -> list[str]:
    strategy, most = trader.strategy, trader.ledger.limits
    changed = ", ".join(f"{k} {v:g}" for k, v in strategy.values.items())
    name = strategy.name + (f" ({strategy.preset})" if strategy.preset else "")
    return [
        f"Strategy   {name} on {rules.ASSETS[series[0]]}, {series[1]} minutes",
        f"Settings   {changed}",
        f"Money      ${dollars:.2f}",
        f"Limits     ${most.order:g} per order, ${most.market:g} per market, "
        f"${most.day:g} per day, ${most.loss:g} lost per day",
        f"Today      ${trader.ledger.spent:.2f} spent, ${trader.ledger.lost:.2f} lost",
    ]
