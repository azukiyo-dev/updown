"""The closing bid: just before the end, when the average that decides is known, leave one
purchase waiting on the side that has won. Each share it gets is worth one dollar.

The gain on a share that is bought is small and known. How many shares will be bought is
not known."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import math
import time
from collections.abc import Awaitable, Callable

from updown import rules
from updown.engine import Order
from updown.fair import Prices
from updown.market import Book, Market
from updown.real.answers import clean
from updown.real.closing_rules import (
    KNOWN,
    ON_PAPER_AFTER,
    SMALLEST_SHARES,
    STRIKE_BACK,
    Rules,
    bid_price,
    window,
    would_fill,
)
from updown.real.ledger import Ledger
from updown.real.trader import describe

log = logging.getLogger("updown.real")
NAME = "closing"
AHEAD = 15  # seconds before the end when the account is read
LOOKS = (3, 10, 30)  # seconds after the end when the book is noted, on paper
SALE_TRIES = 3


class Closing:
    """One bid per market. Without an exchange, it is on paper."""

    def __init__(
        self,
        wanted: Rules,
        markets: int,
        exchange,
        ledger: Ledger,
        web,
        prices: dict[str, Prices],
        cash: float,
        on_event: Callable[[dict], None] | None = None,
        clock: Callable[[], float] = time.time,
        pause: Callable[[float], Awaitable] = asyncio.sleep,
    ):
        self.rules, self.markets, self.exchange, self.ledger = wanted, markets, exchange, ledger
        self.web, self.prices, self.on_event = web, prices, on_event
        self.clock, self.pause = clock, pause
        self.cash, self.profit, self.fees = cash, 0.0, 0.0
        self.trades = self.won = self.lost = 0
        self.curve: list[tuple[float, float]] = []
        self.bids: dict[str, dict] = {}  # the ones that wait
        self.playing: dict[tuple, Market] = {}

    @property
    def real(self) -> bool:
        return self.exchange is not None

    @property
    def halted(self) -> str:
        lost = self.ledger.lost
        if lost >= self.ledger.limits.loss:
            return f"${lost:.2f} lost today: the limit is reached"
        return ""

    def note(self, kind: str, slug: str, text: str = "", **more) -> None:
        if self.on_event:
            event = {"time": self.clock(), "kind": kind, "strategy": NAME, "market": slug}
            self.on_event({**event, **({"text": text} if text else {}), **more})

    async def follow(self, asset: str, minutes: int) -> None:
        """Every market of this kind, one after the other."""
        length = minutes * 60
        while True:
            start = rules.current_start(minutes, self.clock())
            if start + length - self.clock() < 40:  # too late for this one
                start += length
                await self._until(start)
            try:
                await self.play(asset, minutes, start)
            except Exception as problem:
                log.error("%s: %s", rules.slug(asset, minutes, start), clean(problem))
                self.note("note", rules.slug(asset, minutes, start), clean(problem))
            await self._until(start + length)

    async def play(self, asset: str, minutes: int, start: int) -> None:
        slug, end = rules.slug(asset, minutes, start), start + minutes * 60
        await self._until(start + 5)
        market = await self._try(lambda: self.web.market(asset, minutes, start), 6, 5)
        if market is None:
            return self.note("refused", slug, "The market was not found")
        self.playing[asset, minutes] = market
        prices = self.prices[asset]
        strike = await self._average(prices, start, 20, 1)
        if strike is None:
            return self.note("refused", slug, "The price to beat did not come")
        money = await self._ready(market)
        side = await self._decide(slug, prices, strike, end)
        if side:
            await self._bid(market, side, strike, money)

    async def _ready(self, market: Market) -> float:
        """Read early what the order needs, so that it leaves fast. Returns the money."""
        await self._until(market.end - AHEAD)
        if not self.real:
            return self.cash
        await self.exchange.warm(market)
        return (await self.exchange.money())[0]

    async def _decide(self, slug: str, prices: Prices, strike: float, end: int) -> str:
        """The side that has won, or nothing when it is not sure enough."""
        smallest = self.rules.margin
        if self.rules.after:
            await self._until(end + self.rules.after)
            final = await self._average(prices, end, 8, 0.5)
            if final is None:
                self.note("refused", slug, "The official average did not come")
                return ""
            smallest = min(smallest, 0.05)  # nothing is left to guess
        else:
            await self._until(end - 1.0)
            final, known, last = window(prices, end)
            while (last is None or last < end - 4) and self.clock() < end - 0.3:
                await self.pause(0.1)
                final, known, last = window(prices, end)
            if final is None or known < KNOWN:
                self.note("refused", slug, f"Only {known} of the prices are known")
                return ""
        gap = final - strike
        if abs(gap) < smallest * 1e-4 * strike:
            self.note("refused", slug, f"Too close: {gap / strike * 1e4:+.2f} bp")
            return ""
        return "up" if gap >= 0 else "down"

    async def _bid(self, market: Market, side: str, strike: float, money: float) -> None:
        slug, token = market.slug, market.up_token if side == "up" else market.down_token
        try:
            book = await self.web.book(token)
            best = max((float(level["price"]) for level in book["bids"]), default=None)
        except Exception as problem:
            return self.note("refused", slug, f"The book could not be read. {clean(problem)}")
        if best is None:
            return self.note("refused", slug, "Nobody buys the winner: the book is empty")
        price = bid_price(best, self.rules)
        if price is None:
            return self.note("refused", slug, f"Buyers already wait at {best:g}")
        dollars = min(self.rules.capital / self.markets, self.ledger.limits.order, money)
        shares = math.floor(dollars / price)
        if shares < SMALLEST_SHARES:
            return self.note("refused", slug, f"Not enough for {SMALLEST_SHARES} shares")
        cost = round(shares * price, 6)
        if slug in self.ledger.markets:
            return self.note("refused", slug, "This market was already played")
        if reason := self.halted or self.ledger.refusal(slug, cost):
            return self.note("refused", slug, reason)

        bid = {"id": "", "side": side, "price": price, "shares": shares, "cost": cost}
        bid["sent"] = self.clock()
        self.ledger.reserve(slug, cost, describe(market))
        self.ledger.mark(slug, {}, bid=bid)  # a restart must find it
        try:
            if self.real and not await self._send(market, bid):
                return None
            self.bids[slug] = {**bid, "market": market}
            self.note("order", slug, side=side, action="buy", price=price, shares=shares)
            await self._wait(market, bid, strike)
        finally:
            if slug in self.bids:  # cut before the end
                await _to_the_end(self._abandon(market, bid))
        return None

    async def _send(self, market: Market, bid: dict) -> bool:
        def sending(number: str) -> None:
            bid["id"] = number
            self.ledger.mark(market.slug, {}, bid=bid)
            self.bids[market.slug] = {**bid, "market": market}

        side, price, shares = bid["side"], bid["price"], bid["shares"]
        answer = await self.exchange.place(market, side, price, shares, sending)
        if answer.state == "refused":
            self.bids.pop(market.slug, None)
            self._drop(market.slug, bid)
            self.note("refused", market.slug, answer.text, side=side, action="buy")
            return False
        bid["id"] = answer.order or bid["id"]
        bid["sure"] = answer.state == "placed"  # the exchange gave this number
        self.ledger.mark(market.slug, {}, bid=bid)
        if answer.state == "unknown":
            text = f"No clear answer: the order may wait. {answer.text}"
            self.note("note", market.slug, text)
        return True

    async def _wait(self, market: Market, bid: dict, strike: float) -> None:
        """From the sending of the bid to the end of the round."""
        slug, side, end = market.slug, bid["side"], market.end
        prices, until = self.prices[market.asset], end + self.rules.hold
        if not self.rules.after:  # check our own average against the official one
            await self._until(end + 2.0)
            official = await self._average(prices, end, 8, 0.5)
            if official is not None and (official >= strike) != (side == "up"):
                self.note("note", slug, "The official average says otherwise: cancelling")
                if self.real:
                    await self._give_up(market, bid)
                    return
                until = end + 2.0
        if not self.real:
            await self._look(market, side)
        await self._until(end + (self.rules.hold if self.real else ON_PAPER_AFTER))
        if self.real:
            bought = await self._withdraw(market, bid)
        else:
            bought = await self._judge(market, bid, until)
        if bought is None:
            return
        shares, spent, fees = bought
        winner = await self._winner(market, prices, strike) if spent else None
        self.bids.pop(slug, None)
        self._filled(slug, bid, shares, spent, fees)
        if spent and winner is None:
            self.ledger.correct(slug, bid["cost"], spent, spent + fees)
            self.note("note", slug, "The result is not known yet: it stays at risk")
            return
        value = shares if winner == side else 0.0
        self._settle(slug, bid, spent, fees, value - spent - fees, winner)

    async def _judge(self, market: Market, bid: dict, until: float) -> tuple | None:
        """On paper: what the public trades would have given."""
        try:
            trades = await self.web.trades(market.condition, market.end - 2, int(until))
        except Exception as problem:
            self.bids.pop(market.slug, None)
            self._drop(market.slug, bid)
            text = f"The trades could not be read: not counted. {clean(problem)}"
            self.note("note", market.slug, text)
            return None
        winner = 0 if bid["side"] == "up" else 1
        since = int(bid["sent"])
        shares = min(bid["shares"], would_fill(trades, winner, bid["price"], since, until))
        return shares, shares * bid["price"], 0.0

    async def _withdraw(self, market: Market, bid: dict) -> tuple | None:
        """Take the bid out of the book and read what it bought. None: the account did not
        say, and it stays in the ledger for the next start."""
        try:
            rows = await self.exchange.leftover(market, bid)
        except Exception as problem:
            self.bids.pop(market.slug, None)
            log.error("%s", clean(problem))
            self.note("note", market.slug, f"{clean(problem)} The next start tries again.")
            return None
        spent = sum(row.price * row.shares for row in rows)
        fees = sum(rules.fee(r.price, r.shares) if r.fee is None else r.fee for r in rows)
        return sum(row.shares for row in rows), spent, fees

    async def _abandon(self, market: Market, bid: dict) -> None:
        """The bot stops while the bid waits."""
        if not self.real:
            self.bids.pop(market.slug, None)
            self._drop(market.slug, bid)
            return
        bought = await self._withdraw(market, bid)
        if bought is None:
            return
        self.bids.pop(market.slug, None)
        shares, spent, fees = bought
        self._filled(market.slug, bid, shares, spent, fees)
        if shares:  # the next start settles it
            self.ledger.correct(market.slug, bid["cost"], spent, spent + fees)
        else:
            self._drop(market.slug, bid)

    async def _give_up(self, market: Market, bid: dict) -> None:
        """We were wrong: cancel, and sell what was bought."""
        bought = await self._withdraw(market, bid)
        if bought is None:
            return
        self.bids.pop(market.slug, None)
        shares, spent, fees = bought
        self._filled(market.slug, bid, shares, spent, fees)
        back, sale_fee = 0.0, 0.0
        if shares >= 0.01:
            back, sale_fee = await self._sell(market, bid, shares, spent + fees)
        winner = rules.other(bid["side"])
        self._settle(market.slug, bid, spent, fees + sale_fee, back - spent - fees, winner)

    async def _sell(
        self, market: Market, bid: dict, shares: float, paid: float
    ) -> tuple[float, float]:
        """Sell at any price. Returns the dollars that came back and the fee."""
        sale = Order(bid["side"], "sell", 0.01, shares=math.floor(shares * 100) / 100)
        for attempt in range(SALE_TRIES):
            answer = await self.exchange.send(sale, market, Book)
            if answer.state != "refused" or attempt + 1 == SALE_TRIES:
                break
            await self.pause(2.0)  # the shares may not be in the account yet
        if answer.state != "filled":
            text = "The sale is not confirmed: counted as lost. Check your account."
            self.note("note", market.slug, text)
            return 0.0, 0.0
        fee = rules.fee(answer.price, answer.shares)
        back = answer.price * answer.shares - fee
        profit = round(back - paid * answer.shares / shares, 4)
        self.note(
            "fill", market.slug, side=bid["side"], action="sell",
            price=answer.price, shares=answer.shares, fee=fee, profit=profit,
        )  # fmt: skip
        return back, fee

    def _filled(self, slug: str, bid: dict, shares: float, spent: float, fees: float) -> None:
        if shares:
            self.trades += 1
            self.note(
                "fill", slug, side=bid["side"], action="buy",
                price=round(spent / shares, 4), shares=round(shares, 2), fee=fees,
            )  # fmt: skip
        if bid["shares"] - shares >= 0.01:
            left = round(bid["shares"] - shares, 2)
            text = f"{left:g} shares not bought"
            self.note("cancel", slug, text, side=bid["side"], action="buy", shares=left)

    def _settle(self, slug, bid, spent, fees, profit, winner: str) -> None:
        if not spent:
            self._drop(slug, bid)
            return
        self.ledger.correct(slug, bid["cost"], spent, spent + fees)
        self.ledger.close(slug, profit)
        self.cash += profit
        self.profit += profit
        self.fees += fees
        self.won, self.lost = self.won + (profit > 0), self.lost + (profit <= 0)
        self.curve.append((self.clock(), self.profit))
        self.note("settled", slug, side=winner, profit=round(profit, 4))

    def _drop(self, slug: str, bid: dict) -> None:
        """Nothing was bought: give back what was reserved."""
        if slug in self.ledger.markets:
            self.ledger.correct(slug, bid["cost"], 0.0, 0.0, forget="bid")
            self.ledger.close(slug, 0.0)

    async def _winner(self, market: Market, prices: Prices, strike: float) -> str | None:
        final = self._official(prices, market.end)
        if final is not None:
            return "up" if final >= strike else "down"
        return await self._try(lambda: self.web.result(market), 10, 30)

    async def _look(self, market: Market, side: str) -> None:
        """On paper, note what the book of the winner looks like after the end."""
        token = market.up_token if side == "up" else market.down_token
        for after in LOOKS:
            await self._until(market.end + after)
            try:
                book = await self.web.book(token)
                bids = sorted(
                    ((float(b["price"]), float(b["size"])) for b in book["bids"]), reverse=True
                )
            except Exception as problem:
                text = f"Book {after} s after the end: not read. {clean(problem)}"
                self.note("note", market.slug, text)
                continue
            wall = sum(size for price, size in bids if price >= 0.999)
            middle = [f"{p:g}: {s:.0f}" for p, s in bids if 0.99 < p < 0.999][:4]
            old = sum(size for price, size in bids if abs(price - 0.99) < 1e-9)
            text = (
                f"Book {after} s after the end: step {book.get('tick_size')}, {wall:.0f} shares "
                f"at 0.999, {old:.0f} at 0.99, between them {', '.join(middle) or 'nobody'}"
            )
            self.note("note", market.slug, text)

    def _official(self, prices: Prices, second: int) -> float | None:
        return prices.near(prices.official, second, STRIKE_BACK)

    async def _average(self, prices: Prices, second: int, tries: int, pause: float):
        """The official average of this second. A slightly older one only if it never comes."""
        exact = await self._try(lambda: prices.official.get(second), tries, pause)
        return exact if exact is not None else self._official(prices, second)

    async def _try(self, read: Callable, tries: int, pause: float):
        """Ask until there is an answer. `read` may be a coroutine."""
        for attempt in range(tries):
            found = read()
            if asyncio.iscoroutine(found):
                try:
                    found = await found
                except Exception as problem:
                    log.warning("%s", clean(problem))
                    found = None
            if found is not None:
                return found
            if attempt + 1 < tries:
                await self.pause(pause)
        return None

    async def _until(self, moment: float) -> None:
        while (left := moment - self.clock()) > 1e-9:
            await self.pause(left)


async def _to_the_end(job: Awaitable) -> None:
    """Finish `job` even if this task is interrupted again: it takes an order out."""
    task = asyncio.ensure_future(job)
    while not task.done():
        with contextlib.suppress(asyncio.CancelledError):
            await asyncio.shield(task)
    task.result()
