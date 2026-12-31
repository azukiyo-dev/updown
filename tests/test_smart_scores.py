import math
from array import array

from pytest import approx
from smart_helpers import DAY, NOW, fill, gamma, row, settle, wallet

from updown.more.smart_money import copying, ranking, scores
from updown.more.smart_money.profit import Fill
from updown.more.smart_money.store import Store


def period(pnl, best):
    return {"pnl": pnl, "best": best}


def test_the_score_is_the_later_profit_lowered_when_one_market_makes_it_all():
    assert scores.score(period(10, 5), period(100, 50)) == approx(math.log1p(100) * 0.5)
    assert scores.score(period(10, 5), period(100, 100)) == approx(math.log1p(100) * 0.15)
    assert scores.score(period(10, 5), period(100, 0)) == approx(math.log1p(100))


def test_without_profit_in_both_periods_there_is_no_score():
    assert scores.score(period(-1, 0), period(100, 50)) == 0
    assert scores.score(period(10, 5), period(-100, 0)) == 0
    assert scores.score(None, period(100, 50)) == 0
    assert scores.score(period(10, 5), None) == 0


def history(wins):
    """One market per letter, bought at 0.5: `w` is won, `l` is lost."""
    trades, payouts = [], {}
    for number, letter in enumerate(wins):
        trades.append(Fill(number, number, 0, True, 0.5, 10, False))
        payouts[number] = [1.0, 0.0] if letter == "w" else [0.0, 1.0]
    return trades, payouts


def judged(wins, cut):
    trades, payouts = history(wins)
    return scores.judge(trades, cut, payouts, {})


def test_a_wallet_that_wins_in_both_periods_is_confirmed():
    found = judged("wwwwwlwwwwlw", cut=5)
    assert found["tag"] == "confirmed" and found["score"] > 0
    assert found["n_settled"] == 12 and found["pnl"] == 40 and found["why"] is None


def test_a_wallet_with_few_results_is_not_judged():
    found = judged("wwww", cut=2)
    assert found["tag"] == "not settled enough" and found["score"] == 0
    assert "4" in found["why"] and "5" in found["why"]


def test_a_wallet_that_stops_winning_is_not_confirmed():
    found = judged("wwwwwwwwwwlllll", cut=9)
    assert found["pnl"] > 0 and found["tag"] == "not confirmed" and found["score"] == 0


def test_left_out_markets_are_told():
    trades, payouts = history("lllllll")
    trades.append(Fill(99, "split", 0, False, 0.5, 30, False))
    found = scores.judge(trades, 3, payouts, {})
    assert found["tag"] == "partial" and found["n_skipped"] == 1
    assert "30 shares" in found["why"]


def series(*points):
    return array("Q", sorted(t << 16 | int(p * 10000) for t, p in points))


def test_the_first_price_traded_after_the_delay():
    found = series((10, 0.4), (15, 0.6), (15, 0.7))
    assert copying.price_at(found, 9) == 0.4
    assert copying.price_at(found, 11) == 0.6
    assert copying.price_at(found, 16) is None


def copied(later):
    """Twelve buys at 0.4; `later` is the price one second after each of them and on."""
    trades = [Fill(100 * n, n, 0, True, 0.4, 10, False) for n in range(12)]
    prices = {(n, 0): series((100 * n, 0.4), (100 * n + 40, later)) for n in range(12)}
    payouts = {n: [1.0, 0.0] if n % 4 else [0.0, 1.0] for n in range(12)}
    return copying.copyability(trades, prices, payouts, {})


def test_a_price_that_holds_can_be_copied():
    found = copied(0.45)
    assert found["ok"] and found["n"] == 12
    assert found["lag0"] == approx(90 - 48) and found["lag15"] == approx(90 - 54)
    assert found["lag30"] == found["lag1"] == found["lag15"]
    assert found["skip15"] == 0


def test_a_price_that_jumps_at_once_cannot_be_copied():
    found = copied(0.9)
    assert found["lag0"] > 0 > found["lag15"] and not found["ok"]


def test_trades_with_no_later_price_are_counted_apart():
    trades = [Fill(100 * n, n, 0, True, 0.4, 10, False) for n in range(12)]
    prices = {(n, 0): series((100 * n + 40, 0.5)) for n in range(11)}
    found = copying.copyability(trades, prices, {n: [1.0, 0.0] for n in range(12)}, {})
    assert found["skip1"] == 1 and found["lag1"] == approx(11 * 5)


def test_too_few_trades_are_not_replayed():
    trades = [Fill(n, n, 0, True, 0.4, 10, False) for n in range(9)]
    assert copying.copyability(trades, {}, {}, {}) is None


def play(store, number, outcomes, start, size=10, price=0.5):
    """Thirty trades over ten markets, one market after the other."""
    for index, letter in enumerate(outcomes):
        market = f"m{number}-{index}"
        time = start + index * 3600
        side = 0 if letter == "w" else 1
        fill(store, [row(number, market, "buy", 0, size, price, time + n) for n in range(3)])
        fill(store, [row(90 + number, market, "buy", 0, 1, price, time + 40)])  # a later price
        settle(store, gamma(market, winner=side))


def test_the_ranking(tmp_path):
    store = Store(tmp_path / "smart.db")
    play(store, 1, "wwwwlwwwww", NOW - DAY, size=10)
    play(store, 2, "wwwwlwwwww", NOW - DAY, size=100)
    play(store, 3, "llllllllll", NOW - DAY)
    fill(store, [row(4, "m1-0", "buy", 0, 1, 0.5, NOW - DAY + 50)])  # too few to be noted
    found = ranking.ranking(store, NOW)
    assert [w["address"] for w in found["wallets"]] == [wallet(2), wallet(1), wallet(3)]
    first = found["wallets"][0]
    assert first["n_trades"] == 30 and first["n_markets"] == 10 and first["pm_value"] is None
    assert {c["address"] for c in found["copy"]} == {wallet(1), wallet(2)}
    assert first["copy_pnl"] == found["copy"][0]["lag15"]
    assert found["demoted"] == []


def test_a_wallet_that_stops_being_confirmed_stays_listed_for_a_while(tmp_path):
    store = Store(tmp_path / "smart.db")
    play(store, 1, "wwwwlwwwww", NOW - DAY)
    assert ranking.ranking(store, NOW)["demoted"] == []
    play(store, 1, "llllllllllllllllllll", NOW - DAY + 36000)
    later = ranking.ranking(store, NOW + 7200)
    (gone,) = later["demoted"]
    assert gone["address"] == wallet(1) and gone["hours"] == 2.0 and gone["best_score"] > 0
    assert ranking.ranking(store, NOW + DAY)["demoted"] == []


def test_wallets_that_agree(tmp_path):
    from updown.more.smart_money import positions

    def held(market, outcome, size, avg, redeemable=False):
        return positions.parse(
            {
                "conditionId": market,
                "outcomeIndex": outcome,
                "outcome": ["Yes", "No"][outcome],
                "size": size,
                "avgPrice": avg,
                "curPrice": 0.6,
                "currentValue": size * 0.6,
                "cashPnl": size * (0.6 - avg),
                "title": f"Market {market}?",
                "redeemable": redeemable,
            }
        )

    store = Store(tmp_path / "smart.db")
    for number in (1, 2, 3):
        play(store, number, "wwwwlwwwww", NOW - DAY)
    ids = {address: i for i, address in store.wallets_due(NOW, (), 10)}
    store.save_positions(ids[wallet(1)], [held("x", 0, 100, 0.5), held("y", 0, 10, 0.5)], 60, NOW)
    store.save_positions(ids[wallet(2)], [held("x", 0, 300, 0.4)], 180, NOW)
    store.save_positions(ids[wallet(3)], [held("x", 1, 5, 0.5), held("y", 0, 9, 0.5, True)], 3, NOW)
    found = ranking.ranking(store, NOW)
    (shared,) = found["agreement"]
    assert shared["market"] == "Market x?" and shared["outcome"] == "Yes"
    assert (shared["wallets"], shared["against"], shared["shares"]) == (2, 1, 400)
    assert shared["avg"] == approx(0.425) and shared["cur"] == 0.6
    assert [p["shares"] for p in found["positions"]] == [300, 100, 10, 5]  # settled ones left out
    assert found["wallets"][0]["pm_value"] is not None
