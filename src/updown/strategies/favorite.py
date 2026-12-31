"""Buy the side the book already believes in."""

from updown.engine import Order, View
from updown.strategies.base import Setting, Strategy, section, stake
from updown.strategies.pieces import SIDES, open_at, price_paid
from updown.strategies.tools import CALM, DOLLARS, UsualNoise

TOP = 0.989  # as high as it pays when the setting is not lowered


class Favorite(Strategy):
    id = "favorite"
    name = "Favorite"
    group = "Follow the book"
    about = "Near the end, buys the side whose price passed a threshold. The simplest one to read."
    settings = (
        Setting("price", "Price to reach", 0.88, 0.5, 0.99, 0.01, "$"),
        Setting("highest", "Highest price to pay", TOP, 0.5, 0.999, 0.001, "$"),
        Setting("begin", "Start", 60, 1, 900, 1, "s left"),
        Setting("stop", "Stop", 30, 1, 900, 1, "s left"),
        Setting("loss", "Sell if the price falls to", 0.20, 0, 0.9, 0.01, "$", "0 never sells."),
        Setting("drop", "Sell if the price loses", 0, 0, 0.9, 0.01, "$",
                "Counted from the price paid. 0 never."),
        Setting("take", "Sell when the price gains", 0, 0, 0.5, 0.01, "$", "0 never."),
        *section("Days and hours",
            Setting("sides", "Sides", 0, 0, 2, 1, "", "0 both, 1 Up only, 2 Down only."),
            Setting("days", "Days", 0, 0, 2, 1, "", "0 every day, 1 Monday to Friday, 2 week-end."),
            Setting("hour_from", "From this hour", 0, 0, 24, 1, "h UTC"),
            Setting("hour_to", "To this hour", 24, 0, 24, 1, "h UTC"),
        ),
        stake(1),
    )  # fmt: skip
    presets = {
        "5 minutes": {},
        "15 minutes": {"price": 0.75, "begin": 150, "stop": 30, "loss": 0},
        "Stop under the price paid": {"loss": 0, "drop": 0.20},
        "Last seconds": {"price": 0.90, "highest": 0.999, "begin": 3, "stop": 1, "loss": 0},
        "Bitcoin 5 minutes on work days": {
            "price": 0.70, "highest": 0.93, "begin": 90, "loss": 0, "drop": 0.35, "days": 1,
        },
        "Ethereum 5 minutes on work days": {
            "price": 0.90, "highest": 0.96, "begin": 90, "stop": 10, "loss": 0, "take": 0.10,
            "days": 1,
        },
        "Bitcoin 15 minutes on work days": {
            "price": 0.75, "begin": 300, "stop": 10, "loss": 0, "drop": 0.35, "days": 1,
        },
        "Ethereum 15 minutes on work days": {
            "price": 0.70, "highest": 0.90, "begin": 300, "loss": 0, "drop": 0.25, "days": 1,
        },
        "Solana 15 minutes on work days": {
            "price": 0.80, "highest": 0.90, "begin": 90, "loss": 0, "take": 0.05, "days": 1,
        },
        "XRP 15 minutes": {"price": 0.85, "highest": 0.96, "loss": 0, "drop": 0.35},
    }  # fmt: skip

    def decide(self, view: View) -> Order | None:
        held = view.hand.side
        if held:
            return self._leave(view, held)
        if view.hand.entries or not self.stop <= view.left <= self.begin:
            return None
        for side in SIDES[int(self.sides)]:
            ask = view.ask(side)
            if ask is not None and self.price < ask <= self.highest:
                if not open_at(view.now, self.days, self.hour_from, self.hour_to):
                    return None
                limit = round(ask + 0.01, 2)
                if self.highest < TOP:
                    limit = min(limit, self.highest)
                return view.buy(side, limit, self.stake, f"Favorite at {ask:.2f}")
        return None

    def _leave(self, view: View, side: str) -> Order | None:
        bid = view.bid(side)
        if bid is None:
            return None
        if self.loss and bid <= self.loss:
            return view.sell_all(side, "The price fell")
        if self.take or self.drop:
            paid = price_paid(view.hand, side)
            if self.take and bid >= paid + self.take - 1e-9:
                return view.sell_all(side, "Took the gain")
            if self.drop and bid < paid - self.drop - 1e-9:
                return view.sell_all(side, "The price fell")
        return None


class SteadyFavorite(Strategy):
    id = "steady-favorite"
    name = "Steady favorite"
    group = "Follow the book"
    about = (
        "Buys a favorite around 95 cents only after its price stood still for a while and the"
        " price of the coin stayed on the same side."
    )
    settings = (
        Setting("lowest", "Lowest price", 0.94, 0.5, 0.99, 0.01, "$"),
        Setting("highest", "Highest price", 0.97, 0.5, 0.99, 0.01, "$"),
        Setting("begin", "Start", 150, 5, 800, 1, "s left"),
        Setting("stop", "Stop", 60, 1, 800, 1, "s left"),
        Setting("steady", "Time at this price", 15, 1, 120, 1, "s"),
        Setting("too_long", "But not longer than", 45, 5, 800, 1, "s"),
        Setting("shake", "Largest move during that time", 0.04, 0.01, 0.2, 0.01, "$"),
        Setting("same_side", "Same side of the price to beat for", 30, 0, 300, 5, "s"),
        Setting("z_low", "Smallest distance", 1, 0, 5, 0.1, "usual moves"),
        Setting("z_high", "Largest distance", 2, 0.1, 8, 0.1, "usual moves"),
        stake(5),
        Setting(
            "changes",
            "Changes of lead allowed",
            100,
            0,
            100,
            1,
            "",
            "How often the coin crossed the price to beat. 100 for no limit.",
        ),
        Setting(
            "turns",
            "Changes of favorite allowed",
            100,
            0,
            100,
            1,
            "",
            "How often the favorite of the book changed. 100 for no limit.",
        ),
        CALM,
        Setting(
            "noise",
            "Largest noise",
            0,
            0,
            1000,
            0.01,
            "$ per second",
            "Over the last 5 minutes. 0 for any. " + DOLLARS,
        ),
    )
    presets = {
        "Original": {},
        "15 minutes": {"begin": 360, "stop": 90, "same_side": 0, "changes": 1},
        "15 minutes without a change": {"begin": 360, "stop": 90, "same_side": 0, "changes": 0},
        "15 minutes wider band": {
            "begin": 360, "stop": 90, "same_side": 0, "changes": 1, "highest": 0.99,
            "steady": 20, "too_long": 60, "stake": 9,
        },
        "Calm market only": {"calm": 0.25},
    }  # fmt: skip

    def __init__(self, preset: str | None = None, **changes: float):
        super().__init__(preset, **changes)
        self._usual = UsualNoise()

    def decide(self, view: View) -> Order | None:
        if self.calm < 1:
            self._usual.watch(view)
        notes = view.memory.__dict__
        if not notes:
            notes.update(up=None, down=None, sign=None, since=view.now)
            notes.update(changes=0, favorite=None, turns=0)
        middle = view.book.middle()
        if middle is not None and (middle >= 0.5) != notes["favorite"]:
            notes["turns"] += notes["favorite"] is not None
            notes["favorite"] = middle >= 0.5
        for side in ("up", "down"):
            ask = view.ask(side)
            if ask is None:
                continue
            if ask < self.lowest:
                notes[side] = None
            elif notes[side] is None:
                notes[side] = (view.now, ask, ask)
            else:
                first, low, high = notes[side]
                notes[side] = (first, min(low, ask), max(high, ask))
        price = view.price
        if price is None or view.market.strike is None:
            return None
        sign = price >= view.market.strike
        if sign != notes["sign"]:
            notes["changes"] += notes["sign"] is not None
            notes.update(sign=sign, since=view.now)
        if view.hand.entries or not self.stop <= view.left <= self.begin:
            return None
        if view.now - notes["since"] < self.same_side or not self._quiet(view, notes):
            return None
        fair = view.fair()
        if fair is None or not self.z_low <= abs(fair.z) < self.z_high:
            return None
        for side in ("up", "down"):
            ask = view.ask(side)
            if ask is None or notes[side] is None or not self.lowest <= ask < self.highest:
                continue
            first, low, high = notes[side]
            if self.steady <= view.now - first < self.too_long and high - low < self.shake:
                limit = round(min(ask + 0.01, 0.99), 2)
                return view.buy(side, limit, self.stake, f"Steady at {ask:.2f}")
        return None

    def _quiet(self, view: View, notes: dict) -> bool:
        """The limits on how agitated the market may be."""
        if self.changes < 100 and notes["changes"] > self.changes:
            return False
        if self.turns < 100 and notes["turns"] > self.turns:
            return False
        if self.noise:
            noise = view.prices.noise(view.now, 300)
            if noise is None or noise > self.noise:
                return False
        return self._usual.allows(view, self.calm, 0)
