"""Buy a side that has just taken the lead."""

from __future__ import annotations

from updown.rules import other
from updown.strategies.base import Setting
from updown.strategies.follower import Follower, both_sides, exits, shared, start_stop


class FreshFavorite(Follower):
    id = "fresh-favorite"
    name = "Fresh favorite"
    about = (
        "Buys a side that has just become the favorite, after the other side was strong. "
        "A new leader often keeps rising before all the orders catch up."
    )
    settings = (
        Setting("price", "Price to reach", 0.75, 0.5, 0.99, 0.01, "$"),
        Setting("highest", "Highest price to pay", 0.999, 0.5, 0.999, 0.001, "$"),
        *start_stop(120, 5),
        Setting("was_below", "It was under", 0.55, 0.01, 0.99, 0.01, "$"),
        Setting("ago", "This long ago", 30, 0, 600, 1, "s", "0 does not look."),
        Setting("other_high", "The other side reached", 0.60, 0, 0.99, 0.01, "$",
                "0 does not look."),
        Setting("gap", "And is now behind by", 0, 0, 0.9, 0.01, "$", "0 does not look."),
        Setting("knife", "Skip a side that comes down", 1, 0, 1, 1, "",
                "1 for yes. A side whose price falls into the range is left alone."),
        *exits(drop=0.25, on_ask=1),
        both_sides(0),
        *shared(calm_markets=5, calm_changes=7),
    )  # fmt: skip
    presets = {
        "Original": {},
        "New favorite": {
            "price": 0.90, "other_high": 0, "begin": 90, "stop": 10, "knife": 0,
            "calm_markets": 0, "on_ask": 0, "both": 1,
        },
        "Bitcoin held to the end": {
            "other_high": 0.70, "stop": 30, "knife": 0, "drop": 0, "calm_markets": 0, "both": 1,
        },
        "Solana turn around": {
            "price": 0.70, "other_high": 0.80, "ago": 0, "begin": 60, "stop": 45, "take": 0.10,
            "knife": 0, "drop": 0, "calm_markets": 0, "both": 1,
        },
        "Dogecoin turn around": {
            "price": 0.80, "other_high": 0.55, "ago": 0, "begin": 45, "stop": 30, "knife": 0,
            "drop": 0, "calm_markets": 0, "both": 1,
        },
    }  # fmt: skip

    def look(self, view, notes):
        if not hasattr(notes, "banned"):
            notes.banned = set()
        if not self.knife or not self.stop <= view.left <= self.begin:
            return
        for side in ("up", "down"):
            ask, seen = view.ask(side), notes.asks[side].values
            if ask is not None and len(seen) > 1 and seen[-2] > ask:
                if self.price < ask <= self.highest and side not in notes.had:
                    notes.banned.add(side)

    def signal(self, view, notes, side, ask):
        if not self.price < ask <= self.highest or side in notes.banned:
            return None
        if self.other_high and notes.top[other(side)] < self.other_high:
            return None
        if self.gap:
            behind = view.ask(other(side))
            if behind is not None and ask - behind < self.gap - 1e-9:
                return None
        if self.ago:
            before = notes.asks[side].ago(view.now - self.ago)
            if before is not None and before >= self.was_below:
                return None
        return "New favorite"
