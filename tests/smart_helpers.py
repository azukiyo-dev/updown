"""Invented trades for the Smart money tests. No test here: only what the others share."""

import asyncio

from updown.more.smart_money import feed, results
from updown.more.smart_money.store import Store

NOW = 1_800_000_000
DAY = 86400


def wallet(number: int) -> str:
    return "0x" + f"{number:040x}"


def row(number, market, side, outcome, size, price, ts, slug=None):
    """A row of the public trades page."""
    return {
        "proxyWallet": wallet(number),
        "conditionId": market,
        "side": side.upper(),
        "outcomeIndex": outcome,
        "outcome": ["Yes", "No"][outcome] if outcome in (0, 1) else "",
        "size": size,
        "price": price,
        "timestamp": ts,
        "slug": slug or f"slug-{market}",
        "title": f"Market {market}?",
        "transactionHash": f"0x{market}-{ts}-{side}-{outcome}-{size}-{price}",
        "asset": f"{market}-{outcome}",
    }


def gamma(market, winner=None, prices=("0.5", "0.5"), end="2020-01-01T00:00:00Z"):
    """What the markets page says. The dates of the tests are all after 2020."""
    if winner is not None:
        prices = ("1", "0") if winner == 0 else ("0", "1")
    return {
        "conditionId": market,
        "question": f"Market {market}?",
        "slug": f"slug-{market}",
        "outcomes": '["Yes", "No"]',
        "outcomePrices": f'["{prices[0]}", "{prices[1]}"]',
        "endDate": end,
        "closed": winner is not None,
    }


def fill(store: Store, rows: list[dict]) -> int:
    trades, _ = feed.sort_rows(rows)
    return store.add_trades(trades)


def settle(store: Store, *markets: dict, now: int = NOW) -> None:
    found = [results.read_market(m, now) for m in markets]
    store.save_markets(found, [m["conditionId"] for m in markets], now)


class Answer:
    def __init__(self, status, body):
        self.status, self.body = status, body

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False

    async def json(self, content_type=None):
        return self.body


class Session:
    """Stands for an aiohttp session, with an invented Polymarket behind it."""

    def __init__(self, trades=(), markets=(), positions=None, values=None):
        self.trades = list(trades)  # newest first
        self.markets = list(markets)
        self.positions = positions or {}  # address -> rows
        self.values = values or {}
        self.status = {}  # page -> status it answers instead
        self.calls = []

    def get(self, url, params=None, headers=None):
        pairs = list(params.items()) if isinstance(params, dict) else list(params or [])
        name = url.rsplit("/", 1)[1]
        self.calls.append((name, pairs))
        if name in self.status:
            return Answer(self.status[name], None)
        query = dict(pairs)
        if name == "trades":
            offset = int(query.get("offset", 0))
            return Answer(200, self.trades[offset : offset + int(query["limit"])])
        if name == "markets":
            if "slug" in query:
                return Answer(200, [m for m in self.markets if m["slug"] == query["slug"]])
            wanted = [v for k, v in pairs if k == "condition_ids"]
            found = [m for m in self.markets if m["conditionId"] in wanted]
            return Answer(200, [m for m in found if not m.get("only_by_slug")])
        if name == "positions":
            rows = self.positions.get(query["user"], [])
            return Answer(200, rows[query["offset"] : query["offset"] + query["limit"]])
        if name == "value":
            return Answer(200, [{"value": self.values.get(query["user"], 0)}])
        return Answer(404, None)


def run(job):
    return asyncio.run(job)
