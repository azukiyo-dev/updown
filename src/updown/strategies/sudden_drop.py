"""Buy the side that people just sold in a hurry."""

from updown import rules
from updown.engine import Order, View
from updown.fair import soften
from updown.rules import other
from updown.strategies.base import Setting, Strategy, stake
from updown.strategies.fair_price import highest_price


class SuddenDrop(Strategy):
    id = "sudden-drop"
    name = "Sudden drop"
    group = "Last minute"
    about = (
        "Sometimes a wave of sellers pushes one side down by 25 cents in a few seconds while"
        " Bitcoin does not move. It buys that side, even when it is no longer the favorite."
    )
    settings = (
        Setting("edge", "Smallest edge", 0.25, 0.02, 0.6, 0.01, "$ per share"),
        Setting("caution", "Caution", 1.8, 0.5, 4, 0.05),
        Setting("early", "Also buy before the last minute", 1, 0, 1, 1, "", "1 for yes, 0 for no."),
        Setting("orders", "Orders in each part", 5, 1, 20, 1),
        Setting("pause", "Pause between orders", 1, 0.2, 30, 0.2, "s"),
        Setting("lowest", "Lowest price", 0.45, 0.01, 0.99, 0.01, "$"),
        Setting("highest", "Highest price", 0.97, 0.01, 0.99, 0.01, "$"),
        Setting("distance", "Distance to the price to beat", 0.4, 0, 20, 0.1, "bp"),
        Setting("against", "Skip if Binance moves against it", 1, 0, 20, 0.1, "bp in 5 s"),
        Setting("leave", "Sell when the chance falls under", 0.30, 0, 0.5, 0.01),
        stake(2),
        Setting("edge_more", "Edge of the next orders", 0, 0, 0.6, 0.01, "$", "0 for the same."),
        Setting("against_over", "Binance move measured over", 5, 1, 60, 1, "s"),
    )
    presets = {"Original": {}}

    def decide(self, view: View) -> Order | None:
        left = view.left
        late, early = 10 <= left <= 62, bool(self.early) and 90 <= left <= 240
        if not (late or early or (view.hand.side and 3 <= left <= 62)):
            return None
        fair = view.fair()
        if fair is None:
            return None
        up = soften(fair.up, self.caution)
        held = view.hand.side
        if held:
            chance = up if held == "up" else 1 - up
            if chance < self.leave and view.bid(held):
                return view.sell_all(held, "The chance fell")
        if not (late or early) or (late and abs(fair.distance) < self.distance):
            return None
        counts = view.memory.__dict__.setdefault("counts", {"late": 0, "early": 0})
        part = "late" if late else "early"
        if counts[part] >= self.orders or view.now - view.hand.last_buy < self.pause:
            return None
        side = held or view.memory.__dict__.get("side")
        for wanted in [side] if side else ["up", "down"]:
            ask = view.ask(wanted)
            if ask is None or not self.lowest <= ask <= self.highest:
                continue
            value = up if wanted == "up" else 1 - up
            edge = self.edge_more if self.edge_more and view.hand.entries else self.edge
            if value - ask - rules.fee(ask) < edge:
                continue
            move = view.prices.move(self.against_over, view.now)
            if move is not None and (move if wanted == "up" else -move) <= -self.against:
                continue
            if view.hand.shares[other(wanted)]:
                continue
            counts[part] += 1
            view.memory.side = wanted
            why = f"Worth {value:.2f}, sold {ask:.2f}"
            return view.buy(wanted, highest_price(ask, value, edge), self.stake, why)
        return None
