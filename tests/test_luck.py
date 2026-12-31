"""Is a result more than luck?"""

from concurrent.futures import ProcessPoolExecutor

import pytest
from helpers import START
from recordings import outcomes, record

from updown.search import check, find, luck
from updown.strategies import make

MIDNIGHT = START - START % 86400


def markets(profits, spent=10.0, fee=0.05, apart=300):
    return [
        (MIDNIGHT + apart * i, profit, spent if profit else 0.0, fee if profit else 0.0)
        for i, profit in enumerate(profits)
    ]


STEADY = [-5.0 if i % 10 == 9 else 1.0 for i in range(600)]  # 6 slices, 2 days


def told(profits, coins=None, **more):
    return luck.report(markets(profits, **more), coins or {}, draws=2000)


def failed(report):
    return [t["id"] for t in report["tests"] if t["passed"] is False]


def test_the_slices_of_time():
    assert luck.slices([1.0] * 12) == [2.0] * 6
    assert luck.slices([1.0] * 8) == [2.0, 2.0, 1.0, 1.0, 1.0, 1.0]
    assert luck.slices([1.0, 2.0, 3.0]) == [3.0, 3.0]


def test_the_random_draws():
    low, high, chance = luck.redraws([1.0, 2.0] * 50, 500, seed=1)
    assert chance == 1 and 130 < low < 150 < high < 170
    low, high, chance = luck.redraws([1.0, -1.0] * 50, 4000, seed=1)
    assert low < 0 < high and 0.4 < chance < 0.6
    assert luck.redraws([1.0, -1.0] * 50, 100, seed=1) == luck.redraws(
        [1.0, -1.0] * 50, 100, seed=1
    )


def test_the_percentiles():
    assert luck.percentile([0.0, 10.0, 20.0], 0.5) == 10
    assert luck.percentile([0.0, 10.0], 0.025) == pytest.approx(0.25)


def test_a_steady_result_holds():
    report = told(STEADY, {"eth": (4.0, 50), "sol": (-2.0, 40)}, apart=600)
    assert (report["verdict"], report["title"]) == ("holds", "It holds up")
    assert failed(report) == []
    assert [t["id"] for t in report["tests"]] == [
        "slices", "draws", "biggest", "best3", "days", "coins", "markets",
    ]  # fmt: skip
    assert report["profit"] == 240 and report["played"] == 600
    assert len(report["slices"]) == 6 and len(report["days"]) == 5
    assert [band["hours"] for band in report["hours"]] == ["00-08", "08-16", "16-24"]
    assert report["interval"][0] > 0 and report["chance"] > 0.95
    assert "every slice made money" in report["strong"]
    assert "not proof" in report["advice"]


def test_one_failed_test_makes_it_fragile():
    report = told(STEADY, {"eth": (-4.0, 50), "sol": (-2.0, 40)})
    assert (report["verdict"], failed(report)) == ("fragile", ["coins"])
    assert report["title"] == "Fragile: one test fails"


def test_a_few_big_wins_are_luck():
    profits = [0.5 if i % 2 else -0.6 for i in range(600)]
    profits[3] = profits[5] = 90.0
    report = told(profits, apart=100)  # all on one day
    assert report["verdict"] == "luck"
    assert failed(report) == ["slices", "draws", "biggest", "best3"]
    assert report["title"] == "It looks like luck: 4 tests fail"


def test_the_other_coins_that_do_not_count():
    coins = {"bnb": (-5.0, 9), "hype": (-5.0, 9), "eth": (1.0, 9)}
    report = told(STEADY, coins)
    assert failed(report) == []
    assert [(c["asset"], c["counts"]) for c in report["coins"]] == [
        ("bnb", False), ("eth", True), ("hype", False),
    ]  # fmt: skip
    test = next(t for t in told(STEADY)["tests"] if t["id"] == "coins")
    assert test["passed"] is None and "no other coin" in test["text"]


@pytest.mark.parametrize(
    "profits, verdict",
    [
        ([1.0, -3.0] * 300, "loses"),
        ([1.0] * 59 + [0.0] * 500, "few"),
        ([0.0] * 100, "none"),
    ],
)
def test_when_there_is_nothing_to_trust(profits, verdict):
    assert told(profits)["verdict"] == verdict


def test_the_weak_points():
    profits = [1.0] * 300 + [-1.0] * 290
    report = told(profits, spent=200.0, fee=1.0)
    weak = " / ".join(report["weak"])
    for words in ("less than 1 cent per dollar", "fees are more than half", "worst fall",
                  "lost money on the last 30%", "one slice lost"):  # fmt: skip
        assert words in weak
    assert report["parts"] == [187, -177]


def test_a_check_on_a_recording(tmp_path):
    path = record(tmp_path / "updown.db", outcomes(200))
    record(path, outcomes(100, seed=2), asset="eth")
    start = make("favorite,price=0.85")
    (report,) = check.check(str(path), "btc", 5, start, [start.values], 1000.0, draws=500)
    assert report["markets"] == 200 and report["played"] == 100
    assert [c["asset"] for c in report["coins"]] == ["eth"]
    assert report["coins"][0]["played"] == 50
    assert report["verdict"] == "holds"
    with ProcessPoolExecutor(2) as pool:
        together = check.check(
            str(path), "btc", 5, start, [start.values], 1000.0, draws=500, pool=pool, workers=2
        )
    assert together == [report]


@pytest.mark.parametrize(
    "last, passes",
    [(30.0, "yes"), (16.0, "yes"), (14.0, "the last part made less than half as much per market")],
)
def test_to_pass_every_test_the_last_part_must_keep_up(last, passes):
    """70 markets made 70 $, so 30 markets have to make at least 15 $."""
    search, later = find.Part(markets=70, profit=70.0), find.Part(markets=30, profit=last)
    row = find.Row(1, {}, {}, search, later)
    assert check.passes(row, {"verdict": "holds", "tests": []}) == passes


def test_a_failed_test_is_named():
    row = find.Row(1, {}, {}, find.Part(), find.Part())
    tests = [{"name": "Days", "passed": False}, {"name": "Random draws", "passed": False}]
    told = {"verdict": "luck", "title": "It looks like luck", "tests": tests}
    assert check.passes(row, told) == "days, random draws"


def test_a_good_result_that_lost_lately_is_said_so():
    """Every test can pass while the last 30% of the markets lost money."""
    records = [(end, 3.0 if end < 70 * 3600 else -0.5, 10.0, 0.1) for end in range(0, 360000, 3600)]
    told = luck.report(records, {}, draws=200)
    assert told["verdict"] == "holds"
    assert told["title"] == "It holds up, but lost lately"
    assert "last 30%" in told["advice"]


def test_every_market_starts_with_the_same_money(tmp_path):
    path = record(tmp_path / "updown.db", outcomes(100, dear=1.0))
    start = make("favorite,price=0.85")
    (report,) = check.check(str(path), "btc", 5, start, [start.values], 1000.0, draws=100)
    one = report["profit"] / report["played"]
    assert one == pytest.approx(10 / 0.91 - 10 - 0.07 * 0.91 * 0.09 * 10 / 0.91, abs=0.001)
    assert report["coins"] == []
