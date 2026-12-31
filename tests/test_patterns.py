"""The strategies that follow the moves of the book and the results of the last markets."""

from dataclasses import replace
from datetime import datetime, timezone

import pytest
from helpers import START, prices, tape

from updown.backtest import run
from updown.engine import Moment, Trader
from updown.market import Book, Market
from updown.strategies import BUILT_IN, make
from updown.strategies.learned import SIZE, chance_of_up
from updown.strategies.pieces import History, LeaderChanges, Streak, open_at

NEW = (
    "add-on-the-way",
    "against-the-streak",
    "buy-the-dip",
    "calm-favorite",
    "cheap-outsider",
    "coin-favorite",
    "fresh-favorite",
    "rising-favorite",
    "sell-at-the-peak",
)
# the rising favorite without its filters on time and on the markets before
FREE = ",hour_from=0,hour_to=24,calm_markets=0,long_markets=0,quarter_changes=0"


class Play:
    """One strategy playing invented markets, one quote at a time. An order is executed at
    the quote that follows the decision."""

    def __init__(self, text, coin=100.0):
        self.strategy = make(text)
        self.events = []
        self.trader = Trader(self.strategy, delay=0, on_event=self.events.append)
        self.coin = coin
        self.start = START

    def market(self, quotes, winner="up"):
        """Play (seconds left, bid of Up, ask of Up), and give what was executed."""
        market = Market("btc", 5, self.start, 100.0)
        coin = prices(self.start - 900, self.start + 300, self.coin, wave=0.0001)
        before = len(self.events)
        for left, bid, ask in quotes:
            now = market.end - left
            book = Book([(bid, 1000), (round(bid - 0.01, 3), 1000)], [(ask, 1000)], now)
            self.trader.tick(Moment(market, now, book, coin))
        done = replace(market, winner=winner)
        self.trader.settle(done, done.end)
        self.strategy.finished(done)
        self.start += 300
        return [
            (e["action"], e["side"], e["price"], round(e["price"] * e["shares"], 1))
            for e in self.events[before:]
            if e["kind"] == "fill"
        ]


def actions(fills):
    return [(action, side) for action, side, *_ in fills]


BUY_SELL_UP = [("buy", "up"), ("sell", "up")]


def test_the_new_strategies_follow_the_book():
    found = {cls.id: cls for cls in BUILT_IN}
    assert set(NEW) <= set(found)
    assert all(found[name].group == "Follow the book" for name in NEW)


@pytest.mark.parametrize("cls", BUILT_IN)
def test_every_setting_can_be_pushed_to_its_limits(cls):
    tapes = [tape("up"), tape("down", start=START + 300), tape("up", start=START + 600)]
    every = [cls(name) for name in cls.presets]
    every.append(cls(**{s.key: s.low for s in cls.settings}))
    every.append(cls(**{s.key: s.high for s in cls.settings}))
    every.append(cls(**{s.key: (s.low + s.high) / 2 for s in cls.settings}))
    assert len(run(tapes, every)) == len(every)


@pytest.mark.parametrize("cls", BUILT_IN)
def test_a_preset_can_be_written_in_a_command(cls):
    first = cls.settings[0]
    for name in cls.presets:
        assert make(f"{cls.id}:{name},{first.key}={first.high}").preset == name


def test_the_history_of_a_price():
    history = History()
    history.add(10, 0.5)
    history.add(12, None)
    history.add(20, 0.6)
    assert [history.ago(t) for t in (9, 10, 19, 25)] == [None, 0.5, 0.5, 0.6]


def test_a_small_move_is_not_a_change_of_leader():
    changes = LeaderChanges(0.10)
    for lead in (0.4, -0.05, 0.3, -0.4, 0.05, 0.2):
        changes.see(lead)
    assert changes.count == 2


def test_the_streak_of_winners():
    streak = Streak()
    for winner in ("up", "up", "down", "down", "down"):
        streak.add(winner)
    assert streak.length == -3


def test_the_open_hours_and_days():
    saturday = datetime(2026, 8, 15, 23, tzinfo=timezone.utc).timestamp()
    assert open_at(saturday, 0, 0, 24) and open_at(saturday, 2, 22, 4)
    assert not open_at(saturday, 1, 0, 24)
    assert not open_at(saturday, 0, 14, 22)


def test_favorite_can_stop_at_a_price_and_choose_its_side():
    quotes = [(50, 0.94, 0.95), (49, 0.94, 0.95)]
    assert Play("favorite").market(quotes)
    for limit in ("highest=0.92", "sides=2", "days=2", "hour_from=10"):
        assert Play(f"favorite,{limit}").market(quotes) == [], limit
    assert Play("favorite,hour_from=22,hour_to=10").market(quotes)


def test_favorite_counts_gains_and_losses_from_the_price_paid():
    buy = [(55, 0.89, 0.90), (54, 0.89, 0.90)]
    up = [(50, 0.96, 0.97), (49, 0.96, 0.97)]
    down = [(50, 0.78, 0.79), (49, 0.78, 0.79)]
    assert actions(Play("favorite,take=0.05,loss=0").market(buy + up)) == BUY_SELL_UP
    assert actions(Play("favorite,drop=0.10,loss=0").market(buy + down)) == BUY_SELL_UP
    assert actions(Play("favorite,drop=0.20,loss=0").market(buy + down)) == BUY_SELL_UP[:1]


def test_calm_favorite_waits_for_calm_markets():
    play = Play("calm-favorite,calm_markets=2,calm_changes=1,knife=0")
    quiet = [(100, 0.69, 0.70), (99, 0.69, 0.70)]
    assert play.market(quiet) == []
    assert play.market(quiet) == []
    assert actions(play.market(quiet)) == [("buy", "up")]
    wild = [(200 - i, 0.69, 0.70) if i % 2 else (200 - i, 0.29, 0.30) for i in range(6)]
    play.market(wild)
    play.market(wild)
    assert play.market(quiet) == []


@pytest.mark.parametrize(
    "rule, buys",
    [
        ("", False),
        ("easy_average=5", True),
        ("easy_average=5,calm_changes=4,wild_average=2", False),
        ("calm_changes=6,wild_average=2,wild_step=1", True),
        ("calm_changes=6,wild_average=2,wild_step=1,stricter_each=0.25", False),
        ("calm_changes=4,wild_average=2,long_markets=0", True),
        ("calm_changes=4,wild_average=2,long_markets=0,judge_short=1", False),
    ],
)
def test_the_calm_limit_can_move_with_the_markets_before(rule, buys):
    text = "calm-favorite,knife=0,calm_markets=2,long_markets=2,long_changes=0,calm_changes=2"
    play = Play(f"{text},{rule}" if rule else text)
    three_changes = [(200 - i, 0.69, 0.70) if i % 2 else (200 - i, 0.29, 0.30) for i in range(4)]
    play.market(three_changes)
    play.market(three_changes)
    assert bool(play.market([(100, 0.69, 0.70), (99, 0.69, 0.70)])) == buys


def test_calm_favorite_skips_a_side_that_falls_into_the_range():
    text = "calm-favorite,calm_markets=0"
    falling = [(130, 0.89, 0.90), (110, 0.74, 0.75), (109, 0.74, 0.75)]
    rising = [(130, 0.59, 0.60), (110, 0.69, 0.70), (109, 0.69, 0.70)]
    assert Play(text).market(falling) == []
    assert actions(Play(text).market(rising)) == [("buy", "up")]


def test_calm_favorite_can_ask_the_price_to_stand_for_a_while():
    text = "calm-favorite,calm_markets=0,knife=0,held=10"
    assert Play(text).market([(100, 0.69, 0.70), (95, 0.69, 0.70)]) == []
    assert Play(text).market([(100, 0.69, 0.70), (89, 0.69, 0.70), (88, 0.69, 0.70)])


def test_the_coin_has_to_agree():
    quotes = [(40, 0.84, 0.85), (39, 0.84, 0.85)]
    assert Play("coin-favorite", coin=100.001).market(quotes) == []
    assert actions(Play("coin-favorite", coin=120).market(quotes)) == [("buy", "up")]


def test_two_ways_to_buy_with_a_stop_for_one():
    fall = [(30, 0.55, 0.56), (29, 0.55, 0.56)]
    alone = [(50, 0.89, 0.90), (49, 0.89, 0.90)]
    with_coin = [(100, 0.84, 0.85), (99, 0.84, 0.85)]
    assert actions(Play("coin-favorite:Two ways in").market(alone + fall)) == BUY_SELL_UP
    fills = Play("coin-favorite:Two ways in", coin=120).market(with_coin + fall)
    assert actions(fills) == BUY_SELL_UP[:1]


def test_sell_at_a_high_price_or_on_the_way_back():
    buy = [(200, 0.84, 0.85), (199, 0.84, 0.85)]
    top = [(100, 0.96, 0.97), (99, 0.96, 0.97)]
    back = [(150, 0.90, 0.91), (100, 0.84, 0.85), (99, 0.84, 0.85)]
    assert actions(Play("sell-at-the-peak").market(buy + top)) == BUY_SELL_UP
    assert actions(Play("sell-at-the-peak,sell_at=0").market(buy + back)) == BUY_SELL_UP


def test_the_stop_can_move_with_time():
    text = "sell-at-the-peak,sell_at=0,back=0,drop=0.05,drop_end=0.40"
    buy = [(239, 0.84, 0.85), (238, 0.84, 0.85)]
    early = [(230, 0.75, 0.76), (229, 0.75, 0.76)]
    late = [(20, 0.60, 0.61), (19, 0.60, 0.61)]
    assert actions(Play(text).market(buy + early)) == BUY_SELL_UP
    assert actions(Play(text).market(buy + late)) == BUY_SELL_UP[:1]


def test_leave_late_or_after_a_sudden_drop():
    buy = [(200, 0.84, 0.85), (199, 0.84, 0.85)]
    low = [(25, 0.65, 0.66), (24, 0.65, 0.66)]
    drop = [(100, 0.84, 0.85), (99, 0.74, 0.75), (98, 0.74, 0.75)]
    late = "sell-at-the-peak,sell_at=0,back=0,late=30"
    assert actions(Play(late).market(buy + low)) == BUY_SELL_UP
    sudden = "sell-at-the-peak,sell_at=0,back=0,sudden=0.08"
    assert actions(Play(sudden).market(buy + drop)) == BUY_SELL_UP


def test_only_a_fresh_favorite():
    text = "fresh-favorite,calm_markets=0,knife=0"
    fresh = [(150, 0.39, 0.40), (100, 0.79, 0.80), (99, 0.79, 0.80)]
    old = [(150, 0.39, 0.40), (140, 0.79, 0.80), (100, 0.79, 0.80), (99, 0.79, 0.80)]
    never_strong = [(150, 0.60, 0.61), (100, 0.79, 0.80), (99, 0.79, 0.80)]
    assert actions(Play(text).market(fresh)) == [("buy", "up")]
    assert Play(text).market(old) == []
    assert Play(text).market(never_strong) == []


def test_buys_the_dip():
    fell = [(290, 0.69, 0.70), (200, 0.44, 0.45), (199, 0.44, 0.45)]
    flat = [(290, 0.45, 0.46), (200, 0.44, 0.45), (199, 0.44, 0.45)]
    assert actions(Play("buy-the-dip").market(fell)) == [("buy", "up")]
    assert Play("buy-the-dip").market(flat) == []
    sale = [(100, 0.94, 0.95), (80, 0.82, 0.83), (79, 0.82, 0.83)]
    assert actions(Play("buy-the-dip:Favorite on sale").market(sale)) == [("buy", "up")]
    leader = [(80, 0.74, 0.75), (50, 0.29, 0.30), (49, 0.29, 0.30)]
    assert actions(Play("buy-the-dip:Fallen leader").market(leader)) == [("buy", "up")]


def test_cheap_outsider_can_buy_again_after_its_gain():
    quotes = [
        (200, 0.59, 0.60), (199, 0.59, 0.60), (150, 0.44, 0.45), (149, 0.44, 0.45),
        (100, 0.59, 0.60), (99, 0.59, 0.60),
    ]  # fmt: skip
    once = [("buy", "down"), ("sell", "down")]
    assert actions(Play("cheap-outsider:Quick gains").market(quotes)) == once + once[:1]
    assert actions(Play("cheap-outsider:Quick gains,again=0").market(quotes))[:2] == once


def test_cheap_outsider_can_ask_for_changes_of_leader():
    text = "cheap-outsider,changes=2,take=0"
    calm = [(200, 0.69, 0.70), (199, 0.69, 0.70)]
    turns = [(290, 0.69, 0.70), (280, 0.29, 0.30), (270, 0.69, 0.70), (260, 0.69, 0.70)]
    assert Play(text).market(calm) == []
    assert actions(Play(text).market(turns)) == [("buy", "down")]


def test_bets_against_a_run_of_winners():
    play = Play("against-the-streak,calm_markets=0")
    quotes = [(200, 0.59, 0.60), (199, 0.59, 0.60)]
    for _ in range(4):
        assert play.market(quotes, "up") == []
    assert actions(play.market(quotes, "up")) == [("buy", "down")]


def test_the_run_can_be_followed_and_has_a_longest_length():
    quotes = [(200, 0.59, 0.60), (199, 0.59, 0.60)]
    follow = Play("against-the-streak,calm_markets=0,length=2,follow=1,longest=2")
    for _ in range(2):
        follow.market(quotes, "up")
    assert actions(follow.market(quotes, "up")) == [("buy", "up")]
    assert follow.market(quotes, "up") == []


def test_the_stake_can_double_after_a_loss():
    play = Play("against-the-streak,calm_markets=0,length=1,after_loss=2")
    quotes = [(200, 0.59, 0.60), (199, 0.59, 0.60)]
    play.market(quotes, "up")
    stakes = [play.market(quotes, "up")[0][3] for _ in range(3)]
    assert stakes == pytest.approx([10, 20, 40], rel=0.05)


def test_adds_as_the_price_rises():
    quotes = [
        (8, 0.90, 0.91), (7, 0.90, 0.91), (6, 0.92, 0.93), (5, 0.92, 0.93),
        (4, 0.94, 0.95), (3, 0.94, 0.95), (2, 0.96, 0.97), (1.5, 0.96, 0.97),
    ]  # fmt: skip
    fills = Play("add-on-the-way").market(quotes)
    assert [price for _, _, price, _ in fills] == [0.91, 0.93, 0.95]
    assert [dollars for *_, dollars in fills] == pytest.approx([10, 5, 2.5], abs=0.1)


def test_adds_as_the_price_falls():
    quotes = [(8, 0.93, 0.94), (7, 0.93, 0.94), (6, 0.90, 0.91), (5, 0.90, 0.91)]
    fills = Play("add-on-the-way:Average down,price=0.9").market(quotes)
    assert [price for _, _, price, _ in fills] == [0.94, 0.91]


def test_rising_favorite_needs_a_rise_or_a_big_lead():
    flat = [(190, 0.64, 0.65), (140, 0.64, 0.65), (139, 0.64, 0.65)]
    rising = [(190, 0.61, 0.62), (140, 0.64, 0.65), (139, 0.64, 0.65)]
    ahead = [(140, 0.69, 0.70), (139, 0.69, 0.70)]
    assert Play("rising-favorite" + FREE).market(flat) == []
    assert actions(Play("rising-favorite" + FREE).market(rising)) == [("buy", "up")]
    assert actions(Play("rising-favorite" + FREE).market(ahead)) == [("buy", "up")]
    assert Play("rising-favorite" + FREE + ",hour_from=14").market(ahead) == []
    assert Play("rising-favorite,hour_from=0").market(ahead) == []  # no market watched yet


def test_rising_favorite_adds_and_cuts_its_loss():
    quotes = [
        (190, 0.61, 0.62), (140, 0.64, 0.65), (139, 0.64, 0.65), (130, 0.67, 0.68),
        (129, 0.67, 0.68), (100, 0.20, 0.21), (99, 0.20, 0.21),
    ]  # fmt: skip
    fills = Play("rising-favorite" + FREE).market(quotes)
    assert actions(fills) == [("buy", "up"), ("buy", "up"), ("sell", "up")]


def test_rising_favorite_can_protect_a_gain():
    quotes = [
        (190, 0.61, 0.62), (140, 0.64, 0.65), (139, 0.64, 0.65), (120, 0.77, 0.78),
        (100, 0.66, 0.67), (99, 0.66, 0.67),
    ]  # fmt: skip
    text = "rising-favorite" + FREE + ",add_step=0,be_at=0.10"
    assert actions(Play(text).market(quotes)) == BUY_SELL_UP


def test_rising_favorite_stops_after_bad_results():
    ahead = [(140, 0.69, 0.70), (139, 0.69, 0.70)]
    play = Play("rising-favorite" + FREE + ",own_markets=1,own_wins=0.5")
    assert play.market(ahead, "down")
    assert play.market(ahead, "up") == []


def test_the_learned_model_follows_the_price():
    seen = History()
    high = chance_of_up(SIZE, seen, START, 0.89, 0.90, 0.11, changes=0, quarter=1)
    low = chance_of_up(SIZE, seen, START, 0.09, 0.10, 0.91, changes=0, quarter=-1)
    assert high > 0.8 and low < 0.2
