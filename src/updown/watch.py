"""What a bot sees right now, and how to say it: for the screen, the plain lines and the page."""

from __future__ import annotations

from updown import rules
from updown.backtest import line_of
from updown.engine import Hand, Moment, Trader
from updown.fair import soften
from updown.strategies.base import Strategy
from updown.strategies.fair_price import highest_price

# What is written in the code of a strategy and not in its settings: the buying windows in
# seconds before the end, and the strategies that do not only look at the favorite.
WINDOWS = {"sudden-drop": ((62, 10), (240, 90)), "late-shots": ((16, 4),)}
EITHER_SIDE = ("sudden-drop",)


def cents(value: float) -> str:
    return f"{round(value * 100, 1) + 0.0:g}¢"


def money(value: float) -> str:
    return f"${abs(value):,.2f}"


def gain(value: float) -> str:
    sign = "-" if value <= -0.005 else "+" if value >= 0.005 else ""
    return sign + money(value)


def words(event: dict) -> str:
    """An event as one short sentence, for the screen and for the plain lines."""
    kind, side, action = event.get("kind"), event.get("side"), event.get("action")
    price, shares, profit = event.get("price"), event.get("shares"), event.get("profit")
    text = event.get("text") or ""
    name = side.title() if side in ("up", "down") else ""
    delay = f", {event['delay']} ms" if event.get("delay") is not None else ""
    if kind in ("order", "fill") and action in ("split", "merge"):
        verb = {"split": "split", "merge": "merged"}[action]
        said = f"{verb if kind == 'fill' else 'asked to ' + action} {shares or 0:.0f} pairs"
        return said + (f", {gain(profit)}" if profit is not None else "")
    if kind == "order" and price is not None:
        most = "at most" if action == "buy" else "at least"
        said = f"asked to {action} {name} at {cents(price)} {most}"
        return f"{said}. {text}" if text else said
    if kind == "fill" and price is not None and shares is not None:
        said = f"{'bought' if action == 'buy' else 'sold'} {shares:.1f} {name} at {cents(price)}"
        if action == "buy":
            said += f" for {money(price * shares)}"
        elif profit is not None:
            said += f", {gain(profit)}"
        return said + delay
    if kind == "settled" and profit is not None:
        return f"{name + ' won' if name else 'Market over'}: {gain(profit)}"
    if kind == "refused" and name:
        return f"refused to {action} {name}: {text}{delay}"
    if kind == "cancel" and name:
        return f"cancelled {action} {name}" + (f" at {cents(price)}" if price else "")
    return text or str(kind)


def read_slug(slug: object) -> tuple[str, int, int] | None:
    parts = str(slug).split("-")
    if len(parts) != 4 or parts[1] != "updown" or not parts[2].endswith("m"):
        return None
    if len(parts[3]) > 12:  # not a time
        return None
    try:
        return parts[0], int(parts[2][:-1]), int(parts[3])
    except ValueError:
        return None


def chance(strategy: Strategy, moment: Moment, side: str) -> float | None:
    """The chance this side wins, as the strategy sees it, with its caution."""
    fair = moment.fair()
    return soften(fair.of(side), getattr(strategy, "caution", 1.0)) if fair else None


def edge_of(strategy: Strategy, moment: Moment, side: str) -> float | None:
    value, ask = chance(strategy, moment, side), moment.ask(side)
    return None if value is None or ask is None else value - ask - rules.fee(ask)


def windows(strategy: Strategy) -> list[tuple[float, float]]:
    """When the strategy buys: from and to, in seconds before the end of the market."""
    units = {s.key: s.unit for s in strategy.settings}
    values = strategy.values
    if units.get("begin") == "s left" and "stop" in values:
        return [(values["begin"], values["stop"])]
    found = WINDOWS.get(strategy.id, ())
    if strategy.id == "sudden-drop" and not values.get("early"):
        found = found[:1]
    return list(found)


def waits(strategy: Strategy, moment: Moment, hand: Hand) -> list[dict]:
    """The conditions of a strategy that can be checked from outside, read in its settings."""
    units = {s.key: s.unit for s in strategy.settings}
    values, rows = strategy.values, []

    def add(name: str, want: str, now: str, met: bool) -> None:
        rows.append({"name": name, "want": want, "now": now, "met": bool(met)})

    middle, move = moment.book.middle(), None
    side = "up" if middle is None or middle >= 0.5 else "down"
    if units.get("move") == "bp in 60 s":
        move = moment.prices.move(60, moment.now)
        side = side if move is None else "up" if move > 0 else "down"
    if strategy.id in EITHER_SIDE:
        found = {s: edge_of(strategy, moment, s) for s in ("up", "down")}
        side = max(found, key=lambda s: -9 if found[s] is None else found[s])
    side = hand.side or side
    ask, fair, left = moment.ask(side), moment.fair(), moment.left
    said = f"{side.title()} {cents(ask)}" if ask is not None else "no seller"

    buying = windows(strategy)
    if buying:
        parts = " or ".join(f"{first:g} to {last:g}" for first, last in buying)
        want = f"from {parts} s left" if len(buying) == 1 else f"{parts} s left"
        met = any(last <= left <= first for first, last in buying)
        add("Time", want, f"{left:.0f} s left", met)
    if units.get("begin") == "s before":
        wait = moment.market.start - moment.now
        now = f"starts in {wait:.0f} s" if wait > 0 else "started"
        add("Time", f"{values['begin']:g} s before the start", now, 0 < wait <= values["begin"])
    if units.get("move") == "bp in 60 s":
        now = "not known" if move is None else f"{move:+.1f} bp"
        met = move is not None and abs(move) >= values["move"]
        add("Move", f"{values['move']:g} bp in 60 s at least", now, met)
    if units.get("noise") == "bp per second":
        usual = moment.prices.step_move(120, moment.now)
        now = "not known" if usual is None else f"{usual:.2f} bp"
        met = usual is not None and usual <= values["noise"]
        add("Calm market", f"{values['noise']:g} bp per second at most", now, met)
    if "lowest" in values and "highest" in values:
        low, high = values["lowest"], values["highest"]
        met = ask is not None and low <= ask <= high
        add("Price", f"{cents(low)} to {cents(high)}", said, met)
    if units.get("price") == "$":
        met = ask is not None and values["price"] < ask < 0.99
        add("Price", f"above {cents(values['price'])}", said, met)
    if units.get("edge", "").startswith("$"):
        need = values["edge"]
        if hand.entries and "edge_more" in values:
            need = values["edge_more"]
        if values.get("edge_share") and ask is not None:
            need = min(need, max(0.03, values["edge_share"] * (1 - ask)))
        edge = edge_of(strategy, moment, side)
        now = "not known" if edge is None else f"{side.title()} {cents(edge)}"
        add("Edge", f"{cents(need)} at least", now, edge is not None and edge >= need)
        if rows[-1]["met"]:  # the most it would pay now
            rows[-1]["limit"] = highest_price(ask, chance(strategy, moment, side), need)
            rows[-1]["side"] = side
    if units.get("z_low") == "usual moves":
        low, high = values["z_low"], values["z_high"]
        z = None if fair is None else abs(fair.z)
        now = "not known" if z is None else f"{z:.1f}"
        add("Lead", f"{low:g} to {high:g} usual moves", now, z is not None and low <= z <= high)
    if units.get("distance") == "bp":
        far = None if fair is None else abs(fair.distance)
        now = "not known" if far is None else f"{far:.1f} bp"
        met = far is not None and far >= values["distance"]
        add("Distance", f"{values['distance']:g} bp at least", now, met)
    if "orders" in values:
        parts = hand.memory.__dict__.get("counts")
        done = parts["late" if left <= 62 else "early"] if parts else hand.entries
        add("Orders", f"under {values['orders']:g}", str(done), done < values["orders"])
    return rows


def live(trader: Trader, moment: Moment, now: float) -> dict:
    """The market as the bot sees it, to show it and to write it in `state.json`."""
    market, book, prices = moment.market, moment.book, moment.prices
    hand = trader.hands.get(market.slug) or Hand(market)
    fair, coin = moment.fair(), prices.binance_last
    ages = {"book": now - book.time}
    if prices.oracle:
        ages["oracle"] = now - max(prices.oracle)
    if coin:
        ages["binance"] = now - coin[1]
    sending = [
        {"side": o.side, "action": o.action, "price": o.limit, "dollars": o.dollars}
        | {"shares": o.shares}
        for _, slug, o in trader.waiting
        if slug == market.slug
    ]
    held = sum(shares * (book.bid(side) or 0) for side, shares in hand.shares.items())
    return {
        "market": {
            "slug": market.slug,
            "asset": market.asset,
            "minutes": market.minutes,
            "start": market.start * 1000,
            "end": market.end * 1000,
            "strike": market.strike,
            "price": moment.price,
            "binance": coin[0] if coin else None,
            "fair": round(fair.up, 4) if fair else None,
            "chance": chance(trader.strategy, moment, "up"),
            "bids": book.bids("up")[:3],
            "asks": book.asks("up")[:3],
        },
        "feeds": {name: max(0, round(age * 1000)) for name, age in ages.items()},
        "strategy": {
            "sending": sending,
            "entries": hand.entries,
            "at_bid": round(held + hand.money, 4),
            "waits": waits(trader.strategy, moment, hand),
            "windows": windows(trader.strategy),
        },
    }


def point(moment: Moment) -> dict:
    """One line of `points.jsonl`: the market at this second."""
    line, coin = line_of(moment), moment.prices.binance_last
    return line | {
        "time": line["time"] * 1000,
        "market": moment.market.slug,
        "strike": moment.market.strike,
        "binance": coin[0] if coin else None,
    }
