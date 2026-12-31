"""Buy Up and Down in small amounts, each side only when it is cheap."""

from collections import deque
from math import sqrt

from updown.engine import Order, View
from updown.strategies.base import Setting, Strategy
from updown.strategies.leftover import sell_left_alone, stop_settings

IN_STEPS = {"first_stop": 150, "part1": 30, "part2": 40, "part3": 50, "part4": 100}


class LastMinute:
    """The prices asked for one side during the last 60 seconds."""

    def __init__(self):
        self.prices: deque[tuple[float, float]] = deque()
        self.total = self.squares = 0.0

    def add(self, now: float, price: float) -> None:
        self.prices.append((now, price))
        self.total += price
        self.squares += price * price

    def spread(self, now: float) -> float:
        """Their standard deviation, 0 when there are too few to tell."""
        while self.prices and self.prices[0][0] < now - 60:
            _, old = self.prices.popleft()
            self.total -= old
            self.squares -= old * old
        count = len(self.prices)
        if count < 3:
            return 0.0
        return sqrt(max(self.squares / count - (self.total / count) ** 2, 0.0))


class Dips(Strategy):
    id = "dips"
    name = "Both sides on the dips"
    group = "Both sides"
    about = (
        "Buys Up and Down in small amounts, each side only when it is cheap, at different moments."
        " If the two average prices end under a dollar together, each pair gains whoever wins."
    )
    settings = (
        Setting("price", "Buy a side at or under", 0.44, 0.05, 0.99, 0.01, "$"),
        Setting("shares", "Shares per order", 10, 1, 500, 1, "shares"),
        Setting("target", "Stop buying a side at", 100, 1, 5000, 1, "shares"),
        Setting("pause", "Pause between orders on a side", 3, 0.2, 60, 0.2, "s"),
        Setting("begin", "Start", 300, 10, 900, 10, "s left"),
        Setting(
            "shake", "Only if its price moves", 0.05, 0, 0.3, 0.005, "$ in 60 s",
            "The spread of the price over the last minute. 0 buys in quiet markets too.",
        ),
        Setting(
            "deeper", "More on a deeper dip", 0, 0, 10, 0.5, "",
            "2 buys up to three times more when the price is near zero.",
        ),
        *stop_settings(120, (100, 0, 0, 0)),
    )  # fmt: skip
    presets = {
        "Standard": {},
        "Up to 46 cents": {"price": 0.46},
        "Stop in steps": IN_STEPS,
        "More on deep dips": IN_STEPS | {"deeper": 2},
    }
    minutes = (5,)

    def decide(self, view: View) -> Order | list[Order] | None:
        notes = view.memory.__dict__
        if "asked" not in notes:
            notes.update(second=None, asked={"up": LastMinute(), "down": LastMinute()})
            notes.update(last={"up": 0.0, "down": 0.0})
        if int(view.now) != notes["second"]:
            notes["second"] = int(view.now)
            for side, seen in notes["asked"].items():
                ask = view.ask(side)
                if ask is not None:
                    seen.add(view.now, ask)
        stop = sell_left_alone(self, view)
        if stop:
            return stop
        if view.left > self.begin or view.now < view.market.start:
            return None
        orders = []
        for side in ("up", "down"):
            ask = view.ask(side)
            room = self.target - view.hand.shares[side]
            if ask is None or ask > self.price or room < 1:
                continue
            if view.now - notes["last"][side] < self.pause:
                continue
            if self.shake and notes["asked"][side].spread(view.now) < self.shake:
                continue
            shares = min(self.shares * (1 + self.deeper * (self.price - ask) / self.price), room)
            limit = round(min(ask + 0.01, self.price), 3)
            notes["last"][side] = view.now
            orders.append(view.buy_shares(side, limit, shares, f"A dip to {ask:.2f}"))
        return orders
