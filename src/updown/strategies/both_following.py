"""Small orders all along the market, each on the side the coin just moved to."""

from updown.engine import Order, View
from updown.strategies.base import Setting, Strategy

EVERY_MARKET = 100  # with this many changes of lead allowed, nothing is counted


class BothFollowing(Strategy):
    id = "both-following"
    name = "Both sides with the coin"
    group = "Both sides"
    about = (
        "Every 20 seconds, puts a dollar on the side the coin moved to in the last 5 seconds,"
        " whatever its price. It follows a move while it lasts, and ends with both sides when the"
        " coin turns."
    )
    settings = (
        Setting("window", "Direction of the coin over", 5, 1, 60, 1, "s"),
        Setting("smallest", "Smallest move", 0, 0, 10, 0.05, "bp"),
        Setting("every", "Time between orders", 20, 1, 300, 1, "s"),
        Setting("begin", "Start", 300, 10, 900, 10, "s left"),
        Setting("end", "Stop", 30, 0, 890, 5, "s left"),
        Setting("orders", "Most orders in one market", 20, 1, 100, 1),
        Setting("money", "Money per order", 1, 1, 50, 0.5, "$"),
        Setting(
            "changes", "Changes of lead allowed before the start", EVERY_MARKET, 0, EVERY_MARKET, 1,
            "", "How often the coin crossed the price to beat before the first order. 100 plays"
            " every market. Needs a start after the opening.",
        ),
        Setting("turn", "Stop when the coin turns", 0, 0, 1, 1, "", "1 for yes, 0 for no."),
        Setting("distance", "Distance to the price to beat", 0, 0, 20, 0.1, "bp"),
        Setting("lowest", "Lowest price", 0, 0, 0.99, 0.01, "$"),
        Setting("highest", "Highest price", 1, 0.01, 1, 0.01, "$"),
    )  # fmt: skip
    presets = {"Original": {}, "Calm markets only": {"begin": 150, "changes": 1, "turn": 1}}
    minutes = (5,)

    def decide(self, view: View) -> Order | None:
        if view.now < view.market.start:
            return None
        notes = view.memory.__dict__
        if not notes:
            notes.update(due=self.begin, side=None, turned=False)
            notes.update(second=None, sign=None, changes=0, seen=0)
        if self.changes < EVERY_MARKET and view.left > self.begin:
            self._count_changes(view)
        if view.left > notes["due"]:
            return None
        while notes["due"] >= view.left:
            notes["due"] -= self.every
        if view.left < self.end or notes["turned"] or view.hand.entries >= self.orders:
            return None
        if self.changes < EVERY_MARKET and (notes["seen"] < 2 or notes["changes"] > self.changes):
            return None
        move = self._move(view)
        if not move or abs(move) < self.smallest:
            return None
        side = "up" if move > 0 else "down"
        if self.turn and notes["side"] not in (None, side):
            notes["turned"] = True
            return None
        if self.distance:
            price, strike = view.price, view.market.strike
            if price is None or strike is None or abs(price / strike - 1) * 1e4 < self.distance:
                return None
        ask = view.ask(side)
        if ask is None or not self.lowest <= ask <= self.highest:
            return None
        notes["side"] = side
        limit = round(min(ask + 0.01, self.highest, 0.999), 3)
        why = f"{move:+.2f} bp in {self.window:g} s"
        return Order(side, "buy", limit, dollars=self.money, why=why)

    def _move(self, view: View) -> float | None:
        """How the oracle moved, in basis points, up to its newest price."""
        prices, now = view.prices.oracle, int(view.now)
        newest = next((s for s in range(now, now - 6, -1) if s in prices), None)
        if newest is None:
            return None
        old = view.prices.near(prices, newest - int(self.window))
        return (prices[newest] / old - 1) * 1e4 if old else None

    def _count_changes(self, view: View) -> None:
        """One look per second at the side of the price to beat the coin is on."""
        notes = view.memory.__dict__
        price, strike = view.price, view.market.strike
        if int(view.now) == notes["second"] or price is None or strike is None or price == strike:
            return
        notes["second"] = int(view.now)
        sign = price > strike
        if notes["sign"] is not None and sign != notes["sign"]:
            notes["changes"] += 1
        notes["sign"] = sign
        notes["seen"] += 1
