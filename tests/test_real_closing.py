"""The closing bid, with invented prices, a fake exchange and no real waiting."""

import asyncio
import heapq
import itertools
import json

import pytest
from helpers import START, prices

from updown import cli, runs
from updown.fair import Prices
from updown.market import Market
from updown.real import closing_rules, closing_run, closing_web
from updown.real.closing import Closing
from updown.real.closing_rules import Rules, bid_price, would_fill
from updown.real.exchange import Answer, Row
from updown.real.ledger import Ledger, Limits
from updown.runs import Journal

END = START + 300
LIMITS = Limits(order=200, market=200, day=1000, loss=500)


class Time:
    """A clock that only moves when everyone waits."""

    def __init__(self, now=START + 1):
        self.now, self.sleepers, self.number = now, [], itertools.count()

    def __call__(self):
        return self.now

    async def pause(self, seconds):
        wake = asyncio.get_running_loop().create_future()
        heapq.heappush(self.sleepers, (self.now + seconds, next(self.number), wake))
        await wake

    async def run(self, until):
        while True:
            for _ in range(50):
                await asyncio.sleep(0)
            if not self.sleepers or self.sleepers[0][0] > until:
                self.now = max(self.now, until)
                return
            when, _, wake = heapq.heappop(self.sleepers)
            self.now = max(self.now, when)
            if not wake.done():
                wake.set_result(None)


def coin(final=100.1, strike=100.0, known=60, end_price=None, asset="btc"):
    """Prices of one market: the average that starts it and the ones that end it."""
    found = Prices()
    found.add_average(START, strike)
    found.add_average(END, final if end_price is None else end_price)
    first = END - 62
    for second in range(first, first + known):
        found.add_oracle(second, final)
    return found


class Web:
    def __init__(self):
        self.best = 0.98
        self.tape = []
        self.winner = None
        self.asked = []
        self.broken = set()

    async def market(self, asset, minutes, start):
        if "market" in self.broken:
            return None
        return Market(asset, minutes, start, up_token="1", down_token="2", condition="0xab")

    async def result(self, market):
        return self.winner

    async def book(self, token):
        self.asked.append(token)
        if "book" in self.broken:
            raise OSError("no answer")
        bids = [] if self.best is None else [{"price": str(self.best), "size": "10"}]
        return {"bids": bids, "tick_size": "0.001"}

    async def trades(self, condition, start, end):
        if "trades" in self.broken:
            raise OSError("no answer")
        return self.tape


class Exchange:
    def __init__(self):
        self.how, self.dollars = "placed", 1000.0
        self.placed, self.cancelled, self.sold = [], [], []
        self.fills: list[tuple[float, float]] = [(0.99, 30.0)]  # price, shares
        self.stuck = False
        self.sale = Answer("filled", 0.5, 30.0, "s")

    async def money(self):
        return self.dollars, True

    async def warm(self, market):
        pass

    async def place(self, market, side, price, shares, sending=None):
        sending("0xnumber")
        self.placed.append((market.slug, side, price, shares))
        order = "" if self.how == "refused" else "0x9" if self.how == "placed" else "0xnumber"
        return Answer(self.how, price, shares, order, "no" if self.how == "refused" else "")

    async def leftover(self, market, bid):
        if self.stuck:
            raise ValueError(f"An order may still wait in the book of {market.slug}")
        self.cancelled.append(bid["id"])
        return [Row(bid["id"], bid["side"], "buy", p, s, END, 0.0) for p, s in self.fills]

    async def send(self, order, market, book):
        self.sold.append((order.side, order.action, order.limit, order.shares))
        return self.sale


class Game:
    def __init__(self, folder, real=True, found=None, rules=None, limits=LIMITS, markets=1):
        self.time, self.web, self.exchange = Time(), Web(), Exchange() if real else None
        self.events = []
        self.ledger = Ledger(folder / "ledger.json", limits, self.time)
        self.prices = {"btc": found or coin()}
        self.bot = Closing(
            rules or Rules(), markets, self.exchange, self.ledger, self.web, self.prices,
            cash=1000.0, on_event=self.events.append, clock=self.time, pause=self.time.pause,
        )  # fmt: skip

    def play(self, until=END + 400, midway=None):
        async def job():
            task = asyncio.create_task(self.bot.play("btc", 5, START))
            if midway:
                await midway(task)
            await self.time.run(until)
            if not task.done():
                task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            if not task.cancelled() and task.exception():
                raise task.exception()

        asyncio.run(job())

    def texts(self):
        return " | ".join(e.get("text", "") for e in self.events)

    def kinds(self):
        return [e["kind"] for e in self.events]


@pytest.mark.parametrize(
    "best, price",
    [
        (0.5, 0.991),
        (0.990, 0.991),
        (0.991, 0.992),
        (0.993, 0.994),
        (0.994, 0.994),
        (0.995, None),
        (0.999, None),
    ],
)
def test_the_price_of_the_bid(best, price):
    assert bid_price(best, Rules()) == price


def test_what_would_have_filled_it():
    def trade(outcome, side, price, size, when=END, hash="h", wallet="w"):
        return {
            "outcomeIndex": outcome, "side": side, "price": price, "size": size,
            "timestamp": when, "transactionHash": hash, "proxyWallet": wallet,
        }  # fmt: skip

    tape = [
        trade(0, "SELL", 0.99, 30),
        trade(0, "SELL", 0.99, 30),  # the same one, listed twice
        trade(1, "BUY", 0.01, 20, hash="i"),
        trade(1, "BUY", 0.005, 50, hash="j"),  # too cheap to meet our bid
        trade(0, "SELL", 0.995, 40, hash="k"),  # above our price
        trade(0, "BUY", 0.99, 40, hash="l"),
        trade(0, "SELL", 0.99, 40, when=END - 5, hash="m"),  # before the bid
        trade(0, "SELL", 0.99, 40, when=END + 200, hash="n"),  # after it was cancelled
    ]
    assert would_fill(tape, 0, 0.991, END - 1, END + 95) == 50


@pytest.mark.parametrize(
    "bad",
    [{"price": 0.9}, {"price": 0.995}, {"highest": 1.0}, {"capital": 0}, {"margin": -1},
     {"hold": 0}, {"hold": 500}, {"after": -1}, {"after": 100}],
)  # fmt: skip
def test_rules_that_make_no_sense(bad):
    with pytest.raises(ValueError):
        Rules(**bad)


def test_the_original_numbers():
    assert Rules() == Rules(100, 0.991, 0.994, 1.0, 95, 0)


def test_the_bid_is_placed_one_second_before_the_end(tmp_path):
    game = Game(tmp_path)
    seen = []

    async def midway(task):
        await game.time.run(END - 1.5)
        seen.append(len(game.exchange.placed))
        await game.time.run(END - 0.9)
        seen.append(len(game.exchange.placed))

    game.play(midway=midway)
    assert seen == [0, 1]
    assert game.exchange.placed == [(f"btc-updown-5m-{START}", "up", 0.991, 100)]


def test_the_profit_comes_from_the_prices_really_paid(tmp_path):
    game = Game(tmp_path)
    game.play()
    assert game.exchange.cancelled == ["0x9"]
    assert game.ledger.gain == pytest.approx(30 * (1 - 0.99))  # not the price of the order
    assert game.ledger.markets == {} and game.ledger.spent == pytest.approx(29.7)
    assert game.kinds() == ["order", "fill", "cancel", "settled"]
    assert game.bot.profit == pytest.approx(0.3) and game.bot.won == 1
    assert game.bot.bids == {}


def test_the_order_is_noted_before_it_leaves(tmp_path):
    game = Game(tmp_path)
    notes = []
    place = game.exchange.place

    async def looking(market, side, price, shares, sending=None):
        saved = Ledger(tmp_path / "ledger.json", LIMITS, game.time).markets[market.slug]
        notes.append((saved["bid"]["price"], saved["spent"]))
        answer = await place(market, side, price, shares, sending)
        saved = Ledger(tmp_path / "ledger.json", LIMITS, game.time).markets[market.slug]
        notes.append(saved["bid"]["id"])
        return answer

    game.exchange.place = looking
    game.play()
    assert notes == [(0.991, pytest.approx(99.1)), "0xnumber"]


def test_down_wins_below_the_price_to_beat(tmp_path):
    game = Game(tmp_path, found=coin(final=99.9))
    game.play()
    assert game.exchange.placed[0][1] == "down" and game.web.asked == ["2"]


@pytest.mark.parametrize(
    "found, broken, best, text",
    [
        (coin(final=100.005), "", 0.98, "Too close"),
        (coin(known=56), "", 0.98, "prices are known"),
        (coin(), "market", 0.98, "not found"),
        (coin(), "book", 0.98, "book"),
        (coin(), "", None, "book"),
        (coin(), "", 0.996, "already wait"),
        (Prices(), "", 0.98, "price to beat"),
    ],
)
def test_when_there_is_no_bid(tmp_path, found, broken, best, text):
    game = Game(tmp_path, found=found)
    game.web.broken.add(broken)
    game.web.best = best
    game.play()
    assert game.exchange.placed == [] and game.ledger.spent == 0
    assert text in game.texts()


def test_57_prices_are_enough(tmp_path):
    game = Game(tmp_path, found=coin(known=57))
    game.play()
    assert len(game.exchange.placed) == 1


def test_the_limits_and_the_wallet_cap_the_size(tmp_path):
    game = Game(tmp_path, limits=Limits(order=50, market=50, day=100, loss=100))
    game.play()
    assert game.exchange.placed[0][3] == 50  # $50 at 0.991
    game = Game(tmp_path / "b")
    game.exchange.dollars = 20.0
    game.play()
    assert game.exchange.placed[0][3] == 20
    game = Game(tmp_path / "c", markets=4)
    game.play()
    assert game.exchange.placed[0][3] == 25  # the capital is shared


def test_under_five_shares_nothing_is_placed(tmp_path):
    game = Game(tmp_path, limits=Limits(order=4, market=8, day=20, loss=15))
    game.play()
    assert game.exchange.placed == [] and "5 shares" in game.texts()


def test_the_loss_limit_stops_it(tmp_path):
    game = Game(tmp_path, limits=Limits(order=100, market=100, day=500, loss=50))
    game.play()
    assert game.exchange.placed == [] and "lost today" in game.texts()


def test_a_market_already_played_is_left_alone(tmp_path):
    game = Game(tmp_path)
    game.ledger.reserve(f"btc-updown-5m-{START}", 1, {})
    game.play()
    assert game.exchange.placed == []


def test_a_refused_bid_gives_the_money_back(tmp_path):
    game = Game(tmp_path)
    game.exchange.how = "refused"
    game.play()
    assert game.ledger.spent == 0 and game.ledger.markets == {} and game.bot.bids == {}
    assert game.exchange.cancelled == []


def test_a_bid_without_answer_is_still_taken_out_and_counted(tmp_path):
    game = Game(tmp_path)
    game.exchange.how = "unknown"
    game.play()
    assert game.exchange.cancelled == ["0xnumber"]
    assert game.ledger.gain == pytest.approx(0.3)


def test_nothing_filled_costs_nothing(tmp_path):
    game = Game(tmp_path)
    game.exchange.fills = []
    game.play()
    assert game.ledger.spent == 0 and game.ledger.gain == 0 and game.ledger.markets == {}
    assert (game.bot.won, game.bot.lost, game.bot.trades) == (0, 0, 0)


def test_the_winner_comes_from_polymarket_when_the_average_is_missing(tmp_path):
    found = coin()
    del found.official[END]
    game = Game(tmp_path, found=found)
    game.web.winner = "down"
    game.play()
    assert game.ledger.gain == pytest.approx(-29.7) and game.bot.lost == 1


def test_an_unknown_result_stays_at_risk(tmp_path):
    found = coin()
    del found.official[END]
    game = Game(tmp_path, found=found)
    game.play(until=END + 4000)
    (market,) = game.ledger.markets.values()
    assert game.ledger.gain == 0 and market["risk"] == pytest.approx(29.7)


def test_if_the_average_says_otherwise_it_cancels_and_sells(tmp_path):
    game = Game(tmp_path, found=coin(final=100.1, end_price=99.9))
    game.play()
    assert game.exchange.cancelled == ["0x9"]
    assert game.exchange.sold == [("up", "sell", 0.01, 30)]
    assert game.ledger.gain == pytest.approx(0.5 * 30 - 0.07 * 0.25 * 30 - 29.7)
    assert game.ledger.markets == {} and "says otherwise" in game.texts()


def test_an_emergency_sale_without_answer_counts_as_lost(tmp_path):
    game = Game(tmp_path, found=coin(end_price=99.9))
    game.exchange.sale = Answer("unknown")
    game.play()
    assert game.ledger.gain == pytest.approx(-29.7) and len(game.exchange.sold) == 1
    assert "Check your account" in game.texts()


def test_stopping_takes_the_bid_out(tmp_path):
    game = Game(tmp_path)
    game.exchange.fills = []

    async def stop(task):
        await game.time.run(END + 10)
        task.cancel()

    game.play(midway=stop)
    assert game.exchange.cancelled == ["0x9"]
    assert game.ledger.markets == {} and game.bot.bids == {}


def test_stopping_with_fills_keeps_them_for_the_next_start(tmp_path):
    game = Game(tmp_path)

    async def stop(task):
        await game.time.run(END + 10)
        task.cancel()

    game.play(midway=stop)
    (market,) = game.ledger.markets.values()
    assert market["spent"] == pytest.approx(29.7) and market["risk"] == pytest.approx(29.7)
    assert market["bid"]["id"] == "0x9"


def test_a_bid_that_cannot_be_cancelled_is_said_and_kept(tmp_path):
    game = Game(tmp_path)
    game.exchange.stuck = True
    game.play()
    (market,) = game.ledger.markets.values()
    assert market["bid"]["id"] == "0x9" and market["risk"] == pytest.approx(99.1 * 1.05)
    assert "may still wait" in game.texts() and game.bot.bids == {}


def test_after_the_end_it_uses_the_official_average(tmp_path):
    game = Game(tmp_path, found=coin(known=0, final=100.0004), rules=Rules(after=2))
    seen = []

    async def midway(task):
        await game.time.run(END + 1.5)
        seen.append(len(game.exchange.placed))
        await game.time.run(END + 3)
        seen.append(len(game.exchange.placed))

    game.play(midway=midway)
    assert seen == [0, 0]  # 0.04 bp is under the smallest margin of 0.05 bp
    game = Game(tmp_path / "b", found=coin(known=0, final=100.001), rules=Rules(after=2))
    game.play()
    assert len(game.exchange.placed) == 1  # 0.1 bp is enough after the end


def sell_tape(size=40):
    return [
        {"outcomeIndex": 0, "side": "SELL", "price": 0.99, "size": size, "timestamp": END,
         "transactionHash": "h", "proxyWallet": "w"}
    ]  # fmt: skip


def test_on_paper_the_public_trades_judge_the_bid(tmp_path):
    game = Game(tmp_path, real=False)
    game.web.tape = sell_tape()
    seen = []

    async def midway(task):
        await game.time.run(END + 239)
        seen.append("settled" in game.kinds())

    game.play(midway=midway)
    assert seen == [False]  # the list of trades is late, it is read 240 s after the end
    assert game.ledger.gain == pytest.approx(40 * 0.009) and game.ledger.markets == {}
    assert game.texts().count("Book ") == 3


def test_on_paper_unread_trades_are_not_taken_for_none(tmp_path):
    game = Game(tmp_path, real=False)
    game.web.broken.add("trades")
    game.play()
    assert "could not be read" in game.texts()
    assert "settled" not in game.kinds() and (game.bot.won, game.bot.lost) == (0, 0)


def follow(tmp_path, game, series=(("btc", 5),), stop_at=END + 10):
    journal = Journal(tmp_path / "runs", "live")

    async def job():
        async def feed():
            await asyncio.sleep(3600)

        task = asyncio.create_task(closing_run.run(game.bot, list(series), journal, feed()))
        await game.time.run(stop_at)
        (journal.folder / "stop").touch()
        await game.time.run(stop_at + 5)
        await asyncio.wait_for(task, 5)

    asyncio.run(job())
    return journal


def test_the_page_shows_it_and_stops_it(tmp_path):
    game = Game(tmp_path)
    game.exchange.fills = []
    journal = follow(tmp_path, game)
    state = json.loads((journal.folder / "state.json").read_text())
    assert (state["status"], state["reason"], state["mode"]) == (
        "stopped", "Stopped from the page", "real",
    )  # fmt: skip
    (entry,) = runs.states(tmp_path / "runs")
    assert entry["strategy"]["name"] == "Closing bid"
    assert entry["strategy"]["orders"] == [] and entry["limits"][0]["max"] == 200
    assert game.exchange.cancelled == ["0x9"]
    lines = (journal.folder / "events.jsonl").read_text().splitlines()
    assert all(json.loads(line)["strategy"] == "closing" for line in lines)


def test_an_order_that_stays_is_said_when_it_stops(tmp_path, caplog):
    game = Game(tmp_path)
    game.exchange.stuck = True
    journal = follow(tmp_path, game)
    assert "may still wait" in (journal.folder / "events.jsonl").read_text()
    assert "may still wait" in caplog.text


def test_the_next_market_is_taken_when_less_than_40_seconds_are_left(tmp_path):
    game = Game(tmp_path)
    game.time.now = END - 39
    follow(tmp_path, game, stop_at=END + 20)
    assert game.exchange.placed == []


def test_real_money_needs_a_terminal(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(closing_run, "at_a_terminal", lambda: False)
    limits = ["--max-order", "5", "--max-market", "8", "--max-day", "20", "--max-loss", "15"]
    assert cli.main(["closing", *limits, "--real", "--data", str(tmp_path)]) == 1
    assert "in a terminal" in capsys.readouterr().err


def test_the_command_reads_its_settings():
    limits = ["--max-order", "5", "--max-market", "8", "--max-day", "20", "--max-loss", "15"]
    args = cli.build_parser().parse_args(["closing", *limits])
    assert (args.market, args.real) == ([("btc", 5)], False)
    assert closing_run.rules_of(args) == Rules()
    words = ["closing", *limits, "--market", "eth-5", "btc-15", "--after", "2", "--margin", "2"]
    args = cli.build_parser().parse_args(words)
    assert args.market == [("eth", 5), ("btc", 15)]
    assert closing_run.rules_of(args) == Rules(after=2, margin=2)
    assert closing_rules.SMALLEST_SHARES == 5


def test_the_window_of_the_average():
    found = prices(START, END)
    mean, known, last = closing_rules.window(found, END)
    assert (known, last) == (60, END - 3)
    assert mean == pytest.approx(sum(found.oracle[s] for s in range(END - 62, END - 2)) / 60)


class Page:
    """An aiohttp session that answers with the pages given, one after the other."""

    def __init__(self, *answers, status=200):
        self.answers, self.status, self.asked = list(answers), status, []

    def get(self, url, params=None, **options):
        self.asked.append((url.split(".com")[1], dict(params)))
        return self

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False

    async def json(self, content_type=None):
        return self.answers.pop(0)


def test_the_book_and_the_trades_of_the_public_pages():
    session = Page({"bids": []})
    assert asyncio.run(closing_web.Web(session).book("7")) == {"bids": []}
    assert session.asked == [("/book", {"token_id": "7"})]
    session = Page([{}] * 1000, [{}] * 3)
    assert len(asyncio.run(closing_web.Web(session).trades("0xab", 5, 9))) == 1003
    assert [p["offset"] for _, p in session.asked] == [0, 1000]
    assert session.asked[0][1]["start"] == 5 and session.asked[0][1]["end"] == 9


def test_a_page_that_does_not_come_is_an_error():
    with pytest.raises(ValueError):
        asyncio.run(closing_web.Web(Page(None)).trades("0xab", 5, 9))
    with pytest.raises(ValueError):
        asyncio.run(closing_web.Web(Page(None, status=500)).book("7"))


def test_a_second_interruption_does_not_leave_the_bid(tmp_path):
    game = Game(tmp_path)
    game.exchange.fills = []
    leftover = game.exchange.leftover

    async def slow(market, bid):
        await game.time.pause(5)  # the exchange takes a moment to cancel
        return await leftover(market, bid)

    game.exchange.leftover = slow

    async def twice(task):
        await game.time.run(END + 10)
        task.cancel()
        await game.time.run(END + 11)
        task.cancel()

    game.play(midway=twice)
    assert game.exchange.cancelled == ["0x9"] and game.bot.bids == {}


def test_the_average_of_the_exact_second_is_waited_for(tmp_path):
    found = coin(final=100.1)
    del found.official[END]
    found.add_average(END - 1, 99.9)  # the one before says the other side
    game = Game(tmp_path, found=found)

    async def midway(task):
        await game.time.run(END + 3)
        found.add_average(END, 100.1)

    game.play(midway=midway)
    assert game.exchange.sold == [] and game.ledger.gain == pytest.approx(0.3)


def test_the_account_is_read_before_the_last_second(tmp_path):
    game = Game(tmp_path)
    read = []
    money = game.exchange.money

    async def looking():
        read.append(game.time.now)
        return await money()

    game.exchange.money = looking
    game.play()
    assert read and max(read) <= END - 10


def test_every_event_says_enough_for_the_page(tmp_path):
    game = Game(tmp_path, found=coin(final=100.1, end_price=99.9))
    game.play()
    sale = next(e for e in game.events if e.get("action") == "sell")
    assert sale["profit"] == pytest.approx(0.5 * 30 - 0.07 * 0.25 * 30 - 29.7)
    settled = next(e for e in game.events if e["kind"] == "settled")
    assert settled["side"] == "down"  # the one that won
    cancel = next(e for e in game.events if e["kind"] == "cancel")
    assert cancel["text"] == "70 shares not bought"


@pytest.mark.parametrize("how, sure", [("placed", True), ("unknown", False)])
def test_the_ledger_knows_if_the_exchange_confirmed_the_bid(tmp_path, how, sure):
    game = Game(tmp_path)
    game.exchange.how, game.exchange.stuck = how, True
    game.play()
    (market,) = game.ledger.markets.values()
    assert market["bid"].get("sure", False) is sure
