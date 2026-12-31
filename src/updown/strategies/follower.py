"""The base of the strategies that follow the book and learn from the markets before.

It buys when `signal` says why, sells when `leave` says why, and shares between them the
time to trade, the stake and the filters on the markets before."""

from __future__ import annotations

from collections import deque
from types import SimpleNamespace

from updown.engine import SMALLEST_STAKE, Order, View
from updown.market import Market
from updown.strategies.base import Setting, Strategy, section, stake
from updown.strategies.pieces import (
    SIDES,
    History,
    LeaderChanges,
    Streak,
    open_at,
    price_paid,
    quarter_hour,
)

FIBONACCI = (1, 1, 2, 3, 5, 8, 13, 21, 34, 55)
SMALLEST_CASH = SMALLEST_STAKE * 1.05  # an order is refused without this margin


def affordable(view: View, percent: float) -> float:
    """The stake, lowered to what the money left can pay."""
    return min(percent, view.cash / 1.06 / view.capital * 100)


def start_stop(begin: float, stop: float) -> tuple[Setting, ...]:
    return (
        Setting("begin", "Start", begin, 1, 900, 1, "s left"),
        Setting("stop", "Stop", stop, 0, 900, 1, "s left"),
    )


def exits(take: float = 0, drop: float = 0, on_ask: float = 0) -> tuple[Setting, ...]:
    return (
        Setting("take", "Sell when the price gains", take, 0, 0.9, 0.01, "$", "0 never."),
        Setting("drop", "Sell when the price loses", drop, 0, 0.9, 0.01, "$", "0 never."),
        Setting(
            "on_ask", "Judge the loss on the asking price", on_ask, 0, 1, 1, "",
            "1 for yes. It sells a little later than with the price buyers offer.",
        ),
    )  # fmt: skip


def both_sides(value: float) -> Setting:
    help = "1 lets it also buy the other side in the same market."
    return Setting("both", "Buy both sides", value, 0, 1, 1, "", help)


def shared(
    stake_value: float = 1,
    calm_markets: float = 0,
    calm_changes: float = 7,
    long_markets: float = 0,
    quarter_changes: float = 0,
    wild_step: float = 2,
    hours: tuple[float, float] = (0, 24),
) -> tuple[Setting, ...]:
    """The settings every follower has: when, how much, and after which markets."""
    return (
        stake(stake_value),
        *section(
            "Stake after a loss",
            Setting(
                "after_loss", "Stake after a loss", 0, 0, 4, 1, "",
                "0 the same. 1 one more after a loss, one less after a win. 2 double. "
                "3 Fibonacci. 4 one more after a win, until the run is in profit.",
            ),
            Setting("most_times", "Largest stake, in times the first", 32, 1, 64, 1),
        ),
        *section(
            "Days and hours",
            Setting("sides", "Sides", 0, 0, 2, 1, "", "0 both, 1 Up only, 2 Down only."),
            Setting("days", "Days", 0, 0, 2, 1, "", "0 every day, 1 Monday to Friday, 2 week-end."),
            Setting("hour_from", "From this hour", hours[0], 0, 24, 1, "h UTC"),
            Setting("hour_to", "To this hour", hours[1], 0, 24, 1, "h UTC"),
        ),
        *section(
            "Only after calm markets",
            Setting(
                "calm_markets", "Markets before that must be calm", calm_markets, 0, 30, 1,
                "markets", "Calm means the lead did not change hands often. 0 never looks.",
            ),
            Setting("calm_changes", "Changes of lead allowed", calm_changes, 0, 30, 0.5,
                    "per market", "On average over those markets."),
            Setting("calm_weighted", "Newest markets count more", 0, 0, 1, 1, "", "1 for yes."),
            Setting("calm_run", "Calm for this many markets in a row", 0, 0, 10, 1, "markets"),
            Setting("long_markets", "Longer look back", long_markets, 0, 50, 1, "markets",
                    "0 never looks."),
            Setting("long_changes", "Changes allowed on the longer look", 12, 0, 30, 0.5,
                    "per market", "0 never looks."),
            Setting("wild_average", "Be stricter above this long average", 0, 0, 30, 0.5, "",
                    "0 never. Needs the longer look back."),
            Setting("wild_step", "How much stricter", wild_step, 0, 10, 0.5, "changes"),
            Setting("stricter_each", "Stricter again for each this much above", 0, 0, 30, 0.25, "",
                    "0 one step only."),
            Setting("easy_average", "Be easier under this long average", 0, 0, 30, 0.5, "",
                    "Allows that much more. 0 never."),
            Setting("judge_short", "Judge this on the shorter look back", 0, 0, 1, 1, "",
                    "1 for yes."),
            Setting("wild_markets", "No very wild market among the last", 0, 0, 30, 1, "markets",
                    "0 never looks."),
            Setting("wild_changes", "A market is very wild above", 15, 0, 60, 1, "changes"),
            Setting(
                "quarter_changes", "Crossings allowed this quarter hour", quarter_changes, 0, 200,
                1, "", "Times the coin crossed its price of the quarter hour. 0 never looks.",
            ),
            Setting("own_markets", "Judge itself on its last", 0, 0, 100, 1, "markets",
                    "It stops for good when it wins too little. 0 never."),
            Setting("own_wins", "Share of wins needed to go on", 0.35, 0, 1, 0.01),
        ),
    )  # fmt: skip


class Follower(Strategy):
    group = "Follow the book"
    # A strategy that has the setting replaces these.
    highest = 0.999
    take = drop = on_ask = both = again = 0

    def __init__(self, preset: str | None = None, **changes: float):
        super().__init__(preset, **changes)
        self.winners = Streak()
        self._changes: deque[int] = deque(maxlen=50)  # changes of lead, one per market
        self._results: deque[bool] = deque(maxlen=100)  # its own markets, won or not
        self._times = 1.0
        self._step = 0
        self._cycle = 0.0
        self._hand = None

    # What a strategy writes.

    def signal(self, view: View, notes, side: str, ask: float) -> str | None:
        """Why to buy this side now."""
        raise NotImplementedError

    def leave(self, view: View, notes, side: str) -> str | None:
        """Why to sell this side now."""
        bid = view.bid(side)
        if bid is None:
            return None
        paid = price_paid(view.hand, side)
        if self.take and bid >= paid + self.take - 1e-9:
            if self.again:
                notes.again.add(side)
            return "Took the gain"
        drop = self.loss_allowed(notes)
        if drop:
            seen = view.ask(side) if self.on_ask else bid
            if seen is not None and seen < paid - drop - 1e-9:
                return "The price fell"
        return None

    def more(self, view: View, notes) -> Order | None:
        """Buy more of what is held."""
        return None

    def look(self, view: View, notes) -> None:
        """Take notes, several times per second."""

    def window(self, notes) -> tuple[float, float]:
        return self.begin, self.stop

    def top_price(self, notes) -> float:
        return self.highest

    def loss_allowed(self, notes) -> float:
        return self.drop

    def times(self, view: View, notes, side: str, ask: float) -> float:
        """The stake of this order, in times the usual one."""
        return self._times

    # The rest is the same for all.

    def decide(self, view: View) -> Order | list[Order] | None:
        notes = view.memory
        if not hasattr(notes, "asks"):
            self._open(view, notes)
        self._watch(view, notes)
        self.look(view, notes)
        sales = []
        for side, shares in view.hand.shares.items():
            if shares:
                why = self.leave(view, notes, side)
                if why:
                    sales.append(view.sell_all(side, why))
        if sales:
            return sales
        order = self.more(view, notes) if notes.had else None
        if order:
            return order
        begin, stop = self.window(notes)
        if not stop <= view.moment.left <= begin or (notes.had and not self.both):
            return None
        for side in SIDES[int(self.sides)]:
            if side in notes.had or side == notes.just_sold:
                continue
            ask = view.moment.book.ask(side)
            if ask is None:
                continue
            why = self.signal(view, notes, side, ask)
            if why and view.cash >= SMALLEST_CASH and self.allowed(view, notes):
                return self._enter(view, notes, side, ask, why)
        return None

    def _open(self, view: View, notes) -> None:
        notes.asks = {"up": History(), "down": History()}
        notes.top = {"up": 0.0, "down": 0.0}
        notes.changes = LeaderChanges()
        notes.had: set[str] = set()
        notes.again: set[str] = set()
        notes.just_sold = None
        notes.calm = notes.wild_quarter = None
        notes.asked = notes.base = 0.0
        self._hand = view.hand

    def _watch(self, view: View, notes: SimpleNamespace) -> None:
        # read the moment directly: this runs for every quote
        moment = view.moment
        now, book = moment.now, moment.book
        opened = moment.left <= moment.market.minutes * 60
        for side in ("up", "down"):
            ask = book.ask(side)
            if ask is not None:
                notes.asks[side].add(now, ask)
                if opened:
                    if ask > notes.top[side]:
                        notes.top[side] = ask
                    if side == "up":
                        notes.changes.see(1 if ask > 0.5 else -1)
        notes.just_sold = None
        for side, shares in view.hand.shares.items():
            if shares:
                notes.had.add(side)
            elif side in notes.again and side in notes.had:
                notes.had.discard(side)
                notes.again.discard(side)
                notes.just_sold = side

    def _enter(self, view: View, notes, side: str, ask: float, why: str) -> Order:
        percent = affordable(view, self.stake * self.times(view, notes, side, ask))
        limit = min(round(ask + 0.01, 3), self.top_price(notes))
        order = view.buy(side, limit, percent, f"{why} at {ask:.2f}")
        notes.asked = ask
        notes.base = view.capital * self.stake / 100
        return order

    def allowed(self, view: View, notes) -> bool:
        """The time and the markets before let it buy."""
        if not open_at(view.now, self.days, self.hour_from, self.hour_to):
            return False
        if notes.calm is None:
            notes.calm = self._calm()
        if not notes.calm or not self._doing_well():
            return False
        if self.quarter_changes and not notes.wild_quarter:
            crossings, _ = quarter_hour(view.prices.oracle, view.now)
            notes.wild_quarter = crossings > self.quarter_changes
        return not notes.wild_quarter

    def average_changes(self) -> float | None:
        """Changes of lead per market on the markets looked at, or nothing."""
        count = int(self.calm_markets)
        if not count or len(self._changes) < count:
            return None
        recent = list(self._changes)[-count:]
        if not self.calm_weighted:
            return sum(recent) / count
        return sum(i * n for i, n in enumerate(recent, 1)) / (count * (count + 1) / 2)

    def _calm(self) -> bool:
        seen = list(self._changes)
        count, longer = int(self.calm_markets), int(self.long_markets)
        long_average = sum(seen[-longer:]) / longer if longer and len(seen) >= longer else None
        if count:
            average = self.average_changes()
            if average is None or average > self._allowed_changes(seen, long_average):
                return False
            run = 0
            for end in range(len(seen), count - 1, -1):
                if sum(seen[end - count : end]) / count > self.calm_changes:
                    break
                run += 1
            if run < int(self.calm_run):
                return False
        if longer and self.long_changes:
            if long_average is None or long_average > self.long_changes:
                return False
        wild = int(self.wild_markets)
        return not wild or all(n <= self.wild_changes for n in seen[-wild:])

    def _allowed_changes(self, seen: list[int], long_average: float | None) -> float:
        """The limit, stricter after wild markets and easier after quiet ones."""
        count = int(self.calm_markets)
        judged = sum(seen[-count:]) / count if self.judge_short else long_average
        if judged is None:
            return self.calm_changes
        if self.wild_average and judged > self.wild_average:
            above = judged - self.wild_average
            steps = 1 + int(above / self.stricter_each) if self.stricter_each else 1
            return self.calm_changes - self.wild_step * steps
        if judged < self.easy_average:
            return self.calm_changes + self.wild_step
        return self.calm_changes

    def _doing_well(self) -> bool:
        count = int(self.own_markets)
        if not count or len(self._results) < count:
            return True
        return sum(list(self._results)[-count:]) / count >= self.own_wins

    def finished(self, market: Market) -> None:
        self.winners.add(market.winner)
        hand, self._hand = self._hand, None
        if hand is None or hand.market.slug != market.slug:
            return
        self._changes.append(hand.memory.changes.count)
        if hand.played and market.winner:
            profit = hand.money + hand.shares[market.winner]
            self._results.append(profit > 0)
            self._progress(profit, hand.memory.base)

    def _progress(self, profit: float, base: float) -> None:
        way, won = int(self.after_loss), profit > 0
        if way == 1:
            self._times = max(1.0, self._times + (-1 if won else 1))
        elif way == 2:
            self._times = 1.0 if won else self._times * 2
        elif way == 3:
            self._step = max(0, self._step - 2) if won else min(self._step + 1, 9)
            self._times = float(FIBONACCI[self._step])
        elif way == 4:
            self._cycle += profit
            self._times += won
            if self._cycle >= base:
                self._times, self._cycle = 1.0, 0.0
        self._times = min(self._times, self.most_times)
