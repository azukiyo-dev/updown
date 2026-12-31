"""A few small shots at fixed seconds before the end."""

from updown import rules
from updown.engine import Order, View
from updown.fair import fat_chance
from updown.rules import other
from updown.strategies.base import Setting, Strategy, section
from updown.strategies.tools import (
    CALM,
    DOLLARS,
    WILD,
    Trail,
    UsualNoise,
    one_cent_more,
    shares_setting,
    sized,
    yes_no,
)

# Shots every 4 seconds, well before the end. Several presets start from here.
EARLY = {"first": 58, "last": 42, "every": 4, "known": 1, "shares": 20}
BY_PRICE = {"price_low": 0.5, "price_high": 2, "first_low": 0.5, "first_high": 2}
PACKED = {"first": 58, "last": 26, "every": 4, "known": 8} | BY_PRICE


class Countdown(Strategy):
    id = "countdown"
    name = "Countdown"
    group = "Last minute"
    about = (
        "Fires a small order at fixed seconds before the end, on the side the final average"
        " should give. By then most of that average is already known."
    )
    settings = (
        Setting("first", "First shot", 10, 1, 280, 1, "s left"),
        Setting("last", "Last shot", 4, 1, 280, 1, "s left"),
        Setting("every", "Time between shots", 2, 1, 60, 1, "s"),
        Setting("turn", "Change the pace at", 0, 0, 280, 1, "s left", "0 keeps one pace."),
        Setting("then_every", "Time between shots after that", 8, 1, 60, 1, "s"),
        yes_no("once", "Only one shot"),
        Setting("known", "Known prices needed", 25, 0, 59, 1, "of 60"),
        Setting("lowest", "Price above", 0.30, 0, 0.99, 0.005, "$"),
        Setting("highest", "Highest price", 0.995, 0.01, 0.999, 0.001, "$"),
        shares_setting(100, "Shares per shot"),
        *section(
            "Size of the shots",
            Setting(
                "price_low",
                "Smallest size by price",
                1,
                0.1,
                5,
                0.1,
                "x",
                "The size can follow what a share may win, (1 - price) / 0.25, between these two."
                " 1 and 1 keep one size.",
            ),
            Setting("price_high", "Largest size by price", 1, 0.1, 5, 0.1, "x"),
            Setting(
                "first_low",
                "Smallest size of the market",
                1,
                0.1,
                5,
                0.1,
                "x",
                "The same, decided once by the price of the first shot and kept for the others.",
            ),
            Setting("first_high", "Largest size of the market", 1, 0.1, 5, 0.1, "x"),
        ),
        *section(
            "Filters",
            yes_no("spot", "Follow the price of now", 0, "0 follows the average to come."),
            Setting("distance", "Smallest lead", 0, 0, 10000, 0.5, "$", DOLLARS),
            Setting("z_low", "Smallest lead in usual moves", 0, 0, 8, 0.1),
            Setting("caution", "Caution", 1, 0.5, 4, 0.05, "", "Above 1, leads count for less."),
            Setting(
                "edge",
                "Smallest edge",
                -1,
                -1,
                0.5,
                0.01,
                "$ per share",
                "-1 buys at any price of the range.",
            ),
            Setting(
                "written", "Known prices ahead by", 0, 0, 10000, 0.5, "$", "0 for any. " + DOLLARS
            ),
            yes_no("against", "Buy the other side"),
            Setting(
                "book",
                "What the book must think",
                0,
                -1,
                1,
                1,
                "",
                "1 buys only above 50 cents, -1 only under, 0 both.",
            ),
            Setting("age", "Price unchanged for", 0, 0, 30, 0.5, "s"),
            CALM,
            WILD,
            Setting(
                "binance", "Binance moved this way", 0, 0, 100, 0.1, "bp in 30 s", "0 for any."
            ),
        ),
        Setting("leave", "Sell if the lead turns for", 0, 0, 30, 1, "s", "0 never sells."),
    )
    presets = {
        "Last seconds": {},
        "Price of now": {"first": 38, "last": 26, "every": 4, "known": 10, "spot": 1},
        "Scaled by price": PACKED,
        "Sells when it turns": PACKED | {"price_low": 0.7, "price_high": 1.2,
                                         "first_low": 0.7, "first_high": 1.2, "leave": 2},
        "One shot": {"first": 58, "last": 4, "once": 1, "known": 10, "highest": 0.999},
        "Before the average": {"first": 88, "last": 52, "every": 6, "known": 0},
        "Clear lead only": EARLY | {"z_low": 1.5},
        "Against the model": EARLY | {"against": 1},
        "Against the book": EARLY | {"book": -1},
        "Calm market": EARLY | {"z_low": 1.5, "calm": 0.5},
        "Binance agrees": EARLY | {"z_low": 1.5, "binance": 0.3},
        "All filters": EARLY | {"z_low": 1.5, "edge": 0.02, "age": 3, "leave": 2,
                                "price_low": 0.5, "price_high": 2},
        "15 minutes": {"first": 6, "last": 3, "every": 1, "known": 55},
    }  # fmt: skip

    def __init__(self, preset: str | None = None, **changes: float):
        super().__init__(preset, **changes)
        self._usual = UsualNoise()
        at, self.shots = int(self.first), set()
        while at >= self.last:
            self.shots.add(at)
            at -= int(self.then_every if at <= self.turn else self.every)

    def decide(self, view: View) -> Order | None:
        if self.calm < 1 or self.wild > 0:
            self._usual.watch(view)
        if view.left > self.first + 2 + self.age:
            return None
        notes = view.memory.__dict__
        if not notes:
            notes.update(fired=set(), side=None, against=0, second=None, out=False, size=None)
            notes["asks"] = {"up": Trail(), "down": Trail()}
        if self.age:
            for side, trail in notes["asks"].items():
                trail.add(view.now, view.ask(side))
        if view.left >= self.first + 1:
            return None
        if self.leave and (sale := self._watch(view, notes)):
            return sale
        second = int(view.left)
        if second not in self.shots or second in notes["fired"] or (self.once and notes["fired"]):
            return None
        return self._shot(view, notes, second)

    def _lead(self, view: View, fair) -> float | None:
        now = view.price if self.spot else fair.average
        return None if now is None else now - view.market.strike

    def _watch(self, view: View, notes: dict) -> Order | None:
        side = notes["side"]
        if side is None:
            return None
        if not notes["out"]:
            fair = view.fair(0)
            if fair is None or int(view.now) == notes["second"]:
                return None
            notes["second"] = int(view.now)
            lead = self._lead(view, fair)
            if lead:
                turned = (lead < 0) == (side == "up")
                notes["against"] = notes["against"] + 1 if turned else 0
            notes["out"] = notes["against"] >= self.leave
        if notes["out"] and view.hand.shares[side]:
            return view.sell_all(side, "The lead turned")
        return None

    def _shot(self, view: View, notes: dict, second: int) -> Order | None:
        fair = view.fair(0)
        if fair is None or view.market.strike is None or fair.known < self.known:
            return None
        lead = self._lead(view, fair)
        if not lead or abs(lead) < self.distance:
            return None
        z = (abs(lead) / fair.spread if fair.spread else 8.0) / self.caution
        ahead = "up" if lead > 0 else "down"
        side = other(ahead) if self.against else ahead
        if z < self.z_low or not self._agrees(view, fair, ahead):
            return None
        if notes["out"] and side == notes["side"]:
            return None
        ask = view.ask(side)
        if ask is None or not self.lowest < ask <= self.highest or fat_chance(z) - ask < self.edge:
            return None
        if self.age and notes["asks"][side].still(view.now) < self.age:
            return None
        if self.book and (self.book > 0) != (ask > 0.5):
            return None
        room = (1 - ask) / 0.25
        if notes["size"] is None:
            notes["size"] = min(max(room, self.first_low), self.first_high)
        factor = min(max(room, self.price_low), self.price_high) * notes["size"]
        shares = round(sized(view, self.shares) * factor, 2)
        if shares * ask < rules.SMALLEST_ORDER:
            return None
        notes["fired"].add(second)
        notes["side"] = notes["side"] or side
        why = f"{second} seconds left, sold {ask:.2f}"
        return view.buy_shares(side, one_cent_more(ask), shares, why)

    def _agrees(self, view: View, fair, ahead: str) -> bool:
        """The filters that look at the coin."""
        if not self._usual.allows(view, self.calm, self.wild):
            return False
        sign = 1 if ahead == "up" else -1
        if self.binance:
            move = view.prices.move(30, view.now)
            if move is None or move * sign < self.binance:
                return False
        if self.written:
            return fair.written is not None and (
                (fair.written - view.market.strike) * sign >= self.written
            )
        return True
