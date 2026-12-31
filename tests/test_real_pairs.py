"""Splits and merges in the real bot, and several orders at once, with a fake exchange."""

import asyncio

import pytest
from helpers import START, book, moment, prices

from updown.engine import Order, View
from updown.real.detect import makes_pairs
from updown.real.exchange import Answer, Rehearsal, Row
from updown.real.ledger import HIGHEST_FEE, Ledger, Limits
from updown.real.trader import SEARCH_AFTER, RealTrader
from updown.strategies import load
from updown.strategies.base import Strategy

LIMITS = Limits(order=20, market=30, day=60, loss=45)
PRICES = prices(START - 60, START + 300)


class Scripted(Strategy):
    """Each step gets the view and returns an order, a list or nothing."""

    id = "scripted"
    name = "Scripted"
    makes_pairs = True

    def __init__(self, *steps):
        super().__init__()
        self.steps = list(steps)

    def decide(self, view: View):
        return self.steps.pop(0)(view) if self.steps else None


class Exchange:
    """A wallet with its shares. `how` says what happens to the next splits and merges."""

    def __init__(self, *how):
        self.how = list(how)  # "done", "refused", "silent", "late"
        self.up = self.down = 0.0
        self.asked, self.looks, self.sent, self.account = [], 0, [], []
        self.answers = []
        self.blind = False
        self.ready = 0
        self.late = None
        self.now = 0.0

    def need_pairs(self):
        self.ready += 1

    def move(self, action, pairs):
        sign = 1 if action == "split" else -1
        self.up, self.down = self.up + sign * pairs, self.down + sign * pairs

    async def send_pairs(self, action, market, pairs, held=(0.0, 0.0), sending=None):
        self.asked.append((action, pairs))
        how = self.how.pop(0) if self.how else "done"
        if how == "stopped":
            return Answer("refused", text="Nothing was sent")
        sending({"action": action, "pairs": pairs, "up": self.up, "down": self.down})
        sending({"action": action, "pairs": pairs, "id": "tx-1", "until": START + 700})
        if how == "done":
            self.move(action, pairs)
            return Answer("filled", 1.0, pairs, "tx-1")
        if how == "refused":
            return Answer("refused", order="tx-1", text="The transaction failed")
        if how == "late":
            self.late = (action, pairs)
        if how == "raises":
            raise OSError("cut")
        return Answer("unknown", order="tx-1", text="Not confirmed yet")

    async def look_pairs(self, pending, market):
        self.looks += 1
        if self.blind:
            raise OSError("no network")
        if self.late and self.looks > 2:
            self.move(*self.late)
            self.late = None
        action, pairs = pending["action"], pending["pairs"]
        sign = 1 if action == "split" else -1
        done = sign * (self.up - pending["up"]) >= pairs - 0.001
        return Answer("filled" if done else "unknown", 1.0, pairs)

    async def send(self, order, market, book):
        self.sent.append((order.action, order.side, order.dollars or order.shares))
        await asyncio.sleep(0)
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    async def trades(self, market):
        return self.account

    async def shares(self, market, side):
        return self.up if side == "up" else self.down


class Game:
    def __init__(self, folder, steps, how=(), limits=LIMITS, cash=100.0):
        self.now = START + 100.0
        self.exchange = Exchange(*how)
        self.ledger = Ledger(folder / "ledger.json", limits, lambda: self.now)
        self.events = []
        self.trader = RealTrader(
            Scripted(*steps), cash, self.exchange, self.ledger,
            self.events.append, lambda: self.now, search=0,
        )  # fmt: skip

    def tick(self, left=100.0):
        self.now = START + 300 - left
        m = moment(left, book(0.79, 0.80), PRICES)
        self.trader.tick(m)
        return m.market

    async def rest(self):
        for _ in range(40):
            await asyncio.sleep(0)

    def texts(self):
        return [e.get("text", "") for e in self.events]

    def hand(self, market):
        return self.trader.hands[market.slug]

    def again(self, folder, steps=()):
        """The program starts again: what it knew is only in the files."""
        ledger = Ledger(folder / "ledger.json", self.ledger.limits, lambda: self.now)
        trader = RealTrader(
            Scripted(*steps), 100.0, self.exchange, ledger, self.events.append,
            lambda: self.now, search=0,
        )  # fmt: skip
        self.ledger, self.trader = ledger, trader
        return trader


def play(job):
    asyncio.run(job())


def split(pairs):
    return lambda view: view.split(pairs)


def merge(pairs=None):
    return lambda view: view.merge(pairs)


def test_a_splitting_strategy_asks_for_the_keys_before_the_start(tmp_path):
    assert Game(tmp_path, []).exchange.ready == 1


def test_a_split_counts_like_a_purchase_and_a_merge_gives_it_back(tmp_path):
    async def job():
        game = Game(tmp_path, [split(10), merge()])
        market = game.tick()
        await game.rest()
        assert game.hand(market).shares == {"up": 10, "down": 10}
        assert (game.trader.cash, game.ledger.spent, game.ledger.at_risk) == (90, 10, 10)
        assert "pending" not in game.ledger.markets[market.slug]
        game.tick(99)
        await game.rest()
        assert game.hand(market).shares == {"up": 0, "down": 0}
        assert (game.trader.cash, game.ledger.spent, game.ledger.at_risk) == (100, 10, 0)
        market.winner = "up"
        game.trader.settle(market, game.now)
        assert game.ledger.gain == 0 and game.ledger.markets == {}

    play(job)


def test_a_split_never_passes_the_limits(tmp_path):
    async def job():
        limits = Limits(order=8, market=12, day=60, loss=45)
        game = Game(tmp_path, [split(500), split(5), split(4)], limits=limits)
        game.tick()
        await game.rest()
        assert game.exchange.asked == [("split", 8)]  # one order, at most
        game.tick(99)
        await game.rest()
        assert len(game.exchange.asked) == 1
        assert any("per market" in text for text in game.texts())
        game.tick(98)
        await game.rest()
        assert game.exchange.asked[-1] == ("split", 4)

    play(job)


@pytest.mark.parametrize(
    "limits, cash, text",
    [
        (Limits(order=20, market=30, day=60, loss=8), 100.0, "lost today"),
        (LIMITS, 6.0, "Not enough money"),
    ],
)
def test_a_split_that_could_not_be_paid_or_lost_is_not_sent(tmp_path, limits, cash, text):
    async def job():
        game = Game(tmp_path, [split(10)], limits=limits, cash=cash)
        game.tick()
        await game.rest()
        assert game.exchange.asked == [] and game.ledger.spent == 0
        assert any(text in said for said in game.texts())

    play(job)


@pytest.mark.parametrize("how", ["refused", "stopped"])
def test_a_refused_split_gives_the_reservation_back(tmp_path, how):
    async def job():
        game = Game(tmp_path, [split(10)], [how])
        market = game.tick()
        await game.rest()
        assert (game.ledger.spent, game.ledger.at_risk, game.trader.cash) == (0, 0, 100)
        assert not game.hand(market).played
        assert "pending" not in game.ledger.markets[market.slug]

    play(job)


@pytest.mark.parametrize("how", ["late", "raises"])
def test_a_split_without_an_answer_is_looked_up_and_never_sent_again(tmp_path, how):
    async def job():
        game = Game(tmp_path, [split(10), split(10)], [how])
        if how == "raises":
            game.exchange.up = game.exchange.down = 0.0
        market = game.tick()
        await asyncio.sleep(0)
        game.tick(99)  # the market is busy: the strategy is not asked
        for _ in range(3):
            await game.rest()
        if how == "raises":
            game.exchange.move("split", 10)  # it did pass
            await game.rest()
        assert game.hand(market).shares == {"up": 10, "down": 10}
        assert game.exchange.asked == [("split", 10)]
        assert (game.trader.cash, game.ledger.spent) == (90, 10)

    play(job)


def test_a_late_merge_is_found_too(tmp_path):
    async def job():
        game = Game(tmp_path, [split(10), merge()], ["done", "late"])
        market = game.tick()
        await game.rest()
        game.tick(99)
        for _ in range(3):
            await game.rest()
        assert game.hand(market).shares == {"up": 0, "down": 0}
        assert (game.trader.cash, game.ledger.at_risk) == (100, 0)

    play(job)


def test_a_split_that_never_happened_is_given_back_once_it_cannot_happen(tmp_path):
    async def job():
        game = Game(tmp_path, [split(10)], ["silent"])
        market = game.tick()
        await game.rest()
        game.now = market.end + 31  # the signed call can still be executed
        await game.rest()
        assert game.ledger.spent == 10
        game.now = START + 700 + SEARCH_AFTER + 1
        await game.rest()
        assert (game.ledger.spent, game.ledger.at_risk, game.trader.cash) == (0, 0, 100)

    play(job)


def test_a_split_that_stays_unknown_counts_as_lost(tmp_path):
    async def job():
        game = Game(tmp_path, [split(10)], ["silent"])
        game.exchange.blind = True
        market = game.tick()
        await game.rest()
        market.winner = "up"
        game.trader.settle(market, game.now)
        assert game.ledger.at_risk > 0  # waits for the answer
        game.now = START + 700 + SEARCH_AFTER + 1
        await game.rest()
        assert game.ledger.lost == 10 and game.trader.cash == 90
        assert any("Check your account" in text for text in game.texts())

    play(job)


def test_a_merge_that_stays_unknown_loses_the_pairs(tmp_path):
    async def job():
        game = Game(tmp_path, [split(10), merge()], ["done", "silent"])
        market = game.tick()
        await game.rest()
        game.exchange.blind = True
        game.tick(99)
        await game.rest()
        game.now = START + 700 + SEARCH_AFTER + 1
        await game.rest()
        assert game.hand(market).shares == {"up": 0, "down": 0}
        assert (game.trader.cash, game.ledger.at_risk) == (90, 10)

    play(job)


def test_several_orders_leave_one_after_the_other_and_each_counts(tmp_path):
    async def job():
        def both(view):
            return [view.buy_shares("up", 0.85, 10), view.buy_shares("down", 0.25, 10)]

        game = Game(tmp_path, [both, split(30)])
        game.exchange.answers = [Answer("filled", 0.8, 10, "a"), Answer("filled", 0.2, 10, "b")]
        market = game.tick()
        assert game.ledger.spent == pytest.approx(8.5 + 2.5)  # both counted at once
        await asyncio.sleep(0)
        assert game.exchange.sent == [("buy", "up", 8.5)]
        assert game.ledger.at_risk == pytest.approx(11 * HIGHEST_FEE)
        await game.rest()
        assert game.exchange.sent[1] == ("buy", "down", 2.5)
        assert game.hand(market).shares == {"up": 10, "down": 10}
        assert game.ledger.spent == pytest.approx(10)
        assert game.ledger.at_risk == pytest.approx(10 + game.trader.fees)

    play(job)


def test_the_risk_of_an_order_that_waits_its_turn_is_kept(tmp_path):
    async def job():
        game = Game(tmp_path, [lambda v: [v.buy("up", 0.9, 5), v.buy("up", 0.9, 5)]])
        game.exchange.answers = [Answer("filled", 0.8, 6.25, "a"), Answer("filled", 0.8, 6.25, "b")]
        game.tick()
        for _ in range(2):
            await asyncio.sleep(0)
        first = game.ledger.markets[f"btc-updown-5m-{START}"]
        assert first["risk"] >= 5 + 5  # the answered one and the one still to send

    play(job)


def test_two_orders_cannot_spend_the_same_money(tmp_path):
    async def job():
        game = Game(tmp_path, [lambda v: [v.split(8), v.split(8)]], cash=10.0)
        game.tick()
        await game.rest()
        assert game.exchange.asked == [("split", 8)]

    play(job)


def test_an_order_without_an_answer_holds_the_next_ones(tmp_path):
    async def job():
        game = Game(tmp_path, [lambda v: [v.buy("up", 0.9, 5), v.split(10)]])
        game.exchange.answers = [OSError("timeout")]
        market = game.tick()
        await game.rest()
        assert game.exchange.asked == []
        game.exchange.account = [Row("one", "up", "buy", 0.8, 6.25, START + 200)]
        await game.rest()
        assert game.exchange.asked == [("split", 10)]
        assert game.hand(market).shares == {"up": 16.25, "down": 10}

    play(job)


def test_a_waiting_order_is_dropped_when_the_market_is_over(tmp_path):
    async def job():
        game = Game(tmp_path, [lambda v: [v.buy("up", 0.9, 5), v.split(10)]])
        game.exchange.answers = [OSError("timeout")]
        market = game.tick()
        await game.rest()
        game.now = market.end + 31
        await game.rest()
        assert game.exchange.asked == []
        assert game.ledger.spent == 0 and game.ledger.at_risk == 0
        assert "The market is over" in game.texts()

    play(job)


def test_another_order_of_the_account_is_not_taken_for_ours(tmp_path):
    async def job():
        game = Game(tmp_path, [lambda v: v.buy("up", 0.9, 5)])
        game.exchange.answers = [OSError("timeout")]
        game.exchange.account = [Row("x", "down", "buy", 0.2, 5, START + 200)]
        market = game.tick()
        await game.rest()
        assert game.hand(market).shares == {"up": 0, "down": 0}

    play(job)


def test_a_restart_takes_back_the_pairs(tmp_path):
    async def job():
        game = Game(tmp_path, [split(10), merge(4)])
        market = game.tick()
        await game.rest()
        game.tick(99)
        await game.rest()
        trader = game.again(tmp_path)
        saved = trader.ledger.markets[market.slug]
        sale = Row("s", "up", "sell", 0.9, 2.0, game.now)
        trader.restore(market, [sale], saved["pairs"])
        hand = trader.hands[market.slug]
        assert hand.shares == {"up": 4, "down": 6}
        assert hand.pairs == 10 and hand.played
        assert hand.money == pytest.approx(-10 + 4 + 1.8, abs=0.05)

    play(job)


def test_a_split_cut_by_a_restart_is_looked_up_not_sent_again(tmp_path):
    async def job():
        game = Game(tmp_path, [split(10)], ["silent"])
        game.exchange.blind = True
        market = game.tick()
        await asyncio.sleep(0)
        for task in game.trader.asking.values():
            task.cancel()  # the program stops here
        await game.rest()
        game.exchange.blind = False
        game.exchange.move("split", 10)  # and the split arrives
        trader = game.again(tmp_path, [split(10)])
        saved = trader.ledger.markets[market.slug]
        assert saved["pending"]["id"] == "tx-1" and saved["spent"] == 10
        trader.resume(market, saved["pending"])
        game.tick(98)  # busy: the strategy is not asked
        await game.rest()
        assert game.exchange.asked == [("split", 10)]
        assert trader.hands[market.slug].shares == {"up": 10, "down": 10}
        assert "pending" not in trader.ledger.markets[market.slug]
        assert trader.ledger.spent == 10 and trader.ledger.at_risk == 10

    play(job)


def test_on_paper_a_split_takes_its_time_and_gives_both_sides():
    async def job():
        exchange = Rehearsal(100, delay=0, chain=0.02)
        market = moment(100, book(0.79, 0.80), PRICES).market
        exchange.need_pairs()
        before = asyncio.get_running_loop().time()
        answer = await exchange.send_pairs("split", market, 10)
        assert asyncio.get_running_loop().time() - before >= 0.015
        assert (answer.state, answer.shares) == ("filled", 10)
        await exchange.send(Order("up", "sell", 0.01, shares=4), market, lambda: book(0.79, 0.8))
        assert await exchange.balances(market) == (6, 10)
        merged = await exchange.send_pairs("merge", market, 10)
        assert (merged.state, merged.shares) == ("filled", 6)
        assert (await exchange.send_pairs("merge", market, 1)).state == "refused"

    play(job)


def test_the_delay_on_paper_is_the_one_of_the_chain():
    from updown import rules

    assert Rehearsal(1)._chain == rules.CHAIN_DELAY


STRATEGIES = """
from updown.engine import Order
from updown.strategies.base import Strategy


def both(context):
    return context.split(5)


def helper(view):
    return view.merge()


class Words(Strategy):
    id = "words"

    def decide(self, view):
        return "a b".split()


class Splits(Strategy):
    id = "splits"

    def decide(self, v):
        return v.split(5)


class ThroughAHelper(Strategy):
    id = "through-a-helper"

    def decide(self, view):
        return helper(view)


class ByHand(Strategy):
    id = "by-hand"

    def decide(self, view):
        return Order("both", "merge", 1.0, shares=1)


class Child(Splits):
    id = "child"


class SaysNo(Splits):
    id = "says-no"
    makes_pairs = False
"""


def test_the_strategies_that_make_pairs_are_recognised(tmp_path):
    (tmp_path / "mine.py").write_text(STRATEGIES, encoding="utf-8")
    known = load(tmp_path)
    found = {name for name, cls in known.items() if makes_pairs(cls())}
    mine = {"splits", "through-a-helper", "by-hand", "child", "sell-pairs"}
    assert found == mine


def test_a_market_is_never_closed_while_its_answer_was_not_heard(tmp_path):
    async def job():
        game = Game(tmp_path, [split(10)], ["silent"])
        game.exchange.blind = True
        market = game.tick()
        await game.rest()
        market.winner = "up"
        game.trader.settle(market, game.now)
        for task in game.trader.asking.values():
            task.cancel()  # the program stops
        await game.rest()
        assert game.ledger.markets[market.slug]["pending"]["id"] == "tx-1"
        assert game.ledger.gain == 0

    play(job)
