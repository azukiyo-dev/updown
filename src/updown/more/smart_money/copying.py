"""Would copying a wallet have paid? A trade is only seen after it is done."""

from __future__ import annotations

from bisect import bisect_left

from updown.more.smart_money.profit import Fill, profit

LAGS = (0, 1, 5, 15, 30)  # seconds after the trade
MOST = 200  # wallets replayed
LEAST_TRADES = 10


def price_at(series, time: int) -> float | None:
    """The first price traded from this time on, None when nothing was traded after.

    `series` is sorted, one number per trade: time * 65536 + price x 10000.
    """
    if not series:
        return None
    at = bisect_left(series, time << 16)
    return (series[at] & 0xFFFF) / 10000 if at < len(series) else None


def copyability(fills: list[Fill], series: dict, payouts: dict, prices: dict) -> dict | None:
    """The profit of the same trades made `lag` seconds later, for each lag.

    `series` holds the prices of each (market, outcome). `skip` counts the trades that had
    no later price, or a price of 0 or 1.
    """
    if len(fills) < LEAST_TRADES:
        return None
    out: dict = {}
    for lag in LAGS:
        replayed, skipped = [], 0
        for f in fills:
            price = f.price
            if lag:
                price = price_at(series.get((f.market, f.outcome)), f.ts + lag)
                if price is None or not 0 < price < 1:
                    skipped += 1
                    continue
            replayed.append(f._replace(price=price))
        if len(replayed) < LEAST_TRADES:
            continue
        out[f"lag{lag}"] = round(profit(replayed, payouts, prices)["pnl"], 2)
        out[f"skip{lag}"] = skipped
        if lag == 0:
            out["n"] = len(replayed)
    if "lag0" not in out:
        return None
    # still a gain 15 seconds later, and not mostly gone after the first second
    at_once, one = out["lag0"], out.get("lag1")
    out["ok"] = out.get("lag15", -1) > 0 and (one is None or at_once <= 0 or one > 0.35 * at_once)
    return out
