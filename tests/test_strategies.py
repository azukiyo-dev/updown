import pytest
from helpers import START, book, moment, prices

from updown.engine import Hand, View
from updown.strategies import BUILT_IN, load, make

END = START + 300


def look(strategy, m, hand=None, cash=1000.0):
    return strategy.decide(View(m, hand or Hand(m.market), cash, cash))


@pytest.mark.parametrize("cls", BUILT_IN)
def test_every_strategy_describes_itself(cls):
    told = cls.describe()
    assert told["name"] and told["about"].endswith((".", "read."))
    for setting in cls.settings:
        assert setting.low <= setting.value <= setting.high, setting.key
    for name, values in cls.presets.items():
        assert set(values) <= {s.key for s in cls.settings}
        assert make(f"{cls.id}:{name}").preset == name  # a name must survive the short text
        cls(name, **{key: value for key, value in values.items()})  # within the ranges


def test_a_strategy_is_written_as_a_short_text():
    s = make("fair-price:15 minutes,edge=0.08")
    assert (s.begin, s.edge, s.key) == (50, 0.08, "fair-price:15 minutes")
    for wrong in ("nothing", "fair-price:nothing", "fair-price,nothing=1", "fair-price,edge=9"):
        with pytest.raises(ValueError):
            make(wrong)


def test_fair_price_buys_the_favorite_when_it_is_too_cheap():
    p = prices(START - 900, END - 21, price=100.05)
    order = look(make("fair-price"), moment(20, book(0.69, 0.70), p))
    assert (order.side, order.action, order.dollars) == ("up", "buy", 15)
    assert 0.70 <= order.limit < 0.97
    assert look(make("fair-price"), moment(20, book(0.97, 0.98), p)) is None
    assert look(make("fair-price"), moment(100, book(0.69, 0.70), p)) is None


def test_fair_price_sells_when_the_chance_falls():
    m = moment(20, book(0.30, 0.31), prices(START - 900, END - 21, price=99.95))
    hand = Hand(m.market)
    hand.shares["up"], hand.paid["up"], hand.entries = 20, 14, 1
    order = look(make("fair-price"), m, hand)
    assert (order.side, order.action, order.shares) == ("up", "sell", 20)


def test_sudden_drop_buys_a_side_that_is_not_the_favorite_any_more():
    p = prices(START - 900, END - 31, price=100.05)
    order = look(make("sudden-drop"), moment(30, book(0.45, 0.46), p))
    assert (order.side, order.action) == ("up", "buy")
    assert look(make("sudden-drop"), moment(30, book(0.85, 0.86), p)) is None


def test_favorite_waits_for_its_price_then_protects_itself():
    p = prices(START - 900, END - 41)
    s = make("favorite")
    assert look(s, moment(40, book(0.80, 0.81), p)) is None
    order = look(s, moment(40, book(0.07, 0.08), p))
    assert (order.side, order.dollars) == ("down", 10)
    m = moment(20, book(0.81, 0.82), p)
    hand = Hand(m.market)
    hand.shares["down"], hand.entries = 10, 1
    assert look(s, m, hand).action == "sell"


def test_steady_favorite_needs_time_at_the_same_price():
    p = prices(START - 900, END - 60, price=100.015)
    s, hand = make("steady-favorite,z_low=0,z_high=8"), None
    answers = {}
    for left in range(150, 100, -1):
        m = moment(left, book(0.94, 0.95), p)
        hand = hand or Hand(m.market)
        answers[left] = look(s, m, hand)
    first = max(left for left, order in answers.items() if order)
    assert first == 120
    assert answers[first].side == "up"


def test_late_shots_fire_once_per_second_of_the_list():
    p = prices(START - 900, END, price=100.002)
    s, hand, shots = make("late-shots,z_low=0,z_high=8"), None, []
    for step in range(100, 8, -1):
        m = moment(step / 5, book(0.80, 0.81), p)
        hand = hand or Hand(m.market)
        order = look(s, m, hand)
        if order:
            shots.append((round(m.left), order.dollars))
    assert [left for left, _ in shots] == [16, 12, 11, 10, 9, 8, 7, 6, 5, 4]
    assert shots[0][1] < shots[-1][1]


def test_opening_follows_the_last_minute():
    p = prices(START - 200, START - 4, wave=0.0001)
    for i, second in enumerate(range(START - 64, START - 3)):
        p.add_binance(second + 0.6, 100 + i * 0.001)
    m = moment(305, book(0.50, 0.51), p)
    assert look(make("opening"), m).side == "up"
    assert look(make("opening,move=20"), m) is None
    assert look(make("opening"), moment(290, book(0.50, 0.51), p)) is None


def test_a_strategy_can_come_from_a_folder(tmp_path):
    (tmp_path / "mine.py").write_text(
        "from updown.strategies import Strategy, Setting, stake\n"
        "class Mine(Strategy):\n"
        "    id = 'mine'\n"
        "    name = 'Mine'\n"
        "    about = 'Always buys Up.'\n"
        "    settings = (stake(2),)\n"
        "    def decide(self, view):\n"
        "        return None if view.hand.entries else view.buy('up', 0.99, self.stake)\n",
        encoding="utf-8",
    )
    known = load(tmp_path)
    assert set(known) == {"mine", *(c.id for c in BUILT_IN)}
    order = look(make("mine", known), moment(100, book(0.5, 0.51), prices(START, START + 200)))
    assert order.dollars == 20
