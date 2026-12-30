"""The files of the bots that run in their own program. See docs/bot-files.md."""

from __future__ import annotations

import json
import os
import time
from datetime import datetime
from pathlib import Path

LOST_AFTER = 15  # a bot that says nothing for this long is not running any more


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
        with (self.folder / "events.jsonl").open("a", encoding="utf-8") as file:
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
        status = data.get("status", "stopped")
        if status == "running" and time.time() * 1000 - data.get("time", 0) > LOST_AFTER * 1000:
            status = "lost"
        market = data.get("market") or {}
        run = f"{path.parent.parent.name}/{path.parent.name}"
        for strategy in data.get("strategies") or []:
            entries.append(
                {
                    "id": f"{run}/{strategy.get('id')}",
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
                        **strategy,
                        "curve": [[at / 1000, v] for at, v in strategy.get("curve") or []],
                    },
                }
            )
    return entries


def events(folder: Path, run: str, strategy: str, most: int = 200) -> list[dict]:
    """The last events of one strategy."""
    path = _inside(folder, run) / "events.jsonl"
    if not path.exists():
        return []
    with path.open("rb") as file:
        file.seek(max(0, path.stat().st_size - 400_000))
        lines = file.read().decode("utf-8", errors="replace").splitlines()
    kept = []
    for line in lines:
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if event.get("strategy") in (strategy, None):
            kept.append({**event, "time": event.get("time", 0) / 1000})
    return kept[-most:]


def ask_to_stop(folder: Path, run: str) -> None:
    (_inside(folder, run) / "stop").touch()


def _inside(folder: Path, run: str) -> Path:
    """The folder of a run. The name comes from the page, so check that it is really a run."""
    path = (folder / run).resolve()
    if path.parent.parent != folder.resolve() or not (path / "state.json").exists():
        raise ValueError("No such bot")
    return path
