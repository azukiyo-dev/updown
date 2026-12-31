"""Command line: updown <command>."""

from __future__ import annotations

import argparse
import asyncio
import getpass
import logging
import os
import sys
import tempfile
from pathlib import Path

import aiohttp

from updown import __version__, demo, rules, terminal
from updown.backtest import run
from updown.board import Board
from updown.desk import Desk
from updown.engine import SMALLEST_STAKE
from updown.live import Live
from updown.real import commands as pair_commands
from updown.real.exchange import Keys, Polymarket, Rehearsal
from updown.real.ledger import Ledger, Limits, Lock
from updown.real.session import (
    Session,
    at_a_terminal,
    check_account,
    check_region,
    confirm,
    summary,
)
from updown.real.trader import RealTrader
from updown.runs import Journal
from updown.search import commands as search_commands
from updown.store import Store
from updown.strategies import load, make
from updown.web.server import Server, serve

PORT = 8780
ALL_SERIES = [("btc", 5), ("btc", 15), ("eth", 5), ("eth", 15)]
ALL_SERIES += [(asset, 5) for asset in ("sol", "xrp", "doge", "bnb", "hype")]
DEMO_BOTS = (
    "fair-price:Five orders",
    "fair-price:Many small orders",
    "sudden-drop:Original",
    "late-shots:Original",
)
DEMO_FIRST = 86400  # the show starts one day after the beginning of the recording


def series(text: str) -> tuple[str, int]:
    asset, _, minutes = text.lower().partition("-")
    if asset not in rules.ASSETS or minutes not in ("5", "15"):
        raise argparse.ArgumentTypeError(f"{text} is not a market, write for example btc-5")
    return asset, int(minutes)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="updown", description="Watch, record and test the Up or Down markets of Polymarket."
    )
    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_subparsers(dest="command", required=True, metavar="command")

    page = argparse.ArgumentParser(add_help=False)
    page.add_argument("--port", type=int, default=PORT, help="default: %(default)s")
    page.add_argument(
        "--strategies", default="strategies", metavar="FOLDER", help="your own strategies"
    )
    data = argparse.ArgumentParser(add_help=False)
    data.add_argument("--data", default="data", metavar="FOLDER", help="default: %(default)s")

    run_command = commands.add_parser(
        "run", parents=[page, data], help="follow the live markets and open the page"
    )
    run_command.add_argument(
        "--markets",
        nargs="+",
        type=series,
        default=ALL_SERIES,
        metavar="MARKET",
        help="for example btc-5 eth-15, all of them by default",
    )
    run_command.add_argument("--no-record", action="store_true", help="do not keep the markets")

    show = commands.add_parser("demo", parents=[page], help="try the page with a real recording")
    show.add_argument("--speed", type=float, default=1.0, help="how fast it plays")

    trade = commands.add_parser(
        "trade", parents=[data], help="let one strategy play alone, on paper or with real money"
    )
    trade.add_argument("strategy", help="for example fair-price or fair-price,edge=0.08")
    trade.add_argument("--market", type=series, default=("btc", 5), help="default: btc-5")
    trade.add_argument("--max-order", type=float, required=True, metavar="$", help="in one order")
    trade.add_argument("--max-market", type=float, required=True, metavar="$", help="in one market")
    trade.add_argument("--max-day", type=float, required=True, metavar="$", help="in one day")
    trade.add_argument("--max-loss", type=float, required=True, metavar="$", help="lost in one day")
    trade.add_argument("--real", action="store_true", help="send real orders")
    trade.add_argument("--money", type=float, metavar="$", help="play with this, not all you have")
    trade.add_argument("--strategies", default="strategies", metavar="FOLDER")
    trade.add_argument("--plain", action="store_true", help="print lines, without the live screen")

    test = commands.add_parser(
        "backtest", parents=[data], help="play strategies on the recorded markets"
    )
    test.add_argument("strategy", nargs="+", help="for example fair-price or fair-price,edge=0.08")
    test.add_argument("--market", type=series, default=("btc", 5), help="default: btc-5")
    test.add_argument("--cash", type=float, default=1000, help="default: %(default)s")
    test.add_argument("--demo", action="store_true", help="use the recording of the demo")
    test.add_argument(
        "--delay",
        type=float,
        default=rules.ORDER_DELAY,
        metavar="SECONDS",
        help="time an order takes to arrive, default: %(default)s",
    )
    test.add_argument("--strategies", default="strategies", metavar="FOLDER")

    listing = commands.add_parser("strategies", help="list the strategies and their settings")
    listing.add_argument("--strategies", default="strategies", metavar="FOLDER")

    named = {"run": run_live, "demo": run_demo, "trade": run_trade}
    named |= {"backtest": run_backtest, "strategies": tell}
    for name, function in named.items():
        commands.choices[name].set_defaults(work=function)
    for module in (search_commands, pair_commands):
        module.add(commands, data)
    return parser


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    args = build_parser().parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%H:%M:%S")
    try:
        return args.work(args)
    except KeyboardInterrupt:
        print("Stopped.")
        return 0
    except (OSError, ValueError) as problem:
        print(problem, file=sys.stderr)
        return 1


def _own(folder: str) -> Path | None:
    path = Path(folder)
    return path if path.is_dir() else None


def run_live(args: argparse.Namespace) -> int:
    folder, own = Path(args.data), _own(args.strategies)
    known = load(own)
    path = folder / "updown.db"
    store = Store(path)
    board = Board(args.markets, Desk(folder / "paper.json", known), store)
    for asset, minutes in args.markets:
        recent = store.markets(asset, minutes, limit=24)
        if recent:
            board.remember(list(store.tapes(asset, minutes, recent[-1].start)))
    board.recording = not args.no_record
    server = Server(board, known, path, folder, own)
    asyncio.run(_stay(server, args.port, Live(board).run()))
    return 0


def run_demo(args: argparse.Namespace) -> int:
    if not 0.1 <= args.speed <= 60:
        raise ValueError("The speed must be between 0.1 and 60")
    own = _own(args.strategies)
    known = load(own)
    with tempfile.TemporaryDirectory(prefix="updown-demo-", ignore_cleanup_errors=True) as name:
        folder = Path(name)
        print("Preparing the demo, a few seconds...")
        path = demo.unpack(folder)
        store = Store(path, read_only=True)
        found = store.series()[0]
        market = (found["asset"], found["minutes"])
        first = found["first"] + DEMO_FIRST
        clock = demo.Clock(first, args.speed)
        desk = Desk(folder / "paper.json", known, clock)
        for text in DEMO_BOTS:
            desk.add(text, *market)
        board = Board([market], desk, store, clock)
        board.recording = False
        show = demo.Show(board, store, market, first)
        show.prepare(folder / "wallets")
        try:
            server = Server(board, known, path, folder, own, demo=True)
            asyncio.run(_stay(server, args.port, show.run()))
        finally:
            store.close()
    return 0


async def _stay(server: Server, port: int, job) -> None:
    runner = await serve(server, port)
    print(f"Open http://localhost:{port} in your browser. Ctrl+C to stop.")
    try:
        await job
    finally:
        await runner.cleanup()


def run_trade(args: argparse.Namespace) -> int:
    limits = Limits(args.max_order, args.max_market, args.max_day, args.max_loss)
    strategy = make(args.strategy, load(_own(args.strategies)))
    if args.market[1] not in strategy.minutes:
        raise ValueError(f"{strategy.name} does not play markets of {args.market[1]} minutes")
    if args.money is not None and not args.money >= SMALLEST_STAKE:
        raise ValueError(f"The money must be at least {SMALLEST_STAKE} dollars")
    folder = Path(args.data) / ("real" if args.real else "rehearsal")
    if not args.real:
        asyncio.run(_trade(args, strategy, limits, folder, Rehearsal(args.money or 1000.0)))
        return 0
    if not at_a_terminal():
        raise ValueError("Real money has to be started by hand, in a terminal")
    lock = Lock(folder / "lock")
    try:
        exchange = Polymarket(Keys.read(dict(os.environ), getpass.getpass))
        asyncio.run(_trade(args, strategy, limits, folder, exchange))
    finally:
        lock.release()
    return 0


async def _trade(args, strategy, limits: Limits, folder: Path, exchange) -> None:
    ledger = Ledger(folder / "ledger.json", limits)
    if args.real:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=10)) as session:
            await check_region(session)
        dollars = await check_account(exchange)
    else:
        dollars, _ = await exchange.money()
    trader = RealTrader(strategy, min(dollars, args.money or dollars), exchange, ledger)
    lines = summary(trader, args.market, trader.cash)
    if args.real:
        confirm(input, lines)
    else:
        print("\n".join([*lines, "On paper: no order is sent. Add --real to change that."]))
    journal = Journal(Path(args.data) / "runs", "live")
    print("Started. Ctrl+C to stop. Follow it on the Bots page of `updown run`.")
    session = Session(trader, args.market, journal, args.real)
    screen = terminal.Screen(session, wallet=dollars if args.real else None)
    if args.plain or not screen.usable():
        await session.run()
        return
    with screen:
        await screen.during(session.run())


def run_backtest(args: argparse.Namespace) -> int:
    known = load(_own(args.strategies))
    strategies = [make(text, known) for text in args.strategy]
    with tempfile.TemporaryDirectory(prefix="updown-", ignore_cleanup_errors=True) as name:
        path = demo.unpack(Path(name)) if args.demo else Path(args.data) / "updown.db"
        if not path.exists():
            raise ValueError("Nothing is recorded yet. Start `updown run`, or add --demo.")
        store = Store(path, read_only=True)
        try:
            others = any(s.all_coins() for s in strategies)
            tapes = store.tapes(*args.market, others=others)
            results = run(tapes, strategies, args.cash, delay=args.delay)
        finally:
            store.close()
    if not results[0].seen:
        raise ValueError("No recorded market of this kind")
    print(f"{results[0].seen} markets")
    for result in results:
        s = result.summary()
        name = s["name"] + (f" ({s['preset']})" if s["preset"] else "")
        rate = f"{s['win_rate']:.0%} won" if s["played"] else "no trade"
        print(f"  {name:42} {s['profit']:+10.2f} $   {s['played']:4} played   {rate}")
    return 0


def tell(args: argparse.Namespace) -> int:
    for cls in load(_own(args.strategies)).values():
        print(f"{cls.id}\n  {cls.about}")
        for setting in cls.settings:
            print(f"    {setting.key} = {setting.value:g}  {setting.label} {setting.unit}".rstrip())
        if cls.presets:
            print("    presets: " + ", ".join(cls.presets))
        print()
    return 0
