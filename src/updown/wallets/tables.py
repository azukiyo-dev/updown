"""Add up fills and markets into the tables of the result. Pure calculation."""

from __future__ import annotations

import math
import statistics
from collections import defaultdict
from datetime import datetime, timezone

# lower bound, upper bound, name
TIME_LEFT = [
    (-math.inf, 0, "after the end"),
    (0, 5, "0-5 s"),
    (5, 15, "5-15 s"),
    (15, 30, "15-30 s"),
    (30, 60, "30-60 s"),
    (60, 120, "1-2 min"),
    (120, 300, "2-5 min"),
    (300, 900, "5-15 min"),
    (900, 3600, "15-60 min"),
    (3600, 86400, "1-24 h"),
    (86400, math.inf, "over 1 day"),
]
SIZES = [
    (0, 10, "under 10"),
    (10, 50, "10-50"),
    (50, 100, "50-100"),
    (100, 500, "100-500"),
    (500, 1000, "500-1000"),
    (1000, 5000, "1000-5000"),
    (5000, math.inf, "over 5000"),
]
PRICES = [f"{i / 20:.2f}-{(i + 1) / 20:.2f}" for i in range(20)]
WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def rounded(value: float | None, digits: int = 4) -> float | None:
    if value is None or not math.isfinite(value):
        return None
    return round(float(value), digits)


def percent(part: float, whole: float, digits: int = 1) -> float | None:
    return rounded(100 * part / whole, digits) if whole else None


def median(values: list) -> float | None:
    return rounded(statistics.median(values), 3) if values else None


def day_of(time: int) -> str:
    return datetime.fromtimestamp(time, timezone.utc).strftime("%Y-%m-%d")


def bucket(value: float | None, buckets: list) -> str | None:
    if value is None:
        return None
    return next((name for low, high, name in buckets if low <= value < high), None)


def price_bucket(price: float) -> str:
    # the inner round keeps 0.35 / 0.05 = 6.999... in the right bucket
    return PRICES[min(int(round(price / 0.05, 6)), 19)]


class Group:
    """Fills added up. `pnl` is after fees, `total` also counts the rebates."""

    def __init__(self):
        self.trades = self.buys = self.makers = self.resolved_buys = self.won_buys = 0
        self.usd = self.fees = self.maker_rebate = self.taker_rebate = 0.0
        self.buy_shares = self.buy_usd = self.sell_shares = self.sell_usd = 0.0
        self.resolved_shares = self.buy_pnl = self.buy_total = 0.0
        self.sell_pnl = self.sell_total = 0.0

    def add(self, fill: dict) -> None:
        self.trades += 1
        self.usd += fill["usd"]
        self.fees += fill["fee"]
        self.maker_rebate += fill["maker_rebate"]
        self.taker_rebate += fill["taker_rebate"]
        self.makers += fill["role"] == "maker"
        resolved = fill["won"] is not None
        if fill["side"] == "buy":
            self.buys += 1
            self.buy_shares += fill["shares"]
            self.buy_usd += fill["usd"]
            if resolved:
                self.resolved_buys += 1
                self.won_buys += fill["won"]
                self.resolved_shares += fill["shares"]
                self.buy_pnl += fill["pnl"]
                self.buy_total += fill["pnl_total"]
        else:
            self.sell_shares += fill["shares"]
            self.sell_usd += fill["usd"]
            if resolved:
                self.sell_pnl += fill["pnl"]
                self.sell_total += fill["pnl_total"]

    def row(self, key: str) -> dict:
        cents = None
        if self.resolved_shares:
            cents = rounded(100 * self.buy_total / self.resolved_shares, 3)
        return {
            "key": key,
            "trades": self.trades,
            "buys": self.buys,
            "sells": self.trades - self.buys,
            "maker_pct": percent(self.makers, self.trades),
            "usd": rounded(self.usd, 2),
            "avg_buy_price": rounded(self.buy_usd / self.buy_shares) if self.buy_shares else None,
            "avg_sell_price": rounded(self.sell_usd / self.sell_shares)
            if self.sell_shares
            else None,
            "fees": rounded(self.fees),
            "maker_rebate": rounded(self.maker_rebate),
            "taker_rebate": rounded(self.taker_rebate),
            "rebates": rounded(self.maker_rebate + self.taker_rebate),
            "resolved_buys": self.resolved_buys,
            "winrate": percent(self.won_buys, self.resolved_buys),
            "pnl_net": rounded(self.buy_pnl + self.sell_pnl, 2),
            "pnl_total": rounded(self.buy_total + self.sell_total, 2),
            "cents_per_share": cents,
        }


def group(fills: list, key, order: list | None = None) -> list[dict]:
    """One row for each value of `key(fill)`: in `order`, else the largest volume first."""
    groups = defaultdict(Group)
    for fill in fills:
        name = key(fill)
        if name is not None:
            groups[name].add(fill)
    if order is None:
        names = sorted(groups, key=lambda name: (-groups[name].usd, str(name)))
    else:
        names = [name for name in order if name in groups]
    return [groups[name].row(str(name)) for name in names]


def daily(fills: list, markets: list, activity: list) -> list[dict]:
    """One row per UTC day. Trades count on their day, results on the day the market ends."""
    days = defaultdict(lambda: defaultdict(float))
    traded = defaultdict(set)
    for fill in fills:
        date = day_of(fill["time"])
        day = days[date]
        traded[date].add(fill["cid"])
        day["trades"] += 1
        day[fill["role"]] += 1
        day["usd"] += fill["usd"]
        day["fees"] += fill["fee"]
        day["estimated"] += fill["maker_rebate"]
        day["taker_rebate"] += fill["taker_rebate"]
    for market in markets:
        if market["result"] == "open":
            continue
        day = days[day_of(market["end"] or market["last"])]
        day["pnl_net"] += market["pnl_net"]
        day["pnl_gross"] += market["pnl_gross"]
        day["settled"] += 1
        day["wins"] += market["result"] == "win"
        day["losses"] += market["result"] == "loss"
    for row in activity:
        kind = {"MAKER_REBATE": "paid", "REWARD": "rewards"}.get(row.get("type"))
        time = int(row.get("timestamp") or 0)
        if kind and time:
            # paid shortly after midnight for the day before
            days[day_of(time - 6 * 3600)][kind] += float(row.get("usdcSize") or 0)

    rows = []
    total_so_far = net_so_far = 0.0
    for date in sorted(days):
        day = days[date]
        maker_rebate = day["paid"] if day["paid"] > 0 else day["estimated"]
        total = day["pnl_net"] + maker_rebate + day["rewards"] + day["taker_rebate"]
        total_so_far += total
        net_so_far += day["pnl_net"]
        rows.append(
            {
                "day": date,
                "trades": int(day["trades"]),
                "maker_trades": int(day["maker"]),
                "taker_trades": int(day["taker"]),
                "markets": len(traded.get(date, ())),
                "usd": rounded(day["usd"], 2),
                "fees": rounded(day["fees"]),
                "settled": int(day["settled"]),
                "wins": int(day["wins"]),
                "losses": int(day["losses"]),
                "pnl_gross": rounded(day["pnl_gross"], 2),
                "pnl_net": rounded(day["pnl_net"], 2),
                "maker_rebate_paid": rounded(day["paid"]),
                "maker_rebate_estimated": rounded(day["estimated"]),
                "maker_rebate": rounded(maker_rebate),
                "taker_rebate": rounded(day["taker_rebate"]),
                "rewards": rounded(day["rewards"]),
                "pnl_total": rounded(total, 2),
                "cum_pnl_total": rounded(total_so_far, 2),
                "cum_pnl_net": rounded(net_so_far, 2),
            }
        )
    return rows


def settled_in_order(markets: list) -> list[dict]:
    resolved = [market for market in markets if market["result"] != "open"]
    return sorted(resolved, key=lambda market: market["end"] or market["last"])


def curve(markets: list) -> tuple[list, dict]:
    """[time, total so far, net so far] after each market, and the largest fall of the total."""
    points = []
    total = net = peak = worst = 0.0
    peak_time = worst_from = worst_to = None
    for market in settled_in_order(markets):
        time = market["end"] or market["last"]
        total += market["pnl_total"]
        net += market["pnl_net"]
        points.append([time, rounded(total, 2), rounded(net, 2)])
        if total > peak:
            peak, peak_time = total, time
        if peak - total > worst:
            worst, worst_from, worst_to = peak - total, peak_time, time
    fall = {"drawdown": rounded(worst, 2), "drawdown_from": worst_from, "drawdown_to": worst_to}
    return points, fall


def streaks(markets: list) -> dict:
    """Markets won or lost in a row. Markets that ended even do not count."""
    length, kind = 0, None
    longest = {"win": 0, "loss": 0}
    for market in settled_in_order(markets):
        result = market["result"]
        if result == "flat":
            continue
        length = length + 1 if result == kind else 1
        kind = result
        longest[kind] = max(longest[kind], length)
    return {
        "streak": length,
        "streak_kind": kind,
        "longest_win_streak": longest["win"],
        "longest_loss_streak": longest["loss"],
    }
