"""At most a few requests in any second, whatever the number of loops."""

from __future__ import annotations

import asyncio
import time
from collections import deque

RATE = 12  # requests per second, for everything together


class Limit:
    def __init__(self, rate: int = RATE, clock=time.monotonic, sleep=asyncio.sleep):
        self.rate, self.clock, self.sleep = rate, clock, sleep
        self._times: deque[float] = deque()

    async def wait(self) -> None:
        """Return when one more request is allowed."""
        while True:
            now = self.clock()
            while self._times and now - self._times[0] > 1.0:
                self._times.popleft()
            if len(self._times) < self.rate:
                self._times.append(now)
                return
            await self.sleep(max(1.0 - (now - self._times[0]) + 0.001, 0.005))


class Limited:
    """A session where every request, each try included, waits for its turn."""

    def __init__(self, session, limit: Limit):
        self.session, self.limit = session, limit

    def get(self, url: str, params=None):
        return _Turn(self, url, params)


class _Turn:
    def __init__(self, limited: Limited, url: str, params):
        self.limited, self.url, self.params = limited, url, params

    async def __aenter__(self):
        await self.limited.limit.wait()
        headers = {"User-Agent": "updown", "Accept": "application/json"}
        self.answer = self.limited.session.get(self.url, params=self.params, headers=headers)
        return await self.answer.__aenter__()

    async def __aexit__(self, *error):
        return await self.answer.__aexit__(*error)
