"""The commands `updown search` and `updown check`."""

from __future__ import annotations

import argparse
import sys
import tempfile
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from updown import backtest, demo
from updown.search import luck, report
from updown.search.check import check, verify
from updown.search.find import ORDERS, SEARCH, Plan, Search, holds
from updown.strategies import load, make

QUIET = 10  # seconds between two lines of progress when the output is not a terminal


def add(commands: argparse._SubParsersAction, data: argparse.ArgumentParser) -> None:
    both = argparse.ArgumentParser(add_help=False)
    both.add_argument("--market", type=_series, default=("btc", 5), help="default: btc-5")
    both.add_argument("--cash", type=float, default=1000, help="default: %(default)s")
    both.add_argument("--demo", action="store_true", help="use the recording of the demo")
    both.add_argument("--strategies", default="strategies", metavar="FOLDER")
    both.add_argument(
        "--days", choices=["weekday", "weekend"], help="only the markets of these days, in UTC"
    )
    both.add_argument("--hours", metavar="A-B", help="only the markets of these hours, in UTC")
    both.add_argument(
        "--workers", type=int, default=backtest.workers(), help="processes, default: %(default)s"
    )

    search = commands.add_parser(
        "search", parents=[data, both], help="try many settings of a strategy and keep the best"
    )
    search.add_argument("strategy", help="for example fair-price or fair-price:15 minutes")
    search.add_argument(
        "--vary",
        nargs="+",
        action="extend",
        metavar="NAME=VALUES",
        help="for example edge=0.02:0.2:0.02 orders=1,5,10, or a name alone for values around"
        " the current one; by default every setting but the size of the orders, and of those in"
        " a section only the ones turned on",
    )
    search.add_argument(
        "--tries", type=int, default=1000, help="most combinations, default: %(default)s"
    )
    search.add_argument(
        "--seed", type=int, default=0, help="draws the same ones again, default: %(default)s"
    )
    search.add_argument(
        "--split",
        type=float,
        default=SEARCH,
        help="share of the markets used to search, default: %(default)s",
    )
    search.add_argument(
        "--by",
        choices=ORDERS,
        default="profit",
        help="what orders the results, on the search part: profit, growth per market, the"
        " worse of its two halves (steady), growth for the fall (calmar), the smallest fall,"
        " or a mix of these; default: %(default)s",
    )
    search.add_argument(
        "--no-drop", action="store_true", help="play every combination on every market"
    )
    search.add_argument("--top", type=int, default=10, help="results shown, default: %(default)s")
    search.add_argument(
        "--check",
        type=_count,
        default=10,
        metavar="N",
        help="best results to test like `updown check`, or all; default: %(default)s",
    )
    search.set_defaults(work=run_search)

    test = commands.add_parser(
        "check", parents=[data, both], help="test that a result is not just luck"
    )
    test.add_argument("strategy", help="for example fair-price,edge=0.08")
    test.add_argument(
        "--draws",
        type=int,
        default=luck.DRAWS,
        help="random redraws of the markets, default: %(default)s",
    )
    test.set_defaults(work=run_check)


def _series(text: str) -> tuple[str, int]:
    from updown.cli import series  # cli imports this module

    return series(text)


def _count(text: str) -> int | None:
    if text == "all":
        return None
    if not text.isdigit():
        raise argparse.ArgumentTypeError("write a number or all")
    return int(text)


@contextmanager
def _recording(args: argparse.Namespace) -> Iterator[str]:
    with tempfile.TemporaryDirectory(prefix="updown-", ignore_cleanup_errors=True) as name:
        path = demo.unpack(Path(name)) if args.demo else Path(args.data) / "updown.db"
        if not path.exists():
            raise ValueError("Nothing is recorded yet. Start `updown run`, or add --demo.")
        yield str(path)


@contextmanager
def _processes(args: argparse.Namespace) -> Iterator[tuple]:
    """A pool of processes and how many to use, or none for one."""
    count = max(1, min(args.workers, backtest.workers()))
    if count == 1:
        yield None, 1
        return
    pool = backtest.new_pool()
    try:
        yield pool, count
    finally:
        pool.shutdown(wait=False, cancel_futures=True)


def _own(folder: str) -> str | None:
    return folder if Path(folder).is_dir() else None


def _again(args: argparse.Namespace, strategy: str) -> str:
    """The command that checks one result."""
    asset, minutes = args.market
    words = ["updown", "check", f'"{strategy}"' if " " in strategy else strategy]
    if args.market != ("btc", 5):
        words += ["--market", f"{asset}-{minutes}"]
    if args.demo:
        words.append("--demo")
    elif args.data != "data":
        words += ["--data", args.data]
    return " ".join(words)


class _Progress:
    def __init__(self):
        self.live, self.last = sys.stdout.isatty(), 0.0

    def __call__(self, search: Search) -> None:
        if search.done == search.total:
            return  # end() writes the last line
        if self.live:
            print(f"\r{report.progress(search):<100}", end="", flush=True)
        elif time.monotonic() - self.last >= QUIET:
            self.last = time.monotonic()
            print(report.progress(search), flush=True)

    def end(self, search: Search) -> None:
        print(f"\r{report.progress(search):<100}" if self.live else report.progress(search))


def run_search(args: argparse.Namespace) -> int:
    with _recording(args) as path:
        search = Search(
            Plan(
                path,
                *args.market,
                args.strategy,
                args.cash,
                _own(args.strategies),
                args.vary,
                args.tries,
                args.seed,
                args.split,
                args.by,
                not args.no_drop,
                args.days,
                args.hours,
            )  # fmt: skip
        )
        asset, minutes = args.market
        checked = search.markets_checked
        print(
            f"{len(search.starts)} markets of {asset} {minutes} min: the first"
            f" {search.markets_searched} to search, the last {checked} to check."
        )
        drawn = f" of {search.space:,}, drawn with seed {args.seed}"
        print(f"{search.total:,} combinations{drawn if search.total < search.space else ''}.")
        out = report.new_file(search, Path(args.data) / "searches")
        with _processes(args) as (pool, workers):
            shown = _Progress()
            try:
                search.run(pool, workers, shown)
            finally:
                shown.end(search)
                if search.done:
                    report.save(search, out)
            if search.stopped:
                print(f"Stopped after {search.done:,} of {search.total:,}.")
            if not search.rows:
                print("Nothing was finished, so there is nothing to show.")
                return 0
            print(f"Took {report.duration(search.seconds)}.\n")
            print("\n".join(report.table(search, args.top)))
            _summary(search)
            tested = []
            if args.check != 0 and checked and not search.stopped:
                print("\nTesting the best ones that made money on both parts...")
                tested = verify(search, args.check, pool, workers)
                _verdicts(args, search, tested)
        if tested:
            report.save(search, out)
    print(f"\nEvery result is in {out}")
    return 0


def _summary(search: Search) -> None:
    both = [r for r in search.rows if r.search.profit > 0 and r.check.profit > 0]
    if search.markets_checked:
        print(f"{len(both):,} of the {len(search.rows):,} played to the end made money on both.")
        first = next((r for r, _ in search.best(100) if holds(r, search.cash) == "yes"), None)
        if first is None:
            print("None of the best 100 holds on the last part.")
        else:
            print(f"First in this order that also holds: {search.text(first)}")


def _verdicts(args: argparse.Namespace, search: Search, tested: list) -> None:
    if not tested:
        print("None made money on both parts.")
        return
    print("\n".join(report.checked_table(search, tested)))
    good = next((r for r in tested if r.checks["passes"] == "yes"), None)
    if good is None:
        print("None of them passes every test.")
    else:
        print(f"Best that passes every test: {search.text(good)}")
        print(f"  See it in detail: {_again(args, search.text(good))}")
    print(
        "These tests use all the markets, the searched ones too: the more settings you try,"
        " the more one of them looks good by luck."
    )


def run_check(args: argparse.Namespace) -> int:
    if not 100 <= args.draws <= 1_000_000:
        raise ValueError("Use between 100 and 1000000 draws")
    folder = _own(args.strategies)
    start = make(args.strategy, load(folder))
    asset, minutes = args.market
    if minutes not in start.minutes:
        raise ValueError(f"{start.name} does not play markets of {minutes} minutes")
    with _recording(args) as path, _processes(args) as (pool, workers):
        (told,) = check(
            path, asset, minutes, start, [start.values], args.cash, args.draws, folder, pool,
            workers, args.days, args.hours,
        )  # fmt: skip
    print(
        f"{args.strategy} on {asset} {minutes} min: {told['markets']} markets, played"
        f" {told['played']}, {told['profit']:+.2f} $"
    )
    print(f"Every market starts with {args.cash:g} $.\n")
    print("\n".join(report.check_text(told)))
    return 0
