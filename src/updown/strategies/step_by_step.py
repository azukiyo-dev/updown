"""Buy a little every second while a side is cheap, and give up if it turns unlikely."""

from updown import rules
from updown.engine import Order, View
from updown.strategies.base import Setting, Strategy, section
from updown.strategies.tools import (
    DOLLARS,
    TAILS,
    one_cent_more,
    shares_setting,
    sized,
    up_chance,
    yes_no,
)

# Last shots: seconds left -> (smallest lead in dollars, size compared with the first one).
LATE = {12: (8, 1.0), 10: (6, 1.2), 9: (5.5, 1.35), 8: (5, 1.5), 7: (4.5, 1.6)}


class StepByStep(Strategy):
    id = "step-by-step"
    name = "Step by step"
    group = "Last minute"
    about = (
        "Buys a little every second while a side is cheaper than its fair price, more when its"
        " price just fell. It sells everything when the side it holds becomes unlikely."
    )
    settings = (
        Setting("begin", "Start", 280, 1, 890, 1, "s left"),
        Setting("stop", "Stop adding", 20, 1, 890, 1, "s left"),
        Setting("edge_early", "Edge needed at the start", 0.07, 0, 0.5, 0.01, "$ per share"),
        Setting("edge_late", "Edge needed at the end", 0.19, 0, 0.5, 0.01, "$ per share"),
        shares_setting(25),
        *section(
            "Size of the orders",
            Setting("grow", "Orders grow at the start by", 4, 0, 20, 0.5, "x", "0 keeps one size."),
            Setting("boost", "Largest boost after a fall", 3.5, 1, 10, 0.1, "x"),
            Setting("fall", "A fall that doubles the order", 0.05, 0.01, 1, 0.01, "$ in 10 s"),
            Setting("conviction", "Grow with the edge", 0, 0, 5, 0.1, "x"),
        ),
        Setting("lowest", "Price above", 0.30, 0, 0.99, 0.01, "$"),
        Setting("highest", "Highest price", 0.97, 0.01, 0.999, 0.01, "$"),
        Setting("orders", "Orders per side", 8, 1, 50, 1),
        Setting("pause", "Pause between orders", 1, 1, 60, 1, "s"),
        Setting("budget", "Money in the market", 25, 1, 100, 1, "% of capital"),
        Setting("largest", "Largest order", 150, 1, 2000, 1, "shares per 1000 $"),
        Setting(
            "sell_early",
            "Sell under this chance, early",
            0.05,
            0,
            0.5,
            0.01,
            "",
            "0 and 0 never sell.",
        ),
        Setting("sell_late", "Sell under this chance, late", 0.18, 0, 0.5, 0.01),
        *section(
            "Last shots",
            Setting(
                "shot",
                "Shares of the last shots",
                100,
                0,
                2000,
                1,
                "per 1000 $",
                "Extra orders 12 to 7 seconds before the end. 0 for none.",
            ),
            Setting(
                "shot_lead",
                "Lead needed by the last shots",
                1,
                0.1,
                10,
                0.1,
                "x",
                "8 dollars at 12 seconds down to 4.50 at 7 seconds, times this. " + DOLLARS,
            ),
            Setting(
                "shot_highest", "Highest price of the last shots", 0.99, 0.01, 0.999, 0.001, "$"
            ),
        ),
        yes_no("tails", "Count on surprises", 1, TAILS),
    )
    presets = {"Original": {}}

    def decide(self, view: View) -> list[Order] | None:
        if view.left > self.begin or view.left < 3:
            return None
        second = round(view.left)
        notes = view.memory.__dict__
        if not notes:
            notes.update(asks={}, count={"up": 0, "down": 0}, last={"up": None, "down": None})
            notes.update(second=None, up=None, gone=False, shots=set())
        if notes["gone"]:
            return self._sell(view)
        fair = view.fair(0)
        if fair is None or view.market.strike is None:
            return None
        up = up_chance(fair, self.tails)
        if second != notes["second"]:
            before, notes["second"], notes["up"] = notes["up"], second, up
            notes["asks"][second] = (view.ask("up"), view.ask("down"))
            if view.left >= self.stop and before is not None and self._hopeless(view, before, up):
                notes["gone"] = True
                return self._sell(view)
        orders = []
        if view.left >= self.stop:
            orders += self._add(view, notes, up, second)
        orders += self._shot(view, notes, fair, second)
        return orders or None

    def _hopeless(self, view: View, before: float, up: float) -> bool:
        """A side we hold was unlikely two seconds in a row."""
        part = (view.left - self.stop) / max(self.begin - self.stop, 1)
        floor = self.sell_late + (self.sell_early - self.sell_late) * part
        held = view.hand.shares
        return (held["up"] > 0 and up < floor and before < floor) or (
            held["down"] > 0 and up > 1 - floor and before > 1 - floor
        )

    def _sell(self, view: View) -> list[Order] | None:
        held = [s for s, shares in view.hand.shares.items() if shares]
        return [view.sell_all(s, "It became unlikely") for s in held] or None

    def _add(self, view: View, notes: dict, up: float, second: int) -> list[Order]:
        early = min(1.0, max(0.0, (view.left - self.stop) / max(self.begin - self.stop, 1)))
        needed = self.edge_late + (self.edge_early - self.edge_late) * early
        room = self.budget / 100 * view.capital - sum(view.hand.paid.values())
        orders = []
        for index, side in enumerate(("up", "down")):
            last = notes["last"][side]
            if notes["count"][side] >= self.orders:
                continue
            if last is not None and last - second < self.pause:
                continue
            ask = view.ask(side)
            if ask is None or not self.lowest < ask <= self.highest:
                continue
            edge = (up if side == "up" else 1 - up) - ask
            if edge < needed:
                continue
            boost = 1.0
            past = notes["asks"].get(second + 10, (None, None))[index]
            if past is not None and past > ask:
                boost = min(self.boost, 1 + (past - ask) / self.fall)
            sure = 1 + self.conviction * max(0.0, edge - needed) / max(needed, 0.01)
            shares = self.shares * (1 + self.grow * early) * boost * sure
            shares = min(sized(view, min(shares, self.largest)), room / ask)
            if shares < 1 or shares * ask < rules.SMALLEST_ORDER:
                continue
            room -= shares * ask
            notes["count"][side] += 1
            notes["last"][side] = second
            why = f"{second} s left, edge {edge:.2f}"
            orders.append(view.buy_shares(side, one_cent_more(ask), round(shares, 2), why))
        return orders

    def _shot(self, view: View, notes: dict, fair, second: int) -> list[Order]:
        if not self.shot or second not in LATE or second in notes["shots"]:
            return []
        notes["shots"].add(second)
        lead = fair.average - view.market.strike
        needed, weight = LATE[second]
        needed *= self.shot_lead
        if abs(lead) < needed:
            return []
        side = "up" if lead > 0 else "down"
        ask = view.ask(side)
        if ask is None or not self.lowest < ask <= self.shot_highest:
            return []
        shares = self.shot * weight * min(1.5, abs(lead) / needed / 1.5 + 0.5)
        shares = min(shares * (1 + 1.2 * (15 - second) / 15), self.largest)
        shares = round(sized(view, shares), 2)
        if shares * ask < rules.SMALLEST_ORDER:
            return []
        why = f"Last shot at {second} s"
        return [view.buy_shares(side, one_cent_more(ask), shares, why)]
