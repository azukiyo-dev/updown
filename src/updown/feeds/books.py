"""The order book of one market, live."""

from __future__ import annotations

import time
from collections.abc import Callable

from updown.feeds.socket import listen
from updown.market import Book
from updown.tape import LEVELS

URL = "wss://ws-subscriptions-clob.polymarket.com/ws/market"


class LiveBook:
    """Only the book of Up is needed, the one of Down is its mirror."""

    def __init__(self, token: str, clock: Callable[[], float] = time.time):
        self.token, self.clock = token, clock
        self.bids: dict[float, float] = {}
        self.asks: dict[float, float] = {}
        self.time = 0.0
        self.trades: list[tuple[float, str, float, float]] = []

    async def run(self) -> None:
        await listen(URL, [{"type": "market", "assets_ids": [self.token]}], self.receive)

    def receive(self, message: dict) -> None:
        if "bids" in message and "asks" in message:
            if message.get("asset_id") != self.token:
                return
            self.bids = _read(message["bids"])
            self.asks = _read(message["asks"])
        elif "price_changes" in message:
            changes = [c for c in message["price_changes"] if c.get("asset_id") == self.token]
            for change in changes:
                levels = self.bids if change["side"] == "BUY" else self.asks
                price, size = float(change["price"]), float(change["size"])
                if size > 0:
                    levels[price] = size
                else:
                    levels.pop(price, None)
            if not changes:
                return
        elif message.get("event_type") == "last_trade_price":
            if message.get("asset_id") != self.token:
                return
            side = "buy" if message.get("side") == "BUY" else "sell"
            price, size = float(message["price"]), float(message.get("size") or 0)
            self.trades.append((self.clock(), side, price, size))
        else:
            return
        self.time = self.clock()

    def book(self) -> Book:
        bids = sorted(self.bids.items(), reverse=True)[:LEVELS]
        asks = sorted(self.asks.items())[:LEVELS]
        return Book(bids, asks, self.time)


def _read(levels: list[dict]) -> dict[float, float]:
    return {float(level["price"]): float(level["size"]) for level in levels}
