import asyncio

import aiohttp
import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer
from smart_helpers import DAY, NOW, Session, gamma, row, run, wallet

from updown.more.smart_money import feed, limit, positions, results
from updown.more.smart_money.store import Store, positions_of, valuation
from updown.wallets.api import ApiError, Client


class Time:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now

    async def sleep(self, seconds):
        self.now += seconds


def test_no_more_than_twelve_requests_in_a_second():
    async def job():
        time = Time()
        turns = limit.Limit(clock=time, sleep=time.sleep)
        started = []
        for _ in range(40):
            await turns.wait()
            started.append(time.now)
        return started

    started = run(job())
    assert started[11] == 0 and started[12] > 1
    assert all(later - earlier > 1 for earlier, later in zip(started, started[12:]))


def test_every_try_waits_for_its_turn():
    async def job():
        time, session = Time(), Session()
        session.status["trades"] = 429
        turns = limit.Limit(rate=1, clock=time, sleep=time.sleep)
        client = Client(limit.Limited(session, turns), pause=0)
        with pytest.raises(ApiError):
            await client.get("https://example.test/trades", {"limit": 1})
        return len(session.calls), time.now

    calls, seconds = run(job())
    assert calls == 5 and seconds > 4


def test_a_real_session_sends_every_value_and_the_name_of_the_program():
    async def job():
        seen = []

        async def answer(request):
            seen.append((request.query.getall("condition_ids"), request.headers["User-Agent"]))
            return web.json_response([])

        app = web.Application()
        app.router.add_get("/markets", answer)
        async with TestServer(app, host="127.0.0.1") as server, aiohttp.ClientSession() as http:
            client = Client(limit.Limited(http, limit.Limit()))
            query = [("condition_ids", "a"), ("condition_ids", "b"), ("limit", 50)]
            assert await client.get(str(server.make_url("/markets")), query) == []
        return seen

    assert run(job()) == [(["a", "b"], "updown")]


def rows(numbers):
    """Trades of the public page, the newest first."""
    return [row(1, "a", "buy", 0, n + 1, 0.5, NOW + n) for n in sorted(numbers, reverse=True)]


def read(session, store):
    return run(feed.read(Client(session, pause=0), store, 123))


def test_reading_goes_back_until_it_finds_trades_already_seen(tmp_path, monkeypatch):
    monkeypatch.setattr(feed, "TAIL", 10)
    store = Store(tmp_path / "smart.db")
    session = Session(trades=rows(range(8)))
    assert read(session, store).new == 8 and len(session.calls) == 2
    session = Session(trades=rows(range(100)))
    found = read(session, store)
    assert found.new == 92
    offsets = [dict(params).get("offset", 0) for _, params in session.calls]
    assert offsets == [0, 10, 20, 30, 40, 50, 60, 70, 80, 90]
    assert dict(session.calls[0][1]) == {"limit": 10, "takerOnly": "false", "_": 123}
    assert len(found.trades) == 10 and found.trades[0].ts == NOW + 99


def test_the_way_back_has_a_limit(tmp_path, monkeypatch):
    monkeypatch.setattr(feed, "TAIL", 10)
    monkeypatch.setattr(feed, "MOST_OFFSET", 30)
    session = Session(trades=rows(range(100)))
    assert read(session, Store(tmp_path / "smart.db")).new == 40


def test_the_latest_trades_are_listed_once_and_the_newest_first():
    live = feed.Live()
    live.add(feed.sort_rows(rows(range(100)))[0])
    live.add(feed.sort_rows(rows(range(30, 130)))[0])
    assert len(live.lines) == 70  # the newest 40 of each reading, without the same twice
    assert live.lines[0]["ts"] == NOW + 129 and live.lines[-1]["ts"] == NOW + 60
    for start in range(130, 600, 40):
        live.add(feed.sort_rows(rows(range(start, start + 40)))[0])
    assert len(live.lines) == feed.KEEP


def test_a_page_that_does_not_answer_is_an_error(tmp_path):
    session = Session()
    session.status["trades"] = 500
    with pytest.raises(ApiError):
        read(session, Store(tmp_path / "smart.db"))


def test_a_market_has_a_result_once_over_and_the_price_is_clear():
    over, running = "2020-01-01T00:00:00Z", "2999-01-01T00:00:00Z"
    market = gamma("a", prices=("0.995", "0.005"), end=over)
    assert results.resolve(market, NOW) == ([1.0, 0.0], [0.995, 0.005])
    assert results.resolve(market | {"endDate": running}, NOW) == (None, [0.995, 0.005])
    assert results.resolve(market | {"endDate": running, "closed": True}, NOW)[0] == [1, 0]
    middle = gamma("a", prices=("0.6", "0.4"), end=over)
    assert results.resolve(middle, NOW) == (None, [0.6, 0.4])
    for broken in ({}, {"outcomePrices": "nonsense"}, {"outcomePrices": '["x", "y"]'}):
        assert results.resolve(broken, NOW) == (None, None)


def waiting(store, *markets):
    from smart_helpers import fill

    fill(store, [row(1, m, "buy", 0, 1, 0.5, NOW) for m in markets])


def test_the_results_are_asked_in_groups_then_one_by_one(tmp_path, monkeypatch):
    monkeypatch.setattr(results, "PAUSE", 0)
    monkeypatch.setattr(results, "SLUG_PAUSE", 0)
    store = Store(tmp_path / "smart.db")
    waiting(store, "a", "b", "c")
    session = Session(markets=[gamma("a", winner=0), gamma("b", winner=1) | {"only_by_slug": True}])
    assert run(results.ask(Client(session, pause=0), store, NOW)) == (3, 0)
    wanted = [v for k, v in session.calls[0][1] if k == "condition_ids"]
    assert sorted(wanted) == ["a", "b", "c"]
    assert [dict(p).get("slug") for _, p in session.calls[1:]] == ["slug-b", "slug-c"]
    assert store.counts()["resolved"] == 2
    assert store.markets_due(NOW + 1) == ["c"]  # asked again, the others are done


def test_a_market_just_over_is_asked_first(tmp_path):
    store = Store(tmp_path / "smart.db")
    waiting(store, "old", "new", "soon")
    at = NOW - 60
    end = "2027-01-15T07:59:00Z"  # a minute before NOW
    store.save_markets([results.read_market(gamma("soon", end=end), at)], ["soon", "old"], at)
    assert store.markets_due(NOW)[0] == "soon"
    assert store.markets_due(NOW)[1:] == ["new", "old"]


def test_an_error_keeps_the_markets_to_ask(tmp_path, monkeypatch):
    monkeypatch.setattr(results, "PAUSE", 0)
    store = Store(tmp_path / "smart.db")
    waiting(store, "a")
    session = Session()
    session.status["markets"] = 500
    assert run(results.ask(Client(session, pause=0), store, NOW)) == (1, 1)
    assert store.markets_due(NOW) == ["a"]


def position(market, outcome, size, price, **more):
    return {
        "conditionId": market,
        "outcomeIndex": outcome,
        "outcome": "Yes",
        "size": size,
        "avgPrice": 0.4,
        "curPrice": price,
        "currentValue": size * price,
        "cashPnl": size * (price - 0.4),
        "title": f"Market {market}?",
        "slug": f"slug-{market}",
    } | more


def asked(session, store, now=NOW):
    said = []
    done = run(positions.ask(Client(session, pause=0), store, now, (), said.append))
    return done, said


def test_positions_value_and_certain_results_are_read(tmp_path, monkeypatch):
    monkeypatch.setattr(positions, "PAUSE", 0)
    store = Store(tmp_path / "smart.db")
    waiting(store, "a")
    held = [
        position("a", 0, 10, 0.999, redeemable=True),
        position("b", 1, 20, 0.3),
        position("c", 999, 5, 0.3),
    ]
    session = Session(positions={wallet(1): held}, values={wallet(1): 77.5})
    (done, failed), said = asked(session, store)
    assert (done, failed) == (1, 0) and said == [wallet(1)]
    ((number, _),) = store.wallets_due(NOW + positions.REFRESH + 1, (), 5)
    with store.open() as con:
        assert [p["shares"] for p in positions_of(con, [number])] == [10, 20]
        assert con.execute("SELECT value FROM wallets").fetchone() == (77.5,)
        ids = dict(con.execute("SELECT cond_id, id FROM markets"))
        payouts, prices = valuation(con)
    assert payouts == {ids["a"]: [1.0, 0.0]} and prices[ids["b"]] == [0.7, 0.3]


def test_positions_are_read_again_after_a_while_only(tmp_path, monkeypatch):
    monkeypatch.setattr(positions, "PAUSE", 0)
    store = Store(tmp_path / "smart.db")
    waiting(store, "a")
    assert asked(Session(), store)[0] == (1, 0)
    assert asked(Session(), store, NOW + positions.REFRESH - 1)[0] == (0, 0)
    assert asked(Session(), store, NOW + positions.REFRESH + 1)[0] == (1, 0)


def test_a_failed_reading_keeps_what_was_known(tmp_path, monkeypatch):
    monkeypatch.setattr(positions, "PAUSE", 0)
    store = Store(tmp_path / "smart.db")
    waiting(store, "a")
    asked(Session(positions={wallet(1): [position("a", 0, 10, 0.5)]}), store)
    session = Session()
    session.status["positions"] = 500
    assert asked(session, store, NOW + DAY)[0] == (0, 1)
    with store.open() as con:
        assert con.execute("SELECT COUNT(*) FROM positions").fetchone() == (1,)


def test_no_more_than_2500_positions_of_a_wallet(tmp_path, monkeypatch):
    session = Session(positions={wallet(1): [position("a", 0, 1, 0.5)] * 9000})
    assert len(run(positions.read(Client(session, pause=0), wallet(1)))) == 2500


def test_the_service_collects_and_stops(tmp_path, monkeypatch):
    from updown.more.smart import Smart

    monkeypatch.setattr(results, "PAUSE", 0)
    monkeypatch.setattr(positions, "PAUSE", 0)

    async def job():
        service = Smart(tmp_path / "smart", tmp_path / "updown.db")
        session = Session(trades=rows(range(30)), markets=[gamma("a", winner=0)])
        task = asyncio.create_task(service.work(session))
        for _ in range(300):
            await asyncio.sleep(0.01)
            if service.result["wallets"] and service.counts["resolved"]:
                break
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        before = len(session.calls)
        await asyncio.sleep(0.05)
        assert len(session.calls) == before  # every loop is stopped
        return service

    monkeypatch.setattr("updown.more.smart.EVERY", 0.02)
    monkeypatch.setattr("updown.more.smart.IDLE", 0.02)
    service = run(job())
    assert service.counts["trades"] == 30 and service.updated
    state = service.state({})
    assert state["trades"][0]["ts"] == NOW + 29 and state["wallets"][0]["address"] == wallet(1)
    again = Smart(tmp_path / "smart", tmp_path / "updown.db")
    assert again.state({})["wallets"] == state["wallets"]  # kept from before


def test_the_page_tells_when_the_trades_cannot_be_read(tmp_path, monkeypatch):
    from updown.more.smart import Smart

    async def job():
        service = Smart(tmp_path / "smart", tmp_path / "updown.db")
        session = Session()
        session.status["trades"] = 403
        task = asyncio.create_task(service.work(session))
        for _ in range(300):
            await asyncio.sleep(0.01)
            if service.problem:
                break
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        return service

    assert "does not answer" in run(job()).problem
