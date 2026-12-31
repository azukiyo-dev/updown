"""Two invented weeks for the demo: the earthquakes, the prices, and what the bots did.

The bots follow their real rules. No website is asked for anything."""

from __future__ import annotations

from datetime import datetime, timezone
from random import Random

from updown.more import quake_rules as rules
from updown.more.range_markets import ABOVE, BELOW

NOW = datetime(2026, 8, 13, 17, 0, tzinfo=timezone.utc).timestamp()  # a Thursday
LAG = 7200  # the invented prices learn about an earthquake this much later
RANGES = {
    5.5: [(BELOW, 5), *((n, n) for n in range(6, 14)), (14, ABOVE)],
    6.5: [(0, 0), (1, 1), (2, ABOVE)],
}
# Hours after Monday 00:00 in New York, size and place.
LAST_WEEK = (
    (3, 5.6, "Kermadec Islands region"), (14, 5.9, "Izu Islands, Japan region"),
    (31, 5.5, "Northern Mid-Atlantic Ridge"), (44, 6.7, "Vanuatu region"),
    (58, 5.7, "Near the coast of central Peru"), (80, 5.8, "Molucca Sea"),
    (102, 6.6, "Andreanof Islands, Alaska"), (121, 5.5, "Tonga region"),
    (140, 5.6, "Hindu Kush region, Afghanistan"), (160, 5.9, "South Sandwich Islands region"),
)  # fmt: skip
THIS_WEEK = (
    (5, 5.7, "Vanuatu region"), (11, 6.6, "South of the Fiji Islands"),
    (23, 5.5, "Near the coast of central Chile"), (30, 5.8, "Banda Sea"),
    (41, 6.9, "Kuril Islands"), (52, 5.6, "Mindanao, Philippines"),
    (66, 5.9, "Alaska Peninsula"), (79, 5.5, "Southern Sumatra, Indonesia"),
)  # fmt: skip


def _ranges(mag: float, week: str) -> list[dict]:
    found = []
    for lo, hi in RANGES[mag]:
        cond = f"{week}-{mag:g}-{lo}"
        found.append({"lo": lo, "hi": hi, "cond": cond, "yes": f"{cond}-y", "no": f"{cond}-n"})
    return found


def _chance(found: dict, count: int, left: float, mag: float) -> float:
    lo, hi = max(found["lo"], 0), min(found["hi"], 60)
    return sum(rules.poisson(n, count, left, rules.AVERAGE[mag]) for n in range(lo, hi + 1))


def fill(service) -> None:
    random = Random(3)
    mood: dict[str, float] = {}  # how much more or less than its chance a range is paid
    start = rules.week(NOW)[2]
    weeks = [(start - 7 * 86400, LAST_WEEK), (start, THIS_WEEK)]
    for begin, events in weeks:
        monday = str(rules.week(begin)[0])
        quakes = [
            {"time": begin + hour * 3600 + 1260, "mag": mag, "place": place}
            for hour, mag, place in events
        ]
        service.weeks = {
            mag: {"week": monday, "slug": f"{monday}-{mag:g}", "ranges": [], "count": 0}
            for mag in rules.MAGS
        }
        for at in range(int(begin) + 3600, int(min(begin + 7 * 86400, NOW + 1)), 1800):
            service.clock = lambda at=at: at
            left = rules.left_of_week(at, begin)
            for mag, seen in service.weeks.items():
                times = [quake["time"] for quake in quakes if quake["mag"] >= mag]
                seen["count"] = sum(moment <= at for moment in times)
                seen["read"] = at
                late = sum(moment <= at - LAG for moment in times)
                priced = []
                for found in _ranges(mag, monday):
                    if found["cond"] not in mood:
                        mood[found["cond"]] = random.uniform(0.45, 1.3)
                    chance = _chance(found, late, left, mag) * mood[found["cond"]]
                    if rules.is_dead(seen["count"], found["hi"]):
                        # Once a range is dead, a few still pay a few cents for it.
                        chance = min(chance, mood[found["cond"]] * 0.08)
                    bid = min(0.98, max(0.001, round(chance - 0.01, 2)))
                    ask = min(0.999, max(0.001, round(chance + 0.01, 3)))
                    priced.append({**found, "bid": bid, "ask": ask, "closed": False, "final": []})
                seen["ranges"] = priced
                for wish in service._wishes(mag, seen, begin):
                    found, side = wish[0], wish[1]
                    ask = found["ask"] if side == "yes" else round(1 - found["bid"], 3)
                    service._take(mag, seen, wish, ask, random.randint(15, 300))
        if begin < start:
            for bot, key, position in service.bots.positions():
                count = sum(quake["mag"] >= position["mag"] for quake in quakes)
                won = position["lo"] <= count <= position["hi"]
                service.bots.settle(bot, key, won, "polymarket", begin + 7 * 86400 + 3600)
        else:
            service.quakes = quakes[::-1]
    service.clock = lambda: NOW
