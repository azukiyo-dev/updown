"""The time on the clocks of the cities.

Windows has no time zone database, so the few rules that are needed are written here."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone

# name: hours ahead of UTC in winter, and when the clocks change
ZONES = {
    "America/New_York": (-5, "us"),
    "America/Chicago": (-6, "us"),
    "America/Toronto": (-5, "us"),
    "Europe/London": (0, "eu"),
    "Europe/Paris": (1, "eu"),
    "Europe/Berlin": (1, "eu"),
    "Europe/Rome": (1, "eu"),
    "Europe/Madrid": (1, "eu"),
    "Europe/Helsinki": (2, "eu"),
    "Europe/Istanbul": (3, None),
    "Asia/Jerusalem": (2, "israel"),
    "Asia/Kuala_Lumpur": (8, None),
    "Asia/Shanghai": (8, None),
    "Asia/Singapore": (8, None),
    "Asia/Taipei": (8, None),
    "Asia/Seoul": (9, None),
    "Asia/Tokyo": (9, None),
    "Pacific/Auckland": (12, "new zealand"),
}
SUNDAY = 6


def _sunday(year: int, month: int, number: int) -> date:
    """The first, second... Sunday of a month, or the last one with -1."""
    if number < 0:
        last = date(year, month + 1, 1) - timedelta(days=1)
        return last - timedelta(days=(last.weekday() - SUNDAY) % 7)
    first = date(year, month, 1)
    return first + timedelta(days=(SUNDAY - first.weekday()) % 7 + 7 * (number - 1))


def _utc(day: date, hours: float) -> float:
    return datetime.combine(day, time(), timezone.utc).timestamp() + hours * 3600


def offset(zone: str, now: float) -> int:
    """Hours ahead of UTC at that moment."""
    winter, rule = ZONES[zone]
    year = datetime.fromtimestamp(now, timezone.utc).year
    if rule == "us":
        start = _utc(_sunday(year, 3, 2), 2 - winter)
        summer = start <= now < _utc(_sunday(year, 11, 1), 1 - winter)
    elif rule == "eu":
        summer = _utc(_sunday(year, 3, -1), 1) <= now < _utc(_sunday(year, 10, -1), 1)
    elif rule == "israel":
        start = _utc(_sunday(year, 3, -1) - timedelta(days=2), 2 - winter)
        summer = start <= now < _utc(_sunday(year, 10, -1), 1 - winter)
    elif rule == "new zealand":
        # South of the equator, summer goes over the new year.
        end = _utc(_sunday(year, 4, 1), 2 - winter)
        summer = now < end or now >= _utc(_sunday(year, 9, -1), 2 - winter)
    else:
        summer = False
    return winter + summer


def local(zone: str, now: float) -> datetime:
    return datetime.fromtimestamp(now, timezone(timedelta(hours=offset(zone, now))))


def midnight(zone: str, day: date) -> float:
    """The moment a day starts there."""
    winter = ZONES[zone][0]
    # The clocks never change at midnight, so the offset of that moment is the right one.
    return _utc(day, -offset(zone, _utc(day, -winter)))
