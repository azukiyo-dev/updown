"""Strategies that look at the other coins too."""

from dataclasses import replace

import pytest
from helpers import START, book, prices, tape

from updown.backtest import Job, run, work
from updown.board import Board
from updown.desk import Desk
from updown.engine import Hand, Moment, View
from updown.fair import Prices
from updown.market import Market
from updown.search import measure
from updown.store import Store
from updown.strategies import make
from updown.strategies.base import Strategy

COINS = ("btc", "eth", "sol", "xrp", "doge", "bnb")


class Sees(Strategy):
    id = "sees"
    name = "Sees"

    def __init__(self):
        super().__init__()
        self.last = {}

    def all_coins(self):
        return True

    def decide(self, view):
        self.last = {
            name: view.coins[name].near(view.coins[name].oracle, int(view.now), 5)
            for name in view.coins
        }


def of(coin, winner="up", start=START, price=100.05):
    t = tape(winner, start=start, price=price)
    t.market.asset = coin
    return t


def test_a_replay_shows_the_other_coins(tmp_path):
    store = Store(tmp_path / "m.db")
    store.save(of("btc"))
    store.save(of("eth", price=50.0))
    store.save(of("sol", start=START + 300, price=20.0))
    seen = Sees()
    run(store.tapes("btc", 5, others=True), [seen])
    assert seen.last == {"btc": pytest.approx(100.05, abs=0.02), "eth": pytest.approx(50, abs=0.02)}
    alone = Sees()
    run(store.tapes("btc", 5), [alone])
    assert list(alone.last) == ["btc"]
    assert [t.market.asset for t in store.tape("btc", 5, START, others=True).others] == ["eth"]
    store.close()


def test_the_other_coins_are_only_read_when_they_are_needed(tmp_path, monkeypatch):
    store = Store(tmp_path / "m.db")
    store.save(of("btc"))
    store.close()
    asked = []
    original = Store.tapes

    def tapes(self, *args, others=False):
        asked.append(others)
        return original(self, *args, others=others)

    monkeypatch.setattr(Store, "tapes", tapes)
    job = Job(str(tmp_path / "m.db"), "btc", 5, 0, 1 << 40, ("opening",))
    work(job)
    work(replace(job, strategies=("opening:Six calm coins",)))
    assert asked == [False, True]


def test_a_search_reads_the_other_coins_too(tmp_path, monkeypatch):
    store = Store(tmp_path / "m.db")
    store.save(of("btc"))
    store.save(of("eth"))
    store.close()
    seen = set()

    class Notes(Strategy):
        id = "notes"

        def all_coins(self):
            return True

        def decide(self, view):
            seen.update(view.coins)

    monkeypatch.setattr(measure, "load", lambda folder: {"notes": Notes})
    measure.measure(measure.Job(str(tmp_path / "m.db"), "btc", 5, "notes", None, ({},), (START,)))
    assert seen == {"btc", "eth"}


def test_a_live_market_shows_all_the_coins_followed(tmp_path):
    class Source:
        def book(self):
            return book(0.5, 0.51, time=START + 1)

    board = Board([("btc", 5), ("eth", 5)], Desk(tmp_path / "p.json", {}), clock=lambda: START + 1)
    r = board.open(Market("btc", 5, START), Source())
    board.beat()
    assert set(r.moment.coins) == {"btc", "eth"}


# Before the opening


def rising(step, noise=0.0):
    """A coin that gains `step` dollars per second, and shakes."""
    p = Prices()
    for i, second in enumerate(range(START - 200, START - 3)):
        p.add_binance(second + 0.6, 100 + i * step + (noise if i % 2 else 0))
    return p


def look(text, coins, ask=0.51):
    now = START - 5.0
    market = Market("btc", 5, START)
    b = book(round(ask - 0.01, 2), ask, time=now)
    seen = Moment(market, now, b, coins["btc"], coins)
    return make(text).decide(View(seen, Hand(market), 1000, 1000))


CALM, WILD = 0.001, 0.02  # dollars per second on a coin of 100 dollars


def group(own, others, noise=0.0):
    return {"btc": rising(own)} | {name: rising(others, noise) for name in COINS[1:]}


def test_it_only_plays_when_most_coins_are_calm():
    text = "opening:Six calm coins"
    assert look(text, group(CALM, CALM)).side == "up"
    assert look(text, group(CALM, 0, noise=WILD)) is None
    few = {name: rising(CALM) for name in COINS[:3]}
    assert look(text, few) is None


def test_a_calm_coin_may_play_while_the_others_move_a_little():
    a_bit = 0.0065  # 0.65 basis points per second
    assert look("opening:Six calm coins", group(CALM, 0, noise=a_bit)) is None
    assert look("opening:Calm coin", group(CALM, 0, noise=a_bit)).side == "up"
    assert look("opening:Calm coin", group(CALM, 0, noise=WILD)) is None


def test_in_a_storm_a_calm_coin_follows_the_crowd():
    text = "opening:With the crowd"
    quiet = group(0, -WILD)
    order = look(text, quiet, ask=0.65)
    assert order.side == "down"
    assert order.dollars == pytest.approx(10)
    assert look("opening:Calm coin", quiet) is None
    split = quiet | {name: rising(WILD) for name in COINS[1:3]}
    assert look(text, split) is None


def test_it_can_wait_for_all_the_coins_to_agree():
    text = "opening,agree=1"
    assert look(text, group(CALM, CALM)).side == "up"
    assert look(text, group(CALM, CALM) | {"sol": rising(-CALM)}) is None
    assert look(text, {"btc": prices(START - 200, START - 4)}) is None
