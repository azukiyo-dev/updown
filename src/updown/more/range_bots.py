"""Paper bots that buy a side of a range and wait for its result.

Each has its own pretend money. With a folder, the money, what they hold and their
journal are kept in it."""

from __future__ import annotations

import json
import logging
import os
from collections import deque
from collections.abc import Iterator, Mapping
from pathlib import Path

log = logging.getLogger("updown.more")
CASH = 1000.0  # pretend dollars each bot starts with
CLIP = 20.0  # dollars in one buy
SMALLEST = 1.0  # dollars
REMEMBERED = 60  # lines of the journal
TAIL = 100_000  # bytes read at the end of the journal file
HELD = 100  # buys of one bot sent to the page
UNREADABLE = (OSError, ValueError, KeyError, TypeError, AttributeError)


def _new() -> dict:
    return {"balance": CASH, "positions": {}, "n": 0, "wins": 0, "losses": 0, "pnl": 0.0}


class Bots:
    """`settings` gives each bot by its id, with a `name` and a `note`."""

    def __init__(self, settings: Mapping[str, dict], folder: Path | None = None):
        self.settings, self.folder = settings, folder
        self.money = {name: _new() for name in settings}
        self.journal: deque[dict] = deque(maxlen=REMEMBERED)
        self.extra: dict = {}  # anything else to keep with them
        if folder:
            self._read()

    def holds(self, name: str, cond: str, side: str) -> bool:
        return f"{cond}_{side}" in self.money[name]["positions"]

    def positions(self) -> Iterator[tuple[str, str, dict]]:
        for name, bot in self.money.items():
            for key, position in list(bot["positions"].items()):
                yield name, key, position

    def buy(
        self,
        name: str,
        what: dict,
        ask: float | None,
        depth: float,
        least: float,
        most: float,
        now: float,
    ) -> dict | None:
        """Take the offer if its price is in the bounds. One buy per bot, range and side.

        `what` is kept with the position. It has at least `cond`, `side` and `what`."""
        bot = self.money[name]
        if self.holds(name, what["cond"], what["side"]):
            return None
        if ask is None or not least <= ask <= most:
            return None
        shares = round(min(CLIP / ask, depth), 2)
        cost = round(shares * ask, 4)
        if cost < SMALLEST or cost > bot["balance"]:
            return None
        bot["balance"] = round(bot["balance"] - cost, 4)
        bought = {**what, "price": round(ask, 4), "shares": shares, "cost": cost, "time": now}
        bot["positions"][f"{what['cond']}_{what['side']}"] = bought
        bot["n"] += 1
        return self._write(name, "buy", bought, now)

    def settle(self, name: str, key: str, yes_won: bool, source: str, now: float) -> dict | None:
        """A share of the winning side pays one dollar."""
        bot = self.money[name]
        position = bot["positions"].pop(key, None)
        if position is None:
            return None
        won = yes_won if position["side"] == "yes" else not yes_won
        payout = position["shares"] if won else 0.0
        profit = round(payout - position["cost"], 4)
        bot["balance"] = round(bot["balance"] + payout, 4)
        bot["pnl"] = round(bot["pnl"] + profit, 4)
        bot["wins" if won else "losses"] += 1
        told = {**position, "won": won, "profit": profit, "source": source}
        return self._write(name, "settle", told, now)

    def table(self) -> list[dict]:
        """One line per bot for the page, the best result first."""
        lines = []
        for name, bot in self.money.items():
            held = sorted(bot["positions"].values(), key=lambda p: -p["time"])
            lines.append(
                {
                    "id": name,
                    "name": self.settings[name]["name"],
                    "note": self.settings[name]["note"],
                    "cash": round(bot["balance"], 2),
                    "money": round(bot["balance"] + sum(p["cost"] for p in held), 2),
                    "profit": round(bot["pnl"], 2),
                    "buys": bot["n"],
                    "won": bot["wins"],
                    "lost": bot["losses"],
                    "open": len(held),
                    "holds": held[:HELD],
                }
            )
        return sorted(lines, key=lambda line: -line["profit"])

    def latest(self, most: int) -> list[dict]:
        """The last lines of the journal, newest first."""
        return list(self.journal)[::-1][:most]

    def save(self) -> None:
        if not self.folder:
            return
        self.folder.mkdir(parents=True, exist_ok=True)
        fresh = self.folder / "bots.json.tmp"
        fresh.write_text(json.dumps({"bots": self.money, "extra": self.extra}), encoding="utf-8")
        os.replace(fresh, self.folder / "bots.json")

    def _write(self, name: str, action: str, position: dict, now: float) -> dict:
        line = {**position, "time": now, "bot": self.settings[name]["name"], "action": action}
        self.journal.append(line)
        if self.folder:
            self.save()
            with (self.folder / "journal.jsonl").open("a", encoding="utf-8") as file:
                file.write(json.dumps(line) + "\n")
        return line

    def _read(self) -> None:
        try:
            saved = json.loads((self.folder / "bots.json").read_text(encoding="utf-8"))
            for name, bot in saved["bots"].items():
                if name in self.money:
                    self.money[name].update(bot)
            self.extra = saved.get("extra") or {}
        except FileNotFoundError:
            pass
        except UNREADABLE as problem:
            log.warning("The bots of %s start again: %s", self.folder.name, problem)
        try:
            with (self.folder / "journal.jsonl").open("rb") as file:
                file.seek(max(0, file.seek(0, os.SEEK_END) - TAIL))
                lines = file.read().decode("utf-8", errors="replace").splitlines()
        except OSError:
            return
        for line in lines[-REMEMBERED:]:
            try:
                self.journal.append(json.loads(line))
            except ValueError:
                pass
