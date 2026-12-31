"""Markets on the highest and lowest temperature of the day in a city."""

from __future__ import annotations

import logging
import time
from collections import deque
from collections.abc import Mapping
from datetime import date, timedelta
from pathlib import Path
from typing import ClassVar

import aiohttp

from updown.more import weather_rules as rules
from updown.more import weather_stations as stations
from updown.more import zones
from updown.more.range_bots import CLIP, Bots
from updown.more.range_markets import PROBLEMS, SURE, NoAnswer, Web, result, row
from updown.more.service import Service

log = logging.getLogger("updown.more")
CYCLE = 120  # seconds for one round of all the cities
GAP = 30 * 60  # after this long without news of a station, its day is read again


def _bounds(market: dict) -> tuple[int, int] | None:
    return rules.parse_range(market.get("question"))


def _clock(minutes: float) -> str:
    return f"{int(minutes) // 60:02}:{int(minutes) % 60:02}"


class Weather(Service):
    name: ClassVar[str] = "weather"
    title: ClassVar[str] = "Weather"
    about: ClassVar[str] = (
        "Markets on the highest and lowest temperature of the day in a city, by ranges. "
        "updown follows the weather station that settles each one and shows which ranges are "
        "already dead or almost certain. Paper bots buy them with pretend money."
    )

    def __init__(self, folder: Path, recording: Path, demo: bool = False):
        super().__init__(folder, recording, demo)
        self.clock = time.time
        self.web = Web(tries=3)
        self.bots = Bots(rules.BOTS, None if demo else folder)
        # city: when each range of the high was first seen dead, on which day
        self.deaths: dict = self.bots.extra.setdefault("deaths", {})
        self.cities: dict[str, dict] = {}
        self.issues: deque[dict] = deque(maxlen=8)
        self.rounds = 0

    def example(self) -> None:
        from updown.more.weather_example import fill

        fill(self)

    async def work(self, session: aiohttp.ClientSession) -> None:
        self.web.session = session
        while True:
            began = self.clock()
            await self.cycle()
            await self.web.pause(max(5.0, CYCLE - (self.clock() - began)))

    async def cycle(self) -> None:
        """One round: each city, then the results of the days that are over."""
        followed = lost = 0
        for name in rules.CITIES:
            try:
                seen = await self._station(name)
            except PROBLEMS as problem:
                self._note(name, problem)
                continue
            followed += 1
            try:
                await self._events(name, seen)
                await self._buy(name, seen)
            except PROBLEMS as problem:
                self._note(name, problem)
                lost += 1
            self.learned()
        await self._settle()
        self.bots.save()
        self.rounds += 1
        if not followed:
            raise NoAnswer("No station answers")
        if lost == followed:
            self.problem = "Polymarket does not answer. The temperatures are still followed."

    async def _station(self, name: str) -> dict:
        """The temperatures of the day of a city, with the latest one."""
        city, now = rules.CITIES[name], self.clock()
        day = zones.local(city.zone, now).date()
        seen = self.cities.get(name)
        if seen is None or seen["date"] != str(day) or now - seen["read"] > GAP:
            temps = await stations.day_so_far(self.web, city, day)
            previous = await self._winner(name, day - timedelta(days=1))
            seen = {"date": str(day), "temps": temps, "read": now, "previous": previous}
            seen["events"] = {}
            self.cities[name] = seen
        try:
            found = await stations.latest(self.web, city)
            seen["read"] = now
            if found and found[0] == seen["date"] and found[1] not in seen["temps"][-1:]:
                seen["temps"].append(found[1])
        except PROBLEMS as problem:
            self._note(name, problem)
        return seen

    async def _winner(self, name: str, day: date) -> list[int] | None:
        """The range of the high that won that day, as far as the prices tell."""
        try:
            found = await self.web.event(rules.event_slug(name, day, "highest"), _bounds)
        except PROBLEMS:
            return None
        won = (r for r in found or [] if r["final"] and r["final"][0] >= SURE)
        return next(([r["lo"], r["hi"]] for r in won), None)

    async def _events(self, name: str, seen: dict) -> None:
        day = date.fromisoformat(seen["date"])
        for kind in ("highest", "lowest") if name in rules.LOWEST_TOO else ("highest",):
            found = await self.web.event(rules.event_slug(name, day, kind), _bounds)
            if found:
                seen["events"][kind] = found

    async def _ask(self, token: str) -> tuple[float | None, float]:
        try:
            return await self.web.best_ask(token)
        except PROBLEMS:
            return None, 0.0

    async def _buy(self, name: str, seen: dict) -> None:
        asks: dict[str, tuple] = {}
        for wish in self._wishes(name, seen):
            token = wish[1][wish[2]]
            if token not in asks:
                asks[token] = await self._ask(token)
            self._take(name, seen, wish, *asks[token])

    def _wishes(self, name: str, seen: dict) -> list[tuple]:
        """What the bots would buy in a city now: (kind, range, side, least, most, bot)."""
        if not seen["temps"]:
            return []
        city, now = rules.CITIES[name], self.clock()
        degrees = [rules.to_unit(f, city.unit) for _, f in seen["temps"]]
        high, low = max(degrees), min(degrees)
        deaths = self._deaths(name, seen, high)
        there = zones.local(city.zone, now)
        hour = there.hour + there.minute / 60
        if not rules.BOT_HOURS[0] <= hour <= rules.BOT_HOURS[1]:
            return []
        place = {"high": high, "low": low, "hour": hour, "unit": city.unit, "now": now}
        place |= {"highest": seen["events"].get("highest"), "lowest": seen["events"].get("lowest")}
        place |= {"deaths": deaths, "previous": seen["previous"]}
        return [
            (*wish, bot)
            for bot, settings in rules.BOTS.items()
            for wish in rules.wanted(settings, place)
            if not wish[1]["closed"]
            and wish[1][wish[2]]
            and not self.bots.holds(bot, wish[1]["cond"], wish[2])
        ]

    def _take(self, name: str, seen: dict, wish: tuple, price: float | None, depth: float):
        kind, found, side, least, most, bot = wish
        if price is not None:
            found[f"{side}_book"] = price
        city = rules.CITIES[name]
        label = rules.label(found["lo"], found["hi"], city.unit)
        told = f"{city.name}, {'high' if kind == 'highest' else 'low'} {label}"
        what = {"cond": found["cond"], "side": side, "what": told}
        what |= {"city": name, "date": seen["date"], "kind": kind}
        self.bots.buy(bot, what, price, depth, least, most, self.clock())

    def _deaths(self, name: str, seen: dict, high: float) -> dict:
        unit = rules.CITIES[name].unit
        today = self.deaths.get(name)
        if not today or today["date"] != seen["date"]:
            today = self.deaths[name] = {"date": seen["date"], "at": {}}
        for found in seen["events"].get("highest") or []:
            if rules.is_dead(high, found["hi"], unit):
                today["at"].setdefault(rules.range_key(found), self.clock())
        return today["at"]

    async def _settle(self) -> None:
        """A position is closed by the result Polymarket publishes, and by nothing else."""
        waiting: dict[tuple, list] = {}
        for bot, key, position in self.bots.positions():
            place = position["city"], position["date"], position["kind"]
            waiting.setdefault(place, []).append((bot, key, position["cond"]))
        for (name, day, kind), held in waiting.items():
            city = rules.CITIES[name]
            if str(zones.local(city.zone, self.clock()).date()) <= day:
                continue
            try:
                slug = rules.event_slug(name, date.fromisoformat(day), kind)
                found = await self.web.event(slug, _bounds)
            except PROBLEMS as problem:
                self._note(name, problem)
                continue
            results = {r["cond"]: result(r) for r in found or []}
            for bot, key, cond in held:
                if results.get(cond) is not None:
                    self.bots.settle(bot, key, results[cond], "polymarket", self.clock())

    def _note(self, name: str, problem: Exception) -> None:
        text = f"{rules.CITIES[name].name}: {problem}"
        log.info("Weather, %s", text)
        self.issues.append({"time": self.clock(), "text": text[:200]})

    def today(self) -> dict[str, dict]:
        """What each city measured so far today, for the Rewards page. Nothing when off."""
        found: dict[str, dict] = {}
        if not self.running:
            return found
        for name, city in rules.CITIES.items():
            seen = self.cities.get(name)
            day = str(zones.local(city.zone, self.clock()).date())
            if seen and seen["date"] == day and seen["temps"]:
                degrees = [rules.to_unit(f, city.unit) for _, f in seen["temps"]]
                extremes = {"max": round(max(degrees), 2), "min": round(min(degrees), 2)}
                found[rules.ASKED_AS.get(name, city.name)] = extremes | {"unit": city.unit}
        return found

    def view(self, query: Mapping[str, str]) -> dict:
        return {
            "cities": [self._city(name) for name in rules.CITIES],
            "bots": self.bots.table(),
            "journal": self.bots.latest(30),
            "problems": list(self.issues)[::-1],
            "rounds": self.rounds,
            "requests": self.web.requests,
            "clip": CLIP,
        }

    def _city(self, name: str) -> dict:
        city = rules.CITIES[name]
        there = zones.local(city.zone, self.clock())
        empty = {"date": str(there.date()), "temps": [], "events": {}}
        seen = self.cities.get(name) or empty
        day = date.fromisoformat(seen["date"])
        hour = there.hour + there.minute / 60 if day == there.date() else 24
        degrees = [rules.to_unit(f, city.unit) for _, f in seen["temps"]]
        high, low = max(degrees, default=None), min(degrees, default=None)
        last = max(seen["temps"], key=lambda report: report[0], default=None)
        markets = []
        for kind, extreme in (("highest", high), ("lowest", low)):
            rows = [
                row(
                    found,
                    rules.label(found["lo"], found["hi"], city.unit),
                    rules.state_of(kind, found, extreme, city.unit, hour),
                )
                for found in seen["events"].get(kind) or []
            ]
            if rows:
                dead = sum(line["state"] == "dead" for line in rows)
                markets.append({"kind": kind, "dead": dead, "ranges": rows})
        known = last is not None
        return {
            "id": name,
            "name": city.name,
            "station": city.station,
            "unit": city.unit,
            "margin": rules.MARGIN[city.unit],
            "day": f"{day:%A, %B} {day.day}",
            "time": f"{there:%H:%M}",
            "reports": len(seen["temps"]),
            "last": _clock(last[0]) if known else None,
            "age": round((hour * 60 - last[0]) * 60) if known else None,
            "now": round(rules.to_unit(last[1], city.unit), 2) if known else None,
            "high": None if high is None else round(high, 2),
            "low": None if low is None else round(low, 2),
            "markets": markets,
        }
