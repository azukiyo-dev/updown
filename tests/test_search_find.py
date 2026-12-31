"""A search over many settings."""

import csv
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, timezone

import pytest
from helpers import START
from recordings import outcomes, record

from updown.backtest import run
from updown.search import find, report
from updown.store import Store
from updown.strategies import make


@pytest.fixture
def recording(tmp_path):
    return str(record(tmp_path / "updown.db", outcomes(160)))


def plan(path, **more):
    more = {"vary": ["price=0.6:0.9:0.05"], "tries": 100} | more
    return find.Plan(path, "btc", 5, "favorite", **more)


def searched(path, **more):
    search = find.Search(plan(path, **more))
    search.run()
    return search


def test_it_finds_the_setting_that_pays(recording):
    search = searched(recording)
    assert (search.total, search.done, search.space) == (8, 8, 7)
    best = search.ranked()[0]
    assert best.values["price"] in (0.85, 0.88, 0.9)  # only the favorites at 90 cents
    assert best.search.played >= 30 and best.search.profit > 0
    assert best.check.profit > 0
    assert find.holds(best, search.cash) == "yes"
    worst = search.ranked()[-1]
    assert worst.values["price"] < 0.8 and worst.search.profit < 0
    assert find.holds(worst, search.cash) == "loses on the search part"


def test_the_numbers_are_the_ones_of_a_backtest(recording):
    search = searched(recording)
    store = Store(recording, read_only=True)
    rows = search.ranked()
    results = run(store.tapes("btc", 5), [make(search.text(row)) for row in rows])
    store.close()
    for row, result in zip(rows, results):
        told = result.summary()
        assert row.search.profit + row.check.profit == pytest.approx(result.trader.profit)
        assert row.check.profit == pytest.approx(told["checked"], abs=0.25)  # sum of rounded
        assert row.search.played + row.check.played == told["played"]
    assert (search.markets_searched, search.markets_checked) == (112, 48)


def test_the_last_part_never_changes_the_order(tmp_path):
    markets = outcomes(160)
    turned = markets[:112] + [(bid, "down" if bid == 0.9 else "up") for bid, _ in markets[112:]]
    one = searched(str(record(tmp_path / "one.db", markets)))
    two = searched(str(record(tmp_path / "two.db", turned)))
    assert [row.number for row in one.ranked()] == [row.number for row in two.ranked()]
    assert one.ranked()[0].check.profit != two.ranked()[0].check.profit
    assert find.holds(two.ranked()[0], two.cash) == "loses on the last part"


def test_why_a_result_does_not_hold():
    def part(profit, played, best=()):
        return find.Part(markets=100, played=played, profit=profit, best=list(best))

    def holds(one, two):
        return find.holds(find.Row(1, {}, {}, one, two), 1000.0)

    good = part(100, 60), part(40, 30, [5, 4, 3])
    assert holds(*good) == "yes"
    assert holds(part(100, 29), good[1]) == "only 29 markets to search"
    assert holds(good[0], part(40, 9)) == "only 9 markets to check"
    assert holds(good[0], part(5, 30)) == "kept 9% of its edge"
    assert holds(good[0], part(40, 30, [15, 8, 7])) == "3 markets made 75% of the check"
    assert holds(part(-1, 60), good[1]) == "loses on the search part"
    assert holds(good[0], part(-1, 30)) == "loses on the last part"
    assert holds(good[0], find.Part()) == "not checked"


@pytest.mark.parametrize(
    "markets, share, cut",
    [(560, 0.7, 392), (27, 0.7, 17), (24, 0.7, 24), (100, 1.0, 100), (100, 0.0, 100)],
)
def test_where_the_markets_are_cut(markets, share, cut):
    assert find.cut_at(markets, share) == cut


def test_dropping_early_keeps_the_same_best_ones(tmp_path):
    path = str(record(tmp_path / "updown.db", outcomes(480, seed=5)))
    words = ["price=0.6:0.96:0.01", "stake=1,2,3", "begin=50,60"]
    full = searched(path, vary=words, tries=200, drop_early=False)
    quick = searched(path, vary=words, tries=200)
    assert full.dropped == 0 and quick.dropped > 100
    assert full.done == quick.done == quick.total == 200
    best = [(row.number, row.search.profit, row.check.profit) for row in full.ranked()[:20]]
    assert [(r.number, r.search.profit, r.check.profit) for r in quick.ranked()[:20]] == best


def test_the_same_seed_gives_the_same_search(recording):
    words = ["price=0.6:0.95:0.01", "begin=40:80:10"]
    one, two, other = (searched(recording, vary=words, tries=12, seed=s) for s in (1, 1, 2))
    assert [r.values for r in one.ranked()] == [r.values for r in two.ranked()]
    assert [r.values for r in one.ranked()] != [r.values for r in other.ranked()]


def test_other_processes_give_the_same_search(recording):
    alone = searched(recording)
    together = find.Search(plan(recording))
    with ProcessPoolExecutor(2) as pool:
        together.run(pool, 2)
    assert [(r.number, r.search, r.check) for r in together.ranked()] == [
        (r.number, r.search, r.check) for r in alone.ranked()
    ]


def test_results_that_are_the_same_are_shown_once(recording):
    search = searched(recording, vary=["price=0.82,0.85,0.88"])
    best = search.best(10)
    ((row, others),) = best  # the three prices buy the same markets
    assert others == 2 and row.values["price"] == 0.88  # the current one comes first


def test_a_stop_keeps_what_was_found(recording, tmp_path):
    search = find.Search(plan(recording, vary=["price=0.6:0.99:0.01"], tries=40))
    search.chunk = 4

    def told(found):
        if found.done >= 8:
            found.stop()

    search.run(on_step=told)
    assert search.stopped and 8 <= search.done < 40
    assert len(search.ranked()) == search.done
    path = report.save(search, report.new_file(search, tmp_path / "searches"))
    with open(path, encoding="utf-8", newline="") as file:
        assert len(list(csv.DictReader(file))) == search.done


def test_ctrl_c_keeps_what_was_found(recording):
    search = find.Search(plan(recording, vary=["price=0.6:0.99:0.01"], tries=40))
    search.chunk = 4

    def told(found):
        if found.done >= 8:
            raise KeyboardInterrupt

    search.run(on_step=told)
    assert search.stopped and search.done >= 8


def test_the_file_of_results(recording, tmp_path):
    search = searched(recording, vary=["price=0.8:0.95:0.05", "begin=50,60"])
    path = report.save(search, report.new_file(search, tmp_path / "searches"))
    assert path.parent.name == "searches" and path.name.startswith("favorite-btc-5-")
    with open(path, encoding="utf-8", newline="") as file:
        rows = list(csv.DictReader(file))
    assert len(rows) == search.total
    assert [row["rank"] for row in rows] == [str(i + 1) for i in range(len(rows))]
    first = search.ranked()[0]
    assert rows[0]["price"] == f"{first.values['price']:g}"
    assert float(rows[0]["search_profit"]) == pytest.approx(first.search.profit, abs=0.01)
    assert float(rows[0]["check_profit"]) == pytest.approx(first.check.profit, abs=0.01)
    assert rows[0]["holds"] == find.holds(first, search.cash)
    assert make(rows[0]["strategy"]).values == first.values
    assert report.new_file(search, tmp_path / "searches") != path


def test_a_preset_and_changes_are_the_start(recording):
    start = plan(recording, vary=["price=0.8,0.9"])
    start = find.Plan(
        start.path, "btc", 5, "favorite:15 minutes,begin=60", vary=start.vary, tries=10
    )
    search = find.Search(start)
    search.run()
    current = next(row for row in search.ranked() if row.number == 0)
    assert current.values == make("favorite:15 minutes,begin=60").values
    assert search.text(current) == "favorite:15 minutes,begin=60"


def test_some_days_and_hours_only(recording):
    first = datetime.fromtimestamp(START, timezone.utc).hour
    every = find.markets(recording, "btc", 5)
    some = find.markets(recording, "btc", 5, hours=f"{first}-{(first + 2) % 24}")
    assert len(every) == 160 and 0 < len(some) <= 24
    days = [len(find.markets(recording, "btc", 5, days=d)) for d in ("weekday", "weekend")]
    assert sum(days) == 160
    for words in ("25-3", "noon", "3"):
        with pytest.raises(ValueError, match="hours"):
            find.markets(recording, "btc", 5, hours=words)


@pytest.mark.parametrize("by", ["profit", "growth", "steady", "calmar", "fall", "mix"])
def test_every_way_to_order_the_results(recording, by):
    search = searched(recording, by=by)
    rows = search.ranked()
    assert len(rows) == 8 and rows[0].search.profit > 0


@pytest.mark.parametrize(
    "more, text",
    [
        ({"vary": ["nothing=1"]}, "no setting named"),
        ({"by": "luck"}, "Order the results by"),
        ({"split": 1.5}, "between 0 and 1"),
    ],
)
def test_a_wrong_search_is_explained(recording, more, text):
    with pytest.raises(ValueError, match=text):
        find.Search(plan(recording, **more))


def test_nothing_recorded(tmp_path):
    Store(tmp_path / "empty.db").close()
    with pytest.raises(ValueError, match="No recorded market"):
        find.Search(plan(str(tmp_path / "empty.db")))
    with pytest.raises(ValueError, match="does not play"):
        find.Search(find.Plan(str(tmp_path / "empty.db"), "btc", 15, "opening"))
