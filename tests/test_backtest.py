from concurrent.futures import ProcessPoolExecutor

import pytest
from helpers import START, tape

from updown.backtest import Job, replay, run, run_many, worst_fall
from updown.store import Store
from updown.strategies import make


def day(count=4, **changes):
    return [tape(start=START + 300 * i, **changes) for i in range(count)]


def test_the_favorite_wins_when_the_favorite_wins():
    result = run(day(), [make("favorite")])[0].summary()
    assert (result["seen"], result["played"], result["won"]) == (4, 4, 4)
    first = result["markets"][0]
    assert (first["side"], first["price"], first["orders"]) == ("up", 0.91, 1)
    shares = 10 / 0.91
    fee = 0.07 * 0.91 * 0.09 * shares
    assert first["profit"] == pytest.approx(shares - 10 - fee, abs=0.01)
    assert result["profit"] == pytest.approx(sum(m["profit"] for m in result["markets"]), abs=0.03)
    assert result["win_rate"] == 1
    assert result["worst_fall"] == 0


def test_a_loss_costs_the_whole_order():
    result = run(day(winner="down"), [make("favorite")])[0].summary()
    assert result["won"] == 0
    assert result["profit"] < -39
    assert result["checked"] == pytest.approx(result["markets"][-1]["profit"], abs=0.01)


def test_a_strategy_cannot_see_the_result():
    seen = []

    class Spy(type(make("favorite"))):
        def decide(self, view):
            seen.append((view.market.winner, view.market.close, view.market.strike is None))

    run([tape()], [Spy()])
    assert {s[:2] for s in seen} == {(None, None)}
    assert seen[0][2] and not seen[-1][2]


def test_no_order_is_executed_in_the_same_instant():
    told = replay(tape(), make("favorite"))
    order, fill = (next(e for e in told["events"] if e["kind"] == k) for k in ("order", "fill"))
    assert fill["time"] - order["time"] >= 0.2
    assert told["events"][-1]["kind"] == "settled"
    assert len(told["lines"]) == 300
    assert told["lines"][100]["ask"] == 0.91
    assert told["market"]["winner"] == "up"


def test_other_processes_give_the_same_answer(tmp_path):
    store = Store(tmp_path / "updown.db")
    for t in day():
        store.save(t)
    store.close()
    texts = ("favorite", "favorite,price=0.95", "late-shots")
    job = Job(str(tmp_path / "updown.db"), "btc", 5, 0, 1 << 40, texts)
    with ProcessPoolExecutor(2) as pool:
        results = run_many(job, pool)
    alone = run(day(), [make(t) for t in texts])
    assert results == [r.summary() for r in alone]
    assert [r["played"] for r in results] == [4, 0, 4]


def test_worst_fall():
    assert worst_fall([(1, 5.0), (2, 3.0), (3, 8.0), (4, 1.0), (5, 9.0)]) == 7.0
    assert worst_fall([]) == 0
