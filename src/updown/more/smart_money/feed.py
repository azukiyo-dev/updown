"""Read the public trades of every wallet, as they happen."""

from __future__ import annotations

import asyncio
import hashlib
from typing import NamedTuple

from updown.wallets.api import DATA_URL, ApiError
from updown.wallets.store import ADDRESS

TAIL = 500  # trades of one page
MOST_OFFSET = 3000  # how far back to go after a pause
SHOWN = 40  # trades of each reading that join the live list
KEEP = 150  # trades of the live list


class Trade(NamedTuple):
    uid: int
    ts: int
    wallet: str
    market: str
    outcome: int
    side: int  # 0 buy, 1 sell
    price: int  # x 10000
    size: float
    slug: str | None
    title: str | None
    name: str | None  # of the outcome


class Read(NamedTuple):
    new: int  # trades never seen before
    refused: set  # trades of the first page without a known side
    trades: list[Trade]  # of the first page, the newest first


def outcome_index(value) -> int | None:
    """The side of a market. The pages send 999 when they do not know it."""
    try:
        number = int(value)
    except (TypeError, ValueError):
        return None
    return number if 0 <= number <= 127 else None


def parse(row: dict) -> Trade | None:
    """A row of the page, or None when it cannot be used."""
    try:
        wallet = str(row.get("proxyWallet") or "").lower()
        market = row.get("conditionId")
        ts, price = int(row.get("timestamp") or 0), float(row.get("price") or 0)
        size = float(row.get("size") or 0)
    except (AttributeError, TypeError, ValueError):
        return None
    outcome = outcome_index(row.get("outcomeIndex"))
    usable = ADDRESS.fullmatch(wallet) and market and size > 0 and 0 <= price <= 1 and ts > 0
    if not usable or outcome is None:
        return None
    # one transaction holds several fills, of several wallets
    key = "|".join(
        str(row.get(k, "")) for k in ("transactionHash", "asset", "side", "size", "proxyWallet")
    )
    uid = int.from_bytes(hashlib.blake2b(key.encode(), digest_size=8).digest(), "big", signed=True)
    side = 0 if row.get("side") == "BUY" else 1
    return Trade(
        uid, ts, wallet, str(market), outcome, side, round(price * 10000), size,
        row.get("slug") or None, row.get("title") or None, row.get("outcome") or None,
    )  # fmt: skip


def sort_rows(rows: list) -> tuple[list[Trade], set]:
    """The trades of a page, and the names of those without a known side."""
    trades, refused = [], set()
    for row in rows:
        trade = parse(row) if isinstance(row, dict) else None
        if trade:
            trades.append(trade)
        elif isinstance(row, dict) and outcome_index(row.get("outcomeIndex")) is None:
            refused.add((row.get("transactionHash"), row.get("asset"), row.get("size")))
    return trades, refused


async def read(client, store, stamp: int) -> Read:
    """Read the newest trades, and go back while nothing was seen before.

    `stamp` is different at each reading: the page is cached for minutes without it.
    """
    params = {"limit": TAIL, "takerOnly": "false", "_": stamp}
    trades, refused = sort_rows(await _page(client, params))
    new = added = await asyncio.to_thread(store.add_trades, trades)
    offset, page = TAIL, trades
    while page and added == len(page) and offset <= MOST_OFFSET:
        page, _ = sort_rows(await _page(client, {**params, "offset": offset}))
        added = await asyncio.to_thread(store.add_trades, page)
        new, offset = new + added, offset + TAIL
    return Read(new, refused, trades)


async def _page(client, params: dict) -> list:
    url = f"{DATA_URL}/trades"
    rows = await client.get(url, params)
    if rows is None:  # past the last page
        return []
    if not isinstance(rows, list):
        raise ApiError(f"{url} sent something else than a list")
    return rows


class Live:
    """The latest trades, for the page."""

    def __init__(self):
        self.lines: list[dict] = []

    def add(self, trades: list[Trade]) -> None:
        lines = {line["id"]: line for line in self.lines}
        for t in trades[:SHOWN]:
            price = t.price / 10000
            lines[str(t.uid)] = {
                "id": str(t.uid), "address": t.wallet, "market": t.title, "outcome": t.name,
                "side": "BUY" if t.side == 0 else "SELL", "price": price,
                "usd": round(price * t.size, 2), "ts": t.ts,
            }  # fmt: skip
        self.lines = sorted(lines.values(), key=lambda line: -line["ts"])[:KEEP]
