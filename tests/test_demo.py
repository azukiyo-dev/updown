import asyncio

from updown import cli, demo
from updown.board import Board
from updown.desk import Desk
from updown.store import Store
from updown.strategies import load
from updown.wallets import Wallets


def test_the_recording_that_comes_with_updown(tmp_path, capsys):
    path = demo.unpack(tmp_path)
    assert demo.unpack(tmp_path) == path
    store = Store(path, read_only=True)
    (series,) = store.series()
    assert (series["asset"], series["minutes"]) == ("btc", 5)
    assert series["markets"] > 500
    store.close()


def test_the_clock_can_run_faster(monkeypatch):
    now = 10.0
    monkeypatch.setattr(demo.time, "monotonic", lambda: now)
    clock = demo.Clock(1000, speed=20)
    now = 11.0
    assert clock() == 1020


def test_the_show_plays_a_market_to_its_result(tmp_path):
    async def job():
        store = Store(demo.unpack(tmp_path), read_only=True)
        first = store.series()[0]["first"]
        start = first + 3600
        clock = demo.Clock(start, speed=2000)
        desk = Desk(tmp_path / "paper.json", load(), clock)
        for text in cli.DEMO_BOTS:
            desk.add(text, "btc", 5)
        board = Board([("btc", 5)], desk, store, clock)
        board.recording = False
        show = demo.Show(board, store, ("btc", 5), start)
        show.prepare(tmp_path / "wallets")
        before = len(board.results[("btc", 5)])
        assert before == 12
        task = asyncio.create_task(show.run())
        while len(board.results[("btc", 5)]) < before + 2:
            assert not task.done()
            await asyncio.sleep(0.02)
        task.cancel()
        store.close()
        return board

    board = asyncio.run(asyncio.wait_for(job(), 60))
    last = board.results[("btc", 5)][-1]
    assert last["winner"] in ("up", "down") and last["path"]
    assert any(bot.trader.trades for bot in board.desk.bots)


def test_the_example_wallet_is_the_orders_of_the_bots(tmp_path):
    from helpers import START, tape

    market = tape("up").market
    order = {"time": START + 9, "market": market.slug, "price": 0.8, "shares": 5.0}
    orders = [{**order, "kind": "fill", "side": "up", "action": "buy"}, {**order, "kind": "order"}]
    demo.add_example(tmp_path, orders, [market])
    (row,) = Wallets(tmp_path).list()
    assert (row["trades"], row["markets"]) == (1, 1)
    assert round(row["pnl_total"], 2) == 0.94  # 5 - 4 dollars, less the fee
    demo.add_example(tmp_path / "empty", [], [market])
    assert Wallets(tmp_path / "empty").list() == []
