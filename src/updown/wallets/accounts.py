"""Money made on each market and on each fill. Pure calculation.

A market is worth its cash moves (buys, sells, splits, merges, fees) plus 1 dollar for each
winning share still held. A market without a winner is valued at its present price and
kept apart.
"""

from __future__ import annotations

from collections import defaultdict, deque

from updown.wallets import fees
from updown.wallets.tables import rounded

FILL, ACTIVITY = 0, 1  # a fill goes first when both happen in the same second


def outcome_index(row: dict, info: dict) -> int | None:
    """0 or 1: the place of the outcome in the market (Up, Down or two team names)."""
    index = row.get("outcomeIndex")
    if index not in (0, 1):
        names = info.get("outcomes") or []
        index = names.index(row.get("outcome")) if row.get("outcome") in names[:2] else None
    return index


def read_fills(trades: list, markets: dict) -> tuple[list[dict], int]:
    """Clean the trades, oldest first, with their fee or rebate. Also count the unusable ones."""
    fills, skipped = [], 0
    for row in trades:
        try:
            price = float(row.get("price") or 0)
            shares = float(row.get("size") or 0)
            time = int(row.get("timestamp") or 0)
        except (TypeError, ValueError):
            skipped += 1
            continue
        cid = (row.get("conditionId") or "").lower()
        info = markets.get(cid) or {}
        outcome = outcome_index(row, info)
        if shares <= 0 or price <= 0 or time <= 0 or outcome is None:
            skipped += 1
            continue
        role = "taker" if (row.get("role") or "").lower() == "taker" else "maker"
        rate = float(info.get("fee_rate") or 0.0)
        exponent = float(info.get("fee_exponent") or 1.0)
        maker_rebate = 0.0
        if role == "maker":
            rebate_rate = float(info.get("rebate_rate") or 0.0)
            maker_rebate = rebate_rate * fees.fee_equivalent(shares, price, rate, exponent)
        end = info.get("end_ts")
        fills.append(
            {
                "time": time,
                "cid": cid,
                "outcome": int(outcome),
                "side": "buy" if (row.get("side") or "BUY").upper() == "BUY" else "sell",
                "role": role,
                "price": price,
                "shares": shares,
                "usd": price * shares,
                "fee": fees.taker_fee(shares, price, rate, exponent) if role == "taker" else 0.0,
                "maker_rebate": maker_rebate,
                "taker_rebate": 0.0,
                "left": end - time if end else None,
                "category": info.get("category") or "other",
                "family": info.get("family") or "other",
                "won": None,
                "pnl": 0.0,
                "pnl_total": 0.0,
            }
        )
    fills.sort(key=lambda fill: fill["time"])
    return fills, skipped


def position_prices(positions: list) -> dict:
    """{(condition id, outcome): present price} of what the wallet holds."""
    prices = {}
    for position in positions:
        cid = (position.get("conditionId") or "").lower()
        index = position.get("outcomeIndex")
        try:
            price = float(position.get("curPrice"))
        except (TypeError, ValueError):
            continue
        if cid and index in (0, 1):
            prices[cid, int(index)] = price
    return prices


def market_accounts(fills: list, activity: list, markets: dict, prices: dict) -> list[dict]:
    """One row per traded market, in the order of its first trade."""
    events = defaultdict(list)
    for fill in fills:
        events[fill["cid"]].append((fill["time"], FILL, fill))
    for row in activity:
        cid = (row.get("conditionId") or "").lower()
        # a redeem of a market traded before the history starts is left out
        if row.get("type") in ("SPLIT", "MERGE", "REDEEM") and cid in events:
            events[cid].append((int(row.get("timestamp") or 0), ACTIVITY, row))
    return [
        _account(cid, sorted(found, key=lambda e: e[:2]), markets.get(cid) or {}, prices)
        for cid, found in events.items()
    ]


def _account(cid: str, events: list, info: dict, prices: dict) -> dict:
    net = [0.0, 0.0]  # shares held, below zero when the history starts in the middle
    bought, paid, sold = [0.0, 0.0], [0.0, 0.0], [0.0, 0.0]
    redeemed = [0.0, 0.0]
    last_price = [None, None]
    moved = {"SPLIT": 0.0, "MERGE": 0.0, "REDEEM": 0.0}
    count = {"maker": 0, "taker": 0}
    cash = lowest_cash = paired = fees_paid = maker_rebate = 0.0
    first = last = None
    incomplete = False

    for time, kind, item in events:
        if kind == FILL:
            side, shares, usd, fee = item["outcome"], item["shares"], item["usd"], item["fee"]
            first = time if first is None else first
            last = time
            count[item["role"]] += 1
            fees_paid += fee
            maker_rebate += item["maker_rebate"]
            last_price[side] = item["price"]
            if item["side"] == "buy":
                net[side] += shares
                bought[side] += shares
                paid[side] += usd
                cash -= usd + fee
            else:
                net[side] -= shares
                sold[side] += shares
                cash += usd - fee
        else:
            usd = float(item.get("usdcSize") or 0)
            shares = float(item.get("size") or 0)
            moved[item["type"]] += usd
            if item["type"] == "SPLIT":
                net = [net[0] + shares, net[1] + shares]
                cash -= usd
            elif item["type"] == "MERGE":
                net = [net[0] - shares, net[1] - shares]
                cash += usd
            else:
                side = outcome_index(item, info)
                if side is not None:
                    redeemed[side] += usd
        incomplete = incomplete or min(net) < -1e-6
        lowest_cash = min(lowest_cash, cash)
        paired = max(paired, min(net))

    held = [max(0.0, shares) for shares in net]
    winner = info.get("winner")
    # money received is the best proof: losing sides are redeemed too, but for nothing
    if max(redeemed) > 0.5:
        winner = 0 if redeemed[0] >= redeemed[1] else 1
    pnl_net = open_pnl = None
    if winner is not None:
        pnl_net = cash + held[winner]
    else:
        up, down = prices.get((cid, 0)), prices.get((cid, 1))
        if up is None and down is not None:
            up = 1.0 - down
        if up is None:  # no position left: use the last price the wallet paid
            up, down = last_price
            up = up if up is not None else (1.0 - down if down is not None else 0.5)
        down = down if down is not None else 1.0 - up
        open_pnl = cash + held[0] * up + held[1] * down

    avg = [paid[i] / bought[i] if bought[i] > 0 else None for i in (0, 1)]
    if abs(held[0] - held[1]) > 1e-9:
        side = 0 if held[0] > held[1] else 1
    else:
        side = 0 if paid[0] >= paid[1] else 1
    end = info.get("end_ts")
    return {
        "id": cid,
        "slug": info.get("slug") or "",
        "title": info.get("question") or info.get("slug") or cid[:10],
        "family": info.get("family") or "other",
        "asset": info.get("asset"),
        "outcomes": info.get("outcomes") or [],
        "start": info.get("start_ts"),
        "end": end,
        "first": first,
        "last": last,
        "first_left": end - first if end else None,
        "last_left": end - last if end else None,
        "trades": count["maker"] + count["taker"],
        "maker_trades": count["maker"],
        "taker_trades": count["taker"],
        "bought": [rounded(value, 2) for value in bought],
        "avg_buy": [rounded(value) for value in avg],
        "sold": [rounded(value, 2) for value in sold],
        "held": [rounded(value, 2) for value in held],
        "paired": rounded(paired, 2),
        "pair_price": rounded(avg[0] + avg[1]) if None not in avg else None,
        "both_sides": bought[0] > 0 and bought[1] > 0,
        "split": rounded(moved["SPLIT"], 2),
        "merge": rounded(moved["MERGE"], 2),
        "redeem": rounded(moved["REDEEM"], 2),
        "fees": rounded(fees_paid),
        "maker_rebate": rounded(maker_rebate),
        "winner": winner,
        "result": "open" if winner is None else _result(pnl_net),
        "pnl_gross": rounded(pnl_net + fees_paid, 2) if pnl_net is not None else None,
        "pnl_net": rounded(pnl_net, 2),
        "open_pnl": rounded(open_pnl, 2),
        "stake": rounded(-lowest_cash, 2),
        "side": side,
        "side_won": side == winner if winner is not None else None,
        "incomplete": incomplete,
    }


def _result(pnl: float) -> str:
    return "win" if pnl > 0.005 else "loss" if pnl < -0.005 else "flat"


def settle(fills: list, markets: list) -> None:
    """Value each fill of a resolved market as if its shares were kept to the end.

    For a sale this is what selling brought compared with keeping.
    """
    winners = {m["id"]: m["winner"] for m in markets if m["winner"] is not None}
    for fill in fills:
        winner = winners.get(fill["cid"])
        if winner is None:
            continue
        fill["won"] = fill["outcome"] == winner
        edge = fill["won"] - fill["price"]
        fill["pnl"] = fill["shares"] * (edge if fill["side"] == "buy" else -edge) - fill["fee"]


def add_rebates(markets: list, fills: list) -> None:
    """Add the rebates to each market and fill. Won or lost is judged with them.

    Real payments cannot be split between markets, so the estimated ones are used here.
    """
    taker = defaultdict(float)
    for fill in fills:
        taker[fill["cid"]] += fill["taker_rebate"]
        if fill["won"] is not None:
            fill["pnl_total"] = fill["pnl"] + fill["maker_rebate"] + fill["taker_rebate"]
    for market in markets:
        rebates = market["maker_rebate"] + taker[market["id"]]
        market["taker_rebate"] = rounded(taker[market["id"]])
        market["rebates"] = rounded(rebates)
        market["pnl_total"] = market["open_pnl_total"] = market["roi_pct"] = None
        if market["result"] == "open":
            market["open_pnl_total"] = rounded(market["open_pnl"] + rebates, 2)
            continue
        total = market["pnl_net"] + rebates
        market["pnl_total"] = rounded(total, 2)
        market["result"] = _result(total)
        if market["stake"] > 0:
            market["roi_pct"] = rounded(100 * total / market["stake"], 2)


def taker_levels(fills: list, now: int, declared: int | None = None) -> dict:
    """The discount on taker fees, by the level reached with the volume of the last 30 days.

    The level is estimated from the fills, too low when the history is cut. `declared` is
    the level shown on the profile: it is then applied to every fill of the program.
    """
    window, volume = deque(), 0.0
    rebate = estimated = eligible = 0.0

    def forget(until):
        nonlocal volume
        while window and window[0][0] < until - fees.VOLUME_WINDOW:
            volume -= window.popleft()[1]

    for fill in fills:
        if fill["role"] != "taker" or fill["time"] < fees.TAKER_PROGRAM_START:
            continue
        forget(fill["time"])
        level = fees.tier_index(volume)
        estimated += fees.TAKER_TIERS[level][2] * fill["fee"]
        rate = fees.TAKER_TIERS[level if declared is None else declared][2]
        fill["taker_rebate"] = rate * fill["fee"]
        rebate += fill["taker_rebate"]
        eligible += fill["fee"]
        added = fees.weighted_volume(fill["usd"], fill["price"], fill["category"])
        window.append((fill["time"], added))
        volume += added
    forget(now)

    level = fees.tier_index(volume)
    current = fees.TAKER_TIERS[level if declared is None else declared]
    tiers = [
        {"name": name, "volume": needed, "rate": rate} for needed, name, rate in fees.TAKER_TIERS
    ]
    return {
        "declared": None if declared is None else current[1],
        "tier": current[1],
        "rate": current[2],
        "estimated_tier": tiers[level]["name"],
        "estimated_rate": tiers[level]["rate"],
        "volume_30d": rounded(volume, 2),
        "next": tiers[level + 1] if level + 1 < len(tiers) else None,
        "rebate": rounded(rebate),
        "rebate_if_estimated": rounded(estimated),
        "fees_since_start": rounded(eligible),
        "program_start": fees.TAKER_PROGRAM_START,
        "tiers": tiers,
    }
