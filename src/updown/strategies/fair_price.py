"""Buy when the book sells a side for less than its fair price."""

from collections import deque

from updown import rules
from updown.engine import Order, View
from updown.fair import fit_caution, soften
from updown.market import Market
from updown.strategies.base import Setting, Strategy, section, stake
from updown.strategies.tools import CALM, DOLLARS, WILD, Trail, UsualNoise, yes_no

# What the learning modes ask for before they trust their own caution.
OWN_ORDERS = 40  # first orders, and only the last 400 count
SAMPLES = 200  # moments, one every 5 seconds
REFIT = 6 * 3600  # seconds between two fits on the moments
DRIFT = 0.35  # how far that fit may go from the caution of the settings


def highest_price(ask: float, value: float, edge: float) -> float:
    """The most we can pay and still keep the edge, by steps of one cent."""
    best, price = round(ask, 2), round(ask + 0.01, 2)
    while price <= 0.99 and value - price - rules.fee(price) >= edge:
        best, price = price, round(price + 0.01, 2)
    return min(best, 0.99)


# The starting point of every preset made for one coin.
BASE = {
    "begin": 40, "stop": 25, "caution": 1.14, "edge": 0.01, "edge_more": 0.01, "edge_share": 0,
    "orders": 5, "pause": 3, "lowest": 0.55, "highest": 0.97, "distance": 0, "leave": 0.03,
    "leave_wait": 0.25, "leave_until": 6, "leave_floor": 0.1, "stake": 3, "ticks": 1, "learn": 2,
}  # fmt: skip
# Five orders in the last minute, the first one asking for more.
LATE = {"begin": 62, "stop": 15, "caution": 2.05, "edge": 0.09, "edge_more": 0.05, "orders": 5,
        "distance": 0.5, "leave": 0.20, "stake": 3}  # fmt: skip
# One order when the model and the book disagree, without the lead of Binance.
DOUBT = {
    "caution": 1, "lead": 0, "edge": -1, "edge_more": -1, "edge_share": 0, "orders": 1,
    "pause": 10, "widest": 0.08, "distance": 0, "leave": 0, "stake": 6, "model_side": 1,
    "spot_side": 1, "ticks": 3,
}  # fmt: skip
# Also before the average starts, on both sides, without selling.
ALL_MARKET = {
    "begin": 285, "stop": 20, "caution": 1.14, "caution_early": 1, "edge": 0.06,
    "edge_more": 0.06, "edge_share": 0, "orders": 999, "pause": 5, "lowest": 0.55, "distance": 0,
    "leave": 0, "both": 1, "stake": 1,
}  # fmt: skip


class FairPrice(Strategy):
    id = "fair-price"
    name = "Fair price"
    group = "Last minute"
    about = (
        "In the last minute, part of the final average is already known. It computes the real"
        " chance of the favorite and buys when the book sells it for less."
    )
    settings = (
        Setting("begin", "Start buying", 62, 3, 890, 1, "s left"),
        Setting("stop", "Stop buying", 10, 1, 890, 1, "s left"),
        Setting(
            "caution", "Caution", 1.8, 0.5, 4, 0.05, "", "Above 1, the model trusts itself less."
        ),
        Setting(
            "edge", "Edge of the first order", 0.10, -1, 0.5, 0.005, "$ per share", "-1 for none."
        ),
        Setting("edge_more", "Edge of the next orders", 0.07, -1, 0.5, 0.005, "$ per share"),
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
        Setting("orders", "Orders per market", 10, 1, 999, 1),
        Setting("pause", "Pause between orders", 1, 0.2, 60, 0.2, "s"),
        Setting("lowest", "Lowest price", 0.45, 0.01, 0.99, 0.01, "$"),
        Setting("highest", "Highest price", 0.97, 0.01, 0.99, 0.01, "$"),
        Setting("distance", "Distance to the price to beat", 0.4, 0, 20, 0.1, "bp"),
        Setting(
            "leave", "Sell when the chance falls under", 0.30, 0, 0.5, 0.0001, "", "0 never sells."
        ),
        stake(1.5),
        *section(
            "When it sells",
            Setting("leave_wait", "It must stay under for", 0, 0, 30, 0.25, "s"),
            Setting("leave_until", "Never sell under", 3, 0, 60, 1, "s left"),
            Setting(
                "leave_floor",
                "Never trust the lead closer than",
                0,
                0,
                5,
                0.05,
                "bp",
                "When selling, the model keeps at least this much doubt on the average.",
            ),
        ),
        *section(
            "The book and Binance",
            Setting(
                "lead", "Follow Binance by", 0.45, 0, 2, 0.05, "x", "How much of its lead counts."
            ),
            Setting("widest", "Largest gap between buyers and sellers", 0.20, 0.01, 1, 0.01, "$"),
            Setting("thinnest", "Fewest shares at the best price", 20, 0, 1000, 5),
            Setting("age", "Book seen at most", 2, 0.2, 2, 0.1, "s ago"),
            Setting(
                "ticks",
                "Pay at most",
                0,
                0,
                20,
                1,
                "cents more",
                "0 pays up to the price that still keeps the edge.",
            ),
            yes_no("model_side", "Buy the side the model prefers", 0, "0 buys the favorite."),
            yes_no("both", "May buy the two sides"),
            Setting("bn_gap", "Largest gap with Binance", 0, 0, 100, 0.5, "bp", "0 for any."),
            Setting("spot_distance", "Price of now ahead by", 0, 0, 100, 0.5, "bp", "0 for any."),
        ),
        *section(
            "Calm or wild markets",
            CALM,
            WILD,
            Setting(
                "noise",
                "Largest noise",
                0,
                0,
                1000,
                0.0001,
                "$ per second",
                "Over the last 5 minutes. 0 for any. " + DOLLARS,
            ),
            Setting(
                "caution_early", "Caution before the average starts", 0, 0, 4, 0.05, "", "0 same."
            ),
        ),
        *section(
            "Caution that learns",
            Setting(
                "cut",
                "Stop buying after a fall of",
                0,
                0,
                1,
                0.05,
                "of the top capital",
                "0 never stops.",
            ),
            Setting(
                "learn",
                "Learn the caution",
                0,
                0,
                2,
                1,
                "",
                "0 keeps it, 1 fits it on its own first orders, 2 on every market it watched.",
            ),
            Setting("learn_low", "Smallest learned caution", 0.2, 0.2, 8, 0.1),
            Setting("learn_high", "Largest learned caution", 8, 0.2, 8, 0.1),
        ),
        *section(
            "Other filters",
            Setting("sure", "Chance needed", 0, 0, 0.999, 0.001, "", "0 for any."),
            Setting(
                "book_gap", "Chance above the middle price by", 0, 0, 0.9, 0.01, "", "0 for any."
            ),
            yes_no("spot_side", "The price of now must be on that side"),
            Setting(
                "oracle_move", "The price must be moving that way", 0, 0, 60, 1, "s", "0 for no."
            ),
            Setting(
                "slide", "Skip a price that just slid by", 0, 0, 1, 0.005, "$ in 5 s", "0 never."
            ),
            Setting("better", "Next orders only cheaper by", 0, 0, 0.5, 0.01, "$", "0 for any."),
            Setting(
                "kelly",
                "Size by the edge",
                0,
                0,
                1,
                0.05,
                "of Kelly",
                "Lowers the money per order when the edge is small. 0 keeps it.",
            ),
        ),
    )
    presets = {
        "Many small orders": {},
        "Five orders": LATE,
        "15 minutes": {
            "begin": 50, "stop": 3, "caution": 1.6, "edge": 0.09, "edge_more": 0.09,
            "edge_share": 0, "orders": 5, "pause": 3, "lowest": 0.55, "distance": 0,
            "leave": 0, "stake": 0.75,
        },
        "One order": {
            "begin": 40, "stop": 2, "caution": 1, "edge": 0.05, "edge_share": 0, "orders": 1,
            "lowest": 0.50, "highest": 0.90, "distance": 0, "leave": 0.5, "stake": 5,
        },
        "Stops after a bad run": LATE | {"leave": 0.0422, "cut": 0.70},
        "Bitcoin base": BASE,
        "Ethereum base": BASE | {"begin": 62, "stop": 38, "lead": 1.0, "caution": 0.90},
        "Solana base": BASE | {"begin": 62, "stop": 38, "lead": 0.65, "caution": 0.78},
        "XRP base": BASE | {"begin": 50, "stop": 25, "lead": 0.65, "caution": 0.53},
        "Bitcoin base 15 minutes": BASE | {"begin": 50, "stop": 3, "caution": 1.15,
                                           "stake": 0.75},
        "Ethereum base 15 minutes": BASE | {"begin": 62, "stop": 3, "lead": 1.0,
                                            "caution": 1.18, "stake": 0.75},
        "Close to Binance": BASE | {"begin": 62, "stop": 20, "edge": 0.03, "edge_more": 0.03,
                                    "orders": 2, "bn_gap": 3.5},
        "Calm only": BASE | {"begin": 62, "stop": 20, "edge": 0.07, "edge_more": 0.07,
                             "calm": 0.5},
        "Learns from its orders": {
            "begin": 50, "stop": 20, "caution": 1.45, "edge": 0.06, "edge_more": 0.06,
            "edge_share": 0, "orders": 1, "lowest": 0.45, "distance": 0, "leave": 0, "learn": 1,
            "learn_low": 1.5, "learn_high": 3, "stake": 3,
        },
        "Earlier and careful": {
            "begin": 100, "stop": 45, "caution": 1.7, "caution_early": 1.45, "edge": 0.06,
            "edge_more": 0.06, "edge_share": 0, "orders": 10, "pause": 5, "lowest": 0.55,
            "distance": 0, "leave": 0, "stake": 1.5,
        },
        "Storm": DOUBT | {"begin": 25, "stop": 3, "lowest": 0.40, "highest": 0.95, "sure": 0.90,
                          "book_gap": 0.10},
        "Calm favorite": DOUBT | {"begin": 40, "stop": 10, "lowest": 0.80, "highest": 0.97,
                                  "sure": 0.97, "book_gap": 0.02, "distance": 1, "ticks": 1},
        "Momentum": DOUBT | {"begin": 62, "stop": 25, "lowest": 0.40, "highest": 0.97,
                             "sure": 0.5, "book_gap": 0.05, "oracle_move": 5},
        "Favorite of the book": DOUBT | {"begin": 62, "stop": 25, "lowest": 0.80,
                                         "highest": 0.95, "sure": 0.6, "model_side": 0,
                                         "ticks": 1},
        "Whole market": ALL_MARKET,
        "Whole market on the model side": ALL_MARKET | {"model_side": 1, "lowest": 0.10},
    }  # fmt: skip

    def __init__(self, preset: str | None = None, **changes: float):
        super().__init__(preset, **changes)
        self._usual = UsualNoise()
        self._peak = 0.0
        self._learned: float | None = None
        self._fitted = 0
        self._open: dict[str, list] = {}  # market -> moments waiting for the winner
        self._past: deque = deque(maxlen=400 if self.learn == 1 else 20000)

    def decide(self, view: View) -> Order | list[Order] | None:
        if self.calm < 1 or self.wild > 0:
            self._usual.watch(view)
        if self.cut:
            self._peak = max(self._peak, view.capital)
        if self.learn == 2 and view.left > 0:
            self._sample(view)
        held = view.hand.side
        buying = self.stop <= view.left <= self.begin and not view.hand.sales
        if self.slide and view.left <= self.begin + 10:
            view.memory.__dict__.setdefault("middle", Trail(10)).add(view.now, view.book.middle())
        if not held and not buying:
            return None
        fair = view.fair(self.lead)
        if fair is None:
            return None
        caution = self._learned or self.caution
        if self.caution_early and not fair.known:
            caution = self.caution_early
        up = soften(fair.up, caution)
        if held and self.leave and view.left >= self.leave_until:
            if sale := self._sell(view, fair, caution, up):
                return sale
        if not buying:
            return None
        return self._buy(view, fair, up)

    def _sell(self, view: View, fair, caution: float, up: float) -> Order | None:
        if self.leave_floor:
            up = soften(fair.floored(self.leave_floor), caution)
        since = view.memory.__dict__.setdefault("under", {})
        for side, shares in view.hand.shares.items():
            chance = up if side == "up" else 1 - up
            if not shares or chance >= self.leave:
                since.pop(side, None)
            elif view.now - since.setdefault(side, view.now) >= self.leave_wait:
                if view.bid(side):
                    return view.sell_all(side, "The chance fell")
        return None

    def _buy(self, view: View, fair, up: float) -> Order | None:
        middle = view.book.middle()
        if middle is None or abs(fair.distance) < self.distance:
            return None
        if self.model_side:
            gains = {s: (up if s == "up" else 1 - up) - (view.ask(s) or 1) for s in ("up", "down")}
            side = max(gains, key=gains.get)
        else:
            side = "up" if middle >= 0.5 else "down"
        held = view.hand.side
        if held and held != side and not self.both:
            return None
        count = view.hand.entries
        if count >= self.orders or view.now - view.hand.last_buy < self.pause:
            return None
        if self.cut and view.capital <= (1 - self.cut) * self._peak:
            return None
        ask, size = view.book.asks(side)[0]
        if not self.lowest <= ask <= self.highest or size < self.thinnest:
            return None
        if ask - view.bid(side) > self.widest or view.now - view.book.time > self.age:
            return None
        edge = self.edge_more if count else self.edge
        if self.edge_share:
            edge = min(edge, max(0.03, self.edge_share * (1 - ask)))
        value = up if side == "up" else 1 - up
        if value - ask - rules.fee(ask) < edge or value < self.sure:
            return None
        if self.book_gap and value - (middle if side == "up" else 1 - middle) < self.book_gap:
            return None
        if self.better and count and ask > view.memory.paid_ask - self.better + 1e-9:
            return None
        if not self._coin_agrees(view, side):
            return None
        if self.learn == 1 and not count:
            z = fair.z if side == "up" else -fair.z
            self._open[view.market.slug] = [(z, side)]
        limit = highest_price(ask, value, edge)
        if self.ticks:
            limit = round(min(ask + self.ticks / 100, 0.99), 3)
        percent = self.stake
        if self.kelly:
            part = (value - limit) / max(1 - limit, 1e-6)
            percent = min(percent, self.kelly * part * 100)
            if percent * view.capital < 100 * rules.SMALLEST_ORDER:
                return None
        view.memory.paid_ask = ask
        return view.buy(side, limit, percent, f"Worth {value:.2f}, sold {ask:.2f}")

    def _coin_agrees(self, view: View, side: str) -> bool:
        """The filters that look at the coin."""
        if not self._usual.allows(view, self.calm, self.wild):
            return False
        if self.noise:
            noise = view.prices.noise(view.now, 300)
            if noise is None or noise > self.noise:
                return False
        price, strike = view.price, view.market.strike
        sign = 1 if side == "up" else -1
        if self.spot_side and (price is None or (price - strike) * sign < 0):
            return False
        if self.oracle_move:
            before = view.prices.near(view.prices.oracle, int(view.now - self.oracle_move))
            if price is None or before is None or (price - before) * sign <= 0:
                return False
        if self.slide:
            change = view.memory.middle.change(view.now, 5)
            if change is None or change * sign < -self.slide:
                return False
        if self.spot_distance:
            if price is None:
                return False
            if (price / strike - 1) * 1e4 * sign < self.spot_distance:
                return False
        if self.bn_gap:
            binance = view.prices.binance_last
            if price is None or binance is None or view.now - binance[1] > 3:
                return False
            return abs(binance[0] / price - 1) * 1e4 <= self.bn_gap
        return True

    def _sample(self, view: View) -> None:
        """Keep a moment of this market every 5 seconds, to fit the caution later."""
        notes = view.memory.__dict__
        tick = int(view.now) // 5
        if tick == notes.get("tick"):
            return
        notes["tick"] = tick
        middle = view.book.middle()
        fair = view.fair(self.lead)
        if fair is not None and middle is not None and 0.02 < middle < 0.98:
            self._open.setdefault(view.market.slug, []).append((fair.z, "up"))

    def finished(self, market: Market) -> None:
        moments = self._open.pop(market.slug, [])
        if market.winner is None or not self.learn:
            return
        self._past.extend((z, float(side == market.winner)) for z, side in moments)
        if self.learn == 1:
            if moments and len(self._past) >= OWN_ORDERS:
                self._learned = fit_caution(list(self._past), self.learn_low, self.learn_high)
        elif len(self._past) >= SAMPLES and market.end - self._fitted >= REFIT:
            self._fitted = market.end
            best = fit_caution(list(self._past), self.learn_low, self.learn_high)
            self._learned = min(max(best, self.caution - DRIFT), self.caution + DRIFT)
