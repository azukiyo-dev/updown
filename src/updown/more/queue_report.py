"""The totals of the replayed markets, order by order."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime, timezone

from updown.backtest import thin
from updown.more import queue_sim as sim

DAYS = 30  # the last ones shown
RECENT = 20  # the last markets shown one by one


def report(replayed: Iterable[dict], orders: list[sim.Order]) -> tuple[list[dict], float]:
    """The orders, the best first, and what the best of each kind make together.

    Two orders of one kind wait in the same place: only one of them could be there."""
    replayed = sorted(
        replayed, key=lambda row: (row["start"] + row["minutes"] * 60, row["minutes"])
    )
    told = [_one(replayed, order) for order in orders]
    told.sort(key=lambda order: (not order["markets"], -order["net"]))
    best: dict[tuple, float] = {}
    for order in told:
        if order["markets"]:
            best.setdefault((order["minutes"], order["sell"]), order["net"])
    return told, round(sum(best.values()), 2)


def _one(replayed: list[dict], order: sim.Order) -> dict:
    trading = rewards = filled = paired = net = worst = 0.0
    below = 0
    curve, markets, days = [], [], {}
    for row in replayed:
        found = (row["results"] or {}).get(order.name)
        if found is None:
            continue
        end = row["start"] + row["minutes"] * 60
        here = found[0] + found[1]
        trading, rewards = trading + found[0], rewards + found[1]
        filled, paired, net = filled + found[2], paired + found[3], net + here
        below += here < 0
        worst = min(worst, here)
        curve.append([end, round(net, 2)])
        markets.append([end, row["winner"], round(found[0], 2), round(found[1], 2)])
        noon = int(datetime.fromtimestamp(end, timezone.utc).replace(hour=12, minute=0).timestamp())
        day = days.setdefault(noon, [noon, 0.0, 0])
        day[1] += here
        day[2] += 1
    return {
        "name": order.name,
        "minutes": order.minutes,
        "sell": order.sell,
        "size": order.size,
        "above": round(order.above * 100, 2),
        "net": round(net, 2),
        "trading": round(trading, 2),
        "rewards": round(rewards, 2),
        "markets": len(markets),
        "below": below,
        "worst": round(worst, 2),
        "filled": round(filled),
        "paired": round(paired),
        "days": [[noon, round(total, 2), count] for noon, total, count in days.values()][-DAYS:],
        "curve": thin(curve, 200),
        "recent": markets[: -RECENT - 1 : -1],
    }
