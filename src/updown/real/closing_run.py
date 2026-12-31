"""`updown closing`: the checks, the live prices, the files of the bot, and the stop."""

from __future__ import annotations

import argparse
import asyncio
import getpass
import logging
import os
from collections.abc import Awaitable
from pathlib import Path

import aiohttp

from updown import rules
from updown.fair import Prices
from updown.feeds.coins import Oracle
from updown.market import Market
from updown.real.closing import NAME, Closing
from updown.real.closing_rules import Rules
from updown.real.closing_web import Web
from updown.real.exchange import Keys, Polymarket
from updown.real.ledger import Ledger, Limits, Lock
from updown.real.session import at_a_terminal, check_account, check_region, confirm, recover
from updown.real.trader import RealTrader
from updown.runs import Journal
from updown.strategies.base import Strategy

log = logging.getLogger("updown.real")
ABOUT = (
    "Just before the end, when the final average is known, leaves one purchase waiting on "
    "the side that has won. Each share it gets is worth one dollar."
)


class Restored(Strategy):
    """Only there to count what an earlier run left open."""

    id = NAME
    name = "Closing bid"
    makes_pairs = False

    def decide(self, view):
        return None


def rules_of(args: argparse.Namespace) -> Rules:
    return Rules(args.capital, args.price, args.max_price, args.margin, args.hold, args.after)


def settings_of(wanted: Rules, series: list) -> dict:
    return {
        "markets": " ".join(f"{asset}-{minutes}" for asset, minutes in series),
        "capital": wanted.capital,
        "price": wanted.price,
        "highest_price": wanted.highest,
        "smallest_margin_in_bp": wanted.margin,
        "cancelled_seconds_after_the_end": wanted.hold,
        "placed_seconds_after_the_end": wanted.after,
    }


def _shown(market: Market) -> dict:
    return {
        "slug": market.slug, "asset": market.asset, "minutes": market.minutes,
        "start": market.start * 1000, "end": market.end * 1000,
    }  # fmt: skip


def state(closing: Closing, series: list, status: str, reason: str) -> dict:
    now = closing.clock()
    ticks = [max(prices.oracle) for prices in closing.prices.values() if prices.oracle]
    playing = [m for m in closing.playing.values() if m.end > now]
    market = min(playing, key=lambda m: m.end) if playing else None
    bids = closing.bids.values()
    if status == "running" and closing.halted:
        status, reason = "halted", closing.halted
    strategy = {
        "id": NAME,
        "name": Restored.name,
        "about": ABOUT,
        "kind": "price",
        "settings": settings_of(closing.rules, series),
        "cash": round(closing.cash, 2),
        "profit": round(closing.profit, 4),
        "fees": round(closing.fees, 4),
        "trades": closing.trades,
        "won": closing.won,
        "lost": closing.lost,
        "open": [],
        "orders": [
            {"side": b["side"], "action": "buy", "price": b["price"], "shares": b["shares"]}
            for b in bids
        ],
        "curve": [[round(at * 1000), round(value, 4)] for at, value in closing.curve[-300:]],
    }
    return {
        "mode": "real" if closing.real else "paper",
        "status": status,
        "reason": reason or None,
        "asset": series[0][0],
        "minutes": series[0][1],
        "market": _shown(market) if market else None,
        "feeds": {"oracle": round((now - max(ticks)) * 1000)} if ticks else {},
        "limits": closing.ledger.used(),
        "strategies": [strategy],
    }


async def run(closing: Closing, series: list, journal: Journal, feed: Awaitable) -> None:
    """Play every market of the series until it is stopped. Nothing is left waiting."""

    def write(event: dict) -> None:
        journal.event(**{**event, "time": round(event["time"] * 1000)})
        words = [event["market"], event["kind"], event.get("side"), event.get("text")]
        log.info("%s", " ".join(str(word) for word in words if word))

    closing.on_event = write
    listening = asyncio.ensure_future(feed)
    tasks = [asyncio.create_task(closing.follow(*one)) for one in series]
    reason = "Stopped from the terminal"
    try:
        while True:
            journal.state(**state(closing, series, "running", ""))
            if journal.asked_to_stop():
                reason = "Stopped from the page"
                break
            if closing.halted and not closing.bids:
                reason = closing.halted
                break
            done, _ = await asyncio.wait(
                [listening, *tasks], timeout=0, return_when=asyncio.FIRST_COMPLETED
            )
            if done:
                reason = "The live data stopped"
                break
            await closing.pause(1.0)
    finally:
        for task in tasks:
            task.cancel()  # each one takes its bid out of the book before it ends
        await asyncio.gather(*tasks, return_exceptions=True)
        listening.cancel()
        status = "halted" if closing.halted else "stopped"
        journal.state(**state(closing, series, status, reason))


def summary(closing: Closing, series: list, dollars: float) -> list[str]:
    wanted, most = closing.rules, closing.ledger.limits
    markets = ", ".join(f"{rules.ASSETS[asset]} {minutes} minutes" for asset, minutes in series)
    when = f"{wanted.after:g} s after the end" if wanted.after else "just before the end"
    return [
        f"Closing bid on {markets}",
        f"Settings   ${wanted.capital:g} per round, shared between the markets, at "
        f"${wanted.price:g} to ${wanted.highest:g} a share, margin {wanted.margin:g} bp",
        f"           placed {when}, cancelled {wanted.hold:g} s after the end",
        f"Money      ${dollars:.2f}",
        f"Limits     ${most.order:g} per order, ${most.market:g} per market, "
        f"${most.day:g} per day, ${most.loss:g} lost per day",
        f"Today      ${closing.ledger.spent:.2f} spent, ${closing.ledger.lost:.2f} lost",
    ]


def command(args: argparse.Namespace) -> int:
    wanted, series = rules_of(args), list(dict.fromkeys(args.market))
    limits = Limits(args.max_order, args.max_market, args.max_day, args.max_loss)
    data = Path(args.data)
    if not args.real:
        folder = data / "rehearsal" / "closing"
        asyncio.run(_start(args, wanted, series, limits, folder, None))
        return 0
    if not at_a_terminal():
        raise ValueError("Real money has to be started by hand, in a terminal")
    lock = Lock(data / "real" / "lock")
    try:
        exchange = Polymarket(Keys.read(dict(os.environ), getpass.getpass))
        asyncio.run(_start(args, wanted, series, limits, data / "real", exchange))
    finally:
        lock.release()
    return 0


async def _start(args, wanted: Rules, series: list, limits: Limits, folder: Path, exchange):
    ledger = Ledger(folder / "ledger.json", limits)
    prices = {asset: Prices() for asset, _ in series}
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=10)) as session:
        if exchange:
            await check_region(session)
            dollars = await check_account(exchange)
        else:
            dollars = wanted.capital
            ledger.markets.clear()  # nothing was ever sent
        closing = Closing(wanted, len(series), exchange, ledger, Web(session), prices, dollars)
        lines = summary(closing, series, dollars)
        if exchange:
            confirm(input, [*lines, "The bid waits in the book until it is cancelled."])
            # What an earlier run left open: cancel its bids and count what they bought.
            earlier = RealTrader(Restored(), dollars, exchange, ledger)
            await recover(earlier, session)
        else:
            print("\n".join([*lines, "On paper: no order is sent. Add --real to change that."]))
        journal = Journal(Path(args.data) / "runs", "live")
        print("Started. Ctrl+C to stop. Follow it on the Bots page of `updown run`.")
        await run(closing, series, journal, Oracle(prices).run())
