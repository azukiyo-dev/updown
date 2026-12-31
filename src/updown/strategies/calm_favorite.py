"""Buy the favorite, but only after calm markets."""

from __future__ import annotations

from updown.strategies.base import Setting, section
from updown.strategies.follower import Follower, exits, shared, start_stop


class CalmFavorite(Follower):
    id = "calm-favorite"
    name = "Calm market favorite"
    about = (
        "Buys the favorite only after a few markets where the lead did not keep changing "
        "hands. In calm markets the favorite often stays the favorite."
    )
    settings = (
        Setting("price", "Price to reach", 0.62, 0.5, 0.99, 0.01, "$"),
        Setting("highest", "Highest price to pay", 0.80, 0.5, 0.999, 0.001, "$"),
        *start_stop(120, 5),
        *exits(drop=0.25, on_ask=1),
        *section(
            "Filters",
            Setting("knife", "Skip a side that comes down", 1, 0, 1, 1, "",
                    "1 for yes. A side whose price falls into the range is left alone."),
            Setting("held", "Price held for", 0, 0, 300, 1, "s",
                    "The price stayed above the price to reach for this long. 0 no wait."),
            Setting("age", "Favorite for at most", 0, 0, 900, 1, "s", "0 any time."),
            Setting("spread", "Largest gap between buying and selling", 0, 0, 0.2, 0.001, "$",
                    "0 any gap."),
            Setting("shares", "Shares for sale at the best price", 0, 0, 5000, 10, "shares",
                    "0 any number."),
        ),
        *section(
            "Very calm markets",
            Setting("very_calm", "Very calm under", 0, 0, 30, 0.5, "changes",
                    "Under this average the three next settings are used. 0 never."),
            Setting("calm_highest", "Very calm: highest price", 0.90, 0.5, 0.999, 0.001, "$"),
            Setting("calm_begin", "Very calm: start", 120, 1, 900, 1, "s left"),
            Setting("calm_drop", "Very calm: sell when the price loses", 0.25, 0, 0.9, 0.01, "$"),
        ),
        *shared(calm_markets=5, calm_changes=7),
    )  # fmt: skip
    presets = {"Original": {}}

    def _very_calm(self, notes) -> bool:
        if not self.very_calm:
            return False
        if not hasattr(notes, "very_calm"):
            average = self.average_changes()
            notes.very_calm = average is not None and average <= self.very_calm
        return notes.very_calm

    def window(self, notes):
        return (self.calm_begin if self._very_calm(notes) else self.begin), self.stop

    def top_price(self, notes):
        return self.calm_highest if self._very_calm(notes) else self.highest

    def loss_allowed(self, notes):
        return self.calm_drop if self._very_calm(notes) else self.drop

    def look(self, view, notes):
        if not hasattr(notes, "above"):
            notes.above, notes.leading, notes.banned = {}, {}, set()
        begin, stop = self.window(notes)
        for side in ("up", "down"):
            ask = view.ask(side)
            if ask is None:
                continue
            _since(notes.above, side, ask > self.price, view.now)
            _since(notes.leading, side, ask > 0.5, view.now)
            seen = notes.asks[side].values
            if self.knife and stop <= view.left <= begin and len(seen) > 1 and seen[-2] > ask:
                if self.price < ask <= self.top_price(notes) and side not in notes.had:
                    notes.banned.add(side)

    def signal(self, view, notes, side, ask):
        if not self.price < ask <= self.top_price(notes) or side in notes.banned:
            return None
        if self.held and view.now - notes.above[side] < self.held:
            return None
        if self.age and view.now - notes.leading.get(side, view.now) > self.age:
            return None
        if self.spread:
            bid = view.bid(side)
            if bid is None or ask - bid > self.spread + 1e-9:
                return None
        if self.shares and view.book.asks(side)[0][1] < self.shares:
            return None
        return "Calm market favorite"


def _since(times: dict, side: str, true: bool, now: float) -> None:
    """Remember since when something has been true for a side."""
    if true:
        times.setdefault(side, now)
    else:
        times.pop(side, None)
