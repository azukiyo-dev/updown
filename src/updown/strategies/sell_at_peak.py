"""Buy the favorite and get out before the end."""

from __future__ import annotations

from updown.strategies.base import Setting, section
from updown.strategies.follower import Follower, both_sides, exits, shared, start_stop
from updown.strategies.pieces import History, price_paid


class SellAtPeak(Follower):
    id = "sell-at-the-peak"
    name = "Sell at the peak"
    about = (
        "Buys the favorite and sells before the end, when its price gets very high or starts "
        "to fall back from its best. It takes the gain instead of waiting for the result."
    )
    settings = (
        Setting("price", "Price to reach", 0.82, 0.5, 0.99, 0.01, "$"),
        Setting("highest", "Highest price to pay", 0.92, 0.5, 0.999, 0.001, "$"),
        *start_stop(240, 10),
        Setting("sell_at", "Sell when the price reaches", 0.96, 0, 0.999, 0.001, "$", "0 never."),
        Setting("back", "Sell when it falls back by", 0.05, 0, 0.9, 0.01, "$",
                "From the best price since the purchase. 0 never."),
        Setting("armed", "Only after a gain of", 0.02, 0, 0.5, 0.01, "$",
                "For the fall back. 0 watches from the start."),
        *exits(),
        *section(
            "Other ways to sell",
            Setting("drop_end", "Loss allowed at the end", 0, 0, 0.9, 0.01, "$",
                    "The loss allowed moves from the one above to this one. 0 does not move."),
            Setting("curve", "Move late or early", 1, 0.2, 5, 0.1, "",
                    "1 moves evenly, above 1 moves late, under 1 moves early."),
            Setting("jump_at", "Or move at once when left", 0, 0, 900, 1, "s", "0 moves slowly."),
            Setting("late", "Leave a weak side when left", 0, 0, 900, 1, "s", "0 never."),
            Setting("late_floor", "A side is weak under", 0.70, 0.01, 0.99, 0.01, "$"),
            Setting("sudden", "Sell after a sudden fall of", 0, 0, 0.5, 0.01, "$", "0 never."),
            Setting("sudden_in", "A fall is sudden within", 3, 1, 60, 1, "s"),
        ),
        both_sides(1),
        *shared(),
    )  # fmt: skip
    presets = {"Original": {}}

    def signal(self, view, notes, side, ask):
        return "Favorite" if self.price < ask <= self.highest else None

    def look(self, view, notes):
        if not hasattr(notes, "best"):
            notes.best, notes.bids = {}, {}
        for side in notes.had:
            bid = view.bid(side)
            if bid is not None and view.hand.shares[side]:
                notes.best[side] = max(bid, notes.best.get(side, bid))
                notes.bids.setdefault(side, History()).add(view.now, bid)

    def loss_allowed(self, notes):
        return 0  # the loss is judged in leave, because it can move with time

    def leave(self, view, notes, side):
        bid = view.bid(side)
        if bid is None:
            return None
        paid = price_paid(view.hand, side)
        best = notes.best[side]
        worth_it = bid > paid * 0.5  # a price that collapsed is better held to the end
        if self.sell_at and bid >= self.sell_at and worth_it:
            return "At the top"
        if self.back and worth_it and best >= paid + self.armed - 1e-9:
            if bid <= best - self.back + 1e-9:
                return "Came back from its best"
        why = super().leave(view, notes, side)
        if why:
            return why
        if self.drop:
            seen = view.ask(side) if self.on_ask else bid
            if seen is not None and seen < paid - self._allowed(view.left) - 1e-9:
                return "The price fell"
        if self.late and view.left < self.late and bid < self.late_floor:
            return "Too weak for so late"
        if self.sudden:
            before = notes.bids[side].ago(view.now - self.sudden_in)
            if before is not None and before - bid >= self.sudden - 1e-9:
                return "A sudden fall"
        return None

    def _allowed(self, left: float) -> float:
        end = self.drop_end or self.drop
        if self.jump_at:
            return self.drop if left >= self.jump_at else end
        gone = min(max(1 - left / self.begin, 0.0), 1.0)
        return self.drop + (end - self.drop) * gone**self.curve
