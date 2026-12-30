import pytest
from helpers import START, prices

from updown.fair import Prices, chance, soften
from updown.market import Market

END = START + 300


def test_the_chance_is_one_half_when_the_price_is_on_the_line():
    fair = prices(START - 900, END - 30).fair(Market("btc", 5, START, 100.0), END - 28)
    assert fair.up == pytest.approx(0.5, abs=0.05)


def test_the_same_lead_is_worth_more_near_the_end():
    market = Market("btc", 5, START, 100.0)
    chances = [
        prices(START - 900, END - left - 1, price=100.02).fair(market, END - left).up
        for left in (200, 55, 25)
    ]
    assert 0.5 < chances[0] < chances[1] < chances[2]


def test_the_result_is_certain_when_the_sixty_prices_are_known():
    p = prices(START - 900, END, price=99.99, wave=0.001)
    fair = p.fair(Market("btc", 5, START, 100.0), END - 1)
    assert (fair.up, fair.known) == (0.0, 60)
    assert fair.of("down") == 1.0


def test_an_average_equal_to_the_price_to_beat_is_up():
    p = Prices()
    for second in range(START, END):
        p.add_oracle(second, 100.0)
    assert p.fair(Market("btc", 5, START, 100.0), END - 1).up == 1.0


def test_the_known_part_of_the_average_counts():
    """The price is back on the line, but the first 40 seconds were far above it."""
    p = prices(START - 900, END - 63)
    for second in range(END - 62, END - 22):
        p.add_oracle(second, 101.0)
    p.add_oracle(END - 22, 100.0)
    fair = p.fair(Market("btc", 5, START, 100.0), END - 20, lead=0)
    assert fair.known == 41
    assert fair.average == pytest.approx((40 * 101 + 20 * 100) / 60)
    assert fair.up > 0.5


def test_binance_moves_before_the_oracle():
    market = Market("btc", 5, START, 100.0)
    p = prices(START - 900, END - 30)
    before = p.fair(market, END - 28).average
    p.add_binance(END - 28.2, 100.5)
    after = p.fair(market, END - 28)
    assert after.average > before
    assert p.fair(market, END - 28, lead=0).average < after.average


def test_without_enough_prices_there_is_no_answer():
    market = Market("btc", 5, START, 100.0)
    assert Prices().fair(market, END - 30) is None
    assert prices(END - 90, END - 30).fair(market, END - 28) is None
    assert prices(START - 900, END).fair(Market("btc", 5, START), END - 30) is None


def test_the_average_uses_the_right_sixty_seconds():
    p = Prices()
    for second in range(END - 100, END + 1):
        p.add_oracle(second, float(second - END))
    assert p.average_at(END) == pytest.approx(sum(range(-62, -2)) / 60)
    p.add_average(END, 7.0)
    assert p.average_at(END) == 7.0
    assert Prices().average_at(END) is None


def test_softening_brings_a_chance_closer_to_one_half():
    assert soften(0.97, 1.8) == pytest.approx(0.852, abs=0.002)
    assert soften(0.03, 1.8) == pytest.approx(1 - soften(0.97, 1.8))
    assert soften(0.97, 1) == 0.97
    assert chance(0) == 0.5


def test_old_prices_are_forgotten():
    p = prices(START, START + 3000)
    assert min(p.oracle) > START + 1800
    assert min(p.binance) > START + 1800
