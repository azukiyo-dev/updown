from datetime import date, datetime, timezone

import pytest

from updown.more import zones


def utc(*when):
    return datetime(*when, tzinfo=timezone.utc).timestamp()


def clock_in(zone, *when):
    return f"{zones.local(zone, utc(*when)):%d %H:%M}"


@pytest.mark.parametrize(
    "zone, before, shown_before, after, shown_after",
    [
        # spring and autumn of 2026, one minute around each change
        ("America/New_York", (2026, 3, 8, 6, 59), "08 01:59", (2026, 3, 8, 7, 0), "08 03:00"),
        ("America/New_York", (2026, 11, 1, 5, 59), "01 01:59", (2026, 11, 1, 6, 0), "01 01:00"),
        ("America/Chicago", (2026, 3, 8, 7, 59), "08 01:59", (2026, 3, 8, 8, 0), "08 03:00"),
        ("Europe/London", (2026, 3, 29, 0, 59), "29 00:59", (2026, 3, 29, 1, 0), "29 02:00"),
        ("Europe/Paris", (2026, 10, 25, 0, 59), "25 02:59", (2026, 10, 25, 1, 0), "25 02:00"),
        ("Pacific/Auckland", (2026, 4, 4, 13, 59), "05 02:59", (2026, 4, 4, 14, 0), "05 02:00"),
        ("Pacific/Auckland", (2026, 9, 26, 13, 59), "27 01:59", (2026, 9, 26, 14, 0), "27 03:00"),
        ("Asia/Jerusalem", (2026, 3, 26, 23, 59), "27 01:59", (2026, 3, 27, 0, 0), "27 03:00"),
        ("Asia/Jerusalem", (2026, 10, 24, 22, 59), "25 01:59", (2026, 10, 24, 23, 0), "25 01:00"),
    ],
)
def test_the_clocks_change_on_the_right_minute(zone, before, shown_before, after, shown_after):
    assert clock_in(zone, *before) == shown_before
    assert clock_in(zone, *after) == shown_after


@pytest.mark.parametrize(
    "zone, shown",
    [("Asia/Tokyo", "12 05:00"), ("Asia/Shanghai", "12 04:00"), ("Europe/Istanbul", "11 23:00")],
)
def test_places_without_a_change(zone, shown):
    assert clock_in(zone, 2026, 8, 11, 20, 0) == shown


def test_the_day_starts_at_midnight_there():
    assert zones.midnight("America/New_York", date(2026, 8, 10)) == utc(2026, 8, 10, 4)
    assert zones.midnight("America/New_York", date(2026, 12, 28)) == utc(2026, 12, 28, 5)
    assert zones.midnight("Asia/Seoul", date(2026, 8, 10)) == utc(2026, 8, 9, 15)
