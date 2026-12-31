"""Build pairs of Up and Down that cost less than a dollar."""

from updown.engine import Order, View
from updown.strategies.base import Setting, Strategy
from updown.strategies.leftover import sell_left_alone, stop_settings


class CheapPairs(Strategy):
    id = "cheap-pairs"
    name = "Pairs under a dollar"
    group = "Both sides"
    about = (
        "Builds pairs of one Up and one Down, buying the side it has less of only while the pair"
        " stays under a dollar. A pair bought that way gains whoever wins."
    )
    settings = (
        Setting("price", "Buy a side at or under", 0.60, 0.05, 0.99, 0.01, "$"),
        Setting("lowest", "Lowest price", 0.05, 0.01, 0.99, 0.01, "$"),
        Setting(
            "pair", "Most a pair may cost", 0.86, 0.5, 2, 0.01, "$",
            "The price asked plus what a share of the other side cost. 2 never blocks.",
        ),
        Setting("shares", "Shares per order", 50, 1, 500, 1, "shares"),
        Setting(
            "bonus", "More when the pair is cheaper", 5, 0, 30, 0.5, "",
            "5 adds 5% to an order for each cent under the limit.",
        ),
        Setting("most", "Most shares in one order", 60, 1, 1000, 1, "shares"),
        Setting("money", "Most money in one market", 50, 5, 5000, 5, "$"),
        Setting("pause", "Pause between orders on a side", 1, 0.2, 60, 0.2, "s"),
        Setting("end", "Stop buying", 60, 0, 890, 5, "s left"),
        *stop_settings(150, (30, 40, 50, 100)),
    )  # fmt: skip
    presets = {
        "50 dollars": {},
        "100 dollars": {"pair": 0.88, "shares": 100, "most": 100, "money": 100},
        "150 dollars": {"pair": 0.84, "shares": 100, "most": 120, "money": 150},
        "200 dollars": {"price": 0.65, "pair": 0.88, "shares": 100, "most": 150, "money": 200},
        "400 dollars": {
            "price": 0.65, "pair": 0.88, "bonus": 10, "shares": 100, "most": 150, "money": 400,
        },
        "Steady on both sides": {
            "price": 0.98, "pair": 2, "bonus": 0, "shares": 100, "most": 100, "money": 1000,
            "pause": 8, "end": 30, "part1": 0, "part2": 0, "part3": 0, "part4": 0,
        },
    }  # fmt: skip
    minutes = (5,)

    def decide(self, view: View) -> Order | None:
        stop = sell_left_alone(self, view)
        if stop:
            return stop
        if view.left < self.end or view.now < view.market.start:
            return None
        hand = view.hand
        spent = hand.paid["up"] + hand.paid["down"]
        if spent >= self.money:
            return None
        last = view.memory.__dict__.setdefault("last", {"up": 0.0, "down": 0.0})
        best = None
        for side, other in (("up", "down"), ("down", "up")):
            ask = view.ask(side)
            if ask is None or not self.lowest <= ask <= self.price:
                continue
            if hand.shares[side] > hand.shares[other] + 0.01 or view.now - last[side] < self.pause:
                continue
            cost = hand.average(other)
            if cost is not None and ask + cost > self.pair + 1e-9:
                continue
            if best is None or ask < best[1]:
                best = (side, ask, cost)
        if best is None:
            return None
        side, ask, cost = best
        margin = 0.0 if cost is None else max(self.pair - ask - cost, 0.0)
        shares = min(self.shares * (1 + self.bonus * margin), self.most, (self.money - spent) / ask)
        if shares < 1:
            return None
        limit = min(ask + 0.01, self.price, 1.0 if cost is None else self.pair - cost)
        last[side] = view.now
        why = f"Sold {ask:.2f}" if cost is None else f"Makes a pair at {ask + cost:.2f}"
        return view.buy_shares(side, round(limit, 3), shares, why)
