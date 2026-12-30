import asyncio
import json

import websockets
from helpers import START

from updown.fair import Prices
from updown.feeds import gamma
from updown.feeds.books import LiveBook
from updown.feeds.coins import AVERAGE, PRICE, Binance, Oracle
from updown.feeds.socket import _read, listen


def level(price, size):
    return {"price": str(price), "size": str(size)}


def test_a_book_is_read_then_changed():
    live = LiveBook("7", clock=lambda: 50.0)
    bids, asks = [level(0.4, 10), level(0.41, 5)], [level(0.43, 8), level(0.45, 1)]
    live.receive({"event_type": "book", "asset_id": "7", "bids": bids, "asks": asks})
    changes = [
        {"asset_id": "7", "side": "BUY", "price": "0.42", "size": "3"},
        {"asset_id": "7", "side": "SELL", "price": "0.43", "size": "0"},
        {"asset_id": "8", "side": "BUY", "price": "0.99", "size": "9"},
    ]
    live.receive({"event_type": "price_change", "price_changes": changes})
    book = live.book()
    assert book.bids("up") == [(0.42, 3), (0.41, 5), (0.4, 10)]
    assert book.asks("up") == [(0.45, 1)]
    assert book.time == 50


def test_the_messages_of_another_market_do_not_make_the_book_look_fresh():
    live = LiveBook("7", clock=lambda: 50.0)
    live.receive({"asset_id": "8", "bids": [level(0.4, 1)], "asks": []})
    live.receive({"price_changes": [{"asset_id": "8", "side": "BUY", "price": "1", "size": "1"}]})
    live.receive({"event_type": "something new"})
    assert live.book().time == 0 and live.book().bid("up") is None


def test_the_trades_are_kept():
    live = LiveBook("7", clock=lambda: 50.0)
    trade = {"event_type": "last_trade_price", "asset_id": "7", "side": "SELL"}
    live.receive({**trade, "price": "0.4", "size": "12"})
    assert live.trades == [(50.0, "sell", 0.4, 12.0)]


def tick(topic, symbol, second, value, **more):
    payload = {"symbol": symbol, "timestamp": second * 1000, "value": value, **more}
    return {"topic": topic, "payload": payload}


def test_the_oracle_prices_and_the_official_average():
    prices = {"btc": Prices(), "eth": Prices()}
    oracle = Oracle(prices)
    oracle.receive(tick(PRICE, "btc/usd", START, 100.5))
    oracle.receive(tick(PRICE, "btc/usd", START, 999))  # the second line says it again
    oracle.receive(tick(PRICE, "eth/usd", START, 7))
    oracle.receive(tick(PRICE, "pepe/usd", START, 7))
    oracle.receive(tick(AVERAGE, "btc/usd", START, 100.2, windowSeconds=60))
    oracle.receive(tick(AVERAGE, "btc/usd", START + 1, 55, windowSeconds=30))
    assert prices["btc"].oracle == {START: 100.5}
    assert prices["eth"].oracle == {START: 7}
    assert prices["btc"].official == {START: 100.2}
    assert len(oracle.arrivals["btc"]) == 1


def test_the_first_message_of_the_oracle_holds_many_prices():
    prices = {"btc": Prices()}
    data = [{"timestamp": (START + i) * 1000, "value": 100 + i} for i in range(3)]
    message = {"topic": PRICE, "payload": {"symbol": "btc/usd", "data": data}}
    Oracle(prices).receive(message)
    assert prices["btc"].oracle == {START: 100, START + 1: 101, START + 2: 102}


def test_binance_trades_and_quotes():
    prices = {"btc": Prices(), "hype": Prices()}
    binance = Binance(prices)
    binance.receive({"data": {"e": "aggTrade", "s": "BTCUSDT", "p": "100"}})
    assert prices["btc"].binance_last[0] == 100
    binance.receive({"data": {"s": "BTCUSDT", "b": "101", "a": "103"}})
    assert prices["btc"].binance_last[0] == 102
    binance.receive({"data": {"s": "HYPEUSDT", "b": "1", "a": "3"}})
    binance.receive({"result": None})
    assert prices["hype"].binance_last is None


DATA = {
    "clobTokenIds": '["11", "22"]',
    "outcomes": '["Down", "Up"]',
    "outcomePrices": '["0", "1"]',
    "conditionId": "0xabc",
    "closed": True,
    "events": [{"eventMetadata": {"priceToBeat": 100.5}}],
}


def test_a_market_is_read_whatever_the_order_of_its_sides():
    market = gamma.parse(DATA, "btc", 5, START)
    assert (market.up_token, market.down_token) == ("22", "11")
    assert (market.strike, market.condition) == (100.5, "0xabc")
    assert gamma.parse({"clobTokenIds": "[]"}, "btc", 5, START) is None
    assert gamma.parse(None, "btc", 5, START) is None


def test_the_official_result():
    assert gamma.winner(DATA) == "up"
    assert gamma.winner({**DATA, "closed": False}) is None
    assert gamma.winner({**DATA, "outcomePrices": '["0.5", "0.5"]'}) is None
    assert gamma.winner(None) is None


def test_what_is_not_json_is_skipped():
    assert _read("PONG") == [] and _read("") == [] and _read("{oops") == []
    assert _read('[{"a": 1}, 2]') == [{"a": 1}]


def test_the_line_comes_back_after_a_cut():
    async def job():
        hellos, got = [], []
        done = asyncio.Event()

        async def talk(ws):
            hellos.append(json.loads(await ws.recv()))
            await ws.send(json.dumps({"n": len(hellos)}))
            await ws.close()

        def on_message(message):
            got.append(message["n"])
            if len(got) == 2:
                done.set()

        async with websockets.serve(talk, "127.0.0.1", 0) as server:
            port = server.sockets[0].getsockname()[1]
            url = f"ws://127.0.0.1:{port}/x"
            task = asyncio.create_task(listen(url, [{"hello": 1}], on_message))
            await asyncio.wait_for(done.wait(), 10)
            task.cancel()
        assert got == [1, 2]
        assert hellos == [{"hello": 1}] * 2

    asyncio.run(job())
