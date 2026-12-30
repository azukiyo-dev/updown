"""A websocket that stays connected."""

from __future__ import annotations

import asyncio
import json
import logging
import time
from collections.abc import Callable, Iterable

import websockets

log = logging.getLogger("updown.feeds")
LONGEST_WAIT = 60


async def listen(
    url: str,
    hello: Iterable[dict],
    on_message: Callable[[dict], None],
    text_ping: float | None = None,
    silence: float = 45,
) -> None:
    """Connect, say hello, pass every message on, and start again when the line drops.

    `silence` is how long we accept to receive nothing before connecting again."""
    wait = 1
    while True:
        try:
            async with websockets.connect(
                url,
                ping_interval=None if text_ping else 20,
                close_timeout=2,
                max_size=2**22,
                max_queue=4096,
            ) as ws:
                for message in hello:
                    await ws.send(json.dumps(message))
                pings = asyncio.create_task(_ping(ws, text_ping)) if text_ping else None
                last = time.monotonic()
                try:
                    while True:
                        left = silence - (time.monotonic() - last)
                        raw = await asyncio.wait_for(ws.recv(), max(left, 0.1))
                        for message in _read(raw):
                            on_message(message)
                            last = time.monotonic()
                            wait = 1
                finally:
                    if pings:
                        pings.cancel()
        except (OSError, asyncio.TimeoutError, websockets.WebSocketException) as error:
            reason = str(error) or type(error).__name__
            log.warning("%s: %s, next try in %d s", url.split("/")[2], reason, wait)
        await asyncio.sleep(wait)
        wait = min(wait * 2, LONGEST_WAIT)


async def _ping(ws, every: float) -> None:
    while True:
        await ws.send("PING")
        await asyncio.sleep(every)


def _read(raw: str | bytes) -> list[dict]:
    """The messages of a frame. Anything that is not JSON, such as PONG, is skipped."""
    if not raw or raw[:1] not in ("{", "[", b"{", b"["):
        return []
    try:
        data = json.loads(raw)
    except ValueError:
        return []
    return [m for m in (data if isinstance(data, list) else [data]) if isinstance(m, dict)]
