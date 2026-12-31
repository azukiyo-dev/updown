"""The rules of the rewards: how an order scores, what a market is like, what to do there."""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timezone

REWARDS_URL = "https://clob.polymarket.com/rewards/markets/current"
MARKETS_URL = "https://gamma-api.polymarket.com/markets"
BOOK_URL = "https://clob.polymarket.com/book"

TOP = 110  # markets looked at, the biggest pools first
SMALLEST_POOL = 20.0  # dollars a day
SPREAD = 3.0  # cents, when a market does not say how far an order may be
SMALLEST = 20  # shares, when a market does not say the smallest order
BIG = 200  # shares, the second size that is tried
DISTANCE = 0.005  # our order is taken to be this far from the middle
ASK = 0.01  # the advised prices are this far above the middle
FAVORITE, LONGSHOT = 0.85, 0.15
NEAR_THE_END = 48 * 3600
NEWS = re.compile(
    r"release|announce|report|debut|launch|Fed |FOMC|CPI|GDP|earnings|"
    r"unveil|sign |law|indict|verdict|ruling|vote|election night",
    re.IGNORECASE,
)
WEATHER = re.compile(r"(highest|lowest) temperature in (.+?) (?:be|on)", re.IGNORECASE)
MARGIN = {"F": 1.0, "C": 0.5}  # degrees past the rounding before a range is lost
NICKNAMES = {"nyc": "new york", "kl": "kuala lumpur"}

Level = tuple[float, float]  # price, shares


@dataclass(frozen=True, slots=True)
class Reward:
    """A market that pays for orders left in its book."""

    condition: str
    pool: float  # dollars a day
    max_spread: float  # how far from the middle an order still counts
    min_size: float


@dataclass(frozen=True, slots=True)
class Market:
    title: str
    token: str  # of its first outcome
    end: float | None
    game: float | None  # when the game starts


def read_reward(item: object) -> Reward | None:
    try:
        return Reward(
            str(item["condition_id"]),
            float(item.get("total_daily_rate") or 0),
            float(item.get("rewards_max_spread") or SPREAD) / 100,
            float(item.get("rewards_min_size") or SMALLEST),
        )
    except (KeyError, TypeError, ValueError, AttributeError):
        return None


def read_market(data: object) -> Market | None:
    """The answer about one market. Nothing when it is unknown or closed."""
    try:
        found = data[0]
        if found.get("closed"):
            return None
        token = json.loads(found.get("clobTokenIds") or "[]")[0]
        title = str(found.get("question") or "")
        end, game = parse_time(found.get("endDate")), parse_time(found.get("gameStartTime"))
        return Market(title, str(token), end, game)
    except (KeyError, IndexError, TypeError, ValueError, AttributeError):
        return None


def read_book(data: object) -> tuple[list[Level], list[Level]]:
    try:
        bids, asks = (
            [(float(order["price"]), float(order["size"])) for order in data.get(side) or []]
            for side in ("bids", "asks")
        )
    except (KeyError, TypeError, ValueError, AttributeError):
        return [], []
    return bids, asks


def parse_time(text: object) -> float | None:
    if not isinstance(text, str) or not text:
        return None
    text = text.replace("Z", "+00:00").replace(" ", "T")
    text = re.sub(r"(T[\d:.]+[+-]\d\d)$", r"\1:00", text)
    try:
        moment = datetime.fromisoformat(text)
    except ValueError:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.timestamp()


def candidates(rewards: list[Reward]) -> list[Reward]:
    worth = [reward for reward in rewards if reward.pool >= SMALLEST_POOL]
    return sorted(worth, key=lambda reward: -reward.pool)[:TOP]


def score(max_spread: float, distance: float, size: float) -> float:
    """What an order counts for, this far from the middle."""
    if 0.0 <= distance <= max_spread:
        return ((max_spread - distance) / max_spread) ** 2 * size
    return 0.0


def share(max_spread: float, size: float, competition: float) -> float:
    """The part of the pool that our order would get, next to the orders already there."""
    ours = score(max_spread, DISTANCE, size)
    return ours / (ours + competition) if ours + competition > 0 else 0.0


def measure(
    bids: list[Level], asks: list[Level], max_spread: float, min_size: float
) -> tuple[float | None, float | None, float]:
    """The middle, the spread in cents, and what the orders already there count for.

    Orders under the smallest size do not count, and do not move the middle either."""
    if not bids or not asks:
        return None, None, 0.0
    big_bids = [(price, size) for price, size in bids if size >= min_size]
    big_asks = [(price, size) for price, size in asks if size >= min_size]
    bid = max(price for price, _ in big_bids or bids)
    ask = min(price for price, _ in big_asks or asks)
    mid = (bid + ask) / 2
    competition = sum(score(max_spread, mid - price, size) for price, size in big_bids)
    competition += sum(score(max_spread, price - mid, size) for price, size in big_asks)
    return mid, round(100 * (ask - bid), 1), competition


def classify(
    title: str,
    mid: float,
    end: float | None,
    game: float | None,
    now: float,
    alert: str = "",
) -> tuple[str, str]:
    """The kind of market and what to do there.

    Weather and crypto come before sport: they have a game start too."""
    if WEATHER.search(title):
        return "weather", alert
    if "Up or Down" in title:
        return "crypto", (
            "Very short market: only a program can keep orders there, see the Queue page."
            " A fill is exposed to the final average."
        )
    if game:
        if game > now:
            return "sport-pre", "Place the orders now, take them back when the game starts."
        if end and end > now:
            return "sport-live", "Danger: the game is being played and the price keeps moving."
    if end and end - now < NEAR_THE_END and (mid >= FAVORITE or mid <= LONGSHOT):
        side = "Yes" if mid >= FAVORITE else "No"
        return "favorite", (
            f"A fill leaves you with {side}, the favorite."
            " Outside 10¢ to 90¢, orders on both sides are required."
        )
    if NEWS.search(title):
        return "news", "Take the orders back before the news comes out."
    return "calm", ""


def weather_alert(title: str, today: Mapping[str, Mapping]) -> str:
    """What the temperatures seen today say about a range.

    `today` gives for a city {"max": 81.0, "min": 60.0, "unit": "F"}."""
    found, span = WEATHER.search(title), _range(title)
    if not found or span is None:
        return ""
    highest = found.group(1).lower() == "highest"
    where = found.group(2).strip().lower()
    day = next((day for city, day in today.items() if _same_city(city, where)), {})
    value = day.get("max" if highest else "min")
    if value is None:
        return ""
    low, high = span
    margin = MARGIN.get(day.get("unit"), 1.0)
    if highest:  # it can only go up
        lost = high is not None and value >= high + 0.5 + margin
        gap = (high if low is None else low) - value
        word, place = "highest", "under"
    else:  # it can only go down
        lost = low is not None and value <= low - 0.5 - margin
        gap = value - (low if high is None else high)
        word, place = "lowest", "over"
    if lost:
        return "Already lost by what was measured: only No can win."
    if 0 <= gap <= 1.0:
        return f"Close: {word} so far {value:.1f}, {gap:.1f}° {place} this range."
    return ""


def _range(title: str) -> tuple[float | None, float | None] | None:
    """The degrees of the question, None for an end that is open."""
    text = title.replace("°", "")
    if found := re.search(r"between (-?\d+)-(-?\d+)", text):
        return float(found[1]), float(found[2])
    if found := re.search(r"be (-?\d+)[CF]? or below", text):
        return None, float(found[1])
    if found := re.search(r"be (-?\d+)[CF]? or (?:higher|above)", text):
        return float(found[1]), None
    if found := re.search(r"be (-?\d+)", text):
        return float(found[1]), float(found[1])
    return None


def _same_city(city: str, where: str) -> bool:
    name = NICKNAMES.get(city.lower(), city.lower())
    squeezed = re.sub(r"[^a-z]", "", name)
    return squeezed in re.sub(r"[^a-z]", "", where) or name[:5] in where


def line(
    reward: Reward,
    market: Market,
    bids: list[Level],
    asks: list[Level],
    now: float,
    alert: str = "",
) -> dict:
    """What the page says about one market."""
    mid, spread, competition = measure(bids, asks, reward.max_spread, reward.min_size)
    small = share(reward.max_spread, reward.min_size, competition)
    big = share(reward.max_spread, BIG, competition)
    middle = 0.5 if mid is None else mid
    kind, advice = classify(market.title, middle, market.end, market.game, now, alert)
    return {
        "title": market.title[:90],
        "kind": kind,
        "advice": advice,
        "pool": round(reward.pool),
        "mid": None if mid is None else round(mid, 3),
        "spread_c": spread,
        "min_size": reward.min_size,
        "max_spread_c": round(reward.max_spread * 100, 1),
        "part_min_pct": round(100 * small),
        "part_200_pct": round(100 * big),
        "exp_min": round(small * reward.pool, 1),
        "exp_200": round(big * reward.pool, 1),
        "ask_yes": None if mid is None else round(mid + ASK, 3),
        "ask_no": None if mid is None else round(1 - (mid - ASK), 3),
        "end": market.end,
        "game": market.game,
        "book_empty": mid is None,
    }
