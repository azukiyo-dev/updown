import pytest
from pytest import approx

from updown.more.smart_money.profit import Fill, profit

YES_WON = {"a": [1.0, 0.0]}


def trade(side, outcome, size, price, market="a", time=1, charged=False):
    return Fill(time, market, outcome, side == "buy", price, size, charged)


@pytest.mark.parametrize(("winner", "made"), [([1.0, 0.0], 6.0), ([0.0, 1.0], -4.0)])
def test_shares_kept_to_the_end_are_paid_one_dollar_or_nothing(winner, made):
    found = profit([trade("buy", 0, 10, 0.4)], {"a": winner}, {})
    assert found["pnl"] == approx(made) and found["settled_pnl"] == approx(made)
    assert found["settled"] == 1 and found["open"] == 0
    assert found["winrate"] == (100.0 if made > 0 else 0.0)


def test_shares_sold_before_the_end_need_no_result():
    found = profit([trade("buy", 0, 10, 0.4), trade("sell", 0, 10, 0.7)], {}, {})
    assert found["pnl"] == approx(3.0) and found["settled_pnl"] == approx(3.0)
    (market,) = found["per_market"]
    assert market["flat"] and not market["resolved"]
    assert found["settled"] == 0 and found["open"] == 0


def test_shares_sold_in_part():
    found = profit([trade("buy", 0, 10, 0.4), trade("sell", 0, 4, 0.7)], YES_WON, {})
    assert found["pnl"] == approx(-4 + 2.8 + 6)


def test_a_split_shows_as_a_sale_without_a_buy_and_the_market_is_left_out():
    found = profit([trade("sell", 0, 10, 0.6)], YES_WON, {})
    assert found["pnl"] == 0 and found["markets"] == 0
    assert found["skipped"] == 1 and found["short_shares"] == 10


def test_a_market_left_out_does_not_hide_the_others():
    trades = [trade("sell", 0, 10, 0.6), trade("buy", 0, 10, 0.4, market="b")]
    found = profit(trades, {"a": [1.0, 0.0], "b": [1.0, 0.0]}, {})
    assert found["pnl"] == approx(6.0) and found["markets"] == 1 and found["skipped"] == 1
    assert found["volume"] == approx(10.0)  # of all the trades


def test_a_little_more_sold_than_bought_is_rounding():
    found = profit([trade("buy", 0, 100, 0.4), trade("sell", 0, 101, 0.7)], YES_WON, {})
    assert found["skipped"] == 0


def test_merged_pairs_are_worth_their_dollar():
    """A merge is not a trade: both sides bought still add up to one dollar a pair."""
    both = [trade("buy", 0, 10, 0.45), trade("buy", 1, 10, 0.5)]
    assert profit(both, YES_WON, {})["pnl"] == approx(0.5)
    assert profit(both, {}, {"a": [0.3, 0.7]})["pnl"] == approx(0.5)


def test_redeemed_shares_are_the_payment_of_the_result():
    """A redeem is not a trade either: the result alone says what came back."""
    found = profit([trade("buy", 1, 20, 0.25)], {"a": [0.0, 1.0]}, {"a": [0.01, 0.99]})
    assert found["pnl"] == approx(15.0) and found["open_value"] == 0


def test_an_open_position_is_valued_at_the_present_price():
    found = profit([trade("buy", 0, 10, 0.4)], {}, {"a": [0.55, 0.45]})
    assert found["pnl"] == approx(1.5) and found["open_value"] == approx(5.5)
    assert found["open"] == 1 and found["settled"] == 0 and found["settled_pnl"] == 0


def test_an_open_position_without_a_price_is_left_out():
    found = profit([trade("buy", 0, 10, 0.4)], {}, {})
    assert found["markets"] == 0 and found["skipped"] == 1 and found["pnl"] == 0


def test_fees_are_counted_on_up_or_down_markets_only():
    paid = profit([trade("buy", 0, 10, 0.4, charged=True)], YES_WON, {})
    assert paid["fees"] == approx(10 * 0.07 * 0.4 * 0.6)
    assert paid["pnl"] == approx(6 - paid["fees"])
    assert profit([trade("buy", 0, 10, 0.4)], YES_WON, {})["fees"] == 0


def test_the_best_and_the_worst_market_and_the_share_of_wins():
    trades = [trade("buy", 0, 10, 0.4), trade("buy", 0, 10, 0.7, market="b")]
    found = profit(trades, {"a": [1.0, 0.0], "b": [0.0, 1.0]}, {})
    assert (found["best"], found["worst"], found["winrate"]) == (approx(6), approx(-7), 50.0)
    assert profit([], {}, {})["winrate"] is None
