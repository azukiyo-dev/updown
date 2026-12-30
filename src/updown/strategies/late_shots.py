"""Several orders in the last seconds, bigger and bigger."""

from updown.engine import Order, View
from updown.strategies.base import Setting, Strategy, stake

SHOTS = {16: 0.75, 12: 1.0, 11: 1.1, 10: 1.2, 9: 1.35, 8: 1.5, 7: 1.6, 6: 1.65, 5: 1.7, 4: 1.75}


class LateShots(Strategy):
    id = "late-shots"
    name = "Late shots"
    about = (
        "Fires up to ten orders between 16 and 4 seconds before the end on the side that is"
        " ahead, but only in calm markets where the lead rarely changed."
    )
    settings = (
        Setting("z_low", "Smallest lead", 0.5, 0, 8, 0.1, "usual moves"),
        Setting("z_high", "Largest lead", 5, 0.5, 8, 0.1, "usual moves"),
        Setting("changes", "Changes of lead allowed", 3, 0, 50, 1),
        Setting("lowest", "Lowest price", 0.30, 0.01, 0.99, 0.01, "$"),
        Setting("highest", "Highest price", 0.98, 0.02, 0.99, 0.01, "$"),
        Setting("leave", "Sell if the price falls to", 0.20, 0, 0.9, 0.01, "$", "0 never sells."),
        stake(3),
    )
    presets = {"Original": {}}

    def decide(self, view: View) -> Order | None:
        notes = view.memory.__dict__
        if not notes:
            notes.update(sign=None, changes=0, second=None, shots=set())
        price = view.price
        if price is None or view.market.strike is None:
            return None
        sign = price >= view.market.strike
        if view.left >= 15 and int(view.now) != notes["second"]:
            notes["second"] = int(view.now)
            if notes["sign"] is not None and sign != notes["sign"]:
                notes["changes"] += 1
            notes["sign"] = sign
        if view.left > 16.5:
            return None
        held = view.hand.side
        if held and self.leave:
            average = view.hand.paid[held] / view.hand.shares[held]
            bid, ask = view.bid(held), view.ask(held)
            if bid and ask and ask < min(self.leave, average - 0.10):
                return view.sell_all(held, "The price fell")
        if view.hand.sales or notes["changes"] > self.changes:
            return None
        shot = round(view.left)
        if shot not in SHOTS or shot in notes["shots"]:
            return None
        fair = view.fair()
        if fair is None or not self.z_low <= abs(fair.z) <= self.z_high:
            return None
        side = "up" if fair.z > 0 else "down"
        ask = view.ask(side)
        if (held and held != side) or ask is None or not self.lowest < ask <= self.highest:
            return None
        notes["shots"].add(shot)
        why = f"{shot} seconds left, sold {ask:.2f}"
        return view.buy(side, round(min(ask + 0.01, 0.99), 2), self.stake * SHOTS[shot], why)
