"""The METAR reports of the weather stations, read from the Iowa Environmental Mesonet.

A report is [minutes since midnight there, degrees Fahrenheit]."""

from __future__ import annotations

from datetime import date, timedelta

from updown.more.range_markets import Web
from updown.more.weather_rules import City

IEM = "https://mesonet.agron.iastate.edu"


def _minutes(stamp: str) -> int:
    """From "2026-08-11 15:51" or "2026-08-11T15:51"."""
    return int(stamp[11:13]) * 60 + int(stamp[14:16])


async def day_so_far(web: Web, city: City, day: date) -> list[list[float]]:
    after = day + timedelta(days=1)
    params = {"station": city.station, "data": "tmpf", "tz": city.zone}
    params |= {"year1": day.year, "month1": day.month, "day1": day.day}
    params |= {"year2": after.year, "month2": after.month, "day2": after.day}
    params |= {"format": "onlycomma", "latlon": "no"}
    return read_day(await web.text(f"{IEM}/cgi-bin/request/asos.py", params, 40), day)


def read_day(text: str, day: date) -> list[list[float]]:
    """The reports of that day, from lines of "station,time,degrees"."""
    head, *lines = text.strip().splitlines() or [""]
    if "tmpf" not in head:
        raise ValueError("The station did not send its reports")
    found = []
    for line in lines:
        parts = line.split(",")
        if len(parts) < 3 or parts[2] in ("M", "") or parts[1][:10] != str(day):
            continue
        try:
            found.append([_minutes(parts[1]), float(parts[2])])
        except ValueError:
            continue
    return found


async def latest(web: Web, city: City) -> tuple[str, list[float]] | None:
    """The day and the report of the last message of a station."""
    data = await web.json(f"{IEM}/api/1/currents.json", {"station": city.station}, 12)
    return read_latest(data)


def read_latest(data) -> tuple[str, list[float]] | None:
    rows = data.get("data") or []
    if not rows or rows[0].get("tmpf") is None:
        return None
    stamp = rows[0].get("local_valid") or ""  # the time on the clocks of the station
    return stamp[:10], [_minutes(stamp), float(rows[0]["tmpf"])]
