"""The search and the check asked by the page: one of them at a time, in their own
processes, so that the page stays alive and other tests still work."""

from __future__ import annotations

import asyncio
import logging
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from updown import backtest
from updown.search import luck, report
from updown.search.check import check
from updown.search.find import Plan, Row, Search, holds
from updown.strategies.base import Strategy

log = logging.getLogger("updown.search")
MOST_TRIES = 200_000
SHOWN = 20  # results sent to the page
APART = 1.0  # seconds between two orderings of the results while it runs, at least
SLOWER = 10  # and never more than a tenth of the time on a very long list


class Jobs:
    def __init__(self, recording: Path, folder: Path, strategies: str | None):
        self.recording, self.searches = str(recording), folder / "searches"
        self.strategies = strategies
        self.busy: str | None = None  # "search" or "check"
        self.search: Search | None = None
        self.task: asyncio.Task | None = None
        self.file: Path | None = None
        self.problem: str | None = None
        self.rows: list[dict] = []
        self.listed, self.apart = 0.0, APART
        self.pool: ProcessPoolExecutor | None = None

    def _claim(self, job: str) -> None:
        if self.busy:
            stop = " or stop it" if self.busy == "search" else ""
            raise ValueError(f"A {self.busy} is running, wait for it to end{stop}")
        self.busy = job

    def _processes(self) -> ProcessPoolExecutor:
        if self.pool is None:
            self.pool = backtest.new_pool()
        return self.pool

    def _drop_processes(self) -> None:
        if self.pool:
            self.pool.shutdown(wait=False, cancel_futures=True)
            self.pool = None

    async def start(self, job: backtest.Job, tries: int, vary: list[str] | None = None) -> None:
        """Search in the background. `job` says the strategy, the market and the money."""
        if not 1 <= tries <= MOST_TRIES:
            raise ValueError(f"The number of tries must be between 1 and {MOST_TRIES}")
        self._claim("search")
        try:
            plan = Plan(
                self.recording, job.asset, job.minutes, job.strategies[0], job.cash,
                self.strategies, vary=vary, tries=tries,
            )  # fmt: skip
            search = await asyncio.to_thread(Search, plan)
            file = await asyncio.to_thread(report.new_file, search, self.searches)
        except BaseException:
            self.busy = None
            raise
        self.search, self.file, self.problem, self.rows = search, file, None, []
        self.listed, self.apart = 0.0, APART
        self.task = asyncio.create_task(self._run(search, file))

    async def _run(self, search: Search, file: Path) -> None:
        try:
            await asyncio.to_thread(self._search, search, file)
        except Exception as problem:  # a mistake in a strategy, or a process that died
            log.exception("The search failed")
            self.problem = str(problem) or type(problem).__name__
            self._drop_processes()
        finally:
            self.busy = None

    def _search(self, search: Search, file: Path) -> None:
        try:
            search.run(self._processes(), backtest.workers(), self._list)
        finally:
            self.apart = 0.0  # order one last time, whatever the pace
            self._list(search)
            if search.done:
                report.save(search, file)

    def _list(self, search: Search) -> None:
        """Order the results here, not in the loop that answers the page."""
        started = time.monotonic()
        if started - self.listed >= self.apart:
            self.rows = [_told(search, row, same) for row, same in search.best(SHOWN)]
            self.listed = time.monotonic()
            self.apart = max(APART, SLOWER * (self.listed - started))

    def stop(self) -> None:
        if self.search:
            self.search.stop()

    def state(self) -> dict:
        search = self.search
        running = bool(self.task and not self.task.done())
        if search is None:
            return {"running": running, "busy": self.busy, "search": None}
        plan = search.plan
        return {
            "running": running,
            "busy": self.busy,
            "search": {
                "asset": plan.asset,
                "minutes": plan.minutes,
                "cash": plan.cash,
                "strategy": search.start.id,
                "name": search.start.name,
                "total": search.total,
                "done": search.done,
                "dropped": search.dropped,
                "left": search.left() if running else None,
                "searched": search.markets_searched,
                "checked": search.markets_checked,
                "stopped": search.stopped,
                "problem": self.problem,
                "file": self.file.name if search.done and not running else None,
                "rows": self.rows,
            },
        }

    async def check(self, job: backtest.Job, start: Strategy) -> dict:
        self._claim("check")
        try:
            reports = await asyncio.to_thread(
                check, self.recording, job.asset, job.minutes, start, [start.values], job.cash,
                luck.DRAWS, self.strategies, self._processes(), backtest.workers(),
            )  # fmt: skip
            return reports[0]
        finally:
            self.busy = None

    async def close(self) -> None:
        self.stop()
        if self.task:
            await self.task
        self._drop_processes()


def _told(search: Search, row: Row, same: int) -> dict:
    now = search.start.values
    return {
        "values": row.values,
        "changes": {key: value for key, value in row.values.items() if value != now[key]},
        "search": {"profit": round(row.search.profit, 2), "played": row.search.played},
        "check": {"profit": round(row.check.profit, 2), "played": row.check.played},
        "holds": holds(row, search.cash),
        "same": same,
    }
