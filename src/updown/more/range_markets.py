"""Polymarket events whose markets are ranges of one number, and how websites are read."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Callable
from urllib.parse import urlsplit

import aiohttp

GAMMA = "https://gamma-api.polymarket.com"
CLOB = "https://clob.polymarket.com"
BELOW, ABOVE = -999, 999  # the open ends of a range
BETWEEN_REQUESTS = 0.15  # seconds
TOO_MANY = 3.0  # seconds to wait when a website says that we ask too often
SURE = 0.95  # a final price this high means that side won
HIGHEST_ASK = 0.9995  # an offer above this is no offer
HEADERS = {"User-Agent": "updown"}
PROBLEMS = (OSError, ValueError, KeyError, TypeError, AttributeError)


class NoAnswer(OSError):
    """A website could not be read."""


class Web:
    """Reads websites, one request after the other. `session` is set before use."""

    def __init__(self, pause: Callable = asyncio.sleep, tries: int = 1):
        self.session = None
        self.pause, self.tries = pause, tries
        self.requests = 0

    async def json(self, url: str, params: dict | None = None, seconds: float = 15):
        return await self._get(url, params, seconds, lambda a: a.json(content_type=None))

    async def text(self, url: str, params: dict | None = None, seconds: float = 15) -> str:
        return await self._get(url, params, seconds, lambda a: a.text())

    async def _get(self, url, params, seconds, read):
        problem = ""
        for attempt in range(self.tries):
            self.requests += 1
            wait = 0.5 + attempt
            try:
                timeout = aiohttp.ClientTimeout(total=seconds)
                asked = self.session.get(url, params=params, headers=HEADERS, timeout=timeout)
                async with asked as answer:
                    if answer.status == 200:
                        found = await read(answer)
                        await self.pause(BETWEEN_REQUESTS)
                        return found
                    problem = f"answered {answer.status}"
                    if answer.status == 429:
                        wait = TOO_MANY * (attempt + 1)
            except (aiohttp.ClientError, asyncio.TimeoutError, ValueError) as error:
                problem = f"failed ({type(error).__name__})"
            await self.pause(wait)
        raise NoAnswer(f"{urlsplit(url).hostname} {problem}")

    async def event(self, slug: str, bounds: Callable) -> list[dict] | None:
        return ranges(await self.json(f"{GAMMA}/events", {"slug": slug}), bounds)

    async def best_ask(self, token: str) -> tuple[float | None, float]:
        return best_ask(await self.json(f"{CLOB}/book", {"token_id": token}, 12))


def _price(value) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def ranges(events, bounds: Callable) -> list[dict] | None:
    """The ranges of the event Polymarket sent, lowest first, or None without any.

    `bounds` reads one market of the event: (lowest, highest), or None to leave it out."""
    if not isinstance(events, list):
        raise ValueError("Polymarket did not send a list of events")
    found = []
    for market in (events[0].get("markets") or []) if events else []:
        limits = bounds(market)
        if limits is None:
            continue
        try:
            tokens = json.loads(market.get("clobTokenIds") or "[]")
            final = [float(p) for p in json.loads(market.get("outcomePrices") or "[]")]
        except (ValueError, TypeError):
            tokens, final = [], []
        found.append(
            {
                "lo": limits[0],
                "hi": limits[1],
                "question": market.get("question"),
                "cond": market.get("conditionId"),
                "yes": tokens[0] if tokens else None,
                "no": tokens[1] if len(tokens) > 1 else None,
                "closed": bool(market.get("closed")),
                "final": final,
                "bid": _price(market.get("bestBid")),
                "ask": _price(market.get("bestAsk")),
            }
        )
    return sorted(found, key=lambda r: r["lo"]) or None


def best_ask(book) -> tuple[float | None, float]:
    """The cheapest offer of a book and the shares it has."""
    asks = [(float(level["price"]), float(level["size"])) for level in book.get("asks") or []]
    asks = [level for level in asks if 0 < level[0] < HIGHEST_ASK]
    return min(asks) if asks else (None, 0.0)


def result(found: dict) -> bool | None:
    """True if Yes won, False if No won, None while Polymarket has not said."""
    if not found["closed"] or not found["final"]:
        return None
    yes = found["final"][0]
    if yes >= SURE:
        return True
    return False if yes <= 1 - SURE else None


def costs(found: dict) -> tuple[float | None, float | None]:
    """What Yes and No cost now. A book that was just read comes before the list of events."""
    yes = found.get("yes_book", found["ask"])
    no = found.get("no_book", round(1 - found["bid"], 3) if found["bid"] else None)
    return yes, no


def row(found: dict, label: str, state: str, **more) -> dict:
    """One range, ready for the page. `left` is what a sure side still gains."""
    yes, no = costs(found)
    sure = {"dead": no, "certain": yes}.get(state)
    left = None if sure is None else round(1 - sure, 3)
    return {"label": label, "state": state, "yes": yes, "no": no, "left": left, **more}
