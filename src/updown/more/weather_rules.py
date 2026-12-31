"""The temperature markets: the cities, the ranges, and what the paper bots buy."""

from __future__ import annotations

import re
from datetime import date
from typing import NamedTuple

from updown.more.range_markets import ABOVE, BELOW


class City(NamedTuple):
    name: str
    station: str  # the weather station the market is settled with
    zone: str
    unit: str
    slug: str  # in the names of the events


# The highest temperature of Hong Kong, Moscow and Shenzhen is settled with other sources
# than a METAR station, so these three are left out.
CITIES = {
    "nyc": City("New York", "LGA", "America/New_York", "F", "nyc"),
    "atlanta": City("Atlanta", "ATL", "America/New_York", "F", "atlanta"),
    "chicago": City("Chicago", "ORD", "America/Chicago", "F", "chicago"),
    "dallas": City("Dallas", "DAL", "America/Chicago", "F", "dallas"),
    "miami": City("Miami", "MIA", "America/New_York", "F", "miami"),
    "seoul": City("Seoul", "RKSI", "Asia/Seoul", "C", "seoul"),
    "tokyo": City("Tokyo", "RJTT", "Asia/Tokyo", "C", "tokyo"),
    "london": City("London", "EGLC", "Europe/London", "C", "london"),
    "paris": City("Paris", "LFPB", "Europe/Paris", "C", "paris"),
    "shanghai": City("Shanghai", "ZSPD", "Asia/Shanghai", "C", "shanghai"),
    "wellington": City("Wellington", "NZWN", "Pacific/Auckland", "C", "wellington"),
    "toronto": City("Toronto", "CYYZ", "America/Toronto", "C", "toronto"),
    "chongqing": City("Chongqing", "ZUCK", "Asia/Shanghai", "C", "chongqing"),
    "wuhan": City("Wuhan", "ZHHH", "Asia/Shanghai", "C", "wuhan"),
    "munich": City("Munich", "EDDM", "Europe/Berlin", "C", "munich"),
    "taipei": City("Taipei", "RCSS", "Asia/Taipei", "C", "taipei"),
    "busan": City("Busan", "RKPK", "Asia/Seoul", "C", "busan"),
    "kl": City("Kuala Lumpur", "WMKK", "Asia/Kuala_Lumpur", "C", "kuala-lumpur"),
    "guangzhou": City("Guangzhou", "ZGGG", "Asia/Shanghai", "C", "guangzhou"),
    "beijing": City("Beijing", "ZBAA", "Asia/Shanghai", "C", "beijing"),
    "milan": City("Milan", "LIMC", "Europe/Rome", "C", "milan"),
    "chengdu": City("Chengdu", "ZUUU", "Asia/Shanghai", "C", "chengdu"),
    "singapore": City("Singapore", "WSSS", "Asia/Singapore", "C", "singapore"),
    "madrid": City("Madrid", "LEMD", "Europe/Madrid", "C", "madrid"),
    "helsinki": City("Helsinki", "EFHK", "Europe/Helsinki", "C", "helsinki"),
    "telaviv": City("Tel Aviv", "LLBG", "Asia/Jerusalem", "C", "tel-aviv"),
    "istanbul": City("Istanbul", "LTFM", "Europe/Istanbul", "C", "istanbul"),
}
# The name of a city in the questions of the markets, when it is not the one shown.
ASKED_AS = {"nyc": "New York City"}
# These also have a market on the lowest temperature.
LOWEST_TOO = ("nyc", "london", "paris", "seoul", "tokyo", "miami", "shanghai")
# Degrees past the rounding of half a degree before a range counts as dead.
MARGIN = {"F": 1.0, "C": 0.5}
BOT_HOURS = (8.0, 23.0)  # local, the books sleep at night
LIKELY_FROM = {"highest": 17, "lowest": 12}  # the hour the high or the low is almost set
CHEAPEST_NO = 0.30
MONTHS = (
    "january february march april may june july august september october november december"
).split()


def _bot(kind: str, name: str, note: str, **settings) -> dict:
    return {"kind": kind, "name": name, "note": note, **settings}


BOTS = {
    "dn_cap95": _bot(
        "dead_no", "Dead, up to 95¢", "Buys No on dead ranges", most=0.95, margins=1
    ),
    "dn_cap97": _bot(
        "dead_no", "Dead, up to 97¢", "Buys No on dead ranges", most=0.97, margins=1
    ),
    "dn_cap99": _bot(
        "dead_no", "Dead, up to 99¢", "Buys No on dead ranges", most=0.99, margins=1
    ),
    "dn_marge2": _bot(
        "dead_no", "Twice the margin", "Dead by twice the margin, up to 97¢", most=0.97, margins=2
    ),
    "dn_midi": _bot(
        "dead_no",
        "Dead before 16:00",
        "No on dead ranges before 16:00 there, up to 97¢",
        most=0.97,
        margins=1,
        before=16,
    ),
    "dn_frais": _bot(
        "dead_no",
        "Just dead",
        "No only in the 30 minutes after a range dies, up to 97¢",
        most=0.97,
        margins=1,
        fresh=30,
    ),
    "lk_16h": _bot(
        "locked",
        "High after 16:00",
        "Yes on the range of the high, 50 to 95¢",
        after=16,
        least=0.50,
        most=0.95,
    ),
    "lk_15h": _bot(
        "locked",
        "High after 15:00",
        "Yes on the range of the high, 80 to 97¢",
        after=15,
        least=0.80,
        most=0.97,
    ),
    "lk_17h": _bot(
        "locked",
        "High after 17:00",
        "Yes on the range of the high, 50 to 95¢",
        after=17,
        least=0.50,
        most=0.95,
    ),
    "ramp_985": _bot(
        "ramp",
        "High, last cents",
        "Yes on the range of the high after 16:30, 95 to 98.5¢",
        after=16.5,
        least=0.95,
        most=0.985,
    ),
    "fav_10h": _bot("fav", "Favorite at 10:00", "Control: buys the favorite", at=10),
    "fav_12h": _bot("fav", "Favorite at 12:00", "Control: buys the favorite", at=12),
    "low_lk_9h": _bot(
        "locked_low",
        "Low after 9:00",
        "Yes on the range of the low, 50 to 95¢",
        after=9,
        least=0.50,
        most=0.95,
    ),
    "low_lk_12h": _bot(
        "locked_low",
        "Low after 12:00",
        "Yes on the range of the low, 70 to 97¢",
        after=12,
        least=0.70,
        most=0.97,
    ),
    "low_dn_97": _bot(
        "dead_no_low", "Dead low ranges", "No on dead ranges of the low, up to 97¢", most=0.97,
        margins=1,
    ),
    "pers_9h": _bot(
        "persistence", "Yesterday's range", "Test: yesterday's winner at 9:00, up to 60¢", at=9,
        most=0.60,
    ),
}  # fmt: skip


def parse_range(question: str | None) -> tuple[int, int] | None:
    text = (question or "").replace("°", "")
    if found := re.search(r"between (-?\d+)-(-?\d+)", text):
        return int(found[1]), int(found[2])
    if found := re.search(r"be (-?\d+)[CF] on", text):
        return int(found[1]), int(found[1])
    if found := re.search(r"be (-?\d+)[CF] or below", text):
        return BELOW, int(found[1])
    if found := re.search(r"be (-?\d+)[CF] or (?:higher|above)", text):
        return int(found[1]), ABOVE
    return None


def label(lo: int, hi: int, unit: str) -> str:
    if lo == BELOW:
        return f"{hi}°{unit} or below"
    if hi == ABOVE:
        return f"{lo}°{unit} or higher"
    if lo == hi:
        return f"{lo}°{unit}"
    return f"{lo} to {hi}°{unit}" if lo < 0 else f"{lo}-{hi}°{unit}"


def to_unit(fahrenheit: float, unit: str) -> float:
    # Rounded, or 87.8 F would give 30.999999999999996 C and miss a limit at 31.
    return fahrenheit if unit == "F" else round((fahrenheit - 32) / 1.8, 4)


def in_range(degrees: float, lo: int, hi: int) -> bool:
    """The result is rounded to a whole degree."""
    return lo <= round(degrees) <= hi


def is_dead(high: float, hi: int, unit: str, margins: float = 1) -> bool:
    """The high of the day only goes up: past this, the range cannot win any more."""
    return hi != ABOVE and high >= hi + 0.5 + MARGIN[unit] * margins


def is_dead_low(low: float, lo: int, unit: str, margins: float = 1) -> bool:
    """The same for the low of the day, which only goes down."""
    return lo != BELOW and low <= lo - 0.5 - MARGIN[unit] * margins


def state_of(kind: str, found: dict, extreme: float | None, unit: str, hour: float) -> str:
    """What the station says about a range: dead, certain, likely, holds or open.

    `extreme` is the high of the day for `highest`, its low for `lowest`."""
    lo, hi, margin = found["lo"], found["hi"], MARGIN[unit]
    if extreme is None:
        return "open"
    if kind == "highest":
        if is_dead(extreme, hi, unit):
            return "dead"
        if hi == ABOVE and extreme >= lo - 0.5 + margin:
            return "certain"
    else:
        if is_dead_low(extreme, lo, unit):
            return "dead"
        if lo == BELOW and extreme <= hi + 0.5 - margin:
            return "certain"
    if not in_range(extreme, lo, hi):
        return "open"
    return "likely" if hour >= LIKELY_FROM[kind] else "holds"


def event_slug(city: str, day: date, kind: str) -> str:
    month = MONTHS[day.month - 1]
    return f"{kind}-temperature-in-{CITIES[city].slug}-on-{month}-{day.day}-{day.year}"


def range_key(found: dict) -> str:
    return f"{found['lo']}_{found['hi']}"


def wanted(bot: dict, place: dict) -> list[tuple[str, dict, str, float, float]]:
    """What a bot would buy in a city now: (kind, range, side, least price, most price).

    `place` has the `high` and `low` of the day, the local `hour`, the `unit`, `now`, the
    ranges under `highest` and `lowest`, the times of `deaths` and the range that won
    yesterday as `previous`."""
    kind, hour, unit = bot["kind"], place["hour"], place["unit"]
    highs, lows = place["highest"] or [], place["lowest"] or []

    if kind == "dead_no":
        if hour >= bot.get("before", 24):
            return []
        dead = [r for r in highs if is_dead(place["high"], r["hi"], unit, bot["margins"])]
        if "fresh" in bot:
            recent = place["now"] - bot["fresh"] * 60
            dead = [r for r in dead if place["deaths"].get(range_key(r), 0) >= recent]
        return [("highest", r, "no", CHEAPEST_NO, bot["most"]) for r in dead]

    if kind == "dead_no_low":
        return [
            ("lowest", r, "no", CHEAPEST_NO, bot["most"])
            for r in lows
            if is_dead_low(place["low"], r["lo"], unit, bot["margins"])
        ]

    if kind in ("locked", "ramp", "locked_low"):
        of, extreme, found = "highest", place["high"], highs
        if kind == "locked_low":
            of, extreme, found = "lowest", place["low"], lows
        if hour < bot["after"]:
            return []
        return [
            (of, r, "yes", bot["least"], bot["most"])
            for r in found
            if in_range(extreme, r["lo"], r["hi"])
        ][:1]

    # The last two kinds buy once, in the half hour that starts at their time.
    if not bot["at"] <= hour < bot["at"] + 0.5:
        return []
    if kind == "persistence":
        same = [r for r in highs if [r["lo"], r["hi"]] == place["previous"]]
        return [("highest", r, "yes", 0.05, bot["most"]) for r in same[:1]]
    favorite = max(highs, key=lambda r: r["bid"] or 0, default=None)
    if favorite is None or not 0.10 <= (favorite["bid"] or 0) <= 0.90:
        return []
    return [("highest", favorite, "yes", 0.10, 0.92)]
