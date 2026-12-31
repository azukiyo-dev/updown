"""The numbers of the Queue page: what can be changed, and between which limits."""

from __future__ import annotations

import math
from collections.abc import Collection, Mapping
from dataclasses import replace

from updown import rules
from updown.more import queue_sim as sim

# name: lowest, highest, how many units of the page make one of `sim.Options`
NUMBERS = {
    "delay": (0, 30, 1),
    "share": (1, 100, 100),  # in percent
    "max_spread": (0.1, 10, 100),  # in cents
    "min_size": (0, 10_000, 1),
    "pool_5": (0, 10_000_000, 1),
    "pool_15": (0, 10_000_000, 1),
    "from_5": (0, 300, 1),
    "to_5": (0, 300, 1),
    "from_15": (0, 900, 1),
    "to_15": (0, 900, 1),
}
CALLED = {
    "delay": "The delay",
    "share": "The part of each trade",
    "max_spread": "The distance that scores",
    "min_size": "The smallest order",
    "pool_5": "The rewards a day",
    "pool_15": "The rewards a day",
    "from_5": "The second to place the orders",
    "to_5": "The second to take them back",
    "from_15": "The second to place the orders",
    "to_15": "The second to take them back",
    "yours_size": "The shares of your order",
    "yours_above": "The cents above the best offer",
}
# An order of one's own, played next to the others when it has a size.
YOURS = {"yours_size": 0, "yours_minutes": 5, "yours_sell": "buy", "yours_above": 0}
YOURS_LIMITS = {"yours_size": (0, 100_000), "yours_above": (0, 50)}  # shares, cents


class Choices:
    """What was chosen on the page. The rest stays as it was at the start."""

    def __init__(
        self, coin: str = "", numbers: Mapping | None = None, yours: Mapping | None = None
    ):
        self.coin = coin
        self.numbers = dict(numbers or {})
        self.yours = YOURS | dict(yours or {})

    def saved(self) -> dict:
        return {"coin": self.coin, "numbers": self.numbers, "yours": self.yours}

    def options(self, coin: str) -> sim.Options:
        # The pools are those of Bitcoin. Those of the other coins are not known.
        start = sim.Options() if coin == "btc" else sim.Options(pool_5=0.0, pool_15=0.0)
        chosen = {name: value / NUMBERS[name][2] for name, value in self.numbers.items()}
        return replace(start, **chosen)

    def orders(self) -> list[sim.Order]:
        yours = self.yours
        if not yours["yours_size"]:
            return list(sim.ORDERS)
        sell = yours["yours_sell"] == "sell"
        above = yours["yours_above"] / 100 if sell else 0.0
        order = sim.Order("yours", yours["yours_minutes"], sell, yours["yours_size"], above)
        return [*sim.ORDERS, order]

    def shown(self, coin: str) -> dict:
        options = self.options(coin)
        return {
            name: round(getattr(options, name) * unit, 6) for name, (*_, unit) in NUMBERS.items()
        }

    def touched(self, coin: str) -> bool:
        """Whether a number is not the one of the start."""
        return self.shown(coin) != Choices().shown(coin) or bool(self.yours["yours_size"])

    def changed(self, values: object, coin: str, coins: Collection[str]) -> Choices:
        """The same with some values changed. `coin` is the one shown now."""
        if not isinstance(values, dict):
            raise ValueError("The request is not valid")
        new = Choices(self.coin, self.numbers, self.yours)
        for name, value in values.items():
            if name == "coin":
                if value not in coins:
                    raise ValueError(f"Nothing is recorded for {value}")
                if value != coin:
                    new.numbers.pop("pool_5", None)
                    new.numbers.pop("pool_15", None)
                new.coin = coin = value
            elif name in NUMBERS:
                new.numbers[name] = _number(name, value, *NUMBERS[name][:2])
            elif name in YOURS_LIMITS:
                new.yours[name] = _number(name, value, *YOURS_LIMITS[name])
            elif name == "yours_minutes" and value in rules.MINUTES:
                new.yours[name] = value
            elif name == "yours_sell" and value in ("buy", "sell"):
                new.yours[name] = value
            else:
                raise ValueError(f"{name} can not be {value}")
        options = new.options(coin)
        for minutes in rules.MINUTES:
            first, last = options.window(minutes)
            if first >= last:
                raise ValueError("The orders must be placed before they are taken back")
        return new


def _number(name: str, value: object, low: float, high: float) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"{CALLED[name]} must be a number") from None
    if not math.isfinite(number) or not low <= number <= high:
        raise ValueError(f"{CALLED[name]} must be between {low:g} and {high:g}")
    return int(number) if number == int(number) else number
