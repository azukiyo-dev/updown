import json

import pytest

from updown.real.ledger import Ledger, Limits, Lock

NOON = 1_800_014_400  # 12:00 UTC
LIMITS = Limits(order=5, market=8, day=20, loss=15)
ABOUT = {"asset": "btc"}


class Clock:
    now = NOON

    def __call__(self):
        return self.now


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def ledger(tmp_path, clock):
    return Ledger(tmp_path / "ledger.json", LIMITS, clock)


@pytest.mark.parametrize("values", [(0, 1, 1, 1), (1, 1, 1, -1), (1, 1, 1, float("nan"))])
def test_a_limit_must_be_more_than_zero(values):
    with pytest.raises(ValueError, match="more than zero"):
        Limits(*values)


def test_the_limits_must_grow():
    with pytest.raises(ValueError, match="grow"):
        Limits(order=10, market=5, day=20, loss=5)


def test_each_limit_refuses_the_purchase_that_would_pass_it(ledger):
    assert ledger.refusal("a", 5) is None
    assert "per order" in ledger.refusal("a", 5.01)
    ledger.reserve("a", 5, ABOUT)
    assert "per market" in ledger.refusal("a", 4)
    assert ledger.refusal("a", 3) is None
    for slug in "bcd":
        ledger.markets.clear()
        ledger.reserve(slug, 5, ABOUT)
    ledger.markets.clear()
    assert "per day" in ledger.refusal("e", 1)


def test_what_is_at_risk_counts_before_it_is_lost(ledger):
    ledger.close("before", -9)
    ledger.reserve("a", 4, ABOUT)
    assert "lost today" in ledger.refusal("b", 2)
    ledger.close("a", 1)
    assert ledger.refusal("b", 2) is None


@pytest.mark.parametrize("dollars", [0, -5, float("nan"), float("inf")])
def test_a_strange_amount_is_refused(ledger, dollars):
    assert ledger.refusal("a", dollars)


def test_a_purchase_above_a_limit_cannot_be_reserved(ledger):
    with pytest.raises(ValueError):
        ledger.reserve("a", 6, ABOUT)
    assert ledger.spent == 0


def test_a_purchase_is_in_the_file_before_the_answer(ledger, clock):
    ledger.reserve("a", 5, ABOUT)
    again = Ledger(ledger.path, LIMITS, clock)
    assert again.spent == 5
    assert again.at_risk == pytest.approx(5.25)
    assert again.markets["a"]["asset"] == "btc"


def test_the_answer_replaces_what_was_reserved(ledger):
    ledger.reserve("a", 5, ABOUT)
    ledger.correct("a", reserved=5, spent=2, risk=2.1)
    assert (ledger.spent, ledger.at_risk) == (2, 2.1)


def test_a_new_day_starts_from_zero_but_keeps_the_open_markets(ledger, clock):
    ledger.close("before", -9)
    ledger.reserve("a", 5, ABOUT)
    clock.now += 86400
    assert ledger.lost == 0
    assert [row["used"] for row in ledger.used()] == [5, 0, 0]
    assert ledger.at_risk > 0


def test_a_damaged_file_stops_the_bot(tmp_path):
    path = tmp_path / "ledger.json"
    path.write_text(json.dumps({"day": "2027-01-15"}))
    with pytest.raises(ValueError, match="damaged"):
        Ledger(path, LIMITS)


def test_two_real_bots_cannot_run_together(tmp_path):
    first = Lock(tmp_path / "lock")
    with pytest.raises(ValueError, match="already running"):
        Lock(tmp_path / "lock")
    first.release()
    Lock(tmp_path / "lock").release()
