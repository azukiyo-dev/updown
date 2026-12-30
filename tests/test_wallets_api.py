import asyncio

import aiohttp
import pytest
from test_wallets_fake import NOON, WALLET, Polymarket, Session, trade

from updown.wallets import api


def read(session, **options):
    return asyncio.run(api.Client(session, pause=0).trades(WALLET, **options))


def rows(times):
    return [trade(NOON + t, "a", "buy", 0, i + 1, 0.5) for i, t in enumerate(times)]


def test_fills_listed_as_taker_are_taker_the_others_maker():
    server = Polymarket(
        [
            trade(NOON, "a", "buy", 0, 1, 0.5, "taker"),
            trade(NOON + 1, "a", "buy", 0, 2, 0.5, "maker"),
        ]
    )
    assert [(t["size"], t["role"]) for t in read(server)] == [(2, "maker"), (1, "taker")]


def test_reading_goes_on_past_the_largest_offset(monkeypatch):
    monkeypatch.setattr(api, "TRADES_PAGE", 2)
    monkeypatch.setattr(api, "TRADES_MAX_OFFSET", 2)
    server = Polymarket(rows([0, 1, 2, 3, 3, 4, 5, 6, 6, 7, 8]))
    found = read(server)
    assert sorted(t["size"] for t in found) == list(range(1, 12))
    assert max(params["offset"] for _, params in server.calls) == 2
    assert any("end" in params for _, params in server.calls)


def test_since_stops_the_reading(monkeypatch):
    monkeypatch.setattr(api, "TRADES_PAGE", 2)
    server = Polymarket(rows(range(20)))
    assert [t["timestamp"] - NOON for t in read(server, since=NOON + 17)] == [19, 18, 17]
    assert max(params["offset"] for _, params in server.calls) <= 2


def test_the_limit_keeps_the_newest_trades(monkeypatch):
    monkeypatch.setattr(api, "TRADES_PAGE", 2)
    found = read(Polymarket(rows(range(10))), max_trades=3)
    assert [t["timestamp"] - NOON for t in found] == [9, 8, 7]


def get(replies):
    """Ask once a server that answers the replies one after the other."""
    queue = list(replies)
    session = Session(lambda url, params: queue.pop(0))
    client = api.Client(session, pause=0)
    return session, lambda: asyncio.run(client.get("https://example.test/list"))


def test_a_busy_server_is_asked_again():
    session, ask = get([(429, None), (502, None), aiohttp.ClientError("cut"), [1]])
    assert ask() == [1]
    assert len(session.calls) == 4


def test_it_gives_up_with_a_clear_message():
    session, ask = get([(500, None)] * api.TRIES)
    with pytest.raises(api.ApiError, match="answered 500"):
        ask()
    assert len(session.calls) == api.TRIES


def test_a_refusal_is_not_tried_again():
    session, ask = get([(403, None)])
    with pytest.raises(api.ApiError, match="answered 403"):
        ask()
    assert len(session.calls) == 1


def test_past_the_last_page_there_is_nothing():
    assert get([(400, None)])[1]() is None
    assert get([(404, None)])[1]() is None
