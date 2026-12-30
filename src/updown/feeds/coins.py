"""The prices of the coins: the oracle that decides the results, and Binance."""

from __future__ import annotations

import asyncio
import time

from updown.fair import Prices
from updown.feeds.socket import listen

ORACLE_URL = "wss://ws-live-data.polymarket.com"
PRICE, AVERAGE = "crypto_prices_chainlink", "crypto_prices_twap_sixty"

BINANCE_URL = "wss://data-stream.binance.vision/stream?streams="
ON_BINANCE = ("btc", "eth", "sol", "xrp", "doge", "bnb")


class Oracle:
    """Sends one price per second for each coin, and the official average of 60 seconds."""

    def __init__(self, prices: dict[str, Prices]):
        self.prices = prices
        self.last: dict[str, float] = {}  # when we heard about each coin
        self.arrivals: dict[str, list[tuple[float, int, float]]] = {a: [] for a in prices}

    async def run(self) -> None:
        # One message per topic. A filter on a coin would replace the one before.
        hello = [
            {"action": "subscribe", "subscriptions": [{"topic": topic, "type": "update"}]}
            for topic in (PRICE, AVERAGE)
        ]
        # The line sometimes stays silent for 15 seconds, so two of them run together.
        lines = [listen(ORACLE_URL, hello, self.receive, text_ping=5, silence=30) for _ in "12"]
        await asyncio.gather(*lines)

    def receive(self, message: dict) -> None:
        topic, payload = message.get("topic"), message.get("payload") or {}
        for tick in payload.get("data") or [payload]:
            symbol = tick.get("symbol") or payload.get("symbol") or ""
            asset = symbol.split("/")[0].lower()
            prices = self.prices.get(asset)
            if prices is None or tick.get("value") is None or not tick.get("timestamp"):
                continue
            value, second = float(tick["value"]), round(int(tick["timestamp"]) / 1000)
            if topic == AVERAGE:
                if tick.get("windowSeconds", payload.get("windowSeconds", 60)) == 60:
                    prices.add_average(second, value)
            elif second not in prices.oracle:
                now = time.time()
                prices.add_oracle(second, value)
                self.arrivals[asset].append((now, second, value))
                self.last[asset] = now


class Binance:
    def __init__(self, prices: dict[str, Prices]):
        self.prices = {f"{a}usdt": p for a, p in prices.items() if a in ON_BINANCE}
        self.last = 0.0

    async def run(self) -> None:
        if self.prices:
            streams = "/".join(f"{s}@aggTrade/{s}@bookTicker" for s in self.prices)
            await listen(BINANCE_URL + streams, [], self.receive)

    def receive(self, message: dict) -> None:
        data = message.get("data") or {}
        prices = self.prices.get(str(data.get("s", "")).lower())
        if prices is None:
            return
        if data.get("e") == "aggTrade":
            price = float(data["p"])
        elif "b" in data and "a" in data:
            price = (float(data["b"]) + float(data["a"])) / 2
        else:
            return
        self.last = time.time()
        prices.add_binance(self.last, price)
