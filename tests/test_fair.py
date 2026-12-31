import pytest
from helpers import START, prices

from updown.fair import LastDay, Prices, chance, fat_chance, fit_caution, soften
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


def test_fat_tails_leave_more_room_for_surprises():
    assert fat_chance(0) == 0.5
    assert fat_chance(2.015 / (5 / 3) ** 0.5) == pytest.approx(0.95, abs=1e-4)
    assert fat_chance(-2.571 / (5 / 3) ** 0.5) == pytest.approx(0.025, abs=1e-4)
    assert fat_chance(4) < chance(4)


def test_the_fair_price_tells_what_is_known_and_what_can_still_move():
    p = prices(START - 900, END - 63)
    for second in range(END - 62, END - 20):
        p.add_oracle(second, 101.0)
    fair = p.fair(Market("btc", 5, START, 100.0), END - 20, lead=0)
    assert fair.written == pytest.approx(101.0)
    assert fair.z == pytest.approx((fair.average - 100.0) / fair.spread) or abs(fair.z) == 8
    early = p.fair(Market("btc", 5, START, 100.0), END - 120, lead=0)
    assert early.written is None and early.spread > fair.spread


def test_a_floor_makes_a_small_lead_less_sure():
    fair = prices(START - 900, END, price=100.001, wave=0.0001).fair(
        Market("btc", 5, START, 100.0), END - 1
    )
    assert fair.up == 1.0
    assert 0.5 < fair.floored(1.0) < 0.9
    assert fair.floored(0) == 1.0


def test_the_noise_of_the_last_seconds():
    p = Prices()
    for i, second in enumerate(range(START, START + 40)):
        p.add_oracle(second, 100.0 + (i % 2))
    assert p.noise(START + 40.5, 30) == pytest.approx(1.0, abs=0.01)
    assert p.noise(START + 5, 30) is None
    assert Prices().noise(START, 30) is None


def test_a_silence_of_the_oracle_is_measured():
    p = Prices()
    for second in (*range(START, START + 20), START + 25, START + 26):
        p.add_oracle(second, 100.0)
    assert p.silence(START + 26.5) == 6
    assert p.silence(START + 35) == pytest.approx(9)
    assert p.silence(START + 36) == 99
    assert Prices().silence(START) == 99


def test_what_is_usual_over_the_last_day():
    usual = LastDay()
    for minute in range(59):
        usual.add(START + 60 * minute, float(minute + 1))
        usual.add(START + 60 * minute + 1, 1000.0)  # one value a minute
    assert usual.level(0.5) is None  # not an hour of history yet
    usual.add(START + 60 * 59, 60.0)
    assert (usual.level(0), usual.level(0.25), usual.level(1)) == (1.0, 16.0, 60.0)
    usual.add(START + 86400 + 1800, 5.0)
    assert usual.level(0.5) is None  # the old values are gone


def test_the_caution_that_fits_past_forecasts():
    # Forecasts at 2 usual moves that came true 7 times out of 10 were too sure.
    points = [(2.0, 1.0)] * 70 + [(2.0, 0.0)] * 30
    best = fit_caution(points, 0.5, 8)
    assert chance(2.0 / best) == pytest.approx(0.7, abs=0.005)
    assert fit_caution(points, 0.5, 2) == 2
