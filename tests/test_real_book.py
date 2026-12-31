"""An order that waits in the book: placed, cancelled and read, with the real library and a
fake site. The keys are invented."""

import asyncio
import json
import re

import pytest
from helpers import START

from updown.market import Market
from updown.real.exchange import Keys, Polymarket
from updown.real.resting import read_fills

SECRET = "0x" + "4c" * 32
WALLET = "0x" + "1" * 40
MARKET = Market("btc", 5, START, up_token="111", down_token="222", condition="0xabc")


class Site:
    def __init__(self):
        self.posted, self.cancelled, self.asked = [], [], []
        self.book: list[dict] = []  # our waiting orders
        self.trades: list[dict] = []
        self.matched = "0"
        self.fail: dict[str, Exception] = {}

    def request(self, endpoint, method, headers=None, data=None, params=None):
        path = endpoint.split("polymarket.com", 1)[1].split("?")[0]
        self.asked.append(path)
        if broken := self.fail.get(f"{method} {path}"):
            raise broken
        if path == "/order" and method == "POST":
            self.posted.append(json.loads(data))
            return {"success": True, "orderID": "0x9", "status": "live"}
        if path == "/order" and method == "DELETE":
            order = json.loads(data)["orderID"]
            found = [o for o in self.book if o["id"] == order]
            self.book = [o for o in self.book if o["id"] != order]
            self.cancelled.append(order)
            return {"canceled": [order] if found else [], "not_canceled": {}}
        if path == "/data/orders":
            return {"data": self.book, "next_cursor": "LTE="}
        if path.startswith("/data/order/"):
            return {"id": path.rsplit("/", 1)[1], "size_matched": self.matched}
        if path == "/data/trades":
            return {"data": self.trades, "next_cursor": "LTE="}
        if path.startswith("/clob-markets/"):
            return {"t": [{"t": "111"}, {"t": "222"}], "mts": 0.01, "nr": False, "fd": {}}
        if path.startswith("/markets-by-token/"):
            return {"condition_id": "0xabc"}
        return {
            "/auth/api-key": {"apiKey": "k", "secret": "c2VjcmV0", "passphrase": "p"},
            "/time": 1_800_000_000,
            "/version": {"version": 2},
            "/tick-size": {"minimum_tick_size": "0.001"},
            "/neg-risk": {"neg_risk": False},
        }[path]


@pytest.fixture
def site(monkeypatch):
    pytest.importorskip("py_clob_client_v2")
    from py_clob_client_v2.http_helpers import helpers

    site = Site()
    monkeypatch.setattr(helpers, "request", site.request)
    return site


def run(job):
    async def connected():
        exchange = Polymarket(Keys(SECRET, WALLET, 3))
        await exchange.connect()
        return await job(exchange)

    return asyncio.run(connected())


def waiting(order="0x9", price="0.991", size="100", created=START + 299, side="BUY"):
    return {"id": order, "side": side, "price": price, "original_size": size, "created_at": created}


def test_the_order_waits_at_the_price_asked(site):
    told = []

    async def job(exchange):
        return await exchange.place(MARKET, "down", 0.991, 100, lambda order: told.append(order))

    answer = run(job)
    assert (answer.state, answer.price, answer.shares, answer.order) == (
        "placed", 0.991, 100, "0x9",
    )  # fmt: skip
    (sent,) = site.posted
    assert sent["orderType"] == "GTC" and sent["order"]["tokenId"] == "222"
    assert sent["order"]["side"] == "BUY"
    assert (sent["order"]["makerAmount"], sent["order"]["takerAmount"]) == (
        "99100000", "100000000",
    )  # fmt: skip
    (number,) = told  # known before the order left
    assert re.fullmatch("0x[0-9a-f]{64}", number)


@pytest.mark.parametrize("status, state", [(400, "refused"), (503, "unknown"), (None, "unknown")])
def test_a_placing_without_a_clear_answer(site, status, state):
    from py_clob_client_v2.exceptions import PolyApiException

    site.fail["POST /order"] = PolyApiException(error_msg="Request exception!")
    site.fail["POST /order"].status_code = status

    async def job(exchange):
        return await exchange.place(MARKET, "up", 0.991, 100)

    answer = run(job)
    assert answer.state == state
    assert answer.order.startswith("0x")  # enough to take it out of the book later


def test_cancelled_means_gone(site):
    site.book = [waiting()]

    async def job(exchange):
        first = await exchange.cancel(MARKET, "up", "0x9")
        again = await exchange.cancel(MARKET, "up", "0x9")  # nothing left to cancel
        site.book = [waiting()]
        site.fail["DELETE /order"] = OSError("cut")
        stuck = await exchange.cancel(MARKET, "up", "0x9")
        site.fail["GET /data/orders"] = OSError("cut")
        blind = await exchange.cancel(MARKET, "up", "0x9")
        return first, again, stuck, blind

    assert run(job) == (True, True, False, False)


def test_the_fills_are_read_at_the_price_really_paid(site):
    site.trades = [
        {  # our order waited: someone came to it
            "status": "MATCHED", "match_time": "7", "taker_order_id": "0xother",
            "price": "0.01", "size": "40",
            "maker_orders": [
                {"order_id": "0x9", "price": "0.991", "matched_amount": "30"},
                {"order_id": "0xother", "price": "0.99", "matched_amount": "10"},
            ],
        },
        {  # part of it took what was already for sale, cheaper
            "status": "CONFIRMED", "match_time": "6", "taker_order_id": "0x9",
            "price": "0.98", "size": "20", "maker_orders": [],
        },
        {"status": "FAILED", "taker_order_id": "0x9", "price": "0.98", "size": "99"},
    ]  # fmt: skip
    site.matched = "50"

    async def job(exchange):
        return await exchange.bought(MARKET, "up", ["0x9"], 0.991, pause=0)

    rows = run(job)
    assert [(r.price, r.shares, r.fee) for r in rows] == [(0.991, 30, 0.0), (0.98, 20, None)]
    assert read_fills(site.trades, ["0xnone"], "up") == []


def test_no_answer_is_never_read_as_nothing_bought(site):
    async def job(exchange):
        site.fail["GET /data/trades"] = OSError("cut")
        site.fail["GET /data/order/0x9"] = OSError("cut")
        with pytest.raises(ValueError, match="does not say"):
            await exchange.bought(MARKET, "up", ["0x9"], 0.991, pause=0)

    run(job)


def test_a_fill_that_is_not_listed_yet_is_counted_at_the_order_price(site):
    site.matched = "12"

    async def job(exchange):
        return await exchange.bought(MARKET, "up", ["0x9"], 0.991, tries=2, pause=0)

    (row,) = run(job)
    assert (row.price, row.shares) == (0.991, 12)


def test_a_bid_left_behind_is_found_even_without_its_number(site):
    other = waiting("0xmine-too", price="0.5")
    old = waiting("0xold", created=START - 1000)
    site.book = [waiting("0x7"), other, old]

    async def job(exchange):
        bid = {"id": "", "side": "up", "price": 0.991, "shares": 100, "sent": START + 299}
        return await exchange.leftover(MARKET, bid)

    assert run(job) == []
    assert site.cancelled == ["0x7"]  # never an order that is not this one
    assert [o["id"] for o in site.book] == ["0xmine-too", "0xold"]


def test_a_bid_that_cannot_be_cancelled_is_said(site):
    site.book = [waiting()]
    site.fail["DELETE /order"] = OSError(f"cut {SECRET}")

    async def job(exchange):
        bid = {"id": "0x9", "side": "up", "price": 0.991, "shares": 100, "sent": START + 299}
        with pytest.raises(ValueError, match="may still wait") as problem:
            await exchange.leftover(MARKET, bid)
        assert SECRET[2:] not in str(problem.value)

    run(job)


def test_what_the_order_needs_is_read_ahead_but_not_the_price_step(site):
    async def job(exchange):
        await exchange.warm(MARKET)
        assert "/tick-size" not in site.asked  # it gets finer near the end
        del site.asked[:]
        await exchange.place(MARKET, "up", 0.991, 100)

    run(job)
    assert "/neg-risk" not in site.asked and "/tick-size" in site.asked


def test_a_confirmed_bid_is_the_only_one_taken_out(site):
    """Another order of the same price and size, placed by hand, is not ours."""
    site.book = [waiting("0x9"), waiting("0xby-hand")]

    async def job(exchange):
        bid = {"id": "0x9", "side": "up", "price": 0.991, "shares": 100, "sent": START + 299}
        return await exchange.leftover(MARKET, {**bid, "sure": True})

    run(job)
    assert site.cancelled == ["0x9"] and [o["id"] for o in site.book] == ["0xby-hand"]
