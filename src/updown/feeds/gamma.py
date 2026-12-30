"""Finding a market by its name, and its official result."""

from __future__ import annotations

import asyncio
import json

import aiohttp

from updown import rules
from updown.market import Market

URL = "https://gamma-api.polymarket.com/markets"


async def _read(session: aiohttp.ClientSession, slug: str) -> dict | None:
    try:
        async with session.get(URL, params={"slug": slug}) as answer:
            if answer.status != 200:
                return None
            found = await answer.json()
    except (aiohttp.ClientError, asyncio.TimeoutError, ValueError):
        return None
    return found[0] if isinstance(found, list) and found else None


async def find(
    session: aiohttp.ClientSession, asset: str, minutes: int, start: int
) -> Market | None:
    return parse(await _read(session, rules.slug(asset, minutes, start)), asset, minutes, start)


def parse(data: dict | None, asset: str, minutes: int, start: int) -> Market | None:
    if not data:
        return None
    try:
        tokens = json.loads(data["clobTokenIds"])
        names = [name.lower() for name in json.loads(data.get("outcomes") or '["Up", "Down"]')]
        up, down = tokens[names.index("up")], tokens[names.index("down")]
    except (KeyError, ValueError, IndexError, TypeError):
        return None
    market = Market(asset, minutes, start, up_token=up, down_token=down)
    market.condition = data.get("conditionId") or ""
    for event in data.get("events") or []:
        strike = (event.get("eventMetadata") or {}).get("priceToBeat")
        market.strike = float(strike) if strike else None
    return market


async def result(session: aiohttp.ClientSession, market: Market) -> str | None:
    """The winner, once Polymarket has published it."""
    return winner(await _read(session, market.slug))


def winner(data: dict | None) -> str | None:
    try:
        names = [name.lower() for name in json.loads(data["outcomes"])]
        values = [float(p) for p in json.loads(data["outcomePrices"])]
    except (KeyError, ValueError, TypeError):
        return None
    return names[values.index(1.0)] if data.get("closed") and sorted(values) == [0, 1] else None


async def wait_for(
    session: aiohttp.ClientSession, asset: str, minutes: int, start: int, tries: int = 20
) -> Market | None:
    for attempt in range(tries):
        market = await find(session, asset, minutes, start)
        if market:
            return market
        await asyncio.sleep(min(1 + attempt, 5))
    return None
