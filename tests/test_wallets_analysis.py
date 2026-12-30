import json

import pytest
from test_wallets_fake import DAY, NOON, WALLET, activity, info, trade

from updown.wallets import analysis


def build(trades, activity=(), markets=(), **options):
    options.setdefault("now", NOON + DAY)
    markets = {m["cid"]: m for m in markets}
    return analysis.build(WALLET, trades, list(activity), markets, **options)


def test_a_taker_pays_the_fee_and_a_winning_share_is_worth_one_dollar():
    result = build([trade(NOON, "a", "buy", 0, 100, 0.40, "taker")], markets=[info("a", winner=0)])
    summary, market = result["summary"], result["markets"][0]
    assert summary["fees"] == 1.68  # 100 * 0.07 * 0.4 * 0.6
    assert summary["pnl_gross"] == 60
    assert summary["pnl_net"] == summary["pnl_total"] == 58.32
    assert summary["maker_rebate"] == 0
    assert (summary["wins"], summary["winrate"]) == (1, 100)
    assert market["stake"] == 41.68
    assert market["roi_pct"] == 139.92
    json.dumps(result, allow_nan=False)


def test_the_maker_rebate_can_turn_an_even_market_into_a_win():
    trades = [
        trade(NOON, "a", "buy", 0, 100, 0.50),
        trade(NOON + 10, "a", "sell", 0, 100, 0.50),
    ]
    result = build(trades, markets=[info("a", winner=1)])
    market = result["markets"][0]
    assert market["fees"] == 0
    assert market["pnl_net"] == 0
    assert market["pnl_total"] == 0.70  # 20 % of the fee on both fills
    assert market["result"] == "win"


def test_split_then_sell_keeps_the_other_side():
    trades = [trade(NOON + 5, "a", "sell", 0, 100, 0.60)]
    split = activity(NOON, "SPLIT", "a", usd=100, shares=100)
    result = build(trades, [split], [info("a", winner=1, rebate=0)])
    market = result["markets"][0]
    assert market["held"] == [0, 100]
    assert market["pnl_net"] == 60  # -100 + 60 + 100 for the Down shares
    assert market["split"] == 100
    assert not market["incomplete"]


def test_a_redeem_that_pays_proves_the_winner():
    trades = [trade(NOON, "a", "buy", 0, 10, 0.5), trade(NOON, "a", "buy", 1, 10, 0.4)]
    redeems = [
        activity(NOON + 900, "REDEEM", "a", usd=0, outcome=0),
        activity(NOON + 900, "REDEEM", "a", usd=10, outcome=1),
    ]
    market = build(trades, redeems, [info("a", winner=None, rebate=0)])["markets"][0]
    assert market["winner"] == 1
    assert market["pnl_net"] == 1  # 10 - 5 - 4


def test_an_open_market_is_valued_at_the_present_price():
    position = {
        "conditionId": "a",
        "outcomeIndex": 0,
        "curPrice": 0.45,
        "size": 100,
        "currentValue": 45,
    }
    result = build(
        [trade(NOON, "a", "buy", 0, 100, 0.30)],
        markets=[info("a", rebate=0)],
        positions=[position],
    )
    summary = result["summary"]
    assert (summary["open"], summary["resolved"], summary["winrate"]) == (1, 0, None)
    assert summary["open_pnl"] == 15
    assert summary["pnl_total"] == summary["pnl_net"] == 0
    assert result["markets"][0]["pnl_total"] is None
    assert result["positions"]["count"] == 1
    assert result["curve"] == []


def test_a_paid_rebate_replaces_the_estimate_of_the_day_before():
    trades = [trade(NOON, "a", "buy", 0, 100, 0.50)]
    paid = activity(NOON + 13 * 3600, "MAKER_REBATE", usd=1.25)  # 01:00 the next day
    result = build(trades, [paid], [info("a", winner=0)])
    (day,) = result["daily"]
    assert day["maker_rebate_estimated"] == 0.35
    assert day["maker_rebate_paid"] == day["maker_rebate"] == 1.25
    assert day["pnl_total"] == 51.25
    assert result["summary"]["pnl_total"] == 51.25
    assert result["markets"][0]["pnl_total"] == 50.35  # a market only knows the estimate


def test_the_declared_taker_level_discounts_the_fee():
    fill = trade(NOON, "a", "buy", 0, 100, 0.40, "taker")
    result = build([fill], markets=[info("a", winner=0)], tier="gold")
    assert result["taker"]["declared"] == "Gold"
    assert result["summary"]["taker_rebate"] == pytest.approx(0.18 * 1.68)
    assert result["summary"]["pnl_total"] == 58.62


def test_the_taker_level_is_reached_with_volume():
    trades = [
        trade(NOON, "a", "buy", 0, 4000, 0.50, "taker"),  # 2300 of weighted volume
        trade(NOON + 60, "a", "buy", 0, 100, 0.50, "taker"),
    ]
    taker = build(trades, markets=[info("a", winner=0)])["taker"]
    assert taker["estimated_tier"] == "Bronze"
    assert taker["rebate"] == pytest.approx(0.03 * 1.75)  # only the second trade
    assert taker["next"]["name"] == "Silver"


def test_no_discount_before_the_taker_program():
    old = trade(1_700_000_000, "a", "buy", 0, 100, 0.40, "taker")
    result = build([old], markets=[info("a", winner=0, end=1_700_000_300)], tier="Obsidian")
    assert result["summary"]["taker_rebate"] == 0


def test_an_unknown_taker_level_is_refused():
    with pytest.raises(ValueError):
        build([], tier="Wood")


def test_wins_losses_and_the_largest_fall():
    trades, markets = [], []
    for i, (name, price, winner) in enumerate([("a", 0.9, 0), ("b", 0.3, 1), ("c", 0.5, 0)]):
        trades.append(trade(NOON + 600 * i, name, "buy", 0, 100, price))
        markets.append(info(name, winner=winner, end=NOON + 600 * i + 300, rebate=0))
    summary = build(trades, markets=markets)["summary"]  # +10, -30, +50
    assert (summary["wins"], summary["losses"], summary["winrate"]) == (2, 1, 66.7)
    assert summary["drawdown"] == 30
    assert (summary["streak"], summary["streak_kind"]) == (1, "win")
    assert summary["pnl_total"] == 30
    assert summary["profit_factor"] == 2


def test_tables_put_each_fill_in_its_row():
    trades = [
        trade(NOON, "a", "buy", 0, 20, 0.35),
        trade(NOON + 310, "a", "buy", 1, 700, 0.64, "taker"),
    ]
    tables = build(trades, markets=[info("a", winner=0)])["tables"]
    assert [row["key"] for row in tables["price"]] == ["0.35-0.40", "0.60-0.65"]
    assert [row["key"] for row in tables["size"]] == ["10-50", "500-1000"]
    assert [row["key"] for row in tables["time_left"]] == ["after the end", "5-15 min"]
    assert [row["key"] for row in tables["outcome"]] == ["Up", "Down"]
    assert [row["key"] for row in tables["role_side"]] == ["maker buy", "taker buy"]
    assert [row["winrate"] for row in tables["outcome"]] == [100, 0]


def test_sales_of_shares_bought_before_the_history_are_flagged():
    result = build([trade(NOON, "a", "sell", 0, 5, 0.5)], markets=[info("a", winner=0)])
    assert result["coverage"]["incomplete_markets"] == 1


def test_bad_rows_are_counted_and_left_out():
    bad = [
        {**trade(NOON, "a", "buy", 0, 1, 0.5), "size": "many"},
        {**trade(NOON, "a", "buy", 0, 1, 0.5), "price": 0},
        {**trade(NOON, "a", "buy", 0, 1, 0.5), "outcomeIndex": 999, "outcome": "Maybe"},
    ]
    result = build(bad, markets=[info("a")])
    assert result["coverage"]["skipped"] == 3
    assert result["summary"]["trades"] == 0


def test_a_wallet_without_anything_gives_an_empty_result():
    result = build([])
    assert result["summary"]["volume"] == 0
    assert result["daily"] == result["markets"] == result["fills"] == []
    json.dumps(result, allow_nan=False)


def test_fills_point_to_their_market():
    trades = [trade(NOON, "a", "buy", 0, 1, 0.5), trade(NOON + 600, "b", "buy", 1, 2, 0.5)]
    result = build(trades, markets=[info("a", winner=0), info("b", end=NOON + 900)])
    fills = [dict(zip(result["fill_columns"], fill)) for fill in result["fills"]]
    assert [result["markets"][f["market"]]["id"] for f in fills] == ["a", "b"]
    assert fills[0]["won"] is True
    assert fills[1]["won"] is fills[1]["pnl"] is None
