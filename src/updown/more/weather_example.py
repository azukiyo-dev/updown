"""Two invented days for the demo: the stations, the prices, and what the bots did.

The bots follow their real rules. No website is asked for anything."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from math import cos, erf, inf, pi, sqrt
from random import Random

from updown.more import weather_rules as rules
from updown.more import zones
from updown.more.range_markets import ABOVE, BELOW

NOW = datetime(2026, 8, 11, 20, 40, tzinfo=timezone.utc).timestamp()
STEP = 1800
LAG = 1800  # the invented prices learn what the station said this much later
# Now and then a market is settled a little lower than the station said. That is the risk
# of buying a range that looks dead.
SETTLED_LOWER = ("atlanta", "toronto", "madrid")

# The usual high and low of the middle of August, in the unit of the city.
USUAL = {
    "nyc": (85, 71), "atlanta": (90, 73), "chicago": (83, 67), "dallas": (97, 78),
    "miami": (91, 79), "seoul": (31, 25), "tokyo": (32, 26), "london": (23, 15),
    "paris": (27, 17), "shanghai": (34, 28), "wellington": (13, 8), "toronto": (26, 17),
    "chongqing": (36, 28), "wuhan": (35, 28), "munich": (25, 14), "taipei": (34, 27),
    "busan": (30, 25), "kl": (33, 25), "guangzhou": (33, 26), "beijing": (31, 23),
    "milan": (31, 21), "chengdu": (32, 24), "singapore": (31, 26), "madrid": (34, 20),
    "helsinki": (20, 13), "telaviv": (31, 25), "istanbul": (29, 22),
}  # fmt: skip


def _ranges(city: str, day: str, kind: str, usual: int) -> list[dict]:
    """Ranges as Polymarket cuts them: two degrees in Fahrenheit, one in Celsius."""
    if rules.CITIES[city].unit == "F":
        first = usual - 5
        cuts = [(first + 2 * i, first + 2 * i + 1) for i in range(5)]
    else:
        first = usual - 3
        cuts = [(first + i, first + i) for i in range(7)]
    cuts = [(BELOW, first - 1), *cuts, (cuts[-1][1] + 1, ABOVE)]
    found = []
    for lo, hi in cuts:
        cond = f"{city}-{day}-{kind}-{lo}"
        found.append({"lo": lo, "hi": hi, "cond": cond, "yes": f"{cond}-y", "no": f"{cond}-n"})
    return found


def _degrees(high: float, low: float, hour: float, peak: int) -> float:
    """Coldest at 5 in the morning, warmest in the afternoon."""
    if 5 <= hour <= peak:
        part = (1 - cos(pi * (hour - 5) / (peak - 5))) / 2
    else:
        part = (1 + cos(pi * ((hour - peak) % 24) / (29 - peak))) / 2
    return low + (high - low) * part


def _below(limit: float, middle: float, spread: float) -> float:
    return (1 + erf((limit - middle) / (spread * sqrt(2)))) / 2


def _price(found: dict, seen: float | None, forecast: float, hour: float, kind: str, unit: str):
    """What the invented market thinks of a range, from the station of an hour ago."""
    up = kind == "highest"
    set_at = 15 if up else 6
    middle = forecast if seen is None or hour < set_at else seen
    if seen is not None:
        middle = max(middle, seen) if up else min(middle, seen)
    spread = max(0.24, (set_at + 3 - hour) / 7) * (1.8 if unit == "F" else 1)
    lo = -inf if found["lo"] == BELOW else found["lo"] - 0.5
    hi = inf if found["hi"] == ABOVE else found["hi"] + 0.5
    chance = _below(hi, middle, spread) - _below(lo, middle, spread)
    if seen is not None and (seen > hi if up else seen < lo):
        chance = 0.0
    return chance


def _dead(kind: str, found: dict, degrees: list, unit: str) -> bool:
    if not degrees:
        return False
    if kind == "highest":
        return rules.is_dead(max(degrees), found["hi"], unit)
    return rules.is_dead_low(min(degrees), found["lo"], unit)


def _reports(seen: dict, unit: str, before: float) -> float | None:
    return [rules.to_unit(f, unit) for minutes, f in seen["temps"] if minutes <= before]


def fill(service) -> None:
    random = Random(7)
    days: dict[tuple, tuple] = {}  # (city, day): its weather and its ranges
    leftover: dict[str, float] = {}  # what some still pay for a range that is dead

    def a_day(name: str, day: str) -> tuple:
        if (name, day) not in days:
            high, low = USUAL[name]
            reach = 3 if rules.CITIES[name].unit == "F" else 2
            true = high + random.randint(-reach, reach), low + random.randint(-reach, reach)
            forecast = [degrees + random.uniform(-reach, reach) for degrees in true]
            found = {"highest": _ranges(name, day, "highest", high)}
            if name in rules.LOWEST_TOO:
                found["lowest"] = _ranges(name, day, "lowest", low)
            days[name, day] = true, forecast, random.choice((14, 15, 15, 16, 17)), found
        return days[name, day]

    def over(name: str, seen: dict, at: float) -> list[int] | None:
        """Settle a day that ended, and tell which range of the high won."""
        unit = rules.CITIES[name].unit
        degrees = _reports(seen, unit, 24 * 60)
        lower = (3 if unit == "F" else 1) if name in SETTLED_LOWER else 0
        winners = {}
        for kind, ranges in a_day(name, seen["date"])[3].items():
            extreme = max(degrees) - lower if kind == "highest" else min(degrees)
            winners[kind] = next(r for r in ranges if rules.in_range(extreme, r["lo"], r["hi"]))
        for bot, key, position in service.bots.positions():
            if position["city"] == name and position["date"] == seen["date"]:
                won = position["cond"] == winners[position["kind"]]["cond"]
                service.bots.settle(bot, key, won, "polymarket", at)
        return [winners["highest"]["lo"], winners["highest"]["hi"]]

    for at in range(int(NOW) - 48 * 3600, int(NOW) + 1, STEP):
        service.clock = lambda at=at: at
        for name, city in rules.CITIES.items():
            there = zones.local(city.zone, at)
            last_day = zones.local(city.zone, NOW).date()
            day = str(there.date())
            if not str(last_day - timedelta(days=1)) <= day <= str(last_day):
                continue
            (high, low), forecasts, peak, ranges = a_day(name, day)
            seen = service.cities.get(name)
            if seen is None or seen["date"] != day:
                usual = ranges["highest"][3]
                previous = over(name, seen, at) if seen else [usual["lo"], usual["hi"]]
                seen = {"date": day, "temps": [], "read": at, "previous": previous, "events": {}}
                service.cities[name] = seen
            minutes = there.hour * 60 + there.minute - 10
            if minutes >= 0:
                measured = _degrees(high, low, minutes / 60, peak) + random.uniform(-0.25, 0.25)
                if city.unit == "C":
                    fahrenheit = round(measured) * 1.8 + 32
                else:
                    fahrenheit = round((measured - 32) / 1.8, 1) * 1.8 + 32
                seen["temps"].append([minutes, round(fahrenheit, 2)])
                seen["read"] = at
            hour = there.hour + there.minute / 60
            old = _reports(seen, city.unit, there.hour * 60 + there.minute - LAG / 60)
            for kind, cuts in ranges.items():
                extreme = (max if kind == "highest" else min)(old) if old else None
                forecast = forecasts[0 if kind == "highest" else 1]
                priced = []
                for found in cuts:
                    chance = _price(found, extreme, forecast, hour, kind, city.unit)
                    seen_now = [rules.to_unit(f, city.unit) for _, f in seen["temps"]]
                    if chance == 0 or _dead(kind, found, seen_now, city.unit):
                        # Once a range is dead, a few still pay a few cents for it.
                        if found["cond"] not in leftover:
                            leftover[found["cond"]] = random.choice((0.001, 0.02, 0.04, 0.06))
                        chance = leftover[found["cond"]]
                    bid = max(0.001, round(chance - 0.01, 2))
                    ask = min(0.999, max(0.001, round(chance + 0.01, 3)))
                    priced.append({**found, "bid": bid, "ask": ask, "closed": False, "final": []})
                seen["events"][kind] = priced
            for wish in service._wishes(name, seen):
                found, side = wish[1], wish[2]
                no = round(1 - found["bid"], 3) if found["bid"] else 0.999
                ask = found["ask"] if side == "yes" else no
                service._take(name, seen, wish, ask, random.randint(12, 400))
    service.clock = lambda: NOW
