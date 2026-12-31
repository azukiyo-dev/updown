"""The follow-up page of one bot: the numbers of its past, computed from the files it writes,
and what it is doing now."""

from __future__ import annotations

import time
from datetime import datetime, timezone
from math import sqrt
from pathlib import Path
from statistics import mean, median, stdev

from updown import rules, runs
from updown.backtest import replay, thin
from updown.desk import Bot, describe
from updown.store import Store
from updown.strategies.base import Strategy
from updown.watch import live, read_slug

SLOW = 5.0  # seconds without news from a bot
SILENT = 10.0  # seconds without news from a feed
FEEDS = {"book": "the order book", "oracle": "the oracle", "binance": "Binance"}
SLICES = ((0.0, 0.5), (0.5, 0.6), (0.6, 0.7), (0.7, 0.8), (0.8, 0.9), (0.9, 0.95), (0.95, 1.0))
NO_RESULT = 1800  # seconds after the end of a market
TRADES = 400  # rows of the table
HISTORY = 4  # markets read before a replayed one, for the fair price
LINE = ("time", "bid", "ask", "price", "fair", "binance")  # one second of a market


def banners(status: str, age: float, feeds: dict, problem: str = "") -> list[str]:
    """What is wrong right now. `age` is in seconds, the feeds in milliseconds."""
    found = [problem] if problem else []
    if status == "lost":
        ago = f"{age / 60:.0f} minutes" if age >= 90 else f"{age:.0f} seconds"
        return [*found, f"The bot does not answer any more. Last news {ago} ago."]
    if status != "running":
        return found
    if age > SLOW:
        found.append(f"The bot has not answered for {age:.0f} s.")
    for name, quiet in feeds.items():
        quiet = quiet / 1000 + age
        if quiet > SILENT:
            found.append(f"No news from {FEEDS.get(name, name)} for {quiet:.0f} s.")
    return found


# The past


def report(
    events: list[dict], now: float, results: list[dict] | None = None, simulated: bool = False
) -> dict:
    """`results` is the profit of each finished market, read in the events by default.
    With `simulated`, the times of the events tell the delay of an order."""
    orders, fills = _answers(events, simulated)
    profits, winners = {}, {}
    for event in events:
        if event.get("kind") != "settled":
            continue
        market = event.get("market")
        if event.get("profit") is not None:
            profits[event.get("run"), market] = profits[market] = event["profit"]
        if event.get("side"):
            winners[market] = event["side"]
    if results is None:
        results = [
            {"time": e["time"], "profit": e["profit"], "market": e["market"], "run": e.get("run")}
            | {"series": read_slug(e["market"])[:2], "start": read_slug(e["market"])[2]}
            for e in events
            if e.get("kind") == "settled" and "profit" in e and read_slug(e.get("market"))
        ]
    trades = [_trade(fill, profits, winners, now) for fill in fills]
    kinds = {r["series"] for r in results} | {o["series"] for o in orders}
    kinds |= {t["series"] for t in trades}
    newest = sorted(trades, key=lambda t: t["time"], reverse=True)[:TRADES]
    blind = [t for t in trades if t["result"] == "no result" and t["action"] == "buy"]
    paid = sum(t["price"] * t["shares"] + t["fee"] for t in blind)
    return {
        **_money(results, now),
        "no_result": {"markets": len({t["market"] for t in blind}), "paid": round(paid, 4)},
        "fees": round(sum(t["fee"] for t in trades), 4),
        "series": [_series(kind, results, orders, trades, now) for kind in sorted(kinds)],
        "trades": [{k: v for k, v in t.items() if k not in ("series", "run")} for t in newest],
    }


def _answers(events: list[dict], simulated: bool) -> tuple[list[dict], list[dict]]:
    """Put each answer next to its order. A refusal without an order was never sent."""
    waiting: dict[tuple, list[dict]] = {}
    orders, fills = [], []
    for event in events:
        kind, side = event.get("kind"), event.get("side")
        parsed = read_slug(event.get("market"))
        if kind not in ("order", "fill", "refused", "cancel") or side not in ("up", "down"):
            continue
        if not parsed:
            continue
        key = (event.get("run"), event.get("strategy"), event["market"], side, event.get("action"))
        queue = waiting.setdefault(key, [])
        if kind == "order":
            order = {"series": parsed[:2], "answer": None, "delay": None, "event": event}
            queue.append(order)
            orders.append(order)
        elif kind == "cancel":
            same = [o for o in queue if o["event"].get("price") == event.get("price")]
            if same:
                queue.remove(same[0])
        elif kind == "refused":
            if queue:
                order = queue.pop(0)
                order["answer"] = "refused"
                order["delay"] = _delay(order["event"], event, simulated)
            else:
                orders.append({"series": parsed[:2], "answer": "not sent", "delay": None})
        elif event.get("price") is not None and event.get("shares"):
            sent = {}
            if queue:
                order = queue.pop(0)
                order["answer"], sent = "filled", order["event"]
            fills.append((event, sent, _delay(sent, event, simulated)))
    return orders, fills


def _delay(order: dict, answer: dict, simulated: bool) -> float | None:
    if answer.get("delay") is not None:
        return answer["delay"]
    return round((answer["time"] - order["time"]) * 1000) if simulated and order else None


def _trade(fill: tuple, profits: dict, winners: dict, now: float) -> dict:
    event, sent, delay = fill
    market, run = event["market"], event.get("run")
    asset, minutes, start = read_slug(market)
    end = start + minutes * 60
    profit = profits.get((run, market), profits.get(market))
    if profit is not None:
        result = "won" if profit > 0 else "lost"
    else:
        result = "open" if now < end + NO_RESULT else "no result"
    return {
        "time": event["time"],
        "market": market,
        "series": (asset, minutes),
        "run": run,
        "side": event["side"],
        "action": event.get("action"),
        "price": event["price"],
        "shares": event["shares"],
        "fee": event.get("fee") or 0.0,
        "limit": sent.get("price"),
        "quote": sent.get("quote"),
        "fair": sent.get("fair"),
        "delay": delay,
        "left": round(end - sent.get("time", event["time"])),
        "winner": winners.get(market),
        "result": result,
        "profit": profit,
    }


def day_of(at: float) -> str:
    return datetime.fromtimestamp(at, timezone.utc).strftime("%Y-%m-%d")


def _money(results: list[dict], now: float) -> dict:
    """Totals, the curve and how far it fell from its top."""
    total = top = 0.0
    curve, falls = [], []
    for r in sorted(results, key=lambda r: r["time"]):
        total += r["profit"]
        top = max(top, total)
        curve.append([r["time"], round(total, 4)])
        falls.append([r["time"], round(total - top, 4)])
    won = sum(r["profit"] > 0 for r in results)
    today = sum(r["profit"] for r in results if day_of(r["time"]) == day_of(now))
    return {
        "total": round(total, 4),
        "today": round(today, 4),
        "highest": round(top, 4),
        "worst_fall": -min((fall for _, fall in falls), default=0.0) + 0.0,
        "fall_now": -falls[-1][1] + 0.0 if falls else 0.0,
        "markets": len(results),
        "won": won,
        "lost": len(results) - won,
        "win_rate": won / len(results) if results else None,
        "curve": thin(curve, 600),
        "falls": thin(falls, 600),
    }


def _series(kind: tuple, results: list, orders: list, trades: list, now: float) -> dict:
    """Everything about one kind of market, for example Bitcoin over 5 minutes."""
    mine = [r for r in results if r["series"] == kind]
    bought = [t for t in trades if t["series"] == kind]
    profits = [r["profit"] for r in mine]
    settled = {(r["run"], r["market"]) for r in mine}
    shares = sum(
        t["shares"] for t in bought if t["action"] == "buy" and (t["run"], t["market"]) in settled
    )
    sure = None
    if len(profits) > 1 and stdev(profits) > 0:
        sure = round(mean(profits) / (stdev(profits) / sqrt(len(profits))), 2)
    days: dict[str, list[float]] = {}
    hours: list[list[float]] = [[] for _ in range(24)]
    for r in mine:
        days.setdefault(day_of(r["time"]), []).append(r["profit"])
        hours[datetime.fromtimestamp(r["start"], timezone.utc).hour].append(r["profit"])
    total = _money(mine, now)
    return {
        "asset": kind[0],
        "minutes": kind[1],
        "profit": total["total"],
        **{k: total[k] for k in ("markets", "won", "lost", "highest", "worst_fall")},
        "per_market": round(mean(profits), 4) if profits else None,
        "best": max(profits, default=None),
        "worst": min(profits, default=None),
        "per_share": round(sum(profits) / shares, 4) if shares else None,
        "t": sure,
        "days": [
            {"day": day, "profit": round(sum(found), 4), "markets": len(found)}
            for day, found in sorted(days.items())
        ],
        "hours": [
            {"hour": hour, "profit": round(sum(found), 4), "markets": len(found)}
            for hour, found in enumerate(hours)
        ],
        "execution": _execution([o for o in orders if o["series"] == kind], bought),
        "calibration": _calibration(bought),
    }


def _average(values: list) -> float | None:
    found = [v for v in values if v is not None]
    return round(mean(found), 4) if found else None


def _execution(orders: list[dict], trades: list[dict]) -> dict:
    answers = [o["answer"] for o in orders]
    filled, refused = answers.count("filled"), answers.count("refused")
    delays = [t["delay"] for t in trades] + [o["delay"] for o in orders if o["answer"] != "filled"]
    delays = sorted(d for d in delays if d is not None)
    asked = [t for t in trades if t["limit"] is not None]
    buys = [t for t in trades if t["action"] == "buy"]
    fee = {id(t): t["fee"] / t["shares"] for t in buys}
    return {
        "orders": len(orders) - answers.count("not sent"),
        "fills": len(trades),
        "filled": filled,
        "refused": refused,
        "not_sent": answers.count("not sent"),
        "refused_part": refused / (filled + refused) if filled + refused else None,
        "delay": median(delays) if delays else None,
        "delay_p90": delays[min(len(delays) - 1, int(0.9 * len(delays)))] if delays else None,
        "delay_max": delays[-1] if delays else None,
        "seen": _average([t["quote"] for t in asked]),
        "asked": _average([t["limit"] for t in asked]),
        "paid": _average([t["price"] for t in asked or trades]),
        "slip": _average(
            [
                (t["price"] - t["quote"]) * (1 if t["action"] == "buy" else -1)
                for t in trades
                if t["quote"] is not None
            ]
        ),
        "edge_promised": _average(
            [t["fair"] - t["price"] - fee[id(t)] for t in buys if t["fair"] is not None]
        ),
        "edge_obtained": _average(
            [(t["winner"] == t["side"]) - t["price"] - fee[id(t)] for t in buys if t["winner"]]
        ),
    }


def _calibration(trades: list[dict]) -> list[dict]:
    """The chance announced when buying, against how often that side really won."""
    known = [t for t in trades if t["action"] == "buy" and t["winner"] and t["fair"] is not None]
    rows = []
    for low, high in SLICES:
        inside = [t for t in known if low <= t["fair"] < high or (high == 1 and t["fair"] >= 1)]
        if inside:
            rows.append(
                {
                    "from": low,
                    "to": high,
                    "orders": len(inside),
                    "announced": _average([t["fair"] for t in inside]),
                    "happened": _average([t["winner"] == t["side"] for t in inside]),
                    "paid": _average([t["price"] for t in inside]),
                }
            )
    return rows


# What the page asks


def outside_report(folder: Path, name: str) -> dict:
    """All the runs of the same bot, strategy and mode."""
    run, _, strategy = name.rpartition("/")
    state, events = runs.history(folder, run, strategy)
    return _header(runs.entry(state, run, strategy)) | report(events, time.time())


def paper_report(bot: Bot, now: float) -> dict:
    """A paper bot of the page: its curve has every market, its events only the last ones."""
    length, results, before = bot.minutes * 60, [], 0.0
    for at, profit in bot.trader.curve:
        start = rules.current_start(bot.minutes, at) - length
        results.append(
            {"time": at, "profit": profit - before, "start": start, "run": None}
            | {"market": rules.slug(bot.asset, bot.minutes, start)}
            | {"series": (bot.asset, bot.minutes)}
        )
        before = profit
    found = report(list(bot.events), now, results, simulated=True)
    won, lost = bot.trader.won, bot.trader.lost
    counted = {"won": won, "lost": lost, "markets": won + lost, "fees": round(bot.trader.fees, 4)}
    counted["win_rate"] = won / (won + lost) if won + lost else None
    return _header(bot.state()) | found | counted


def _header(entry: dict) -> dict:
    keys = ("id", "bot", "mode", "status", "reason", "started", "asset", "minutes")
    strategy = entry["strategy"]
    return {key: entry.get(key) for key in keys} | {
        "name": strategy.get("name"),
        "preset": strategy.get("preset"),
        "about": strategy.get("about"),
    }


def paper_live(bot: Bot, board) -> dict:
    now, state = board.clock(), bot.state()
    found = board.current(bot.asset, bot.minutes)
    market, feeds, lines, events = None, {}, [], []
    strategy = describe(bot.trader)
    if found and found.moment:
        seen = live(bot.trader, found.moment, now)
        market, feeds, lines = _seconds(seen["market"]), seen["feeds"], found.lines
        strategy |= seen["strategy"]
        events = [e for e in bot.events if e.get("market") == market["slug"]]
    return _header(state) | {
        "time": now,
        "banners": banners(state["status"], 0, feeds, board.problem),
        "feeds": feeds,
        "limits": [],
        "market": market,
        "strategy": strategy,
        "lines": _whole(lines),
        "events": events,
    }


def outside_live(folder: Path, name: str, board) -> dict:
    """What the bot wrote last, completed by the live markets of the page."""
    run, _, strategy = name.rpartition("/")
    state, _ = runs.related(folder, run, strategy)
    entry = runs.entry(state, run, strategy)
    age = max(0.0, time.time() - state.get("time", 0) / 1000)
    market = _seconds(state["market"]) if state.get("market") else None
    lines, events = [], []
    if market:
        slug = market["slug"]
        lines = runs.points(folder, [run], slug, last=True)
        events = [e for e in runs.events(folder, run, strategy) if e.get("market") == slug]
        found = board.rounds.get(slug)
        if found:
            lines = lines or found.lines
            if found.moment and "bids" not in market:
                moment, fair = found.moment, found.moment.fair()
                market |= {"strike": found.market.strike, "price": moment.price}
                market |= {"fair": fair.up if fair else None}
                market |= {"bids": moment.book.bids("up")[:3], "asks": moment.book.asks("up")[:3]}
    return _header(entry) | {
        "time": time.time(),
        "banners": banners(entry["status"], age, entry["feeds"]),
        "feeds": entry["feeds"],
        "limits": entry["limits"],
        "market": market,
        "strategy": entry["strategy"],
        "lines": _whole(lines),
        "events": events,
    }


def _whole(lines: list[dict]) -> list[dict]:
    """The page draws these: each line has every value, known or not."""
    return [{key: line.get(key) for key in LINE} for line in lines]


def _seconds(market: dict) -> dict:
    return market | {key: market[key] / 1000 for key in ("start", "end") if market.get(key)}


class _Watching(Strategy):
    def decide(self, view) -> None:
        return None


def recorded(path: Path, slug: str) -> tuple[dict, list[dict]] | None:
    """A market and its lines, from the recording of `updown run`."""
    parsed = read_slug(slug)
    if not parsed or not Path(path).exists():
        return None
    asset, minutes, start = parsed
    store = Store(path, read_only=True)
    try:
        tape = store.tape(asset, minutes, start)
        if tape is None:
            return None
        first = start - HISTORY * minutes * 60
        before = list(store.tapes(asset, minutes, first, start - 1))
    finally:
        store.close()
    told = replay(tape, _Watching(), 1.0, before)
    return told["market"], told["lines"]


def market_replay(
    slug: str, events: list[dict], points: list[dict], recording: Path, board
) -> dict | None:
    """One market to draw again: the points of the bot, or else what was recorded."""
    parsed = read_slug(slug)
    if not parsed:
        raise ValueError("No such market")
    asset, minutes, start = parsed
    found = recorded(recording, slug)
    open_now = board.rounds.get(slug)
    lines = points or (open_now.lines if open_now else found[1] if found else [])
    if not lines:
        return None
    known = found[0] if found else {}
    strikes = [p["strike"] for p in points if p.get("strike")]
    strike = strikes[-1] if strikes else known.get("strike")
    if strike is None and open_now:
        strike = open_now.market.strike
    events = [e for e in events if e.get("market") == slug]
    winner = next((e["side"] for e in events if e["kind"] == "settled" and e.get("side")), None)
    market = {"slug": slug, "asset": asset, "minutes": minutes, "start": start}
    market |= {"end": start + minutes * 60, "strike": strike}
    market["winner"] = winner or known.get("winner")
    return {"market": market, "lines": _whole(lines), "events": events}


def outside_replay(folder: Path, name: str, slug: str, recording: Path, board) -> dict | None:
    run, _, strategy = name.rpartition("/")
    _, names = runs.related(folder, run, strategy)
    _, events = runs.history(folder, run, strategy)
    return market_replay(slug, events, runs.points(folder, names, slug), recording, board)
