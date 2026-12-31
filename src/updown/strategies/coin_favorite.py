"""Buy the favorite that the price of the coin agrees with."""

from __future__ import annotations

from updown.strategies.base import Setting, section
from updown.strategies.follower import Follower, exits, shared, start_stop

# the averages of the trend, and the fewest seconds needed to judge the coin
FAST, SLOW, ENOUGH = 12, 26, 30


class CoinFavorite(Follower):
    id = "coin-favorite"
    name = "Favorite the coin agrees with"
    about = (
        "Buys the favorite only when the price of the coin is clearly on its side. It guards "
        "against a favorite that the coin does not back."
    )
    settings = (
        Setting("price", "Price to reach", 0.80, 0.5, 0.99, 0.01, "$"),
        Setting("highest", "Highest price to pay", 0.999, 0.5, 0.999, 0.001, "$"),
        *start_stop(45, 1),
        Setting("lead", "Coin ahead by", 10, 0, 500, 1, "$",
                "How far the coin is past the price to beat, on the side bought. Set for "
                "Bitcoin. 0 does not look at the coin."),
        *exits(),
        Setting("floor", "Sell under this price", 0, 0, 0.99, 0.01, "$", "0 never."),
        *section(
            "Second way in",
            Setting("late_price", "Second way: price to reach", 0, 0, 0.99, 0.01, "$",
                    "Another way in, which needs the coin and is held to the end. 0 none."),
            Setting("late_begin", "Second way: start", 60, 1, 900, 1, "s left"),
            Setting("late_lead", "Second way: coin ahead by", 8, 0, 500, 1, "$"),
        ),
        *section(
            "Filters",
            Setting("trend", "Trend of the coin", 0, 0, 2, 1, "",
                    "0 does not look. 1 buys only with the trend, 2 only against it."),
            Setting("quiet_low", "Coin moves at least", 0, 0, 200, 0.5, "$",
                    "Size of its moves before the start of the window. 0 any."),
            Setting("quiet_high", "Coin moves at most", 0, 0, 200, 0.5, "$", "0 any."),
        ),
        *shared(),
    )  # fmt: skip
    presets = {
        "Original": {},
        "Two ways in": {
            "price": 0.88, "highest": 0.99, "begin": 60, "stop": 30, "drop": 0.20, "lead": 0,
            "late_price": 0.80, "late_begin": 150, "late_lead": 8,
        },
    }  # fmt: skip

    def window(self, notes):
        begin = max(self.begin, self.late_begin) if self.late_price else self.begin
        return begin, self.stop

    def look(self, view, notes):
        if not hasattr(notes, "late"):
            notes.late, notes.coin = set(), None
        wanted = self.trend or self.quiet_low or self.quiet_high
        if wanted and notes.coin is None and view.left <= self.window(notes)[0]:
            notes.coin = _coin_before(view.prices.oracle, view.market.start, int(view.now))

    def signal(self, view, notes, side, ask):
        if ask > self.highest or not self._coin_allows(notes, side):
            return None
        price, strike = view.price, view.market.strike
        ahead = None
        if price is not None and strike is not None:
            ahead = price - strike if side == "up" else strike - price
        if ask > self.price and view.left <= self.begin:
            if not self.lead or (ahead is not None and ahead >= self.lead):
                notes.late.discard(side)
                return "Favorite"
        if self.late_price and ask > self.late_price and view.left <= self.late_begin:
            if ahead is not None and ahead >= self.late_lead:
                notes.late.add(side)
                return "Favorite the coin backs"
        return None

    def _coin_allows(self, notes, side):
        if not (self.trend or self.quiet_low or self.quiet_high):
            return True
        if not notes.coin:
            return False
        trend, moves = notes.coin
        if self.trend and (side == "up") != ((trend > 0) == (int(self.trend) == 1)):
            return False
        return moves >= self.quiet_low and (not self.quiet_high or moves <= self.quiet_high)

    def leave(self, view, notes, side):
        bid = view.bid(side)
        if bid is not None and self.floor and bid < self.floor:
            return "The price fell"
        return super().leave(view, notes, side)

    def loss_allowed(self, notes):
        return 0 if notes.late else self.drop


def _coin_before(oracle: dict, start: int, now: int) -> tuple[float, float] | tuple:
    """Where the coin was heading (fast average minus slow one) and the usual size of its
    moves, since the market opened. Empty when there is too little to say."""
    seen = [oracle[second] for second in range(start, now + 1) if second in oracle]
    if len(seen) < ENOUGH:
        return ()
    fast = slow = seen[0]
    for price in seen:
        fast += (price - fast) * 2 / (FAST + 1)
        slow += (price - slow) * 2 / (SLOW + 1)
    moves = [b - a for a, b in zip(seen, seen[1:])]
    mean = sum(moves) / len(moves)
    return fast - slow, (sum((m - mean) ** 2 for m in moves) / len(moves)) ** 0.5
