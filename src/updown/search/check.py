"""Play the settings to check, on their coin and on the others, then test the results.

Every market starts with the same money, so that the markets can be compared and drawn
again in any order.
"""

from __future__ import annotations

from concurrent.futures import Executor
from dataclasses import replace
from math import ceil

from updown.search import luck
from updown.search.find import SEARCH, Row, Search, cut_at, markets
from updown.search.measure import Job, measure
from updown.store import Store
from updown.strategies.base import Strategy

KEPT_AT_LEAST = 0.5  # of the gain per market, from the first part to the last one


def verify(
    search: Search,
    count: int | None,
    pool: Executor | None = None,
    workers: int = 1,
    draws: int = 3000,
) -> list[Row]:
    """Test the best results that made money on both parts, all of them without a count."""
    plan = search.plan
    found = search.ranked() if count is None else [r for r, _ in search.best(search.total)]
    rows = [r for r in found if r.search.profit > 0 and r.check.profit > 0][:count]
    if not rows:
        return []
    reports = check(
        plan.path, plan.asset, plan.minutes, search.start, [r.values for r in rows], search.cash,
        draws, plan.folder, pool, workers, plan.days, plan.hours,
    )  # fmt: skip
    for row, told in zip(rows, reports):
        row.checks = {
            "verdict": told["verdict"],
            "score": told["score"],
            "passes": passes(row, told),
            "strong": " / ".join(told["strong"]),
            "weak": " / ".join(told["weak"]),
        }
    return rows


def passes(row: Row, told: dict) -> str:
    """ "yes" when the verdict is good and the last part kept up, or what fails."""
    if told["verdict"] != "holds":
        failed = [t["name"].lower() for t in told["tests"] if t["passed"] is False]
        return ", ".join(failed) or told["title"].lower()
    s, c = row.search, row.check
    if c.markets and c.profit / c.markets < KEPT_AT_LEAST * s.profit / s.markets:
        return "the last part made less than half as much per market"
    return "yes"


def check(
    path: str,
    asset: str,
    minutes: int,
    start: Strategy,
    settings: list[dict[str, float]],
    cash: float,
    draws: int = luck.DRAWS,
    folder: str | None = None,
    pool: Executor | None = None,
    workers: int = 1,
    days: str | None = None,
    hours: str | None = None,
) -> list[dict]:
    """One report for each of the settings."""
    starts = markets(path, asset, minutes, days, hours)
    if not starts:
        raise ValueError("No recorded market of this kind")
    store = Store(path, read_only=True)
    try:
        others = [
            s["asset"] for s in store.series() if s["minutes"] == minutes and s["asset"] != asset
        ]
    finally:
        store.close()
    size = max(1, ceil(len(settings) / workers))
    chunks = [tuple(settings[i : i + size]) for i in range(0, len(settings), size)]
    job = Job(
        path, asset, minutes, start.id, start.preset, (), tuple(starts), cash,
        fixed=True, records=True, folder=folder,
    )  # fmt: skip
    jobs = [replace(job, settings=chunk) for chunk in chunks]
    for other in others:
        there = tuple(markets(path, other, minutes, days, hours))
        short = replace(job, asset=other, starts=there, records=False)
        jobs += [replace(short, settings=chunk) for chunk in chunks]
    played = pool.map(measure, jobs) if pool else map(measure, jobs)
    tallies = [tally for part in played for tally in part]

    count = len(settings)
    reports = []
    for number, mine in enumerate(tallies[:count]):
        coins = {}
        for place, other in enumerate(others, 1):
            tally = tallies[place * count + number]
            if tally.search.markets:
                coins[other] = (tally.search.profit, tally.search.played)
        cut = cut_at(len(starts), SEARCH)
        reports.append(luck.report(mine.records, coins, draws, cut))
    return reports
