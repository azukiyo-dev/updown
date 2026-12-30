"""Buy when the book sells a side for less than its fair price."""

from updown import rules
from updown.engine import Order, View
from updown.fair import soften
from updown.strategies.base import Setting, Strategy, stake

WIDEST = 0.20  # largest gap between the buyers and the sellers
THINNEST = 20  # fewest shares at the best price


def highest_price(ask: float, value: float, edge: float) -> float:
    """The most we can pay and still keep the edge, by steps of one cent."""
    best, price = round(ask, 2), round(ask + 0.01, 2)
    while price <= 0.99 and value - price - rules.fee(price) >= edge:
        best, price = price, round(price + 0.01, 2)
    return min(best, 0.99)


class FairPrice(Strategy):
    id = "fair-price"
    name = "Fair price"
    about = (
        "In the last minute, part of the final average is already known. It computes the real"
        " chance of the favorite and buys when the book sells it for less."
    )
    settings = (
        Setting("begin", "Start buying", 62, 3, 280, 1, "s left"),
        Setting("stop", "Stop buying", 10, 1, 270, 1, "s left"),
        Setting(
            "caution", "Caution", 1.8, 0.5, 4, 0.05, "", "Above 1, the model trusts itself less."
        ),
        Setting("edge", "Edge of the first order", 0.10, 0.0, 0.5, 0.005, "$ per share"),
        Setting("edge_more", "Edge of the next orders", 0.07, 0.0, 0.5, 0.005, "$ per share"),
        Setting(
            "edge_share",
            "Edge on expensive favorites",
            0.40,
            0.0,
            1.0,
            0.05,
            "of the possible gain",
            "A side at 95 cents can only win 5, so it asks for a part of that. 0 for no.",
        ),
        Setting("orders", "Orders per market", 10, 1, 50, 1),
        Setting("pause", "Pause between orders", 1, 0.2, 30, 0.2, "s"),
        Setting("lowest", "Lowest price", 0.45, 0.01, 0.99, 0.01, "$"),
        Setting("highest", "Highest price", 0.97, 0.01, 0.99, 0.01, "$"),
        Setting("distance", "Distance to the price to beat", 0.4, 0, 20, 0.1, "bp"),
        Setting(
            "leave", "Sell when the chance falls under", 0.30, 0, 0.5, 0.01, "", "0 never sells."
        ),
        stake(1.5),
    )
    presets = {
        "Many small orders": {},
        "Five orders": {
            "begin": 62, "stop": 15, "caution": 2.05, "edge": 0.09, "edge_more": 0.05,
            "orders": 5, "distance": 0.5, "leave": 0.20, "stake": 3,
        },
        "15 minutes": {
            "begin": 50, "stop": 3, "caution": 1.6, "edge": 0.09, "edge_more": 0.09,
            "edge_share": 0, "orders": 5, "pause": 3, "lowest": 0.55, "distance": 0,
            "leave": 0, "stake": 0.75,
        },
        "One order": {
            "begin": 40, "stop": 2, "caution": 1, "edge": 0.05, "edge_share": 0, "orders": 1,
            "lowest": 0.50, "highest": 0.90, "distance": 0, "leave": 0.5, "stake": 5,
        },
    }  # fmt: skip

    def decide(self, view: View) -> Order | None:
        held = view.hand.side
        buying = self.stop <= view.left <= self.begin and not view.hand.sales
        if not held and not buying:
            return None
        fair = view.fair()
        if fair is None:
            return None
        up = soften(fair.up, self.caution)
        if held and view.left >= 3:
            chance = up if held == "up" else 1 - up
            if chance < self.leave and view.bid(held):
                return view.sell_all(held, "The chance fell")
        if not buying:
            return None
        middle = view.book.middle()
        if middle is None or abs(fair.distance) < self.distance:
            return None
        side = "up" if middle >= 0.5 else "down"
        if held and held != side:
            return None
        count = view.hand.entries
        if count >= self.orders or view.now - view.hand.last_buy < self.pause:
            return None
        ask, size = view.book.asks(side)[0]
        if not self.lowest <= ask <= self.highest or size < THINNEST:
            return None
        if ask - view.bid(side) > WIDEST:
            return None
        edge = self.edge_more if count else self.edge
        if self.edge_share:
            edge = min(edge, max(0.03, self.edge_share * (1 - ask)))
        value = up if side == "up" else 1 - up
        if value - ask - rules.fee(ask) < edge:
            return None
        why = f"Worth {value:.2f}, sold {ask:.2f}"
        return view.buy(side, highest_price(ask, value, edge), self.stake, why)
