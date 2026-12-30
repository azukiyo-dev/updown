import pytest
from helpers import START, book, prices, tape

from updown.board import PAST, Board
from updown.desk import Desk
from updown.market import Market
from updown.strategies import load
from updown.strategies.base import Strategy

KNOWN = load()
FAVORITE = "favorite:5 minutes"


class Clock:
    now = START + 0.0

    def __call__(self):
        return self.now


class Source:
    """A book that never changes."""

    trades = ()

    def __init__(self, clock, bid=0.93):
        self.clock, self.bid = clock, bid

    def book(self):
        return book(self.bid, round(self.bid + 0.01, 2), time=self.clock())


@pytest.fixture
def desk(tmp_path):
    return Desk(tmp_path / "paper.json", KNOWN, Clock())


def watch(desk, winner, bid=0.93):
    """Play one whole market on a board."""
    clock = desk.clock
    board = Board([("btc", 5)], desk, clock=clock)
    board.prices["btc"] = prices(START - 100, START + 300, 100.05)
    board.open(Market("btc", 5, START), Source(clock, bid))
    r = board.current("btc", 5)
    for step in range(1, 300):
        clock.now = START + step
        board.beat()
    board.finish(r, winner)
    return board, r


def test_a_paper_bot_plays_and_its_money_is_kept(desk):
    bot = desk.add(FAVORITE, "btc", 5, 500)
    watch(desk, "up")
    assert bot.trader.won == 1 and bot.trader.profit > 0
    again = Desk(desk.path, KNOWN).bots[0]
    assert again.trader.capital == pytest.approx(bot.trader.capital)
    assert again.trader.first_cash == 500
    assert [e["kind"] for e in again.events] == [e["kind"] for e in bot.events]
    assert again.state()["strategy"]["curve"]


def test_a_paused_bot_buys_nothing(desk):
    bot = desk.add(FAVORITE, "btc", 5)
    bot.paused = True
    watch(desk, "up")
    assert bot.trader.trades == 0


def test_a_bot_only_plays_its_own_markets(desk):
    bot = desk.add(FAVORITE, "eth", 5)
    watch(desk, "up")
    assert bot.trader.trades == 0


def test_a_strategy_that_breaks_is_paused(desk):
    class Broken(Strategy):
        id = name = "broken"

        def decide(self, view):
            raise ZeroDivisionError

    desk.known = {**KNOWN, "broken": Broken}
    broken, fine = desk.add("broken", "btc", 5), desk.add(FAVORITE, "btc", 5)
    watch(desk, "up")
    assert broken.paused and not fine.paused
    assert fine.trader.trades


@pytest.mark.parametrize(
    "values", [("nothing", "btc", 5), (FAVORITE, "dog", 5), (FAVORITE, "btc", 7)]
)
def test_an_impossible_bot_is_refused(desk, values):
    with pytest.raises(ValueError):
        desk.add(*values)
    with pytest.raises(ValueError):
        desk.add(FAVORITE, "btc", 5, cash=1)
    assert desk.bots == []


def test_a_removed_bot_stays_removed(desk):
    bot = desk.add(FAVORITE, "btc", 5)
    assert desk.remove(bot.number) and not desk.remove(bot.number)
    assert Desk(desk.path, KNOWN).bots == []


def test_the_board_measures_the_price_to_beat_and_the_winner(desk):
    board, r = watch(desk, "up")
    assert r.market.strike == pytest.approx(100.05, abs=0.01)
    r.market.strike = 100.0
    assert board.result_of(r.market) == "up"
    r.market.strike = 101.0
    assert board.result_of(r.market) == "down"
    assert board.current("btc", 5) is None
    (shown,) = board.results[("btc", 5)]
    assert shown["winner"] == "up" and len(shown["path"]) > 50


def test_a_market_joined_late_is_not_recorded(desk):
    class Shelf(list):
        save = list.append

    clock = desk.clock
    for late, saved in ((0, 1), (30, 0)):
        shelf = Shelf()
        board = Board([("btc", 5)], desk, shelf, clock)
        board.prices["btc"] = prices(START - 100, START + 300)
        clock.now = START + late
        r = board.open(Market("btc", 5, START), Source(clock))
        for step in range(late, 299):
            clock.now = START + step
            board.beat()
        board.finish(r, "up")
        assert len(shelf) == saved


def test_only_the_last_markets_are_shown(desk):
    board = Board([("btc", 5)], desk)
    board.remember([tape(start=START + 300 * n) for n in range(PAST + 5)])
    shown = board.results[("btc", 5)]
    assert len(shown) == PAST and shown[-1]["start"] == START + 300 * (PAST + 4)
