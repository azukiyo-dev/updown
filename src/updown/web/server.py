"""The web server: a few addresses that answer in JSON, and the page."""

from __future__ import annotations

import asyncio
import json
import logging
from concurrent.futures import ProcessPoolExecutor
from importlib.resources import files
from pathlib import Path

from aiohttp import web

from updown import __version__, backtest, follow, rules, runs, rust
from updown.board import Board
from updown.demo import Clock
from updown.more import services
from updown.search.job import Jobs
from updown.strategies.base import GROUPS, Strategy
from updown.wallets import Wallets

log = logging.getLogger("updown.web")
LOCAL_NAMES = ("localhost", "127.0.0.1")
KINDS = {
    ".html": "text/html",
    ".css": "text/css",
    ".js": "text/javascript",
    ".svg": "image/svg+xml",
    ".woff2": "font/woff2",
}
# Nothing from another site can run or load in the page.
POLICY = (
    "default-src 'none'; script-src 'self'; style-src 'self'; font-src 'self';"
    " img-src 'self'; connect-src 'self'; base-uri 'none'; form-action 'none'"
)
SWEEP = 9  # values tried for one setting
MOST_STRATEGIES = 60
MOST_MARKETS = 300  # of a wallet, sent to the page


class Server:
    def __init__(
        self,
        board: Board,
        known: dict[str, type[Strategy]],
        recording: Path,
        folder: Path,
        strategies: Path | None = None,
        demo: bool = False,
    ):
        self.board, self.known, self.recording, self.demo = board, known, recording, demo
        self.runs = folder / "runs"
        self.strategies = str(strategies) if strategies else None
        self.wallets = Wallets(folder / "wallets")
        self.more = services(folder / "more", recording, demo)
        self.pool: ProcessPoolExecutor | None = None
        self._busy = asyncio.Lock()
        self.jobs = Jobs(recording, folder, self.strategies)

    def app(self) -> web.Application:
        app = web.Application(middlewares=[self._guard], client_max_size=20_000)
        app.add_routes(
            [
                web.get("/api/about", self.about),
                web.get("/api/now", self.now),
                web.get("/api/past", self.past),
                web.get("/api/recordings", self.recordings),
                web.post("/api/backtest", self.run_backtest),
                web.post("/api/sweep", self.sweep),
                web.get("/api/replay", self.replay),
                web.get("/api/search", self.search_state),
                web.post("/api/search", self.search),
                web.post("/api/check", self.check),
                web.get("/api/bots", self.bots),
                web.post("/api/bots", self.add_bot),
                web.post("/api/bots/change", self.change_bot),
                web.get("/api/bots/events", self.bot_events),
                web.get("/api/follow", self.follow_report),
                web.get("/api/follow/live", self.follow_live),
                web.get("/api/follow/market", self.follow_market),
                web.get("/api/wallets", self.wallet_list),
                web.post("/api/wallets", self.add_wallet),
                web.get("/api/wallets/{address}", self.wallet),
                web.delete("/api/wallets/{address}", self.remove_wallet),
                web.get("/api/more/{name}", self.more_view),
                web.post("/api/more/{name}", self.more_act),
                web.get("/{name:[a-z0-9_.-]*}", self.file),
            ]
        )
        app.on_startup.append(self._open)
        app.on_cleanup.append(self._close)
        return app

    async def _open(self, app: web.Application) -> None:
        for service in self.more.values():
            await service.open()

    async def _close(self, app: web.Application) -> None:
        await self.jobs.close()
        await self.wallets.close()
        for service in self.more.values():
            await service.close()
        if self.pool:
            self.pool.shutdown(wait=False, cancel_futures=True)

    @web.middleware
    async def _guard(self, request: web.Request, handler) -> web.StreamResponse:
        """Refuse what other websites could send, and turn mistakes into clear answers."""
        host, origin = request.host, request.headers.get("Origin")
        if host.partition(":")[0] not in LOCAL_NAMES or origin not in (None, f"http://{host}"):
            raise web.HTTPForbidden
        if request.method == "POST" and request.content_type != "application/json":
            raise web.HTTPForbidden
        try:
            response = await handler(request)
        except (ValueError, KeyError, TypeError) as problem:
            text = f"Missing: {problem}" if isinstance(problem, KeyError) else str(problem)
            response = web.json_response({"error": text}, status=400)
        response.headers["Cache-Control"] = "no-store"
        response.headers["Content-Security-Policy"] = POLICY
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    async def file(self, request: web.Request) -> web.Response:
        name = request.match_info["name"] or "index.html"
        path = files("updown.web").joinpath("static", name)
        kind = KINDS.get("." + name.rpartition(".")[2])
        if not kind or not path.is_file():
            raise web.HTTPNotFound
        return web.Response(body=path.read_bytes(), content_type=kind)

    # The live markets

    async def about(self, request: web.Request) -> web.Response:
        return web.json_response(
            {
                "version": __version__,
                "demo": self.demo,
                "time": self.board.clock(),
                "recording": len(self.board.series) if self.board.recording else 0,
                "assets": rules.ASSETS,
                "series": [{"asset": a, "minutes": m} for a, m in self.board.series],
                "strategies": [cls.describe() for cls in self.known.values()],
                "groups": GROUPS,
                "more": [{"name": s.name, "title": s.title} for s in self.more.values()],
                "simulator": rust.find() is not None,
                "families": rust.FAMILIES,
                "build": rust.BUILD,
            }
        )

    async def now(self, request: web.Request) -> web.Response:
        asset, minutes = _series(request.query)
        since = int(request.query.get("since", 0))
        board, r = self.board, self.board.current(asset, minutes)
        clock = board.clock
        answer = {
            "time": clock(),
            "speed": clock.speed if isinstance(clock, Clock) else 1,
            "problem": board.problem,
            "recording": len(board.series) if board.recording else 0,
            "market": None,
        }
        if r and r.moment:
            m, moment, book = r.market, r.moment, r.moment.book
            answer["market"] = {
                "slug": m.slug,
                "start": m.start,
                "end": m.end,
                "strike": m.strike,
                "price": moment.price,
                "up": {"bid": book.bid("up"), "ask": book.ask("up")},
                "down": {"bid": book.bid("down"), "ask": book.ask("down")},
                "bids": book.bids("up"),
                "asks": book.asks("up"),
                "fair": r.lines[-1]["fair"] if r.lines else None,
                "lines": [line for line in r.lines if line["time"] >= since],
            }
        bots = [b.state() for b in board.desk.bots if (b.asset, b.minutes) == (asset, minutes)]
        answer["bots"] = [
            {
                "id": b["id"],
                "name": b["strategy"]["name"],
                "preset": b["strategy"]["preset"],
                "mode": b["mode"],
                "status": b["status"],
                "profit": b["strategy"]["profit"],
                "open": b["strategy"]["open"],
            }
            for b in bots
        ]
        return web.json_response(answer)

    async def past(self, request: web.Request) -> web.Response:
        return web.json_response(self.board.results.get(_series(request.query), []))

    # The tests on recorded markets

    async def recordings(self, request: web.Request) -> web.Response:
        store = self.board.store
        return web.json_response(store.series() if store else [])

    def _job(self, data: dict, texts: list[str]) -> backtest.Job:
        asset, minutes = _series(data)
        if not 1 <= len(texts) <= MOST_STRATEGIES:
            raise ValueError(f"Test between 1 and {MOST_STRATEGIES} strategies at once")
        for text in texts:
            strategy = backtest.make(text, self.known)
            if minutes not in strategy.minutes:
                raise ValueError(f"{strategy.name} does not play markets of {minutes} minutes")
        cash = float(data.get("cash", 1000))
        if not 10 <= cash <= 1_000_000:
            raise ValueError("The money must be between 10 and 1000000 dollars")
        first, last = int(data.get("first", 0)), int(data.get("last", 1 << 40))
        path = str(self.recording)
        return backtest.Job(path, asset, minutes, first, last, tuple(texts), cash, self.strategies)

    async def _run(self, work, *args):
        """Heavy work goes to other processes, one request at a time."""
        async with self._busy:
            if self.pool is None:
                self.pool = backtest.new_pool()
            return await asyncio.to_thread(work, *args, self.pool)

    async def run_backtest(self, request: web.Request) -> web.Response:
        data = await _body(request)
        job = self._job(data, [str(t) for t in data["strategies"]])
        return web.json_response(await self._run(backtest.run_many, job))

    async def sweep(self, request: web.Request) -> web.Response:
        """Try several values of one setting."""
        data = await _body(request)
        text, key = str(data["strategy"]), str(data["setting"])
        strategy = backtest.make(text, self.known)
        setting = next((s for s in strategy.settings if s.key == key), None)
        if setting is None:
            raise ValueError(f"{strategy.name} has no setting named {key}")
        values = backtest.values_around(setting, strategy.values[key], SWEEP)
        job = self._job(data, [f"{text},{key}={value:g}" for value in values])
        results = await self._run(backtest.run_many, job)
        kept = ("profit", "checked", "played", "win_rate", "worst_fall")
        rows = [{"value": v, **{k: r[k] for k in kept}} for v, r in zip(values, results)]
        return web.json_response(rows)

    async def replay(self, request: web.Request) -> web.Response:
        q = request.query
        asset, minutes = _series(q)
        args = (str(self.recording), asset, minutes, int(q["start"]), q["strategy"])
        cash = float(q.get("cash", 1000))

        def work(pool):
            return pool.submit(backtest.replay_from, *args, cash, self.strategies).result()

        told = await self._run(work)
        if told is None:
            raise web.HTTPNotFound
        return web.json_response(told)

    # Many settings at once, and whether a result is luck

    async def search_state(self, request: web.Request) -> web.Response:
        return web.json_response(self.jobs.state())

    async def search(self, request: web.Request) -> web.Response:
        data = await _body(request)
        if data.get("action") == "stop":
            self.jobs.stop()
        elif data.get("action") == "start":
            job = self._job(data, [str(data["strategy"])])
            vary = data.get("vary")
            if vary is not None:
                vary = [str(word) for word in vary]
                if not vary:
                    raise ValueError("Choose at least one setting to vary")
            await self.jobs.start(job, int(data.get("tries", 500)), vary)
        else:
            raise ValueError("Say start or stop")
        return web.json_response(self.jobs.state())

    async def check(self, request: web.Request) -> web.Response:
        data = await _body(request)
        job = self._job(data, [str(data["strategy"])])
        start = backtest.make(job.strategies[0], self.known)
        return web.json_response(await self.jobs.check(job, start))

    # The bots

    async def bots(self, request: web.Request) -> web.Response:
        outside = await asyncio.to_thread(runs.states, self.runs)
        return _packed([b.state() for b in self.board.desk.bots] + outside)

    async def add_bot(self, request: web.Request) -> web.Response:
        data = await _body(request)
        asset, minutes = _series(data)
        if data.get("kind") == "making":
            if self.demo:
                raise ValueError("The simulator needs the live markets, not the demo")
            family = str(data.get("family", ""))
            pid = rust.start_simulator(self.runs, asset, minutes, family)
            return web.json_response({"pid": pid})
        if (asset, minutes) not in self.board.series:
            raise ValueError(f"updown does not follow {asset} {minutes} minutes now")
        cash = float(data.get("cash", 1000))
        bot = self.board.desk.add(str(data["strategy"]), asset, minutes, cash)
        return web.json_response(bot.state())

    async def change_bot(self, request: web.Request) -> web.Response:
        """Pause, resume or remove a paper bot, or ask another program to stop."""
        data = await _body(request)
        name, action = str(data["id"]), data["action"]
        if not name.startswith("paper-"):
            if action != "stop":
                raise ValueError("This bot can only be stopped from here")
            runs.ask_to_stop(self.runs, name.rpartition("/")[0])
            return web.json_response({"done": True})
        desk = self.board.desk
        bot = desk.get(int(name.removeprefix("paper-")))
        if bot is None or action not in ("pause", "resume", "remove"):
            raise ValueError("No such bot")
        if action == "remove":
            desk.remove(bot.number)
        else:
            bot.paused = action == "pause"
            desk.save()
        return web.json_response({"done": True})

    async def bot_events(self, request: web.Request) -> web.Response:
        name = request.query["id"]
        if name.startswith("paper-"):
            bot = self.board.desk.get(int(name.removeprefix("paper-")))
            return web.json_response(list(bot.events) if bot else [])
        run, _, strategy = name.rpartition("/")
        return web.json_response(await asyncio.to_thread(runs.events, self.runs, run, strategy))

    # One bot in detail

    def _paper(self, name: str):
        """The paper bot of the page with this name, or None for a bot of another program."""
        if not name.startswith("paper-"):
            return None
        bot = self.board.desk.get(int(name.removeprefix("paper-")))
        if bot is None:
            raise ValueError("No such bot")
        return bot

    async def follow_report(self, request: web.Request) -> web.Response:
        name = request.query["id"]
        bot = self._paper(name)
        if bot:
            found = follow.paper_report(bot, self.board.clock())
        else:
            found = await asyncio.to_thread(follow.outside_report, self.runs, name)
        return _packed(found)

    async def follow_live(self, request: web.Request) -> web.Response:
        name = request.query["id"]
        bot = self._paper(name)
        if bot:
            return _packed(follow.paper_live(bot, self.board))
        return _packed(await asyncio.to_thread(follow.outside_live, self.runs, name, self.board))

    async def follow_market(self, request: web.Request) -> web.Response:
        name, slug = request.query["id"], request.query["market"]
        bot = self._paper(name)
        if bot:
            events = list(bot.events)
            args = (slug, events, [], self.recording, self.board)
            found = await asyncio.to_thread(follow.market_replay, *args)
        else:
            args = (self.runs, name, slug, self.recording, self.board)
            found = await asyncio.to_thread(follow.outside_replay, *args)
        if found is None:
            raise web.HTTPNotFound
        return _packed(found)

    # The wallets

    async def wallet_list(self, request: web.Request) -> web.Response:
        """The analyses running or failed now, then the finished ones."""
        jobs = [job for job in self.wallets.jobs() if job["state"] != "done"]
        saved = await asyncio.to_thread(self.wallets.list)
        return web.json_response({"jobs": jobs, "wallets": saved})

    async def add_wallet(self, request: web.Request) -> web.Response:
        data = await _body(request)
        return web.json_response(self.wallets.add(str(data["address"])))

    async def wallet(self, request: web.Request) -> web.Response:
        found = await asyncio.to_thread(self.wallets.read, request.match_info["address"])
        if found is None:
            raise web.HTTPNotFound
        # The page shows the latest markets, and never each trade.
        found = {k: v for k, v in found.items() if k not in ("fills", "fill_columns")}
        found["markets"] = found["markets"][:MOST_MARKETS]
        response = web.json_response(found)
        response.enable_compression()
        return response

    async def remove_wallet(self, request: web.Request) -> web.Response:
        await asyncio.to_thread(self.wallets.delete, request.match_info["address"])
        return web.json_response({"done": True})

    # The extra pages

    def _service(self, request: web.Request):
        service = self.more.get(request.match_info["name"])
        if service is None:
            raise web.HTTPNotFound
        return service

    async def more_view(self, request: web.Request) -> web.Response:
        service = self._service(request)
        response = web.json_response(service.state(request.query))
        response.enable_compression()
        return response

    async def more_act(self, request: web.Request) -> web.Response:
        service, data = self._service(request), await _body(request)
        action = data.get("action")
        if action == "start":
            await service.start()
        elif action == "stop":
            await service.stop()
        else:
            return web.json_response(await service.act(data))
        return web.json_response({"done": True})


def _packed(data) -> web.Response:
    response = web.json_response(data)
    response.enable_compression()
    return response


async def _body(request: web.Request) -> dict:
    try:
        data = await request.json()
    except json.JSONDecodeError:
        data = None
    if not isinstance(data, dict):
        raise ValueError("The request is not valid")
    return data


def _series(data) -> tuple[str, int]:
    asset, minutes = str(data["asset"]), int(data["minutes"])
    if asset not in rules.ASSETS or minutes not in rules.MINUTES:
        raise ValueError(f"No market for {asset} {minutes} minutes")
    return asset, minutes


async def serve(server: Server, port: int) -> web.AppRunner:
    runner = web.AppRunner(server.app(), access_log=None)
    await runner.setup()
    await web.TCPSite(runner, "127.0.0.1", port).start()
    return runner
