"""Orders on the two sides, pairs, and what a strategy remembers between markets."""

from dataclasses import replace

import pytest
from helpers import START, book, moment, prices, tape

from updown import rules
from updown.backtest import replay, run
from updown.board import Board
from updown.desk import Desk
from updown.engine import Trader
from updown.strategies import make
from updown.strategies.base import Setting, Strategy


class Script(Strategy):
    """Gives the orders it was told to, one list per call."""

    id = "script"
    name = "Script"

    def __init__(self, *steps):
        super().__init__()
        self.steps, self.ends = list(steps), []

    def decide(self, view):
        return self.steps.pop(0)(view) if self.steps else None

    def finished(self, market):
        self.ends.append((market.start, market.winner))


def play(trader, *lefts, bid=0.40, ask=0.42):
    p = prices(START, START + 200)
    for left in lefts:
        trader.tick(moment(left, book(bid, ask), p))
    return trader.hands[f"btc-updown-5m-{START}"]


def test_several_orders_leave_together():
    trader = Trader(
        Script(lambda v: [v.buy_shares("up", 0.45, 10), v.buy_shares("down", 0.65, 10)])
    )
    hand = play(trader, 200, 199)
    assert hand.shares == pytest.approx({"up": 10, "down": 10})
    assert hand.both and hand.entries == 2
    paid = 10 * 0.42 + 10 * 0.60 + rules.fee(0.42, 10) + rules.fee(0.60, 10)
    assert trader.cash == pytest.approx(1000 - paid)


def test_a_split_takes_time_then_gives_both_sides():
    trader = Trader(Script(lambda v: v.split(50)))
    assert play(trader, 200, 198).pairs == 0
    hand = play(trader, 200 - rules.CHAIN_DELAY)
    assert hand.shares == {"up": 50, "down": 50}
    assert (trader.cash, trader.capital, trader.fees) == (950, 1000, 0)


def test_a_merge_gives_the_dollars_back():
    trader = Trader(
        Script(lambda v: v.split(50), lambda v: v.sell("up", 0.40, 20), lambda v: v.merge())
    )
    hand = play(trader, 200, 194, 193, 192, 186)
    assert hand.shares == pytest.approx({"up": 0, "down": 20})
    sold = 20 * 0.40 - rules.fee(0.40, 20)
    assert trader.cash == pytest.approx(950 + sold + 30)
    assert hand.paid["down"] == pytest.approx(10)


def test_nothing_is_split_without_the_money():
    notes = []
    trader = Trader(Script(lambda v: v.split(5000)), on_event=notes.append)
    assert play(trader, 200, 190).pairs == 0
    assert notes[-1]["text"] == "Not enough money"


def test_a_sale_never_sells_more_than_it_has():
    trader = Trader(Script(lambda v: v.split(10), lambda v: [v.sell_all("up"), v.sell_all("up")]))
    hand = play(trader, 200, 194, 193, 192)
    assert hand.shares["up"] == 0 and hand.sales == 1


def test_a_market_with_only_a_split_is_counted():
    result = run([tape()], [Script(lambda v: v.split(50))])[0]
    row = result.summary()["markets"][0]
    assert (row["side"], row["price"], row["spent"], row["profit"]) == ("both", None, 50, 0)


def test_every_market_is_told_to_the_strategy():
    tapes = [tape("up"), tape("down", start=START + 300)]
    script = Script()
    run(tapes, [script])
    assert script.ends == [(START, "up"), (START + 300, "down")]


class Remembers(Strategy):
    id = "remembers"
    name = "Remembers"
    settings = (Setting("x", "X", 1, 0, 2, 1),)

    def __init__(self, preset=None, **changes):
        super().__init__(preset, **changes)
        self.seen = []

    def decide(self, view):
        return view.buy("up", 0.99, 1, str(len(self.seen))) if self.seen else None

    def finished(self, market):
        self.seen.append(market.winner)


def test_a_replay_knows_the_markets_before():
    told = replay(tape(start=START + 300), Remembers(), before=[tape()])
    assert told["events"][0]["text"] == "1"


def test_a_new_bot_hears_about_the_past(tmp_path):
    known = {"remembers": Remembers}
    desk = Desk(tmp_path / "paper.json", known)
    board = Board([("btc", 5)], desk)
    board.remember([tape("down")])
    bot = desk.add("remembers", "btc", 5)
    assert bot.trader.strategy.seen == ["down"]
    desk.finished(replace(tape("up").market, asset="eth"))
    desk.finished(tape("up").market)
    assert bot.trader.strategy.seen == ["down", "up"]


def test_long_lists_of_settings_are_folded():
    from updown.strategies import BUILT_IN

    told = {s["key"]: s["section"] for s in make("rising-favorite").describe()["settings"]}
    assert told["stake"] == "" and told["days"] == "Days and hours"
    for cls in BUILT_IN:
        shown = [s for s in cls.settings if not s.section]
        assert 1 <= len(shown) <= 16, cls.id


def test_all_the_strategies_have_a_group():
    from updown.strategies import BUILT_IN
    from updown.strategies.base import GROUPS

    assert all(cls.group in GROUPS for cls in BUILT_IN)
    assert make("favorite").describe()["group"] == "Follow the book"


def test_the_same_shares_are_not_taken_twice_from_the_two_sides():
    # Selling Up and buying Down both take from the people who buy Up.
    trader = Trader(
        Script(
            lambda v: v.split(100),
            lambda v: [v.sell("up", 0.40, 80), v.buy_shares("down", 0.60, 80)],
        )
    )
    p = prices(START, START + 200)
    for left in (200, 194, 193):
        trader.tick(moment(left, book(0.40, 0.42, size=100), p))
    hand = trader.hands[f"btc-updown-5m-{START}"]
    assert hand.shares == pytest.approx({"up": 20, "down": 120})


def test_a_market_that_only_broke_even_is_neither_won_nor_lost():
    trader = Trader(Script(lambda v: v.split(50), lambda v: v.merge()))
    hand = play(trader, 200, 194, 188)
    hand.market.winner = "up"
    assert trader.settle(hand.market, hand.market.end) == 0
    assert (trader.won, trader.lost, trader.cash) == (0, 0, 1000)
