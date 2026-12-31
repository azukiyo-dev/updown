"""Buy the winner of a market that is nearly over, while it still costs under a dollar."""

from updown import rules
from updown.engine import Order, View
from updown.strategies.base import Setting, Strategy
from updown.strategies.tools import (
    DOLLARS,
    Trail,
    one_cent_more,
    shares_setting,
    sized,
    yes_no,
)

LAST = 10  # seconds: the end of the market has its own thresholds


class AlmostCertain(Strategy):
    id = "almost-certain"
    name = "Almost certain"
    group = "Last minute"
    about = (
        "In the last seconds the winner is nearly decided. It buys that side while the book still"
        " sells it under one dollar, which is the same as selling the losing side."
    )
    settings = (
        Setting("begin", "Start", 18, 1, 890, 1, "s left"),
        Setting("stop", "Stop", 3, 1, 890, 1, "s left"),
        Setting("sure", "Chance needed", 0.99, 0.5, 0.999, 0.001),
        Setting("sure_last", "Chance needed in the last 10 s", 0.995, 0.5, 0.999, 0.001),
        Setting("lowest", "Lowest price", 0.90, 0.01, 0.999, 0.005, "$"),
        Setting("highest", "Highest price", 0.995, 0.01, 0.999, 0.005, "$"),
        Setting("highest_last", "Highest price in the last 10 s", 0.995, 0.01, 0.999, 0.005, "$"),
        Setting("orders", "Orders per market", 1, 1, 20, 1),
        Setting("pause", "Pause between orders", 2, 0, 60, 1, "s"),
        shares_setting(100),
        Setting(
            "noise",
            "Largest noise",
            5,
            0,
            1000,
            0.5,
            "$ per second",
            "Over the last 30 seconds. 0 for any. " + DOLLARS,
        ),
        Setting(
            "silence",
            "Skip after a silence of",
            0,
            0,
            60,
            1,
            "s",
            "Skips when the oracle was quiet that long lately. 0 never skips.",
        ),
        Setting(
            "fall",
            "Skip a price that fell by",
            0,
            0,
            1,
            0.01,
            "$ in 10 s",
            "A price that just collapsed may know more than the model. 0 never skips.",
        ),
        yes_no("started", "Only once the average has started", 1),
    )
    presets = {
        "Scraps": {},
        "Deep discount": {"lowest": 0.30, "highest": 0.90, "highest_last": 0.90},
        "Deep and guarded": {"lowest": 0.30, "highest": 0.90, "highest_last": 0.90, "fall": 0.30},
        "Sell the dead side": {"begin": 70, "lowest": 0.50, "highest": 0.97,
                               "highest_last": 0.985, "orders": 2, "pause": 8},
        "Earlier and deeper": {"begin": 48, "stop": 18, "sure": 0.995, "lowest": 0.30,
                               "highest": 0.90, "highest_last": 0.90, "orders": 6,
                               "silence": 4, "fall": 0.30},
        "Very cheap": {"begin": 48, "stop": 18, "sure": 0.995, "lowest": 0.05, "highest": 0.30,
                       "highest_last": 0.30, "orders": 2, "silence": 4, "shares": 25},
        "Book says no": {"begin": 70, "stop": 18, "sure_last": 0.99, "lowest": 0.25,
                         "highest": 0.50, "highest_last": 0.50, "orders": 2, "pause": 8,
                         "silence": 4, "shares": 30},
        "15 minutes": {"begin": 20, "stop": 2, "sure": 0.995, "silence": 4, "fall": 0.30},
    }  # fmt: skip

    def decide(self, view: View) -> Order | None:
        left = view.left
        if left > self.begin + LAST or left < self.stop:
            return None
        notes = view.memory.__dict__
        if not notes:
            notes.update(orders=0, last=None, asks={"up": Trail(15), "down": Trail(15)})
        if self.fall:
            for side, trail in notes["asks"].items():
                trail.add(view.now, view.ask(side))
        if left > self.begin or notes["orders"] >= self.orders:
            return None
        if notes["last"] is not None and notes["last"] - left < self.pause:
            return None
        if self.silence and view.prices.silence(view.now) >= self.silence:
            return None
        fair = view.fair(0)
        if fair is None or (self.started and not fair.known):
            return None
        side = "up" if fair.up >= 0.5 else "down"
        late = left <= LAST
        if fair.of(side) < (self.sure_last if late else self.sure):
            return None
        ask = view.ask(side)
        highest = self.highest_last if late else self.highest
        if ask is None or not self.lowest <= ask <= highest:
            return None
        if self.noise:
            noise = view.prices.noise(view.now, 30)
            if noise is not None and noise > self.noise:
                return None
        if self.fall:
            before = notes["asks"][side].highest(view.now, LAST, under=0.9995)
            if before is not None and before - ask > self.fall:
                return None
        shares = round(sized(view, self.shares), 2)
        if shares * ask < rules.SMALLEST_ORDER:
            return None
        notes["orders"] += 1
        notes["last"] = left
        why = f"Winner at {fair.of(side):.3f}, sold {ask:.3f}"
        return view.buy_shares(side, one_cent_more(ask), shares, why)
