"""Where Polymarket pays you to leave orders in the book. Nothing is ever ordered."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import ClassVar

import aiohttp

from updown.more import reward_rules as rules
from updown.more.reward_example import MARKETS, POOL, example_rows
from updown.more.service import Service

CYCLE = 300.0  # seconds between two looks at the books
REST = 15.0  # the shortest wait between two looks
PAUSE = 0.22  # between two requests
PAGE_PAUSE = 0.1  # between two pages of the list
PAGES = 18  # of the list, at most
LIST_EVERY = 3600  # seconds the list of markets is kept
HEADERS = {"User-Agent": "Mozilla/5.0"}


class _Missed(Exception):
    """A website did not give what was asked about one market."""


class Rewards(Service):
    name: ClassVar[str] = "rewards"
    title: ClassVar[str] = "Rewards"
    about: ClassVar[str] = "Where Polymarket pays you to leave orders in the book."
    pause, page_pause = PAUSE, PAGE_PAUSE

    def __init__(self, folder: Path, recording: Path, demo: bool = False):
        super().__init__(folder, recording, demo)
        # The temperatures that the Weather page has seen today, when it can tell.
        self.weather: Callable[[], Mapping[str, Mapping]] | None = None
        self.rows: list[dict] = []
        self.listed: list[rules.Reward] = []
        self.listed_at = 0.0
        self.markets, self.pool = 0, 0.0
        self.missed = 0  # markets that could not be read
        self.progress: list[int] | None = None  # markets read and to read

    async def work(self, session: aiohttp.ClientSession) -> None:
        while True:
            began = time.monotonic()
            await self.scan(session)
            await asyncio.sleep(max(REST, CYCLE - (time.monotonic() - began)))

    async def scan(self, session: aiohttp.ClientSession) -> None:
        """One look at the books of the markets that pay the most."""
        await self._list(session)
        chosen = rules.candidates(self.listed)
        now, rows, missed = time.time(), [], 0
        try:
            for number, reward in enumerate(chosen):
                self.progress = [number, len(chosen)]
                try:
                    row = await self._look(session, reward, now)
                except _Missed:
                    missed += 1
                else:
                    if row:
                        rows.append(row)
        finally:
            self.progress = None
        if missed and not rows:
            raise aiohttp.ClientError("No market could be read")
        self.rows = sorted(rows, key=lambda row: -row["exp_200"])
        self.missed = missed
        self.learned()

    async def _list(self, session: aiohttp.ClientSession) -> None:
        if self.listed and time.time() - self.listed_at < LIST_EVERY:
            return
        found, cursor = [], ""
        for _ in range(PAGES):
            where = {"next_cursor": cursor} if cursor else None
            status, data = await self._get(session, rules.REWARDS_URL, where, self.page_pause)
            if status != 200 or not isinstance(data, dict):
                break
            found += data.get("data") or []
            cursor = data.get("next_cursor") or ""
            if not cursor or cursor == "LTE=":
                break
        listed = [reward for reward in map(rules.read_reward, found) if reward]
        if listed:
            self.listed, self.listed_at = listed, time.time()
            self.markets, self.pool = len(listed), sum(reward.pool for reward in listed)
        if not self.listed:
            raise aiohttp.ClientError("No list of markets")

    async def _look(
        self, session: aiohttp.ClientSession, reward: rules.Reward, now: float
    ) -> dict | None:
        where = {"condition_ids": reward.condition}
        status, data = await self._get(session, rules.MARKETS_URL, where, self.pause)
        if status != 200:
            raise _Missed
        market = rules.read_market(data)
        if market is None:
            return None
        where = {"token_id": market.token}
        status, data = await self._get(session, rules.BOOK_URL, where, self.pause)
        if status not in (200, 404):  # 404: nobody has an order there yet
            raise _Missed
        alert = rules.weather_alert(market.title, self.weather()) if self.weather else ""
        return rules.line(reward, market, *rules.read_book(data), now, alert)

    async def _get(
        self, session: aiohttp.ClientSession, url: str, params: dict | None, pause: float
    ) -> tuple[int, object]:
        """The status and the answer, 0 when there was none."""
        status, data = 0, None
        try:
            async with session.get(url, params=params, headers=HEADERS) as answer:
                status = answer.status
                if status == 200:
                    data = await answer.json(content_type=None)
        except (aiohttp.ClientError, asyncio.TimeoutError, ValueError):
            status = 0
        await asyncio.sleep(pause)
        return status, data

    def view(self, query: Mapping[str, str]) -> dict:
        return {
            "rows": self.rows,
            "markets": self.markets,
            "pool": round(self.pool),
            "top10": round(sum(row["exp_200"] for row in self.rows[:10]), 1),
            "missed": self.missed,
            "progress": self.progress,
            "now": time.time(),
        }

    def example(self) -> None:
        self.rows = example_rows(time.time())
        self.markets, self.pool = MARKETS, POOL
        self.updated = time.time()
