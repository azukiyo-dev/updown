"""What orders waiting in the book would have earned, on the recorded markets."""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import sqlite3
import time
from collections.abc import Mapping
from concurrent.futures import ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool
from dataclasses import asdict
from pathlib import Path
from typing import ClassVar

import aiohttp

from updown import backtest, rules
from updown.more import queue_sim as sim
from updown.more.queue_options import Choices
from updown.more.queue_report import report
from updown.more.service import Service
from updown.store import Store

log = logging.getLogger("updown.more")
EVERY = 60  # seconds between two looks for new markets
SETTLE = 90  # seconds after its end before a market is replayed
BATCH = 100  # markets replayed at once


class Queue(Service):
    name: ClassVar[str] = "queue"
    title: ClassVar[str] = "Queue"
    about: ClassVar[str] = "What an order waiting in the book would have earned."

    def __init__(self, folder: Path, recording: Path, demo: bool = False):
        super().__init__(folder, recording, demo)
        saved = self.load("choices.json")
        self.choices = Choices(saved.get("coin", ""), saved.get("numbers"), saved.get("yours"))
        kept = self.load("results.json")
        self.key: str = kept.get("key", "")  # the numbers that gave what is in `done`
        self.done: dict[str, dict] = kept.get("markets", {})
        self.clock = time.time
        self.computing = False
        self.pool: ProcessPoolExecutor | None = None
        self._lock = asyncio.Lock()
        self._wake = asyncio.Event()
        self._job: asyncio.Task | None = None  # in the demo, without Start
        self._report: tuple[list[dict], float] | None = None

    async def work(self, session: aiohttp.ClientSession) -> None:
        while True:
            self._wake.clear()
            await self.compute()
            with contextlib.suppress(asyncio.TimeoutError):
                await asyncio.wait_for(self._wake.wait(), EVERY)

    async def compute(self) -> None:
        """Replay the markets that are not done yet."""
        async with self._lock:
            self.computing = True
            try:
                while await self._replay_some():
                    pass
            finally:
                self.computing = False

    async def _replay_some(self) -> bool:
        series = self._series()
        if not series:
            self.problem = "Nothing is recorded yet. updown records every market while it runs."
            return False
        coin = self._coin(series)
        key = self._forget_if_changed(coin)
        todo = self._todo(coin)
        if not todo:
            self.problem = ""
            return False
        minutes = todo[0][0]
        starts = [start for length, start in todo if length == minutes][:BATCH]
        orders, options = self.choices.orders(), self.choices.options(coin)
        path = str(self.recording)
        rows = await self.apart(sim.replay, path, coin, minutes, starts, orders, options)
        if key == self.key:  # else the numbers changed meanwhile
            self.done |= {f"{row['minutes']}:{row['start']}": row for row in rows}
            self._report = None
            self.save("results.json", {"key": key, "markets": self.done})
            self.learned()
        return True

    async def apart(self, work, *args):
        """Heavy work goes to another process, so that the page stays alive."""
        if self.pool is None:
            self.pool = backtest.new_pool()
        try:
            return await asyncio.get_running_loop().run_in_executor(self.pool, work, *args)
        except BrokenProcessPool:
            self.pool = None
            raise

    def _series(self) -> list[dict]:
        if not Path(self.recording).exists():
            return []
        try:
            store = Store(self.recording, read_only=True)
            try:
                return store.series()
            finally:
                store.close()
        except sqlite3.Error:
            return []

    def _coin(self, series: list[dict]) -> str:
        """The one that was chosen, when it is recorded."""
        coins = sorted({one["asset"] for one in series})
        if self.choices.coin in coins:
            return self.choices.coin
        if "btc" in coins or not coins:
            return "btc"
        return coins[0]

    def _forget_if_changed(self, coin: str) -> str:
        """What was computed with other numbers is not shown with these."""
        orders = [asdict(order) for order in self.choices.orders()]
        key = json.dumps([coin, asdict(self.choices.options(coin)), orders])
        if key != self.key:
            self.key, self.done, self._report = key, {}, None
        return key

    def _todo(self, coin: str) -> list[tuple[int, int]]:
        """(minutes, start) of the finished markets not replayed yet, the oldest first."""
        store = Store(self.recording, read_only=True)
        try:
            until = self.clock() - SETTLE
            found = [
                (market.start, minutes)
                for minutes in rules.MINUTES
                for market in store.markets(coin, minutes)
                if market.winner and market.end <= until
            ]
        finally:
            store.close()
        return [
            (minutes, start)
            for start, minutes in sorted(found)
            if f"{minutes}:{start}" not in self.done
        ]

    def view(self, query: Mapping[str, str]) -> dict:
        series = self._series()
        coin = self._coin(series)
        if series:
            self._forget_if_changed(coin)
        if self.demo:
            self._look()
        if self._report is None:
            self._report = report(self.done.values(), self.choices.orders())
        orders, best = self._report
        total = sum(one["markets"] for one in series if one["asset"] == coin)
        replayed = [row for row in self.done.values() if row["results"] is not None]
        return {
            **({"demo": "recording"} if self.demo else {}),
            "coin": coin,
            "coins": sorted({one["asset"] for one in series}),
            "options": self.choices.shown(coin),
            "yours": self.choices.yours,
            "changed": self.choices.touched(coin),
            "computing": self.computing,
            "done": len(self.done),
            "total": max(total, len(self.done)),
            "left_out": len(self.done) - len(replayed),
            "no_trades": sum(not row["trades"] for row in replayed),
            "orders": orders,
            "best": best,
        }

    async def act(self, data: dict) -> dict:
        series = self._series()
        coin = self._coin(series)
        if data.get("action") == "reset":
            self.choices = Choices(self.choices.coin)
        elif data.get("action") == "options":
            coins = {one["asset"] for one in series}
            self.choices = self.choices.changed(data.get("options"), coin, coins)
        else:
            raise ValueError("Nothing to do")
        self.save("choices.json", self.choices.saved())
        if series:
            self._forget_if_changed(self._coin(series))
        self._report = None
        self._wake.set()
        if self.demo:
            self._look()
        return {"done": True}

    def _look(self) -> None:
        """The demo has no Start: its recording is replayed when the page is looked at."""
        if self._job is None or self._job.done():
            with contextlib.suppress(RuntimeError):  # nothing runs yet
                loop = asyncio.get_running_loop()
                self._job = loop.create_task(self._once())

    async def _once(self) -> None:
        try:
            await self.compute()
        except Exception:
            log.exception("queue")
            self.problem = "Something went wrong, see the terminal."

    async def close(self) -> None:
        await super().close()
        if self._job:
            self._job.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._job
            self._job = None
        if self.pool:
            self.pool.shutdown(wait=False, cancel_futures=True)
            self.pool = None
