"""Buy the near sure side, unless somebody is collecting the other one."""

from updown import rules
from updown.engine import Order, View
from updown.rules import other
from updown.strategies.base import Setting, Strategy, section
from updown.strategies.tools import TAILS, Trail, one_cent_more, up_chance, yes_no

MOMENTS = (2, 3, 5, 10, 20)  # seconds, to look at a price at several distances
PROBE = 1.10  # dollars of a small first order


def number(key, label, value, low, high, step, unit="", help=""):
    return Setting(key, label, value, low, high, step, unit, help)


class CarefulBuyer(Strategy):
    id = "careful-buyer"
    name = "Careful buyer"
    group = "Last minute"
    about = (
        "Buys the side the model is nearly sure of, but only while nobody is pushing up the price"
        " of the other side. A rising loser often means somebody knows better."
    )
    settings = (
        number("sure", "Chance needed", 0.98, 0, 0.999, 0.001),
        number("sure_under", "Skip a chance from", 0, 0, 1, 0.001, "", "0 never skips."),
        number("lowest", "Lowest price", 0.20, 0.001, 0.999, 0.005, "$"),
        number("highest", "Price under", 0.80, 0.001, 1, 0.005, "$"),
        number("begin", "Start", 75, 1, 890, 1, "s left"),
        number("stop", "Stop", 4, 1, 890, 1, "s left"),
        number("orders", "Orders per market", 16, 1, 100, 1),
        number("pause", "Pause between orders", 1, 0.2, 60, 0.2, "s"),
        number(
            "coef",
            "Size by price",
            70,
            0,
            500,
            5,
            "",
            "Shares are this times (1 - price) / price. 0 uses the fixed size.",
        ),
        number("fixed", "Fixed size", 60, 1, 2000, 1, "shares per 1000 $"),
        number("most", "Largest order", 40, 1, 2000, 1, "shares per 1000 $"),
        yes_no("tails", "Count on surprises", 1, TAILS),
        *section(
            "The other side",
            number(
                "gate",
                "The other side must not have risen over",
                5,
                0,
                30,
                1,
                "s",
                "0 turns it off.",
            ),
            number("gate_rise", "Rise allowed", 0, 0, 0.2, 0.001, "$"),
            number(
                "moments",
                "Look at several moments",
                0,
                0,
                2,
                1,
                "",
                "0 uses the time above. 1 looks 2, 3, 5, 10 and 20 s back. 2 looks 3 and 10 s.",
            ),
            yes_no("invert", "Buy only when the other side rose"),
            number("drop", "The other side must have fallen by", 0, 0, 0.5, 0.01, "$", "0 for no."),
            number("drop_over", "Fallen over", 5, 1, 30, 1, "s"),
        ),
        *section(
            "Price and chance",
            number("still", "Our price unchanged for", 0, 0, 30, 1, "s", "0 for no."),
            number("still_move", "Move still called unchanged", 0, 0, 0.1, 0.001, "$"),
            number("gap", "Chance above price by", 0, 0, 0.9, 0.01, "", "0 for any."),
            number("gain", "Smallest expected gain", 0, 0, 5, 0.05, "of the money", "0 for any."),
            number("other_bid", "The other side still sells for", 0, 0, 0.99, 0.01, "$"),
            number("loser_edge", "Edge seen by selling the loser", 0, 0, 0.5, 0.01, "$"),
            number("known", "Part of the average known", 0, 0, 1, 0.01),
            number("swing", "Largest move of the chance", 0, 0, 1, 0.01, "", "0 for any."),
            number("swing_low", "Smallest move of the chance", 0, 0, 1, 0.01, "", "0 for any."),
            number("swing_over", "Measured over", 10, 1, 25, 1, "s"),
            number("swing_cut", "Divide the size after a move by", 1, 1, 10, 0.5),
            number("age_low", "Price unchanged at least", 0, 0, 25, 0.5, "s"),
            number("age_high", "Price unchanged under", 0, 0, 25, 0.5, "s", "0 for any."),
            yes_no("dog", "Buy the side the model does not believe"),
        ),
        *section(
            "Size of the orders",
            number(
                "still_floor",
                "Size while our price keeps moving",
                1,
                0,
                1,
                0.05,
                "of the size",
                "The size grows back the longer our price stood still. 1 keeps one size.",
            ),
            number("known_boost", "Size once the average is known", 1, 0.1, 10, 0.5, "x"),
            number("known_from", "Known from", 0.75, 0, 1, 0.01, "of the average"),
            yes_no("known_invert", "Boost before that instead"),
            number("probe", "Small first orders", 0, 0, 20, 1, "", "They cost about 1 dollar."),
            yes_no("probe_invert", "Small orders after those instead"),
            number("quiet_boost", "Size when nothing moves", 1, 0.1, 10, 0.5, "x"),
            number("quiet_move", "Price move still called quiet", 0, 0, 0.1, 0.001, "$"),
            number("quiet_for", "Other side unchanged for", 3, 0, 25, 0.5, "s"),
            yes_no("quiet_invert", "Boost when something moves instead"),
            number("small_gap", "A small gap is under", 0, 0, 0.9, 0.01, "", "0 for none."),
            number("small_cut", "Divide the size by, for a small gap", 4, 1, 20, 0.5),
        ),
    )
    presets = {
        "Full rule": {},
        "No gate": {"gate": 0},
        "Gate upside down": {"invert": 1},
        "Loser falls": {"gate": 0, "drop": 0.05},
        "Several moments": {"moments": 1},
        "Our price still": {"still": 5},
        "Big disagreement": {"gap": 0.35, "known": 0.30},
        "Underdog": {"dog": 1, "sure": 0, "lowest": 0.01, "highest": 0.30, "known": 0.40},
        "Smaller while moving": {"still_floor": 0.2},
        "Bigger once known": {"known_boost": 5},
        "Probe first": {"probe": 2},
        "Bigger when quiet": {"probe": 2, "quiet_boost": 4},
        "Strict": {"sure": 0.98, "sure_under": 0.999, "lowest": 0.50, "highest": 0.90,
                   "age_low": 3, "begin": 160, "stop": 44, "orders": 1},
        "Before the average": {"begin": 140, "stop": 100, "lowest": 0.50},
        "15 minutes": {"begin": 45, "stop": 3},
    }  # fmt: skip

    def decide(self, view: View) -> Order | None:
        if not self.stop <= view.left <= self.begin + 30:
            return None
        notes = view.memory.__dict__
        if not notes:
            notes.update(count=0, last=None, first=None, chances=Trail(30))
            notes["bids"] = {"up": Trail(30), "down": Trail(30)}
            notes["asks"] = {"up": Trail(30), "down": Trail(30)}
        for side in ("up", "down"):
            notes["bids"][side].add(view.now, view.bid(side))
            notes["asks"][side].add(view.now, view.ask(side))
        swings = self.swing or self.swing_low or self.swing_cut > 1
        if view.left > self.begin and not swings:
            return None
        fair = view.fair(0)
        if fair is None:
            return None
        up = up_chance(fair, self.tails)
        notes["chances"].add(view.now, up)
        if view.left > self.begin or notes["count"] >= self.orders:
            return None
        if notes["last"] is not None and view.now - notes["last"] < self.pause:
            return None
        side = "up" if up >= 0.5 else "down"
        if self.dog:
            side = other(side)
        chance = up if side == "up" else 1 - up
        if chance < self.sure or (self.sure_under and chance >= self.sure_under):
            return None
        known = fair.known / 60
        ask = view.ask(side)
        if known < self.known or ask is None or not self.lowest <= ask < self.highest:
            return None
        if not self._quiet_loser(view, notes, side) or not self._worth(view, side, chance, ask):
            return None
        move = notes["chances"].change(view.now, self.swing_over) if swings else 0.0
        if (self.swing or self.swing_low) and move is None:
            return None
        move = abs(move or 0.0)
        if (self.swing and move > self.swing) or move < self.swing_low:
            return None
        cut = self.swing_cut if move > 0.10 else 1.0
        shares = self._size(view, notes, side, chance, ask, known, cut)
        if shares * ask < rules.SMALLEST_ORDER:
            return None
        if notes["first"] is None:
            notes["first"] = ask
        notes["count"] += 1
        notes["last"] = view.now
        why = f"Sure at {chance:.3f}, sold {ask:.2f}"
        return view.buy_shares(side, one_cent_more(ask), round(shares, 2), why)

    def _quiet_loser(self, view: View, notes: dict, side: str) -> bool:
        """Nobody is collecting the other side."""
        loser = notes["bids"][other(side)]
        if self.drop:
            change = loser.change(view.now, self.drop_over)
            if change is None or change > -self.drop:
                return False
        if self.moments:
            windows = MOMENTS if self.moments == 1 else (3, 10)
        else:
            windows = (self.gate,) if self.gate else ()
        for seconds in windows:
            change = loser.change(view.now, seconds)
            if change is None or (change > self.gate_rise + 1e-9) != bool(self.invert):
                return False
        return True

    def _worth(self, view: View, side: str, chance: float, ask: float) -> bool:
        """The filters on the price itself."""
        notes = view.memory
        if self.still:
            change = notes.bids[side].change(view.now, self.still)
            if change is None or abs(change) > self.still_move + 1e-9:
                return False
        age = notes.asks[side].still(view.now)
        if age < self.age_low or (self.age_high and age >= self.age_high):
            return False
        if self.gap and chance - ask < self.gap:
            return False
        if self.gain and (chance - ask - rules.fee(ask)) / max(ask, 0.02) < self.gain:
            return False
        loser = view.bid(other(side))
        if self.other_bid and (loser is None or loser < self.other_bid):
            return False
        if self.loser_edge:
            return loser is not None and loser - (1 - chance) >= self.loser_edge
        return True

    def _size(self, view, notes, side, chance, ask, known, cut) -> float:
        unit = view.capital / 1000
        probing = self.probe and (notes["count"] < self.probe) != bool(self.probe_invert)
        shares = self.coef * (1 - ask) / max(ask, 0.02) if self.coef else self.fixed
        if self.still_floor < 1:
            changes = [notes["bids"][side].change(view.now, s) for s in MOMENTS]
            still = sum(c is not None and abs(c) < 1e-9 for c in changes) / len(MOMENTS)
            shares *= self.still_floor + (1 - self.still_floor) * still
        if self.known_boost != 1 and (known >= self.known_from) != bool(self.known_invert):
            shares *= self.known_boost
        if probing:
            shares = min(PROBE / max(ask, 0.02) / unit, self.most)
        if self.quiet_boost != 1:
            first = notes["first"]
            same = first is None or abs(ask - first) <= self.quiet_move + 1e-9
            waited = not self.quiet_for or notes["bids"][other(side)].still(view.now) >= (
                self.quiet_for
            )
            if (same and waited) != bool(self.quiet_invert):
                shares *= self.quiet_boost
        shares = max(1.0, min(shares, self.most))
        first_orders = self.probe and notes["count"] < self.probe
        if not first_orders:
            if self.small_gap and chance - ask < self.small_gap:
                shares /= self.small_cut
            shares /= cut
        return max(1.0, shares) * unit
