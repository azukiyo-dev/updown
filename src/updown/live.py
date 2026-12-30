"""Follow the live markets: open each one before it starts, and write its result."""

from __future__ import annotations

import asyncio
import logging
import time

import aiohttp

from updown import rules
from updown.board import BEAT, Board, Round
from updown.feeds import gamma
from updown.feeds.books import LiveBook
from updown.feeds.coins import Binance, Oracle

log = logging.getLogger("updown.live")
AHEAD = 15  # seconds before the start
AVERAGE_WAIT = 12  # seconds for the official average to arrive
OFFICIAL_WAIT = 1200  # seconds for the official result


class Live:
    def __init__(self, board: Board):
        self.board = board
        self.oracle = Oracle(board.prices)
        self.binance = Binance(board.prices)
        self._tasks: set[asyncio.Task] = set()

    async def run(self) -> None:
        timeout = aiohttp.ClientTimeout(total=10)
        async with aiohttp.ClientSession(timeout=timeout) as self.session:
            jobs = [self.oracle.run(), self.binance.run(), self._beat()]
            jobs += [self._follow(asset, minutes) for asset, minutes in self.board.series]
            try:
                await asyncio.gather(*jobs)
            finally:
                for task in list(self._tasks):
                    task.cancel()

    def _start(self, job) -> asyncio.Task:
        task = asyncio.create_task(job)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        return task

    async def _beat(self) -> None:
        while True:
            started = time.monotonic()
            self.board.beat()
            await asyncio.sleep(max(0.02, BEAT - (time.monotonic() - started)))

    async def _follow(self, asset: str, minutes: int) -> None:
        start = rules.current_start(minutes, time.time())
        while True:
            await asyncio.sleep(max(0, start - AHEAD - time.time()))
            market = await gamma.wait_for(self.session, asset, minutes, start)
            if market is None:
                self.board.problem = "Polymarket does not answer. Next try in a moment."
                start = rules.current_start(minutes, time.time())
                continue
            self.board.problem = ""
            if time.time() < market.start:
                market.strike = None  # measured here at the start
            self._start(self._play(self.board.open(market, LiveBook(market.up_token))))
            start += minutes * 60

    async def _play(self, r: Round) -> None:
        market = r.market
        feed = asyncio.create_task(r.source.run())
        try:
            await asyncio.sleep(market.end + 0.5 - time.time())
        finally:
            feed.cancel()
        self._fill(r)
        winner = await self._result(r)
        log.info("%s: %s", market.slug, winner or "no result")
        self.board.finish(r, winner)

    def _fill(self, r: Round) -> None:
        """Put the prices that arrived during the market on its tape."""
        m = r.market
        first, last = m.start - 5, m.end
        r.tape.trades = r.source.trades
        arrivals = self.oracle.arrivals[m.asset]
        r.tape.oracle = [a for a in arrivals if first <= a[0] <= last]
        prices = self.board.prices[m.asset]
        seconds = sorted(s for s in prices.binance if first <= s < last)
        r.tape.binance = [(s + 0.999, prices.binance[s]) for s in seconds]
        self.oracle.arrivals[m.asset] = [a for a in arrivals if a[0] > time.time() - 1000]

    async def _result(self, r: Round) -> str | None:
        market, limit = r.market, r.market.end + AVERAGE_WAIT
        prices = self.board.prices[market.asset]
        while time.time() < limit and market.end not in prices.official:
            await asyncio.sleep(0.25)
        winner = self.board.result_of(market)
        limit = market.end + OFFICIAL_WAIT
        while winner is None and time.time() < limit:
            await asyncio.sleep(20)
            winner = await gamma.result(self.session, market)
        return winner
