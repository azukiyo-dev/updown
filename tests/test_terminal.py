"""The live screen of `updown trade`: what it says at several widths, with a fake clock."""

import asyncio
import io
import logging
import re

import pytest
from helpers import START, book, moment, prices

from updown import cli, runs, terminal
from updown.engine import Hand
from updown.market import Market
from updown.real.exchange import Rehearsal
from updown.real.ledger import Ledger, Limits
from updown.real.session import Session
from updown.real.trader import RealTrader
from updown.strategies import make


def session_of(folder, real=False, clock=lambda: START + 255):
    ledger = Ledger(folder / "ledger.json", Limits(5, 8, 20, 15), clock)
    trader = RealTrader(make("favorite"), 100, Rehearsal(100, 0), ledger, clock=clock)
    session = Session(trader, ("btc", 5), runs.Journal(folder / "runs", "live"), real=real)
    return session


def late_moment(price=100.05):
    return moment(45, book(0.90, 0.92), prices(START - 1000, START + 255, price=price))


def playing(folder, **more):
    """A bot with a position, an order on its way, a market awaiting its result and events."""
    session = session_of(folder, **more)
    trader, now = session.trader, late_moment()
    session.seat.moment = now
    hand = trader.hand(now.market)
    hand.shares["up"], hand.paid["up"], hand.money, hand.entries = 10.0, 8.0, -8.0, 1
    old = Market("btc", 5, START - 300, strike=99.5)
    trader.hands[old.slug] = Hand(old)
    trader.hands[old.slug].shares["down"] = 4.0
    trader.hands[old.slug].paid["down"] = 2.0
    trader.hands[old.slug].entries = 2
    trader.cash, trader.won, trader.lost, trader.fees = 90.0, 3, 1, 0.12
    order = {"kind": "order", "action": "buy", "side": "up", "market": now.market.slug}
    fill = order | {"kind": "fill", "price": 0.8, "shares": 10.0, "fee": 0.1, "delay": 182}
    session.recent.append(order | {"time": START + 100, "price": 0.83, "quote": 0.81, "fair": 0.9})
    session.recent.append(fill | {"time": START + 100})
    refused = order | {"kind": "refused", "text": "Moved", "delay": 410, "time": START + 200}
    session.recent.append(refused)
    return session


def said(rows):
    return "\n".join("".join(text for text, _ in row) for row in rows)


def shown(session, width=100, height=80, **more):
    """One second after the last tick of the market."""
    return said(terminal.draw(session, START + 256, width, height, **more))


@pytest.mark.parametrize("width", [30, 45, 60, 80, 100, 180])
@pytest.mark.parametrize("height", [5, 24, 90])
def test_it_fits_the_window(tmp_path, width, height):
    rows = terminal.draw(playing(tmp_path), START + 255, width, height)
    assert len(rows) <= height
    assert all(sum(len(text) for text, _ in row) < width for row in rows)


def test_what_the_screen_says(tmp_path):
    text = shown(playing(tmp_path), started=START + 190)
    assert "ON PAPER" in text and "REAL" not in text
    assert "Favorite" in text and "Bitcoin 5 minutes" in text
    assert "UTC" in text and "up 0:01:06" in text
    assert "3 won, 1 lost (75%)" in text
    assert "1 filled, 1 refused" in text and "Fees $0.12" in text
    assert "median 296 ms" in text and "182 to 410 ms (2 orders)" in text
    assert "worth now $101.00" in text
    assert "Spent in this market" in text and "Lost today" in text and "$5 per order" in text
    assert "book 1.0 s" in text and "oracle" in text and "Binance" in text
    assert "44 s left" in text and "Price to beat $100.00" in text
    assert "favorite Up 92¢" in text and "Fair price" in text
    assert "92¢" in text and "1000" in text
    assert "Price" in text and "above 88¢" in text
    assert "10.0 shares at 80¢" in text and "cost $8.00" in text and "worth $9.00" in text
    assert "Waiting for a result" in text and "4.0 shares" in text and "$99.50" in text
    assert "Last events" in text and "refused" in text and "Moved" in text and "410 ms" in text
    assert "chance 90%" in text and "asked 81¢" in text
    assert "Ctrl+C to stop" in text.splitlines()[-1]


def test_the_newest_event_comes_first(tmp_path):
    text = shown(playing(tmp_path))
    assert text.index("Moved") < text.index("chance 90%")


def test_an_order_on_its_way(tmp_path):
    session = session_of(tmp_path)

    async def job():
        session.seat.moment = late_moment()
        session.trader.tick(late_moment())
        text = shown(session)
        await asyncio.wait(list(session.trader.asking.values()))
        return text

    text = asyncio.run(job())
    assert "On its way" in text and "buy Up at 93¢ at most" in text


def test_before_the_first_market(tmp_path):
    session = session_of(tmp_path)
    text = shown(session)
    assert "Waiting for the market and the prices" in text and "Ctrl+C" in text


def test_a_halt_and_the_warnings_are_shown(tmp_path):
    session = playing(tmp_path)
    session.trader.halted = "$15.00 lost today: the limit is reached"
    text = shown(session, warnings=["The account does not answer: timeout"])
    assert "the limit is reached" in text and "The account does not answer" in text


def test_real_money_says_so(tmp_path):
    text = shown(playing(tmp_path, real=True), wallet=(210.0, START + 60))
    assert "REAL MONEY" in text and "ON PAPER" not in text
    assert "wallet $210.00 (read 3 min ago)" in text


def test_the_wallet_is_read_after_a_market_and_without_an_order(tmp_path):
    session = playing(tmp_path, real=True)
    screen = terminal.Screen(session, Screenful(), size=lambda: (80, 24), wallet=50.0)

    async def look():
        screen._read_wallet()
        await asyncio.sleep(0.01)
        return screen.wallet[0]

    async def job():
        session.trader.waiting.append((0, "a market", None))
        first = await look()  # an order is on its way
        session.trader.waiting.clear()
        return first, await look()

    assert asyncio.run(job()) == (50.0, 100)


def test_the_limit_price_once_the_edge_is_there(tmp_path):
    session = playing(tmp_path)
    session.trader.strategy = make("fair-price:Five orders")
    session.trader.hands.clear()
    session.seat.moment = moment(30, book(0.70, 0.72), prices(START - 1000, START + 270, 100.05))
    text = shown(session)
    assert "Buys up to Up at" in text and "Edge" in text


def test_the_books_are_side_by_side_only_when_there_is_room(tmp_path):
    session = playing(tmp_path)
    wide = next(row for row in shown(session, width=100).splitlines() if "Up book" in row)
    narrow = next(row for row in shown(session, width=50).splitlines() if "Up book" in row)
    assert "Down book" in wide and "Down book" not in narrow


def test_nothing_is_lost_on_a_narrow_window(tmp_path):
    words = " ".join(shown(playing(tmp_path), width=50, height=200).split())
    assert "wants from 60 to 30 s left" in words
    assert "this market at bid +$1.00" in words
    assert "worth $9.00 now (+$1.00)" in words and "price to beat $99.5000" in words
    assert "asked 81¢, 200 s left, chance 90%, edge 7.9¢" in words


def test_prices_of_small_coins_keep_their_digits():
    assert terminal.coin(63120.5) == "$63,120.50"
    assert terminal.coin(2.5) == "$2.5000"
    assert terminal.coin(0.123456) == "$0.12346"
    assert terminal.coin(None) == "--"


class Screenful(io.StringIO):
    def isatty(self):
        return True


def test_the_terminal_is_given_back_clean(tmp_path):
    session, stream = playing(tmp_path), Screenful()
    before = list(logging.getLogger().handlers)
    screen = terminal.Screen(session, stream, size=lambda: (100, 40))
    with screen:
        logging.getLogger("updown.real").warning("Something odd")
        logging.getLogger("updown.real").info("Not on the screen")
        screen.show()
    out = stream.getvalue()
    assert out.startswith("\x1b[?1049h") and "\x1b[?25l" in out
    assert out.index("\x1b[?25h") < out.index("\x1b[?1049l")
    assert "Something odd" in out and "Not on the screen" not in out
    assert logging.getLogger().handlers == before
    assert "Something odd" in (session.journal.folder / "log.txt").read_text(encoding="utf-8")
    after = out.split("\x1b[?1049l")[1]
    assert "3 won, 1 lost" in after and "Something odd" in after and "\x1b" not in after


def test_it_is_given_back_after_an_error_too(tmp_path):
    session, stream = playing(tmp_path), Screenful()
    before = list(logging.getLogger().handlers)
    with pytest.raises(RuntimeError), terminal.Screen(session, stream, size=lambda: (80, 24)):
        raise RuntimeError("boom")
    assert "\x1b[?1049l" in stream.getvalue()
    assert logging.getLogger().handlers == before


def test_a_frame_is_drawn_over_the_last_one(tmp_path):
    stream = Screenful()
    screen = terminal.Screen(playing(tmp_path), stream, size=lambda: (80, 24))
    screen.show()
    stream.seek(0)
    stream.truncate()
    screen.show()
    frame = stream.getvalue()
    assert frame.startswith("\x1b[H") and "\x1b[2J" not in frame and frame.endswith("\x1b[J")
    assert not re.search(r"\x1b\[(32|92)m", frame)  # no green


def test_a_drawing_mistake_never_stops_the_bot(tmp_path, monkeypatch, caplog):
    screen = terminal.Screen(playing(tmp_path), Screenful(), size=lambda: (80, 24))
    monkeypatch.setattr(terminal, "draw", lambda *a, **k: 1 / 0)
    screen.show()
    screen.show()
    assert [r.message for r in caplog.records].count("The screen could not be drawn") == 1


def test_the_screen_follows_a_job_until_it_ends(tmp_path):
    stream = Screenful()
    screen = terminal.Screen(playing(tmp_path), stream, size=lambda: (80, 24), every=0.001)

    async def job():
        await asyncio.sleep(0.02)
        return "done"

    assert asyncio.run(screen.during(job())) == "done"
    assert stream.getvalue().count("\x1b[H") >= 2


def test_a_screen_only_on_a_terminal(monkeypatch, tmp_path):
    assert terminal.Screen(session_of(tmp_path), io.StringIO()).usable() is False
    monkeypatch.setenv("TERM", "dumb")
    assert terminal.Screen(session_of(tmp_path), Screenful()).usable() is False


def test_trade_has_a_plain_option():
    limits = "--max-order 1 --max-market 1 --max-day 1 --max-loss 1".split()
    parser = cli.build_parser()
    assert parser.parse_args(["trade", "favorite", *limits]).plain is False
    assert parser.parse_args(["trade", "favorite", "--plain", *limits]).plain is True
