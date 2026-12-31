"""The earthquake markets: the week, the ranges, the estimate and what the paper bots buy."""

from __future__ import annotations

import re
from datetime import date, timedelta
from math import exp, factorial

from updown.more import zones
from updown.more.range_markets import ABOVE, BELOW

ZONE = "America/New_York"  # the week of a market starts Monday 00:00 there
MAGS = (5.5, 6.5)
# Earthquakes of each size in a usual week, counted over the 552 weeks from 2016.
AVERAGE = {5.5: 8.80, 6.5: 0.77}
CHEAPEST = 0.30
MONTHS = (
    "January February March April May June July August September October November December"
).split()


def _bot(kind: str, name: str, note: str, **settings) -> dict:
    return {"kind": kind, "name": name, "note": note, **settings}


BOTS = {
    "qk_dn_95": _bot("dead_no", "Dead, up to 95¢", "Buys No on dead ranges", most=0.95),
    "qk_dn_97": _bot("dead_no", "Dead, up to 97¢", "Buys No on dead ranges", most=0.97),
    "qk_dn_99": _bot("dead_no", "Dead, up to 99¢", "Buys No on dead ranges", most=0.99),
    "qk_dn_frais": _bot(
        "dead_no",
        "Just dead",
        "No only in the 30 minutes after a range dies, up to 97¢",
        most=0.97,
        fresh=30,
    ),
    "qk_lock_gt": _bot(
        "lock_gt", "Certain", "Yes on the top range once the count is in it", most=0.97
    ),
    "qk_model": _bot(
        "model",
        "Poisson estimate",
        "Control: Yes when it costs 15¢ less than the estimate",
        edge=0.15,
        chance=0.10,
    ),
}


def week(now: float) -> tuple[date, date, float]:
    """The Monday and Sunday of the week going on, and the moment it started."""
    today = zones.local(ZONE, now).date()
    monday = today - timedelta(days=today.weekday())
    return monday, monday + timedelta(days=6), zones.midnight(ZONE, monday)


def left_of_week(now: float, start: float) -> float:
    """The part of the week still to come, from 1 to 0."""
    return max(0.0, 1.0 - (now - start) / (7 * 86400))


def week_title(mag: float, monday: date, sunday: date) -> str:
    """The exact title of the event of a week."""
    return (
        f"How many {mag:g} or above earthquakes "
        f"{MONTHS[monday.month - 1]} {monday.day} - {MONTHS[sunday.month - 1]} {sunday.day}?"
    )


def parse_range(market: dict) -> tuple[int, int] | None:
    """From the short title of a market ("≤6", "7", ">13"), or from its question."""
    title = (market.get("groupItemTitle") or "").strip()
    if found := re.fullmatch(r"(≤|<=|<|≥|>=|>)?\s*(\d+)", title):
        sign, number = found[1], int(found[2])
        if not sign:
            return number, number
        if sign in ("≤", "<=", "<"):
            return BELOW, number - (sign == "<")
        return number + (sign == ">"), ABOVE
    question = market.get("question") or ""
    if found := re.search(r"(\d+) or fewer", question):
        return BELOW, int(found[1])
    if found := re.search(r"more than (\d+)", question):
        return int(found[1]) + 1, ABOVE
    if found := re.search(r"exactly (\d+)", question):
        return int(found[1]), int(found[1])
    return None


def label(lo: int, hi: int) -> str:
    if lo == BELOW:
        return f"{hi} or fewer"
    if hi == ABOVE:
        return f"{lo} or more"
    return str(lo) if lo == hi else f"{lo} to {hi}"


def is_dead(count: int, hi: int) -> bool:
    """The count of the week only goes up, unless a size is revised."""
    return hi != ABOVE and count > hi


def is_certain(count: int, lo: int, hi: int) -> bool:
    return hi == ABOVE and count >= lo


def state_of(found: dict, count: int | None) -> str:
    if count is None:
        return "open"
    if is_dead(count, found["hi"]):
        return "dead"
    return "certain" if is_certain(count, found["lo"], found["hi"]) else "open"


def poisson(final: int, count: int, left: float, average: float) -> float:
    """The chance to end the week at `final`, if earthquakes came independently.

    They do not: aftershocks make large counts more likely than this says."""
    more = final - count
    if more < 0:
        return 0.0
    expected = average * left
    return exp(-expected) * expected**more / factorial(more)


def estimate(found: dict, count: int, left: float, mag: float) -> float | None:
    """The chance of a range. None for an open end still undecided, where it is too wrong."""
    known = state_of(found, count)
    if known != "open":
        return 1.0 if known == "certain" else 0.0
    lo, hi = found["lo"], found["hi"]
    if lo == BELOW or hi == ABOVE:
        return None
    return sum(poisson(final, count, left, AVERAGE[mag]) for final in range(lo, hi + 1))


def range_key(found: dict) -> str:
    return f"{found['lo']}_{found['hi']}"


def wanted(bot: dict, seen: dict) -> list[tuple[dict, str, float, float]]:
    """What a bot would buy in a week now: (range, side, least price, most price).

    `seen` has the `mag`, the `count`, the `ranges`, the part of the week `left`, `now`
    and the times of `deaths`."""
    kind, count, ranges = bot["kind"], seen["count"], seen["ranges"]
    if kind == "dead_no":
        dead = [r for r in ranges if is_dead(count, r["hi"])]
        if "fresh" in bot:
            recent = seen["now"] - bot["fresh"] * 60
            dead = [r for r in dead if seen["deaths"].get(range_key(r), 0) >= recent]
        return [(r, "no", CHEAPEST, bot["most"]) for r in dead]
    if kind == "lock_gt":
        sure = [r for r in ranges if is_certain(count, r["lo"], r["hi"])]
        return [(r, "yes", CHEAPEST, bot["most"]) for r in sure]
    found = []
    for r in ranges:
        if r["lo"] == BELOW or r["hi"] == ABOVE:
            continue
        chance = estimate(r, count, seen["left"], seen["mag"])
        if chance >= bot["chance"]:
            found.append((r, "yes", 0.01, chance - bot["edge"]))
    return found
