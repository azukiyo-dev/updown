import pytest
from helpers import START

from updown import rules
from updown.market import Book, Market


def test_the_fee_is_highest_in_the_middle_and_almost_zero_at_the_ends():
    assert rules.fee(0.5, 100) == 1.75
    assert rules.fee(0.95, 100) == pytest.approx(0.3325)
    assert rules.fee(0.2, 10) == rules.fee(0.8, 10)


def test_a_market_knows_its_name_and_its_end():
    market = Market("eth", 15, START)
    assert market.slug == f"eth-updown-15m-{START}"
    assert market.end - market.start == 900
    assert rules.current_start(5, START + 299.9) == START
    assert rules.current_start(5, START + 300) == START + 300


def test_down_is_the_mirror_of_up():
    book = Book([(0.60, 10), (0.59, 20)], [(0.62, 30)])
    assert (book.bid("up"), book.ask("up")) == (0.60, 0.62)
    assert (book.bid("down"), book.ask("down")) == (0.38, 0.40)
    assert book.asks("down") == [(0.40, 10), (0.41, 20)]
    assert book.bids("down") == [(0.38, 30)]
    assert book.middle() == pytest.approx(0.61)


def test_an_empty_side_has_no_price():
    book = Book([(0.99, 5)], [])
    assert book.ask("up") is None
    assert book.bid("down") is None
    assert book.middle() is None
