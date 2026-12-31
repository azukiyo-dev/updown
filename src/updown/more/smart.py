"""Who wins on Polymarket, and what they buy now.

It follows the public trades of every wallet, finds how the markets ended, ranks the
wallets, replays the best ones with a delay and reads what they hold.
"""

from __future__ import annotations

import asyncio
import logging
import sqlite3
import time
from collections.abc import Mapping
from pathlib import Path
from typing import ClassVar

import aiohttp

from updown.more.service import Service
from updown.more.smart_money import (
    archive,
    detail,
    example,
    feed,
    positions,
    ranking,
    results,
    scores,
)
from updown.more.smart_money.limit import Limit, Limited
from updown.more.smart_money.store import Store
from updown.wallets.api import ApiError, Client
from updown.wallets.store import check_address

log = logging.getLogger("updown.more")

WATCH = 2.0  # seconds between two readings of the trades
RETRY_TRADES = 10
IDLE = 30  # seconds to wait when no market or wallet waits
EVERY = 20.0  # seconds between two rankings
LAST = "last.json"  # the last ranking, shown after a restart


class Smart(Service):
    name: ClassVar[str] = "smart"
    title: ClassVar[str] = "Smart money"
    about: ClassVar[str] = "Who wins on Polymarket, and what they buy now."

    def __init__(self, folder: Path, recording: Path, demo: bool = False):
        super().__init__(folder, recording, demo)
        self.store = Store(folder / "smart.db")
        last = self.load(LAST)
        self.counts = last.pop("counts", None) or self.store.counts()
        self.result = {**ranking.empty(), **last}
        self.live = feed.Live()
        self.phase = "at rest"
        self.new = 0  # trades learned since updown started
        self.refused = 0  # trades without a known side
        self.notes: dict[str, str] = {}  # what went wrong, by part
        self._refused_last: set = set()
        self._detail: tuple = ("", 0.0, None)

    def view(self, query: Mapping[str, str]) -> dict:
        wallet = query.get("wallet")
        lists = {} if wallet else {**self.result, "trades": self.live.lines}
        return {
            "phase": self.phase,
            "counts": self.counts,
            "new": self.new,
            "refused": self.refused,
            "disk": {"bytes": self.store.size(), "limit": archive.MOST_BYTES},
            "notes": [text for text in self.notes.values() if text],
            "least_trades": scores.LEAST_TRADES,
            "wallet": self._wallet(wallet) if wallet else None,
            **lists,
        }

    def _wallet(self, address: str) -> dict:
        address = check_address(address)
        known, at, found = self._detail
        if known != address or time.monotonic() - at > EVERY:
            found = detail.detail(self.store, address, self.result)
            self._detail = (address, time.monotonic(), found)
        return found

    def example(self) -> None:
        latest = example.fill(self.store, time.time())
        for start in range(0, len(latest), feed.SHOWN):
            self.live.add(latest[start:])
        self.new = len(latest)
        self.result = ranking.ranking(self.store)
        self.counts = self.store.counts()
        self.phase, self.updated = "following the trades", time.time()

    async def work(self, session: aiohttp.ClientSession) -> None:
        await asyncio.to_thread(self.store.prepare)
        self.notes.clear()
        client = Client(Limited(session, Limit()))
        parts = (
            self._watch(client),
            self._results(client),
            self._positions(client),
            self._rank(),
            self._archive(),
        )
        tasks = [asyncio.create_task(part) for part in parts]
        try:
            await asyncio.gather(*tasks)
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            self.phase = "at rest"
            self.notes.clear()

    async def _watch(self, client: Client) -> None:
        while True:
            try:
                found = await feed.read(client, self.store, int(time.time() * 1000))
            except ApiError as error:
                log.warning("%s", error)
                self.problem = "Polymarket does not answer about the trades. Next try in a moment."
                await asyncio.sleep(RETRY_TRADES)
                continue
            self.live.add(found.trades)
            self.new += found.new
            self.refused += len(found.refused - self._refused_last)
            self._refused_last = found.refused
            self.counts = {**self.counts, "trades": self.counts["trades"] + found.new}
            self.phase = "following the trades"
            self.learned()
            await asyncio.sleep(WATCH)

    async def _results(self, client: Client) -> None:
        while True:
            asked, failed = await results.ask(client, self.store)
            self._note("results", failed, "Some results could not be read, they are asked again.")
            await asyncio.sleep(0 if asked and not failed else IDLE)

    async def _positions(self, client: Client) -> None:
        while True:
            best = tuple(w["address"] for w in self.result["wallets"] if w["score"] > 0)
            done, failed = await positions.ask(
                client, self.store, None, best[: positions.BATCH], self._reading
            )
            self._note("positions", failed, "Some positions could not be read, next try later.")
            if not done:
                await asyncio.sleep(IDLE)

    def _reading(self, address: str) -> None:
        self.phase = f"reading the positions of {address[:6]}..."

    def _note(self, part: str, failed: int, text: str) -> None:
        self.notes[part] = text if failed else ""

    async def _rank(self) -> None:
        while True:
            started = time.monotonic()
            result = await asyncio.to_thread(ranking.ranking, self.store)
            counts = await asyncio.to_thread(self.store.counts)
            await asyncio.to_thread(self.save, LAST, {**result, "counts": counts})
            self.result, self.counts = result, counts
            # with a lot of trades it takes long: leave most of the time to the rest
            await asyncio.sleep(max(EVERY, 3 * (time.monotonic() - started)))

    async def _archive(self) -> None:
        while True:
            await asyncio.sleep(archive.EVERY)
            try:
                await asyncio.to_thread(self.store.forget_old_positions, time.time())
                await asyncio.to_thread(archive.move, self.store, time.time())
                self.notes["archive"] = ""
            except (sqlite3.Error, OSError) as error:
                log.exception("old trades")
                self.notes["archive"] = f"The old trades could not be compressed: {error}"
