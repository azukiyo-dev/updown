"""Note a wallet. Money made in the past alone mostly finds the lucky ones, so the
recorded time is cut in two, and a wallet must win in both parts."""

from __future__ import annotations

import math

from updown.more.smart_money.profit import Fill, profit

SPLIT = 0.6  # share of the recorded time in the first part
LEAST_TRADES = 25  # to be noted
LEAST_SETTLED = 5  # markets with a result, to be judged
LEAST_IN_PART = 5  # trades of a part, to count it


def score(first: dict | None, later: dict | None) -> float:
    """The profit of the later part, lowered when one market makes most of it."""
    if not first or not later or first["pnl"] <= 0 or later["pnl"] <= 0:
        return 0.0
    spread = 1.0
    if later["best"] > 0:
        spread = max(0.15, 1.0 - min(1.0, later["best"] / later["pnl"]))
    return math.log1p(later["pnl"]) * spread


def judge(fills: list[Fill], cut: float, payouts: dict, prices: dict) -> dict:
    """The line of a wallet in the ranking. `cut` is where the later part starts."""
    full = profit(fills, payouts, prices)
    before = [f for f in fills if f.ts <= cut]
    after = [f for f in fills if f.ts > cut]
    first = profit(before, payouts, prices) if len(before) >= LEAST_IN_PART else None
    later = profit(after, payouts, prices) if len(after) >= LEAST_IN_PART else None
    note = score(first, later)
    tag = why = None
    if full["settled"] < LEAST_SETTLED:
        note, tag = 0.0, "not settled enough"
        why = (
            f"Markets with a result: {full['settled']}, at least {LEAST_SETTLED} are needed. "
            "Most of its profit is the value of open positions at the present price."
        )
    elif note > 0:
        tag = "confirmed"
    elif full["pnl"] > 0 and (later is None or later["pnl"] <= 0):
        tag = "not confirmed"
    if full["skipped"]:
        tag = tag or "partial"
        left = (
            f"Markets left out: {full['skipped']}, with {full['short_shares']:.0f} shares sold "
            "without a known buy (bought before the recording, or made by a split). "
            f"The profit is the one of the {full['markets']} other markets."
        )
        why = f"{why} {left}" if why else left
    return {
        "n_trades": len(fills),
        "pnl": round(full["pnl"], 2),
        "settled_pnl": round(full["settled_pnl"], 2),
        "open_value": round(full["open_value"], 2),
        "volume": round(full["volume"], 2),
        "worst": round(full["worst"], 2),
        "best": round(full["best"], 2),
        "winrate": full["winrate"],
        "score": round(note, 3),
        "n_markets": full["markets"],
        "n_settled": full["settled"],
        "n_skipped": full["skipped"],
        "tag": tag,
        "why": why,
    }
