"""Invented websites for the weather and earthquake tests. No test here."""

import json
from urllib.parse import urlsplit

import aiohttp


class Answer:
    def __init__(self, status, body):
        self.status, self.body = status, body

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False

    async def json(self, content_type=None):
        return json.loads(self.body) if isinstance(self.body, str) else self.body

    async def text(self):
        return self.body


class Session:
    """Stands for an aiohttp session. `down` holds the websites that do not answer."""

    def __init__(self):
        self.calls, self.down = [], set()
        self.events: dict[str, list] = {}  # slug -> markets
        self.books: dict[str, float] = {}  # token -> best ask

    def get(self, url, params=None, **options):
        parts = urlsplit(url)
        params = dict(params or {})
        self.calls.append((parts.hostname, parts.path, params))
        if parts.hostname in self.down:
            raise aiohttp.ClientError("cut")
        found = self.reply(parts.hostname, parts.path, params)
        return Answer(404, None) if found is None else Answer(200, found)

    def reply(self, host, path, params):
        if host == "clob.polymarket.com":
            ask = self.books.get(params["token_id"])
            asks = [] if ask is None else [{"price": str(ask), "size": "500"}]
            return {"bids": [], "asks": [{"price": "0.999", "size": "9"}, *asks]}
        if path == "/events":
            markets = self.events.get(params["slug"])
            return [] if markets is None else [{"slug": params["slug"], "markets": markets}]
        return None


def market(cond, question="", title=None, bid=0.04, ask=0.06, final=None):
    """One market of an event. With `final`, it is closed and that is its result."""
    return {
        "conditionId": cond,
        "question": question,
        "groupItemTitle": title,
        "clobTokenIds": json.dumps([f"{cond}-yes", f"{cond}-no"]),
        "outcomePrices": json.dumps(final or [str(bid), str(ask)]),
        "closed": final is not None,
        "bestBid": bid,
        "bestAsk": ask,
    }


async def no_wait(seconds):
    pass
