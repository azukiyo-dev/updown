"""The strategies that hold Up and Down at the same time."""

import pytest
from helpers import START, book, moment, prices

from updown import rules
from updown.engine import Hand, Trader, View
from updown.fair import Prices
from updown.strategies import make

END = START + 300


def play(strategy, *steps, trader=None, coin=None, size=1000):
    """Each step is (seconds left, bid of Up, ask of Up). An order leaves at one step and
    is executed at the next one."""
    trader = trader or Trader(strategy)
    coin = coin or prices(START - 900, END)
    for left, bid, ask in steps:
        trader.tick(moment(left, book(bid, ask, size), coin))
    return trader, trader.hands[f"btc-updown-5m-{START}"]


def holding(left, up=0.0, down=0.0, bid=0.20, ask=0.21):
    """What a strategy asks when it already holds these shares."""
    m = moment(left, book(bid, ask), prices(START - 900, END))
    hand = Hand(m.market)
    hand.shares.update(up=up, down=down)
    hand.paid.update(up=up * 0.4, down=down * 0.4)
    hand.entries = 1
    return View(m, hand, 1000.0, 1000.0)


def as_list(orders):
    return [] if orders is None else orders if isinstance(orders, list) else [orders]


def told(strategy, view):
    return [(o.action, o.side, round(o.shares, 2)) for o in as_list(strategy.decide(view))]


def dollars_per_pair(hand):
    return hand.average("up") + hand.average("down")


class Coin:
    """Prices that arrive one second at a time, then a look at the market."""

    def __init__(self, strategy, price):
        self.trader, self.prices, self.price = Trader(strategy), Prices(), price
        self.second = START - 30

    def look(self, after, bid=0.49, ask=0.50):
        """`after` is in seconds since the start."""
        while self.second <= START + after:
            self.prices.add_oracle(self.second, self.price(self.second - START))
            self.prices.add_binance(self.second, self.price(self.second - START))
            self.second += 1
        self.trader.tick(moment(300 - after, book(bid, ask), self.prices))
        return self.trader.hands[f"btc-updown-5m-{START}"]


# Both sides on the dips


def test_dips_buys_each_side_when_it_is_cheap_at_different_moments():
    s = make("dips,shake=0")
    _, hand = play(s, (290, 0.41, 0.42), (289, 0.41, 0.42), (287, 0.57, 0.58), (286, 0.57, 0.58))
    assert hand.shares == pytest.approx({"up": 10, "down": 10})
    assert dollars_per_pair(hand) < 1


def test_dips_leaves_a_quiet_market_alone():
    quiet = [(left, 0.41, 0.42) for left in range(290, 270, -1)]
    _, hand = play(make("dips"), *quiet)
    assert hand.entries == 0
    moving = [
        (left, 0.41, 0.42) if left % 2 else (left, 0.29, 0.30) for left in range(290, 270, -1)
    ]
    _, hand = play(make("dips"), *moving)
    assert hand.shares["up"] > 0


def test_dips_waits_between_orders_and_stops_at_its_target():
    steps = [(left, 0.41, 0.42) for left in range(290, 270, -1)]
    _, hand = play(make("dips,shake=0,target=25"), *steps)
    assert hand.shares == pytest.approx({"up": 25, "down": 0})
    assert hand.entries == 3


def test_dips_buys_more_on_a_deeper_dip():
    _, hand = play(make("dips:More on deep dips,shake=0"), (290, 0.21, 0.22), (289, 0.21, 0.22))
    assert hand.shares["up"] == pytest.approx(10 * (1 + 2 * (0.44 - 0.22) / 0.44))


def test_dips_sells_what_is_left_alone_near_the_end():
    s = make("dips,shake=0,price=0.05")
    assert told(s, holding(121, up=40)) == []
    assert told(s, holding(120, up=40)) == [("sell", "up", 40)]
    assert told(make("dips,price=0.05"), holding(100, up=40, down=15)) == [("sell", "up", 25)]
    assert told(make("dips,price=0.05"), holding(100, up=30, down=20)) == []


def test_the_stop_can_leave_in_steps():
    s = make("dips:Stop in steps,price=0.05")
    view = holding(150, up=40)
    assert told(s, view) == [("sell", "up", 12)]
    view.hand.shares["up"] = 28
    later = View(moment(120, view.book, view.prices), view.hand, 1000, 1000)
    assert told(s, later) == [("sell", "up", 11.2)]
    assert told(s, later) == []  # each step is used once


# Cheap pairs


def test_cheap_pairs_buys_the_second_side_only_under_the_limit():
    s = make("cheap-pairs")
    trader, hand = play(
        s, (290, 0.41, 0.42), (289, 0.41, 0.42), (280, 0.55, 0.56), (279, 0.55, 0.56)
    )
    assert hand.shares["down"] == 0  # 0.45 on top of 0.44 paid is above 0.86
    _, hand = play(s, (270, 0.60, 0.61), (269, 0.60, 0.61), trader=trader)
    assert hand.shares["down"] > 0
    assert dollars_per_pair(hand) < 1


def test_cheap_pairs_only_adds_to_the_side_it_has_less_of():
    steps = [(left, 0.29, 0.30) for left in range(290, 270, -1)]
    _, hand = play(make("cheap-pairs"), *steps)
    assert hand.entries == 1 and hand.shares["down"] == 0


def test_cheap_pairs_stops_at_its_money_limit_and_before_the_end():
    s = make("cheap-pairs")
    assert told(s, holding(200, up=20, bid=0.70, ask=0.71))[0][:2] == ("buy", "down")
    late = told(s, holding(59, up=20, down=10, bid=0.70, ask=0.71))
    assert all(action != "buy" for action, _, _ in late)
    assert told(s, holding(200, up=130, bid=0.70, ask=0.71)) == []  # $52 are already in


def test_the_steady_preset_buys_both_sides_whatever_they_cost():
    steps = [(left, 0.49, 0.50) for left in range(290, 276, -1)]
    _, hand = play(make("cheap-pairs:Steady on both sides"), *steps)
    assert hand.shares == pytest.approx({"up": 200, "down": 200})
    assert told(make("cheap-pairs:Steady on both sides"), holding(10, up=100)) == []


# Hedge after a crash


def test_a_crash_is_bought_and_hedged_with_as_many_shares():
    s = make("crash-hedge")
    trader, hand = play(
        s, (290, 0.59, 0.60), (289, 0.59, 0.60), (287, 0.29, 0.30), (286, 0.29, 0.30)
    )
    bought = hand.shares["up"]
    assert bought == pytest.approx(20 * (1 + 20 * 0.30))
    assert hand.shares["down"] == 0
    _, hand = play(s, (250, 0.43, 0.44), (249, 0.43, 0.44), trader=trader)
    assert hand.shares == pytest.approx({"up": bought, "down": bought})
    assert dollars_per_pair(hand) < 1


def test_a_slow_fall_or_a_late_one_is_not_a_crash():
    slow = [(290 - i, round(0.59 - i / 100, 2), round(0.60 - i / 100, 2)) for i in range(40)]
    s = make("crash-hedge")
    assert play(s, *slow)[1].entries == 0
    late = (150, 0.59, 0.60), (149, 0.59, 0.60), (147, 0.29, 0.30), (146, 0.29, 0.30)
    assert play(make("crash-hedge"), *late)[1].entries == 0


def test_the_crash_order_is_never_above_its_cap():
    s = make("crash-hedge")
    _, hand = play(s, (290, 0.90, 0.91), (289, 0.90, 0.91), (287, 0.39, 0.40), (286, 0.39, 0.40))
    assert hand.shares["up"] == pytest.approx(200)


# Hedge after a jump


def jumped(after):
    """The coin rises 12 basis points 7 seconds after the start."""
    return 100.12 if after >= 7 else 100.0


def test_a_jump_is_bought_at_once():
    coin = Coin(make("jump-hedge"), jumped)
    assert coin.look(5).entries == 0
    coin.look(8)
    hand = coin.look(9)
    assert hand.shares == pytest.approx({"up": 150, "down": 0})


def test_a_jump_is_hedged_when_the_other_side_gets_cheap():
    coin = Coin(make("jump-hedge"), jumped)
    coin.look(8)
    coin.look(9)
    coin.look(20, 0.62, 0.63)
    hand = coin.look(21, 0.62, 0.63)
    assert hand.shares == pytest.approx({"up": 150, "down": 150})
    assert dollars_per_pair(hand) < 1


def test_a_jump_is_hedged_when_the_other_side_bounces():
    coin = Coin(make("jump-hedge"), jumped)
    coin.look(8)
    coin.look(9)
    assert coin.look(12, 0.55, 0.56).shares["down"] == 0  # 0.45: still falling
    coin.look(15, 0.53, 0.54)
    hand = coin.look(16, 0.53, 0.54)
    assert hand.shares == pytest.approx({"up": 150, "down": 150})


def test_a_jump_without_a_hedge_is_sold_after_a_while():
    coin = Coin(make("jump-hedge"), jumped)
    coin.look(8)
    coin.look(9)
    assert coin.look(30).sales == 0
    coin.look(40)
    hand = coin.look(41)
    assert hand.side is None and hand.sales == 1


# Sell both sides


def test_pairs_are_made_at_the_opening_and_each_side_is_sold_when_it_is_high():
    s = make("sell-pairs")
    trader, hand = play(s, (299, 0.49, 0.50))
    assert hand.pairs == 0
    _, hand = play(s, (294, 0.49, 0.50), trader=trader)
    assert hand.shares == {"up": 400, "down": 400}
    play(s, (270, 0.60, 0.61), (269, 0.60, 0.61), trader=trader)
    assert hand.shares == pytest.approx({"up": 300, "down": 400})
    play(s, (260, 0.54, 0.55), (259, 0.50, 0.55), trader=trader)
    assert hand.shares == pytest.approx({"up": 300, "down": 300})
    sold = 100 * (0.60 + 0.45) - rules.fee(0.60, 100) - rules.fee(0.45, 100)
    assert sold > 100
    play(s, (10, 0.50, 0.51), (4, 0.50, 0.51), trader=trader)
    assert hand.shares == {"up": 0, "down": 0}
    assert trader.cash == pytest.approx(1000 - 100 + sold)


def test_the_second_side_is_never_sold_for_too_little():
    s = make("sell-pairs")
    steps = [(299, 0.49, 0.50), (294, 0.49, 0.50), (270, 0.60, 0.61), (269, 0.60, 0.61)]
    low = [(left, 0.58, 0.59) for left in range(268, 250, -1)]  # Down is bid 0.41
    trader, hand = play(s, *steps, *low, (10, 0.58, 0.59), (4, 0.58, 0.59))
    assert hand.sales == 1
    assert hand.shares == pytest.approx({"up": 0, "down": 100})  # left alone until the end
    assert trader.cash == pytest.approx(600 + 100 * (0.60 - rules.fee(0.60)) + 300)


def test_a_lost_side_can_be_given_up():
    s = make("sell-pairs:Give up lost sides")
    steps = [(299, 0.49, 0.50), (294, 0.49, 0.50), (270, 0.92, 0.93), (269, 0.92, 0.93)]
    _, hand = play(s, *steps, (268, 0.92, 0.93))
    assert hand.shares == pytest.approx({"up": 300, "down": 300})


def test_nothing_is_split_in_a_market_joined_at_its_end():
    assert told(make("sell-pairs"), holding(12)) == []


# Both sides with the coin


def turning(after):
    """Up for two minutes, then down."""
    return 100 + (after if after < 120 else 240 - after) * 0.001


def follow(coin, until=299):
    for after in range(1, until):
        hand = coin.look(after)
    return hand


def test_it_buys_the_direction_of_the_coin_on_a_schedule():
    coin = Coin(make("both-following"), turning)
    early = follow(coin, 100)
    assert early.entries == 5 and early.shares["down"] == 0  # one order every 20 seconds
    for after in range(100, 299):
        hand = coin.look(after)
    assert hand.both and hand.entries == 14  # none in the last 30 seconds
    assert hand.spent == pytest.approx(14)


def test_calm_markets_only_skips_a_market_where_the_lead_keeps_changing():
    def shaking(after):
        return 100.01 if after // 40 % 2 else 99.99

    assert follow(Coin(make("both-following:Calm markets only"), shaking)).entries == 0
    assert follow(Coin(make("both-following"), shaking)).entries > 0


def test_calm_markets_only_stops_when_the_coin_turns():
    def late_turn(after):
        return 100 + (after if after < 220 else 440 - after) * 0.001

    hand = follow(Coin(make("both-following:Calm markets only"), late_turn))
    assert hand.entries == 4 and not hand.both
