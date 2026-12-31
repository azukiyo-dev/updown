"""Buy a side that crashed, then the other one when the pair is cheap."""

from collections import deque

from updown.engine import Order, View
from updown.rules import other
from updown.strategies.base import Setting, Strategy


class CrashHedge(Strategy):
    id = "crash-hedge"
    name = "Hedge after a crash"
    group = "Both sides"
    about = (
        "Early in a market, buys a side whose price fell by half in two seconds, hoping for a"
        " bounce. It buys the other side once the two cost well under a dollar together, and"
        " otherwise keeps the first side to the end."
    )
    settings = (
        Setting("fall", "Price fall that counts", 50, 10, 90, 5, "%"),
        Setting("speed", "Fall measured over", 2, 0.5, 30, 0.5, "s"),
        Setting("pair", "Buy the other side when the pair costs", 0.88, 0.5, 1, 0.01, "$ or less"),
        Setting(
            "room", "First buy only if both sides ask at most", 0.15, 0, 0.5, 0.01, "$ more",
            "More than the price of a pair just above.",
        ),
        Setting("first", "Look for a crash in the first", 120, 5, 900, 5, "s"),
        Setting("shares", "Shares of the first buy", 20, 1, 500, 1, "shares"),
        Setting(
            "bigger", "More on a deeper crash", 20, 0, 50, 1, "",
            "20 adds 20% of the shares for each cent of the fall. 0 always buys the same.",
        ),
        Setting("most", "Most shares", 200, 1, 2000, 1, "shares"),
        Setting("end", "Stop", 5, 0, 300, 1, "s left"),
    )  # fmt: skip
    presets = {"Original": {}, "Smaller falls": {"fall": 40}, "15 minutes": {"first": 360}}

    def decide(self, view: View) -> Order | None:
        if view.left < self.end or view.now < view.market.start:
            return None
        if view.hand.entries:
            return self._hedge(view)
        if view.left < view.market.minutes * 60 - self.first:
            return None
        notes = view.memory.__dict__
        if not notes:
            notes.update(asked={"up": deque(), "down": deque()}, side=None, price=None)
        best = None
        for side in ("up", "down"):
            ask = view.ask(side)
            if ask is None:
                continue
            before = self._before(notes["asked"][side], view.now, ask)
            if before is None or (before - ask) / before < self.fall / 100 - 1e-9:
                continue
            opposite = view.ask(other(side))
            if opposite is not None and ask + opposite > self.pair + self.room + 1e-9:
                continue
            if best is None or before - ask > best[2]:
                best = (side, ask, before - ask)
        if best is None:
            return None
        side, ask, fall = best
        notes["side"] = side
        shares = min(self.shares * (1 + self.bigger * fall), self.most)
        return view.buy_shares(side, round(ask + 0.01, 3), shares, f"Fell {fall:.2f} to {ask:.2f}")

    def _before(self, asked: deque, now: float, ask: float) -> float | None:
        """What was asked `speed` seconds ago. Only the changes are kept."""
        if not asked or asked[-1][1] != ask:
            asked.append((now, ask))
        then = now - self.speed
        while len(asked) > 1 and asked[1][0] <= then:
            asked.popleft()
        return asked[0][1] if asked[0][0] <= then else None

    def _hedge(self, view: View) -> Order | None:
        hand, side = view.hand, view.memory.side
        opposite = other(side)
        if view.memory.price is None:
            view.memory.price = hand.spent / hand.bought  # only the first side is held
        missing = hand.shares[side] - hand.shares[opposite]
        ask = view.ask(opposite)
        if missing < 1 or ask is None or view.memory.price + ask > self.pair + 1e-9:
            return None
        limit = round(min(ask + 0.01, self.pair - view.memory.price), 3)
        why = f"Pair at {view.memory.price + ask:.2f}"
        return view.buy_shares(opposite, limit, missing, why)
