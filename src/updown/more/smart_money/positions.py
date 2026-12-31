"""What the wallets hold now, and what their wallet is worth, as Polymarket says it."""

from __future__ import annotations

import asyncio
import time
from typing import NamedTuple

from updown.more.smart_money.feed import outcome_index
from updown.more.smart_money.results import SURE
from updown.wallets.api import DATA_URL, ApiError

REFRESH = 900  # seconds before reading a wallet again
BATCH = 30  # wallets of one turn
PAUSE = 0.8  # seconds between two wallets, to leave room to the reading of the trades
PAGE = 500
MOST_OFFSET = 2000


class Position(NamedTuple):
    market: str
    outcome: int
    size: float | None
    avg: float | None
    cur: float | None
    value: float | None
    cash_pnl: float | None
    real_pnl: float | None
    redeemable: bool
    title: str | None
    slug: str | None
    name: str | None  # of the outcome

    @property
    def prices(self) -> list | None:
        """The present price of both sides, from the price of the side held."""
        if self.cur is None or self.outcome not in (0, 1):
            return None
        pair = [round(self.cur, 4), round(1 - self.cur, 4)]
        return pair if self.outcome == 0 else pair[::-1]

    @property
    def payouts(self) -> list | None:
        """The result, when this position can be claimed and the price is clear."""
        if not self.redeemable or self.cur is None or self.outcome not in (0, 1):
            return None
        if 1 - SURE < self.cur < SURE:
            return None
        won = self.outcome if self.cur >= SURE else 1 - self.outcome
        return [1.0 if side == won else 0.0 for side in (0, 1)]


def _number(value) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def parse(row: dict) -> Position | None:
    market, outcome = row.get("conditionId"), outcome_index(row.get("outcomeIndex"))
    if not market or outcome is None:
        return None
    return Position(
        str(market), outcome, _number(row.get("size")), _number(row.get("avgPrice")),
        _number(row.get("curPrice")), _number(row.get("currentValue")),
        _number(row.get("cashPnl")), _number(row.get("realizedPnl")),
        bool(row.get("redeemable")), row.get("title") or None, row.get("slug") or None,
        row.get("outcome") or None,
    )  # fmt: skip


async def _list(client, name: str, params: dict) -> list:
    url = f"{DATA_URL}/{name}"
    rows = await client.get(url, params)
    if rows is None:
        return []
    if not isinstance(rows, list):
        raise ApiError(f"{url} sent something else than a list")
    return [row for row in rows if isinstance(row, dict)]


async def read(client, address: str) -> list[Position]:
    found = []
    for offset in range(0, MOST_OFFSET + 1, PAGE):
        rows = await _list(client, "positions", {"user": address, "limit": PAGE, "offset": offset})
        found += [position for position in map(parse, rows) if position]
        if len(rows) < PAGE:
            break
    return found


async def ask(client, store, now: float | None, first: tuple, told) -> tuple[int, int]:
    """Read some wallets, the ones of `first` before the others. Returns (read, failed).

    `told(address)` is called before each one.
    """
    now = int(time.time() if now is None else now)
    due = await asyncio.to_thread(store.wallets_due, now - REFRESH, first, BATCH)
    done = failed = 0
    for number, address in due:
        await asyncio.sleep(PAUSE)
        told(address)
        try:
            held = await read(client, address)
        except ApiError:
            failed += 1
            continue
        try:
            rows = await _list(client, "value", {"user": address})
        except ApiError:
            rows = []
        value = _number(rows[0].get("value")) if rows else None
        await asyncio.to_thread(store.save_positions, number, held, value, now)
        done += 1
    return done, failed


def agreement(held: list[dict], most: int = 20) -> list[dict]:
    """The sides of a market that several of these wallets hold."""
    sides: dict = {}
    for p in held:
        sides.setdefault((p["market"], p["outcome_ix"]), []).append(p)
    found = []
    for (market, outcome), group in sides.items():
        wallets = {p["address"] for p in group}
        if len(wallets) < 2:
            continue
        shares = sum(p["shares"] for p in group)
        paid = [(p["avg"], p["shares"]) for p in group if p["avg"] is not None]
        against = {
            p["address"]
            for (other, side), others in sides.items()
            if other == market and side != outcome
            for p in others
        }
        found.append(
            {
                "market": group[0]["title"],
                "outcome": group[0]["outcome"],
                "wallets": len(wallets),
                "against": len(against),
                "shares": round(shares, 2),
                "value": round(sum(p["value"] or 0 for p in group), 2),
                "avg": sum(a * s for a, s in paid) / sum(s for _, s in paid) if paid else None,
                "cur": group[0]["cur"],
            }
        )
    found.sort(key=lambda side: (-side["wallets"], -side["value"]))
    return found[:most]
