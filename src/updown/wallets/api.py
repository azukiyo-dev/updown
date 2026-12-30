"""Read the public Polymarket pages about a wallet and its markets. No key is needed."""

from __future__ import annotations

import asyncio

import aiohttp

DATA_URL = "https://data-api.polymarket.com"
GAMMA_URL = "https://gamma-api.polymarket.com"
CLOB_URL = "https://clob.polymarket.com"

# page sizes and the largest offset each list accepts
TRADES_PAGE, TRADES_MAX_OFFSET = 1000, 10_000
ACTIVITY_PAGE, ACTIVITY_MAX_OFFSET = 500, 5000
POSITIONS_PAGE, POSITIONS_MAX_PAGES = 500, 20
ACTIVITY_TYPES = "SPLIT,MERGE,REDEEM,REWARD,CONVERSION,MAKER_REBATE"

TRIES = 5
FIRST_PAUSE, LONGEST_PAUSE = 0.6, 10.0  # seconds between two tries


class ApiError(Exception):
    """Polymarket could not be read."""


def new_session() -> aiohttp.ClientSession:
    return aiohttp.ClientSession(
        headers={"User-Agent": "updown", "Accept": "application/json"},
        timeout=aiohttp.ClientTimeout(total=25),
    )


def timestamp(row: dict) -> int:
    return int(row.get("timestamp") or 0)


def trade_key(trade: dict) -> tuple:
    """Tell two fills apart. The pages overlap and carry no id."""
    return (
        trade.get("transactionHash"),
        str(trade.get("asset")),
        timestamp(trade),
        round(float(trade.get("size") or 0), 6),
        round(float(trade.get("price") or 0), 6),
        (trade.get("side") or "").upper(),
    )


def activity_key(row: dict) -> tuple:
    return (
        row.get("transactionHash"),
        row.get("type"),
        row.get("conditionId"),
        str(row.get("asset")),
        timestamp(row),
        round(float(row.get("usdcSize") or 0), 6),
        round(float(row.get("size") or 0), 6),
        row.get("outcomeIndex"),
    )


class Client:
    def __init__(self, session, pause: float = FIRST_PAUSE):
        self.session = session
        self.pause = pause

    async def get(self, url: str, params: dict | None = None):
        """Return the JSON answer, or None when there is nothing there."""
        pause = self.pause
        for attempt in range(TRIES):
            try:
                async with self.session.get(url, params=params) as response:
                    if response.status == 200:
                        return await response.json(content_type=None)
                    if response.status in (400, 404):  # 400: past the last page
                        return None
                    problem = f"answered {response.status}"
                    if response.status != 429 and response.status < 500:
                        raise ApiError(f"{url} {problem}")
            except (aiohttp.ClientError, asyncio.TimeoutError, ValueError) as error:
                problem = f"failed: {str(error) or type(error).__name__}"
            if attempt + 1 < TRIES:
                await asyncio.sleep(pause)
                pause = min(pause * 2, LONGEST_PAUSE)
        raise ApiError(f"{url} {problem} ({TRIES} tries)")

    async def _rows(self, url: str, params: dict) -> list:
        rows = await self.get(url, params)
        if rows is None:
            return []
        if not isinstance(rows, list):
            raise ApiError(f"{url} sent something else than a list")
        return rows

    async def _walk(self, url, params, size, max_offset, key, since, limit, progress) -> list:
        """Read a whole list, newest first.

        Past the largest offset, reading goes on with `end` set to the oldest time seen.
        `end` includes that second, so `key` removes the rows seen twice.
        """
        rows, seen, end = [], set(), None
        while True:
            oldest, added = None, 0
            for offset in range(0, max_offset + 1, size):
                query = dict(params, limit=size, offset=offset)
                if end is not None:
                    query["end"] = end
                page = await self._rows(url, query)
                for row in page:
                    time = timestamp(row)
                    oldest = time if oldest is None else min(oldest, time)
                    identity = key(row)
                    if identity not in seen:
                        seen.add(identity)
                        rows.append(row)
                        added += 1
                if progress and page:
                    progress(len(rows))
                done = (
                    len(page) < size
                    or (since is not None and oldest < since)
                    or (limit is not None and len(rows) >= limit)
                )
                if done:
                    break
            stuck = not added or (end is not None and oldest >= end)
            if done or stuck:
                break
            end = oldest
        if since is not None:
            rows = [row for row in rows if timestamp(row) >= since]
        return rows

    async def trades(
        self, wallet: str, max_trades: int | None = None, since: int | None = None, progress=None
    ) -> list[dict]:
        """Every fill of a wallet, newest first, with `role` set to "maker" or "taker".

        The pages do not say the role. The fills also listed with takerOnly=true are the
        taker ones, all the others are maker ones.
        """

        async def read(taker_only, since, limit):
            params = {"user": wallet.lower(), "takerOnly": taker_only}
            return await self._walk(
                f"{DATA_URL}/trades",
                params,
                TRADES_PAGE,
                TRADES_MAX_OFFSET,
                trade_key,
                since,
                limit,
                progress,
            )

        rows = await read("false", since, max_trades)
        rows.sort(key=timestamp, reverse=True)
        if max_trades is not None:
            rows = rows[:max_trades]
        if not rows:
            return []
        oldest = timestamp(rows[-1]) if since is None else max(timestamp(rows[-1]), since)
        takers = {trade_key(row) for row in await read("true", oldest, None)}
        for row in rows:
            row["role"] = "taker" if trade_key(row) in takers else "maker"
        return rows

    async def activity(self, wallet: str, since: int | None = None, progress=None) -> list[dict]:
        """Splits, merges, redeems, rebates and rewards, newest first."""
        params = {"user": wallet.lower(), "type": ACTIVITY_TYPES}
        rows = await self._walk(
            f"{DATA_URL}/activity",
            params,
            ACTIVITY_PAGE,
            ACTIVITY_MAX_OFFSET,
            activity_key,
            since,
            None,
            progress,
        )
        rows.sort(key=timestamp, reverse=True)
        return rows

    async def positions(self, wallet: str) -> list[dict]:
        """What the wallet holds now."""
        found = []
        for number in range(POSITIONS_MAX_PAGES):
            params = {
                "user": wallet.lower(),
                "limit": POSITIONS_PAGE,
                "offset": number * POSITIONS_PAGE,
            }
            page = await self._rows(f"{DATA_URL}/positions", params)
            found += page
            if len(page) < POSITIONS_PAGE:
                break
        return found

    async def event(self, slug: str) -> dict | None:
        rows = await self._rows(f"{GAMMA_URL}/events", {"slug": slug})
        return rows[0] if rows else None

    async def gamma_market(self, **query) -> dict | None:
        """One market found by `slug=` or `condition_ids=`."""
        rows = await self._rows(f"{GAMMA_URL}/markets", query)
        return rows[0] if rows else None

    async def clob_market(self, condition_id: str) -> dict | None:
        """The tokens of a market, with the official winner."""
        market = await self.get(f"{CLOB_URL}/markets/{condition_id}")
        return market if isinstance(market, dict) and market.get("condition_id") else None
