"""The strategies that estimate the final average before the book does."""

from helpers import START, book, moment, prices

from updown.engine import Hand, View
from updown.strategies import make

END = START + 300


def look(strategy, m, hand=None, cash=1000.0):
    return strategy.decide(View(m, hand if hand is not None else Hand(m.market), cash, cash))


def ahead(left, price=100.05):
    """Prices of a coin above the price to beat until `left` seconds before the end."""
    return prices(START - 900, END - left - 1, price=price)


def test_countdown_fires_only_at_its_seconds_and_once_each():
    s, p = make("countdown"), ahead(10)
    m = moment(10.5, book(0.70, 0.71), p)
    hand = Hand(m.market)
    order = look(s, m, hand)
    assert (order.side, order.action, order.shares, order.limit) == ("up", "buy", 100, 0.72)
    assert look(s, moment(10.2, book(0.70, 0.71), p), hand) is None
    assert look(s, moment(9.5, book(0.70, 0.71), p), hand) is None
    assert look(s, moment(8.5, book(0.70, 0.71), p), hand).side == "up"
    assert look(make("countdown"), moment(50.5, book(0.70, 0.71), ahead(50))) is None


def test_countdown_can_buy_the_other_side_and_ask_for_a_calm_market():
    m = moment(10.5, book(0.70, 0.71), ahead(10))
    assert look(make("countdown,against=1,lowest=0"), m).side == "down"
    assert look(make("countdown,calm=0.5"), m) is None  # not an hour of history yet


def test_countdown_leaves_when_the_lead_turns():
    s, m = make("countdown,leave=2"), moment(10.5, book(0.70, 0.71), ahead(10))
    hand = Hand(m.market)
    assert look(s, m, hand).side == "up"
    hand.shares["up"], hand.entries = 100, 1
    low = ahead(9, price=99.9)
    assert look(s, moment(9.5, book(0.20, 0.21), low), hand) is None
    order = look(s, moment(8.4, book(0.20, 0.21), low), hand)
    assert (order.side, order.action, order.shares) == ("up", "sell", 100)


def test_countdown_shots_can_change_their_pace():
    s = make("countdown,first=42,turn=30,then_every=8,every=6,last=14")
    assert sorted(s.shots, reverse=True) == [42, 36, 30, 22, 14]


def test_slow_book_buys_once_what_the_average_already_says():
    s, p = make("slow-book"), ahead(30)
    m = moment(30, book(0.60, 0.61), p)
    hand = Hand(m.market)
    order = look(s, m, hand)
    assert (order.side, order.shares) == ("up", 100)
    assert look(s, moment(29, book(0.60, 0.61), p), hand) is None
    assert look(make("slow-book"), moment(30, book(0.92, 0.93), p)) is None


def test_slow_book_turns_around_when_the_average_does():
    s, m = make("slow-book:Turns around"), moment(30, book(0.60, 0.61), ahead(30))
    hand = Hand(m.market)
    assert look(s, m, hand).side == "up"
    hand.shares["up"], hand.paid["up"], hand.entries = 100, 61, 1
    low = prices(START - 900, END - 29, price=99.9)
    assert not look(s, moment(28.9, book(0.30, 0.31), low), hand)
    sold, bought = look(s, moment(27.8, book(0.30, 0.31), low), hand)
    assert (sold.action, sold.side) == ("sell", "up")
    assert (bought.action, bought.side) == ("buy", "down")


def test_almost_certain_buys_the_winner_under_one_dollar():
    p = ahead(10)
    order = look(make("almost-certain"), moment(10, book(0.96, 0.97), p))
    assert (order.side, order.shares) == ("up", 100)
    assert look(make("almost-certain"), moment(10, book(0.998, 0.999), p)) is None
    assert look(make("almost-certain"), moment(10, book(0.60, 0.61), p)) is None
    dead = make("almost-certain:Sell the dead side")
    assert look(dead, moment(10, book(0.60, 0.61), p)).side == "up"


def test_almost_certain_waits_for_the_average_and_the_oracle():
    early = make("almost-certain,begin=140")
    assert look(early, moment(100, book(0.96, 0.97), ahead(100, price=101))) is None
    quiet = ahead(16)  # the oracle said nothing for the last six seconds
    assert look(make("almost-certain,silence=4"), moment(10, book(0.96, 0.97), quiet)) is None


def test_almost_certain_does_not_catch_a_falling_price():
    s, p = make("almost-certain:Deep and guarded"), ahead(10)
    m = moment(20, book(0.95, 0.96), p)
    hand = Hand(m.market)
    assert look(s, m, hand) is None
    assert look(s, moment(10, book(0.40, 0.41), p), hand) is None


def test_reversal_buys_the_cheap_side_when_a_big_lead_shrinks():
    s = make("reversal")
    m = moment(210, book(0.89, 0.90), ahead(210, price=100.15))
    hand = Hand(m.market)
    assert look(s, m, hand) is None
    order = look(s, moment(200, book(0.89, 0.90), ahead(200, price=100.12)), hand)
    assert (order.side, order.shares) == ("down", 600)


def test_careful_buyer_wants_history_and_a_quiet_loser():
    s, p = make("careful-buyer"), ahead(30)
    hand = None
    for left in (40, 38, 36):
        m = moment(left, book(0.70, 0.71), p)
        hand = hand or Hand(m.market)
        assert look(s, m, hand) is None
    order = look(s, moment(34, book(0.70, 0.71), p), hand)
    assert (order.side, order.action) == ("up", "buy")
    assert 1 <= order.shares <= 40
    s, hand = make("careful-buyer"), Hand(m.market)
    assert look(s, moment(40, book(0.70, 0.71), p), hand) is None
    assert look(s, moment(34, book(0.60, 0.61), p), hand) is None  # the loser went up


def test_step_by_step_buys_cheap_then_gives_up():
    s, m = make("step-by-step"), moment(200, book(0.50, 0.51), ahead(200, price=100.2))
    hand = Hand(m.market)
    [order] = look(s, m, hand)
    assert (order.side, order.action) == ("up", "buy")
    hand.shares["up"], hand.paid["up"], hand.entries = 90, 46, 1
    low = prices(START - 900, END - 151, price=99.5)
    assert not look(s, moment(150, book(0.02, 0.03), low), hand)
    [sale] = look(s, moment(149, book(0.02, 0.03), low), hand)
    assert (sale.side, sale.action, sale.shares) == ("up", "sell", 90)


def test_steady_favorite_can_forbid_changes_of_lead():
    s = make("steady-favorite,z_low=0,z_high=8,changes=0,same_side=0")
    above, below = ahead(100, price=100.015), ahead(100, price=99.9)
    hand = Hand(moment(150, book(0.94, 0.95), above).market)
    assert look(s, moment(150, book(0.94, 0.95), below), hand) is None
    for left in range(149, 100, -1):
        assert look(s, moment(left, book(0.94, 0.95), above), hand) is None


def test_opening_can_buy_more_when_the_move_speeds_up():
    p = prices(START - 900, START - 6)
    for second in range(START - 120, START - 5):
        rise = 0 if second < START - 36 else 0.03
        p.add_binance(second + 0.5, 100.0 + rise)
    m = moment(305, book(0.50, 0.51), p)
    plain = look(make("opening"), m)
    faster = look(make("opening,speed_size=2"), m)
    assert faster.dollars == 2 * plain.dollars


def test_fair_price_learns_to_trust_itself_less_when_it_keeps_losing():
    s, p = make("fair-price,learn=1,leave=0,caution=1"), ahead(20, price=100.008)
    for _ in range(40):
        m = moment(20, book(0.69, 0.70), p)
        assert look(s, m, Hand(m.market)).side == "up"
        m.market.winner = "down"
        s.finished(m.market)
    assert look(s, moment(20, book(0.69, 0.70), p)) is None


def test_fair_price_can_wait_for_the_book_to_doubt_a_sure_side():
    s, m = make("fair-price:Storm"), moment(20, book(0.69, 0.70), ahead(20))
    order = look(s, m)
    assert (order.side, order.limit) == ("up", 0.73)
    assert look(make("fair-price:Storm"), moment(20, book(0.92, 0.93), ahead(20))) is None
    falling = ahead(20)
    falling.oracle[END - 25], falling.oracle[END - 21] = 100.06, 100.02
    s = make("fair-price:Storm,oracle_move=5")
    assert look(s, moment(20, book(0.69, 0.70), falling)) is None


def test_fair_price_can_size_by_the_edge():
    m = moment(20, book(0.69, 0.70), ahead(20, price=100.008))
    full = look(make("fair-price,caution=1,edge=0.02"), m)
    small = look(make("fair-price,caution=1,edge=0.02,kelly=0.02"), m)
    assert small.dollars < full.dollars
