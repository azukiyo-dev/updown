"""Buy what the final average already says while the book still follows the price."""

from updown import rules
from updown.engine import Order, View
from updown.rules import other
from updown.strategies.base import Setting, Strategy, section
from updown.strategies.tools import (
    CALM,
    DOLLARS,
    TAILS,
    WILD,
    UsualNoise,
    one_cent_more,
    shares_setting,
    sized,
    up_chance,
    yes_no,
)

PYRAMID_EARLY = 25  # seconds left: only a first order placed before can be topped up
PYRAMID_LATE = 20  # and only under this
CAREFUL = {"noise": 0.84, "leave": 2}


class SlowBook(Strategy):
    id = "slow-book"
    name = "Slow book"
    group = "Last minute"
    about = (
        "The final average is written second by second while the book still follows the price of"
        " the moment. It buys the side of the average when the book sells it too cheap."
    )
    settings = (
        Setting("begin", "Start", 40, 1, 890, 1, "s left"),
        Setting("stop", "Stop", 2, 1, 890, 1, "s left"),
        Setting("known", "Known prices needed", 0, 0, 59, 1, "of 60"),
        Setting("edge", "Smallest edge", 0.05, 0, 0.5, 0.01, "$ per share"),
        Setting("lowest", "Price above", 0.50, 0, 0.99, 0.01, "$"),
        Setting("highest", "Highest price", 0.90, 0.01, 0.999, 0.01, "$"),
        shares_setting(100),
        yes_no("tails", "Count on surprises", 0, TAILS),
        yes_no("split", "Only when the average says more than the price"),
        Setting(
            "noise",
            "Largest noise",
            0,
            0,
            1000,
            0.01,
            "$ per second",
            "Over the last 30 seconds. 0 for any. " + DOLLARS,
        ),
        *section(
            "Storms",
            Setting(
                "storm", "Storm from", 0, 0, 1000, 0.01, "$ per second", "0 never sees a storm."
            ),
            Setting("storm_price", "Highest price in a storm", 0.75, 0.01, 0.99, 0.01, "$"),
            yes_no("storm_leave", "Sell at the first doubt in a storm"),
        ),
        Setting("leave", "Sell if the average turns for", 0, 0, 30, 1, "s", "0 never sells."),
        *section(
            "Buying again",
            yes_no("reverse", "Then buy the other side"),
            Setting(
                "dip", "Buy again if the price falls by", 0, 0, 0.5, 0.01, "$", "0 never does."
            ),
            Setting(
                "pyramid",
                "Buy more near the end",
                0,
                0,
                3,
                0.1,
                "x",
                "Tops up a first order placed more than 25 seconds before the end. 0 never does.",
            ),
            Setting(
                "calm_size",
                "Size by calm",
                0,
                0,
                1000,
                5,
                "",
                "Shares become this number divided by the noise, at most 200. 0 keeps one size.",
            ),
            Setting(
                "late_shares", "Shares when late", 0, 0, 2000, 1, "per 1000 $", "0 for the same."
            ),
            Setting("late_from", "Late under", 58, 1, 890, 1, "s left"),
        ),
        *section(
            "Calm or wild markets",
            CALM,
            WILD,
        ),
    )
    presets = {
        "Middle price": {},
        "Lag": {"begin": 34, "stop": 4, "known": 21, "tails": 1, "edge": 0.06, "lowest": 0.10,
                "highest": 0.94, "split": 1},
        "Careful": CAREFUL,
        "Adds on a dip": CAREFUL | {"dip": 0.04},
        "Builds up": CAREFUL | {"pyramid": 0.5},
        "Storm guard": CAREFUL | {"storm": 0.50, "storm_leave": 1},
        "Turns around": CAREFUL | {"reverse": 1},
        "Size by calm": {"leave": 2, "calm_size": 60},
        "Bigger late": CAREFUL | {"late_shares": 200},
        "15 minutes": CAREFUL | {"begin": 80},
    }  # fmt: skip

    def __init__(self, preset: str | None = None, **changes: float):
        super().__init__(preset, **changes)
        self._usual = UsualNoise()

    def decide(self, view: View) -> Order | list[Order] | None:
        if self.calm < 1 or self.wild > 0:
            self._usual.watch(view)
        notes = view.memory.__dict__
        if not notes:
            if not self.stop <= view.left <= self.begin:
                return None
            return self._first(view, notes)
        return self._after(view, notes)

    def _chance(self, fair, side: str) -> float:
        up = up_chance(fair, self.tails)
        return up if side == "up" else 1 - up

    def _cheap(self, view: View, fair, side: str) -> float | None:
        """The price of a side if it is in the range and leaves the edge."""
        ask = view.ask(side)
        if ask is None or not self.lowest < ask <= self.highest:
            return None
        return ask if self._chance(fair, side) - ask >= self.edge else None

    def _calm_enough(self, noise: float | None) -> bool:
        return not self.noise or noise is None or noise <= self.noise

    def _buy(self, view: View, side: str, ask: float, shares: float) -> Order | None:
        shares = round(sized(view, shares), 2)
        if shares * ask < rules.SMALLEST_ORDER:
            return None
        return view.buy_shares(side, one_cent_more(ask), shares, f"Sold {ask:.2f}")

    def _first(self, view: View, notes: dict) -> Order | None:
        fair = view.fair(0)
        if fair is None or fair.known < self.known:
            return None
        side = "up" if up_chance(fair, self.tails) >= 0.5 else "down"
        ask = self._cheap(view, fair, side)
        if ask is None or not self._usual.allows(view, self.calm, self.wild):
            return None
        noise = view.prices.noise(view.now, 30)
        stormy = self.storm and noise is not None and noise > self.storm
        if not self._calm_enough(noise) or (stormy and ask > self.storm_price):
            return None
        if self.split:
            price = view.price
            if price is None:
                return None
            average, now = fair.average - view.market.strike, price - view.market.strike
            if (average > 0) == (now > 0) and abs(average) <= abs(now):
                return None
        shares = self.shares
        if self.late_shares and view.left < self.late_from:
            shares = self.late_shares
        if self.calm_size and noise is not None:
            shares = min(200, self.calm_size / max(noise, 0.3))
        notes.update(side=side, price=ask, at=view.left, against=0, second=None)
        notes.update(out=False, turned=False, dipped=False, grown=False)
        return self._buy(view, side, ask, shares)

    def _after(self, view: View, notes: dict) -> Order | list[Order] | None:
        """Leave, turn around or buy more."""
        if not (self.leave or self.dip or self.pyramid):
            return None
        fair = view.fair(0)
        if fair is None:
            return None
        side = notes["side"]
        lead = fair.average - view.market.strike
        with_us = lead != 0 and (lead > 0) == (side == "up")
        noise = view.prices.noise(view.now, 30)
        if self.leave and not notes["out"] and int(view.now) != notes["second"]:
            notes["second"] = int(view.now)
            if lead:
                notes["against"] = 0 if with_us else notes["against"] + 1
            needed = self.leave
            if self.storm_leave and self.storm and noise is not None and noise > self.storm:
                needed = 1
            if notes["against"] >= needed:
                return self._leave(view, notes, fair)
        if notes["out"]:
            if view.hand.shares[side]:
                return view.sell_all(side, "The average turned")
            return None
        if not with_us:
            return None
        ask = view.ask(side)
        if self.dip and not notes["dipped"] and ask and notes["price"] - ask >= self.dip:
            notes["dipped"] = True
            return self._buy(view, side, ask, self.shares)
        early = notes["at"] >= PYRAMID_EARLY and self.stop <= view.left < PYRAMID_LATE
        if self.pyramid and not notes["grown"] and early and self._calm_enough(noise):
            ask = self._cheap(view, fair, side)
            if ask is not None:
                notes["grown"] = True
                return self._buy(view, side, ask, self.shares * self.pyramid)
        return None

    def _leave(self, view: View, notes: dict, fair) -> list[Order]:
        side = notes["side"]
        notes["out"] = True
        orders = []
        if view.hand.shares[side]:
            orders.append(view.sell_all(side, "The average turned"))
        if self.reverse and not notes["turned"]:
            back = other(side)
            ask = view.ask(back)
            if ask and 0.50 <= ask < 0.97 and self._chance(fair, back) - ask >= self.edge:
                if order := self._buy(view, back, ask, self.shares):
                    notes.update(side=back, against=0, out=False, turned=True)
                    orders.append(order)
        return orders
