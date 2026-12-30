import asyncio

import pytest
from helpers import START, book, moment, prices

from updown.engine import Order
from updown.real.exchange import Answer, Rehearsal, Row
from updown.real.ledger import Ledger, Limits
from updown.real.trader import RealTrader
from updown.strategies.base import Strategy

LIMITS = Limits(order=5, market=8, day=20, loss=15)
PRICES = prices(START - 60, START + 300)


class Scripted(Strategy):
    """Sends the orders it was given, one after the other."""

    id = "scripted"
    name = "Scripted"

    def __init__(self, *orders):
        super().__init__()
        self.orders = list(orders)

    def decide(self, view):
        return self.orders.pop(0) if self.orders else None


class FakeExchange:
    def __init__(self, *answers):
        self.answers = list(answers)
        self.sent = []
        self.account = []  # our trades, as the exchange sees them
        self.held = 0.0
        self.silent = False

    async def send(self, order, market, book):
        self.sent.append(order)
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    async def trades(self, market):
        if self.silent:
            raise OSError("no network")
        return self.account

    async def shares(self, market, side):
        return self.held


def buy(dollars=4.0):
    return Order("up", "buy", 0.95, dollars=dollars)


def filled(shares=5.0, price=0.8, order="one"):
    return Answer("filled", price, shares, order)


class Game:
    def __init__(self, folder, orders, answers, limits=LIMITS, cash=100.0):
        self.now = START + 100.0
        self.exchange = FakeExchange(*answers)
        self.ledger = Ledger(folder / "ledger.json", limits, lambda: self.now)
        self.events = []
        self.trader = RealTrader(
            Scripted(*orders), cash, self.exchange, self.ledger,
            self.events.append, lambda: self.now, search=0,
        )  # fmt: skip

    def tick(self, left=100.0):
        self.now = START + 300 - left
        m = moment(left, book(0.79, 0.80), PRICES)
        self.trader.tick(m)
        return m.market

    async def rest(self):
        for _ in range(20):
            await asyncio.sleep(0)

    def kinds(self):
        return [event["kind"] for event in self.events]


def play(job):
    asyncio.run(job())


def test_a_filled_order_is_counted_with_what_was_really_paid(tmp_path):
    async def job():
        game = Game(tmp_path, [buy()], [filled(shares=2.0)])
        market = game.tick()
        await game.rest()
        assert game.trader.hands[market.slug].shares["up"] == 2
        assert game.ledger.spent == pytest.approx(1.6)
        assert game.ledger.at_risk == pytest.approx(1.6 + game.trader.fees)
        market.winner = "up"
        game.trader.settle(market, game.now)
        assert game.ledger.at_risk == 0
        assert game.ledger.gain == pytest.approx(2 - 1.6 - game.trader.fees)

    play(job)


def test_no_second_order_before_the_answer(tmp_path):
    async def job():
        game = Game(tmp_path, [buy(), buy()], [filled(), filled(order="two")])
        game.tick()
        game.tick(99)
        await game.rest()
        assert len(game.exchange.sent) == 1
        game.tick(98)
        await game.rest()
        assert len(game.exchange.sent) == 2

    play(job)


def test_an_order_is_never_above_the_limit(tmp_path):
    async def job():
        game = Game(tmp_path, [buy(50.0)], [filled()])
        game.tick()
        await game.rest()
        assert game.exchange.sent[0].dollars == 5

    play(job)


def test_the_limit_of_the_market_stops_the_purchases_and_says_it_once(tmp_path):
    async def job():
        answers = [filled(shares=6.25), filled(shares=1, order="two")]
        game = Game(tmp_path, [buy(5), buy(5), buy(5)], answers)
        for left in (100, 99, 98):
            game.tick(left)
            await game.rest()
        assert len(game.exchange.sent) == 1
        assert game.kinds().count("refused") == 1

    play(job)


def test_an_order_without_an_answer_is_found_in_the_account(tmp_path):
    async def job():
        game = Game(tmp_path, [buy(), buy()], [OSError("timeout"), filled()])
        market = game.tick()
        await game.rest()
        game.tick(99)
        await game.rest()
        assert len(game.exchange.sent) == 1  # never sent again
        assert game.ledger.spent == 4  # and still counted
        game.exchange.account = [Row("one", "up", "buy", 0.8, 5.0, START + 200)]
        await game.rest()
        assert game.trader.hands[market.slug].shares["up"] == 5
        assert game.trader.cash == pytest.approx(100 - 4 - game.trader.fees)

    play(job)


def test_an_order_that_the_account_never_saw_is_given_back(tmp_path):
    async def job():
        game = Game(tmp_path, [buy()], [Answer("unknown")])
        market = game.tick()
        await game.rest()
        game.now = market.end + 31
        await game.rest()
        assert game.ledger.spent == 0
        assert not game.trader.hands[market.slug].entries

    play(job)


def test_an_order_that_stays_unknown_counts_as_lost(tmp_path):
    async def job():
        game = Game(tmp_path, [buy()], [Answer("unknown")])
        game.exchange.silent = True
        market = game.tick()
        await game.rest()
        market.winner = "up"
        game.now = market.end + 15
        game.trader.settle(market, game.now)
        assert game.ledger.at_risk > 0  # waits for the last answer
        game.now = market.end + 31
        await game.rest()
        assert game.ledger.lost == pytest.approx(4)
        assert game.trader.cash == pytest.approx(96)

    play(job)


def test_the_loss_of_the_day_stops_the_purchases(tmp_path):
    async def job():
        limits = Limits(order=5, market=5, day=100, loss=6)
        game = Game(tmp_path, [buy(5), buy(5)], [filled(shares=6.25)], limits)
        market = game.tick()
        await game.rest()
        market.winner = "down"
        game.trader.settle(market, game.now)
        assert game.ledger.lost > 5
        game.tick(99)
        await game.rest()
        assert len(game.exchange.sent) == 1
        game.ledger.close("other", -1)
        game.trader.settle(market, game.now)
        assert "limit is reached" in game.trader.halted

    play(job)


def test_a_refused_sale_reads_what_the_wallet_really_holds(tmp_path):
    async def job():
        sale = Order("up", "sell", 0.01, shares=5.0)
        game = Game(tmp_path, [buy(), sale], [filled(), Answer("refused", text="balance")])
        game.exchange.held = 4.876
        market = game.tick()
        await game.rest()
        game.tick(99)
        await game.rest()
        assert game.trader.hands[market.slug].shares["up"] == 4.87

    play(job)


def test_a_restart_takes_back_what_the_account_holds(tmp_path):
    async def job():
        game = Game(tmp_path, [], [])
        market = moment(100, book(0.79, 0.80), PRICES).market
        rows = [
            Row("one", "up", "buy", 0.8, 4.0, START + 10),
            Row("one", "up", "buy", 0.8, 1.0, START + 10),
            Row("two", "up", "sell", 0.9, 2.0, START + 20),
        ]
        game.trader.restore(market, rows)
        hand = game.trader.hands[market.slug]
        assert hand.shares["up"] == 3
        assert hand.entries == 1
        assert hand.money == pytest.approx(-4 + 1.8, abs=0.1)

    play(job)


def test_a_silent_oracle_stops_the_decisions(tmp_path):
    async def job():
        game = Game(tmp_path, [buy()], [filled()])
        m = moment(100, book(0.79, 0.80), prices(START - 60, START + 100))
        game.trader.tick(m)
        await game.rest()
        assert game.exchange.sent == []

    play(job)


def test_on_paper_the_live_book_fills_the_order(tmp_path):
    async def job():
        exchange = Rehearsal(100, delay=0)
        market = moment(100, book(0.79, 0.80), PRICES).market
        answer = await exchange.send(buy(), market, lambda: book(0.79, 0.80))
        assert (answer.state, answer.price, answer.shares) == ("filled", 0.8, 5)
        assert await exchange.shares(market, "up") == 5
        late = await exchange.send(buy(), market, lambda: book(0.97, 0.98))
        assert late.state == "refused"

    play(job)
