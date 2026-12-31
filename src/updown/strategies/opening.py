"""Follow the last minute of the coin into the next market."""

from updown.engine import Order, View
from updown.strategies.base import Setting, Strategy, section, stake
from updown.strategies.tools import yes_no

SIX = ("btc", "eth", "sol", "xrp", "doge", "bnb")
CROWD = ("btc", "sol", "xrp", "doge", "bnb")
KNOWN = 4  # fewer coins than this do not tell if the market is calm


SIX_CALM = {
    "noise": 0, "coins_noise": 0.5, "lead_size": 2, "speed_size": 1.5, "quarter_size": 1.5,
}  # fmt: skip


class Opening(Strategy):
    id = "opening"
    name = "Before the opening"
    group = "Follow the coin"
    about = (
        "Five seconds before a market opens, buys the direction the coin took during the last"
        " minute, if its price is still near one half."
    )
    settings = (
        Setting("begin", "Buy", 5, 1, 30, 1, "s before"),
        Setting("move", "Smallest move", 2, 0.5, 50, 0.5, "bp in 60 s"),
        Setting("lowest", "Lowest price", 0.25, 0.01, 0.99, 0.01, "$"),
        Setting("highest", "Highest price", 0.58, 0.01, 0.99, 0.01, "$"),
        Setting("noise", "Calm market only", 0.5, 0, 5, 0.05, "bp per second", "0 for any."),
        stake(1),
        yes_no("tiers", "Bigger for bigger moves", 1, "1.5 times from 3 bp, twice from 6 bp."),
        Setting(
            "lead_size",
            "Size if the price is already ahead",
            1,
            1,
            5,
            0.1,
            "x",
            "Ahead of the average price of the last minute, in the direction of the move.",
        ),
        Setting("lead_bp", "Ahead from", 2, 0, 50, 0.5, "bp"),
        Setting(
            "speed_size",
            "Size if the move speeds up",
            1,
            1,
            5,
            0.1,
            "x",
            "Most of the move happened in the last 30 seconds.",
        ),
        Setting("speed_share", "Speeding up from", 0.7, 0, 1, 0.05, "of the move"),
        Setting("either_size", "Size if ahead or speeding up", 1, 1, 5, 0.1, "x"),
        Setting("quarter_size", "Size at :00, :15, :30 and :45", 1, 1, 5, 0.1, "x"),
        *section(
            "The other coins",
            Setting(
                "coins_noise", "Only when most coins are calm", 0, 0, 5, 0.05, "bp per second",
                "The middle one of the six main coins. 4 of them must be followed. 0 for any.",
            ),
            Setting(
                "calm_alone", "Or this one is, and the others under", 0, 0, 5, 0.05,
                "bp per second", "0 never.",
            ),
            Setting(
                "crowd", "Otherwise follow the crowd, ahead by", 0, 0, 5, 1, "coins",
                "When the others move a lot and this one did not yet. 0 never.",
            ),
            Setting("crowd_highest", "Highest price with the crowd", 0.70, 0.01, 0.99, 0.01, "$"),
            yes_no("agree", "All six coins must go the same way"),
        ),
    )  # fmt: skip
    presets = {
        "Original": {},
        "All the boosts": {"lead_size": 2, "speed_size": 1.5, "quarter_size": 1.5},
        "Lead and speed": {"lead_size": 2, "speed_size": 1.5},
        "Lead only": {"lead_size": 2},
        "Simple": {"tiers": 0, "either_size": 3},
        "No filter": {"tiers": 0, "noise": 0},
        "Six calm coins": SIX_CALM,
        "Calm coin": SIX_CALM | {"calm_alone": 0.8},
        "With the crowd": SIX_CALM | {"calm_alone": 0.8, "crowd": 3},
    }
    minutes = (5,)
    before_opening = True

    def decide(self, view: View) -> Order | None:
        wait = view.market.start - view.now
        if view.hand.entries or not 0 < wait <= self.begin:
            return None
        if self.agree and not self._same_way(view):
            return None
        if not self.coins_noise:
            return self._follow(view)
        market, own = self._noise_of_six(view), view.prices.step_move(120, view.now)
        if market is None:
            return None
        calm = own is not None and own <= self.coins_noise
        order = None
        if market <= self.coins_noise or (calm and market <= self.calm_alone):
            order = self._follow(view)
        if order is None and self.crowd and calm and market > self.coins_noise:
            order = self._with_the_crowd(view)
        return order

    def all_coins(self) -> bool:
        return bool(self.coins_noise or self.agree)

    def _noise_of_six(self, view: View) -> float | None:
        coins = [view.coins[name] for name in SIX if name in view.coins]
        found = [coin.step_move(120, view.now) for coin in coins]
        known = sorted(noise for noise in found if noise is not None)
        return known[len(known) // 2] if len(known) >= KNOWN else None

    def _same_way(self, view: View) -> bool:
        moves = [view.coins[n].move(60, view.now) if n in view.coins else None for n in SIX]
        if None in moves:
            return False
        ways = {move > 0 for move in moves if move}
        return len(ways) == 1

    def _with_the_crowd(self, view: View) -> Order | None:
        moves = [view.coins[n].move(60, view.now) for n in CROWD if n in view.coins]
        big = [move for move in moves if move is not None and abs(move) >= self.move]
        ahead = sum(1 if move > 0 else -1 for move in big)
        if abs(ahead) < self.crowd:
            return None
        side = "up" if ahead > 0 else "down"
        ask = view.ask(side)
        if ask is None or not self.lowest < ask <= self.crowd_highest:
            return None
        why = f"{abs(ahead)} more coins go this way"
        return view.buy(side, round(ask + 0.01, 2), self.stake, why)

    def _follow(self, view: View) -> Order | None:
        move = view.prices.move(60, view.now)
        if move is None or abs(move) < self.move:
            return None
        if self.noise:
            noise = view.prices.step_move(120, view.now)
            if noise is None or noise > self.noise:
                return None
        side = "up" if move > 0 else "down"
        ask = view.ask(side)
        if ask is None or not self.lowest < ask <= self.highest:
            return None
        size = self._size(view, move)
        why = f"{move:+.1f} bp in the last minute"
        return view.buy(side, round(ask + 0.01, 2), self.stake * size, why)

    def _size(self, view: View, move: float) -> float:
        size = 1.0
        if self.tiers:
            size = 1 if abs(move) < 3 else 1.5 if abs(move) < 6 else 2
        ahead = self._ahead(view) * (1 if move > 0 else -1) >= self.lead_bp
        half = view.prices.move(30, view.now)
        faster = half is not None and abs(half) > self.speed_share * abs(move)
        if ahead:
            size *= self.lead_size
        if faster:
            size *= self.speed_size
        if ahead or faster:
            size *= self.either_size
        if view.market.start % 900 == 0:
            size *= self.quarter_size
        return size

    def _ahead(self, view: View) -> float:
        """How far the price is from its average over the last minute, in basis points."""
        now = int(view.now)
        past = range(view.market.start - 62, now + 1)
        values = [view.prices.oracle[s] for s in past if s in view.prices.oracle]
        if view.price is None or not values:
            return 0.0
        return (view.price * len(values) / sum(values) - 1) * 1e4
