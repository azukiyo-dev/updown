"""The commands that split and merge pairs, and the closing bid."""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

from updown import rules
from updown.real import closing_run, manual, permit
from updown.real.closing_rules import Rules
from updown.real.session import PHRASE, at_a_terminal

PAIRS = (
    ("split", "turn dollars into pairs of Up and Down"),
    ("merge", "turn pairs of Up and Down back into dollars"),
)


def add(commands: argparse._SubParsersAction, data: argparse.ArgumentParser) -> None:
    for name, about in PAIRS:
        command = commands.add_parser(name, parents=[data], help=about)
        command.add_argument("market", help="for example btc-5, or the name of one market")
        command.add_argument("pairs", type=float, help="how many, one pair is worth one dollar")
        command.add_argument("--real", action="store_true", help="send it, else only say it")
        command.add_argument("--json", action="store_true", help="answer in one line of JSON")
        command.set_defaults(work=manual.run)

    command = commands.add_parser(
        "permit", parents=[data], help="let another program split and merge for a while"
    )
    command.add_argument("--max", type=float, required=True, metavar="$", help="split in all")
    command.add_argument("--hours", type=float, default=permit.HOURS, help="default: %(default)g")
    command.set_defaults(work=run_permit)
    _add_closing(commands, data)


def _series(text: str) -> tuple[str, int]:
    asset, _, minutes = text.lower().partition("-")
    if asset not in rules.ASSETS or minutes not in ("5", "15"):
        raise argparse.ArgumentTypeError(f"{text} is not a market, write for example btc-5")
    return asset, int(minutes)


def _add_closing(commands: argparse._SubParsersAction, data: argparse.ArgumentParser) -> None:
    command = commands.add_parser(
        "closing", parents=[data], help="leave one bid on the winner just before the end"
    )
    command.add_argument(
        "--market", nargs="+", type=_series, default=[("btc", 5)], help="default: btc-5"
    )
    command.add_argument("--max-order", type=float, required=True, metavar="$", help="in one order")
    command.add_argument(
        "--max-market", type=float, required=True, metavar="$", help="in one market"
    )
    command.add_argument("--max-day", type=float, required=True, metavar="$", help="in one day")
    command.add_argument(
        "--max-loss", type=float, required=True, metavar="$", help="lost in one day"
    )
    command.add_argument("--real", action="store_true", help="send real orders")
    wanted = Rules()
    for flag, value, unit, about in (
        ("--capital", wanted.capital, "$", "in each round, shared between the markets"),
        ("--price", wanted.price, "$", "price of the bid"),
        ("--max-price", wanted.highest, "$", "never bid above"),
        ("--margin", wanted.margin, "BP", "smallest gap between the averages"),
        ("--hold", wanted.hold, "S", "cancel this long after the end"),
        ("--after", wanted.after, "S", "place it this long after the end, not before"),
    ):
        help_text = f"{about}, default: %(default)g"
        command.add_argument(flag, type=float, default=value, metavar=unit, help=help_text)
    command.set_defaults(work=closing_run.command)


def run_permit(args: argparse.Namespace) -> int:
    """Print a token on the output, after the phrase. Everything else goes to the errors."""
    if not at_a_terminal():
        raise ValueError("A permit is made by hand, in a terminal")
    if sys.stdout.isatty():
        raise ValueError(
            "A permit is for a program and is not shown on the screen. Capture it, for "
            "example: UPDOWN_PERMIT=$(updown permit --max 100)"
        )
    lines = [
        f"This lets another program split up to ${args.max:g} into pairs, and merge pairs,",
        f"with your real money, for {args.hours:g} hours, without asking again.",
        f'Type "{PHRASE}" to allow it: ',
    ]
    print("\n".join(lines), end="", file=sys.stderr, flush=True)
    if input().strip() != PHRASE:
        raise ValueError("Not allowed")
    print(permit.make(Path(args.data) / "real", args.max, args.hours, time.time()))
    return 0
