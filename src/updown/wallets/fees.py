"""Polymarket fees: taker fee, maker rebate and taker levels.

Only takers pay a fee: shares * rate * (price * (1 - price)) ** exponent. Makers get back a
part of the fee their fills stand for. Each market has its own rate. The table below is used
when a market does not give it.
"""

from __future__ import annotations

from datetime import datetime, timezone

# category: taker fee rate, maker rebate share, weight in the taker volume
CATEGORY_FEES = {
    "crypto": (0.07, 0.20, 2.3),
    "sports": (0.05, 0.15, 1.0),
    "finance": (0.04, 0.25, 1.3),
    "politics": (0.04, 0.25, 1.3),
    "mentions": (0.04, 0.25, 1.3),
    "tech": (0.04, 0.25, 1.3),
    "economics": (0.05, 0.25, 1.7),
    "culture": (0.05, 0.25, 1.7),
    "weather": (0.05, 0.25, 1.7),
    "other": (0.05, 0.25, 1.7),
    "geopolitics": (0.00, 0.00, 0.0),
}

# weighted volume needed over 30 days, name, discount on taker fees
TAKER_TIERS = [
    (0, "none", 0.00),
    (2_000, "Bronze", 0.03),
    (20_000, "Silver", 0.08),
    (200_000, "Gold", 0.18),
    (1_000_000, "Platinum", 0.32),
    (4_000_000, "Diamond", 0.44),
    (10_000_000, "Obsidian", 0.50),
]
TAKER_PROGRAM_START = int(datetime(2026, 5, 28, tzinfo=timezone.utc).timestamp())
VOLUME_WINDOW = 30 * 86400  # seconds

# words found in the tags of a market, first match wins
TAG_CATEGORIES = {
    "geopolitics": ("geopolitics", "world", "war", "ceasefire"),
    "crypto": (
        "crypto",
        "crypto prices",
        "bitcoin",
        "ethereum",
        "up or down",
        "solana",
        "xrp",
        "dogecoin",
        "bnb",
        "hyperliquid",
    ),
    "sports": (
        "sports",
        "esports",
        "games",
        "soccer",
        "nba",
        "nfl",
        "mlb",
        "nhl",
        "tennis",
        "ufc",
        "mma",
        "boxing",
        "f1",
        "golf",
        "cricket",
        "rugby",
        "hockey",
        "basketball",
        "football",
        "baseball",
        "counter strike 2",
        "league of legends",
        "dota 2",
        "valorant",
    ),
    "weather": (
        "weather",
        "temperature",
        "daily temperature",
        "highest temperature",
        "climate",
        "hurricane",
    ),
    "finance": (
        "finance",
        "stocks",
        "fed",
        "interest rates",
        "earnings",
        "indices",
        "s&p 500",
        "nasdaq",
        "gold",
        "oil",
        "forex",
    ),
    "economics": (
        "economics",
        "economy",
        "inflation",
        "cpi",
        "gdp",
        "macro",
        "jobs report",
        "unemployment",
    ),
    "mentions": ("mentions", "mention markets", "say", "tweet"),
    "tech": ("tech", "ai", "science", "technology", "space", "openai", "apple", "tesla"),
    "culture": (
        "culture",
        "pop culture",
        "entertainment",
        "music",
        "movies",
        "tv",
        "awards",
        "box office",
        "celebrities",
    ),
    "politics": (
        "politics",
        "elections",
        "world elections",
        "u.s. politics",
        "congress",
        "senate",
        "trump",
        "global elections",
        "international election props",
    ),
}


def category_from_fee_type(fee_type: str | None) -> str | None:
    """`crypto_fees_v2` gives crypto, `weather_fees` gives weather."""
    head = (fee_type or "").split("_fees")[0].strip().lower()
    return head if head in CATEGORY_FEES else None


def category_from_tags(tags: list | None) -> str:
    labels = {(tag or "").strip().lower() for tag in tags or []}
    for category, words in TAG_CATEGORIES.items():
        if labels.intersection(words):
            return category
    return "other"


def fee_equivalent(shares: float, price: float, rate: float, exponent: float = 1.0) -> float:
    """The fee before rounding. Maker rebates are a share of it."""
    if shares <= 0 or rate <= 0 or not 0 < price < 1:
        return 0.0
    return shares * rate * (price * (1.0 - price)) ** exponent


def taker_fee(shares: float, price: float, rate: float, exponent: float = 1.0) -> float:
    """The fee a taker pays: 5 decimals, nothing under 0.00001."""
    fee = round(fee_equivalent(shares, price, rate, exponent), 5)
    return fee if fee >= 0.00001 else 0.0


def tier_index(volume: float) -> int:
    """The level reached with this weighted 30-day volume."""
    return max(i for i, tier in enumerate(TAKER_TIERS) if i == 0 or volume >= tier[0])


def find_tier(name: str) -> int | None:
    wanted = name.strip().lower()
    return next((i for i, tier in enumerate(TAKER_TIERS) if tier[1].lower() == wanted), None)


def weighted_volume(usd: float, price: float, category: str) -> float:
    """What one taker trade adds to the volume that decides the level."""
    weight = CATEGORY_FEES.get(category, CATEGORY_FEES["other"])[2]
    return max(0.0, usd) * max(0.0, 1.0 - price) * weight
