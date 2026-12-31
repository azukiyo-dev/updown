"""Invented recordings for the search and the check: favorites at 80 and at 90 cents."""

from random import Random

from helpers import START, book

from updown.market import Market
from updown.store import Store
from updown.tape import Tape


def quick_tape(start, winner, bid, asset="btc"):
    """A market with a few books near the end, quick to play."""
    market = Market(asset, 5, start, 100.0, 100.05 if winner == "up" else 99.95, winner)
    books = [book(bid, round(bid + 0.01, 2), time=start + s + 0.5) for s in range(236, 290, 3)]
    oracle = [(start + s + 1.2, start + s, 100.01) for s in range(236, 290, 6)]
    return Tape(market, books, oracle, [(start + s + 0.1, 100.0) for s in range(236, 290, 6)], [])


def outcomes(count, seed=1, cheap=0.6, dear=0.97):
    """For each market the price of the favorite and who won. A favorite at 80 cents
    wins too rarely to be worth it, one at 90 cents wins more often than it costs."""
    random = Random(seed)
    made = []
    for number in range(count):
        bid = 0.90 if number % 2 else 0.80
        won = random.random() < (dear if bid == 0.90 else cheap)
        made.append((bid, "up" if won else "down"))
    return made


def record(path, markets, asset="btc"):
    store = Store(path)
    for number, (bid, winner) in enumerate(markets):
        store.save(quick_tape(START + 300 * number, winner, bid, asset))
    store.close()
    return path
