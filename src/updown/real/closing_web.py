"""What the closing bid reads from the public pages of Polymarket."""

from __future__ import annotations

import aiohttp

from updown.feeds import gamma
from updown.market import Market
from updown.wallets import api


class Web:
    """What the closing bid reads from the public pages of Polymarket."""

    def __init__(self, session):
        self.session = session
        self.client = api.Client(session)

    async def market(self, asset: str, minutes: int, start: int) -> Market | None:
        return await gamma.find(self.session, asset, minutes, start)

    async def result(self, market: Market) -> str | None:
        return await gamma.result(self.session, market)

    async def book(self, token: str) -> dict:
        url, patience = f"{api.CLOB_URL}/book", aiohttp.ClientTimeout(total=2)
        async with self.session.get(url, params={"token_id": token}, timeout=patience) as answer:
            if answer.status != 200:
                raise ValueError(f"The book answered {answer.status}")
            return await answer.json()

    async def trades(self, condition: str, start: int, end: int) -> list:
        """The public trades of a market between two moments, four pages at most."""
        rows: list = []
        for page in range(4):
            params = {"market": condition, "limit": api.TRADES_PAGE, "start": start, "end": end}
            params["offset"] = page * api.TRADES_PAGE
            found = await self.client.get(f"{api.DATA_URL}/trades", params)
            if not isinstance(found, list):
                if page:  # past the last page
                    break
                raise ValueError("The list of trades did not come")
            rows += found
            if len(found) < api.TRADES_PAGE:
                break
        return rows
