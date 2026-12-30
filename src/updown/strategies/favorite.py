"""Buy the side the book already believes in."""

from updown.engine import Order, View
from updown.strategies.base import Setting, Strategy, stake


class Favorite(Strategy):
    id = "favorite"
    name = "Favorite"
    about = "Near the end, buys the side whose price passed a threshold. The simplest one to read."
    settings = (
        Setting("price", "Price to reach", 0.88, 0.5, 0.99, 0.01, "$"),
        Setting("begin", "Start", 60, 5, 800, 1, "s left"),
        Setting("stop", "Stop", 30, 1, 800, 1, "s left"),
        Setting("loss", "Sell if the price falls to", 0.20, 0, 0.9, 0.01, "$", "0 never sells."),
        stake(1),
    )
    presets = {
        "5 minutes": {},
        "15 minutes": {"price": 0.75, "begin": 150, "stop": 30, "loss": 0},
    }

    def decide(self, view: View) -> Order | None:
        held = view.hand.side
        if held:
            bid = view.bid(held)
            if self.loss and bid is not None and bid <= self.loss:
                return view.sell_all(held, "The price fell")
            return None
        if view.hand.entries or not self.stop <= view.left <= self.begin:
            return None
        for side in ("up", "down"):
            ask = view.ask(side)
            if ask is not None and self.price < ask < 0.99:
                return view.buy(side, round(ask + 0.01, 2), self.stake, f"Favorite at {ask:.2f}")
        return None


class SteadyFavorite(Strategy):
    id = "steady-favorite"
    name = "Steady favorite"
    about = (
        "Buys a favorite around 95 cents only after its price stood still for a while and the"
        " price of the coin stayed on the same side."
    )
    settings = (
        Setting("lowest", "Lowest price", 0.94, 0.5, 0.99, 0.01, "$"),
        Setting("highest", "Highest price", 0.97, 0.5, 0.99, 0.01, "$"),
        Setting("begin", "Start", 150, 5, 800, 1, "s left"),
        Setting("stop", "Stop", 60, 1, 800, 1, "s left"),
        Setting("steady", "Time at this price", 15, 1, 120, 1, "s"),
        Setting("too_long", "But not longer than", 45, 5, 800, 1, "s"),
        Setting("shake", "Largest move during that time", 0.04, 0.01, 0.2, 0.01, "$"),
        Setting("same_side", "Same side of the price to beat for", 30, 0, 300, 5, "s"),
        Setting("z_low", "Smallest distance", 1, 0, 5, 0.1, "usual moves"),
        Setting("z_high", "Largest distance", 2, 0.1, 8, 0.1, "usual moves"),
        stake(5),
    )
    presets = {"Original": {}}

    def decide(self, view: View) -> Order | None:
        notes = view.memory.__dict__
        if not notes:
            notes.update(up=None, down=None, sign=None, since=view.now)
        for side in ("up", "down"):
            ask = view.ask(side)
            if ask is None:
                continue
            if ask < self.lowest:
                notes[side] = None
            elif notes[side] is None:
                notes[side] = (view.now, ask, ask)
            else:
                first, low, high = notes[side]
                notes[side] = (first, min(low, ask), max(high, ask))
        price = view.price
        if price is None or view.market.strike is None:
            return None
        sign = price >= view.market.strike
        if sign != notes["sign"]:
            notes.update(sign=sign, since=view.now)
        if view.hand.entries or not self.stop <= view.left <= self.begin:
            return None
        if view.now - notes["since"] < self.same_side:
            return None
        fair = view.fair()
        if fair is None or not self.z_low <= abs(fair.z) < self.z_high:
            return None
        for side in ("up", "down"):
            ask = view.ask(side)
            if ask is None or notes[side] is None or not self.lowest <= ask < self.highest:
                continue
            first, low, high = notes[side]
            if self.steady <= view.now - first < self.too_long and high - low < self.shake:
                return view.buy(side, round(ask + 0.01, 2), self.stake, f"Steady at {ask:.2f}")
        return None
