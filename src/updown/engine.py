"""What a strategy sees, what it can ask, and the money it plays with.

The backtest, the paper bots and the real bot all use the same Trader. Only the way an
order is executed changes.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from types import SimpleNamespace
from typing import TYPE_CHECKING

from updown import rules
from updown.fair import Fair, Prices, soften
from updown.market import Book, Market

if TYPE_CHECKING:
    from updown.strategies.base import Strategy

SMALLEST_STAKE = 1.10  # an order under one dollar is refused, keep a small margin
LARGEST_STAKE = 50.0


@dataclass(slots=True)
class Order:
    side: str  # "up" or "down", or "both" to split and merge
    action: str  # "buy", "sell", "split" or "merge"
    limit: float  # the worst price accepted
    dollars: float = 0.0  # for a purchase
    shares: float = 0.0  # for a sale, a split or a merge, or a purchase counted in shares
    why: str = ""

    @property
    def cost(self) -> float:
        """The most it can take from the money left, without the fee."""
        if self.action == "buy":
            return self.dollars or self.shares * self.limit
        return self.shares if self.action == "split" else 0.0


@dataclass(slots=True)
class Fill:
    price: float
    shares: float
    fee: float


@dataclass(slots=True)
class Hand:
    """What a trader holds and did in one market."""

    market: Market
    shares: dict[str, float] = field(default_factory=lambda: {"up": 0.0, "down": 0.0})
    paid: dict[str, float] = field(default_factory=lambda: {"up": 0.0, "down": 0.0})
    money: float = 0.0  # received minus spent
    entries: int = 0
    sales: int = 0
    last_buy: float = 0.0
    last_side: str | None = None
    both: bool = False  # bought on the two sides
    bought: float = 0.0  # shares bought in total
    spent: float = 0.0
    pairs: float = 0.0  # dollars split in total
    memory: SimpleNamespace = field(default_factory=SimpleNamespace)  # notes of the strategy

    @property
    def side(self) -> str | None:
        """The side it holds, if any."""
        for side, shares in self.shares.items():
            if shares > 0:
                return side
        return None

    @property
    def played(self) -> bool:
        return bool(self.entries or self.pairs)

    def average(self, side: str) -> float | None:
        """What a share of this side cost, with its fee."""
        shares = self.shares[side]
        return self.paid[side] / shares if shares else None


class Moment:
    """One instant of one market, the same for all the strategies."""

    __slots__ = ("_fair", "book", "coins", "left", "market", "now", "prices")

    def __init__(
        self,
        market: Market,
        now: float,
        book: Book,
        prices: Prices,
        coins: dict[str, Prices] | None = None,
    ):
        self.market, self.now, self.book, self.prices = market, now, book, prices
        self.coins = coins or {market.asset: prices}  # every coin that is followed
        self.left = market.end - now  # seconds before the end
        self._fair: dict[float, Fair | None] = {}

    @property
    def fresh(self) -> bool:
        """The book was checked in the last two seconds."""
        return self.now - self.book.time <= 2

    def bid(self, side: str) -> float | None:
        return self.book.bid(side)

    def ask(self, side: str) -> float | None:
        return self.book.ask(side)

    @property
    def price(self) -> float | None:
        """The last price of the coin, from the oracle that decides the result."""
        return self.prices.near(self.prices.oracle, int(self.now), 5)

    def fair(self, lead: float = 0.45) -> Fair | None:
        if lead not in self._fair:
            self._fair[lead] = self.prices.fair(self.market, self.now, lead)
        return self._fair[lead]


class View:
    """What a strategy receives: the moment, what it holds and how much money it has."""

    __slots__ = ("capital", "cash", "hand", "moment")

    def __init__(self, moment: Moment, hand: Hand, cash: float, capital: float):
        self.moment, self.hand, self.cash, self.capital = moment, hand, cash, capital

    def __getattr__(self, name: str):
        return getattr(self.moment, name)

    @property
    def memory(self) -> SimpleNamespace:
        return self.hand.memory

    def buy(self, side: str, limit: float, percent: float, why: str = "") -> Order:
        """Spend a percentage of the capital."""
        dollars = min(max(self.capital * percent / 100, SMALLEST_STAKE), LARGEST_STAKE)
        return Order(side, "buy", limit, dollars=dollars, why=why)

    def buy_shares(self, side: str, limit: float, shares: float, why: str = "") -> Order:
        """Buy a number of shares, to have as many on both sides for example."""
        return Order(side, "buy", limit, shares=shares, why=why)

    def sell(self, side: str, limit: float, shares: float, why: str = "") -> Order:
        return Order(side, "sell", limit, shares=min(shares, self.hand.shares[side]), why=why)

    def sell_all(self, side: str, why: str = "") -> Order:
        return Order(side, "sell", 0.01, shares=self.hand.shares[side], why=why)

    def split(self, pairs: float, why: str = "") -> Order:
        """Turn dollars into as many shares of Up and of Down."""
        return Order("both", "split", 1.0, shares=pairs, why=why)

    def merge(self, pairs: float | None = None, why: str = "") -> Order:
        """Turn pairs of Up and Down back into dollars, all of them by default."""
        have = min(self.hand.shares.values())
        return Order(
            "both", "merge", 1.0, shares=have if pairs is None else min(pairs, have), why=why
        )


class PaperExchange:
    """Fills an order with the shares that were really for sale in the book."""

    def __init__(self):
        self._taken: dict[tuple, tuple[float, float]] = {}

    def fill(self, order: Order, book: Book) -> Fill | None:
        if order.action in ("split", "merge"):
            return Fill(1.0, order.shares, 0.0) if order.shares > 0 else None
        buying = order.action == "buy"
        levels = book.asks(order.side) if buying else book.bids(order.side)
        shares = cost = fee = 0.0
        for price, size in levels:
            if (price > order.limit + 1e-9) if buying else (price < order.limit - 1e-9):
                break
            # Down is the mirror of Up: the same shares must not be taken from both sides.
            up = order.side == "up"
            key = (buying == up, price if up else round(1 - price, 3))
            seen, used = self._taken.get(key, (size, 0.0))
            if seen != size:  # the level changed, what we took is already counted
                used = 0.0
            if order.shares:
                wanted = order.shares - shares
            else:
                wanted = (order.dollars - cost) / price
            take = min(wanted, size - used)
            if take <= 0.01:
                if wanted <= 0.01:
                    break
                continue
            self._taken[key] = (size, used + take)
            shares += take
            cost += take * price
            fee += rules.fee(price, take)
        return Fill(cost / shares, shares, fee) if shares else None


class Trader:
    """One strategy with its own money."""

    def __init__(
        self,
        strategy: Strategy,
        cash: float = 1000.0,
        delay: float = rules.ORDER_DELAY,
        on_event: Callable[[dict], None] | None = None,
    ):
        self.strategy, self.cash, self.first_cash, self.delay = strategy, cash, cash, delay
        self.on_event = on_event
        self.fees = 0.0
        self.trades = self.won = self.lost = 0
        self.curve: list[tuple[float, float]] = []
        self.hands: dict[str, Hand] = {}
        self.waiting: list[tuple[float, str, Order]] = []
        self.exchanges: dict[str, PaperExchange] = {}

    @property
    def capital(self) -> float:
        """Money left, plus what the open positions cost."""
        # Asked at every tick, so a plain loop: a search spends much of its time here.
        total = self.cash
        for hand in self.hands.values():
            total += hand.paid["up"] + hand.paid["down"]
        return total

    @property
    def profit(self) -> float:
        return self.capital - self.first_cash

    def hand(self, market: Market) -> Hand:
        slug = market.slug
        if slug not in self.hands:
            self.hands[slug] = Hand(market)
            self.exchanges[slug] = PaperExchange()
        return self.hands[slug]

    def tick(self, moment: Moment) -> None:
        """Execute the orders that are due, then ask the strategy."""
        slug = moment.market.slug  # built at each call, so only once here
        hand = self.hands.get(slug) or self.hand(moment.market)
        if self.waiting:
            due = [w for w in self.waiting if w[1] == slug and w[0] <= moment.now]
            for item in due:
                self.waiting.remove(item)
                self._execute(item[2], moment, hand)
            if any(w[1] == slug for w in self.waiting):
                return
        if not moment.fresh or moment.left <= 0:
            return
        orders = self.strategy.decide(View(moment, hand, self.cash, self.capital))
        for order in [orders] if isinstance(orders, Order) else orders or []:
            self.send(order, moment)

    def send(self, order: Order, moment: Moment) -> None:
        delay = rules.CHAIN_DELAY if order.action in ("split", "merge") else self.delay
        self.waiting.append((moment.now + delay, moment.market.slug, order))
        self.note("order", moment, order, price=order.limit, text=order.why)

    def _execute(self, order: Order, moment: Moment, hand: Hand) -> None:
        margin = 1.05 if order.action == "buy" else 1
        if order.cost * margin > self.cash:
            self.note("refused", moment, order, text="Not enough money")
            return
        if order.action == "sell":
            order.shares = min(order.shares, hand.shares[order.side])
        elif order.action == "merge":
            order.shares = min(order.shares, *hand.shares.values())
        fill = self.exchanges[moment.market.slug].fill(order, moment.book)
        if fill is None:
            self.note("refused", moment, order, text="The price moved before the order arrived")
            return
        self.apply(order, fill, moment, hand)

    def apply(self, order: Order, fill: Fill, moment: Moment, hand: Hand) -> None:
        """Count an executed order."""
        side, amount, profit = order.side, fill.price * fill.shares, None
        if order.action == "split":
            change = -amount
            for one in hand.shares:
                hand.shares[one] += fill.shares
                hand.paid[one] += amount / 2
            hand.pairs += fill.shares
        elif order.action == "merge":
            change, cost = amount, 0.0
            for one in hand.shares:
                part = min(1.0, fill.shares / hand.shares[one])
                cost += hand.paid[one] * part
                hand.paid[one] *= 1 - part
                hand.shares[one] -= fill.shares
                if hand.shares[one] < 0.01:
                    hand.shares[one] = hand.paid[one] = 0.0
            profit = change - cost
        elif order.action == "buy":
            change = -amount - fill.fee
            hand.shares[side] += fill.shares
            hand.paid[side] += amount + fill.fee
            hand.entries += 1
            hand.both |= hand.last_side not in (None, side)
            hand.last_buy, hand.last_side = moment.now, side
            hand.bought += fill.shares
            hand.spent += amount
        else:
            change = amount - fill.fee
            part = min(1.0, fill.shares / hand.shares[side])
            cost = hand.paid[side] * part
            profit = change - cost
            hand.shares[side] -= fill.shares
            hand.paid[side] -= cost
            hand.sales += 1
            if hand.shares[side] < 0.01:
                hand.shares[side] = hand.paid[side] = 0.0
        self.cash += change
        hand.money += change
        self.fees += fill.fee
        self.trades += 1
        self.note(
            "fill", moment, order, price=fill.price, shares=fill.shares, fee=fill.fee, profit=profit
        )

    def settle(self, market: Market, now: float) -> float | None:
        """The market is over: each share of the winner is worth one dollar."""
        slug = market.slug
        hand = self.hands.pop(slug, None)
        self.exchanges.pop(slug, None)
        self.waiting = [w for w in self.waiting if w[1] != slug]
        if hand is None or not hand.played or market.winner is None:
            return None
        value = hand.shares[market.winner]
        self.cash += value
        profit = hand.money + value
        if profit > 1e-9:
            self.won += 1
        elif profit < -1e-9:  # pairs made and merged back are not a loss
            self.lost += 1
        self.curve.append((now, self.profit))
        if self.on_event:
            self.on_event(
                {
                    "time": now,
                    "kind": "settled",
                    "strategy": self.strategy.key,
                    "market": slug,
                    "side": market.winner,
                    "profit": round(profit, 4),
                }
            )
        return profit

    def note(self, kind: str, moment: Moment, order: Order, **more) -> None:
        if self.on_event:
            event = {
                "time": moment.now,
                "kind": kind,
                "strategy": self.strategy.key,
                "market": moment.market.slug,
                "side": order.side,
                "action": order.action,
            }
            if kind == "order" and order.side != "both":
                # For the follow-up page: the best price then, and the chance of this side.
                seen = moment.ask if order.action == "buy" else moment.bid
                more["quote"], fair = seen(order.side), moment.fair()
                if fair:
                    more["fair"] = soften(fair.of(order.side), getattr(self.strategy, "caution", 1))
            event |= {k: round(v, 5) if isinstance(v, float) else v for k, v in more.items()}
            self.on_event({k: v for k, v in event.items() if v not in (None, "")})
