"""Several orders in the last seconds, bigger and bigger."""

from updown.engine import Order, View
from updown.strategies.base import Setting, Strategy, section, stake
from updown.strategies.tools import DOLLARS, one_cent_more, yes_no

SHOTS = {16: 0.75, 12: 1.0, 11: 1.1, 10: 1.2, 9: 1.35, 8: 1.5, 7: 1.6, 6: 1.65, 5: 1.7, 4: 1.75}
# The lead in dollars that each shot asks for when the lead is fixed.
FIXED = {16: 9.0, 10: 6.0, 9: 5.5, 8: 5.0, 7: 4.5, 6: 4.2, 5: 4.0, 4: 3.8}
FIRST_SHOTS = 13  # shots from this many seconds are the first ones
CHEAP = 0.50  # dollars
# The early order: how often a lead of this many usual moves wins, by length of market.
BINS = (0.5, 0.8, 1.1, 1.5, 2.0, 2.7, 3.5, 5.0)
RATES = {5: (0.75, 0.85, 0.86, 0.90, 0.90), 15: (0.818, 0.768, 0.818)}


class LateShots(Strategy):
    id = "late-shots"
    name = "Late shots"
    group = "Last minute"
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
        *section(
            "Filters",
            Setting("gap", "Sell only this far under what was paid", 0.10, 0, 0.9, 0.01, "$"),
            Setting("count_until", "Count changes of lead until", 15, 3, 890, 1, "s left"),
            yes_no(
                "count_book", "Count changes of the favorite", 0, "0 counts the price of the coin."
            ),
            yes_no("fixed_lead", "Ask for a lead in dollars", 0, "9 $ down to 3.80 $. " + DOLLARS),
            Setting("smooth", "Average the lead over", 1, 1, 10, 1, "s"),
        ),
        *section(
            "Size of the shots",
            Setting("lead_boost", "Largest boost for a big lead", 1, 1, 5, 0.1, "x"),
            Setting("tilt", "Grow the later shots by", 0, 0, 3, 0.1),
            Setting("cheap_size", "Size under 50 cents", 1, 0.1, 3, 0.1, "x"),
            Setting("first_size", "Size under 13 s if nothing before", 1, 0.1, 5, 0.1, "x"),
            Setting("after_size", "Size under 13 s after an early shot", 1, 0.1, 5, 0.1, "x"),
            Setting(
                "recent_boost",
                "Size after a late change of lead",
                1,
                0.1,
                5,
                0.1,
                "x",
                "When the lead last changed with under 60 seconds left.",
            ),
            Setting(
                "calm_size",
                "Bigger when calm, around",
                0,
                0,
                100,
                0.01,
                "$ per second",
                "The size follows this noise divided by the one of now, from 0.3 to 2. 0 for no. "
                + DOLLARS,
            ),
            Setting("largest", "Largest shot", 10, 0.5, 10, 0.1, "x the money per order"),
            Setting("split", "Cut each shot in", 1, 1, 5, 1, "orders, 1 s apart"),
            Setting(
                "budget", "Money in the market", 0, 0, 100, 0.5, "% of capital", "0 for no limit."
            ),
        ),
        *section(
            "Early order",
            Setting(
                "early",
                "One early order",
                0,
                0,
                5,
                0.1,
                "x the money per order",
                "One order about 3 minutes before the end, when past results say it is cheap.",
            ),
            Setting("early_begin", "Early order from", 195, 20, 890, 5, "s left"),
            Setting("early_end", "Early order until", 150, 20, 890, 5, "s left"),
            Setting("early_edge", "Edge of the early order", 0.05, 0, 0.5, 0.01, "$ per share"),
        ),
    )
    presets = {
        "Original": {},
        "Everything": {
            "highest": 0.99, "count_book": 1, "smooth": 3, "lead_boost": 2.5, "tilt": 1.2,
            "cheap_size": 0.5, "first_size": 2, "after_size": 0.7, "recent_boost": 2.5,
            "calm_size": 3.08, "largest": 2, "split": 3, "budget": 37.5, "early": 1,
        },
        "15 minutes": {
            "highest": 0.99, "count_until": 60, "count_book": 1, "fixed_lead": 1,
            "lead_boost": 1.5, "tilt": 1.2, "largest": 1.5, "split": 2, "budget": 37.5,
            "leave": 0, "early": 1, "early_begin": 585, "early_end": 450,
        },
    }  # fmt: skip

    def decide(self, view: View) -> Order | list[Order] | None:
        notes = view.memory.__dict__
        if not notes:
            notes.update(sign=None, changes=0, second=None, shots=set(), changed_at=None)
            notes.update(leads={}, side=None, early=False, early_done=False, queue=[])
        price = view.price
        if price is None or view.market.strike is None:
            return None
        if view.left >= self.count_until and int(view.now) != notes["second"]:
            self._count(view, notes, price)
        if self.early and not notes["early_done"] and view.left <= self.early_begin:
            return self._early(view, notes)
        if view.left > 16.5 + self.smooth:
            return None
        if self.smooth > 1 and (fair := view.fair()):
            notes["leads"][int(view.left)] = fair.average - view.market.strike
        if view.left > 16.5:
            return None
        side = notes["side"]
        if side and view.hand.shares[side] and self.leave:
            average = view.hand.average(side)
            bid, ask = view.bid(side), view.ask(side)
            if bid and ask and ask < min(self.leave, average - self.gap):
                notes["queue"].clear()
                return view.sell_all(side, "The price fell")
        if view.hand.sales or notes["changes"] > self.changes:
            return None
        if notes["queue"] and view.now >= notes["queue"][0][0]:
            _, side, percent, why = notes["queue"].pop(0)
            ask = view.ask(side)
            return view.buy(side, one_cent_more(ask), percent, why) if ask else None
        return self._shot(view, notes)

    def _count(self, view: View, notes: dict, price: float) -> None:
        notes["second"] = int(view.now)
        if self.count_book:
            ask = view.ask("up")
            if ask is None:
                return
            sign = ask > 0.5
        else:
            sign = price >= view.market.strike
        if notes["sign"] is not None and sign != notes["sign"]:
            notes["changes"] += 1
            notes["changed_at"] = view.left
        notes["sign"] = sign

    def _early(self, view: View, notes: dict) -> Order | None:
        if view.left < self.early_end:
            notes["early_done"] = True
            return None
        fair = view.fair()
        if fair is None:
            return None
        notes["early_done"] = True
        rates = RATES[view.market.minutes]
        place = sum(abs(fair.z) >= edge for edge in BINS)
        if not 1 <= place <= len(rates):
            return None
        side = "up" if fair.z > 0 else "down"
        ask = view.ask(side)
        if ask is None or not 0.05 < ask <= 0.95 or rates[place - 1] - ask < self.early_edge:
            return None
        why = f"Early order, sold {ask:.2f}"
        return view.buy(side, one_cent_more(ask), self.stake * self.early, why)

    def _shot(self, view: View, notes: dict) -> Order | None:
        shot = round(view.left)
        if shot not in SHOTS or shot in notes["shots"] or (self.fixed_lead and shot not in FIXED):
            return None
        fair = view.fair()
        if fair is None:
            return None
        lead, z = fair.average - view.market.strike, fair.z
        if self.smooth > 1:
            past = [notes["leads"].get(shot + back) for back in range(int(self.smooth))]
            if None in past:
                return None
            mean = sum(past) / len(past)
            z = mean / fair.spread if fair.spread else z
            lead = mean
        if self.fixed_lead:
            ratio = abs(lead) / FIXED[shot]
            if ratio < 1:
                return None
        else:
            if not self.z_low <= abs(z) <= self.z_high:
                return None
            ratio = abs(z) / max(self.z_low, 0.1)
        side = "up" if z > 0 else "down"
        ask = view.ask(side)
        other = notes["side"] and notes["side"] != side and view.hand.shares[notes["side"]]
        if other or ask is None or not self.lowest < ask <= self.highest:
            return None
        percent = self.stake * self._size(view, notes, shot, ratio, ask)
        if self.budget:
            room = self.budget - view.hand.spent / view.capital * 100
            if room * view.capital <= 100:
                return None
            percent = min(percent, room)
        notes["shots"].add(shot)
        notes["side"] = side
        notes["early"] |= shot >= FIRST_SHOTS
        why = f"{shot} seconds left, sold {ask:.2f}"
        parts = max(1, min(int(self.split), shot - 1))
        for later in range(1, parts):
            notes["queue"].append((view.now + later, side, percent / parts, why))
        return view.buy(side, round(min(ask + 0.01, 0.99), 2), percent / parts, why)

    def _size(self, view: View, notes: dict, shot: int, ratio: float, ask: float) -> float:
        """How big this shot is, compared with the money per order."""
        size = SHOTS[shot] * min(self.lead_boost, ratio / 1.5 + 0.5 if self.lead_boost > 1 else 1)
        size = min(size * (1 + self.tilt * (15 - shot) / 15), self.largest)
        if notes["changed_at"] is not None and notes["changed_at"] < 60:
            size *= self.recent_boost
        if shot < FIRST_SHOTS:
            size *= self.after_size if notes["early"] else self.first_size
        if self.calm_size and (noise := view.prices.noise(view.now, 300)):
            size *= min(max(self.calm_size / noise, 0.3), 2)
        if ask < CHEAP:
            size *= self.cheap_size
        return size
