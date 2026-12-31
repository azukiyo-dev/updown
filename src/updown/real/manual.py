"""`updown split` and `updown merge`: by hand, or for a program that holds a permit.

With --json, the only line of the output is the answer:
{"result": "done" | "refused" | "unknown", "action", "market", "pairs", "real",
 "transaction", "hash", "text"}. The exit code is 0, 1 or 3. `unknown` means that it may
have happened: look at the account before asking again."""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import getpass
import json
import math
import os
import re
import sys
import time
from pathlib import Path

import aiohttp

from updown import rules
from updown.feeds import gamma
from updown.market import Market
from updown.real import permit
from updown.real.exchange import Keys, Polymarket, cents, clean
from updown.real.ledger import Lock
from updown.real.session import at_a_terminal, check_account, check_region, confirm

LOOK = 2.0  # seconds between two looks, after a sending without answer
LOOK_FOR = 45.0  # seconds before it is left unknown
LATE = 30  # seconds after its deadline, a signed call cannot happen any more
CODES = {"done": 0, "refused": 1, "unknown": 3}


def read_market(text: str, now: float) -> tuple[str, int, int]:
    """`btc-5` is the market of now, `btc-updown-5m-1800000000` names one market."""
    found = re.fullmatch(r"([a-z]+)-(?:updown-(5|15)m-(\d{10})|(5|15))", text.lower())
    if found and found[1] in rules.ASSETS:
        minutes = int(found[2] or found[4])
        start = int(found[3]) if found[3] else rules.current_start(minutes, now)
        if start % (minutes * 60) == 0:
            return found[1], minutes, start
    raise ValueError(f"{text} is not a market, write for example btc-5")


def run(args: argparse.Namespace) -> int:
    report = {
        "result": "refused", "action": args.command, "market": args.market, "pairs": None,
        "real": args.real, "transaction": "", "hash": "", "text": "",
    }  # fmt: skip
    sent: list[dict] = []  # what left, or was about to
    try:
        # With --json, everything that is not the answer goes to the errors.
        aside = contextlib.redirect_stdout(sys.stderr) if args.json else contextlib.nullcontext()
        with aside:
            asyncio.run(_run(args, report, sent))
    except KeyboardInterrupt:
        report.update(result="unknown" if sent else "refused", text="Stopped")
    except Exception as problem:
        report.update(result="unknown" if sent else "refused", text=clean(problem))
    if report["result"] == "unknown":
        report["text"] += ". It may have happened: check your account before asking again."
    if args.json:
        print(json.dumps(report))
    else:
        number = f" (transaction {report['transaction']})" if report["transaction"] else ""
        print(f"{report['result'].capitalize()}: {report['text']}{number}")
    return CODES[report["result"]]


async def _run(args: argparse.Namespace, report: dict, sent: list) -> None:
    asset, minutes, start = read_market(args.market, time.time())
    report["market"] = rules.slug(asset, minutes, start)
    pairs = cents(args.pairs) if math.isfinite(args.pairs) else 0.0
    if pairs < 0.01:
        raise ValueError("The number of pairs must be at least 0.01")
    report["pairs"] = pairs
    if args.command == "split":
        words = f"split ${pairs:.2f} into {pairs:g} Up and {pairs:g} Down"
    else:
        words = f"merge {pairs:g} pairs of Up and Down back into ${pairs:.2f}"
    if not args.real:
        text = f"On paper: nothing is sent. With --real it would {words} in {report['market']}"
        report.update(result="done", text=text)
        return

    folder = Path(args.data) / "real"
    token = os.environ.get("UPDOWN_PERMIT", "")
    if token:
        permit.check(folder, token, time.time())
        ask = _nobody
    elif at_a_terminal():
        ask = getpass.getpass
    else:
        raise ValueError("Real money has to be started by hand in a terminal, or with a permit")
    lock = Lock(folder / "lock")
    try:
        await _send(args.command, (asset, minutes, start), pairs, words, folder, token, ask,
                    report, sent)  # fmt: skip
    finally:
        lock.release()


def _nobody(prompt: str) -> str:
    raise ValueError("With a permit nothing is asked: put the keys in the environment")


async def _send(action, which, pairs, words, folder, token, ask, report, sent) -> None:
    splitting = action == "split"
    values = dict(os.environ)
    exchange = Polymarket(Keys.read(values, ask))
    exchange.need_pairs(values, ask)
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=10)) as session:
        await check_region(session)
        dollars = await check_account(exchange, smallest=pairs if splitting else 0.0)
        market = await gamma.find(session, *which)
    if not market or not market.condition:
        raise ValueError("This market was not found")
    if splitting and time.time() >= market.end:
        raise ValueError("This market is over")
    waiting = folder / "pairs.json"
    await _earlier(exchange, market, waiting)
    if not token:
        lines = [f"You are about to {words}", f"in {market.slug}. Wallet: ${dollars:.2f}."]
        confirm(input, lines)
    elif splitting:
        permit.spend(folder, token, pairs, time.time())

    def remember(pending: dict) -> None:
        sent.append(pending)
        _keep(waiting, market.slug, pending)

    answer = await exchange.send_pairs(action, market, pairs, sending=remember)
    if answer.state == "unknown" and sent:
        answer = await _look(exchange, sent[-1], market, answer)
    if answer.state != "unknown":
        _keep(waiting, market.slug, None)
    if answer.state == "refused" and token and splitting:
        permit.spend(folder, token, -pairs)
    result = "done" if answer.state == "filled" else answer.state
    if result == "done":
        text = f"{words} in {market.slug}".capitalize()
    else:
        text = clean(answer.text)
    report.update(
        result=result,
        pairs=sent[-1]["pairs"] if sent else pairs,
        transaction=answer.order or (sent[-1].get("id", "") if sent else ""),
        hash=answer.tx_hash,
        text=text,
    )


async def _look(exchange, pending: dict, market: Market, answer):
    end = time.monotonic() + LOOK_FOR
    while True:
        try:
            found = await exchange.look_pairs(pending, market)
            if found.state != "unknown":
                return found
        except Exception:
            pass
        if time.monotonic() >= end:
            return answer
        await asyncio.sleep(LOOK)


async def _earlier(exchange, market: Market, path: Path) -> None:
    """A split or a merge of this market that got no answer is settled before a new one."""
    pending = _read(path).get(market.slug)
    if not pending:
        return
    found = await exchange.look_pairs(pending, market)
    if found.state == "unknown" and time.time() <= pending.get("until", market.end) + LATE:
        raise ValueError("An earlier one may still happen: wait a few minutes and ask again")
    _keep(path, market.slug, None)
    if found.state == "filled":
        raise ValueError(
            f"An earlier {pending['action']} of {pending['pairs']:g} pairs did happen. "
            "Nothing was sent now: check your account, then ask again"
        )


def _read(path: Path) -> dict:
    if not path.exists():
        return {}
    try:
        return dict(json.loads(path.read_text(encoding="utf-8")))
    except (ValueError, TypeError):
        raise ValueError(f"{path} is damaged: check your account, then remove it") from None


def _keep(path: Path, slug: str, pending: dict | None) -> None:
    found = _read(path)
    if pending is None:
        found.pop(slug, None)
    else:
        found[slug] = pending
    path.parent.mkdir(parents=True, exist_ok=True)
    fresh = path.with_suffix(".tmp")
    fresh.write_text(json.dumps(found), encoding="utf-8")
    os.replace(fresh, path)
