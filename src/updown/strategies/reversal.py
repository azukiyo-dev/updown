"""Buy the side that is behind when a large lead starts to shrink."""

from updown import rules
from updown.engine import Order, View
from updown.strategies.base import Setting, Strategy
from updown.strategies.tools import one_cent_more, shares_setting, sized


class Reversal(Strategy):
    id = "reversal"
    name = "Reversal"
    group = "Last minute"
    about = (
        "When a large lead starts to shrink in the middle of a market, buys the cheap side that"
        " is behind. Most tries lose, and the ones that win pay several times the price."
    )
    settings = (
        Setting("begin", "Start", 280, 1, 890, 1, "s left"),
        Setting("stop", "Stop", 120, 1, 890, 1, "s left"),
        Setting("z_low", "Smallest lead", 2.5, 0, 8, 0.1, "usual moves"),
        Setting("z_high", "Largest lead", 4, 0.1, 8, 0.1, "usual moves"),
        Setting("window", "Shrinking over", 10, 1, 90, 1, "s"),
        Setting("shrink", "Lead lost over that time", 0.10, 0.01, 1, 0.01, "of the lead"),
        Setting("lowest", "Price above", 0.005, 0, 0.99, 0.005, "$"),
        Setting("highest", "Price under", 0.40, 0.01, 0.999, 0.005, "$"),
        shares_setting(600),
    )
    presets = {"5 minutes": {}, "15 minutes": {"begin": 840, "stop": 360}}

    def decide(self, view: View) -> Order | None:
        if not self.stop <= view.left <= self.begin + self.window + 1 or view.hand.entries:
            return None
        notes = view.memory.__dict__
        fair = view.fair(0)
        if notes.get("done") or fair is None or view.market.strike is None:
            return None
        lead = fair.average - view.market.strike
        second = int(view.left)
        leads = notes.setdefault("leads", {})
        leads[second] = abs(lead)
        if view.left > self.begin or not self.z_low <= abs(fair.z) < self.z_high:
            return None
        before = leads.get(second + int(self.window))
        if not before or (before - abs(lead)) / before < self.shrink:
            return None
        side = "down" if lead > 0 else "up"
        ask = view.ask(side)
        if ask is None or not self.lowest < ask < self.highest:
            return None
        shares = round(sized(view, self.shares), 2)
        if shares * ask < rules.SMALLEST_ORDER:
            return None
        notes["done"] = True
        why = f"The lead shrinks, the other side is sold {ask:.2f}"
        return view.buy_shares(side, one_cent_more(ask), shares, why)
