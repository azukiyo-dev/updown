import asyncio

import pytest
from aiohttp.test_utils import TestClient, TestServer
from helpers import START, tape

from updown.board import Board
from updown.desk import Desk
from updown.store import Store
from updown.strategies import load
from updown.web.server import Server


@pytest.fixture
def visit(tmp_path):
    """Run a function that talks to a page with four recorded markets."""

    def run(job):
        async def all_of_it():
            path, known = tmp_path / "updown.db", load()
            store = Store(path)
            for number in range(4):
                store.save(tape(start=START + 300 * number))
            desk = Desk(tmp_path / "paper.json", known, lambda: START)
            board = Board([("btc", 5)], desk, store, lambda: START)
            server = Server(board, known, path, tmp_path)
            async with TestClient(TestServer(server.app(), host="127.0.0.1")) as client:
                await job(client)
            store.close()

        asyncio.run(all_of_it())

    return run


async def read(answer, status=200):
    assert answer.status == status, await answer.text()
    return await answer.json()


def test_the_page_and_its_files(visit):
    async def job(client):
        for name in ("", "app.js", "style.css", "icon.svg", "archivo.woff2"):
            answer = await client.get(f"/{name}")
            assert answer.status == 200
            assert "script-src 'self'" in answer.headers["Content-Security-Policy"]
        for name in ("nothing.js", "server.py", "..%2fserver.py", "OFL.txt"):
            assert (await client.get(f"/{name}")).status == 404

    visit(job)


def test_other_websites_are_refused(visit):
    async def job(client):
        assert (await client.get("/api/about", headers={"Host": "evil.test"})).status == 403
        headers = {"Origin": "http://evil.test"}
        assert (await client.get("/api/bots", headers=headers)).status == 403
        assert (await client.post("/api/bots", data="{}")).status == 403

    visit(job)


def test_a_test_from_the_page(visit):
    async def job(client):
        body = {"asset": "btc", "minutes": 5, "strategies": ["favorite", "fair-price"]}
        first, second = await read(await client.post("/api/backtest", json=body))
        assert first["seen"] == 4 and first["played"] and first["profit"] > 0
        assert second["strategy"] == "fair-price"
        body = {"asset": "btc", "minutes": 5, "strategy": "favorite", "setting": "stake"}
        rows = await read(await client.post("/api/sweep", json=body))
        values = [row["value"] for row in rows]
        assert len(values) >= 9 and values == sorted(set(values))
        where = {"asset": "btc", "minutes": 5, "start": START, "strategy": "favorite"}
        told = await read(await client.get("/api/replay", params=where))
        assert told["market"]["start"] == START and told["events"]
        where["start"] = START + 1
        assert (await client.get("/api/replay", params=where)).status == 404

    visit(job)


@pytest.mark.parametrize(
    "body, text",
    [
        ({"asset": "btc", "minutes": 5, "strategies": ["nothing"]}, "nothing"),
        ({"asset": "btc", "minutes": 7, "strategies": ["favorite"]}, "7 minutes"),
        ({"asset": "btc", "minutes": 5, "strategies": []}, "between 1"),
        ({"asset": "btc", "minutes": 5}, "Missing"),
        ({"asset": "btc", "minutes": 5, "strategies": ["favorite"], "cash": 1}, "money"),
        ([], "not valid"),
    ],
)
def test_a_wrong_request_gets_a_clear_answer(visit, body, text):
    async def job(client):
        found = await read(await client.post("/api/backtest", json=body), 400)
        assert text in found["error"]

    visit(job)


def test_the_life_of_a_paper_bot(visit):
    async def job(client):
        body = {"asset": "btc", "minutes": 5, "strategy": "favorite", "cash": 200}
        bot = await read(await client.post("/api/bots", json=body))
        assert bot["strategy"]["cash"] == 200
        for action, status in (("pause", "paused"), ("resume", "running")):
            change = {"id": bot["id"], "action": action}
            await read(await client.post("/api/bots/change", json=change))
            assert (await read(await client.get("/api/bots")))[0]["status"] == status
        now = await read(await client.get("/api/now", params={"asset": "btc", "minutes": 5}))
        assert now["market"] is None and now["bots"][0]["id"] == bot["id"]
        assert await read(await client.get("/api/bots/events", params={"id": bot["id"]})) == []
        change = {"id": bot["id"], "action": "remove"}
        await read(await client.post("/api/bots/change", json=change))
        assert await read(await client.get("/api/bots")) == []
        await read(await client.post("/api/bots/change", json=change), 400)

    visit(job)


def test_the_wallets(visit):
    async def job(client):
        assert await read(await client.get("/api/wallets")) == {"jobs": [], "wallets": []}
        await read(await client.post("/api/wallets", json={"address": "hello"}), 400)
        address = "0x" + "1" * 40
        assert (await client.get(f"/api/wallets/{address}")).status == 404

    visit(job)
