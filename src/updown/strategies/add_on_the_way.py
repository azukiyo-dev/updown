"""Buy the favorite, then buy more as its price moves."""

from __future__ import annotations

from updown.strategies.base import Setting
from updown.strategies.follower import Follower, exits, shared, start_stop

SMALLEST_ADD = 1.0  # dollars


class AddOnTheWay(Follower):
    id = "add-on-the-way"
    name = "Buy more on the way"
    about = (
        "Buys the favorite near the end, then buys again each time the price moves by a "
        "step: up to ride a winner, or down to get a better average price."
    )
    settings = (
        Setting("price", "Price to reach", 0.90, 0.5, 0.99, 0.01, "$"),
        Setting("highest", "Highest price to pay", 0.999, 0.5, 0.999, 0.001, "$"),
        *start_stop(8, 1),
        Setting("step", "Price step before buying again", 0.02, -0.2, 0.2, 0.01, "$",
                "Above 0 buys more as the price rises, under 0 as it falls."),
        Setting("adds", "Purchases added at most", 2, 0, 10, 1),
        Setting("size", "Each one is this many times the one before", 0.5, 0.1, 3, 0.1),
        Setting("most", "Spend at most, in times the first order", 0, 0, 30, 0.5, "",
                "0 no limit."),
        *exits(),
        *shared(),
    )  # fmt: skip
    presets = {"Original": {}, "Average down": {"step": -0.02, "size": 1}}

    def signal(self, view, notes, side, ask):
        return "Favorite" if self.price < ask <= self.highest else None

    def look(self, view, notes):
        if not hasattr(notes, "bought"):
            notes.bought, notes.shares, notes.last = 0, 0.0, 0.0
        shares = sum(view.hand.shares.values())
        if shares > notes.shares + 1e-6:
            notes.bought, notes.last = notes.bought + 1, notes.asked
        notes.shares = shares

    def more(self, view, notes):
        side = view.hand.side
        if not side or not self.step or notes.bought > self.adds:
            return None
        ask = view.ask(side)
        if ask is None or ask > self.highest or not self.stop <= view.left <= self.begin:
            return None
        moved = (ask - notes.last) * (1 if self.step > 0 else -1)
        if moved < abs(self.step) - 1e-9:
            return None
        dollars = notes.base * self._times * self.size**notes.bought
        if self.most:
            dollars = min(dollars, self.most * notes.base - view.hand.spent)
        dollars = min(dollars, view.cash / 1.06)
        if dollars < SMALLEST_ADD:
            return None
        notes.asked = ask
        limit = min(round(ask + 0.01, 3), self.highest)
        return view.buy(side, limit, dollars / view.capital * 100, f"Added at {ask:.2f}")
