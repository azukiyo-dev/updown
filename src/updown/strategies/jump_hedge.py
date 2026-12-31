"""Follow a jump of the coin, then buy the other side when it gets cheap."""

from updown.engine import Order, View
from updown.rules import other
from updown.strategies.base import Setting, Strategy


class JumpHedge(Strategy):
    id = "jump-hedge"
    name = "Hedge after a jump"
    group = "Both sides"
    about = (
        "When the coin jumps on Binance, buys that side before the market has caught up, then"
        " the other side once the pair costs under a dollar. Without a hedge in time, it sells."
    )
    settings = (
        Setting("jump", "Smallest jump", 8, 0.5, 30, 0.5, "bp"),
        Setting("seconds", "Jump measured over", 5, 1, 60, 1, "s"),
        Setting("shares", "Shares for the smallest jump", 100, 1, 500, 1, "shares"),
        Setting("most", "Bigger jumps buy up to", 2, 1, 10, 0.5, "times more"),
        Setting("lowest", "Lowest price", 0.05, 0.01, 0.99, 0.01, "$"),
        Setting("highest", "Highest price", 0.95, 0.01, 0.99, 0.01, "$"),
        Setting("deep", "Hedge at once when the pair costs", 0.94, 0.5, 1.1, 0.01, "$ or less"),
        Setting("bounce", "Or when the other side bounces by", 0.01, 0.01, 0.3, 0.01, "$"),
        Setting("cap", "if at its lowest the pair cost", 0.99, 0.5, 1.1, 0.01, "$ or less"),
        Setting("wait", "Sell without a hedge after", 25, 1, 900, 1, "s"),
        Setting("rounds", "Jumps played in one market", 3, 1, 20, 1),
        Setting("end", "No new jump in the last", 45, 0, 890, 5, "s"),
    )
    presets = {"Original": {}}
    minutes = (5,)

    def decide(self, view: View) -> Order | None:
        if view.now < view.market.start:
            return None
        notes = view.memory.__dict__
        if not notes:
            notes.update(open=None, played=0)
        return self._enter(view) if notes["open"] is None else self._cover(view)

    def _enter(self, view: View) -> Order | None:
        if view.memory.played >= self.rounds or view.left < self.end:
            return None
        newest = view.prices.binance_last  # price and time
        if newest is None or view.now - newest[1] > 3:
            return None
        old = view.prices.near(view.prices.binance, int(view.now - self.seconds))
        if old is None:
            return None
        jump = (newest[0] / old - 1) * 1e4
        if abs(jump) < self.jump - 1e-9:
            return None
        side = "up" if jump > 0 else "down"
        ask = view.ask(side)
        if ask is None or not self.lowest < ask < self.highest:
            return None
        size = self.shares * min(abs(jump) / self.jump, self.most)
        size = min(size, view.cash / ((ask + 0.01) * 1.1))
        if size < 1:
            return None
        hand = view.hand
        view.memory.open = {
            "side": side, "since": view.now, "spent": hand.spent, "bought": hand.bought,
            "price": None, "lowest": 1.0,
        }  # fmt: skip
        why = f"The coin moved {jump:+.1f} bp in {self.seconds:g} s"
        return view.buy_shares(side, round(ask + 0.01, 3), size, why)

    def _cover(self, view: View) -> Order | None:
        """The first side is bought: find the other one, or give up."""
        trip, hand = view.memory.open, view.hand
        if hand.bought == trip["bought"]:  # the first order did not happen
            view.memory.open = None
            return None
        side, opposite = trip["side"], other(trip["side"])
        if trip["price"] is None:
            trip["price"] = (hand.spent - trip["spent"]) / (hand.bought - trip["bought"])
        missing = hand.shares[side] - hand.shares[opposite]
        if missing < 1:
            view.memory.open = None
            view.memory.played += 1
            return None
        ask = view.ask(opposite)
        if ask is not None:
            trip["lowest"] = min(trip["lowest"], ask)
            deep = trip["price"] + ask <= self.deep + 1e-9
            bounced = (
                ask >= trip["lowest"] + self.bounce - 1e-9
                and trip["price"] + trip["lowest"] <= self.cap + 1e-9
            )
            if deep or bounced:
                limit = ask + 0.01 if bounced else min(ask + 0.01, self.deep - trip["price"])
                why = f"Pair at {trip['price'] + ask:.2f}"
                return view.buy_shares(opposite, round(limit, 3), missing, why)
        bid = view.bid(side)
        if view.now - trip["since"] >= self.wait and bid is not None and bid > 0.02:
            return view.sell(side, 0.01, missing, "No hedge in time")
        return None
