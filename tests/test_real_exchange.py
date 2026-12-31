import asyncio
import json

import pytest
from helpers import START

from updown.engine import Order
from updown.market import Market
from updown.real.exchange import Keys, Polymarket, _round, clean, read_answer, read_trades

SECRET = "0x" + "4c" * 32  # an invented key, used nowhere
WALLET = "0x" + "1" * 40
MARKET = Market("btc", 5, START, up_token="111", down_token="222", condition="0xabc")


def test_the_keys_never_appear():
    keys = Keys(SECRET, WALLET, 3)
    for text in (repr(keys), str(keys), f"{keys}", repr([keys])):
        assert "4c4c" not in text and "1111" not in text


def test_the_keys_come_from_the_environment_or_are_asked():
    values = {"UPDOWN_PRIVATE_KEY": SECRET, "UPDOWN_WALLET": WALLET, "UPDOWN_SIGNATURE": "1"}
    assert Keys.read(values, None).kind == 1
    asked = iter([SECRET, WALLET])
    assert Keys.read({}, lambda text: next(asked)).wallet == WALLET


@pytest.mark.parametrize(
    "values",
    [("hello", WALLET, "3"), (SECRET, "0x12", "3"), (SECRET, WALLET, "9")],
)
def test_wrong_keys_are_refused_without_showing_them(values):
    names = ("UPDOWN_PRIVATE_KEY", "UPDOWN_WALLET", "UPDOWN_SIGNATURE")
    with pytest.raises(ValueError) as problem:
        Keys.read(dict(zip(names, values)), None)
    assert "4c4c" not in str(problem.value) and "0x12" not in str(problem.value)


def test_an_error_is_cleaned():
    text = clean(f"bad key {SECRET} of {WALLET}, secret aGVsbG8gd29ybGQgaGVsbG8gd29ybGQgaGVsbG8=")
    assert text == "bad key ... of ..., secret ..."


def test_the_answers_of_the_exchange():
    paid = {"success": True, "orderID": "0x9", "makingAmount": "4", "takingAmount": "5"}
    bought = read_answer(paid, buying=True)
    assert (bought.state, bought.price, bought.shares, bought.order) == ("filled", 0.8, 5, "0x9")
    sold = read_answer(paid, buying=False)
    assert (sold.state, sold.price, sold.shares) == ("filled", 1.25, 4)
    assert read_answer({"success": False, "errorMsg": "no match"}, True).state == "refused"
    assert read_answer({"success": True, "status": "delayed"}, True).state == "unknown"
    assert read_answer("what", True).state == "unknown"


def test_only_our_own_finished_trades_are_kept():
    base = {"taker_order_id": "0x9", "side": "BUY", "price": "0.8", "size": "5", "match_time": "7"}
    rows = read_trades(
        [
            {**base, "asset_id": "111", "trader_side": "TAKER"},
            {**base, "asset_id": "222", "status": "FAILED"},
            {**base, "asset_id": "222", "trader_side": "MAKER"},
            {**base, "asset_id": "333"},
        ],
        MARKET,
    )
    assert [(r.side, r.action, r.price, r.shares, r.time) for r in rows] == [
        ("up", "buy", 0.8, 5, 7)
    ]


def test_a_price_is_never_rounded_against_us():
    assert _round(0.849, buying=True) == 0.84
    assert _round(0.841, buying=False) == 0.85
    assert _round(0.29, buying=True) == 0.29
    assert (_round(0.001, True), _round(0.999, False)) == (0.01, 0.99)


class Site:
    """Answers like the exchange, without any network."""

    def __init__(self):
        self.orders = []
        self.fail = None

    def request(self, endpoint, method, headers=None, data=None, params=None):
        path = endpoint.split("polymarket.com", 1)[1].split("?")[0]
        if path == "/order" and method == "POST":
            self.orders.append(json.loads(data))
            if self.fail:
                raise self.fail
            return {"success": True, "orderID": "0x9", "makingAmount": "4", "takingAmount": "5"}
        if path.startswith("/clob-markets/"):
            return {"t": [{"t": "111"}, {"t": "222"}], "mts": 0.01, "nr": False, "fd": {}}
        if path.startswith("/markets-by-token/"):
            return {"condition_id": "0xabc"}
        return {
            "/auth/api-key": {"apiKey": "k", "secret": "c2VjcmV0", "passphrase": "p"},
            "/time": 1_800_000_000,
            "/version": {"version": 2},
            "/tick-size": {"minimum_tick_size": "0.01"},
            "/neg-risk": {"neg_risk": False},
            "/balance-allowance": {"balance": "25000000", "allowances": {"a": "1"}},
        }[path]


@pytest.fixture
def site(monkeypatch):
    pytest.importorskip("py_clob_client_v2")
    from py_clob_client_v2.http_helpers import helpers

    site = Site()
    monkeypatch.setattr(helpers, "request", site.request)
    return site


def test_an_order_with_the_real_library(site):
    async def job():
        exchange = Polymarket(Keys(SECRET, WALLET, 3))
        await exchange.connect()
        assert await exchange.clock() == 1_800_000_000
        assert await exchange.money() == (25, True)
        await exchange.prepare(MARKET)
        answer = await exchange.send(Order("up", "buy", 0.857, dollars=4.0), MARKET, None)
        assert (answer.state, answer.price, answer.shares) == ("filled", 0.8, 5)
        assert SECRET not in repr(vars(exchange)["_options"])

    asyncio.run(job())
    (sent,) = site.orders
    assert sent["orderType"] == "FAK"
    assert sent["order"]["tokenId"] == "111"
    assert sent["order"]["side"] == "BUY"
    assert int(sent["order"]["makerAmount"]) <= 4_000_000
    price = int(sent["order"]["makerAmount"]) / int(sent["order"]["takerAmount"])
    assert price == pytest.approx(0.85, abs=0.001)
    assert SECRET[2:] not in json.dumps(sent)


def test_a_refused_order_and_a_lost_one(site):
    from py_clob_client_v2.exceptions import PolyApiException

    async def job(status):
        exchange = Polymarket(Keys(SECRET, WALLET, 3))
        await exchange.connect()
        site.fail = PolyApiException(error_msg="Request exception!")
        site.fail.status_code = status
        return await exchange.send(Order("up", "sell", 0.01, shares=5), MARKET, None)

    assert asyncio.run(job(400)).state == "refused"
    assert asyncio.run(job(503)).state == "unknown"
    assert asyncio.run(job(None)).state == "unknown"


@pytest.mark.parametrize("word, kind", [("eoa", 0), ("proxy", 1), ("safe", 2), ("Deposit", 3)])
def test_the_kind_of_wallet_can_be_written_like_for_the_maker(word, kind):
    values = {"UPDOWN_PRIVATE_KEY": SECRET, "UPDOWN_WALLET": WALLET, "UPDOWN_SIGNATURE": word}
    assert Keys.read(values, None).kind == kind
