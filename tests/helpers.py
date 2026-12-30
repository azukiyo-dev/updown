"""Small invented markets for the tests."""

from random import Random

from updown.engine import Moment
from updown.fair import Prices
from updown.market import Book, Market
from updown.tape import Tape

START = 1_800_000_000  # a round time: the start of a 5 and of a 15 minute market


def book(bid: float, ask: float, size: int = 1000, time: float = START) -> Book:
    return Book([(bid, size), (round(bid - 0.01, 2), size)], [(ask, size)], time)


def prices(first: int, last: int, price: float = 100.0, wave: float = 0.01) -> Prices:
    """A calm coin that moves by a tiny amount every second."""
    p, random = Prices(), Random(1)
    for second in range(first, last + 1):
        p.add_oracle(second, price + random.uniform(-wave, wave))
        p.add_binance(second + 0.5, price)
    return p


def moment(left: float, b: Book, p: Prices, strike: float = 100.0, minutes: int = 5) -> Moment:
    market = Market("btc", minutes, START, strike)
    now = market.end - left
    b.time = now
    return Moment(market, now, b, p)


def tape(winner: str = "up", bid: float = 0.90, start: int = START, price: float = 100.05) -> Tape:
    """Five quiet minutes: one book and one price per second."""
    market = Market("btc", 5, start, 100.0, price, winner)
    seconds = range(start, start + 300)
    return Tape(
        market,
        [book(bid, round(bid + 0.01, 2), time=s + 0.5) for s in seconds],
        [(s + 1.2, s, price + (0.01 if s % 2 else -0.01)) for s in seconds],
        [(s + 0.1, price) for s in seconds],
        [(start + 10.25, "buy", 0.91, 12.5)],
    )
