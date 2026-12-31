"""The live screen of `updown trade`, drawn with plain ANSI codes: no library needed."""

from __future__ import annotations

import asyncio
import logging
import os
import re
import shutil
import signal
import sys
import time
from collections import deque
from collections.abc import Awaitable, Callable
from statistics import median

from updown import rules
from updown.real.exchange import clean
from updown.real.session import Session
from updown.watch import cents, gain, live, money, read_slug

log = logging.getLogger("updown.real")
Row = list[tuple[str, str]]  # the pieces of one line: text and style

BOLD, DIM, ALERT, BADGE = "1", "2", "1;7", "7;1"
UP, DOWN = "33", "94"  # amber and blue, as on the page
CONSOLE_CODES = 0x0001 | 0x0004  # Windows: processed output, ANSI codes
ENTER = "\x1b[?1049h\x1b[?25l\x1b[?7l"  # second screen, no cursor, no line wrap
LEAVE = "\x1b[?7h\x1b[?25h\x1b[?1049l"
EVENTS = 12  # rows of the last events


def coin(value: float | None) -> str:
    """The price of a coin, with more digits when it is small."""
    if value is None:
        return "--"
    digits = 2 if value >= 100 else 4 if value >= 1 else 5
    return f"${value:,.{digits}f}"


def _row(*pieces) -> Row:
    return [piece if isinstance(piece, tuple) else (str(piece), "") for piece in pieces]


def _named(name: str, *pieces) -> Row:
    return _row((f"{name:<11}", DIM), *pieces)


def _signed(value: float) -> tuple[str, str]:
    return gain(value), UP if value >= 0.005 else DOWN if value <= -0.005 else ""


def _clock(at: float) -> str:
    return time.strftime("%H:%M:%S", time.gmtime(at))


def _span(seconds: float) -> str:
    minutes, seconds = divmod(int(max(0, seconds)), 60)
    return f"{minutes // 60}:{minutes % 60:02}:{seconds:02}"


def _length(row: Row) -> int:
    return sum(len(text) for text, _ in row)


def _cut(row: Row, width: int) -> Row:
    kept = []
    for text, style in row:
        if width <= 0:
            break
        kept.append((text[:width], style))
        width -= len(text)
    return kept


def _wrap(row: Row, width: int) -> list[Row]:
    """A line too long for the window goes on below, under the names of the lines."""
    if _length(row) <= width:
        return [row]
    lines, line, used = [], [], 0
    for text, style in row:
        for word in re.findall(r"[^ ]+ *| +", text):
            if used > 11 and used + len(word.rstrip()) > width:
                lines.append(line)
                line, used = [(" " * 11, "")], 11
                word = word.lstrip()
            if word:
                line.append((word, style))
                used += len(word)
    return [*lines, line]


def draw(
    session: Session,
    now: float,
    width: int,
    height: int,
    warnings: list[str] | tuple = (),
    wallet: tuple[float, float] | None = None,
    started: float | None = None,
) -> list[Row]:
    """The whole screen, at most `height` lines of less than `width` characters.
    `wallet` is its dollars and when they were read."""
    trader, moment = session.trader, session.seat.moment
    rows = [*_header(session, now, width, started), []]
    rows += [_row((f" {text} ", ALERT)) for text in (trader.halted, session.board.problem) if text]
    seen = live(trader, moment, now) if moment else None
    rows += [*_money(trader, seen, now, wallet), *_orders(session.recent)]
    rows += _limits(trader, width)
    if seen:
        rows += _feeds(seen["feeds"])
        rows += [[], *_market(trader, moment, seen, now, width)]
    else:
        rows += [[], _row(("Waiting for the market and the prices...", BOLD))]
    rows += _inventory(trader, moment.market.slug if moment else "")
    if warnings:
        rows += [[], _row(("Warnings", BOLD)), *(_row(text) for text in warnings)]
    rows += _events(session.recent, width)
    values = ", ".join(f"{key} {value:g}" for key, value in trader.strategy.values.items())
    rows += [[], _named("Settings", (values, DIM))]
    rows = [line for row in rows for line in _wrap(row, width - 1)]
    if len(rows) >= height:
        rows = [row for row in rows if row]
    rows = [*rows[: max(0, height - 1)], _row(("Ctrl+C to stop", DIM))]
    return [_cut(row, width - 1) for row in rows]


def _header(session: Session, now: float, width: int, started: float | None) -> list[Row]:
    strategy, (asset, minutes) = session.trader.strategy, session.series
    badge = " REAL MONEY " if session.real else " ON PAPER "
    name = strategy.name + (f" ({strategy.preset})" if strategy.preset else "")
    left = [(badge, BADGE), (f" {name}, {rules.ASSETS[asset]} {minutes} minutes", BOLD)]
    right = f"{_clock(now)} UTC"
    if started is not None:
        right += f", up {_span(now - started)}"
    gap = width - 1 - _length(left) - len(right)
    if gap < 2:
        return [left, _row((right, DIM))]
    return [[*left, (" " * gap, ""), (right, DIM)]]


def _money(trader, seen: dict | None, now: float, wallet) -> list[Row]:
    held = trader.capital - trader.cash
    pieces = f"free {money(trader.cash)}   in positions {money(held)}"
    hand = trader.hands.get(seen["market"]["slug"]) if seen else None
    if hand and sum(hand.paid.values()) > 0:  # this market at the price it can sell at
        value = seen["strategy"]["at_bid"] - hand.money
        pieces += f"   worth now {money(trader.capital - sum(hand.paid.values()) + value)}"
    if wallet:
        dollars, read = wallet
        ago = now - read
        pieces += f"   wallet {money(dollars)}"
        pieces += f" (read {ago / 60:.0f} min ago)" if ago >= 60 else ""
    profit = [("session ", ""), _signed(trader.profit)]
    profit += [("   today ", ""), _signed(trader.ledger.gain)]
    if seen and seen["strategy"]["entries"]:
        profit += [("   this market at bid ", ""), _signed(seen["strategy"]["at_bid"])]
    won, lost = trader.won, trader.lost
    rate = f" ({won / (won + lost):.0%})" if won + lost else ""
    return [
        _named("Money", pieces),
        _named("Profit", *profit),
        _named("Markets", f"{won} won, {lost} lost{rate}   Fees {money(trader.fees)}"),
    ]


def _orders(recent) -> list[Row]:
    """Refusals that have a delay were sent. The others were stopped by a limit."""
    answers = [e for e in recent if e["kind"] in ("fill", "refused")]
    filled = sum(e["kind"] == "fill" for e in answers)
    refused = sum(e["kind"] == "refused" and "delay" in e for e in answers)
    rows = [_named("Orders", f"{filled} filled, {refused} refused")]
    delays = sorted(e["delay"] for e in answers if e.get("delay") is not None)
    if delays:
        slow = delays[min(len(delays) - 1, int(0.9 * len(delays)))]
        text = f"median {median(delays):.0f} ms   90% {slow} ms"
        text += f"   from {delays[0]} to {delays[-1]} ms ({len(delays)} orders)"
        rows.append(_named("Delay", text))
    return rows


def _limits(trader, width: int) -> list[Row]:
    rows = []
    for number, limit in enumerate(trader.ledger.used()):
        used, most = limit["used"], limit["max"]
        full = min(10, round(10 * used / most)) if most else 10
        bar = "[" + "#" * full + "-" * (10 - full) + "]" if width >= 70 else ""
        text = f"{limit['name']:<21} {money(used):>8} of {money(most):<8} {bar}"
        rows.append(_named("" if number else "Limits", text))
    rows.append(_named("", f"${trader.ledger.limits.order:g} per order at most"))
    return rows


def _feeds(feeds: dict) -> list[Row]:
    pieces = []
    for name, label in (("book", "book"), ("oracle", "oracle"), ("binance", "Binance")):
        if name in feeds:
            age = feeds[name] / 1000
            style = ALERT if age > 8 else BOLD if age > 3 else ""
            pieces += [(f"{label} {age:.1f} s", style), ("   ", "")]
    return [_named("Feeds", *pieces[:-1])]


def _market(trader, moment, seen: dict, now: float, width: int) -> list[Row]:
    market, strategy = seen["market"], trader.strategy
    start, end = market["start"] / 1000, market["end"] / 1000
    if now < start:
        left = f"starts in {start - now:.0f} s"
    else:
        left = f"{end - now:.0f} s left" if now < end else "over"
    title = f"Market {_clock(start)[:5]} to {_clock(end)[:5]} UTC"
    rows = [_row((title, BOLD), "   ", (left, BOLD))]

    strike, price = market["strike"], market["price"]
    pieces = [f"Price to beat {coin(strike) if strike else 'waiting'}", f"price {coin(price)}"]
    if strike and price:
        pieces.append(f"{(price - strike) / strike * 1e4:+.1f} bp")
    middle = moment.book.middle()
    if middle is not None:
        side = "up" if middle >= 0.5 else "down"
        ask = moment.ask(side)
        pieces.append(f"favorite {side.title()}" + (f" {cents(ask)}" if ask else ""))
    rows.append(_row("   ".join(pieces)))

    fair = moment.fair()
    if fair:
        text = f"Up {fair.up:.1%}"
        if getattr(strategy, "caution", 1.0) != 1.0:
            text += f"   with caution {market['chance']:.1%}"
        text += f"   average {coin(fair.average)}, {fair.known} of 60 known"
        rows.append(_named("Fair price", text))

    rows += _books(moment, width)
    waits = seen["strategy"]["waits"]
    for number, wait in enumerate(waits):
        mark = ("yes ", BOLD) if wait["met"] else ("no  ", DIM)
        text = f"{wait['name']:<12} {wait['now']:<14} wants {wait['want']}"
        rows.append(_named("" if number else "Waits for", mark, text))
    for wait in waits:
        if "limit" in wait:
            rows.append(_named("Buys up to", f"{wait['side'].title()} at {cents(wait['limit'])}"))
    hand = trader.hands.get(market["slug"])
    if hand:
        rows += _position(hand, moment)
    for order in seen["strategy"]["sending"]:
        most = "at most" if order["action"] == "buy" else "at least"
        size = money(order["dollars"]) if order["action"] == "buy" else f"{order['shares']:.1f}"
        text = f"{order['action']} {order['side'].title()} at {cents(order['price'])} {most}"
        rows.append(_named("On its way", (f"{text} for {size}", BOLD)))
    return rows


def _books(moment, width: int) -> list[Row]:
    books = []
    for side, style in (("up", UP), ("down", DOWN)):
        bids, asks = moment.book.bids(side)[:3], moment.book.asks(side)[:3]
        head = f"{'bid':>6} {'shares':>7}   {'ask':>6} {'shares':>7}"
        lines = [(f"{side.title()} book", style), (head, DIM)]
        lines += [(f"{_level(bids, i)}   {_level(asks, i)}", "") for i in range(3)]
        books.append([(text.ljust(32), style) for text, style in lines])
    if width >= 70:
        return [[left, ("  ", ""), right] for left, right in zip(*books)]
    return [[piece] for book in books for piece in book]


def _level(levels: list, number: int) -> str:
    if number >= len(levels):
        return " " * 14
    price, shares = levels[number]
    return f"{cents(price):>6} {shares:>7.0f}"


def _position(hand, moment) -> list[Row]:
    rows = []
    for side, shares in hand.shares.items():
        if shares <= 0:
            continue
        cost, bid = hand.paid[side], moment.bid(side)
        text = f"{side.title()} {shares:.1f} shares at {cents(hand.average(side))}"
        text += f", cost {money(cost)}"
        pieces = [(text, BOLD)]
        if bid is not None:
            worth = shares * bid
            pieces += [(f", worth {money(worth)} now (", ""), _signed(worth - cost), (")", "")]
        entries = f"{hand.entries} entry" if hand.entries == 1 else f"{hand.entries} entries"
        rows.append(_named("" if rows else "Position", *pieces, (f"  {entries}", DIM)))
    return rows


def _inventory(trader, current: str) -> list[Row]:
    """The markets that are over, where it still waits to know who won."""
    rows = []
    for slug, hand in trader.hands.items():
        if slug == current or not hand.played:
            continue
        held = ", ".join(f"{s.title()} {n:.1f} shares" for s, n in hand.shares.items() if n > 0)
        text = f"{_clock(hand.market.start)[:5]}  {held or 'nothing held'}"
        text += f"  cost {money(sum(hand.paid.values()))}  sold {hand.sales}"
        text += f"  bought {hand.entries}  price to beat {coin(hand.market.strike)}"
        rows.append(_row(text))
    return [[], _row(("Waiting for a result", BOLD)), *rows] if rows else []


def _events(recent, width: int) -> list[Row]:
    wide = width >= 80
    head = f"{'time':<9} {'market':<7}" if wide else f"{'time':<9}"
    head += f"{'event':<8} {'side':<5} {'price':>6} {'shares':>7} {'money':>8}  detail"
    rows = [[], _row(("Last events", BOLD)), _row((head, DIM))]
    for event in list(recent)[-EVENTS:][::-1]:
        parsed = read_slug(event.get("market"))
        side = event.get("side") or ""
        price, shares = event.get("price"), event.get("shares")
        amount = ""
        if event.get("profit") is not None:
            amount = gain(event["profit"])
        elif event["kind"] == "fill" and price and shares:
            amount = money(price * shares)
        text = f"{_clock(event['time']):<9} "
        if wide:
            text += f"{_clock(parsed[2])[:5] if parsed else '':<7}"
        text += f"{event['kind']:<8} "
        rest = f" {cents(price) if price else '':>6} {f'{shares:.1f}' if shares else '':>7}"
        rest += f" {amount:>8}  {_detail(event, parsed)}"
        color = UP if side == "up" else DOWN if side == "down" else ""
        rows.append(_row(text, (f"{side.title():<5}", color), rest))
    return rows


def _detail(event: dict, parsed: tuple | None) -> str:
    found = [event.get("text")]
    quote, fair = event.get("quote"), event.get("fair")
    if event["kind"] == "order" and quote is not None:
        found.append(f"asked {cents(quote)}")
        if parsed:
            found.append(f"{parsed[2] + parsed[1] * 60 - event['time']:.0f} s left")
        if fair is not None:
            edge = fair - quote - rules.fee(quote)
            found += [f"chance {fair:.0%}", f"edge {cents(edge)}"]
    if event.get("delay") is not None:
        found.append(f"{event['delay']} ms")
    return ", ".join(str(part) for part in found if part)


def _paint(row: Row) -> str:
    plain = "NO_COLOR" in os.environ
    return "".join(
        f"\x1b[{style}m{text}\x1b[0m" if style and not (plain and style in (UP, DOWN)) else text
        for text, style in row
    )


def _console_mode() -> int | None:
    """How the Windows console reads what we write, or None if there is no console."""
    import ctypes

    mode, kernel = ctypes.c_uint32(), ctypes.windll.kernel32
    if not kernel.GetConsoleMode(kernel.GetStdHandle(-11), ctypes.byref(mode)):
        return None
    return mode.value


def _set_console_mode(mode: int) -> bool:
    import ctypes

    kernel = ctypes.windll.kernel32
    return bool(kernel.SetConsoleMode(kernel.GetStdHandle(-11), mode))


class _Keep(logging.Handler):
    """Keeps the warnings to show them on the screen, instead of writing over it."""

    def __init__(self, kept: deque):
        super().__init__(logging.WARNING)
        self.kept = kept

    def emit(self, record: logging.LogRecord) -> None:
        first = record.getMessage().strip().split("\n")[0]
        self.kept.append(f"{_clock(record.created)} {first}")


class Screen:
    """Takes the whole terminal while the bot runs, and gives it back as it was."""

    def __init__(
        self,
        session: Session,
        stream=None,
        size: Callable[[], tuple[int, int]] | None = None,
        every: float = 0.5,
        wallet: float | None = None,
    ):
        self.session, self.stream, self.every = session, stream or sys.stdout, every
        self.size = size or (lambda: tuple(shutil.get_terminal_size((100, 30))))
        self.clock = session.trader.clock
        self.started = self.clock()
        self.wallet = None if wallet is None else (wallet, self.started)
        self.warnings: deque[str] = deque(maxlen=20)
        self._console: int | None = None
        self._drawn: tuple[int, int] | None = None
        self._failed: set[str] = set()
        self._settled = 0
        self._reading: asyncio.Task | None = None

    def usable(self) -> bool:
        """The output is a terminal that can be redrawn in place."""
        if not self.stream.isatty() or os.environ.get("TERM") == "dumb":
            return False
        if os.name != "nt":
            return True
        self._console = _console_mode()
        return self._console is not None and _set_console_mode(self._console | CONSOLE_CODES)

    def __enter__(self) -> Screen:
        root = logging.getLogger()
        self._handlers = root.handlers[:]
        path = self.session.journal.folder / "log.txt"
        self._file = logging.FileHandler(path, encoding="utf-8", delay=True)
        self._file.setLevel(logging.WARNING)
        self._file.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
        root.handlers = [_Keep(self.warnings), self._file]
        logging.captureWarnings(True)
        # A polite kill gives the terminal back too.
        self._term = signal.signal(signal.SIGTERM, signal.default_int_handler)
        self.stream.write(ENTER)
        return self

    def __exit__(self, *error) -> None:
        try:
            self.stream.write(LEAVE)
            self.stream.flush()
        finally:
            if self._console is not None:
                _set_console_mode(self._console)
            signal.signal(signal.SIGTERM, self._term)
            logging.captureWarnings(False)
            logging.getLogger().handlers = self._handlers
            self._file.close()
        self.stream.write("\n".join(self.summary()) + "\n")
        self.stream.flush()

    def summary(self) -> list[str]:
        """What stays on the terminal afterwards."""
        trader = self.session.trader
        lines = [
            f"{'Real money' if self.session.real else 'On paper'}: session {gain(trader.profit)},"
            f" today {gain(trader.ledger.gain)}, {trader.won} won, {trader.lost} lost."
        ]
        if trader.halted:
            lines.append(trader.halted)
        return lines + list(self.warnings)[-5:]

    def show(self) -> None:
        try:
            width, height = self.size()
            warnings = list(self.warnings)[-4:]
            now = self.clock()
            rows = draw(self.session, now, width, height, warnings, self.wallet, self.started)
            clear = "\x1b[2J" if (width, height) != self._drawn else ""
            self._drawn = (width, height)
            frame = "\x1b[K\n".join(map(_paint, rows))
            self.stream.write(f"\x1b[H{clear}{frame}\x1b[K\x1b[J")
            self.stream.flush()
        except Exception as problem:  # a mistake here must never stop the bot
            if repr(problem) not in self._failed:
                self._failed.add(repr(problem))
                log.exception("The screen could not be drawn")

    async def during(self, job: Awaitable):
        """Keep the screen up to date until the job ends."""
        drawing = asyncio.create_task(self._keep_drawing())
        try:
            return await job
        finally:
            drawing.cancel()

    async def _keep_drawing(self) -> None:
        while True:
            self.show()
            self._read_wallet()
            await asyncio.sleep(self.every)

    def _read_wallet(self) -> None:
        """Only after a market is settled and with no order on its way, so that asking
        for the balance never makes an order wait."""
        trader = self.session.trader
        settled = trader.won + trader.lost
        if self.wallet is None or settled == self._settled or trader.waiting:
            return
        self._settled = settled
        self._reading = asyncio.create_task(self._ask_wallet())

    async def _ask_wallet(self) -> None:
        try:
            dollars, _ = await self.session.trader.exchange.money()
            self.wallet = (dollars, self.clock())
        except Exception as problem:
            log.warning("The wallet could not be read: %s", clean(problem))
