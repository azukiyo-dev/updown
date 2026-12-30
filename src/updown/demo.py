"""Play recorded markets as if they were live. Works without a connection."""

from __future__ import annotations

import asyncio
import gzip
import shutil
import time
from datetime import datetime, timezone
from pathlib import Path

from updown.backtest import STRIKE_DELAY, events, play
from updown.board import BEAT, Board
from updown.market import Book, Market
from updown.rules import ASSETS, FEE
from updown.store import Store
from updown.tape import Tape
from updown.wallets import analysis
from updown.wallets.store import Store as WalletStore

EXAMPLE = f"0x{1:040x}"  # not the address of anybody
PACKED = Path(__file__).with_name("demo.db.gz")


def unpack(folder: Path) -> Path:
    """The recording that comes with updown, ready to be read."""
    path = folder / "demo.db"
    if not path.exists() or path.stat().st_mtime < PACKED.stat().st_mtime:
        folder.mkdir(parents=True, exist_ok=True)
        with gzip.open(PACKED) as packed, path.with_suffix(".tmp").open("wb") as fresh:
            shutil.copyfileobj(packed, fresh)
        path.with_suffix(".tmp").replace(path)
    return path


class Clock:
    """A clock set in the past, that can run faster."""

    def __init__(self, start: float, speed: float = 1.0):
        self.start, self.speed, self.zero = start, speed, time.monotonic()

    def set(self, now: float) -> None:
        self.start, self.zero = now, time.monotonic()

    def __call__(self) -> float:
        return self.start + (time.monotonic() - self.zero) * self.speed


class _Recorded:
    """Looks like a LiveBook, but the books come from a tape."""

    def __init__(self):
        self.last = Book()
        self.trades: list = []

    def book(self) -> Book:
        return self.last


def _both(first, second):
    def tell(event: dict) -> None:
        first(event)
        second(event)

    return tell


def add_example(folder: Path, orders: list[dict], markets: list[Market]) -> None:
    """Show the orders of the paper bots as if they were those of a wallet."""
    trades, infos = [], {}
    for m in markets:
        infos[m.slug] = {
            "cid": m.slug, "slug": m.slug, "question": title(m), "outcomes": ["Up", "Down"],
            "category": "crypto", "family": f"{m.asset}_{m.minutes}m", "asset": m.asset,
            "start_ts": m.start, "end_ts": m.end, "fee_rate": FEE, "fee_exponent": 1.0,
            "rebate_rate": 0.2, "winner": ["up", "down"].index(m.winner), "source": "demo",
        }  # fmt: skip
    for number, order in enumerate(o for o in orders if o["kind"] == "fill"):
        outcome = ["up", "down"].index(order["side"])
        trades.append(
            {
                "transactionHash": f"0x{number}", "asset": f"{order['market']}-{outcome}",
                "timestamp": int(order["time"]), "size": order["shares"], "price": order["price"],
                "side": order["action"].upper(), "conditionId": order["market"],
                "outcomeIndex": outcome, "slug": order["market"], "name": "Example of the demo",
                "title": infos[order["market"]]["question"], "role": "taker",
            }
        )  # fmt: skip
    if trades:
        result = analysis.build(EXAMPLE, trades, [], infos, now=markets[-1].end + 60)
        WalletStore(folder).add(EXAMPLE, result, {"trades": trades})


def title(m: Market) -> str:
    start = datetime.fromtimestamp(m.start, timezone.utc)
    end = datetime.fromtimestamp(m.end, timezone.utc)
    return f"{ASSETS[m.asset]} Up or Down, {start:%b} {start.day}, {start:%H:%M} to {end:%H:%M} UTC"


class Show:
    """Plays one series of a recording, one market after the other."""

    def __init__(self, board: Board, store: Store, series: tuple[str, int], first: int):
        self.board, self.store, self.series, self.first = board, store, series, first

    def prepare(self, wallets: Path) -> None:
        """Start with the day before already played, by the paper bots too."""
        asset, minutes = self.series
        before = list(self.store.tapes(asset, minutes, self.first - 86400, self.first - 1))
        traders = [bot.trader for bot in self.board.desk.bots]
        orders: list[dict] = []
        for trader in traders[1:]:
            trader.on_event = _both(trader.on_event, orders.append)
        for tape in before:
            play(tape, traders, self.board.prices[asset])
            for trader in traders:
                trader.settle(tape.market, tape.market.end)
        self.board.remember(before)
        add_example(wallets, orders, [tape.market for tape in before])

    async def run(self) -> None:
        asset, minutes = self.series
        while True:
            self.board.clock.set(self.first - 2)
            for tape in self.store.tapes(asset, minutes, self.first):
                await self._play(tape)
            self.board.rounds.clear()

    async def _until(self, moment: float) -> None:
        clock, beat = self.board.clock, 0.0
        while moment > clock():
            if clock() - beat >= BEAT:
                beat = clock()
                self.board.beat()
            await asyncio.sleep(min(0.05, max(0.001, (moment - clock()) / clock.speed)))

    async def _play(self, tape: Tape) -> None:
        m, prices = tape.market, self.board.prices[tape.market.asset]
        await self._until(m.start)
        market = Market(m.asset, m.minutes, m.start, condition=m.condition)
        source = _Recorded()
        r = self.board.open(market, source)
        r.complete = False
        for at, kind, value in events(tape):
            await self._until(at)
            if kind == 0:
                prices.add_oracle(*value)
            elif kind == 1:
                prices.add_binance(at, value)
            else:
                source.last = value
            if market.strike is None and at >= m.start + STRIKE_DELAY:
                market.strike = m.strike
        market.strike, market.close = m.strike, m.close
        self.board.finish(r, m.winner)
