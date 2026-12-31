"""What the extra pages have in common."""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import os
import time
from collections.abc import Mapping
from pathlib import Path
from typing import ClassVar

import aiohttp

log = logging.getLogger("updown.more")
RETRY = 30  # seconds before trying again after a problem


class Service:
    """Something that runs in the background and that a page shows.

    It is off until someone starts it, and starts again with updown if it was on."""

    name: ClassVar[str] = ""
    title: ClassVar[str] = ""
    about: ClassVar[str] = ""

    def __init__(self, folder: Path, recording: Path, demo: bool = False):
        self.folder, self.recording, self.demo = folder, recording, demo
        self.problem = ""  # shown on the page
        self.updated = 0.0  # when it last learned something
        self._task: asyncio.Task | None = None

    # To write in each service

    async def work(self, session: aiohttp.ClientSession) -> None:
        """Runs until it is cancelled. It may raise: it is started again a bit later."""
        raise NotImplementedError

    def view(self, query: Mapping[str, str]) -> dict:
        """What the page shows, ready for JSON."""
        raise NotImplementedError

    def example(self) -> None:
        """Fill it with an invented example, for the demo."""

    async def act(self, data: dict) -> dict:
        """What the buttons of the page ask, other than start and stop."""
        raise ValueError("Nothing to do")

    # The same for all

    @property
    def running(self) -> bool:
        return self._task is not None and not self._task.done()

    def state(self, query: Mapping[str, str]) -> dict:
        return {
            "name": self.name,
            "title": self.title,
            "about": self.about,
            "demo": self.demo,
            "running": self.running,
            "problem": self.problem,
            "updated": self.updated,
            **self.view(query),
        }

    async def open(self) -> None:
        """Called when updown starts."""
        if self.demo:
            self.example()
        elif (self.folder / "on").exists():
            await self.start()

    async def start(self) -> None:
        if self.demo:
            raise ValueError("This needs the live data, start `updown run`")
        if self.running:
            return
        self.folder.mkdir(parents=True, exist_ok=True)
        (self.folder / "on").touch()
        self._task = asyncio.create_task(self._loop())

    async def stop(self) -> None:
        (self.folder / "on").unlink(missing_ok=True)
        await self.close()

    async def close(self) -> None:
        """Called when updown stops. It will start again next time."""
        if self._task:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
            self._task = None

    async def _loop(self) -> None:
        timeout = aiohttp.ClientTimeout(total=20)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            while True:
                try:
                    await self.work(session)
                except (aiohttp.ClientError, asyncio.TimeoutError, OSError):
                    self.problem = "The website does not answer. Next try in a moment."
                except Exception:
                    log.exception("%s", self.name)
                    self.problem = "Something went wrong, see the terminal. Next try in a moment."
                await asyncio.sleep(RETRY)

    def learned(self) -> None:
        """To call each time new data arrived."""
        self.updated, self.problem = time.time(), ""

    def load(self, name: str) -> dict:
        try:
            return json.loads((self.folder / name).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def save(self, name: str, data: dict) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        fresh = self.folder / f"{name}.tmp"
        fresh.write_text(json.dumps(data), encoding="utf-8")
        os.replace(fresh, self.folder / name)
