"""Bet on the end, or on the rest, of a run of markets won by the same side."""

from __future__ import annotations

from updown.strategies.base import Setting
from updown.strategies.follower import Follower, exits, shared, start_stop


class AgainstTheStreak(Follower):
    id = "against-the-streak"
    name = "Against the streak"
    about = (
        "After several markets in a row won by the same side, buys the other side. It bets "
        "that the run is about to stop."
    )
    settings = (
        Setting("length", "Run of at least", 4, 1, 15, 1, "markets"),
        Setting("longest", "Run of at most", 0, 0, 30, 1, "markets", "0 any length."),
        Setting("follow", "Follow the run", 0, 0, 1, 1, "",
                "0 buys against it, 1 buys the side that keeps winning."),
        Setting("lowest", "Lowest price to pay", 0.03, 0.001, 0.99, 0.001, "$"),
        Setting("highest", "Highest price to pay", 0.75, 0.01, 0.999, 0.001, "$"),
        Setting("fall", "Fallen from its best by", 0, 0, 0.9, 0.01, "$", "0 no fall needed."),
        *start_stop(300, 5),
        *exits(),
        Setting("grow", "Bigger stake for a longer run", 0, 0, 1, 1, "",
                "1 bets twice as much one market later, three times two markets later."),
        *shared(calm_markets=5, calm_changes=7),
    )  # fmt: skip
    presets = {
        "Original": {},
        "Ethereum with a target": {
            "highest": 0.65, "stop": 30, "take": 0.20, "calm_markets": 0,
        },
        "After a fall": {
            "length": 3, "highest": 0.55, "fall": 0.10, "stop": 10, "take": 0.20,
            "calm_markets": 0,
        },
        "One more after a loss": {"after_loss": 1},
        "Double twice at most": {"after_loss": 2, "most_times": 4},
    }  # fmt: skip

    def signal(self, view, notes, side, ask):
        run = self.winners.length
        if abs(run) < self.length or (self.longest and abs(run) > self.longest):
            return None
        if (side == "up") != ((run > 0) == bool(self.follow)):
            return None
        if not self.lowest <= ask <= self.highest:
            return None
        if self.fall and notes.top[side] - ask < self.fall - 1e-9:
            return None
        return f"{abs(run)} markets in a row"

    def times(self, view, notes, side, ask):
        longer = max(1, abs(self.winners.length) - int(self.length) + 1) if self.grow else 1
        return self._times * longer
