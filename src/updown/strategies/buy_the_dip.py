"""Buy a side after its price fell."""

from __future__ import annotations

from updown.strategies.base import Setting
from updown.strategies.follower import Follower, both_sides, exits, shared, start_stop


class BuyTheDip(Follower):
    id = "buy-the-dip"
    name = "Buy the dip"
    about = (
        "Buys a side after its price fell from the highest it reached in this market. It "
        "bets that the fall went too far and that the price comes back."
    )
    settings = (
        Setting("lowest", "Lowest price to pay", 0.03, 0.001, 0.99, 0.001, "$"),
        Setting("highest", "Highest price to pay", 0.50, 0.01, 0.999, 0.001, "$"),
        *start_stop(300, 10),
        Setting("fall", "Fallen from its best by", 0.15, 0, 0.9, 0.01, "$", "0 no fall needed."),
        Setting("top", "Its best was at least", 0, 0, 0.99, 0.01, "$", "0 any."),
        *exits(),
        both_sides(1),
        *shared(),
    )  # fmt: skip
    presets = {
        "Original": {},
        "Favorite on sale": {
            "lowest": 0.80, "highest": 0.999, "fall": 0.10, "begin": 120, "drop": 0.25,
            "take": 0.10,
        },
        "Fallen leader": {
            "highest": 0.35, "fall": 0, "top": 0.70, "begin": 60, "stop": 20, "drop": 0.25,
            "take": 0.10,
        },
    }  # fmt: skip

    def signal(self, view, notes, side, ask):
        if not self.lowest <= ask <= self.highest or notes.top[side] < self.top:
            return None
        if self.fall and notes.top[side] - ask < self.fall - 1e-9:
            return None
        return "Dip"
