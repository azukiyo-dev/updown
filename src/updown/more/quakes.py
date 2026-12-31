"""Markets on the number of earthquakes of the week."""

from __future__ import annotations

import logging
import time
from collections import deque
from collections.abc import Mapping
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import ClassVar

import aiohttp

from updown.more import quake_rules as rules
from updown.more import zones
from updown.more.range_bots import CLIP, Bots
from updown.more.range_markets import GAMMA, PROBLEMS, NoAnswer, Web, result, row
from updown.more.service import Service

log = logging.getLogger("updown.more")
USGS = "https://earthquake.usgs.gov/fdsnws/event/1"
CYCLE = 60  # seconds: a range that dies is priced within minutes
LATE = 18 * 3600  # without a result of Polymarket this long after a week, the count decides


def _stamp(moment: float) -> str:
    return f"{datetime.fromtimestamp(moment, timezone.utc):%Y-%m-%dT%H:%M:%S}"


def read_quakes(data) -> list[dict]:
    """The earthquakes of an answer of USGS, the newest first."""
    features = data.get("features")
    if not isinstance(features, list):
        raise ValueError("USGS did not send a list of earthquakes")
    found = []
    for feature in features:
        told = feature["properties"]
        if told.get("mag") is not None:
            quake = {"time": told["time"] / 1000, "mag": float(told["mag"])}
            found.append({**quake, "place": told.get("place") or "Unknown place"})
    return sorted(found, key=lambda quake: -quake["time"])


class Quakes(Service):
    name: ClassVar[str] = "quakes"
    title: ClassVar[str] = "Earthquakes"
    about: ClassVar[str] = (
        "Markets on the number of earthquakes of the week, by ranges. updown counts them "
        "from USGS, shows which ranges are already dead or certain, and estimates the "
        "others. Paper bots buy them with pretend money."
    )

    def __init__(self, folder: Path, recording: Path, demo: bool = False):
        super().__init__(folder, recording, demo)
        self.clock = time.time
        self.web = Web()
        self.bots = Bots(rules.BOTS, None if demo else folder)
        # size: when each range was first seen dead, in which week
        self.deaths: dict = self.bots.extra.setdefault("deaths", {})
        self.weeks: dict[float, dict] = {}
        self.quakes: list[dict] = []
        self.issues: deque[dict] = deque(maxlen=8)
        self.rounds = 0

    def example(self) -> None:
        from updown.more.quake_example import fill

        fill(self)

    async def work(self, session: aiohttp.ClientSession) -> None:
        self.web.session = session
        while True:
            began = self.clock()
            await self.cycle()
            await self.web.pause(max(5.0, CYCLE - (self.clock() - began)))

    async def cycle(self) -> None:
        """One round: the count, the two markets, then the weeks that are over."""
        now = self.clock()
        monday, sunday, start = rules.week(now)
        if any(seen["week"] != str(monday) for seen in self.weeks.values()):
            self.weeks, self.quakes = {}, []
        heard, lost = False, False
        try:
            params = {"format": "geojson", "starttime": _stamp(start), "orderby": "time"}
            params["minmagnitude"] = min(rules.MAGS)
            self.quakes = read_quakes(await self.web.json(f"{USGS}/query", params, 40))
            heard = True
        except PROBLEMS as problem:
            self._note("USGS", problem)
        for mag in rules.MAGS:
            new = {"week": str(monday), "slug": None, "ranges": [], "count": None, "read": None}
            seen = self.weeks.setdefault(mag, new)
            if heard:
                seen["count"] = sum(quake["mag"] >= mag for quake in self.quakes)
                seen["read"] = now
            try:
                await self._event(mag, seen, rules.week_title(mag, monday, sunday))
            except PROBLEMS as problem:
                self._note(f"M{mag:g}", problem)
                lost = True
            await self._buy(mag, seen, start)
        if heard:
            self.learned()
        await self._settle()
        self.bots.save()
        self.rounds += 1
        if not heard:
            raise NoAnswer("USGS does not answer")
        if lost:
            self.problem = "Polymarket does not answer. The earthquakes are still counted."

    async def _event(self, mag: float, seen: dict, title: str) -> None:
        """The names of the events end with a number nobody can guess: search by title."""
        if not seen["slug"]:
            query = {"q": f"How many {mag:g} or above earthquakes", "limit_per_type": 20}
            query["events_status"] = "active"
            data = await self.web.json(f"{GAMMA}/public-search", query)
            events = data.get("events") or []
            same = (e for e in events if (e.get("title") or "").strip() == title)
            seen["slug"] = next((e.get("slug") for e in same), None)
        if seen["slug"]:
            found = await self.web.event(seen["slug"], rules.parse_range)
            if found:
                seen["ranges"] = found

    async def _buy(self, mag: float, seen: dict, start: float) -> None:
        asks: dict[str, tuple] = {}
        for wish in self._wishes(mag, seen, start):
            token = wish[0][wish[1]]
            if token not in asks:
                try:
                    asks[token] = await self.web.best_ask(token)
                except PROBLEMS:
                    asks[token] = None, 0.0
            self._take(mag, seen, wish, *asks[token])

    def _wishes(self, mag: float, seen: dict, start: float) -> list[tuple]:
        """What the bots would buy in a week now: (range, side, least, most, bot)."""
        if seen["count"] is None or not seen["ranges"]:
            return []
        now = self.clock()
        deaths = self.deaths.get(f"{mag:g}")
        if not deaths or deaths["week"] != seen["week"]:
            deaths = self.deaths[f"{mag:g}"] = {"week": seen["week"], "at": {}}
        for found in seen["ranges"]:
            if rules.is_dead(seen["count"], found["hi"]):
                deaths["at"].setdefault(rules.range_key(found), now)
        week = {"mag": mag, "count": seen["count"], "ranges": seen["ranges"], "now": now}
        week |= {"left": rules.left_of_week(now, start), "deaths": deaths["at"]}
        return [
            (*wish, bot)
            for bot, settings in rules.BOTS.items()
            for wish in rules.wanted(settings, week)
            if not wish[0]["closed"]
            and wish[0][wish[1]]
            and not self.bots.holds(bot, wish[0]["cond"], wish[1])
        ]

    def _take(self, mag: float, seen: dict, wish: tuple, price: float | None, depth: float):
        found, side, least, most, bot = wish
        if price is not None:
            found[f"{side}_book"] = price
        told = f"M{mag:g}: {rules.label(found['lo'], found['hi'])}"
        what = {"cond": found["cond"], "side": side, "what": told, "mag": mag}
        what |= {"week": seen["week"], "slug": seen["slug"], "lo": found["lo"], "hi": found["hi"]}
        self.bots.buy(bot, what, price, depth, least, most, self.clock())

    async def _settle(self) -> None:
        """Close the positions of the weeks that are over.

        The result of Polymarket comes first. If there is none 18 hours after the week,
        the count of USGS, which the market is settled on, decides."""
        now = self.clock()
        current = str(rules.week(now)[0])
        waiting: dict[tuple, list] = {}
        for bot, key, position in self.bots.positions():
            if position["week"] != current:
                event = position["mag"], position["week"], position["slug"]
                waiting.setdefault(event, []).append((bot, key, position))
        for (mag, week, slug), held in waiting.items():
            found = None
            try:
                found = await self.web.event(slug, rules.parse_range)
            except PROBLEMS as problem:
                self._note(f"M{mag:g}", problem)
            results = {r["cond"]: result(r) for r in found or []}
            unknown = []
            for bot, key, position in held:
                won = results.get(position["cond"])
                if won is None:
                    unknown.append((bot, key, position))
                else:
                    self.bots.settle(bot, key, won, "polymarket", now)
            first = date.fromisoformat(week)
            end = zones.midnight(rules.ZONE, first + timedelta(days=7))
            if not unknown or now - end < LATE:
                continue
            try:
                params = {"format": "geojson", "minmagnitude": mag, "endtime": _stamp(end)}
                params["starttime"] = _stamp(zones.midnight(rules.ZONE, first))
                count = int((await self.web.json(f"{USGS}/count", params, 40))["count"])
            except PROBLEMS as problem:
                self._note("USGS", problem)
                continue
            for bot, key, position in unknown:
                won = position["lo"] <= count <= position["hi"]
                self.bots.settle(bot, key, won, "usgs", now)

    def _note(self, where: str, problem: Exception) -> None:
        text = f"{where}: {problem}"
        log.info("Earthquakes, %s", text)
        self.issues.append({"time": self.clock(), "text": text[:200]})

    def view(self, query: Mapping[str, str]) -> dict:
        return {
            "weeks": [self._week(mag) for mag in rules.MAGS],
            "quakes": self.quakes,
            "bots": self.bots.table(),
            "journal": self.bots.latest(30),
            "problems": list(self.issues)[::-1],
            "rounds": self.rounds,
            "requests": self.web.requests,
            "clip": CLIP,
        }

    def _week(self, mag: float) -> dict:
        now = self.clock()
        seen = self.weeks.get(mag)
        monday = date.fromisoformat(seen["week"]) if seen else rules.week(now)[0]
        sunday, after = monday + timedelta(days=6), monday + timedelta(days=7)
        left = rules.left_of_week(now, zones.midnight(rules.ZONE, monday))
        count = seen["count"] if seen else None
        rows = []
        for found in seen["ranges"] if seen else []:
            chance = None if count is None else rules.estimate(found, count, left, mag)
            label, state = rules.label(found["lo"], found["hi"]), rules.state_of(found, count)
            chance = None if chance is None else round(chance, 4)
            rows.append(row(found, label, state, chance=chance))
        return {
            "mag": mag,
            "from": f"{monday:%B} {monday.day}",
            "to": f"{sunday:%B} {sunday.day}",
            "seconds_left": max(0, round(zones.midnight(rules.ZONE, after) - now)),
            "average": rules.AVERAGE[mag],
            "count": count,
            "age": None if not seen or seen["read"] is None else round(now - seen["read"]),
            "ranges": rows,
        }
