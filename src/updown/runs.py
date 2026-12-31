"""The files of the bots that run in their own program. See docs/bot-files.md."""

from __future__ import annotations

import json
import math
import os
import time
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path

LOST_AFTER = 15  # a bot that says nothing for this long is not running any more
RECENT = 400_000  # bytes read at the end of a file for what just happened
NUMBERS = ("time", "price", "shares", "fee", "profit", "delay", "quote", "fair", "strike")
TEXTS = ("kind", "strategy", "market", "side", "action", "text")


class Journal:
    """Writes the files of one bot."""

    def __init__(self, folder: Path, bot: str):
        name = datetime.now().strftime("%Y%m%d-%H%M%S")
        self.folder = folder / bot / name
        self.folder.mkdir(parents=True, exist_ok=True)
        self.bot, self.started = bot, round(time.time() * 1000)

    def state(self, **fields) -> None:
        data = {
            "schema": 1,
            "bot": self.bot,
            "pid": os.getpid(),
            "started": self.started,
            "time": round(time.time() * 1000),
            **fields,
        }
        fresh = self.folder / "state.tmp"
        fresh.write_text(json.dumps(data), encoding="utf-8")
        try:
            os.replace(fresh, self.folder / "state.json")
        except PermissionError:
            pass  # someone is reading it, the next one comes in a second

    def event(self, **fields) -> None:
        self._add("events.jsonl", fields)

    def point(self, **fields) -> None:
        """One line per second about the market, so that the page can replay it."""
        self._add("points.jsonl", fields)

    def _add(self, name: str, fields: dict) -> None:
        with (self.folder / name).open("a", encoding="utf-8") as file:
            file.write(json.dumps({"time": round(time.time() * 1000), **fields}) + "\n")

    def asked_to_stop(self) -> bool:
        return (self.folder / "stop").exists()


def _read(path: Path) -> dict | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) and data.get("schema") == 1 else None


def states(folder: Path, most: int = 20) -> list[dict]:
    """One entry per strategy, the newest run first, in the form the Bots page reads."""
    found = sorted(folder.glob("*/*/state.json"), key=lambda p: p.parent.name, reverse=True)
    entries = []
    for path in found[:most]:
        data = _read(path)
        if data is None:
            continue
        run = f"{path.parent.parent.name}/{path.parent.name}"
        entries += [entry(data, run, s.get("id")) for s in data.get("strategies") or []]
    return entries


def entry(data: dict, run: str, strategy: str) -> dict:
    """One strategy of a `state.json`, with times in seconds."""
    status = data.get("status", "stopped")
    if status == "running" and time.time() * 1000 - data.get("time", 0) > LOST_AFTER * 1000:
        status = "lost"
    market = data.get("market") or {}
    found = next(s for s in data["strategies"] if s.get("id") == strategy)
    return {
        "id": f"{run}/{strategy}",
        "run": run,
        "bot": data.get("bot"),
        "mode": data.get("mode", "paper"),
        "status": status,
        "reason": data.get("reason"),
        "started": data.get("started", 0) / 1000,
        "asset": market.get("asset") or data.get("asset"),
        "minutes": market.get("minutes") or data.get("minutes"),
        "limits": data.get("limits") or [],
        "feeds": data.get("feeds") or {},
        "strategy": {
            **found,
            "curve": [[at / 1000, v] for at, v in found.get("curve") or []],
        },
    }


def lines(path: Path, tail: int = 0, has: str = "") -> Iterator[dict]:
    """The lines of a .jsonl file that can be read, with times in seconds. A damaged line,
    or one still being written, is skipped."""
    if not path.exists():
        return
    wanted = has.encode()
    with path.open("rb") as file:
        if tail:
            file.seek(max(0, path.stat().st_size - tail))
        for line in file:
            if wanted not in line:
                continue
            try:
                found = json.loads(line)
            except ValueError:
                continue
            if isinstance(found, dict) and _sound(found):
                yield found | {"time": found["time"] / 1000}


def _sound(line: dict) -> bool:
    """It has a time, and its numbers and words can be used."""
    if line.get("time") is None:
        return False
    numbers = [line[key] for key in NUMBERS if line.get(key) is not None]
    if not all(type(v) in (int, float) and math.isfinite(v) for v in numbers):
        return False
    return all(isinstance(line.get(key), str | None) for key in TEXTS)


def events(folder: Path, run: str, strategy: str, most: int = 200) -> list[dict]:
    """The last events of one strategy."""
    found = lines(_inside(folder, run) / "events.jsonl", tail=RECENT)
    return [e for e in found if e.get("strategy") in (strategy, None)][-most:]


def related(folder: Path, run: str, strategy: str) -> tuple[dict, list[str]]:
    """The state of a run, and the names of all the runs of the same program and strategy,
    with paper money and real money kept apart."""
    path = _inside(folder, run)
    state = _read(path / "state.json")
    if state is None or not _plays(state, strategy):
        raise ValueError("No such bot")
    names = []
    for other in sorted(path.parent.glob("*/state.json")):
        data = _read(other)
        if data and data.get("mode") == state.get("mode") and _plays(data, strategy):
            names.append(f"{path.parent.name}/{other.parent.name}")
    return state, names


def _plays(state: dict, strategy: str) -> bool:
    return any(s.get("id") == strategy for s in state.get("strategies") or [])


def history(folder: Path, run: str, strategy: str) -> tuple[dict, list[dict]]:
    """The state of a run, and every event of this bot, in all its runs."""
    state, names = related(folder, run, strategy)
    found = [
        event | {"run": name}
        for name in names
        for event in lines(_inside(folder, name) / "events.jsonl")
        if event.get("strategy") in (strategy, None)
    ]
    return state, sorted(found, key=lambda event: event["time"])


def points(folder: Path, names: list[str], market: str, last: bool = False) -> list[dict]:
    """What these runs saw of one market. With `last`, only look at the end of the files."""
    tail = RECENT if last else 0
    return [
        point
        for name in names  # checked by the caller, with `related`
        for point in lines(folder / name / "points.jsonl", tail, market)
        if point.get("market") == market
    ]


def ask_to_stop(folder: Path, run: str) -> None:
    (_inside(folder, run) / "stop").touch()


def _inside(folder: Path, run: str) -> Path:
    """The folder of a run. The name comes from the page, so check that it is really a run."""
    path = (folder / run).resolve()
    if path.parent.parent != folder.resolve() or not (path / "state.json").exists():
        raise ValueError("No such bot")
    return path
