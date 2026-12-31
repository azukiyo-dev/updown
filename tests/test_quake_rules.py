import math
from datetime import date, datetime, timezone

import pytest

from updown.more import quake_rules as rules
from updown.more.range_markets import ABOVE, BELOW


def utc(*when):
    return datetime(*when, tzinfo=timezone.utc).timestamp()


@pytest.mark.parametrize(
    "title, question, found",
    [
        ("≤6", None, (BELOW, 6)),
        ("<=6", None, (BELOW, 6)),
        ("<6", None, (BELOW, 5)),
        ("7", None, (7, 7)),
        ("≥13", None, (13, ABOVE)),
        (">=13", None, (13, ABOVE)),
        (">13", None, (14, ABOVE)),
        ("", "Will there be 6 or fewer earthquakes?", (BELOW, 6)),
        (None, "Will there be more than 13 earthquakes?", (14, ABOVE)),
        ("Other", "Will there be exactly 7 earthquakes?", (7, 7)),
        ("Other", "Will it rain?", None),
    ],
)
def test_the_range_is_read_from_the_market(title, question, found):
    market = {"groupItemTitle": title, "question": question}
    assert rules.parse_range(market) == found


def test_the_week_goes_from_monday_to_sunday_in_new_york():
    monday = (date(2026, 8, 10), date(2026, 8, 16), utc(2026, 8, 10, 4))
    assert rules.week(utc(2026, 8, 13, 17)) == monday
    assert rules.week(utc(2026, 8, 17, 3, 59)) == monday  # Sunday 23:59 there
    assert rules.week(utc(2026, 8, 17, 4))[0] == date(2026, 8, 17)


def test_the_title_of_the_event_of_a_week():
    title = rules.week_title(5.5, date(2026, 12, 28), date(2027, 1, 3))
    assert title == "How many 5.5 or above earthquakes December 28 - January 3?"


def test_the_count_only_goes_up():
    assert rules.is_dead(8, 7) and not rules.is_dead(8, 8) and not rules.is_dead(99, ABOVE)
    assert rules.is_certain(14, 14, ABOVE) and not rules.is_certain(13, 14, ABOVE)
    assert not rules.is_certain(5, 5, 5)


def test_the_poisson_estimate():
    assert rules.poisson(8, 8, 0.5, 8.8) == pytest.approx(math.exp(-4.4))
    assert rules.poisson(10, 8, 0.5, 8.8) == pytest.approx(math.exp(-4.4) * 4.4**2 / 2)
    assert rules.poisson(7, 8, 0.5, 8.8) == 0
    assert rules.poisson(8, 8, 0.0, 8.8) == 1  # the week is over
    total = sum(rules.poisson(k, 2, 1.0, 8.8) for k in range(2, 60))
    assert total == pytest.approx(1)


def one(lo, hi):
    return {"lo": lo, "hi": hi}


def test_the_estimate_of_a_range():
    assert rules.estimate(one(BELOW, 7), 8, 0.5, 5.5) == 0
    assert rules.estimate(one(2, ABOVE), 2, 0.5, 6.5) == 1
    assert rules.estimate(one(9, 9), 8, 0.5, 5.5) == pytest.approx(math.exp(-4.4) * 4.4)
    assert rules.estimate(one(9, ABOVE), 8, 0.5, 5.5) is None  # not for the open ends
    assert rules.estimate(one(BELOW, 9), 8, 0.5, 5.5) is None


RANGES = [one(BELOW, 5), one(6, 6), one(7, 7), one(8, 8), one(11, 11), one(12, ABOVE)]


def week(count, **more):
    found = {"mag": 5.5, "count": count, "ranges": RANGES, "left": 0.5, "now": 5000.0}
    return found | {"deaths": {}} | more


def wanted(name, found):
    return [(r["lo"], side, least, most) for r, side, least, most in
            rules.wanted(rules.BOTS[name], found)]  # fmt: skip


def test_dead_and_certain_ranges_are_bought():
    assert wanted("qk_dn_95", week(7)) == [
        (BELOW, "no", 0.30, 0.95),
        (6, "no", 0.30, 0.95),
    ]
    assert wanted("qk_dn_99", week(7))[0][3] == 0.99
    assert not wanted("qk_lock_gt", week(11))
    assert wanted("qk_lock_gt", week(12)) == [(12, "yes", 0.30, 0.97)]


def test_one_bot_only_takes_the_fresh_dead():
    deaths = {rules.range_key(RANGES[0]): 5000.0 - 31 * 60, rules.range_key(RANGES[1]): 4990.0}
    assert [w[0] for w in wanted("qk_dn_frais", week(7, deaths=deaths))] == [6]


def test_the_model_buys_what_is_well_under_its_estimate():
    # 8 counted and half a week to go: 3 more is 19%, so it pays up to 4 cents
    ((lo, side, least, most),) = [w for w in wanted("qk_model", week(8)) if w[0] == 11]
    assert (side, least) == ("yes", 0.01)
    assert most == pytest.approx(math.exp(-4.4) * 4.4**3 / 6 - 0.15)
    assert [w[0] for w in wanted("qk_model", week(8))] == [11]
