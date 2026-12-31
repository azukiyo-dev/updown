"""The numbers of the follow-up page, computed from invented journals."""

import asyncio
import json
import time

import pytest
from aiohttp.test_utils import TestClient, TestServer
from helpers import START, book, moment, prices, tape

from updown import follow, runs, watch
from updown.board import Board
from updown.desk import Desk
from updown.engine import Order, Trader
from updown.real import session as real
from updown.real.exchange import Rehearsal
from updown.real.ledger import Ledger, Limits
from updown.real.trader import RealTrader
from updown.store import Store
from updown.strategies import load, make
from updown.web.server import Server

MIDNIGHT = START - START % 86400 + 86400


def slug(start, asset="btc", minutes=5):
    return f"{asset}-updown-{minutes}m-{start}"


def played(start, profit, winner="up", side="up", fair=0.9, delay=200, asset="btc", minutes=5):
    """The lines of a market where one order was filled: 10 shares at 80 cents."""
    market = slug(start, asset, minutes)
    base = {"market": market, "strategy": "fair-price", "run": "live/a"}
    at = start + minutes * 60 - 50
    order = {"kind": "order", "action": "buy", "side": side, "price": 0.82, "quote": 0.79}
    fill = {"kind": "fill", "action": "buy", "side": side, "price": 0.8, "shares": 10, "fee": 0.1}
    settled = {"kind": "settled", "side": winner, "profit": profit}
    return [
        base | order | {"time": at, "fair": fair},
        base | fill | {"time": at, "delay": delay},
        base | settled | {"time": start + minutes * 60 + 3},
    ]


THREE = [
    *played(MIDNIGHT - 600, 2.0),
    *played(MIDNIGHT - 300, -3.0, winner="down"),  # it settles after midnight
    *played(MIDNIGHT + 3600, 1.0),
]


def test_the_totals_and_the_falls():
    found = follow.report(THREE, MIDNIGHT + 4000)
    assert (found["total"], found["markets"], found["won"], found["lost"]) == (0, 3, 2, 1)
    assert found["win_rate"] == pytest.approx(2 / 3)
    assert (found["highest"], found["worst_fall"], found["fall_now"]) == (2, 3, 2)
    assert [value for _, value in found["curve"]] == [2, -1, 0]
    assert [value for _, value in found["falls"]] == [0, -3, -2]
    assert found["fees"] == pytest.approx(0.3)


def test_a_day_starts_at_midnight_utc():
    found = follow.report(THREE, MIDNIGHT + 4000)
    assert found["today"] == -2
    before, after = found["series"][0]["days"]
    assert (before["profit"], before["markets"]) == (2, 1)
    assert (after["profit"], after["markets"]) == (-2, 2)
    assert after["day"] == time.strftime("%Y-%m-%d", time.gmtime(MIDNIGHT))
    assert follow.report(THREE, MIDNIGHT + 86400 + 10)["today"] == 0


def test_the_hours_are_those_of_the_start_of_the_market():
    hours = follow.report(THREE, MIDNIGHT)["series"][0]["hours"]
    assert len(hours) == 24
    assert (hours[23]["profit"], hours[23]["markets"]) == (-1, 2)
    assert (hours[1]["profit"], hours[1]["markets"]) == (1, 1)
    assert hours[12]["markets"] == 0


def test_each_kind_of_market_apart():
    events = [*THREE, *played(MIDNIGHT + 900, 4.0, asset="eth", minutes=15)]
    btc, eth = follow.report(events, MIDNIGHT + 4000)["series"]
    assert (btc["asset"], btc["minutes"], btc["profit"], btc["markets"]) == ("btc", 5, 0, 3)
    assert (eth["asset"], eth["minutes"], eth["profit"], eth["won"]) == ("eth", 15, 4, 1)
    assert (btc["best"], btc["worst"], btc["per_market"]) == (2, -3, 0)
    assert btc["per_share"] == 0 and eth["per_share"] == pytest.approx(0.4)
    assert btc["t"] == 0 and eth["t"] is None


def test_how_the_orders_were_executed():
    market = slug(START)
    base = {"market": market, "strategy": "fair-price", "run": "live/a", "action": "buy"}
    refused = [
        base | {"kind": "order", "side": "up", "price": 0.9, "quote": 0.88, "time": START + 260},
        base | {"kind": "refused", "side": "up", "delay": 400, "time": START + 260},
        base | {"kind": "refused", "side": "down", "text": "Limit reached", "time": START + 261},
    ]
    events = [*played(START, 1.0)[:2], *refused]
    done = follow.report(events, START + 270)["series"][0]["execution"]
    assert (done["orders"], done["filled"], done["refused"], done["not_sent"]) == (2, 1, 1, 1)
    assert done["refused_part"] == 0.5
    assert (done["delay"], done["delay_p90"], done["delay_max"]) == (300, 400, 400)
    assert (done["seen"], done["asked"], done["paid"]) == (0.79, 0.82, 0.8)
    assert done["slip"] == pytest.approx(0.01)


def test_the_chance_announced_against_what_happened():
    events = [
        *played(START, 2, fair=0.97),
        *played(START + 300, -8, winner="down", fair=0.95),
        *played(START + 600, 2, fair=0.55),
    ]
    series = follow.report(events, START + 3000)["series"][0]
    slices = {(s["from"], s["to"]): s for s in series["calibration"]}
    high, middle = slices[(0.95, 1.0)], slices[(0.5, 0.6)]
    assert (high["orders"], high["announced"], high["happened"]) == (2, 0.96, 0.5)
    assert (middle["orders"], middle["happened"], middle["paid"]) == (1, 1.0, 0.8)
    assert len(slices) == 2
    done = series["execution"]
    assert done["edge_promised"] == pytest.approx((0.97 + 0.95 + 0.55) / 3 - 0.81, abs=1e-4)
    assert done["edge_obtained"] == pytest.approx(2 / 3 - 0.81, abs=1e-4)


def test_the_table_of_the_trades():
    events = [
        *played(START, 2),
        *played(START + 300, -8, winner="down"),
        *played(START + 600, 0)[:2],  # its market is still open
    ]
    rows = follow.report(events, START + 700)["trades"]
    assert [row["result"] for row in rows] == ["open", "lost", "won"]
    first = rows[-1]
    assert (first["price"], first["limit"], first["quote"], first["fair"]) == (0.8, 0.82, 0.79, 0.9)
    assert (first["left"], first["delay"], first["profit"]) == (50, 200, 2)
    later = follow.report(events, START + 90_000)
    assert later["trades"][0]["result"] == "no result"
    # Its money is shown apart, and is not in the totals.
    assert later["no_result"] == {"markets": 1, "paid": 8.1} and later["total"] == -6
    assert follow.report(events, START + 700)["no_result"] == {"markets": 0, "paid": 0}


def test_a_paper_bot_has_no_delay_of_its_own():
    events = played(START, 1)
    del events[1]["delay"]
    events[1]["time"] += 0.4
    assert follow.report(events, START)["series"][0]["execution"]["delay"] is None
    done = follow.report(events, START, simulated=True)["series"][0]["execution"]
    assert done["delay"] == 400


def test_lines_without_what_a_program_does_not_write():
    """The Rust bots write no quote and no chance, and rest their orders in the book."""
    market = slug(START)
    base = {"market": market, "strategy": "a", "run": "maker/a", "side": "up", "action": "buy"}
    events = [
        base | {"kind": "order", "price": 0.4, "shares": 10, "delay": 60, "time": START + 1},
        base | {"kind": "fill", "price": 0.4, "shares": 4, "fee": -0.01, "time": START + 50},
        base | {"kind": "fill", "price": 0.4, "shares": 6, "fee": -0.01, "time": START + 70},
        {"market": market, "run": "maker/a", "kind": "settled", "profit": 1.5, "time": START + 310},
        {"kind": "note", "text": "hello", "time": START + 320, "run": "maker/a"},
    ]
    found = follow.report(events, START + 400)
    series = found["series"][0]
    assert series["execution"]["filled"] == 1 and series["execution"]["delay"] is None
    assert series["calibration"] == [] and series["execution"]["edge_promised"] is None
    assert len(found["trades"]) == 2 and found["total"] == 1.5


def run_folder(root, name, mode="paper", strategy="fair-price", lines=()):
    path = root / "live" / name
    path.mkdir(parents=True)
    state = {
        "schema": 1, "bot": "live", "mode": mode, "status": "stopped", "time": START * 1000,
        "started": START * 1000, "market": None, "strategies": [{"id": strategy, "name": "A"}],
    }  # fmt: skip
    (path / "state.json").write_text(json.dumps(state))
    text = "\n".join(line if isinstance(line, str) else json.dumps(line) for line in lines)
    (path / "events.jsonl").write_text(text + "\n")
    return path


def line(start, kind, **more):
    return {"time": start * 1000, "strategy": "fair-price", "market": slug(start), "kind": kind} | (
        more
    )


def test_every_run_of_the_same_bot_and_a_damaged_line(tmp_path):
    good = line(START, "settled", profit=2, side="up")
    run_folder(tmp_path, "20270115-080000", lines=[good, '{"time": 5, "ki', "[1]", ""])
    run_folder(tmp_path, "20270115-090000", lines=[line(START + 3600, "settled", profit=1)])
    run_folder(tmp_path, "20270115-100000", mode="real", lines=[line(START, "settled", profit=50)])
    run_folder(tmp_path, "20270115-110000", strategy="favorite", lines=[line(START, "note")])
    state, events = runs.history(tmp_path, "live/20270115-090000", "fair-price")
    assert state["mode"] == "paper"
    assert [(e["time"], e["profit"], e["run"]) for e in events] == [
        (START, 2, "live/20270115-080000"),
        (START + 3600, 1, "live/20270115-090000"),
    ]
    with pytest.raises(ValueError):
        runs.history(tmp_path, "live/20270115-090000", "nothing")
    with pytest.raises(ValueError):
        runs.history(tmp_path, "../elsewhere", "fair-price")


def test_a_line_with_values_that_make_no_sense_is_skipped(tmp_path):
    bad = [{"time": "soon", "kind": "settled"}, {"time": None, "kind": "fill"}, {"kind": "note"}]
    path = run_folder(tmp_path, "20270115-080000", lines=bad)
    with (path / "events.jsonl").open("ab") as file:
        file.write(b"\xff\xfe not text\n")
    _, events = runs.history(tmp_path, "live/20270115-080000", "fair-price")
    assert follow.report(events, START)["markets"] == 0


def test_the_points_of_a_market(tmp_path):
    journal = runs.Journal(tmp_path, "live")
    journal.point(time=START * 1000, market=slug(START), bid=0.4)
    journal.point(time=(START + 301) * 1000, market=slug(START + 300), bid=0.6)
    name = f"live/{journal.folder.name}"
    assert [p["bid"] for p in runs.points(tmp_path, [name], slug(START))] == [0.4]
    (only,) = runs.points(tmp_path, [name], slug(START + 300))
    assert only["time"] == START + 301


def test_a_replay_from_the_recording(tmp_path):
    store = Store(tmp_path / "updown.db")
    for number in range(3):
        store.save(tape(start=START + 300 * number))
    store.close()
    market, lines = follow.recorded(tmp_path / "updown.db", slug(START + 600))
    assert (market["strike"], market["winner"], market["end"]) == (100.0, "up", START + 900)
    assert len(lines) == 300
    assert {"time", "bid", "ask", "price", "fair"} <= set(lines[0])
    assert follow.recorded(tmp_path / "updown.db", slug(START + 9000)) is None
    assert follow.recorded(tmp_path / "nothing.db", slug(START)) is None
    assert watch.read_slug("not-a-market") is None


def test_the_report_of_a_paper_bot(tmp_path):
    desk = Desk(tmp_path / "paper.json", load(), lambda: START)
    bot = desk.add("fair-price", "btc", 5)
    bot.trader.curve = [(START + 303, 2.0), (START + 603, -1.0)]
    bot.trader.won, bot.trader.lost, bot.trader.fees = 1, 1, 0.75
    bot.events.extend(e for e in played(START + 300, -3, winner="down"))
    found = follow.paper_report(bot, START + 700)
    assert (found["total"], found["highest"], found["worst_fall"]) == (-1, 2, 3)
    assert (found["won"], found["lost"], found["mode"]) == (1, 1, "paper")
    assert [row["result"] for row in found["trades"]] == ["lost"] and found["fees"] == 0.75
    hours = found["series"][0]["hours"]
    assert hours[8]["markets"] == 2


def test_an_order_says_what_was_seen():
    events = []
    trader = Trader(make("fair-price"), 100, on_event=events.append)
    when = moment(30, book(0.80, 0.82), prices(START - 1000, START + 270, price=100.05))
    trader.send(Order("up", "buy", 0.85, dollars=2), when)
    trader.send(Order("up", "sell", 0.5, shares=2), when)
    fair = when.fair().up
    assert events[0]["quote"] == 0.82 and events[1]["quote"] == 0.80
    # Fair price trusts itself less than the model: its chance is nearer to one half.
    assert 0.5 < events[0]["fair"] <= fair


def test_what_a_strategy_waits_for():
    trader = Trader(make("fair-price"), 100)
    when = moment(100, book(0.80, 0.82), prices(START - 1000, START + 200, price=100.05))
    found = {w["name"]: w for w in watch.waits(trader.strategy, when, trader.hand(when.market))}
    assert found["Time"] == {
        "name": "Time", "want": "from 62 to 10 s left", "now": "100 s left", "met": False,
    }  # fmt: skip
    assert found["Price"]["want"] == "45¢ to 97¢" and found["Price"]["now"] == "Up 82¢"
    assert found["Price"]["met"] is True
    assert found["Orders"] == {"name": "Orders", "want": "under 10", "now": "0", "met": True}
    assert found["Distance"]["met"] is True and found["Edge"]["now"].startswith("Up ")
    drop = make("sudden-drop")
    times = {w["name"]: w for w in watch.waits(drop, when, trader.hand(when.market))}
    assert times["Time"]["want"] == "62 to 10 or 240 to 90 s left" and times["Time"]["met"]
    assert watch.windows(drop) == [(62, 10), (240, 90)]
    assert watch.windows(make("favorite")) == [(60, 30)]
    assert watch.windows(make("late-shots")) == [(16, 4)]


def test_what_the_bot_sees_now():
    trader = Trader(make("favorite"), 100)
    when = moment(45, book(0.90, 0.92), prices(START - 1000, START + 255, price=100.05))
    trader.tick(when)  # it asks for Up, the order is not executed yet
    hand = trader.hands[when.market.slug]
    hand.shares["up"], hand.paid["up"], hand.money = 10.0, 8.0, -8.0
    seen = watch.live(trader, when, when.now + 1)
    market = seen["market"]
    assert (market["slug"], market["strike"]) == (when.market.slug, 100.0)
    assert (market["start"], market["end"]) == (START * 1000, (START + 300) * 1000)
    assert market["bids"][0] == (0.90, 1000) and market["asks"] == [(0.92, 1000)]
    assert seen["feeds"]["book"] == 1000 and seen["feeds"]["binance"] == 500
    (sending,) = seen["strategy"]["sending"]
    assert (sending["side"], sending["action"], sending["price"]) == ("up", "buy", 0.93)
    assert seen["strategy"]["at_bid"] == pytest.approx(1.0)
    assert seen["strategy"]["windows"] == [(60, 30)]


@pytest.mark.parametrize(
    "status, age, feeds, expected",
    [
        ("running", 1, {"book": 100, "oracle": 1500}, []),
        ("running", 30, {"book": 100}, ["The bot has not answered for 30 s.", "book"]),
        ("running", 1, {"oracle": 45_000}, ["No news from the oracle for 46 s."]),
        ("running", 0, {"binance": 11_000}, ["No news from Binance for 11 s."]),
        ("lost", 500, {}, ["The bot does not answer any more"]),
        ("stopped", 500, {"book": 90_000}, []),
    ],
)
def test_the_banners(status, age, feeds, expected):
    found = follow.banners(status, age, feeds)
    assert len(found) == len(expected)
    for text, part in zip(found, expected):
        assert part in text
    assert follow.banners("running", 0, {}, "Polymarket does not answer.") == [
        "Polymarket does not answer."
    ]


def test_an_event_in_words():
    fill = {"kind": "fill", "action": "buy", "side": "up", "price": 0.615, "shares": 8.13}
    assert watch.words(fill | {"fee": 0.02, "delay": 182}) == (
        "bought 8.1 Up at 61.5¢ for $5.00, 182 ms"
    )
    sold = fill | {"action": "sell", "profit": -0.4}
    assert watch.words(sold) == "sold 8.1 Up at 61.5¢, -$0.40"
    order = {"kind": "order", "action": "buy", "side": "down", "price": 0.63, "text": "Cheap"}
    assert watch.words(order) == "asked to buy Down at 63¢ at most. Cheap"
    assert watch.words({"kind": "settled", "side": "up", "profit": 1.5}) == "Up won: +$1.50"
    assert watch.words({"kind": "refused", "text": "Moved", "action": "buy", "side": "up"}) == (
        "refused to buy Up: Moved"
    )
    assert watch.words({"kind": "note", "text": "hello"}) == "hello"
    assert watch.words({"kind": "something", "text": None}) == "something"


def session_of(folder, clock):
    ledger = Ledger(folder / "ledger.json", Limits(5, 8, 20, 15), clock)
    trader = RealTrader(make("favorite"), 100, Rehearsal(100, 0), ledger, clock=clock)
    return real.Session(trader, ("btc", 5), runs.Journal(folder / "runs", "live"), real=False)


def late_moment():
    return moment(45, book(0.90, 0.92), prices(START - 1000, START + 255, price=100.05))


def test_the_real_bot_writes_what_the_page_needs(tmp_path):
    session = session_of(tmp_path, lambda: START + 255)

    async def job():
        session.seat.tick(late_moment())
        await asyncio.wait(list(session.trader.asking.values()))

    asyncio.run(job())
    order, fill = runs.lines(session.journal.folder / "events.jsonl")
    assert (order["kind"], order["quote"], fill["kind"]) == ("order", 0.92, "fill")
    assert 0 < order["fair"] < 1 and 0 <= fill["delay"] < 5000
    assert [e["kind"] for e in session.recent] == ["order", "fill"]
    state = session.state()
    assert state["market"]["strike"] == 100 and state["market"]["end"] == (START + 300) * 1000
    assert set(state["feeds"]) == {"book", "oracle", "binance"}
    assert state["strategies"][0]["entries"] == 1 and state["strategies"][0]["sending"] == []


class Quiet:
    def __init__(self, board):
        pass

    async def run(self):
        await asyncio.sleep(3600)


def test_the_real_bot_keeps_one_point_per_second(tmp_path, monkeypatch):
    monkeypatch.setattr(real, "Live", Quiet)
    session = session_of(tmp_path, lambda: START + 255)
    session.seat.moment = late_moment()

    async def job():
        task = asyncio.create_task(session.run())
        for _ in range(300):
            if (session.journal.folder / "points.jsonl").exists():
                break
            await asyncio.sleep(0.01)
        (session.journal.folder / "stop").touch()
        await asyncio.wait_for(task, 5)

    asyncio.run(job())
    name = f"live/{session.journal.folder.name}"
    first = runs.points(tmp_path / "runs", [name], slug(START))[0]
    assert (first["time"], first["bid"], first["strike"]) == (START + 255, 0.90, 100)


def with_the_page(tmp_path, job):
    """A page with one paper bot, the runs found in the folder and two recorded markets."""

    async def all_of_it():
        path, known = tmp_path / "updown.db", load()
        store = Store(path)
        for number in range(2):
            store.save(tape(start=START + 300 * number))
        desk = Desk(tmp_path / "paper.json", known, lambda: START + 700)
        desk.add("fair-price", "btc", 5).events.extend(played(START, 1))
        board = Board([("btc", 5)], desk, store, lambda: START + 700)
        server = Server(board, known, path, tmp_path)
        async with TestClient(TestServer(server.app(), host="127.0.0.1")) as client:

            async def get(address, status=200, **params):
                answer = await client.get(address, params=params)
                assert answer.status == status, await answer.text()
                return await answer.json() if status == 200 else None

            await job(get)
        store.close()

    asyncio.run(all_of_it())


def test_what_the_page_asks(tmp_path):
    lines = [line(START, "settled", profit=2, side="up"), line(START + 900, "settled", profit=1)]
    run_folder(tmp_path / "runs", "20270115-080000", lines=lines)
    name = "live/20270115-080000/fair-price"

    async def job(get):
        found = await get("/api/follow", id=name)
        assert (found["total"], found["mode"], found["status"]) == (3, "paper", "stopped")
        now = await get("/api/follow/live", id=name)
        assert now["banners"] == [] and now["market"] is None
        again = await get("/api/follow/market", id=name, market=slug(START))
        assert again["market"]["winner"] == "up" and len(again["lines"]) == 300
        assert [e["kind"] for e in again["events"]] == ["settled"]
        await get("/api/follow/market", 404, id=name, market=slug(START + 900))
        await get("/api/follow/market", 400, id=name, market="nothing")
        await get("/api/follow/market", 400, id=name, market="btc-updown-5m-" + "9" * 30)
        await get("/api/follow", 400, id="live/20270115-080000/nothing")
        await get("/api/follow", 400, id="../../x/fair-price")
        await get("/api/follow", 400)

        paper = await get("/api/follow", id="paper-1")
        assert paper["mode"] == "paper" and paper["name"] and len(paper["trades"]) == 1
        assert (await get("/api/follow/live", id="paper-1"))["market"] is None
        assert (await get("/api/follow/market", id="paper-1", market=slug(START)))["lines"]
        await get("/api/follow", 400, id="paper-9")

    with_the_page(tmp_path, job)


def test_a_running_bot_is_followed_from_its_files(tmp_path):
    now = time.time()
    path = run_folder(tmp_path / "runs", "20270115-080000")
    state = json.loads((path / "state.json").read_text())
    market = slug(START)
    state |= {"status": "running", "time": round((now - 1) * 1000)}
    state["market"] = {"slug": market, "start": START * 1000, "end": (START + 300) * 1000}
    state["feeds"] = {"oracle": 45_000}
    (path / "state.json").write_text(json.dumps(state))
    points = [{"time": (START + s) * 1000, "market": market, "bid": 0.5} for s in (1, 2)]
    (path / "points.jsonl").write_text("\n".join(map(json.dumps, points)) + '\n{"ti')

    async def job(get):
        seen = await get("/api/follow/live", id="live/20270115-080000/fair-price")
        assert [p["time"] for p in seen["lines"]] == [START + 1, START + 2]
        assert seen["lines"][0] == {"time": START + 1, "bid": 0.5} | dict.fromkeys(
            ("ask", "price", "fair", "binance")
        )
        assert abs(seen["time"] - time.time()) < 5
        assert seen["market"]["end"] == START + 300
        assert seen["banners"] == ["No news from the oracle for 46 s."]

    with_the_page(tmp_path, job)
