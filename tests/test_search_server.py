"""The search and the check asked from the page."""

import asyncio
import threading

import pytest
from aiohttp.test_utils import TestClient, TestServer
from helpers import START
from recordings import outcomes, record

from updown.board import Board
from updown.desk import Desk
from updown.search import find
from updown.search import job as background
from updown.store import Store
from updown.strategies import load
from updown.web.server import Server


@pytest.fixture
def visit(tmp_path):
    """Run a function that talks to a page with 200 recorded markets."""

    def run(job):
        async def all_of_it():
            path, known = record(tmp_path / "updown.db", outcomes(200, dear=1.0)), load()
            store = Store(path)
            desk = Desk(tmp_path / "paper.json", known, lambda: START)
            board = Board([("btc", 5)], desk, store, lambda: START)
            server = Server(board, known, path, tmp_path)
            async with TestClient(TestServer(server.app(), host="127.0.0.1")) as client:
                await job(client)
            store.close()

        asyncio.run(asyncio.wait_for(all_of_it(), 90))

    return run


async def read(answer, status=200):
    assert answer.status == status, await answer.text()
    return await answer.json()


async def ended(client):
    while True:
        state = await read(await client.get("/api/search"))
        if not state["running"]:
            return state
        await asyncio.sleep(0.05)


START_IT = {"action": "start", "asset": "btc", "minutes": 5, "strategy": "favorite", "tries": 12}


def held(monkeypatch):
    """Keep a search running until it is stopped."""
    run = find.Search.run
    seen = threading.Event()

    def wait(search, *args):
        seen.set()
        search._stop.wait(60)
        run(search, *args)

    monkeypatch.setattr(find.Search, "run", wait)
    return seen


def test_a_search_from_the_page(visit, tmp_path):
    async def job(client):
        nothing = await read(await client.get("/api/search"))
        assert nothing == {"running": False, "busy": None, "search": None}
        started = await read(await client.post("/api/search", json=START_IT))
        assert started["search"]["total"] == 12
        found = (await ended(client))["search"]
        assert (found["done"], found["searched"], found["checked"]) == (12, 140, 60)
        assert found["strategy"] == "favorite" and found["asset"] == "btc"
        assert found["problem"] is None and not found["stopped"]
        best = found["rows"][0]
        assert best["search"]["profit"] > 0 and best["check"]["played"]
        assert best["holds"] and set(best["values"]) >= {"price", "begin", "stake"}
        for key, value in best["changes"].items():
            assert best["values"][key] == value
        assert list((tmp_path / "searches").glob("*.csv"))[0].name == found["file"]

    visit(job)


def test_the_settings_to_vary_can_be_chosen(visit):
    async def job(client):
        await read(await client.post("/api/search", json=START_IT | {"vary": ["price"]}))
        rows = (await ended(client))["search"]["rows"]
        assert {key for row in rows for key in row["changes"]} == {"price"}

    visit(job)


def test_one_heavy_job_at_a_time_and_the_page_stays_alive(visit, monkeypatch):
    held(monkeypatch)

    async def job(client):
        await read(await client.post("/api/search", json=START_IT))
        again = await read(await client.post("/api/search", json=START_IT), 400)
        assert "search is running" in again["error"]
        body = {"asset": "btc", "minutes": 5, "strategy": "favorite"}
        refused = await read(await client.post("/api/check", json=body), 400)
        assert "search is running" in refused["error"]
        assert (await read(await client.get("/api/search")))["busy"] == "search"
        body = {"asset": "btc", "minutes": 5, "strategies": ["favorite"]}
        assert (await read(await client.post("/api/backtest", json=body)))[0]["played"]
        await read(await client.post("/api/search", json={"action": "stop"}))
        state = await ended(client)
        assert state["search"]["stopped"] and state["busy"] is None

    visit(job)


def test_closing_the_page_stops_the_search(visit, monkeypatch):
    seen = held(monkeypatch)

    async def job(client):
        await read(await client.post("/api/search", json=START_IT))
        await asyncio.to_thread(seen.wait, 10)

    visit(job)  # it would not end if the search went on


def test_a_check_from_the_page(visit):
    async def job(client):
        body = {"asset": "btc", "minutes": 5, "strategy": "favorite,price=0.85", "cash": 500}
        told = await read(await client.post("/api/check", json=body))
        assert told["verdict"] == "holds" and told["markets"] == 200
        assert {t["id"] for t in told["tests"]} >= {"slices", "draws", "days", "coins"}
        assert len(told["slices"]) == 6

    visit(job)


@pytest.mark.parametrize(
    "path, body, text",
    [
        ("search", START_IT | {"tries": 0}, "tries"),
        ("search", START_IT | {"tries": 10**9}, "tries"),
        ("search", START_IT | {"strategy": "nothing"}, "nothing"),
        ("search", {"action": "dance"}, "start or stop"),
        ("search", START_IT | {"vary": []}, "at least one setting"),
        ("search", START_IT | {"vary": ["nothing"]}, "no setting named nothing"),
        ("check", {"asset": "btc", "minutes": 5, "strategy": "favorite", "cash": 1}, "money"),
        ("check", {"asset": "eth", "minutes": 5, "strategy": "favorite"}, "No recorded market"),
    ],
)
def test_a_wrong_request_gets_a_clear_answer(visit, path, body, text):
    async def job(client):
        found = await read(await client.post(f"/api/{path}", json=body), 400)
        assert text in found["error"]
        assert (await read(await client.get("/api/search")))["busy"] is None

    visit(job)


def test_a_very_long_list_of_results_is_not_ordered_all_the_time(tmp_path, monkeypatch):
    now, ordered = [100.0], []

    class Slow:
        def best(self, count):
            ordered.append(now[0])
            now[0] += 0.5  # as long as it takes with 140 000 results
            return []

    monkeypatch.setattr(background.time, "monotonic", lambda: now[0])
    jobs = background.Jobs(tmp_path / "updown.db", tmp_path, None)
    for _ in range(100):  # a chunk of results every 0.2 s
        jobs._list(Slow())
        now[0] += 0.2
    assert len(ordered) > 3
    assert len(ordered) * 0.5 <= (now[0] - 100) / 8
