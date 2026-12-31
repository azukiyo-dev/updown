"""Make pairs out of dollars, then sell each side when its price is high."""

from math import ceil, sqrt

from updown import rules
from updown.engine import Order, View
from updown.rules import other
from updown.strategies.base import Setting, Strategy


def price_for(money: float) -> float:
    """The lowest price at which selling one share brings this much, after the fee."""
    kept = 1 - rules.FEE
    price = (sqrt(kept**2 + 4 * rules.FEE * money) - kept) / (2 * rules.FEE)
    return ceil(price * 1000 - 1e-6) / 1000


class SellPairs(Strategy):
    id = "sell-pairs"
    name = "Sell both sides"
    group = "Both sides"
    about = (
        "Turns dollars into pairs of Up and Down at the opening and sells each side when it is"
        " high, to get more than the dollar back if the price swings both ways. A side sold alone"
        " leaves the other one at risk until the end."
    )
    settings = (
        Setting("shares", "Shares per sale", 100, 1, 2000, 1, "shares"),
        Setting(
            "sales", "Sales of each side", 4, 1, 20, 1, "",
            "Shares per sale times this many pairs are made at the opening.",
        ),
        Setting("first", "Sell the first side at or above", 0.52, 0.5, 0.99, 0.01, "$"),
        Setting("gain", "Smallest gain per pair after fees", 0.001, 0, 0.1, 0.001, "$"),
        Setting("pause", "Pause between first sales", 2, 0.2, 60, 0.2, "s"),
        Setting("after", "Start selling", 20, 0, 600, 1, "s after the start"),
        Setting("merge_at", "Turn unsold pairs back into dollars", 10, 6, 300, 1, "s left"),
        Setting(
            "give_up", "Give up the other side after a sale at", 0, 0, 0.99, 0.01, "$",
            "When the first side sold this high and the other is too cheap, sell it anyway."
            " 0 never does.",
        ),
    )  # fmt: skip
    presets = {"Original": {}, "Give up lost sides": {"give_up": 0.90}}

    def decide(self, view: View) -> Order | None:
        if view.now < view.market.start:
            return None
        notes = view.memory.__dict__
        if not notes:
            if view.left <= self.merge_at + rules.CHAIN_DELAY:
                return None
            notes.update(sales=0, last=0.0, cycle=None, merged=False)
            return view.split(self.shares * self.sales, "At the opening")
        if view.left <= self.merge_at:
            if notes["merged"] or min(view.hand.shares.values()) < 1:
                return None
            notes["merged"] = True
            return view.merge(why="Before the end")
        if view.left > view.market.minutes * 60 - self.after:
            return None
        return self._second(view) if notes["cycle"] else self._first(view)

    def _first(self, view: View) -> Order | None:
        notes, hand = view.memory.__dict__, view.hand
        if notes["sales"] >= self.sales or view.now - notes["last"] < self.pause:
            return None
        for side in ("up", "down"):
            bid = view.bid(side)
            if bid is None or bid < self.first - 1e-9 or hand.shares[side] < 1:
                continue
            notes["cycle"] = {"side": side, "money": hand.money, "shares": hand.shares[side]}
            notes["last"] = view.now
            limit = round(max(self.first, bid - 0.01), 3)
            return view.sell(side, limit, self.shares, f"High at {bid:.2f}")
        return None

    def _second(self, view: View) -> Order | None:
        notes, hand = view.memory.__dict__, view.hand
        cycle = notes["cycle"]
        side = cycle["side"]
        if "got" not in cycle:
            sold = cycle["shares"] - hand.shares[side]
            if sold < 0.01:  # the first sale did not happen
                notes["cycle"] = None
                return None
            cycle["got"] = (hand.money - cycle["money"]) / sold  # per share, after the fee
            notes["sales"] += 1
        rest = hand.shares[other(side)] - hand.shares[side]
        if rest < 0.01:
            notes["cycle"] = None
            return self._first(view)
        bid = view.bid(other(side))
        if bid is None:
            return None
        lowest = price_for(1 + self.gain - cycle["got"])
        if bid >= lowest - 1e-9:
            limit = round(max(lowest, bid - 0.01), 3)
            return view.sell(other(side), limit, rest, "Completes the pair")
        if self.give_up and cycle["got"] >= self.give_up - rules.fee(self.give_up) - 1e-9:
            return view.sell(other(side), 0.01, rest, "Given up")
        return None
