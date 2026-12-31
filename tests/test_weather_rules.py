from datetime import date

import pytest

from updown.more import weather_rules as rules
from updown.more import zones
from updown.more.range_markets import ABOVE, BELOW


@pytest.mark.parametrize(
    "question, found",
    [
        ("Will the highest temperature be between 72-73°F on August 11?", (72, 73)),
        ("Will the highest temperature be 31°C on August 11?", (31, 31)),
        ("Will the lowest temperature be -3°C on January 2?", (-3, -3)),
        ("Will the lowest temperature be between -5--4°F on January 2?", (-5, -4)),
        ("Will the highest temperature be 71°F or below on August 11?", (BELOW, 71)),
        ("Will the highest temperature be 40°C or higher on August 11?", (40, ABOVE)),
        ("Will the highest temperature be 90°F or above on August 11?", (90, ABOVE)),
        ("Will it rain on August 11?", None),
        (None, None),
    ],
)
def test_the_range_is_read_from_the_question(question, found):
    assert rules.parse_range(question) == found


def test_a_temperature_counts_rounded_to_a_whole_degree():
    assert rules.in_range(72.4, 72, 73) and rules.in_range(73.4, 72, 73)
    assert not rules.in_range(73.6, 72, 73)
    assert rules.in_range(10, BELOW, 71) and rules.in_range(120, 90, ABOVE)


def test_a_high_range_dies_past_the_rounding_and_the_margin():
    # 1 degree of margin in Fahrenheit, half a degree in Celsius
    assert not rules.is_dead(74.4, 73, "F")
    assert rules.is_dead(74.5, 73, "F")
    assert not rules.is_dead(30.9, 30, "C")
    assert rules.is_dead(31.0, 30, "C")
    assert not rules.is_dead(75.0, 73, "F", margins=2)
    assert not rules.is_dead(200, ABOVE, "F")


def test_a_low_range_dies_the_other_way_round():
    assert not rules.is_dead_low(70.6, 72, "F")
    assert rules.is_dead_low(70.5, 72, "F")
    assert rules.is_dead_low(11.0, 12, "C")
    assert not rules.is_dead_low(-50, BELOW, "C")


def test_whole_degrees_stay_exact_in_celsius():
    for degrees in range(-40, 50):
        assert rules.to_unit(round(degrees * 1.8 + 32, 2), "C") == degrees
    assert rules.to_unit(87.8, "F") == 87.8


def place(high=None, low=None, hour=15.0, unit="F", **more):
    found = {"high": high, "low": low, "hour": hour, "unit": unit, "now": 1000.0}
    found |= {"highest": None, "lowest": None, "deaths": {}, "previous": None}
    return found | more


def ranges(*limits, bid=None):
    return [{"lo": lo, "hi": hi, "bid": bid} for lo, hi in limits]


HIGHS = ranges((BELOW, 71), (72, 73), (74, 75), (76, 77), (78, ABOVE))


@pytest.mark.parametrize(
    "kind, high, hour, state",
    [
        ("highest", None, 15, ["open"] * 5),
        ("highest", 74.8, 15, ["dead", "dead", "holds", "open", "open"]),
        ("highest", 74.8, 17, ["dead", "dead", "likely", "open", "open"]),
        ("highest", 78.0, 15, ["dead", "dead", "dead", "open", "holds"]),
        ("highest", 78.5, 15, ["dead", "dead", "dead", "dead", "certain"]),
        ("lowest", 76.0, 8, ["open", "open", "open", "holds", "dead"]),
        ("lowest", 76.0, 12, ["open", "open", "open", "likely", "dead"]),
        ("lowest", 70.5, 8, ["certain", "dead", "dead", "dead", "dead"]),
    ],
)
def test_what_the_day_says_about_each_range(kind, high, hour, state):
    assert [rules.state_of(kind, r, high, "F", hour) for r in HIGHS] == state


def test_the_name_of_the_event_of_a_day():
    day = date(2026, 8, 3)
    found = rules.event_slug("kl", day, "lowest")
    assert found == "lowest-temperature-in-kuala-lumpur-on-august-3-2026"


def test_every_city_has_a_clock():
    assert len(rules.CITIES) == 27
    for city in rules.CITIES.values():
        assert zones.local(city.zone, 1_800_000_000).utcoffset() is not None
        assert city.unit in rules.MARGIN
    assert set(rules.LOWEST_TOO) <= set(rules.CITIES)


def wanted(name, found):
    return [
        (kind, r["lo"], side, least, most)
        for kind, r, side, least, most in rules.wanted(rules.BOTS[name], found)
    ]


def test_dead_ranges_are_bought_against():
    found = place(high=75.0, highest=HIGHS)
    assert wanted("dn_cap95", found) == [
        ("highest", BELOW, "no", 0.30, 0.95),
        ("highest", 72, "no", 0.30, 0.95),
    ]
    assert wanted("dn_cap99", found)[0][4] == 0.99
    assert [w[1] for w in wanted("dn_marge2", found)] == [BELOW]


def test_one_bot_stops_in_the_afternoon():
    assert wanted("dn_midi", place(high=76.0, hour=15.9, highest=HIGHS))
    assert not wanted("dn_midi", place(high=76.0, hour=16.0, highest=HIGHS))


def test_one_bot_only_takes_the_fresh_dead():
    deaths = {rules.range_key(HIGHS[0]): 1000.0 - 31 * 60, rules.range_key(HIGHS[1]): 990.0}
    found = place(high=76.0, highest=HIGHS, deaths=deaths)
    assert [w[1] for w in wanted("dn_frais", found)] == [72]


def test_the_range_of_the_high_is_bought_late_in_the_day():
    early = place(high=74.8, hour=15.5, highest=HIGHS)
    assert wanted("lk_15h", early) == [("highest", 74, "yes", 0.80, 0.97)]
    assert not wanted("lk_16h", early) and not wanted("lk_17h", early)
    late = place(high=74.8, hour=16.5, highest=HIGHS)
    assert wanted("ramp_985", late) == [("highest", 74, "yes", 0.95, 0.985)]
    assert wanted("lk_16h", late) == [("highest", 74, "yes", 0.50, 0.95)]


def test_the_bots_of_the_low():
    found = place(high=90.0, low=74.0, hour=12.0, lowest=HIGHS)
    assert wanted("low_lk_12h", found) == [("lowest", 74, "yes", 0.70, 0.97)]
    assert wanted("low_lk_9h", found) == [("lowest", 74, "yes", 0.50, 0.95)]
    assert [w[1] for w in wanted("low_dn_97", found)] == [76, 78]
    assert not wanted("low_dn_97", place(high=90.0, low=74.0))


def test_yesterdays_winner_is_bought_once_in_the_morning():
    found = place(high=70.0, hour=9.2, highest=HIGHS, previous=[74, 75])
    assert wanted("pers_9h", found) == [("highest", 74, "yes", 0.05, 0.60)]
    assert not wanted("pers_9h", place(high=70.0, hour=9.5, highest=HIGHS, previous=[74, 75]))
    assert not wanted("pers_9h", place(high=70.0, hour=9.2, highest=HIGHS))


def test_the_favorite_is_the_highest_bid_in_a_band():
    highs = ranges((72, 73), (74, 75), (76, 77))
    highs[0]["bid"], highs[1]["bid"] = 0.2, 0.6
    assert wanted("fav_10h", place(high=60.0, hour=10.0, highest=highs)) == [
        ("highest", 74, "yes", 0.10, 0.92)
    ]
    assert not wanted("fav_10h", place(high=60.0, hour=10.6, highest=highs))
    assert not wanted("fav_10h", place(high=60.0, hour=12.0, highest=highs))
    highs[1]["bid"] = 0.95
    assert not wanted("fav_12h", place(high=60.0, hour=12.0, highest=highs))
