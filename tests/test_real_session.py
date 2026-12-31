import asyncio
import json
import time

import pytest
from helpers import START

from updown import cli, runs
from updown.real import session as real
from updown.real.exchange import Rehearsal, Row
from updown.real.ledger import Ledger, Limits
from updown.real.trader import RealTrader, describe
from updown.runs import Journal
from updown.strategies import make

LIMITS = Limits(order=5, market=8, day=20, loss=15)


class Web:
    """An aiohttp session that always gives the same answer."""

    def __init__(self, body, status=200):
        self.body, self.status = body, status

    def get(self, url, **options):
        return self

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False

    async def json(self, content_type=None):
        return self.body


@pytest.mark.parametrize(
    "body, status, text",
    [
        ({"blocked": True}, 200, "does not accept"),
        ({"blocked": False}, 500, "Could not check"),
        ({}, 200, "Could not check"),
        ({"blocked": "no"}, 200, "Could not check"),
    ],
)
def test_no_order_from_a_place_that_is_not_allowed(body, status, text):
    with pytest.raises(ValueError, match=text):
        asyncio.run(real.check_region(Web(body, status)))


def test_an_allowed_place():
    asyncio.run(real.check_region(Web({"blocked": False})))


class Account:
    def __init__(self, dollars=50.0, allowed=True, clock=START):
        self.dollars, self.allowed, self.time = dollars, allowed, clock

    async def connect(self):
        pass

    async def clock(self):
        return self.time

    async def money(self):
        return self.dollars, self.allowed


@pytest.mark.parametrize(
    "account, text",
    [
        (Account(dollars=0.5), "only"),
        (Account(allowed=False), "not ready"),
        (Account(clock=START + 60), "clock"),
    ],
)
def test_an_account_that_is_not_ready(account, text):
    with pytest.raises(ValueError, match=text):
        asyncio.run(real.check_account(account, lambda: START))


def test_a_ready_account():
    assert asyncio.run(real.check_account(Account(), lambda: START)) == 50


@pytest.mark.parametrize("typed", ["", "yes", "y", "TRADE REAL MONEY"])
def test_only_the_exact_phrase_starts_it(typed):
    with pytest.raises(ValueError, match="Not started"):
        real.confirm(lambda text: typed, [])


def test_the_phrase():
    real.confirm(lambda text: "trade real money", [])


def test_real_money_needs_a_terminal(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr("sys.stdin.isatty", lambda: False, raising=False)
    limits = ["--max-order", "5", "--max-market", "8", "--max-day", "20", "--max-loss", "15"]
    words = ["trade", "fair-price", *limits, "--real", "--data", str(tmp_path)]
    assert cli.main(words) == 1
    assert "in a terminal" in capsys.readouterr().err


def test_the_limits_are_required(tmp_path):
    with pytest.raises(SystemExit):
        cli.main(["trade", "fair-price", "--real", "--max-order", "5"])


class Quiet:
    """Stands for the live data: nothing happens."""

    def __init__(self, board):
        pass

    async def run(self):
        await asyncio.sleep(3600)


def build(folder, clock=time.time):
    ledger = Ledger(folder / "ledger.json", LIMITS, clock)
    trader = RealTrader(make("fair-price"), 100.0, Rehearsal(100.0, 0), ledger, clock=clock)
    return real.Session(trader, ("btc", 5), Journal(folder / "runs", "live"), real=False)


def test_the_page_can_stop_the_bot(tmp_path, monkeypatch):
    monkeypatch.setattr(real, "Live", Quiet)
    session = build(tmp_path)

    async def job():
        task = asyncio.create_task(session.run())
        while not (session.journal.folder / "state.json").exists():
            await asyncio.sleep(0.01)
        (entry,) = runs.states(tmp_path / "runs")
        assert (entry["status"], entry["mode"], entry["bot"]) == ("running", "paper", "live")
        assert [row["max"] for row in entry["limits"]] == [8, 20, 15]
        runs.ask_to_stop(tmp_path / "runs", entry["run"])
        await asyncio.wait_for(task, 5)

    asyncio.run(job())
    state = json.loads((session.journal.folder / "state.json").read_text())
    assert (state["status"], state["reason"]) == ("stopped", "Stopped from the page")


def test_a_market_that_ended_while_the_bot_was_off_is_counted(tmp_path, monkeypatch):
    async def result(session, market):
        return "down"

    monkeypatch.setattr(real.gamma, "result", result)
    now = START + 100
    session = build(tmp_path, lambda: now)
    trader = session.trader
    market = real.Market("btc", 5, START, up_token="1", down_token="2", condition="c")
    trader.ledger.reserve(market.slug, 5, describe(market))
    trader.exchange._rows[market.slug] = [Row("one", "up", "buy", 0.8, 5.0, START + 90)]
    now = START + 1000
    asyncio.run(session.recover(None))
    assert trader.ledger.markets == {}
    assert trader.ledger.lost == pytest.approx(4.056)
    assert trader.ledger.spent == pytest.approx(4)


def test_a_restart_counts_the_splits_the_merges_and_a_bid_left_waiting(tmp_path, monkeypatch):
    async def result(session, market):
        return "up"

    class Account(Rehearsal):
        async def leftover(self, market, bid):
            assert bid["id"] == "0xbid"
            return [Row("0xbid", "up", "buy", 0.99, 3.0, START + 299, 0.0)]

    monkeypatch.setattr(real.gamma, "result", result)
    now = START + 100
    market = real.Market("btc", 5, START, up_token="1", down_token="2", condition="c")
    session = build(tmp_path, lambda: now)
    ledger = session.trader.ledger
    ledger.reserve(market.slug, 5, describe(market))
    ledger.correct(market.slug, 5, 5, 0, did=[START + 10, "split", 5])
    ledger.correct(market.slug, 0, 0, 0, did=[START + 20, "merge", 5])
    ledger.mark(market.slug, {}, bid={"id": "0xbid", "side": "up", "price": 0.99, "shares": 3})

    trader = RealTrader(make("fair-price"), 100.0, Account(100.0), ledger, clock=lambda: now)
    session = real.Session(trader, ("btc", 5), Journal(tmp_path / "runs", "live"), real=False)
    asyncio.run(session.recover(None))
    hand = trader.hands[market.slug]
    assert hand.shares == {"up": 3, "down": 0}
    assert ledger.markets[market.slug]["spent"] == pytest.approx(5 + 2.97)
    assert ledger.markets[market.slug]["risk"] == pytest.approx(2.97)


def test_a_restart_looks_up_a_split_without_answer(tmp_path, monkeypatch):
    now = START + 100
    market = real.Market("btc", 5, START, up_token="1", down_token="2", condition="c")
    session = build(tmp_path, lambda: now)
    trader = session.trader
    trader.ledger.reserve(market.slug, 5, describe(market))
    pending = {"action": "split", "pairs": 5.0, "up": 0.0, "down": 0.0, "until": START + 600}
    trader.ledger.mark(market.slug, {}, pending=pending)
    trader.exchange._split[market.slug] = 5.0  # it did arrive

    async def job():
        await session.recover(None)
        assert trader.ledger.markets[market.slug]["risk"] == 5  # still counted meanwhile
        await asyncio.gather(*trader.asking.values())

    asyncio.run(job())
    assert trader.hands[market.slug].shares == {"up": 5, "down": 5}
    assert "pending" not in trader.ledger.markets[market.slug]
    assert trader.ledger.markets[market.slug]["spent"] == 5
    assert trader.cash == 95


def test_the_summary_says_when_a_strategy_splits(tmp_path):
    trader = build(tmp_path).trader
    assert not any("relayer" in line for line in real.summary(trader, ("btc", 5), 10))
    trader.strategy.makes_pairs = True
    assert any("relayer" in line for line in real.summary(trader, ("btc", 5), 10))
