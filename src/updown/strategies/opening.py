"""Follow the last minute of the coin into the next market."""

from updown.engine import Order, View
from updown.strategies.base import Setting, Strategy, stake


class Opening(Strategy):
    id = "opening"
    name = "Before the opening"
    about = (
        "Five seconds before a market opens, buys the direction the coin took during the last"
        " minute, if its price is still near one half."
    )
    settings = (
        Setting("begin", "Buy", 5, 1, 30, 1, "s before"),
        Setting("move", "Smallest move", 2, 0.5, 50, 0.5, "bp in 60 s"),
        Setting("lowest", "Lowest price", 0.25, 0.01, 0.99, 0.01, "$"),
        Setting("highest", "Highest price", 0.58, 0.01, 0.99, 0.01, "$"),
        Setting("noise", "Calm market only", 0.5, 0.05, 5, 0.05, "bp per second"),
        stake(1),
    )
    presets = {"Original": {}}
    minutes = (5,)
    before_opening = True

    def decide(self, view: View) -> Order | None:
        wait = view.market.start - view.now
        if view.hand.entries or not 0 < wait <= self.begin:
            return None
        move = view.prices.move(60, view.now)
        noise = view.prices.step_move(120, view.now)
        if move is None or noise is None or abs(move) < self.move or noise > self.noise:
            return None
        side = "up" if move > 0 else "down"
        ask = view.ask(side)
        if ask is None or not self.lowest < ask <= self.highest:
            return None
        size = 1 if abs(move) < 3 else 1.5 if abs(move) < 6 else 2
        why = f"{move:+.1f} bp in the last minute"
        return view.buy(side, round(ask + 0.01, 2), self.stake * size, why)
