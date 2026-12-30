"""The trader of the real bot: the same decisions, but an order takes time and can fail."""

from __future__ import annotations

import asyncio
import logging
import math
import time
from collections.abc import Callable

from updown import rules
from updown.engine import Fill, Hand, Moment, Order, Trader
from updown.market import Market
from updown.real.exchange import Answer, Row, clean
from updown.real.ledger import Ledger

log = logging.getLogger("updown.real")
SEARCH = 2.0  # seconds between two looks at the account, after an order without an answer
SEARCH_AFTER = 30  # seconds after the end of the market when it gives up


class RealTrader(Trader):
    def __init__(
        self,
        strategy,
        cash: float,
        exchange,
        ledger: Ledger,
        on_event: Callable[[dict], None] | None = None,
        clock: Callable[[], float] = time.time,
        search: float = SEARCH,
    ):
        super().__init__(strategy, cash, 0.0, on_event)
        self.exchange, self.ledger, self.clock, self.search = exchange, ledger, clock, search
        self.halted = ""  # why it does not buy any more
        self.last: dict[str, Moment] = {}
        self.known: set[str] = set()  # orders already counted
        self.asking: dict[str, asyncio.Task] = {}
        self._told: set[tuple[str, str]] = set()

    @property
    def busy(self) -> bool:
        """Something was bought and its market is not settled yet."""
        return bool(self.waiting) or any(hand.entries for hand in self.hands.values())

    def tick(self, moment: Moment) -> None:
        self.last[moment.market.slug] = moment
        if moment.price is None:  # the oracle is silent
            return
        super().tick(moment)

    def send(self, order: Order, moment: Moment) -> None:
        market = moment.market
        slug, hand = market.slug, self.hand(market)
        if order.action == "buy":
            order.dollars = math.floor(min(order.dollars, self.ledger.limits.order) * 100) / 100
            reason = self.halted or self.ledger.refusal(slug, order.dollars)
            if not reason and order.dollars < rules.SMALLEST_ORDER:
                reason = "Polymarket refuses an order under one dollar"
            if not reason and order.dollars * 1.05 > self.cash:
                reason = "Not enough money"
            if reason:
                self._tell(slug, moment, order, reason)
                return
            self.ledger.reserve(slug, order.dollars, describe(market))
        # One order at a time in each market: the next one waits for this answer.
        self.waiting.append((math.inf, slug, order))
        self.note("order", moment, order, price=order.limit, text=order.why)
        task = asyncio.get_running_loop().create_task(self._ask(order, moment, hand))
        task.add_done_callback(_complain)
        self.asking[slug] = task

    def _tell(self, slug: str, moment: Moment, order: Order, reason: str) -> None:
        """Say each refusal once per market."""
        if (slug, reason) not in self._told:
            self._told.add((slug, reason))
            self.note("refused", moment, order, text=reason)

    async def _ask(self, order: Order, moment: Moment, hand: Hand) -> None:
        market, sent = moment.market, time.monotonic()
        try:
            answer = await self.exchange.send(order, market, lambda: self.last[market.slug].book)
        except Exception as problem:
            answer = Answer("unknown", text=clean(problem))
        delay = round((time.monotonic() - sent) * 1000)
        if answer.state == "unknown":
            text = f"No clear answer, looking at the account. {answer.text}"
            self.note("note", moment, order, text=text, delay=delay)
            answer = await self._search(market)
        self._count(order, answer, moment, hand, delay)
        if answer.state == "refused" and order.action == "sell":
            await self._recount(order, market, hand)
        self.waiting = [w for w in self.waiting if w[2] is not order]

    async def _search(self, market: Market) -> Answer:
        """The order may have passed: ask for our trades until one appears, or the market ends."""
        read = False
        while True:
            try:
                rows = await self.exchange.trades(market)
                read = True
                fresh = [row for row in rows if row.order not in self.known]
                if fresh:
                    return _sum(fresh)
            except Exception as problem:
                read = False
                log.warning("The account does not answer: %s", clean(problem))
            if self.clock() > market.end + SEARCH_AFTER:
                return Answer("refused" if read else "unknown", text="Not executed")
            await asyncio.sleep(self.search)

    def _count(self, order: Order, answer: Answer, moment: Moment, hand: Hand, delay: int) -> None:
        slug, buying = moment.market.slug, order.action == "buy"
        if answer.state == "unknown":
            text = "Still no answer: this order counts as lost. Check your account."
            self.note("note", moment, order, text=text)
            if buying:
                self.cash -= order.dollars
                hand.money -= order.dollars
                hand.entries += 1
            return
        if answer.order:
            self.known.add(answer.order)
        spent = 0.0
        if answer.state == "filled":
            fee = rules.fee(answer.price, answer.shares)
            shares = answer.shares if buying else min(answer.shares, hand.shares[order.side])
            self.apply(order, Fill(answer.price, shares, fee), moment, hand)
            spent = answer.price * answer.shares if buying else 0.0
        else:
            self.note("refused", moment, order, text=answer.text, delay=delay)
        if slug in self.ledger.markets:
            reserved = order.dollars if buying else 0.0
            self.ledger.correct(slug, reserved, spent, max(0.0, -hand.money))

    async def _recount(self, order: Order, market: Market, hand: Hand) -> None:
        """A sale was refused: maybe the wallet holds a little less than we think."""
        try:
            real = await self.exchange.shares(market, order.side)
        except Exception as problem:
            log.warning("The account does not answer: %s", clean(problem))
            return
        if real < hand.shares[order.side]:
            hand.shares[order.side] = math.floor(real * 100) / 100

    def restore(self, market: Market, rows: list[Row]) -> None:
        """Take back a market where we already traded, from the trades of the account."""
        hand = self.hand(market)
        for row in sorted(rows, key=lambda r: r.time):
            fee, amount = rules.fee(row.price, row.shares), row.price * row.shares
            if row.action == "buy":
                hand.shares[row.side] += row.shares
                hand.paid[row.side] += amount + fee
                hand.money -= amount + fee
                hand.entries += row.order not in self.known
                hand.last_buy, hand.last_side = row.time, row.side
                hand.bought += row.shares
                hand.spent += amount
            else:
                part = min(1.0, row.shares / (hand.shares[row.side] or row.shares))
                hand.paid[row.side] *= 1 - part
                hand.shares[row.side] = max(0.0, hand.shares[row.side] - row.shares)
                hand.money += amount - fee
                hand.sales += 1
            self.known.add(row.order)

    def settle(self, market: Market, now: float) -> float | None:
        slug = market.slug
        asking = self.asking.get(slug)
        if asking and not asking.done():  # wait for the last answer
            asking.add_done_callback(lambda _: self.settle(market, self.clock()))
            return None
        self.asking.pop(slug, None)
        self.last.pop(slug, None)
        hand = self.hands.get(slug)
        profit = super().settle(market, now)
        if hand and hand.entries and market.winner is None:
            profit = hand.money
            if self.on_event:
                text = "The result never came: counted as lost. Check your account."
                key = self.strategy.key
                event = {"time": now, "kind": "note", "strategy": key, "market": slug}
                self.on_event({**event, "text": text})
        self.ledger.close(slug, profit or 0.0)
        if not self.halted and self.ledger.lost >= self.ledger.limits.loss:
            self.halted = f"${self.ledger.lost:.2f} lost today: the limit is reached"
        return profit


def _complain(task: asyncio.Task) -> None:
    """An unexpected error blocks the market, it must not stay silent."""
    if not task.cancelled() and task.exception():
        log.error("This market is left alone: %s", clean(repr(task.exception())))


def describe(market: Market) -> dict:
    return {
        "asset": market.asset, "minutes": market.minutes, "start": market.start,
        "up_token": market.up_token, "down_token": market.down_token,
        "condition": market.condition,
    }  # fmt: skip


def _sum(rows: list[Row]) -> Answer:
    shares = sum(row.shares for row in rows)
    price = sum(row.shares * row.price for row in rows) / shares
    return Answer("filled", price, shares, rows[0].order)
