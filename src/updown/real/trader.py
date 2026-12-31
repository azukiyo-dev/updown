"""The trader of the real bot: the same decisions, but an order takes time and can fail."""

from __future__ import annotations

import asyncio
import logging
import math
import time
from collections import deque
from collections.abc import Callable

from updown import rules
from updown.engine import Fill, Hand, Moment, Order, Trader
from updown.fair import Prices
from updown.market import Book, Market
from updown.real.detect import makes_pairs
from updown.real.exchange import Answer, Row, cents, clean
from updown.real.ledger import HIGHEST_FEE, Ledger

log = logging.getLogger("updown.real")
SEARCH = 2.0  # seconds between two looks at the account, after an order without an answer
SEARCH_AFTER = 30  # seconds after the end of the market when it gives up
PAIRS = ("split", "merge")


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
        self.stopping = False
        self.last: dict[str, Moment] = {}
        self.known: set[str] = set()  # orders already counted
        self.asking: dict[str, asyncio.Task] = {}  # one for each market that has orders
        self._queues: dict[str, deque] = {}
        self._told: set[tuple[str, str]] = set()
        if makes_pairs(strategy):
            exchange.need_pairs()  # refused here, before the start, without the keys

    @property
    def busy(self) -> bool:
        """Something was bought or split and its market is not settled yet."""
        return bool(self.waiting) or any(hand.played for hand in self.hands.values())

    def tick(self, moment: Moment) -> None:
        self.last[moment.market.slug] = moment
        if moment.price is None:  # the oracle is silent
            return
        super().tick(moment)

    def send(self, order: Order, moment: Moment) -> None:
        market = moment.market
        slug = market.slug
        self.hand(market)
        if order.action == "buy":
            order.dollars, order.shares = order.cost, 0.0
            order.dollars = math.floor(min(order.dollars, self.ledger.limits.order) * 100) / 100
        elif order.action == "split":
            order.shares = cents(min(order.shares, self.ledger.limits.order))
        elif order.action == "merge":
            order.shares = cents(order.shares)
        reason = self._refusal(slug, order)
        if reason:
            self._tell(slug, moment, order, reason)
            return
        if _spends(order):
            self.ledger.reserve(slug, _spends(order), describe(market))
        # The strategy is not asked again in this market before all its orders are answered.
        self.waiting.append((math.inf, slug, order))
        self.note("order", moment, order, price=order.limit, text=order.why)
        self._line_up(slug, (order, moment, None))

    def _refusal(self, slug: str, order: Order) -> str | None:
        if order.action == "merge":
            return "There are no pairs to merge" if order.shares < 0.01 else None
        if order.action == "sell":
            return "Nothing to sell" if order.shares < 0.01 else None
        dollars = _spends(order)
        reason = self.halted or self.ledger.refusal(slug, dollars)
        if not reason and order.action == "buy" and dollars < rules.SMALLEST_ORDER:
            reason = "Polymarket refuses an order under one dollar"
        promised = sum(_with_fee(o) for _, _, o in self.waiting)
        if not reason and _with_fee(order) + promised > self.cash + 1e-9:
            reason = "Not enough money"
        return reason

    def _tell(self, slug: str, moment: Moment, order: Order, reason: str) -> None:
        """Say each refusal once per market."""
        if (slug, reason) not in self._told:
            self._told.add((slug, reason))
            self.note("refused", moment, order, text=reason)

    def _line_up(self, slug: str, job: tuple) -> None:
        """The orders of a market leave one after the other."""
        self._queues.setdefault(slug, deque()).append(job)
        task = self.asking.get(slug)
        if task is None or task.done():
            task = asyncio.get_running_loop().create_task(self._work(slug))
            task.add_done_callback(_complain)
            self.asking[slug] = task

    async def _work(self, slug: str) -> None:
        queue = self._queues[slug]
        while queue:
            order, moment, pending = queue.popleft()
            hand = self.hand(moment.market)
            if pending is not None:  # sent by an earlier run
                await self._resolve(order, moment, hand, pending, time.monotonic(), True)
            elif reason := self._too_late(order, moment):
                self.note("refused", moment, order, text=reason)
                self._write_down(slug, order, 0.0, _spends(order))
            elif order.action in PAIRS:
                await self._pair(order, moment, hand)
            else:
                await self._ask(order, moment, hand)
            self.waiting = [w for w in self.waiting if w[2] is not order]

    def _too_late(self, order: Order, moment: Moment) -> str:
        """Why an order that waited its turn must not leave any more, or nothing."""
        if self.stopping:
            return "The bot is stopping"
        if self.clock() >= moment.market.end:
            return "The market is over"
        return self.halted if _spends(order) else ""

    def _write_down(self, slug: str, order: Order, spent: float, reserved: float, **more) -> None:
        """Replace what was reserved for this order by what was really paid."""
        if slug not in self.ledger.markets:
            return
        later = sum(
            _spends(o) * HIGHEST_FEE for _, s, o in self.waiting if s == slug and o is not order
        )
        risk = max(0.0, -self.hands[slug].money) + later
        self.ledger.correct(slug, reserved, spent, risk, **more)

    async def _ask(self, order: Order, moment: Moment, hand: Hand) -> None:
        market, sent = moment.market, time.monotonic()
        if order.action == "sell":
            order.shares = min(order.shares, hand.shares[order.side])
            if order.shares < 0.01:
                self.note("refused", moment, order, text="Nothing left to sell")
                return
        try:
            answer = await self.exchange.send(order, market, lambda: self.last[market.slug].book)
        except Exception as problem:
            answer = Answer("unknown", text=clean(problem))
        delay = round((time.monotonic() - sent) * 1000)
        if answer.state == "unknown":
            text = f"No clear answer, looking at the account. {answer.text}"
            self.note("note", moment, order, text=text, delay=delay)
            answer = await self._search(market, order)
        self._count(order, answer, moment, hand, delay)
        if answer.state == "refused" and order.action == "sell":
            await self._recount(order, market, hand)

    async def _search(self, market: Market, order: Order) -> Answer:
        """The order may have passed: ask for our trades until one appears, or the market ends."""
        read = False
        while True:
            try:
                rows = await self.exchange.trades(market)
                read = True
                fresh = [
                    row
                    for row in rows
                    if row.order not in self.known
                    and (row.side, row.action) == (order.side, order.action)
                ]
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
        self._write_down(slug, order, spent, _spends(order))

    async def _pair(self, order: Order, moment: Moment, hand: Hand) -> None:
        """Split or merge once, then make sure of what happened."""
        market, sent = moment.market, time.monotonic()
        if order.action == "merge":
            order.shares = cents(min(order.shares, *hand.shares.values()))
            if order.shares < 0.01:
                self.note("refused", moment, order, text="There are no pairs to merge")
                return
        pending: dict = {}

        def sending(found: dict) -> None:
            # In the file before it leaves: a restart must know that it may have happened.
            pending.setdefault("time", self.clock())
            pending.update(found)
            self.ledger.mark(market.slug, describe(market), pending=dict(pending))

        held = (hand.shares["up"], hand.shares["down"])
        try:
            answer = await self.exchange.send_pairs(
                order.action, market, order.shares, held, sending
            )
        except Exception as problem:
            answer = Answer("unknown" if pending else "refused", text=clean(problem))
        order.shares = pending.get("pairs", order.shares)
        if answer.state == "unknown" and pending:
            text = f"No clear answer, looking at the account. {answer.text}"
            self.note("note", moment, order, text=text)
            await self._resolve(order, moment, hand, pending, sent)
        else:
            self._count_pairs(order, answer, moment, hand, pending, sent)

    async def _resolve(self, order, moment, hand, pending, sent, earlier=False) -> None:
        answer = await self._look(moment.market, pending)
        self._count_pairs(order, answer, moment, hand, pending, sent, earlier)

    async def _look(self, market: Market, pending: dict) -> Answer:
        """Look at the transaction and at the account until it is sure, one way or the other."""
        last = pending.get("until", market.end) + SEARCH_AFTER  # it cannot happen any later
        while True:
            try:
                answer = await self.exchange.look_pairs(pending, market)
                if answer.state != "unknown":
                    return answer
                read = True
            except Exception as problem:
                read = False
                log.warning("The account does not answer: %s", clean(problem))
            if self.clock() > last:
                return Answer("refused" if read else "unknown", text="Not executed")
            await asyncio.sleep(self.search)

    def _count_pairs(self, order, answer, moment, hand, pending, sent, earlier=False) -> None:
        amount, splitting = order.shares, order.action == "split"
        done = [pending.get("time", self.clock()), order.action, amount]
        if answer.state == "filled":
            if splitting or min(hand.shares.values()) > 0:
                self.apply(order, Fill(1.0, amount, 0.0), moment, hand)
            else:
                self.cash, hand.money = self.cash + amount, hand.money + amount
            if earlier and not splitting:
                self.cash -= amount  # the wallet read at the start may already hold it
        elif answer.state == "refused":
            delay = round((time.monotonic() - sent) * 1000)
            self.note("refused", moment, order, text=answer.text, delay=delay)
            done = None
        else:
            text = f"Still no answer: this {order.action} counts as lost. Check your account."
            self.note("note", moment, order, text=text)
            done[1] = f"lost {order.action}"
            if splitting:
                self.cash -= amount
            _put_back(hand, done[1], amount)
        spent = amount if splitting and done else 0.0
        reserved = amount if splitting else 0.0
        self._write_down(moment.market.slug, order, spent, reserved, forget="pending", did=done)

    def resume(self, market: Market, pending: dict) -> None:
        """A split or a merge that an earlier run sent without hearing what became of it."""
        order = Order("both", pending["action"], 1.0, shares=pending["pairs"])
        self.hand(market)
        self.waiting.append((math.inf, market.slug, order))
        moment = Moment(market, self.clock(), Book(), Prices())
        self._line_up(market.slug, (order, moment, dict(pending)))

    async def _recount(self, order: Order, market: Market, hand: Hand) -> None:
        """A sale was refused: maybe the wallet holds a little less than we think."""
        try:
            real = await self.exchange.shares(market, order.side)
        except Exception as problem:
            log.warning("The account does not answer: %s", clean(problem))
            return
        if real < hand.shares[order.side]:
            hand.shares[order.side] = math.floor(real * 100) / 100

    def restore(self, market: Market, rows: list[Row], done: list = ()) -> None:
        """Take back a market where we already traded, from the trades of the account and
        the splits and merges noted in the ledger."""
        hand = self.hand(market)
        happened = [(row.time, 0, row) for row in rows]
        happened += [(when, 1, (what, amount)) for when, what, amount in done]
        for _, pairs, row in sorted(happened, key=lambda h: h[:2]):
            if pairs:
                _put_back(hand, *row)
                continue
            fee = rules.fee(row.price, row.shares) if row.fee is None else row.fee
            amount = row.price * row.shares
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
            asking.add_done_callback(lambda task: self._settle_after(task, market))
            return None
        self.asking.pop(slug, None)
        self._queues.pop(slug, None)
        self.last.pop(slug, None)
        hand = self.hands.get(slug)
        profit = super().settle(market, now)
        if hand and hand.played and market.winner is None:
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

    def _settle_after(self, task: asyncio.Task, market: Market) -> None:
        # Cut before the answer: the market stays in the ledger for the next start.
        if not task.cancelled() and not task.exception():
            self.settle(market, self.clock())


def _put_back(hand: Hand, what: str, amount: float) -> None:
    """Apply a split or a merge of the past to what is held. A lost one gives nothing."""
    if what == "split":
        for side in hand.shares:
            hand.shares[side] += amount
            hand.paid[side] += amount / 2
    if what in ("split", "lost split"):
        hand.money -= amount
        hand.pairs += amount
        return
    for side, shares in hand.shares.items():
        part = min(1.0, amount / shares) if shares else 0.0
        hand.paid[side] *= 1 - part
        hand.shares[side] = shares - amount if shares - amount >= 0.01 else 0.0
    if what == "merge":
        hand.money += amount


def _spends(order: Order) -> float:
    """The dollars an order takes from the wallet, without the fee."""
    if order.action == "buy":
        return order.dollars
    return order.shares if order.action == "split" else 0.0


def _with_fee(order: Order) -> float:
    return _spends(order) * (HIGHEST_FEE if order.action == "buy" else 1)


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
