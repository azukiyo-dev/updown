import asyncio
import time
from dataclasses import replace

import pytest
from helpers import START, book

from updown.market import Market
from updown.more import queue_sim as sim
from updown.more.queue import Queue
from updown.store import Store
from updown.tape import Tape

BUY = sim.Order("buy-5", 5, False, 100)
SELL = sim.Order("sell-5", 5, True, 100, 0.01)
PLAIN = sim.Options()


def recorded(trades=(), winner="up", start=START, books=None, minutes=5, asset="btc"):
    """A market where the price of Up stays at 50 to 51, unless the books say otherwise."""
    market = Market(asset, minutes, start, 100.0, 100.0, winner)
    if books is None:
        books = [book(0.50, 0.51, time=start + s) for s in range(minutes * 60)]
    trades = [(start + at, taker, price, shares) for at, taker, price, shares in trades]
    return Tape(market, books, [], [], trades)


def played(tape, order=BUY, options=PLAIN):
    return sim.simulate(tape, [order], options)["results"][order.name]


def test_the_orders_and_numbers_to_start_with():
    orders = [(o.minutes, o.sell, o.size, o.above) for o in sim.ORDERS]
    assert orders == [
        (5, False, 100, 0),
        (5, False, 30, 0),
        (15, False, 100, 0),
        (15, False, 200, 0),
        (5, True, 100, 0.01),
        (5, True, 300, 0),
    ]
    assert (PLAIN.delay, PLAIN.share, PLAIN.max_spread, PLAIN.min_size) == (1, 0.2, 0.01, 50)
    assert (PLAIN.pool(5), PLAIN.pool(15)) == (10_000, 7_500)
    assert (PLAIN.window(5), PLAIN.window(15)) == ((30, 240), (60, 780))


def test_only_a_part_of_each_trade_reaches_us():
    tape = recorded([(100, "sell", 0.50, 40)])
    trading, _, filled, paired = played(tape)
    assert (filled, paired) == (8, 0)
    assert trading == pytest.approx(8 * (1 - 0.50))
    assert played(replace_winner(tape, "down"))[0] == pytest.approx(-8 * 0.50)
    assert played(tape, options=replace(PLAIN, share=0.5))[2] == 20


def replace_winner(tape, winner):
    return replace(tape, market=replace(tape.market, winner=winner))


def test_an_order_is_not_filled_beyond_its_size():
    assert played(recorded([(100, "sell", 0.50, 10_000)]))[2] == 100


def test_trades_that_do_not_reach_us():
    above = (100, "sell", 0.505, 40)  # someone sold higher than our bid
    early, late = (10, "sell", 0.50, 40), (250, "sell", 0.50, 40)
    assert played(recorded([above, early, late]))[2] == 0


def test_buying_up_is_selling_down():
    # Our bid for Down is at 49, the mirror of the best offer for Up.
    trading, _, filled, _ = played(recorded([(100, "buy", 0.51, 40)]))
    assert filled == 8 and trading == pytest.approx(-8 * 0.49)


def test_one_of_each_pays_a_dollar():
    tape = recorded([(100, "sell", 0.50, 40), (101, "buy", 0.51, 40)])
    trading, _, filled, paired = played(tape)
    assert (filled, paired) == (16, 8)
    assert trading == pytest.approx(8 * (1 - 0.50 - 0.49))


def test_our_price_follows_the_book_a_little_late():
    books = [book(0.50, 0.51, time=START + s) for s in range(100)]
    books += [book(0.40, 0.41, time=START + s) for s in range(100, 300)]
    tape = recorded([(100.5, "sell", 0.50, 40)], books=books)
    assert played(tape)[2] == 8
    assert played(tape, options=replace(PLAIN, delay=0))[2] == 0


def test_each_fill_costs_what_it_cost_then():
    books = [book(0.50, 0.51, time=START + s) for s in range(100)]
    books += [book(0.40, 0.41, time=START + s) for s in range(100, 300)]
    tape = recorded([(50, "sell", 0.50, 40), (150, "sell", 0.40, 40)], books=books)
    assert played(tape)[0] == pytest.approx(8 * 0.50 + 8 * 0.60)


def test_offers_made_from_split_dollars():
    tape = recorded([(100, "buy", 0.52, 40), (101, "sell", 0.515, 40)])
    trading, _, filled, _ = played(tape, SELL)
    # Up offered at 52, one cent above the best offer. 51.5 for Up is 48.5 for Down, too low.
    assert filled == 8 and trading == pytest.approx(8 * (0.52 - 1))
    trading, _, filled, _ = played(recorded([(100, "sell", 0.49, 40)]), SELL)
    assert filled == 8 and trading == pytest.approx(8 * 0.51)


def test_the_score_for_the_rewards():
    # The orders already there score 250 on each side, ours 25.
    pool = 10_000 * 300 / 86400
    wanted = 25 / 525 * pool * (240 - 30) / 300
    assert played(recorded())[1] == pytest.approx(wanted)
    assert played(recorded(), sim.Order("small", 5, False, 30))[1] == 0
    # An offer one cent above the best one is too far from the middle to score.
    assert played(recorded(), SELL)[1] == 0
    assert played(recorded(), options=replace(PLAIN, pool_5=0))[1] == 0


def test_the_score_leaves_out_wide_books():
    wide = [book(0.40, 0.60, time=START + s) for s in range(300)]
    assert played(recorded(books=wide))[1] == 0
    nobody = [book(0.50, 0.51, size=0, time=START + s) for s in range(300)]
    assert played(recorded(books=nobody), sim.Order("small", 5, False, 30))[1] == 0


def test_a_market_seen_too_little_is_left_out():
    assert (
        sim.simulate(recorded(books=[book(0.5, 0.51, time=START + 1)] * 19), [BUY], PLAIN) is None
    )
    assert sim.simulate(recorded(winner=None), [BUY], PLAIN) is None


def test_without_trades_the_price_has_to_go_through():
    books = [book(0.50, 0.51, time=START + s) for s in range(100)]
    books += [book(0.45, 0.46, time=START + s) for s in range(100, 300)]
    told = sim.simulate(recorded(books=books, winner="down"), [BUY], PLAIN)
    assert not told["trades"]
    trading, _, filled, paired = told["results"]["buy-5"]
    assert (filled, paired) == (100, 0)  # all of the Up order, at 50
    assert trading == pytest.approx(-50)
    assert sim.simulate(recorded([(100, "sell", 0.5, 1)]), [BUY], PLAIN)["trades"]


def test_an_order_only_plays_markets_of_its_length():
    long = sim.Order("buy-15", 15, False, 100)
    assert sim.simulate(recorded(), [BUY, long], PLAIN)["results"].keys() == {"buy-5"}


def test_replaying_a_recording(tmp_path):
    path = tmp_path / "updown.db"
    store = Store(path)
    store.save(recorded([(100, "sell", 0.50, 40)]))
    store.save(recorded(start=START + 300, books=[]))
    store.close()
    first, second, third = sim.replay(
        str(path), "btc", 5, [START, START + 300, START + 600], sim.ORDERS, PLAIN
    )
    assert first["results"]["buy-5"][2] == 8 and first["winner"] == "up"
    assert second["results"] is None and third["results"] is None


# The service


def record(tmp_path, *tapes):
    store = Store(tmp_path / "updown.db")
    for tape in tapes:
        store.save(tape)
    store.close()


def in_a_thread(service):
    """Replay in a thread, and remember what was asked."""
    asked = []

    async def apart(work, *args):
        asked.append(args)
        return await asyncio.to_thread(work, *args)

    service.apart = apart
    return asked


def queue(tmp_path, demo=False) -> Queue:
    service = Queue(tmp_path / "queue", tmp_path / "updown.db", demo)
    service.clock = lambda: START + 86400  # the invented markets are over
    return service


def two_markets(tmp_path):
    won = recorded([(100, "sell", 0.50, 40)])
    lost = recorded([(100, "sell", 0.50, 500)], winner="down", start=START - 86400)
    record(tmp_path, won, lost)


def order_of(view, name):
    return next(order for order in view["orders"] if order["name"] == name)


def test_what_each_order_would_have_earned(tmp_path):
    two_markets(tmp_path)
    service = queue(tmp_path)
    in_a_thread(service)
    asyncio.run(service.compute())
    view = service.view({})
    assert (view["done"], view["total"], view["left_out"], view["no_trades"]) == (2, 2, 0, 0)
    buy = order_of(view, "buy-5")
    rewards = played(recorded())[1]
    assert buy["trading"] == pytest.approx(8 * 0.5 - 100 * 0.5, abs=0.01)
    assert buy["rewards"] == pytest.approx(2 * rewards, abs=0.01)
    assert buy["net"] == pytest.approx(buy["trading"] + buy["rewards"], abs=0.01)
    assert (buy["markets"], buy["below"], buy["filled"], buy["paired"]) == (2, 1, 108, 0)
    assert buy["worst"] == pytest.approx(-50 + rewards, abs=0.01)
    assert [count for _, _, count in buy["days"]] == [1, 1]
    assert buy["curve"][-1][1] == pytest.approx(buy["net"], abs=0.01)
    newest = buy["recent"][0]
    assert newest[:2] == [START + 300, "up"] and newest[2] == 4
    assert order_of(view, "buy-15")["markets"] == 0
    # The best of each kind: buying both, or selling both, on 5 and on 15 minutes.
    bids = max(order_of(view, "buy-5")["net"], order_of(view, "small-5")["net"])
    asks = max(order_of(view, "sell-5")["net"], order_of(view, "sell-5-large")["net"])
    assert view["best"] == pytest.approx(bids + asks, abs=0.02)
    # The best first, then those that played no market.
    nets = [o["net"] for o in view["orders"] if o["markets"]]
    assert nets == sorted(nets, reverse=True) and view["orders"][-1]["markets"] == 0


def test_what_was_computed_is_kept(tmp_path):
    two_markets(tmp_path)
    first = queue(tmp_path)
    in_a_thread(first)
    asyncio.run(first.compute())
    again = queue(tmp_path)
    asked = in_a_thread(again)
    asyncio.run(again.compute())
    assert asked == []
    assert again.view({})["orders"] == first.view({})["orders"]
    record(tmp_path, recorded(start=START + 900))
    asyncio.run(again.compute())
    assert [args[3] for args in asked] == [[START + 900]]
    assert again.view({})["done"] == 3


def test_a_market_that_just_ended_waits(tmp_path):
    now = int(time.time()) // 300 * 300
    record(tmp_path, recorded(start=now - 300))
    service = queue(tmp_path)
    in_a_thread(service)
    service.clock = lambda: now + 89
    asyncio.run(service.compute())
    assert service.view({})["done"] == 0
    service.clock = lambda: now + 91
    asyncio.run(service.compute())
    assert service.view({})["done"] == 1


def test_without_a_recording(tmp_path):
    service = queue(tmp_path)
    asyncio.run(service.compute())
    view = service.view({})
    assert view["coins"] == [] and view["done"] == 0 and view["best"] == 0
    assert "recorded" in service.problem
    assert not (tmp_path / "updown.db").exists()


def test_other_numbers_replay_everything(tmp_path):
    two_markets(tmp_path)
    service = queue(tmp_path)
    asked = in_a_thread(service)

    async def job():
        await service.compute()
        await service.act({"action": "options", "options": {"share": 50, "max_spread": 1}})
        assert service.view({})["done"] == 0
        await service.compute()

    asyncio.run(job())
    view = service.view({})
    assert view["options"]["share"] == 50 and view["changed"]
    assert order_of(view, "buy-5")["filled"] == 120
    assert len(asked) == 2
    assert queue(tmp_path).view({})["options"]["share"] == 50
    asyncio.run(service.act({"action": "reset"}))
    assert service.view({})["options"]["share"] == 20 and not service.view({})["changed"]


def test_an_order_of_your_own(tmp_path):
    two_markets(tmp_path)
    service = queue(tmp_path)
    in_a_thread(service)
    mine = {"yours_size": 60, "yours_minutes": 5, "yours_sell": "sell", "yours_above": 2}

    async def job():
        await service.act({"action": "options", "options": mine})
        await service.compute()

    asyncio.run(job())
    view = service.view({})
    yours = order_of(view, "yours")
    assert (yours["size"], yours["sell"], yours["above"], yours["markets"]) == (60, True, 2, 2)
    assert view["yours"] == mine
    asyncio.run(service.act({"action": "options", "options": {"yours_size": 0}}))
    assert service.view({})["yours"]["yours_size"] == 0
    assert all(order["name"] != "yours" for order in service.view({})["orders"])


@pytest.mark.parametrize(
    "options",
    [
        {"share": 0},
        {"share": 101},
        {"delay": -1},
        {"delay": "soon"},
        {"delay": float("nan")},
        {"max_spread": 0},
        {"from_5": 250},
        {"to_15": 901},
        {"yours_minutes": 7, "yours_size": 1},
        {"yours_size": -1},
        {"yours_sell": "maybe"},
        {"coin": "dog"},
        {"surprise": 1},
    ],
)
def test_numbers_that_make_no_sense(tmp_path, options):
    service = queue(tmp_path)
    with pytest.raises(ValueError):
        asyncio.run(service.act({"action": "options", "options": options}))
    assert not service.view({})["changed"]


def test_a_refusal_says_which_number(tmp_path):
    with pytest.raises(ValueError, match="The part of each trade must be between 1 and 100"):
        asyncio.run(queue(tmp_path).act({"action": "options", "options": {"share": 0}}))


def test_there_is_nothing_else_to_ask(tmp_path):
    for data in ({"action": "dance"}, {"action": "options", "options": "all"}):
        with pytest.raises(ValueError):
            asyncio.run(queue(tmp_path).act(data))


def test_the_pool_of_another_coin_is_not_known(tmp_path):
    record(tmp_path, recorded(), recorded(asset="eth"))
    service = queue(tmp_path)
    in_a_thread(service)

    async def job():
        await service.compute()
        assert service.view({})["coin"] == "btc"
        await service.act({"action": "options", "options": {"pool_5": 500}})
        await service.act({"action": "options", "options": {"coin": "eth"}})
        await service.compute()

    asyncio.run(job())
    view = service.view({})
    assert view["coin"] == "eth" and view["coins"] == ["btc", "eth"]
    assert (view["options"]["pool_5"], view["options"]["pool_15"]) == (0, 0)
    assert order_of(view, "buy-5")["rewards"] == 0 and view["done"] == 1


def test_the_demo_replays_its_recording_when_the_page_is_looked_at(tmp_path):
    two_markets(tmp_path)
    service = queue(tmp_path, demo=True)
    in_a_thread(service)

    async def job():
        await service.open()
        assert service.state({})["demo"] == "recording"
        while service.state({})["done"] < 2:
            await asyncio.sleep(0.01)
        await service.close()

    asyncio.run(asyncio.wait_for(job(), 10))
    assert not service.running


def test_started_it_replays_apart_and_stops(tmp_path):
    two_markets(tmp_path)

    async def job():
        service = queue(tmp_path)
        await service.start()
        while service.view({})["done"] < 2:
            assert not service.problem
            await asyncio.sleep(0.05)
        assert service.pool is not None and service.running
        await service.stop()
        assert service.pool is None and not service.running

    asyncio.run(asyncio.wait_for(job(), 60))
