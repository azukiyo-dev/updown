"""An invented Polymarket for the wallet tests. No test here: only what the others share."""

import asyncio

WALLET = "0x" + "1" * 40
OTHER = "0x" + "2" * 40
NOON = 1_800_014_400  # 12:00 UTC on some day
DAY = 86400


def trade(time, market, side, outcome, shares, price, role="maker"):
    """A row of the trades page. `role` is not sent: the fake uses it to filter."""
    return {
        "transactionHash": f"0x{market}-{time}-{side}-{outcome}-{shares}-{price}",
        "asset": f"{market}-{outcome}",
        "timestamp": time,
        "size": shares,
        "price": price,
        "side": side.upper(),
        "conditionId": market,
        "outcomeIndex": outcome,
        "outcome": ["Up", "Down"][outcome],
        "slug": f"slug-{market}",
        "eventSlug": f"slug-{market}",
        "title": f"Market {market}",
        "name": "Somebody",
        "role": role,
    }


def activity(time, kind, market="", usd=0.0, shares=0.0, outcome=999):
    return {
        "transactionHash": f"0x{kind}-{market}-{time}-{usd}",
        "type": kind,
        "timestamp": time,
        "conditionId": market,
        "usdcSize": usd,
        "size": shares,
        "outcomeIndex": outcome,
    }


def info(market, winner=None, end=NOON + 300, rate=0.07, rebate=0.2):
    """What is known about a market, as `markets.resolve` gives it."""
    return {
        "cid": market,
        "slug": f"slug-{market}",
        "question": f"Market {market}",
        "outcomes": ["Up", "Down"],
        "category": "crypto",
        "family": "btc_5m",
        "asset": "btc",
        "start_ts": end - 300,
        "end_ts": end,
        "fee_rate": rate,
        "fee_exponent": 1.0,
        "rebate_rate": rebate,
        "winner": winner,
        "source": "gamma+clob",
    }


class Answer:
    def __init__(self, status, body, gate=None):
        self.status, self.body, self.gate = status, body, gate

    async def __aenter__(self):
        if self.gate:
            await self.gate.wait()
        return self

    async def __aexit__(self, *args):
        return False

    async def json(self, content_type=None):
        return self.body


class Session:
    """Stands for an aiohttp session: `reply(url, params)` gives the body or (status, body)."""

    def __init__(self, reply):
        self.reply = reply
        self.calls = []

    def get(self, url, params=None):
        self.calls.append((url, dict(params or {})))
        found = self.reply(url, dict(params or {}))
        if isinstance(found, Exception):
            raise found
        status, body = found if isinstance(found, tuple) else (200, found)
        return Answer(status, body)


class Polymarket(Session):
    """Serves the trades, activity, positions and markets it holds, page by page."""

    def __init__(self, trades=(), activity=(), winners=None, positions=()):
        super().__init__(self.answer)
        self.trades = list(trades)
        self.activity = list(activity)
        self.positions = list(positions)
        self.winners = winners or {}  # condition id -> 0, 1 or None
        self.refuse = None  # status answered to everything
        self.gate = None  # an event every answer waits for

    def get(self, url, params=None):
        answer = super().get(url, params)
        answer.gate = self.gate
        return answer

    def hold(self):
        self.gate = asyncio.Event()

    def answer(self, url, params):
        if self.refuse:
            return self.refuse, None
        path = url.split(".polymarket.com/")[1]
        if path == "trades":
            rows = self.trades
            if params["takerOnly"] == "true":
                rows = [row for row in rows if row["role"] == "taker"]
            return [{k: v for k, v in row.items() if k != "role"} for row in page(rows, params)]
        if path == "activity":
            return page(self.activity, params)
        if path == "positions":
            return self.positions[params["offset"] :][: params["limit"]]
        if path == "events":
            return []
        if path == "markets":
            market = params.get("condition_ids") or params["slug"].removeprefix("slug-")
            return [self.gamma(market)] if market in self.winners else []
        market = path.removeprefix("markets/")
        if market not in self.winners:
            return 404, None
        winner = self.winners[market]
        tokens = [{"outcome": name, "winner": i == winner} for i, name in enumerate(["Up", "Down"])]
        return {"condition_id": market, "closed": winner is not None, "tokens": tokens}

    def gamma(self, market):
        winner = self.winners[market]
        return {
            "conditionId": market,
            "question": f"Market {market}",
            "slug": f"slug-{market}",
            "outcomes": '["Up", "Down"]',
            "endDate": "2027-01-15T12:05:00Z",
            "feesEnabled": True,
            "feeType": "crypto_fees_v2",
            "feeSchedule": {"rate": 0.07, "exponent": 1, "rebateRate": 0.2},
            "umaResolutionStatus": "" if winner is None else "resolved",
            "outcomePrices": '["0.5", "0.5"]'
            if winner is None
            else ['["1", "0"]', '["0", "1"]'][winner],
        }


def page(rows, params):
    """Newest first, `end` included, then offset and limit."""
    rows = sorted(rows, key=lambda row: row["timestamp"], reverse=True)
    if "end" in params:
        rows = [row for row in rows if row["timestamp"] <= params["end"]]
    return rows[params["offset"] :][: params["limit"]]
