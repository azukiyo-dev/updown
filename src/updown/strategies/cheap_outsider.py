"""Buy the side that is far behind."""

from __future__ import annotations

from updown.strategies.base import Setting
from updown.strategies.follower import Follower, both_sides, exits, shared, start_stop
from updown.strategies.pieces import LeaderChanges

NOISE = 0.10  # a lead under this is not a lead


class CheapOutsider(Follower):
    id = "cheap-outsider"
    name = "Cheap outsider"
    about = (
        "Buys the side that is far behind while it is cheap. It loses often, but one "
        "comeback pays for several losses."
    )
    settings = (
        Setting("lowest", "Lowest price to pay", 0.03, 0.001, 0.99, 0.001, "$"),
        Setting("highest", "Highest price to pay", 0.35, 0.01, 0.999, 0.001, "$"),
        *start_stop(300, 10),
        Setting("changes", "Changes of lead first", 0, 0, 20, 1, "",
                "How many times the lead changed hands in this market. 0 none needed."),
        *exits(take=0.20),
        Setting("again", "Buy again after a gain", 0, 0, 1, 1, "", "1 for yes."),
        both_sides(1),
        *shared(),
    )  # fmt: skip
    presets = {
        "Original": {},
        "Late outsider": {"begin": 60, "highest": 0.40, "take": 0.10},
        "Choppy market": {"changes": 2, "highest": 0.45},
        "Quick gains": {"highest": 0.45, "take": 0.08, "again": 1, "begin": 500},
    }

    def look(self, view, notes):
        if not hasattr(notes, "turns"):
            notes.turns = LeaderChanges(NOISE)
        moment = view.moment
        up, down = moment.book.ask("up"), moment.book.ask("down")
        if up is not None and down is not None and moment.left <= view.market.minutes * 60:
            notes.turns.see(up - down)

    def signal(self, view, notes, side, ask):
        if self.lowest <= ask <= self.highest and notes.turns.count >= self.changes:
            return "Outsider"
        return None
