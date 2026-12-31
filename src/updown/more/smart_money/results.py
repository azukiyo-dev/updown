"""Find how the markets ended. Without that no profit can be counted."""

from __future__ import annotations

import asyncio
import json
import time
from datetime import datetime, timezone

from updown.wallets.api import GAMMA_URL, ApiError

SURE = 0.99  # a side at this price after the end has won
BATCH = 25  # markets of one question
PAUSE, SLUG_PAUSE = 0.35, 0.3  # seconds, to leave room to the reading of the trades
MOST_SLUGS = 8  # markets of a batch asked one by one


def end_time(market: dict) -> int | None:
    text = market.get("endDate") or market.get("end_date_iso")
    if not isinstance(text, str) or len(text) < 19:
        return None
    try:
        moment = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return int(moment.timestamp())


def _list(value) -> list:
    """Some fields hold a list written as JSON text."""
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            return []
    return value if isinstance(value, list) else []


def resolve(market: dict, now: float) -> tuple[list | None, list | None]:
    """(what each side pays, present prices) of a market. The first is None while unknown.

    A finished Up or Down market is often still said open: the prices tell the result.
    """
    try:
        prices = [float(price) for price in _list(market.get("outcomePrices"))]
    except (TypeError, ValueError):
        prices = []
    if len(prices) < 2:
        return None, None
    end = end_time(market)
    ended = bool(market.get("closed")) or (end is not None and end < now)
    if not ended or max(prices) < SURE:
        return None, prices
    return [1.0 if price >= SURE else 0.0 for price in prices], prices


def read_market(market: dict, now: float) -> dict:
    """What to keep from the answer about one market."""
    payouts, prices = resolve(market, now)
    return {
        "cond_id": market.get("conditionId"),
        "slug": market.get("slug") or None,
        "question": market.get("question") or None,
        "payouts": payouts,
        "prices": prices,
        "end_ts": end_time(market),
        "outcomes": [str(name) for name in _list(market.get("outcomes"))],
    }


async def ask(client, store, now: float | None = None) -> tuple[int, int]:
    """One turn over the markets that wait. Returns (markets asked, questions that failed)."""
    now = int(time.time() if now is None else now)
    due = await asyncio.to_thread(store.markets_due, now)
    failed = 0
    for start in range(0, len(due), BATCH):
        batch = due[start : start + BATCH]
        await asyncio.sleep(PAUSE)
        try:
            answer = await _markets(
                client, [("condition_ids", c) for c in batch] + [("limit", 2 * BATCH)]
            )
        except ApiError:
            failed += 1
            continue
        found = [read_market(m, now) for m in answer]
        await asyncio.to_thread(store.save_markets, found, batch, now)
        failed += await _one_by_one(client, store, batch, {m["cond_id"] for m in found}, now)
    return len(due), failed


async def _one_by_one(client, store, batch: list, found: set, now: int) -> int:
    """The page leaves some markets out of a group: ask them again by their name."""
    missing = [c for c in batch if c not in found]
    if not missing:
        return 0
    for slug in await asyncio.to_thread(store.slugs_of_open, missing, MOST_SLUGS):
        await asyncio.sleep(SLUG_PAUSE)
        try:
            answer = await _markets(client, {"slug": slug, "limit": 1})
        except ApiError:
            return 1
        if answer:
            await asyncio.to_thread(store.save_markets, [read_market(answer[0], now)], [], now)
    return 0


async def _markets(client, params) -> list[dict]:
    url = f"{GAMMA_URL}/markets"
    rows = await client.get(url, params)
    if rows is None:
        return []
    if not isinstance(rows, list):
        raise ApiError(f"{url} sent something else than a list")
    return [row for row in rows if isinstance(row, dict) and row.get("conditionId")]
