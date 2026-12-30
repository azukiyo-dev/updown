"""Turn the raw lists of a wallet into the result shown on its page.

No network and no files. Money is in dollars, prices go from 0 to 1, times are seconds
since 1970 (UTC), `_pct` fields go from 0 to 100. A field is null when it has no meaning.

Words used below:
  net      after taker fees, without rebates
  total    net plus rebates and rewards: what the wallet really made
  gross    net before fees
  open     markets without a winner yet, valued at their present price
  outcome  0 or 1, the place in the market's `outcomes` (Up and Down, Yes and No, teams)

Payments of maker rebates cannot be split between markets. Markets and fills use the
estimated rebates, so their totals do not add up exactly to the summary's `pnl_total`.

The result:
  wallet          address
  generated       when it was calculated
  profile         {name, pseudonym} shown by Polymarket
  coverage        what the numbers are made of
    first, last           time of the oldest and newest trade
    trades                trades used
    max_trades, truncated the limit asked for, and true when older trades were left out
    skipped               trades that could not be read
    markets_without_info  markets the pages told nothing about: the fee rate is guessed,
                          and they stay open unless a redeem shows the winner
    incomplete_markets    markets with sales of shares bought before the history starts
    activity              {type: count} of splits, merges, redeems, rebates, rewards

  summary
    trades, buys, sells, maker_trades, taker_trades     counts of trades
    maker_pct, maker_volume_pct   share of trades, and of volume, made as maker
    sell_volume_pct               share of volume that is sales
    volume                        dollars traded
    avg_buy_price, avg_sell_price average price per share
    median_trade_usd, median_trade_shares   typical size of one trade
    markets, resolved, open       markets traded, with a winner, without
    wins, losses, winrate         resolved markets with a total above or below zero
    side_winrate                  how often the outcome mostly held was the winner
    pnl_total                     sum of the daily totals (real rebates once paid)
    pnl_net, pnl_gross            result of the resolved markets
    open_pnl, open_pnl_total      value of the open markets, without and with rebates
    fees, fees_pct_volume, fees_pct_gross   taker fees paid, against volume and profit
    maker_rebate_paid             maker rebates actually received
    maker_rebate_estimated        what the maker trades should have earned
    maker_rebate                  counted in the total: paid, or estimated on days not paid
    taker_rebate                  estimated discount on taker fees
    rewards                       liquidity rewards received
    rebates                       maker_rebate + taker_rebate + rewards
    stake                         sum over markets of the most money tied up in each
    roi_pct                       total of the markets against the stake
    cents_per_share               total per share bought, in cents
    market_pnl_mean, market_pnl_median   total of one market
    best_market, worst_market     largest and smallest total of one market
    profit_factor                 money won divided by money lost, over markets
    top3_pct                      share of the money won that comes from the 3 best markets
    pnl_without_top3              total of the markets without those 3
    span_days, active_days        length of the history, days with a trade
    trades_per_day, markets_per_day, volume_per_day, pnl_per_day
                                  null when the history is under one hour
    green_days, red_days          days with a total above or below zero
    drawdown, drawdown_from, drawdown_to   largest fall of the total, and when
    streak, streak_kind           markets won or lost in a row at the end ("win" or "loss")
    longest_win_streak, longest_loss_streak
    trades_per_market_median      typical number of trades in a market
    held_ratio                    shares still held at the end per share bought
    both_sides_pct                markets where both outcomes were bought
    pair_price_median             average price of one outcome plus the other's, when both
                                  were bought: under 1 locks a gain
    favorite_buy_pct             buys at 0.50 or more
    first_outcome_buy_pct         share of the buying money put on outcome 0
    first_trade_left_median, last_trade_left_median
                                  seconds left in the market at the first and last trade

  daily           one row per UTC day, oldest first
    day, trades, maker_trades, taker_trades, markets, usd, fees
    settled, wins, losses         markets that ended that day
    pnl_gross, pnl_net, pnl_total
    maker_rebate_paid, maker_rebate_estimated, maker_rebate, taker_rebate, rewards
    cum_pnl_total, cum_pnl_net    sums since the first day

  curve           [end of market, total so far, net so far] for each resolved market

  tables          lists of rows with the same fields:
    key                           name of the row
    trades, buys, sells, maker_pct, usd, avg_buy_price, avg_sell_price
    fees, maker_rebate, taker_rebate, rebates   (maker rebates are estimated)
    resolved_buys, winrate        buys in resolved markets, and how many won
    pnl_net, pnl_total            of the fills, as if the shares were kept to the end
    cents_per_share               total per share bought, in cents
  The tables are: role (maker, taker), role_side, outcome (both of them, always), price
  (buys only, by 0.05), favorite (buys only), size (shares per trade), time_left (before
  the end of the market), hour (UTC), weekday, family (like btc_5m), category.

  taker           the level of the taker rebate program
    declared                      level chosen by the person, or null
    tier, rate                    level applied and its discount (0 to 1)
    estimated_tier, estimated_rate   level worked out from the trades
    volume_30d                    weighted volume of the last 30 days
    next                          {name, volume, rate} of the level above, or null
    rebate, rebate_if_estimated   discount with the level applied, and with the estimate
    fees_since_start              taker fees paid since the program started
    program_start                 when it started
    tiers                         list of {name, volume, rate}

  positions       what the wallet holds now
    open                          up to 200 rows, largest value first:
                                  {title, slug, outcome, shares, avg_price, price, value,
                                  pnl, end}
    count                         number of open positions
    redeemable                    value that can be claimed

  markets         one row per market, latest first
    id, slug, title, family, asset, outcomes
    start, end                    of the market
    first, last                   time of the first and last trade of the wallet
    first_left, last_left         seconds left at those trades (below 0: after the end)
    trades, maker_trades, taker_trades
    bought, avg_buy, sold, held   one value per outcome, in shares (avg_buy is a price)
    paired                        most shares of both outcomes held at once
    pair_price, both_sides        see pair_price_median and both_sides_pct
    split, merge, redeem          dollars moved by these actions
    fees, maker_rebate, taker_rebate, rebates
    winner                        winning outcome, or null
    result                        "win", "loss", "flat" or "open"
    pnl_gross, pnl_net, pnl_total         null while open
    open_pnl, open_pnl_total              null once resolved
    stake, roi_pct                most money tied up, total against it
    side, side_won                outcome mostly held, and whether it won
    incomplete                    sales of shares bought before the history starts

  fill_columns    names of the values of each fill
  fills           one list per trade, oldest first:
    time, market (place in `markets`), outcome, side ("buy" or "sell"),
    role ("maker" or "taker"), price, shares, usd, fee, rebate, left (seconds),
    won, pnl, pnl_total (the last three are null in an open market)
"""

from __future__ import annotations

import time as clock
from collections import Counter
from datetime import datetime, timezone

from updown.wallets import accounts, fees, tables
from updown.wallets.tables import median, percent, rounded

FILL_COLUMNS = (
    "time market outcome side role price shares usd fee rebate left won pnl pnl_total".split()
)
FAVOURITE, OUTSIDER = "favorite (0.50 or more)", "outsider (below 0.50)"
POSITIONS_SHOWN = 200


def build(
    wallet: str,
    trades: list,
    activity: list,
    markets: dict,
    positions: list | None = None,
    *,
    tier: str | None = None,
    max_trades: int | None = None,
    truncated: bool = False,
    now: int | None = None,
) -> dict:
    """Analyze one wallet.

    `trades` and `activity` are rows of the Polymarket pages, the trades with a `role`.
    `markets` maps a condition id to what `updown.wallets.markets` found about it.
    `tier` is the taker level shown on the profile, None to estimate it.
    """
    now = int(clock.time()) if now is None else now
    positions = positions or []
    declared = None
    if tier is not None:
        declared = fees.find_tier(tier)
        if declared is None:
            raise ValueError(f"unknown taker level: {tier}")

    fills, skipped = accounts.read_fills(trades, markets)
    if fills:
        # stored activity can go further back than the trades
        horizon = fills[0]["time"] - 3600
        activity = [a for a in activity if int(a.get("timestamp") or 0) >= horizon]
    rows = accounts.market_accounts(fills, activity, markets, accounts.position_prices(positions))
    accounts.settle(fills, rows)
    taker = accounts.taker_levels(fills, now, declared)
    accounts.add_rebates(rows, fills)

    days = tables.daily(fills, rows, activity)
    points, fall = tables.curve(rows)
    summary = {
        **_trading(fills, rows),
        **_results(rows),
        **_money(fills, rows, days, activity, taker),
        **fall,
        **tables.streaks(rows),
    }

    newest = max(trades, key=lambda t: int(t.get("timestamp") or 0), default={})
    first = fills[0]["time"] if fills else None
    last = fills[-1]["time"] if fills else None
    by_market = _tables(fills, rows)
    rows.sort(key=lambda m: m["end"] or m["last"], reverse=True)
    place = {m["id"]: i for i, m in enumerate(rows)}
    return {
        "wallet": wallet.lower(),
        "generated": now,
        "profile": {"name": newest.get("name"), "pseudonym": newest.get("pseudonym")},
        "coverage": {
            "first": first,
            "last": last,
            "trades": len(fills),
            "max_trades": max_trades,
            "truncated": truncated,
            "skipped": skipped,
            "markets_without_info": sum(
                (markets.get(m["id"]) or {}).get("source", "none") == "none" for m in rows
            ),
            "incomplete_markets": sum(m["incomplete"] for m in rows),
            "activity": dict(Counter(a.get("type") or "?" for a in activity)),
        },
        "summary": summary,
        "daily": days,
        "curve": points,
        "tables": by_market,
        "taker": taker,
        "positions": _positions(positions),
        "markets": rows,
        "fill_columns": list(FILL_COLUMNS),
        "fills": [_compact(fill, place[fill["cid"]]) for fill in fills],
    }


def _trading(fills: list, markets: list) -> dict:
    """How the wallet trades."""
    total = tables.Group()
    for fill in fills:
        total.add(fill)
    overall = total.row("all")
    buys = [f for f in fills if f["side"] == "buy"]
    volume = overall["usd"]
    makers = sum(f["role"] == "maker" for f in fills)
    bought_shares = sum(f["shares"] for f in buys)
    bought_usd = sum(f["usd"] for f in buys)

    span = (fills[-1]["time"] - fills[0]["time"]) / 86400 if fills else 0.0

    def per_day(value, digits):
        return rounded(value / span, digits) if span >= 1 / 24 else None

    return {
        "trades": len(fills),
        "buys": len(buys),
        "sells": len(fills) - len(buys),
        "maker_trades": makers,
        "taker_trades": len(fills) - makers,
        "maker_pct": percent(makers, len(fills)),
        "maker_volume_pct": percent(sum(f["usd"] for f in fills if f["role"] == "maker"), volume),
        "sell_volume_pct": percent(sum(f["usd"] for f in fills if f["side"] == "sell"), volume),
        "volume": volume,
        "avg_buy_price": overall["avg_buy_price"],
        "avg_sell_price": overall["avg_sell_price"],
        "median_trade_usd": median([f["usd"] for f in fills]),
        "median_trade_shares": median([f["shares"] for f in fills]),
        "cents_per_share": overall["cents_per_share"],
        "span_days": rounded(span, 2),
        "active_days": len({tables.day_of(f["time"]) for f in fills}),
        "trades_per_day": per_day(len(fills), 1),
        "markets_per_day": per_day(len(markets), 1),
        "volume_per_day": per_day(volume or 0.0, 2),
        "trades_per_market_median": median([m["trades"] for m in markets]),
        "held_ratio": rounded(sum(sum(m["held"]) for m in markets) / bought_shares, 3)
        if bought_shares
        else None,
        "both_sides_pct": percent(sum(m["both_sides"] for m in markets), len(markets)),
        "pair_price_median": median(
            [m["pair_price"] for m in markets if m["pair_price"] is not None]
        ),
        "favorite_buy_pct": percent(sum(f["price"] >= 0.5 for f in buys), len(buys)),
        "first_outcome_buy_pct": percent(
            sum(f["usd"] for f in buys if f["outcome"] == 0), bought_usd
        ),
        "first_trade_left_median": median(
            [m["first_left"] for m in markets if m["first_left"] is not None]
        ),
        "last_trade_left_median": median(
            [m["last_left"] for m in markets if m["last_left"] is not None]
        ),
    }


def _results(markets: list) -> dict:
    """What the markets brought."""
    resolved = [m for m in markets if m["result"] != "open"]
    still_open = [m for m in markets if m["result"] == "open"]
    totals = [m["pnl_total"] for m in resolved]
    wins = sum(m["result"] == "win" for m in resolved)
    losses = sum(m["result"] == "loss" for m in resolved)
    won = sum(t for t in totals if t > 0)
    lost = -sum(t for t in totals if t < 0)
    top3 = sum(sorted((t for t in totals if t > 0), reverse=True)[:3])
    stake = sum(m["stake"] for m in resolved)
    return {
        "markets": len(markets),
        "resolved": len(resolved),
        "open": len(still_open),
        "wins": wins,
        "losses": losses,
        "winrate": percent(wins, wins + losses),
        "side_winrate": percent(sum(m["side_won"] for m in resolved), len(resolved)),
        "open_pnl": rounded(sum(m["open_pnl"] for m in still_open), 2),
        "open_pnl_total": rounded(sum(m["open_pnl_total"] for m in still_open), 2),
        "stake": rounded(stake, 2),
        "roi_pct": percent(sum(totals), stake, 2),
        "market_pnl_mean": rounded(sum(totals) / len(totals), 2) if totals else None,
        "market_pnl_median": median(totals),
        "best_market": rounded(max(totals), 2) if totals else None,
        "worst_market": rounded(min(totals), 2) if totals else None,
        "profit_factor": rounded(won / lost, 2) if lost > 0 else None,
        "top3_pct": percent(top3, won),
        "pnl_without_top3": rounded(sum(totals) - top3, 2),
    }


def _money(fills: list, markets: list, days: list, activity: list, taker: dict) -> dict:
    """Profit, fees and rebates."""

    def received(kind):
        return sum(float(a.get("usdcSize") or 0) for a in activity if a.get("type") == kind)

    resolved = [m for m in markets if m["result"] != "open"]
    pnl_net = sum(m["pnl_net"] for m in resolved)
    pnl_gross = sum(m["pnl_gross"] for m in resolved)
    fees_paid = sum(f["fee"] for f in fills)
    volume = round(sum(f["usd"] for f in fills), 2)
    total = sum(d["pnl_total"] for d in days)
    maker_rebate = sum(d["maker_rebate"] for d in days)
    rewards = received("REWARD")
    span = (fills[-1]["time"] - fills[0]["time"]) / 86400 if fills else 0.0
    traded = [d["pnl_total"] for d in days if d["settled"] or d["trades"]]
    return {
        "pnl_total": rounded(total, 2),
        "pnl_net": rounded(pnl_net, 2),
        "pnl_gross": rounded(pnl_gross, 2),
        "pnl_per_day": rounded(total / span, 2) if span >= 1 / 24 else None,
        "green_days": sum(value > 0 for value in traded),
        "red_days": sum(value < 0 for value in traded),
        "fees": rounded(fees_paid, 2),
        "fees_pct_volume": percent(fees_paid, volume, 3),
        "fees_pct_gross": percent(sum(m["fees"] for m in resolved), pnl_gross)
        if pnl_gross > 0
        else None,
        "maker_rebate_paid": rounded(received("MAKER_REBATE"), 2),
        "maker_rebate_estimated": rounded(sum(f["maker_rebate"] for f in fills), 2),
        "maker_rebate": rounded(maker_rebate, 2),
        "taker_rebate": taker["rebate"],
        "rewards": rounded(rewards, 2),
        "rebates": rounded(maker_rebate + rewards + taker["rebate"], 2),
    }


def _tables(fills: list, markets: list) -> dict:
    buys = [f for f in fills if f["side"] == "buy"]

    outcomes = []
    for index in (0, 1):
        names = Counter(m["outcomes"][index] for m in markets if len(m["outcomes"]) > index)
        label = " / ".join(str(name) for name, _ in names.most_common(2))
        one = tables.Group()
        for fill in fills:
            if fill["outcome"] == index:
                one.add(fill)
        outcomes.append(one.row(label or f"outcome {index}"))

    def when(fill):
        return datetime.fromtimestamp(fill["time"], timezone.utc)

    group = tables.group
    return {
        "role": group(fills, lambda f: f["role"], ["maker", "taker"]),
        "role_side": group(
            fills,
            lambda f: f"{f['role']} {f['side']}",
            ["maker buy", "maker sell", "taker buy", "taker sell"],
        ),
        "outcome": outcomes,
        "price": group(buys, lambda f: tables.price_bucket(f["price"]), tables.PRICES),
        "favorite": group(
            buys,
            lambda f: FAVOURITE if f["price"] >= 0.5 else OUTSIDER,
            [FAVOURITE, OUTSIDER],
        ),
        "size": group(
            fills,
            lambda f: tables.bucket(f["shares"], tables.SIZES),
            [name for _, _, name in tables.SIZES],
        ),
        "time_left": group(
            fills,
            lambda f: tables.bucket(f["left"], tables.TIME_LEFT),
            [name for _, _, name in tables.TIME_LEFT],
        ),
        "hour": group(fills, lambda f: when(f).hour, list(range(24))),
        "weekday": group(fills, lambda f: tables.WEEKDAYS[when(f).weekday()], tables.WEEKDAYS),
        "family": group(fills, lambda f: f["family"]),
        "category": group(fills, lambda f: f["category"]),
    }


def _positions(positions: list) -> dict:
    found, redeemable = [], 0.0
    for p in positions:
        try:
            shares = float(p.get("size") or 0)
            value = float(p.get("currentValue") or 0)
        except (TypeError, ValueError):
            continue
        if p.get("redeemable"):
            redeemable += value
        elif shares > 0:
            found.append(
                {
                    "title": p.get("title"),
                    "slug": p.get("slug"),
                    "outcome": p.get("outcome"),
                    "shares": rounded(shares, 2),
                    "avg_price": _number(p.get("avgPrice"), 4),
                    "price": _number(p.get("curPrice"), 4),
                    "value": rounded(value, 2),
                    "pnl": _number(p.get("cashPnl"), 2),
                    "end": p.get("endDate"),
                }
            )
    found.sort(key=lambda p: -p["value"])
    return {
        "open": found[:POSITIONS_SHOWN],
        "count": len(found),
        "redeemable": rounded(redeemable, 2),
    }


def _number(value, digits: int) -> float | None:
    try:
        return rounded(float(value), digits)
    except (TypeError, ValueError):
        return None


def _compact(fill: dict, market: int) -> list:
    resolved = fill["won"] is not None
    return [
        fill["time"],
        market,
        fill["outcome"],
        fill["side"],
        fill["role"],
        rounded(fill["price"]),
        rounded(fill["shares"], 3),
        rounded(fill["usd"], 3),
        rounded(fill["fee"], 5),
        rounded(fill["maker_rebate"] + fill["taker_rebate"], 5),
        fill["left"],
        fill["won"],
        rounded(fill["pnl"], 3) if resolved else None,
        rounded(fill["pnl_total"], 3) if resolved else None,
    ]
