import pytest
from helpers import START, book, moment, prices

from updown.engine import Order, PaperExchange, Trader
from updown.market import Book, Market
from updown.strategies.base import Strategy


class Script(Strategy):
    """Sends the orders of a list, one per call."""

    id = "script"

    def __init__(self, *orders):
        super().__init__()
        self.orders = list(orders)

    def decide(self, view):
        return self.orders.pop(0) if self.orders else None


def quiet():
    return prices(START, START + 200)


def test_a_purchase_climbs_the_book_and_stops_at_its_limit():
    b = Book([], [(0.50, 10), (0.52, 10), (0.60, 1000)])
    fill = PaperExchange().fill(Order("up", "buy", 0.55, dollars=100), b)
    assert fill.shares == 20
    assert fill.price == pytest.approx(0.51)
    assert fill.fee == pytest.approx(0.175 + 0.17472)
    assert PaperExchange().fill(Order("up", "buy", 0.49, dollars=100), b) is None


def test_shares_already_taken_are_not_there_the_second_time():
    exchange, b = PaperExchange(), Book([], [(0.50, 10)])
    order = Order("up", "buy", 0.50, dollars=4)
    assert exchange.fill(order, b).shares == 8
    assert exchange.fill(order, b).shares == 2
    assert exchange.fill(order, b) is None
    assert exchange.fill(order, Book([], [(0.50, 30)])).shares == 8


def test_an_order_is_executed_later_at_the_new_price():
    trader = Trader(Script(Order("up", "buy", 0.60, dollars=6)), cash=100)
    trader.tick(moment(100, book(0.49, 0.50), quiet()))
    assert trader.trades == 0
    trader.tick(moment(99.9, book(0.49, 0.50), quiet()))
    assert trader.trades == 0
    trader.tick(moment(99.5, book(0.59, 0.60), quiet()))
    assert trader.trades == 1
    assert trader.cash == pytest.approx(100 - 6 - trader.fees)


def test_an_order_is_lost_when_the_price_ran_away():
    events = []
    trader = Trader(Script(Order("up", "buy", 0.51, dollars=6)), on_event=events.append)
    trader.tick(moment(100, book(0.49, 0.50), quiet()))
    trader.tick(moment(99, book(0.59, 0.60), quiet()))
    assert [e["kind"] for e in events] == ["order", "refused"]
    assert trader.cash == 1000


def test_winning_shares_are_worth_one_dollar():
    trader = Trader(Script(Order("down", "buy", 0.50, dollars=10)), cash=100)
    first = moment(100, book(0.60, 0.61), quiet())
    trader.tick(first)
    trader.tick(moment(99, book(0.60, 0.61), quiet()))
    first.market.winner = "down"
    profit = trader.settle(first.market, first.market.end)
    assert profit == pytest.approx(25 - 10 - trader.fees)
    assert trader.profit == pytest.approx(profit)
    assert (trader.won, trader.lost) == (1, 0)
    assert trader.curve == [(first.market.end, pytest.approx(profit))]


def test_a_sale_closes_the_position():
    orders = Order("up", "buy", 0.50, dollars=10), Order("up", "sell", 0.01, shares=20)
    trader = Trader(Script(*orders), cash=100)
    market = moment(100, book(0.49, 0.50), quiet())
    for left, bid in ((100, 0.49), (99, 0.49), (98, 0.40), (97, 0.40)):
        trader.tick(moment(left, book(bid, round(bid + 0.01, 2)), quiet()))
    hand = trader.hand(market.market)
    assert hand.side is None
    assert trader.profit == pytest.approx(20 * 0.40 - 10 - trader.fees)
    market.market.winner = "up"
    trader.settle(market.market, market.market.end)
    assert (trader.won, trader.lost) == (0, 1)


def test_a_trader_never_spends_more_than_it_has():
    trader = Trader(Script(Order("up", "buy", 0.50, dollars=10)), cash=10)
    trader.tick(moment(100, book(0.49, 0.50), quiet()))
    trader.tick(moment(99, book(0.49, 0.50), quiet()))
    assert (trader.trades, trader.cash) == (0, 10)


def test_nothing_is_decided_on_an_old_book():
    trader = Trader(Script(Order("up", "buy", 0.50, dollars=10)))
    old = moment(100, book(0.49, 0.50), quiet())
    old.book.time -= 5
    trader.tick(old)
    assert trader.waiting == []


def test_a_market_without_a_trade_counts_for_nothing():
    trader = Trader(Script())
    trader.tick(moment(100, book(0.49, 0.50), quiet()))
    assert trader.settle(Market("btc", 5, START, winner="up"), START + 300) is None
    assert trader.won + trader.lost == 0
